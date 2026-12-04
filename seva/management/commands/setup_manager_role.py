"""
DivyaSeva — Setup Dedicated Manager Role.
Configures the 'Manager' Django auth Group with operational permissions.
Managers receive operational staff access without superuser privileges.
"""

from django.core.management.base import BaseCommand
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from seva.models import (
    Temple,
    TempleSeva,
    TempleSevaAvailability,
    HomePooja,
    Priest,
    PriestAvailability,
    Booking,
    BookingAssignment,
    OperationalAuditLog,
    RitualVideo,
    PrasadamDispatch,
    ServicePriceAuditLog,
    ContactEnquiry,
)


class Command(BaseCommand):
    help = "Creates the 'Manager' role/group with granular operational permissions (no superuser access)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--assign-user",
            type=str,
            help="Username to assign to the Manager role (sets is_staff=True, is_superuser=False).",
        )

    def handle(self, *args, **options):
        group, created = Group.objects.get_or_create(name="Manager")
        if created:
            self.stdout.write(self.style.SUCCESS("Created 'Manager' Group."))
        else:
            self.stdout.write("Existing 'Manager' Group found. Updating permissions...")

        # Models and their permitted actions for operational Manager
        models_and_actions = [
            (Temple, ["add", "change", "view"]),
            (TempleSeva, ["add", "change", "view"]),
            (TempleSevaAvailability, ["add", "change", "view"]),
            (HomePooja, ["add", "change", "view"]),
            (Priest, ["view", "change"]),
            (PriestAvailability, ["add", "change", "view"]),
            (Booking, ["view", "change"]),  # Can view and update status, cannot delete
            (BookingAssignment, ["add", "change", "view"]),
            (OperationalAuditLog, ["view"]),
            (RitualVideo, ["add", "change", "view"]),
            (PrasadamDispatch, ["add", "change", "view"]),
            (ServicePriceAuditLog, ["view"]),
            (ContactEnquiry, ["view", "change"]),
        ]

        assigned_perms = []
        for model_cls, actions in models_and_actions:
            ct = ContentType.objects.get_for_model(model_cls)
            for action in actions:
                codename = f"{action}_{model_cls._meta.model_name}"
                try:
                    perm = Permission.objects.get(content_type=ct, codename=codename)
                    group.permissions.add(perm)
                    assigned_perms.append(codename)
                except Permission.DoesNotExist:
                    pass

        self.stdout.write(
            self.style.SUCCESS(f"Configured {len(assigned_perms)} granular operational permissions for 'Manager' group.")
        )

        assign_user = options.get("assign_user")
        if assign_user:
            from django.contrib.auth import get_user_model
            User = get_user_model()
            try:
                user = User.objects.get(username=assign_user)
                user.groups.add(group)
                user.is_staff = True
                user.is_superuser = False  # Strictly ensure manager is NOT superuser
                user.save(update_fields=["is_staff", "is_superuser"])
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Assigned user '{assign_user}' to 'Manager' group (is_staff=True, is_superuser=False)."
                    )
                )
            except User.DoesNotExist:
                self.stderr.write(f"User '{assign_user}' not found.")
