"""
DivyaSeva — Forms for Customer Accounts, Profile Management, and Devotee Bookings (Phase 5).
"""

import re
from decimal import Decimal
from django import forms
from django.contrib.auth.models import User
from django.contrib.auth import authenticate
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import (
    CustomerProfile,
    City,
    ServiceArea,
    Temple,
    TempleSeva,
    TempleSevaAvailability,
    HomePooja,
    Priest,
    PriestAvailability,
    Booking,
    TempleSevaBookingDetail,
    HomePoojaBookingDetail,
    Devotee,
    BookingAssignment,
    RitualVideo,
    PrasadamDispatch,
    ContactEnquiry,
)

# Standard Vedic Astrological Choices for Sankalpa
NAKSHATRA_CHOICES = [
    ("", "Select Janma Nakshatra (Optional)"),
    ("Ashwini", "Ashwini"),
    ("Bharani", "Bharani"),
    ("Krittika", "Krittika"),
    ("Rohini", "Rohini"),
    ("Mrigashira", "Mrigashira"),
    ("Ardra", "Ardra"),
    ("Punarvasu", "Punarvasu"),
    ("Pushya", "Pushya"),
    ("Ashlesha", "Ashlesha"),
    ("Magha", "Magha"),
    ("Purva Phalguni", "Purva Phalguni (Pubba)"),
    ("Uttara Phalguni", "Uttara Phalguni (Uttara)"),
    ("Hasta", "Hasta"),
    ("Chitra", "Chitra"),
    ("Swati", "Swati"),
    ("Vishakha", "Vishakha"),
    ("Anuradha", "Anuradha"),
    ("Jyeshtha", "Jyeshtha"),
    ("Mula", "Mula"),
    ("Purva Ashadha", "Purva Ashadha"),
    ("Uttara Ashadha", "Uttara Ashadha"),
    ("Shravana", "Shravana"),
    ("Dhanishta", "Dhanishta"),
    ("Shatabhisha", "Shatabhisha"),
    ("Purva Bhadrapada", "Purva Bhadrapada"),
    ("Uttara Bhadrapada", "Uttara Bhadrapada"),
    ("Revati", "Revati"),
]

RASHI_CHOICES = [
    ("", "Select Rashi (Optional)"),
    ("Mesha", "Mesha (Aries)"),
    ("Vrishabha", "Vrishabha (Taurus)"),
    ("Mithuna", "Mithuna (Gemini)"),
    ("Karka", "Karka (Cancer)"),
    ("Simha", "Simha (Leo)"),
    ("Kanya", "Kanya (Virgo)"),
    ("Tula", "Tula (Libra)"),
    ("Vrishchika", "Vrishchika (Scorpio)"),
    ("Dhanu", "Dhanu (Sagittarius)"),
    ("Makara", "Makara (Capricorn)"),
    ("Kumbha", "Kumbha (Aquarius)"),
    ("Meena", "Meena (Pisces)"),
]

COMMON_GOTRAS = [
    ("", "Select Gotra or Type Below"),
    ("Kashyapa", "Kashyapa"),
    ("Bharadwaja", "Bharadwaja"),
    ("Vashishta", "Vashishta"),
    ("Vishwamitra", "Vishwamitra"),
    ("Gauthama", "Gauthama"),
    ("Jamadagni", "Jamadagni"),
    ("Atri", "Atri"),
    ("Agastya", "Agastya"),
    ("Harita", "Harita"),
    ("Kaundinya", "Kaundinya"),
    ("Shrivatsa", "Shrivatsa"),
    ("Shandilya", "Shandilya"),
    ("Mudgala", "Mudgala"),
    ("Gargya", "Gargya"),
    ("Other", "Other / Not Known (Shiva Gotra)"),
]


def validate_indian_mobile(value):
    """Validates 10-digit Indian phone numbers."""
    cleaned = re.sub(r"[\s\-\+]", "", str(value))
    if cleaned.startswith("91") and len(cleaned) == 12:
        cleaned = cleaned[2:]
    if not re.match(r"^[6-9]\d{9}$", cleaned):
        raise ValidationError("Please enter a valid 10-digit Indian mobile number (e.g., 9876543210).")
    return cleaned


# ==============================================================================
# 1. CUSTOMER AUTHENTICATION FORMS
# ==============================================================================

class CustomerRegistrationForm(forms.Form):
    """Secure customer registration creating both auth.User and CustomerProfile."""
    first_name = forms.CharField(max_length=50, required=True, label="First Name")
    last_name = forms.CharField(max_length=50, required=False, label="Last Name")
    email = forms.EmailField(required=True, label="Email Address")
    phone_number = forms.CharField(max_length=15, required=True, label="Mobile Number")
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"placeholder": "Minimum 8 characters"}),
        min_length=8,
        required=True,
        label="Password"
    )
    password_confirm = forms.CharField(
        widget=forms.PasswordInput(attrs={"placeholder": "Re-enter password"}),
        min_length=8,
        required=True,
        label="Confirm Password"
    )
    default_city = forms.ModelChoiceField(
        queryset=City.objects.filter(is_active=True).order_by("name"),
        required=False,
        empty_label="Select your preferred city (Mysuru / Bengaluru)"
    )

    def clean_phone_number(self):
        phone = validate_indian_mobile(self.cleaned_data["phone_number"])
        if CustomerProfile.objects.filter(phone_number=phone).exists():
            raise ValidationError("An account with this mobile number already exists.")
        return phone

    def clean_email(self):
        email = self.cleaned_data["email"].lower().strip()
        if User.objects.filter(email=email).exists():
            raise ValidationError("An account with this email address already exists.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        pw = cleaned_data.get("password")
        pwc = cleaned_data.get("password_confirm")
        if pw and pwc and pw != pwc:
            self.add_error("password_confirm", "Passwords do not match.")
        return cleaned_data

    def save(self):
        """Creates the User and associated CustomerProfile atomically."""
        email = self.cleaned_data["email"].lower().strip()
        phone = self.cleaned_data["phone_number"]
        username = email  # Use email as default username

        user = User.objects.create_user(
            username=username,
            email=email,
            password=self.cleaned_data["password"],
            first_name=self.cleaned_data["first_name"].strip(),
            last_name=self.cleaned_data.get("last_name", "").strip(),
        )

        CustomerProfile.objects.create(
            user=user,
            phone_number=phone,
            default_city=self.cleaned_data.get("default_city")
        )
        return user


class CustomerLoginForm(forms.Form):
    """Login form supporting Email, Mobile number, or Username."""
    login_identifier = forms.CharField(
        label="Mobile Number, Email or Username",
        widget=forms.TextInput(attrs={"placeholder": "e.g. 9876543210 or devotee@example.com"})
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"placeholder": "Your account password"}),
        label="Password"
    )

    def clean(self):
        cleaned_data = super().clean()
        identifier = cleaned_data.get("login_identifier", "").strip()
        password = cleaned_data.get("password")

        if identifier and password:
            user = None
            # 1. Try username directly
            user = authenticate(username=identifier, password=password)

            # 2. Try email match
            if not user and "@" in identifier:
                matched_user = User.objects.filter(email__iexact=identifier).first()
                if matched_user:
                    user = authenticate(username=matched_user.username, password=password)

            # 3. Try mobile number match via CustomerProfile
            if not user:
                cleaned_phone = re.sub(r"[\s\-\+]", "", identifier)
                if cleaned_phone.startswith("91") and len(cleaned_phone) == 12:
                    cleaned_phone = cleaned_phone[2:]
                if cleaned_phone:
                    profile = CustomerProfile.objects.filter(phone_number=cleaned_phone).select_related("user").first()
                    if profile:
                        user = authenticate(username=profile.user.username, password=password)

            if not user:
                raise ValidationError("Invalid credentials. Please verify your mobile/email and password.")

            if not user.is_active:
                raise ValidationError("This account is currently inactive. Please contact helpdesk.")

            self.user = user

        return cleaned_data


class CustomerProfileUpdateForm(forms.ModelForm):
    """Profile editing form allowing customer to update personal and contact info."""
    first_name = forms.CharField(max_length=50, required=True)
    last_name = forms.CharField(max_length=50, required=False)
    email = forms.EmailField(required=True)

    class Meta:
        model = CustomerProfile
        fields = ["phone_number", "alternate_phone", "default_city", "default_address", "whatsapp_opt_in"]
        widgets = {
            "default_address": forms.Textarea(attrs={"rows": 3, "placeholder": "Your delivery/residential address"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.user:
            self.fields["first_name"].initial = self.instance.user.first_name
            self.fields["last_name"].initial = self.instance.user.last_name
            self.fields["email"].initial = self.instance.user.email

    def clean_phone_number(self):
        raw = (self.cleaned_data.get("phone_number") or "").strip()
        if not raw:
            return None
        phone = validate_indian_mobile(raw)
        existing = CustomerProfile.objects.filter(phone_number=phone).exclude(id=self.instance.id).exists()
        if existing:
            raise ValidationError("Another account already uses this mobile number.")
        return phone

    def clean_email(self):
        email = self.cleaned_data["email"].lower().strip()
        existing = User.objects.filter(email=email).exclude(id=self.instance.user_id).exists()
        if existing:
            raise ValidationError("Another account already uses this email address.")
        return email

    def save(self, commit=True):
        profile = super().save(commit=False)
        user = profile.user
        user.first_name = self.cleaned_data["first_name"].strip()
        user.last_name = self.cleaned_data["last_name"].strip()
        user.email = self.cleaned_data["email"].lower().strip()
        user.save()
        if commit:
            profile.save()
        return profile


# ==============================================================================
# 2. DIVISION A — TEMPLE SEVA BOOKING FORM
# ==============================================================================

class TempleSevaBookingForm(forms.Form):
    """Step-by-step booking form for Division A (Temple Sevas)."""
    service_date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}),
        label="Preferred Seva Date"
    )
    full_name = forms.CharField(max_length=150, label="Primary Devotee Name (Karta)")
    gotra = forms.CharField(max_length=100, label="Gotra", required=False)
    nakshatra = forms.ChoiceField(choices=NAKSHATRA_CHOICES, required=False, label="Nakshatra")
    rashi = forms.ChoiceField(choices=RASHI_CHOICES, required=False, label="Rashi")
    mobile = forms.CharField(max_length=15, label="Contact Mobile (WhatsApp)")
    email = forms.EmailField(label="Email Address")
    address = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
        label="Devotee Address"
    )
    includes_prasad = forms.BooleanField(
        required=False,
        label="Opt for Sacred Prasadam Delivery"
    )
    delivery_address = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Enter postal delivery address with pincode"}),
        required=False,
        label="Prasadam Delivery Address"
    )
    special_instructions = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Any specific prayer intention or instructions"}),
        required=False,
        label="Special Prayer Intentions"
    )

    def clean_service_date(self):
        d = self.cleaned_data["service_date"]
        if d < timezone.now().date():
            raise ValidationError("Seva date cannot be in the past.")
        return d

    def clean_mobile(self):
        return validate_indian_mobile(self.cleaned_data["mobile"])

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("includes_prasad") and not cleaned_data.get("delivery_address"):
            self.add_error("delivery_address", "Delivery address is required when choosing prasadam dispatch.")
        return cleaned_data


# ==============================================================================
# 3. DIVISION B — HOME POOJA BOOKING FORM
# ==============================================================================

class HomePoojaBookingForm(forms.Form):
    """Step-by-step booking form for Division B (Home Poojas)."""
    service_date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}),
        label="Preferred Ritual Date"
    )
    service_time = forms.TimeField(
        widget=forms.TimeInput(attrs={"type": "time"}),
        label="Auspicious Muhurtham / Arrival Time",
        initial="07:30"
    )
    full_name = forms.CharField(max_length=150, label="Family Head / Devotee Name (Yajamana)")
    gotra = forms.CharField(max_length=100, label="Gotra", required=False)
    nakshatra = forms.ChoiceField(choices=NAKSHATRA_CHOICES, required=False, label="Nakshatra")
    rashi = forms.ChoiceField(choices=RASHI_CHOICES, required=False, label="Rashi")
    mobile = forms.CharField(max_length=15, label="Primary Contact Mobile (WhatsApp)")
    email = forms.EmailField(label="Email Address")

    service_address = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "House/Flat number, Building name, Street"}),
        label="Service Venue Address"
    )
    landmark = forms.CharField(max_length=200, required=False, label="Nearby Landmark")
    pincode = forms.CharField(max_length=10, label="Pincode")

    samagri_arranged_by = forms.ChoiceField(
        choices=HomePoojaBookingDetail.SAMAGRI_CHOICES,
        initial="CUSTOMER",
        widget=forms.RadioSelect,
        label="Samagri Arrangement"
    )
    special_instructions = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Specific traditions (Smartha/Madhwa), language preferences, etc."}),
        required=False,
        label="Ritual Instructions"
    )

    def clean_service_date(self):
        d = self.cleaned_data["service_date"]
        if d < timezone.now().date():
            raise ValidationError("Ritual date cannot be in the past.")
        return d

    def clean_mobile(self):
        return validate_indian_mobile(self.cleaned_data["mobile"])

    def clean_pincode(self):
        p = self.cleaned_data["pincode"].strip()
        if not re.match(r"^\d{6}$", p):
            raise ValidationError("Please enter a valid 6-digit PIN code.")
        return p


# ==============================================================================
# 5. PHASE 6 FORMS — TEMPLE PARTNERS, PRIESTS & ASSIGNMENT WORKFLOWS
# ==============================================================================

class TempleForm(forms.ModelForm):
    """Admin form for adding and editing temple partners."""
    class Meta:
        model = Temple
        fields = [
            "name",
            "deity",
            "city",
            "service_area",
            "address",
            "description",
            "contact_person",
            "contact_phone",
            "status",
            "admin_notes",
            "image",
        ]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 3, "class": "form-control"}),
            "description": forms.Textarea(attrs={"rows": 4, "class": "form-control"}),
            "admin_notes": forms.Textarea(attrs={"rows": 3, "class": "form-control"}),
        }

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        if len(name) < 2:
            raise ValidationError("Please enter a valid temple name (at least 2 characters).")
        return name

    def clean_contact_phone(self):
        phone = self.cleaned_data.get("contact_phone", "").strip()
        if phone:
            return validate_indian_mobile(phone)
        return phone

    def clean(self):
        cleaned = super().clean()
        city = cleaned.get("city")
        service_area = cleaned.get("service_area")
        name = cleaned.get("name")

        if city and not city.is_active:
            self.add_error("city", "Selected city is currently inactive.")

        if service_area:
            if not service_area.is_active:
                self.add_error("service_area", "Selected service area is inactive.")
            elif city and service_area.city_id != city.id:
                self.add_error(
                    "service_area",
                    f"Service area '{service_area.name}' belongs to {service_area.city.name}, not {city.name}.",
                )

        if name and city:
            dup_qs = Temple.objects.filter(city=city, name__iexact=name)
            if self.instance and self.instance.pk:
                dup_qs = dup_qs.exclude(pk=self.instance.pk)
            if dup_qs.exists():
                self.add_error("name", f"A temple named '{name}' already exists in {city.name}.")

        return cleaned


class TempleSevaForm(forms.ModelForm):
    """Admin/Manager form for configuring temple-specific sevas."""
    price_change_reason = forms.CharField(
        max_length=255,
        required=False,
        label="Reason for Price Change (Required if changing Dakshina)",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. Temple committee revision"}),
    )

    def __init__(self, *args, temple=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.temple = temple or (self.instance.temple if getattr(self.instance, "temple_id", None) else None)

    class Meta:
        model = TempleSeva
        fields = [
            "title",
            "category",
            "description",
            "significance",
            "duration_minutes",
            "base_price",
            "is_prasad_available",
            "prasad_extra_charge",
            "includes_video_recording",
            "is_active",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3, "class": "form-control"}),
            "significance": forms.Textarea(attrs={"rows": 3, "class": "form-control"}),
        }

    def clean_title(self):
        title = (self.cleaned_data.get("title") or "").strip()
        if len(title) < 2:
            raise ValidationError("Seva title must be at least 2 characters long.")
        return title

    def clean_base_price(self):
        price = self.cleaned_data.get("base_price")
        if price is not None and price < 0:
            raise ValidationError("Base Dakshina price must be zero or positive.")
        return price

    def clean_prasad_extra_charge(self):
        charge = self.cleaned_data.get("prasad_extra_charge")
        if charge is not None and charge < 0:
            raise ValidationError("Prasadam extra charge cannot be negative.")
        return charge

    def clean_duration_minutes(self):
        dur = self.cleaned_data.get("duration_minutes")
        if dur is None or dur <= 0:
            raise ValidationError("Duration must be greater than 0 minutes.")
        return dur

    def clean(self):
        cleaned = super().clean()
        title = cleaned.get("title")
        description = (cleaned.get("description") or "").strip()
        is_active = cleaned.get("is_active")
        is_prasad = cleaned.get("is_prasad_available")

        if not is_prasad:
            cleaned["prasad_extra_charge"] = 0

        if self.temple and title:
            dup_qs = TempleSeva.objects.filter(temple=self.temple, title__iexact=title)
            if self.instance and self.instance.pk:
                dup_qs = dup_qs.exclude(pk=self.instance.pk)
            if dup_qs.exists():
                self.add_error("title", f"'{title}' is already configured for {self.temple.name}.")

        if is_active:
            if len(description) < 5:
                self.add_error("description", "A clear ritual description (min 5 chars) is required before publishing active sevas.")
            if self.temple and not (self.temple.is_active and self.temple.is_verified):
                raise ValidationError(
                    f"Cannot publish active seva while '{self.temple.name}' is unverified or inactive. "
                    "Save it as inactive until the temple partner is verified."
                )

        return cleaned


class HomePoojaForm(forms.ModelForm):
    """Admin/Manager form for creating and managing Division B Home Pooja offerings."""
    price_change_reason = forms.CharField(
        max_length=255,
        required=False,
        label="Reason for Price Change (Optional / Logged on Price Update)",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. Seasonal Purohit dakshina revision"}),
    )

    class Meta:
        model = HomePooja
        fields = [
            "title",
            "category",
            "purpose",
            "samagri_list",
            "approximate_duration_minutes",
            "base_price",
            "service_areas",
            "includes_video_recording",
            "is_active",
        ]
        widgets = {
            "purpose": forms.Textarea(attrs={"rows": 3, "class": "form-control"}),
            "samagri_list": forms.Textarea(attrs={"rows": 4, "class": "form-control"}),
            "service_areas": forms.SelectMultiple(attrs={"size": 6, "class": "form-control"}),
        }

    def clean_title(self):
        title = (self.cleaned_data.get("title") or "").strip()
        if len(title) < 2:
            raise ValidationError("Home Pooja title must be at least 2 characters long.")
        dup_qs = HomePooja.objects.filter(title__iexact=title)
        if self.instance and self.instance.pk:
            dup_qs = dup_qs.exclude(pk=self.instance.pk)
        if dup_qs.exists():
            raise ValidationError(f"A Home Pooja offering named '{title}' already exists.")
        return title

    def clean_base_price(self):
        price = self.cleaned_data.get("base_price")
        if price is not None and price < 0:
            raise ValidationError("Home Pooja price must be zero or positive.")
        return price

    def clean_approximate_duration_minutes(self):
        dur = self.cleaned_data.get("approximate_duration_minutes")
        if dur is None or dur <= 0:
            raise ValidationError("Approximate duration must be greater than 0 minutes.")
        return dur

    def clean_purpose(self):
        purpose = (self.cleaned_data.get("purpose") or "").strip()
        if len(purpose) < 3:
            raise ValidationError("Please provide a valid ritual purpose/description.")
        return purpose

    def clean_samagri_list(self):
        samagri = (self.cleaned_data.get("samagri_list") or "").strip()
        if len(samagri) < 3:
            raise ValidationError("Please specify the samagri requirements for this Home Pooja.")
        return samagri

    def clean_service_areas(self):
        areas = self.cleaned_data.get("service_areas")
        if areas:
            inactive_areas = [sa.name for sa in areas if not sa.is_active or not sa.city.is_active]
            if inactive_areas:
                raise ValidationError(
                    f"Inactive service areas or cities cannot be assigned: {', '.join(inactive_areas)}."
                )
        return areas


class ContactEnquiryForm(forms.Form):
    """Customer support enquiry submission form with CSRF and mobile validation."""
    name = forms.CharField(max_length=150, required=True, label="Full Name")
    phone_number = forms.CharField(max_length=15, required=True, label="Mobile Number")
    email = forms.EmailField(required=False, label="Email Address")
    city = forms.ModelChoiceField(
        queryset=City.objects.filter(is_active=True).order_by("name"),
        required=False,
        empty_label="Select your city (Optional)",
        label="Service City"
    )
    category = forms.ChoiceField(
        choices=ContactEnquiry.CATEGORY_CHOICES,
        required=True,
        initial="OTHER",
        label="Enquiry Category"
    )
    subject = forms.CharField(max_length=200, required=False, label="Subject")
    message = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 4}),
        required=True,
        min_length=5,
        label="Your Inquiry or Message"
    )

    def clean_phone_number(self):
        return validate_indian_mobile(self.cleaned_data["phone_number"])


class TempleQuotaForm(forms.ModelForm):
    """Admin form for daily seva quota and availability."""
    def __init__(self, *args, seva=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.seva = seva

    class Meta:
        model = TempleSevaAvailability
        fields = ["date", "max_bookings", "is_open"]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date", "class": "form-control"}),
        }

    def clean_date(self):
        d = self.cleaned_data.get("date")
        if d and d < timezone.now().date():
            raise ValidationError("Quota date cannot be in the past.")
        return d

    def clean(self):
        cleaned = super().clean()
        q_date = cleaned.get("date")
        max_bookings = cleaned.get("max_bookings")
        is_open = cleaned.get("is_open")

        if is_open and (max_bookings is None or max_bookings <= 0):
            self.add_error("max_bookings", "Open availability slots must allow at least 1 booking.")

        if self.seva and q_date and max_bookings is not None:
            existing = TempleSevaAvailability.objects.filter(temple_seva=self.seva, date=q_date).first()
            if existing and max_bookings < existing.booked_count:
                self.add_error(
                    "max_bookings",
                    f"Cannot lower quota to {max_bookings}; {existing.booked_count} slot(s) are already booked for {q_date}.",
                )
        return cleaned


class PriestAdminForm(forms.ModelForm):
    """Admin onboarding and operational management of Vedic priests."""
    username = forms.CharField(
        max_length=150,
        required=False,
        help_text="Leave blank to automatically use the 10-digit mobile number as username."
    )
    password = forms.CharField(
        widget=forms.PasswordInput,
        required=False,
        help_text="Optional strong password (min 8 chars, never phone-based). Leave blank to issue a single-use expiring setup link."
    )

    class Meta:
        model = Priest
        fields = [
            "full_name",
            "phone_number",
            "email",
            "qualifications",
            "religious_tradition",
            "experience_years",
            "languages",
            "city",
            "service_areas",
            "supported_poojas",
            "address",
            "bio",
            "photo",
            "status",
            "admin_notes",
        ]
        widgets = {
            "qualifications": forms.Textarea(attrs={"rows": 2, "class": "form-control"}),
            "address": forms.Textarea(attrs={"rows": 2, "class": "form-control"}),
            "bio": forms.Textarea(attrs={"rows": 3, "class": "form-control"}),
            "admin_notes": forms.Textarea(attrs={"rows": 2, "class": "form-control"}),
            "service_areas": forms.SelectMultiple(attrs={"size": 6, "class": "form-control"}),
            "supported_poojas": forms.SelectMultiple(attrs={"size": 6, "class": "form-control"}),
        }

    def clean_full_name(self):
        name = (self.cleaned_data.get("full_name") or "").strip()
        if len(name) < 2:
            raise ValidationError("Please enter the priest's full name.")
        return name

    def clean_phone_number(self):
        return validate_indian_mobile(self.cleaned_data["phone_number"])

    def clean(self):
        cleaned = super().clean()
        status = cleaned.get("status")
        city = cleaned.get("city")
        qualifications = (cleaned.get("qualifications") or "").strip()
        service_areas = cleaned.get("service_areas")

        if city and not city.is_active:
            self.add_error("city", "Selected operating city is inactive.")

        if service_areas and city:
            mismatch = [sa.name for sa in service_areas if sa.city_id != city.id or not sa.is_active]
            if mismatch:
                self.add_error(
                    "service_areas",
                    f"Service area(s) must be active and inside {city.name}: {', '.join(mismatch)}.",
                )

        if status in ("VERIFIED", "ACTIVE"):
            if not city:
                self.add_error("city", "Primary service city is required before marking a priest Verified or Active.")
            if not qualifications:
                self.add_error("qualifications", "Vedic qualifications must be documented before activating or verifying a priest.")

        return cleaned


class PriestProfileUpdateForm(forms.ModelForm):
    """Priest self-service profile update form."""
    class Meta:
        model = Priest
        fields = ["bio", "languages", "address", "photo"]
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 3, "class": "form-control"}),
            "address": forms.Textarea(attrs={"rows": 2, "class": "form-control"}),
        }


class PriestAvailabilityForm(forms.ModelForm):
    """Form for priests or admins to schedule availability slots."""
    class Meta:
        model = PriestAvailability
        fields = ["date", "start_time", "end_time", "slot_type", "notes"]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date", "class": "form-control"}),
            "start_time": forms.TimeInput(attrs={"type": "time", "class": "form-control"}),
            "end_time": forms.TimeInput(attrs={"type": "time", "class": "form-control"}),
        }

    def clean_date(self):
        d = self.cleaned_data.get("date")
        if d and d < timezone.now().date():
            raise ValidationError("Availability date cannot be in the past.")
        return d


class BookingAssignmentForm(forms.Form):
    """Admin form for assigning an eligible Home Pooja booking to a priest."""
    priest = forms.ModelChoiceField(
        queryset=Priest.objects.none(),
        empty_label="-- Select Verified Vedic Priest --",
        label="Select Vedic Purohit"
    )
    notes = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Special instructions or notes for the priest."}),
        required=False,
        label="Dispatch Notes"
    )
    force_unpaid_override = forms.BooleanField(
        required=False,
        label="Administrative Payment Override (For authorized test or emergency manual billing)",
        help_text="Requires an explicit reason below."
    )
    override_reason = forms.CharField(
        required=False,
        max_length=255,
        label="Override Reason (Mandatory if override checked)"
    )

    def __init__(self, *args, booking=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.booking = booking
        if booking:
            qs = Priest.objects.filter(is_active=True, status__in=["ACTIVE", "VERIFIED"])
            if booking.city:
                qs = qs.filter(city=booking.city) | qs.filter(service_areas__city=booking.city)
            self.fields["priest"].queryset = qs.distinct().order_by("full_name")

    def clean(self):
        cleaned_data = super().clean()
        override = cleaned_data.get("force_unpaid_override")
        reason = cleaned_data.get("override_reason", "").strip()
        if override and not reason:
            self.add_error("override_reason", "An explicit audit reason is required for payment override.")
        return cleaned_data


class AssignmentRejectionForm(forms.Form):
    """Priest form to record operational rejection of an assignment."""
    rejection_reason = forms.CharField(
        widget=forms.Textarea(attrs={
            "rows": 3,
            "placeholder": "Explain reason (e.g. Prior religious commitment, out of station, personal emergency)."
        }),
        required=True,
        label="Reason for Declining Assignment"
    )


# ==============================================================================
# PHASE 9: RITUAL COMPLETION, VIDEO UPLOAD & PRASADAM FORMS
# ==============================================================================

class RitualCompletionForm(forms.Form):
    """Manager/Priest form to record completion of sacred ritual execution."""
    notes = forms.CharField(
        widget=forms.Textarea(attrs={
            "rows": 3,
            "placeholder": "Enter completion details (e.g. Sankalpa recited properly, deity abhishekam completed according to Vedic traditions).",
            "class": "form-control",
        }),
        required=False,
        label="Ritual Execution Remarks"
    )


class RitualVideoUploadForm(forms.Form):
    """Upload form for sacred ritual video recording (max 500 MB)."""
    video_file = forms.FileField(
        required=True,
        label="Sacred Video File (MP4, MOV, MKV, WEBM, AVI; Max 500 MB)",
        widget=forms.FileInput(attrs={"accept": "video/mp4,video/quicktime,video/x-matroska,video/webm,video/x-msvideo", "class": "form-control"}),
    )
    title = forms.CharField(
        max_length=200,
        required=True,
        label="Recording Title",
        initial="Sacred Ritual Recording",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    media_type = forms.ChoiceField(
        choices=RitualVideo.MEDIA_TYPE_CHOICES,
        required=True,
        label="Recording Category",
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    description = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Footage highlights or details for the devotee.", "class": "form-control"}),
        label="Description / Devotee Note"
    )


class PrasadamPreparationForm(forms.Form):
    """Updates physical prasadam preparation and packaging state."""
    preparation_status = forms.ChoiceField(
        choices=PrasadamDispatch.PREPARATION_STATUS_CHOICES,
        required=True,
        label="Preparation Stage",
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    packing_status = forms.ChoiceField(
        choices=PrasadamDispatch.PACKING_STATUS_CHOICES,
        required=True,
        label="Packaging & Sealing Status",
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Preparation notes or temple collection logs.", "class": "form-control"}),
        label="Log Notes"
    )


class PrasadamDispatchForm(forms.Form):
    """Records courier tracking details and marks parcel dispatched."""
    courier_partner = forms.ChoiceField(
        choices=PrasadamDispatch.COURIER_PARTNER_CHOICES,
        required=True,
        label="Authorized Courier Partner",
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    tracking_reference = forms.CharField(
        max_length=100,
        required=True,
        label="Tracking Reference / Consignment No.",
        widget=forms.TextInput(attrs={"placeholder": "e.g. EK123456789IN or DTDC123456", "class": "form-control"}),
    )
    tracking_url = forms.URLField(
        required=False,
        label="Courier Tracking Web URL (Optional)",
        widget=forms.URLInput(attrs={"placeholder": "https://www.indiapost.gov.in/...", "class": "form-control"}),
    )
    expected_delivery_date = forms.DateField(
        required=False,
        label="Expected Delivery Date",
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}),
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Dispatch remarks or packaging seal number.", "class": "form-control"}),
        label="Dispatch Notes"
    )


