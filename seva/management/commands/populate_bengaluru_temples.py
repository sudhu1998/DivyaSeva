"""
DivyaSeva — Idempotent Bengaluru Temple Catalogue Population Command.
Adds the 10 approved Bengaluru temples to PostgreSQL without duplicating records
or inventing unverified details (addresses, phone numbers, photos, descriptions, or sevas).
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from seva.models import City, Temple, TempleSeva


BENGALURU_TEMPLES = [
    "Angalaparameshwari Temple",
    "Venkateshwara Temple",
    "Ayyappa Temple",
    "Kaveramma Temple",
    "Lakshmi Temple",
    "Ganapathy Temple",
    "Subramanya Temple",
    "Nagadevathe Temple",
    "Navagraha Temple",
    "Anjaneya Temple",
]


class Command(BaseCommand):
    help = "Idempotently populates the 10 verified, active Bengaluru temples in DivyaSeva."

    def handle(self, *args, **options):
        with transaction.atomic():
            bengaluru = City.objects.filter(name__iexact="Bengaluru").first()
            city_reused = False

            if bengaluru:
                city_reused = True
                updated_fields = []
                if not bengaluru.is_active:
                    bengaluru.is_active = True
                    updated_fields.append("is_active")
                if not bengaluru.state:
                    bengaluru.state = "Karnataka"
                    updated_fields.append("state")
                if updated_fields:
                    bengaluru.save(update_fields=updated_fields)
            else:
                bengaluru = City.objects.create(
                    name="Bengaluru",
                    state="Karnataka",
                    code="BLR",
                    is_active=True,
                )

            created_temples = []
            reused_temples = []

            for temple_name in BENGALURU_TEMPLES:
                existing = Temple.objects.filter(
                    city=bengaluru,
                    name__iexact=temple_name,
                ).first()

                if existing:
                    # Ensure verified/active publication state without overwriting existing manager edits
                    needs_save = False
                    if existing.status != "ACTIVE" or not existing.is_verified or not existing.is_active:
                        existing.status = "ACTIVE"
                        existing.is_verified = True
                        existing.is_active = True
                        needs_save = True
                    if needs_save:
                        existing.save()
                    reused_temples.append(existing)
                else:
                    temple = Temple.objects.create(
                        city=bengaluru,
                        name=temple_name,
                        deity="",
                        address="",
                        description="",
                        contact_person="",
                        contact_phone="",
                        status="ACTIVE",
                        is_verified=True,
                        is_active=True,
                        admin_notes=(
                            "Bengaluru Temple Catalogue entry added cleanly. Street address, "
                            "deity details, contact information, and temple-specific sevas are "
                            "pending manager configuration."
                        ),
                    )
                    created_temples.append(temple)

            active_seva_count = TempleSeva.objects.filter(is_active=True).count()

        self.stdout.write(
            self.style.SUCCESS(
                f"Bengaluru city: {'REUSED' if city_reused else 'CREATED'} "
                f"(id={bengaluru.id}, name={bengaluru.name}, code={bengaluru.code})"
            )
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Temples summary -> Created: {len(created_temples)}, Reused: {len(reused_temples)}"
            )
        )
        for temple in created_temples + reused_temples:
            seva_count = temple.sevas.filter(is_active=True).count()
            self.stdout.write(
                f"  - ID {temple.id}: {temple.name} "
                f"(status={temple.status}, verified={temple.is_verified}, active={temple.is_active}, sevas={seva_count})"
            )
        self.stdout.write(
            f"Existing active TempleSeva records in database: {active_seva_count}"
        )
