# DivyaSeva — Software Requirements Specification (SRS)
**Document Version:** 2.0  
**Phase:** Phase 6 — Priest & Temple Partner Management | Confirmed Commercial Business Requirements  
**Date:** November 21, 2026  
**Auditor / Architect:** Antigravity Engineering Team  

---

## 1. Introduction

### 1.1 Purpose & Commercial Business Ownership
This Software Requirements Specification (SRS) establishes the definitive business, functional, and operational requirements for **DivyaSeva**—an authentic commercial devotional services platform founded, owned, and operated by the client's **uncle**. 

DivyaSeva is a genuine commercial business operating in Karnataka, India, connecting devotees with authentic temple-based religious sevas and qualified Vedic priests for home poojas. It is not a demonstration, academic, or mock project. Real customers make genuine financial transactions and bookings, requiring the highest standards of data integrity, relational constraints, financial snapshotting, access security, and operational auditability.

### 1.2 Scope of the Platform & Two Separate Customer Divisions
The platform is organized into two completely separate customer divisions with distinct catalogues, journeys, and fulfillment mechanisms:

1. **Division A — Temple Sevas (Temple-First Catalogue):** Sacred religious rituals performed inside authorized, verified partner temples on behalf of devotees (e.g., Archana, Abhishekam, Homam, Festival Sevas) with optional consecrated prasadam delivery and ritual video delivery.
2. **Division B — Home Poojas (Independent Pooja Catalogue):** Solemn Vedic poojas conducted at the devotee's private residence or venue by qualified, verified priests dispatched by DivyaSeva.

Under no circumstances are their catalogues or booking workflows combined.

### 1.3 Target Geographical Coverage
- **Initial Launch Operating Cities:**
  - **Mysuru, Karnataka, India**
  - **Bengaluru, Karnataka, India**
- **Future Expansion:** Tier-2 and Tier-3 cultural centres across Karnataka (e.g., Udupi, Sringeri, Kukke Subramanya) and neighboring states.

---

## 2. User Roles and Permission Matrix

The platform implements strict Role-Based Access Control (RBAC) across five user tiers:

```mermaid
graph TD
    User([Platform User])
    User -->|Unauthenticated| Guest[Guest Visitor]
    User -->|Registered & Logged In| Devotee[Customer / Devotee]
    User -->|Verified Priest Account| PriestRole[Priest / Service Provider]
    User -->|Operational Manager Account| ManagerRole[Platform Manager]
    User -->|Superuser / Administrative Staff| AdminRole[Platform Administrator]

    Guest --> Browse[Browse Services, Temples & Sacred Calendar]
    Devotee --> Book[Book Sevas & Poojas]
    Devotee --> Pay[Complete Razorpay Payments]
    Devotee --> Track[Track Own Bookings & Watch Ritual Videos]
    
    PriestRole --> AssignedBookings[View Assigned Home Poojas]
    PriestRole --> AcceptReject[Accept / Reject Assignments]
    PriestRole --> UpdateStatus[Update Fulfilment: In Progress / Completed]

    ManagerRole --> TempleOps[Manage Temples & Temple-Specific Sevas]
    ManagerRole --> PoojaOps[Manage Home Poojas & Categories]
    ManagerRole --> PricingOps[Configure Service & Prasadam Pricing with Audit]
    ManagerRole --> VideoOps[Upload & Deliver Ritual Videos]
    ManagerRole --> PrasadamOps[Manage Prasadam Preparation & Dispatch]
    ManagerRole --> BookingFulfillment[Monitor Customer Bookings & Support]

    AdminRole --> ManagerRole
    AdminRole --> UserRoleMgmt[Grant / Revoke Manager & Priest Roles]
    AdminRole --> FinancialAudit[Monitor Transactions, Reconcile & Refund]
    AdminRole --> SystemConfig[Configure Secrets, Gateways & System Parameters]
```

### 2.1 Role Definitions & Authority Matrix

| Role | Access Rights | Operational Boundaries |
| :--- | :--- | :--- |
| **Guest** | Read-only access to public pages (Home, Sevas catalog, Poojas catalog, Sacred Calendar, About, Contact, Policies). | Cannot create bookings or view personal dashboards. Prompted to register or login at booking checkout. |
| **Customer / Devotee** | Authenticated user access. Can manage personal profile, book Temple Sevas and Home Poojas, submit devotee sankalpa details, initiate Razorpay payments, view personal booking history, stream/download uploaded ritual videos, and track prasadam dispatch. | Strictly restricted to own booking records (`booking.customer == request.user`). Cannot access other devotees' information, videos, addresses, or any administrative portal. |
| **Priest / Service Provider** | Restricted operational portal (`/portal/priest/`). Can view assigned Home Pooja bookings (venue address, date, muhurtham time, rituals, family details), accept or decline assignments within SLA, manage availability/leave calendar, and update service progress. | Cannot view payment gateway credentials, administrative reports, temple seva management, or unassigned devotee bookings. |
| **Manager** | Dedicated operational authority (`/portal/admin/` or manager dashboard). Can add/edit temples, manage temple-specific sevas, manage home poojas and categories, configure service prices with audit logging, configure prasadam options and delivery pricing, manage availability quotas, assign priests, upload and deliver ritual videos, manage prasadam packing and dispatch, and update granular fulfillment statuses. | Cannot alter superuser credentials, revoke administrative access, or bypass cryptographic payment logs. |
| **Administrator** | Full business operational authority (Superuser / Business Owner). Full managerial powers plus user role assignment/revocation, financial auditing, payment gateway reconciliation, refund issuance, system configuration, and automated WhatsApp alert oversight. | Comprehensive audit-logged access. |

---

## 3. Division A — Temple Sevas Specification (Temple-First Architecture)

### 3.1 Business Concept & Journey
Temple Sevas are rituals performed at verified, affiliated Hindu temples by temple authorities or resident priests on behalf of the devotee. Devotees may participate in person or remotely (sankalpa performed in devotee's name, nakshatra, gotra, and rashi).

#### Mandatory Temple-First Customer Journey:
1. **City Selection:** Customer selects **Mysuru** or **Bengaluru**.
2. **Temple Listing:** Website displays the list of verified, active temples in that chosen city.
3. **Temple Selection:** Customer selects a specific temple (e.g., *Sri Chamundeshwari Temple*).
4. **Temple-Specific Sevas:** Website displays **ONLY** the Temple Sevas configured and offered by that particular temple.
5. **Seva Selection:** Customer selects a specific Seva (e.g., *Sahasranama Archana*, *Rudrabhisheka*, *Navagraha Homam*).
6. **Seva Details:** Customer views spiritual significance, description, duration, price, available calendar dates, daily quota remaining, and applicable prasadam options.
7. **Devotee Details & Booking:** Customer completes sankalpa details and books the service.

```mermaid
graph LR
    City[1. Select City: Mysuru / Bengaluru] --> Temple[2. Select Verified Temple]
    Temple --> TempleSevas[3. View ONLY That Temple's Sevas]
    TempleSevas --> SevaDetail[4. View Seva Details, Quota & Options]
    SevaDetail --> DevoteeInfo[5. Devotee Info & Optional Prasadam Address]
    DevoteeInfo --> BookingEngine[6. 15-Min Reservation Lock & Payment]
```

### 3.2 Relational Data Hierarchy & Scoping Rules
$$\text{City} \longrightarrow \text{Temple} \longrightarrow \text{TempleSeva} \longrightarrow \text{TempleSevaAvailability} \longrightarrow \text{Booking}$$

1. **Independent Seva Catalogs:** Each temple has its own independently manageable catalog of Sevas. Temple A's services are never displayed under Temple B.
2. **Autonomous Pricing:** The manager can configure distinct prices for the same ritual name at different temples (e.g., Archana at Temple A may be ₹251, while at Temple B it is ₹501).
3. **Selective Ritual Availability:** The manager can add a Seva to one temple without automatically adding it to any other temple.
4. **Safe Deactivation Without Data Loss:** A manager can deactivate a Seva (`is_active = False`) to remove it from future customer bookings while preserving all historical bookings and audit records intact.

### 3.3 Daily Quotas & Anti-Overbooking Engine
- Daily quota caps (e.g., maximum 50 Archanas per day) prevent temple overcrowding and operational failure.
- When a booking is submitted, a 15-minute temporary reservation lock decrements available quota.
- If payment succeeds, quota consumption is confirmed.
- If payment fails or expires, the quota is automatically released back to the temple pool.

---

## 4. Division B — Home Poojas Specification (Independent Pooja Catalogue)

### 4.1 Business Concept & Journey
Home Poojas are solemn ceremonies conducted at the devotee's residence, apartment, office, or event venue by a verified, qualified Vedic priest assigned by DivyaSeva.

#### Mandatory Independent Customer Journey:
1. **Access Home Poojas:** Customer selects the Home Poojas division from the primary navigation.
2. **Category Browsing:** Website displays independent Home Pooja categories:
   - *Griha Pravesha / Housewarming*
   - *Satyanarayana Pooja*
   - *Ganapati Pooja & Homa*
   - *Lakshmi Pooja & Vrata*
   - *Navagraha Pooja & Shanti*
   - *Vastu Shanti*
   - *Other Manager-Configured Poojas*
3. **Pooja Selection:** Customer selects a specific pooja.
4. **Pooja Details:** Customer views spiritual purpose, traditional significance, estimated duration, comprehensive samagri checklist, samagri mode (devotee prepares vs platform kit), and fixed transparent price.
5. **Location & Schedule:** Customer selects operating city, date, and preferred muhurtham time slot.
6. **Address & Devotee Info:** Customer enters complete residential address, landmark, pincode, and family sankalpa details.
7. **Booking:** Customer confirms reservation and proceeds to payment.

**Critical Rule:** Home Poojas do **NOT** depend on selecting a temple. The manager independently manages categories, rituals, duration, samagri checklists, and pricing.

---

## 5. Dedicated Manager Role and Price Management

### 5.1 Manager Responsibilities & Capabilities
The dedicated `Manager` role possesses operational capabilities to oversee daily business execution without needing developer intervention:
- **Temple Administration:** Add, edit, activate, or deactivate partner temples.
- **Temple-Specific Sevas:** Create, edit, and schedule sevas for individual temples; configure daily availability caps.
- **Home Pooja Management:** Create and update home pooja offerings, categories, durations, and samagri requirements.
- **Price Management:** Set and adjust catalog prices for temple sevas, home poojas, and optional prasadam delivery fees.
- **Operational Oversight:** View all devotee bookings across Mysuru and Bengaluru; monitor ritual fulfillment.
- **Ritual Video Operations:** Upload performed ritual videos and deliver them to devotees.
- **Prasadam Dispatch Operations:** Manage preparation, packaging, courier dispatch, tracking references, and delivery confirmations.
- **Customer Support:** Access devotee contact numbers and addresses for logistics and coordination.

### 5.2 Price Change Auditability & Historical Immutability
1. **Price Change Audit Log (`ServicePriceAuditLog`):** Every price modification must record:
   - Target Service (`TEMPLE_SEVA` or `HOME_POOJA`) and Service ID.
   - Previous base price and new base price.
   - Identity of the Manager or Administrator who made the change.
   - Exact timestamp of modification.
   - Operational reason / business notes.
2. **Historical Immutability (Snapshotting):** Every booking takes a permanent financial snapshot at creation:
   - `Booking.base_amount`
   - `Booking.extra_amount` (e.g., prasadam delivery charge)
   - `Booking.total_amount`
   Future price changes in the catalog will **never** alter historical bookings.
3. **Public Client Protection:** Public users and browser clients have zero ability to set or modify service prices. Client-submitted prices are rejected; all amounts are computed strictly server-side.

---

## 6. Temple Seva Video Delivery Workflow

A core value proposition of DivyaSeva's commercial offering is verifiable ritual performance proof for remote devotees:

```mermaid
sequenceDiagram
    autonumber
    actor Customer as Devotee
    participant Platform as DivyaSeva Platform
    actor Temple as Partner Temple
    actor Manager as DivyaSeva Manager

    Customer->>Platform: Books Temple Seva (e.g., Archana) & Completes Payment
    Platform->>Temple: Temple Receives Seva Schedule & Devotee Sankalpa
    Temple->>Temple: Temple Performs Ritual in Devotee's Name
    Temple->>Temple: High-Quality Ritual Video is Recorded
    Temple->>Manager: Recording Delivered to DivyaSeva Manager
    Manager->>Platform: Uploads Video to Specific Booking (DSV-REF)
    Platform->>Platform: Stores Video in Secure Private Storage
    Manager->>Platform: Marks Video Delivered & Sends Notification to Devotee
    Customer->>Platform: Streams / Downloads Ritual Video via Authenticated Session
```

### 6.1 Operational Rules for Video Delivery:
1. **Booking Media Linkage:** Every ritual video is linked directly to a verified `Booking` record via `RitualVideo`.
2. **Security & Privacy:** Ritual videos must **never** be stored in unrestricted, publicly indexed web directories or served via predictable, public URLs. Media is stored in secure storage and accessed exclusively via authenticated customer session streaming endpoints with ownership verification (`booking.customer == request.user`).
3. **Delivery Tracking:** The system records:
   - `upload_timestamp` and `uploaded_by` (Manager ID).
   - `delivery_status`: `PENDING_DELIVERY`, `DELIVERED`, `FAILED`.
   - `delivery_timestamp` and `delivered_by`.
4. **No Premature Claims:** The platform never claims a video exists or is available until the manager has completed the upload.
5. **Home Pooja Video Scope:** For Home Poojas, video records are permitted only where the business explicitly contracts and records a video; they are not mandatory for home visits where devotees are physically present.

---

## 7. Prasadam Delivery Workflow

Prasadam delivery is an optional, configurable service available on select Temple Sevas:

```mermaid
stateDiagram-v2
    [*] --> NOT_REQUESTED: Devotee opts out of Prasadam
    [*] --> REQUESTED: Devotee opts in during Seva Booking
    REQUESTED --> PREPARING: Temple consecrates & packages sacred prasadam
    PREPARING --> PACKED: DivyaSeva packaging with protective seal
    PACKED --> DISPATCHED: Handed to Courier / Dispatch Provider
    DISPATCHED --> DELIVERED: Recipient receives prasadam
    DISPATCHED --> FAILED_DELIVERY: Incomplete address / recipient unreachable
    FAILED_DELIVERY --> RETURNED: Returned to DivyaSeva office
```

### 7.1 Address Collection Rules:
- **Conditional Collection:** Prasadam delivery recipient details and address are collected **ONLY** if the customer selects the prasadam option. If prasadam is not opted, no delivery address is requested or stored.
- **Required Fields When Opted:**
  - Recipient Full Name.
  - Recipient Mobile Number.
  - Complete Street Address, House/Flat No, Landmark.
  - Locality, City, and 6-digit Pincode.
- **Address Snapshotting:** Address details are snapshotted onto the booking record at checkout to ensure subsequent profile address edits do not corrupt in-flight shipments.

### 7.2 Dispatch Tracking & Manager Fulfillment:
- Dedicated model `PrasadamDispatch` tracks the logistics lifecycle.
- Manager records:
  - Courier Partner / Logistics Provider (e.g., *India Post Speed Post*, *DTDC*, *Professional Couriers*, *In-House Runner*).
  - Courier Tracking / Consignment Number.
  - Dispatch Date and Time.
  - Delivery Status: `NOT_REQUESTED`, `REQUESTED`, `PREPARING`, `PACKED`, `DISPATCHED`, `DELIVERED`, `FAILED_DELIVERY`, `RETURNED`.
  - Delivery Confirmation Timestamp and Notes.
- Shipments are never marked `DELIVERED` without verified carrier delivery confirmation.

---

## 8. Granular Administrative Business Control

To ensure professional operational clarity, the platform strictly prohibits using a single generic "completed" status flag. Management must be able to view and filter bookings across distinct operational dimensions:

| Dimension | Possible States | Meaning |
| :--- | :--- | :--- |
| **Service Division** | `TEMPLE_SEVA`, `HOME_POOJA` | Business division classification. |
| **Payment Status** | `PENDING`, `PAID`, `FAILED`, `REFUNDED` | Verified gateway financial status. |
| **Ritual Performance** | `PENDING_PERFORMANCE`, `SCHEDULED`, `PERFORMED`, `CANNOT_PERFORM` | Physical completion of religious ritual at temple or home. |
| **Video Availability** | `NOT_APPLICABLE`, `PENDING_RECORDING`, `RECORDED`, `UPLOADED` | Presence of verified media in secure storage. |
| **Video Delivery** | `NOT_APPLICABLE`, `PENDING_DELIVERY`, `DELIVERED`, `DELIVERY_FAILED` | Transmission of video access to the devotee. |
| **Prasadam Request** | `NOT_REQUESTED`, `REQUESTED` | Whether devotee paid and opted for consecrated prasadam. |
| **Prasadam Dispatch** | `NOT_REQUESTED`, `REQUESTED`, `PREPARING`, `PACKED`, `DISPATCHED`, `DELIVERED`, `FAILED_DELIVERY`, `RETURNED` | Physical logistics lifecycle of consecrated items. |
| **Fulfilment Status** | `PENDING_PAYMENT`, `CONFIRMED`, `ASSIGNED`, `SCHEDULED`, `IN_PROGRESS`, `COMPLETED`, `CANCELLED`, `EXPIRED` | High-level customer-facing booking lifecycle. |

---

## 9. Payment and Communication Integrations

### 9.1 Razorpay Payment Gateway (Phase 7 Allocation)
- Safe development and test sandbox configuration initially; live merchant credentials configured upon verified business onboarding.
- Strict cryptographic separation:
  - **Checkout Modal Verification:** Synchronous client-callback verification using `RAZORPAY_KEY_SECRET` and `f"{order_id}|{payment_id}"`.
  - **Webhook Verification:** Asynchronous server-to-server webhook verification using `RAZORPAY_WEBHOOK_SECRET` and raw request bytes (`request.body`).
- Strictly idempotent transaction settlement; no booking confirmed on frontend redirect alone.
- 15-minute temporary reservation lock with automated cleanup of abandoned checkouts.

### 9.2 WhatsApp & Customer Communication (Phase 8 Allocation)
- Official Meta WhatsApp Business Cloud API integration.
- Immediate automated booking alert to business management:
  - **Business Management Target:** `+91 95907 14597` (configurable in `.env`).
- Devotee notifications: Booking confirmation, priest assignment details, video delivery notice, prasadam dispatch tracking.
- Database fallback logging (`NotificationLog`) with manual "Copy WhatsApp Message" button for zero-loss operational continuity.
- Public customer support telephone number configurable via environment settings (`DIVYASEVA_CONTACT_PHONE = +91 95907 14597`).

---

## 10. Development Phase Allocation Roadmap

The commercial platform development is structured into clear, milestone-driven phases:

```mermaid
timeline
    title DivyaSeva Commercial Development Roadmap
    Phase 0 to 5 : Foundation & Audit : PostgreSQL Strategy : Data Architecture : Devotee Website : Customer Booking Engine
    Phase 6 : Role & Permissions : Temple & Priest Portals : Temple-First Catalog : Independent Pooja Engine : Operational Data Models
    Phase 7 : Razorpay Integration : Dual Signature Verification : Idempotent Webhooks : 15-Min Reservation Engine
    Phase 8 (Current) : WhatsApp Cloud API : Admin Alerts (+91 95907 14597) : Devotee WhatsApp Alerts : Notification Fallback Logs
    Phase 9 : Manager Operations Dashboard : Secure Ritual Video Upload : Prasadam Dispatch Tracking : Fulfillment & Support Monitoring
```

- **Phase 6 (Current):** Manager and administrator role permissions, temple partner & priest management, temple-specific service administration, home pooja management, priest availability & assignment, operational data model review.
- **Phase 7:** Razorpay payment integration and verified payment lifecycle.
- **Phase 8:** WhatsApp Business Cloud API integration, notifications, and customer communication.
- **Phase 9:** Manager operational dashboard, secure ritual video upload and delivery tracking, prasadam preparation & dispatch management, customer support & fulfillment monitoring.

---

## 11. Final Acceptance Criteria

The final commercial application must verifiably satisfy each of the following twelve criteria:

1. **City-Based Temple Listing:** Selecting a city (Mysuru or Bengaluru) displays only the temples operating within that city.
2. **Temple-First Sevas Isolation:** Selecting a temple displays **ONLY** that specific temple's Sevas; services never leak across temples.
3. **Independent Temple Configuration:** A manager can add Archana (or any ritual) to one temple without it automatically being added to other temples.
4. **Autonomous Temple Pricing:** A manager can configure different prices for the same ritual at different temples.
5. **Independent Home Pooja Catalog:** Home Poojas have their own independent categories and offerings completely separated from temples.
6. **Audited Price Modifications:** A manager can update service prices with complete audit logging without mutating historical booking price snapshots.
7. **Accurate Video Upload:** A manager can upload a ritual video securely linked to the correct booking reference.
8. **Video Delivery Recording:** Ritual video delivery status, delivery timestamp, and delivering manager are permanently logged.
9. **Conditional Prasadam Address:** Devotee delivery address is collected **ONLY** when prasadam is explicitly requested and supported.
10. **Prasadam Dispatch Tracking:** A manager can record and track the full prasadam dispatch lifecycle with courier details and tracking references.
11. **Strict Customer Data Isolation:** Devotees cannot access other devotees' bookings, sankalpa details, addresses, or ritual videos.
12. **Complete Financial & Fulfillment Preservation:** All historical financial transactions, audit logs, and fulfillment transitions are permanently preserved in PostgreSQL.
