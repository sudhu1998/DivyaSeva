"""
Shared Playwright + pytest-django configuration for Phase 10.4 E2E tests.

Strictly enforces:
1. PostgreSQL isolated test database (`test_*`, NEVER active `divya_sevadb`).
2. DRY_RUN WhatsApp mode, local-memory email backend, isolated private media temp dir.
3. Zero live Razorpay monetary charges via route-mocked checkout JS + cryptographic test secret.
4. Automated capture of browser console errors, pageerrors, HTTP 5xx / failed local requests,
   and labeled PNG evidence screenshots under reports/phase10_4/evidence/screenshots/.
"""

import os
from pathlib import Path

# Allow Django ORM calls in tests running alongside Playwright's sync event loop
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

import pytest
from django.conf import settings
from django.db import connection
from playwright.sync_api import sync_playwright

SCREENSHOT_DIR = Path(__file__).resolve().parent.parent / "reports" / "phase10_4" / "evidence" / "screenshots"

# Deterministic non-live Razorpay test credentials scoped strictly to pytest runtime
TEST_RAZORPAY_KEY_ID = "rzp_test_divyaseva_e2e_only"
TEST_RAZORPAY_KEY_SECRET = "e2e_test_razorpay_secret_not_live_2026"
TEST_RAZORPAY_WEBHOOK_SECRET = "e2e_test_webhook_secret_not_live_2026"


@pytest.fixture(scope="session", autouse=True)
def enforce_isolated_test_environment(tmp_path_factory, django_db_setup):
    """
    Guarantees complete database & integration isolation before any browser test executes.
    Depends on pytest-django's `django_db_setup` so the test DB (`test_*`) is already active,
    and refuses execution if Django is not running on a PostgreSQL `test_*` database.
    """
    db_engine = connection.settings_dict.get("ENGINE", "")
    db_name = connection.settings_dict.get("NAME", "")

    assert db_engine == "django.db.backends.postgresql", (
        f"PostgreSQL required for testing; got {db_engine}"
    )
    assert db_name != "divya_sevadb" and db_name.startswith("test_"), (
        f"Unsafe database '{db_name}'! Playwright tests must run ONLY against an isolated test_* PostgreSQL DB."
    )

    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

    # Override runtime settings cleanly for isolated non-production test execution
    isolated_media = tmp_path_factory.mktemp("e2e_private_media")
    settings.PRIVATE_MEDIA_ROOT = str(isolated_media)
    settings.MEDIA_ROOT = str(isolated_media / "public_media")
    Path(settings.MEDIA_ROOT).mkdir(parents=True, exist_ok=True)
    settings.WHATSAPP_MODE = "DRY_RUN"
    settings.WHATSAPP_DRY_RUN = True
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.RAZORPAY_KEY_ID = TEST_RAZORPAY_KEY_ID
    settings.RAZORPAY_KEY_SECRET = TEST_RAZORPAY_KEY_SECRET
    settings.RAZORPAY_WEBHOOK_SECRET = TEST_RAZORPAY_WEBHOOK_SECRET

    yield {
        "db_name": db_name,
        "db_engine": db_engine,
        "private_media_root": str(isolated_media),
    }


@pytest.fixture(scope="session")
def playwright_browser():
    """Session-scoped headless Chromium browser instance."""
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        yield browser
        browser.close()


def _attach_page_monitors(page, live_base_url):
    """Records console errors, uncaught JS exceptions, and local failed/5xx responses."""
    console_errors = []
    page_errors = []
    failed_requests = []
    server_errors = []

    def on_console(msg):
        if msg.type == "error":
            text = msg.text
            # Ignore blocked/external third-party font or Razorpay script chatter if offline
            if "fonts.googleapis.com" in text or "fonts.gstatic.com" in text:
                return
            console_errors.append(text)

    def on_pageerror(err):
        page_errors.append(str(err))

    def on_requestfailed(req):
        url = req.url
        # Ignore benign navigation-aborted requests when browser clicks a link before banner images finish
        if req.failure == "net::ERR_ABORTED":
            return
        if url.startswith(live_base_url):
            failed_requests.append(f"{req.method} {url} -> {req.failure}")

    def on_response(resp):
        if resp.url.startswith(live_base_url) and resp.status >= 500:
            server_errors.append(f"{resp.status} {resp.url}")

    page.on("console", on_console)
    page.on("pageerror", on_pageerror)
    page.on("requestfailed", on_requestfailed)
    page.on("response", on_response)

    return {
        "console_errors": console_errors,
        "page_errors": page_errors,
        "failed_requests": failed_requests,
        "server_errors": server_errors,
    }


@pytest.fixture
def browser_page(playwright_browser, live_server, transactional_db):
    """
    Isolated fresh Chromium context + page per test bound to live_server (PostgreSQL test DB).
    Asserts zero uncaught JS exceptions or HTTP 500 errors at teardown unless explicitly cleared.
    """
    context = playwright_browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()

    # Fulfill external font requests cleanly with empty CSS/font payload (no network needed, no ERR_FAILED console error)
    context.route(
        "**://fonts.googleapis.com/**",
        lambda route: route.fulfill(status=200, content_type="text/css", body=""),
    )
    context.route(
        "**://fonts.gstatic.com/**",
        lambda route: route.fulfill(status=200, content_type="font/woff2", body=b""),
    )

    monitors = _attach_page_monitors(page, live_server.url)
    page._monitors = monitors
    page._allow_console_errors = False

    yield page

    try:
        assert not monitors["page_errors"], f"Uncaught JS page errors: {monitors['page_errors']}"
        assert not monitors["server_errors"], f"HTTP 5xx responses detected: {monitors['server_errors']}"
        assert not monitors["failed_requests"], f"Failed local requests detected: {monitors['failed_requests']}"
        if not page._allow_console_errors:
            assert not monitors["console_errors"], f"Console errors detected: {monitors['console_errors']}"
    finally:
        context.close()


def install_mock_razorpay_checkout(page, simulate_tampered_signature=False, payment_id="pay_e2e_mock_001"):
    """
    Intercepts Razorpay's external checkout.js in Chromium and injects a deterministic local stub
    that signs `{order_id}|{payment_id}` via WebCrypto HMAC-SHA256 using TEST_RAZORPAY_KEY_SECRET
    and invokes the checkout modal's own handler() without hitting live Razorpay servers.
    """
    secret_js = TEST_RAZORPAY_KEY_SECRET if not simulate_tampered_signature else "wrong_secret_tampered"
    mock_js = f"""
    window.Razorpay = function(options) {{
        this._options = options;
        this._failHandlers = [];
        this.on = function(evt, cb) {{
            if (evt === 'payment.failed') this._failHandlers.push(cb);
        }};
        this.open = async function() {{
            const enc = new TextEncoder();
            const key = await crypto.subtle.importKey(
                'raw',
                enc.encode('{secret_js}'),
                {{ name: 'HMAC', hash: 'SHA-256' }},
                false,
                ['sign']
            );
            const payload = options.order_id + '|' + '{payment_id}';
            const sigBuf = await crypto.subtle.sign('HMAC', key, enc.encode(payload));
            const sigHex = Array.from(new Uint8Array(sigBuf))
                .map(b => b.toString(16).padStart(2, '0')).join('');
            options.handler({{
                razorpay_order_id: options.order_id,
                razorpay_payment_id: '{payment_id}',
                razorpay_signature: sigHex
            }});
        }};
    }};
    """

    def handle_razorpay_js(route):
        route.fulfill(
            status=200,
            content_type="application/javascript",
            body=mock_js,
        )

    page.route("https://checkout.razorpay.com/v1/checkout.js", handle_razorpay_js)


def capture_screenshot(page, filename, full_page=True):
    """Saves an evidence screenshot under reports/phase10_4/evidence/screenshots/."""
    target = SCREENSHOT_DIR / filename
    target.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(target), full_page=full_page)
    return target


def browser_login(page, base_url, identifier, password):
    """Logs in via the actual /login/ UI form cleanly."""
    page.goto(f"{base_url}/login/", wait_until="domcontentloaded")
    page.fill("#id_login_identifier", identifier)
    page.fill("#id_password", password)
    page.click("button.btn-auth-submit")
    page.wait_for_load_state("domcontentloaded")
