"""
Light protection for the public registration form against automated sign-ups.

Real people never notice it:
- a hidden "website" field that only bots fill in,
- a signed timestamp: a form sent back within a few seconds of being shown was not typed by a person,
- a limit on sign-ups from one network address per hour,
- a picture CAPTCHA: five letters drawn as an image that the person types back.

The CAPTCHA needs no outside service or keys. The letters are never sent to the browser as
text: they are derived from a random number with the server's secret key, and each picture
can be used once.
"""
import base64
import hashlib
import hmac
import io
import logging
import random
import secrets
import time

from django.conf import settings
from django.core import signing
from django.core.cache import cache

log = logging.getLogger('tamris.antibot')

HONEYPOT_FIELD = 'website'
TOKEN_FIELD = 'form_token'
CAPTCHA_FIELD = 'captcha'
CAPTCHA_LENGTH = 5
CAPTCHA_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'  # no 0/O or 1/I, which people confuse
MIN_SECONDS = 3
MAX_AGE = 2 * 60 * 60
SIGNUPS_PER_HOUR = 5
_SALT = 'tamris.register'
CAPTCHA_WRONG = 'wrong CAPTCHA'


def new_token():
    return signing.dumps({'t': time.time(), 'n': secrets.token_hex(12)}, salt=_SALT)


def captcha_answer(nonce):
    digest = hmac.new(settings.SECRET_KEY.encode(), f'captcha:{nonce}'.encode(), hashlib.sha256).digest()
    return ''.join(CAPTCHA_ALPHABET[b % len(CAPTCHA_ALPHABET)] for b in digest[:CAPTCHA_LENGTH])


def _token_data(token):
    return signing.loads(token, salt=_SALT, max_age=MAX_AGE)


def _font(size):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow without scalable default font
        return ImageFont.load_default()


def captcha_image(token):
    """The CAPTCHA picture for this form token, as a data: URL to put straight in <img src>."""
    from PIL import Image, ImageDraw, ImageFilter
    text = captcha_answer(_token_data(token)['n'])
    rnd = random.Random()
    width, height = 190, 64
    image = Image.new('RGB', (width, height), (244, 247, 250))
    draw = ImageDraw.Draw(image)
    for _ in range(6):  # background lines
        draw.line([(rnd.randint(0, width), rnd.randint(0, height)) for _ in range(2)],
                  fill=(rnd.randint(150, 200), rnd.randint(160, 210), rnd.randint(170, 220)), width=1)
    x = 6
    for ch in text:
        glyph = Image.new('RGBA', (44, 56), (0, 0, 0, 0))
        ImageDraw.Draw(glyph).text((8, 4), ch, font=_font(rnd.randint(32, 38)),
                                   fill=(rnd.randint(10, 60), rnd.randint(40, 90), rnd.randint(80, 130), 255))
        glyph = glyph.rotate(rnd.uniform(-18, 18), resample=Image.BICUBIC, expand=False)
        image.paste(glyph, (x, rnd.randint(0, 8)), glyph)
        x += rnd.randint(31, 34)
    for _ in range(2):  # lines across the letters
        draw.line([(0, rnd.randint(15, height - 15)), (width, rnd.randint(15, height - 15))],
                  fill=(60, 90, 130), width=2)
    for _ in range(250):
        draw.point((rnd.randint(0, width - 1), rnd.randint(0, height - 1)), fill=(rnd.randint(80, 200),) * 3)
    image = image.filter(ImageFilter.SMOOTH)
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    return 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode()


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
        data = _token_data(request.POST.get(TOKEN_FIELD, ''))
    except signing.BadSignature:
        return 'missing or expired form token'
    if time.time() - float(data.get('t', 0)) < MIN_SECONDS:
        return 'sent too fast'
    nonce = data.get('n')
    if not nonce:
        return 'form token without CAPTCHA'
    typed = ''.join(request.POST.get(CAPTCHA_FIELD, '').split()).upper()
    if not hmac.compare_digest(typed, captcha_answer(nonce)):
        return CAPTCHA_WRONG
    if not cache.add(f'captcha-used:{nonce}', 1, MAX_AGE):
        return 'CAPTCHA picture used twice'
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
