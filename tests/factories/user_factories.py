"""
Synthetic user, role, and priest factories for isolated Playwright E2E tests.
All records exist strictly inside Django's temporary test PostgreSQL database.
"""

from django.contrib.auth.models import User
from django.core.management import call_command

from seva.models import CustomerProfile, Priest

TEST_PASSWORD = "E2ETest@Password123!"

_USER_SEQ = 0


def _next_seq():
    global _USER_SEQ
    _USER_SEQ += 1
    return _USER_SEQ


def create_customer(
    username=None,
    email=None,
    phone_number=None,
    first_name="Asha",
    last_name="Devotee",
    default_city=None,
    default_address="12, Temple Street, Basavanagudi, Bengaluru",
    whatsapp_opt_in=True,
    password=TEST_PASSWORD,
):
    seq = _next_seq()
    uname = username or f"e2e_cust_{seq}"
    mail = email or f"{uname}@e2e.example.com"
    phone = phone_number if phone_number is not None else f"98450{10000 + seq:05d}"

    user = User.objects.create_user(
        username=uname,
        email=mail,
        password=password,
        first_name=first_name,
        last_name=last_name,
        is_staff=False,
        is_superuser=False,
    )
    profile = CustomerProfile.objects.create(
        user=user,
        phone_number=phone,
        default_city=default_city,
        default_address=default_address,
        whatsapp_opt_in=whatsapp_opt_in,
    )
    return user, profile


def create_manager(
    username=None,
    email=None,
    password=TEST_PASSWORD,
):
    seq = _next_seq()
    uname = username or f"e2e_mgr_{seq}"
    mail = email or f"{uname}@e2e.example.com"
    user = User.objects.create_user(
        username=uname,
        email=mail,
        password=password,
        first_name="Operations",
        last_name="Manager",
        is_staff=True,
        is_superuser=False,
    )
    call_command("setup_manager_role", assign_user=uname)
    return user


def create_superuser(
    username=None,
    email=None,
    password=TEST_PASSWORD,
):
    seq = _next_seq()
    uname = username or f"e2e_super_{seq}"
    mail = email or f"{uname}@e2e.example.com"
    return User.objects.create_superuser(
        username=uname,
        email=mail,
        password=password,
    )


def create_priest(
    city,
    service_areas=None,
    full_name=None,
    username=None,
    phone_number=None,
    email=None,
    status="ACTIVE",
    is_verified=True,
    is_active=True,
    password=TEST_PASSWORD,
):
    seq = _next_seq()
    uname = username or f"e2e_priest_{seq}"
    mail = email or f"{uname}@e2e.example.com"
    phone = phone_number or f"97400{20000 + seq:05d}"
    name = full_name or f"Synthetic Acharya {seq}"

    user = User.objects.create_user(
        username=uname,
        email=mail,
        password=password,
        first_name=name,
        is_staff=False,
        is_superuser=False,
    )
    priest = Priest.objects.create(
        user=user,
        full_name=name,
        phone_number=phone,
        email=mail,
        city=city,
        qualifications="Krishna Yajurveda (Synthetic Test Fixture)",
        religious_tradition="Smartha",
        experience_years=12,
        languages="Kannada, Sanskrit, English",
        status=status,
        is_verified=is_verified,
        is_active=is_active,
    )
    if service_areas:
        priest.service_areas.add(*service_areas)
    return user, priest
