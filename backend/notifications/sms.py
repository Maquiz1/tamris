"""
Sending SMS through NextSMS (messaging-service.co.tz) or Africa's Talking. Same approach as
LogBook and Herbal. Settings come from .env:

  SMS_BACKEND      console (default: recorded in the SMS log, nothing is sent) | nextsms | africastalking
  SMS_TEST_MODE    True: the provider's test endpoint / sandbox, nothing is delivered
  NEXTSMS_API_TOKEN, or NEXTSMS_USERNAME and NEXTSMS_PASSWORD; NEXTSMS_SENDER_ID
  AT_USERNAME, AT_API_KEY, AT_SENDER_ID
"""
import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings

NEXTSMS_URLS = {
    ('v2', False): 'https://messaging-service.co.tz/api/sms/v2/text/single',
    ('v2', True): 'https://messaging-service.co.tz/api/sms/v2/test/text/single',
    ('v1', False): 'https://messaging-service.co.tz/api/sms/v1/text/single',
    ('v1', True): 'https://messaging-service.co.tz/api/sms/v1/test/text/single',
}
NEXTSMS_FAILED_GROUPS = {'REJECTED', 'FAILED', 'UNDELIVERABLE', 'EXPIRED'}
AT_URLS = {False: 'https://api.africastalking.com/version1/messaging', True: 'https://api.sandbox.africastalking.com/version1/messaging'}
AT_ACCEPTED_CODES = {100, 101, 102}
TIMEOUT = 15


class SmsError(Exception):
    pass


def backend():
    return getattr(settings, 'SMS_BACKEND', 'console') or 'console'


def test_mode():
    return bool(getattr(settings, 'SMS_TEST_MODE', False))


def provider_name():
    return {'nextsms': 'NextSMS', 'africastalking': "Africa's Talking"}.get(backend(), 'Not connected (log only)')


def sender_id():
    return getattr(settings, 'AT_SENDER_ID', '') if backend() == 'africastalking' else getattr(settings, 'NEXTSMS_SENDER_ID', '')


def to_msisdn(phone):
    """A Tanzanian mobile number as 255XXXXXXXXX, or None if it is not one."""
    digits = re.sub(r'\D', '', str(phone or ''))
    if digits.startswith('0') and len(digits) == 10:
        digits = '255' + digits[1:]
    elif len(digits) == 9:
        digits = '255' + digits
    return digits if re.fullmatch(r'255[67]\d{8}', digits) else None


def _request(provider, url, data, headers):
    request = urllib.request.Request(url, data=data, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.status, response.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except urllib.error.URLError as e:
        raise SmsError(f'Could not reach {provider}: {e.reason}')
    except TimeoutError:
        raise SmsError(f'{provider} did not answer within {TIMEOUT} seconds; the SMS may or may not have been sent.')


def _send_nextsms(msisdn, text):
    token = getattr(settings, 'NEXTSMS_API_TOKEN', '')
    username, password = getattr(settings, 'NEXTSMS_USERNAME', ''), getattr(settings, 'NEXTSMS_PASSWORD', '')
    headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
    if token:
        version = 'v2'
        headers['Authorization'] = f'Bearer {token}'
    elif username and password:
        version = 'v1'
        headers['Authorization'] = 'Basic ' + base64.b64encode(f'{username}:{password}'.encode()).decode()
    else:
        raise SmsError('NextSMS is not set up: add NEXTSMS_API_TOKEN (or NEXTSMS_USERNAME and NEXTSMS_PASSWORD) to .env.')
    body = json.dumps({'from': sender_id(), 'to': msisdn, 'text': text}).encode()
    status, reply = _request('NextSMS', NEXTSMS_URLS[(version, test_mode())], body, headers)
    if status >= 400:
        raise SmsError(f'NextSMS HTTP {status}: {reply[:300]}')
    try:
        result = (json.loads(reply).get('messages') or [{}])[0]
    except ValueError:
        raise SmsError(f'NextSMS returned an unexpected reply: {reply[:300]}')
    state = result.get('status') or {}
    if state.get('groupName') in NEXTSMS_FAILED_GROUPS:
        raise SmsError(f"NextSMS {state.get('name') or state.get('groupName')}: {state.get('description', '')} (sender name: {sender_id() or '-'})")
    return str(result.get('messageId', ''))


def _send_africastalking(msisdn, text):
    username = 'sandbox' if test_mode() else getattr(settings, 'AT_USERNAME', '')
    api_key = getattr(settings, 'AT_API_KEY', '')
    if not (username and api_key):
        raise SmsError("Africa's Talking is not set up: add AT_USERNAME and AT_API_KEY to .env.")
    fields = {'username': username, 'to': f'+{msisdn}', 'message': text}
    if sender_id():
        fields['from'] = sender_id()
    status, reply = _request("Africa's Talking", AT_URLS[test_mode()], urllib.parse.urlencode(fields).encode(),
                             {'apiKey': api_key, 'Accept': 'application/json', 'Content-Type': 'application/x-www-form-urlencoded'})
    if status == 401:
        raise SmsError("Africa's Talking HTTP 401: wrong username or API key")
    if status >= 400:
        raise SmsError(f"Africa's Talking HTTP {status}: {reply[:300]}")
    try:
        data = json.loads(reply).get('SMSMessageData') or {}
    except ValueError:
        raise SmsError(f"Africa's Talking returned an unexpected reply: {reply[:300]}")
    recipients = data.get('Recipients') or []
    if not recipients:
        raise SmsError(f"Africa's Talking: {data.get('Message') or 'no recipient accepted'}")
    first = recipients[0]
    if first.get('statusCode') not in AT_ACCEPTED_CODES:
        raise SmsError(f"Africa's Talking {first.get('status')} (code {first.get('statusCode')})")
    return str(first.get('messageId', ''))


def deliver(msisdn, text):
    """Send one SMS through the configured provider. Returns (provider, message id); raises SmsError."""
    name = backend()
    if name == 'nextsms':
        return 'nextsms', _send_nextsms(msisdn, text)
    if name == 'africastalking':
        return 'africastalking', _send_africastalking(msisdn, text)
    return 'console', ''
