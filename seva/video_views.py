"""
DivyaSeva — Secure Ritual Video Streaming & Download Views (Phase 9).
Provides authenticated, access-controlled, chunked byte-range video delivery
from PrivateMediaStorage. Strictly prohibits unauthenticated or cross-customer access.
"""

import os
import mimetypes
import re
from django.http import HttpResponse, Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.contrib.auth.decorators import login_required
from django.core.signing import TimestampSigner, BadSignature, SignatureExpired
from django.urls import reverse
from django.utils import timezone
from django.db.models import F

from .models import RitualVideo, OperationalAuditLog


SIGNED_VIDEO_SALT = "divyaseva-ritual-video-stream-v1"


def generate_signed_video_token(user, video):
    """Generates a time-limited cryptographic token bound to the specific user and video."""
    signer = TimestampSigner(salt=SIGNED_VIDEO_SALT)
    return signer.sign(f"{user.id}:{video.id}")


def generate_signed_video_download_url(user, video):
    """Builds a temporary signed download URL that still requires authenticated ownership."""
    token = generate_signed_video_token(user, video)
    return f"{reverse('stream_ritual_video', kwargs={'video_id': video.id})}?download=1&token={token}"


def verify_signed_video_token(token, user, video, max_age=900):
    """Verifies temporary download token expiry (default 15 min) and user/video binding."""
    signer = TimestampSigner(salt=SIGNED_VIDEO_SALT)
    try:
        payload = signer.unsign(token, max_age=max_age)
        expected = f"{user.id}:{video.id}"
        return payload == expected, "Valid signed token." if payload == expected else "Token does not match current user or recording."
    except SignatureExpired:
        return False, "Temporary video download link has expired. Please refresh your booking page."
    except BadSignature:
        return False, "Invalid video download signature."


def is_user_authorized_for_video(user, video):
    """
    Checks if a user is permitted to stream/download the specified ritual video.
    Allowed:
    1. Devotee Customer (booking owner) — ONLY IF video.is_customer_visible=True and delivered.
    2. Assigned Priest for the booking.
    3. Operations Manager / Staff / Admin.
    """
    if not user.is_authenticated:
        return False, "Authentication required."

    # Staff / Managers / Superusers always have operational access
    if user.is_staff or user.is_superuser or user.groups.filter(name="Manager").exists():
        return True, "Manager / Staff authorized."

    booking = video.booking

    # Assigned Priest check
    if hasattr(booking, "assignments") and booking.assignments.filter(priest__user=user, is_active=True).exists():
        return True, "Assigned Priest authorized."

    # Devotee customer check
    if booking.customer_id == user.id or (hasattr(user, "customer_profile") and booking.customer_id == user.id):
        if not video.is_customer_visible or video.delivery_status != "DELIVERED":
            return False, "This ritual recording has not been released by the operations manager yet."
        return True, "Devotee Customer authorized."

    return False, "You do not have permission to view or access this sacred ritual recording."


def parse_range_header(range_header, file_size):
    """
    Parses HTTP 'Range: bytes=START-END' header.
    Returns (start, end) tuple or None if invalid.
    """
    if not range_header or "=" not in range_header:
        return None

    unit, ranges = range_header.strip().split("=", 1)
    if unit.lower() != "bytes":
        return None

    range_match = re.match(r"^(\d*)-(\d*)$", ranges.strip())
    if not range_match:
        return None

    start_str, end_str = range_match.groups()

    if start_str and end_str:
        start = int(start_str)
        end = int(end_str)
    elif start_str:
        start = int(start_str)
        end = file_size - 1
    elif end_str:
        start = max(0, file_size - int(end_str))
        end = file_size - 1
    else:
        return None

    if start > end or start >= file_size:
        return None

    end = min(end, file_size - 1)
    return start, end


@login_required
def stream_ritual_video_view(request, video_id):
    """
    Secure byte-range video streaming view.
    Supports in-browser video playback (HTTP 206 Partial Content) and direct secure download.
    Audits access and updates download counters.
    """
    video = get_object_or_404(RitualVideo.objects.select_related("booking", "booking__customer"), id=video_id)

    authorized, reason = is_user_authorized_for_video(request.user, video)
    if not authorized:
        return HttpResponseForbidden(reason)

    signed_token = request.GET.get("token")
    if signed_token:
        token_ok, token_msg = verify_signed_video_token(signed_token, request.user, video)
        if not token_ok:
            return HttpResponseForbidden(token_msg)

    if not video.video_file:
        raise Http404("Video file reference missing.")

    file_path = video.video_file.path
    if not os.path.exists(file_path):
        raise Http404("Sacred video file does not exist on protected storage.")

    file_size = os.path.getsize(file_path)
    content_type, _ = mimetypes.guess_type(file_path)
    if not content_type:
        content_type = "video/mp4"

    # Track access if this is the first range or full request (start == 0 or no range)
    range_header = request.META.get("HTTP_RANGE")
    is_initial_chunk = True
    parsed_range = None

    if range_header:
        parsed_range = parse_range_header(range_header, file_size)
        if parsed_range:
            is_initial_chunk = (parsed_range[0] == 0)

    if is_initial_chunk:
        RitualVideo.objects.filter(id=video.id).update(
            download_count=F("download_count") + 1,
            last_accessed_at=timezone.now(),
        )
        OperationalAuditLog.objects.create(
            actor=request.user,
            action_type="VIDEO_ACCESSED",
            entity_type="RitualVideo",
            entity_id=str(video.id),
            summary=f"Ritual video '{video.title}' accessed by {request.user.username}",
            details={
                "video_id": str(video.video_id),
                "booking_ref": video.booking.reference_id,
                "user_role": "STAFF" if request.user.is_staff else "DEVOTEE",
                "ip_address": request.META.get("REMOTE_ADDR"),
            },
        )

    # Determine disposition: download vs inline player
    is_download = request.GET.get("download") == "1"
    disposition_type = "attachment" if is_download else "inline"
    filename = os.path.basename(file_path)
    safe_filename = re.sub(r'[^a-zA-Z0-9_\-\.]', '_', filename)

    if parsed_range:
        start, end = parsed_range
        length = end - start + 1

        def file_iterator(path, offset, size, chunk_size=65536):
            with open(path, "rb") as f:
                f.seek(offset)
                remaining = size
                while remaining > 0:
                    read_len = min(remaining, chunk_size)
                    chunk = f.read(read_len)
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk

        response = HttpResponse(
            file_iterator(file_path, start, length),
            status=206,
            content_type=content_type,
        )
        response["Content-Range"] = f"bytes {start}-{end}/{file_size}"
        response["Content-Length"] = str(length)
    else:
        def full_file_iterator(path, chunk_size=65536):
            with open(path, "rb") as f:
                while True:
                    chunk = f.read(chunk_size)
                    if not chunk:
                        break
                    yield chunk

        response = HttpResponse(
            full_file_iterator(file_path),
            status=200,
            content_type=content_type,
        )
        response["Content-Length"] = str(file_size)

    response["Accept-Ranges"] = "bytes"
    response["Content-Disposition"] = f'{disposition_type}; filename="{safe_filename}"'
    response["Cache-Control"] = "private, no-cache, no-store, must-revalidate"
    response["Pragma"] = "no-cache"

    return response
