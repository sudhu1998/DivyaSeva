"""
Task 6 — Division A Temple Seva Complete End-to-End Browser Journey + Negative Cases.
Uses Playwright Chromium against isolated PostgreSQL test database and mocked Razorpay checkout.
"""

from datetime import timedelta
from decimal import Decimal
import json
import pytest
from django.utils import timezone

from seva.models import Booking, Devotee, OperationalAuditLog
from tests.conftest import (
    browser_login,
    capture_screenshot,
    install_mock_razorpay_checkout,
)
from tests.factories import (
    TEST_PASSWORD,
    create_city,
    create_customer,
    create_seva_availability,
    create_service_area,
    create_temple,
    create_temple_seva,
    future_date,
)


@pytest.mark.e2e
def test_temple_seva_full_customer_journey_and_mock_checkout(browser_page, live_server):
    page = browser_page
    base = live_server.url

    blr = create_city(name="Bengaluru", code="BLR")
    mys = create_city(name="Mysuru", code="MYS")
    area_blr = create_service_area(blr, name="Basavanagudi", pincode="560004")

    temple_blr = create_temple(
        city=blr, service_area=area_blr, name="[E2E Test] Dodda Ganapathy Shrine", deity="Sri Ganapathy",
        is_verified=True, is_active=True,
    )
    temple_mys = create_temple(
        city=mys, name="[E2E Test] Mysuru Chamundi Shrine", deity="Chamundeshwari",
        is_verified=True, is_active=True,
    )
    temple_unverified = create_temple(
        city=blr, name="[E2E Test] Unverified Shrine", status="PENDING_VERIFICATION",
        is_verified=False, is_active=False,
    )

    seva_blr = create_temple_seva(
        temple=temple_blr,
        title="[E2E Test] Mahaganapathy Abhishekam",
        category="ABHISHEKAM",
        base_price=Decimal("1200.00"),
        is_prasad_available=True,
        prasad_extra_charge=Decimal("150.00"),
        includes_video_recording=True,
    )
    create_temple_seva(
        temple=temple_mys,
        title="[E2E Test] Mysuru Only Archana",
        category="ARCHANA",
        base_price=Decimal("301.00"),
    )
    create_temple_seva(
        temple=temple_unverified,
        title="[E2E Test] Hidden Unverified Seva",
        base_price=Decimal("500.00"),
    )

    svc_date = future_date(8)
    create_seva_availability(seva_blr, avail_date=svc_date, max_bookings=3, booked_count=0, is_open=True)

    cust_user, _ = create_customer(default_city=blr)

    # Install local Razorpay checkout.js stub (zero live calls)
    install_mock_razorpay_checkout(page, payment_id="pay_e2e_temple_001")

    # 1. Customer opens Temple Sevas & filters Bengaluru -> temple -> seva
    page.goto(f"{base}/sevas/", wait_until="domcontentloaded")
    with page.expect_navigation(wait_until="domcontentloaded"):
        page.select_option("select[name='city']", str(blr.id))
    assert temple_blr.name in page.content()
    assert temple_unverified.name not in page.content()

    page.click(f"a[href='/sevas/?temple={temple_blr.id}']")
    page.wait_for_load_state("domcontentloaded")
    assert seva_blr.title in page.content()
    assert "Mysuru Only Archana" not in page.content()

    # 2. Customer signs in cleanly and opens wizard (/book-seva/)
    browser_login(page, base, cust_user.username, TEST_PASSWORD)
    page.goto(f"{base}/book-seva/", wait_until="domcontentloaded")

    # Select city -> temple -> confirm isolation in dropdowns -> select seva
    page.select_option("#select_city", str(blr.id))
    temple_options = page.locator("#select_temple option").all_inner_texts()
    assert any(temple_blr.name in t for t in temple_options)
    assert not any(temple_mys.name in t for t in temple_options)
    assert not any(temple_unverified.name in t for t in temple_options)

    page.select_option("#select_temple", str(temple_blr.id))
    seva_options = page.locator("#select_seva option").all_inner_texts()
    assert any(seva_blr.title in s for s in seva_options)
    assert not any("Mysuru Only Archana" in s for s in seva_options)

    page.select_option("#select_seva", str(seva_blr.id))
    page.fill("#id_service_date", svc_date.isoformat())
    page.wait_for_timeout(400)
    assert "Available" in page.locator("#quotaStatusBanner").inner_text() or "slot" in page.locator("#quotaStatusBanner").inner_text().lower()

    # 3. Enter devotee & family Sankalpa details + opt in for Prasadam
    page.fill("#id_full_name", "Asha Devotee E2E")
    page.fill("#id_gotra", "Bharadwaja")
    page.select_option("#id_nakshatra", "Rohini")
    page.select_option("#id_rashi", "Vrishabha")
    page.fill("#id_mobile", "9845011223")
    page.fill("#id_email", cust_user.email)
    page.fill("#id_address", "12, Bull Temple Road, Bengaluru")

    page.click("button.btn-add-family")
    page.fill("input[name='family_name[]']", "Raghavendra E2E")
    page.fill("input[name='family_rel[]']", "Spouse")
    page.fill("input[name='family_gotra[]']", "Bharadwaja")
    page.fill("input[name='family_nakshatra[]']", "Ashwini")
    page.fill("input[name='family_rashi[]']", "Mesha")

    page.check("#id_includes_prasad")
    page.fill("#id_delivery_address", "12, Bull Temple Road, Basavanagudi, Bengaluru 560004")

    # Verify booking summary price calculation (1200 + 150 = 1350)
    assert "1350.00" in page.locator("#summaryTotalPrice").inner_text()
    capture_screenshot(page, "04_temple_seva_booking_wizard.png")

    # 4. Submit reservation -> lands on /booking/<uuid>/checkout/
    page.click("#submitSevaBtn")
    page.wait_for_url("**/checkout/**", timeout=10000)
    assert "1350.00" in page.content()

    # 5. Click Razorpay Pay button in mocked test gateway -> redirects to /dashboard/booking/<uuid>/
    page.click("#payButton")
    page.wait_for_url("**/dashboard/booking/**", timeout=10000)
    page.wait_for_load_state("domcontentloaded")
    capture_screenshot(page, "05_temple_seva_confirmation.png")

    booking = Booking.objects.filter(customer=cust_user, division="TEMPLE_SEVA").latest("id")
    assert booking.payment_status == "PAID"
    assert booking.fulfilment_status == "CONFIRMED"
    assert booking.total_amount == Decimal("1350.00")
    assert Devotee.objects.get(booking=booking).rashi == "Mesha"

    # 6. Verify visible in customer dashboard & booking detail
    assert booking.reference_id in page.content()
    assert seva_blr.title in page.content()
    page.goto(f"{base}/dashboard/", wait_until="domcontentloaded")
    assert booking.reference_id in page.content()


@pytest.mark.e2e
@pytest.mark.security
def test_temple_seva_negative_and_security_cases(browser_page, live_server):
    page = browser_page
    base = live_server.url

    blr = create_city(name="Bengaluru", code="BLR")
    temple_ok = create_temple(city=blr, name="[E2E Neg] Active Verified Temple", is_verified=True, is_active=True)
    temple_other = create_temple(city=blr, name="[E2E Neg] Empty Other Temple", is_verified=True, is_active=True)
    temple_unverified = create_temple(
        city=blr, name="[E2E Neg] Unverified Temple", status="PENDING_VERIFICATION", is_verified=False, is_active=False
    )

    seva_ok = create_temple_seva(
        temple=temple_ok, title="[E2E Neg] Active Seva", base_price=Decimal("750.00"),
        is_prasad_available=True, prasad_extra_charge=Decimal("100.00"),
    )
    seva_unverified = create_temple_seva(
        temple=temple_unverified, title="[E2E Neg] Unverified Temple Seva", base_price=Decimal("400.00"),
    )

    full_date = future_date(10)
    create_seva_availability(seva_ok, avail_date=full_date, max_bookings=1, booked_count=1, is_open=True)
    open_date = future_date(11)
    create_seva_availability(seva_ok, avail_date=open_date, max_bookings=2, booked_count=0, is_open=True)

    cust_a, _ = create_customer(username="e2e_seva_neg_a")
    cust_b, _ = create_customer(username="e2e_seva_neg_b")

    # 1. Unverified/inactive temple seva route returns 404
    page._allow_console_errors = True
    browser_login(page, base, cust_a.username, TEST_PASSWORD)
    res_unv = page.goto(f"{base}/book-seva/{seva_unverified.id}/", wait_until="domcontentloaded")
    assert res_unv.status == 404

    # 2. Missing prasadam delivery address blocked server-side when includes_prasad checked
    page.goto(f"{base}/book-seva/{seva_ok.id}/", wait_until="domcontentloaded")
    page.fill("#id_service_date", open_date.isoformat())
    page.wait_for_timeout(400)
    page.fill("#id_full_name", "Devotee Neg")
    page.fill("#id_gotra", "Kashyapa")
    page.fill("#id_mobile", "9845011223")
    page.fill("#id_email", cust_a.email)
    page.check("#id_includes_prasad")
    page.click("#submitSevaBtn")
    page.wait_for_load_state("domcontentloaded")
    assert "/checkout/" not in page.url
    assert Booking.objects.filter(customer=cust_a).count() == 0

    # 3. Full quota date disables submit button in browser AND rejects direct POST server-side
    page.fill("#id_service_date", full_date.isoformat())
    page.wait_for_timeout(400)
    assert page.locator("#submitSevaBtn").is_disabled()
    csrf_tok = page.locator("input[name='csrfmiddlewaretoken']").first.get_attribute("value")
    page.request.post(
        f"{base}/book-seva/",
        form={
            "csrfmiddlewaretoken": csrf_tok,
            "city_id": str(blr.id),
            "temple_id": str(temple_ok.id),
            "seva_id": str(seva_ok.id),
            "service_date": full_date.isoformat(),
            "full_name": "Full Slot Attempt",
            "gotra": "Atri",
            "nakshatra": "Rohini",
            "rashi": "Mesha",
            "mobile": "9845011223",
            "email": cust_a.email,
        },
    )
    assert Booking.objects.filter(customer=cust_a).count() == 0

    # 4. Cross-temple tampering rejected via browser POST
    resp_tamper = page.request.post(
        f"{base}/book-seva/",
        form={
            "csrfmiddlewaretoken": csrf_tok,
            "city_id": str(blr.id),
            "temple_id": str(temple_other.id),
            "seva_id": str(seva_ok.id),
            "service_date": open_date.isoformat(),
            "full_name": "Tamper Test",
            "gotra": "Atri",
            "nakshatra": "Rohini",
            "rashi": "Mesha",
            "mobile": "9845011223",
            "email": cust_a.email,
        },
    )
    assert Booking.objects.filter(customer=cust_a).count() == 0

    # 5. Create valid booking for cust_a & check tampered Razorpay signature + expired reservation + IDOR
    page.goto(f"{base}/book-seva/{seva_ok.id}/", wait_until="domcontentloaded")
    page.fill("#id_service_date", open_date.isoformat())
    page.fill("#id_full_name", "Devotee Valid")
    page.fill("#id_gotra", "Kashyapa")
    page.fill("#id_mobile", "9845011223")
    page.fill("#id_email", cust_a.email)
    page.check("#id_includes_prasad")
    page.fill("#id_delivery_address", "Bengaluru 560004")
    page.click("#submitSevaBtn")
    page.wait_for_url("**/checkout/**")

    booking = Booking.objects.filter(customer=cust_a).latest("id")
    # Server calculated 750 + 100 = 850 regardless of any client manipulation
    assert booking.total_amount == Decimal("850.00")

    # Tampered signature rejected cleanly in checkout modal
    install_mock_razorpay_checkout(page, simulate_tampered_signature=True, payment_id="pay_tamper_001")
    page.reload(wait_until="domcontentloaded")
    page.click("#payButton")
    page.locator("#errorPanel").wait_for(state="visible", timeout=5000)
    assert "Verification Failed" in page.locator("#errorPanel").inner_text()
    booking.refresh_from_db()
    assert booking.payment_status == "PENDING"

    # Expired reservation blocks checkout
    booking.reservation_expires_at = timezone.now() - timedelta(minutes=2)
    booking.save(update_fields=["reservation_expires_at"])
    page.reload(wait_until="domcontentloaded")
    assert "EXPIRED" in page.locator("#payButton, button.btn-pay").last.inner_text()

    # Another customer cannot access cust_a's booking or checkout (403 Forbidden)
    page.goto(f"{base}/logout/", wait_until="domcontentloaded")
    browser_login(page, base, cust_b.username, TEST_PASSWORD)
    page._allow_console_errors = True
    res_idor_detail = page.goto(f"{base}/dashboard/booking/{booking.booking_id}/", wait_until="domcontentloaded")
    assert res_idor_detail.status == 403
    res_idor_checkout = page.goto(f"{base}/booking/{booking.booking_id}/checkout/", wait_until="domcontentloaded")
    assert res_idor_checkout.status == 403
