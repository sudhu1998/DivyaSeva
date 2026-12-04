"""
DivyaSeva — Secure File & Media Validators (Phase 6).
Validates image uploads for temples, priests, and devotional assets.
Enforces file format, size boundaries, and checks binary magic bytes to prevent upload attacks.
"""

import os
from django.core.exceptions import ValidationError


def validate_image_file(file):
    """
    Validates uploaded image files:
    1. Maximum file size: 5 MB.
    2. Allowed extensions: .jpg, .jpeg, .png, .webp.
    3. Verifies file binary header (magic bytes) to ensure genuine image payload.
    """
    if not file:
        return

    # 1. File Size Verification (Max 5 MB)
    max_size_bytes = 5 * 1024 * 1024
    if file.size > max_size_bytes:
        raise ValidationError(
            f"File size exceeds 5 MB limit. Uploaded file is {file.size / (1024 * 1024):.1f} MB."
        )

    # 2. Extension Verification
    ext = os.path.splitext(file.name)[1].lower()
    valid_extensions = [".jpg", ".jpeg", ".png", ".webp"]
    if ext not in valid_extensions:
        raise ValidationError(
            f"Unsupported file extension '{ext}'. Allowed image formats are: JPG, JPEG, PNG, WEBP."
        )

    # 3. Magic Bytes Inspection
    pos = file.tell() if hasattr(file, "tell") else 0
    try:
        if hasattr(file, "seek") and callable(file.seek):
            file.seek(0)
        header = file.read(16)
        if hasattr(file, "seek") and callable(file.seek):
            file.seek(pos)
    except Exception as exc:
        raise ValidationError(f"Could not read uploaded file: {str(exc)}")

    is_jpeg = header.startswith(b"\xff\xd8\xff")
    is_png = header.startswith(b"\x89PNG\r\n\x1a\n")
    is_webp = header.startswith(b"RIFF") and len(header) >= 12 and header[8:12] == b"WEBP"

    if not (is_jpeg or is_png or is_webp):
        raise ValidationError(
            "Uploaded file does not match a valid JPEG, PNG, or WEBP image header."
        )


def validate_video_file(file):
    """
    Validates uploaded ritual recordings (Phase 9):
    1. Maximum file size: 500 MB.
    2. Allowed extensions: .mp4, .mov, .mkv, .webm, .avi.
    3. Strictly blocks executables, scripts, and non-video formats.
    4. Verifies binary magic bytes (MP4/MOV 'ftyp', Matroska/WebM EBML, AVI RIFF).
    """
    if not file:
        return

    # 1. File Size Verification (Max 500 MB)
    max_size_bytes = 500 * 1024 * 1024
    if file.size > max_size_bytes:
        raise ValidationError(
            f"Video file size exceeds 500 MB limit. Uploaded file is {file.size / (1024 * 1024):.1f} MB."
        )

    # 2. Strict Extension Verification
    ext = os.path.splitext(file.name)[1].lower()
    valid_extensions = [".mp4", ".mov", ".mkv", ".webm", ".avi"]
    dangerous_extensions = [
        ".exe", ".bat", ".cmd", ".sh", ".php", ".py", ".js", ".jsp",
        ".asp", ".aspx", ".html", ".htm", ".dll", ".ps1", ".vbs"
    ]
    if ext in dangerous_extensions or ext not in valid_extensions:
        raise ValidationError(
            f"Invalid or prohibited video file extension '{ext}'. Allowed video formats: MP4, MOV, MKV, WEBM, AVI."
        )

    # 3. Binary Magic Bytes Inspection
    pos = file.tell() if hasattr(file, "tell") else 0
    try:
        if hasattr(file, "seek") and callable(file.seek):
            file.seek(0)
        header = file.read(64)
        if hasattr(file, "seek") and callable(file.seek):
            file.seek(pos)
    except Exception as exc:
        raise ValidationError(f"Could not read uploaded video payload: {str(exc)}")

    # Check known video signatures
    is_mp4_mov = b"ftyp" in header[:32]
    is_mkv_webm = header.startswith(b"\x1a\x45\xdf\xa3")
    is_avi = header.startswith(b"RIFF") and len(header) >= 12 and header[8:12] == b"AVI "

    if not (is_mp4_mov or is_mkv_webm or is_avi):
        raise ValidationError(
            "Uploaded file does not match a valid MP4, MOV, MKV, WEBM, or AVI video container header."
        )

