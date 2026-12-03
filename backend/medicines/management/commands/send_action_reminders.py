import logging
from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from medicines.waiting import all_waiting
from notifications.models import WaitingItem
from notifications.service import email_allowed, send_email
from users.emails import send_tamris_sms, staff_emails

log = logging.getLogger('tamris.notifications')

REMINDER_DAYS = [7, 14, 30]
ESCALATE_AT = 30   # at 30 days the Admins are copied on staff reminders


def admin_emails():
    from users.models import CustomUser
    superusers = CustomUser.objects.filter(is_superuser=True, is_active=True).values_list('email', flat=True)
    return list(dict.fromkeys(staff_emails(['Admin']) + list(superusers)))


def staff_recipients(waiting, mark):
    emails = [p.email for p in waiting.people if p.email]
    if not emails and waiting.roles:
        emails = staff_emails(waiting.roles) or admin_emails()  # nobody holds the role: tell the Admins
    if mark >= ESCALATE_AT:
        emails += admin_emails()
    return list(dict.fromkeys(e for e in emails if e))


class Command(BaseCommand):
    help = ('Remind applicants and staff of anything waiting for them at the same step for 7, 14 and 30 days. '
            'Run once a day. Each reminder is sent once per step; when the item moves on, the count starts again.')

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='List the reminders that would go out; send and save nothing.')

    def handle(self, *args, **options):
        dry = options['dry_run']
        now = timezone.now()
        tracked = {w.item: w for w in WaitingItem.objects.all()}
        seen = set()
        to_applicants = defaultdict(list)   # user -> [(waiting, days)]
        to_staff = defaultdict(list)        # email -> [(waiting, days, mark)]
        changed = []

        for waiting in all_waiting():
            seen.add(waiting.item)
            row = tracked.get(waiting.item)
            if row is None or row.stage != waiting.stage:
                row = row or WaitingItem(item=waiting.item)
                row.stage, row.waiting_since, row.reminders_sent = waiting.stage, waiting.since, []  # may be in the future (inspection date)
                changed.append(row)
            days = (now - row.waiting_since).days
            due = [d for d in REMINDER_DAYS if days >= d and d not in row.reminders_sent]
            if not due:
                continue
            mark = max(due)
            row.reminders_sent = list(row.reminders_sent) + due  # one reminder even if several were missed
            if row not in changed:
                changed.append(row)
            if waiting.for_applicant:
                to_applicants[waiting.applicant].append((waiting, days))
            else:
                for email in staff_recipients(waiting, mark):
                    to_staff[email].append((waiting, days, mark))

        if dry:
            for user, items in to_applicants.items():
                off = '' if email_allowed('action_reminder', user)[0] else ' (switched off: will not be sent)'
                self.stdout.write(f'Applicant {user.email}{off}:')
                for waiting, days in items:
                    self.stdout.write(f'  - {waiting.task} ({days} days)')
            for email, items in to_staff.items():
                self.stdout.write(f'Staff {email}:')
                for waiting, days, mark in items:
                    self.stdout.write(f'  - {waiting.task} ({days} days)')
            self.stdout.write(self.style.SUCCESS(
                f'Dry run: {len(to_applicants)} applicant(s) and {len(to_staff)} staff member(s) would get a reminder. Nothing sent.'))
            return

        with transaction.atomic():
            for row in changed:
                row.save()
            WaitingItem.objects.exclude(item__in=seen).delete()  # moved on or finished

        for user, items in to_applicants.items():
            self.remind_applicant(user, items)
        for email, items in to_staff.items():
            self.remind_staff(email, items)
        self.stdout.write(self.style.SUCCESS(
            f'Reminders: {len(to_applicants)} applicant(s), {len(to_staff)} staff member(s).'))

    def remind_applicant(self, user, items):
        lines = '\n'.join(f'- {w.task} (waiting {days} days)\n  {w.url}' for w, days in items)
        subject = ('TAMRIS - Reminder: ' + items[0][0].task) if len(items) == 1 else f'TAMRIS - Reminder: {len(items)} steps are waiting for you'
        body = (
            f'Hello {user.greeting_name},\n\n'
            f'This is waiting for you in TAMRIS:\n\n{lines}\n\n'
            f'Please sign in to TAMRIS to continue. If you have already done this, you can ignore this email.\n\n'
            f'Thank you,\nTAMRIS System\n\n'
            f'You can switch off reminders in TAMRIS under Account settings.'
        )
        try:
            send_email('action_reminder', subject[:200], body, [user.email])
        except Exception:
            log.exception('Action reminder to %s failed', user.email)
        first = items[0][0].task
        more = f' and {len(items) - 1} more' if len(items) > 1 else ''
        send_tamris_sms('action_reminder', user, f'TAMRIS reminder: {first[:90]}{more}. Please sign in to TAMRIS.')

    def remind_staff(self, email, items):
        lines = '\n'.join(f'- {w.task} (waiting {days} days)\n  {w.url}' for w, days, mark in items)
        late = any(mark >= ESCALATE_AT for w, days, mark in items)
        subject = f'TAMRIS - Reminder: {len(items)} item(s) waiting for the Council' + (' (30 days or more)' if late else '')
        note = ('\nItems waiting 30 days or more are also sent to the Admins.\n' if late else '')
        body = (
            f'Hello,\n\n'
            f'These have been waiting at the same step for a week or more:\n\n{lines}\n{note}\n'
            f'Please sign in to TAMRIS to deal with them, or pass them to a colleague.\n\n'
            f'Thank you,\nTAMRIS System\n\n'
            f'Reminders go out after 7, 14 and 30 days. You can switch them off under Account settings.'
        )
        try:
            send_email('staff_reminder', subject, body, [email])
        except Exception:
            log.exception('Staff reminder to %s failed', email)
