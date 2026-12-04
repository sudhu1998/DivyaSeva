# DivyaSeva — Normalized Database Design & Schema Specification
**Document Version:** 2.0  
**Phase:** Phase 6 — Priest & Temple Partner Management | Confirmed Commercial Schema  
**Date:** November 21, 2026  
**Auditor / Architect:** Antigravity Engineering Team  

---

## 1. Overview and Core Database Principles

The DivyaSeva database schema is designed according to **Third Normal Form (3NF)** with strict relational referential integrity, PostgreSQL constraints, composite indexes for high-frequency queries, and explicit isolation between **Division A (Temple Sevas)** and **Division B (Home Poojas)**.

DivyaSeva is an authentic commercial devotional business owned and operated by the client's **uncle** in Mysuru and Bengaluru, Karnataka. Real customers make genuine financial transactions and devotional bookings, requiring absolute data preservation, transactional safety, and rigorous auditability.

### Core Architectural Principles:
1. **Division Isolation & The Temple-First Hierarchy:**
   $$\text{City} \longrightarrow \text{Temple} \longrightarrow \text{TempleSeva} \longrightarrow \text{TempleSevaAvailability} \longrightarrow \text{Booking}$$
   - Temple Sevas are strictly scoped to a specific Temple. Each temple has its own independently manageable list of Sevas, with independent pricing and availability. Temple A's services are never displayed as Temple B's services.
   - Home Poojas are an independent catalog that does not depend on selecting a temple.
2. **Financial Immutability (Snapshotting):**
   - Catalog price changes never mutate historical bookings. At creation time, the booking permanently snapshots `base_amount`, `extra_amount` (e.g., prasadam delivery charge), and `total_amount`.
3. **Audited Service Price Management:**
   - Every price modification made by a manager or administrator is recorded in `ServicePriceAuditLog` with timestamps, actor IDs, previous/new values, and operational reasons.
4. **Granular Multi-Dimensional Fulfillment Statuses:**
   - The platform strictly bans using a single generic "completed" flag. Operational dimensions (payment, ritual performance, video delivery, prasadam dispatch, and overall booking lifecycle) are tracked independently.
5. **Secure Booking Media & Logistics:**
   - Dedicated entities `RitualVideo` (for video proof of performance) and `PrasadamDispatch` (for tracking physical delivery of consecrated items) guarantee reliable fulfillment tracking. Media files are stored in private storage and accessed exclusively via authenticated sessions.

---

## 2. Comprehensive Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    CITY ||--o{ SERVICE_AREA : contains
    CITY ||--o{ TEMPLE : located_in
    CITY ||--o{ PRIEST : based_in
    CITY ||--o{ BOOKING : booked_in
    CITY ||--o{ SACRED_EVENT : hosts
    
    SERVICE_AREA ||--o{ TEMPLE : located_in
    SERVICE_AREA ||--o{ PRIEST_SERVICE_AREA : covers
    
    USER ||--o| CUSTOMER_PROFILE : has
    USER ||--o| PRIEST : linked_priest_user
    USER ||--o{ BOOKING : places
    USER ||--o{ OPERATIONAL_AUDIT_LOG : actions
    USER ||--o{ SERVICE_PRICE_AUDIT_LOG : audits_price
    USER ||--o{ RITUAL_VIDEO : uploads_and_delivers
    USER ||--o{ PRASADAM_DISPATCH : dispatches
    
    TEMPLE ||--o{ TEMPLE_SEVA : offers
    TEMPLE ||--o{ SACRED_EVENT : hosts
    TEMPLE ||--o{ SERVICE_PRICE_AUDIT_LOG : logs_price_change
    
    TEMPLE_SEVA ||--o{ TEMPLE_SEVA_AVAILABILITY : scheduled_on
    TEMPLE_SEVA ||--o{ TEMPLE_SEVA_BOOKING_DETAIL : ordered_as
    TEMPLE_SEVA ||--o{ SERVICE_PRICE_AUDIT_LOG : audited_by
    
    HOME_POOJA ||--o{ HOME_POOJA_BOOKING_DETAIL : ordered_as
    HOME_POOJA ||--o{ PRIEST_SUPPORTED_POOJA : performed_by
    HOME_POOJA ||--o{ SERVICE_PRICE_AUDIT_LOG : audited_by
    
    PRIEST ||--o{ PRIEST_SERVICE_AREA : serves
    PRIEST ||--o{ PRIEST_SUPPORTED_POOJA : specializes_in
    PRIEST ||--o{ PRIEST_AVAILABILITY : schedules
    PRIEST ||--o{ BOOKING_ASSIGNMENT : assigned_to
    
    BOOKING ||--o| TEMPLE_SEVA_BOOKING_DETAIL : extends_division_a
    BOOKING ||--o| HOME_POOJA_BOOKING_DETAIL : extends_division_b
    BOOKING ||--o{ DEVOTEE : includes_family
    BOOKING ||--o{ BOOKING_ASSIGNMENT : assigned_priests
    BOOKING ||--o| PAYMENT : paid_via
    BOOKING ||--o{ REFUND : refunded_via
    BOOKING ||--o{ NOTIFICATION_LOG : generates
    BOOKING ||--o| RITUAL_VIDEO : has_recording
    BOOKING ||--o| PRASADAM_DISPATCH : has_shipment
    
    PAYMENT ||--o{ REFUND : settles

    CITY {
        int id PK
        string name UK
        string code UK
        string state
        boolean is_active
    }

    TEMPLE {
        int id PK
        int city_id FK
        string name
        string deity
        string status "ACTIVE | VERIFIED | PENDING | SUSPENDED"
        boolean is_active
        boolean is_verified
    }

    TEMPLE_SEVA {
        int id PK
        int temple_id FK
        string title
        string category "ARCHANA | ABHISHEKAM | HOMAM | FESTIVAL"
        decimal base_price
        boolean is_prasad_available
        decimal prasad_extra_charge
        boolean is_active
    }

    HOME_POOJA {
        int id PK
        string title
        string category "GRIHA | SAMSKARA | FESTIVAL | SHANTI | VRATA"
        text samagri_list
        int approximate_duration_minutes
        decimal base_price
        boolean is_active
    }

    BOOKING {
        int id PK
        string reference_id UK "DSV-2026-000001"
        int customer_id FK
        string division "TEMPLE_SEVA | HOME_POOJA"
        int city_id FK
        date service_date
        time service_time
        decimal base_amount
        decimal extra_amount
        decimal total_amount
        string payment_status "PENDING | PAID | FAILED | REFUNDED"
        string fulfilment_status "CONFIRMED | ASSIGNED | COMPLETED"
        string ritual_status "PENDING | SCHEDULED | PERFORMED"
        string video_status "NOT_APPLICABLE | PENDING | DELIVERED"
        string prasadam_status "NOT_REQUESTED | REQUESTED | DISPATCHED | DELIVERED"
    }

    RITUAL_VIDEO {
        int id PK
        int booking_id FK "1-to-1"
        string video_file
        int uploaded_by_id FK
        datetime upload_timestamp
        string delivery_status "PENDING | DELIVERED | FAILED"
        datetime delivery_timestamp
        int delivered_by_id FK
    }

    PRASADAM_DISPATCH {
        int id PK
        int booking_id FK "1-to-1"
        string recipient_name
        string mobile_number
        text delivery_address
        string pincode
        string status "REQUESTED | PREPARING | PACKED | DISPATCHED | DELIVERED"
        string courier_partner
        string tracking_number
        datetime dispatched_at
        datetime delivered_at
    }

    SERVICE_PRICE_AUDIT_LOG {
        int id PK
        string service_type "TEMPLE_SEVA | HOME_POOJA"
        int service_id
        decimal old_price
        decimal new_price
        int changed_by_id FK
        datetime changed_at
        text reason_notes
    }
```

---

## 3. Table Specifications

### 3.1 Geographic and Locality Models

#### `City`
Stores operational cities (initial launch: Mysuru and Bengaluru).
- `id` (BigAutoField, PK)
- `name` (CharField(100), Unique): e.g., "Mysuru", "Bengaluru".
- `state` (CharField(100), Default='Karnataka')
- `code` (CharField(10), Unique): e.g., "MYS", "BLR".
- `is_active` (BooleanField, Default=True)
- `created_at` (DateTimeField, auto_now_add=True)

#### `ServiceArea`
Sub-localities within cities for granular priest dispatch and temple location mapping.
- `id` (BigAutoField, PK)
- `city` (ForeignKey -> City, on_delete=models.CASCADE, related_name='service_areas')
- `name` (CharField(100)): e.g., "Vijayanagar", "Kuvempunagar", "Jayanagar", "Malleshwaram".
- `pincode` (CharField(10), db_index=True)
- `is_active` (BooleanField, Default=True)
- *Constraint:* `unique_together = ('city', 'name', 'pincode')`

---

### 3.2 User and Profile Models

#### `CustomerProfile`
Extends Django's `auth.User` with contact and devotional metadata.
- `id` (BigAutoField, PK)
- `user` (OneToOneField -> User, on_delete=models.CASCADE, related_name='customer_profile')
- `phone_number` (CharField(15), Unique, db_index=True)
- `alternate_phone` (CharField(15), blank=True, null=True)
- `default_city` (ForeignKey -> City, on_delete=models.SET_NULL, null=True, blank=True)
- `default_address` (TextField, blank=True)
- `created_at` (DateTimeField, auto_now_add=True)

---

### 3.3 Temple Seva Models (Division A — Temple-First Architecture)

#### `Temple`
Represents verified partner temples where sevas are performed.
- `id` (BigAutoField, PK)
- `city` (ForeignKey -> City, on_delete=models.PROTECT, related_name='temples')
- `service_area` (ForeignKey -> ServiceArea, on_delete=models.SET_NULL, null=True, blank=True)
- `name` (CharField(200)): e.g., "Sri Chamundeshwari Temple", "Sri Nanjundeshwara Temple".
- `deity` (CharField(100)): e.g., "Goddess Chamundeshwari", "Lord Shiva".
- `address` (TextField)
- `description` (TextField, blank=True)
- `image` (FileField, upload_to='temples/', blank=True, null=True, validators=[validate_image_file])
- `contact_person` (CharField(100), blank=True)
- `contact_phone` (CharField(15), blank=True)
- `status` (CharField(30), choices=['PENDING_VERIFICATION', 'UNDER_REVIEW', 'VERIFIED', 'ACTIVE', 'SUSPENDED', 'INACTIVE'], default='PENDING_VERIFICATION', db_index=True)
- `admin_notes` (TextField, blank=True)
- `is_verified` (BooleanField, Default=False)
- `is_active` (BooleanField, Default=True)
- `created_at` (DateTimeField, auto_now_add=True)

#### `TempleSeva`
Individual sevas offered exclusively at a specific temple.
- `id` (BigAutoField, PK)
- `temple` (ForeignKey -> Temple, on_delete=models.CASCADE, related_name='sevas')
- `title` (CharField(200)): e.g., "Sahasranama Archana", "Rudrabhisheka", "Navagraha Homam".
- `category` (CharField(50), choices=['ARCHANA', 'ABHISHEKAM', 'HOMAM', 'FESTIVAL_SPECIAL', 'DAILY_SEVA'])
- `description` (TextField)
- `significance` (TextField, blank=True)
- `duration_minutes` (PositiveIntegerField, default=30)
- `base_price` (DecimalField(10, 2)): Configurable temple-specific service price.
- `is_prasad_available` (BooleanField, Default=False): Configures whether prasadam can be delivered.
- `prasad_extra_charge` (DecimalField(10, 2), Default=0.00): Configurable delivery packaging and courier fee.
- `is_active` (BooleanField, Default=True): Set to False to deactivate without deleting past bookings.
- `created_at` (DateTimeField, auto_now_add=True)

#### `TempleSevaAvailability`
Controls dates and quotas for temple sevas to prevent overselling.
- `id` (BigAutoField, PK)
- `temple_seva` (ForeignKey -> TempleSeva, on_delete=models.CASCADE, related_name='availabilities')
- `date` (DateField, db_index=True)
- `max_bookings` (PositiveIntegerField, default=50): Daily quota cap.
- `booked_count` (PositiveIntegerField, default=0): Incremented on confirmed booking or pending lock.
- `is_open` (BooleanField, Default=True)
- *Constraint:* `unique_together = ('temple_seva', 'date')`

---

### 3.4 Home Pooja & Priest Models (Division B — Independent Pooja Catalogue)

#### `HomePooja`
Independent catalog of sacred poojas performed at home by assigned priests.
- `id` (BigAutoField, PK)
- `title` (CharField(200)): e.g., "Ganapati Homa", "Griha Pravesha", "Satyanarayana Pooja", "Vastu Shanti".
- `category` (CharField(50), choices=['GRIHA', 'SAMSKARA', 'FESTIVAL', 'SHANTI_HOMA', 'VRATA'])
- `purpose` (TextField): Traditional explanation and spiritual benefits.
- `samagri_list` (TextField): Comprehensive checklist of materials required.
- `approximate_duration_minutes` (PositiveIntegerField, default=120)
- `base_price` (DecimalField(10, 2)): Configurable transparent pooja fee.
- `is_active` (BooleanField, Default=True)
- `created_at` (DateTimeField, auto_now_add=True)

#### `Priest`
Profile and credentials of participating Vedic priests.
- `id` (BigAutoField, PK)
- `user` (OneToOneField -> User, on_delete=models.SET_NULL, null=True, blank=True, related_name='priest_profile')
- `full_name` (CharField(150))
- `phone_number` (CharField(15), Unique, db_index=True)
- `email` (EmailField, blank=True)
- `experience_years` (PositiveIntegerField, default=5)
- `languages` (CharField(200), default='Kannada, Sanskrit')
- `qualifications` (TextField, blank=True)
- `religious_tradition` (CharField(100), blank=True)
- `city` (ForeignKey -> City, on_delete=models.PROTECT, null=True, blank=True, related_name='priests')
- `service_areas` (ManyToManyField -> ServiceArea, blank=True, related_name='priests')
- `supported_poojas` (ManyToManyField -> HomePooja, blank=True, related_name='supported_priests')
- `address` (TextField, blank=True)
- `photo` (FileField, upload_to='priests/', blank=True, null=True, validators=[validate_image_file])
- `status` (CharField(30), choices=['PENDING_VERIFICATION', 'UNDER_REVIEW', 'VERIFIED', 'ACTIVE', 'SUSPENDED', 'INACTIVE'], default='PENDING_VERIFICATION', db_index=True)
- `admin_notes` (TextField, blank=True)
- `is_verified` (BooleanField, Default=False)
- `is_active` (BooleanField, Default=True)
- `created_at` (DateTimeField, auto_now_add=True)

#### `PriestAvailability`
Slot-level schedule to prevent double assignments of priests.
- `id` (BigAutoField, PK)
- `priest` (ForeignKey -> Priest, on_delete=models.CASCADE, related_name='availabilities')
- `date` (DateField, db_index=True)
- `start_time` (TimeField)
- `end_time` (TimeField)
- `slot_type` (CharField(20), choices=['AVAILABLE', 'ON_LEAVE', 'BLOCKED'], default='AVAILABLE', db_index=True)
- `is_booked` (BooleanField, Default=False)
- `notes` (CharField(255), blank=True)
- *Constraint:* `unique_together = ('priest', 'date', 'start_time')`

---

### 3.5 Core Booking System & Granular Status Tracking

#### `Booking`
Master transaction record shared by both divisions.
- `id` (BigAutoField, PK)
- `reference_id` (CharField(30), Unique, db_index=True): Format `DSV-YYYY-XXXXXX`.
- `booking_id` (UUIDField, Unique, default=uuid.uuid4, editable=False)
- `customer` (ForeignKey -> User, on_delete=models.PROTECT, null=True, blank=True, related_name='bookings')
- `division` (CharField(20), choices=['TEMPLE_SEVA', 'HOME_POOJA', 'LEGACY_PACKAGE'], default='TEMPLE_SEVA', db_index=True)
- `city` (ForeignKey -> City, on_delete=models.PROTECT, null=True, blank=True, related_name='bookings')
- `full_name` (CharField(150)): Primary devotee name.
- `gotra` (CharField(100))
- `nakshatra` (CharField(100))
- `rashi` (CharField(100))
- `mobile` (CharField(15))
- `email` (EmailField)
- `address` (TextField)
- `service_date` (DateField, null=True, blank=True, db_index=True)
- `service_time` (TimeField, null=True, blank=True)
- `reservation_expires_at` (DateTimeField, null=True, blank=True, db_index=True): 15-minute slot lock.
- `base_amount` (DecimalField(10, 2), default=0.00): Snapshotted service price.
- `extra_amount` (DecimalField(10, 2), default=0.00): Snapshotted extras (e.g. prasad delivery fee).
- `amount` (DecimalField(10, 2)): Legacy compatibility total.
- `total_amount` (DecimalField(10, 2), default=0.00): Final total payable.

#### Granular Operational Status Dimensions:
- `payment_status` (CharField(20), choices=['PENDING', 'PAID', 'FAILED', 'REFUNDED'], default='PENDING', db_index=True)
- `fulfilment_status` (CharField(30), choices=['PENDING_PAYMENT', 'CONFIRMED', 'ASSIGNED', 'SCHEDULED', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED', 'EXPIRED'], default='PENDING_PAYMENT', db_index=True)
- `special_instructions` (TextField, blank=True)
- `created_at` (DateTimeField, auto_now_add=True, db_index=True)
- `updated_at` (DateTimeField, auto_now=True)

#### `TempleSevaBookingDetail`
Extension table for Division A bookings (1-to-1 with `Booking`).
- `id` (BigAutoField, PK)
- `booking` (OneToOneField -> Booking, on_delete=models.CASCADE, related_name='temple_detail')
- `temple_seva` (ForeignKey -> TempleSeva, on_delete=models.PROTECT, related_name='booking_details')
- `includes_prasad` (BooleanField, Default=False)
- `delivery_address` (TextField, blank=True)
- `primary_devotee_name` (CharField(150))
- `gotra` (CharField(100))
- `nakshatra` (CharField(100))
- `rashi` (CharField(100))

#### `HomePoojaBookingDetail`
Extension table for Division B bookings (1-to-1 with `Booking`).
- `id` (BigAutoField, PK)
- `booking` (OneToOneField -> Booking, on_delete=models.CASCADE, related_name='home_pooja_detail')
- `home_pooja` (ForeignKey -> HomePooja, on_delete=models.PROTECT, related_name='booking_details')
- `service_address` (TextField)
- `landmark` (CharField(200), blank=True)
- `pincode` (CharField(10))
- `family_head_name` (CharField(150))
- `gotra` (CharField(100))
- `nakshatra` (CharField(100))
- `rashi` (CharField(100))
- `samagri_arranged_by` (CharField(20), choices=['CUSTOMER', 'PLATFORM'], default='CUSTOMER')
- `priest_availability` (ForeignKey -> PriestAvailability, on_delete=models.SET_NULL, null=True, blank=True, related_name='home_pooja_details')

#### `Devotee` (Family Members)
Additional devotees included in the sankalpa prayers.
- `id` (BigAutoField, PK)
- `booking` (ForeignKey -> Booking, on_delete=models.CASCADE, related_name='devotees')
- `full_name` (CharField(150))
- `relationship` (CharField(50), blank=True)
- `gotra` (CharField(100))
- `nakshatra` (CharField(100))
- `rashi` (CharField(100))

#### `BookingAssignment`
Tracks priest assignments for Home Poojas.
- `id` (BigAutoField, PK)
- `booking` (ForeignKey -> Booking, on_delete=models.CASCADE, related_name='assignments')
- `priest` (ForeignKey -> Priest, on_delete=models.PROTECT, related_name='assignments')
- `assigned_by` (ForeignKey -> User, on_delete=models.SET_NULL, null=True, blank=True, related_name='priest_assignments_created')
- `status` (CharField(30), choices=['UNASSIGNED', 'ASSIGNED', 'ACCEPTED', 'SCHEDULED', 'IN_PROGRESS', 'COMPLETED', 'REJECTED', 'CANCELLED', 'REASSIGNMENT_REQUIRED'], default='ASSIGNED', db_index=True)
- `rejection_reason` (TextField, blank=True)
- `assigned_at` (DateTimeField, auto_now_add=True)
- `responded_at` (DateTimeField, null=True, blank=True)
- `completed_at` (DateTimeField, null=True, blank=True)
- `is_active` (BooleanField, default=True, db_index=True)
- `notes` (TextField, blank=True)

---

### 3.6 Media, Prasadam Logistics & Price Audit Models (Phases 6–9 Schema)

#### `RitualVideo` (Implemented in Phase 9 — Migration `0008`)
Records verified media upload and delivery tracking for performed Temple Sevas and eligible Home Poojas. Supports multiple recordings per booking (`ForeignKey`).
- `id` (BigAutoField, PK)
- `video_id` (UUIDField, unique, non-editable)
- `booking` (ForeignKey -> Booking, on_delete=models.CASCADE, related_name='ritual_videos')
- `video_file` (FileField, storage=PrivateMediaStorage, upload_to='ritual_videos/%Y/%m/', validators=[validate_video_file]): Stored strictly outside public web paths (`PRIVATE_MEDIA_ROOT`, `base_url=None`).
- `media_type` (CharField(30), choices: `FULL_RITUAL`, `SANKALPA`, `RITUAL_HIGHLIGHT`, `DARSHAN`, `BLESSINGS`)
- `title` (CharField(200)): e.g., "Sri Chamundeshwari Sahasranama Archana"
- `description` (TextField, blank=True)
- `file_size_bytes` (PositiveBigIntegerField, default=0)
- `duration_seconds` (PositiveIntegerField, default=0)
- `uploaded_by` (ForeignKey -> User, on_delete=models.SET_NULL, null=True, related_name='uploaded_ritual_videos')
- `uploaded_at` (DateTimeField, auto_now_add=True)
- `processing_status` (CharField(20), choices: `PENDING`, `PROCESSED`, `FAILED`)
- `verified_by` (ForeignKey -> User, on_delete=models.SET_NULL, null=True)
- `verified_at` (DateTimeField, null=True, blank=True)
- `is_customer_visible` (BooleanField, default=False, db_index=True)
- `delivery_status` (CharField(20), choices: `PENDING`, `DELIVERED`, `ACCESS_REVOKED`, db_index=True)
- `delivered_by` (ForeignKey -> User, on_delete=models.SET_NULL, null=True, related_name='delivered_ritual_videos')
- `delivered_at` (DateTimeField, null=True, blank=True)
- `download_count` (PositiveIntegerField, default=0)
- `last_accessed_at` (DateTimeField, null=True, blank=True)

#### `PrasadamDispatch` (Implemented in Phase 9 — Migration `0008`)
Tracks consecrated item logistics from preparation to carrier delivery. Address details are immutably snapshotted at creation.
- `id` (BigAutoField, PK)
- `booking` (OneToOneField -> Booking, on_delete=models.CASCADE, related_name='prasadam_dispatch')
- `recipient_name` (CharField(150)), `mobile_number` (CharField(15)), `delivery_address` (TextField), `city` (CharField(100)), `locality` (CharField(100)), `pincode` (CharField(10)), `landmark` (CharField(200))
- `preparation_status` (CharField(30), choices: `NOT_STARTED`, `IN_PREPARATION`, `READY_FOR_PACKING`, `PACKED`)
- `packing_status` (CharField(20), choices: `PENDING`, `PACKED`, `SEALED`)
- `dispatch_status` (CharField(25), choices: `NOT_REQUESTED`, `REQUESTED`, `PREPARING`, `PACKED`, `DISPATCHED`, `DELIVERED`, `DELIVERY_FAILED`, `RETURNED`, `CANCELLED`, db_index=True)
- `courier_partner` (CharField(50)), `tracking_reference` (CharField(100), db_index=True), `tracking_url` (URLField)
- `dispatch_date`, `expected_delivery_date`, `delivery_date` (DateField, nullable)
- `is_delivered` (BooleanField, default=False, db_index=True), `delivered_confirmed_at` (DateTimeField), `delivered_confirmed_by` (ForeignKey -> User)
- `manager_responsible` (ForeignKey -> User, on_delete=models.SET_NULL, null=True)
- `operational_notes` (TextField, blank=True)
- `created_at` (DateTimeField, auto_now_add=True)
- `updated_at` (DateTimeField, auto_now=True)

#### `ServicePriceAuditLog` (Price Modification Tracking)
Audits all price changes across Temple Sevas and Home Poojas.
- `id` (BigAutoField, PK)
- `service_type` (CharField(30), choices=[('TEMPLE_SEVA', 'Temple Seva'), ('HOME_POOJA', 'Home Pooja')], db_index=True)
- `service_id` (PositiveIntegerField, db_index=True)
- `service_title` (CharField(200))
- `temple` (ForeignKey -> Temple, on_delete=models.SET_NULL, null=True, blank=True, related_name='price_audit_logs')
- `old_price` (DecimalField(10, 2))
- `new_price` (DecimalField(10, 2))
- `changed_by` (ForeignKey -> User, on_delete=models.SET_NULL, null=True, related_name='price_changes_authored')
- `reason_notes` (TextField)
- `created_at` (DateTimeField, auto_now_add=True, db_index=True)

---

### 3.7 Payments, Refunds & Notification Logs

#### `Payment`
Detailed transaction record connected to Razorpay.
- `id` (BigAutoField, PK)
- `booking` (OneToOneField -> Booking, on_delete=models.CASCADE, related_name='payment')
- `razorpay_order_id` (CharField(100), blank=True, null=True, db_index=True)
- `razorpay_payment_id` (CharField(100), blank=True, null=True, db_index=True)
- `razorpay_signature` (CharField(255), blank=True, null=True)
- `amount` (DecimalField(10, 2))
- `currency` (CharField(5), default='INR')
- `status` (CharField(20), choices=['PENDING', 'SUCCESS', 'FAILED', 'REFUNDED'], default='PENDING', db_index=True)
- `error_code` (CharField(100), blank=True, null=True)
- `error_description` (TextField, blank=True, null=True)
- `verified_at` (DateTimeField, null=True, blank=True)
- `webhook_event_id` (CharField(100), blank=True, null=True, db_index=True)
- `payment_date` (DateTimeField, auto_now_add=True)

#### `Refund`
Manages partial or full refunds.
- `id` (BigAutoField, PK)
- `payment` (ForeignKey -> Payment, on_delete=models.PROTECT, related_name='refunds')
- `booking` (ForeignKey -> Booking, on_delete=models.PROTECT, related_name='refunds')
- `razorpay_refund_id` (CharField(100), unique=True, null=True, blank=True)
- `amount` (DecimalField(10, 2))
- `reason` (TextField)
- `status` (CharField(20), choices=['INITIATED', 'PROCESSED', 'FAILED'], default='INITIATED')
- `processed_by` (ForeignKey -> User, on_delete=models.SET_NULL, null=True)
- `created_at` (DateTimeField, auto_now_add=True)

#### `NotificationLog`
Audit record of notifications dispatched across channels.
- `id` (BigAutoField, PK)
- `booking` (ForeignKey -> Booking, on_delete=models.CASCADE, related_name='notification_logs')
- `recipient_type` (CharField(20), choices=['ADMIN', 'CUSTOMER', 'PRIEST'])
- `channel` (CharField(20), choices=['WHATSAPP', 'EMAIL', 'SMS'], default='WHATSAPP')
- `recipient_target` (CharField(100)): e.g., "+919590714597" or devotee email.
- `message_type` (CharField(50))
- `content` (TextField)
- `status` (CharField(20), choices=['QUEUED', 'SENT', 'FAILED', 'FALLBACK_LOGGED'], default='QUEUED')
- `response_payload` (TextField, blank=True)
- `created_at` (DateTimeField, auto_now_add=True)

#### `SacredEvent` (Sacred Calendar)
Administrator-verified festival and ritual dates.
- `id` (BigAutoField, PK)
- `title` (CharField(200))
- `event_date` (DateField, db_index=True)
- `tithi` (CharField(100), blank=True)
- `muhurtham_timing` (CharField(100), blank=True)
- `description` (TextField)
- `city` (ForeignKey -> City, on_delete=models.SET_NULL, null=True, blank=True)
- `temple` (ForeignKey -> Temple, on_delete=models.SET_NULL, null=True, blank=True)
- `is_verified` (BooleanField, Default=True)
- `source_verification` (CharField(200), default='Mysore Palace Panchanga')
- `created_at` (DateTimeField, auto_now_add=True)

#### `OperationalAuditLog`
Audit trail for operational events across portals.
- `id` (BigAutoField, PK)
- `actor` (ForeignKey -> User, on_delete=models.SET_NULL, null=True, blank=True)
- `action_type` (CharField(50), db_index=True)
- `entity_type` (CharField(50), db_index=True)
- `entity_id` (CharField(100), db_index=True)
- `summary` (CharField(255))
- `details` (JSONField, default=dict, blank=True)
- `created_at` (DateTimeField, auto_now_add=True, db_index=True)
