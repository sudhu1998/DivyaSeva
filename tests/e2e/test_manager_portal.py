"""
Task 8 — Manager Portal End-to-End Browser & Security Tests.
Tests dashboard KPIs, filters/search, Temple & HomePooja catalogue CRUD + toggles,
contact enquiries access, priest assignment, ritual completion, synthetic video upload/verify/deliver,
prasadam preparation/dispatch/delivery, and strict non-superuser RBAC guards.
"""

from datetime import time, timedelta
from decimal import Decimal
import pytest
from django.utils import timezone

from seva.models import (
    Booking,
    ContactEnquiry,
    HomePooja,
    HomePoojaBookingDetail,
    Payment,
    TempleSeva,
    TempleSevaBookingDetail,
)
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
    make_synthetic_mp4_bytes,
)


@pytest.mark.e2e
def test_manager_portal_operations_fulfilment_and_catalogues(browser_page, live_server, tmp_path):
    page = browser_page
    base = live_server.url

    # Accept confirm() dialogs during video release and prasadam delivery confirmation
    page.on("dialog", lambda d: d.accept())

    blr = create_city(name="Bengaluru", code="BLR")
    area_blr = create_service_area(blr, name="Basavanagudi E2E", pincode="560004")
    temple = create_temple(city=blr, service_area=area_blr, name="[E2E Mgr] Bengaluru Ganapathy", is_verified=True, is_active=True)
    seva = create_temple_seva(temple=temple, title="[E2E Mgr] Sankalpa Seva", base_price=Decimal("800.00"), is_prasad_available=True)

    pooja = create_home_pooja(title="[E2E Mgr] Ganapathi Homam", base_price=Decimal("4000.00"), service_areas=[area_blr])
    _, priest = create_priest(city=blr, service_areas=[area_blr], full_name="E2E Assigned Acharya", status="ACTIVE", is_verified=True, is_active=True)
    svc_date = future_date(6)
    create_priest_availability(priest, avail_date=svc_date, start_time=time(7, 0), end_time=time(12, 0))

    cust_user, _ = create_customer(default_city=blr)
    mgr_user = create_manager()

    # Contact enquiry visible to authorized manager in Django Admin / model
    enquiry = ContactEnquiry.objects.create(
        name="Enquiry Devotee",
        phone_number="9845099887",
        email="enq.mgr@example.com",
        city=blr,
        category="TEMPLE",
        subject="Seva timing query",
        message="Checking morning archana timings.",
    )

    # Paid Division A booking (for ritual completion, synthetic video delivery, & prasadam pipeline)
    b_seva = Booking.objects.create(
        customer=cust_user,
        division="TEMPLE_SEVA",
        city=blr,
        full_name="Asha Devotee",
        mobile="9845011223",
        email=cust_user.email,
        address="12 Bull Temple Road",
        service_date=svc_date,
        base_amount=Decimal("800.00"),
        extra_amount=Decimal("150.00"),
        amount=Decimal("950.00"),
        total_amount=Decimal("950.00"),
        payment_status="PAID",
        fulfilment_status="CONFIRMED",
    )
    TempleSevaBookingDetail.objects.create(
        booking=b_seva,
        temple_seva=seva,
        includes_prasad=True,
        delivery_address="12 Bull Temple Road, Bengaluru 560004",
        primary_devotee_name="Asha Devotee",
    )
    Payment.objects.create(
        booking=b_seva,
        razorpay_order_id="order_e2e_mgr_seva_001",
        razorpay_payment_id="pay_e2e_mgr_seva_001",
        amount=Decimal("950.00"),
        currency="INR",
        status="CAPTURED",
    )

    # Paid Division B booking (for manager priest assignment)
    b_pooja = Booking.objects.create(
        customer=cust_user,
        division="HOME_POOJA",
        city=blr,
        full_name="Ramesh Devotee",
        mobile="9845022334",
        email=cust_user.email,
        address="Jayanagar 4th Block",
        service_date=svc_date,
        service_time=time(9, 0),
        base_amount=Decimal("4000.00"),
        extra_amount=Decimal("0.00"),
        amount=Decimal("4000.00"),
        total_amount=Decimal("4000.00"),
        payment_status="PAID",
        fulfilment_status="CONFIRMED",
    )
    HomePoojaBookingDetail.objects.create(
        booking=b_pooja,
        home_pooja=pooja,
        service_address="44 Jayanagar 4th Block, Bengaluru",
        pincode="560011",
        family_head_name="Ramesh Devotee",
        gotra="Kashyapa",
        nakshatra="Rohini",
    )

    # 1. Manager logs in -> Dashboard KPIs, Search, Filter
    browser_login(page, base, mgr_user.username, TEST_PASSWORD)
    page.goto(f"{base}/portal/admin/", wait_until="domcontentloaded")
    assert "DivyaSeva Operations" in page.content()
    assert "Total Bookings" in page.content()
    assert b_seva.reference_id in page.content()
    capture_screenshot(page, "09_manager_dashboard.png")

    page.fill("input[name='search']", b_seva.reference_id)
    page.select_option("select[name='division']", "TEMPLE_SEVA")
    page.locator("div.filter-panel form button[type='submit']").click()
    page.wait_for_load_state("domcontentloaded")
    assert b_seva.reference_id in page.content()
    assert b_pooja.reference_id not in page.content()

    # 2. Temple List -> Temple Detail -> Create / Edit / Toggle TempleSeva
    page.goto(f"{base}/portal/admin/temples/", wait_until="domcontentloaded")
    assert temple.name in page.content()
    page.click(f"a[href='/portal/admin/temples/{temple.id}/']")
    page.wait_for_load_state("domcontentloaded")
    assert seva.title in page.content()

    page.click(f"a[href='/portal/admin/temples/{temple.id}/sevas/create/']")
    page.wait_for_load_state("domcontentloaded")
    page.fill("#id_title", "[E2E Mgr] Kumkuma Archana Created")
    page.select_option("#id_category", "ARCHANA")
    page.fill("#id_description", "Created via Playwright Manager Portal")
    page.fill("#id_duration_minutes", "30")
    page.fill("#id_base_price", "351.00")
    page.click("form button[type='submit']")
    page.wait_for_load_state("domcontentloaded")
    new_seva = TempleSeva.objects.get(title="[E2E Mgr] Kumkuma Archana Created")

    # Toggle created seva inactive -> active via portal UI button
    page.locator(f"form[action='/portal/admin/sevas/{new_seva.id}/toggle/'] button").click()
    page.wait_for_load_state("domcontentloaded")
    new_seva.refresh_from_db()
    assert not new_seva.is_active

    # 3. Division B Home Poojas CRUD in Manager Portal
    page.goto(f"{base}/portal/admin/poojas/", wait_until="domcontentloaded")
    page.click("a[href='/portal/admin/poojas/create/']")
    page.wait_for_load_state("domcontentloaded")
    page.fill("#id_title", "[E2E Mgr] Navagraha Shanti Created")
    page.select_option("#id_category", "SHANTI_HOMA")
    page.fill("#id_purpose", "Planetary peace")
    page.fill("#id_samagri_list", "Navadhanya, Havan Samagri")
    page.fill("#id_approximate_duration_minutes", "150")
    page.fill("#id_base_price", "4800.00")
    page.click("form button[type='submit']")
    page.wait_for_load_state("domcontentloaded")
    created_hp = HomePooja.objects.get(title="[E2E Mgr] Navagraha Shanti Created")

    page.goto(f"{base}/portal/admin/poojas/{created_hp.id}/edit/", wait_until="domcontentloaded")
    page.fill("#id_base_price", "5100.00")
    page.fill("#id_price_change_reason", "Updated dakshina E2E")
    page.click("form button[type='submit']")
    page.wait_for_load_state("domcontentloaded")
    created_hp.refresh_from_db()
    assert created_hp.base_price == Decimal("5100.00")

    # 4. Manager assigns eligible priest to Home Pooja booking
    page.goto(f"{base}/portal/admin/assignments/assign/{b_pooja.booking_id}/", wait_until="domcontentloaded")
    page.select_option("#id_priest", str(priest.id))
    page.fill("#id_notes", "Arrive 15 mins prior to Muhurtham")
    page.click("button.btn-submit")
    page.wait_for_load_state("domcontentloaded")
    b_pooja.refresh_from_db()
    assert b_pooja.fulfilment_status == "ASSIGNED"

    # 5. Ritual completion + Synthetic MP4 upload + Verify + Deliver + Prasadam lifecycle
    page.goto(f"{base}/portal/admin/bookings/{b_seva.booking_id}/", wait_until="domcontentloaded")
    page.fill("form[action$='/complete-ritual/'] textarea[name='notes']", "Sankalpa completed properly.")
    page.click("form[action$='/complete-ritual/'] button[type='submit']")
    page.wait_for_load_state("domcontentloaded")
    b_seva.refresh_from_db()
    assert b_seva.ritual_status == "COMPLETED"

    video_file = tmp_path / "synthetic_e2e_ritual.mp4"
    video_file.write_bytes(make_synthetic_mp4_bytes())
    page.set_input_files("form[action$='/upload-video/'] input[type='file']", str(video_file))
    page.fill("form[action$='/upload-video/'] input[name='title']", "Synthetic Sankalpa Recording")
    page.click("form[action$='/upload-video/'] button[type='submit']")
    page.wait_for_load_state("domcontentloaded")

    # Approve then Deliver to Devotee
    page.click("form[action*='/videos/'][action$='/verify/'] button:has-text('Approve')")
    page.wait_for_load_state("domcontentloaded")
    page.click("form[action*='/videos/'][action$='/deliver/'] button")
    page.wait_for_load_state("domcontentloaded")
    assert "Delivered & Visible" in page.locator("body").inner_text()

    # Prasadam preparation -> dispatch -> confirm delivered
    page.select_option("form[action$='/update-preparation/'] select[name='preparation_status']", "PACKED")
    page.select_option("form[action$='/update-preparation/'] select[name='packing_status']", "SEALED")
    page.click("form[action$='/update-preparation/'] button[type='submit']")
    page.wait_for_load_state("domcontentloaded")

    page.select_option("form[action$='/dispatch/'] select[name='courier_partner']", "INDIA_POST")
    page.fill("form[action$='/dispatch/'] input[name='tracking_reference']", "INDPOSTE2E123")
    page.click("form[action$='/dispatch/'] button[type='submit']")
    page.wait_for_load_state("domcontentloaded")

    page.click("form[action$='/mark-delivered/'] button")
    page.wait_for_load_state("domcontentloaded")
    b_seva.refresh_from_db()
    assert b_seva.fulfilment_status == "COMPLETED"

    # Contact enquiry visible to authorized manager in Django Admin /admin/seva/contactenquiry/
    res_enq = page.goto(f"{base}/admin/seva/contactenquiry/", wait_until="domcontentloaded")
    assert res_enq.status == 200
    assert enquiry.name in page.content()
    assert enquiry.phone_number in page.content()


@pytest.mark.e2e
@pytest.mark.security
def test_manager_security_restrictions_non_superuser(browser_page, live_server):
    page = browser_page
    base = live_server.url

    blr = create_city(name="Bengaluru", code="BLR")
    mgr_user = create_manager(username="e2e_sec_mgr")
    cust_user, _ = create_customer(username="e2e_sec_mgr_cust", default_city=blr)

    b_paid = Booking.objects.create(
        customer=cust_user,
        division="TEMPLE_SEVA",
        city=blr,
        full_name="Protected Customer",
        mobile="9845011223",
        email=cust_user.email,
        service_date=future_date(5),
        base_amount=Decimal("600.00"),
        extra_amount=Decimal("0.00"),
        amount=Decimal("600.00"),
        total_amount=Decimal("600.00"),
        payment_status="PAID",
        fulfilment_status="CONFIRMED",
    )
    Payment.objects.create(
        booking=b_paid,
        razorpay_order_id="order_e2e_mgr_sec_001",
        razorpay_payment_id="pay_e2e_mgr_sec_001",
        amount=Decimal("600.00"),
        currency="INR",
        status="CAPTURED",
    )

    browser_login(page, base, mgr_user.username, TEST_PASSWORD)

    # 1. Manager does NOT hold superuser privileges and cannot access User management to elevate self
    mgr_user.refresh_from_db()
    assert mgr_user.is_staff is True
    assert mgr_user.is_superuser is False
    page._allow_console_errors = True
    res_auth_users = page.goto(f"{base}/admin/auth/user/", wait_until="domcontentloaded")
    assert res_auth_users.status == 403

    # 2. Manager cannot edit/delete protected historical Payment records in Django Admin
    res_pay_list = page.goto(f"{base}/admin/seva/payment/", wait_until="domcontentloaded")
    if res_pay_list.status == 200:
        assert "Add payment" not in page.content()
    res_pay_change = page.goto(
        f"{base}/admin/seva/payment/{b_paid.payment.id}/change/", wait_until="domcontentloaded"
    )
    assert res_pay_change.status in (200, 403)
    if res_pay_change.status == 200:
        # Read-only or save disabled if view permission granted without change permission
        assert page.locator("input[name='_save']").count() == 0

    # 3. Non-superuser manager cannot initiate refunds (/portal/admin/bookings/<uuid>/refund/)
    csrf_tok = page.request.get(f"{base}/portal/admin/bookings/{b_paid.booking_id}/")
    page.goto(f"{base}/portal/admin/bookings/{b_paid.booking_id}/", wait_until="domcontentloaded")
    tok = page.locator("input[name='csrfmiddlewaretoken']").first.get_attribute("value")
    resp_refund = page.request.post(
        f"{base}/portal/admin/bookings/{b_paid.booking_id}/refund/",
        form={"csrfmiddlewaretoken": tok, "reason": "Unauthorized manager refund attempt"},
    )
    assert resp_refund.status in (403, 302)
    b_paid.refresh_from_db()
    assert b_paid.payment_status == "PAID"
