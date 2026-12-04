# DivyaSeva — API Specification & Endpoint Documentation
**Document Version:** 2.0  
**Phase:** Phase 6 — Priest & Temple Partner Management | Confirmed Commercial APIs  
**Date:** November 21, 2026  
**Auditor / Architect:** Antigravity Engineering Team  

---

## 1. Overview & General Conventions

This document specifies the internal JSON endpoints used for dynamic frontend interactions, checkout modal initialization, payment signature verification, Razorpay webhooks, priest operational portal, and manager fulfillment workflows.

DivyaSeva is an authentic commercial devotional business owned and operated by the client's **uncle** in Mysuru and Bengaluru, Karnataka. Real customers make genuine financial transactions and devotional bookings, requiring absolute data preservation, transactional safety, and rigorous auditability.

### 1.1 HTTP Headers & Security
- **Content-Type:** `application/json` (or `multipart/form-data` for media uploads).
- **CSRF Protection:** For all state-modifying requests (`POST`, `PUT`, `PATCH`, `DELETE`), client browsers must send the Django CSRF token in the `X-CSRFToken` request header (or include `csrfmiddlewaretoken` in form data).
- **Authentication:** Standard Django session cookies (`sessionid`) for browser sessions.

---

## 2. Geography & Division A (Temple-First Architecture) Endpoints

### 2.1 List Operating Cities
- **Endpoint:** `GET /api/cities/`
- **Access:** Public
- **Response:**
```json
{
  "success": true,
  "cities": [
    { "id": 1, "name": "Mysuru", "code": "MYS", "state": "Karnataka" },
    { "id": 2, "name": "Bengaluru", "code": "BLR", "state": "Karnataka" }
  ]
}
```

### 2.2 List Verified Temples in a City (Temple-First Discovery)
- **Endpoint:** `GET /api/cities/<city_id>/temples/`
- **Access:** Public
- **Description:** Returns all verified, active temples located within the specified city.
- **Response:**
```json
{
  "success": true,
  "city_id": 1,
  "city_name": "Mysuru",
  "temples": [
    {
      "id": 10,
      "name": "Sri Chamundeshwari Temple",
      "deity": "Goddess Chamundeshwari",
      "address": "Chamundi Hill, Mysuru, Karnataka 570010",
      "image_url": "/media/temples/chamundi.jpg"
    },
    {
      "id": 11,
      "name": "Sri Nanjundeshwara Temple",
      "deity": "Lord Shiva",
      "address": "Nanjangud, Mysuru District, Karnataka 571301",
      "image_url": "/media/temples/nanjundeshwara.jpg"
    }
  ]
}
```

### 2.3 List ONLY That Temple's Sevas (Strict Scoping Rule)
- **Endpoint:** `GET /api/temples/<temple_id>/sevas/`
- **Access:** Public
- **Description:** Returns only the sevas configured for the selected temple. Temple A's services are never returned for Temple B.
- **Response:**
```json
{
  "success": true,
  "temple": {
    "id": 10,
    "name": "Sri Chamundeshwari Temple",
    "city": "Mysuru"
  },
  "sevas": [
    {
      "id": 101,
      "title": "Sahasranama Archana",
      "category": "ARCHANA",
      "base_price": 251.00,
      "duration_minutes": 30,
      "is_prasad_available": true,
      "prasad_extra_charge": 50.00
    },
    {
      "id": 102,
      "title": "Rudrabhisheka",
      "category": "ABHISHEKAM",
      "base_price": 751.00,
      "duration_minutes": 60,
      "is_prasad_available": true,
      "prasad_extra_charge": 60.00
    }
  ]
}
```

### 2.4 Check Temple Seva Date Availability & Quota
- **Endpoint:** `GET /api/temple-sevas/<seva_id>/availability/?date=YYYY-MM-DD`
- **Access:** Public
- **Response (Available):**
```json
{
  "success": true,
  "temple_seva_id": 101,
  "date": "2026-12-05",
  "is_available": true,
  "max_bookings": 50,
  "booked_count": 18,
  "remaining_quota": 32,
  "base_price": 251.00,
  "is_prasad_available": true,
  "prasad_extra_charge": 50.00
}
```

### 2.5 Create Temple Seva Booking (Conditional Prasadam Address)
- **Endpoint:** `POST /api/bookings/temple-seva/`
- **Access:** Authenticated Customer
- **Request Body (When Prasadam Opted In):**
```json
{
  "temple_seva_id": 101,
  "service_date": "2026-12-05",
  "primary_devotee_name": "Sujay V",
  "gotra": "Kashyapa",
  "nakshatra": "Rohini",
  "rashi": "Vrishabha",
  "mobile": "9876543210",
  "email": "sujay@example.com",
  "includes_prasad": true,
  "recipient_name": "Sujay V",
  "delivery_address": "House No. 12, 4th Main, Kuvempunagar",
  "city_id": 1,
  "pincode": "570023",
  "family_members": [
    { "full_name": "Ananya S", "relationship": "Spouse", "gotra": "Kashyapa", "nakshatra": "Ashwini", "rashi": "Mesha" }
  ]
}
```
*Note: If `includes_prasad` is `false`, `recipient_name`, `delivery_address`, and `pincode` are omitted entirely.*

- **Response:**
```json
{
  "success": true,
  "booking": {
    "reference_id": "DSV-2026-000001",
    "total_amount": 301.00,
    "currency": "INR",
    "payment_status": "PENDING",
    "reservation_expires_at": "2026-12-05T10:15:00+05:30"
  },
  "razorpay_order": {
    "order_id": "order_MNbvcxz123456",
    "amount": 30100,
    "currency": "INR",
    "key_id": "rzp_test_YourKeyHere"
  }
}
```

---

## 3. Division B (Independent Home Pooja) Endpoints

### 3.1 List Independent Home Pooja Categories & Offerings
- **Endpoint:** `GET /api/home-poojas/`
- **Access:** Public
- **Query Params:** `?category=GRIHA` (optional)
- **Response:**
```json
{
  "success": true,
  "categories": [
    { "code": "GRIHA", "title": "Griha Pravesha / Housewarming" },
    { "code": "SAMSKARA", "title": "Samskara / Life Milestone" },
    { "code": "FESTIVAL", "title": "Festival Pooja" },
    { "code": "SHANTI_HOMA", "title": "Shanti, Homa & Dosha Nivarana" },
    { "code": "VRATA", "title": "Vrata & Sacred Observance" }
  ],
  "poojas": [
    {
      "id": 5,
      "title": "Ganapati Homa",
      "category": "SHANTI_HOMA",
      "purpose": "Removes hurdles, obstacles and ensures auspicious beginnings.",
      "approximate_duration_minutes": 150,
      "base_price": 2501.00,
      "samagri_list": "Modaka, ghee, coconuts, flowers, dry fruits, sacred wood (samidha)."
    }
  ]
}
```

### 3.2 Create Home Pooja Booking
- **Endpoint:** `POST /api/bookings/home-pooja/`
- **Access:** Authenticated Customer
- **Request Body:**
```json
{
  "home_pooja_id": 5,
  "city_id": 1,
  "service_date": "2026-12-10",
  "service_time": "08:30:00",
  "family_head_name": "Sujay V",
  "gotra": "Kashyapa",
  "nakshatra": "Rohini",
  "rashi": "Vrishabha",
  "mobile": "9876543210",
  "email": "sujay@example.com",
  "service_address": "Flat 301, Sri Krishna Residency, Vijayanagar 2nd Stage",
  "landmark": "Near Water Tank",
  "pincode": "570017",
  "samagri_arranged_by": "CUSTOMER",
  "special_instructions": "Please perform the pooja according to Smartha tradition."
}
```
- **Response:**
```json
{
  "success": true,
  "booking": {
    "reference_id": "DSV-2026-000002",
    "total_amount": 2501.00,
    "currency": "INR",
    "payment_status": "PENDING",
    "reservation_expires_at": "2026-12-10T08:45:00+05:30"
  },
  "razorpay_order": {
    "order_id": "order_QWerty987654",
    "amount": 250100,
    "currency": "INR",
    "key_id": "rzp_test_YourKeyHere"
  }
}
```

---

## 4. Manager & Price Management APIs (Audited)

### 4.1 Update Service Price with Audit Trail
- **Endpoint:** `POST /api/portal/manager/services/price-update/`
- **Access:** Authenticated Manager or Administrator
- **Request Body:**
```json
{
  "service_type": "TEMPLE_SEVA",
  "service_id": 101,
  "new_price": "301.00",
  "reason_notes": "Annual temple trust fee revision for Archana."
}
```
- **Response:**
```json
{
  "success": true,
  "message": "Service price updated and audited successfully.",
  "audit_record": {
    "id": 14,
    "service_type": "TEMPLE_SEVA",
    "service_id": 101,
    "old_price": "251.00",
    "new_price": "301.00",
    "changed_by": "manager_user",
    "timestamp": "2026-11-21T13:30:00+05:30"
  }
}
```

---

## 5. Ritual Video Management Endpoints (Phase 9 Implemented)

### 5.1 Manager Uploads Ritual Video
- **Endpoint:** `POST /portal/admin/bookings/<uuid:booking_id>/upload-video/`
- **Access:** Authenticated Manager or Administrator (`@staff_member_required`)
- **Content-Type:** `multipart/form-data`
- **Form Fields:**
  - `video_file`: Video recording file (`.mp4`, `.mov`, `.mkv`, `.webm`, `.avi`; max 500 MB; binary magic-bytes validated).
  - `title`: Recording title.
  - `media_type`: `FULL_RITUAL`, `SANKALPA`, `RITUAL_HIGHLIGHT`, `DARSHAN`, or `BLESSINGS`.
  - `description`: Optional footage description.
- **Storage:** Saved via `PrivateMediaStorage` (`PRIVATE_MEDIA_ROOT`) with `base_url=None` (never exposed publicly).

### 5.2 Verify & Deliver Video to Customer
- **Verify Endpoint:** `POST /portal/admin/videos/<int:video_id>/verify/` (`action=approve|reject`)
- **Deliver Endpoint:** `POST /portal/admin/videos/<int:video_id>/deliver/`
- **Revoke Endpoint:** `POST /portal/admin/videos/<int:video_id>/revoke/`
- **Access:** Authenticated Manager or Administrator (`@staff_member_required`)
- **Behavior:** Delivering marks `is_customer_visible=True`, `delivery_status='DELIVERED'`, writes `OperationalAuditLog`, and queues `RITUAL_VIDEO_DELIVERY` WhatsApp notification via idempotent outbox.

### 5.3 Authenticated Devotee Stream / Download Ritual Video
- **Endpoint:** `GET /media/secure/ritual-video/<int:video_id>/` (optional `?download=1&token=<signed_token>`)
- **Access:** Authenticated Devotee owner (only if `is_customer_visible=True` & `DELIVERED`), Assigned Active Priest, or Manager/Staff.
- **Security Check:** Returns HTTP 403 if requested by another user or tampered/expired token. Supports HTTP 206 Partial Content byte-range streaming and logs `VIDEO_ACCESSED` in `OperationalAuditLog`.

---

## 6. Prasadam Dispatch & Logistics Endpoints (Phase 9 Implemented)

### 6.1 Prasadam Logistics Command Directory
- **Endpoint:** `GET /portal/admin/prasadam/`
- **Access:** Authenticated Manager or Administrator (`@staff_member_required`)
- **Filters:** `status`, `courier`

### 6.2 Update Prasadam Preparation & Packaging
- **Endpoint:** `POST /portal/admin/prasadam/<int:dispatch_id>/update-preparation/`
- **Access:** Authenticated Manager or Administrator (`@staff_member_required`)
- **Lifecycle Enforcement:** `REQUESTED` -> `PREPARING` -> `PACKED` (triggers `PRASADAM_PACKED` WhatsApp notification).

### 6.3 Courier Dispatch, Tracking Update, Delivery & Exceptions
- **Dispatch / Update Tracking:** `POST /portal/admin/prasadam/<int:dispatch_id>/dispatch/`
- **Confirm Delivered:** `POST /portal/admin/prasadam/<int:dispatch_id>/mark-delivered/`
- **Record Exception:** `POST /portal/admin/prasadam/<int:dispatch_id>/record-exception/`
- **Access:** Authenticated Manager or Administrator (`@staff_member_required`)
- **Validation:** Invalid status transitions (e.g. marking `DELIVERED` prior to `DISPATCHED`, or duplicate delivery confirmation) raise `ValidationError`.

---

## 7. Razorpay Payments & Webhook Endpoints (Phase 7 Allocation)

### 7.1 Verify Checkout Modal Signature
- **Endpoint:** `POST /api/payments/verify/`
- **Access:** Authenticated Customer
- **Cryptographic Secret Used:** `RAZORPAY_KEY_SECRET`
- **Verification Formula:** `HMAC-SHA256(order_id + "|" + payment_id, RAZORPAY_KEY_SECRET) == razorpay_signature`
- **Request Body:**
```json
{
  "booking_reference": "DSV-2026-000001",
  "razorpay_order_id": "order_MNbvcxz123456",
  "razorpay_payment_id": "pay_Plmzaq987654",
  "razorpay_signature": "a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7r8s9t0u1v2w3x4y5z6"
}
```
- **Response (Success):**
```json
{
  "success": true,
  "message": "Payment verified successfully.",
  "booking_reference": "DSV-2026-000001",
  "payment_id": "pay_Plmzaq987654",
  "status": "CONFIRMED",
  "redirect_url": "/bookings/DSV-2026-000001/confirmation/"
}
```

### 7.2 Razorpay Webhook Handler (Asynchronous Source of Truth)
- **Endpoint:** `POST /api/payments/webhook/`
- **Access:** Unauthenticated (Secured via `X-Razorpay-Signature` header)
- **Cryptographic Secret Used:** `RAZORPAY_WEBHOOK_SECRET` (distinct from `RAZORPAY_KEY_SECRET`)
- **Verification Formula:** `HMAC-SHA256(request.body, RAZORPAY_WEBHOOK_SECRET) == X-Razorpay-Signature`
- **Header:** `X-Razorpay-Signature: <hmac_hex>`
- **Response:**
  - Valid Signature: HTTP 200 `{"status": "ok"}`
  - Invalid Signature: HTTP 400 `{"error": "Invalid webhook signature"}`

---

## 8. Priest Operational Endpoints (Phase 6 Implementation)

### 8.1 View Assigned Bookings
- **Endpoint:** `GET /portal/priest/` (or JSON API)
- **Access:** Authenticated Priest (`@priest_required`)
- **Response Data:** Venue address, devotee contact, date, muhurtham time, rituals, sankalpa gotra/nakshatra.

### 8.2 Accept or Reject Assignment
- **Endpoint:** `POST /portal/priest/assignment/<assignment_id>/accept/` or `/reject/`
- **Access:** Authenticated Priest
- **Form Data:** `csrfmiddlewaretoken`, `rejection_reason` (if rejecting).

### 8.3 Update Service Progress
- **Endpoint:** `POST /portal/priest/assignment/<assignment_id>/progress/`
- **Access:** Authenticated Priest
- **Form Data:** `status: IN_PROGRESS | COMPLETED`, `notes`.
