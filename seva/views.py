"""
DivyaSeva — Frontend & Public Website Views (Phase 4).
Dynamic PostgreSQL-backed views for Temples, Sevas, Poojas, and Sacred Calendar.
"""

from datetime import date, datetime, time as dt_time
from django.conf import settings
from django.core.mail import send_mail
from django.db import connection
from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Q
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import ValidationError, PermissionDenied
from django.http import JsonResponse, Http404, HttpResponseForbidden

from .models import (
    City,
    Temple,
    TempleSeva,
    TempleSevaAvailability,
    HomePooja,
    Priest,
    PriestAvailability,
    SacredEvent,
    Package,
    Booking,
    TempleSevaBookingDetail,
    HomePoojaBookingDetail,
    Devotee,
    CustomerProfile,
    ContactEnquiry,
)
from .forms import (
    CustomerRegistrationForm,
    CustomerLoginForm,
    CustomerProfileUpdateForm,
    TempleSevaBookingForm,
    HomePoojaBookingForm,
    ContactEnquiryForm,
    NAKSHATRA_CHOICES,
    RASHI_CHOICES,
)
from .reservation_service import (
    create_temple_seva_reservation,
    create_home_pooja_reservation,
    check_and_expire_booking,
    cancel_booking_reservation,
    release_all_expired_reservations,
)


# ==============================================================================
# 0. PRODUCTION HEALTH CHECK ENDPOINT
# ==============================================================================

def healthz(request):
    """Lightweight health check verifying Django + PostgreSQL connectivity."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        response = JsonResponse({"status": "ok", "database": "postgresql"}, status=200)
    except Exception:
        response = JsonResponse({"status": "error", "database": "unavailable"}, status=503)
    response["Cache-Control"] = "no-store"
    return response


# ==============================================================================
# 1. HOMEPAGE VIEW
# ==============================================================================

def home(request):
    """
    Commercial homepage with South Indian devotional aesthetics.
    Displays city selector, featured temple sevas, popular home poojas,
    and verified upcoming sacred events directly from PostgreSQL.
    """
    cities = City.objects.filter(is_active=True).order_by("name")
    selected_city_id = request.GET.get("city")
    selected_city = None

    sevas_qs = TempleSeva.objects.filter(
        is_active=True,
        temple__is_active=True,
        temple__is_verified=True
    ).select_related("temple", "temple__city")

    if selected_city_id and selected_city_id.isdigit():
        sevas_qs = sevas_qs.filter(temple__city_id=int(selected_city_id))
        selected_city = cities.filter(id=int(selected_city_id)).first()

    featured_sevas = sevas_qs[:4]
    popular_poojas = HomePooja.objects.filter(is_active=True)[:4]

    today = timezone.now().date()
    upcoming_events = SacredEvent.objects.filter(
        is_verified=True,
        event_date__gte=today
    ).select_related("city", "temple").order_by("event_date")[:3]

    return render(
        request,
        "home.html",
        {
            "cities": cities,
            "selected_city": selected_city,
            "selected_city_id": int(selected_city_id) if selected_city_id and selected_city_id.isdigit() else None,
            "featured_sevas": featured_sevas,
            "popular_poojas": popular_poojas,
            "upcoming_events": upcoming_events,
        }
    )


# ==============================================================================
# 2. DIVISION A — TEMPLE SEVAS VIEWS
# ==============================================================================

def sevas(request):
    """
    Temple Sevas catalog with City and Category filtering.
    Dynamically queried from PostgreSQL with clean empty states.
    """
    cities = City.objects.filter(is_active=True).order_by("name")
    categories = TempleSeva.CATEGORY_CHOICES

    temples_qs = Temple.objects.filter(
        is_active=True,
        is_verified=True
    ).select_related("city").order_by("name")

    sevas_qs = TempleSeva.objects.filter(
        is_active=True,
        temple__is_active=True,
        temple__is_verified=True
    ).select_related("temple", "temple__city")

    selected_city_id = request.GET.get("city")
    selected_temple_id = request.GET.get("temple")
    selected_category = request.GET.get("category")
    search_query = request.GET.get("q", "").strip()

    if selected_city_id and selected_city_id.isdigit():
        city_id_int = int(selected_city_id)
        sevas_qs = sevas_qs.filter(temple__city_id=city_id_int)
        temples_qs = temples_qs.filter(city_id=city_id_int)

    if selected_temple_id and selected_temple_id.isdigit():
        sevas_qs = sevas_qs.filter(temple_id=int(selected_temple_id))

    if selected_category:
        sevas_qs = sevas_qs.filter(category=selected_category)

    if search_query:
        sevas_qs = sevas_qs.filter(
            Q(title__icontains=search_query) |
            Q(description__icontains=search_query) |
            Q(temple__name__icontains=search_query) |
            Q(temple__deity__icontains=search_query)
        )

    selected_temple = None
    if selected_temple_id and selected_temple_id.isdigit():
        selected_temple = temples_qs.filter(id=int(selected_temple_id)).first()

    return render(
        request,
        "sevas.html",
        {
            "sevas": sevas_qs,
            "cities": cities,
            "temples": temples_qs,
            "categories": categories,
            "selected_city_id": int(selected_city_id) if selected_city_id and selected_city_id.isdigit() else None,
            "selected_temple_id": int(selected_temple_id) if selected_temple_id and selected_temple_id.isdigit() else None,
            "selected_temple": selected_temple,
            "selected_category": selected_category,
            "search_query": search_query,
            "total_count": sevas_qs.count(),
        }
    )


def seva_detail(request, seva_id):
    """Detail view for an individual Temple Seva."""
    seva = get_object_or_404(
        TempleSeva.objects.select_related("temple", "temple__city", "temple__service_area"),
        id=seva_id,
        is_active=True,
        temple__is_active=True,
        temple__is_verified=True,
    )
    return render(
        request,
        "seva_detail.html",
        {
            "seva": seva,
        }
    )


# ==============================================================================
# 3. DIVISION B — HOME POOJAS VIEWS
# ==============================================================================

def poojas(request):
    """
    Home Poojas catalog with Category and text filtering.
    Independent workflow and service location details for Mysuru & Bengaluru.
    """
    categories = HomePooja.CATEGORY_CHOICES
    cities = City.objects.filter(is_active=True).order_by("name")

    poojas_qs = HomePooja.objects.filter(is_active=True)

    selected_category = request.GET.get("category")
    search_query = request.GET.get("q", "").strip()

    if selected_category:
        poojas_qs = poojas_qs.filter(category=selected_category)

    if search_query:
        poojas_qs = poojas_qs.filter(
            Q(title__icontains=search_query) |
            Q(purpose__icontains=search_query) |
            Q(samagri_list__icontains=search_query)
        )

    return render(
        request,
        "poojas.html",
        {
            "poojas": poojas_qs,
            "categories": categories,
            "cities": cities,
            "selected_category": selected_category,
            "search_query": search_query,
            "total_count": poojas_qs.count(),
        }
    )


def pooja_detail(request, pooja_id):
    """Detail view for an individual Home Pooja ritual."""
    pooja = get_object_or_404(
        HomePooja,
        id=pooja_id,
        is_active=True
    )
    cities = City.objects.filter(is_active=True).order_by("name")
    return render(
        request,
        "pooja_detail.html",
        {
            "pooja": pooja,
            "cities": cities,
        }
    )


# ==============================================================================
# 4. SACRED CALENDAR VIEW
# ==============================================================================

def calendar(request):
    """
    Sacred Religious Events Calendar.
    Strictly displays verified Panchanga dates, separating upcoming and past events.
    """
    today = timezone.now().date()
    cities = City.objects.filter(is_active=True).order_by("name")
    selected_city_id = request.GET.get("city")

    events_qs = SacredEvent.objects.filter(is_verified=True).select_related("city", "temple")

    if selected_city_id and selected_city_id.isdigit():
        events_qs = events_qs.filter(Q(city_id=int(selected_city_id)) | Q(city__isnull=True))

    upcoming_events = events_qs.filter(event_date__gte=today).order_by("event_date")
    past_events = events_qs.filter(event_date__lt=today).order_by("-event_date")[:10]

    return render(
        request,
        "calendar.html",
        {
            "upcoming_events": upcoming_events,
            "past_events": past_events,
            "cities": cities,
            "selected_city_id": int(selected_city_id) if selected_city_id and selected_city_id.isdigit() else None,
            "today": today,
        }
    )


# ==============================================================================
# 5. INFORMATIONAL & LEGAL POLICY VIEWS
# ==============================================================================

def about(request):
    """About Us page reflecting authentic commercial business identity."""
    cities = City.objects.filter(is_active=True).order_by("name")
    return render(request, "about.html", {"cities": cities})


def contact(request):
    """Contact page with genuine CSRF-protected POST enquiry handling and helpdesk details."""
    cities = City.objects.filter(is_active=True).order_by("name")
    if request.method == "POST":
        form = ContactEnquiryForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            enquiry = ContactEnquiry.objects.create(
                name=cd["name"].strip(),
                phone_number=cd["phone_number"],
                email=(cd.get("email") or "").strip(),
                city=cd.get("city"),
                category=cd["category"],
                subject=(cd.get("subject") or "").strip(),
                message=cd["message"].strip(),
            )
            # Deliver email notification only when production SMTP credentials are configured
            if (
                getattr(settings, "EMAIL_BACKEND", "") != "django.core.mail.backends.console.EmailBackend"
                and getattr(settings, "EMAIL_HOST_USER", "")
            ):
                try:
                    send_mail(
                        subject=f"[DivyaSeva Enquiry #{enquiry.id}] {enquiry.subject or enquiry.get_category_display()}",
                        message=(
                            f"New devotee enquiry (#{enquiry.id}) in category {enquiry.get_category_display()}.\n"
                            f"City: {enquiry.city.name if enquiry.city else 'Not specified'}\n"
                            "Please review in the DivyaSeva Operations Admin."
                        ),
                        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "support@divyaseva.com"),
                        recipient_list=[getattr(settings, "DIVYASEVA_SUPPORT_EMAIL", "support@divyaseva.com")],
                        fail_silently=True,
                    )
                except Exception:
                    pass

            messages.success(
                request,
                f"Namaskara, {enquiry.name}! Your enquiry (Ref #{enquiry.id}) has been recorded. "
                f"Our coordinator will reach out shortly, or call {getattr(settings, 'DIVYASEVA_CONTACT_PHONE', '+91 95907 14597')}."
            )
            return redirect("contact")
        messages.error(request, "Please correct the highlighted fields before submitting your enquiry.")
    else:
        form = ContactEnquiryForm()

    return render(request, "contact.html", {"cities": cities, "form": form})


def privacy(request):
    """Privacy Policy page."""
    return render(request, "privacy.html")


def terms(request):
    """Terms and Conditions page."""
    return render(request, "terms.html")


def refund(request):
    """Cancellation and Refund Policy page."""
    return render(request, "refund.html")


def services(request):
    """High-level service directory linking to Division A and Division B."""
    return render(request, "services.html")


# ==============================================================================
# 6. PRESERVED LEGACY VIEWS (Maintained for Backwards Compatibility)
# ==============================================================================

def nagapanchami(request):
    return render(request, "nagapanchami.html")


def varamahalakshmi(request):
    return render(request, "varamahalakshmi.html")


def _get_safe_redirect_target(request, default="dashboard"):
    """Validates redirect target against host/scheme rules to prevent open redirects."""
    candidate = (request.POST.get("next") or request.GET.get("next") or "").strip()
    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return default


def individual(request):
    """Retired legacy package booking endpoint; blocks anonymous LEGACY_PACKAGE creation."""
    if request.method == "POST":
        return HttpResponseForbidden(
            "Direct legacy package booking creation has been retired. Please sign in and book through Temple Sevas or Home Poojas."
        )
    messages.info(
        request,
        "Legacy individual packages have been retired. Please browse our verified Temple Sevas or Home Poojas."
    )
    return redirect("sevas")


def family(request):
    return render(request, "family.html")


def payment(request, booking_id):
    booking = get_object_or_404(Booking, booking_id=booking_id)
    # Security Guard: Direct unverified frontend marking of PAID/CONFIRMED is prohibited.
    # Commercial architecture requires verified payment gateway processing (Phase 7).
    if request.method == "POST":
        return HttpResponseForbidden(
            "Direct payment marking is prohibited. Real-world devotional bookings require verified payment gateway processing."
        )
    return redirect("booking_detail", booking_id=booking.booking_id)


@login_required
def success(request, booking_id):
    """Protected legacy confirmation route enforcing authentication and booking ownership."""
    booking = get_object_or_404(Booking, booking_id=booking_id)
    if booking.customer != request.user and not request.user.is_staff:
        raise PermissionDenied("Access Denied: You do not have permission to view this booking confirmation.")
    if booking.payment_status != "PAID":
        messages.warning(request, "Payment has not been verified for this booking yet.")
        return redirect("booking_detail", booking_id=booking.booking_id)
    return render(request, "success.html", {"booking": booking})


# ==============================================================================
# 7. CUSTOMER AUTHENTICATION & PROFILE VIEWS (Phase 5)
# ==============================================================================

def register_view(request):
    """Devotee customer registration creating auth.User and CustomerProfile."""
    if request.user.is_authenticated:
        return redirect("dashboard")

    cities = City.objects.filter(is_active=True).order_by("name")
    if request.method == "POST":
        form = CustomerRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(
                request,
                f"Namaskara, {user.first_name or user.username}! Your devotee account has been created."
            )
            return redirect(_get_safe_redirect_target(request, default="dashboard"))
    else:
        form = CustomerRegistrationForm()

    return render(request, "auth/register.html", {"form": form, "cities": cities})


def login_view(request):
    """Devotee login supporting mobile number, email, or username."""
    if request.user.is_authenticated:
        return redirect("dashboard")

    if request.method == "POST":
        form = CustomerLoginForm(request.POST)
        if form.is_valid():
            login(request, form.user)
            messages.success(
                request,
                f"Welcome back, {form.user.first_name or form.user.username}!"
            )
            return redirect(_get_safe_redirect_target(request, default="dashboard"))
    else:
        form = CustomerLoginForm()

    return render(request, "auth/login.html", {"form": form})


def logout_view(request):
    """Secure customer logout."""
    logout(request)
    messages.info(request, "You have been securely signed out. May your day be blessed.")
    return redirect("home")


@login_required
def profile_view(request):
    """View and edit customer profile, phone number, and residential address."""
    profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
    cities = City.objects.filter(is_active=True).order_by("name")

    if request.method == "POST":
        form = CustomerProfileUpdateForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile details have been successfully updated.")
            return redirect("customer_profile")
    else:
        form = CustomerProfileUpdateForm(instance=profile)

    return render(request, "auth/profile.html", {"form": form, "cities": cities})


# ==============================================================================
# 8. CUSTOMER DASHBOARD & BOOKING DETAILS (Phase 5)
# ==============================================================================

@login_required
def dashboard_view(request):
    """
    Customer dashboard displaying booking history, active reservations, and status filters.
    Strictly queries only bookings owned by the authenticated customer.
    """
    bookings_qs = Booking.objects.filter(
        customer=request.user
    ).select_related(
        "city",
        "temple_detail__temple_seva__temple",
        "home_pooja_detail__home_pooja"
    ).order_by("-created_at")

    # Auto-expire any pending reservations past their 15-minute window
    for b in bookings_qs:
        if b.fulfilment_status == "PENDING_PAYMENT":
            check_and_expire_booking(b)

    counts = {
        "all": bookings_qs.count(),
        "pending": bookings_qs.filter(fulfilment_status="PENDING_PAYMENT").count(),
        "confirmed": bookings_qs.filter(fulfilment_status="CONFIRMED").count(),
        "scheduled": bookings_qs.filter(fulfilment_status__in=["ASSIGNED", "SCHEDULED", "IN_PROGRESS"]).count(),
        "completed": bookings_qs.filter(fulfilment_status="COMPLETED").count(),
        "cancelled": bookings_qs.filter(fulfilment_status__in=["CANCELLED", "EXPIRED"]).count(),
    }

    current_tab = request.GET.get("tab", "all").lower()
    if current_tab == "pending":
        filtered_bookings = bookings_qs.filter(fulfilment_status="PENDING_PAYMENT")
    elif current_tab == "confirmed":
        filtered_bookings = bookings_qs.filter(fulfilment_status="CONFIRMED")
    elif current_tab == "scheduled":
        filtered_bookings = bookings_qs.filter(fulfilment_status__in=["ASSIGNED", "SCHEDULED", "IN_PROGRESS"])
    elif current_tab == "completed":
        filtered_bookings = bookings_qs.filter(fulfilment_status="COMPLETED")
    elif current_tab == "cancelled":
        filtered_bookings = bookings_qs.filter(fulfilment_status__in=["CANCELLED", "EXPIRED"])
    else:
        current_tab = "all"
        filtered_bookings = bookings_qs

    return render(
        request,
        "dashboard/dashboard.html",
        {
            "bookings": filtered_bookings,
            "counts": counts,
            "current_tab": current_tab,
        }
    )


@login_required
def booking_detail_view(request, booking_id):
    """
    Individual booking detail view with 15-minute countdown and devotee Sankalpa breakdown.
    Guards customer authorization: devotees can only inspect their own bookings.
    """
    booking = get_object_or_404(
        Booking.objects.select_related(
            "city",
            "customer",
            "temple_detail__temple_seva__temple",
            "home_pooja_detail__home_pooja",
            "home_pooja_detail__priest_availability",
            "prasadam_dispatch",
            "payment",
        ).prefetch_related("devotees", "ritual_videos", "assignments__priest", "notification_logs"),
        booking_id=booking_id
    )

    # Authorization guard: customers can only view their own bookings
    if booking.customer and booking.customer != request.user and not request.user.is_staff:
        raise PermissionDenied("Access Denied: You do not have permission to view another customer's booking.")

    # Check 15-minute expiration
    check_and_expire_booking(booking)

    remaining_seconds = 0
    if booking.fulfilment_status == "PENDING_PAYMENT" and booking.reservation_expires_at:
        diff = (booking.reservation_expires_at - timezone.now()).total_seconds()
        remaining_seconds = max(0, int(diff))

    # Phase 9: Verified customer videos with temporary signed download URLs, priest assignment, and prasadam tracking
    from .video_views import generate_signed_video_download_url

    customer_videos = list(
        booking.ritual_videos.filter(
            is_customer_visible=True,
            delivery_status="DELIVERED"
        ).order_by("-uploaded_at")
    )
    for v in customer_videos:
        v.signed_download_url = generate_signed_video_download_url(request.user, v)

    active_assignment = booking.assignments.filter(is_active=True).select_related("priest").first()
    prasadam_dispatch = getattr(booking, "prasadam_dispatch", None)
    payment_record = getattr(booking, "payment", None)
    customer_notifications = booking.notification_logs.filter(recipient_type="CUSTOMER").order_by("-created_at")[:10]

    return render(
        request,
        "dashboard/booking_detail.html",
        {
            "booking": booking,
            "remaining_seconds": remaining_seconds,
            "customer_videos": customer_videos,
            "active_assignment": active_assignment,
            "prasadam_dispatch": prasadam_dispatch,
            "payment_record": payment_record,
            "customer_notifications": customer_notifications,
        }
    )


@login_required
def cancel_booking_view(request, booking_id):
    """Allows customer to cancel an active or pending reservation and release the held slot."""
    booking = get_object_or_404(Booking, booking_id=booking_id, customer=request.user)
    if request.method == "POST":
        success = cancel_booking_reservation(booking, customer=request.user)
        if success:
            messages.success(
                request,
                f"Booking reservation {booking.reference_id} was successfully cancelled and the held slot has been released."
            )
        else:
            messages.warning(request, "This booking cannot be cancelled in its current status.")
        return redirect("dashboard")

    return redirect("booking_detail", booking_id=booking.booking_id)


# ==============================================================================
# 9. MULTI-STEP DEVOTEE BOOKING ENGINES (Phase 5)
# ==============================================================================

def book_seva_view(request, seva_id=None):
    """
    Division A: Multi-step Temple Seva booking workflow.
    Select City -> Select Verified Temple -> Select Seva -> Select Date & Quota ->
    Devotee Sankalpa Details -> Optional Prasadam -> Review -> Create 15-min Reservation.
    """
    if not request.user.is_authenticated:
        messages.info(request, "Please sign in or register to reserve your Temple Seva.")
        next_url = request.get_full_path()
        return redirect(f"/login/?next={next_url}")

    seva = None
    if seva_id:
        seva = get_object_or_404(
            TempleSeva.objects.select_related("temple", "temple__city"),
            id=seva_id,
            is_active=True,
            temple__is_active=True,
            temple__is_verified=True,
        )

    cities = City.objects.filter(is_active=True).order_by("name")
    temples = Temple.objects.filter(
        is_active=True,
        is_verified=True,
    ).select_related("city").order_by("city__name", "name")
    all_sevas = TempleSeva.objects.filter(
        is_active=True,
        temple__is_active=True,
        temple__is_verified=True,
    ).select_related("temple", "temple__city").order_by("temple__name", "base_price")

    if request.method == "POST":
        target_seva = seva
        if not target_seva:
            target_seva_id = request.POST.get("seva_id")
            if not target_seva_id:
                messages.error(request, "Please select a Temple Seva.")
                return redirect("book_seva")
            target_seva = get_object_or_404(
                TempleSeva.objects.select_related("temple", "temple__city"),
                id=target_seva_id,
                is_active=True,
                temple__is_active=True,
                temple__is_verified=True,
            )

        posted_temple_id = request.POST.get("temple_id")
        posted_city_id = request.POST.get("city_id")
        if posted_temple_id and str(target_seva.temple_id) != str(posted_temple_id):
            messages.error(request, "Selected seva does not belong to the chosen temple.")
            return redirect("book_seva")
        if posted_city_id and str(target_seva.temple.city_id) != str(posted_city_id):
            messages.error(request, "Selected temple does not belong to the chosen city.")
            return redirect("book_seva")

        form = TempleSevaBookingForm(request.POST)
        if form.is_valid():
            # Parse dynamic family members (collecting Name, Relationship, Gotra, Nakshatra, Rashi)
            names = request.POST.getlist("family_name[]")
            rels = request.POST.getlist("family_rel[]")
            gotras = request.POST.getlist("family_gotra[]")
            nakshatras = request.POST.getlist("family_nakshatra[]")
            rashis = request.POST.getlist("family_rashi[]")
            family_members = []
            for i in range(len(names)):
                n = names[i].strip()
                if n:
                    family_members.append({
                        "full_name": n,
                        "relationship": rels[i].strip() if i < len(rels) else "",
                        "gotra": gotras[i].strip() if i < len(gotras) else "",
                        "nakshatra": nakshatras[i].strip() if i < len(nakshatras) else "",
                        "rashi": rashis[i].strip() if i < len(rashis) else "",
                    })

            try:
                booking = create_temple_seva_reservation(
                    customer=request.user,
                    temple_seva=target_seva,
                    service_date=form.cleaned_data["service_date"],
                    devotee_data={
                        "full_name": form.cleaned_data["full_name"],
                        "gotra": form.cleaned_data.get("gotra", ""),
                        "nakshatra": form.cleaned_data.get("nakshatra", ""),
                        "rashi": form.cleaned_data.get("rashi", ""),
                        "mobile": form.cleaned_data["mobile"],
                        "email": form.cleaned_data["email"],
                        "address": form.cleaned_data.get("address", ""),
                    },
                    family_members=family_members,
                    includes_prasad=form.cleaned_data.get("includes_prasad", False),
                    delivery_address=form.cleaned_data.get("delivery_address", ""),
                    special_instructions=form.cleaned_data.get("special_instructions", ""),
                )
                messages.success(
                    request,
                    f"Temporary reservation {booking.reference_id} created! Slot held for 15 minutes."
                )
                return redirect("booking_checkout", booking_id=booking.booking_id)
            except ValidationError as e:
                err_msg = e.message if hasattr(e, "message") else str(e)
                messages.error(request, err_msg)
    else:
        # Pre-fill devotee details if customer profile exists
        initial_data = {}
        if hasattr(request.user, "customer_profile"):
            initial_data["full_name"] = request.user.get_full_name() or request.user.username
            initial_data["email"] = request.user.email
            initial_data["mobile"] = request.user.customer_profile.phone_number or ""
            initial_data["address"] = request.user.customer_profile.default_address
        form = TempleSevaBookingForm(initial=initial_data)

    wizard_catalog_data = {
        "temples": [
            {
                "id": t.id,
                "name": t.name,
                "city_id": t.city_id,
                "city_name": t.city.name,
                "deity": t.deity,
            }
            for t in temples
        ],
        "sevas": [
            {
                "id": s.id,
                "temple_id": s.temple_id,
                "city_id": s.temple.city_id,
                "title": s.title,
                "category": s.get_category_display(),
                "description": s.description,
                "duration": s.duration_minutes,
                "price": float(s.base_price),
                "is_prasad_available": bool(s.is_prasad_available),
                "prasad_extra_charge": float(s.prasad_extra_charge),
                "includes_video_recording": bool(s.includes_video_recording),
            }
            for s in all_sevas
        ],
    }

    min_date = timezone.now().date().isoformat()
    return render(
        request,
        "booking/book_seva.html",
        {
            "seva": seva,
            "form": form,
            "cities": cities,
            "temples": temples,
            "all_sevas": all_sevas,
            "wizard_catalog_data": wizard_catalog_data,
            "min_date": min_date,
            "nakshatra_choices": NAKSHATRA_CHOICES,
            "rashi_choices": RASHI_CHOICES,
        }
    )


def book_pooja_view(request, pooja_id=None):
    """
    Division B: Multi-step Home Pooja booking workflow.
    Select City -> Select Home Pooja -> Select Muhurtham -> Residential Address ->
    Yajamana Sankalpa Details -> Samagri Selection -> Review -> Create 15-min Reservation.
    """
    if not request.user.is_authenticated:
        messages.info(request, "Please sign in or register to reserve a Home Pooja.")
        next_url = request.get_full_path()
        return redirect(f"/login/?next={next_url}")

    pooja = None
    if pooja_id:
        pooja = get_object_or_404(HomePooja, id=pooja_id, is_active=True)

    cities = City.objects.filter(is_active=True).order_by("name")
    all_poojas = HomePooja.objects.filter(is_active=True).prefetch_related("service_areas").order_by("title")

    if request.method == "POST":
        target_pooja = pooja
        if not target_pooja:
            target_pooja_id = request.POST.get("pooja_id")
            if not target_pooja_id:
                messages.error(request, "Please select a Home Pooja.")
                return redirect("book_pooja")
            target_pooja = get_object_or_404(HomePooja, id=target_pooja_id, is_active=True)

        city_id = request.POST.get("city_id")
        if not city_id:
            messages.error(request, "Please select a service city.")
            return redirect("book_pooja")
        city = get_object_or_404(City, id=city_id, is_active=True)

        if target_pooja.service_areas.exists() and not target_pooja.service_areas.filter(city=city, is_active=True).exists():
            messages.error(request, f"'{target_pooja.title}' is not currently offered in {city.name}.")
            return redirect("book_pooja")

        form = HomePoojaBookingForm(request.POST)
        if form.is_valid():
            names = request.POST.getlist("family_name[]")
            rels = request.POST.getlist("family_rel[]")
            gotras = request.POST.getlist("family_gotra[]")
            nakshatras = request.POST.getlist("family_nakshatra[]")
            rashis = request.POST.getlist("family_rashi[]")
            family_members = []
            for i in range(len(names)):
                n = names[i].strip()
                if n:
                    family_members.append({
                        "full_name": n,
                        "relationship": rels[i].strip() if i < len(rels) else "",
                        "gotra": gotras[i].strip() if i < len(gotras) else "",
                        "nakshatra": nakshatras[i].strip() if i < len(nakshatras) else "",
                        "rashi": rashis[i].strip() if i < len(rashis) else "",
                    })

            try:
                booking = create_home_pooja_reservation(
                    customer=request.user,
                    home_pooja=target_pooja,
                    city=city,
                    service_date=form.cleaned_data["service_date"],
                    service_time=form.cleaned_data["service_time"],
                    residential_address_data={
                        "service_address": form.cleaned_data["service_address"],
                        "landmark": form.cleaned_data.get("landmark", ""),
                        "pincode": form.cleaned_data["pincode"],
                    },
                    devotee_data={
                        "full_name": form.cleaned_data["full_name"],
                        "gotra": form.cleaned_data.get("gotra", ""),
                        "nakshatra": form.cleaned_data.get("nakshatra", ""),
                        "rashi": form.cleaned_data.get("rashi", ""),
                        "mobile": form.cleaned_data["mobile"],
                        "email": form.cleaned_data["email"],
                    },
                    family_members=family_members,
                    samagri_choice=form.cleaned_data.get("samagri_arranged_by", "CUSTOMER"),
                    special_instructions=form.cleaned_data.get("special_instructions", ""),
                )
                messages.success(
                    request,
                    f"Temporary reservation {booking.reference_id} created! Slot held for 15 minutes."
                )
                return redirect("booking_checkout", booking_id=booking.booking_id)
            except ValidationError as e:
                err_msg = e.message if hasattr(e, "message") else str(e)
                messages.error(request, err_msg)
    else:
        initial_data = {}
        if hasattr(request.user, "customer_profile"):
            initial_data["full_name"] = request.user.get_full_name() or request.user.username
            initial_data["email"] = request.user.email
            initial_data["mobile"] = request.user.customer_profile.phone_number or ""
            initial_data["service_address"] = request.user.customer_profile.default_address
        form = HomePoojaBookingForm(initial=initial_data)

    pooja_catalog_data = {
        "poojas": [
            {
                "id": p.id,
                "title": p.title,
                "category": p.get_category_display(),
                "purpose": p.purpose,
                "samagri_list": p.samagri_list,
                "duration": p.approximate_duration_minutes,
                "price": float(p.base_price),
                "includes_video_recording": bool(p.includes_video_recording),
                "city_ids": list(p.service_areas.filter(is_active=True).values_list("city_id", flat=True).distinct()),
            }
            for p in all_poojas
        ]
    }

    min_date = timezone.now().date().isoformat()
    selected_city_id = None
    if hasattr(request.user, "customer_profile") and request.user.customer_profile.default_city_id:
        selected_city_id = request.user.customer_profile.default_city_id

    return render(
        request,
        "booking/book_pooja.html",
        {
            "pooja": pooja,
            "form": form,
            "cities": cities,
            "all_poojas": all_poojas,
            "pooja_catalog_data": pooja_catalog_data,
            "min_date": min_date,
            "selected_city_id": selected_city_id,
            "nakshatra_choices": NAKSHATRA_CHOICES,
            "rashi_choices": RASHI_CHOICES,
        }
    )


# ==============================================================================
# 10. REAL-TIME AVAILABILITY API ENDPOINTS (Phase 5 + Phase 10.3 Hardening)
# ==============================================================================

def api_temple_availability(request):
    """
    Returns real-time quota availability for a verified, active temple seva and date.
    Releases expired pending holds before computing remaining quota.
    """
    seva_id = request.GET.get("seva_id")
    date_str = request.GET.get("date")

    if not seva_id or not date_str:
        return JsonResponse({"error": "Missing seva_id or date"}, status=400)

    try:
        parsed_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return JsonResponse({"error": "Invalid date format. Expected YYYY-MM-DD."}, status=400)

    if parsed_date < timezone.now().date():
        return JsonResponse({"is_open": False, "max_bookings": 0, "booked_count": 0, "remaining": 0, "available": False, "reason": "Past date"})

    try:
        seva = TempleSeva.objects.get(
            id=seva_id,
            is_active=True,
            temple__is_active=True,
            temple__is_verified=True,
        )
    except TempleSeva.DoesNotExist:
        return JsonResponse({"error": "Verified active seva not found"}, status=404)

    now = timezone.now()
    for overdue in Booking.objects.filter(
        division="TEMPLE_SEVA",
        temple_detail__temple_seva=seva,
        service_date=parsed_date,
        fulfilment_status="PENDING_PAYMENT",
        payment_status="PENDING",
        reservation_expires_at__lte=now,
    ):
        check_and_expire_booking(overdue)

    avail = TempleSevaAvailability.objects.filter(temple_seva=seva, date=parsed_date).first()
    if avail:
        remaining = max(0, avail.max_bookings - avail.booked_count)
        return JsonResponse({
            "is_open": avail.is_open,
            "max_bookings": avail.max_bookings,
            "booked_count": avail.booked_count,
            "remaining": remaining,
            "available": avail.is_open and remaining > 0,
        })
    else:
        return JsonResponse({
            "is_open": True,
            "max_bookings": 50,
            "booked_count": 0,
            "remaining": 50,
            "available": True,
        })


def api_priest_availability(request):
    """
    Returns genuine available verified priest slots strictly matching city, date, and optional time.
    """
    city_id = request.GET.get("city_id")
    date_str = request.GET.get("date")
    time_str = (request.GET.get("time") or "").strip()

    if not city_id or not date_str:
        return JsonResponse({"error": "Missing city_id or date"}, status=400)

    try:
        parsed_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        city_id_int = int(city_id)
    except ValueError:
        return JsonResponse({"error": "Invalid city_id or date format."}, status=400)

    if parsed_date < timezone.now().date():
        return JsonResponse({
            "city_id": city_id_int,
            "date": date_str,
            "available_slots": [],
            "has_availability": False,
            "matches_requested_time": False,
        })

    now = timezone.now()
    for overdue in Booking.objects.filter(
        division="HOME_POOJA",
        city_id=city_id_int,
        service_date=parsed_date,
        fulfilment_status="PENDING_PAYMENT",
        payment_status="PENDING",
        reservation_expires_at__lte=now,
    ):
        check_and_expire_booking(overdue)

    slots_qs = PriestAvailability.objects.filter(
        Q(priest__service_areas__city_id=city_id_int) | Q(priest__city_id=city_id_int),
        priest__is_active=True,
        priest__is_verified=True,
        slot_type="AVAILABLE",
        date=parsed_date,
        is_booked=False,
    )

    slots = list(slots_qs.values("start_time", "end_time").distinct().order_by("start_time"))
    slot_list = [f"{s['start_time'].strftime('%H:%M')} – {s['end_time'].strftime('%H:%M')}" for s in slots]

    matches_time = len(slot_list) > 0
    if time_str:
        try:
            req_time = datetime.strptime(time_str[:5], "%H:%M").time()
            matches_time = any(s["start_time"] <= req_time <= s["end_time"] for s in slots)
        except ValueError:
            matches_time = False

    return JsonResponse({
        "city_id": city_id_int,
        "date": date_str,
        "available_slots": slot_list,
        "has_availability": len(slot_list) > 0,
        "matches_requested_time": matches_time,
    })

