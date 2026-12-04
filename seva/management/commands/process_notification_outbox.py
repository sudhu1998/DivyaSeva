"""
DivyaSeva — Management Command: process_notification_outbox (Phase 8).
Scans for queued or retryable failed notifications in the PostgreSQL outbox and dispatches them.
Provides safe retry handling, idempotency checks, and operational logging.
"""

from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db.models import F

from seva.models import NotificationLog
from seva.notification_service import dispatch_notification


class Command(BaseCommand):
    help = "Processes pending and retryable queued notifications from the outbox."

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=50,
            help="Maximum number of notifications to process in one execution run."
        )

    def handle(self, *args, **options):
        limit = options["limit"]
        self.stdout.write(self.style.NOTICE(f"[{timezone.now()}] Scanning for queued notifications (limit={limit})..."))

        # Find queued or failed notifications that have not exceeded max_retries
        pending_qs = NotificationLog.objects.filter(
            status__in=["QUEUED", "FAILED"],
            attempt_count__lt=F("max_retries")
        ).order_by("created_at")[:limit]

        pending_ids = list(pending_qs.values_list("id", flat=True))
        if not pending_ids:
            self.stdout.write(self.style.SUCCESS("No pending notifications in outbox."))
            return

        self.stdout.write(f"Found {len(pending_ids)} notification(s) to dispatch.")
        succeeded = 0
        failed = 0

        for notif_id in pending_ids:
            res = dispatch_notification(notif_id)
            if res and res.status == "SENT":
                succeeded += 1
            else:
                failed += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Completed outbox run: {succeeded} sent successfully, {failed} failed/retry scheduled."
            )
        )
