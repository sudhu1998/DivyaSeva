"""
Task 5 — Customer Public Website Playwright E2E Tests.
Verifies homepage, Temple Sevas & Home Poojas catalogues (with empty & populated test data),
city/temple/search/category filters, RESET button, contact form, auth pages, header/footer links,
broken images, console errors, and failed requests inside Chromium.
"""

from decimal import Decimal
import pytest

from seva.models import ContactEnquiry
from tests.conftest import capture_screenshot
from tests.factories import (
    TEST_PASSWORD,
    create_city,
    create_home_pooja,
    create_service_area,
    create_temple,
    create_temple_seva,
)


@pytest.mark.e2e
def test_public_homepage_navigation_images_and_empty_states(browser_page, live_server):
    page = browser_page
    base = live_server.url

    # Seed operating cities only (0 sevas, 0 home poojas for explicit empty-catalogue verification)
    blr = create_city(name="Bengaluru", code="BLR")
    mys = create_city(name="Mysuru", code="MYS")
    create_temple(city=blr, name="[E2E Empty Test] Bengaluru Partner Shrine", is_verified=True, is_active=True)

    # 1. Homepage (wait_until='load' ensures 2.5MB logo.png finishes decoding reliably)
    resp = page.goto(f"{base}/", wait_until="load")
    assert resp.status == 200
    assert "DivyaSeva" in page.title()
    assert page.locator("a", has_text="BROWSE TEMPLE SEVAS").is_visible()
    assert page.locator("a", has_text="EXPLORE HOME POOJAS").is_visible()

    # Check every loaded <img> element actually decoded cleanly
    img_failures = page.evaluate("""
        () => Array.from(document.images)
            .filter(img => !img.complete || img.naturalWidth === 0)
            .map(img => img.src)
    """)
    assert img_failures == [], f"Broken images on homepage: {img_failures}"
    capture_screenshot(page, "01_desktop_homepage.png")

    # 2. Header & Footer navigation across core informational routes
    for nav_href in ["/sevas/", "/poojas/", "/calendar/", "/about/", "/contact/"]:
        page.click(f"header.site-header nav a[href='{nav_href}']")
        page.wait_for_load_state("domcontentloaded")
        assert nav_href in page.url

    for foot_href in ["/privacy-policy/", "/terms/", "/refund-policy/", "/contact/"]:
        page.goto(f"{base}/", wait_until="domcontentloaded")
        page.click(f"footer.site-footer a[href='{foot_href}']")
        page.wait_for_load_state("domcontentloaded")
        assert foot_href in page.url

    # 3. Empty Temple Sevas state
    page.goto(f"{base}/sevas/", wait_until="domcontentloaded")
    assert "No Temple Sevas Found" in page.content()
    assert "Showing" in page.content() and "0" in page.content()
    capture_screenshot(page, "12a_empty_temple_sevas_state.png")

    # 4. Empty Home Poojas state
    page.goto(f"{base}/poojas/", wait_until="domcontentloaded")
    assert "No Home Poojas Found" in page.content()
    assert "+91 95907 14597" in page.content()
    capture_screenshot(page, "12b_empty_home_poojas_state.png")


@pytest.mark.e2e
def test_catalogue_filters_search_reset_contact_and_registration(browser_page, live_server):
    page = browser_page
    base = live_server.url

    blr = create_city(name="Bengaluru", code="BLR")
    mys = create_city(name="Mysuru", code="MYS")
    area_blr = create_service_area(blr, name="Basavanagudi E2E", pincode="560004")

    t_blr_verified = create_temple(
        city=blr, service_area=area_blr, name="[E2E Test] Bengaluru Ganapathy Shrine", deity="Ganesha",
        is_verified=True, is_active=True,
    )
    t_blr_second = create_temple(
        city=blr, service_area=area_blr, name="[E2E Test] Bengaluru Anjaneya Shrine", deity="Hanuman",
        is_verified=True, is_active=True,
    )
    t_blr_unverified = create_temple(
        city=blr, name="[E2E Test] Unverified Hidden Shrine", status="PENDING_VERIFICATION",
        is_verified=False, is_active=True,
    )
    t_mys_verified = create_temple(
        city=mys, name="[E2E Test] Mysuru Devi Shrine", deity="Devi", is_verified=True, is_active=True,
    )

    seva_ganapathy = create_temple_seva(
        temple=t_blr_verified, title="[E2E Test] Sankashta Archana", category="ARCHANA", base_price=Decimal("451.00")
    )
    create_temple_seva(
        temple=t_blr_second, title="[E2E Test] Hanuman Chalisa Abhisheka", category="ABHISHEKAM", base_price=Decimal("901.00")
    )
    create_temple_seva(
        temple=t_blr_unverified, title="[E2E Test] Secret Unverified Seva", category="HOMAM", base_price=Decimal("999.00")
    )
    create_temple_seva(
        temple=t_mys_verified, title="[E2E Test] Mysuru Devi Kumkuma", category="ARCHANA", base_price=Decimal("351.00")
    )

    pooja_griha = create_home_pooja(
        title="[E2E Test] Griha Pravesha Synthetic", category="GRIHA", base_price=Decimal("5500.00"), service_areas=[area_blr]
    )
    create_home_pooja(
        title="[E2E Test] Satyanarayana Synthetic", category="VRATA", base_price=Decimal("3500.00"), service_areas=[area_blr]
    )

    # 1. Temple Sevas: Bengaluru filter + Verified temple isolation + Screenshot
    page.goto(f"{base}/sevas/?city={blr.id}", wait_until="domcontentloaded")
    html = page.content()
    assert t_blr_verified.name in html
    assert t_blr_second.name in html
    assert t_blr_unverified.name not in html
    assert "Secret Unverified Seva" not in html
    assert "Mysuru Devi Kumkuma" not in html
    capture_screenshot(page, "02_bengaluru_temple_sevas_catalogue.png")

    # 2. Temple-specific filtering (clicking 'VIEW SEVAS FOR THIS TEMPLE' or ?temple=)
    page.click(f"a[href='/sevas/?temple={t_blr_verified.id}']")
    page.wait_for_load_state("domcontentloaded")
    html = page.content()
    assert seva_ganapathy.title in html
    assert "Hanuman Chalisa Abhisheka" not in html
    capture_screenshot(page, "03_selected_temple_and_offerings.png")

    # 3. Search + Category filter + RESET
    page.goto(f"{base}/sevas/", wait_until="domcontentloaded")
    page.fill("input[name='q']", "Hanuman")
    page.select_option("select[name='category']", "ABHISHEKAM")
    page.click("button.btn-filter")
    page.wait_for_load_state("domcontentloaded")
    assert "Hanuman Chalisa Abhisheka" in page.content()
    assert seva_ganapathy.title not in page.content()

    page.click("a.btn-reset")
    page.wait_for_load_state("domcontentloaded")
    assert seva_ganapathy.title in page.content()

    # 4. Home Poojas populated catalogue + search + reset
    page.goto(f"{base}/poojas/", wait_until="domcontentloaded")
    assert pooja_griha.title in page.content()
    capture_screenshot(page, "06_home_poojas_catalogue_fixture.png")

    page.fill("input[name='q']", "Griha Pravesha")
    page.click("button.btn-filter")
    page.wait_for_load_state("domcontentloaded")
    assert pooja_griha.title in page.content()
    assert "Satyanarayana Synthetic" not in page.content()
    page.click("a.btn-reset")
    page.wait_for_load_state("domcontentloaded")
    assert "Satyanarayana Synthetic" in page.content()

    # 5. Contact Form CSRF POST persistence
    page.goto(f"{base}/contact/", wait_until="domcontentloaded")
    page.fill("#id_name", "Suresh Kumar E2E")
    page.fill("#id_phone_number", "9845077889")
    page.fill("#id_email", "suresh.e2e@example.com")
    page.select_option("#id_city", str(blr.id))
    page.select_option("#id_category", "TEMPLE")
    page.fill("#id_subject", "E2E Enquiry Test")
    page.fill("#id_message", "Checking Temple Seva dates in Bengaluru.")
    page.click("button.btn-submit-contact")
    page.wait_for_load_state("domcontentloaded")
    assert "has been recorded" in page.content()
    assert ContactEnquiry.objects.filter(email="suresh.e2e@example.com").exists()

    # 6. Registration + Login flow in browser
    page.goto(f"{base}/register/", wait_until="domcontentloaded")
    page.fill("#id_first_name", "Meera")
    page.fill("#id_last_name", "E2E")
    page.fill("#id_email", "meera.e2e@example.com")
    page.fill("#id_phone_number", "9845066778")
    page.select_option("#id_default_city", str(blr.id))
    page.fill("#id_password", TEST_PASSWORD)
    page.fill("#id_password_confirm", TEST_PASSWORD)
    page.click("button.btn-auth-submit")
    page.wait_for_load_state("domcontentloaded")
    assert "/dashboard/" in page.url

    # Logout & verify /login/
    page.click("a[href='/logout/']")
    page.wait_for_load_state("domcontentloaded")
    page.goto(f"{base}/login/", wait_until="domcontentloaded")
    page.fill("#id_login_identifier", "meera.e2e@example.com")
    page.fill("#id_password", TEST_PASSWORD)
    page.click("button.btn-auth-submit")
    page.wait_for_load_state("domcontentloaded")
    assert "/dashboard/" in page.url
