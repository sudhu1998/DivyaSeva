"""
Synthetic catalogue & schedule factories for isolated Playwright E2E tests.
All fixtures create clearly marked synthetic data exclusively inside Django's test DB.
"""

from datetime import time, timedelta
from decimal import Decimal
from django.utils import timezone

from seva.models import (
    City,
    ServiceArea,
    Temple,
    TempleSeva,
    TempleSevaAvailability,
    HomePooja,
    PriestAvailability,
)

_CAT_SEQ = 0


def _next_seq():
    global _CAT_SEQ
    _CAT_SEQ += 1
    return _CAT_SEQ


def future_date(days=7):
    return timezone.now().date() + timedelta(days=days)


def create_city(name="Bengaluru", code=None, state="Karnataka", is_active=True):
    seq = _next_seq()
    if code is None:
        code = "BLR" if name == "Bengaluru" else ("MYS" if name == "Mysuru" else f"C{seq:03d}")
    city, _ = City.objects.get_or_create(
        code=code,
        defaults={"name": name, "state": state, "is_active": is_active},
    )
    if city.name != name or city.is_active != is_active:
        city.name = name
        city.is_active = is_active
        city.save(update_fields=["name", "is_active"])
    return city


def create_service_area(city, name=None, pincode="560004", is_active=True):
    seq = _next_seq()
    area_name = name or f"E2E Locality {seq}"
    return ServiceArea.objects.create(
        city=city,
        name=area_name,
        pincode=pincode,
        is_active=is_active,
    )


def create_temple(
    city,
    service_area=None,
    name=None,
    deity="Sri Ganesha (E2E Fixture)",
    address="Synthetic Temple Street, Karnataka",
    status="ACTIVE",
    is_verified=True,
    is_active=True,
):
    seq = _next_seq()
    return Temple.objects.create(
        name=name or f"[E2E Test] Sri Ganapathy Temple {seq}",
        city=city,
        service_area=service_area,
        deity=deity,
        address=address,
        contact_person="E2E Trustee",
        contact_phone="9845000001",
        status=status,
        is_verified=is_verified,
        is_active=is_active,
    )


def create_temple_seva(
    temple,
    title=None,
    category="ARCHANA",
    description="Synthetic E2E test seva for automated verification.",
    duration_minutes=45,
    base_price=Decimal("501.00"),
    is_prasad_available=True,
    prasad_extra_charge=Decimal("150.00"),
    includes_video_recording=True,
    is_active=True,
):
    seq = _next_seq()
    return TempleSeva.objects.create(
        temple=temple,
        title=title or f"[E2E Test] Sankalpa Archana {seq}",
        category=category,
        description=description,
        significance="Synthetic test significance",
        duration_minutes=duration_minutes,
        base_price=base_price,
        is_prasad_available=is_prasad_available,
        prasad_extra_charge=prasad_extra_charge,
        includes_video_recording=includes_video_recording,
        is_active=is_active,
    )


def create_seva_availability(
    temple_seva,
    avail_date=None,
    max_bookings=5,
    booked_count=0,
    is_open=True,
):
    return TempleSevaAvailability.objects.create(
        temple_seva=temple_seva,
        date=avail_date or future_date(7),
        max_bookings=max_bookings,
        booked_count=booked_count,
        is_open=is_open,
    )


def create_home_pooja(
    title=None,
    category="VRATA",
    purpose="Synthetic test home ceremony for automated E2E verification.",
    samagri_list="Kalasha, Flowers, Betel Leaves (E2E Fixture)",
    approximate_duration_minutes=120,
    base_price=Decimal("3500.00"),
    includes_video_recording=False,
    service_areas=None,
    is_active=True,
):
    seq = _next_seq()
    pooja = HomePooja.objects.create(
        title=title or f"[E2E Test] Satyanarayana Vrata {seq}",
        category=category,
        purpose=purpose,
        samagri_list=samagri_list,
        approximate_duration_minutes=approximate_duration_minutes,
        base_price=base_price,
        includes_video_recording=includes_video_recording,
        is_active=is_active,
    )
    if service_areas:
        pooja.service_areas.add(*service_areas)
    return pooja


def create_priest_availability(
    priest,
    avail_date=None,
    start_time=time(7, 0),
    end_time=time(12, 0),
    slot_type="AVAILABLE",
    is_booked=False,
):
    return PriestAvailability.objects.create(
        priest=priest,
        date=avail_date or future_date(7),
        start_time=start_time,
        end_time=end_time,
        slot_type=slot_type,
        is_booked=is_booked,
    )


def make_synthetic_mp4_bytes():
    """
    Produces minimal valid MP4/ftyp header bytes matching RitualVideo validator
    (box size + 'ftypisom') strictly for isolated upload/streaming verification.
    """
    header = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2mp41"
    mdat = b"\x00\x00\x00\x20mdat" + (b"E2E_SYNTHETIC_RITUAL_VIDEO_" * 32)
    return header + mdat
