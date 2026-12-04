"""
DivyaSeva — Home Pooja Priest Assignment & Operations Service (Phase 6).
Handles conflict-free priest dispatch, transactional state transitions,
payment eligibility checks, acceptance/rejection workflows, and operational audit logging.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from django.core.exceptions import ValidationError, PermissionDenied

from .models import (
    Booking,
    Priest,
    PriestAvailability,
    BookingAssignment,
    OperationalAuditLog,
    ServicePriceAuditLog,
)


def log_operational_event(actor, action_type, entity_type, entity_id, summary, details=None):
    """Utility to persist immutable operational audit logs."""
    return OperationalAuditLog.objects.create(
        actor=actor,
        action_type=action_type,
        entity_type=entity_type,
        entity_id=str(entity_id),
        summary=summary,
        details=details or {},
    )


def record_service_price_change(service_type, service_obj, old_price, new_price, actor, reason=""):
    """
    Records an immutable ServicePriceAuditLog + OperationalAuditLog whenever a catalogue price changes.
    Never modifies historical Booking financial snapshots.
    """
    old_dec = Decimal(str(old_price))
    new_dec = Decimal(str(new_price))
    if old_dec == new_dec:
        return None

    temple = getattr(service_obj, "temple", None) if service_type == "TEMPLE_SEVA" else None
    audit = ServicePriceAuditLog.objects.create(
        service_type=service_type,
        service_id=service_obj.id,
        service_title=service_obj.title,
        temple=temple,
        old_price=old_dec,
        new_price=new_dec,
        changed_by=actor,
        reason_notes=(reason or "").strip(),
    )
    log_operational_event(
        actor=actor,
        action_type="PRICE_UPDATED",
        entity_type="TempleSeva" if service_type == "TEMPLE_SEVA" else "HomePooja",
        entity_id=service_obj.id,
        summary=f"Price updated for {service_obj.title}: ₹{old_dec} -> ₹{new_dec}",
        details={
            "service_type": service_type,
            "old_price": str(old_dec),
            "new_price": str(new_dec),
            "reason": (reason or "").strip(),
        },
    )
    return audit


def assign_priest_to_booking(
    booking,
    priest,
    assigned_by=None,
    notes="",
    force_unpaid_override=False,
    override_reason=""
):
    """
    Assigns an eligible Vedic priest to a Home Pooja booking.
    Enforces:
    1. Division B eligibility (Home Poojas only).
    2. Payment eligibility: Booking must have payment_status == 'PAID'
       (or staff explicit operational override with documented reason).
    3. Row-level concurrency locks on Booking and Priest.
    4. Conflict check: priest must not have an overlapping active assignment.
    5. Double-assignment prevention: booking cannot have multiple active assignments.
    """
    if booking.division != "HOME_POOJA":
        raise ValidationError(
            f"Only Division B (Home Pooja) bookings can be assigned to priests. "
            f"Booking {booking.reference_id} is {booking.get_division_display()}."
        )

    # 1. Payment Eligibility Protection (Section 7)
    if booking.payment_status != "PAID" and not force_unpaid_override:
        raise ValidationError(
            f"Payment Eligibility Guard: Booking {booking.reference_id} has payment status '{booking.payment_status}'. "
            "Real-world operational priest assignments mandate verified payment (Phase 7)."
        )

    if force_unpaid_override and not override_reason.strip():
        raise ValidationError("An explicit audit reason is required for administrative payment override.")

    with transaction.atomic():
        # Lock booking row
        locked_booking = Booking.objects.select_for_update().get(id=booking.id)

        # 2. Check existing active assignment
        active_assignment = locked_booking.assignments.filter(
            is_active=True,
            status__in=["ASSIGNED", "ACCEPTED", "SCHEDULED", "IN_PROGRESS"]
        ).first()

        if active_assignment:
            raise ValidationError(
                f"Booking {locked_booking.reference_id} is already actively assigned to "
                f"Pandit {active_assignment.priest.full_name} [{active_assignment.get_status_display()}]. "
                "Please cancel or reassign the existing dispatch first."
            )

        # 3. Lock priest row and verify qualification
        locked_priest = Priest.objects.select_for_update().get(id=priest.id)
        if not locked_priest.is_active or locked_priest.status not in ("ACTIVE", "VERIFIED"):
            raise ValidationError(
                f"Pandit {locked_priest.full_name} is currently {locked_priest.get_status_display()} and cannot accept new assignments."
            )

        # 4. Check city / locality coverage
        if locked_booking.city:
            covers_city = (
                locked_priest.city == locked_booking.city
                or locked_priest.service_areas.filter(city=locked_booking.city).exists()
            )
            if not covers_city:
                raise ValidationError(
                    f"Pandit {locked_priest.full_name} does not cover service areas in {locked_booking.city.name}."
                )

        # 5. Conflict Check: Overlapping active assignments for this priest on service_date
        if locked_booking.service_date:
            priest_active_assignments = BookingAssignment.objects.filter(
                priest=locked_priest,
                is_active=True,
                status__in=["ASSIGNED", "ACCEPTED", "SCHEDULED", "IN_PROGRESS"],
                booking__service_date=locked_booking.service_date
            ).select_related("booking")

            # Check time overlap if service_time is set
            if locked_booking.service_time:
                booking_start = locked_booking.service_time
                # Estimate 2-hour buffer for standard home rituals
                for existing in priest_active_assignments:
                    if existing.booking.service_time:
                        # Compare time proximity (within 2 hours)
                        t1 = datetime.combine(locked_booking.service_date, booking_start)
                        t2 = datetime.combine(existing.booking.service_date, existing.booking.service_time)
                        if abs((t1 - t2).total_seconds()) < 7200:  # 2 hours
                            raise ValidationError(
                                f"Schedule Conflict: Pandit {locked_priest.full_name} already has an active assignment "
                                f"({existing.booking.reference_id}) at {existing.booking.service_time.strftime('%H:%M')} on {locked_booking.service_date}."
                            )

        # 6. Deactivate any previous inactive/rejected assignments for this booking
        locked_booking.assignments.filter(is_active=True).update(is_active=False)

        # 7. Create new Assignment
        assignment = BookingAssignment.objects.create(
            booking=locked_booking,
            priest=locked_priest,
            assigned_by=assigned_by,
            status="ASSIGNED",
            is_active=True,
            notes=notes.strip()
        )

        # Update booking fulfilment state
        locked_booking.fulfilment_status = "ASSIGNED"
        locked_booking.save(update_fields=["fulfilment_status", "updated_at"])

        # 8. Immutable Audit Trail
        summary = (
            f"Assigned booking {locked_booking.reference_id} to Pandit {locked_priest.full_name}"
        )
        if force_unpaid_override:
            summary += f" [ADMIN OVERRIDE: {override_reason.strip()}]"

        log_operational_event(
            actor=assigned_by,
            action_type="ADMIN_OVERRIDE" if force_unpaid_override else "ASSIGNMENT_CREATED",
            entity_type="BookingAssignment",
            entity_id=assignment.id,
            summary=summary,
            details={
                "booking_id": str(locked_booking.booking_id),
                "reference_id": locked_booking.reference_id,
                "priest_id": locked_priest.id,
                "priest_name": locked_priest.full_name,
                "service_date": locked_booking.service_date.isoformat() if locked_booking.service_date else None,
                "payment_status": locked_booking.payment_status,
                "forced_override": force_unpaid_override,
            }
        )

        # Phase 8: Trigger Priest Assignment Notifications (Devotee & Priest WhatsApp)
        try:
            from .notification_service import trigger_priest_assigned_notifications
            trigger_priest_assigned_notifications(assignment)
        except Exception as notif_err:
            import logging
            logging.getLogger(__name__).error("Failed to trigger priest assigned notification: %s", notif_err)

        return assignment


def priest_accept_assignment(assignment, user):
    """
    Priest accepts an assigned Home Pooja.
    Transitions assignment to ACCEPTED and booking to SCHEDULED.
    """
    with transaction.atomic():
        a = BookingAssignment.objects.select_for_update().select_related("priest", "booking").get(id=assignment.id)

        # Authorization: Must be the assigned priest (or staff)
        if a.priest.user and a.priest.user != user and not user.is_staff:
            raise PermissionDenied("You are not authorized to accept this assignment.")

        if a.status != "ASSIGNED":
            raise ValidationError(f"Assignment cannot be accepted from current status '{a.get_status_display()}'.")

        a.status = "ACCEPTED"
        a.responded_at = timezone.now()
        a.save(update_fields=["status", "responded_at", "updated_at"])

        b = a.booking
        b.fulfilment_status = "SCHEDULED"
        b.save(update_fields=["fulfilment_status", "updated_at"])

        log_operational_event(
            actor=user,
            action_type="ASSIGNMENT_ACCEPTED",
            entity_type="BookingAssignment",
            entity_id=a.id,
            summary=f"Pandit {a.priest.full_name} accepted assignment for {b.reference_id}",
            details={"booking_reference": b.reference_id}
        )
        return True


def priest_reject_assignment(assignment, user, rejection_reason):
    """
    Priest declines an assigned Home Pooja with a mandatory reason.
    Transitions assignment to REJECTED, sets is_active=False,
    and returns booking to CONFIRMED / REASSIGNMENT_REQUIRED without data loss.
    """
    if not rejection_reason or not rejection_reason.strip():
        raise ValidationError("A valid operational reason is required to reject an assignment.")

    with transaction.atomic():
        a = BookingAssignment.objects.select_for_update().select_related("priest", "booking").get(id=assignment.id)

        # Authorization: Must be the assigned priest (or staff)
        if a.priest.user and a.priest.user != user and not user.is_staff:
            raise PermissionDenied("You are not authorized to reject this assignment.")

        if a.status not in ("ASSIGNED", "ACCEPTED"):
            raise ValidationError(f"Assignment cannot be rejected from status '{a.get_status_display()}'.")

        a.status = "REJECTED"
        a.rejection_reason = rejection_reason.strip()
        a.responded_at = timezone.now()
        a.is_active = False
        a.save(update_fields=["status", "rejection_reason", "responded_at", "is_active", "updated_at"])

        b = a.booking
        # Booking remains active and needs reassignment
        b.fulfilment_status = "CONFIRMED"
        b.save(update_fields=["fulfilment_status", "updated_at"])

        log_operational_event(
            actor=user,
            action_type="ASSIGNMENT_REJECTED",
            entity_type="BookingAssignment",
            entity_id=a.id,
            summary=f"Pandit {a.priest.full_name} declined assignment for {b.reference_id}: {rejection_reason.strip()}",
            details={
                "booking_reference": b.reference_id,
                "rejection_reason": rejection_reason.strip()
            }
        )
        return True


def update_assignment_progress(assignment, user, new_status, notes=""):
    """
    Updates the operational progress of an ongoing assignment (e.g., IN_PROGRESS, COMPLETED).
    """
    valid_transitions = {
        "ACCEPTED": ["SCHEDULED", "IN_PROGRESS"],
        "SCHEDULED": ["IN_PROGRESS", "COMPLETED"],
        "IN_PROGRESS": ["COMPLETED"],
    }

    with transaction.atomic():
        a = BookingAssignment.objects.select_for_update().select_related("priest", "booking").get(id=assignment.id)

        if a.priest.user and a.priest.user != user and not user.is_staff:
            raise PermissionDenied("You are not authorized to update this assignment.")

        allowed_next = valid_transitions.get(a.status, [])
        if new_status not in allowed_next:
            raise ValidationError(
                f"Invalid status transition from '{a.get_status_display()}' to '{new_status}'."
            )

        a.status = new_status
        if notes.strip():
            a.notes = (a.notes + "\n" if a.notes else "") + f"[{new_status}]: {notes.strip()}"

        if new_status == "COMPLETED":
            now = timezone.now()
            a.completed_at = now
            b = a.booking
            if b.fulfilment_status in ("CANCELLED", "EXPIRED", "PENDING_PAYMENT"):
                raise ValidationError(f"Cannot complete assignment for booking in status '{b.fulfilment_status}'.")
            b.ritual_status = "COMPLETED"
            b.ritual_completed_at = now
            b.ritual_completed_by = user
            if notes.strip():
                b.ritual_notes = notes.strip()
            # Only complete overall fulfilment if no prasadam dispatch is pending
            if not b.has_prasadam or (hasattr(b, "prasadam_dispatch") and b.prasadam_dispatch.is_delivered):
                b.fulfilment_status = "COMPLETED"
            else:
                b.fulfilment_status = "IN_PROGRESS"
            b.save(update_fields=["ritual_status", "ritual_completed_at", "ritual_completed_by", "ritual_notes", "fulfilment_status", "updated_at"])
            action_type = "SERVICE_COMPLETED"
            summary = f"Pandit {a.priest.full_name} completed ritual for {a.booking.reference_id}"
        else:
            if new_status == "IN_PROGRESS":
                a.booking.fulfilment_status = "IN_PROGRESS"
                a.booking.ritual_status = "IN_PROGRESS"
                a.booking.save(update_fields=["fulfilment_status", "ritual_status", "updated_at"])
            action_type = "SERVICE_PROGRESS"
            summary = f"Assignment for {a.booking.reference_id} updated to {new_status}"

        a.save()

        log_operational_event(
            actor=user,
            action_type=action_type,
            entity_type="BookingAssignment",
            entity_id=a.id,
            summary=summary,
            details={"status": new_status, "notes": notes.strip()}
        )
        return True
