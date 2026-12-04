"""
Task 11 — Comprehensive Responsive Browser Verification Across 5 Viewport Dimensions.
Tests Desktop (1440x900), Laptop (1366x768), Tablet (768x1024), Mobile (390x844), and Small Mobile (360x800)
across BOTH public and authenticated/portal views:
  Homepage, Temple Sevas, Seva Detail, Home Poojas, Login, Registration, Contact,
  Book Seva Wizard, Book Pooja Wizard, Customer Dashboard, Manager Dashboard, Priest Portal.
"""

from datetime import time
from decimal import Decimal
import pytest

from seva.assignment_service import assign_priest_to_booking
from seva.models import Booking, HomePoojaBookingDetail
from tests.conftest import browser_login, capture_screenshot
from tests.factories import (
    TEST_PASSWORD,
    create_city,
    create_customer,
    create_home_pooja,
    create_manager,
    create_priest,
    create_priest_availability,
    create_service_area,
    create_temple,
    create_temple_seva,
    future_date,
)

VIEWPORTS = [
    ("desktop_1440", 1440, 900),
    ("laptop_1366", 1366, 768),
    ("tablet_768", 768, 1024),
    ("mobile_390", 390, 844),
    ("mobile_360", 360, 800),
]


def _assert_no_horizontal_overflow(page, route_label, width):
    metrics = page.evaluate("""
        () => ({
            scrollWidth: document.documentElement.scrollWidth,
            clientWidth: document.documentElement.clientWidth,
            innerWidth: window.innerWidth,
            bodyWidth: document.body.getBoundingClientRect().width
        })
    """)
    assert metrics["scrollWidth"] <= metrics["clientWidth"] + 1, (
        f"Horizontal overflow on {route_label} at {width}px: {metrics}"
    )


@pytest.mark.e2e
@pytest.mark.responsive
def test_responsive_all_public_and_authenticated_portals(browser_page, live_server):
    page = browser_page
    base = live_server.url

    blr = create_city(name="Bengaluru", code="BLR")
    area_blr = create_service_area(blr, name="Basavanagudi", pincode="560004")
    temple = create_temple(city=blr, service_area=area_blr, name="[E2E Resp] Bengaluru Temple", is_verified=True, is_active=True)
    seva = create_temple_seva(temple=temple, title="[E2E Resp] Sankalpa Archana", base_price=Decimal("501.00"))
    pooja = create_home_pooja(title="[E2E Resp] Griha Pooja", base_price=Decimal("3500.00"), service_areas=[area_blr])

    cust_user, _ = create_customer(username="e2e_resp_cust", default_city=blr)
    mgr_user = create_manager(username="e2e_resp_mgr")
    priest_user, priest = create_priest(city=blr, service_areas=[area_blr], username="e2e_resp_priest")
    create_priest_availability(priest, avail_date=future_date(7), start_time=time(7, 0), end_time=time(11, 0))

    b_hp = Booking.objects.create(
        customer=cust_user, division="HOME_POOJA", city=blr, full_name="Responsive Devotee",
        mobile="9845011223", email=cust_user.email, service_date=future_date(7), service_time=time(8, 30),
        base_amount=Decimal("3500.00"), extra_amount=Decimal("0.00"), amount=Decimal("3500.00"), total_amount=Decimal("3500.00"),
        payment_status="PAID", fulfilment_status="CONFIRMED",
    )
    HomePoojaBookingDetail.objects.create(
        booking=b_hp, home_pooja=pooja, service_address="Bengaluru", pincode="560004",
        family_head_name="Responsive Devotee", gotra="Atri", nakshatra="Rohini",
    )
    assign_priest_to_booking(b_hp, priest, assigned_by=mgr_user)

    public_routes = [
        ("home", "/"),
        ("sevas", f"/sevas/?city={blr.id}"),
        ("seva_detail", f"/sevas/{seva.id}/"),
        ("poojas", "/poojas/"),
        ("contact", "/contact/"),
        ("login", "/login/"),
        ("register", "/register/"),
    ]

    # 1. Verify all 7 public routes across all 5 viewports
    for vp_name, w, h in VIEWPORTS:
        page.set_viewport_size({"width": w, "height": h})
        for label, path in public_routes:
            resp = page.goto(f"{base}{path}", wait_until="domcontentloaded")
            assert resp.status == 200
            _assert_no_horizontal_overflow(page, f"public:{label}", w)

        if w == 390:
            page.goto(f"{base}/", wait_until="domcontentloaded")
            capture_screenshot(page, "11a_mobile_390_homepage.png")
            page.goto(f"{base}/sevas/?city={blr.id}", wait_until="domcontentloaded")
            capture_screenshot(page, "11b_mobile_390_sevas.png")

    # 2. Customer authenticated routes (Booking Wizards + Customer Dashboard) across key desktop/tablet/mobile viewports
    browser_login(page, base, cust_user.username, TEST_PASSWORD)
    customer_routes = [
        ("book_seva", f"/book-seva/{seva.id}/"),
        ("book_pooja", f"/book-pooja/{pooja.id}/"),
        ("customer_dashboard", "/dashboard/"),
    ]
    for vp_name, w, h in VIEWPORTS:
        page.set_viewport_size({"width": w, "height": h})
        for label, path in customer_routes:
            resp = page.goto(f"{base}{path}", wait_until="domcontentloaded")
            assert resp.status == 200
            _assert_no_horizontal_overflow(page, f"customer:{label}", w)
        if w == 390:
            page.goto(f"{base}/dashboard/", wait_until="domcontentloaded")
            capture_screenshot(page, "11c_mobile_390_customer_dashboard.png")

    # 3. Manager Portal Dashboard across all 5 viewports
    page.goto(f"{base}/logout/", wait_until="domcontentloaded")
    browser_login(page, base, mgr_user.username, TEST_PASSWORD)
    for vp_name, w, h in VIEWPORTS:
        page.set_viewport_size({"width": w, "height": h})
        resp = page.goto(f"{base}/portal/admin/", wait_until="domcontentloaded")
        assert resp.status == 200
        _assert_no_horizontal_overflow(page, "manager_dashboard", w)
        if w == 390:
            capture_screenshot(page, "11d_mobile_390_manager_dashboard.png")

    # 4. Priest Portal Dashboard across all 5 viewports
    page.goto(f"{base}/logout/", wait_until="domcontentloaded")
    browser_login(page, base, priest_user.username, TEST_PASSWORD)
    for vp_name, w, h in VIEWPORTS:
        page.set_viewport_size({"width": w, "height": h})
        resp = page.goto(f"{base}/portal/priest/", wait_until="domcontentloaded")
        assert resp.status == 200
        _assert_no_horizontal_overflow(page, "priest_dashboard", w)
        if w == 390:
            capture_screenshot(page, "11e_mobile_390_priest_portal.png")
