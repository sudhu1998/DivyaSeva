"""
DivyaSeva — Django Admin Configuration (Phase 3).
Comprehensive operational management for Temples, Priests, Sevas, Poojas, and Bookings.
"""

from django.contrib import admin
from .models import (
    City,
    ServiceArea,
    CustomerProfile,
    Temple,
    TempleSeva,
    TempleSevaAvailability,
    HomePooja,
    Priest,
    PriestAvailability,
    Package,
    Booking,
    TempleSevaBookingDetail,
    HomePoojaBookingDetail,
    Devotee,
    BookingAssignment,
    Payment,
    Refund,
    NotificationLog,
    SacredEvent,
    OperationalAuditLog,
    PaymentWebhookEvent,
    RitualVideo,
    PrasadamDispatch,
    ServicePriceAuditLog,
    ContactEnquiry,
)


# ==============================================================================
# 1. GEOGRAPHY ADMIN
# ==============================================================================

@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "state", "is_active", "created_at")
    list_filter = ("is_active", "state")
    search_fields = ("name", "code")


@admin.register(ServiceArea)
class ServiceAreaAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "pincode", "is_active")
    list_filter = ("city", "is_active")
    search_fields = ("name", "pincode", "city__name")


# ==============================================================================
# 2. USER PROFILE ADMIN
# ==============================================================================

@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "phone_number", "default_city", "created_at")
    search_fields = ("user__username", "user__email", "phone_number")
    list_filter = ("default_city",)


# ==============================================================================
# 3. DIVISION A — TEMPLE SEVAS ADMIN
# ==============================================================================

class TempleSevaInline(admin.TabularInline):
    model = TempleSeva
    extra = 1
    fields = ("title", "category", "base_price", "is_prasad_available", "is_active")


@admin.register(Temple)
class TempleAdmin(admin.ModelAdmin):
    list_display = ("name", "deity", "city", "status", "contact_person", "contact_phone", "is_verified", "is_active")
    list_filter = ("status", "city", "is_verified", "is_active")
    search_fields = ("name", "deity", "contact_person", "address")
    inlines = [TempleSevaInline]


@admin.register(TempleSeva)
class TempleSevaAdmin(admin.ModelAdmin):
    list_display = ("title", "temple", "category", "base_price", "duration_minutes", "is_prasad_available", "includes_video_recording", "is_active")
    list_filter = ("category", "is_active", "is_prasad_available", "includes_video_recording", "temple__city")
    search_fields = ("title", "temple__name", "description")


@admin.register(TempleSevaAvailability)
class TempleSevaAvailabilityAdmin(admin.ModelAdmin):
    list_display = ("temple_seva", "date", "max_bookings", "booked_count", "is_open")
    list_filter = ("is_open", "date")
    search_fields = ("temple_seva__title", "temple_seva__temple__name")


# ==============================================================================
# 4. DIVISION B — HOME POOJAS & PRIESTS ADMIN
# ==============================================================================

@admin.register(HomePooja)
class HomePoojaAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "base_price", "approximate_duration_minutes", "includes_video_recording", "is_active")
    list_filter = ("category", "includes_video_recording", "is_active")
    search_fields = ("title", "purpose")


class PriestAvailabilityInline(admin.TabularInline):
    model = PriestAvailability
    extra = 1
    fields = ("date", "start_time", "end_time", "slot_type", "is_booked")


@admin.register(Priest)
class PriestAdmin(admin.ModelAdmin):
    list_display = ("full_name", "phone_number", "city", "status", "experience_years", "is_verified", "is_active")
    list_filter = ("status", "city", "is_verified", "is_active")
    search_fields = ("full_name", "phone_number", "email", "languages", "qualifications")
    filter_horizontal = ("service_areas", "supported_poojas")
    inlines = [PriestAvailabilityInline]


@admin.register(PriestAvailability)
class PriestAvailabilityAdmin(admin.ModelAdmin):
    list_display = ("priest", "date", "start_time", "end_time", "slot_type", "is_booked")
    list_filter = ("slot_type", "is_booked", "date")
    search_fields = ("priest__full_name",)


# ==============================================================================
# 5. MASTER BOOKING ADMIN & INLINES
# ==============================================================================

class TempleSevaBookingDetailInline(admin.StackedInline):
    model = TempleSevaBookingDetail
    can_delete = False
    extra = 0


class HomePoojaBookingDetailInline(admin.StackedInline):
    model = HomePoojaBookingDetail
    can_delete = False
    extra = 0


class DevoteeInline(admin.TabularInline):
    model = Devotee
    extra = 0


class BookingAssignmentInline(admin.TabularInline):
    model = BookingAssignment
    extra = 0


class RitualVideoInline(admin.TabularInline):
    model = RitualVideo
    extra = 0
    fields = ("title", "media_type", "processing_status", "delivery_status", "is_customer_visible", "download_count", "uploaded_at")
    readonly_fields = ("uploaded_at", "download_count")


class PrasadamDispatchInline(admin.StackedInline):
    model = PrasadamDispatch
    extra = 0
    fields = (
        ("recipient_name", "mobile_number"),
        ("delivery_address", "city", "pincode"),
        ("preparation_status", "packing_status", "dispatch_status"),
        ("courier_partner", "tracking_reference", "tracking_url"),
        ("dispatch_date", "expected_delivery_date", "is_delivered"),
    )


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = (
        "reference_id",
        "full_name",
        "division",
        "city",
        "service_date",
        "total_amount",
        "payment_status",
        "fulfilment_status",
        "ritual_status",
        "created_at",
    )
    list_filter = ("division", "payment_status", "fulfilment_status", "ritual_status", "city")
    search_fields = ("reference_id", "full_name", "mobile", "email", "booking_id")
    readonly_fields = (
        "booking_id",
        "reference_id",
        "payment_status",
        "base_amount",
        "extra_amount",
        "total_amount",
        "amount",
        "reservation_expires_at",
        "created_at",
        "updated_at",
    )
    inlines = [
        TempleSevaBookingDetailInline,
        HomePoojaBookingDetailInline,
        DevoteeInline,
        BookingAssignmentInline,
        RitualVideoInline,
        PrasadamDispatchInline,
    ]

    def has_delete_permission(self, request, obj=None):
        """Historical booking and financial records cannot be deleted by operational staff."""
        return request.user.is_superuser


@admin.register(BookingAssignment)
class BookingAssignmentAdmin(admin.ModelAdmin):
    list_display = ("booking", "priest", "status", "is_active", "assigned_at", "responded_at", "completed_at")
    list_filter = ("status", "is_active")
    search_fields = ("booking__reference_id", "priest__full_name", "rejection_reason")


@admin.register(OperationalAuditLog)
class OperationalAuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor", "action_type", "entity_type", "entity_id", "summary")
    list_filter = ("action_type", "entity_type", "created_at")
    search_fields = ("summary", "entity_id", "actor__username")
    readonly_fields = ("created_at", "actor", "action_type", "entity_type", "entity_id", "summary", "details")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ==============================================================================
# 6. PAYMENTS, REFUNDS & NOTIFICATIONS ADMIN
# ==============================================================================

@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "booking",
        "amount",
        "currency",
        "status",
        "razorpay_order_id",
        "razorpay_payment_id",
        "payment_date",
    )
    list_filter = ("status", "currency")
    search_fields = (
        "booking__reference_id",
        "booking__full_name",
        "razorpay_order_id",
        "razorpay_payment_id",
        "webhook_event_id",
    )
    readonly_fields = (
        "booking",
        "razorpay_order_id",
        "razorpay_payment_id",
        "razorpay_signature",
        "amount",
        "currency",
        "status",
        "error_code",
        "error_description",
        "verified_at",
        "webhook_event_id",
        "payment_date",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Refund)
class RefundAdmin(admin.ModelAdmin):
    list_display = ("booking", "amount", "status", "razorpay_refund_id", "created_at")
    list_filter = ("status",)
    search_fields = ("booking__reference_id", "razorpay_refund_id", "reason")
    readonly_fields = ("payment", "booking", "razorpay_refund_id", "amount", "status", "processed_by", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(NotificationLog)
class NotificationLogAdmin(admin.ModelAdmin):
    list_display = (
        "recipient_target",
        "recipient_type",
        "channel",
        "provider",
        "message_type",
        "status",
        "attempt_count",
        "sent_at",
        "delivered_at",
        "created_at",
    )
    list_filter = ("channel", "provider", "status", "recipient_type", "message_type", "created_at")
    search_fields = ("recipient_target", "provider_message_id", "idempotency_key", "booking__reference_id", "message_type")
    readonly_fields = (
        "created_at",
        "sent_at",
        "delivered_at",
        "read_at",
        "provider_message_id",
        "idempotency_key",
        "response_payload",
    )
    actions = ["retry_selected_notifications"]

    @admin.action(description="Retry dispatch for selected notifications")
    def retry_selected_notifications(self, request, queryset):
        from .notification_service import dispatch_notification
        count = 0
        for item in queryset:
            if item.status in ("FAILED", "FALLBACK_LOGGED", "QUEUED"):
                dispatch_notification(item.id)
                count += 1
        self.message_user(request, f"Dispatched retry for {count} notification(s).")


@admin.register(PaymentWebhookEvent)
class PaymentWebhookEventAdmin(admin.ModelAdmin):
    list_display = ("event_id", "event_type", "order_id", "payment_id", "processed", "created_at")
    list_filter = ("event_type", "processed", "created_at")
    search_fields = ("event_id", "order_id", "payment_id", "event_type")
    readonly_fields = ("event_id", "event_type", "order_id", "payment_id", "payload", "processed", "processed_at", "error_message", "created_at")


# ==============================================================================
# 7. SACRED CALENDAR ADMIN & LEGACY PACKAGE
# ==============================================================================

@admin.register(SacredEvent)
class SacredEventAdmin(admin.ModelAdmin):
    list_display = ("title", "event_date", "tithi", "city", "is_verified", "source_verification")
    list_filter = ("is_verified", "city", "event_date")
    search_fields = ("title", "tithi", "source_verification")


@admin.register(Package)
class PackageAdmin(admin.ModelAdmin):
    list_display = ("name", "price")


# ==============================================================================
# 8. RITUAL RECORDINGS & PRASADAM LOGISTICS (Phase 9)
# ==============================================================================

@admin.register(RitualVideo)
class RitualVideoAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "booking",
        "media_type",
        "processing_status",
        "delivery_status",
        "is_customer_visible",
        "file_size_mb",
        "download_count",
        "uploaded_at",
    )
    list_filter = ("media_type", "processing_status", "delivery_status", "is_customer_visible")
    search_fields = ("title", "booking__reference_id", "booking__full_name", "description")
    readonly_fields = ("video_id", "uploaded_at", "file_size_bytes", "download_count", "last_accessed_at")


@admin.register(PrasadamDispatch)
class PrasadamDispatchAdmin(admin.ModelAdmin):
    list_display = (
        "booking",
        "recipient_name",
        "city",
        "preparation_status",
        "packing_status",
        "dispatch_status",
        "courier_partner",
        "tracking_reference",
        "dispatch_date",
        "is_delivered",
    )
    list_filter = ("dispatch_status", "preparation_status", "packing_status", "is_delivered", "courier_partner", "city")
    search_fields = ("booking__reference_id", "recipient_name", "mobile_number", "tracking_reference", "delivery_address")
    readonly_fields = ("created_at", "updated_at", "delivered_confirmed_at")


@admin.register(ServicePriceAuditLog)
class ServicePriceAuditLogAdmin(admin.ModelAdmin):
    list_display = ("service_type", "service_id", "service_title", "temple", "old_price", "new_price", "changed_by", "created_at")
    list_filter = ("service_type", "created_at")
    search_fields = ("service_title", "reason_notes")
    readonly_fields = ("service_type", "service_id", "service_title", "temple", "old_price", "new_price", "changed_by", "reason_notes", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ContactEnquiry)
class ContactEnquiryAdmin(admin.ModelAdmin):
    list_display = ("name", "phone_number", "email", "city", "category", "status", "created_at")
    list_filter = ("category", "status", "city", "created_at")
    search_fields = ("name", "phone_number", "email", "subject", "message")
    readonly_fields = ("name", "phone_number", "email", "city", "category", "subject", "message", "created_at")

