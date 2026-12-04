"""
Task 9 — Priest Portal End-to-End Browser & Security Tests.
Verifies active priest login, authorized assignments isolation, accept/progress workflow,
inactive priest denial (403), and strict blocking of manager/payment/video cross-access.
"""

from datetime import time
from decimal import Decimal
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from seva.assignment_service import assign_priest_to_booking
from seva.models import Booking, HomePoojaBookingDetail, RitualVideo
from tests.conftest import browser_login, capture_screenshot
from tests.factories import (
    TEST_PASSWORD,
    create_city,
    create_customer,
    create_home_pooja,
    create_manager,
    create_priest,
    create_service_area,
    future_date,
    make_synthetic_mp4_bytes,
)


@pytest.mark.e2e
@pytest.mark.security
def test_priest_portal_assignments_and_role_isolation(browser_page, live_server):
    page = browser_page
    base = live_server.url

    blr = create_city(name="Bengaluru", code="BLR")
    area_blr = create_service_area(blr, name="Basavanagudi", pincode="560004")
    pooja = create_home_pooja(title="[E2E Priest] Rudra Homa", base_price=Decimal("4200.00"), service_areas=[area_blr])
    mgr = create_manager(username="e2e_priest_mgr")
    cust_user, _ = create_customer(default_city=blr)

    priest_a_user, priest_a = create_priest(
        city=blr, service_areas=[area_blr], full_name="Acharya A", username="e2e_priest_a", status="ACTIVE", is_verified=True, is_active=True
    )
    priest_b_user, priest_b = create_priest(
        city=blr, service_areas=[area_blr], full_name="Acharya B", username="e2e_priest_b", status="ACTIVE", is_verified=True, is_active=True
    )
    priest_inact_user, _ = create_priest(
        city=blr, full_name="Inactive Acharya", username="e2e_priest_susp", status="SUSPENDED", is_verified=True, is_active=False
    )

    # Booking 1 assigned to Priest A
    b1 = Booking.objects.create(
        customer=cust_user, division="HOME_POOJA", city=blr, full_name="Yajamana One",
        mobile="9845011223", email=cust_user.email, service_date=future_date(5), service_time=time(8, 0),
        base_amount=Decimal("4200.00"), extra_amount=Decimal("0.00"), amount=Decimal("4200.00"), total_amount=Decimal("4200.00"),
        payment_status="PAID", fulfilment_status="CONFIRMED",
    )
    HomePoojaBookingDetail.objects.create(
        booking=b1, home_pooja=pooja, service_address="Basavanagudi 1", pincode="560004",
        family_head_name="Yajamana One", gotra="Atri", nakshatra="Ashwini",
    )
    asg_a = assign_priest_to_booking(b1, priest_a, assigned_by=mgr)

    # Booking 2 assigned to Priest B with an unreleased private video
    b2 = Booking.objects.create(
        customer=cust_user, division="HOME_POOJA", city=blr, full_name="Yajamana Two",
        mobile="9845011224", email=cust_user.email, service_date=future_date(6), service_time=time(9, 0),
        base_amount=Decimal("4200.00"), extra_amount=Decimal("0.00"), amount=Decimal("4200.00"), total_amount=Decimal("4200.00"),
        payment_status="PAID", fulfilment_status="CONFIRMED",
    )
    HomePoojaBookingDetail.objects.create(
        booking=b2, home_pooja=pooja, service_address="Jayanagar 2", pincode="560011",
        family_head_name="Yajamana Two", gotra="Kashyapa", nakshatra="Rohini",
    )
    asg_b = assign_priest_to_booking(b2, priest_b, assigned_by=mgr)
    vid_b = RitualVideo.objects.create(
        booking=b2,
        title="Private Booking B Footage",
        media_type="RITUAL_HIGHLIGHT",
        video_file=SimpleUploadedFile("b2_priv.mp4", make_synthetic_mp4_bytes(), content_type="video/mp4"),
        uploaded_by=mgr,
        processing_status="PENDING",
        delivery_status="PENDING_DELIVERY",
        is_customer_visible=False,
    )

    # 1. Active Priest A logs in -> sees Assignment A, NOT Assignment B
    browser_login(page, base, priest_a_user.username, TEST_PASSWORD)
    page.goto(f"{base}/portal/priest/", wait_until="domcontentloaded")
    assert b1.reference_id in page.content()
    assert b2.reference_id not in page.content()
    capture_screenshot(page, "10_priest_portal.png")

    # 2. Priest A opens Assignment A, accepts -> marks In Progress -> Completed
    page.on("dialog", lambda d: d.accept())
    page.goto(f"{base}/portal/priest/assignments/{asg_a.id}/", wait_until="domcontentloaded")
    assert b1.reference_id in page.content()
    page.click("form[action$='/accept/'] button[type='submit']")
    page.wait_for_load_state("domcontentloaded")
    asg_a.refresh_from_db()
    assert asg_a.status == "ACCEPTED"

    page.click("button.btn-progress")
    page.wait_for_load_state("domcontentloaded")
    b1.refresh_from_db()
    assert b1.ritual_status == "IN_PROGRESS"

    page.click("button.btn-complete")
    page.wait_for_load_state("domcontentloaded")
    b1.refresh_from_db()
    assert b1.ritual_status == "COMPLETED"
    assert b1.fulfilment_status == "COMPLETED"

    # 3. Priest A denied access to Priest B's assignment, Manager portal, payment records, and Booking B's video
    page._allow_console_errors = True
    assert page.goto(f"{base}/portal/priest/assignments/{asg_b.id}/", wait_until="domcontentloaded").status == 403
    assert page.goto(f"{base}/media/secure/ritual-video/{vid_b.id}/", wait_until="domcontentloaded").status == 403

    res_mgr_portal = page.goto(f"{base}/portal/admin/", wait_until="domcontentloaded")
    assert res_mgr_portal.status == 403 or "/admin/login/" in page.url

    res_admin_pay = page.goto(f"{base}/admin/seva/payment/", wait_until="domcontentloaded")
    assert res_admin_pay.status == 403 or "/admin/login/" in page.url

    # 4. Inactive / Suspended Priest denied access (403 Forbidden, zero 500)
    page.goto(f"{base}/logout/", wait_until="domcontentloaded")
    browser_login(page, base, priest_inact_user.username, TEST_PASSWORD)
    res_inact = page.goto(f"{base}/portal/priest/", wait_until="domcontentloaded")
    assert res_inact.status == 403
