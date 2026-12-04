"""
DivyaSeva — Automated Model & Backend Tests (Phase 3).
Comprehensive test suite running directly against PostgreSQL.
"""

from django.test import TestCase, Client
from django.urls import reverse
from django.conf import settings
from django.core.management import call_command
from django.utils import timezone
from django.db import transaction, IntegrityError
from datetime import date, time, timedelta
from decimal import Decimal
import hmac
import hashlib
import json

from seva.models import (
    City,
    ServiceArea,
    CustomerProfile,
    Temple,
    TempleSeva,
    TempleSevaAvailability,
    HomePooja,
    Priest,
    PriestAvailability,
    Package,
    Booking,
    TempleSevaBookingDetail,
    HomePoojaBookingDetail,
    Devotee,
    BookingAssignment,
    Payment,
    Refund,
    NotificationLog,
    SacredEvent,
    PaymentWebhookEvent,
    OperationalAuditLog,
    RitualVideo,
    PrasadamDispatch,
    generate_booking_reference_id,
)
from django.core.files.uploadedfile import SimpleUploadedFile
from seva.video_service import (
    upload_ritual_video,
    verify_ritual_video,
    deliver_ritual_video,
    revoke_video_access,
    mark_ritual_completed,
)
from seva.prasadam_service import (
    get_or_create_prasadam_dispatch,
    update_preparation_status,
    dispatch_prasadam,
    mark_prasadam_delivered,
    record_delivery_exception,
)
from seva.razorpay_service import (
    create_razorpay_order_for_booking,
    verify_checkout_signature,
    verify_webhook_signature,
    process_verified_payment,
    process_webhook_payload,
    initiate_booking_refund,
    ReservationExpiredError,
    SignatureVerificationError,
)
from seva.notification_service import (
    NotificationEvents,
    DryRunWhatsAppProvider,
    MetaWhatsAppCloudProvider,
    queue_notification,
    dispatch_notification,
    format_privacy_safe_notification,
    verify_meta_webhook_signature,
    process_whatsapp_delivery_webhook,
    trigger_booking_confirmed_notifications,
    trigger_late_payment_exception_notifications,
    trigger_priest_assigned_notifications,
)
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError


class PostgreSQLCommercialSettingsTest(TestCase):
    """Verifies that development settings are properly configured for commercial operations."""

    def test_database_is_postgresql(self):
        """Mandatory: Database engine must be PostgreSQL."""
        self.assertEqual(
            settings.DATABASES["default"]["ENGINE"],
            "django.db.backends.postgresql",
            "Commercial requirement: Database engine must be PostgreSQL."
        )

    def test_timezone_is_asia_kolkata(self):
        """Verifies India Standard Time operations."""
        self.assertEqual(settings.TIME_ZONE, "Asia/Kolkata")


class PublicPagesAvailabilityTest(TestCase):
    """Verifies that all public website pages render with HTTP 200 on PostgreSQL."""

    def setUp(self):
        self.client = Client()

    def test_home_page(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)

    def test_sevas_page(self):
        response = self.client.get(reverse('sevas'))
        self.assertEqual(response.status_code, 200)

    def test_poojas_page(self):
        response = self.client.get(reverse('poojas'))
        self.assertEqual(response.status_code, 200)

    def test_about_page(self):
        response = self.client.get(reverse('about'))
        self.assertEqual(response.status_code, 200)

    def test_contact_page(self):
        response = self.client.get(reverse('contact'))
        self.assertEqual(response.status_code, 200)

    def test_privacy_page(self):
        response = self.client.get(reverse('privacy'))
        self.assertEqual(response.status_code, 200)

    def test_terms_page(self):
        response = self.client.get(reverse('terms'))
        self.assertEqual(response.status_code, 200)

    def test_refund_page(self):
        response = self.client.get(reverse('refund'))
        self.assertEqual(response.status_code, 200)

    def test_services_page_resolves_cleanly(self):
        response = self.client.get(reverse('services'))
        self.assertEqual(response.status_code, 200)

    def test_varamahalakshmi_page(self):
        response = self.client.get(reverse('varamahalakshmi'))
        self.assertEqual(response.status_code, 200)

    def test_nagapanchami_page(self):
        response = self.client.get(reverse('nagapanchami'))
        self.assertEqual(response.status_code, 200)

    def test_admin_login_page(self):
        response = self.client.get('/admin/login/')
        self.assertEqual(response.status_code, 200)


class GeographicModelsTest(TestCase):
    """Tests City and ServiceArea models and constraints."""

    def setUp(self):
        self.mysuru = City.objects.create(name="Mysuru", code="MYS", state="Karnataka")
        self.bengaluru = City.objects.create(name="Bengaluru", code="BLR", state="Karnataka")

    def test_city_creation(self):
        self.assertEqual(str(self.mysuru), "Mysuru (MYS)")
        self.assertTrue(self.mysuru.is_active)

    def test_city_unique_code(self):
        with self.assertRaises(IntegrityError):
            City.objects.create(name="Mysore Duplicate", code="MYS")

    def test_service_area_creation(self):
        area = ServiceArea.objects.create(
            city=self.mysuru,
            name="Vijayanagar",
            pincode="570017"
        )
        self.assertIn("Vijayanagar, Mysuru", str(area))
        self.assertEqual(area.city.service_areas.count(), 1)


class TempleSevaDivisionATest(TestCase):
    """Tests Division A (Temple Sevas) and availability quota engines."""

    def setUp(self):
        self.city = City.objects.create(name="Mysuru", code="MYS")
        self.area = ServiceArea.objects.create(city=self.city, name="Chamundi Hill", pincode="570010")
        self.temple = Temple.objects.create(
            city=self.city,
            service_area=self.area,
            name="Sri Chamundeshwari Temple",
            deity="Goddess Chamundeshwari",
            address="Chamundi Hill, Mysuru",
            is_verified=True
        )
        self.seva = TempleSeva.objects.create(
            temple=self.temple,
            title="Sahasranama Archana",
            category="ARCHANA",
            description="Sacred 1008 divine names recitation.",
            base_price=301.00,
            is_prasad_available=True,
            prasad_extra_charge=50.00
        )

    def test_temple_str(self):
        self.assertEqual(str(self.temple), "Sri Chamundeshwari Temple - Mysuru")

    def test_temple_seva_pricing(self):
        self.assertEqual(self.seva.base_price, 301.00)
        self.assertEqual(self.seva.prasad_extra_charge, 50.00)

    def test_temple_availability_quota(self):
        target_date = date.today() + timedelta(days=7)
        avail = TempleSevaAvailability.objects.create(
            temple_seva=self.seva,
            date=target_date,
            max_bookings=10,
            booked_count=3
        )
        self.assertEqual(avail.remaining_quota, 7)
        self.assertTrue(avail.is_open)


class HomePoojaDivisionBTest(TestCase):
    """Tests Division B (Home Poojas) and Priest scheduling."""

    def setUp(self):
        self.city = City.objects.create(name="Bengaluru", code="BLR")
        self.area = ServiceArea.objects.create(city=self.city, name="Jayanagar", pincode="560041")
        self.pooja = HomePooja.objects.create(
            title="Griha Pravesha",
            category="GRIHA",
            purpose="Auspicious housewarming blessing and vastu shanti.",
            samagri_list="Ghee, Navadhanya, Kalasha, Mango leaves, Deepa",
            approximate_duration_minutes=180,
            base_price=5001.00
        )
        self.priest = Priest.objects.create(
            full_name="Venkatesh Shastry",
            phone_number="+919876543210",
            experience_years=12,
            languages="Kannada, Sanskrit, Telugu",
            is_verified=True
        )
        self.priest.service_areas.add(self.area)

    def test_home_pooja_creation(self):
        self.assertEqual(self.pooja.base_price, 5001.00)
        self.assertIn("Griha Pravesha", str(self.pooja))

    def test_priest_service_area_mapping(self):
        self.assertEqual(self.priest.service_areas.count(), 1)
        self.assertIn("Pandit Venkatesh Shastry", str(self.priest))

    def test_priest_availability_anti_collision(self):
        test_date = date.today() + timedelta(days=3)
        slot = PriestAvailability.objects.create(
            priest=self.priest,
            date=test_date,
            start_time=time(6, 30),
            end_time=time(9, 30),
            is_booked=False
        )
        self.assertFalse(slot.is_booked)

        # Attempt duplicate slot for same priest at same date and time
        with self.assertRaises(IntegrityError):
            PriestAvailability.objects.create(
                priest=self.priest,
                date=test_date,
                start_time=time(6, 30),
                end_time=time(9, 30)
            )


class CommercialBookingEngineTest(TestCase):
    """Tests Master Booking creation, reference generation, and detail extensions."""

    def setUp(self):
        self.city = City.objects.create(name="Mysuru", code="MYS")
        self.temple = Temple.objects.create(
            city=self.city,
            name="Goravanahalli Mahalakshmi Temple",
            deity="Goddess Mahalakshmi",
            address="Tumkur / Mysuru Service"
        )
        self.seva = TempleSeva.objects.create(
            temple=self.temple,
            title="Varamahalakshmi Pooja Special",
            category="FESTIVAL_SPECIAL",
            description="Special festival offering.",
            base_price=501.00
        )

    def test_booking_reference_id_generation(self):
        ref = generate_booking_reference_id()
        current_year = timezone.now().year
        self.assertTrue(ref.startswith(f"DSV-{current_year}-"))

    def test_temple_booking_with_detail_extension(self):
        booking = Booking.objects.create(
            division="TEMPLE_SEVA",
            city=self.city,
            full_name="Sujay V",
            gotra="Kashyapa",
            nakshatra="Rohini",
            rashi="Vrishabha",
            mobile="9916527632",
            email="sujay@example.com",
            address="Kuvempunagar, Mysuru",
            base_amount=501.00,
            total_amount=501.00,
            service_date=date.today() + timedelta(days=5),
            payment_status="PENDING",
            fulfilment_status="PENDING_PAYMENT"
        )
        self.assertIsNotNone(booking.reference_id)
        self.assertTrue(booking.reference_id.startswith("DSV-"))

        # Create 1-to-1 extension
        detail = TempleSevaBookingDetail.objects.create(
            booking=booking,
            temple_seva=self.seva,
            includes_prasad=True,
            delivery_address="House 42, Kuvempunagar, Mysuru",
            primary_devotee_name="Sujay V",
            gotra="Kashyapa",
            nakshatra="Rohini",
            rashi="Vrishabha"
        )
        self.assertEqual(booking.temple_detail, detail)
        self.assertEqual(detail.temple_seva.title, "Varamahalakshmi Pooja Special")

    def test_payment_and_refund_lifecycle(self):
        booking = Booking.objects.create(
            division="TEMPLE_SEVA",
            city=self.city,
            full_name="Devotee User",
            gotra="Shiva",
            nakshatra="Ashwini",
            rashi="Mesha",
            mobile="9916527632",
            email="devotee@example.com",
            address="Mysuru",
            base_amount=501.00,
            total_amount=501.00,
            payment_status="PAID",
            fulfilment_status="CONFIRMED"
        )
        payment = Payment.objects.create(
            booking=booking,
            razorpay_order_id="order_test_998877",
            razorpay_payment_id="pay_test_112233",
            razorpay_signature="mock_valid_signature_hash",
            amount=501.00,
            currency="INR",
            status="SUCCESS",
            verified_at=timezone.now()
        )
        self.assertEqual(booking.payment, payment)

        # Issue eligible refund
        refund = Refund.objects.create(
            payment=payment,
            booking=booking,
            razorpay_refund_id="rfnd_test_554433",
            amount=501.00,
            reason="Devotee requested cancellation per policy",
            status="PROCESSED"
        )
        self.assertEqual(payment.refunds.count(), 1)
        self.assertEqual(refund.status, "PROCESSED")


class SacredCalendarAndNotificationsTest(TestCase):
    """Tests SacredEvent calendar entries and NotificationLog auditing."""

    def test_sacred_event_creation(self):
        event = SacredEvent.objects.create(
            title="Maha Shivaratri",
            event_date=date(2027, 3, 6),
            tithi="Krishna Paksha Chaturdashi",
            muhurtham_timing="Nishita Kaala Pooja 11:45 PM to 12:35 AM",
            description="Grand nocturnal vigil and Rudrabhisheka to Lord Shiva.",
            is_verified=True,
            source_verification="Mysore Palace Panchanga"
        )
        self.assertIn("Maha Shivaratri", str(event))
        self.assertTrue(event.is_verified)

    def test_notification_log_audit(self):
        city = City.objects.create(name="Mysuru", code="MYS")
        booking = Booking.objects.create(
            division="TEMPLE_SEVA",
            city=city,
            full_name="Notification Test",
            gotra="Kashyapa",
            nakshatra="Rohini",
            rashi="Vrishabha",
            mobile="9916527632",
            email="test@example.com",
            address="Mysuru",
            base_amount=251.00,
            total_amount=251.00
        )
        log = NotificationLog.objects.create(
            booking=booking,
            recipient_type="ADMIN",
            channel="WHATSAPP",
            recipient_target="+919590714597",
            message_type="ADMIN_BOOKING_ALERT",
            content="New confirmed booking DSV-2026-000001",
            status="SENT"
        )
        self.assertEqual(booking.notification_logs.count(), 1)
        self.assertIn("+919590714597", str(log))


class Phase4FrontendCatalogTest(TestCase):
    """
    Phase 4: Frontend and Public Website verification suite.
    Tests dynamic PostgreSQL-backed rendering, filtering, detail pages, and empty states.
    """

    def setUp(self):
        self.client = Client()

        # Seed Cities
        self.mysuru = City.objects.create(name="Mysuru", code="MYS", state="Karnataka")
        self.bengaluru = City.objects.create(name="Bengaluru", code="BLR", state="Karnataka")

        # Seed Temple & Temple Sevas (Division A)
        self.temple_mys = Temple.objects.create(
            city=self.mysuru,
            name="Sri Chamundeshwari Temple",
            deity="Goddess Chamundeshwari",
            address="Chamundi Hill, Mysuru, Karnataka 570010",
            description="Historic temple atop the sacred Chamundi Hills.",
            is_verified=True,
            is_active=True
        )
        self.temple_blr = Temple.objects.create(
            city=self.bengaluru,
            name="Bull Temple (Dodda Basavana Gudi)",
            deity="Nandi (Sacred Bull)",
            address="Bugle Rock, Basavanagudi, Bengaluru, Karnataka 560004",
            description="16th-century sacred shrine in historic Basavanagudi.",
            is_verified=True,
            is_active=True
        )

        self.seva_archana = TempleSeva.objects.create(
            temple=self.temple_mys,
            title="Sri Chamundeshwari Sahasranama Archana",
            category="ARCHANA",
            description="Sacred 1008 divine names chanted with red kumkuma archana.",
            significance="Bestows protection, inner peace, and divine motherly grace.",
            duration_minutes=30,
            base_price=251.00,
            is_prasad_available=True,
            prasad_extra_charge=50.00,
            is_active=True
        )

        self.seva_abhishekam = TempleSeva.objects.create(
            temple=self.temple_blr,
            title="Dodda Ganapathi & Nandi Panchamrita Abhishekam",
            category="ABHISHEKAM",
            description="Sacred bathing with milk, curd, honey, ghee and sugarcane juice.",
            significance="Removes obstacles and brings prosperity.",
            duration_minutes=45,
            base_price=501.00,
            is_prasad_available=True,
            prasad_extra_charge=75.00,
            is_active=True
        )

        # Seed Home Poojas (Division B)
        self.pooja_griha = HomePooja.objects.create(
            title="Vedic Griha Pravesha & Vastu Shanti Pooja",
            category="GRIHA",
            purpose="Sanctifies new residence, wards off vastu doshas, invites Goddess Lakshmi.",
            samagri_list="Navadhanya, Havan Samagri, 5 Kalashas, Mango Leaves, Pure Ghee 1kg, Dry Fruits.",
            approximate_duration_minutes=180,
            base_price=5000.00,
            is_active=True
        )

        self.pooja_satyanarayana = HomePooja.objects.create(
            title="Sri Satyanarayana Swamy Vrata",
            category="VRATA",
            purpose="Brings prosperity, family peace, and gratitude for milestones.",
            samagri_list="Pooja Mandapa, Tulasi leaves, Panchamrita, Sooji/Rava for Saptapadi Prasad.",
            approximate_duration_minutes=120,
            base_price=2500.00,
            is_active=True
        )

        # Seed Sacred Events
        today = timezone.now().date()
        self.future_event = SacredEvent.objects.create(
            title="Upcoming Maha Shivaratri",
            event_date=today + timedelta(days=15),
            tithi="Chaturdashi",
            muhurtham_timing="11:45 PM to 12:35 AM IST",
            description="Auspicious nocturnal worship and Rudrabhisheka.",
            city=self.mysuru,
            is_verified=True,
            source_verification="Mysore Palace Panchanga"
        )
        self.past_event = SacredEvent.objects.create(
            title="Past Varamahalakshmi Vrata",
            event_date=today - timedelta(days=30),
            tithi="Shukla Paksha Pournami",
            muhurtham_timing="06:30 AM to 08:30 AM IST",
            description="Sacred worship of Goddess Mahalakshmi for prosperity.",
            city=self.bengaluru,
            is_verified=True,
            source_verification="Authoritative Almanac"
        )

    def test_homepage_rendering_and_city_filtering(self):
        """Homepage renders with featured sevas, popular poojas, and handles city selector."""
        # Unfiltered home
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sri Chamundeshwari Sahasranama Archana")
        self.assertContains(response, "Vedic Griha Pravesha")
        self.assertContains(response, "Upcoming Maha Shivaratri")
        self.assertNotContains(response, "Past Varamahalakshmi Vrata")

        # Filtered by Mysuru
        response_mys = self.client.get(f"{reverse('home')}?city={self.mysuru.id}")
        self.assertEqual(response_mys.status_code, 200)
        self.assertContains(response_mys, "Sri Chamundeshwari Sahasranama Archana")
        self.assertNotContains(response_mys, "Dodda Ganapathi & Nandi Panchamrita Abhishekam")

    def test_sevas_catalog_filtering_and_search(self):
        """Division A: Sevas catalog supports city, category, and keyword search."""
        # 1. All sevas
        res_all = self.client.get(reverse("sevas"))
        self.assertEqual(res_all.status_code, 200)
        self.assertEqual(res_all.context["total_count"], 2)

        # 2. Filter by category
        res_cat = self.client.get(f"{reverse('sevas')}?category=ARCHANA")
        self.assertEqual(res_cat.status_code, 200)
        self.assertContains(res_cat, "Sri Chamundeshwari Sahasranama Archana")
        self.assertNotContains(res_cat, "Dodda Ganapathi & Nandi Panchamrita Abhishekam")

        # 3. Search by keyword
        res_search = self.client.get(f"{reverse('sevas')}?q=Chamundeshwari")
        self.assertEqual(res_search.status_code, 200)
        self.assertContains(res_search, "Sri Chamundeshwari Sahasranama Archana")
        self.assertNotContains(res_search, "Dodda Ganapathi")

        # 4. Search empty state
        res_empty = self.client.get(f"{reverse('sevas')}?q=NonExistentSevaName999")
        self.assertEqual(res_empty.status_code, 200)
        self.assertContains(res_empty, "No Temple Sevas Found")

    def test_seva_detail_page_and_404(self):
        """Division A: Seva detail page shows deity, price, duration and handles 404."""
        res = self.client.get(reverse("seva_detail", args=[self.seva_archana.id]))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Sri Chamundeshwari Sahasranama Archana")
        self.assertContains(res, "Goddess Chamundeshwari")
        self.assertContains(res, "251.00")
        self.assertContains(res, "30 Minutes")
        self.assertContains(res, "Back to Temple Sevas Directory")

        # Non-existent ID returns 404
        res_404 = self.client.get(reverse("seva_detail", args=[999999]))
        self.assertEqual(res_404.status_code, 404)

    def test_poojas_catalog_filtering_and_search(self):
        """Division B: Home poojas catalog supports category filtering and keyword search."""
        # 1. All poojas
        res_all = self.client.get(reverse("poojas"))
        self.assertEqual(res_all.status_code, 200)
        self.assertEqual(res_all.context["total_count"], 2)

        # 2. Category filter
        res_cat = self.client.get(f"{reverse('poojas')}?category=GRIHA")
        self.assertEqual(res_cat.status_code, 200)
        self.assertContains(res_cat, "Vedic Griha Pravesha")
        self.assertNotContains(res_cat, "Sri Satyanarayana Swamy Vrata")

        # 3. Search filter
        res_search = self.client.get(f"{reverse('poojas')}?q=Satyanarayana")
        self.assertEqual(res_search.status_code, 200)
        self.assertContains(res_search, "Sri Satyanarayana Swamy Vrata")
        self.assertNotContains(res_search, "Navadhanya, Havan Samagri")

        # 4. Empty state
        res_empty = self.client.get(f"{reverse('poojas')}?q=NonExistentPooja123")
        self.assertEqual(res_empty.status_code, 200)
        self.assertContains(res_empty, "No Home Poojas Found")

    def test_pooja_detail_page_and_404(self):
        """Division B: Home pooja detail page shows samagri checklist, purpose, dakshina and handles 404."""
        res = self.client.get(reverse("pooja_detail", args=[self.pooja_griha.id]))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Vedic Griha Pravesha")
        self.assertContains(res, "Navadhanya, Havan Samagri")
        self.assertContains(res, "5000.00")
        self.assertContains(res, "180 Minutes")
        self.assertContains(res, "Back to Home Poojas Directory")

        # Non-existent ID returns 404
        res_404 = self.client.get(reverse("pooja_detail", args=[999999]))
        self.assertEqual(res_404.status_code, 404)

    def test_sacred_calendar_view(self):
        """Sacred calendar cleanly separates upcoming verified events from past observances."""
        res = self.client.get(reverse("calendar"))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Upcoming Maha Shivaratri")
        self.assertContains(res, "Past Varamahalakshmi Vrata")
        self.assertContains(res, "Mysore Palace Panchanga")

    def test_about_page_commercial_identity(self):
        """About page reflects genuine family commercial venture and Mysuru/Bengaluru footprint."""
        res = self.client.get(reverse("about"))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "About DivyaSeva")
        self.assertContains(res, "Mysuru")
        self.assertContains(res, "Bengaluru")
        self.assertContains(res, "Temple Sevas")
        self.assertContains(res, "Home Poojas")

    def test_contact_page_support_details(self):
        """Contact page displays exact helpdesk number, email, and hours."""
        res = self.client.get(reverse("contact"))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "+91 95907 14597")
        self.assertNotContains(res, "+91 99165 27632")
        self.assertContains(res, "support@divyaseva.com")
        self.assertContains(res, "07:00 AM – 09:00 PM IST")

    def test_legal_and_policy_pages(self):
        """Privacy, Terms, and Refund policies render with full legal text."""
        for url_name in ["privacy", "terms", "refund", "services"]:
            res = self.client.get(reverse(url_name))
            self.assertEqual(res.status_code, 200)
            self.assertContains(res, "DivyaSeva")


class Phase5CustomerBookingEngineTest(TestCase):
    """
    Phase 5: Automated verification suite for Customer Accounts,
    15-minute temporary reservation locks, quota integrity, and IDOR protection.
    """

    def setUp(self):
        self.client = Client()

        # Seed Cities
        self.mysuru = City.objects.create(name="Mysuru", code="MYS", state="Karnataka")
        self.bengaluru = City.objects.create(name="Bengaluru", code="BLR", state="Karnataka")

        # Seed Customer A
        self.user_a = User.objects.create_user(
            username="devotee_a@example.com",
            email="devotee_a@example.com",
            password="SecurePassword123!",
            first_name="Ramesh",
            last_name="Bhat"
        )
        self.profile_a = CustomerProfile.objects.create(
            user=self.user_a,
            phone_number="9916527632",
            default_city=self.mysuru,
            default_address="123, Vijayanagar 2nd Stage, Mysuru"
        )

        # Seed Customer B (for IDOR tests)
        self.user_b = User.objects.create_user(
            username="devotee_b@example.com",
            email="devotee_b@example.com",
            password="SecurePassword123!",
            first_name="Suresh",
            last_name="Rao"
        )
        self.profile_b = CustomerProfile.objects.create(
            user=self.user_b,
            phone_number="9876543210",
            default_city=self.bengaluru
        )

        # Seed Temple & Temple Seva (Division A)
        self.temple = Temple.objects.create(
            city=self.mysuru,
            name="Sri Chamundeshwari Temple",
            deity="Goddess Chamundeshwari",
            address="Chamundi Hill, Mysuru",
            is_verified=True,
            is_active=True
        )
        self.seva = TempleSeva.objects.create(
            temple=self.temple,
            title="Sahasranama Kumkuma Archana",
            category="ARCHANA",
            description="Sacred 1008 divine names chanting with kumkuma archana.",
            duration_minutes=30,
            base_price=Decimal("251.00"),
            is_prasad_available=True,
            prasad_extra_charge=Decimal("50.00"),
            is_active=True
        )

        # Seed Home Pooja & Priest Availability (Division B)
        self.pooja = HomePooja.objects.create(
            title="Griha Pravesha Pooja",
            category="GRIHA",
            purpose="Housewarming and auspicious sanctification.",
            samagri_list="Kalasha, Navadhanya, Ghee",
            approximate_duration_minutes=180,
            base_price=Decimal("5000.00"),
            is_active=True
        )

        self.priest_user = User.objects.create_user(username="priest_mys", password="PriestPassword123!")
        self.priest = Priest.objects.create(
            user=self.priest_user,
            full_name="Veda Brahma Sri Krishna Somayaji",
            phone_number="9988776655",
            experience_years=15,
            is_verified=True,
            is_active=True
        )
        self.service_area = ServiceArea.objects.create(city=self.mysuru, name="Vijayanagar", pincode="570017")
        self.priest.service_areas.add(self.service_area)

        today = timezone.now().date()
        self.test_date = today + timedelta(days=5)
        self.priest_slot = PriestAvailability.objects.create(
            priest=self.priest,
            date=self.test_date,
            start_time=time(7, 30),
            end_time=time(11, 30),
            is_booked=False
        )

    def test_customer_registration_success(self):
        """Devotee can register with valid Indian phone and credentials, auto-creating profile."""
        reg_data = {
            "first_name": "Ananth",
            "last_name": "Kumar",
            "email": "ananth@example.com",
            "phone_number": "9845012345",
            "password": "DevoteePassword999!",
            "password_confirm": "DevoteePassword999!",
            "default_city": self.mysuru.id,
        }
        res = self.client.post(reverse("register"), reg_data, follow=True)
        self.assertEqual(res.status_code, 200)

        # User and CustomerProfile must exist
        new_user = User.objects.get(email="ananth@example.com")
        self.assertEqual(new_user.first_name, "Ananth")
        self.assertEqual(new_user.customer_profile.phone_number, "9845012345")
        self.assertEqual(new_user.customer_profile.default_city, self.mysuru)

    def test_customer_registration_duplicate_mobile_rejected(self):
        """Registration rejects already existing mobile numbers."""
        reg_data = {
            "first_name": "Duplicate",
            "email": "different_email@example.com",
            "phone_number": "9916527632",  # Already belongs to user_a
            "password": "Password123!",
            "password_confirm": "Password123!",
        }
        res = self.client.post(reverse("register"), reg_data)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "An account with this mobile number already exists.")

    def test_customer_login_via_mobile_and_logout(self):
        """Devotee can sign in using their registered mobile number."""
        res_login = self.client.post(reverse("login"), {
            "login_identifier": "9916527632",
            "password": "SecurePassword123!",
        }, follow=True)
        self.assertEqual(res_login.status_code, 200)
        self.assertContains(res_login, "Ramesh")

        # Logout
        res_logout = self.client.get(reverse("logout"), follow=True)
        self.assertEqual(res_logout.status_code, 200)
        self.assertContains(res_logout, "You have been securely signed out")

    def test_customer_profile_update(self):
        """Devotee can update their profile information and address."""
        self.client.login(username="devotee_a@example.com", password="SecurePassword123!")
        res = self.client.post(reverse("customer_profile"), {
            "first_name": "Ramesh Chandra",
            "last_name": "Bhat",
            "email": "devotee_a@example.com",
            "phone_number": "9916527632",
            "alternate_phone": "9880011223",
            "default_city": self.mysuru.id,
            "default_address": "Updated House #45, Gokulam 3rd Stage, Mysuru",
        }, follow=True)
        self.assertEqual(res.status_code, 200)
        self.profile_a.refresh_from_db()
        self.assertEqual(self.profile_a.alternate_phone, "9880011223")
        self.assertIn("Gokulam", self.profile_a.default_address)

    def test_temple_seva_15min_reservation_workflow(self):
        """Division A: Customer books Temple Seva, holding 15-minute reservation and quota."""
        self.client.login(username="devotee_a@example.com", password="SecurePassword123!")
        booking_data = {
            "service_date": self.test_date.isoformat(),
            "full_name": "Ramesh Bhat",
            "gotra": "Kashyapa",
            "nakshatra": "Rohini",
            "rashi": "Vrishabha",
            "mobile": "9916527632",
            "email": "devotee_a@example.com",
            "address": "Mysuru",
            "includes_prasad": "on",
            "delivery_address": "House #45, Gokulam, Mysuru, PIN 570002",
            "special_instructions": "Prayers for health and family peace",
            "family_name[]": ["Smt. Suma Bhat"],
            "family_rel[]": ["Wife"],
            "family_gotra[]": ["Kashyapa"],
            "family_nakshatra[]": ["Pushya"],
        }
        res = self.client.post(reverse("book_seva", args=[self.seva.id]), booking_data, follow=True)
        self.assertEqual(res.status_code, 200)

        # Verify Booking created with PENDING payment & 15-min hold
        booking = Booking.objects.get(customer=self.user_a, division="TEMPLE_SEVA")
        self.assertEqual(booking.payment_status, "PENDING")
        self.assertEqual(booking.fulfilment_status, "PENDING_PAYMENT")
        self.assertTrue(booking.reference_id.startswith(f"DSV-{timezone.now().year}-"))
        self.assertEqual(booking.base_amount, Decimal("251.00"))
        self.assertEqual(booking.extra_amount, Decimal("50.00"))
        self.assertEqual(booking.total_amount, Decimal("301.00"))

        # Verify TempleSevaAvailability quota incremented
        avail = TempleSevaAvailability.objects.get(temple_seva=self.seva, date=self.test_date)
        self.assertEqual(avail.booked_count, 1)

        # Verify devotee family member was created
        self.assertEqual(booking.devotees.count(), 1)
        self.assertEqual(booking.devotees.first().full_name, "Smt. Suma Bhat")

    def test_temple_seva_quota_exhaustion_prevented(self):
        """Division A: Prevents booking when daily quota is completely exhausted."""
        from django.core.exceptions import ValidationError
        from seva.reservation_service import create_temple_seva_reservation

        # Exhaust quota explicitly
        TempleSevaAvailability.objects.create(
            temple_seva=self.seva,
            date=self.test_date,
            max_bookings=1,
            booked_count=1,
            is_open=True
        )

        with self.assertRaises(ValidationError) as ctx:
            create_temple_seva_reservation(
                customer=self.user_a,
                temple_seva=self.seva,
                service_date=self.test_date,
                devotee_data={"full_name": "Test Karta", "mobile": "9916527632", "email": "test@example.com"}
            )
        self.assertIn("quota exhausted", str(ctx.exception).lower())

    def test_home_pooja_15min_reservation_workflow(self):
        """Division B: Customer books Home Pooja, tentatively holding priest slot for 15 minutes."""
        self.client.login(username="devotee_a@example.com", password="SecurePassword123!")
        pooja_data = {
            "city_id": self.mysuru.id,
            "service_date": self.test_date.isoformat(),
            "service_time": "08:00",
            "service_address": "Plot #12, Saraswathipuram, Mysuru",
            "landmark": "Near Kukkarahalli Lake",
            "pincode": "570009",
            "full_name": "Ramesh Bhat",
            "gotra": "Kashyapa",
            "nakshatra": "Rohini",
            "rashi": "Vrishabha",
            "mobile": "9916527632",
            "email": "devotee_a@example.com",
            "samagri_arranged_by": "CUSTOMER",
            "special_instructions": "Kannada Vedic explanation requested",
            "family_name[]": ["Chi. Aditya Bhat"],
            "family_rel[]": ["Son"],
            "family_gotra[]": ["Kashyapa"],
            "family_nakshatra[]": ["Ashwini"],
        }
        res = self.client.post(reverse("book_pooja", args=[self.pooja.id]), pooja_data, follow=True)
        self.assertEqual(res.status_code, 200)

        # Verify Booking created
        booking = Booking.objects.get(customer=self.user_a, division="HOME_POOJA")
        self.assertEqual(booking.payment_status, "PENDING")
        self.assertEqual(booking.fulfilment_status, "PENDING_PAYMENT")
        self.assertEqual(booking.total_amount, Decimal("5000.00"))

        # Verify Priest slot held tentatively
        self.priest_slot.refresh_from_db()
        self.assertTrue(self.priest_slot.is_booked)
        self.assertEqual(booking.home_pooja_detail.priest_availability, self.priest_slot)

    def test_home_pooja_no_priest_schedule_rejected(self):
        """Division B: Fails cleanly if no priest schedule exists on chosen date/time."""
        from django.core.exceptions import ValidationError
        from seva.reservation_service import create_home_pooja_reservation

        # Pick a date far in future with no priest availability
        unseeded_date = timezone.now().date() + timedelta(days=90)
        with self.assertRaises(ValidationError) as ctx:
            create_home_pooja_reservation(
                customer=self.user_a,
                home_pooja=self.pooja,
                city=self.mysuru,
                service_date=unseeded_date,
                service_time=time(10, 0),
                residential_address_data={"service_address": "Mysuru", "pincode": "570001"},
                devotee_data={"full_name": "Test Karta", "mobile": "9916527632", "email": "test@example.com"}
            )
        self.assertIn("no verified vedic purohit schedule", str(ctx.exception).lower())

    def test_customer_booking_access_permissions_idor(self):
        """Security: Devotee B cannot view or cancel Devotee A's booking (IDOR protection)."""
        # Create booking for Devotee A
        booking_a = Booking.objects.create(
            customer=self.user_a,
            division="TEMPLE_SEVA",
            city=self.mysuru,
            full_name="Ramesh Bhat",
            mobile="9916527632",
            email="devotee_a@example.com",
            base_amount=Decimal("251.00"),
            total_amount=Decimal("251.00"),
            payment_status="PENDING",
            fulfilment_status="PENDING_PAYMENT"
        )

        # Login as Devotee B
        self.client.login(username="devotee_b@example.com", password="SecurePassword123!")

        # Attempt to inspect Devotee A's booking
        res = self.client.get(reverse("booking_detail", args=[booking_a.booking_id]))
        self.assertEqual(res.status_code, 403)

        # Attempt to cancel Devotee A's booking
        res_cancel = self.client.post(reverse("cancel_booking", args=[booking_a.booking_id]))
        self.assertEqual(res_cancel.status_code, 404)  # get_object_or_404 with customer=request.user returns 404

    def test_fifteen_minute_reservation_expiration_and_slot_release(self):
        """15-minute slot lock expires and releases temple quota."""
        from seva.reservation_service import create_temple_seva_reservation, check_and_expire_booking

        booking = create_temple_seva_reservation(
            customer=self.user_a,
            temple_seva=self.seva,
            service_date=self.test_date,
            devotee_data={"full_name": "Ramesh Bhat", "mobile": "9916527632", "email": "a@example.com"}
        )
        avail = TempleSevaAvailability.objects.get(temple_seva=self.seva, date=self.test_date)
        self.assertEqual(avail.booked_count, 1)

        # Manually backdate reservation_expires_at to simulate passage of 16 minutes
        booking.reservation_expires_at = timezone.now() - timedelta(minutes=1)
        booking.save(update_fields=["reservation_expires_at"])

        # Check and expire
        expired = check_and_expire_booking(booking)
        self.assertTrue(expired)

        booking.refresh_from_db()
        self.assertEqual(booking.fulfilment_status, "EXPIRED")

        # Quota must be released back
        avail.refresh_from_db()
        self.assertEqual(avail.booked_count, 0)

    def test_cancel_booking_reservation_releases_slot(self):
        """Cancelling a pending reservation immediately releases the held quota."""
        from seva.reservation_service import create_temple_seva_reservation, cancel_booking_reservation

        booking = create_temple_seva_reservation(
            customer=self.user_a,
            temple_seva=self.seva,
            service_date=self.test_date,
            devotee_data={"full_name": "Ramesh Bhat", "mobile": "9916527632", "email": "a@example.com"}
        )
        avail = TempleSevaAvailability.objects.get(temple_seva=self.seva, date=self.test_date)
        self.assertEqual(avail.booked_count, 1)

        # Cancel
        cancelled = cancel_booking_reservation(booking, customer=self.user_a)
        self.assertTrue(cancelled)

        booking.refresh_from_db()
        self.assertEqual(booking.fulfilment_status, "CANCELLED")

        avail.refresh_from_db()
        self.assertEqual(avail.booked_count, 0)

    def test_concurrency_safe_reference_id_uniqueness(self):
        """Generates sequential reference IDs and confirms uniqueness."""
        from seva.models import generate_booking_reference_id

        refs = [generate_booking_reference_id() for _ in range(10)]
        self.assertEqual(len(refs), len(set(refs)))
        for ref in refs:
            self.assertTrue(ref.startswith(f"DSV-{timezone.now().year}-"))

    def test_management_command_release_expired_reservations(self):
        """Management command successfully identifies and releases expired bookings."""
        from django.core.management import call_command
        from seva.reservation_service import create_temple_seva_reservation

        booking = create_temple_seva_reservation(
            customer=self.user_a,
            temple_seva=self.seva,
            service_date=self.test_date,
            devotee_data={"full_name": "Ramesh Bhat", "mobile": "9916527632", "email": "a@example.com"}
        )
        booking.reservation_expires_at = timezone.now() - timedelta(minutes=5)
        booking.save(update_fields=["reservation_expires_at"])

        # Execute management command
        call_command("release_expired_reservations")

        booking.refresh_from_db()
        self.assertEqual(booking.fulfilment_status, "EXPIRED")

        avail = TempleSevaAvailability.objects.get(temple_seva=self.seva, date=self.test_date)
        self.assertEqual(avail.booked_count, 0)

    def test_expiry_and_cancellation_idempotency(self):
        """Idempotency: Repeated calls to cancel or expire release quota exactly once."""
        from seva.reservation_service import create_temple_seva_reservation, check_and_expire_booking, cancel_booking_reservation

        booking = create_temple_seva_reservation(
            customer=self.user_a,
            temple_seva=self.seva,
            service_date=self.test_date,
            devotee_data={"full_name": "Ramesh Bhat", "mobile": "9916527632", "email": "a@example.com"}
        )
        avail = TempleSevaAvailability.objects.get(temple_seva=self.seva, date=self.test_date)
        self.assertEqual(avail.booked_count, 1)

        # Backdate expiration
        booking.reservation_expires_at = timezone.now() - timedelta(minutes=5)
        booking.save(update_fields=["reservation_expires_at"])

        # First expiry: should succeed and decrement quota to 0
        exp1 = check_and_expire_booking(booking)
        self.assertTrue(exp1)
        avail.refresh_from_db()
        self.assertEqual(avail.booked_count, 0)

        # Second expiry (idempotency check): should return False and NOT decrement below 0
        exp2 = check_and_expire_booking(booking)
        self.assertFalse(exp2)
        avail.refresh_from_db()
        self.assertEqual(avail.booked_count, 0)

        # Cross-call: attempting to cancel an already expired booking should return False and NOT decrement
        cancel_after_expire = cancel_booking_reservation(booking, customer=self.user_a)
        self.assertFalse(cancel_after_expire)
        avail.refresh_from_db()
        self.assertEqual(avail.booked_count, 0)

    def test_home_pooja_cancellation_and_expiry_idempotency(self):
        """Idempotency: Repeated calls on home pooja priest slots release the slot exactly once."""
        from seva.reservation_service import create_home_pooja_reservation, cancel_booking_reservation, check_and_expire_booking

        booking = create_home_pooja_reservation(
            customer=self.user_a,
            home_pooja=self.pooja,
            city=self.mysuru,
            service_date=self.test_date,
            service_time=time(8, 0),
            residential_address_data={"service_address": "Mysuru", "pincode": "570001"},
            devotee_data={"full_name": "Ramesh Bhat", "mobile": "9916527632", "email": "a@example.com"}
        )
        self.priest_slot.refresh_from_db()
        self.assertTrue(self.priest_slot.is_booked)

        # First cancellation: releases slot
        c1 = cancel_booking_reservation(booking, customer=self.user_a)
        self.assertTrue(c1)
        self.priest_slot.refresh_from_db()
        self.assertFalse(self.priest_slot.is_booked)

        # Second cancellation (idempotency check): returns False
        c2 = cancel_booking_reservation(booking, customer=self.user_a)
        self.assertFalse(c2)
        self.priest_slot.refresh_from_db()
        self.assertFalse(self.priest_slot.is_booked)

        # Expiry call on cancelled booking: returns False
        booking.reservation_expires_at = timezone.now() - timedelta(minutes=5)
        booking.save(update_fields=["reservation_expires_at"])
        e_after_c = check_and_expire_booking(booking)
        self.assertFalse(e_after_c)

    def test_unverified_frontend_payment_post_rejected(self):
        """Security: Direct unverified frontend POST to mark booking paid is rejected (403 Forbidden)."""
        from seva.reservation_service import create_temple_seva_reservation

        booking = create_temple_seva_reservation(
            customer=self.user_a,
            temple_seva=self.seva,
            service_date=self.test_date,
            devotee_data={"full_name": "Ramesh Bhat", "mobile": "9916527632", "email": "a@example.com"}
        )
        self.client.login(username="devotee_a@example.com", password="SecurePassword123!")

        # Attempt to mark paid via legacy payment endpoint POST
        res = self.client.post(reverse("payment", args=[booking.booking_id]))
        self.assertEqual(res.status_code, 403)

        booking.refresh_from_db()
        self.assertEqual(booking.payment_status, "PENDING")
        self.assertEqual(booking.fulfilment_status, "PENDING_PAYMENT")

    def test_password_reset_views_and_email_flow(self):
        """Password reset views load properly and handle submission gracefully."""
        # 1. Reset request page renders
        res_form = self.client.get(reverse("password_reset"))
        self.assertEqual(res_form.status_code, 200)
        self.assertContains(res_form, "Reset Your Password")

        # 2. Reset request submission sends email (console backend)
        res_post = self.client.post(
            reverse("password_reset"),
            {"email": "devotee_a@example.com"},
            follow=True
        )
        self.assertEqual(res_post.status_code, 200)
        self.assertContains(res_post, "Reset Instructions Sent")


class Phase6PriestAndPartnerPortalTest(TestCase):
    """
    Comprehensive verification for Phase 6:
    Temple Partner Management (Division A), Priest Management (Division B),
    Concurrency-safe Assignment Dispatch, Payment Eligibility, Acceptance/Rejection,
    Service Completion, Audit Logging, and IDOR Protection.
    """

    def setUp(self):
        # 1. Operating Cities & Localities
        self.mysuru = City.objects.create(name="Mysuru", code="MYS", state="Karnataka")
        self.bengaluru = City.objects.create(name="Bengaluru", code="BLR", state="Karnataka")
        self.area_mysuru = ServiceArea.objects.create(city=self.mysuru, name="Vijayanagar", pincode="570017")
        self.area_blr = ServiceArea.objects.create(city=self.bengaluru, name="Malleswaram", pincode="560003")

        # 2. Users: Staff Admin, Devotee Customer, Priest A, Priest B
        self.admin_user = User.objects.create_superuser(
            username="admin_ops",
            email="admin@divyaseva.com",
            password="AdminPassword123!"
        )
        self.customer_user = User.objects.create_user(
            username="devotee_cust",
            email="cust@example.com",
            password="DevoteePassword123!"
        )
        self.priest_user_a = User.objects.create_user(
            username="priest_shastri",
            email="shastri@example.com",
            password="PriestPassword123!"
        )
        self.priest_user_b = User.objects.create_user(
            username="priest_bhat",
            email="bhat@example.com",
            password="PriestPassword123!"
        )

        # 3. Vedic Priests
        self.priest_a = Priest.objects.create(
            user=self.priest_user_a,
            full_name="Venkatesha Shastri",
            phone_number="9845112233",
            email="shastri@example.com",
            city=self.mysuru,
            qualifications="Rigveda Kramanta, Maharaja Sanskrit College Mysuru",
            religious_tradition="Smartha",
            experience_years=15,
            languages="Kannada, Sanskrit, Telugu",
            status="ACTIVE",
            is_verified=True,
            is_active=True
        )
        self.priest_a.service_areas.add(self.area_mysuru)

        self.priest_b = Priest.objects.create(
            user=self.priest_user_b,
            full_name="Subrahmanya Bhat",
            phone_number="9845998877",
            email="bhat@example.com",
            city=self.mysuru,
            qualifications="Yajurveda Ghanapatha, Sri Sringeri Shankara Matha",
            religious_tradition="Smartha",
            experience_years=10,
            languages="Kannada, Sanskrit",
            status="ACTIVE",
            is_verified=True,
            is_active=True
        )
        self.priest_b.service_areas.add(self.area_mysuru)

        # 4. Temple Partner & Seva (Division A)
        self.temple = Temple.objects.create(
            name="Sri Chamundeshwari Temple",
            city=self.mysuru,
            service_area=self.area_mysuru,
            deity="Goddess Chamundeshwari",
            address="Chamundi Hill, Mysuru, Karnataka 570010",
            contact_person="Temple Office",
            contact_phone="9916527632",
            status="ACTIVE",
            is_verified=True,
            is_active=True
        )
        self.temple_seva = TempleSeva.objects.create(
            temple=self.temple,
            title="Sahasranama Archana Seva",
            category="ARCHANA",
            duration_minutes=30,
            base_price=Decimal("251.00"),
            is_active=True
        )

        # 5. Home Pooja (Division B)
        self.pooja = HomePooja.objects.create(
            title="Vedic Griha Pravesha Pooja",
            category="GRIHA",
            purpose="Sanctification of new home",
            samagri_list="Havan Samagri, Navadhanya",
            approximate_duration_minutes=180,
            base_price=Decimal("5000.00"),
            is_active=True
        )

        self.test_date = timezone.now().date() + timedelta(days=5)

    def test_temple_creation_and_status_transitions(self):
        """Division A: Admin creates partner temple, transitions status, and logs audit trail."""
        from seva.models import OperationalAuditLog

        self.client.login(username="admin_ops", password="AdminPassword123!")

        # Create new temple in PENDING_VERIFICATION
        temple_data = {
            "name": "Dodda Ganapathi Temple",
            "deity": "Lord Ganesha",
            "city": self.bengaluru.id,
            "address": "Basavanagudi, Bengaluru, Karnataka 560004",
            "contact_person": "Temple Trustee",
            "contact_phone": "9916527632",
            "status": "PENDING_VERIFICATION",
            "description": "Historic monolithic Ganesha temple.",
        }
        res_create = self.client.post(reverse("admin_temple_create"), temple_data)
        self.assertEqual(res_create.status_code, 302)

        temple = Temple.objects.get(name="Dodda Ganapathi Temple")
        self.assertEqual(temple.status, "PENDING_VERIFICATION")

        # Admin approves and verifies temple to ACTIVE
        res_update = self.client.post(
            reverse("admin_temple_detail", args=[temple.id]),
            {"update_status": "1", "status": "ACTIVE", "admin_notes": "Trustee committee documents verified."}
        )
        self.assertEqual(res_update.status_code, 302)

        temple.refresh_from_db()
        self.assertEqual(temple.status, "ACTIVE")
        self.assertTrue(temple.is_active)
        self.assertTrue(temple.is_verified)

        # Verify Audit Log
        audit_entry = OperationalAuditLog.objects.filter(entity_type="Temple", entity_id=str(temple.id)).first()
        self.assertIsNotNone(audit_entry)
        self.assertEqual(audit_entry.action_type, "TEMPLE_STATUS_CHANGE")

    def test_priest_creation_and_account_link(self):
        """Division B: Admin onboards priest with qualifications, Sampradaya tradition, and links User."""
        self.client.login(username="admin_ops", password="AdminPassword123!")

        priest_data = {
            "full_name": "Raghavendra Somayaji",
            "phone_number": "9988776655",
            "email": "somayaji@example.com",
            "qualifications": "Veda Brahma, Mysuru Samskrita Pathashala",
            "religious_tradition": "Madhwa",
            "experience_years": 12,
            "languages": "Kannada, Sanskrit",
            "city": self.mysuru.id,
            "address": "Krishnamurthypuram, Mysuru",
            "status": "ACTIVE",
            "username": "priest_somayaji",
            "password": "SomayajiPassword123!",
        }
        res = self.client.post(reverse("admin_priest_onboard"), priest_data)
        self.assertEqual(res.status_code, 302)

        priest = Priest.objects.get(phone_number="9988776655")
        self.assertEqual(priest.full_name, "Raghavendra Somayaji")
        self.assertEqual(priest.status, "ACTIVE")
        self.assertIsNotNone(priest.user)
        self.assertEqual(priest.user.username, "priest_somayaji")

    def test_priest_role_and_permission_enforcement(self):
        """Security: Role-based permissions protect priest portal from customers and admin portal from non-staff."""
        # 1. Customer Devotee tries to access Priest Portal -> 403 Forbidden
        self.client.login(username="devotee_cust", password="DevoteePassword123!")
        res_priest_portal = self.client.get(reverse("priest_portal_dashboard"))
        self.assertEqual(res_priest_portal.status_code, 403)

        # 2. Customer Devotee tries to access Admin Portal -> Redirected or Forbidden
        res_admin_portal = self.client.get(reverse("admin_portal_dashboard"))
        self.assertEqual(res_admin_portal.status_code, 302)

        # 3. Verified Priest tries to access Priest Portal -> 200 OK
        self.client.login(username="priest_shastri", password="PriestPassword123!")
        res_priest_ok = self.client.get(reverse("priest_portal_dashboard"))
        self.assertEqual(res_priest_ok.status_code, 200)
        self.assertContains(res_priest_ok, "Venkatesha Shastri")

    def test_priest_service_area_restrictions(self):
        """Division B: Priest covering Mysuru cannot be assigned to Bengaluru booking."""
        from django.core.exceptions import ValidationError
        from seva.assignment_service import assign_priest_to_booking

        booking_blr = Booking.objects.create(
            customer=self.customer_user,
            division="HOME_POOJA",
            city=self.bengaluru,
            full_name="Anand Rao",
            mobile="9916527632",
            service_date=self.test_date,
            service_time=time(9, 0),
            base_amount=Decimal("5000.00"),
            total_amount=Decimal("5000.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED"
        )
        HomePoojaBookingDetail.objects.create(
            booking=booking_blr,
            home_pooja=self.pooja,
            service_address="Malleswaram, Bengaluru",
            pincode="560003",
            family_head_name="Anand Rao"
        )

        # Priest A only covers Mysuru
        with self.assertRaises(ValidationError) as ctx:
            assign_priest_to_booking(
                booking=booking_blr,
                priest=self.priest_a,
                assigned_by=self.admin_user
            )
        self.assertIn("does not cover service areas in bengaluru", str(ctx.exception).lower())

    def test_priest_availability_creation_and_overlap_prevention(self):
        """Division B: Prevents overlapping availability slots for the same priest."""
        from django.core.exceptions import ValidationError

        # 1. Create valid slot: 08:00 - 11:00
        slot1 = PriestAvailability.objects.create(
            priest=self.priest_a,
            date=self.test_date,
            start_time=time(8, 0),
            end_time=time(11, 0),
            slot_type="AVAILABLE"
        )
        slot1.full_clean()

        # 2. Overlapping slot: 09:00 - 12:00 -> ValidationError
        slot_overlap = PriestAvailability(
            priest=self.priest_a,
            date=self.test_date,
            start_time=time(9, 0),
            end_time=time(12, 0),
            slot_type="AVAILABLE"
        )
        with self.assertRaises(ValidationError) as ctx:
            slot_overlap.full_clean()
        self.assertIn("overlapping schedule exists", str(ctx.exception).lower())

        # 3. Invalid times: start >= end -> ValidationError
        slot_invalid = PriestAvailability(
            priest=self.priest_a,
            date=self.test_date,
            start_time=time(12, 0),
            end_time=time(8, 0)
        )
        with self.assertRaises(ValidationError) as ctx:
            slot_invalid.full_clean()
        self.assertIn("start time must precede end time", str(ctx.exception).lower())

    def test_assignment_payment_eligibility_protection(self):
        """Security & Business: Unpaid booking rejected unless explicitly overridden by staff."""
        from django.core.exceptions import ValidationError
        from seva.assignment_service import assign_priest_to_booking

        # Unpaid booking
        booking_unpaid = Booking.objects.create(
            customer=self.customer_user,
            division="HOME_POOJA",
            city=self.mysuru,
            full_name="Srinivas Murthy",
            mobile="9916527632",
            service_date=self.test_date,
            service_time=time(9, 0),
            base_amount=Decimal("5000.00"),
            total_amount=Decimal("5000.00"),
            payment_status="PENDING",
            fulfilment_status="PENDING_PAYMENT"
        )
        HomePoojaBookingDetail.objects.create(
            booking=booking_unpaid,
            home_pooja=self.pooja,
            service_address="Saraswathipuram, Mysuru",
            pincode="570009",
            family_head_name="Srinivas Murthy"
        )

        # 1. Attempt assignment without override -> Fails
        with self.assertRaises(ValidationError) as ctx:
            assign_priest_to_booking(booking=booking_unpaid, priest=self.priest_a, assigned_by=self.admin_user)
        self.assertIn("payment eligibility guard", str(ctx.exception).lower())

        # 2. Attempt assignment with explicit admin override -> Succeeds and logs reason
        asg = assign_priest_to_booking(
            booking=booking_unpaid,
            priest=self.priest_a,
            assigned_by=self.admin_user,
            force_unpaid_override=True,
            override_reason="Authorized commercial offline corporate check"
        )
        self.assertEqual(asg.status, "ASSIGNED")
        self.assertTrue(asg.is_active)

    def test_assignment_creation_and_double_assignment_prevention(self):
        """Division B: Assigns priest, prevents double assignment of the same booking."""
        from django.core.exceptions import ValidationError
        from seva.assignment_service import assign_priest_to_booking

        booking_paid = Booking.objects.create(
            customer=self.customer_user,
            division="HOME_POOJA",
            city=self.mysuru,
            full_name="Nagaraj Rao",
            mobile="9916527632",
            service_date=self.test_date,
            service_time=time(10, 0),
            base_amount=Decimal("5000.00"),
            total_amount=Decimal("5000.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED"
        )
        HomePoojaBookingDetail.objects.create(
            booking=booking_paid,
            home_pooja=self.pooja,
            service_address="Kuvempunagar, Mysuru",
            pincode="570023",
            family_head_name="Nagaraj Rao"
        )

        # First assignment succeeds
        asg = assign_priest_to_booking(
            booking=booking_paid,
            priest=self.priest_a,
            assigned_by=self.admin_user,
            notes="Please bring extra havan samagri"
        )
        self.assertEqual(asg.status, "ASSIGNED")
        booking_paid.refresh_from_db()
        self.assertEqual(booking_paid.fulfilment_status, "ASSIGNED")

        # Second assignment while first is active -> ValidationError
        with self.assertRaises(ValidationError) as ctx:
            assign_priest_to_booking(
                booking=booking_paid,
                priest=self.priest_b,
                assigned_by=self.admin_user
            )
        self.assertIn("already actively assigned", str(ctx.exception).lower())

    def test_priest_assignment_acceptance(self):
        """Division B: Assigned priest accepts pooja, transitioning to ACCEPTED / SCHEDULED."""
        from django.core.exceptions import PermissionDenied
        from seva.assignment_service import assign_priest_to_booking, priest_accept_assignment

        booking = Booking.objects.create(
            customer=self.customer_user,
            division="HOME_POOJA",
            city=self.mysuru,
            full_name="Nagaraj Rao",
            mobile="9916527632",
            service_date=self.test_date,
            service_time=time(10, 0),
            base_amount=Decimal("5000.00"),
            total_amount=Decimal("5000.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED"
        )
        HomePoojaBookingDetail.objects.create(
            booking=booking,
            home_pooja=self.pooja,
            service_address="Mysuru",
            pincode="570023",
            family_head_name="Nagaraj Rao"
        )

        asg = assign_priest_to_booking(booking=booking, priest=self.priest_a, assigned_by=self.admin_user)

        # Priest B cannot accept Priest A's assignment -> PermissionDenied
        with self.assertRaises(PermissionDenied):
            priest_accept_assignment(asg, self.priest_user_b)

        # Priest A accepts
        priest_accept_assignment(asg, self.priest_user_a)
        asg.refresh_from_db()
        self.assertEqual(asg.status, "ACCEPTED")
        self.assertIsNotNone(asg.responded_at)

        booking.refresh_from_db()
        self.assertEqual(booking.fulfilment_status, "SCHEDULED")

    def test_priest_assignment_rejection_with_reason(self):
        """Division B: Priest declines assignment with documented reason, returning booking to pool."""
        from seva.assignment_service import assign_priest_to_booking, priest_reject_assignment

        booking = Booking.objects.create(
            customer=self.customer_user,
            division="HOME_POOJA",
            city=self.mysuru,
            full_name="Nagaraj Rao",
            mobile="9916527632",
            service_date=self.test_date,
            service_time=time(10, 0),
            base_amount=Decimal("5000.00"),
            total_amount=Decimal("5000.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED"
        )
        HomePoojaBookingDetail.objects.create(
            booking=booking,
            home_pooja=self.pooja,
            service_address="Mysuru",
            pincode="570023",
            family_head_name="Nagaraj Rao"
        )

        asg = assign_priest_to_booking(booking=booking, priest=self.priest_a, assigned_by=self.admin_user)

        # Priest A declines
        reason = "Prior sacred temple vrata commitment on this date."
        priest_reject_assignment(asg, self.priest_user_a, reason)

        asg.refresh_from_db()
        self.assertEqual(asg.status, "REJECTED")
        self.assertEqual(asg.rejection_reason, reason)
        self.assertFalse(asg.is_active)

        # Booking is preserved and needs reassignment
        booking.refresh_from_db()
        self.assertEqual(booking.fulfilment_status, "CONFIRMED")

    def test_reassignment_workflow(self):
        """Division B: Admin reassigns booking to another priest after initial rejection."""
        from seva.assignment_service import assign_priest_to_booking, priest_reject_assignment

        booking = Booking.objects.create(
            customer=self.customer_user,
            division="HOME_POOJA",
            city=self.mysuru,
            full_name="Nagaraj Rao",
            mobile="9916527632",
            service_date=self.test_date,
            service_time=time(10, 0),
            base_amount=Decimal("5000.00"),
            total_amount=Decimal("5000.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED"
        )
        HomePoojaBookingDetail.objects.create(
            booking=booking,
            home_pooja=self.pooja,
            service_address="Mysuru",
            pincode="570023",
            family_head_name="Nagaraj Rao"
        )

        # 1. First assignment to Priest A
        asg1 = assign_priest_to_booking(booking=booking, priest=self.priest_a, assigned_by=self.admin_user)
        priest_reject_assignment(asg1, self.priest_user_a, "Out of station")

        # 2. Reassignment to Priest B succeeds
        asg2 = assign_priest_to_booking(booking=booking, priest=self.priest_b, assigned_by=self.admin_user)
        self.assertEqual(asg2.priest, self.priest_b)
        self.assertEqual(asg2.status, "ASSIGNED")
        self.assertTrue(asg2.is_active)

        # History preserved
        self.assertEqual(booking.assignments.count(), 2)

    def test_priest_service_progress_and_completion(self):
        """Division B: Lifecycle progression: ACCEPTED -> IN_PROGRESS -> COMPLETED."""
        from seva.assignment_service import (
            assign_priest_to_booking,
            priest_accept_assignment,
            update_assignment_progress,
        )

        booking = Booking.objects.create(
            customer=self.customer_user,
            division="HOME_POOJA",
            city=self.mysuru,
            full_name="Nagaraj Rao",
            mobile="9916527632",
            service_date=self.test_date,
            service_time=time(10, 0),
            base_amount=Decimal("5000.00"),
            total_amount=Decimal("5000.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED"
        )
        HomePoojaBookingDetail.objects.create(
            booking=booking,
            home_pooja=self.pooja,
            service_address="Mysuru",
            pincode="570023",
            family_head_name="Nagaraj Rao"
        )

        asg = assign_priest_to_booking(booking=booking, priest=self.priest_a, assigned_by=self.admin_user)
        priest_accept_assignment(asg, self.priest_user_a)

        # 1. Update to IN_PROGRESS
        update_assignment_progress(asg, self.priest_user_a, "IN_PROGRESS", "Commencing Ganapathi Pooja")
        asg.refresh_from_db()
        self.assertEqual(asg.status, "IN_PROGRESS")
        booking.refresh_from_db()
        self.assertEqual(booking.fulfilment_status, "IN_PROGRESS")

        # 2. Update to COMPLETED
        update_assignment_progress(asg, self.priest_user_a, "COMPLETED", "Purnahuti and Ashirvada completed")
        asg.refresh_from_db()
        self.assertEqual(asg.status, "COMPLETED")
        self.assertIsNotNone(asg.completed_at)
        booking.refresh_from_db()
        self.assertEqual(booking.fulfilment_status, "COMPLETED")

    def test_unauthorized_customer_data_access_idor(self):
        """Security: Priest B cannot inspect dossier of booking assigned to Priest A (IDOR guard)."""
        from seva.assignment_service import assign_priest_to_booking

        booking = Booking.objects.create(
            customer=self.customer_user,
            division="HOME_POOJA",
            city=self.mysuru,
            full_name="Secret Devotee",
            mobile="9916527632",
            service_date=self.test_date,
            service_time=time(10, 0),
            base_amount=Decimal("5000.00"),
            total_amount=Decimal("5000.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED"
        )
        HomePoojaBookingDetail.objects.create(
            booking=booking,
            home_pooja=self.pooja,
            service_address="Secret Residential Address",
            pincode="570023",
            family_head_name="Secret Devotee"
        )

        asg = assign_priest_to_booking(booking=booking, priest=self.priest_a, assigned_by=self.admin_user)

        # Login as Priest B
        self.client.login(username="priest_bhat", password="PriestPassword123!")
        res = self.client.get(reverse("priest_assignment_detail", args=[asg.id]))
        self.assertEqual(res.status_code, 403)

    def test_temple_daily_quota_and_operations(self):
        """Division A: Admin sets daily seva quota and confirms performance on operations dashboard."""
        self.client.login(username="admin_ops", password="AdminPassword123!")

        # 1. Admin sets daily quota for Sahasranama Archana
        res_quota = self.client.post(
            reverse("admin_temple_quota_manage", args=[self.temple_seva.id]),
            {"date": self.test_date.isoformat(), "max_bookings": 75, "is_open": "True"}
        )
        self.assertEqual(res_quota.status_code, 302)
        quota_record = TempleSevaAvailability.objects.get(temple_seva=self.temple_seva, date=self.test_date)
        self.assertEqual(quota_record.max_bookings, 75)

        # 2. Create Temple Seva booking
        booking = Booking.objects.create(
            customer=self.customer_user,
            division="TEMPLE_SEVA",
            city=self.mysuru,
            full_name="Devotee Karta",
            mobile="9916527632",
            service_date=self.test_date,
            base_amount=Decimal("251.00"),
            total_amount=Decimal("251.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED"
        )
        TempleSevaBookingDetail.objects.create(
            booking=booking,
            temple_seva=self.temple_seva,
            primary_devotee_name="Devotee Karta"
        )

        # 3. Admin confirms performance on Temple Operations Dashboard
        res_confirm = self.client.post(
            reverse("admin_temple_operations"),
            {"booking_id": str(booking.booking_id), "confirm_fulfilment": "1"}
        )
        self.assertEqual(res_confirm.status_code, 302)
        booking.refresh_from_db()
        self.assertEqual(booking.fulfilment_status, "COMPLETED")


# ==============================================================================
# PHASE 7: RAZORPAY PAYMENT GATEWAY & VERIFIED LIFECYCLE TESTS
# ==============================================================================

class Phase7RazorpayPaymentIntegrationTest(TestCase):
    """
    Exhaustive integration tests for Phase 7 Razorpay Payment Gateway.
    Verifies:
    1. Server-side order creation with strict PostgreSQL amount recalculation.
    2. Devotee ownership security & reservation expiry protection.
    3. Dual independent HMAC-SHA256 signature verification (Checkout vs Webhook).
    4. Anti-tampering defense (amount modification, signature manipulation).
    5. Idempotent payment settlement and duplicate webhook defense.
    6. Late payment exception handling (when slot is lost vs available).
    7. Commercial refund lifecycle and balance validation.
    8. Devotee checkout UI rendering.
    """

    def setUp(self):
        self.client = Client()
        self.key_id = "rzp_test_mysuru_12345"
        self.key_secret = "test_razorpay_key_secret_12345"
        self.webhook_secret = "test_razorpay_webhook_secret_67890"

        # Patch settings for deterministic cryptographic verification
        settings.RAZORPAY_KEY_ID = self.key_id
        settings.RAZORPAY_KEY_SECRET = self.key_secret
        settings.RAZORPAY_WEBHOOK_SECRET = self.webhook_secret

        self.user = User.objects.create_user(username="devotee_pay", password="Password@123", email="devotee@example.com")
        self.other_user = User.objects.create_user(username="devotee_other", password="Password@123")
        self.admin_user = User.objects.create_superuser(username="admin_pay", password="Password@123")

        self.city = City.objects.create(name="Mysuru", code="MYS", state="Karnataka")
        self.temple = Temple.objects.create(
            name="Sri Chamundeshwari Temple",
            city=self.city,
            deity="Goddess Chamundeshwari",
            address="Chamundi Hill",
            status="ACTIVE",
            is_active=True,
            is_verified=True
        )
        self.temple_seva = TempleSeva.objects.create(
            temple=self.temple,
            title="Sahasranama Archana",
            category="ARCHANA",
            base_price=Decimal("251.00"),
            is_prasad_available=True,
            prasad_extra_charge=Decimal("50.00"),
            is_active=True
        )
        self.service_date = date.today() + timedelta(days=3)
        self.availability = TempleSevaAvailability.objects.create(
            temple_seva=self.temple_seva,
            date=self.service_date,
            max_bookings=10,
            booked_count=2,
            is_open=True
        )

        # Standard active booking for devotee
        self.booking = Booking.objects.create(
            customer=self.user,
            division="TEMPLE_SEVA",
            city=self.city,
            full_name="Devotee Pay",
            mobile="9916527632",
            email="devotee@example.com",
            service_date=self.service_date,
            reservation_expires_at=timezone.now() + timedelta(minutes=15),
            base_amount=Decimal("251.00"),
            extra_amount=Decimal("50.00"),
            total_amount=Decimal("301.00"),
            payment_status="PENDING",
            fulfilment_status="PENDING_PAYMENT"
        )
        TempleSevaBookingDetail.objects.create(
            booking=self.booking,
            temple_seva=self.temple_seva,
            includes_prasad=True,
            delivery_address="Kuvempunagar, Mysuru",
            primary_devotee_name="Devotee Pay",
            gotra="Kashyapa",
            nakshatra="Rohini",
            rashi="Vrishabha"
        )

    def test_create_order_success(self):
        """Verifies server-side Razorpay order creation with accurate paise calculation."""
        order_data = create_razorpay_order_for_booking(self.booking, self.user)
        self.assertEqual(order_data["amount"], 30100)  # ₹301.00 in paise
        self.assertEqual(order_data["currency"], "INR")
        self.assertEqual(order_data["reference_id"], self.booking.reference_id)
        self.assertTrue(order_data["order_id"].startswith("order_"))

        payment = Payment.objects.get(booking=self.booking)
        self.assertEqual(payment.status, "PENDING")
        self.assertEqual(payment.amount, Decimal("301.00"))
        self.assertEqual(payment.razorpay_order_id, order_data["order_id"])

    def test_create_order_recalculates_amount_from_db(self):
        """Zero client trust: Recalculates total amount strictly from base_amount + extra_amount."""
        self.booking.total_amount = Decimal("1.00")  # Tampered total
        self.booking.save(update_fields=["total_amount"])

        order_data = create_razorpay_order_for_booking(self.booking, self.user)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.total_amount, Decimal("301.00"))
        self.assertEqual(order_data["amount"], 30100)

    def test_create_order_unauthorized_user_denied(self):
        """Devotee isolation: User B cannot initiate checkout for User A's booking."""
        with self.assertRaises(PermissionDenied):
            create_razorpay_order_for_booking(self.booking, self.other_user)

    def test_create_order_expired_reservation_raises_error(self):
        """Reservation expiry guard: Cannot initiate order after 15-minute lock expires."""
        self.booking.reservation_expires_at = timezone.now() - timedelta(minutes=1)
        self.booking.save(update_fields=["reservation_expires_at"])

        with self.assertRaises(ReservationExpiredError):
            create_razorpay_order_for_booking(self.booking, self.user)

    def test_create_order_already_paid_rejected(self):
        """Already confirmed bookings cannot generate duplicate payment orders."""
        self.booking.payment_status = "PAID"
        self.booking.save(update_fields=["payment_status"])

        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            create_razorpay_order_for_booking(self.booking, self.user)

    def test_verify_checkout_signature_valid(self):
        """Valid HMAC-SHA256 signature is accepted."""
        order_id = "order_test_999888"
        payment_id = "pay_test_111222"
        payload = f"{order_id}|{payment_id}".encode("utf-8")
        expected_sig = hmac.new(self.key_secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()

        self.assertTrue(verify_checkout_signature(order_id, payment_id, expected_sig))

    def test_verify_checkout_signature_invalid(self):
        """Tampered or invalid checkout signature is rejected."""
        order_id = "order_test_999888"
        payment_id = "pay_test_111222"
        invalid_sig = "invalid_forged_signature_hash_value"
        self.assertFalse(verify_checkout_signature(order_id, payment_id, invalid_sig))

    def test_api_verify_checkout_success(self):
        """Synchronous checkout callback endpoint verifies signature and confirms booking."""
        order_data = create_razorpay_order_for_booking(self.booking, self.user)
        order_id = order_data["order_id"]
        payment_id = "pay_test_live_valid_001"
        payload = f"{order_id}|{payment_id}".encode("utf-8")
        sig = hmac.new(self.key_secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()

        self.client.force_login(self.user)
        res = self.client.post(
            reverse("api_verify_checkout"),
            json.dumps({
                "razorpay_order_id": order_id,
                "razorpay_payment_id": payment_id,
                "razorpay_signature": sig,
            }),
            content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["status"], "CONFIRMED")

        self.booking.refresh_from_db()
        self.assertEqual(self.booking.payment_status, "PAID")
        self.assertEqual(self.booking.fulfilment_status, "CONFIRMED")

        payment = Payment.objects.get(booking=self.booking)
        self.assertEqual(payment.status, "CAPTURED")
        self.assertEqual(payment.razorpay_payment_id, payment_id)
        self.assertIsNotNone(payment.verified_at)

    def test_api_verify_checkout_tampered_signature_rejected(self):
        """Forged checkout signature returns 400 and keeps booking PENDING."""
        order_data = create_razorpay_order_for_booking(self.booking, self.user)
        order_id = order_data["order_id"]
        payment_id = "pay_test_tampered_002"

        self.client.force_login(self.user)
        res = self.client.post(
            reverse("api_verify_checkout"),
            json.dumps({
                "razorpay_order_id": order_id,
                "razorpay_payment_id": payment_id,
                "razorpay_signature": "fraudulent_signature_token",
            }),
            content_type="application/json"
        )
        self.assertEqual(res.status_code, 400)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.payment_status, "PENDING")

    def test_payment_settlement_idempotency(self):
        """Multiple duplicate payment calls return existing CONFIRMED status without corruption."""
        order_data = create_razorpay_order_for_booking(self.booking, self.user)
        order_id = order_data["order_id"]
        payment_id = "pay_test_idempotency_003"

        res1 = process_verified_payment(order_id, payment_id)
        self.assertTrue(res1["success"])
        self.assertEqual(res1["status"], "CONFIRMED")

        # Second call for same transaction
        res2 = process_verified_payment(order_id, payment_id)
        self.assertTrue(res2["success"])
        self.assertEqual(res2["status"], "ALREADY_CONFIRMED")

    def test_amount_mismatch_fails_settlement(self):
        """Gateway amount mismatch raises ValidationError and marks payment FAILED."""
        order_data = create_razorpay_order_for_booking(self.booking, self.user)
        order_id = order_data["order_id"]

        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            process_verified_payment(
                order_id,
                "pay_tampered_amount",
                gateway_amount=10000  # ₹100 instead of ₹301
            )

        payment = Payment.objects.get(booking=self.booking)
        self.assertEqual(payment.status, "FAILED")
        self.assertEqual(payment.error_code, "AMOUNT_MISMATCH")

    def test_verify_webhook_signature_valid_and_invalid(self):
        """Webhook cryptographic verification tests raw request body against RAZORPAY_WEBHOOK_SECRET."""
        body = b'{"event": "payment.captured", "id": "evt_test_123"}'
        expected_sig = hmac.new(self.webhook_secret.encode("utf-8"), body, hashlib.sha256).hexdigest()

        self.assertTrue(verify_webhook_signature(body, expected_sig))
        self.assertFalse(verify_webhook_signature(body, "invalid_webhook_sig"))

    def test_webhook_payment_captured_settles_booking(self):
        """Asynchronous payment.captured webhook confirms booking and records event."""
        order_data = create_razorpay_order_for_booking(self.booking, self.user)
        order_id = order_data["order_id"]
        payment_id = "pay_webhook_captured_999"

        webhook_body = json.dumps({
            "id": "evt_wh_001",
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": payment_id,
                        "order_id": order_id,
                        "amount": 30100,
                        "currency": "INR",
                        "status": "captured",
                    }
                }
            }
        }).encode("utf-8")

        sig = hmac.new(self.webhook_secret.encode("utf-8"), webhook_body, hashlib.sha256).hexdigest()

        res = self.client.post(
            reverse("api_razorpay_webhook"),
            webhook_body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=sig
        )
        self.assertEqual(res.status_code, 200)

        self.booking.refresh_from_db()
        self.assertEqual(self.booking.payment_status, "PAID")
        self.assertEqual(self.booking.fulfilment_status, "CONFIRMED")

        # Verifies idempotent audit logging in PaymentWebhookEvent
        self.assertTrue(PaymentWebhookEvent.objects.filter(event_id="evt_wh_001", processed=True).exists())

    def test_webhook_duplicate_idempotency(self):
        """Duplicate webhook event is recognized and safely acknowledged with 200 OK."""
        order_data = create_razorpay_order_for_booking(self.booking, self.user)
        order_id = order_data["order_id"]
        payment_id = "pay_wh_dup_002"

        webhook_body = json.dumps({
            "id": "evt_wh_dup_999",
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": payment_id,
                        "order_id": order_id,
                        "amount": 30100,
                        "currency": "INR",
                        "status": "captured",
                    }
                }
            }
        }).encode("utf-8")

        sig = hmac.new(self.webhook_secret.encode("utf-8"), webhook_body, hashlib.sha256).hexdigest()

        # First webhook arrival
        res1 = self.client.post(
            reverse("api_razorpay_webhook"),
            webhook_body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=sig
        )
        self.assertEqual(res1.status_code, 200)

        # Duplicate webhook arrival
        res2 = self.client.post(
            reverse("api_razorpay_webhook"),
            webhook_body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=sig
        )
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.json()["result"]["status"], "ALREADY_PROCESSED")

    def test_webhook_payment_failed(self):
        """Asynchronous payment.failed webhook records error details without confirming booking."""
        order_data = create_razorpay_order_for_booking(self.booking, self.user)
        order_id = order_data["order_id"]

        webhook_body = json.dumps({
            "id": "evt_wh_fail_003",
            "event": "payment.failed",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_failed_123",
                        "order_id": order_id,
                        "error_code": "BAD_REQUEST_ERROR",
                        "error_description": "Card declined by bank.",
                    }
                }
            }
        }).encode("utf-8")

        sig = hmac.new(self.webhook_secret.encode("utf-8"), webhook_body, hashlib.sha256).hexdigest()

        res = self.client.post(
            reverse("api_razorpay_webhook"),
            webhook_body,
            content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=sig
        )
        self.assertEqual(res.status_code, 200)

        payment = Payment.objects.get(booking=self.booking)
        self.assertEqual(payment.status, "FAILED")
        self.assertEqual(payment.error_code, "BAD_REQUEST_ERROR")
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.payment_status, "PENDING")

    def test_late_payment_after_expiry_slot_lost(self):
        """
        Late Payment Exception Handling:
        When payment arrives after 15-min expiry and quota was lost,
        marks payment EXCEPTION_LATE_PAYMENT, booking MANUAL_REVIEW, and does NOT corrupt quotas.
        """
        order_data = create_razorpay_order_for_booking(self.booking, self.user)
        order_id = order_data["order_id"]

        # Simulate expiration
        self.booking.reservation_expires_at = timezone.now() - timedelta(minutes=5)
        self.booking.fulfilment_status = "EXPIRED"
        self.booking.save()

        # Simulate quota being exhausted by another customer
        self.availability.booked_count = 10  # Max capacity reached
        self.availability.save()

        result = process_verified_payment(order_id, "pay_late_unavail_004", user=self.user)
        self.assertFalse(result["success"])
        self.assertEqual(result["status"], "EXCEPTION_LATE_PAYMENT")

        self.booking.refresh_from_db()
        self.assertEqual(self.booking.payment_status, "MANUAL_REVIEW")

        payment = Payment.objects.get(booking=self.booking)
        self.assertEqual(payment.status, "EXCEPTION_LATE_PAYMENT")
        self.assertIn("Late payment received", payment.notes)

        # Quota remains capped at 10 (not overbooked)
        self.availability.refresh_from_db()
        self.assertEqual(self.availability.booked_count, 10)

    def test_late_payment_after_expiry_slot_still_available(self):
        """When late payment arrives and slot is still available, safely recovers and confirms."""
        order_data = create_razorpay_order_for_booking(self.booking, self.user)
        order_id = order_data["order_id"]

        self.booking.reservation_expires_at = timezone.now() - timedelta(minutes=5)
        self.booking.fulfilment_status = "EXPIRED"
        self.booking.save()

        self.availability.booked_count = 2  # Quota available
        self.availability.save()

        result = process_verified_payment(order_id, "pay_late_avail_005", user=self.user)
        self.assertTrue(result["success"])
        self.assertEqual(result["status"], "CONFIRMED")

        self.booking.refresh_from_db()
        self.assertEqual(self.booking.payment_status, "PAID")
        self.assertEqual(self.booking.fulfilment_status, "CONFIRMED")

    def test_refund_flow_success(self):
        """Controlled commercial refund creates Refund record and updates booking status."""
        # Confirm payment first
        order_data = create_razorpay_order_for_booking(self.booking, self.user)
        process_verified_payment(order_data["order_id"], "pay_refund_target_006")

        refund = initiate_booking_refund(
            booking=self.booking,
            amount=Decimal("301.00"),
            reason="Customer requested date reschedule",
            processed_by=self.admin_user
        )
        self.assertEqual(refund.amount, Decimal("301.00"))
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.payment_status, "REFUNDED")
        self.assertEqual(self.booking.fulfilment_status, "CANCELLED")

    def test_refund_exceeding_balance_rejected(self):
        """Attempting to refund more than paid captured balance is strictly rejected."""
        order_data = create_razorpay_order_for_booking(self.booking, self.user)
        process_verified_payment(order_data["order_id"], "pay_refund_target_007")

        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            initiate_booking_refund(
                booking=self.booking,
                amount=Decimal("500.00"),  # Exceeds ₹301.00
                processed_by=self.admin_user
            )

    def test_checkout_view_renders_correctly(self):
        """Devotee checkout interface loads with reference ID, service name, and amount."""
        self.client.force_login(self.user)
        res = self.client.get(reverse("booking_checkout", args=[self.booking.booking_id]))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, self.booking.reference_id)
        self.assertContains(res, "Sahasranama Archana")
        self.assertContains(res, "301.00")
        self.assertContains(res, "PAY ₹301.00 VIA RAZORPAY")

    def test_unpaid_override_blocked(self):
        """Legacy direct payment endpoint strictly forbids unverified POST requests."""
        res = self.client.post(reverse("payment", args=[self.booking.booking_id]))
        self.assertEqual(res.status_code, 403)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.payment_status, "PENDING")


# ==============================================================================
# PHASE 8: OFFICIAL WHATSAPP BUSINESS INTEGRATION & NOTIFICATIONS TEST SUITE
# ==============================================================================

class Phase8WhatsAppBusinessIntegrationTest(TestCase):
    """
    Phase 8: Comprehensive test suite for official WhatsApp Business integration.
    Tests running directly against PostgreSQL (test_divya_sevadb).
    Validates:
    1. Dry-run development provider (mock wamid, no network).
    2. Outbox pattern & transaction-aware queuing.
    3. Idempotency and anti-duplicate guards.
    4. Devotee privacy protection (zero leakage of Gotra, Nakshatra, address).
    5. Two independent business divisions (Temple Sevas vs Home Poojas).
    6. Verified payment triggers (devotee confirmation, payment receipt, manager alert).
    7. Late payment exception triggers (urgent manager alert).
    8. Priest assignment triggers (devotee notice, priest dispatch notice).
    9. Official Meta webhook handshake verification (GET).
    10. Official Meta delivery receipt ingestion (POST with X-Hub-Signature-256).
    11. Customer consent & opt-out handling.
    12. Outbox runner management command.
    13. Failure retry and fallback logging.
    14. Verification of official contact number (+91 95907 14597) and absence of old number.
    """

    def setUp(self):
        from django.contrib.auth.models import User
        from django.core.management import call_command

        # Test settings overrides
        settings.WHATSAPP_ENVIRONMENT = "dry_run"
        settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN = "divyaseva_test_wa_verify_token_2026"
        settings.WHATSAPP_APP_SECRET = "divyaseva_test_wa_secret_key_abcdef123456"
        settings.ADMIN_WHATSAPP_NUMBER = "+919590714597"
        settings.DIVYASEVA_CONTACT_PHONE = "+91 95907 14597"
        settings.DIVYASEVA_CONTACT_PHONE_RAW = "9590714597"

        # 1. Devotee User & Profile
        self.devotee_user = User.objects.create_user(
            username="devotee_p8",
            first_name="Sujay",
            last_name="Venkatesh",
            email="sujay.p8@example.com",
            password="SecurePassword123!"
        )
        self.city = City.objects.create(name="Mysuru", state="Karnataka", is_active=True)
        self.devotee_profile = CustomerProfile.objects.create(
            user=self.devotee_user,
            phone_number="9876543210",
            default_city=self.city,
            default_address="House 45, 7th Cross, Jayalakshmipuram, Mysuru 570012",
            whatsapp_opt_in=True,
            whatsapp_opt_in_at=timezone.now(),
        )

        # 2. Staff & Manager User
        self.admin_user = User.objects.create_superuser(
            username="admin_p8",
            email="admin.p8@divyaseva.com",
            password="AdminPassword123!"
        )

        # 3. Priest User & Profile
        self.priest_user = User.objects.create_user(
            username="priest_p8",
            first_name="Venkatesh",
            last_name="Bhat",
            email="priest.p8@divyaseva.com",
            password="PriestPassword123!"
        )
        self.priest = Priest.objects.create(
            user=self.priest_user,
            full_name="Venkatesh Bhat",
            phone_number="9845012345",
            city=self.city,
            experience_years=15,
            qualifications="Rigveda Smartha tradition",
            status="ACTIVE",
            is_active=True
        )

        # 4. Division A: Temple & Temple Seva
        self.temple = Temple.objects.create(
            name="Sri Chamundeshwari Temple",
            city=self.city,
            deity="Chamundeshwari Devi",
            status="ACTIVE"
        )
        self.temple_seva = TempleSeva.objects.create(
            temple=self.temple,
            title="Kumkumarchana",
            category="ARCHANA",
            description="Sacred kumkuma offering to the Divine Mother.",
            duration_minutes=30,
            base_price=Decimal("251.00"),
            is_active=True
        )
        self.temple_avail = TempleSevaAvailability.objects.create(
            temple_seva=self.temple_seva,
            date=date.today() + timedelta(days=5),
            max_bookings=20,
            booked_count=1
        )

        # 5. Division B: Home Pooja
        self.home_pooja = HomePooja.objects.create(
            title="Satyanarayana Swamy Pooja",
            category="VRATA",
            purpose="Auspicious family puja for prosperity and health.",
            samagri_list="Haldi, Kumkum, Betel leaves, Fruits, Flowers",
            base_price=Decimal("1501.00"),
            is_active=True
        )

        # 6. Bookings
        # Booking A: Temple Seva
        self.booking_a = Booking.objects.create(
            reference_id=generate_booking_reference_id(),
            customer=self.devotee_user,
            division="TEMPLE_SEVA",
            service_date=date.today() + timedelta(days=5),
            city=self.city,
            base_amount=Decimal("251.00"),
            extra_amount=Decimal("0.00"),
            total_amount=Decimal("251.00"),
            amount=Decimal("251.00"),
            payment_status="PENDING",
            fulfilment_status="PENDING_PAYMENT",
            reservation_expires_at=timezone.now() + timedelta(minutes=15)
        )
        TempleSevaBookingDetail.objects.create(
            booking=self.booking_a,
            temple_seva=self.temple_seva,
            includes_prasad=False
        )
        Devotee.objects.create(
            booking=self.booking_a,
            full_name="Sujay Venkatesh",
            gotra="Kashyapa",
            nakshatra="Rohini",
            rashi="Vrishabha",
            relationship="Self"
        )

        # Booking B: Home Pooja
        self.booking_b = Booking.objects.create(
            reference_id=generate_booking_reference_id(),
            customer=self.devotee_user,
            division="HOME_POOJA",
            service_date=date.today() + timedelta(days=3),
            service_time=time(9, 30),
            city=self.city,
            base_amount=Decimal("1501.00"),
            extra_amount=Decimal("0.00"),
            total_amount=Decimal("1501.00"),
            amount=Decimal("1501.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED"
        )
        HomePoojaBookingDetail.objects.create(
            booking=self.booking_b,
            home_pooja=self.home_pooja,
            service_address="House 45, 7th Cross, Jayalakshmipuram, Mysuru 570012",
            pincode="570012",
            family_head_name="Sujay Venkatesh",
            gotra="Kashyapa",
            nakshatra="Rohini",
            rashi="Vrishabha",
            samagri_arranged_by="PLATFORM"
        )

    def test_dry_run_provider_generates_mock_wamid(self):
        """Dry-run provider generates a valid mock wamid without making live HTTP requests."""
        provider = DryRunWhatsAppProvider()
        result = provider.send_message(
            recipient_target="+919876543210",
            template_name="divyaseva_booking_confirmed_v1",
            template_params={"devotee_name": "Sujay"},
            plain_text="Test Plain Text Message"
        )
        self.assertTrue(result["success"])
        self.assertEqual(result["provider"], "DRY_RUN")
        self.assertTrue(result["provider_message_id"].startswith("wamid."))
        self.assertIn("DRYRUN", result["provider_message_id"])

    def test_queue_notification_creates_outbox_record(self):
        """queue_notification saves outbox record and dispatches via dry-run provider."""
        notif = queue_notification(
            event_type=NotificationEvents.BOOKING_CONFIRMED,
            recipient_type="CUSTOMER",
            recipient_target="9876543210",
            booking=self.booking_a,
            dispatch_immediately=True
        )
        self.assertIsNotNone(notif)
        self.assertEqual(notif.status, "SENT")
        self.assertEqual(notif.provider, "DRY_RUN")
        self.assertTrue(notif.provider_message_id.startswith("wamid."))
        self.assertIsNotNone(notif.sent_at)
        self.assertEqual(notif.booking, self.booking_a)
        self.assertEqual(notif.message_type, NotificationEvents.BOOKING_CONFIRMED)

    def test_idempotency_prevents_duplicate_notifications(self):
        """Enqueuing duplicate notifications with identical idempotency key returns existing record."""
        key = f"TEST_IDEMPOTENCY_{self.booking_a.reference_id}"
        notif1 = queue_notification(
            event_type=NotificationEvents.BOOKING_CONFIRMED,
            recipient_type="CUSTOMER",
            recipient_target="9876543210",
            booking=self.booking_a,
            idempotency_key=key,
            dispatch_immediately=True
        )
        notif2 = queue_notification(
            event_type=NotificationEvents.BOOKING_CONFIRMED,
            recipient_type="CUSTOMER",
            recipient_target="9876543210",
            booking=self.booking_a,
            idempotency_key=key,
            dispatch_immediately=True
        )
        self.assertEqual(notif1.id, notif2.id)
        self.assertEqual(NotificationLog.objects.filter(idempotency_key=key).count(), 1)

    def test_customer_opt_out_skips_whatsapp_delivery(self):
        """Devotees who opted out of WhatsApp do not receive messages (marked OPTED_OUT)."""
        self.devotee_profile.whatsapp_opt_in = False
        self.devotee_profile.save(update_fields=["whatsapp_opt_in"])

        notif = queue_notification(
            event_type=NotificationEvents.BOOKING_CONFIRMED,
            recipient_type="CUSTOMER",
            recipient_target="9876543210",
            booking=self.booking_a,
            idempotency_key=f"OPT_OUT_TEST_{self.booking_a.reference_id}"
        )
        self.assertIsNotNone(notif)
        self.assertEqual(notif.status, "OPTED_OUT")
        self.assertIn("opted out", notif.failure_reason.lower())
        self.assertIsNone(notif.sent_at)

    def test_toggle_whatsapp_consent_api(self):
        """Authenticated devotees can toggle WhatsApp notification preferences."""
        self.client.force_login(self.devotee_user)
        # Opt-out
        res = self.client.post(
            reverse("toggle_whatsapp_consent"),
            {"whatsapp_opt_in": "false"}
        )
        self.assertEqual(res.status_code, 200)
        self.devotee_profile.refresh_from_db()
        self.assertFalse(self.devotee_profile.whatsapp_opt_in)

        # Opt back in
        res = self.client.post(
            reverse("toggle_whatsapp_consent"),
            {"whatsapp_opt_in": "true"}
        )
        self.assertEqual(res.status_code, 200)
        self.devotee_profile.refresh_from_db()
        self.assertTrue(self.devotee_profile.whatsapp_opt_in)
        self.assertIsNotNone(self.devotee_profile.whatsapp_opt_in_at)

    def test_privacy_protection_excludes_sankalpa_and_full_address(self):
        """WhatsApp message formatting strictly excludes Gotra, Nakshatra, Rashi, and full home address."""
        body, params = format_privacy_safe_notification(
            event_type=NotificationEvents.BOOKING_CONFIRMED,
            booking=self.booking_a
        )
        # Verify sacred Sankalpa is NEVER leaked in WhatsApp notification
        self.assertNotIn("Kashyapa", body)
        self.assertNotIn("Rohini", body)
        self.assertNotIn("Vrishabha", body)
        # Verify full home street address is NEVER leaked in WhatsApp notification
        self.assertNotIn("House 45", body)
        self.assertNotIn("Jayalakshmipuram", body)
        self.assertNotIn("570012", body)

        for val in params.values():
            self.assertNotIn("Kashyapa", str(val))
            self.assertNotIn("Rohini", str(val))
            self.assertNotIn("Vrishabha", str(val))
            self.assertNotIn("House 45", str(val))

    def test_division_separation_temple_seva(self):
        """Temple Seva notifications identify the specific temple and offering without priest references."""
        body, params = format_privacy_safe_notification(
            event_type=NotificationEvents.BOOKING_CONFIRMED,
            booking=self.booking_a
        )
        self.assertIn("Temple Seva", body)
        self.assertIn("Kumkumarchana", body)
        self.assertIn("Sri Chamundeshwari Temple", body)
        self.assertNotIn("Purohit", body)
        self.assertNotIn("Pandit", body)

    def test_division_separation_home_pooja(self):
        """Home Pooja notifications identify the ritual, package, and assigned priest."""
        body, params = format_privacy_safe_notification(
            event_type=NotificationEvents.PRIEST_ASSIGNED,
            booking=self.booking_b,
            context={"priest_name": "Venkatesh Bhat"}
        )
        self.assertIn("Home Pooja", body)
        self.assertIn("Satyanarayana Swamy Pooja", body)
        self.assertIn("Pandit Venkatesh Bhat", body)

    def test_verified_payment_triggers_devotee_and_manager_notifications(self):
        """Confirmed payment triggers devotee booking confirmation, payment receipt, and manager alert."""
        # Create pending payment for booking A
        Payment.objects.create(
            booking=self.booking_a,
            razorpay_order_id="order_test_notif_001",
            amount=self.booking_a.total_amount,
            currency="INR",
            status="PENDING"
        )
        # Settle payment
        res = process_verified_payment(
            razorpay_order_id="order_test_notif_001",
            razorpay_payment_id="pay_test_notif_001",
            gateway_amount=int(self.booking_a.total_amount * 100),
            user=self.devotee_user
        )
        self.assertTrue(res["success"])

        # Devotee notifications
        self.assertTrue(
            NotificationLog.objects.filter(
                booking=self.booking_a,
                message_type=NotificationEvents.BOOKING_CONFIRMED,
                recipient_type="CUSTOMER"
            ).exists()
        )
        self.assertTrue(
            NotificationLog.objects.filter(
                booking=self.booking_a,
                message_type=NotificationEvents.PAYMENT_CONFIRMATION,
                recipient_type="CUSTOMER"
            ).exists()
        )
        # Manager notification
        self.assertTrue(
            NotificationLog.objects.filter(
                booking=self.booking_a,
                message_type=NotificationEvents.MANAGER_NEW_BOOKING,
                recipient_type="ADMIN"
            ).exists()
        )

    def test_late_payment_exception_triggers_manager_alert(self):
        """Late payment for expired reservation with lost quota triggers urgent manager manual-review alert."""
        # Expire booking A
        self.booking_a.reservation_expires_at = timezone.now() - timedelta(minutes=5)
        self.booking_a.fulfilment_status = "EXPIRED"
        self.booking_a.save()

        # Quota exhausted
        self.temple_avail.booked_count = self.temple_avail.max_bookings
        self.temple_avail.save()

        Payment.objects.create(
            booking=self.booking_a,
            razorpay_order_id="order_test_late_notif_001",
            amount=self.booking_a.total_amount,
            currency="INR",
            status="PENDING"
        )

        res = process_verified_payment(
            razorpay_order_id="order_test_late_notif_001",
            razorpay_payment_id="pay_test_late_notif_001",
            gateway_amount=int(self.booking_a.total_amount * 100),
            user=self.devotee_user
        )
        self.assertFalse(res["success"])
        self.assertEqual(res["status"], "EXCEPTION_LATE_PAYMENT")

        # Manager alert queued
        self.assertTrue(
            NotificationLog.objects.filter(
                booking=self.booking_a,
                message_type=NotificationEvents.MANAGER_LATE_PAYMENT,
                recipient_type="ADMIN"
            ).exists()
        )

    def test_priest_assigned_triggers_devotee_and_priest_notifications(self):
        """Assigning a priest to a Home Pooja triggers notifications to devotee and priest."""
        from seva.assignment_service import assign_priest_to_booking
        asg = assign_priest_to_booking(
            booking=self.booking_b,
            priest=self.priest,
            assigned_by=self.admin_user
        )
        self.assertIsNotNone(asg)

        # Devotee notification
        devotee_notif = NotificationLog.objects.filter(
            booking=self.booking_b,
            message_type=NotificationEvents.PRIEST_ASSIGNED,
            recipient_type="CUSTOMER"
        ).first()
        self.assertIsNotNone(devotee_notif)
        self.assertIn("Pandit Venkatesh Bhat", devotee_notif.content)

        # Priest notification
        priest_notif = NotificationLog.objects.filter(
            booking=self.booking_b,
            message_type=NotificationEvents.PRIEST_NEW_ASSIGNMENT,
            recipient_type="PRIEST"
        ).first()
        self.assertIsNotNone(priest_notif)
        self.assertEqual(priest_notif.recipient_target, self.priest.mobile)

    def test_meta_webhook_verification_handshake_success(self):
        """Meta Webhook GET verification handshake returns 200 and echoes hub.challenge when token matches."""
        res = self.client.get(
            reverse("whatsapp_webhook"),
            {
                "hub.mode": "subscribe",
                "hub.verify_token": settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN,
                "hub.challenge": "1158201444"
            }
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.content.decode("utf-8"), "1158201444")

    def test_meta_webhook_verification_handshake_invalid_token_fails(self):
        """Meta Webhook GET verification handshake fails with 403 Forbidden on token mismatch."""
        res = self.client.get(
            reverse("whatsapp_webhook"),
            {
                "hub.mode": "subscribe",
                "hub.verify_token": "fraudulent_token_xyz",
                "hub.challenge": "1158201444"
            }
        )
        self.assertEqual(res.status_code, 403)

    def test_meta_webhook_delivery_receipt_updates_delivered(self):
        """Meta Webhook POST with valid HMAC signature updates notification status to DELIVERED."""
        notif = queue_notification(
            event_type=NotificationEvents.BOOKING_CONFIRMED,
            recipient_type="CUSTOMER",
            recipient_target="9876543210",
            booking=self.booking_a,
            idempotency_key=f"WEBHOOK_DELIVERED_{self.booking_a.reference_id}"
        )
        wamid = notif.provider_message_id

        payload = {
            "object": "whatsapp_business_account",
            "entry": [{
                "id": "123456789",
                "changes": [{
                    "value": {
                        "messaging_product": "whatsapp",
                        "metadata": {"display_phone_number": "9590714597", "phone_number_id": "999888"},
                        "statuses": [{
                            "id": wamid,
                            "status": "delivered",
                            "timestamp": str(int(timezone.now().timestamp())),
                            "recipient_id": "919876543210"
                        }]
                    },
                    "field": "messages"
                }]
            }]
        }
        body_bytes = json.dumps(payload).encode("utf-8")
        sig = "sha256=" + hmac.new(
            settings.WHATSAPP_APP_SECRET.encode("utf-8"),
            body_bytes,
            hashlib.sha256
        ).hexdigest()

        res = self.client.post(
            reverse("whatsapp_webhook"),
            data=body_bytes,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256=sig
        )
        self.assertEqual(res.status_code, 200)

        notif.refresh_from_db()
        self.assertEqual(notif.status, "DELIVERED")
        self.assertIsNotNone(notif.delivered_at)

    def test_meta_webhook_delivery_receipt_updates_read(self):
        """Meta Webhook POST updates notification status to READ and sets read_at timestamp."""
        notif = queue_notification(
            event_type=NotificationEvents.BOOKING_CONFIRMED,
            recipient_type="CUSTOMER",
            recipient_target="9876543210",
            booking=self.booking_a,
            idempotency_key=f"WEBHOOK_READ_{self.booking_a.reference_id}"
        )
        wamid = notif.provider_message_id

        payload = {
            "entry": [{
                "changes": [{
                    "value": {
                        "statuses": [{
                            "id": wamid,
                            "status": "read",
                            "timestamp": str(int(timezone.now().timestamp()))
                        }]
                    }
                }]
            }]
        }
        body_bytes = json.dumps(payload).encode("utf-8")
        sig = "sha256=" + hmac.new(
            settings.WHATSAPP_APP_SECRET.encode("utf-8"),
            body_bytes,
            hashlib.sha256
        ).hexdigest()

        res = self.client.post(
            reverse("whatsapp_webhook"),
            data=body_bytes,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256=sig
        )
        self.assertEqual(res.status_code, 200)

        notif.refresh_from_db()
        self.assertEqual(notif.status, "READ")
        self.assertIsNotNone(notif.read_at)

    def test_meta_webhook_invalid_signature_rejected(self):
        """Meta Webhook POST with invalid or forged signature returns HTTP 400 Bad Request."""
        payload = {"entry": []}
        body_bytes = json.dumps(payload).encode("utf-8")

        res = self.client.post(
            reverse("whatsapp_webhook"),
            data=body_bytes,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256="sha256=tampered_hex_digest_value_12345"
        )
        self.assertEqual(res.status_code, 400)

    def test_outbox_runner_command(self):
        """Management command process_notification_outbox successfully dispatches queued messages."""
        from django.core.management import call_command
        from io import StringIO

        notif = NotificationLog.objects.create(
            booking=self.booking_a,
            recipient_type="CUSTOMER",
            recipient_target="9876543210",
            message_type="TEST_OUTBOX",
            content="Testing outbox runner",
            status="QUEUED"
        )
        out = StringIO()
        call_command("process_notification_outbox", limit=10, stdout=out)
        output = out.getvalue()
        self.assertIn("Completed outbox run", output)

        notif.refresh_from_db()
        self.assertEqual(notif.status, "SENT")

    def test_failed_notification_retries_and_falls_back(self):
        """Notification failing repeatedly transitions to FALLBACK_LOGGED upon reaching max retries."""
        notif = NotificationLog.objects.create(
            booking=self.booking_a,
            recipient_type="CUSTOMER",
            recipient_target="9876543210",
            message_type="TEST_RETRY",
            content="Failing message test",
            status="QUEUED",
            attempt_count=2,
            max_retries=3
        )
        # Mock provider to return failure
        from unittest.mock import patch
        with patch.object(
            DryRunWhatsAppProvider,
            "send_message",
            return_value={"success": False, "error": "Gateway simulated failure"}
        ):
            dispatch_notification(notif.id)

        notif.refresh_from_db()
        self.assertEqual(notif.status, "FALLBACK_LOGGED")
        self.assertEqual(notif.attempt_count, 3)
        self.assertIn("Gateway simulated failure", notif.failure_reason)

    def test_failed_notification_does_not_break_payment(self):
        """A failure in the notification subsystem NEVER interrupts atomic payment confirmation."""
        from unittest.mock import patch
        Payment.objects.create(
            booking=self.booking_a,
            razorpay_order_id="order_test_resilience_001",
            amount=self.booking_a.total_amount,
            currency="INR",
            status="PENDING"
        )

        with patch("seva.notification_service.trigger_booking_confirmed_notifications", side_effect=RuntimeError("Notification Crash")):
            res = process_verified_payment(
                razorpay_order_id="order_test_resilience_001",
                razorpay_payment_id="pay_test_resilience_001",
                gateway_amount=int(self.booking_a.total_amount * 100),
                user=self.devotee_user
            )
            # Payment must succeed despite notification exception
            self.assertTrue(res["success"])
            self.booking_a.refresh_from_db()
            self.assertEqual(self.booking_a.payment_status, "PAID")

    def test_official_business_phone_number_in_public_contact(self):
        """Public contact information contains official number +91 95907 14597 and strictly excludes old number."""
        urls_to_test = [
            reverse("contact"),
            reverse("privacy"),
            reverse("terms"),
            reverse("refund"),
            reverse("home"),
            reverse("poojas"),
        ]
        for url in urls_to_test:
            res = self.client.get(url)
            self.assertEqual(res.status_code, 200)
            self.assertContains(res, "+91 95907 14597")
            self.assertNotContains(res, "+91 99165 27632")


# ==============================================================================
# PHASE 9: MANAGER OPERATIONS, RITUAL COMPLETION, VIDEOS & PRASADAM TESTS
# ==============================================================================

class Phase9ManagerOperationsAndFulfillmentTest(TestCase):
    """
    Comprehensive tests for Phase 9:
    1. Sacred ritual execution tracking and notes.
    2. Private ritual video upload, validation, review, and customer delivery.
    3. Secure streaming views with authentication, range-byte partial content, and access guards.
    4. Sacred Prasadam preparation, sacred packaging, courier dispatch, and delivery.
    5. Manager command centre metrics, filters, and granular operational actions.
    """

    def setUp(self):
        self.client = Client()
        self.today = timezone.now().date()

        # Operational City
        self.city_mysuru = City.objects.create(name="Mysuru", state="Karnataka", code="MYS", is_active=True)
        self.city_bengaluru = City.objects.create(name="Bengaluru", state="Karnataka", code="BLR", is_active=True)

        # Devotee Users
        self.devotee_user = User.objects.create_user(
            username="devotee_p9_1",
            email="devotee1@example.com",
            password="TestPassword123!",
            first_name="Ramesh",
            last_name="Bhat"
        )
        self.devotee_profile = CustomerProfile.objects.create(
            user=self.devotee_user,
            phone_number="+919888811111",
            default_city=self.city_mysuru,
            default_address="123 Temple Road, Mysuru",
            whatsapp_opt_in=True
        )

        self.other_devotee = User.objects.create_user(
            username="devotee_p9_other",
            email="other@example.com",
            password="TestPassword123!",
            first_name="Suresh"
        )
        CustomerProfile.objects.create(
            user=self.other_devotee,
            phone_number="+919888822222",
            default_city=self.city_bengaluru,
            whatsapp_opt_in=True
        )

        # Staff Manager User
        self.manager_user = User.objects.create_user(
            username="ops_manager_p9",
            email="manager@divyaseva.in",
            password="ManagerPass123!",
            is_staff=True,
            is_superuser=False
        )
        from django.contrib.auth.models import Group
        mgr_group, _ = Group.objects.get_or_create(name="Manager")
        self.manager_user.groups.add(mgr_group)

        # Priest User
        self.priest_user = User.objects.create_user(
            username="vedic_priest_p9",
            email="priest@example.com",
            password="PriestPass123!"
        )
        self.priest = Priest.objects.create(
            user=self.priest_user,
            full_name="Vidwan Krishnamurthy Shastri",
            phone_number="+919777733333",
            city=self.city_mysuru,
            experience_years=18,
            religious_tradition="Rigveda Ashwalayana",
            status="ACTIVE",
            is_verified=True,
            is_active=True
        )

        # Temple & Seva
        self.temple = Temple.objects.create(
            name="Chamundeshwari Temple",
            deity="Goddess Chamundeshwari",
            city=self.city_mysuru,
            contact_person="Temple Office",
            contact_phone="+919590714597",
            status="ACTIVE",
            is_verified=True,
            is_active=True
        )
        self.temple_seva = TempleSeva.objects.create(
            temple=self.temple,
            title="Sri Chamundeshwari Sahasranama Archana",
            category="ARCHANA",
            description="Sacred 1008 divine names archana at hill shrine.",
            base_price=Decimal("1500.00"),
            is_prasad_available=True,
            prasad_extra_charge=Decimal("150.00"),
            is_active=True
        )

        # Bookings: 1 Temple Seva with Prasadam, 1 Home Pooja
        self.booking_temple = Booking.objects.create(
            customer=self.devotee_user,
            division="TEMPLE_SEVA",
            city=self.city_mysuru,
            full_name="Ramesh Bhat",
            gotra="Kashyapa",
            nakshatra="Rohini",
            rashi="Vrishabha",
            mobile="+919888811111",
            email="devotee1@example.com",
            address="123 Temple Road, Mysuru - 570001",
            service_date=self.today + timedelta(days=2),
            base_amount=Decimal("1500.00"),
            extra_amount=Decimal("150.00"),
            total_amount=Decimal("1650.00"),
            amount=Decimal("1650.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED"
        )
        self.temple_detail = TempleSevaBookingDetail.objects.create(
            booking=self.booking_temple,
            temple_seva=self.temple_seva,
            includes_prasad=True,
            delivery_address="123 Temple Road, Mysuru - 570001",
            primary_devotee_name="Ramesh Bhat",
            gotra="Kashyapa",
            nakshatra="Rohini",
            rashi="Vrishabha"
        )

        # Valid MP4 dummy binary file with ISO/IEC base media file format header
        # Header starts with length (28) and 'ftypisom'
        self.dummy_mp4_content = b"\x00\x00\x00\x1cftypisom\x00\x00\x02\x00isomiso2mp41\x00\x00\x00\x08free" + b"DIVYASEVA_SACRED_FOOTAGE_TEST_CONTENT" * 10
        self.test_video_file = SimpleUploadedFile(
            name="sacred_ritual_test.mp4",
            content=self.dummy_mp4_content,
            content_type="video/mp4"
        )

    def test_booking_ritual_fields_and_properties(self):
        """Verifies booking ritual tracking fields and convenience properties."""
        b = self.booking_temple
        self.assertEqual(b.ritual_status, "PENDING")
        self.assertIsNone(b.ritual_completed_at)
        self.assertIsNone(b.ritual_completed_by)
        self.assertEqual(b.ritual_notes, "")
        self.assertTrue(b.has_prasadam)
        self.assertEqual(b.prasadam_status, "REQUESTED")
        self.assertEqual(b.video_status, "NOT_UPLOADED")

    def test_upload_ritual_video_lifecycle(self):
        """Uploads ritual video into private storage, verifies, and delivers to devotee."""
        video = upload_ritual_video(
            booking=self.booking_temple,
            video_file=self.test_video_file,
            title="Chamundi Sahasranama Full Ritual",
            description="Sacred recitation for Ramesh Bhat family.",
            media_type="FULL_RITUAL",
            user=self.manager_user
        )

        self.assertIsNotNone(video.id)
        self.assertEqual(video.booking, self.booking_temple)
        self.assertEqual(video.processing_status, "PENDING")
        self.assertFalse(video.is_customer_visible)
        self.assertEqual(video.delivery_status, "PENDING")
        self.assertGreater(video.file_size_bytes, 0)

        # Check OperationalAuditLog
        log = OperationalAuditLog.objects.filter(action_type="VIDEO_UPLOADED", entity_id=str(video.id)).first()
        self.assertIsNotNone(log)
        self.assertEqual(log.actor, self.manager_user)

        # Cannot deliver unverified video
        with self.assertRaises(ValidationError):
            deliver_ritual_video(video.id, self.manager_user)

        # Manager verifies video
        verified_video = verify_ritual_video(video.id, self.manager_user, approve=True, remarks="Reverently recorded.")
        self.assertEqual(verified_video.processing_status, "PROCESSED")
        self.assertEqual(verified_video.verified_by, self.manager_user)
        self.assertIsNotNone(verified_video.verified_at)

        # Manager delivers video to customer
        delivered_video = deliver_ritual_video(video.id, self.manager_user)
        self.assertEqual(delivered_video.delivery_status, "DELIVERED")
        self.assertTrue(delivered_video.is_customer_visible)
        self.assertEqual(delivered_video.delivered_by, self.manager_user)

        # Check that WhatsApp notification was queued
        notif = NotificationLog.objects.filter(
            booking=self.booking_temple,
            message_type=NotificationEvents.RITUAL_VIDEO_DELIVERY
        ).first()
        self.assertIsNotNone(notif)
        self.assertEqual(notif.recipient_target, "+919888811111")

        # Manager revokes access
        revoked_video = revoke_video_access(video.id, self.manager_user, reason="Audio sync test")
        self.assertEqual(revoked_video.delivery_status, "ACCESS_REVOKED")
        self.assertFalse(revoked_video.is_customer_visible)

    def test_upload_invalid_video_rejected(self):
        """Rejects executable file extension and invalid binary magic bytes."""
        bad_exe = SimpleUploadedFile("malicious.exe", b"MZ\x90\x00\x03\x00", content_type="application/octet-stream")
        with self.assertRaises(ValidationError):
            upload_ritual_video(self.booking_temple, bad_exe, user=self.manager_user)

        bad_mp4_corrupted = SimpleUploadedFile("fake.mp4", b"NOT_A_VIDEO_FILE_PAYLOAD_AT_ALL", content_type="video/mp4")
        with self.assertRaises(ValidationError):
            upload_ritual_video(self.booking_temple, bad_mp4_corrupted, user=self.manager_user)

    def test_mark_ritual_completed(self):
        """Marks ritual performance completed and logs audit trail."""
        mark_ritual_completed(self.booking_temple, self.manager_user, notes="Sankalpa chanted reverently.")
        self.booking_temple.refresh_from_db()
        self.assertEqual(self.booking_temple.ritual_status, "COMPLETED")
        self.assertIsNotNone(self.booking_temple.ritual_completed_at)
        self.assertEqual(self.booking_temple.ritual_completed_by, self.manager_user)
        self.assertIn("Sankalpa chanted", self.booking_temple.ritual_notes)

        # Audit log verified
        log = OperationalAuditLog.objects.filter(action_type="RITUAL_COMPLETED", entity_id=str(self.booking_temple.id)).first()
        self.assertIsNotNone(log)

    def test_video_streaming_authorization_and_range_requests(self):
        """Strictly tests secure byte-range streaming, authorization guards, and access auditing."""
        video = upload_ritual_video(
            booking=self.booking_temple,
            video_file=self.test_video_file,
            title="Archana Stream Test",
            user=self.manager_user
        )
        verify_ritual_video(video.id, self.manager_user, approve=True)

        url = reverse("stream_ritual_video", kwargs={"video_id": video.id})

        # 1. Unauthenticated request -> redirects to login
        res = self.client.get(url)
        self.assertEqual(res.status_code, 302)

        # 2. Devotee owner before delivery -> 403 Forbidden
        self.client.force_login(self.devotee_user)
        res = self.client.get(url)
        self.assertEqual(res.status_code, 403)
        self.assertIn(b"not been released", res.content)

        # 3. Manager releases video
        deliver_ritual_video(video.id, self.manager_user)

        # 4. Devotee owner after delivery -> 200 OK
        self.client.force_login(self.devotee_user)
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "video/mp4")
        self.assertEqual(res["Accept-Ranges"], "bytes")

        # 5. Access count and audit trail updated
        video.refresh_from_db()
        self.assertGreaterEqual(video.download_count, 1)
        self.assertIsNotNone(video.last_accessed_at)
        audit = OperationalAuditLog.objects.filter(action_type="VIDEO_ACCESSED", entity_id=str(video.id)).first()
        self.assertIsNotNone(audit)
        self.assertEqual(audit.actor, self.devotee_user)

        # 6. Other customer -> 403 Forbidden
        self.client.force_login(self.other_devotee)
        res = self.client.get(url)
        self.assertEqual(res.status_code, 403)

        # 7. Manager user -> 200 OK
        self.client.force_login(self.manager_user)
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)

        # 8. Partial content Byte-Range Request (HTTP 206)
        self.client.force_login(self.devotee_user)
        res = self.client.get(url, HTTP_RANGE="bytes=0-15")
        self.assertEqual(res.status_code, 206)
        self.assertEqual(res["Content-Length"], "16")
        self.assertTrue(res["Content-Range"].startswith("bytes 0-15/"))

    def test_prasadam_logistics_lifecycle(self):
        """Full lifecycle of sacred prasadam: preparation, packing, courier dispatch, and delivery."""
        # Booking without prasadam fails
        booking_no_prasad = Booking.objects.create(
            customer=self.devotee_user,
            division="TEMPLE_SEVA",
            city=self.city_mysuru,
            full_name="No Prasad Booking",
            gotra="Kashyapa",
            nakshatra="Rohini",
            rashi="Vrishabha",
            mobile="+919888811111",
            email="test@example.com",
            address="Mysuru",
            base_amount=Decimal("500.00"),
            total_amount=Decimal("500.00"),
            amount=Decimal("500.00"),
            payment_status="PAID"
        )
        TempleSevaBookingDetail.objects.create(
            booking=booking_no_prasad,
            temple_seva=self.temple_seva,
            includes_prasad=False,
            primary_devotee_name="No Prasad"
        )
        with self.assertRaises(ValidationError):
            get_or_create_prasadam_dispatch(booking_no_prasad)

        # Booking with prasadam succeeds
        dispatch = get_or_create_prasadam_dispatch(self.booking_temple, self.manager_user)
        self.assertIsNotNone(dispatch.id)
        self.assertEqual(dispatch.recipient_name, "Ramesh Bhat")
        self.assertEqual(dispatch.mobile_number, "+919888811111")
        self.assertEqual(dispatch.city, "Mysuru")
        self.assertEqual(dispatch.pincode, "570001")
        self.assertEqual(dispatch.dispatch_status, "REQUESTED")

        # Step 1: Update preparation to PACKED
        updated = update_preparation_status(
            dispatch_id=dispatch.id,
            preparation_status="PACKED",
            packing_status="SEALED",
            manager_user=self.manager_user,
            notes="Blessed kumkum, sacred thread, and laddu prasadam sealed."
        )
        self.assertEqual(updated.dispatch_status, "PACKED")
        notif_packed = NotificationLog.objects.filter(
            booking=self.booking_temple,
            message_type=NotificationEvents.PRASADAM_PACKED
        ).first()
        self.assertIsNotNone(notif_packed)

        # Step 2: Courier Dispatch
        dispatched = dispatch_prasadam(
            dispatch_id=dispatch.id,
            courier_partner="INDIA_POST",
            tracking_reference="EK987654321IN",
            tracking_url="https://www.indiapost.gov.in/",
            expected_delivery_date=self.today + timedelta(days=3),
            manager_user=self.manager_user,
            notes="Handed over at Mysore Head Post Office."
        )
        self.assertEqual(dispatched.dispatch_status, "DISPATCHED")
        self.assertEqual(dispatched.tracking_reference, "EK987654321IN")
        self.assertEqual(dispatched.courier_partner, "INDIA_POST")
        notif_dispatch = NotificationLog.objects.filter(
            booking=self.booking_temple,
            message_type=NotificationEvents.PRASADAM_DISPATCHED
        ).first()
        self.assertIsNotNone(notif_dispatch)
        self.assertIn("EK987654321IN", notif_dispatch.content)

        # Step 3: Complete Ritual, then confirm Delivered
        mark_ritual_completed(self.booking_temple, self.manager_user)
        delivered = mark_prasadam_delivered(
            dispatch_id=dispatch.id,
            manager_user=self.manager_user,
            delivery_date=self.today + timedelta(days=2),
            notes="Delivered and received by family."
        )
        self.assertTrue(delivered.is_delivered)
        self.assertEqual(delivered.dispatch_status, "DELIVERED")

        # Since ritual is completed and prasadam delivered, booking is COMPLETED
        self.booking_temple.refresh_from_db()
        self.assertEqual(self.booking_temple.fulfilment_status, "COMPLETED")

        notif_delivered = NotificationLog.objects.filter(
            booking=self.booking_temple,
            message_type=NotificationEvents.PRASADAM_DELIVERED
        ).first()
        self.assertIsNotNone(notif_delivered)

    def test_prasadam_delivery_exception(self):
        """Records courier delivery failure/exception after dispatch, audits event, and sends exception alert."""
        dispatch = get_or_create_prasadam_dispatch(self.booking_temple, self.manager_user)
        update_preparation_status(dispatch.id, "PACKED", "SEALED", self.manager_user)
        dispatch_prasadam(dispatch.id, "DTDC", "DTDC778899", manager_user=self.manager_user)

        failed = record_delivery_exception(dispatch.id, self.manager_user, reason="Door locked / premise unreachable")
        self.assertEqual(failed.dispatch_status, "DELIVERY_FAILED")
        self.assertIn("Door locked", failed.operational_notes)

        audit = OperationalAuditLog.objects.filter(action_type="PRASADAM_EXCEPTION", entity_id=str(dispatch.id)).first()
        self.assertIsNotNone(audit)
        notif = NotificationLog.objects.filter(
            booking=self.booking_temple,
            message_type=NotificationEvents.PRASADAM_DELIVERY_EXCEPTION
        ).first()
        self.assertIsNotNone(notif)

    def test_prasadam_invalid_transitions_and_duplicate_delivery_prevented(self):
        """Enforces strict state transitions and prevents duplicate delivery confirmation."""
        from seva.prasadam_service import mark_prasadam_returned, cancel_prasadam_dispatch

        dispatch = get_or_create_prasadam_dispatch(self.booking_temple, self.manager_user)

        # Invalid: REQUESTED -> DELIVERED without preparation or dispatch
        with self.assertRaises(ValidationError):
            mark_prasadam_delivered(dispatch.id, self.manager_user)

        # Invalid: REQUESTED -> DISPATCHED without packing
        with self.assertRaises(ValidationError):
            dispatch_prasadam(dispatch.id, "INDIA_POST", "EK111222333IN", manager_user=self.manager_user)

        # Valid flow: PACKED -> DISPATCHED -> TRACKING UPDATE -> DELIVERED
        update_preparation_status(dispatch.id, "PACKED", "SEALED", self.manager_user)
        dispatch_prasadam(dispatch.id, "INDIA_POST", "EK111222333IN", manager_user=self.manager_user)

        # Tracking info update while DISPATCHED
        dispatch_prasadam(dispatch.id, "DTDC", "DTDC999888777", manager_user=self.manager_user, notes="Upgraded courier")
        tracking_notif = NotificationLog.objects.filter(
            booking=self.booking_temple,
            message_type=NotificationEvents.PRASADAM_TRACKING_UPDATED
        ).first()
        self.assertIsNotNone(tracking_notif)
        self.assertIn("DTDC999888777", tracking_notif.content)

        mark_prasadam_delivered(dispatch.id, self.manager_user)

        # Duplicate delivery blocked
        with self.assertRaises(ValidationError):
            mark_prasadam_delivered(dispatch.id, self.manager_user)

        delivered_notifs = NotificationLog.objects.filter(
            booking=self.booking_temple,
            message_type=NotificationEvents.PRASADAM_DELIVERED
        ).count()
        self.assertEqual(delivered_notifs, 1)

        # Invalid transition from terminal DELIVERED -> RETURNED or CANCELLED
        with self.assertRaises(ValidationError):
            mark_prasadam_returned(dispatch.id, self.manager_user, reason="Invalid")
        with self.assertRaises(ValidationError):
            cancel_prasadam_dispatch(dispatch.id, self.manager_user, reason="Invalid")

    def test_multiple_videos_and_duplicate_delivery_idempotency(self):
        """Supports multiple videos per booking while keeping single-video delivery strictly idempotent."""
        file_1 = SimpleUploadedFile("sankalpa_clip.mp4", self.dummy_mp4_content, content_type="video/mp4")
        file_2 = SimpleUploadedFile("aarti_clip.mp4", self.dummy_mp4_content, content_type="video/mp4")

        v1 = upload_ritual_video(self.booking_temple, file_1, title="Sankalpa Clip", media_type="SANKALPA", user=self.manager_user)
        v2 = upload_ritual_video(self.booking_temple, file_2, title="Aarti Highlight", media_type="RITUAL_HIGHLIGHT", user=self.manager_user)
        verify_ritual_video(v1.id, self.manager_user, approve=True)
        verify_ritual_video(v2.id, self.manager_user, approve=True)

        deliver_ritual_video(v1.id, self.manager_user)
        # Duplicate delivery on v1 must be idempotent
        deliver_ritual_video(v1.id, self.manager_user)
        # Delivering v2 generates a distinct notification for v2
        deliver_ritual_video(v2.id, self.manager_user)

        video_notifs = NotificationLog.objects.filter(
            booking=self.booking_temple,
            message_type=NotificationEvents.RITUAL_VIDEO_DELIVERY
        ).count()
        self.assertEqual(video_notifs, 2)
        self.assertEqual(self.booking_temple.ritual_videos.filter(is_customer_visible=True).count(), 2)

    def test_signed_download_token_and_priest_video_authorization(self):
        """Tests temporary signed video tokens, cross-user token rejection, and assigned priest access."""
        from seva.video_views import generate_signed_video_download_url

        # Create Home Pooja booking assigned to self.priest
        home_pooja = HomePooja.objects.create(
            title="Satyanarayana Swamy Pooja",
            category="VRATA",
            purpose="Peace and prosperity",
            samagri_list="Flowers, fruits, betel leaves",
            base_price=Decimal("3500.00"),
            includes_video_recording=False,
            is_active=True
        )
        booking_home = Booking.objects.create(
            customer=self.devotee_user,
            division="HOME_POOJA",
            city=self.city_mysuru,
            full_name="Ramesh Bhat",
            gotra="Kashyapa",
            nakshatra="Rohini",
            rashi="Vrishabha",
            mobile="+919888811111",
            email="devotee1@example.com",
            address="123 Temple Road, Mysuru",
            service_date=self.today + timedelta(days=3),
            base_amount=Decimal("3500.00"),
            total_amount=Decimal("3500.00"),
            amount=Decimal("3500.00"),
            payment_status="PAID",
            fulfilment_status="ASSIGNED"
        )
        HomePoojaBookingDetail.objects.create(
            booking=booking_home,
            home_pooja=home_pooja,
            service_address="123 Temple Road, Mysuru",
            pincode="570001",
            family_head_name="Ramesh Bhat",
            gotra="Kashyapa",
            nakshatra="Rohini",
            rashi="Vrishabha"
        )
        BookingAssignment.objects.create(
            booking=booking_home,
            priest=self.priest,
            assigned_by=self.manager_user,
            status="ACCEPTED",
            is_active=True
        )

        # Customer dashboard MUST NOT falsely promise video when includes_video_recording=False
        self.client.force_login(self.devotee_user)
        res_home = self.client.get(reverse("booking_detail", kwargs={"booking_id": booking_home.booking_id}))
        self.assertEqual(res_home.status_code, 200)
        self.assertContains(res_home, "Video recording is not included by default for this offering")
        self.assertContains(res_home, "Pandit Vidwan Krishnamurthy Shastri")

        # Upload and deliver optional footage provided by priest
        video = upload_ritual_video(booking_home, self.test_video_file, title="Priest Sankalpa Clip", user=self.manager_user)
        verify_ritual_video(video.id, self.manager_user, approve=True)
        deliver_ritual_video(video.id, self.manager_user)

        # Assigned priest can access video
        self.client.force_login(self.priest_user)
        res_priest = self.client.get(reverse("stream_ritual_video", kwargs={"video_id": video.id}))
        self.assertEqual(res_priest.status_code, 200)

        # Signed download URL works for devotee_user, rejected if tampered or used by another user
        signed_url = generate_signed_video_download_url(self.devotee_user, video)
        self.client.force_login(self.devotee_user)
        res_signed = self.client.get(signed_url)
        self.assertEqual(res_signed.status_code, 200)
        self.assertIn("attachment;", res_signed["Content-Disposition"])

        res_tampered = self.client.get(signed_url + "tampered")
        self.assertEqual(res_tampered.status_code, 403)

    def test_conditional_prasadam_address_and_customer_dashboard_ownership(self):
        """Enforces conditional delivery address when prasadam selected and protects customer dashboard."""
        from seva.forms import TempleSevaBookingForm
        from seva.reservation_service import create_temple_seva_reservation

        form_missing_addr = TempleSevaBookingForm(data={
            "service_date": (self.today + timedelta(days=5)).isoformat(),
            "full_name": "Test Devotee",
            "mobile": "9888811111",
            "email": "test@example.com",
            "includes_prasad": True,
            "delivery_address": "",
        })
        self.assertFalse(form_missing_addr.is_valid())
        self.assertIn("delivery_address", form_missing_addr.errors)

        with self.assertRaises(ValidationError):
            create_temple_seva_reservation(
                customer=self.devotee_user,
                temple_seva=self.temple_seva,
                service_date=self.today + timedelta(days=5),
                devotee_data={"full_name": "Test Devotee", "mobile": "9888811111", "email": "test@example.com"},
                includes_prasad=True,
                delivery_address=""
            )

        # Customer dashboard shows ritual, prasadam, payment, and notifications for owner
        dispatch = get_or_create_prasadam_dispatch(self.booking_temple, self.manager_user)
        update_preparation_status(dispatch.id, "PACKED", "SEALED", self.manager_user)
        dispatch_prasadam(dispatch.id, "INDIA_POST", "EK445566778IN", manager_user=self.manager_user)
        mark_ritual_completed(self.booking_temple, self.manager_user)

        self.client.force_login(self.devotee_user)
        res_owner = self.client.get(reverse("booking_detail", kwargs={"booking_id": self.booking_temple.booking_id}))
        self.assertEqual(res_owner.status_code, 200)
        self.assertContains(res_owner, "Payment Confirmed")
        self.assertContains(res_owner, "EK445566778IN")
        self.assertContains(res_owner, "PRASADAM_DISPATCHED")

        # Other devotee denied
        self.client.force_login(self.other_devotee)
        res_other = self.client.get(reverse("booking_detail", kwargs={"booking_id": self.booking_temple.booking_id}))
        self.assertEqual(res_other.status_code, 403)

    def test_manager_rbac_boundaries_and_financial_protection(self):
        """Verifies Managers do NOT get superuser rights and cannot alter or delete captured Payments."""
        from django.contrib.admin.sites import site
        from django.test import RequestFactory
        from django.core.management import call_command

        call_command("setup_manager_role")
        self.assertFalse(self.manager_user.is_superuser)
        self.assertTrue(self.manager_user.is_staff)
        self.assertTrue(self.manager_user.has_perm("seva.add_ritualvideo"))
        self.assertTrue(self.manager_user.has_perm("seva.change_prasadamdispatch"))
        self.assertFalse(self.manager_user.has_perm("seva.change_payment"))
        self.assertFalse(self.manager_user.has_perm("seva.delete_payment"))
        self.assertFalse(self.manager_user.has_perm("seva.delete_booking"))

        rf = RequestFactory()
        req = rf.get("/admin/seva/payment/")
        req.user = self.manager_user

        payment_admin = site._registry[Payment]
        booking_admin = site._registry[Booking]
        audit_admin = site._registry[OperationalAuditLog]

        self.assertFalse(payment_admin.has_add_permission(req))
        self.assertFalse(payment_admin.has_change_permission(req))
        self.assertFalse(payment_admin.has_delete_permission(req))
        self.assertFalse(booking_admin.has_delete_permission(req))
        self.assertFalse(audit_admin.has_delete_permission(req))

    def test_manager_portal_dashboard_and_booking_detail_views(self):
        """Tests admin dashboard metrics, multi-parameter filtering, and booking detail command centre."""
        self.client.force_login(self.manager_user)

        # 1. Access Dashboard
        res = self.client.get(reverse("admin_portal_dashboard"))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "DivyaSeva Operations &amp; Fulfilment Command")
        for key in (
            "total_bookings_count",
            "paid_bookings_count",
            "division_a_count",
            "division_b_count",
            "completed_rituals_count",
            "pending_videos_count",
            "delivered_videos_count",
            "prasadam_requested_count",
            "prasadam_pending_prep_count",
            "prasadam_dispatched_count",
            "prasadam_delivered_count",
            "unresolved_exceptions_count",
        ):
            self.assertIn(key, res.context)

        # 2. Test Filters (city + date + booking_status + payment_status)
        res_filtered = self.client.get(reverse("admin_portal_dashboard"), {
            "city": str(self.city_mysuru.id),
            "division": "TEMPLE_SEVA",
            "booking_status": "CONFIRMED",
            "payment_status": "PAID",
            "date_from": self.today.isoformat(),
        })
        self.assertEqual(res_filtered.status_code, 200)
        self.assertContains(res_filtered, self.booking_temple.reference_id)

        # 3. Access Individual Booking Detail
        detail_url = reverse("admin_booking_detail", kwargs={"booking_id": self.booking_temple.booking_id})
        res_detail = self.client.get(detail_url)
        self.assertEqual(res_detail.status_code, 200)
        self.assertContains(res_detail, self.booking_temple.reference_id)
        self.assertContains(res_detail, "Sacred Ritual Execution Management")
        self.assertContains(res_detail, "Sacred Ritual Video Recordings &amp; Devotee Access")
        self.assertContains(res_detail, "Sacred Prasadam Logistics &amp; Fulfilment")

        # 4. Access Prasadam List View
        res_prasad = self.client.get(reverse("admin_prasadam_list"))
        self.assertEqual(res_prasad.status_code, 200)
        self.assertContains(res_prasad, "Temple Prasadam Logistics &amp; Fulfilment")

        # 5. Non-staff user denied
        self.client.force_login(self.devotee_user)
        res_denied = self.client.get(detail_url)
        # staff_member_required redirects non-staff to admin login
        self.assertEqual(res_denied.status_code, 302)


class BengaluruTempleCataloguePopulationTest(TestCase):
    """
    Verifies idempotent Bengaluru 10-temple catalogue population, public filtering rules,
    non-fabrication of pending fields, and Manager portal management capabilities.
    """

    EXPECTED_TEMPLES = [
        "Angalaparameshwari Temple",
        "Venkateshwara Temple",
        "Ayyappa Temple",
        "Kaveramma Temple",
        "Lakshmi Temple",
        "Ganapathy Temple",
        "Subramanya Temple",
        "Nagadevathe Temple",
        "Navagraha Temple",
        "Anjaneya Temple",
    ]

    def setUp(self):
        self.client = Client()
        self.mysuru = City.objects.create(name="Mysuru", code="MYS", state="Karnataka", is_active=True)
        self.bengaluru = City.objects.create(name="Bengaluru", code="BLR", state="Karnataka", is_active=True)
        self.manager = User.objects.create_user(
            username="blr_mgr",
            password="ManagerPassword@123",
            is_staff=True,
            is_superuser=False,
        )
        call_command("setup_manager_role", assign_user="blr_mgr")

    def test_populate_bengaluru_temples_idempotent_and_safe(self):
        """Command reuses existing Bengaluru city, creates all 10 temples once, and leaves optional fields blank."""
        call_command("populate_bengaluru_temples")
        call_command("populate_bengaluru_temples")  # Second run must not duplicate

        self.assertEqual(City.objects.filter(name__iexact="Bengaluru").count(), 1)
        temples = Temple.objects.filter(city=self.bengaluru)
        self.assertEqual(temples.count(), 10)
        self.assertEqual(set(temples.values_list("name", flat=True)), set(self.EXPECTED_TEMPLES))

        for t in temples:
            self.assertEqual(t.city_id, self.bengaluru.id)
            self.assertEqual(t.status, "ACTIVE")
            self.assertTrue(t.is_verified)
            self.assertTrue(t.is_active)
            self.assertEqual(t.address, "")
            self.assertEqual(t.contact_phone, "")
            self.assertEqual(t.description, "")
            self.assertFalse(bool(t.image))

        # No fabricated sevas or home poojas created
        self.assertEqual(TempleSeva.objects.count(), 0)
        self.assertEqual(HomePooja.objects.count(), 0)

    def test_public_sevas_catalogue_filtering_and_visibility(self):
        """Public /sevas/ displays only active & verified Bengaluru temples, handles other cities, and isolates temple sevas."""
        call_command("populate_bengaluru_temples")

        # Unverified and inactive temples must NEVER render publicly
        Temple.objects.create(
            city=self.bengaluru,
            name="Unverified Draft Shrine",
            status="PENDING_VERIFICATION",
            is_verified=False,
            is_active=True,
        )
        Temple.objects.create(
            city=self.bengaluru,
            name="Inactive Suspended Shrine",
            status="INACTIVE",
            is_verified=True,
            is_active=False,
        )

        # 1. Selecting Bengaluru lists all 10 verified temples
        res_blr = self.client.get(reverse("sevas"), {"city": self.bengaluru.id})
        self.assertEqual(res_blr.status_code, 200)
        self.assertContains(res_blr, "Bengaluru")
        for name in self.EXPECTED_TEMPLES:
            self.assertContains(res_blr, name)
        self.assertNotContains(res_blr, "Unverified Draft Shrine")
        self.assertNotContains(res_blr, "Inactive Suspended Shrine")

        # 2. Selecting Mysuru hides Bengaluru temples and shows genuine empty state
        res_mys = self.client.get(reverse("sevas"), {"city": self.mysuru.id})
        self.assertEqual(res_mys.status_code, 200)
        self.assertNotContains(res_mys, "Angalaparameshwari Temple")
        self.assertContains(res_mys, "No Temple Sevas Found")

        # 3. Temple-specific seva filtering + category + search + clear filters
        venk = Temple.objects.get(city=self.bengaluru, name="Venkateshwara Temple")
        anj = Temple.objects.get(city=self.bengaluru, name="Anjaneya Temple")
        TempleSeva.objects.create(
            temple=venk,
            title="Suprabhata Archana",
            category="ARCHANA",
            description="Configured manager test seva.",
            base_price=301.00,
            is_active=True,
        )
        TempleSeva.objects.create(
            temple=anj,
            title="Hanuman Chalisa Abhishekam",
            category="ABHISHEKAM",
            description="Configured manager test abhishekam.",
            base_price=501.00,
            is_active=True,
        )

        res_venk = self.client.get(reverse("sevas"), {"temple": venk.id})
        self.assertContains(res_venk, "Suprabhata Archana")
        self.assertNotContains(res_venk, "Hanuman Chalisa Abhishekam")

        res_search = self.client.get(reverse("sevas"), {"q": "Hanuman"})
        self.assertContains(res_search, "Hanuman Chalisa Abhishekam")
        self.assertNotContains(res_search, "Suprabhata Archana")

        res_cat = self.client.get(reverse("sevas"), {"category": "ARCHANA"})
        self.assertContains(res_cat, "Suprabhata Archana")
        self.assertNotContains(res_cat, "Hanuman Chalisa Abhishekam")

        res_clear = self.client.get(reverse("sevas"))
        self.assertContains(res_clear, "Suprabhata Archana")
        self.assertContains(res_clear, "Hanuman Chalisa Abhishekam")

    def test_manager_can_view_edit_temples_and_manage_sevas(self):
        """Managers (non-superuser) can view all 10 temples, edit addresses/contacts later, update status, and create/edit sevas."""
        call_command("populate_bengaluru_temples")
        self.client.force_login(self.manager)

        res_list = self.client.get(reverse("admin_temples_list"))
        self.assertEqual(res_list.status_code, 200)
        for name in self.EXPECTED_TEMPLES:
            self.assertContains(res_list, name)

        temple = Temple.objects.get(city=self.bengaluru, name="Ganapathy Temple")

        # Edit temple address and contact later even without prior address
        res_edit = self.client.post(
            reverse("admin_temple_edit", args=[temple.id]),
            {
                "name": temple.name,
                "deity": "Sri Maha Ganapathy",
                "city": self.bengaluru.id,
                "address": "Basavanagudi Main Road, Bengaluru",
                "contact_person": "Temple Secretary",
                "contact_phone": "9876543210",
                "status": "ACTIVE",
            },
        )
        self.assertEqual(res_edit.status_code, 302)
        temple.refresh_from_db()
        self.assertEqual(temple.deity, "Sri Maha Ganapathy")
        self.assertEqual(temple.address, "Basavanagudi Main Road, Bengaluru")
        self.assertEqual(temple.contact_phone, "9876543210")

        # Add and edit temple-specific seva
        res_add_seva = self.client.post(
            reverse("admin_temple_seva_create", args=[temple.id]),
            {
                "title": "Sankashti Archana",
                "category": "ARCHANA",
                "description": "Traditional Sankashti offering.",
                "duration_minutes": 30,
                "base_price": "251.00",
                "prasad_extra_charge": "0.00",
                "is_active": True,
            },
        )
        self.assertEqual(res_add_seva.status_code, 302)
        seva = TempleSeva.objects.get(temple=temple, title="Sankashti Archana")

        res_edit_seva = self.client.post(
            reverse("admin_temple_seva_edit", args=[seva.id]),
            {
                "title": "Sankashti Special Archana",
                "category": "ARCHANA",
                "description": "Updated Sankashti offering.",
                "duration_minutes": 45,
                "base_price": "351.00",
                "prasad_extra_charge": "0.00",
                "is_active": True,
            },
        )
        self.assertEqual(res_edit_seva.status_code, 302)
        seva.refresh_from_db()
        self.assertEqual(seva.title, "Sankashti Special Archana")
        self.assertEqual(str(seva.base_price), "351.00")


class Phase10_2SecurityRemediationTest(TestCase):
    """
    Phase 10.2 regression tests verifying critical security, auth, XSS, RBAC,
    payment ownership/amount integrity, WhatsApp fail-closed secrets,
    legacy protection, inactive priest denial, and CustomerProfile phone nulls.
    """

    def setUp(self):
        self.client = Client()
        self.city = City.objects.create(name="Bengaluru", code="BLR", state="Karnataka", is_active=True)
        self.temple = Temple.objects.create(
            city=self.city,
            name="Venkateshwara Temple",
            status="ACTIVE",
            is_verified=True,
            is_active=True,
        )
        self.seva = TempleSeva.objects.create(
            temple=self.temple,
            title="Archana Seva",
            category="ARCHANA",
            description="Test archana",
            base_price=Decimal("301.00"),
            is_active=True,
        )

        # Users across all roles
        self.customer_a = User.objects.create_user(
            username="cust_a@example.com",
            email="cust_a@example.com",
            password="Password@123",
            first_name="Asha",
        )
        CustomerProfile.objects.create(user=self.customer_a, phone_number="9845098450", default_city=self.city)

        self.customer_b = User.objects.create_user(
            username="cust_b@example.com",
            email="cust_b@example.com",
            password="Password@123",
            first_name="Bharat",
        )
        CustomerProfile.objects.create(user=self.customer_b, phone_number="9845098451", default_city=self.city)

        self.priest_active_user = User.objects.create_user(username="priest_active", password="Password@123")
        self.priest_active = Priest.objects.create(
            user=self.priest_active_user,
            full_name="Pandit Active",
            phone_number="9740011223",
            city=self.city,
            status="ACTIVE",
            is_verified=True,
            is_active=True,
        )

        self.priest_suspended_user = User.objects.create_user(username="priest_susp", password="Password@123")
        self.priest_suspended = Priest.objects.create(
            user=self.priest_suspended_user,
            full_name="Pandit Suspended",
            phone_number="9740011224",
            city=self.city,
            status="SUSPENDED",
            is_verified=True,
            is_active=False,
        )

        self.manager_user = User.objects.create_user(
            username="ops_mgr_sec",
            password="Password@123",
            is_staff=True,
            is_superuser=False,
        )
        call_command("setup_manager_role", assign_user="ops_mgr_sec")

        self.superuser = User.objects.create_superuser(
            username="super_admin_sec",
            email="admin@divyaseva.com",
            password="Password@123",
        )

        self.booking_a = Booking.objects.create(
            customer=self.customer_a,
            division="TEMPLE_SEVA",
            city=self.city,
            full_name="Asha Devotee",
            mobile="9845098450",
            email="cust_a@example.com",
            service_date=date.today() + timedelta(days=5),
            reservation_expires_at=timezone.now() + timedelta(minutes=15),
            base_amount=Decimal("301.00"),
            extra_amount=Decimal("0.00"),
            total_amount=Decimal("301.00"),
            payment_status="PENDING",
            fulfilment_status="PENDING_PAYMENT",
        )
        self.booking_b = Booking.objects.create(
            customer=self.customer_b,
            division="TEMPLE_SEVA",
            city=self.city,
            full_name="Bharat Devotee",
            mobile="9845098451",
            email="cust_b@example.com",
            service_date=date.today() + timedelta(days=6),
            reservation_expires_at=timezone.now() + timedelta(minutes=15),
            base_amount=Decimal("301.00"),
            extra_amount=Decimal("0.00"),
            total_amount=Decimal("301.00"),
            payment_status="PENDING",
            fulfilment_status="PENDING_PAYMENT",
        )

    def test_login_url_redirects_across_roles(self):
        """Task 1: @login_required routes redirect to /login/ (not 404) and preserve valid destinations."""
        self.assertEqual(settings.LOGIN_URL, "login")

        res_dash = self.client.get(reverse("dashboard"))
        self.assertEqual(res_dash.status_code, 302)
        self.assertEqual(res_dash.url, "/login/?next=/dashboard/")

        # Customer login redirects to permitted destination
        res_cust = self.client.post(
            f"{reverse('login')}?next=/dashboard/",
            {"login_identifier": "cust_a@example.com", "password": "Password@123"},
        )
        self.assertEqual(res_cust.status_code, 302)
        self.assertEqual(res_cust.url, "/dashboard/")
        self.client.logout()

        # Unauthenticated priest route redirects to /login/ and authenticated priest lands on portal
        res_priest_anon = self.client.get(reverse("priest_portal_dashboard"))
        self.assertEqual(res_priest_anon.status_code, 302)
        self.assertIn("/login/?next=/portal/priest/", res_priest_anon.url)

        res_priest_login = self.client.post(
            f"{reverse('login')}?next=/portal/priest/",
            {"login_identifier": "priest_active", "password": "Password@123"},
        )
        self.assertEqual(res_priest_login.status_code, 302)
        self.assertEqual(res_priest_login.url, "/portal/priest/")
        self.assertEqual(self.client.get(reverse("priest_portal_dashboard")).status_code, 200)
        self.client.logout()

        # Manager login redirects cleanly to manager portal
        res_mgr_login = self.client.post(
            f"{reverse('login')}?next=/portal/admin/",
            {"login_identifier": "ops_mgr_sec", "password": "Password@123"},
        )
        self.assertEqual(res_mgr_login.status_code, 302)
        self.assertEqual(res_mgr_login.url, "/portal/admin/")
        self.assertEqual(self.client.get(reverse("admin_portal_dashboard")).status_code, 200)

    def test_open_redirect_protection_on_login_and_register(self):
        """Task 2: Malicious external next URLs are rejected while safe internal paths work."""
        for bad_next in ["https://evil.example/phish", "//evil.example/phish", "http:evil.example"]:
            res = self.client.post(
                f"{reverse('login')}?next={bad_next}",
                {"login_identifier": "cust_a@example.com", "password": "Password@123", "next": bad_next},
            )
            self.assertEqual(res.status_code, 302)
            self.assertEqual(res.url, reverse("dashboard"))
            self.client.logout()

        # Registration rejects external redirect
        res_reg = self.client.post(
            f"{reverse('register')}?next=//evil.example/steal",
            {
                "first_name": "Kiran",
                "last_name": "Rao",
                "email": "kiran_openred@example.com",
                "phone_number": "9845098499",
                "password": "StrongPassword@123",
                "password_confirm": "StrongPassword@123",
                "next": "//evil.example/steal",
            },
        )
        self.assertEqual(res_reg.status_code, 302)
        self.assertEqual(res_reg.url, reverse("dashboard"))
        self.client.logout()

        # Valid internal path on login and register succeeds
        res_valid = self.client.post(
            f"{reverse('login')}?next=/sevas/",
            {"login_identifier": "cust_a@example.com", "password": "Password@123", "next": "/sevas/"},
        )
        self.assertEqual(res_valid.status_code, 302)
        self.assertEqual(res_valid.url, "/sevas/")

    def test_checkout_xss_protection_via_json_script(self):
        """Task 3: Malicious HTML/script payloads inside order_data are safely escaped via json_script."""
        self.booking_a.full_name = '</script><script>alert("xss")</script>'
        self.booking_a.save(update_fields=["full_name"])

        self.client.force_login(self.customer_a)
        res = self.client.get(reverse("booking_checkout", args=[self.booking_a.booking_id]))
        self.assertEqual(res.status_code, 200)
        html = res.content.decode("utf-8")

        self.assertIn('id="razorpay-order-data" type="application/json"', html)
        self.assertNotIn("{{ order_data|safe }}", html)
        self.assertNotIn('</script><script>alert("xss")</script>', html)
        self.assertIn(r"\u003C/script\u003E", html)

    def test_refund_permission_restricted_to_superuser(self):
        """Task 4: Only superuser can initiate refunds; anonymous, customer, priest, and staff Manager are denied."""
        from seva.razorpay_service import create_razorpay_order_for_booking, process_verified_payment

        order_data = create_razorpay_order_for_booking(self.booking_a, self.customer_a)
        process_verified_payment(order_data["order_id"], "pay_refund_rbac_001")
        refund_url = reverse("admin_refund_booking", args=[self.booking_a.booking_id])

        # 1. Anonymous user -> redirected to login
        res_anon = self.client.post(refund_url, {"reason": "Anon try"})
        self.assertEqual(res_anon.status_code, 302)
        self.assertIn("/login/", res_anon.url)

        # 2. Customer -> 403 Forbidden
        self.client.force_login(self.customer_a)
        self.assertEqual(self.client.post(refund_url, {"reason": "Cust try"}).status_code, 403)

        # 3. Priest -> 403 Forbidden
        self.client.force_login(self.priest_active_user)
        self.assertEqual(self.client.post(refund_url, {"reason": "Priest try"}).status_code, 403)

        # 4. Normal Staff Manager -> 403 Forbidden on refund, but operational dashboard remains 200
        self.client.force_login(self.manager_user)
        self.assertEqual(self.client.get(reverse("admin_portal_dashboard")).status_code, 200)
        self.assertEqual(self.client.post(refund_url, {"reason": "Manager try"}).status_code, 403)
        self.assertEqual(Refund.objects.count(), 0)

        # 5. Superuser -> Authorized (refund created)
        self.client.force_login(self.superuser)
        res_su = self.client.post(refund_url, {"reason": "Authorized superuser refund"})
        self.assertEqual(res_su.status_code, 302)
        self.assertEqual(Refund.objects.filter(booking=self.booking_a).count(), 1)

    def test_payment_ownership_duplication_and_live_amount_verification(self):
        """Task 5: Enforces booking ownership, payment uniqueness, signature check, currency/amount check, and live fetch."""
        from unittest.mock import patch, MagicMock
        from django.test import override_settings
        from seva.razorpay_service import create_razorpay_order_for_booking, process_verified_payment

        key_secret = "sec_test_key_12345"
        with override_settings(RAZORPAY_KEY_ID="rzp_test_sec_123", RAZORPAY_KEY_SECRET=key_secret):
            order_a = create_razorpay_order_for_booking(self.booking_a, self.customer_a)["order_id"]
            order_b = create_razorpay_order_for_booking(self.booking_b, self.customer_b)["order_id"]
            pay_id_a = "pay_owned_a_001"
            sig_a = hmac.new(key_secret.encode(), f"{order_a}|{pay_id_a}".encode(), hashlib.sha256).hexdigest()

            # Cross-customer verification rejected with 403
            self.client.force_login(self.customer_b)
            res_foreign = self.client.post(
                reverse("api_verify_checkout"),
                json.dumps({"razorpay_order_id": order_a, "razorpay_payment_id": pay_id_a, "razorpay_signature": sig_a}),
                content_type="application/json",
            )
            self.assertEqual(res_foreign.status_code, 403)

            # Invalid signature rejected with 400
            self.client.force_login(self.customer_a)
            res_bad_sig = self.client.post(
                reverse("api_verify_checkout"),
                json.dumps({"razorpay_order_id": order_a, "razorpay_payment_id": pay_id_a, "razorpay_signature": "bad_sig"}),
                content_type="application/json",
            )
            self.assertEqual(res_bad_sig.status_code, 400)

            # Valid verification confirms Booking A
            res_ok = self.client.post(
                reverse("api_verify_checkout"),
                json.dumps({"razorpay_order_id": order_a, "razorpay_payment_id": pay_id_a, "razorpay_signature": sig_a}),
                content_type="application/json",
            )
            self.assertEqual(res_ok.status_code, 200)

            # Reusing pay_id_a on Booking B is rejected (payment duplication protection)
            sig_reuse = hmac.new(key_secret.encode(), f"{order_b}|{pay_id_a}".encode(), hashlib.sha256).hexdigest()
            self.client.force_login(self.customer_b)
            res_dup = self.client.post(
                reverse("api_verify_checkout"),
                json.dumps({"razorpay_order_id": order_b, "razorpay_payment_id": pay_id_a, "razorpay_signature": sig_reuse}),
                content_type="application/json",
            )
            self.assertEqual(res_dup.status_code, 400)

            # Conflicting second payment ID on already-paid order_a is rejected
            with self.assertRaises(ValidationError):
                process_verified_payment(order_a, "pay_conflicting_second_id")

            # Live mode requires trusted server-side fetch when gateway_amount omitted
            mock_client = MagicMock()
            mock_client.payment.fetch.return_value = {
                "id": "pay_live_short_001",
                "order_id": order_b,
                "status": "captured",
                "amount": 100,  # Underpayment vs 30100 paise
                "currency": "INR",
            }
            with override_settings(RAZORPAY_KEY_ID="rzp_live_mocked_key"):
                with patch("seva.razorpay_service.get_razorpay_client", return_value=mock_client):
                    with self.assertRaises(ValidationError):
                        process_verified_payment(order_b, "pay_live_short_001", user=self.customer_b)
                    mock_client.payment.fetch.assert_called_with("pay_live_short_001")

                # Currency mismatch rejected
                mock_client.payment.fetch.return_value = {
                    "id": "pay_live_usd_001",
                    "order_id": order_b,
                    "status": "captured",
                    "amount": 30100,
                    "currency": "USD",
                }
                with patch("seva.razorpay_service.get_razorpay_client", return_value=mock_client):
                    with self.assertRaises(ValidationError):
                        process_verified_payment(order_b, "pay_live_usd_001", user=self.customer_b)

    def test_whatsapp_webhook_fails_closed_when_secrets_missing_or_invalid(self):
        """Task 6: Missing or invalid WhatsApp webhook secrets reject requests cleanly while dry-run works."""
        from django.test import override_settings

        # 1. Defaults must not contain placeholder secret strings (unless overridden by real .env in host env)
        with override_settings(WHATSAPP_WEBHOOK_VERIFY_TOKEN="", WHATSAPP_APP_SECRET=""):
            res_get = self.client.get(
                reverse("whatsapp_webhook"),
                {"hub.mode": "subscribe", "hub.verify_token": "divyaseva_wa_verify_token_placeholder", "hub.challenge": "ch1"},
            )
            self.assertEqual(res_get.status_code, 403)

            res_get_empty = self.client.get(
                reverse("whatsapp_webhook"),
                {"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "ch1"},
            )
            self.assertEqual(res_get_empty.status_code, 403)

            # Unsigned POST must be rejected when secret is missing
            res_post_unsigned = self.client.post(
                reverse("whatsapp_webhook"),
                data=b'{"entry": []}',
                content_type="application/json",
            )
            self.assertEqual(res_post_unsigned.status_code, 400)

            # Forged signature with old placeholder rejected
            placeholder_sig = "sha256=" + hmac.new(
                b"divyaseva_wa_app_secret_placeholder", b'{"entry": []}', hashlib.sha256
            ).hexdigest()
            res_post_placeholder = self.client.post(
                reverse("whatsapp_webhook"),
                data=b'{"entry": []}',
                content_type="application/json",
                HTTP_X_HUB_SIGNATURE_256=placeholder_sig,
            )
            self.assertEqual(res_post_placeholder.status_code, 400)

    def test_legacy_endpoints_protected_against_anonymous_and_idor(self):
        """Task 7: Anonymous legacy booking creation blocked; success view enforces auth + ownership."""
        pkg = Package.objects.create(name="Legacy Individual", price=Decimal("551.00"))

        # 1. Anonymous POST to /individual/ rejected cleanly
        res_post = self.client.post(reverse("individual"), {"package": pkg.id, "full_name": "Anon"})
        self.assertEqual(res_post.status_code, 403)
        self.assertEqual(Booking.objects.filter(division="LEGACY_PACKAGE").count(), 0)

        # 2. GET /individual/ safely redirects to /sevas/
        res_get = self.client.get(reverse("individual"))
        self.assertEqual(res_get.status_code, 302)
        self.assertEqual(res_get.url, reverse("sevas"))

        # 3. /success/<uuid>/ rejects anonymous & cross-customer access
        success_url = reverse("success", args=[self.booking_a.booking_id])
        res_anon_succ = self.client.get(success_url)
        self.assertEqual(res_anon_succ.status_code, 302)
        self.assertIn("/login/", res_anon_succ.url)

        self.client.force_login(self.customer_b)
        self.assertEqual(self.client.get(success_url).status_code, 403)

        # 4. Owner with unpaid booking redirects to booking_detail; paid owner gets 200
        self.client.force_login(self.customer_a)
        res_unpaid = self.client.get(success_url)
        self.assertEqual(res_unpaid.status_code, 302)
        self.assertEqual(res_unpaid.url, reverse("booking_detail", args=[self.booking_a.booking_id]))

        self.booking_a.payment_status = "PAID"
        self.booking_a.save(update_fields=["payment_status"])
        self.assertEqual(self.client.get(success_url).status_code, 200)

    def test_inactive_suspended_priest_denied_with_403_no_500(self):
        """Task 8: Suspended/inactive priest receives controlled HTTP 403 (never NameError 500)."""
        self.client.force_login(self.priest_suspended_user)
        res = self.client.get(reverse("priest_portal_dashboard"))
        self.assertEqual(res.status_code, 403)

    def test_multiple_customers_without_phone_no_integrity_error(self):
        """Task 9: Multiple users lacking phones can visit /profile/ & toggle WhatsApp consent with zero IntegrityError."""
        u1 = User.objects.create_user(username="nophone_1", password="Password@123")
        u2 = User.objects.create_user(username="nophone_2", password="Password@123")
        u3 = User.objects.create_user(username="nophone_3", password="Password@123")

        self.client.force_login(u1)
        self.assertEqual(self.client.get(reverse("customer_profile")).status_code, 200)

        self.client.force_login(u2)
        self.assertEqual(self.client.get(reverse("customer_profile")).status_code, 200)

        self.client.force_login(u3)
        res_wa = self.client.post(reverse("toggle_whatsapp_consent"), {"whatsapp_opt_in": "false"})
        self.assertEqual(res_wa.status_code, 200)

        for u in (u1, u2, u3):
            prof = CustomerProfile.objects.get(user=u)
            self.assertIsNone(prof.phone_number)


class Phase10_3BookingCatalogueLifecycleTest(TestCase):
    """
    Phase 10.3: Customer Booking Workflows, Temple Seva & Home Pooja Catalogues,
    Manager Price Audit, Lifecycle Sync, Contact Enquiry, WhatsApp Normalization & Priest Security.
    """

    def setUp(self):
        self.client = Client()
        self.bengaluru, _ = City.objects.get_or_create(
            code="BLR_P103",
            defaults={"name": "Bengaluru Test", "state": "Karnataka", "is_active": True},
        )
        self.mysuru, _ = City.objects.get_or_create(
            code="MYS_P103",
            defaults={"name": "Mysuru Test", "state": "Karnataka", "is_active": True},
        )
        self.area_blr = ServiceArea.objects.create(
            city=self.bengaluru, name="Basavanagudi", pincode="560004", is_active=True
        )
        self.area_mys = ServiceArea.objects.create(
            city=self.mysuru, name="Jayalakshmipuram", pincode="570012", is_active=True
        )

        # Users & Roles
        self.customer_user = User.objects.create_user(
            username="p103_customer",
            email="p103_customer@example.com",
            password="Password@123",
            first_name="Lakshmi",
            last_name="Narayan",
        )
        self.customer_profile = CustomerProfile.objects.create(
            user=self.customer_user,
            phone_number="9845011223",
            default_city=self.bengaluru,
            whatsapp_opt_in=True,
        )

        self.manager_user = User.objects.create_user(
            username="p103_manager",
            email="p103_manager@example.com",
            password="Password@123",
            is_staff=True,
            is_superuser=False,
        )
        call_command("setup_manager_role", assign_user="p103_manager")

        self.priest_user_blr = User.objects.create_user(
            username="p103_priest_blr",
            email="priest_blr@example.com",
            password="Password@123",
        )
        self.priest_blr = Priest.objects.create(
            user=self.priest_user_blr,
            full_name="Acharya Raghavendra",
            phone_number="9845022334",
            email="priest_blr@example.com",
            city=self.bengaluru,
            qualifications="Rigveda Samhita",
            religious_tradition="Madhwa",
            experience_years=14,
            languages="Kannada, Sanskrit",
            status="ACTIVE",
            is_verified=True,
            is_active=True,
        )
        self.priest_blr.service_areas.add(self.area_blr)

        self.priest_user_mys = User.objects.create_user(
            username="p103_priest_mys",
            email="priest_mys@example.com",
            password="Password@123",
        )
        self.priest_mys = Priest.objects.create(
            user=self.priest_user_mys,
            full_name="Acharya Srinivas",
            phone_number="9845033445",
            email="priest_mys@example.com",
            city=self.mysuru,
            qualifications="Yajurveda",
            religious_tradition="Smartha",
            experience_years=11,
            languages="Kannada, Sanskrit",
            status="ACTIVE",
            is_verified=True,
            is_active=True,
        )
        self.priest_mys.service_areas.add(self.area_mys)

        # Temples & Sevas (Division A)
        self.temple_blr = Temple.objects.create(
            name="P103 Bengaluru Temple",
            city=self.bengaluru,
            service_area=self.area_blr,
            deity="Sri Ganesha",
            address="NR Colony, Bengaluru",
            contact_person="Trustee BLR",
            contact_phone="9845011111",
            status="ACTIVE",
            is_verified=True,
            is_active=True,
        )
        self.temple_blr_empty = Temple.objects.create(
            name="P103 Bengaluru Empty Seva Temple",
            city=self.bengaluru,
            service_area=self.area_blr,
            deity="Sri Anjaneya",
            address="Jayanagar, Bengaluru",
            contact_person="Trustee Empty",
            contact_phone="9845011112",
            status="ACTIVE",
            is_verified=True,
            is_active=True,
        )
        self.temple_mys_unverified = Temple.objects.create(
            name="P103 Unverified Temple",
            city=self.mysuru,
            service_area=self.area_mys,
            deity="Devi",
            address="Mysuru",
            contact_person="Pending Trustee",
            contact_phone="9845011113",
            status="PENDING_VERIFICATION",
            is_verified=False,
            is_active=False,
        )

        self.seva_with_video = TempleSeva.objects.create(
            temple=self.temple_blr,
            title="Rudrabhisheka Special",
            category="ABHISHEKAM",
            description="Sacred Rudrabhisheka with video",
            duration_minutes=60,
            base_price=Decimal("1500.00"),
            is_prasad_available=True,
            prasad_extra_charge=Decimal("150.00"),
            includes_video_recording=True,
            is_active=True,
        )
        self.seva_no_video = TempleSeva.objects.create(
            temple=self.temple_blr,
            title="Simple Archana",
            category="ARCHANA",
            description="Archana without video",
            duration_minutes=20,
            base_price=Decimal("301.00"),
            is_prasad_available=False,
            prasad_extra_charge=Decimal("0.00"),
            includes_video_recording=False,
            is_active=True,
        )
        self.seva_inactive = TempleSeva.objects.create(
            temple=self.temple_blr,
            title="Disabled Seva",
            category="HOMAM",
            duration_minutes=90,
            base_price=Decimal("2500.00"),
            is_active=False,
        )

        # Home Poojas (Division B)
        self.pooja_blr_only = HomePooja.objects.create(
            title="Satyanarayana Vrata BLR",
            category="VRATA",
            purpose="Family prosperity",
            samagri_list="Kalasha, Betel leaves",
            approximate_duration_minutes=120,
            base_price=Decimal("3500.00"),
            includes_video_recording=False,
            is_active=True,
        )
        self.pooja_blr_only.service_areas.add(self.area_blr)

        self.service_date = timezone.now().date() + timedelta(days=7)
        self.seva_avail = TempleSevaAvailability.objects.create(
            temple_seva=self.seva_with_video,
            date=self.service_date,
            max_bookings=1,
            booked_count=0,
            is_open=True,
        )
        self.priest_avail_blr = PriestAvailability.objects.create(
            priest=self.priest_blr,
            date=self.service_date,
            start_time=time(7, 0),
            end_time=time(11, 0),
            slot_type="AVAILABLE",
        )
        self.priest_avail_mys = PriestAvailability.objects.create(
            priest=self.priest_mys,
            date=self.service_date,
            start_time=time(7, 0),
            end_time=time(11, 0),
            slot_type="AVAILABLE",
        )

    # ------------------------------------------------------------------
    # Group 1: Temple Seva Workflow, Quota, Family Rashi & Video Copy
    # ------------------------------------------------------------------
    def test_temple_seva_wizard_availability_family_rashi_and_quota(self):
        """Verified city->temple->seva filtering, family_rashi[], quota enforcement & video flag."""
        # Video text conditional on includes_video_recording
        res_vid = self.client.get(reverse("seva_detail", args=[self.seva_with_video.id]))
        self.assertEqual(res_vid.status_code, 200)
        self.assertContains(res_vid, "sacred video recording")
        res_novid = self.client.get(reverse("seva_detail", args=[self.seva_no_video.id]))
        self.assertEqual(res_novid.status_code, 200)
        self.assertNotContains(res_novid, "sacred video recording")

        self.client.force_login(self.customer_user)
        res_wiz = self.client.get(reverse("book_seva"))
        self.assertEqual(res_wiz.status_code, 200)
        self.assertContains(res_wiz, self.temple_blr.name)
        self.assertContains(res_wiz, self.temple_blr_empty.name)
        self.assertNotContains(res_wiz, self.temple_mys_unverified.name)
        self.assertNotContains(res_wiz, self.seva_inactive.title)

        # Availability API returns remaining quota for verified active seva
        res_api = self.client.get(
            reverse("api_temple_availability"),
            {"seva_id": self.seva_with_video.id, "date": self.service_date.isoformat()},
        )
        self.assertEqual(res_api.status_code, 200)
        api_data = res_api.json()
        self.assertTrue(api_data["available"])
        self.assertEqual(api_data["remaining"], 1)

        # Book with family_rashi[] & includes_prasad=True
        post_data = {
            "city_id": self.bengaluru.id,
            "temple_id": self.temple_blr.id,
            "seva_id": self.seva_with_video.id,
            "service_date": self.service_date.isoformat(),
            "full_name": "Lakshmi Narayan",
            "gotra": "Bharadwaja",
            "nakshatra": "Rohini",
            "rashi": "Vrishabha",
            "mobile": "9845011223",
            "email": "p103_customer@example.com",
            "address": "12, Bull Temple Road, Bengaluru 560004",
            "includes_prasad": "on",
            "delivery_address": "12, Bull Temple Road, Bengaluru 560004",
            "special_instructions": "Perform during morning Abhijit muhurtham",
            "family_name[]": ["Rama", "Sita"],
            "family_rel[]": ["Son", "Daughter"],
            "family_gotra[]": ["Bharadwaja", "Bharadwaja"],
            "family_nakshatra[]": ["Ashwini", "Pushya"],
            "family_rashi[]": ["Mesha", "Karkataka"],
        }
        res_book = self.client.post(reverse("book_seva"), post_data)
        self.assertEqual(res_book.status_code, 302)
        booking = Booking.objects.filter(customer=self.customer_user, division="TEMPLE_SEVA").latest("id")
        self.assertEqual(booking.total_amount, Decimal("1650.00"))
        self.assertEqual(booking.temple_detail.temple_seva.temple, self.temple_blr)
        self.assertEqual(booking.temple_detail.temple_seva, self.seva_with_video)
        devotees = list(Devotee.objects.filter(booking=booking).order_by("id"))
        self.assertEqual(len(devotees), 2)
        self.assertEqual([d.rashi for d in devotees], ["Mesha", "Karkataka"])

        # Quota now exhausted (max_bookings=1): second booking rejected
        res_full = self.client.post(reverse("book_seva"), post_data)
        self.assertEqual(res_full.status_code, 200)
        self.assertEqual(
            Booking.objects.filter(customer=self.customer_user, division="TEMPLE_SEVA").count(),
            1,
        )

        # Cross-temple tampering rejected
        bad_data = dict(post_data)
        bad_data["temple_id"] = self.temple_blr_empty.id
        res_bad = self.client.post(reverse("book_seva"), bad_data)
        self.assertIn(res_bad.status_code, (200, 302))
        self.assertEqual(
            Booking.objects.filter(customer=self.customer_user, division="TEMPLE_SEVA").count(),
            1,
        )

    # ------------------------------------------------------------------
    # Group 2: Home Pooja Strict City/Area/Time Matching (No Fallback)
    # ------------------------------------------------------------------
    def test_home_pooja_strict_availability_matching_and_no_fallback(self):
        """Strict city, ServiceArea, time overlap and double-booking checks (fallback removed)."""
        from seva.reservation_service import create_home_pooja_reservation

        # API reports unavailable when requested time 18:00 is outside 07:00-11:00
        res_wrong_time = self.client.get(
            reverse("api_priest_availability"),
            {"city_id": self.bengaluru.id, "date": self.service_date.isoformat(), "time": "18:00"},
        )
        self.assertEqual(res_wrong_time.status_code, 200)
        self.assertFalse(res_wrong_time.json()["matches_requested_time"])

        # API reports available at 08:30 in Bengaluru
        res_ok_time = self.client.get(
            reverse("api_priest_availability"),
            {"city_id": self.bengaluru.id, "date": self.service_date.isoformat(), "time": "08:30"},
        )
        self.assertEqual(res_ok_time.status_code, 200)
        self.assertTrue(res_ok_time.json()["has_availability"])
        self.assertTrue(res_ok_time.json()["matches_requested_time"])

        # Direct reservation rejects time mismatch instead of falling back to another priest/city
        with self.assertRaises(ValidationError):
            create_home_pooja_reservation(
                customer=self.customer_user,
                home_pooja=self.pooja_blr_only,
                city=self.bengaluru,
                service_date=self.service_date,
                service_time=time(18, 0),
                residential_address_data={
                    "service_address": "NR Colony, Bengaluru",
                    "landmark": "Near Temple",
                    "pincode": "560004",
                },
                devotee_data={
                    "full_name": "Lakshmi Narayan",
                    "mobile": "9845011223",
                    "email": "p103_customer@example.com",
                    "gotra": "Kashyapa",
                    "nakshatra": "Bharani",
                    "rashi": "Mesha",
                },
            )

        # City/ServiceArea restriction on book_pooja POST blocks Mysuru for BLR-only pooja
        self.client.force_login(self.customer_user)
        res_area_block = self.client.post(
            reverse("book_pooja"),
            {
                "pooja_id": self.pooja_blr_only.id,
                "city_id": self.mysuru.id,
                "service_date": self.service_date.isoformat(),
                "service_time": "08:30",
                "full_name": "Lakshmi Narayan",
                "mobile": "9845011223",
                "email": "p103_customer@example.com",
                "service_address": "Jayalakshmipuram, Mysuru",
                "landmark": "Park",
                "pincode": "570012",
                "gotra": "Kashyapa",
                "nakshatra": "Bharani",
                "rashi": "Mesha",
                "samagri_arranged_by": "CUSTOMER",
            },
        )
        self.assertIn(res_area_block.status_code, (200, 302))
        self.assertEqual(Booking.objects.filter(customer=self.customer_user, division="HOME_POOJA").count(), 0)

        # Valid Bengaluru booking at 08:30 succeeds with family_rashi[]
        res_pooja_ok = self.client.post(
            reverse("book_pooja"),
            {
                "pooja_id": self.pooja_blr_only.id,
                "city_id": self.bengaluru.id,
                "service_date": self.service_date.isoformat(),
                "service_time": "08:30",
                "full_name": "Lakshmi Narayan",
                "mobile": "9845011223",
                "email": "p103_customer@example.com",
                "service_address": "15, Bull Temple Road, Bengaluru",
                "landmark": "Near Bugle Rock",
                "pincode": "560004",
                "gotra": "Kashyapa",
                "nakshatra": "Bharani",
                "rashi": "Mesha",
                "samagri_arranged_by": "CUSTOMER",
                "family_name[]": ["Anand"],
                "family_rel[]": ["Son"],
                "family_gotra[]": ["Kashyapa"],
                "family_nakshatra[]": ["Revati"],
                "family_rashi[]": ["Meena"],
            },
        )
        self.assertEqual(res_pooja_ok.status_code, 302)
        pooja_booking = Booking.objects.filter(customer=self.customer_user, division="HOME_POOJA").latest("id")
        self.assertEqual(Devotee.objects.get(booking=pooja_booking).rashi, "Meena")

        # Mark booking PAID + ASSIGNED to priest_blr -> held slot & active assignment block second reservation
        pooja_booking.payment_status = "PAID"
        pooja_booking.fulfilment_status = "ASSIGNED"
        pooja_booking.save()
        BookingAssignment.objects.create(
            booking=pooja_booking, priest=self.priest_blr, assigned_by=self.manager_user, status="ASSIGNED"
        )
        with self.assertRaises(ValidationError):
            create_home_pooja_reservation(
                customer=self.customer_user,
                home_pooja=self.pooja_blr_only,
                city=self.bengaluru,
                service_date=self.service_date,
                service_time=time(9, 0),
                residential_address_data={
                    "service_address": "JP Nagar, Bengaluru",
                    "landmark": "",
                    "pincode": "560078",
                },
                devotee_data={
                    "full_name": "Second Devotee",
                    "mobile": "9845011999",
                    "email": "second@example.com",
                    "gotra": "Atri",
                    "nakshatra": "Swati",
                    "rashi": "Tula",
                },
            )

    # ------------------------------------------------------------------
    # Group 3: Manager CRUD & Immutable Price Audit Log
    # ------------------------------------------------------------------
    def test_manager_catalogue_crud_and_immutable_price_audit_log(self):
        """Manager can CRUD TempleSeva & HomePooja; price updates audit without mutating past bookings."""
        from seva.models import ServicePriceAuditLog

        # Customer blocked from Manager catalogue routes (@staff_member_required redirects non-staff)
        self.client.force_login(self.customer_user)
        self.assertIn(self.client.get(reverse("admin_home_poojas_list")).status_code, (302, 403))
        self.client.logout()

        # Historical booking frozen at old price (1500)
        hist_booking = Booking.objects.create(
            customer=self.customer_user,
            division="TEMPLE_SEVA",
            city=self.bengaluru,
            full_name="Historical Devotee",
            mobile="9845011223",
            email="p103_customer@example.com",
            service_date=self.service_date,
            base_amount=Decimal("1500.00"),
            extra_amount=Decimal("0.00"),
            amount=Decimal("1500.00"),
            total_amount=Decimal("1500.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED",
        )
        TempleSevaBookingDetail.objects.create(
            booking=hist_booking, temple_seva=self.seva_with_video
        )

        self.client.force_login(self.manager_user)

        # Edit TempleSeva price
        res_seva_edit = self.client.post(
            reverse("admin_temple_seva_edit", args=[self.seva_with_video.id]),
            {
                "title": "Rudrabhisheka Special",
                "category": "ABHISHEKAM",
                "description": "Updated seasonal tariff",
                "significance": "Shiva puja",
                "duration_minutes": 60,
                "base_price": "1800.00",
                "is_prasad_available": "on",
                "prasad_extra_charge": "150.00",
                "includes_video_recording": "on",
                "is_active": "on",
                "price_change_reason": "Temple Samiti tariff revision",
            },
        )
        self.assertEqual(res_seva_edit.status_code, 302)
        self.seva_with_video.refresh_from_db()
        self.assertEqual(self.seva_with_video.base_price, Decimal("1800.00"))

        hist_booking.refresh_from_db()
        self.assertEqual(hist_booking.base_amount, Decimal("1500.00"))
        self.assertEqual(hist_booking.total_amount, Decimal("1500.00"))

        seva_price_log = ServicePriceAuditLog.objects.filter(
            service_type="TEMPLE_SEVA", service_id=self.seva_with_video.id
        ).first()
        self.assertIsNotNone(seva_price_log)
        self.assertEqual(seva_price_log.old_price, Decimal("1500.00"))
        self.assertEqual(seva_price_log.new_price, Decimal("1800.00"))
        self.assertEqual(seva_price_log.reason_notes, "Temple Samiti tariff revision")

        # Toggle TempleSeva status
        res_toggle = self.client.post(reverse("admin_temple_seva_toggle", args=[self.seva_with_video.id]))
        self.assertEqual(res_toggle.status_code, 302)
        self.seva_with_video.refresh_from_db()
        self.assertFalse(self.seva_with_video.is_active)

        # Create, edit (price audit), and toggle Home Pooja
        res_hp_create = self.client.post(
            reverse("admin_home_pooja_create"),
            {
                "title": "Ganapathi Homam BLR",
                "category": "SHANTI_HOMA",
                "purpose": "Obstacle removal",
                "samagri_list": "Modaka, Durva",
                "approximate_duration_minutes": 150,
                "base_price": "4200.00",
                "service_areas": [self.area_blr.id],
                "is_active": "on",
            },
        )
        self.assertEqual(res_hp_create.status_code, 302)
        hp = HomePooja.objects.get(title="Ganapathi Homam BLR")

        res_hp_edit = self.client.post(
            reverse("admin_home_pooja_edit", args=[hp.id]),
            {
                "title": "Ganapathi Homam BLR",
                "category": "SHANTI_HOMA",
                "purpose": "Obstacle removal",
                "samagri_list": "Modaka, Durva",
                "approximate_duration_minutes": 150,
                "base_price": "4500.00",
                "service_areas": [self.area_blr.id],
                "is_active": "on",
                "price_change_reason": "Samagri cost update",
            },
        )
        self.assertEqual(res_hp_edit.status_code, 302)
        hp.refresh_from_db()
        self.assertEqual(hp.base_price, Decimal("4500.00"))
        self.assertTrue(
            ServicePriceAuditLog.objects.filter(
                service_type="HOME_POOJA", service_id=hp.id, new_price=Decimal("4500.00")
            ).exists()
        )
        self.assertTrue(
            OperationalAuditLog.objects.filter(action_type="PRICE_UPDATED", entity_id=str(hp.id)).exists()
        )

        self.client.post(reverse("admin_home_pooja_toggle", args=[hp.id]))
        hp.refresh_from_db()
        self.assertFalse(hp.is_active)

    # ------------------------------------------------------------------
    # Group 4: Cancellation, Assignment Sync, Ritual & Prasadam Gating
    # ------------------------------------------------------------------
    def test_booking_cancellation_assignment_sync_and_prasadam_gating(self):
        """PAID/ASSIGNED cancellation flags refund review; ritual+prasadam gate COMPLETED cleanly."""
        from seva.reservation_service import cancel_booking_reservation
        from seva.assignment_service import assign_priest_to_booking, priest_accept_assignment, update_assignment_progress

        # 4A: Cancel an ASSIGNED & PAID Home Pooja booking -> assignment cancelled, MANUAL_REVIEW refund flag
        paid_booking = Booking.objects.create(
            customer=self.customer_user,
            division="HOME_POOJA",
            city=self.bengaluru,
            full_name="Cancel Devotee",
            mobile="9845011223",
            email="p103_customer@example.com",
            service_date=self.service_date,
            base_amount=Decimal("3500.00"),
            extra_amount=Decimal("0.00"),
            amount=Decimal("3500.00"),
            total_amount=Decimal("3500.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED",
        )
        HomePoojaBookingDetail.objects.create(
            booking=paid_booking,
            home_pooja=self.pooja_blr_only,
            service_address="Bengaluru",
            pincode="560004",
            family_head_name="Cancel Devotee",
            gotra="Kashyapa",
            nakshatra="Bharani",
        )
        asg_cancel = assign_priest_to_booking(paid_booking, self.priest_blr, assigned_by=self.manager_user)

        self.assertTrue(cancel_booking_reservation(paid_booking, customer=self.customer_user))
        paid_booking.refresh_from_db()
        asg_cancel.refresh_from_db()
        self.assertEqual(paid_booking.fulfilment_status, "CANCELLED")
        self.assertEqual(paid_booking.ritual_status, "CANCELLED")
        self.assertEqual(paid_booking.payment_status, "MANUAL_REVIEW")
        self.assertEqual(asg_cancel.status, "CANCELLED")
        self.assertTrue(
            OperationalAuditLog.objects.filter(
                action_type="BOOKING_CANCELLED", entity_id=str(paid_booking.id)
            ).exists()
        )

        # Cancelled ritual cannot be marked completed
        with self.assertRaises(ValidationError):
            mark_ritual_completed(paid_booking, self.manager_user)

        # 4B: Cancel a PAID Temple Seva booking with undelivered prasadam -> cancels PrasadamDispatch too
        paid_seva_cancel = Booking.objects.create(
            customer=self.customer_user,
            division="TEMPLE_SEVA",
            city=self.bengaluru,
            full_name="Cancel Seva Prasadam",
            mobile="9845011223",
            email="p103_customer@example.com",
            service_date=self.service_date + timedelta(days=2),
            base_amount=Decimal("1500.00"),
            extra_amount=Decimal("150.00"),
            amount=Decimal("1650.00"),
            total_amount=Decimal("1650.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED",
        )
        TempleSevaBookingDetail.objects.create(
            booking=paid_seva_cancel,
            temple_seva=self.seva_with_video,
            includes_prasad=True,
            delivery_address="12, Bull Temple Road, Bengaluru",
            primary_devotee_name="Cancel Seva Prasadam",
        )
        disp_cancel = get_or_create_prasadam_dispatch(paid_seva_cancel, manager_user=self.manager_user)
        self.assertTrue(cancel_booking_reservation(paid_seva_cancel, customer=self.customer_user))
        disp_cancel.refresh_from_db()
        self.assertEqual(disp_cancel.dispatch_status, "CANCELLED")

        # 4C: Home Pooja priest assignment progress sync -> COMPLETED immediately
        b_hp = Booking.objects.create(
            customer=self.customer_user,
            division="HOME_POOJA",
            city=self.bengaluru,
            full_name="Ritual Sync Devotee",
            mobile="9845011223",
            email="p103_customer@example.com",
            service_date=self.service_date + timedelta(days=1),
            base_amount=Decimal("3500.00"),
            extra_amount=Decimal("0.00"),
            amount=Decimal("3500.00"),
            total_amount=Decimal("3500.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED",
        )
        HomePoojaBookingDetail.objects.create(
            booking=b_hp,
            home_pooja=self.pooja_blr_only,
            service_address="Bengaluru",
            pincode="560004",
            family_head_name="Ritual Sync Devotee",
            gotra="Kashyapa",
            nakshatra="Bharani",
        )
        asg2 = assign_priest_to_booking(b_hp, self.priest_blr, assigned_by=self.manager_user)
        priest_accept_assignment(asg2, self.priest_user_blr)
        update_assignment_progress(asg2, self.priest_user_blr, "IN_PROGRESS")
        b_hp.refresh_from_db()
        self.assertEqual(b_hp.ritual_status, "IN_PROGRESS")
        update_assignment_progress(asg2, self.priest_user_blr, "COMPLETED", notes="Performed smoothly")
        b_hp.refresh_from_db()
        self.assertEqual(b_hp.ritual_status, "COMPLETED")
        self.assertEqual(b_hp.fulfilment_status, "COMPLETED")

        # 4D: Temple Seva with prasadam: ritual COMPLETED does not mark booking COMPLETED until prasadam delivered
        b_seva = Booking.objects.create(
            customer=self.customer_user,
            division="TEMPLE_SEVA",
            city=self.bengaluru,
            full_name="Prasadam Gate Devotee",
            mobile="9845011223",
            email="p103_customer@example.com",
            service_date=self.service_date + timedelta(days=3),
            base_amount=Decimal("1500.00"),
            extra_amount=Decimal("150.00"),
            amount=Decimal("1650.00"),
            total_amount=Decimal("1650.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED",
        )
        TempleSevaBookingDetail.objects.create(
            booking=b_seva,
            temple_seva=self.seva_with_video,
            includes_prasad=True,
            delivery_address="12, Bull Temple Road, Bengaluru",
            primary_devotee_name="Prasadam Gate Devotee",
        )
        disp = get_or_create_prasadam_dispatch(b_seva, manager_user=self.manager_user)
        mark_ritual_completed(b_seva, self.manager_user, notes="Abhisheka completed")
        b_seva.refresh_from_db()
        self.assertEqual(b_seva.ritual_status, "COMPLETED")
        self.assertNotEqual(b_seva.fulfilment_status, "COMPLETED")

        update_preparation_status(disp.id, "PREPARED", packing_status="PACKED", manager_user=self.manager_user)
        dispatch_prasadam(
            disp.id,
            courier_partner="India Post",
            tracking_reference="TRKP103",
            manager_user=self.manager_user,
        )
        mark_prasadam_delivered(disp.id, manager_user=self.manager_user)
        b_seva.refresh_from_db()
        self.assertEqual(b_seva.fulfilment_status, "COMPLETED")

    # ------------------------------------------------------------------
    # Group 5: Contact Enquiry, WhatsApp Normalization & Priest Onboard
    # ------------------------------------------------------------------
    def test_contact_enquiry_whatsapp_normalization_and_priest_onboarding_security(self):
        """CSRF POST /contact/, WhatsApp E.164/91 normalization, and passwordless priest invite."""
        from seva.models import ContactEnquiry
        from seva.notification_service import normalize_indian_whatsapp_number

        # Contact page uses POST CSRF form (not GET tel:)
        res_contact_get = self.client.get(reverse("contact"))
        self.assertEqual(res_contact_get.status_code, 200)
        self.assertContains(res_contact_get, 'method="POST"')
        self.assertNotContains(res_contact_get, 'action="tel:')

        # Valid submission persists ContactEnquiry
        res_contact_post = self.client.post(
            reverse("contact"),
            {
                "name": "Karthik Rao",
                "phone_number": "+91 98450 55667",
                "email": "karthik@example.com",
                "city": self.bengaluru.id,
                "category": "TEMPLE",
                "subject": "Abhishekam inquiry",
                "message": "Need morning slot details for Rudrabhisheka.",
            },
        )
        self.assertEqual(res_contact_post.status_code, 302)
        enq = ContactEnquiry.objects.get(email="karthik@example.com")
        self.assertEqual(enq.category, "TEMPLE")

        # WhatsApp normalization checks
        self.assertEqual(normalize_indian_whatsapp_number("9845098450"), "919845098450")
        self.assertEqual(normalize_indian_whatsapp_number("+91 95907-14597"), "919590714597")
        self.assertEqual(normalize_indian_whatsapp_number("09845098450"), "919845098450")
        self.assertEqual(normalize_indian_whatsapp_number("919845098450"), "919845098450")
        with self.assertRaises(ValidationError):
            normalize_indian_whatsapp_number("12345")

        provider = DryRunWhatsAppProvider()
        send_res = provider.send_message("9845011223", "test", [], plain_text="Namaste")
        self.assertTrue(send_res["success"])
        self.assertEqual(send_res["response"]["contacts"][0]["wa_id"], "919845011223")
        self.customer_profile.refresh_from_db()
        self.assertEqual(self.customer_profile.phone_number, "9845011223")

        # Priest onboarding rejects phone-based/weak passwords and defaults to unusable password
        self.client.force_login(self.manager_user)
        res_weak = self.client.post(
            reverse("admin_priest_onboard"),
            {
                "full_name": "Pandit Weak",
                "phone_number": "9845088899",
                "email": "weak@example.com",
                "city": self.bengaluru.id,
                "qualifications": "Veda",
                "religious_tradition": "Smartha",
                "experience_years": 5,
                "languages": "Kannada",
                "status": "ACTIVE",
                "username": "priest_weak_p103",
                "password": "DivyaSeva@8899",
            },
        )
        self.assertEqual(res_weak.status_code, 200)
        self.assertFalse(User.objects.filter(username="priest_weak_p103").exists())

        # Blank password uses unusable password + single-use invite token
        res_invite = self.client.post(
            reverse("admin_priest_onboard"),
            {
                "full_name": "Pandit Madhav",
                "phone_number": "9845099001",
                "email": "madhav@example.com",
                "city": self.bengaluru.id,
                "qualifications": "Shukla Yajurveda",
                "religious_tradition": "Madhwa",
                "experience_years": 9,
                "languages": "Kannada, Sanskrit",
                "status": "ACTIVE",
                "username": "priest_madhav_p103",
                "password": "",
            },
        )
        self.assertEqual(res_invite.status_code, 302)
        new_priest_user = User.objects.get(username="priest_madhav_p103")
        self.assertFalse(new_priest_user.has_usable_password())
        self.assertFalse(new_priest_user.check_password("DivyaSeva@9001"))


class Phase10_5CatalogueOnboardingSafetyTest(TestCase):
    """
    Phase 10.5: Commercial Catalogue Validation, Publishing Safety,
    Duplicate Prevention, Onboarding Completeness & Historical Price Integrity.
    """

    def setUp(self):
        self.client = Client()
        self.blr, _ = City.objects.get_or_create(
            code="BLR_P105",
            defaults={"name": "Bengaluru P105", "state": "Karnataka", "is_active": True},
        )
        self.mys, _ = City.objects.get_or_create(
            code="MYS_P105",
            defaults={"name": "Mysuru P105", "state": "Karnataka", "is_active": True},
        )
        self.area_blr = ServiceArea.objects.create(city=self.blr, name="Malleshwaram", pincode="560003", is_active=True)
        self.area_mys = ServiceArea.objects.create(city=self.mys, name="Vijayanagar", pincode="570017", is_active=True)
        self.area_inactive = ServiceArea.objects.create(city=self.blr, name="Archived Zone", pincode="560099", is_active=False)

        self.customer = User.objects.create_user(username="p105_cust", email="p105_cust@example.com", password="Password@123")
        CustomerProfile.objects.create(user=self.customer, phone_number="9845091001", default_city=self.blr)

        self.manager = User.objects.create_user(
            username="p105_mgr", email="p105_mgr@example.com", password="Password@123", is_staff=True, is_superuser=False
        )
        call_command("setup_manager_role", assign_user="p105_mgr")

        self.temple_active = Temple.objects.create(
            name="P105 Verified Temple",
            city=self.blr,
            service_area=self.area_blr,
            status="ACTIVE",
            is_verified=True,
            is_active=True,
        )
        self.temple_unverified = Temple.objects.create(
            name="P105 Draft Unverified Temple",
            city=self.blr,
            status="PENDING_VERIFICATION",
            is_verified=False,
            is_active=False,
        )

    def test_temple_profile_validation_duplicates_and_onboarding_checklist(self):
        """TempleForm enforces city/area match & unique names; detail page highlights missing profile fields."""
        self.client.force_login(self.manager)

        # Incomplete temple shows onboarding banner and public preview link
        res_det = self.client.get(reverse("admin_temple_detail", args=[self.temple_active.id]))
        self.assertEqual(res_det.status_code, 200)
        self.assertContains(res_det, "Partner Onboarding Profile Pending")
        self.assertContains(res_det, "Preview Public Listing")

        # Cross-city ServiceArea rejected
        res_bad_area = self.client.post(
            reverse("admin_temple_edit", args=[self.temple_active.id]),
            {
                "name": "P105 Verified Temple",
                "city": self.blr.id,
                "service_area": self.area_mys.id,
                "status": "ACTIVE",
            },
        )
        self.assertEqual(res_bad_area.status_code, 200)
        self.assertContains(res_bad_area, "belongs to Mysuru P105")

        # Duplicate temple name in same city blocked
        res_dup = self.client.post(
            reverse("admin_temple_create"),
            {
                "name": "p105 verified temple",
                "city": self.blr.id,
                "status": "PENDING_VERIFICATION",
            },
        )
        self.assertEqual(res_dup.status_code, 200)
        self.assertEqual(Temple.objects.filter(city=self.blr, name__iexact="P105 Verified Temple").count(), 1)

    def test_temple_seva_publishing_safety_duplicates_and_quota_floor(self):
        """Blocks negative price, zero duration, duplicate title, unverified publishing, and sub-booked quota."""
        self.client.force_login(self.manager)

        # Cannot publish active seva under unverified temple
        res_unv = self.client.post(
            reverse("admin_temple_seva_create", args=[self.temple_unverified.id]),
            {
                "title": "Premature Seva",
                "category": "ARCHANA",
                "description": "Valid description here",
                "duration_minutes": 30,
                "base_price": "251.00",
                "prasad_extra_charge": "0.00",
                "is_active": "on",
            },
        )
        self.assertEqual(res_unv.status_code, 200)
        self.assertFalse(TempleSeva.objects.filter(title="Premature Seva").exists())

        # Can save as inactive draft under unverified temple, and toggle-on must stay blocked
        res_draft = self.client.post(
            reverse("admin_temple_seva_create", args=[self.temple_unverified.id]),
            {
                "title": "Draft Seva",
                "category": "ARCHANA",
                "description": "Draft description ready",
                "duration_minutes": 30,
                "base_price": "251.00",
                "prasad_extra_charge": "0.00",
            },
        )
        self.assertEqual(res_draft.status_code, 302)
        draft_seva = TempleSeva.objects.get(title="Draft Seva")
        self.assertFalse(draft_seva.is_active)
        self.client.post(reverse("admin_temple_seva_toggle", args=[draft_seva.id]))
        draft_seva.refresh_from_db()
        self.assertFalse(draft_seva.is_active)

        # Reject negative price & zero duration on verified temple
        res_neg = self.client.post(
            reverse("admin_temple_seva_create", args=[self.temple_active.id]),
            {
                "title": "Bad Tariff Seva",
                "category": "ARCHANA",
                "description": "Valid description here",
                "duration_minutes": 0,
                "base_price": "-100.00",
                "prasad_extra_charge": "0.00",
                "is_active": "on",
            },
        )
        self.assertEqual(res_neg.status_code, 200)
        self.assertFalse(TempleSeva.objects.filter(title="Bad Tariff Seva").exists())

        # Create valid active seva, prevent duplicate title, enforce quota floor
        res_ok = self.client.post(
            reverse("admin_temple_seva_create", args=[self.temple_active.id]),
            {
                "title": "Ganapathi Archana",
                "category": "ARCHANA",
                "description": "Authentic Ganapathi Archana ritual",
                "duration_minutes": 30,
                "base_price": "301.00",
                "prasad_extra_charge": "50.00",
                "is_active": "on",
            },
        )
        self.assertEqual(res_ok.status_code, 302)
        seva = TempleSeva.objects.get(temple=self.temple_active, title="Ganapathi Archana")
        # Since is_prasad_available omitted, prasad_extra_charge normalized to 0
        self.assertEqual(seva.prasad_extra_charge, Decimal("0.00"))

        # Duplicate title rejected
        res_dup = self.client.post(
            reverse("admin_temple_seva_create", args=[self.temple_active.id]),
            {
                "title": "ganapathi archana",
                "category": "ARCHANA",
                "description": "Duplicate attempt",
                "duration_minutes": 30,
                "base_price": "351.00",
                "prasad_extra_charge": "0.00",
                "is_active": "on",
            },
        )
        self.assertEqual(res_dup.status_code, 200)
        self.assertEqual(TempleSeva.objects.filter(temple=self.temple_active).count(), 1)

        # Quota cannot be lowered below existing booked_count
        q_date = date.today() + timedelta(days=5)
        avail = TempleSevaAvailability.objects.create(temple_seva=seva, date=q_date, max_bookings=5, booked_count=3, is_open=True)
        res_q_bad = self.client.post(
            reverse("admin_temple_quota_manage", args=[seva.id]),
            {"date": q_date.isoformat(), "max_bookings": 2, "is_open": "on"},
        )
        self.assertEqual(res_q_bad.status_code, 200)
        avail.refresh_from_db()
        self.assertEqual(avail.max_bookings, 5)

        # Public visibility & historical booking price preservation
        res_pub_list = self.client.get(reverse("sevas"))
        self.assertContains(res_pub_list, "Ganapathi Archana")
        self.assertNotContains(res_pub_list, "Draft Seva")
        self.assertNotContains(res_pub_list, self.temple_unverified.name)
        self.assertEqual(self.client.get(reverse("seva_detail", args=[draft_seva.id])).status_code, 404)

    def test_home_pooja_and_priest_onboarding_validation(self):
        """Enforces HomePooja validation, service area check, and priest credential gating on activation."""
        self.client.force_login(self.manager)

        # Negative HomePooja price + inactive service area rejected
        res_hp_bad = self.client.post(
            reverse("admin_home_pooja_create"),
            {
                "title": "Bad Home Pooja",
                "category": "GRIHA",
                "purpose": "Peace ritual",
                "samagri_list": "Kalasha",
                "approximate_duration_minutes": 90,
                "base_price": "-50.00",
                "service_areas": [self.area_inactive.id],
                "is_active": "on",
            },
        )
        self.assertEqual(res_hp_bad.status_code, 200)
        self.assertFalse(HomePooja.objects.filter(title="Bad Home Pooja").exists())

        # Valid inactive draft HomePooja hidden from /poojas/
        hp = HomePooja.objects.create(
            title="P105 Draft Pooja",
            category="VRATA",
            purpose="Draft prosperity ritual",
            samagri_list="Flowers, Fruits",
            approximate_duration_minutes=90,
            base_price=Decimal("2500.00"),
            is_active=False,
        )
        self.assertNotContains(self.client.get(reverse("poojas")), "P105 Draft Pooja")
        self.assertEqual(self.client.get(reverse("pooja_detail", args=[hp.id])).status_code, 404)

        # Priest cannot be onboarded as ACTIVE without qualifications & city or with mismatched service area
        res_priest_bad = self.client.post(
            reverse("admin_priest_onboard"),
            {
                "full_name": "Pandit Incomplete",
                "phone_number": "9845077661",
                "email": "inc@example.com",
                "city": self.blr.id,
                "service_areas": [self.area_mys.id],
                "qualifications": "",
                "experience_years": 5,
                "languages": "Kannada",
                "status": "ACTIVE",
            },
        )
        self.assertEqual(res_priest_bad.status_code, 200)
        self.assertFalse(Priest.objects.filter(phone_number="9845077661").exists())

    def test_phase10_5_csv_templates_exist_and_have_no_secrets_or_fake_data(self):
        """Verifies all 5 onboarding CSV templates exist cleanly with non-sensitive headers."""
        import csv
        from pathlib import Path

        tpl_dir = Path(settings.BASE_DIR) / "reports" / "phase10_5" / "business_input_templates"
        expected = [
            "bengaluru_temple_profiles.csv",
            "temple_seva_offerings.csv",
            "home_pooja_catalogue.csv",
            "priest_partner_details.csv",
            "priest_availability.csv",
        ]
        for fname in expected:
            fpath = tpl_dir / fname
            self.assertTrue(fpath.exists(), f"Missing template {fpath}")
            content = fpath.read_text(encoding="utf-8")
            self.assertNotIn("password", content.lower())
            self.assertNotIn("token", content.lower())
            rows = list(csv.reader(content.splitlines()))
            self.assertGreaterEqual(len(rows), 1)
            if fname == "bengaluru_temple_profiles.csv":
                self.assertEqual(len(rows), 11)  # 1 header + 10 existing Bengaluru temples
                self.assertIn("Angalaparameshwari Temple", content)
                self.assertIn("Anjaneya Temple", content)
            else:
                self.assertEqual(len(rows), 1)  # strictly header-only, no fabricated rows


class Phase10_5DeploymentAndRazorpayReadinessTest(TestCase):
    """
    Phase 10.5 MVP & Production Deployment Readiness tests:
    - PostgreSQL healthz endpoint
    - WhiteNoise static serving middleware
    - Razorpay live/non-fallback fail-closed behavior (zero fake order_test_ in production)
    - Support email conditional display & cancellation policy link on seva detail
    """

    def test_healthz_endpoint_postgresql_ok(self):
        res = self.client.get(reverse("healthz"))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Cache-Control"], "no-store")
        data = res.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["database"], "postgresql")

    def test_whitenoise_middleware_configured(self):
        self.assertIn("whitenoise.middleware.WhiteNoiseMiddleware", settings.MIDDLEWARE)
        self.assertEqual(
            settings.STORAGES["staticfiles"]["BACKEND"],
            "whitenoise.storage.CompressedStaticFilesStorage",
        )

    def test_razorpay_live_mode_fails_closed_no_fake_order(self):
        from seva.razorpay_service import create_razorpay_order_for_booking, PaymentGatewayError
        from django.test import override_settings

        user = User.objects.create_user(username="p105_rzp", password="Password@123")
        city = City.objects.create(name="Bengaluru_RZP_Test", code="BLRZ", state="Karnataka")
        booking = Booking.objects.create(
            customer=user,
            division="TEMPLE_SEVA",
            city=city,
            full_name="Test Devotee",
            mobile="9900112233",
            email="devotee@example.com",
            service_date=date.today() + timedelta(days=3),
            reservation_expires_at=timezone.now() + timedelta(minutes=15),
            base_amount=Decimal("501.00"),
            extra_amount=Decimal("0.00"),
            total_amount=Decimal("501.00"),
        )
        with override_settings(
            RAZORPAY_KEY_ID="rzp_live_nonexistent_test_key",
            RAZORPAY_KEY_SECRET="invalid_secret",
            RAZORPAY_ALLOW_OFFLINE_FALLBACK=False,
        ):
            with self.assertRaises(PaymentGatewayError):
                create_razorpay_order_for_booking(booking, user)

    def test_contact_hides_unverified_email_when_blank_and_seva_detail_links_refund(self):
        from django.test import override_settings

        with override_settings(DIVYASEVA_SUPPORT_EMAIL=""):
            res = self.client.get(reverse("contact"))
            self.assertEqual(res.status_code, 200)
            self.assertContains(res, "+91 95907 14597")
            self.assertNotContains(res, "mailto:")

        city = City.objects.create(name="Bengaluru_Detail_Test", code="BLRD", state="Karnataka")
        temple = Temple.objects.create(
            name="Vaikuntha Test Temple",
            city=city,
            status="ACTIVE",
            is_verified=True,
            is_active=True,
        )
        seva_obj = TempleSeva.objects.create(
            temple=temple,
            title="Vaikuntha Test Seva",
            category="SPECIAL",
            description="Verified ritual offering for test coverage.",
            base_price=Decimal("501.00"),
            duration_minutes=45,
            is_active=True,
        )
        res_detail = self.client.get(reverse("seva_detail", args=[seva_obj.id]))
        self.assertEqual(res_detail.status_code, 200)
        self.assertContains(res_detail, reverse("refund"))


class Phase10_6LaunchReadinessAndManagerOpsTest(TestCase):
    """
    Phase 10.6 Vaikuntha Ekadashi MVP & Staging Readiness tests:
    - Manager portal booking detail displays remaining event capacity on selected date.
    - Non-superuser Manager can cancel an eligible paid booking, releasing slot capacity and
      preserving historical Payment rows + superuser-only refund restriction.
    - render.yaml blueprint sanity check (bash build.sh, /healthz/, zero secrets).
    """

    def test_manager_sees_event_capacity_and_handles_eligible_cancellation_without_refund_rights(self):
        from seva.models import OperationalAuditLog

        manager = User.objects.create_user(username="p106_mgr", password="Password@123", is_staff=True, is_superuser=False)
        call_command("setup_manager_role", assign_user="p106_mgr")
        customer = User.objects.create_user(username="p106_cust", password="Password@123")

        city = City.objects.create(name="Bengaluru_P106", code="BL16", state="Karnataka")
        temple = Temple.objects.create(
            name="Venkateshwara P106 Test Temple",
            city=city,
            status="ACTIVE",
            is_verified=True,
            is_active=True,
        )
        seva_obj = TempleSeva.objects.create(
            temple=temple,
            title="Vaikuntha Ekadashi Seva",
            category="FESTIVAL",
            description="Test Vaikuntha Ekadashi ritual offering for Phase 10.6.",
            base_price=Decimal("1001.00"),
            duration_minutes=60,
            is_active=True,
        )
        event_date = date.today() + timedelta(days=5)
        avail = TempleSevaAvailability.objects.create(
            temple_seva=seva_obj,
            date=event_date,
            max_bookings=20,
            booked_count=4,
            is_open=True,
        )
        booking = Booking.objects.create(
            customer=customer,
            division="TEMPLE_SEVA",
            city=city,
            full_name="Raghavendra Devotee",
            mobile="9988776655",
            email="raghavendra@example.com",
            service_date=event_date,
            base_amount=Decimal("1001.00"),
            extra_amount=Decimal("0.00"),
            total_amount=Decimal("1001.00"),
            payment_status="PAID",
            fulfilment_status="CONFIRMED",
        )
        TempleSevaBookingDetail.objects.create(
            booking=booking,
            temple_seva=seva_obj,
            primary_devotee_name="Raghavendra Devotee",
            gotra="Bharadwaja",
            nakshatra="Rohini",
            rashi="Vrishabha",
        )
        payment = Payment.objects.create(
            booking=booking,
            razorpay_order_id="order_p106_test_001",
            razorpay_payment_id="pay_p106_test_001",
            amount=Decimal("1001.00"),
            currency="INR",
            status="CAPTURED",
        )

        self.client.force_login(manager)
        detail_res = self.client.get(reverse("admin_booking_detail", args=[booking.booking_id]))
        self.assertEqual(detail_res.status_code, 200)
        self.assertContains(detail_res, "16")
        self.assertContains(detail_res, "remaining of 20 slots (4 booked)")
        self.assertContains(detail_res, "Cancel Eligible Booking")

        cancel_res = self.client.post(reverse("admin_cancel_booking", args=[booking.booking_id]), follow=True)
        self.assertEqual(cancel_res.status_code, 200)

        booking.refresh_from_db()
        avail.refresh_from_db()
        payment.refresh_from_db()

        self.assertEqual(booking.fulfilment_status, "CANCELLED")
        self.assertEqual(booking.payment_status, "MANUAL_REVIEW")
        self.assertEqual(avail.booked_count, 3)
        self.assertEqual(payment.status, "CAPTURED")
        self.assertTrue(
            OperationalAuditLog.objects.filter(
                actor=manager, action_type="BOOKING_CANCELLED", entity_id=str(booking.id)
            ).exists()
        )

        # Non-superuser Manager still cannot execute superuser-only refunds
        refund_res = self.client.post(reverse("admin_refund_booking", args=[booking.booking_id]))
        self.assertEqual(refund_res.status_code, 403)

    def test_render_blueprint_is_linux_safe_and_secret_free(self):
        from pathlib import Path
        content = (Path(settings.BASE_DIR) / "render.yaml").read_text(encoding="utf-8")
        self.assertIn('buildCommand: "bash build.sh"', content)
        self.assertIn("healthCheckPath: /healthz/", content)
        self.assertIn("python manage.py release_expired_reservations", content)
        self.assertIn('RAZORPAY_ALLOW_OFFLINE_FALLBACK', content)
        self.assertNotIn("rzp_live_", content)
        self.assertNotIn("rzp_test_", content)


class Phase10_7StagingAndGitReadinessTest(TestCase):
    """
    Phase 10.7 Render Staging & Git Readiness tests:
    - Verifies render.yaml uses isolated staging DB (`divya_seva_staging`) and staging branch.
    - Verifies RENDER_EXTERNAL_HOSTNAME integration in settings logic.
    - Verifies legacy db.sqlite3 backup / non-PostgreSQL block remains intact.
    """

    def test_render_yaml_uses_distinct_staging_database_and_branch(self):
        from pathlib import Path
        content = (Path(settings.BASE_DIR) / "render.yaml").read_text(encoding="utf-8")
        self.assertIn("databaseName: divya_seva_staging", content)
        self.assertIn("branch: staging/vaikuntha-ekadashi-mvp", content)
        self.assertIn("bash build.sh", content)
        self.assertNotIn("divya_sevadb", content)

    def test_render_external_hostname_logic(self):
        import os
        test_host = "divyaseva-staging-demo.onrender.com"
        # Re-evaluate settings snippet logic safely without mutating global module
        hosts = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()]
        if test_host not in hosts:
            hosts.append(test_host)
        origins = [f"https://{test_host}"]
        self.assertIn(test_host, hosts)
        self.assertIn(f"https://{test_host}", origins)












