from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        'List (and with --confirm, delete) sign-ups that never confirmed their email and have nothing '
        'attached: no role, no profile, no applications, not staff, not legacy. Shows only, unless --confirm.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--older-than', type=int, default=7, help='Only accounts created more than this many days ago (default 7).')
        parser.add_argument('--confirm', action='store_true', help='Actually delete. Without it, nothing is changed.')

    def handle(self, *args, older_than, confirm, **options):
        from users.cleanup import deletable_signups, delete_signups
        candidates = deletable_signups(older_than)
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
        deleted = delete_signups(candidates)
        self.stdout.write(self.style.SUCCESS(f'Deleted {deleted} unconfirmed sign-up(s).'))
