import logging

from django.core.management.base import BaseCommand, CommandError
from django.template.loader import render_to_string
from django.utils import timezone

from reports import monthly
from notifications.service import email_allowed, send_email
from reports.models import MonthlySummarySent

log = logging.getLogger('tamris.monthly')


class Command(BaseCommand):
    help = ("Email everyone last month's summary for their role. Run on the first day of each month. "
            "Each person gets at most one summary per month, so running it again sends nothing new.")

    def add_arguments(self, parser):
        parser.add_argument('--month', help='Month to summarise, as YYYY-MM. Default: last month.')
        parser.add_argument('--dry-run', action='store_true', help='Show who would get a summary and what it says; send nothing.')
        parser.add_argument('--email', help='Only this person (for a test). Their earlier summary for the month is ignored.')

    def handle(self, *args, **options):
        if options['month']:
            try:
                start, end = monthly.month_of(options['month'])
            except ValueError:
                raise CommandError('Use --month YYYY-MM, for example --month 2026-11')
            if end >= timezone.localdate():
                raise CommandError(f'{start:%B %Y} has not finished yet.')
        else:
            start, end = monthly.previous_month()

        people = monthly.recipients()
        if options['email']:
            # A test can go to any active account, superusers included (they get the Admin summary)
            from users.models import CustomUser
            people = CustomUser.objects.filter(email__iexact=options['email'], is_active=True)
            if not people.exists():
                raise CommandError(f"No active account for {options['email']}.")
        else:
            already = MonthlySummarySent.objects.filter(month=start).values_list('user_id', flat=True)
            had = people.filter(pk__in=list(already)).count()
            if had:
                self.stdout.write(f'{had} already had their {start:%B %Y} summary: not sent again.')
            people = people.exclude(pk__in=list(already))
            left_out = list(monthly.staff_left_out().values_list('email', flat=True))
            if left_out:
                self.stdout.write(self.style.WARNING(
                    'Not included, email not confirmed yet (they must sign in once to activate their account): ' + ', '.join(left_out)))

        dry = options['dry_run']
        label = f'{start:%B %Y}'
        generated = timezone.localtime().strftime('%d %B %Y, %H:%M')
        sent = skipped = failed = 0
        for user in people:
            blocks = monthly.blocks_for(user, start, end)
            if not blocks:
                skipped += 1
                continue
            if dry:
                off = '' if options['email'] or email_allowed('monthly_summary', user)[0] else ' (switched off: will not be sent)'
                self.stdout.write(f"{user.email}: {', '.join(b['title'] for b in blocks)}{off}")
                sent += 1
                continue
            test = bool(options['email'])
            if not test and not email_allowed('monthly_summary', user)[0]:
                send_email('monthly_summary', f'TAMRIS summary for {label}', '', [user.email])  # logs it as not sent, with the reason
                self.stdout.write(f'Not sent to {user.email}: switched off')
                skipped += 1
                continue
            context = {'name': user.greeting_name, 'blocks': blocks, 'month_label': label, 'month_end': end, 'generated': generated}
            try:
                send_email('monthly_summary', f'TAMRIS summary for {label}',
                           render_to_string('reports/emails/monthly_summary.txt', context), [user.email],
                           html=render_to_string('reports/emails/monthly_summary.html', context), fail_silently=False, force=test)
            except Exception as exc:  # one bad address must not stop everyone else's summary
                failed += 1
                log.warning('Monthly summary for %s not sent: %s', user.email, exc)
                self.stdout.write(self.style.ERROR(f'Failed for {user.email}: {exc}'))
                continue
            MonthlySummarySent.objects.get_or_create(user=user, month=start)
            self.stdout.write(f'Sent to {user.email}')
            sent += 1

        verb = 'would be sent' if dry else 'sent'
        self.stdout.write(self.style.SUCCESS(
            f'{label}: {sent} {verb}, {skipped} with nothing to report or switched off' + (f', {failed} failed (see log)' if failed else '') +
            ('. Nothing was sent.' if dry else '.')))
