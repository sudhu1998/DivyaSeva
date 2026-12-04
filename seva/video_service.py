"""
DivyaSeva — Secure Ritual Video & Sacred Footage Management Service (Phase 9).
Handles video upload into PrivateMediaStorage, manager review/verification,
authenticated access delivery, access revocation, and ritual completion lifecycles.
"""

from django.utils import timezone
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import (
    Booking,
    RitualVideo,
    OperationalAuditLog,
)
from .validators import validate_video_file
from .notification_service import (
    NotificationEvents,
    queue_notification,
    get_booking_devotee_phone,
)


def upload_ritual_video(booking, video_file, title="", description="", media_type="FULL_RITUAL", duration_seconds=0, user=None):
    """
    Saves an uploaded sacred ritual video into private media storage.
    Initial state: PENDING verification, is_customer_visible=False.
    Logs action in OperationalAuditLog.
    """
    if not booking:
        raise ValidationError("Booking reference is required for video upload.")

    if not video_file:
        raise ValidationError("Video file is required.")

    # Validate video size, extension, and binary header magic bytes
    validate_video_file(video_file)

    if not title:
        title = f"Sacred Ritual Recording - {booking.reference_id}"

    file_size = getattr(video_file, "size", 0)

    with transaction.atomic():
        video = RitualVideo.objects.create(
            booking=booking,
            video_file=video_file,
            title=title,
            description=description,
            media_type=media_type,
            file_size_bytes=file_size,
            duration_seconds=duration_seconds,
            uploaded_by=user,
            processing_status="PENDING",
            delivery_status="PENDING",
            is_customer_visible=False,
        )

        OperationalAuditLog.objects.create(
            actor=user,
            action_type="VIDEO_UPLOADED",
            entity_type="RitualVideo",
            entity_id=str(video.id),
            summary=f"Ritual video '{video.title}' uploaded for booking {booking.reference_id}",
            details={
                "video_id": str(video.video_id),
                "file_name": getattr(video_file, "name", "unknown"),
                "file_size_bytes": file_size,
                "media_type": media_type,
            },
        )

    return video


def verify_ritual_video(video_id, manager_user, approve=True, remarks=""):
    """
    Manager verifies uploaded ritual video before customer delivery.
    Approves or rejects file (e.g. poor quality, incorrect deity/sankalpa).
    """
    video = RitualVideo.objects.select_related("booking").get(id=video_id)

    with transaction.atomic():
        video.verified_by = manager_user
        video.verified_at = timezone.now()

        if approve:
            video.processing_status = "PROCESSED"
        else:
            video.processing_status = "FAILED"
            video.is_customer_visible = False
            video.delivery_status = "PENDING"

        if remarks:
            if video.description:
                video.description += f"\n[Verification Notes]: {remarks}"
            else:
                video.description = f"[Verification Notes]: {remarks}"

        video.save()

        OperationalAuditLog.objects.create(
            actor=manager_user,
            action_type="VIDEO_VERIFIED",
            entity_type="RitualVideo",
            entity_id=str(video.id),
            summary=f"Ritual video '{video.title}' {'verified' if approve else 'rejected'} by manager",
            details={
                "video_id": str(video.video_id),
                "booking_ref": video.booking.reference_id,
                "approved": approve,
                "remarks": remarks,
            },
        )

    return video


def deliver_ritual_video(video_id, manager_user):
    """
    Delivers verified ritual video to devotee customer.
    Sets is_customer_visible=True, delivery_status='DELIVERED'.
    Dispatches WhatsApp delivery notification to customer.
    """
    video = RitualVideo.objects.select_related("booking", "booking__customer").get(id=video_id)

    if video.processing_status != "PROCESSED":
        raise ValidationError(
            f"Cannot deliver video '{video.title}': processing status is '{video.processing_status}'. Video must be verified first."
        )

    # Idempotency guard: avoid duplicate delivery audit logs & notifications
    if video.delivery_status == "DELIVERED" and video.is_customer_visible:
        return video

    with transaction.atomic():
        video.is_customer_visible = True
        video.delivery_status = "DELIVERED"
        video.delivered_by = manager_user
        video.delivered_at = timezone.now()
        video.save(update_fields=["is_customer_visible", "delivery_status", "delivered_by", "delivered_at"])

        OperationalAuditLog.objects.create(
            actor=manager_user,
            action_type="VIDEO_DELIVERED",
            entity_type="RitualVideo",
            entity_id=str(video.id),
            summary=f"Ritual video '{video.title}' delivered to devotee for {video.booking.reference_id}",
            details={
                "video_id": str(video.video_id),
                "booking_ref": video.booking.reference_id,
                "delivered_at": str(video.delivered_at),
            },
        )

        # Notify devotee customer via WhatsApp Outbox with per-video idempotency key
        customer_phone = get_booking_devotee_phone(video.booking)
        if customer_phone:
            clean_phone = customer_phone.replace("+", "").strip()
            queue_notification(
                event_type=NotificationEvents.RITUAL_VIDEO_DELIVERY,
                recipient_type="CUSTOMER",
                recipient_target=customer_phone,
                booking=video.booking,
                context={"video_title": video.title},
                idempotency_key=f"{NotificationEvents.RITUAL_VIDEO_DELIVERY}_{video.booking.reference_id}_V{video.id}_{clean_phone}",
            )

    return video


def revoke_video_access(video_id, manager_user, reason=""):
    """
    Revokes customer visibility of a ritual video (e.g. copyright/privacy/retraction).
    """
    video = RitualVideo.objects.select_related("booking").get(id=video_id)

    with transaction.atomic():
        video.is_customer_visible = False
        video.delivery_status = "ACCESS_REVOKED"
        if reason:
            video.description += f"\n[Revocation Reason]: {reason}"
        video.save()

        OperationalAuditLog.objects.create(
            actor=manager_user,
            action_type="VIDEO_ACCESS_REVOKED",
            entity_type="RitualVideo",
            entity_id=str(video.id),
            summary=f"Ritual video access revoked for '{video.title}' ({video.booking.reference_id})",
            details={
                "video_id": str(video.video_id),
                "booking_ref": video.booking.reference_id,
                "reason": reason,
            },
        )

    return video


def mark_ritual_completed(booking, user, notes=""):
    """
    Updates booking ritual execution status to COMPLETED.
    Rejects unpaid, expired, or cancelled bookings.
    Synchronizes master fulfilment status only after prasadam requirements are met.
    """
    if not booking:
        raise ValidationError("Booking reference is required.")

    if booking.fulfilment_status in ("PENDING_PAYMENT", "CANCELLED", "EXPIRED"):
        raise ValidationError(
            f"Cannot mark ritual completed while booking is in status '{booking.get_fulfilment_status_display()}'."
        )

    if booking.ritual_status == "CANCELLED":
        raise ValidationError("Cannot mark a cancelled ritual as completed.")

    with transaction.atomic():
        booking.ritual_status = "COMPLETED"
        booking.ritual_completed_at = timezone.now()
        booking.ritual_completed_by = user
        if notes:
            booking.ritual_notes = notes

        if booking.fulfilment_status in ("ASSIGNED", "SCHEDULED", "IN_PROGRESS", "CONFIRMED"):
            if not booking.has_prasadam:
                booking.fulfilment_status = "COMPLETED"
            elif hasattr(booking, "prasadam_dispatch") and booking.prasadam_dispatch.is_delivered:
                booking.fulfilment_status = "COMPLETED"
            else:
                booking.fulfilment_status = "IN_PROGRESS"

        booking.save()

        OperationalAuditLog.objects.create(
            actor=user,
            action_type="RITUAL_COMPLETED",
            entity_type="Booking",
            entity_id=str(booking.id),
            summary=f"Ritual execution marked COMPLETED for {booking.reference_id}",
            details={
                "booking_ref": booking.reference_id,
                "completed_at": str(booking.ritual_completed_at),
                "notes": notes,
                "has_prasadam": booking.has_prasadam,
            },
        )

    return booking
