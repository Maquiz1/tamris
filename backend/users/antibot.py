"""
Light protection for the public registration form against automated sign-ups.

Real people never notice it:
- a hidden "website" field that only bots fill in,
- a signed timestamp: a form sent back within a few seconds of being shown was not typed by a person,
- a limit on sign-ups from one network address per hour.
"""
import logging
import time

from django.core import signing
from django.core.cache import cache

log = logging.getLogger('tamris.antibot')

HONEYPOT_FIELD = 'website'
TOKEN_FIELD = 'form_token'
MIN_SECONDS = 3
MAX_AGE = 2 * 60 * 60
SIGNUPS_PER_HOUR = 5
_SALT = 'tamris.register'


def new_token():
    return signing.dumps({'t': time.time()}, salt=_SALT)


def client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '')


def check(request):
    """Return None if the submission looks human, otherwise a short reason (for the log)."""
    if request.POST.get(HONEYPOT_FIELD):
        return 'hidden field filled'
    try:
        data = signing.loads(request.POST.get(TOKEN_FIELD, ''), salt=_SALT, max_age=MAX_AGE)
    except signing.BadSignature:
        return 'missing or expired form token'
    if time.time() - float(data.get('t', 0)) < MIN_SECONDS:
        return 'sent too fast'
    key = f'signup-rate:{client_ip(request)}'
    count = cache.get(key, 0)
    if count >= SIGNUPS_PER_HOUR:
        return 'too many sign-ups from this address'
    return None


def record_signup(request):
    key = f'signup-rate:{client_ip(request)}'
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, 60 * 60)


def log_blocked(request, reason):
    log.warning('Registration blocked (%s) from %s for %s', reason, client_ip(request), request.POST.get('email', ''))
