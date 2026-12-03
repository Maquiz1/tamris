import datetime

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from users.models import CustomUser


class Command(BaseCommand):
    help = (
        'List (and with --confirm, delete) sign-ups that never confirmed their email and have nothing '
        'attached: no role, no profile, no applications, not staff, not legacy. Shows only, unless --confirm.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--older-than', type=int, default=7, help='Only accounts created more than this many days ago (default 7).')
        parser.add_argument('--confirm', action='store_true', help='Actually delete. Without it, nothing is changed.')

    def handle(self, *args, older_than, confirm, **options):
        cutoff = timezone.now() - datetime.timedelta(days=older_than)
        candidates = (
            CustomUser.objects.filter(
                is_email_verified=False, is_onboarding_complete=False, is_staff=False, is_superuser=False,
                is_legacy=False, role__isnull=True, date_joined__lt=cutoff,
            )
            .filter(applicant_profile__isnull=True, medicine_applications__isnull=True)
            .exclude(additional_roles__isnull=False)
            .distinct()
            .order_by('date_joined')
        )
        total = candidates.count()
        for u in candidates[:200]:
            self.stdout.write(f'  {u.date_joined:%Y-%m-%d %H:%M}  {u.email}')
        if total > 200:
            self.stdout.write(f'  ... and {total - 200} more')
        if not confirm:
            self.stdout.write(self.style.WARNING(
                f'{total} unconfirmed sign-up(s) older than {older_than} days would be deleted. Nothing was changed. '
                f'Run again with --confirm to delete them.'))
            return
        # Hard delete: these accounts never got past the email code, so there is nothing to keep.
        deleted = 0
        for u in list(candidates):
            u.hard_delete()  # the model's delete() is a soft delete; these accounts should not linger
            deleted += 1
        self.stdout.write(self.style.SUCCESS(f'Deleted {deleted} unconfirmed sign-up(s).'))
