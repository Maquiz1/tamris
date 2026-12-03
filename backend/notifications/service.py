"""
One way to send every email and SMS, so the switches and each person's preferences always apply
and everything is logged.

    send_email(kind, subject, body, recipients, html=None)
    send_sms(kind, text, user=None, phone=None)

Essential kinds (codes, password reset, account details) are always sent. Other kinds are held
back when they are switched off system-wide (Administration -> Notifications) or when the
person switched them off (Account settings, or an admin on their profile); held-back messages
are logged as "Not sent" with the reason.
"""
import logging

from django.conf import settings
from email.utils import formataddr, make_msgid, parseaddr

from django.core.mail import EmailMultiAlternatives

from . import kinds, sms as sms_provider
from .models import EmailLog, NotificationPreference, NotificationSettings, NotificationSwitch, SmsLog

log = logging.getLogger('tamris.notifications')
KIND_HEADER = 'X-TAMRIS-Kind'


def switch_for(kind_key):
    """The system-wide switch; kinds never saved yet use the defaults (email on, SMS off)."""
    return NotificationSwitch.objects.filter(kind=kind_key).first() or NotificationSwitch(kind=kind_key)


def _preference(user):
    if user is None or not getattr(user, 'pk', None):
        return None
    return NotificationPreference.objects.filter(user=user).first()


def email_allowed(kind_key, user=None):
    """(allowed, reason it is not)."""
    kind = kinds.get(kind_key)
    if kind is None or kind.essential:
        return True, ''
    if not switch_for(kind_key).email_enabled:
        return False, 'Switched off for everyone (Notifications settings)'
    pref = _preference(user)
    if pref:
        if kind.summary and not pref.summaries_enabled:
            return False, 'This person switched off reminders and summaries'
        if not kind.summary and not pref.email_enabled:
            return False, 'This person switched off emails'
    return True, ''


def sms_allowed(kind_key, user=None):
    kind = kinds.get(kind_key)
    if kind is None or not kind.sms:
        return False, 'This message is not sent by SMS'
    if kind.essential:
        return True, ''
    if not switch_for(kind_key).sms_enabled:
        return False, 'SMS switched off for this message (Notifications settings)'
    pref = _preference(user)
    if pref and not pref.sms_enabled:
        return False, 'This person switched off SMS'
    return True, ''


def _user_by_email(email):
    from users.models import CustomUser
    return CustomUser.objects.filter(email__iexact=email).first()


def sender():
    """'TAMRIS <info@tamris.org>': a display name with the address, as mail providers expect."""
    name, address = parseaddr(getattr(settings, 'DEFAULT_FROM_EMAIL', '') or 'noreply@tamris.go.tz')
    return formataddr((name or getattr(settings, 'EMAIL_FROM_NAME', 'TAMRIS'), address))


def _reply_to():
    reply = getattr(settings, 'EMAIL_REPLY_TO', '')
    return [reply] if reply else None


def _headers(kind):
    """Headers that help emails reach the inbox rather than spam:
    a Message-ID on the sending domain (not the container's name), and for reminders and
    summaries a List-Unsubscribe link to the page where people switch them off."""
    domain = parseaddr(sender())[1].rpartition('@')[2] or None
    headers = {KIND_HEADER: kind, 'Message-ID': make_msgid(domain=domain)}
    k = kinds.get(kind)
    if k and k.summary:
        from django.urls import reverse
        site = getattr(settings, 'SITE_URL', '').rstrip('/')
        if site.startswith('http'):
            headers['List-Unsubscribe'] = f"<{site}{reverse('users:account_settings')}>"
    return headers


def send_email(kind, subject, body, recipients, html=None, fail_silently=True, force=False):
    """One email per recipient (nobody sees the others' addresses). Returns how many were sent.
    force: ignore the switches (an admin's test)."""
    sent = 0
    for address in dict.fromkeys(r for r in recipients if r):
        user = _user_by_email(address)
        allowed, reason = (True, '') if force else email_allowed(kind, user)
        if not allowed:
            EmailLog.objects.create(recipient=address, subject=subject[:255], kind=kind, status='skipped', error_message=reason, user=user)
            continue
        message = EmailMultiAlternatives(subject=subject, body=body, to=[address], headers=_headers(kind),
                                         from_email=sender(), reply_to=_reply_to())
        if html:
            message.attach_alternative(html, 'text/html')
        try:
            sent += message.send(fail_silently=False)
        except Exception:
            log.exception('Email "%s" to %s failed', subject, address)
            if not fail_silently:
                raise
    return sent


def user_phone(user):
    """The person's mobile number, or '' (also '' when only confirmed numbers may be used and theirs is not)."""
    if user is None:
        return ''
    phone = getattr(user, 'phone_number', '') or ''
    if not phone:
        profile = getattr(user, 'applicant_profile', None)
        contact = getattr(profile, 'contact', None) if profile is not None else None
        phone = getattr(contact, 'mobile_phone', '') or ''
    if phone and NotificationSettings.load().sms_verified_only and not getattr(user, 'is_phone_verified', False):
        return ''
    return phone


def send_sms(kind, text, user=None, phone=None):
    """Send one SMS and log it. Never raises. Returns the SmsLog row, or None when there is no number."""
    allowed, reason = sms_allowed(kind, user)
    number = phone or user_phone(user)
    if not allowed:
        if number:  # only log held-back SMS for people who could have received one
            return SmsLog.objects.create(phone=str(number)[:20], message=text, kind=kind, status='skipped', error_message=reason, user=user)
        return None
    if not number:
        return None
    entry = SmsLog.objects.create(phone=str(number)[:20], message=text, kind=kind, status='sending', user=user)
    try:
        msisdn = sms_provider.to_msisdn(number)
        if not msisdn:
            raise sms_provider.SmsError(f'Not a Tanzanian mobile number: {number}')
        entry.phone = msisdn
        entry.provider, entry.provider_message_id = sms_provider.deliver(msisdn, text)
        entry.status = 'sent'
    except Exception as exc:
        log.warning('SMS %s to %s failed: %s', kind, number, exc)
        entry.status = 'failed'
        entry.error_message = str(exc)
    entry.save()
    return entry
