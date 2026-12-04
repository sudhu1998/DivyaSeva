"""
DivyaSeva — Operations & Partner Management Portal Views (Phase 6).
Handles:
1. Administrator Temple Partner Management (Division A).
2. Administrator Priest Onboarding & Availability Management (Division B).
3. Concurrency-Safe Home Pooja Priest Assignment Dispatch Workflow.
4. Temple Seva Fulfilment Tracking.
5. Priest Self-Service Portal (Acceptance, Rejection, Progress, Availability).
6. Operational Audit Trail Inspection.
"""

from functools import wraps
from datetime import datetime, timedelta
from django.conf import settings
from django.core.mail import send_mail
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import login, authenticate
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.http import HttpResponseForbidden, Http404

from .models import (
    City,
    ServiceArea,
    Temple,
    TempleSeva,
    TempleSevaAvailability,
    HomePooja,
    Priest,
    PriestAvailability,
    Booking,
    TempleSevaBookingDetail,
    HomePoojaBookingDetail,
    BookingAssignment,
    OperationalAuditLog,
    RitualVideo,
    PrasadamDispatch,
    NotificationLog,
    ServicePriceAuditLog,
)
from .forms import (
    TempleForm,
    TempleSevaForm,
    TempleQuotaForm,
    HomePoojaForm,
    PriestAdminForm,
    PriestProfileUpdateForm,
    PriestAvailabilityForm,
    BookingAssignmentForm,
    AssignmentRejectionForm,
    RitualCompletionForm,
    RitualVideoUploadForm,
    PrasadamPreparationForm,
    PrasadamDispatchForm,
)
from .assignment_service import (
    assign_priest_to_booking,
    priest_accept_assignment,
    priest_reject_assignment,
    update_assignment_progress,
    log_operational_event,
    record_service_price_change,
)
from .video_service import (
    upload_ritual_video,
    verify_ritual_video,
    deliver_ritual_video,
    revoke_video_access,
    mark_ritual_completed,
)
from .prasadam_service import (
    get_or_create_prasadam_dispatch,
    update_preparation_status,
    dispatch_prasadam,
    mark_prasadam_delivered,
    record_delivery_exception,
)
from .reservation_service import cancel_booking_reservation


# ==============================================================================
# 1. ROLE-BASED ACCESS CONTROL DECORATORS
# ==============================================================================

def priest_required(view_func):
    """
    Restricts access strictly to verified, active Vedic Priests.
    Rejects customer devotees and non-priest users with HTTP 403 Forbidden.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"/login/?next={request.get_full_path()}")

        if not hasattr(request.user, "priest_profile") or request.user.priest_profile is None:
            raise PermissionDenied("Access Denied: Devotee accounts cannot access the Priest Operations Portal.")

        priest = request.user.priest_profile
        if not priest.is_active or priest.status not in ("ACTIVE", "VERIFIED"):
            raise PermissionDenied(
                f"Access Denied: Your Vedic Priest profile is currently '{priest.get_status_display()}'. "
                f"Please contact DivyaSeva administrative support at {getattr(settings, 'DIVYASEVA_CONTACT_PHONE', '+91 95907 14597')}."
            )

        return view_func(request, *args, **kwargs)
    return _wrapped_view


# ==============================================================================
# 2. ADMINISTRATOR PORTAL: COMMAND DASHBOARD (Phase 6)
# ==============================================================================

@staff_member_required
def admin_portal_dashboard(request):
    """
    Master operational command dashboard for DivyaSeva operations managers and administrators.
    Provides complete visibility into Temple Sevas, Home Poojas, Priest Dispatches,
    Sacred Ritual Completions, Video Approvals & Customer Delivery, and Physical Prasadam Logistics.
    """
    today = timezone.now().date()

    # Master Counts & Financial Health
    total_bookings_count = Booking.objects.count()
    paid_bookings_count = Booking.objects.filter(payment_status="PAID").count()
    division_a_count = Booking.objects.filter(division="TEMPLE_SEVA").count()
    division_b_count = Booking.objects.filter(division="HOME_POOJA").count()

    # Division A: Temple Seva Metrics
    active_temples_count = Temple.objects.filter(status="ACTIVE").count()
    verified_temples_count = Temple.objects.filter(is_verified=True).count()
    today_temple_sevas = Booking.objects.filter(
        division="TEMPLE_SEVA",
        service_date=today,
        fulfilment_status__in=["CONFIRMED", "SCHEDULED", "IN_PROGRESS", "COMPLETED"]
    ).count()

    # Division B: Home Pooja Priest Metrics
    active_priests_count = Priest.objects.filter(status="ACTIVE").count()
    pending_priests_count = Priest.objects.filter(status__in=["PENDING_VERIFICATION", "UNDER_REVIEW"]).count()
    unassigned_eligible_poojas = Booking.objects.filter(
        division="HOME_POOJA",
        payment_status="PAID",
        fulfilment_status__in=["CONFIRMED", "PENDING_PAYMENT"]
    ).exclude(
        assignments__is_active=True,
        assignments__status__in=["ASSIGNED", "ACCEPTED", "SCHEDULED", "IN_PROGRESS"]
    ).count()
    active_assignments_count = BookingAssignment.objects.filter(
        is_active=True,
        status__in=["ASSIGNED", "ACCEPTED", "SCHEDULED", "IN_PROGRESS"]
    ).count()
    pending_acceptance_count = BookingAssignment.objects.filter(
        is_active=True,
        status="ASSIGNED"
    ).count()
    rejections_count = BookingAssignment.objects.filter(
        status="REJECTED",
        assigned_at__gte=timezone.now() - timedelta(days=7)
    ).count()

    # Phase 9: Ritual Execution & Private Video Delivery Metrics
    completed_rituals_count = Booking.objects.filter(ritual_status="COMPLETED").count()
    pending_videos_count = RitualVideo.objects.filter(delivery_status="PENDING").count()
    delivered_videos_count = RitualVideo.objects.filter(delivery_status="DELIVERED").count()

    # Phase 9: Sacred Prasadam Logistics Metrics
    prasadam_requested_count = PrasadamDispatch.objects.exclude(dispatch_status__in=["NOT_REQUESTED", "CANCELLED"]).count()
    prasadam_pending_prep_count = PrasadamDispatch.objects.filter(dispatch_status__in=["REQUESTED", "PREPARING"]).count()
    prasadam_preparing_count = PrasadamDispatch.objects.filter(dispatch_status="PREPARING").count()
    prasadam_dispatched_count = PrasadamDispatch.objects.filter(dispatch_status__in=["PACKED", "DISPATCHED"]).count()
    prasadam_delivered_count = PrasadamDispatch.objects.filter(dispatch_status="DELIVERED").count()
    prasadam_exceptions_count = PrasadamDispatch.objects.filter(dispatch_status__in=["DELIVERY_FAILED", "RETURNED"]).count()
    manual_payment_exceptions_count = Booking.objects.filter(payment_status="MANUAL_REVIEW").count()
    reassignment_exceptions_count = BookingAssignment.objects.filter(is_active=True, status="REASSIGNMENT_REQUIRED").count()

    # Multi-dimensional Filtering for Operations Command Table
    city_filter = request.GET.get("city", "")
    division_filter = request.GET.get("division", "")
    temple_filter = request.GET.get("temple", "")
    service_search = request.GET.get("search", "")
    date_from = request.GET.get("date_from", "")
    date_to = request.GET.get("date_to", "")
    booking_status = request.GET.get("booking_status", "")
    payment_status = request.GET.get("payment_status", "")
    ritual_status = request.GET.get("ritual_status", "")
    video_status = request.GET.get("video_status", "")
    prasadam_status = request.GET.get("prasadam_status", "")

    bookings_qs = Booking.objects.select_related(
        "city", "temple_detail__temple_seva__temple", "home_pooja_detail__home_pooja", "prasadam_dispatch"
    ).prefetch_related(
        "ritual_videos", "assignments__priest"
    ).order_by("-created_at")

    if city_filter:
        bookings_qs = bookings_qs.filter(city_id=city_filter)
    if division_filter:
        bookings_qs = bookings_qs.filter(division=division_filter)
    if temple_filter:
        bookings_qs = bookings_qs.filter(temple_detail__temple_seva__temple_id=temple_filter)
    if service_search:
        bookings_qs = bookings_qs.filter(
            Q(temple_detail__temple_seva__title__icontains=service_search) |
            Q(home_pooja_detail__home_pooja__title__icontains=service_search) |
            Q(reference_id__icontains=service_search) |
            Q(full_name__icontains=service_search)
        )
    if date_from:
        bookings_qs = bookings_qs.filter(service_date__gte=date_from)
    if date_to:
        bookings_qs = bookings_qs.filter(service_date__lte=date_to)
    if booking_status:
        bookings_qs = bookings_qs.filter(fulfilment_status=booking_status)
    if payment_status:
        bookings_qs = bookings_qs.filter(payment_status=payment_status)
    if ritual_status:
        bookings_qs = bookings_qs.filter(ritual_status=ritual_status)
    if video_status:
        if video_status == "NOT_UPLOADED":
            bookings_qs = bookings_qs.filter(ritual_videos__isnull=True)
        elif video_status == "PENDING":
            bookings_qs = bookings_qs.filter(ritual_videos__delivery_status="PENDING")
        elif video_status == "DELIVERED":
            bookings_qs = bookings_qs.filter(ritual_videos__delivery_status="DELIVERED")
    if prasadam_status:
        if prasadam_status == "NOT_REQUESTED":
            bookings_qs = bookings_qs.filter(Q(temple_detail__includes_prasad=False) | Q(division="HOME_POOJA"))
        else:
            bookings_qs = bookings_qs.filter(prasadam_dispatch__dispatch_status=prasadam_status)

    filtered_bookings = bookings_qs[:50]

    # Reference data for dropdowns
    cities = City.objects.filter(is_active=True).order_by("name")
    temples = Temple.objects.filter(is_active=True).order_by("name")

    recent_logs = OperationalAuditLog.objects.select_related("actor").order_by("-created_at")[:10]
    failed_notifications_count = NotificationLog.objects.filter(status__in=["FAILED", "FALLBACK_LOGGED"]).count()
    queued_notifications_count = NotificationLog.objects.filter(status="QUEUED").count()
    recent_notifications = NotificationLog.objects.select_related("booking").order_by("-created_at")[:10]
    unresolved_exceptions_count = (
        prasadam_exceptions_count
        + manual_payment_exceptions_count
        + reassignment_exceptions_count
        + failed_notifications_count
    )

    return render(
        request,
        "portal/admin/dashboard.html",
        {
            # Global Master Counters
            "total_bookings_count": total_bookings_count,
            "paid_bookings_count": paid_bookings_count,
            "division_a_count": division_a_count,
            "division_b_count": division_b_count,

            # Division A Metrics
            "active_temples_count": active_temples_count,
            "verified_temples_count": verified_temples_count,
            "today_temple_sevas": today_temple_sevas,

            # Division B Metrics
            "active_priests_count": active_priests_count,
            "pending_priests_count": pending_priests_count,
            "unassigned_eligible_poojas": unassigned_eligible_poojas,
            "active_assignments_count": active_assignments_count,
            "pending_acceptance_count": pending_acceptance_count,
            "rejections_count": rejections_count,

            # Phase 9 Rituals & Video Metrics
            "completed_rituals_count": completed_rituals_count,
            "pending_videos_count": pending_videos_count,
            "delivered_videos_count": delivered_videos_count,

            # Phase 9 Prasadam Logistics Metrics
            "prasadam_requested_count": prasadam_requested_count,
            "prasadam_pending_prep_count": prasadam_pending_prep_count,
            "prasadam_preparing_count": prasadam_preparing_count,
            "prasadam_dispatched_count": prasadam_dispatched_count,
            "prasadam_delivered_count": prasadam_delivered_count,
            "prasadam_exceptions_count": prasadam_exceptions_count,
            "unresolved_exceptions_count": unresolved_exceptions_count,

            # Notifications
            "failed_notifications_count": failed_notifications_count,
            "queued_notifications_count": queued_notifications_count,
            "recent_logs": recent_logs,
            "recent_notifications": recent_notifications,

            # Filtered Bookings Table & Filter Form State
            "bookings": filtered_bookings,
            "cities": cities,
            "temples": temples,
            "booking_status_choices": Booking.FULFILMENT_STATUS_CHOICES,
            "filters": {
                "city": city_filter,
                "division": division_filter,
                "temple": temple_filter,
                "search": service_search,
                "date_from": date_from,
                "date_to": date_to,
                "booking_status": booking_status,
                "payment_status": payment_status,
                "ritual_status": ritual_status,
                "video_status": video_status,
                "prasadam_status": prasadam_status,
            },
        }
    )


# ==============================================================================
# 3. DIVISION A: TEMPLE PARTNER MANAGEMENT (Admin)
# ==============================================================================

@staff_member_required
def admin_temples_list(request):
    """Administrator directory of partner temples with city and verification filters."""
    temples = Temple.objects.select_related("city", "service_area").annotate(
        sevas_count=Count("sevas")
    ).order_by("city__name", "name")

    status_filter = request.GET.get("status")
    if status_filter:
        temples = temples.filter(status=status_filter)

    city_filter = request.GET.get("city")
    if city_filter:
        temples = temples.filter(city_id=city_filter)

    cities = City.objects.filter(is_active=True).order_by("name")
    return render(
        request,
        "portal/admin/temples.html",
        {
            "temples": temples,
            "cities": cities,
            "selected_status": status_filter,
            "selected_city": city_filter,
            "status_choices": Temple.PARTNERSHIP_STATUS_CHOICES,
        }
    )


@staff_member_required
def admin_temple_create(request):
    """Onboard a new temple partner with deity, address, and verified image."""
    if request.method == "POST":
        form = TempleForm(request.POST, request.FILES)
        if form.is_valid():
            temple = form.save()
            log_operational_event(
                actor=request.user,
                action_type="TEMPLE_STATUS_CHANGE",
                entity_type="Temple",
                entity_id=temple.id,
                summary=f"Onboarded new partner temple: {temple.name} ({temple.city.name}) with status {temple.status}",
                details={"city": temple.city.name, "status": temple.status}
            )
            messages.success(request, f"Partner Temple '{temple.name}' was successfully onboarded.")
            return redirect("admin_temple_detail", temple_id=temple.id)
    else:
        form = TempleForm()

    return render(request, "portal/admin/temple_form.html", {"form": form, "title": "Onboard New Partner Temple"})


@staff_member_required
def admin_temple_detail(request, temple_id):
    """Detailed view of a temple partner: Sevas, daily quotas, and status change."""
    temple = get_object_or_404(
        Temple.objects.select_related("city", "service_area").prefetch_related("sevas"),
        id=temple_id
    )

    if request.method == "POST" and "update_status" in request.POST:
        new_status = request.POST.get("status")
        admin_notes = request.POST.get("admin_notes", "").strip()
        if new_status in dict(Temple.PARTNERSHIP_STATUS_CHOICES):
            old_status = temple.status
            temple.status = new_status
            if admin_notes:
                temple.admin_notes = admin_notes
            temple.save()

            log_operational_event(
                actor=request.user,
                action_type="TEMPLE_STATUS_CHANGE",
                entity_type="Temple",
                entity_id=temple.id,
                summary=f"Updated status of {temple.name} from {old_status} to {new_status}",
                details={"old_status": old_status, "new_status": new_status, "notes": admin_notes}
            )
            messages.success(request, f"Temple status updated to '{temple.get_status_display()}'.")
            return redirect("admin_temple_detail", temple_id=temple.id)

    sevas = temple.sevas.annotate(bookings_count=Count("booking_details")).order_by("base_price")
    temple_bookings = Booking.objects.filter(
        division="TEMPLE_SEVA",
        temple_detail__temple_seva__temple=temple,
    ).select_related("temple_detail__temple_seva").order_by("-created_at")[:15]
    price_audit_logs = ServicePriceAuditLog.objects.filter(
        service_type="TEMPLE_SEVA",
        temple=temple,
    ).select_related("changed_by")[:15]
    missing_profile_fields = []
    for label, val in [
        ("Presiding Deity", temple.deity),
        ("Official Address", temple.address),
        ("Temple Description", temple.description),
        ("Contact Person", temple.contact_person),
        ("Contact Number", temple.contact_phone),
    ]:
        if not (val or "").strip():
            missing_profile_fields.append(label)

    return render(
        request,
        "portal/admin/temple_detail.html",
        {
            "temple": temple,
            "sevas": sevas,
            "temple_bookings": temple_bookings,
            "price_audit_logs": price_audit_logs,
            "missing_profile_fields": missing_profile_fields,
        },
    )


@staff_member_required
def admin_temple_edit(request, temple_id):
    """Edit partner temple metadata, location, contact, or photo."""
    temple = get_object_or_404(Temple, id=temple_id)
    if request.method == "POST":
        form = TempleForm(request.POST, request.FILES, instance=temple)
        if form.is_valid():
            form.save()
            log_operational_event(
                actor=request.user,
                action_type="TEMPLE_STATUS_CHANGE",
                entity_type="Temple",
                entity_id=temple.id,
                summary=f"Edited details for temple partner: {temple.name}",
            )
            messages.success(request, f"Temple '{temple.name}' details successfully updated.")
            return redirect("admin_temple_detail", temple_id=temple.id)
    else:
        form = TempleForm(instance=temple)

    return render(
        request,
        "portal/admin/temple_form.html",
        {"form": form, "temple": temple, "title": f"Edit Temple: {temple.name}"}
    )


@staff_member_required
def admin_temple_seva_create(request, temple_id):
    """Add a new Temple Seva to a specific temple partner."""
    temple = get_object_or_404(Temple, id=temple_id)
    if request.method == "POST":
        form = TempleSevaForm(request.POST, temple=temple)
        if form.is_valid():
            seva = form.save(commit=False)
            seva.temple = temple
            seva.save()
            log_operational_event(
                actor=request.user,
                action_type="TEMPLE_STATUS_CHANGE",
                entity_type="TempleSeva",
                entity_id=seva.id,
                summary=f"Created Temple Seva '{seva.title}' for {temple.name} (₹{seva.base_price}, active={seva.is_active})",
            )
            messages.success(request, f"New Seva '{seva.title}' added to {temple.name}.")
            return redirect("admin_temple_detail", temple_id=temple.id)
    else:
        form = TempleSevaForm(temple=temple)

    return render(
        request,
        "portal/admin/temple_form.html",
        {"form": form, "title": f"Add Seva for {temple.name}"}
    )


@staff_member_required
def admin_temple_seva_edit(request, seva_id):
    """Edit an existing Temple Seva offering for a specific temple partner with immutable price audit logging."""
    seva = get_object_or_404(TempleSeva.objects.select_related("temple"), id=seva_id)
    old_price = seva.base_price
    if request.method == "POST":
        form = TempleSevaForm(request.POST, instance=seva)
        if form.is_valid():
            with transaction.atomic():
                updated_seva = form.save()
                reason = form.cleaned_data.get("price_change_reason", "")
                record_service_price_change(
                    service_type="TEMPLE_SEVA",
                    service_obj=updated_seva,
                    old_price=old_price,
                    new_price=updated_seva.base_price,
                    actor=request.user,
                    reason=reason,
                )
            messages.success(request, f"Seva '{updated_seva.title}' for {updated_seva.temple.name} updated.")
            return redirect("admin_temple_detail", temple_id=updated_seva.temple_id)
    else:
        form = TempleSevaForm(instance=seva)

    return render(
        request,
        "portal/admin/temple_form.html",
        {"form": form, "temple": seva.temple, "title": f"Edit Seva: {seva.title}"}
    )


@staff_member_required
def admin_temple_seva_toggle(request, seva_id):
    """Enables or disables a specific Temple Seva offering via POST with publishing validation."""
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")
    seva = get_object_or_404(TempleSeva.objects.select_related("temple"), id=seva_id)
    if not seva.is_active:
        if not (seva.temple.is_active and seva.temple.is_verified):
            messages.error(request, f"Cannot publish '{seva.title}' while '{seva.temple.name}' is unverified or inactive.")
            return redirect("admin_temple_detail", temple_id=seva.temple_id)
        if seva.base_price < 0 or seva.duration_minutes <= 0 or len((seva.description or "").strip()) < 5:
            messages.error(request, f"Cannot publish incomplete seva '{seva.title}'. Ensure price >= 0, duration > 0, and description are set.")
            return redirect("admin_temple_detail", temple_id=seva.temple_id)

    seva.is_active = not seva.is_active
    seva.save(update_fields=["is_active"])
    state_label = "ENABLED" if seva.is_active else "DISABLED"
    log_operational_event(
        actor=request.user,
        action_type="TEMPLE_STATUS_CHANGE",
        entity_type="TempleSeva",
        entity_id=seva.id,
        summary=f"Seva '{seva.title}' ({seva.temple.name}) {state_label}",
    )
    messages.success(request, f"Seva '{seva.title}' is now {state_label.lower()}.")
    return redirect("admin_temple_detail", temple_id=seva.temple_id)


# ==============================================================================
# 3B. DIVISION B: HOME POOJA CATALOGUE MANAGEMENT (Manager Portal)
# ==============================================================================

@staff_member_required
def admin_home_poojas_list(request):
    """Manager directory of independent Division B Home Pooja offerings."""
    poojas = HomePooja.objects.annotate(bookings_count=Count("booking_details")).prefetch_related("service_areas__city").order_by("title")
    category_filter = request.GET.get("category")
    if category_filter:
        poojas = poojas.filter(category=category_filter)
    active_filter = request.GET.get("active")
    if active_filter == "1":
        poojas = poojas.filter(is_active=True)
    elif active_filter == "0":
        poojas = poojas.filter(is_active=False)

    return render(
        request,
        "portal/admin/home_poojas.html",
        {
            "poojas": poojas,
            "categories": HomePooja.CATEGORY_CHOICES,
            "selected_category": category_filter,
            "selected_active": active_filter,
        },
    )


@staff_member_required
def admin_home_pooja_create(request):
    """Create a new Division B Home Pooja offering."""
    if request.method == "POST":
        form = HomePoojaForm(request.POST)
        if form.is_valid():
            pooja = form.save()
            log_operational_event(
                actor=request.user,
                action_type="SERVICE_PROGRESS",
                entity_type="HomePooja",
                entity_id=pooja.id,
                summary=f"Created Home Pooja offering '{pooja.title}' (₹{pooja.base_price})",
            )
            messages.success(request, f"Home Pooja '{pooja.title}' created successfully.")
            return redirect("admin_home_pooja_detail", pooja_id=pooja.id)
    else:
        form = HomePoojaForm()

    return render(
        request,
        "portal/admin/temple_form.html",
        {"form": form, "title": "Add Home Pooja Offering (Division B)"},
    )


@staff_member_required
def admin_home_pooja_detail(request, pooja_id):
    """Detailed view of a Home Pooja offering, associated bookings, and price audit history."""
    pooja = get_object_or_404(HomePooja.objects.prefetch_related("service_areas__city"), id=pooja_id)
    pooja_bookings = Booking.objects.filter(
        division="HOME_POOJA",
        home_pooja_detail__home_pooja=pooja,
    ).select_related("city").order_by("-created_at")[:20]
    price_audit_logs = ServicePriceAuditLog.objects.filter(
        service_type="HOME_POOJA",
        service_id=pooja.id,
    ).select_related("changed_by")[:20]

    return render(
        request,
        "portal/admin/home_pooja_detail.html",
        {
            "pooja": pooja,
            "pooja_bookings": pooja_bookings,
            "price_audit_logs": price_audit_logs,
        },
    )


@staff_member_required
def admin_home_pooja_edit(request, pooja_id):
    """Edit an existing Division B Home Pooja offering with immutable price audit logging."""
    pooja = get_object_or_404(HomePooja, id=pooja_id)
    old_price = pooja.base_price
    if request.method == "POST":
        form = HomePoojaForm(request.POST, instance=pooja)
        if form.is_valid():
            with transaction.atomic():
                updated_pooja = form.save()
                reason = form.cleaned_data.get("price_change_reason", "")
                record_service_price_change(
                    service_type="HOME_POOJA",
                    service_obj=updated_pooja,
                    old_price=old_price,
                    new_price=updated_pooja.base_price,
                    actor=request.user,
                    reason=reason,
                )
            messages.success(request, f"Home Pooja '{updated_pooja.title}' updated.")
            return redirect("admin_home_pooja_detail", pooja_id=updated_pooja.id)
    else:
        form = HomePoojaForm(instance=pooja)

    return render(
        request,
        "portal/admin/temple_form.html",
        {"form": form, "title": f"Edit Home Pooja: {pooja.title}"},
    )


@staff_member_required
def admin_home_pooja_toggle(request, pooja_id):
    """Activates or deactivates a Division B Home Pooja offering via POST with publishing guard."""
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")
    pooja = get_object_or_404(HomePooja, id=pooja_id)
    if not pooja.is_active:
        if (
            len((pooja.title or "").strip()) < 2
            or pooja.base_price < 0
            or pooja.approximate_duration_minutes <= 0
            or len((pooja.purpose or "").strip()) < 3
            or len((pooja.samagri_list or "").strip()) < 3
        ):
            messages.error(request, f"Cannot publish incomplete Home Pooja '{pooja.title}'. Complete purpose, samagri, duration, and price first.")
            return redirect("admin_home_poojas_list")
    pooja.is_active = not pooja.is_active
    pooja.save(update_fields=["is_active"])
    state_label = "ACTIVE" if pooja.is_active else "INACTIVE"
    log_operational_event(
        actor=request.user,
        action_type="SERVICE_PROGRESS",
        entity_type="HomePooja",
        entity_id=pooja.id,
        summary=f"Home Pooja '{pooja.title}' marked {state_label}",
    )
    messages.success(request, f"Home Pooja '{pooja.title}' is now {state_label.lower()}.")
    return redirect("admin_home_poojas_list")


@staff_member_required
def admin_temple_quota_manage(request, seva_id):
    """Manage daily quotas and date availability for a Temple Seva."""
    seva = get_object_or_404(TempleSeva.objects.select_related("temple"), id=seva_id)
    availabilities = seva.availabilities.filter(
        date__gte=timezone.now().date()
    ).order_by("date")[:30]

    if request.method == "POST":
        form = TempleQuotaForm(request.POST, seva=seva)
        if form.is_valid():
            q_date = form.cleaned_data["date"]
            max_bookings = form.cleaned_data["max_bookings"]
            is_open = form.cleaned_data["is_open"]

            avail, created = TempleSevaAvailability.objects.update_or_create(
                temple_seva=seva,
                date=q_date,
                defaults={"max_bookings": max_bookings, "is_open": is_open}
            )
            log_operational_event(
                actor=request.user,
                action_type="QUOTA_UPDATE",
                entity_type="TempleSevaAvailability",
                entity_id=avail.id,
                summary=f"Set quota for {seva.title} on {q_date}: {max_bookings} bookings (Open: {is_open})",
            )
            messages.success(request, f"Quota for {q_date} saved ({max_bookings} max bookings).")
            return redirect("admin_temple_quota_manage", seva_id=seva.id)
    else:
        form = TempleQuotaForm(seva=seva)

    return render(
        request,
        "portal/admin/quota_manage.html",
        {"seva": seva, "form": form, "availabilities": availabilities}
    )


# ==============================================================================
# 4. DIVISION B: PRIEST MANAGEMENT (Admin)
# ==============================================================================

@staff_member_required
def admin_priests_list(request):
    """Administrator directory of Vedic priests with city, status, and experience filters."""
    priests = Priest.objects.select_related("city", "user").prefetch_related("service_areas").order_by("full_name")

    status_filter = request.GET.get("status")
    if status_filter:
        priests = priests.filter(status=status_filter)

    city_filter = request.GET.get("city")
    if city_filter:
        priests = priests.filter(city_id=city_filter)

    cities = City.objects.filter(is_active=True).order_by("name")
    return render(
        request,
        "portal/admin/priests.html",
        {
            "priests": priests,
            "cities": cities,
            "selected_status": status_filter,
            "selected_city": city_filter,
            "status_choices": Priest.STATUS_CHOICES,
        }
    )


@staff_member_required
def admin_priest_onboard(request):
    """
    Onboard a Vedic priest with qualifications, tradition, service areas,
    and provision an associated Django User account for secure portal login.
    """
    if request.method == "POST":
        form = PriestAdminForm(request.POST, request.FILES)
        if form.is_valid():
            explicit_password = (form.cleaned_data.get("password") or "").strip()
            cleaned_phone = form.cleaned_data.get("phone_number", "")
            if explicit_password and (
                len(explicit_password) < 8
                or explicit_password == cleaned_phone
                or (cleaned_phone and cleaned_phone[-4:] in explicit_password)
                or explicit_password.lower().startswith("divyaseva@")
            ):
                form.add_error(
                    "password",
                    "Please enter a strong password (min 8 chars) not derived from the phone number or default patterns, or leave blank to issue a single-use setup invite.",
                )
            else:
                with transaction.atomic():
                    priest = form.save(commit=False)

                    # Provision or link User account securely (never derive password from phone number)
                    username = form.cleaned_data.get("username") or priest.phone_number

                    user, user_created = User.objects.get_or_create(
                        username=username,
                        defaults={
                            "first_name": priest.full_name,
                            "email": priest.email,
                            "is_staff": False,
                        }
                    )
                    invite_note = "Existing credential preserved"
                    if explicit_password:
                        user.set_password(explicit_password)
                        user.save()
                        invite_note = "Custom administrator password configured securely"
                    elif user_created:
                        # Unusable password + single-use time-limited password-reset invitation token
                        user.set_unusable_password()
                        user.save()
                        uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
                        token = default_token_generator.make_token(user)
                        reset_path = reverse("password_reset_confirm", kwargs={"uidb64": uidb64, "token": token})
                        invite_delivered = False
                        if (
                            priest.email
                            and getattr(settings, "EMAIL_BACKEND", "") != "django.core.mail.backends.console.EmailBackend"
                            and getattr(settings, "EMAIL_HOST_USER", "")
                        ):
                            invite_url = request.build_absolute_uri(reset_path)
                            try:
                                send_mail(
                                    subject="DivyaSeva Priest Portal — Activate Your Account",
                                    message=(
                                        f"Namaskara Pandit {priest.full_name},\n\n"
                                        "Your DivyaSeva Priest Portal profile has been created. "
                                        f"Set your password once using this expiring link:\n{invite_url}\n"
                                    ),
                                    from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "support@divyaseva.com"),
                                    recipient_list=[priest.email],
                                    fail_silently=True,
                                )
                                invite_delivered = True
                            except Exception:
                                invite_delivered = False
                        invite_note = (
                            "Single-use setup invitation emailed"
                            if invite_delivered
                            else "Unusable password set; production SMTP required for automatic invite delivery"
                        )

                    priest.user = user
                    priest.save()
                    form.save_m2m()

                    log_operational_event(
                        actor=request.user,
                        action_type="PRIEST_ONBOARDED",
                        entity_type="Priest",
                        entity_id=priest.id,
                        summary=f"Onboarded Pandit {priest.full_name} ({priest.phone_number}) with status {priest.status}",
                        details={
                            "username": user.username,
                            "city": priest.city.name if priest.city else None,
                            "credential_mode": invite_note,
                        }
                    )

                    messages.success(
                        request,
                        f"Pandit {priest.full_name} onboarded securely (username: '{user.username}'). {invite_note}."
                    )
                    return redirect("admin_priest_detail", priest_id=priest.id)
    else:
        form = PriestAdminForm()

    return render(request, "portal/admin/priest_form.html", {"form": form, "title": "Onboard New Vedic Priest"})


@staff_member_required
def admin_priest_detail(request, priest_id):
    """Comprehensive priest inspection: verification status, availability, and assignment history."""
    priest = get_object_or_404(
        Priest.objects.select_related("city", "user").prefetch_related(
            "service_areas",
            "supported_poojas",
            "availabilities",
            "assignments__booking"
        ),
        id=priest_id
    )

    if request.method == "POST" and "update_status" in request.POST:
        new_status = request.POST.get("status")
        admin_notes = request.POST.get("admin_notes", "").strip()
        if new_status in dict(Priest.STATUS_CHOICES):
            old_status = priest.status
            priest.status = new_status
            if admin_notes:
                priest.admin_notes = admin_notes
            priest.save()

            log_operational_event(
                actor=request.user,
                action_type="PRIEST_STATUS_CHANGE",
                entity_type="Priest",
                entity_id=priest.id,
                summary=f"Updated status of Pandit {priest.full_name} from {old_status} to {new_status}",
                details={"old_status": old_status, "new_status": new_status, "notes": admin_notes}
            )
            messages.success(request, f"Priest status updated to '{priest.get_status_display()}'.")
            return redirect("admin_priest_detail", priest_id=priest.id)

    upcoming_avail = priest.availabilities.filter(
        date__gte=timezone.now().date()
    ).order_by("date", "start_time")[:14]

    recent_assignments = priest.assignments.select_related("booking").order_by("-assigned_at")[:10]

    return render(
        request,
        "portal/admin/priest_detail.html",
        {
            "priest": priest,
            "upcoming_avail": upcoming_avail,
            "recent_assignments": recent_assignments,
            "status_choices": Priest.STATUS_CHOICES,
        }
    )


@staff_member_required
def admin_priest_edit(request, priest_id):
    """Edit priest qualifications, languages, service areas, or photo."""
    priest = get_object_or_404(Priest, id=priest_id)
    if request.method == "POST":
        form = PriestAdminForm(request.POST, request.FILES, instance=priest)
        if form.is_valid():
            form.save()
            log_operational_event(
                actor=request.user,
                action_type="PRIEST_STATUS_CHANGE",
                entity_type="Priest",
                entity_id=priest.id,
                summary=f"Edited profile details for Pandit {priest.full_name}",
            )
            messages.success(request, f"Pandit {priest.full_name}'s profile was successfully updated.")
            return redirect("admin_priest_detail", priest_id=priest.id)
    else:
        form = PriestAdminForm(instance=priest)

    return render(
        request,
        "portal/admin/priest_form.html",
        {"form": form, "priest": priest, "title": f"Edit Priest: {priest.full_name}"}
    )


# ==============================================================================
# 5. HOME POOJA ASSIGNMENT DISPATCH ENGINE (Admin)
# ==============================================================================

@staff_member_required
def admin_assignments_dashboard(request):
    """
    Master dispatch board for Home Pooja assignments.
    Filters eligible bookings, lists active dispatches, and highlights rejections.
    """
    # 1. Eligible Home Pooja Bookings requiring dispatch
    eligible_bookings = Booking.objects.filter(
        division="HOME_POOJA"
    ).select_related(
        "city",
        "home_pooja_detail__home_pooja"
    ).prefetch_related("assignments").order_by("service_date", "service_time")

    # City filter
    city_filter = request.GET.get("city")
    if city_filter:
        eligible_bookings = eligible_bookings.filter(city_id=city_filter)

    # Status tab
    tab = request.GET.get("tab", "unassigned").lower()
    if tab == "unassigned":
        # Unassigned eligible: no active assignment
        eligible_bookings = eligible_bookings.exclude(
            assignments__is_active=True,
            assignments__status__in=["ASSIGNED", "ACCEPTED", "SCHEDULED", "IN_PROGRESS"]
        )
    elif tab == "assigned":
        eligible_bookings = eligible_bookings.filter(
            assignments__is_active=True,
            assignments__status__in=["ASSIGNED", "ACCEPTED", "SCHEDULED", "IN_PROGRESS"]
        ).distinct()
    elif tab == "rejected":
        eligible_bookings = eligible_bookings.filter(
            assignments__status="REJECTED"
        ).distinct()
    elif tab == "completed":
        eligible_bookings = eligible_bookings.filter(fulfilment_status="COMPLETED")

    cities = City.objects.filter(is_active=True).order_by("name")
    recent_assignments = BookingAssignment.objects.select_related(
        "booking", "priest", "assigned_by"
    ).order_by("-assigned_at")[:20]

    return render(
        request,
        "portal/admin/assignments.html",
        {
            "bookings": eligible_bookings,
            "cities": cities,
            "current_tab": tab,
            "selected_city": city_filter,
            "recent_assignments": recent_assignments,
        }
    )


@staff_member_required
def admin_assign_booking(request, booking_id):
    """
    Assign an eligible Home Pooja booking to a qualified Vedic Priest.
    Enforces payment eligibility protection and schedule conflict checks.
    """
    booking = get_object_or_404(
        Booking.objects.select_related("city", "customer", "home_pooja_detail__home_pooja"),
        booking_id=booking_id
    )

    if booking.division != "HOME_POOJA":
        messages.error(request, "Only Division B (Home Pooja) bookings can be assigned to priests.")
        return redirect("admin_assignments_dashboard")

    if request.method == "POST":
        form = BookingAssignmentForm(request.POST, booking=booking)
        if form.is_valid():
            priest = form.cleaned_data["priest"]
            notes = form.cleaned_data["notes"]
            force_override = form.cleaned_data["force_unpaid_override"]
            override_reason = form.cleaned_data["override_reason"]

            try:
                assignment = assign_priest_to_booking(
                    booking=booking,
                    priest=priest,
                    assigned_by=request.user,
                    notes=notes,
                    force_unpaid_override=force_override,
                    override_reason=override_reason
                )
                messages.success(
                    request,
                    f"Successfully assigned {booking.reference_id} to Pandit {priest.full_name}."
                )
                return redirect("admin_assignments_dashboard")
            except ValidationError as exc:
                messages.error(request, f"Assignment Error: {exc.message if hasattr(exc, 'message') else str(exc)}")
    else:
        form = BookingAssignmentForm(booking=booking)

    # Candidate priests list
    candidate_priests = form.fields["priest"].queryset

    return render(
        request,
        "portal/admin/assign_booking.html",
        {
            "booking": booking,
            "form": form,
            "candidate_priests": candidate_priests,
        }
    )


# ==============================================================================
# 6. DIVISION A: TEMPLE SEVA OPERATIONS (Admin)
# ==============================================================================

@staff_member_required
def admin_temple_operations(request):
    """
    Operational fulfilment dashboard for Division A (Temple Sevas).
    Monitors daily seva bookings, quotas, and records completion confirmations.
    """
    today = timezone.now().date()
    selected_date_str = request.GET.get("date", today.isoformat())
    try:
        selected_date = datetime.strptime(selected_date_str, "%Y-%m-%d").date()
    except ValueError:
        selected_date = today

    bookings = Booking.objects.filter(
        division="TEMPLE_SEVA",
        service_date=selected_date
    ).select_related(
        "city",
        "customer",
        "temple_detail__temple_seva__temple"
    ).order_by("temple_detail__temple_seva__temple__name", "created_at")

    if request.method == "POST" and "confirm_fulfilment" in request.POST:
        b_id = request.POST.get("booking_id")
        b = get_object_or_404(Booking, booking_id=b_id, division="TEMPLE_SEVA")
        try:
            mark_ritual_completed(b, request.user, notes="Confirmed via Temple Operations Portal")
            messages.success(request, f"Ritual completion recorded for {b.reference_id}.")
        except ValidationError as exc:
            messages.error(request, exc.message if hasattr(exc, "message") else str(exc))
        return redirect(f"{request.path}?date={selected_date.isoformat()}")

    return render(
        request,
        "portal/admin/temple_operations.html",
        {
            "bookings": bookings,
            "selected_date": selected_date,
            "today": today,
        }
    )


@staff_member_required
def admin_audit_log_view(request):
    """Paginated operational audit trail for compliance, transparency, and tracking."""
    logs = OperationalAuditLog.objects.select_related("actor").order_by("-created_at")[:100]
    action_filter = request.GET.get("action")
    if action_filter:
        logs = logs.filter(action_type=action_filter)

    return render(
        request,
        "portal/admin/audit_log.html",
        {
            "logs": logs,
            "selected_action": action_filter,
            "action_choices": OperationalAuditLog.ACTION_TYPE_CHOICES,
        }
    )


# ==============================================================================
# 7. PRIEST OPERATIONS PORTAL (Priest Self-Service)
# ==============================================================================

@priest_required
def priest_portal_dashboard(request):
    """Devoted workspace for Vedic Priests to review tasks, assignments, and schedules."""
    priest = request.user.priest_profile

    # Active and pending assignments
    pending_assignments = BookingAssignment.objects.filter(
        priest=priest,
        is_active=True,
        status="ASSIGNED"
    ).select_related("booking__home_pooja_detail__home_pooja", "booking__city").order_by("booking__service_date")

    upcoming_accepted = BookingAssignment.objects.filter(
        priest=priest,
        is_active=True,
        status__in=["ACCEPTED", "SCHEDULED", "IN_PROGRESS"]
    ).select_related("booking__home_pooja_detail__home_pooja", "booking__city").order_by("booking__service_date")

    completed_count = BookingAssignment.objects.filter(
        priest=priest,
        status="COMPLETED"
    ).count()

    today_services = upcoming_accepted.filter(booking__service_date=timezone.now().date())

    return render(
        request,
        "portal/priest/dashboard.html",
        {
            "priest": priest,
            "pending_assignments": pending_assignments,
            "upcoming_accepted": upcoming_accepted,
            "completed_count": completed_count,
            "today_services": today_services,
        }
    )


@priest_required
def priest_assignments_list(request):
    """Priest assignments directory with status filter tabs."""
    priest = request.user.priest_profile
    assignments = BookingAssignment.objects.filter(
        priest=priest
    ).select_related(
        "booking__home_pooja_detail__home_pooja",
        "booking__city"
    ).order_by("-assigned_at")

    tab = request.GET.get("tab", "active").lower()
    if tab == "pending":
        assignments = assignments.filter(status="ASSIGNED", is_active=True)
    elif tab == "upcoming":
        assignments = assignments.filter(status__in=["ACCEPTED", "SCHEDULED"], is_active=True)
    elif tab == "in_progress":
        assignments = assignments.filter(status="IN_PROGRESS", is_active=True)
    elif tab == "completed":
        assignments = assignments.filter(status="COMPLETED")
    elif tab == "declined":
        assignments = assignments.filter(status="REJECTED")
    else:
        tab = "active"
        assignments = assignments.filter(is_active=True)

    return render(
        request,
        "portal/priest/assignments.html",
        {
            "priest": priest,
            "assignments": assignments,
            "current_tab": tab,
        }
    )


@priest_required
def priest_assignment_detail(request, assignment_id):
    """
    Detailed operational dossier for an assigned Home Pooja.
    Displays venue address, sankalpa family details, and ritual instructions.
    Strictly prevents unauthorized access from other priests or users (IDOR guard).
    """
    priest = request.user.priest_profile
    assignment = get_object_or_404(
        BookingAssignment.objects.select_related(
            "priest",
            "booking__city",
            "booking__home_pooja_detail__home_pooja",
            "booking__customer"
        ).prefetch_related("booking__devotees"),
        id=assignment_id
    )

    # Strict IDOR Authorization Guard
    if assignment.priest != priest and not request.user.is_staff:
        raise PermissionDenied("Access Denied: You are not authorized to view another priest's assignment.")

    rejection_form = AssignmentRejectionForm()
    return render(
        request,
        "portal/priest/assignment_detail.html",
        {
            "priest": priest,
            "assignment": assignment,
            "booking": assignment.booking,
            "rejection_form": rejection_form,
        }
    )


@priest_required
def priest_accept_assignment_action(request, assignment_id):
    """Priest accepts an assigned Home Pooja."""
    assignment = get_object_or_404(BookingAssignment, id=assignment_id)
    if request.method == "POST":
        try:
            priest_accept_assignment(assignment, request.user)
            messages.success(
                request,
                f"You have accepted the assignment for {assignment.booking.reference_id}. May the ritual be auspicious!"
            )
        except (ValidationError, PermissionDenied) as exc:
            messages.error(request, str(exc))
        return redirect("priest_assignment_detail", assignment_id=assignment.id)

    return redirect("priest_assignments_list")


@priest_required
def priest_reject_assignment_action(request, assignment_id):
    """Priest declines an assignment with an operational reason."""
    assignment = get_object_or_404(BookingAssignment, id=assignment_id)
    if request.method == "POST":
        form = AssignmentRejectionForm(request.POST)
        if form.is_valid():
            reason = form.cleaned_data["rejection_reason"]
            try:
                priest_reject_assignment(assignment, request.user, reason)
                messages.info(
                    request,
                    f"Assignment {assignment.booking.reference_id} was declined and returned to administration for reassignment."
                )
                return redirect("priest_assignments_list")
            except (ValidationError, PermissionDenied) as exc:
                messages.error(request, str(exc))
        else:
            messages.error(request, "A valid reason must be stated to decline an assignment.")
            return redirect("priest_assignment_detail", assignment_id=assignment.id)

    return redirect("priest_assignments_list")


@priest_required
def priest_update_progress_action(request, assignment_id):
    """Priest updates the operational progress (e.g. IN_PROGRESS or COMPLETED)."""
    assignment = get_object_or_404(BookingAssignment, id=assignment_id)
    if request.method == "POST":
        new_status = request.POST.get("new_status")
        notes = request.POST.get("notes", "")
        try:
            update_assignment_progress(assignment, request.user, new_status, notes)
            messages.success(request, f"Service status updated to '{new_status}'.")
        except (ValidationError, PermissionDenied) as exc:
            messages.error(request, str(exc))
        return redirect("priest_assignment_detail", assignment_id=assignment.id)

    return redirect("priest_assignments_list")


@priest_required
def priest_availability_manage(request):
    """Priest self-service availability and leave management calendar."""
    priest = request.user.priest_profile
    availabilities = priest.availabilities.filter(
        date__gte=timezone.now().date()
    ).order_by("date", "start_time")[:30]

    if request.method == "POST":
        form = PriestAvailabilityForm(request.POST)
        if form.is_valid():
            slot = form.save(commit=False)
            slot.priest = priest
            try:
                slot.full_clean()
                slot.save()
                log_operational_event(
                    actor=request.user,
                    action_type="AVAILABILITY_UPDATE",
                    entity_type="PriestAvailability",
                    entity_id=slot.id,
                    summary=f"Pandit {priest.full_name} scheduled slot: {slot.date} {slot.start_time}-{slot.end_time} [{slot.slot_type}]"
                )
                messages.success(
                    request,
                    f"Availability slot for {slot.date} ({slot.start_time.strftime('%H:%M')}–{slot.end_time.strftime('%H:%M')}) added successfully."
                )
                return redirect("priest_availability_manage")
            except ValidationError as exc:
                form.add_error(None, exc)
    else:
        form = PriestAvailabilityForm()

    return render(
        request,
        "portal/priest/availability.html",
        {
            "priest": priest,
            "form": form,
            "availabilities": availabilities,
        }
    )


@priest_required
def priest_profile_view(request):
    """Priest self-service profile review and biographical details update."""
    priest = request.user.priest_profile
    if request.method == "POST":
        form = PriestProfileUpdateForm(request.POST, request.FILES, instance=priest)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile details have been successfully updated.")
            return redirect("priest_profile")
    else:
        form = PriestProfileUpdateForm(instance=priest)

    return render(
        request,
        "portal/priest/profile.html",
        {
            "priest": priest,
            "form": form,
        }
    )


# ==============================================================================
# 9. PHASE 9: MANAGER OPERATIONS, RITUAL COMPLETION, VIDEOS & PRASADAM
# ==============================================================================

@staff_member_required
def admin_booking_detail(request, booking_id):
    """
    Comprehensive operational command view for an individual booking.
    Inspects devotee details, division offering, payment, priest assignments,
    ritual status, private video recordings, and physical prasadam dispatch lifecycle.
    """
    booking = get_object_or_404(
        Booking.objects.select_related(
            "city", "package", "temple_detail__temple_seva__temple",
            "home_pooja_detail__home_pooja", "prasadam_dispatch"
        ).prefetch_related(
            "devotees", "assignments__priest", "ritual_videos__uploaded_by",
            "notification_logs"
        ),
        booking_id=booking_id
    )

    ritual_form = RitualCompletionForm()
    video_upload_form = RitualVideoUploadForm()
    prasadam_prep_form = None
    prasadam_dispatch_form = None

    if booking.has_prasadam:
        dispatch = get_or_create_prasadam_dispatch(booking, request.user)
        prasadam_prep_form = PrasadamPreparationForm(initial={
            "preparation_status": dispatch.preparation_status,
            "packing_status": dispatch.packing_status,
        })
        prasadam_dispatch_form = PrasadamDispatchForm(initial={
            "courier_partner": dispatch.courier_partner,
            "tracking_reference": dispatch.tracking_reference,
            "tracking_url": dispatch.tracking_url,
            "expected_delivery_date": dispatch.expected_delivery_date,
        })
    else:
        dispatch = None

    audit_logs = OperationalAuditLog.objects.filter(
        Q(entity_id=str(booking.id)) | Q(details__booking_ref=booking.reference_id)
    ).order_by("-created_at")[:20]

    seva_availability = None
    if booking.division == "TEMPLE_SEVA" and hasattr(booking, "temple_detail") and booking.service_date:
        seva_availability = TempleSevaAvailability.objects.filter(
            temple_seva=booking.temple_detail.temple_seva,
            date=booking.service_date,
        ).first()

    return render(
        request,
        "portal/admin/booking_detail.html",
        {
            "booking": booking,
            "dispatch": dispatch,
            "ritual_form": ritual_form,
            "video_upload_form": video_upload_form,
            "prasadam_prep_form": prasadam_prep_form,
            "prasadam_dispatch_form": prasadam_dispatch_form,
            "audit_logs": audit_logs,
            "seva_availability": seva_availability,
        }
    )


@staff_member_required
def admin_cancel_booking_action(request, booking_id):
    """
    Allows an authorized Manager to cancel an eligible booking and release capacity
    without modifying Payment records or issuing superuser-only commercial refunds.
    """
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")

    booking = get_object_or_404(Booking, booking_id=booking_id)
    cancelled = cancel_booking_reservation(booking, actor=request.user)
    if cancelled:
        booking.refresh_from_db()
        if booking.payment_status == "MANUAL_REVIEW":
            messages.warning(
                request,
                f"Booking {booking.reference_id} cancelled and slot capacity released. "
                "Paid order routed to Manual Review for superuser refund approval."
            )
        else:
            messages.success(
                request,
                f"Eligible booking {booking.reference_id} cancelled and held slot capacity released."
            )
    else:
        messages.info(
            request,
            f"Booking {booking.reference_id} cannot be cancelled in its current state ({booking.get_fulfilment_status_display()})."
        )
    return redirect("admin_booking_detail", booking_id=booking.booking_id)


@staff_member_required
def admin_complete_ritual_action(request, booking_id):
    """Marks ritual execution completed with manager/priest remarks."""
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")

    booking = get_object_or_404(Booking, booking_id=booking_id)
    notes = request.POST.get("notes", "").strip()

    try:
        mark_ritual_completed(booking, request.user, notes=notes)
        messages.success(request, f"Sacred ritual marked COMPLETED for booking {booking.reference_id}.")
    except ValidationError as exc:
        messages.error(request, exc.message if hasattr(exc, "message") else str(exc))
    return redirect("admin_booking_detail", booking_id=booking.booking_id)


@staff_member_required
def admin_upload_video_action(request, booking_id):
    """Uploads ritual video into private media storage."""
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")

    booking = get_object_or_404(Booking, booking_id=booking_id)
    form = RitualVideoUploadForm(request.POST, request.FILES)

    if form.is_valid():
        try:
            video = upload_ritual_video(
                booking=booking,
                video_file=form.cleaned_data["video_file"],
                title=form.cleaned_data["title"],
                description=form.cleaned_data["description"],
                media_type=form.cleaned_data["media_type"],
                user=request.user,
            )
            messages.success(
                request,
                f"Video '{video.title}' uploaded successfully into protected storage. Status: PENDING review."
            )
        except ValidationError as exc:
            messages.error(request, f"Upload validation failed: {exc}")
    else:
        err = " ".join([f"{f}: {e[0]}" for f, e in form.errors.items()])
        messages.error(request, f"Could not upload video: {err}")

    return redirect("admin_booking_detail", booking_id=booking.booking_id)


@staff_member_required
def admin_verify_video_action(request, video_id):
    """Manager approves or rejects uploaded ritual video."""
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")

    video = get_object_or_404(RitualVideo.objects.select_related("booking"), id=video_id)
    action = request.POST.get("action", "approve")
    remarks = request.POST.get("remarks", "").strip()
    approve = (action == "approve")

    verify_ritual_video(video.id, request.user, approve=approve, remarks=remarks)
    status_str = "VERIFIED & PROCESSED" if approve else "REJECTED"
    messages.success(request, f"Video '{video.title}' has been marked {status_str}.")
    return redirect("admin_booking_detail", booking_id=video.booking.booking_id)


@staff_member_required
def admin_deliver_video_action(request, video_id):
    """Releases verified ritual video to devotee customer with WhatsApp notification."""
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")

    video = get_object_or_404(RitualVideo.objects.select_related("booking"), id=video_id)
    try:
        deliver_ritual_video(video.id, request.user)
        messages.success(
            request,
            f"Video '{video.title}' has been delivered to customer. Devotee can now stream/download securely."
        )
    except ValidationError as exc:
        messages.error(request, f"Delivery failed: {exc}")

    return redirect("admin_booking_detail", booking_id=video.booking.booking_id)


@staff_member_required
def admin_revoke_video_action(request, video_id):
    """Revokes devotee visibility of a video."""
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")

    video = get_object_or_404(RitualVideo.objects.select_related("booking"), id=video_id)
    reason = request.POST.get("reason", "").strip()

    revoke_video_access(video.id, request.user, reason=reason)
    messages.warning(request, f"Customer access to video '{video.title}' has been revoked.")
    return redirect("admin_booking_detail", booking_id=video.booking.booking_id)


@staff_member_required
def admin_prasadam_list(request):
    """Master dispatch log and logistics command view for Temple Seva prasadam."""
    dispatches = PrasadamDispatch.objects.select_related(
        "booking", "booking__city", "booking__temple_detail__temple_seva__temple", "manager_responsible"
    ).order_by("-created_at")

    status_filter = request.GET.get("status")
    if status_filter:
        dispatches = dispatches.filter(dispatch_status=status_filter)

    courier_filter = request.GET.get("courier")
    if courier_filter:
        dispatches = dispatches.filter(courier_partner=courier_filter)

    return render(
        request,
        "portal/admin/prasadam_list.html",
        {
            "dispatches": dispatches,
            "status_choices": PrasadamDispatch.DISPATCH_STATUS_CHOICES,
            "courier_choices": PrasadamDispatch.COURIER_PARTNER_CHOICES,
            "selected_status": status_filter,
            "selected_courier": courier_filter,
        }
    )


@staff_member_required
def admin_update_prasadam_prep_action(request, dispatch_id):
    """Updates prasadam preparation and packaging stage."""
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")

    dispatch = get_object_or_404(PrasadamDispatch.objects.select_related("booking"), id=dispatch_id)
    form = PrasadamPreparationForm(request.POST)

    if form.is_valid():
        try:
            update_preparation_status(
                dispatch_id=dispatch.id,
                preparation_status=form.cleaned_data["preparation_status"],
                packing_status=form.cleaned_data["packing_status"],
                manager_user=request.user,
                notes=form.cleaned_data.get("notes", ""),
            )
            messages.success(request, f"Prasadam preparation updated for {dispatch.booking.reference_id}.")
        except ValidationError as exc:
            messages.error(request, f"Transition error: {exc}")
    else:
        messages.error(request, "Invalid preparation status data.")

    return redirect("admin_booking_detail", booking_id=dispatch.booking.booking_id)


@staff_member_required
def admin_dispatch_prasadam_action(request, dispatch_id):
    """Marks prasadam dispatched with courier partner tracking details."""
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")

    dispatch = get_object_or_404(PrasadamDispatch.objects.select_related("booking"), id=dispatch_id)
    form = PrasadamDispatchForm(request.POST)

    if form.is_valid():
        try:
            updated_dispatch = dispatch_prasadam(
                dispatch_id=dispatch.id,
                courier_partner=form.cleaned_data["courier_partner"],
                tracking_reference=form.cleaned_data["tracking_reference"],
                tracking_url=form.cleaned_data.get("tracking_url", ""),
                expected_delivery_date=form.cleaned_data.get("expected_delivery_date"),
                manager_user=request.user,
                notes=form.cleaned_data.get("notes", ""),
            )
            messages.success(
                request,
                f"Prasadam dispatched via {updated_dispatch.courier_partner} ({updated_dispatch.tracking_reference}) for {updated_dispatch.booking.reference_id}."
            )
        except ValidationError as exc:
            messages.error(request, f"Dispatch error: {exc}")
    else:
        err = " ".join([f"{f}: {e[0]}" for f, e in form.errors.items()])
        messages.error(request, f"Invalid dispatch data: {err}")

    return redirect("admin_booking_detail", booking_id=dispatch.booking.booking_id)


@staff_member_required
def admin_mark_prasadam_delivered_action(request, dispatch_id):
    """Confirms delivery of prasadam to devotee."""
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")

    dispatch = get_object_or_404(PrasadamDispatch.objects.select_related("booking"), id=dispatch_id)
    notes = request.POST.get("notes", "").strip()

    try:
        mark_prasadam_delivered(dispatch.id, manager_user=request.user, notes=notes)
        messages.success(request, f"Prasadam confirmed DELIVERED for {dispatch.booking.reference_id}.")
    except ValidationError as exc:
        messages.error(request, f"Delivery confirmation error: {exc}")
    return redirect("admin_booking_detail", booking_id=dispatch.booking.booking_id)


@staff_member_required
def admin_record_prasadam_exception_action(request, dispatch_id):
    """Records delivery failure, return, or exception."""
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")

    dispatch = get_object_or_404(PrasadamDispatch.objects.select_related("booking"), id=dispatch_id)
    reason = request.POST.get("reason", "").strip()

    try:
        record_delivery_exception(dispatch.id, manager_user=request.user, reason=reason)
        messages.warning(request, f"Delivery exception recorded for {dispatch.booking.reference_id}.")
    except ValidationError as exc:
        messages.error(request, f"Exception logging error: {exc}")
    return redirect("admin_booking_detail", booking_id=dispatch.booking.booking_id)

