"""
DivyaSeva — 15-Minute Reservation Engine & Quota Management (Phase 5).
Handles transactional reservation locks, quota increments/decrements,
and automatic expiration for Temple Sevas (Division A) and Home Poojas (Division B).
"""

from decimal import Decimal
from datetime import timedelta
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.core.exceptions import ValidationError, PermissionDenied

from .models import (
    Booking,
    BookingAssignment,
    OperationalAuditLog,
    TempleSeva,
    TempleSevaAvailability,
    TempleSevaBookingDetail,
    HomePooja,
    HomePoojaBookingDetail,
    PriestAvailability,
    Devotee,
    generate_booking_reference_id,
)


def create_temple_seva_reservation(
    customer,
    temple_seva,
    service_date,
    devotee_data,
    family_members=None,
    includes_prasad=False,
    delivery_address="",
    special_instructions=""
):
    """
    Creates a temporary 15-minute booking reservation for a Temple Seva (Division A).
    Locks the TempleSevaAvailability record, verifies quota, increments booked_count,
    and creates the Booking with PENDING_PAYMENT status.
    """
    today = timezone.now().date()
    if service_date < today:
        raise ValidationError("Service date cannot be in the past.")

    if not temple_seva.is_active or not temple_seva.temple.is_active or not temple_seva.temple.is_verified:
        raise ValidationError("The selected temple seva is not currently active and verified.")

    if includes_prasad and not temple_seva.is_prasad_available:
        raise ValidationError("Sacred prasadam delivery is not available for this temple seva.")

    if includes_prasad and not (delivery_address or "").strip():
        raise ValidationError("Prasadam delivery address is required when prasadam is selected.")

    # Release any overdue unpaid reservations for this seva/date before checking quota
    now = timezone.now()
    for overdue in Booking.objects.filter(
        division="TEMPLE_SEVA",
        temple_detail__temple_seva=temple_seva,
        service_date=service_date,
        fulfilment_status="PENDING_PAYMENT",
        payment_status="PENDING",
        reservation_expires_at__lte=now,
    ):
        check_and_expire_booking(overdue)

    with transaction.atomic():
        # Lock or initialize availability record for the specific seva & date
        avail, _ = TempleSevaAvailability.objects.select_for_update().get_or_create(
            temple_seva=temple_seva,
            date=service_date,
            defaults={"max_bookings": 50, "booked_count": 0, "is_open": True}
        )

        if not avail.is_open:
            raise ValidationError("The selected temple seva is closed for bookings on this date.")

        if avail.booked_count >= avail.max_bookings:
            raise ValidationError(
                f"Temple seva quota exhausted for {service_date}. Max bookings ({avail.max_bookings}) reached."
            )

        # Server-side financial calculations
        base_amount = Decimal(str(temple_seva.base_price))
        extra_amount = Decimal("0.00")
        if includes_prasad and temple_seva.is_prasad_available:
            extra_amount = Decimal(str(temple_seva.prasad_extra_charge))

        total_amount = base_amount + extra_amount
        reservation_expires_at = timezone.now() + timedelta(minutes=15)

        # Create master booking record
        booking = Booking(
            customer=customer,
            division="TEMPLE_SEVA",
            city=temple_seva.temple.city,
            full_name=devotee_data.get("full_name", "").strip(),
            gotra=devotee_data.get("gotra", "").strip(),
            nakshatra=devotee_data.get("nakshatra", "").strip(),
            rashi=devotee_data.get("rashi", "").strip(),
            mobile=devotee_data.get("mobile", "").strip(),
            email=devotee_data.get("email", "").strip(),
            address=devotee_data.get("address", "").strip(),
            service_date=service_date,
            reservation_expires_at=reservation_expires_at,
            base_amount=base_amount,
            extra_amount=extra_amount,
            total_amount=total_amount,
            amount=total_amount,
            payment_status="PENDING",
            fulfilment_status="PENDING_PAYMENT",
            special_instructions=special_instructions.strip(),
        )
        booking.reference_id = generate_booking_reference_id()
        booking.save()

        # Create 1:1 TempleSevaBookingDetail record
        TempleSevaBookingDetail.objects.create(
            booking=booking,
            temple_seva=temple_seva,
            includes_prasad=bool(includes_prasad and temple_seva.is_prasad_available),
            delivery_address=delivery_address.strip() if includes_prasad else "",
            primary_devotee_name=devotee_data.get("full_name", "").strip(),
            gotra=devotee_data.get("gotra", "").strip(),
            nakshatra=devotee_data.get("nakshatra", "").strip(),
            rashi=devotee_data.get("rashi", "").strip(),
        )

        # Create additional devotee family members for Sankalpa
        if family_members:
            for member in family_members:
                name = member.get("full_name", "").strip()
                if name:
                    Devotee.objects.create(
                        booking=booking,
                        full_name=name,
                        relationship=member.get("relationship", "").strip(),
                        gotra=member.get("gotra", "").strip() or devotee_data.get("gotra", "").strip(),
                        nakshatra=member.get("nakshatra", "").strip(),
                        rashi=member.get("rashi", "").strip(),
                    )

        # Increment temple quota hold
        avail.booked_count += 1
        avail.save(update_fields=["booked_count"])

        return booking


def create_home_pooja_reservation(
    customer,
    home_pooja,
    city,
    service_date,
    service_time,
    residential_address_data,
    devotee_data,
    family_members=None,
    samagri_choice="CUSTOMER",
    special_instructions=""
):
    """
    Creates a temporary 15-minute booking reservation for a Home Pooja (Division B).
    Verifies priest availability in the city for that date and time slot, locks the slot,
    and creates the Booking with PENDING_PAYMENT status.
    """
    today = timezone.now().date()
    if service_date < today:
        raise ValidationError("Service date cannot be in the past.")

    if not home_pooja.is_active:
        raise ValidationError("The selected Home Pooja offering is not currently active.")

    if not city or not city.is_active:
        raise ValidationError("Please select a valid active operating city.")

    # Release any overdue unpaid Home Pooja reservations on this city/date first
    now = timezone.now()
    for overdue in Booking.objects.filter(
        division="HOME_POOJA",
        city=city,
        service_date=service_date,
        fulfilment_status="PENDING_PAYMENT",
        payment_status="PENDING",
        reservation_expires_at__lte=now,
    ):
        check_and_expire_booking(overdue)

    with transaction.atomic():
        # Strictly enforce city, verified+active priest, AVAILABLE slot type, date, and requested service_time overlap.
        # NEVER fall back to arbitrary priests outside the city or requested arrival window.
        # Fetch distinct matching IDs first because PostgreSQL disallows SELECT FOR UPDATE with DISTINCT.
        matching_slot_ids = list(
            PriestAvailability.objects.filter(
                Q(priest__service_areas__city=city) | Q(priest__city=city),
                priest__is_active=True,
                priest__is_verified=True,
                slot_type="AVAILABLE",
                date=service_date,
                start_time__lte=service_time,
                end_time__gte=service_time,
                is_booked=False,
            ).values_list("id", flat=True).distinct()
        )
        candidate_slots = list(
            PriestAvailability.objects.select_for_update().filter(
                id__in=matching_slot_ids
            ).select_related("priest").order_by("start_time", "id")
        )

        candidate_slot = None
        for slot in candidate_slots:
            has_overlap_assignment = BookingAssignment.objects.filter(
                priest=slot.priest,
                booking__service_date=service_date,
                booking__service_time=service_time,
                is_active=True,
            ).exclude(status__in=["REJECTED", "CANCELLED"]).exists()
            if not has_overlap_assignment:
                candidate_slot = slot
                break

        if not candidate_slot:
            raise ValidationError(
                f"No verified Vedic Purohit schedule is available in {city.name} on {service_date} at {service_time}. "
                "Please choose an alternative date or time slot."
            )

        # Hold priest slot tentatively for 15 minutes
        candidate_slot.is_booked = True
        candidate_slot.save(update_fields=["is_booked"])

        # Server-side pricing calculation
        base_amount = Decimal(str(home_pooja.base_price))
        extra_amount = Decimal("0.00")
        total_amount = base_amount + extra_amount
        reservation_expires_at = timezone.now() + timedelta(minutes=15)

        booking = Booking(
            customer=customer,
            division="HOME_POOJA",
            city=city,
            full_name=devotee_data.get("full_name", "").strip(),
            gotra=devotee_data.get("gotra", "").strip(),
            nakshatra=devotee_data.get("nakshatra", "").strip(),
            rashi=devotee_data.get("rashi", "").strip(),
            mobile=devotee_data.get("mobile", "").strip(),
            email=devotee_data.get("email", "").strip(),
            address=residential_address_data.get("service_address", "").strip(),
            service_date=service_date,
            service_time=service_time,
            reservation_expires_at=reservation_expires_at,
            base_amount=base_amount,
            extra_amount=extra_amount,
            total_amount=total_amount,
            amount=total_amount,
            payment_status="PENDING",
            fulfilment_status="PENDING_PAYMENT",
            special_instructions=special_instructions.strip(),
        )
        booking.reference_id = generate_booking_reference_id()
        booking.save()

        # Create HomePoojaBookingDetail linking held slot
        HomePoojaBookingDetail.objects.create(
            booking=booking,
            home_pooja=home_pooja,
            service_address=residential_address_data.get("service_address", "").strip(),
            landmark=residential_address_data.get("landmark", "").strip(),
            pincode=residential_address_data.get("pincode", "").strip(),
            family_head_name=devotee_data.get("full_name", "").strip(),
            gotra=devotee_data.get("gotra", "").strip(),
            nakshatra=devotee_data.get("nakshatra", "").strip(),
            rashi=devotee_data.get("rashi", "").strip(),
            samagri_arranged_by=samagri_choice,
            priest_availability=candidate_slot,
        )

        # Create extra family members for Sankalpa
        if family_members:
            for member in family_members:
                name = member.get("full_name", "").strip()
                if name:
                    Devotee.objects.create(
                        booking=booking,
                        full_name=name,
                        relationship=member.get("relationship", "").strip(),
                        gotra=member.get("gotra", "").strip() or devotee_data.get("gotra", "").strip(),
                        nakshatra=member.get("nakshatra", "").strip(),
                        rashi=member.get("rashi", "").strip(),
                    )

        return booking


def check_and_expire_booking(booking):
    """
    Checks if a booking has exceeded its 15-minute reservation window while still unpaid.
    If expired, releases the held temple quota or priest slot and updates status to EXPIRED.
    Returns True if booking was expired, False otherwise.
    """
    if (
        booking.payment_status == "PENDING"
        and booking.fulfilment_status == "PENDING_PAYMENT"
        and booking.reservation_expires_at
        and booking.reservation_expires_at <= timezone.now()
    ):
        with transaction.atomic():
            b = Booking.objects.select_for_update().get(id=booking.id)
            if b.fulfilment_status != "PENDING_PAYMENT" or b.payment_status != "PENDING":
                return False

            # Release Temple Seva quota
            if b.division == "TEMPLE_SEVA" and hasattr(b, "temple_detail"):
                avail = TempleSevaAvailability.objects.select_for_update().filter(
                    temple_seva=b.temple_detail.temple_seva,
                    date=b.service_date
                ).first()
                if avail and avail.booked_count > 0:
                    avail.booked_count -= 1
                    avail.save(update_fields=["booked_count"])

            # Release Home Pooja priest slot
            elif b.division == "HOME_POOJA" and hasattr(b, "home_pooja_detail"):
                held_slot = b.home_pooja_detail.priest_availability
                if held_slot:
                    pa = PriestAvailability.objects.select_for_update().filter(id=held_slot.id).first()
                    if pa:
                        pa.is_booked = False
                        pa.save(update_fields=["is_booked"])

            b.fulfilment_status = "EXPIRED"
            b.save(update_fields=["fulfilment_status", "updated_at"])
            booking.fulfilment_status = "EXPIRED"
            return True

    return False


def cancel_booking_reservation(booking, customer=None, actor=None):
    """
    Cancels an eligible booking reservation atomically and idempotently:
    - Releases held Temple Seva quota or Home Pooja priest availability slot.
    - Deactivates and cancels any active priest assignments attached to the booking.
    - Preserves historical financial records; routes PAID bookings to MANUAL_REVIEW
      for controlled superuser refund review (never issues automatic live refunds).
    """
    if customer and booking.customer and booking.customer != customer:
        raise PermissionDenied("You do not have permission to cancel this booking.")

    with transaction.atomic():
        b = Booking.objects.select_for_update().get(id=booking.id)
        if b.fulfilment_status not in ("PENDING_PAYMENT", "CONFIRMED", "ASSIGNED", "SCHEDULED"):
            return False

        # Release Temple Seva quota
        if b.division == "TEMPLE_SEVA" and hasattr(b, "temple_detail"):
            avail = TempleSevaAvailability.objects.select_for_update().filter(
                temple_seva=b.temple_detail.temple_seva,
                date=b.service_date
            ).first()
            if avail and avail.booked_count > 0:
                avail.booked_count -= 1
                avail.save(update_fields=["booked_count"])

        # Release Home Pooja priest slot & deactivate active assignments
        elif b.division == "HOME_POOJA" and hasattr(b, "home_pooja_detail"):
            held_slot = b.home_pooja_detail.priest_availability
            if held_slot:
                pa = PriestAvailability.objects.select_for_update().filter(id=held_slot.id).first()
                if pa:
                    pa.is_booked = False
                    pa.save(update_fields=["is_booked"])

        active_assignments = BookingAssignment.objects.select_for_update().filter(
            booking=b, is_active=True
        )
        cancelled_asg_count = active_assignments.update(
            status="CANCELLED",
            is_active=False,
            updated_at=timezone.now(),
        )

        # Synchronize ritual status without overwriting completed historical rituals
        update_fields = ["fulfilment_status", "updated_at"]
        if b.ritual_status != "COMPLETED":
            b.ritual_status = "CANCELLED"
            update_fields.append("ritual_status")

        # Paid bookings retain historical Payment record and flag MANUAL_REVIEW for superuser refund
        was_paid = (b.payment_status == "PAID")
        if was_paid:
            b.payment_status = "MANUAL_REVIEW"
            update_fields.append("payment_status")

        b.fulfilment_status = "CANCELLED"
        b.save(update_fields=update_fields)

        if hasattr(b, "prasadam_dispatch") and not b.prasadam_dispatch.is_delivered:
            if b.prasadam_dispatch.dispatch_status in ("REQUESTED", "PREPARING", "PACKED"):
                b.prasadam_dispatch.dispatch_status = "CANCELLED"
                b.prasadam_dispatch.save(update_fields=["dispatch_status", "updated_at"])

        OperationalAuditLog.objects.create(
            actor=actor or customer or b.customer,
            action_type="BOOKING_CANCELLED",
            entity_type="Booking",
            entity_id=str(b.id),
            summary=(
                f"Booking {b.reference_id} cancelled"
                + (" (PAID -> MANUAL_REVIEW for superuser refund review)" if was_paid else "")
            ),
            details={
                "booking_ref": b.reference_id,
                "was_paid": was_paid,
                "cancelled_assignments": cancelled_asg_count,
            },
        )

        booking.fulfilment_status = b.fulfilment_status
        booking.payment_status = b.payment_status
        booking.ritual_status = b.ritual_status
        return True


def release_all_expired_reservations():
    """
    Scans and releases all pending reservations that have passed their 15-minute window.
    Designed for periodic execution via management command.
    """
    now = timezone.now()
    expired_bookings = Booking.objects.filter(
        fulfilment_status="PENDING_PAYMENT",
        payment_status="PENDING",
        reservation_expires_at__lte=now
    )

    count = 0
    for booking in expired_bookings:
        if check_and_expire_booking(booking):
            count += 1

    return count
