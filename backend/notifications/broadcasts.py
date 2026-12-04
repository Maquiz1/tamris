"""
Messages an Admin writes to a group (Administration -> Notifications -> Send a message).

Only active accounts whose email is confirmed receive them: unconfirmed addresses may be wrong,
and bounced emails make the Council's other emails more likely to be marked as spam.
Each person gets their own email (nobody sees the others' addresses), in the Email log as
"Message from the Council". Sending runs in the background; anything left waiting (for example
after a restart) is sent by the send_queued_messages command.
"""
import logging
import threading

from django.conf import settings
from django.db import close_old_connections
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from .models import Broadcast, BroadcastRecipient

log = logging.getLogger('tamris.notifications')
APPLICANT_ROLES = ['Individual Applicant', 'Company Applicant']


def audience_users(audience, roles=()):
    from users.models import CustomUser
    staff_roles = CustomUser.STAFF_ROLES
    base = CustomUser.objects.filter(is_active=True, is_email_verified=True)
    staff_q = Q(is_superuser=True) | Q(role__name__in=staff_roles) | Q(additional_roles__name__in=staff_roles)
    applicant_q = Q(role__name__in=APPLICANT_ROLES)
    if audience == 'staff':
        people = base.filter(staff_q)
    elif audience == 'roles':
        people = base.filter(Q(role__name__in=list(roles)) | Q(additional_roles__name__in=list(roles)))
    elif audience == 'applicants':
        people = base.filter(applicant_q).exclude(staff_q)
    elif audience == 'verified_applicants':
        people = base.filter(applicant_q, registration_status='VERIFIED', is_onboarding_complete=True).exclude(staff_q)
    elif audience == 'everyone':
        people = base.filter(staff_q | applicant_q)
    else:
        people = base.none()
    return people.distinct().order_by('email')


def paragraphs(body):
    return [p.strip() for p in body.replace('\r\n', '\n').split('\n\n') if p.strip()]


def render(broadcast_or_subject, body, user):
    """(text, html) of the email one person receives."""
    subject = getattr(broadcast_or_subject, 'subject', broadcast_or_subject)
    name = user.greeting_name if user is not None else 'there'
    phone = getattr(settings, 'SUPPORT_PHONE', '')
    text = (f'Hello {name},\n\n' + '\n\n'.join(paragraphs(body)) +
            '\n\nTAMRIS - Traditional and Alternative Health Practice Council' + (f'\nPhone: {phone}' if phone else '') +
            '\n\nYou receive this email because you have a TAMRIS account.')
    html = render_to_string('notifications/emails/basic.html', {
        'subject': subject, 'heading': subject, 'name': name, 'email': getattr(user, 'email', ''),
        'paragraphs': paragraphs(body), 'support_phone': phone, 'footer': 'A message from the Council.',
    })
    return text, html


def create(subject, body, audience, roles, by):
    broadcast = Broadcast.objects.create(subject=subject.strip(), body=body.strip(), audience=audience,
                                         roles=list(roles) if audience == 'roles' else [], sent_by=by)
    BroadcastRecipient.objects.bulk_create(
        [BroadcastRecipient(broadcast=broadcast, user=u, email=u.email) for u in audience_users(audience, roles)],
        ignore_conflicts=True)
    return broadcast


def deliver(broadcast):
    """Send to everyone still waiting. Safe to run again: each person is claimed before sending."""
    from .service import email_allowed, send_email
    for recipient in broadcast.recipients.filter(status='pending').select_related('user'):
        if not BroadcastRecipient.objects.filter(pk=recipient.pk, status='pending').update(status='sending'):
            continue  # someone else is sending to this person
        allowed, reason = email_allowed('announcement', recipient.user)
        text, html = render(broadcast, broadcast.body, recipient.user)
        try:
            sent = send_email('announcement', broadcast.subject, text, [recipient.email], html=html, fail_silently=False)
            recipient.status = 'sent' if sent else 'skipped'
            recipient.error_message = '' if sent else (reason or 'Not sent')
        except Exception as exc:
            recipient.status, recipient.error_message = 'failed', str(exc)[:500]
        recipient.sent_at = timezone.now()
        recipient.save(update_fields=['status', 'error_message', 'sent_at'])
    if not broadcast.recipients.filter(status__in=['pending', 'sending']).exists():
        broadcast.status, broadcast.finished_at = 'sent', timezone.now()
        broadcast.save(update_fields=['status', 'finished_at'])


def _run(broadcast_id):
    close_old_connections()
    try:
        deliver(Broadcast.objects.get(pk=broadcast_id))
    except Exception:
        log.exception('Sending message %s stopped', broadcast_id)
    finally:
        close_old_connections()


def start(broadcast):
    """Send in the background so the page answers at once (in the foreground for tests)."""
    if getattr(settings, 'BROADCAST_IN_BACKGROUND', True):
        threading.Thread(target=_run, args=(broadcast.pk,), daemon=True).start()
    else:
        deliver(broadcast)
