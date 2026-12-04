"""
Task 7 — Division B Home Pooja Complete End-to-End Browser Journey + Negative Cases.
Verifies strict city + ServiceArea + PriestAvailability time window + conflict guard (NO fallback).
"""

from datetime import time
from decimal import Decimal
import pytest

from seva.models import Booking, Devotee
from tests.conftest import (
    browser_login,
    capture_screenshot,
    install_mock_razorpay_checkout,
)
from tests.factories import (
    TEST_PASSWORD,
    create_city,
    create_customer,
    create_home_pooja,
    create_priest,
    create_priest_availability,
    create_service_area,
    future_date,
)


@pytest.mark.e2e
def test_home_pooja_full_customer_journey_and_mock_checkout(browser_page, live_server):
    page = browser_page
    base = live_server.url

    blr = create_city(name="Bengaluru", code="BLR")
    area_blr = create_service_area(blr, name="Jayanagar E2E", pincode="560011")

    _, priest_blr = create_priest(
        city=blr, service_areas=[area_blr], full_name="E2E Acharya BLR", status="ACTIVE", is_verified=True, is_active=True
    )
    svc_date = future_date(9)
    create_priest_availability(priest_blr, avail_date=svc_date, start_time=time(7, 0), end_time=time(11, 30))

    pooja = create_home_pooja(
        title="[E2E Test] Lakshmi Kubera Homam",
        category="SHANTI_HOMA",
        base_price=Decimal("4500.00"),
        service_areas=[area_blr],
        includes_video_recording=False,
    )
    cust_user, _ = create_customer(default_city=blr)

    install_mock_razorpay_checkout(page, payment_id="pay_e2e_pooja_001")
    browser_login(page, base, cust_user.username, TEST_PASSWORD)

    # 1. Open Home Pooja catalogue & choose ritual
    page.goto(f"{base}/poojas/", wait_until="domcontentloaded")
    assert pooja.title in page.content()
    page.click(f"a[href='/poojas/{pooja.id}/']")
    page.wait_for_load_state("domcontentloaded")
    assert pooja.title in page.content()

    # 2. Navigate to /book-pooja/<id>/
    page.click(f"a[href='/book-pooja/{pooja.id}/']")
    page.wait_for_load_state("domcontentloaded")
    page.select_option("#id_city", str(blr.id))
    page.fill("#id_service_date", svc_date.isoformat())
    page.fill("#id_service_time", "08:30")
    page.wait_for_timeout(450)
    avail_text = page.locator("#priestAvailBanner").inner_text().lower()
    assert "available" in avail_text or "slot" in avail_text

    # 3. Residential address, Yajamana Sankalpa, Family member + Samagri option
    page.fill("#id_service_address", "44, 4th Block Jayanagar, Bengaluru")
    page.fill("#id_landmark", "Near Ganesha Temple")
    page.fill("#id_pincode", "560011")
    page.fill("#id_full_name", "Ramesh Yajamana E2E")
    page.fill("#id_gotra", "Kashyapa")
    page.select_option("#id_nakshatra", "Swati")
    page.select_option("#id_rashi", "Tula")
    page.fill("#id_mobile", "9845033221")
    page.fill("#id_email", cust_user.email)

    page.click("button.btn-add-family")
    page.fill("input[name='family_name[]']", "Savita E2E")
    page.fill("input[name='family_rel[]']", "Spouse")
    page.fill("input[name='family_gotra[]']", "Kashyapa")
    page.fill("input[name='family_nakshatra[]']", "Revati")
    page.fill("input[name='family_rashi[]']", "Meena")

    page.check("input[name='samagri_arranged_by'][value='PLATFORM']")
    assert "4500.00" in page.locator("#summaryTotalPoojaPrice").inner_text()
    capture_screenshot(page, "07_home_pooja_booking_wizard.png")

    # 4. Submit reservation -> /checkout/ -> mock Razorpay payment -> /dashboard/booking/<uuid>/
    page.click("#submitPoojaBtn")
    page.wait_for_url("**/checkout/**", timeout=10000)
    assert "4500.00" in page.content()

    page.click("#payButton")
    page.wait_for_url("**/dashboard/booking/**", timeout=10000)
    page.wait_for_load_state("domcontentloaded")

    booking = Booking.objects.filter(customer=cust_user, division="HOME_POOJA").latest("id")
    assert booking.payment_status == "PAID"
    assert booking.fulfilment_status == "CONFIRMED"
    assert booking.total_amount == Decimal("4500.00")
    assert Devotee.objects.get(booking=booking).rashi == "Meena"

    page.goto(f"{base}/dashboard/", wait_until="domcontentloaded")
    assert booking.reference_id in page.content()


@pytest.mark.e2e
@pytest.mark.security
def test_home_pooja_negative_strict_matching_and_no_fallback(browser_page, live_server):
    page = browser_page
    base = live_server.url

    blr = create_city(name="Bengaluru", code="BLR")
    mys = create_city(name="Mysuru", code="MYS")
    area_blr = create_service_area(blr, name="Basavanagudi", pincode="560004")

    # Priest ONLY in Mysuru; Bengaluru has NO priest -> must NEVER fall back to Mysuru priest
    _, priest_mys = create_priest(
        city=mys, full_name="E2E Priest Mysuru Only", status="ACTIVE", is_verified=True, is_active=True
    )
    svc_date = future_date(12)
    create_priest_availability(priest_mys, avail_date=svc_date, start_time=time(7, 0), end_time=time(10, 0))

    pooja_blr_only = create_home_pooja(
        title="[E2E Neg] BLR Scoped Pooja", base_price=Decimal("3200.00"), service_areas=[area_blr], is_active=True
    )
    pooja_inactive = create_home_pooja(
        title="[E2E Neg] Inactive Pooja", base_price=Decimal("2000.00"), is_active=False
    )

    cust_a, _ = create_customer(username="e2e_hp_neg_a")
    cust_b, _ = create_customer(username="e2e_hp_neg_b")

    page._allow_console_errors = True
    browser_login(page, base, cust_a.username, TEST_PASSWORD)

    # 1. Inactive pooja returns 404
    res_inactive = page.goto(f"{base}/book-pooja/{pooja_inactive.id}/", wait_until="domcontentloaded")
    assert res_inactive.status == 404

    # 2. Unsupported city (Mysuru for BLR-only service_areas) blocked on submission
    page.goto(f"{base}/book-pooja/{pooja_blr_only.id}/", wait_until="domcontentloaded")
    page.select_option("#id_city", str(mys.id))
    page.fill("#id_service_date", svc_date.isoformat())
    page.fill("#id_service_time", "08:30")
    page.wait_for_timeout(450)
    page.fill("#id_service_address", "Jayalakshmipuram, Mysuru")
    page.fill("#id_pincode", "570012")
    page.fill("#id_full_name", "Neg Test")
    page.fill("#id_gotra", "Bharadwaja")
    page.fill("#id_mobile", "9845011223")
    page.fill("#id_email", cust_a.email)
    page.click("#submitPoojaBtn")
    page.wait_for_load_state("domcontentloaded")
    assert "/checkout/" not in page.url
    assert Booking.objects.filter(customer=cust_a).count() == 0

    # 3. Eligible city (Bengaluru) with ZERO Bengaluru priest -> UI disables submit AND server rejects POST
    page.goto(f"{base}/book-pooja/{pooja_blr_only.id}/", wait_until="domcontentloaded")
    page.select_option("#id_city", str(blr.id))
    page.fill("#id_service_date", svc_date.isoformat())
    page.fill("#id_service_time", "08:30")
    page.wait_for_timeout(450)
    assert page.locator("#submitPoojaBtn").is_disabled()
    csrf_tok = page.locator("input[name='csrfmiddlewaretoken']").first.get_attribute("value")
    page.request.post(
        f"{base}/book-pooja/{pooja_blr_only.id}/",
        form={
            "csrfmiddlewaretoken": csrf_tok,
            "city_id": str(blr.id),
            "service_date": svc_date.isoformat(),
            "service_time": "08:30",
            "service_address": "NR Colony, Bengaluru",
            "pincode": "560004",
            "full_name": "No Priest Fallback Check",
            "gotra": "Bharadwaja",
            "nakshatra": "Rohini",
            "rashi": "Mesha",
            "mobile": "9845011223",
            "email": cust_a.email,
            "samagri_arranged_by": "CUSTOMER",
        },
    )
    assert Booking.objects.filter(customer=cust_a).count() == 0

    # 4. Add Bengaluru priest 07:00-10:00 -> invalid evening time (18:00) disables submit AND server rejects POST
    _, priest_blr = create_priest(
        city=blr, service_areas=[area_blr], full_name="E2E Priest BLR", status="ACTIVE", is_verified=True, is_active=True
    )
    create_priest_availability(priest_blr, avail_date=svc_date, start_time=time(7, 0), end_time=time(10, 0))

    page.fill("#id_service_time", "18:00")
    page.wait_for_timeout(450)
    assert page.locator("#submitPoojaBtn").is_disabled()
    page.request.post(
        f"{base}/book-pooja/{pooja_blr_only.id}/",
        form={
            "csrfmiddlewaretoken": csrf_tok,
            "city_id": str(blr.id),
            "service_date": svc_date.isoformat(),
            "service_time": "18:00",
            "service_address": "NR Colony, Bengaluru",
            "pincode": "560004",
            "full_name": "Wrong Time Attempt",
            "gotra": "Bharadwaja",
            "nakshatra": "Rohini",
            "rashi": "Mesha",
            "mobile": "9845011223",
            "email": cust_a.email,
            "samagri_arranged_by": "CUSTOMER",
        },
    )
    assert Booking.objects.filter(customer=cust_a).count() == 0

    # 5. Valid 08:30 slot succeeds for cust_a, then second booking for held single slot is rejected
    page.fill("#id_service_time", "08:30")
    page.wait_for_timeout(450)
    assert not page.locator("#submitPoojaBtn").is_disabled()
    page.fill("#id_service_address", "NR Colony, Bengaluru")
    page.fill("#id_pincode", "560004")
    page.fill("#id_full_name", "Neg Valid Test")
    page.fill("#id_gotra", "Bharadwaja")
    page.fill("#id_mobile", "9845011223")
    page.fill("#id_email", cust_a.email)
    page.click("#submitPoojaBtn")
    page.wait_for_url("**/checkout/**")
    first_booking = Booking.objects.filter(customer=cust_a, division="HOME_POOJA").latest("id")

    # Duplicate/competing booking on held single priest slot blocked
    page.goto(f"{base}/book-pooja/{pooja_blr_only.id}/", wait_until="domcontentloaded")
    page.select_option("#id_city", str(blr.id))
    page.fill("#id_service_date", svc_date.isoformat())
    page.fill("#id_service_time", "08:30")
    page.wait_for_timeout(450)
    assert page.locator("#submitPoojaBtn").is_disabled()
    assert Booking.objects.filter(customer=cust_a, division="HOME_POOJA").count() == 1

    # Tampered Razorpay signature rejected & other customer blocked (403)
    install_mock_razorpay_checkout(page, simulate_tampered_signature=True, payment_id="pay_hp_tamper")
    page.goto(f"{base}/booking/{first_booking.booking_id}/checkout/", wait_until="domcontentloaded")
    page.click("#payButton")
    page.locator("#errorPanel").wait_for(state="visible", timeout=5000)
    first_booking.refresh_from_db()
    assert first_booking.payment_status == "PENDING"

    page.goto(f"{base}/logout/", wait_until="domcontentloaded")
    browser_login(page, base, cust_b.username, TEST_PASSWORD)
    page._allow_console_errors = True
    assert page.goto(f"{base}/dashboard/booking/{first_booking.booking_id}/", wait_until="domcontentloaded").status == 403
