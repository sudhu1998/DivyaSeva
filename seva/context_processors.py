from django.conf import settings


def business_contact(request):
    """
    Exposes official DivyaSeva commercial contact details across all templates.
    Ensures single-source-of-truth configuration via environment variables.
    """
    return {
        "DIVYASEVA_CONTACT_PHONE": getattr(settings, "DIVYASEVA_CONTACT_PHONE", "+91 95907 14597"),
        "DIVYASEVA_CONTACT_PHONE_RAW": getattr(settings, "DIVYASEVA_CONTACT_PHONE_RAW", "9590714597"),
        "DIVYASEVA_SUPPORT_EMAIL": getattr(settings, "DIVYASEVA_SUPPORT_EMAIL", "support@divyaseva.com"),
        "ADMIN_WHATSAPP_NUMBER": getattr(settings, "ADMIN_WHATSAPP_NUMBER", "+919590714597"),
    }
