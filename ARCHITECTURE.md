# DivyaSeva — System Architecture & Security Design
**Document Version:** 2.0  
**Phase:** Phase 6 — Priest & Temple Partner Management | Confirmed Commercial Architecture  
**Date:** November 21, 2026  
**Auditor / Architect:** Antigravity Engineering Team  

---

## 1. High-Level System Architecture

DivyaSeva follows a modular, monolithic Django design pattern hosted on PostgreSQL—engineered for transactional safety, operational simplicity, high developer velocity, and rigorous commercial reliability.

DivyaSeva is an authentic commercial devotional business owned and operated by the client's **uncle** in Mysuru and Bengaluru, Karnataka. Real customers make genuine financial transactions and devotional bookings, requiring absolute data preservation, transactional safety, and rigorous auditability.

```mermaid
graph TD
    subgraph "Client Layer (Responsive Devotional Web)"
        DevoteeBrowser["Devotee Mobile / Desktop Browser"]
        ManagerBrowser["Manager Operational Portal"]
        AdminBrowser["Admin System Console"]
        PriestBrowser["Priest Schedule Interface"]
    end

    subgraph "Edge & Network Layer"
        DNS["Domain & DNS (Cloudflare / Custom Domain)"]
        HTTPS["SSL / TLS Termination (HTTPS)"]
        StaticAssets["Public Static Assets (WhiteNoise / CDN)"]
        PrivateStorage["Private Secure Media Storage (Ritual Videos)"]
    end

    subgraph "Application Layer (Django 6.1 WSGI)"
        Router["Django URL Dispatcher"]
        SecurityMW["Security, Session & CSRF Middlewares"]
        AuthRBAC["Authentication & RBAC (Admin / Manager / Priest / Devotee)"]
        
        subgraph "Modular Django Business Apps"
            CoreApp["core (Cities, ServiceAreas, Calendar)"]
            AccountsApp["accounts (User, Profiles, Roles)"]
            SevasApp["sevas (Temple-First Catalog - Division A)"]
            PoojasApp["poojas (Independent Home Poojas - Division B)"]
            BookingsApp["bookings (BookingEngine & 15-Min Reservation)"]
            LogisticsApp["logistics (Ritual Videos & Prasadam Dispatch)"]
            PaymentsApp["payments (Razorpay Dual Verification & Idempotency)"]
            NotificationsApp["notifications (WhatsApp Cloud API & Fallback Logs)"]
        end
    end

    subgraph "Persistence Layer (PostgreSQL 18+)"
        DB[("PostgreSQL: divya_sevadb\n(Connection Pooling, Row-Level Locking, Sequences)")]
    end

    subgraph "External Commercial Integrations"
        RazorpayGateway["Razorpay Payment Gateway API"]
        MetaWhatsApp["Meta WhatsApp Business Cloud API"]
        AdminPhone["Admin WhatsApp (+91 95907 14597)"]
        Couriers["Courier Tracking APIs (India Post / DTDC)"]
    end

    DevoteeBrowser --> DNS
    ManagerBrowser --> DNS
    AdminBrowser --> DNS
    PriestBrowser --> DNS
    DNS --> HTTPS
    HTTPS --> Router
    Router --> SecurityMW
    SecurityMW --> AuthRBAC
    
    AuthRBAC --> SevasApp
    AuthRBAC --> PoojasApp
    AuthRBAC --> BookingsApp
    AuthRBAC --> LogisticsApp
    
    BookingsApp --> PaymentsApp
    PaymentsApp --> RazorpayGateway
    PaymentsApp --> DB
    BookingsApp --> DB
    SevasApp --> DB
    PoojasApp --> DB
    LogisticsApp --> DB
    LogisticsApp -.-> PrivateStorage
    
    PaymentsApp -->|Verified Event| NotificationsApp
    NotificationsApp -->|Admin Alert| AdminPhone
    NotificationsApp -->|Devotee Alert| MetaWhatsApp
    LogisticsApp -.-> Couriers
```

---

## 2. Role-Based Access Control (RBAC) Architecture

The platform enforces a five-tier authorization hierarchy using Django's session authentication, custom permission decorators, and user groups:

```mermaid
graph TD
    SuperAdmin["1. Administrator (Superuser / Uncle)"]
    Manager["2. Platform Manager (Operational Staff)"]
    Priest["3. Vedic Priest (Service Provider)"]
    Devotee["4. Devotee Customer (Authenticated Devotee)"]
    Guest["5. Guest Visitor (Unauthenticated)"]

    SuperAdmin -->|Inherits & Manages| Manager
    Manager -->|Manages Workflow| Priest
    Priest -->|Serves Bookings Of| Devotee
    Devotee -->|Registers From| Guest

    subgraph "Manager Permissions"
        M1[Manage Temples & Temple Sevas]
        M2[Manage Home Poojas & Categories]
        M3[Update Service & Prasadam Prices]
        M4[Manage Availability & Quotas]
        M5[Assign Priests to Home Poojas]
        M6[Upload & Deliver Ritual Videos]
        M7[Manage Prasadam Packing & Dispatch]
        M8[View Bookings & Customer Support]
    end

    Manager --> M1
    Manager --> M2
    Manager --> M3
    Manager --> M4
    Manager --> M5
    Manager --> M6
    Manager --> M7
    Manager --> M8
```

### Authorization Rules:
1. **Ownership Isolation:** Devotees can strictly view and modify only their own bookings (`booking.customer == request.user`). Direct Object References (IDOR) to other devotees' bookings, sankalpa details, addresses, or ritual videos return HTTP 403 Forbidden.
2. **Priest Scope:** Priests are authenticated via `@priest_required` and restricted to their own assigned bookings (`assignment.priest.user == request.user`). They cannot access customer financial summaries or administrative dashboards.
3. **Manager Scope:** Operational managers access `/portal/admin/` via `@staff_member_required` or permission-specific decorators. They have authority over daily catalog, assignment, video upload, and prasadam dispatch operations.
4. **Administrator Scope:** Administrators retain superuser privileges (`is_superuser = True`) to grant or revoke manager roles, inspect financial audit logs, and configure platform secrets.

---

## 3. Two Separate Customer Divisions & Data-Flow Diagrams (DFD)

### 3.1 Division A — Temple-First Architecture Workflow

The Temple Seva customer journey enforces strict hierarchical discovery:
$$\text{City Selection} \longrightarrow \text{Temple Listing} \longrightarrow \text{Temple Selection} \longrightarrow \text{ONLY That Temple's Sevas} \longrightarrow \text{Booking}$$

```mermaid
sequenceDiagram
    autonumber
    actor Devotee as Devotee Customer
    participant Web as Web Frontend
    participant SevaEngine as Sevas Service
    participant BookingEngine as Booking Service
    participant Razorpay as Razorpay API
    participant DB as PostgreSQL

    Devotee->>Web: 1. Select City (Mysuru / Bengaluru)
    Web->>SevaEngine: Query Active Temples in Selected City
    SevaEngine-->>Web: Display Temple Cards (Chamundeshwari, etc.)
    Devotee->>Web: 2. Click Specific Temple
    Web->>SevaEngine: Query Sevas Filtered by temple_id
    SevaEngine-->>Web: Display ONLY That Temple's Sevas & Prices
    Devotee->>Web: 3. Select Seva (e.g. Sahasranama Archana)
    Devotee->>Web: 4. Select Date & Devotee Sankalpa Details
    alt Prasadam Opt-In
        Devotee->>Web: Opts In for Prasadam -> Enters Full Delivery Address
    else Prasadam Opt-Out
        Devotee->>Web: Skips Prasadam -> No Address Requested
    end
    Web->>BookingEngine: 5. Submit Booking Request
    BookingEngine->>DB: Begin Transaction: Acquire Temple Quota Lock
    BookingEngine->>DB: Snapshot base_amount, extra_amount, total_amount
    BookingEngine->>DB: Create Booking (DSV-REF, Status: PENDING, 15-Min Reservation)
    BookingEngine->>Razorpay: Create Order (orders.create)
    Razorpay-->>BookingEngine: Return order_id
    BookingEngine-->>Web: Return Checkout Modal Configuration
    Devotee->>Razorpay: Complete Payment in Modal
    Razorpay-->>Web: Return payment_id, order_id, signature
    Web->>BookingEngine: POST /api/payments/verify/
    BookingEngine->>BookingEngine: Verify HMAC-SHA256 Signature
    BookingEngine->>DB: Update Status: CONFIRMED, Confirm Quota Lock
    BookingEngine-->>Devotee: Display Confirmation & Reference ID
```

### 3.2 Division B — Independent Home Pooja Workflow

Home Poojas are completely independent of temples:
$$\text{Home Poojas Division} \longrightarrow \text{Browse Categories} \longrightarrow \text{Select Pooja} \longrightarrow \text{Date & Time Slot} \longrightarrow \text{Address & Sankalpa} \longrightarrow \text{Booking}$$

```mermaid
sequenceDiagram
    autonumber
    actor Devotee as Devotee Customer
    participant Web as Web Frontend
    participant PoojaEngine as Poojas Service
    participant BookingEngine as Booking Service
    actor Manager as DivyaSeva Manager
    actor Priest as Assigned Vedic Priest

    Devotee->>Web: 1. Browse Home Pooja Categories (Griha, Samskara, etc.)
    Web->>PoojaEngine: Query Active Home Poojas & Durations
    PoojaEngine-->>Web: Return Catalog with Samagri Checklist & Price
    Devotee->>Web: 2. Select Pooja (e.g. Ganapati Homa)
    Devotee->>Web: 3. Select City, Service Date & Muhurtham Time Window
    Devotee->>Web: 4. Enter Complete Residential Address, Landmark & Pincode
    Devotee->>Web: 5. Enter Family Head Sankalpa & Devotee Names
    Devotee->>Web: 6. Complete Payment via Razorpay
    Web->>BookingEngine: Verify Payment -> Status: CONFIRMED
    BookingEngine->>Manager: Alert Manager: New Home Pooja Awaiting Assignment
    Manager->>PoojaEngine: Query Verified Priests Covering Devotee's Area
    Manager->>BookingEngine: Assign Qualified Priest (Status: ASSIGNED)
    BookingEngine->>Priest: Send Assignment Notification (Venue Address, Date, Time)
    Priest->>BookingEngine: Accept Assignment (Status: SCHEDULED)
    Priest->>Devotee: Conduct Sacred Ceremony at Venue (Status: IN_PROGRESS)
    Priest->>BookingEngine: Mark Ritual Concluded (Status: COMPLETED)
```

---

## 4. Ritual Video Delivery & Logistics Architecture

### 4.1 Ritual Video Security & Delivery Pipeline (Phase 9 Implementation)
DivyaSeva guarantees verifiable video proof of performed Temple Sevas:

```mermaid
graph LR
    Temple[Partner Temple] -->|Records Video| Manager[DivyaSeva Manager]
    Manager -->|Uploads via Portal| DjangoBackend[DivyaSeva App Server]
    DjangoBackend -->|Saves File| PrivateStore[(Private Media Storage\nNo Public HTTP Access)]
    DjangoBackend -->|Creates Record| DB[(PostgreSQL: RitualVideo)]
    Manager -->|Triggers Delivery| Notification[WhatsApp / Portal Alert]
    Devotee[Authenticated Devotee] -->|Requests Video Stream| AuthEndpoint["GET /api/bookings/{id}/video/stream/"]
    AuthEndpoint -->|Verifies Ownership| StreamingService[Authenticated Streaming Proxy]
    StreamingService -->|Streams Bytes| Devotee
```

#### Security Directives for Ritual Videos:
1. **Private Media Root:** Videos are uploaded to `settings.PRIVATE_MEDIA_ROOT` outside the public web root. Direct file URLs (e.g. `media/videos/...`) are strictly blocked by web server configuration.
2. **Authenticated Streaming Proxy:** Video files are streamed to client browsers only via authenticated Django views that explicitly verify `booking.customer == request.user` or `request.user.is_staff`.
3. **Delivery Audit Trail:** The system records `uploaded_by`, `upload_timestamp`, `delivery_status` (`PENDING_DELIVERY`, `DELIVERED`), `delivery_timestamp`, and `delivered_by`.
4. **Truthfulness Guarantee:** The system never marks a video as available or delivered until the manager has uploaded the verified file.

---

### 4.2 Prasadam Logistics Architecture (Phase 9 Implementation)
Prasadam logistics are managed through an explicit state machine:

```mermaid
stateDiagram-v2
    [*] --> NOT_REQUESTED: Devotee does not choose Prasadam
    [*] --> REQUESTED: Devotee opts in during Seva booking
    REQUESTED --> PREPARING: Temple prepares consecrated items
    PREPARING --> PACKED: DivyaSeva packs in protective sacred kit
    PACKED --> DISPATCHED: Handed to Courier (India Post / DTDC)
    DISPATCHED --> DELIVERED: Verified carrier delivery confirmation
    DISPATCHED --> FAILED_DELIVERY: Incorrect address / consignee absent
    FAILED_DELIVERY --> RETURNED: Returned to DivyaSeva office
```

- **Address Isolation:** Address fields are requested only when prasadam is selected.
- **Shipment Snapshotting:** Tracking details (courier partner, tracking number, dispatch date) are captured in `PrasadamDispatch`.
- **Status Truthfulness:** No shipment is marked `DELIVERED` without verified courier delivery confirmation.

---

## 5. Price Auditability & Immutability Architecture

```mermaid
graph TD
    ManagerUI[Manager / Admin Portal] -->|Updates Price| PriceService[Price Management Service]
    PriceService -->|1. Record Change| AuditLog[(ServicePriceAuditLog)]
    PriceService -->|2. Update Catalog| CatalogDB[(TempleSeva / HomePooja)]
    
    CustomerBooking[Customer Places Booking] -->|Snapshots Current Price| BookingTable[(Booking Record)]
    
    subgraph "Audit Log Fields"
        A1[service_type: TEMPLE_SEVA / HOME_POOJA]
        A2[service_id: Primary Key]
        A3[old_price & new_price]
        A4[changed_by: User ID]
        A5[created_at: Timestamp]
        A6[reason_notes: Business Justification]
    end
    
    subgraph "Historical Booking Invariant"
        B1[base_amount: Snapshotted at Booking Creation]
        B2[extra_amount: Snapshotted at Booking Creation]
        B3[total_amount: Snapshotted at Booking Creation]
    end
    
    AuditLog --- A1
    BookingTable --- B1
```

- **Zero Retroactive Price Mutation:** Changes in catalog prices alter only future bookings. Past bookings remain immutable.
- **Full Traceability:** Every price change is associated with the authenticated actor who authorized it.

---

## 6. Phased Development Allocation & Acceptance Criteria

- **Phase 6 (Current):** Manager and administrator role permissions, temple partner and priest partner management, temple-specific service administration, home pooja management, priest availability and assignment, operational data model review.
- **Phase 7:** Razorpay payment integration, dual independent signature verification, idempotent webhooks, and 15-minute temporary reservation lock.
- **Phase 8:** WhatsApp Business Cloud API integration, notifications, and customer communication.
- **Phase 9:** Manager operational dashboard, secure ritual video upload and delivery tracking, prasadam preparation and dispatch management, customer support and fulfillment monitoring.
