"""
DivyaSeva — Razorpay Payment Views & Endpoints (Phase 7).
Handles:
1. Server-side Razorpay order generation for valid bookings.
2. Synchronous Razorpay checkout signature verification.
3. Asynchronous Razorpay webhook processing with raw body verification.
4. Dedicated devotee checkout interface and administrative refund endpoint.
"""

import json
import logging
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.utils import timezone
from django.contrib import messages
from django.core.exceptions import ValidationError, PermissionDenied

from .models import Booking, Payment, Refund
from .razorpay_service import (
    create_razorpay_order_for_booking,
    verify_checkout_signature,
    process_verified_payment,
    process_webhook_payload,
    initiate_booking_refund,
    is_razorpay_live_mode,
    ReservationExpiredError,
    SignatureVerificationError,
)

logger = logging.getLogger(__name__)


# ==============================================================================
# 1. DEVOTEE CHECKOUT INTERFACE
# ==============================================================================

@login_required
def checkout_view(request, booking_id):
    """
    Dedicated devotee checkout interface integrating Razorpay Checkout Modal.
    Displays:
    - Booking reference and service overview.
    - Total verified payable amount.
    - 15-minute countdown timer.
    - Razorpay payment modal launcher.
    - Security notice (zero client-side pricing trust).
    """
    booking = get_object_or_404(
        Booking.objects.select_related(
            "city",
            "customer",
            "temple_detail__temple_seva__temple",
            "home_pooja_detail__home_pooja"
        ).prefetch_related("devotees"),
        booking_id=booking_id
    )

    # Ownership Guard
    if booking.customer and booking.customer != request.user and not request.user.is_staff:
        raise PermissionDenied("Access Denied: You do not have permission to access another customer's checkout.")

    # If already paid, redirect to dashboard confirmation
    if booking.payment_status == "PAID":
        messages.info(request, f"Booking {booking.reference_id} is already paid and confirmed.")
        return redirect("booking_detail", booking_id=booking.booking_id)

    # Calculate remaining reservation time
    now = timezone.now()
    remaining_seconds = 0
    is_expired = False
    if booking.reservation_expires_at:
        diff = (booking.reservation_expires_at - now).total_seconds()
        remaining_seconds = max(0, int(diff))
        if remaining_seconds == 0 and booking.fulfilment_status == "PENDING_PAYMENT":
            is_expired = True

    # Pre-generate or fetch active order
    order_data = None
    order_error = None
    if not is_expired:
        try:
            order_data = create_razorpay_order_for_booking(booking, request.user)
        except Exception as e:
            order_error = str(e)
            logger.error("Error creating Razorpay order for booking %s: %s", booking.reference_id, e)

    return render(
        request,
        "booking/checkout.html",
        {
            "booking": booking,
            "order_data": order_data,
            "order_error": order_error,
            "remaining_seconds": remaining_seconds,
            "is_expired": is_expired,
            "is_live_razorpay": is_razorpay_live_mode(),
        }
    )


# ==============================================================================
# 2. CREATE RAZORPAY ORDER API
# ==============================================================================

@login_required
def api_create_order(request, booking_id):
    """
    JSON API to generate or retrieve a server-side Razorpay Order.
    POST /api/payments/create-order/<uuid:booking_id>/
    """
    if request.method != "POST":
        return JsonResponse({"success": False, "error": "Method not allowed. Use POST."}, status=405)

    booking = get_object_or_404(Booking, booking_id=booking_id)

    try:
        order_data = create_razorpay_order_for_booking(booking, request.user)
        return JsonResponse({"success": True, "order": order_data})
    except PermissionDenied as pe:
        return JsonResponse({"success": False, "error": str(pe)}, status=403)
    except ReservationExpiredError as re:
        return JsonResponse({"success": False, "error": str(re), "code": "RESERVATION_EXPIRED"}, status=410)
    except ValidationError as ve:
        return JsonResponse({"success": False, "error": str(ve)}, status=400)
    except Exception as ex:
        logger.exception("Unexpected error in api_create_order: %s", ex)
        return JsonResponse({"success": False, "error": "Unable to initialize payment gateway order."}, status=500)


# ==============================================================================
# 3. CHECKOUT SIGNATURE VERIFICATION API
# ==============================================================================

@login_required
def api_verify_checkout(request):
    """
    JSON API for Razorpay Standard Checkout modal verification.
    POST /api/payments/verify/
    Payload: { "razorpay_order_id": "...", "razorpay_payment_id": "...", "razorpay_signature": "..." }
    """
    if request.method != "POST":
        return JsonResponse({"success": False, "error": "Method not allowed. Use POST."}, status=405)

    try:
        data = json.loads(request.body.decode("utf-8")) if request.body else request.POST
    except json.JSONDecodeError:
        data = request.POST

    order_id = data.get("razorpay_order_id")
    payment_id = data.get("razorpay_payment_id")
    signature = data.get("razorpay_signature")

    if not order_id or not payment_id or not signature:
        return JsonResponse(
            {"success": False, "error": "Missing required signature verification fields."},
            status=400
        )

    # 1. Ownership & Order Integrity Guard (never trust client-supplied amounts or foreign order IDs)
    payment = Payment.objects.filter(razorpay_order_id=order_id).select_related("booking").first()
    if not payment:
        return JsonResponse({"success": False, "error": "No payment record matches the provided order reference."}, status=404)

    if not payment.booking.customer or payment.booking.customer_id != request.user.id:
        logger.warning(
            "Cross-customer checkout verification attempt by user '%s' on order '%s' (booking %s).",
            request.user.username, order_id, payment.booking.reference_id
        )
        return JsonResponse(
            {"success": False, "error": "Access Denied: You do not own this booking payment."},
            status=403
        )

    if Payment.objects.filter(razorpay_payment_id=payment_id).exclude(id=payment.id).exists():
        logger.warning("Duplicate payment_id '%s' reuse attempted against order '%s'.", payment_id, order_id)
        return JsonResponse(
            {"success": False, "error": "Gateway payment ID is already associated with another booking."},
            status=400
        )

    # 2. Cryptographic HMAC-SHA256 Signature Verification
    try:
        is_valid = verify_checkout_signature(order_id, payment_id, signature)
    except SignatureVerificationError as sve:
        return JsonResponse({"success": False, "error": str(sve)}, status=500)

    if not is_valid:
        logger.warning("Invalid Razorpay Checkout signature for order %s, payment %s", order_id, payment_id)
        return JsonResponse(
            {"success": False, "error": "Cryptographic signature verification failed. Tampering rejected."},
            status=400
        )

    # 3. Process Settlement & Transition Booking (server-side verified)
    try:
        result = process_verified_payment(
            razorpay_order_id=order_id,
            razorpay_payment_id=payment_id,
            razorpay_signature=signature,
            user=request.user,
        )
        booking = result["booking"]
        return JsonResponse({
            "success": result["success"],
            "status": result["status"],
            "message": result.get("message", "Payment processed successfully."),
            "booking_reference": booking.reference_id,
            "redirect_url": f"/dashboard/booking/{booking.booking_id}/",
        })
    except PermissionDenied as pe:
        return JsonResponse({"success": False, "error": str(pe)}, status=403)
    except ValidationError as ve:
        return JsonResponse({"success": False, "error": str(ve)}, status=400)
    except Exception as ex:
        logger.exception("Error processing verified payment: %s", ex)
        return JsonResponse({"success": False, "error": "Payment processing encountered an internal error."}, status=500)


# ==============================================================================
# 4. ASYNCHRONOUS WEBHOOK ENDPOINT
# ==============================================================================

@csrf_exempt
def api_razorpay_webhook(request):
    """
    Asynchronous server-to-server webhook handler from Razorpay servers.
    POST /api/payments/webhook/
    Headers: X-Razorpay-Signature
    """
    if request.method != "POST":
        return HttpResponseBadRequest("Only POST method allowed.")

    signature_header = request.headers.get("X-Razorpay-Signature") or request.META.get("HTTP_X_RAZORPAY_SIGNATURE")
    if not signature_header:
        logger.warning("Razorpay webhook received without X-Razorpay-Signature header.")
        return HttpResponseBadRequest("Missing X-Razorpay-Signature header.")

    try:
        result = process_webhook_payload(request.body, signature_header)
        return JsonResponse({"status": "ok", "result": result}, status=200)
    except SignatureVerificationError as sve:
        logger.warning("Razorpay webhook signature verification failed: %s", sve)
        return HttpResponseForbidden("Invalid webhook signature.")
    except ValidationError as ve:
        logger.error("Razorpay webhook validation error: %s", ve)
        return HttpResponseBadRequest(str(ve))
    except Exception as ex:
        logger.exception("Unexpected error in api_razorpay_webhook: %s", ex)
        return JsonResponse({"status": "error", "message": str(ex)}, status=500)


# ==============================================================================
# 5. ADMINISTRATIVE REFUND ACTION
# ==============================================================================

@login_required
def admin_refund_booking_action(request, booking_id):
    """
    Administrative action to initiate a controlled commercial refund.
    Restricted strictly to authorized superusers (staff Managers cannot initiate refunds).
    POST /portal/admin/bookings/<uuid:booking_id>/refund/
    """
    if not request.user.is_superuser:
        logger.warning(
            "Unauthorized refund access attempt by user '%s' (is_staff=%s, is_superuser=%s) for booking %s.",
            request.user.username, request.user.is_staff, request.user.is_superuser, booking_id
        )
        raise PermissionDenied("Access Denied: Only authorized superusers may initiate commercial refunds.")

    booking = get_object_or_404(Booking, booking_id=booking_id)

    if request.method == "POST":
        reason = request.POST.get("reason", "").strip()
        amount_str = request.POST.get("amount", "").strip()
        amount = None
        if amount_str:
            from decimal import Decimal, InvalidOperation
            try:
                amount = Decimal(amount_str)
            except InvalidOperation:
                messages.error(request, "Invalid refund amount format.")
                return redirect("admin_portal_dashboard")

        try:
            refund = initiate_booking_refund(
                booking=booking,
                amount=amount,
                reason=reason or "Administrative cancellation/refund",
                processed_by=request.user
            )
            messages.success(
                request,
                f"Refund of ₹{refund.amount} initiated successfully (Ref: {refund.razorpay_refund_id})."
            )
        except Exception as e:
            messages.error(request, f"Refund failed: {e}")

    return redirect("admin_portal_dashboard")
