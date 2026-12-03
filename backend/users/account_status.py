"""
Deactivating and reactivating accounts (Admins only). A deactivated person cannot sign in;
their records and applications stay as they are. Every change is recorded with its reason
(AccountStatusChange) and the person is told by email.
"""
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.urls import reverse

from users.models import AccountStatusChange, CustomUser, LegacyClaim


class StatusError(Exception):
    pass


def _site(path):
    return getattr(settings, 'SITE_URL', 'http://localhost:8000').rstrip('/') + path


def active_admins():
    return CustomUser.objects.filter(is_active=True).filter(
        Q(is_superuser=True) | Q(role__name='Admin') | Q(additional_roles__name='Admin')).distinct()


def check_can_deactivate(target, by):
    if target.pk == by.pk:
        raise StatusError('You cannot deactivate your own account.')
    if target.is_superuser:
        raise StatusError('Superuser accounts are managed in Django admin.')
    if not target.is_active:
        raise StatusError('This account is already deactivated.')
    if target.is_admin and not active_admins().exclude(pk=target.pk).exists():
        raise StatusError('This is the last active Admin account. Give another person the Admin role first.')


def merged_into(target):
    """The account this one was merged into (paper records claimed by a new account), if any."""
    claim = LegacyClaim.objects.filter(legacy_user=target, status='CONFIRMED').select_related('new_user').first()
    return claim.new_user if claim else None


def check_can_reactivate(target):
    if target.is_active:
        raise StatusError('This account is already active.')
    merged = merged_into(target)
    if merged is not None:
        raise StatusError(f'This account was merged into {merged.email} when its paper records were linked; it stays closed.')


def _send(kind, subject, user, heading, paragraphs, box_title='', box='', button_label='', button_url='', after=()):
    from notifications.service import send_email
    context = {
        'subject': subject, 'heading': heading, 'name': user.greeting_name, 'email': user.email,
        'paragraphs': paragraphs, 'box_title': box_title, 'box': box,
        'button_label': button_label, 'button_url': button_url, 'after': list(after),
        'support_phone': getattr(settings, 'SUPPORT_PHONE', ''),
    }
    lines = [f'Hello {user.greeting_name},', ''] + [p + '\n' for p in paragraphs]
    if box:
        lines += [f'{box_title}:', box, '']
    if button_url:
        lines += [f'{button_label}: {button_url}', '']
    lines += [p + '\n' for p in after]
    lines += ['Thank you,', 'TAMRIS - Traditional and Alternative Health Practice Council']
    if context['support_phone']:
        lines += [f"Phone: {context['support_phone']}"]
    try:
        return send_email(kind, subject, '\n'.join(lines), [user.email],
                          html=render_to_string('notifications/emails/basic.html', context), fail_silently=True) > 0
    except Exception:
        return False


@transaction.atomic
def deactivate(target, by, reason):
    reason = (reason or '').strip()
    if not reason:
        raise StatusError('Give the reason. It is recorded and included in the email to the person.')
    check_can_deactivate(target, by)
    target.is_active = False
    target.save(update_fields=['is_active'])
    record = AccountStatusChange.objects.create(user=target, action='deactivated', reason=reason, by=by)
    phone = getattr(settings, 'SUPPORT_PHONE', '')
    record.email_sent = _send(
        'account_deactivated', 'Your TAMRIS account has been deactivated', target,
        'Your account has been deactivated',
        [f'Your TAMRIS account ({target.email}) has been deactivated by the Council, so you can no longer sign in.',
         'Your records and applications are kept as they are.'],
        box_title='Reason', box=reason,
        after=[f'If you think this is a mistake, or you would like the account reopened, reply to this email'
               + (f' or call the Council on {phone}.' if phone else '.')],
    )
    record.save(update_fields=['email_sent'])
    return record


@transaction.atomic
def reactivate(target, by, note=''):
    check_can_reactivate(target)
    target.is_active = True
    target.save(update_fields=['is_active'])
    note = (note or '').strip()
    record = AccountStatusChange.objects.create(user=target, action='reactivated', reason=note, by=by)
    record.email_sent = _send(
        'account_reactivated', 'Your TAMRIS account is active again', target,
        'Your account is active again',
        [f'Your TAMRIS account ({target.email}) has been reactivated. You can sign in again with your email '
         f'address or username and your password.'],
        box_title='Note from the Council' if note else '', box=note,
        button_label='Sign in to TAMRIS', button_url=_site(reverse('users:frontend_login')),
        after=[f"If you have forgotten your password, set a new one here: {_site(reverse('users:password_reset'))}"],
    )
    record.save(update_fields=['email_sent'])
    return record
