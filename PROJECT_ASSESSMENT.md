# DivyaSeva — Existing Project Audit & Assessment Report (Phase 0)

**Date of Audit:** November 20, 2026  
**Auditor:** Antigravity Engineering Team  
**Status:** Phase 0 Complete — Awaiting Phase 1 Approval  

---

## 1. Executive Summary & Critical Discovery

During the Phase 0 audit of the workspace `C:\NEW DIVYASEVA`, the active folder was found empty. A system-wide search located the existing project repository preserved in the Windows Recycle Bin at:
`C:\$Recycle.Bin\S-1-5-21-1654036546-3860990844-2120937434-1001\$RRX7N1R`

### Key Repository Facts
- **Original Location:** `C:\Users\Dell\OneDrive\Desktop\DivyaSeva`
- **Git Remote (Origin):** `https://github.com/sudhu1998/DivyaSeva.git`
- **Active Branch:** `main` (synchronized with commit `d816e7f "Allow Render host"`)
- **Uncommitted Work Discovered:**
  - 4 modified files (`settings.py`, `urls.py`, `views.py`, `home.html`)
  - 13 untracked files (templates for `about`, `contact`, `privacy`, `refund`, `service`, `sevas`, `varamahalakshmi`, CSS files, and image assets)
- **Virtual Environment:** Dedicated Python 3.13 virtual environment located at `VENV/` with all dependencies pre-installed.

---

## 2. Current Architecture Diagram

```mermaid
graph TD
    Client["Client Browser"] -->|HTTP GET / POST| WebServer["Django 6.1 / Gunicorn (Render / Local)"]
    WebServer --> URLConf["config/urls.py"]
    URLConf --> SevaApp["seva/views.py"]
    
    subgraph "Current seva App"
        SevaApp --> Models["Models (Package, Booking, Payment, Devotee)"]
        SevaApp --> StaticTemplates["Templates (Raw HTML / Hardcoded)"]
        Models --> DB["Database (dj_database_url -> DATABASE_URL)"]
    end

    subgraph "Missing Components (Required)"
        DivisionA["Division A: Temple Sevas Workflow"]
        DivisionB["Division B: Home Poojas Workflow"]
        AuthSystem["User & Role-based Auth (Devotee / Admin / Priest)"]
        PaymentGateway["Verified Razorpay Gateway & Webhooks"]
        NotificationEngine["Admin WhatsApp (+91 95907 14597) & Devotee Alerts"]
        CityMgmt["City / Service Area System (Mysuru, Bengaluru)"]
    end
```

---

## 3. Technology Stack & Environment Details

| Component | Current Specification | Status / Recommendation |
| :--- | :--- | :--- |
| **Python** | 3.13.15 (`python.exe` at `C:\Users\Dell\AppData\Local\Programs\Python\Python313`) | Supported & verified |
| **Django** | 6.1 (`Django==6.1`) | Installed in VENV |
| **Database Engine** | PostgreSQL (`psycopg 3.3.4`, `dj-database-url 3.1.2`) | Local fallback to SQLite is broken; requires fix |
| **WSGI Server** | `gunicorn==26.0.0` | Present in requirements |
| **Payments** | `razorpay==2.0.1` | Installed, but only mock UI is implemented |
| **HTTP Client** | `requests==2.34.2`, `urllib3==2.7.0` | Installed |
| **Hosting Target** | Render (`divyaseva.onrender.com`) | Render configuration present in settings & commit log |

---

## 4. Feature Status Classification

| Feature / Module | Status | Findings & Evidence |
| :--- | :--- | :--- |
| **Project Setup & Settings** | **Partially Working** | Django 6.1 configuration exists; `SECRET_KEY` is hardcoded; `DATABASE_URL` lacks local SQLite fallback; `TIME_ZONE` is UTC instead of `Asia/Kolkata`. |
| **Database & Migrations** | **Partially Working** | 2 migrations exist (`0001_initial`, `0002_devotee`). `db.sqlite3` is 0 bytes; migrations cannot run without manual `DATABASE_URL`. |
| **Data Models** | **Needs Improvement** | Only 4 simple models (`Package`, `Booking`, `Payment`, `Devotee`). No distinction between Temple Sevas vs Home Poojas; no Temple, Priest, City, or Schedule models. |
| **Django Admin** | **Working** | Registered models (`Package`, `Booking`, `Payment`, `Devotee`) with filters and search. |
| **Homepage (`home.html`)** | **Partially Working** | Renderable static page; does not use template inheritance (`base.html` is 0 bytes); has character encoding / mojibake artifacts. |
| **Temple Sevas (`sevas.html`)** | **Partially Working** | Displays hardcoded Varamahalakshmi card; does not query database; no city/temple filtering. |
| **Home Poojas (`poojas.html`)** | **Partially Working** | Displays hardcoded Nagapanchami card; contains unclosed HTML tags and inline CSS. |
| **Booking Workflow (Individual)** | **Partially Working** | Creates basic `Booking` row from raw POST data; bypasses `BookingForm` validation; does not support date, time, or priest selection. |
| **Booking Workflow (Family)** | **Not Working** | `family()` view only renders GET; form POST has no handler in `views.py`; family devotee details are discarded. |
| **Payment System (`payment.html`)** | **Not Working (Mock)** | Razorpay SDK installed but unused; template contains no form or Razorpay checkout script; clicking button redirects to success without verifying payment. |
| **Booking Confirmation (`success.html`)** | **Partially Working** | Displays unverified booking details; hardcodes "Nagapanchami Seva" in header regardless of booked service. |
| **URL Configuration (`urls.py`)** | **Needs Improvement** | `/services/` route expects `services.html`, but file on disk is `service.html` (causing 500 error on that route). Duplicate `poojas/` routes exist. |
| **User Authentication & Roles** | **Not Implemented** | No registration, login, logout, password reset, or customer profile. No priest or admin portal (only standard Django admin). |
| **Sacred Calendar & Festivals** | **Not Implemented** | Hardcoded individual festival templates (`nagapanchami.htmL`, `varamahalakshmi.html`) exist; no dynamic calendar or admin-managed festival models. |
| **WhatsApp & Notifications** | **Phase 8 Ready** | Admin phone number `+91 95907 14597` configured via environment variables; official WhatsApp Cloud API integration with dry-run engine and audit logs. |
| **Automated Tests (`tests.py`)** | **Not Implemented** | `tests.py` is empty; 0% test coverage. |

---

## 5. Critical Code Bugs & Errors Identified

1. **Database Crash on Local Startup (`config/settings.py` line 79):**
   ```python
   DATABASES = {
       'default': dj_database_url.config(
           default=os.environ.get('DATABASE_URL')
       )
   }
   ```
   *Impact:* When `DATABASE_URL` is unset, `django.core.exceptions.ImproperlyConfigured` crashes all database management commands (`runserver`, `migrate`, `showmigrations`).
   *Fix:* Supply a local SQLite fallback: `default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"`.

2. **Template Name Mismatch Causing Crash (`seva/urls.py` & `seva/views.py`):**
   - View calls `render(request, 'services.html')`
   - File on disk is `templates/service.html` (singular)
   *Impact:* Visiting `/services/` produces `TemplateDoesNotExist: services.html`.

3. **URL Pattern Duplicate in `seva/urls.py`:**
   `path('poojas/', views.poojas, name='poojas')` is registered twice (line 6 and line 25).

4. **Empty Base Template (`templates/base.html`):**
   `base.html` is 0 bytes. Every HTML file duplicates headers, navbars, and footers instead of using `{% extends 'base.html' %}` and `{% block content %}`.

5. **Capitalized File Extension (`templates/nagapanchami.htmL`):**
   File ends in `.htmL` (capital L). This causes case-sensitivity issues on Linux/Unix production servers like Render.

6. **Broken Payment Verification (`seva/views.py` line 67):**
   ```python
   if request.method == "POST":
       booking.payment_status = "PAID"
       booking.save()
       return redirect("success", booking_id=booking.booking_id)
   ```
   *Impact:* Payment status is marked "PAID" with zero Razorpay signature validation or webhook confirmation. Furthermore, `payment.html` has no POST form, only an `<a>` link pointing to `success`.

7. **Bypassed Form Validation (`seva/views.py` line 34):**
   `BookingForm` with mobile number validation was authored in `forms.py`, but `individual()` in `views.py` reads raw `request.POST.get()` directly, completely bypassing clean methods and validation.

8. **Missing POST Handling for Family Bookings (`seva/views.py` line 60):**
   `family()` only accepts GET; submitting the family form reloads the page without saving records.

---

## 6. Security & Sensitive Data Findings

1. **Hardcoded Django Secret Key:**
   `SECRET_KEY = 'django-insecure-2=5c9@l%@=idns^vd9i)c!_6*l1z13w==i9z3l+w+2gnzshz@o'` is hardcoded in `config/settings.py`.
2. **PostgreSQL Credentials in Git History:**
   Commit `3f28487` committed raw database credentials (`USER: 'postgres'`, `PASSWORD: 'Sudhu1998'`, `PORT: 5432`) to Git.
3. **Missing Environment Variable Isolation:**
   No `.env` loader (`python-dotenv` or `django-environ`) is configured.
4. **Debug Mode Enabled:**
   `DEBUG = True` is hardcoded with Render hosts in `ALLOWED_HOSTS`.

---

## 7. Recommended Implementation Plan & Next Steps

1. **Workspace Restoration (Start of Phase 1 / Phase 2):**
   Restore the repository and intact assets from `C:\$Recycle.Bin\...\$RRX7N1R` into `C:\NEW DIVYASEVA` preserving Git history and uncommitted templates.
2. **Phase 1 (Requirements & Architecture Finalization):**
   Formally specify the domain model separating Temple Sevas and Home Poojas, User roles, City management (Mysuru & Bengaluru), Priest assignments, and the Razorpay payment lifecycle.
3. **Phase 2 (Development Foundation):**
   Fix `settings.py` (environment variables, local SQLite fallback, Asia/Kolkata timezone, clean `base.html`), configure modular apps, and verify test suite.
