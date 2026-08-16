# Create your models here.

from django.db import models
import uuid


class Package(models.Model):
    name = models.CharField(max_length=100)
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    def __str__(self):
        return self.name


class Booking(models.Model):
    booking_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False
    )

    full_name = models.CharField(max_length=150)
    gotra = models.CharField(max_length=100)
    nakshatra = models.CharField(max_length=100)
    rashi = models.CharField(max_length=100)

    mobile = models.CharField(max_length=15)
    email = models.EmailField()
    address = models.TextField()

    package = models.ForeignKey(
        Package,
        on_delete=models.PROTECT
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    payment_status = models.CharField(
        max_length=20,
        choices=[
            ("PENDING", "Pending"),
            ("PAID", "Paid"),
            ("FAILED", "Failed"),
        ],
        default="PENDING"
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    def __str__(self):
        return f"{self.full_name} - {self.booking_id}"


class Payment(models.Model):
    booking = models.OneToOneField(
        Booking,
        on_delete=models.CASCADE,
        related_name="payment"
    )

    razorpay_order_id = models.CharField(
        max_length=100,
        blank=True,
        null=True
    )

    razorpay_payment_id = models.CharField(
        max_length=100,
        blank=True,
        null=True
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    status = models.CharField(
        max_length=20,
        choices=[
            ("PENDING", "Pending"),
            ("SUCCESS", "Success"),
            ("FAILED", "Failed"),
        ],
        default="PENDING"
    )

    payment_date = models.DateTimeField(
        auto_now_add=True
    )

    def __str__(self):
        return f"{self.booking.full_name} - {self.status}"


class Devotee(models.Model):
    booking = models.ForeignKey(
        Booking,
        on_delete=models.CASCADE,
        related_name="devotees"
    )

    full_name = models.CharField(max_length=150)
    gotra = models.CharField(max_length=100)
    nakshatra = models.CharField(max_length=100)
    rashi = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.full_name} - {self.booking.booking_id}"