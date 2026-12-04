"""
DivyaSeva — Official WhatsApp Business Integration & Notification Engine (Phase 8).
Commercial devotional services communication architecture.
Features:
1. Meta WhatsApp Business Cloud API (Graph API v21.0) and Dry-Run Local Provider.
2. Two independent business divisions: Temple Sevas vs Home Poojas.
3. Transaction-aware outbox pattern with transaction.on_commit() safety.
4. Cryptographic HMAC signature verification for Meta Webhooks.
5. Strict Devotee Privacy Protection: Never leaks Gotra, Nakshatra, Rashi, or full address in WhatsApp.
6. Anti-duplicate idempotency controls and safe retry handling.
7. Customer consent management (opt-in / opt-out).
"""

import hmac
import hashlib
import json
import logging
import re
from datetime import datetime
from django.conf import settings
from django.utils import timezone
from django.db import transaction
from django.core.exceptions import ValidationError

from .models import (
    Booking,
    Payment,
    CustomerProfile,
    Priest,
    NotificationLog,
    OperationalAuditLog,
)

logger = logging.getLogger(__name__)


# ==============================================================================
# 1. NOTIFICATION EVENT CATALOGUE & TEMPLATES
# ==============================================================================

class NotificationEvents:
    # Devotee Events
    BOOKING_CONFIRMED = "BOOKING_CONFIRMED"
    PAYMENT_CONFIRMATION = "PAYMENT_CONFIRMATION"
    PRIEST_ASSIGNED = "PRIEST_ASSIGNED"
    PRIEST_REASSIGNED = "PRIEST_REASSIGNED"
    BOOKING_RESCHEDULED = "BOOKING_RESCHEDULED"
    BOOKING_CANCELLED = "BOOKING_CANCELLED"
    OPERATIONAL_UPDATE = "OPERATIONAL_UPDATE"

    # Administrator & Manager Events
    MANAGER_PAYMENT_SUCCESS = "MANAGER_PAYMENT_SUCCESS"
    MANAGER_NEW_BOOKING = "MANAGER_NEW_BOOKING"
    MANAGER_PAYMENT_EXCEPTION = "MANAGER_PAYMENT_EXCEPTION"
    MANAGER_LATE_PAYMENT = "MANAGER_LATE_PAYMENT"
    MANAGER_ACTION_REQUIRED = "MANAGER_ACTION_REQUIRED"
    MANAGER_NOTIFICATION_FAILED = "MANAGER_NOTIFICATION_FAILED"
    MANAGER_SERVICE_ALERT = "MANAGER_SERVICE_ALERT"

    # Priest Events
    PRIEST_NEW_ASSIGNMENT = "PRIEST_NEW_ASSIGNMENT"
    PRIEST_ASSIGNMENT_CANCELLED = "PRIEST_ASSIGNMENT_CANCELLED"

    # Phase 9 Events
    RITUAL_VIDEO_READY = "RITUAL_VIDEO_READY"
    RITUAL_VIDEO_DELIVERY = "RITUAL_VIDEO_DELIVERY"
    PRASADAM_PACKED = "PRASADAM_PACKED"
    PRASADAM_DISPATCHED = "PRASADAM_DISPATCHED"
    PRASADAM_TRACKING_UPDATED = "PRASADAM_TRACKING_UPDATED"
    PRASADAM_DELIVERED = "PRASADAM_DELIVERED"
    PRASADAM_DELIVERY_EXCEPTION = "PRASADAM_DELIVERY_EXCEPTION"


# Official WhatsApp Template Names (Meta Approved Format)
META_TEMPLATE_MAP = {
    NotificationEvents.BOOKING_CONFIRMED: "divyaseva_booking_confirmed_v1",
    NotificationEvents.PAYMENT_CONFIRMATION: "divyaseva_payment_receipt_v1",
    NotificationEvents.PRIEST_ASSIGNED: "divyaseva_priest_assigned_v1",
    NotificationEvents.PRIEST_REASSIGNED: "divyaseva_priest_reassigned_v1",
    NotificationEvents.BOOKING_RESCHEDULED: "divyaseva_booking_rescheduled_v1",
    NotificationEvents.BOOKING_CANCELLED: "divyaseva_booking_cancelled_v1",
    NotificationEvents.OPERATIONAL_UPDATE: "divyaseva_operational_update_v1",
    NotificationEvents.MANAGER_PAYMENT_SUCCESS: "divyaseva_mgr_payment_success_v1",
    NotificationEvents.MANAGER_NEW_BOOKING: "divyaseva_mgr_new_booking_v1",
    NotificationEvents.MANAGER_PAYMENT_EXCEPTION: "divyaseva_mgr_payment_alert_v1",
    NotificationEvents.MANAGER_LATE_PAYMENT: "divyaseva_mgr_late_payment_v1",
    NotificationEvents.MANAGER_ACTION_REQUIRED: "divyaseva_mgr_action_req_v1",
    NotificationEvents.MANAGER_NOTIFICATION_FAILED: "divyaseva_mgr_notify_failed_v1",
    NotificationEvents.MANAGER_SERVICE_ALERT: "divyaseva_mgr_service_alert_v1",
    NotificationEvents.PRIEST_NEW_ASSIGNMENT: "divyaseva_priest_new_task_v1",
    NotificationEvents.PRIEST_ASSIGNMENT_CANCELLED: "divyaseva_priest_task_cancelled_v1",
    # Phase 9 Templates
    NotificationEvents.RITUAL_VIDEO_READY: "divyaseva_ritual_video_ready_v1",
    NotificationEvents.RITUAL_VIDEO_DELIVERY: "divyaseva_video_delivery_v1",
    NotificationEvents.PRASADAM_PACKED: "divyaseva_prasadam_packed_v1",
    NotificationEvents.PRASADAM_DISPATCHED: "divyaseva_prasadam_dispatched_v1",
    NotificationEvents.PRASADAM_TRACKING_UPDATED: "divyaseva_prasadam_tracking_v1",
    NotificationEvents.PRASADAM_DELIVERED: "divyaseva_prasadam_delivered_v1",
    NotificationEvents.PRASADAM_DELIVERY_EXCEPTION: "divyaseva_prasadam_exception_v1",
}


# ==============================================================================
# 2. PRIVACY-SAFE MESSAGE FORMATTING (Zero Leakage of Sacred Sankalpa / Full Address)
# ==============================================================================

def format_privacy_safe_notification(event_type, booking, context=None):
    """
    Constructs privacy-safe notification text and template parameters.
    Mandates:
    - Never include full home address in WhatsApp messages (use city/locality only).
    - Never include Gotra, Nakshatra, Rashi, or family devotee names (sacred confidential Sankalpa).
    - Temple Seva messages must identify the selected temple and offering.
    - Home Pooja messages must identify the selected Pooja and priest assignment.
    """
    context = context or {}
    contact_phone = getattr(settings, "DIVYASEVA_CONTACT_PHONE", "+91 95907 14597")
    ref_id = booking.reference_id if booking else context.get("reference_id", "N/A")
    devotee_name = "Devotee"
    if booking and booking.customer:
        if hasattr(booking.customer, "first_name") and booking.customer.first_name:
            devotee_name = booking.customer.first_name
        elif hasattr(booking.customer, "username"):
            devotee_name = booking.customer.username
        elif hasattr(booking.customer, "user"):
            devotee_name = booking.customer.user.first_name or booking.customer.user.username
    elif context.get("devotee_name"):
        devotee_name = context.get("devotee_name")

    division_title = ""
    service_title = ""
    location_title = ""

    if booking:
        service_date = booking.service_date.strftime("%d %b %Y") if booking.service_date else "As scheduled"
        if booking.division == "TEMPLE_SEVA":
            division_title = "Temple Seva"
            if hasattr(booking, "temple_detail"):
                service_title = booking.temple_detail.temple_seva.title
                location_title = f"Temple: {booking.temple_detail.temple_seva.temple.name}"
            else:
                service_title = "Temple Sacred Seva"
                location_title = f"City: {booking.city.name if booking.city else 'Karnataka'}"
        else:
            division_title = "Home Pooja"
            if hasattr(booking, "home_pooja_detail"):
                service_title = booking.home_pooja_detail.home_pooja.title
                pkg = getattr(booking.home_pooja_detail, "package", None)
                if pkg and hasattr(pkg, "name"):
                    service_title += f" ({pkg.name})"
                location_title = f"Location: {booking.city.name if booking.city else 'Doorstep'}"
            else:
                service_title = "Vedic Home Pooja"
                location_title = f"City: {booking.city.name if booking.city else 'Karnataka'}"
    else:
        service_date = context.get("service_date", "N/A")
        service_title = context.get("service_title", "Sacred Service")
        location_title = context.get("location_title", "Mysuru & Bengaluru")

    # Generate message text based on event type
    if event_type == NotificationEvents.BOOKING_CONFIRMED:
        body = (
            f"Namaskara {devotee_name},\n\n"
            f"Your {division_title} booking {ref_id} has been confirmed.\n"
            f"Service: {service_title}\n"
            f"{location_title}\n"
            f"Date: {service_date}\n\n"
            f"Our team will coordinate all ritual preparations with strict Vedic sanctity.\n"
            f"Helpdesk: {contact_phone}"
        )
        params = {
            "devotee_name": devotee_name,
            "reference_id": ref_id,
            "service_title": service_title,
            "location_title": location_title,
            "service_date": service_date,
            "support_phone": contact_phone,
        }

    elif event_type == NotificationEvents.PAYMENT_CONFIRMATION:
        amount_paid = f"₹{booking.total_amount}" if booking else context.get("amount", "₹0.00")
        payment_id = context.get("payment_id", "Verified Online")
        body = (
            f"Namaskara {devotee_name},\n\n"
            f"We have received your payment of {amount_paid} for booking {ref_id}.\n"
            f"Transaction ID: {payment_id}\n"
            f"Status: Payment Captured & Confirmed.\n\n"
            f"Thank you for choosing DivyaSeva.\n"
            f"Helpdesk: {contact_phone}"
        )
        params = {
            "devotee_name": devotee_name,
            "reference_id": ref_id,
            "amount_paid": str(amount_paid),
            "payment_id": str(payment_id),
            "support_phone": contact_phone,
        }

    elif event_type == NotificationEvents.PRIEST_ASSIGNED:
        priest_name = context.get("priest_name", "Vedic Purohit")
        body = (
            f"Namaskara {devotee_name},\n\n"
            f"A verified Vedic priest has been assigned for your Home Pooja {ref_id}.\n"
            f"Service: {service_title}\n"
            f"Assigned Purohit: Pandit {priest_name}\n"
            f"Scheduled Date: {service_date}\n\n"
            f"Panditji will contact you prior to the ritual to coordinate samagri preparations.\n"
            f"Helpdesk: {contact_phone}"
        )
        params = {
            "devotee_name": devotee_name,
            "reference_id": ref_id,
            "service_title": service_title,
            "priest_name": priest_name,
            "service_date": service_date,
            "support_phone": contact_phone,
        }

    elif event_type == NotificationEvents.PRIEST_REASSIGNED:
        priest_name = context.get("priest_name", "Vedic Purohit")
        body = (
            f"Namaskara {devotee_name},\n\n"
            f"Operational update for your Home Pooja {ref_id}:\n"
            f"Your service has been reassigned to Pandit {priest_name}.\n"
            f"Service: {service_title}\n"
            f"Date: {service_date}\n\n"
            f"All ritual preparations remain fully confirmed.\n"
            f"Helpdesk: {contact_phone}"
        )
        params = {
            "devotee_name": devotee_name,
            "reference_id": ref_id,
            "service_title": service_title,
            "priest_name": priest_name,
            "service_date": service_date,
            "support_phone": contact_phone,
        }

    elif event_type == NotificationEvents.BOOKING_CANCELLED:
        reason = context.get("reason", "Cancelled upon request")
        body = (
            f"Namaskara {devotee_name},\n\n"
            f"Your booking {ref_id} ({service_title}) has been cancelled.\n"
            f"Reason: {reason}\n\n"
            f"For refund inquiries or rescheduling, please contact our support desk: {contact_phone}."
        )
        params = {
            "devotee_name": devotee_name,
            "reference_id": ref_id,
            "service_title": service_title,
            "reason": reason,
            "support_phone": contact_phone,
        }

    elif event_type == NotificationEvents.MANAGER_NEW_BOOKING:
        total_amt = f"₹{booking.total_amount}" if booking else context.get("amount", "₹0.00")
        city_name = booking.city.name if booking and booking.city else "Karnataka"
        body = (
            f"[DIVYASEVA MGR ALERT] New Confirmed Booking\n"
            f"Ref: {ref_id} | Division: {division_title}\n"
            f"Service: {service_title}\n"
            f"City: {city_name} | Date: {service_date}\n"
            f"Amount: {total_amt} (Paid & Verified)\n"
            f"Action: Review operations portal for fulfilment."
        )
        params = {
            "reference_id": ref_id,
            "division": division_title,
            "service_title": service_title,
            "city_name": city_name,
            "service_date": service_date,
            "amount": str(total_amt),
        }

    elif event_type == NotificationEvents.MANAGER_PAYMENT_EXCEPTION:
        err_msg = context.get("error_message", "Payment exception occurred")
        body = (
            f"[DIVYASEVA URGENT ALERT] Payment Gateway Exception\n"
            f"Ref: {ref_id}\n"
            f"Alert: {err_msg}\n"
            f"Action: Check Razorpay dashboard and operational audit log immediately."
        )
        params = {
            "reference_id": ref_id,
            "error_message": err_msg,
        }

    elif event_type == NotificationEvents.MANAGER_LATE_PAYMENT:
        body = (
            f"[DIVYASEVA URGENT ALERT] Late Payment Manual Review\n"
            f"Ref: {ref_id}\n"
            f"Devotee completed payment after 15-min reservation expired and slot was lost.\n"
            f"Status: MANUAL_REVIEW\n"
            f"Action: Contact devotee ({contact_phone}) to offer alternate date or initiate refund."
        )
        params = {
            "reference_id": ref_id,
            "status": "MANUAL_REVIEW",
            "support_phone": contact_phone,
        }

    elif event_type == NotificationEvents.MANAGER_NOTIFICATION_FAILED:
        target = context.get("recipient_target", "Customer")
        fail_reason = context.get("failure_reason", "Gateway timeout")
        body = (
            f"[DIVYASEVA ALERT] Customer Notification Failed\n"
            f"Ref: {ref_id} | Target: {target}\n"
            f"Reason: {fail_reason}\n"
            f"Action: Use Admin Portal to manually dispatch or contact devotee."
        )
        params = {
            "reference_id": ref_id,
            "recipient_target": target,
            "failure_reason": fail_reason,
        }

    elif event_type == NotificationEvents.PRIEST_NEW_ASSIGNMENT:
        priest_name = context.get("priest_name", "Panditji")
        service_time = context.get("service_time", "Morning Muhurtham")
        body = (
            f"Namaskara Pandit {priest_name},\n\n"
            f"New Home Pooja assigned: {ref_id}\n"
            f"Pooja: {service_title}\n"
            f"Date: {service_date} | Time: {service_time}\n"
            f"City: {location_title}\n\n"
            f"Please log in to your Priest Operations Portal to accept or review details.\n"
            f"DivyaSeva Coordinator: {contact_phone}"
        )
        params = {
            "priest_name": priest_name,
            "reference_id": ref_id,
            "service_title": service_title,
            "service_date": service_date,
            "service_time": service_time,
            "location_title": location_title,
            "coordinator_phone": contact_phone,
        }

    # Phase 9: Sacred Ritual Video & Prasadam Notifications
    elif event_type in (NotificationEvents.RITUAL_VIDEO_READY, NotificationEvents.RITUAL_VIDEO_DELIVERY):
        video_title = context.get("video_title", "Sacred Ritual Recording")
        body = (
            f"Namaskara {devotee_name},\n\n"
            f"The sacred recording of your {service_title} ({ref_id}) is now ready.\n"
            f"Recording: {video_title}\n\n"
            f"You can view or download your verified ritual video securely in your devotee dashboard.\n"
            f"May the divine blessings be with you and your family.\n"
            f"Helpdesk: {contact_phone}"
        )
        params = {
            "devotee_name": devotee_name,
            "reference_id": ref_id,
            "service_title": service_title,
            "video_title": video_title,
            "support_phone": contact_phone,
        }

    elif event_type == NotificationEvents.PRASADAM_PACKED:
        body = (
            f"Namaskara {devotee_name},\n\n"
            f"The sacred Prasadam from your {service_title} at {location_title} ({ref_id}) has been packed and sealed for dispatch.\n\n"
            f"We will update you with courier tracking details once dispatched.\n"
            f"Helpdesk: {contact_phone}"
        )
        params = {
            "devotee_name": devotee_name,
            "reference_id": ref_id,
            "service_title": service_title,
            "location_title": location_title,
            "support_phone": contact_phone,
        }

    elif event_type == NotificationEvents.PRASADAM_DISPATCHED:
        courier_name = context.get("courier_name", "Courier Partner")
        tracking_ref = context.get("tracking_reference", "Available in Dashboard")
        body = (
            f"Namaskara {devotee_name},\n\n"
            f"The sacred Prasadam from your {service_title} ({ref_id}) has been dispatched via {courier_name}.\n"
            f"Tracking Reference: {tracking_ref}\n\n"
            f"You can track delivery progress in your devotee dashboard.\n"
            f"Helpdesk: {contact_phone}"
        )
        params = {
            "devotee_name": devotee_name,
            "reference_id": ref_id,
            "service_title": service_title,
            "courier_name": courier_name,
            "tracking_ref": tracking_ref,
            "support_phone": contact_phone,
        }

    elif event_type == NotificationEvents.PRASADAM_DELIVERED:
        body = (
            f"Namaskara {devotee_name},\n\n"
            f"The sacred Prasadam for your booking {ref_id} ({service_title}) has been confirmed delivered.\n\n"
            f"May divine grace and prasadam bring peace and prosperity to your home.\n"
            f"Helpdesk: {contact_phone}"
        )
        params = {
            "devotee_name": devotee_name,
            "reference_id": ref_id,
            "service_title": service_title,
            "support_phone": contact_phone,
        }

    elif event_type == NotificationEvents.PRASADAM_TRACKING_UPDATED:
        courier_name = context.get("courier_name", "Courier Partner")
        tracking_ref = context.get("tracking_reference", "Available in Dashboard")
        body = (
            f"Namaskara {devotee_name},\n\n"
            f"Courier tracking information for your sacred Prasadam ({ref_id}) has been updated:\n"
            f"Courier: {courier_name}\n"
            f"Tracking Reference: {tracking_ref}\n\n"
            f"View live tracking status in your devotee dashboard.\n"
            f"Helpdesk: {contact_phone}"
        )
        params = {
            "devotee_name": devotee_name,
            "reference_id": ref_id,
            "courier_name": courier_name,
            "tracking_ref": tracking_ref,
            "support_phone": contact_phone,
        }

    elif event_type == NotificationEvents.PRASADAM_DELIVERY_EXCEPTION:
        reason = context.get("reason", "Courier delivery exception recorded")
        body = (
            f"Namaskara {devotee_name},\n\n"
            f"Important update regarding the sacred Prasadam parcel for booking {ref_id} ({service_title}):\n"
            f"Status: Delivery Attention Required ({reason}).\n\n"
            f"Our operations team is coordinating re-delivery. Please reach us at {contact_phone} if assistance is needed."
        )
        params = {
            "devotee_name": devotee_name,
            "reference_id": ref_id,
            "service_title": service_title,
            "reason": reason,
            "support_phone": contact_phone,
        }

    else:
        # Generic operational fallback
        summary = context.get("summary", "Service update regarding your booking")
        body = (
            f"Namaskara {devotee_name},\n\n"
            f"Update regarding booking {ref_id}:\n"
            f"{summary}\n\n"
            f"DivyaSeva Helpdesk: {contact_phone}"
        )
        params = {
            "devotee_name": devotee_name,
            "reference_id": ref_id,
            "summary": summary,
            "support_phone": contact_phone,
        }

    return body, params


# ==============================================================================
# 3. WHATSAPP NOTIFICATION PROVIDERS (Meta Graph API & Dry-Run)
# ==============================================================================

class BaseNotificationProvider:
    """Abstract base class for WhatsApp delivery providers."""

    def send_message(self, recipient_target, template_name, template_params, plain_text=""):
        raise NotImplementedError


def normalize_indian_whatsapp_number(phone_str):
    """
    Normalizes Indian phone numbers to Meta WhatsApp Cloud API format (`91XXXXXXXXXX`)
    without mutating stored CustomerProfile/Booking values:
    - 10-digit Indian mobile ([6-9]XXXXXXXXX) -> 91XXXXXXXXXX
    - Existing 91-prefixed 12-digit or +91 numbers -> 91XXXXXXXXXX (never 9191...)
    - 11-digit 0-prefixed Indian mobile (0XXXXXXXXXX) -> 91XXXXXXXXXX
    - Rejects malformed/invalid numbers with ValidationError.
    """
    if phone_str is None:
        raise ValidationError("Phone number is required for WhatsApp dispatch.")

    raw = str(phone_str).strip()
    if not raw:
        raise ValidationError("Phone number is required for WhatsApp dispatch.")

    # Reject alphabetic / non-phone characters apart from formatting symbols
    if re.search(r"[^\d\+\-\s\(\)]", raw):
        raise ValidationError(f"Invalid characters in phone number: '{raw}'.")

    digits = re.sub(r"[\s\-\(\)\+]", "", raw)
    if digits.startswith("0091") and len(digits) == 14:
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = "91" + digits[1:]
    elif len(digits) == 10 and digits[0] in "6789":
        digits = "91" + digits

    if not re.match(r"^91[6-9]\d{9}$", digits):
        raise ValidationError("Invalid Indian mobile number format for WhatsApp delivery.")

    return digits


class DryRunWhatsAppProvider(BaseNotificationProvider):
    """
    Dry-Run development provider.
    Validates payload structure, normalizes Indian WhatsApp recipients,
    records mock provider message IDs, logs notification content, and performs zero live network calls.
    """

    def send_message(self, recipient_target, template_name, template_params, plain_text=""):
        normalized_recipient = normalize_indian_whatsapp_number(recipient_target)
        timestamp_ms = int(timezone.now().timestamp() * 1000)
        mock_wamid = f"wamid.HBgMDkxOTU5MDcxNDU5NxUCABEYEj{timestamp_ms:X}DRYRUN"

        logger.info(
            "[WHATSAPP DRY-RUN] Message to %s using template '%s':\n%s",
            normalized_recipient,
            template_name,
            plain_text
        )

        return {
            "success": True,
            "provider": "DRY_RUN",
            "provider_message_id": mock_wamid,
            "response": {
                "messaging_product": "whatsapp",
                "contacts": [{"input": recipient_target, "wa_id": normalized_recipient}],
                "messages": [{"id": mock_wamid, "message_status": "accepted"}],
            }
        }


class MetaWhatsAppCloudProvider(BaseNotificationProvider):
    """
    Official Meta WhatsApp Business Cloud API Provider (Graph API v21.0).
    Calls POST https://graph.facebook.com/v21.0/{phone_number_id}/messages
    """

    def __init__(self):
        self.api_token = getattr(settings, "WHATSAPP_API_TOKEN", "")
        self.phone_number_id = getattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "")
        self.graph_version = "v21.0"
        self.endpoint = f"https://graph.facebook.com/{self.graph_version}/{self.phone_number_id}/messages"

    def send_message(self, recipient_target, template_name, template_params, plain_text=""):
        import requests

        if not self.api_token or not self.phone_number_id:
            raise ValidationError(
                "Meta WhatsApp Cloud API credentials missing: WHATSAPP_API_TOKEN or WHATSAPP_PHONE_NUMBER_ID not set."
            )

        clean_recipient = normalize_indian_whatsapp_number(recipient_target)

        # Format components for official Meta template request
        components = []
        if template_params:
            parameters = []
            for val in template_params.values():
                parameters.append({"type": "text", "text": str(val)[:120]})
            components.append({"type": "body", "parameters": parameters})

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": clean_recipient,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": "en"},
                "components": components,
            }
        }

        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
        }

        try:
            resp = requests.post(self.endpoint, json=payload, headers=headers, timeout=10)
            data = resp.json()

            if resp.status_code in (200, 201) and "messages" in data:
                wamid = data["messages"][0]["id"]
                return {
                    "success": True,
                    "provider": "WHATSAPP_CLOUD_API",
                    "provider_message_id": wamid,
                    "response": data,
                }
            else:
                err_msg = data.get("error", {}).get("message", f"HTTP {resp.status_code}")
                logger.error("Meta WhatsApp Cloud API Error: %s", data)
                return {
                    "success": False,
                    "provider": "WHATSAPP_CLOUD_API",
                    "error": err_msg,
                    "response": data,
                }
        except Exception as e:
            logger.error("WhatsApp API Network Exception: %s", e)
            return {
                "success": False,
                "provider": "WHATSAPP_CLOUD_API",
                "error": str(e),
                "response": {"exception": str(e)},
            }


def get_whatsapp_provider():
    """Factory: Returns active WhatsApp provider based on environment and credentials."""
    env = getattr(settings, "WHATSAPP_ENVIRONMENT", "dry_run").lower()
    has_token = bool(getattr(settings, "WHATSAPP_API_TOKEN", ""))
    has_phone_id = bool(getattr(settings, "WHATSAPP_PHONE_NUMBER_ID", ""))

    if env == "production" and has_token and has_phone_id:
        return MetaWhatsAppCloudProvider()
    return DryRunWhatsAppProvider()


# ==============================================================================
# 4. OUTBOX & TRANSACTION-AWARE NOTIFICATION QUEUING
# ==============================================================================

def queue_notification(
    event_type,
    recipient_type,
    recipient_target,
    booking=None,
    context=None,
    idempotency_key=None,
    dispatch_immediately=True,
):
    """
    Queues a notification in the auditable NotificationLog outbox.
    Guarantees:
    1. Devotee Consent Check: Respects opt-out settings on CustomerProfile.
    2. Strict Idempotency: Rejects duplicate notifications for the same event key.
    3. Devotee Privacy: Formats privacy-safe masked body without confidential Sankalpa details.
    4. Transaction Safety: Uses transaction.on_commit() so failed transactions do not send messages.
    """
    clean_target = recipient_target.strip()
    if not clean_target:
        logger.warning("Attempted to queue notification with empty recipient target.")
        return None

    # 1. Devotee Consent Verification
    if recipient_type == "CUSTOMER" and booking and booking.customer:
        profile = getattr(booking.customer, "customer_profile", None) or (booking.customer if hasattr(booking.customer, "whatsapp_opt_in") else None)
        if profile and not getattr(profile, "whatsapp_opt_in", True):
            logger.info("Devotee %s opted out of WhatsApp updates. Notification skipped.", clean_target)
            content_preview, _ = format_privacy_safe_notification(event_type, booking, context)
            opt_out_log = NotificationLog.objects.create(
                booking=booking,
                recipient_type=recipient_type,
                channel="WHATSAPP",
                provider="DRY_RUN",
                recipient_target=clean_target,
                message_type=event_type,
                content=content_preview,
                status="OPTED_OUT",
                failure_reason="Customer opted out of WhatsApp notifications.",
            )
            return opt_out_log

    # 2. Idempotency Key Generation & Anti-Duplicate Check
    ref = booking.reference_id if booking else "SYSTEM"
    if not idempotency_key:
        idempotency_key = f"{event_type}_{ref}_{clean_target.replace('+', '')}"

    existing = NotificationLog.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        logger.info(
            "Idempotency hit: Notification for key '%s' already exists (status=%s). Skipping duplicate queue.",
            idempotency_key,
            existing.status,
        )
        return existing

    # 3. Format Privacy-Safe Content & Template Params
    content_preview, template_params = format_privacy_safe_notification(event_type, booking, context)
    template_name = META_TEMPLATE_MAP.get(event_type, "divyaseva_generic_update_v1")

    # 4. Create Outbox Record
    notification = NotificationLog.objects.create(
        booking=booking,
        recipient_type=recipient_type,
        channel="WHATSAPP",
        provider="WHATSAPP_CLOUD_API" if getattr(settings, "WHATSAPP_ENVIRONMENT", "dry_run") == "production" else "DRY_RUN",
        recipient_target=clean_target,
        message_type=event_type,
        message_template=template_name,
        template_params=template_params,
        idempotency_key=idempotency_key,
        content=content_preview,
        status="QUEUED",
    )

    # 5. Transaction-Aware Dispatch
    if dispatch_immediately:
        env = getattr(settings, "WHATSAPP_ENVIRONMENT", "dry_run").lower()
        if env == "production" and transaction.get_connection().in_atomic_block:
            transaction.on_commit(lambda: dispatch_notification(notification.id))
        else:
            dispatch_notification(notification.id)
            notification.refresh_from_db()

    return notification


def dispatch_notification(notification_id):
    """
    Executes actual dispatch of a queued notification via the active provider.
    Updates delivery attempt counts, timestamps, and error reasons safely.
    Never raises exceptions that could disrupt calling business processes.
    """
    try:
        with transaction.atomic():
            notification = NotificationLog.objects.select_for_update().get(id=notification_id)
            if notification.status not in ("QUEUED", "FAILED"):
                return notification

            notification.status = "SENDING"
            notification.attempt_count += 1
            notification.save(update_fields=["status", "attempt_count"])

        # Invoke provider
        provider = get_whatsapp_provider()
        result = provider.send_message(
            recipient_target=notification.recipient_target,
            template_name=notification.message_template,
            template_params=notification.template_params,
            plain_text=notification.content,
        )

        now = timezone.now()
        with transaction.atomic():
            notification = NotificationLog.objects.select_for_update().get(id=notification_id)
            if result.get("success"):
                notification.status = "SENT"
                notification.provider = result.get("provider", notification.provider)
                notification.provider_message_id = result.get("provider_message_id", "")
                notification.sent_at = now
                notification.failure_reason = ""
                notification.response_payload = json.dumps(result.get("response", {}))
            else:
                err = result.get("error", "Unknown gateway dispatch error")
                notification.status = "FAILED"
                notification.failure_reason = err
                notification.response_payload = json.dumps(result.get("response", {}))

                # If reached max retries, mark as fallback logged and alert managers
                if notification.attempt_count >= notification.max_retries:
                    notification.status = "FALLBACK_LOGGED"
                    logger.warning(
                        "Notification %s reached max retries (%d). Logged for manual dispatch.",
                        notification.id,
                        notification.max_retries
                    )
                    # Trigger manager alert for failed notification
                    if notification.recipient_type == "CUSTOMER":
                        admin_target = getattr(settings, "ADMIN_WHATSAPP_NUMBER", "+919590714597")
                        queue_notification(
                            event_type=NotificationEvents.MANAGER_NOTIFICATION_FAILED,
                            recipient_type="ADMIN",
                            recipient_target=admin_target,
                            booking=notification.booking,
                            context={
                                "recipient_target": notification.recipient_target,
                                "failure_reason": err,
                            },
                            idempotency_key=f"MGR_NOTIF_FAIL_{notification.id}",
                            dispatch_immediately=False,
                        )

            notification.save()
            return notification

    except Exception as ex:
        logger.error("Exception during dispatch_notification(%s): %s", notification_id, ex, exc_info=True)
        try:
            NotificationLog.objects.filter(id=notification_id).update(
                status="FAILED",
                failure_reason=f"System exception: {str(ex)[:200]}"
            )
        except Exception:
            pass
        return None


# ==============================================================================
# 5. CRYPTOGRAPHIC META WEBHOOK VERIFICATION & INGESTION
# ==============================================================================

def verify_meta_webhook_signature(raw_body_bytes, signature_header):
    """
    Verifies Meta WhatsApp Webhook X-Hub-Signature-256 header.
    Format: 'sha256=<hex_digest>'
    Uses constant-time comparison to prevent timing attacks.
    """
    app_secret = getattr(settings, "WHATSAPP_APP_SECRET", "")
    if not app_secret:
        logger.warning("WHATSAPP_APP_SECRET not configured. Rejecting webhook verification.")
        return False

    if not raw_body_bytes or not signature_header or not signature_header.startswith("sha256="):
        return False

    received_sig = signature_header[7:].strip()
    if isinstance(raw_body_bytes, str):
        raw_body_bytes = raw_body_bytes.encode("utf-8")

    expected_sig = hmac.new(
        app_secret.encode("utf-8"),
        raw_body_bytes,
        hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(expected_sig, received_sig)


def process_whatsapp_delivery_webhook(payload_dict):
    """
    Ingests official Meta WhatsApp delivery receipt updates.
    Updates NotificationLog status (SENT -> DELIVERED -> READ / FAILED).
    """
    entries = payload_dict.get("entry", [])
    updated_records = []

    for entry in entries:
        changes = entry.get("changes", [])
        for change in changes:
            value = change.get("value", {})
            statuses = value.get("statuses", [])
            for status_entry in statuses:
                wamid = status_entry.get("id")
                status_val = status_entry.get("status")  # 'sent', 'delivered', 'read', 'failed'
                ts_str = status_entry.get("timestamp")
                timestamp = timezone.now()
                if ts_str:
                    try:
                        timestamp = datetime.fromtimestamp(int(ts_str), tz=timezone.utc)
                    except Exception:
                        pass

                if not wamid:
                    continue

                log_entry = NotificationLog.objects.filter(provider_message_id=wamid).first()
                if not log_entry:
                    continue

                if status_val == "delivered":
                    log_entry.status = "DELIVERED"
                    log_entry.delivered_at = timestamp
                elif status_val == "read":
                    log_entry.status = "READ"
                    log_entry.read_at = timestamp
                    if not log_entry.delivered_at:
                        log_entry.delivered_at = timestamp
                elif status_val == "failed":
                    log_entry.status = "FAILED"
                    errors = status_entry.get("errors", [])
                    err_msg = errors[0].get("message") if errors else "Meta delivery failure"
                    log_entry.failure_reason = err_msg

                log_entry.save()
                updated_records.append(log_entry)

    return updated_records


# ==============================================================================
# 6. BUSINESS EVENT DISPATCH HOOKS (Triggered by Booking / Payment / Assignment)
# ==============================================================================

def get_booking_devotee_phone(booking):
    """Safely retrieves devotee phone number across User or CustomerProfile instances."""
    if not booking or not booking.customer:
        return ""
    if hasattr(booking.customer, "customer_profile") and booking.customer.customer_profile:
        return booking.customer.customer_profile.phone_number or ""
    if hasattr(booking.customer, "phone_number"):
        return booking.customer.phone_number or ""
    return ""


def trigger_booking_confirmed_notifications(booking, payment=None):
    """
    Fires upon verified payment confirmation.
    Dispatches:
    1. Devotee: BOOKING_CONFIRMED (WhatsApp).
    2. Devotee: PAYMENT_CONFIRMATION (WhatsApp).
    3. Admin / Manager: MANAGER_PAYMENT_SUCCESS & MANAGER_NEW_BOOKING (WhatsApp).
    """
    devotee_phone = get_booking_devotee_phone(booking)
    admin_phone = getattr(settings, "ADMIN_WHATSAPP_NUMBER", "+919590714597")

    # 1. Devotee Booking Confirmed
    if devotee_phone:
        queue_notification(
            event_type=NotificationEvents.BOOKING_CONFIRMED,
            recipient_type="CUSTOMER",
            recipient_target=devotee_phone,
            booking=booking,
        )

        # 2. Devotee Payment Receipt
        payment_id = payment.razorpay_payment_id if payment else "Online Verified"
        queue_notification(
            event_type=NotificationEvents.PAYMENT_CONFIRMATION,
            recipient_type="CUSTOMER",
            recipient_target=devotee_phone,
            booking=booking,
            context={"payment_id": payment_id, "amount": f"₹{booking.total_amount}"},
        )

    # 3. Manager Alerts
    if admin_phone:
        queue_notification(
            event_type=NotificationEvents.MANAGER_NEW_BOOKING,
            recipient_type="ADMIN",
            recipient_target=admin_phone,
            booking=booking,
        )


def trigger_late_payment_exception_notifications(booking, payment=None):
    """
    Fires when late payment arrives after 15-min reservation expired and slot was lost.
    Dispatches urgent alert to Administrator & Managers.
    """
    admin_phone = getattr(settings, "ADMIN_WHATSAPP_NUMBER", "+919590714597")
    if admin_phone:
        queue_notification(
            event_type=NotificationEvents.MANAGER_LATE_PAYMENT,
            recipient_type="ADMIN",
            recipient_target=admin_phone,
            booking=booking,
            context={"status": "MANUAL_REVIEW"},
        )


def trigger_priest_assigned_notifications(assignment):
    """
    Fires when a verified priest is assigned to a Home Pooja.
    Dispatches:
    1. Devotee: PRIEST_ASSIGNED (with priest name).
    2. Priest: PRIEST_NEW_ASSIGNMENT (with service date, time, location).
    """
    booking = assignment.booking
    devotee_phone = get_booking_devotee_phone(booking)
    priest = assignment.priest

    # 1. Devotee Notification
    if devotee_phone:
        queue_notification(
            event_type=NotificationEvents.PRIEST_ASSIGNED,
            recipient_type="CUSTOMER",
            recipient_target=devotee_phone,
            booking=booking,
            context={"priest_name": priest.full_name},
            idempotency_key=f"PRIEST_ASG_{assignment.id}_DEVOTEE",
        )

    # 2. Priest Notification
    if priest.mobile:
        service_time = booking.service_time.strftime("%I:%M %p") if booking.service_time else "Morning"
        queue_notification(
            event_type=NotificationEvents.PRIEST_NEW_ASSIGNMENT,
            recipient_type="PRIEST",
            recipient_target=priest.mobile,
            booking=booking,
            context={
                "priest_name": priest.full_name,
                "service_time": service_time,
                "location_title": booking.city.name if booking.city else "Doorstep",
            },
            idempotency_key=f"PRIEST_ASG_{assignment.id}_PRIEST",
        )


def trigger_priest_reassigned_notifications(assignment, old_priest=None):
    """
    Fires when a Home Pooja is reassigned to another priest.
    Dispatches updates to devotee, new priest, and cancellation to old priest.
    """
    booking = assignment.booking
    devotee_phone = get_booking_devotee_phone(booking)
    new_priest = assignment.priest

    # Devotee Notification
    if devotee_phone:
        queue_notification(
            event_type=NotificationEvents.PRIEST_REASSIGNED,
            recipient_type="CUSTOMER",
            recipient_target=devotee_phone,
            booking=booking,
            context={"priest_name": new_priest.full_name},
            idempotency_key=f"PRIEST_REASG_{assignment.id}_DEVOTEE",
        )

    # New Priest
    if new_priest.mobile:
        service_time = booking.service_time.strftime("%I:%M %p") if booking.service_time else "Morning"
        queue_notification(
            event_type=NotificationEvents.PRIEST_NEW_ASSIGNMENT,
            recipient_type="PRIEST",
            recipient_target=new_priest.mobile,
            booking=booking,
            context={
                "priest_name": new_priest.full_name,
                "service_time": service_time,
                "location_title": booking.city.name if booking.city else "Doorstep",
            },
            idempotency_key=f"PRIEST_REASG_{assignment.id}_NEW_PRIEST",
        )

    # Old Priest Cancel Notification
    if old_priest and old_priest.mobile:
        contact_phone = getattr(settings, "DIVYASEVA_CONTACT_PHONE", "+91 95907 14597")
        queue_notification(
            event_type=NotificationEvents.PRIEST_ASSIGNMENT_CANCELLED,
            recipient_type="PRIEST",
            recipient_target=old_priest.mobile,
            booking=booking,
            context={
                "priest_name": old_priest.full_name,
                "summary": f"Assignment for booking {booking.reference_id} was reassigned.",
                "coordinator_phone": contact_phone,
            },
            idempotency_key=f"PRIEST_CANCEL_{assignment.id}_{old_priest.id}",
        )
