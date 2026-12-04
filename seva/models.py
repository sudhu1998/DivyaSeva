"""
DivyaSeva — Normalized Database Models (Phase 3).
Commercial devotional services platform data architecture.
Strictly maps to DATABASE_DESIGN.md with PostgreSQL referential integrity.
"""

from django.db import models
from django.conf import settings
from django.utils import timezone
from django.core.exceptions import ValidationError
import uuid

from .validators import validate_image_file, validate_video_file
from .storage import private_storage


# ==============================================================================
# 1. GEOGRAPHIC & SERVICE LOCALITY MODELS
# ==============================================================================

class City(models.Model):
    """Stores operational cities (Initial Launch: Mysuru and Bengaluru)."""
    name = models.CharField(max_length=100, unique=True)
    state = models.CharField(max_length=100, default="Karnataka")
    code = models.CharField(max_length=10, unique=True)  # e.g., 'MYS', 'BLR'
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "City"
        verbose_name_plural = "Cities"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.code})"


class ServiceArea(models.Model):
    """Sub-localities within cities for granular priest assignment and temples."""
    city = models.ForeignKey(
        City,
        on_delete=models.CASCADE,
        related_name="service_areas"
    )
    name = models.CharField(max_length=100)  # e.g., 'Vijayanagar', 'Kuvempunagar'
    pincode = models.CharField(max_length=10, db_index=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Service Area"
        verbose_name_plural = "Service Areas"
        unique_together = ("city", "name", "pincode")
        ordering = ["city", "name"]

    def __str__(self):
        return f"{self.name}, {self.city.name} - {self.pincode}"


# ==============================================================================
# 2. USER PROFILE & DEVOTEE METADATA
# ==============================================================================

class CustomerProfile(models.Model):
    """Customer profile linked to Django auth.User for devotee accounts."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="customer_profile"
    )
    phone_number = models.CharField(max_length=15, unique=True, null=True, blank=True, db_index=True)
    alternate_phone = models.CharField(max_length=15, blank=True, null=True)
    default_city = models.ForeignKey(
        City,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="devotees"
    )
    default_address = models.TextField(blank=True)
    whatsapp_opt_in = models.BooleanField(
        default=True,
        help_text="Devotee consent for transactional booking and payment updates via WhatsApp"
    )
    whatsapp_opt_in_at = models.DateTimeField(null=True, blank=True)
    email_opt_in = models.BooleanField(
        default=True,
        help_text="Devotee consent for transactional emails"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        # Convert empty strings to NULL so PostgreSQL UNIQUE allows multiple profiles pending phone verification
        if self.phone_number is not None:
            cleaned = str(self.phone_number).strip()
            self.phone_number = cleaned if cleaned else None
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.phone_number or 'No Phone'})"


# ==============================================================================
# 3. DIVISION A — TEMPLE SEVA MODELS
# ==============================================================================

class Temple(models.Model):
    """Verified partner temples offering religious sevas."""
    PARTNERSHIP_STATUS_CHOICES = [
        ("PENDING_VERIFICATION", "Pending Verification"),
        ("UNDER_REVIEW", "Under Review"),
        ("VERIFIED", "Verified"),
        ("ACTIVE", "Active"),
        ("SUSPENDED", "Suspended"),
        ("INACTIVE", "Inactive"),
    ]

    city = models.ForeignKey(
        City,
        on_delete=models.PROTECT,
        related_name="temples"
    )
    service_area = models.ForeignKey(
        ServiceArea,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="temples"
    )
    name = models.CharField(max_length=200)
    deity = models.CharField(max_length=100, blank=True)  # e.g., 'Goddess Chamundeshwari'
    address = models.TextField(blank=True)
    description = models.TextField(blank=True)
    image = models.FileField(
        upload_to="temples/",
        blank=True,
        null=True,
        validators=[validate_image_file]
    )
    contact_person = models.CharField(max_length=100, blank=True)
    contact_phone = models.CharField(max_length=15, blank=True)
    status = models.CharField(
        max_length=30,
        choices=PARTNERSHIP_STATUS_CHOICES,
        default="PENDING_VERIFICATION",
        db_index=True
    )
    admin_notes = models.TextField(blank=True)
    is_verified = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["city", "name"]

    def __str__(self):
        return f"{self.name} - {self.city.name}"

    def save(self, *args, **kwargs):
        # Keep boolean convenience flags synchronized with status
        if self.status == "ACTIVE":
            self.is_active = True
            self.is_verified = True
        elif self.status == "VERIFIED":
            self.is_verified = True
        elif self.status in ("SUSPENDED", "INACTIVE"):
            self.is_active = False
        super().save(*args, **kwargs)


class TempleSeva(models.Model):
    """Individual religious sevas offered at a specific temple."""
    CATEGORY_CHOICES = [
        ("ARCHANA", "Archana Seva"),
        ("ABHISHEKAM", "Abhishekam"),
        ("HOMAM", "Homam & Havan"),
        ("FESTIVAL_SPECIAL", "Festival Special Seva"),
        ("DAILY_SEVA", "Daily Temple Seva"),
    ]

    temple = models.ForeignKey(
        Temple,
        on_delete=models.CASCADE,
        related_name="sevas"
    )
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default="ARCHANA")
    description = models.TextField()
    significance = models.TextField(blank=True)
    duration_minutes = models.PositiveIntegerField(default=30)
    base_price = models.DecimalField(max_digits=10, decimal_places=2)
    is_prasad_available = models.BooleanField(default=False)
    prasad_extra_charge = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    includes_video_recording = models.BooleanField(
        default=True,
        help_text="Whether sacred ritual video recording is included with this seva."
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Temple Seva"
        verbose_name_plural = "Temple Sevas"
        ordering = ["temple", "base_price"]

    def __str__(self):
        return f"{self.title} ({self.temple.name}) — ₹{self.base_price}"


class TempleSevaAvailability(models.Model):
    """Controls daily quota and dates for temple sevas to prevent overbooking."""
    temple_seva = models.ForeignKey(
        TempleSeva,
        on_delete=models.CASCADE,
        related_name="availabilities"
    )
    date = models.DateField(db_index=True)
    max_bookings = models.PositiveIntegerField(default=50)
    booked_count = models.PositiveIntegerField(default=0)
    is_open = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Temple Seva Availability"
        verbose_name_plural = "Temple Seva Availabilities"
        unique_together = ("temple_seva", "date")
        ordering = ["date"]

    def __str__(self):
        return f"{self.temple_seva.title} on {self.date} [{self.booked_count}/{self.max_bookings}]"

    @property
    def remaining_quota(self):
        return max(0, self.max_bookings - self.booked_count)


# ==============================================================================
# 4. DIVISION B — HOME POOJA & PRIEST MODELS
# ==============================================================================

class HomePooja(models.Model):
    """Vedic poojas performed at devotee's residence or designated venue."""
    CATEGORY_CHOICES = [
        ("GRIHA", "Griha Pravesha / Housewarming"),
        ("SAMSKARA", "Samskara / Life Milestone"),
        ("FESTIVAL", "Festival Pooja"),
        ("SHANTI_HOMA", "Shanti, Homa & Dosha Nivarana"),
        ("VRATA", "Vrata & Sacred Observance"),
    ]

    title = models.CharField(max_length=200)
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default="GRIHA")
    purpose = models.TextField(help_text="Spiritual purpose and traditional benefits.")
    samagri_list = models.TextField(help_text="List of materials and items required.")
    approximate_duration_minutes = models.PositiveIntegerField(default=120)
    base_price = models.DecimalField(max_digits=10, decimal_places=2)
    service_areas = models.ManyToManyField(
        ServiceArea,
        blank=True,
        related_name="home_poojas",
        help_text="Service areas across Mysuru & Bengaluru where this Home Pooja is offered."
    )
    includes_video_recording = models.BooleanField(
        default=False,
        help_text="Whether ritual video recording is included by default (must not promise video if False)."
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Home Pooja"
        verbose_name_plural = "Home Poojas"
        ordering = ["title"]

    def __str__(self):
        return f"{self.title} — ₹{self.base_price}"


class Priest(models.Model):
    """Vedic priests qualified to perform poojas in assigned cities and areas."""
    STATUS_CHOICES = [
        ("PENDING_VERIFICATION", "Pending Verification"),
        ("UNDER_REVIEW", "Under Review"),
        ("VERIFIED", "Verified"),
        ("ACTIVE", "Active"),
        ("SUSPENDED", "Suspended"),
        ("INACTIVE", "Inactive"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="priest_profile"
    )
    full_name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=15, unique=True, db_index=True)
    email = models.EmailField(blank=True)
    experience_years = models.PositiveIntegerField(default=5)
    languages = models.CharField(max_length=200, default="Kannada, Sanskrit")
    qualifications = models.TextField(
        blank=True,
        help_text="Veda Pathashala, Gurukula, or formal training credentials."
    )
    religious_tradition = models.CharField(
        max_length=100,
        blank=True,
        help_text="Religious tradition/Sampradaya (e.g., Smartha, Madhwa, Sri Vaishnava)."
    )
    city = models.ForeignKey(
        City,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="priests"
    )
    service_areas = models.ManyToManyField(
        ServiceArea,
        blank=True,
        related_name="priests"
    )
    supported_poojas = models.ManyToManyField(
        HomePooja,
        blank=True,
        related_name="supported_priests"
    )
    address = models.TextField(
        blank=True,
        help_text="Operational residential address."
    )
    bio = models.TextField(blank=True)
    photo = models.FileField(
        upload_to="priests/",
        blank=True,
        null=True,
        validators=[validate_image_file]
    )
    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="PENDING_VERIFICATION",
        db_index=True
    )
    admin_notes = models.TextField(blank=True)
    is_verified = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return f"Pandit {self.full_name} ({self.phone_number})"

    @property
    def mobile(self):
        return self.phone_number

    def save(self, *args, **kwargs):
        # Keep convenience boolean flags synchronized with status
        if self.status == "ACTIVE":
            self.is_active = True
            self.is_verified = True
        elif self.status == "VERIFIED":
            self.is_verified = True
        elif self.status in ("SUSPENDED", "INACTIVE"):
            self.is_active = False
        super().save(*args, **kwargs)


class PriestAvailability(models.Model):
    """Slot-level schedule to prevent double assignments of priests."""
    SLOT_TYPE_CHOICES = [
        ("AVAILABLE", "Available for Pooja"),
        ("ON_LEAVE", "On Leave / Personal Holiday"),
        ("BLOCKED", "Blocked by Administration"),
    ]

    priest = models.ForeignKey(
        Priest,
        on_delete=models.CASCADE,
        related_name="availabilities"
    )
    date = models.DateField(db_index=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    slot_type = models.CharField(
        max_length=20,
        choices=SLOT_TYPE_CHOICES,
        default="AVAILABLE",
        db_index=True
    )
    is_booked = models.BooleanField(default=False)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        verbose_name = "Priest Availability"
        verbose_name_plural = "Priest Availabilities"
        unique_together = ("priest", "date", "start_time")
        ordering = ["date", "start_time"]

    def __str__(self):
        status = "BOOKED" if self.is_booked else self.get_slot_type_display()
        return f"{self.priest.full_name} - {self.date} {self.start_time}-{self.end_time} [{status}]"

    def clean(self):
        super().clean()
        if self.start_time and self.end_time and self.start_time >= self.end_time:
            raise ValidationError("Slot start time must precede end time.")

        # Check overlapping slot for same priest on same date
        if hasattr(self, "priest") and self.priest_id and self.date and self.start_time and self.end_time:
            overlaps = PriestAvailability.objects.filter(
                priest=self.priest,
                date=self.date,
                start_time__lt=self.end_time,
                end_time__gt=self.start_time
            )
            if self.pk:
                overlaps = overlaps.exclude(pk=self.pk)
            if overlaps.exists():
                first_overlap = overlaps.first()
                raise ValidationError(
                    f"Overlapping schedule exists for Pandit {self.priest.full_name} on {self.date}: "
                    f"{first_overlap.start_time.strftime('%H:%M')}–{first_overlap.end_time.strftime('%H:%M')}."
                )


# ==============================================================================
# 5. LEGACY PACKAGE MODEL (Preserved for Historical Referential Integrity)
# ==============================================================================

class Package(models.Model):
    """Preserved legacy model from earlier prototype to avoid data loss."""
    name = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return f"{self.name} (Legacy)"


# ==============================================================================
# 6. MASTER BOOKING MODEL & EXTENSIONS
# ==============================================================================

def generate_booking_reference_id():
    """
    Generates concurrency-safe sequential commercial reference ID: DSV-YYYY-XXXXXX.
    Uses PostgreSQL sequence 'booking_reference_seq' to eliminate race conditions under concurrent requests.
    """
    year = timezone.now().year
    prefix = f"DSV-{year}-"
    from django.db import connection, transaction
    seq = None
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT nextval('booking_reference_seq')")
            row = cursor.fetchone()
            if row:
                seq = row[0]
    except Exception:
        # Fallback for environments where sequence isn't initialized or during sqlite testing
        pass

    if seq is None:
        with transaction.atomic():
            last_booking = Booking.objects.select_for_update().filter(
                reference_id__startswith=prefix
            ).order_by("-id").first()
            if last_booking and last_booking.reference_id:
                try:
                    last_seq = int(last_booking.reference_id.split("-")[-1])
                    seq = last_seq + 1
                except (ValueError, IndexError):
                    seq = 1
            else:
                seq = 1
    return f"{prefix}{seq:06d}"


class Booking(models.Model):
    """
    Master transaction record for all devotional services.
    Supports Division A (Temple Sevas) and Division B (Home Poojas).
    """
    DIVISION_CHOICES = [
        ("TEMPLE_SEVA", "Temple Seva (Division A)"),
        ("HOME_POOJA", "Home Pooja (Division B)"),
        ("LEGACY_PACKAGE", "Legacy Package"),
    ]

    PAYMENT_STATUS_CHOICES = [
        ("PENDING", "Pending Payment"),
        ("PAID", "Paid"),
        ("FAILED", "Payment Failed"),
        ("REFUNDED", "Refunded"),
        ("MANUAL_REVIEW", "Payment Under Manual Review (Late/Exception)"),
    ]

    FULFILMENT_STATUS_CHOICES = [
        ("PENDING_PAYMENT", "Pending Payment"),
        ("CONFIRMED", "Booking Confirmed"),
        ("ASSIGNED", "Priest Assigned"),
        ("SCHEDULED", "Scheduled with Temple / Priest"),
        ("IN_PROGRESS", "Service in Progress"),
        ("COMPLETED", "Service Completed"),
        ("CANCELLED", "Booking Cancelled"),
        ("EXPIRED", "Reservation Expired"),
    ]

    RITUAL_STATUS_CHOICES = [
        ("PENDING", "Pending Ritual Performance"),
        ("SCHEDULED", "Ritual Scheduled"),
        ("IN_PROGRESS", "Ritual in Progress"),
        ("COMPLETED", "Ritual Completed"),
        ("CANCELLED", "Ritual Cancelled"),
    ]

    # Identifiers
    booking_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    reference_id = models.CharField(
        max_length=30,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
        help_text="Commercial Reference ID e.g. DSV-2026-000001"
    )

    # Relationships
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="bookings"
    )
    division = models.CharField(
        max_length=20,
        choices=DIVISION_CHOICES,
        default="TEMPLE_SEVA",
        db_index=True
    )
    city = models.ForeignKey(
        City,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="bookings"
    )

    # Preserved legacy package field (nullable for new bookings)
    package = models.ForeignKey(
        Package,
        on_delete=models.PROTECT,
        null=True,
        blank=True
    )

    # Devotee Contact Information
    full_name = models.CharField(max_length=150)
    gotra = models.CharField(max_length=100)
    nakshatra = models.CharField(max_length=100)
    rashi = models.CharField(max_length=100)
    mobile = models.CharField(max_length=15)
    email = models.EmailField()
    address = models.TextField()

    # Schedule & Temporary Reservation Lock
    service_date = models.DateField(null=True, blank=True, db_index=True)
    service_time = models.TimeField(null=True, blank=True)
    reservation_expires_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        help_text="15-minute temporary slot hold; expires if unpaid."
    )

    # Financial Snapshots
    base_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    extra_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    amount = models.DecimalField(max_digits=10, decimal_places=2)  # Legacy total
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)

    # Lifecycles
    payment_status = models.CharField(
        max_length=20,
        choices=PAYMENT_STATUS_CHOICES,
        default="PENDING",
        db_index=True
    )
    fulfilment_status = models.CharField(
        max_length=30,
        choices=FULFILMENT_STATUS_CHOICES,
        default="PENDING_PAYMENT",
        db_index=True
    )
    # Phase 9: Sacred Ritual Execution Tracking
    ritual_status = models.CharField(
        max_length=20,
        choices=RITUAL_STATUS_CHOICES,
        default="PENDING",
        db_index=True
    )
    ritual_completed_at = models.DateTimeField(null=True, blank=True)
    ritual_completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="completed_rituals"
    )
    ritual_notes = models.TextField(blank=True, help_text="Priest/Manager remarks regarding ritual completion.")
    special_instructions = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        # Auto-generate commercial reference ID if missing
        if not self.reference_id:
            self.reference_id = generate_booking_reference_id()
        # Ensure total_amount syncs with amount
        if not self.total_amount and self.amount:
            self.total_amount = self.amount
        elif self.total_amount and not self.amount:
            self.amount = self.total_amount
        super().save(*args, **kwargs)

    def __str__(self):
        ref = self.reference_id or str(self.booking_id)[:8]
        return f"{ref} — {self.full_name} ({self.get_division_display()})"

    @property
    def has_prasadam(self):
        """Returns True if this booking includes physical prasadam delivery."""
        if hasattr(self, "temple_detail") and self.temple_detail:
            return bool(self.temple_detail.includes_prasad)
        return False

    @property
    def prasadam_status(self):
        """Convenience property for current prasadam dispatch status."""
        if hasattr(self, "prasadam_dispatch") and self.prasadam_dispatch:
            return self.prasadam_dispatch.dispatch_status
        return "NOT_REQUESTED" if not self.has_prasadam else "REQUESTED"

    @property
    def video_status(self):
        """Convenience property for primary ritual video delivery status."""
        video = self.ritual_videos.filter(is_customer_visible=True).first()
        if video:
            return video.delivery_status
        if self.ritual_videos.exists():
            return "PENDING_RELEASE"
        return "NOT_UPLOADED"

    @property
    def includes_video_recording(self):
        """Returns True only if the booked service includes video recording."""
        if self.division == "TEMPLE_SEVA" and hasattr(self, "temple_detail") and self.temple_detail:
            return bool(self.temple_detail.temple_seva.includes_video_recording)
        if self.division == "HOME_POOJA" and hasattr(self, "home_pooja_detail") and self.home_pooja_detail:
            return bool(self.home_pooja_detail.home_pooja.includes_video_recording)
        return False


class TempleSevaBookingDetail(models.Model):
    """Extension table for Division A (Temple Sevas)."""
    booking = models.OneToOneField(
        Booking,
        on_delete=models.CASCADE,
        related_name="temple_detail"
    )
    temple_seva = models.ForeignKey(
        TempleSeva,
        on_delete=models.PROTECT,
        related_name="booking_details"
    )
    includes_prasad = models.BooleanField(default=False)
    delivery_address = models.TextField(blank=True)
    primary_devotee_name = models.CharField(max_length=150)
    gotra = models.CharField(max_length=100)
    nakshatra = models.CharField(max_length=100)
    rashi = models.CharField(max_length=100)

    def __str__(self):
        return f"Temple Detail for {self.booking.reference_id}"


class HomePoojaBookingDetail(models.Model):
    """Extension table for Division B (Home Poojas)."""
    SAMAGRI_CHOICES = [
        ("CUSTOMER", "Devotee Arranges Samagri"),
        ("PLATFORM", "DivyaSeva Kit Provided"),
    ]

    booking = models.OneToOneField(
        Booking,
        on_delete=models.CASCADE,
        related_name="home_pooja_detail"
    )
    home_pooja = models.ForeignKey(
        HomePooja,
        on_delete=models.PROTECT,
        related_name="booking_details"
    )
    service_address = models.TextField()
    landmark = models.CharField(max_length=200, blank=True)
    pincode = models.CharField(max_length=10)
    family_head_name = models.CharField(max_length=150)
    gotra = models.CharField(max_length=100)
    nakshatra = models.CharField(max_length=100)
    rashi = models.CharField(max_length=100)
    samagri_arranged_by = models.CharField(
        max_length=20,
        choices=SAMAGRI_CHOICES,
        default="CUSTOMER"
    )
    priest_availability = models.ForeignKey(
        PriestAvailability,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="home_pooja_details",
        help_text="Tentatively held priest slot during 15-min reservation."
    )

    def __str__(self):
        return f"Home Pooja Detail for {self.booking.reference_id}"


class Devotee(models.Model):
    """Additional family members included in the sankalpa."""
    booking = models.ForeignKey(
        Booking,
        on_delete=models.CASCADE,
        related_name="devotees"
    )
    full_name = models.CharField(max_length=150)
    relationship = models.CharField(max_length=50, blank=True)
    gotra = models.CharField(max_length=100)
    nakshatra = models.CharField(max_length=100)
    rashi = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.full_name} ({self.gotra}) - {self.booking.reference_id}"


class BookingAssignment(models.Model):
    """Tracks priest dispatch, acceptance, and fulfillment for Home Poojas."""
    STATUS_CHOICES = [
        ("UNASSIGNED", "Unassigned"),
        ("ASSIGNED", "Assigned by Admin"),
        ("ACCEPTED", "Accepted by Priest"),
        ("SCHEDULED", "Scheduled with Devotee"),
        ("IN_PROGRESS", "Pooja in Progress"),
        ("COMPLETED", "Pooja Completed"),
        ("REJECTED", "Rejected by Priest"),
        ("CANCELLED", "Assignment Cancelled"),
        ("REASSIGNMENT_REQUIRED", "Reassignment Required"),
    ]

    booking = models.ForeignKey(
        Booking,
        on_delete=models.CASCADE,
        related_name="assignments"
    )
    priest = models.ForeignKey(
        Priest,
        on_delete=models.PROTECT,
        related_name="assignments"
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="priest_assignments_created"
    )
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="ASSIGNED", db_index=True)
    rejection_reason = models.TextField(blank=True)
    assigned_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Indicates the currently active operational assignment for the booking."
    )
    notes = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-assigned_at"]

    def __str__(self):
        return f"{self.booking.reference_id} -> {self.priest.full_name} [{self.get_status_display()}]"


class OperationalAuditLog(models.Model):
    """
    Immutable audit trail for operational events:
    Temple partner activations, priest verifications, availability changes,
    booking assignments, acceptances, rejections, and service completions.
    """
    ACTION_TYPE_CHOICES = [
        ("TEMPLE_STATUS_CHANGE", "Temple Partnership Status Change"),
        ("PRIEST_STATUS_CHANGE", "Priest Verification Status Change"),
        ("PRIEST_ONBOARDED", "New Priest Onboarded"),
        ("AVAILABILITY_UPDATE", "Priest Availability / Leave Updated"),
        ("QUOTA_UPDATE", "Temple Daily Quota Updated"),
        ("ASSIGNMENT_CREATED", "Priest Assigned to Booking"),
        ("ASSIGNMENT_ACCEPTED", "Priest Accepted Assignment"),
        ("ASSIGNMENT_REJECTED", "Priest Rejected Assignment"),
        ("ASSIGNMENT_REASSIGNED", "Booking Reassigned to Another Priest"),
        ("ASSIGNMENT_CANCELLED", "Assignment Cancelled"),
        ("SERVICE_PROGRESS", "Pooja Status Progress Update"),
        ("SERVICE_COMPLETED", "Service Marked Completed"),
        ("ADMIN_OVERRIDE", "Administrative Operational Override"),
        ("BOOKING_CANCELLED", "Booking Cancelled"),
        ("PRICE_UPDATED", "Service Price Updated"),
        # Phase 9: Sacred Rituals, Videos, and Prasadam Fulfillment
        ("RITUAL_COMPLETED", "Sacred Ritual Marked Completed"),
        ("VIDEO_UPLOADED", "Ritual Video Uploaded"),
        ("VIDEO_VERIFIED", "Ritual Video Verified & Approved"),
        ("VIDEO_DELIVERED", "Ritual Video Delivered to Customer"),
        ("VIDEO_ACCESSED", "Ritual Video Streamed / Accessed"),
        ("VIDEO_ACCESS_REVOKED", "Ritual Video Access Revoked"),
        ("PRASADAM_PREPARATION_UPDATE", "Prasadam Preparation Updated"),
        ("PRASADAM_PACKED", "Prasadam Packed & Sealed"),
        ("PRASADAM_DISPATCHED", "Prasadam Dispatched via Courier"),
        ("PRASADAM_TRACKING_UPDATED", "Prasadam Courier Tracking Updated"),
        ("PRASADAM_DELIVERED", "Prasadam Confirmed Delivered"),
        ("PRASADAM_EXCEPTION", "Prasadam Delivery Exception / Failure"),
        ("PRASADAM_RETURNED", "Prasadam Returned to Operations Centre"),
        ("PRASADAM_CANCELLED", "Prasadam Dispatch Cancelled"),
    ]

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="operational_audit_logs"
    )
    action_type = models.CharField(max_length=50, choices=ACTION_TYPE_CHOICES, db_index=True)
    entity_type = models.CharField(max_length=50, db_index=True)
    entity_id = models.CharField(max_length=100, db_index=True)
    summary = models.CharField(max_length=255)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Operational Audit Log"
        verbose_name_plural = "Operational Audit Logs"

    def __str__(self):
        actor_name = self.actor.username if self.actor else "System"
        return f"[{self.created_at.strftime('%Y-%m-%d %H:%M')}] {actor_name} -> {self.summary}"


# ==============================================================================
# 7. PAYMENTS, REFUNDS & NOTIFICATIONS
# ==============================================================================

class Payment(models.Model):
    """Verified payment transaction record connected to Razorpay."""
    STATUS_CHOICES = [
        ("CREATED", "Order Created"),
        ("PENDING", "Pending"),
        ("AUTHORIZED", "Authorized"),
        ("CAPTURED", "Captured"),
        ("SUCCESS", "Success"),
        ("FAILED", "Failed"),
        ("REFUNDED", "Refunded"),
        ("EXCEPTION_LATE_PAYMENT", "Late Payment After Expiry - Manual Review"),
    ]

    booking = models.OneToOneField(
        Booking,
        on_delete=models.CASCADE,
        related_name="payment"
    )
    razorpay_order_id = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    razorpay_payment_id = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    razorpay_signature = models.CharField(max_length=255, blank=True, null=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=5, default="INR")
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default="PENDING", db_index=True)
    error_code = models.CharField(max_length=100, blank=True, null=True)
    error_description = models.TextField(blank=True, null=True)
    notes = models.TextField(blank=True, help_text="Operational and reconciliation notes.")
    verified_at = models.DateTimeField(null=True, blank=True)
    webhook_event_id = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    payment_date = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.booking.reference_id} - ₹{self.amount} [{self.status}]"


class PaymentWebhookEvent(models.Model):
    """
    Idempotent audit log of incoming Razorpay webhook events.
    Ensures safe out-of-order and repeated event processing without duplication.
    """
    event_id = models.CharField(max_length=100, unique=True, db_index=True)
    event_type = models.CharField(max_length=100, db_index=True)
    order_id = models.CharField(max_length=100, blank=True, db_index=True)
    payment_id = models.CharField(max_length=100, blank=True, db_index=True)
    payload = models.JSONField(default=dict)
    processed = models.BooleanField(default=False, db_index=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Payment Webhook Event"
        verbose_name_plural = "Payment Webhook Events"

    def __str__(self):
        return f"{self.event_type} ({self.event_id}) - Processed: {self.processed}"


class Refund(models.Model):
    """Tracks commercial refund transactions."""
    STATUS_CHOICES = [
        ("INITIATED", "Initiated"),
        ("PROCESSED", "Processed"),
        ("FAILED", "Failed"),
    ]

    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refunds")
    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="refunds")
    razorpay_refund_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    reason = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="INITIATED")
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Refund ₹{self.amount} for {self.booking.reference_id} [{self.status}]"


class NotificationLog(models.Model):
    """
    Audit log and outbox record for automated WhatsApp and customer notifications (Phase 8).
    Supports:
    - Official Meta WhatsApp Business Cloud API integration.
    - Dry-run local development simulation.
    - Strict message idempotency and duplicate prevention.
    - Transaction-aware outbox dispatch with retry tracking.
    - Devotee privacy protection (masked content).
    - Delivery tracking via verified webhook callbacks.
    """
    RECIPIENT_CHOICES = [
        ("ADMIN", "Administrator (+91 95907 14597)"),
        ("MANAGER", "Operations Manager"),
        ("CUSTOMER", "Devotee Customer"),
        ("PRIEST", "Assigned Priest"),
    ]
    CHANNEL_CHOICES = [
        ("WHATSAPP", "WhatsApp Cloud API"),
        ("EMAIL", "Transactional Email"),
        ("SMS", "SMS Gateway"),
    ]
    STATUS_CHOICES = [
        ("QUEUED", "Queued in Outbox"),
        ("SENDING", "Sending"),
        ("SENT", "Sent Successfully"),
        ("DELIVERED", "Delivered to Device"),
        ("READ", "Read by Recipient"),
        ("FAILED", "Failed"),
        ("FALLBACK_LOGGED", "Logged for Manual Dispatch"),
        ("OPTED_OUT", "Customer Opted Out"),
    ]
    PROVIDER_CHOICES = [
        ("WHATSAPP_CLOUD_API", "Meta WhatsApp Cloud API"),
        ("DRY_RUN", "Dry-Run Notification Provider"),
        ("CONSOLE", "Console Log"),
        ("EMAIL_SMTP", "Transactional Email SMTP"),
    ]

    booking = models.ForeignKey(
        Booking,
        on_delete=models.CASCADE,
        related_name="notification_logs",
        null=True,
        blank=True
    )
    recipient_type = models.CharField(max_length=20, choices=RECIPIENT_CHOICES)
    channel = models.CharField(max_length=20, choices=CHANNEL_CHOICES, default="WHATSAPP")
    provider = models.CharField(max_length=50, choices=PROVIDER_CHOICES, default="DRY_RUN")
    recipient_target = models.CharField(max_length=100, help_text="Destination phone number or email")
    message_type = models.CharField(max_length=60, db_index=True, help_text="Notification category / event key")
    message_template = models.CharField(max_length=100, blank=True, help_text="Meta WhatsApp template name")
    template_params = models.JSONField(default=dict, blank=True)
    provider_message_id = models.CharField(max_length=255, blank=True, db_index=True, help_text="Provider message ID (e.g. Meta wamid)")
    idempotency_key = models.CharField(max_length=255, unique=True, null=True, blank=True, db_index=True)
    content = models.TextField(help_text="Masked privacy-safe message text preview")
    status = models.CharField(max_length=25, choices=STATUS_CHOICES, default="QUEUED", db_index=True)
    attempt_count = models.PositiveIntegerField(default=0)
    max_retries = models.PositiveIntegerField(default=3)
    failure_reason = models.TextField(blank=True)
    retry_info = models.JSONField(default=dict, blank=True)
    response_payload = models.TextField(blank=True, help_text="Raw JSON response from provider")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["idempotency_key"]),
            models.Index(fields=["provider_message_id"]),
            models.Index(fields=["message_type"]),
        ]

    def __str__(self):
        return f"{self.channel} [{self.message_type}] to {self.recipient_target} [{self.status}]"


# ==============================================================================
# 8. SACRED CALENDAR & FESTIVALS
# ==============================================================================

class SacredEvent(models.Model):
    """Admin-managed auspicious events and festival calendar."""
    title = models.CharField(max_length=200)
    event_date = models.DateField(db_index=True)
    tithi = models.CharField(max_length=100, blank=True)
    muhurtham_timing = models.CharField(max_length=100, blank=True)
    description = models.TextField()
    city = models.ForeignKey(
        City,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sacred_events"
    )
    temple = models.ForeignKey(
        Temple,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sacred_events"
    )
    is_verified = models.BooleanField(default=True)
    source_verification = models.CharField(max_length=200, default="Mysore Palace Panchanga")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Sacred Event"
        verbose_name_plural = "Sacred Events"
        ordering = ["event_date"]

    def __str__(self):
        return f"{self.title} — {self.event_date}"


# ==============================================================================
# 9. RITUAL RECORDINGS & PRASADAM LOGISTICS (Phase 9)
# ==============================================================================

class RitualVideo(models.Model):
    """
    Sacred ritual execution video recording and proof-of-sankalpa clips.
    Stored securely in private media storage with authenticated streaming only.
    Customer can stream or download only when verified and delivered.
    """
    MEDIA_TYPE_CHOICES = [
        ("FULL_RITUAL", "Full Ritual Recording"),
        ("SANKALPA", "Sankalpa & Devotee Names Recitation"),
        ("RITUAL_HIGHLIGHT", "Ritual Highlights & Main Aarti"),
        ("DARSHAN", "Deity Alankara & Darshan"),
        ("BLESSINGS", "Priest Ashirvachana / Blessings"),
    ]

    PROCESSING_STATUS_CHOICES = [
        ("PENDING", "Pending Verification / Processing"),
        ("PROCESSED", "Verified & Ready"),
        ("FAILED", "Rejected / Invalid File"),
    ]

    DELIVERY_STATUS_CHOICES = [
        ("PENDING", "Pending Release to Customer"),
        ("DELIVERED", "Delivered & Customer Visible"),
        ("ACCESS_REVOKED", "Access Revoked by Manager"),
    ]

    video_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    booking = models.ForeignKey(
        Booking,
        on_delete=models.CASCADE,
        related_name="ritual_videos"
    )
    video_file = models.FileField(
        storage=private_storage,
        upload_to="ritual_videos/%Y/%m/",
        validators=[validate_video_file],
        help_text="Sacred ritual video file (max 500 MB; strictly private storage)."
    )
    title = models.CharField(max_length=200, default="Sacred Ritual Recording")
    description = models.TextField(blank=True)
    media_type = models.CharField(max_length=30, choices=MEDIA_TYPE_CHOICES, default="FULL_RITUAL")
    file_size_bytes = models.PositiveBigIntegerField(default=0)
    duration_seconds = models.PositiveIntegerField(default=0, help_text="Video duration in seconds")

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_ritual_videos"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    processing_status = models.CharField(max_length=20, choices=PROCESSING_STATUS_CHOICES, default="PENDING")
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_ritual_videos"
    )
    verified_at = models.DateTimeField(null=True, blank=True)

    is_customer_visible = models.BooleanField(default=False, db_index=True)
    delivery_status = models.CharField(max_length=20, choices=DELIVERY_STATUS_CHOICES, default="PENDING", db_index=True)
    delivered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="delivered_ritual_videos"
    )
    delivered_at = models.DateTimeField(null=True, blank=True)

    download_count = models.PositiveIntegerField(default=0)
    last_accessed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-uploaded_at"]
        verbose_name = "Ritual Video"
        verbose_name_plural = "Ritual Videos"

    def __str__(self):
        return f"{self.title} for {self.booking.reference_id} [{self.get_delivery_status_display()}]"

    @property
    def file_size_mb(self):
        if self.file_size_bytes:
            return round(self.file_size_bytes / (1024 * 1024), 2)
        return 0.0


class PrasadamDispatch(models.Model):
    """
    Physical prasadam delivery tracking and logistics lifecycle for Temple Sevas.
    Prasadam is sent only when devotee requested it (includes_prasad=True).
    Address details are snapshotted immutably upon creation to preserve audit integrity.
    """
    PREPARATION_STATUS_CHOICES = [
        ("NOT_STARTED", "Not Started"),
        ("IN_PREPARATION", "Sacred Prasadam Being Prepared / Blessed"),
        ("READY_FOR_PACKING", "Received from Temple & Ready for Packing"),
        ("PACKED", "Packed with Sacred Protective Packaging"),
    ]

    PACKING_STATUS_CHOICES = [
        ("PENDING", "Pending Packaging"),
        ("PACKED", "Packed"),
        ("SEALED", "Inspected & Sacred Sealed"),
    ]

    DISPATCH_STATUS_CHOICES = [
        ("NOT_REQUESTED", "Prasadam Not Included"),
        ("REQUESTED", "Prasadam Requested by Devotee"),
        ("PREPARING", "Prasadam Preparation / Temple Collection"),
        ("PACKED", "Packed & Sealed for Dispatch"),
        ("DISPATCHED", "Dispatched with Courier Partner"),
        ("DELIVERED", "Delivered to Devotee"),
        ("DELIVERY_FAILED", "Delivery Attempt Failed"),
        ("RETURNED", "Returned to Operations Centre"),
        ("CANCELLED", "Cancelled"),
    ]

    COURIER_PARTNER_CHOICES = [
        ("INDIA_POST", "India Post Speed Post"),
        ("PROFESSIONAL_COURIERS", "The Professional Couriers"),
        ("DTDC", "DTDC Express"),
        ("BLUEDART", "Blue Dart Express"),
        ("LOCAL_MESSENGER", "DivyaSeva Direct City Courier (Mysuru / Bengaluru)"),
        ("OTHER", "Other Authorized Partner"),
    ]

    booking = models.OneToOneField(
        Booking,
        on_delete=models.CASCADE,
        related_name="prasadam_dispatch"
    )
    # Immutable snapshot of delivery recipient
    recipient_name = models.CharField(max_length=150)
    mobile_number = models.CharField(max_length=15)
    delivery_address = models.TextField()
    city = models.CharField(max_length=100)
    locality = models.CharField(max_length=100, blank=True)
    pincode = models.CharField(max_length=10)
    landmark = models.CharField(max_length=200, blank=True)

    # Lifecycle states
    preparation_status = models.CharField(max_length=30, choices=PREPARATION_STATUS_CHOICES, default="NOT_STARTED")
    packing_status = models.CharField(max_length=20, choices=PACKING_STATUS_CHOICES, default="PENDING")
    dispatch_status = models.CharField(max_length=25, choices=DISPATCH_STATUS_CHOICES, default="REQUESTED", db_index=True)

    # Logistics & Tracking
    courier_partner = models.CharField(max_length=50, choices=COURIER_PARTNER_CHOICES, blank=True, default="")
    tracking_reference = models.CharField(max_length=100, blank=True, db_index=True)
    tracking_url = models.URLField(blank=True)
    dispatch_date = models.DateField(null=True, blank=True)
    expected_delivery_date = models.DateField(null=True, blank=True)
    delivery_date = models.DateField(null=True, blank=True)
    is_delivered = models.BooleanField(default=False, db_index=True)
    delivered_confirmed_at = models.DateTimeField(null=True, blank=True)
    delivered_confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="confirmed_prasadam_deliveries"
    )

    manager_responsible = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="managed_prasadam_dispatches"
    )
    operational_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Prasadam Dispatch"
        verbose_name_plural = "Prasadam Dispatches"

    def __str__(self):
        return f"Prasadam for {self.booking.reference_id} -> {self.recipient_name} [{self.get_dispatch_status_display()}]"


# ==============================================================================
# 10. SERVICE PRICE AUDIT & DEVOTEE ENQUIRIES (Phase 10.3)
# ==============================================================================

class ServicePriceAuditLog(models.Model):
    """Immutable audit log tracking catalogue base_price modifications across TempleSeva and HomePooja."""
    SERVICE_TYPE_CHOICES = [
        ("TEMPLE_SEVA", "Temple Seva"),
        ("HOME_POOJA", "Home Pooja"),
    ]

    service_type = models.CharField(max_length=30, choices=SERVICE_TYPE_CHOICES, db_index=True)
    service_id = models.PositiveIntegerField(db_index=True)
    service_title = models.CharField(max_length=200)
    temple = models.ForeignKey(
        Temple,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="price_audit_logs"
    )
    old_price = models.DecimalField(max_digits=10, decimal_places=2)
    new_price = models.DecimalField(max_digits=10, decimal_places=2)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="price_changes_authored"
    )
    reason_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Service Price Audit Log"
        verbose_name_plural = "Service Price Audit Logs"

    def __str__(self):
        return f"{self.service_type} #{self.service_id} ({self.service_title}): ₹{self.old_price} -> ₹{self.new_price}"


class ContactEnquiry(models.Model):
    """Stores devotee enquiries submitted via the public /contact/ form."""
    CATEGORY_CHOICES = [
        ("TEMPLE", "Temple Seva (Division A)"),
        ("HOME", "Home Pooja / Purohit Service (Division B)"),
        ("CALENDAR", "Muhurtham & Panchanga Guidance"),
        ("OTHER", "Other Devotional Inquiries"),
    ]
    STATUS_CHOICES = [
        ("NEW", "New Enquiry"),
        ("REVIEWED", "Reviewed by Coordinator"),
        ("RESOLVED", "Resolved"),
    ]

    name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=15, db_index=True)
    email = models.EmailField(blank=True)
    city = models.ForeignKey(
        City,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="contact_enquiries"
    )
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default="OTHER")
    subject = models.CharField(max_length=200, blank=True)
    message = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="NEW", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Contact Enquiry"
        verbose_name_plural = "Contact Enquiries"

    def __str__(self):
        return f"Enquiry from {self.name} ({self.phone_number}) [{self.category}]"

