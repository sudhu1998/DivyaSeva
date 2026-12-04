"""
DivyaSeva — Meta WhatsApp Webhook & Communication Views (Phase 8).
Handles:
1. Meta Webhook Subscription Verification (GET).
2. Authenticated Delivery Receipt Ingestion (POST) with X-Hub-Signature-256 verification.
3. Devotee Notification Preference Toggle (Consent / Opt-out).
"""

import json
import logging
from django.conf import settings
from django.http import HttpResponse, HttpResponseForbidden, HttpResponseBadRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_http_methods
from django.utils import timezone

from .notification_service import (
    verify_meta_webhook_signature,
    process_whatsapp_delivery_webhook,
)
from .models import CustomerProfile

logger = logging.getLogger(__name__)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def whatsapp_webhook_view(request):
    """
    Official Meta WhatsApp Webhook Endpoint.
    GET: Handles Webhook Verification Handshake from Meta.
    POST: Ingests delivery receipts (sent, delivered, read, failed).
    """
    if request.method == "GET":
        mode = request.GET.get("hub.mode")
        token = request.GET.get("hub.verify_token")
        challenge = request.GET.get("hub.challenge")

        expected_token = getattr(settings, "WHATSAPP_WEBHOOK_VERIFY_TOKEN", "")

        if mode == "subscribe" and token and expected_token and token == expected_token:
            logger.info("Meta WhatsApp Webhook subscription verified successfully.")
            return HttpResponse(challenge, content_type="text/plain", status=200)
        else:
            logger.warning("Meta WhatsApp Webhook verification failed. Token mismatch.")
            return HttpResponseForbidden("Verification token mismatch.")

    elif request.method == "POST":
        sig_header = request.headers.get("X-Hub-Signature-256", "")
        raw_body = request.body

        # Always fail closed: require valid WHATSAPP_APP_SECRET and HMAC signature on webhook POSTs
        if not verify_meta_webhook_signature(raw_body, sig_header):
            logger.warning("Rejected WhatsApp Webhook: Missing or invalid HMAC-SHA256 signature.")
            return HttpResponseBadRequest("Invalid Webhook Signature.")

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except Exception as e:
            logger.warning("Malformed JSON in WhatsApp Webhook: %s", e)
            return HttpResponseBadRequest("Invalid JSON body.")

        # Ingest delivery status updates
        try:
            updated_logs = process_whatsapp_delivery_webhook(payload)
            logger.info("Processed %d WhatsApp status updates from webhook.", len(updated_logs))
        except Exception as e:
            logger.error("Error processing WhatsApp delivery webhook: %s", e, exc_info=True)

        return JsonResponse({"status": "SUCCESS", "message": "Webhook processed."}, status=200)


@login_required
@require_http_methods(["POST"])
def toggle_whatsapp_consent_view(request):
    """
    Allows devotees to toggle their WhatsApp notification preference (Consent / Opt-out).
    """
    profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
    opt_in = request.POST.get("whatsapp_opt_in") == "true" or request.POST.get("whatsapp_opt_in") == "1"

    profile.whatsapp_opt_in = opt_in
    if opt_in:
        profile.whatsapp_opt_in_at = timezone.now()
    profile.save(update_fields=["whatsapp_opt_in", "whatsapp_opt_in_at"])

    return JsonResponse({
        "status": "SUCCESS",
        "whatsapp_opt_in": profile.whatsapp_opt_in,
        "message": "Notification preferences updated successfully."
    })
