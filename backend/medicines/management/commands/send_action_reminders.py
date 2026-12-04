import logging
from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from notifications import reminders
from notifications.service import email_allowed, send_email
from users.emails import send_tamris_sms, staff_emails

log = logging.getLogger('tamris.notifications')


def admin_emails():
    from users.models import CustomUser
    superusers = CustomUser.objects.filter(is_superuser=True, is_active=True, is_email_verified=True).values_list('email', flat=True)
    return list(dict.fromkeys(staff_emails(['Admin']) + list(superusers)))


def staff_recipients(waiting, mark):
    emails = [p.email for p in waiting.people if p.email and p.is_email_verified]
    if not emails and waiting.roles:
        emails = staff_emails(waiting.roles) or admin_emails()  # nobody holds the role: tell the Admins
    if mark >= reminders.ESCALATE_AT:
        emails += admin_emails()
    return list(dict.fromkeys(e for e in emails if e))


class Command(BaseCommand):
    help = ('Remind applicants and staff of anything waiting at the same step: after 7, 14 and 30 days, then every '
            '30 days until it moves on. Run once a day. Items an Admin paused are skipped; drafts and unfinished '
            'profiles pause by themselves after 90 days (see Administration -> Notifications -> Waiting work).')

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='List the reminders that would go out; send and save nothing.')

    def handle(self, *args, **options):
        dry = options['dry_run']
        now = timezone.now()
        to_applicants = defaultdict(list)   # user -> [(waiting, days)]
        to_staff = defaultdict(list)        # email -> [(waiting, days, mark)]
        paused = auto_paused = 0

        with transaction.atomic():
            for row, waiting in reminders.sync(save=not dry):
                if row.paused:
                    paused += 1
                    continue
                if reminders.should_auto_pause(row, now):
                    auto_paused += 1
                    if dry:
                        self.stdout.write(f'Would pause (no response after {reminders.AUTO_PAUSE_AFTER} days): {waiting.task} - {waiting.who}')
                    else:
                        reminders.pause(row, reminders.AUTO_PAUSE_REASON, auto=True)
                    continue
                days = reminders.days_waiting(row, now)
                due = [m for m in reminders.marks_until(days) if m not in row.reminders_sent]
                if not due:
                    continue
                mark = max(due)
                if not dry:
                    row.reminders_sent = list(row.reminders_sent) + due  # one reminder even if several were missed
                    row.last_reminder_at = now
                    row.save(update_fields=['reminders_sent', 'last_reminder_at', 'updated_at'])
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
                f'Dry run: {len(to_applicants)} applicant(s) and {len(to_staff)} staff member(s) would get a reminder; '
                f'{auto_paused} would be paused; {paused} already paused. Nothing sent.'))
            return

        for user, items in to_applicants.items():
            self.remind_applicant(user, items)
        for email, items in to_staff.items():
            self.remind_staff(email, items)
        self.stdout.write(self.style.SUCCESS(
            f'Reminders: {len(to_applicants)} applicant(s), {len(to_staff)} staff member(s); '
            f'{auto_paused} paused after {reminders.AUTO_PAUSE_AFTER} days; {paused} paused by an Admin.'))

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
        late = any(mark >= reminders.ESCALATE_AT for w, days, mark in items)
        subject = f'TAMRIS - Reminder: {len(items)} item(s) waiting for the Council' + (' (30 days or more)' if late else '')
        note = ('\nItems waiting 30 days or more are also sent to the Admins.\n' if late else '')
        body = (
            f'Hello,\n\n'
            f'These have been waiting at the same step for a week or more:\n\n{lines}\n{note}\n'
            f'Please sign in to TAMRIS to deal with them, or pass them to a colleague.\n\n'
            f'Thank you,\nTAMRIS System\n\n'
            f'Reminders go out after 7, 14 and 30 days, then every 30 days until the item moves on. '
            f'You can switch them off under Account settings.'
        )
        try:
            send_email('staff_reminder', subject, body, [email])
        except Exception:
            log.exception('Staff reminder to %s failed', email)
