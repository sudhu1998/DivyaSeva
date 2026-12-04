"""
DivyaSeva — Private Media Storage Engine (Phase 9).
Provides secure local filesystem storage for sacred ritual video recordings and devotee private documents.
Crucially sets base_url = None so that stored files CANNOT be browsed or accessed via public URLs.
"""

from django.core.files.storage import FileSystemStorage
from django.conf import settings


class PrivateMediaStorage(FileSystemStorage):
    """
    Protected media storage backend.
    Saves files to PRIVATE_MEDIA_ROOT.
    Prohibits direct public URL generation; forces access via authenticated streaming/download views.
    """

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("location", getattr(settings, "PRIVATE_MEDIA_ROOT", settings.BASE_DIR / "private_media"))
        kwargs.setdefault("base_url", None)
        super().__init__(*args, **kwargs)

    def url(self, name):
        """Disallows public URL generation for private files."""
        raise NotImplementedError(
            "Direct public URLs are prohibited for private media. Use authenticated streaming views."
        )


private_storage = PrivateMediaStorage()
