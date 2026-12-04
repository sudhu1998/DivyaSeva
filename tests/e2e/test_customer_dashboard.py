"""
Task 10 — Customer Dashboard & Private Ritual Video Authorization Tests.
Verifies customer login, booking list/detail, payment/ritual/video/prasadam statuses,
notification visibility, and strict role-based streaming/download checks using synthetic MP4 bytes.
"""

from decimal import Decimal
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from seva.assignment_service import assign_priest_to_booking
from seva.models import (
    Booking,
    HomePoojaBookingDetail,
    NotificationLog,
    Payment,
    TempleSevaBookingDetail,
)
from seva.prasadam_service import (
    dispatch_prasadam,
    get_or_create_prasadam_dispatch,
    mark_prasadam_delivered,
    update_preparation_status,
)
from seva.video_service import (
    deliver_ritual_video,
    mark_ritual_completed,
    upload_ritual_video,
    verify_ritual_video,
)
from tests.conftest import browser_login, capture_screenshot
from tests.factories import (
    TEST_PASSWORD,
    create_city,
    create_customer,
    create_home_pooja,
    create_manager,
    create_priest,
    create_service_area,
    create_temple,
    create_temple_seva,
    future_date,
    make_synthetic_mp4_bytes,
)


@pytest.mark.e2e
@pytest.mark.security
def test_customer_dashboard_and_private_video_access_rules(browser_page, live_server):
    page = browser_page
    base = live_server.url

    blr = create_city(name="Bengaluru", code="BLR")
    area_blr = create_service_area(blr, name="Basavanagudi", pincode="560004")
    temple = create_temple(city=blr, service_area=area_blr, name="[E2E Video] Ganapathy Shrine", is_verified=True, is_active=True)
    seva = create_temple_seva(
        temple=temple, title="[E2E Video] Rudrabhisheka", base_price=Decimal("1500.00"),
        is_prasad_available=True, includes_video_recording=True,
    )
    pooja = create_home_pooja(title="[E2E Video] Griha Pooja", base_price=Decimal("3800.00"), service_areas=[area_blr], includes_video_recording=True)

    mgr = create_manager(username="e2e_vid_mgr")
    owner_user, _ = create_customer(username="e2e_vid_owner", default_city=blr)
    other_user, _ = create_customer(username="e2e_vid_other", default_city=blr)
    priest_user, priest = create_priest(city=blr, service_areas=[area_blr], username="e2e_vid_priest")

    # Booking 1: Division A Temple Seva (completed ritual + prasadam + notification + unreleased -> delivered video)
    b1 = Booking.objects.create(
        customer=owner_user, division="TEMPLE_SEVA", city=blr, full_name="Owner Devotee",
        mobile="9845011223", email=owner_user.email, address="Basavanagudi, Bengaluru",
        service_date=future_date(4), base_amount=Decimal("1500.00"), extra_amount=Decimal("150.00"),
        amount=Decimal("1650.00"), total_amount=Decimal("1650.00"), payment_status="PAID", fulfilment_status="CONFIRMED",
    )
    TempleSevaBookingDetail.objects.create(
        booking=b1, temple_seva=seva, includes_prasad=True, delivery_address="Basavanagudi, Bengaluru", primary_devotee_name="Owner Devotee"
    )
    Payment.objects.create(
        booking=b1, razorpay_order_id="order_e2e_vid_001", razorpay_payment_id="pay_e2e_vid_001",
        amount=Decimal("1650.00"), currency="INR", status="CAPTURED",
    )
    NotificationLog.objects.create(
        booking=b1, recipient_target="919845011223", recipient_type="CUSTOMER",
        message_type="BOOKING_CONFIRMED", content="Booking confirmed for E2E Dashboard.", status="SENT",
    )
    mark_ritual_completed(b1, mgr, notes="Executed solemnly")
    disp = get_or_create_prasadam_dispatch(b1, manager_user=mgr)
    update_preparation_status(disp.id, "PACKED", packing_status="SEALED", manager_user=mgr)
    dispatch_prasadam(disp.id, courier_partner="INDIA_POST", tracking_reference="E2EVIDTRK", manager_user=mgr)
    mark_prasadam_delivered(disp.id, manager_user=mgr)

    uploaded = SimpleUploadedFile("e2e_sacred.mp4", make_synthetic_mp4_bytes(), content_type="video/mp4")
    video = upload_ritual_video(b1, uploaded, title="E2E Sankalpa Highlight", user=mgr)

    # Booking 2: Home Pooja assigned to priest_user with synthetic video (to verify assigned priest access)
    b2 = Booking.objects.create(
        customer=owner_user, division="HOME_POOJA", city=blr, full_name="Owner Devotee",
        mobile="9845011223", email=owner_user.email, service_date=future_date(5),
        base_amount=Decimal("3800.00"), extra_amount=Decimal("0.00"), amount=Decimal("3800.00"), total_amount=Decimal("3800.00"),
        payment_status="PAID", fulfilment_status="CONFIRMED",
    )
    HomePoojaBookingDetail.objects.create(
        booking=b2, home_pooja=pooja, service_address="Bengaluru", pincode="560004",
        family_head_name="Owner Devotee", gotra="Atri", nakshatra="Rohini",
    )
    assign_priest_to_booking(b2, priest, assigned_by=mgr)
    vid_b2 = upload_ritual_video(
        b2, SimpleUploadedFile("e2e_hp_sacred.mp4", make_synthetic_mp4_bytes(), content_type="video/mp4"),
        title="E2E Home Pooja Clip", user=mgr,
    )

    video_url = f"{base}/media/secure/ritual-video/{video.id}/"

    # 1. Anonymous user denied (redirected to login)
    res_anon = page.request.get(video_url, max_redirects=0)
    assert res_anon.status == 302
    assert "/login/" in res_anon.headers.get("location", "")

    # 2. Owner denied BEFORE verification/delivery (403)
    browser_login(page, base, owner_user.username, TEST_PASSWORD)
    page._allow_console_errors = True
    assert page.request.get(video_url).status == 403

    # 3. Manager delivers video -> Owner sees Dashboard + Booking Detail (Payment/Ritual/Video/Prasadam/Notifs) & streams 200/206
    verify_ritual_video(video.id, approve=True, manager_user=mgr)
    deliver_ritual_video(video.id, manager_user=mgr)

    page.goto(f"{base}/dashboard/", wait_until="domcontentloaded")
    assert b1.reference_id in page.content()
    capture_screenshot(page, "08_customer_dashboard.png")

    page.goto(f"{base}/dashboard/booking/{b1.booking_id}/", wait_until="domcontentloaded")
    body_text = page.locator("body").inner_text()
    assert "Completed & Consecrated" in body_text
    assert "E2E Sankalpa Highlight" in body_text
    assert "E2EVIDTRK" in body_text
    assert "BOOKING_CONFIRMED" in body_text
    assert "PAID" in body_text.upper()

    res_owner_stream = page.request.get(video_url, headers={"Range": "bytes=0-31"})
    assert res_owner_stream.status in (200, 206)

    # 4. Another customer denied even after delivery (403)
    page.goto(f"{base}/logout/", wait_until="domcontentloaded")
    browser_login(page, base, other_user.username, TEST_PASSWORD)
    assert page.request.get(video_url).status == 403

    # 5. Assigned priest permitted for b2 video; denied for unrelated b1 video
    page.goto(f"{base}/logout/", wait_until="domcontentloaded")
    browser_login(page, base, priest_user.username, TEST_PASSWORD)
    assert page.request.get(f"{base}/media/secure/ritual-video/{vid_b2.id}/").status in (200, 206)
    assert page.request.get(video_url).status == 403

    # 6. Manager permitted for preview/audit access (200/206)
    page.goto(f"{base}/logout/", wait_until="domcontentloaded")
    browser_login(page, base, mgr.username, TEST_PASSWORD)
    assert page.request.get(video_url).status in (200, 206)
