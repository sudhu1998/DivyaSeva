from django.core.management.base import BaseCommand
from django.utils import timezone
from seva.reservation_service import release_all_expired_reservations


class Command(BaseCommand):
    help = "Releases all 15-minute temporary booking reservations that have expired without payment."

    def handle(self, *args, **options):
        self.stdout.write(f"[{timezone.now()}] Scanning for expired pending reservations...")
        released_count = release_all_expired_reservations()
        self.stdout.write(
            self.style.SUCCESS(f"Successfully released {released_count} expired booking reservation(s).")
        )
