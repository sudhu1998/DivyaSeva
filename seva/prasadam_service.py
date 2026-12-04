"""
DivyaSeva — Sacred Prasadam Logistics & Fulfilment Service (Phase 9).
Manages physical prasadam preparation, sacred packaging, courier dispatch,
tracking coordination, delivery confirmation, and exceptions for Temple Sevas.
"""

from django.utils import timezone
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import (
    Booking,
    PrasadamDispatch,
    OperationalAuditLog,
)
from .notification_service import (
    NotificationEvents,
    queue_notification,
    get_booking_devotee_phone,
)


def get_or_create_prasadam_dispatch(booking, manager_user=None):
    """
    Creates or retrieves the PrasadamDispatch record for a booking.
    Only valid if booking includes prasadam (booking.has_prasadam is True).
    Snapshots delivery recipient details immutably.
    """
    if not booking:
        raise ValidationError("Booking is required.")

    if not booking.has_prasadam:
        raise ValidationError(
            f"Booking {booking.reference_id} does not include prasadam delivery. "
            "Physical prasadam dispatch is only applicable to Temple Sevas with prasadam option enabled."
        )

    if hasattr(booking, "prasadam_dispatch") and booking.prasadam_dispatch:
        return booking.prasadam_dispatch

    with transaction.atomic():
        recipient_name = booking.full_name
        delivery_address = booking.address
        city_name = booking.city.name if booking.city else "Karnataka"
        locality = ""
        pincode = "570001" if (booking.city and booking.city.code == "MYS") else "560001"

        if hasattr(booking, "temple_detail") and booking.temple_detail:
            td = booking.temple_detail
            if td.primary_devotee_name:
                recipient_name = td.primary_devotee_name
            if td.delivery_address:
                delivery_address = td.delivery_address

        # Check customer profile for locality / pincode if available
        if booking.customer and hasattr(booking.customer, "customer_profile"):
            prof = booking.customer.customer_profile
            prof_pincode = getattr(prof, "pincode", None)
            if prof_pincode:
                pincode = prof_pincode
            prof_locality = getattr(prof, "locality", None)
            if prof_locality:
                locality = prof_locality

        dispatch = PrasadamDispatch.objects.create(
            booking=booking,
            recipient_name=recipient_name,
            mobile_number=booking.mobile,
            delivery_address=delivery_address,
            city=city_name,
            locality=locality,
            pincode=pincode,
            preparation_status="NOT_STARTED",
            packing_status="PENDING",
            dispatch_status="REQUESTED",
            manager_responsible=manager_user,
        )

        OperationalAuditLog.objects.create(
            actor=manager_user,
            action_type="PRASADAM_PREPARATION_UPDATE",
            entity_type="PrasadamDispatch",
            entity_id=str(dispatch.id),
            summary=f"Prasadam dispatch record created for {booking.reference_id}",
            details={
                "booking_ref": booking.reference_id,
                "recipient": recipient_name,
                "city": city_name,
            },
        )

    return dispatch


VALID_DISPATCH_TRANSITIONS = {
    "NOT_REQUESTED": set(),
    "REQUESTED": {"PREPARING", "PACKED", "CANCELLED"},
    "PREPARING": {"PREPARING", "PACKED", "CANCELLED"},
    "PACKED": {"PACKED", "DISPATCHED", "CANCELLED"},
    "DISPATCHED": {"DISPATCHED", "DELIVERED", "DELIVERY_FAILED", "RETURNED"},
    "DELIVERY_FAILED": {"DISPATCHED", "DELIVERED", "RETURNED", "CANCELLED"},
    "RETURNED": {"DISPATCHED", "CANCELLED"},
    "DELIVERED": set(),
    "CANCELLED": set(),
}


def validate_dispatch_transition(current_status, target_status):
    """Validates state transitions for physical PrasadamDispatch records."""
    allowed = VALID_DISPATCH_TRANSITIONS.get(current_status, set())
    if target_status not in allowed:
        raise ValidationError(
            f"Invalid prasadam status transition from '{current_status}' to '{target_status}'."
        )


def update_preparation_status(dispatch_id, preparation_status, packing_status="PENDING", manager_user=None, notes=""):
    """
    Updates prasadam preparation and packing stages.
    When marked PACKED, sends customer notification.
    """
    dispatch = PrasadamDispatch.objects.select_related("booking", "booking__customer").get(id=dispatch_id)

    # Determine target dispatch status
    if preparation_status == "PACKED" or packing_status in ("PACKED", "SEALED"):
        target_status = "PACKED"
        action = "PRASADAM_PACKED"
        summary = f"Prasadam packed and sealed for {dispatch.booking.reference_id}"
    else:
        target_status = "PREPARING"
        action = "PRASADAM_PREPARATION_UPDATE"
        summary = f"Prasadam preparation updated to '{preparation_status}' for {dispatch.booking.reference_id}"

    validate_dispatch_transition(dispatch.dispatch_status, target_status)

    with transaction.atomic():
        dispatch.preparation_status = preparation_status
        dispatch.packing_status = packing_status
        dispatch.dispatch_status = target_status
        if manager_user:
            dispatch.manager_responsible = manager_user

        if notes:
            dispatch.operational_notes += f"\n[{timezone.now().strftime('%Y-%m-%d %H:%M')}] {notes}"

        dispatch.save()

        OperationalAuditLog.objects.create(
            actor=manager_user,
            action_type=action,
            entity_type="PrasadamDispatch",
            entity_id=str(dispatch.id),
            summary=summary,
            details={
                "booking_ref": dispatch.booking.reference_id,
                "preparation_status": preparation_status,
                "packing_status": packing_status,
                "notes": notes,
            },
        )

        # Notify devotee customer if packed
        if dispatch.dispatch_status == "PACKED":
            customer_phone = get_booking_devotee_phone(dispatch.booking)
            if customer_phone:
                queue_notification(
                    event_type=NotificationEvents.PRASADAM_PACKED,
                    recipient_type="CUSTOMER",
                    recipient_target=customer_phone,
                    booking=dispatch.booking,
                    context={},
                )

    return dispatch


def dispatch_prasadam(dispatch_id, courier_partner, tracking_reference, tracking_url="", expected_delivery_date=None, manager_user=None, notes=""):
    """
    Records physical dispatch with courier partner.
    Requires parcel to be PACKED (or re-dispatched after DELIVERY_FAILED/RETURNED) or updated while DISPATCHED.
    Triggers PRASADAM_DISPATCHED (or PRASADAM_TRACKING_UPDATED if already dispatched).
    """
    if not courier_partner:
        raise ValidationError("Courier partner selection is required.")
    if not tracking_reference:
        raise ValidationError("Tracking reference / consignment number is required.")

    dispatch = PrasadamDispatch.objects.select_related("booking", "booking__customer").get(id=dispatch_id)
    validate_dispatch_transition(dispatch.dispatch_status, "DISPATCHED")

    is_tracking_update = (dispatch.dispatch_status == "DISPATCHED" and bool(dispatch.tracking_reference))

    with transaction.atomic():
        dispatch.courier_partner = courier_partner
        dispatch.tracking_reference = tracking_reference
        dispatch.tracking_url = tracking_url
        if not dispatch.dispatch_date:
            dispatch.dispatch_date = timezone.now().date()
        dispatch.expected_delivery_date = expected_delivery_date
        dispatch.dispatch_status = "DISPATCHED"
        if manager_user:
            dispatch.manager_responsible = manager_user

        if notes:
            label = "Tracking Update" if is_tracking_update else "Dispatch Note"
            dispatch.operational_notes += f"\n[{timezone.now().strftime('%Y-%m-%d %H:%M')}] {label}: {notes}"

        dispatch.save()

        action_type = "PRASADAM_TRACKING_UPDATED" if is_tracking_update else "PRASADAM_DISPATCHED"
        OperationalAuditLog.objects.create(
            actor=manager_user,
            action_type=action_type,
            entity_type="PrasadamDispatch",
            entity_id=str(dispatch.id),
            summary=(
                f"Prasadam tracking updated to {courier_partner} ({tracking_reference}) for {dispatch.booking.reference_id}"
                if is_tracking_update else
                f"Prasadam dispatched via {courier_partner} ({tracking_reference}) for {dispatch.booking.reference_id}"
            ),
            details={
                "booking_ref": dispatch.booking.reference_id,
                "courier_partner": courier_partner,
                "tracking_reference": tracking_reference,
                "expected_delivery": str(expected_delivery_date) if expected_delivery_date else None,
            },
        )

        # Notify devotee customer via WhatsApp
        customer_phone = get_booking_devotee_phone(dispatch.booking)
        if customer_phone:
            courier_display = dict(PrasadamDispatch.COURIER_PARTNER_CHOICES).get(courier_partner, courier_partner)
            notif_event = NotificationEvents.PRASADAM_TRACKING_UPDATED if is_tracking_update else NotificationEvents.PRASADAM_DISPATCHED
            clean_phone = customer_phone.replace("+", "").strip()
            idem_key = f"{notif_event}_{dispatch.booking.reference_id}_{tracking_reference}_{clean_phone}"
            queue_notification(
                event_type=notif_event,
                recipient_type="CUSTOMER",
                recipient_target=customer_phone,
                booking=dispatch.booking,
                context={
                    "courier_name": courier_display,
                    "tracking_reference": tracking_reference,
                },
                idempotency_key=idem_key,
            )

    return dispatch


def mark_prasadam_delivered(dispatch_id, manager_user=None, delivery_date=None, notes=""):
    """
    Confirms physical delivery of prasadam to devotee.
    Strictly forbids marking delivered prior to dispatch or duplicating confirmation.
    Triggers PRASADAM_DELIVERED notification and checks master booking completion.
    """
    dispatch = PrasadamDispatch.objects.select_related("booking", "booking__customer").get(id=dispatch_id)

    if dispatch.is_delivered or dispatch.dispatch_status == "DELIVERED":
        raise ValidationError("Prasadam delivery has already been confirmed for this booking.")

    validate_dispatch_transition(dispatch.dispatch_status, "DELIVERED")

    with transaction.atomic():
        dispatch.is_delivered = True
        dispatch.dispatch_status = "DELIVERED"
        dispatch.delivery_date = delivery_date or timezone.now().date()
        dispatch.delivered_confirmed_at = timezone.now()
        dispatch.delivered_confirmed_by = manager_user

        if notes:
            dispatch.operational_notes += f"\n[{timezone.now().strftime('%Y-%m-%d %H:%M')}] Delivery Note: {notes}"

        dispatch.save()

        # Check if booking can be marked COMPLETED
        booking = dispatch.booking
        if booking.ritual_status == "COMPLETED":
            booking.fulfilment_status = "COMPLETED"
            booking.save(update_fields=["fulfilment_status"])

        OperationalAuditLog.objects.create(
            actor=manager_user,
            action_type="PRASADAM_DELIVERED",
            entity_type="PrasadamDispatch",
            entity_id=str(dispatch.id),
            summary=f"Prasadam confirmed DELIVERED for {dispatch.booking.reference_id}",
            details={
                "booking_ref": dispatch.booking.reference_id,
                "delivered_at": str(dispatch.delivered_confirmed_at),
                "notes": notes,
            },
        )

        # Notify devotee customer via WhatsApp
        customer_phone = get_booking_devotee_phone(dispatch.booking)
        if customer_phone:
            queue_notification(
                event_type=NotificationEvents.PRASADAM_DELIVERED,
                recipient_type="CUSTOMER",
                recipient_target=customer_phone,
                booking=dispatch.booking,
                context={},
            )

    return dispatch


def record_delivery_exception(dispatch_id, manager_user=None, reason=""):
    """
    Records courier delivery failure or exception and notifies devotee.
    """
    dispatch = PrasadamDispatch.objects.select_related("booking", "booking__customer").get(id=dispatch_id)
    validate_dispatch_transition(dispatch.dispatch_status, "DELIVERY_FAILED")

    with transaction.atomic():
        dispatch.dispatch_status = "DELIVERY_FAILED"
        if reason:
            dispatch.operational_notes += f"\n[{timezone.now().strftime('%Y-%m-%d %H:%M')}] EXCEPTION: {reason}"
        dispatch.save()

        OperationalAuditLog.objects.create(
            actor=manager_user,
            action_type="PRASADAM_EXCEPTION",
            entity_type="PrasadamDispatch",
            entity_id=str(dispatch.id),
            summary=f"Prasadam delivery exception logged for {dispatch.booking.reference_id}: {reason}",
            details={
                "booking_ref": dispatch.booking.reference_id,
                "reason": reason,
            },
        )

        customer_phone = get_booking_devotee_phone(dispatch.booking)
        if customer_phone:
            queue_notification(
                event_type=NotificationEvents.PRASADAM_DELIVERY_EXCEPTION,
                recipient_type="CUSTOMER",
                recipient_target=customer_phone,
                booking=dispatch.booking,
                context={"reason": reason or "Courier attempt unsuccessful"},
            )

    return dispatch


def mark_prasadam_returned(dispatch_id, manager_user=None, reason=""):
    """Records prasadam parcel returned to operations centre."""
    dispatch = PrasadamDispatch.objects.select_related("booking").get(id=dispatch_id)
    validate_dispatch_transition(dispatch.dispatch_status, "RETURNED")

    with transaction.atomic():
        dispatch.dispatch_status = "RETURNED"
        if reason:
            dispatch.operational_notes += f"\n[{timezone.now().strftime('%Y-%m-%d %H:%M')}] RETURNED: {reason}"
        dispatch.save()

        OperationalAuditLog.objects.create(
            actor=manager_user,
            action_type="PRASADAM_RETURNED",
            entity_type="PrasadamDispatch",
            entity_id=str(dispatch.id),
            summary=f"Prasadam parcel returned for {dispatch.booking.reference_id}: {reason}",
            details={"booking_ref": dispatch.booking.reference_id, "reason": reason},
        )

    return dispatch


def cancel_prasadam_dispatch(dispatch_id, manager_user=None, reason=""):
    """Cancels pending prasadam dispatch prior to delivery."""
    dispatch = PrasadamDispatch.objects.select_related("booking").get(id=dispatch_id)
    validate_dispatch_transition(dispatch.dispatch_status, "CANCELLED")

    with transaction.atomic():
        dispatch.dispatch_status = "CANCELLED"
        if reason:
            dispatch.operational_notes += f"\n[{timezone.now().strftime('%Y-%m-%d %H:%M')}] CANCELLED: {reason}"
        dispatch.save()

        OperationalAuditLog.objects.create(
            actor=manager_user,
            action_type="PRASADAM_CANCELLED",
            entity_type="PrasadamDispatch",
            entity_id=str(dispatch.id),
            summary=f"Prasadam dispatch cancelled for {dispatch.booking.reference_id}: {reason}",
            details={"booking_ref": dispatch.booking.reference_id, "reason": reason},
        )

    return dispatch
