from django.contrib import admin
from .models import Package, Booking, Payment, Devotee


@admin.register(Package)
class PackageAdmin(admin.ModelAdmin):
    list_display = ("name", "price")


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = (
        "booking_id",
        "full_name",
        "mobile",
        "package",
        "amount",
        "payment_status",
        "created_at",
    )

    list_filter = ("payment_status", "package")
    search_fields = ("full_name", "mobile", "email", "booking_id")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "booking",
        "amount",
        "status",
        "razorpay_order_id",
        "razorpay_payment_id",
        "payment_date",
    )

    list_filter = ("status",)
    search_fields = (
        "booking__full_name",
        "razorpay_order_id",
        "razorpay_payment_id",
    )


@admin.register(Devotee)
class DevoteeAdmin(admin.ModelAdmin):
    list_display = (
        "full_name",
        "gotra",
        "nakshatra",
        "rashi",
        "booking",
    )

    search_fields = (
        "full_name",
        "gotra",
        "nakshatra",
        "rashi",
    )