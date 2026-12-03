"""
Email backend that records every email in the Email log, then hands it to the real backend
(settings.EMAIL_DELIVERY_BACKEND: SMTP on the server, console in development).
It catches every email, including Django's own password-reset emails.
"""
import logging

from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.backends.base import BaseEmailBackend

log = logging.getLogger('tamris.notifications')


class LoggingEmailBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently)
        # The real backend always raises, so the failure reason can be logged; this backend decides whether to pass it on.
        self.inner = get_connection(settings.EMAIL_DELIVERY_BACKEND, fail_silently=False, **kwargs)

    def open(self):
        return self.inner.open()

    def close(self):
        return self.inner.close()

    def send_messages(self, email_messages):
        from .service import KIND_HEADER
        sent = 0
        for message in email_messages or []:
            kind = (message.extra_headers or {}).pop(KIND_HEADER, '') if message.extra_headers else ''
            error = ''
            try:
                count = self.inner.send_messages([message]) or 0
            except Exception as exc:
                count, error = 0, str(exc) or exc.__class__.__name__
                self._record(message, kind, 'failed', error)
                if not self.fail_silently:
                    raise
                continue
            self._record(message, kind, 'sent' if count else 'failed', '' if count else 'The mail server did not accept it')
            sent += count
        return sent

    @staticmethod
    def _record(message, kind, status, error):
        try:
            from users.models import CustomUser
            from .models import EmailLog
            if not kind and 'password' in (message.subject or '').lower():
                kind = 'password_reset'
            for address in list(message.to or []) + list(message.cc or []) + list(message.bcc or []):
                EmailLog.objects.create(
                    recipient=address[:254], subject=(message.subject or '')[:255], kind=kind, status=status,
                    error_message=error, user=CustomUser.objects.filter(email__iexact=address).first())
        except Exception:  # logging must never stop an email
            log.exception('Could not record an email in the log')
