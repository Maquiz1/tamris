"""
Every kind of message TAMRIS sends, in one list.

essential: needed to use the system (sign-in codes, account activation, password reset).
           Always sent: they cannot be switched off, globally or per person.
sms:       this kind can also go out as an SMS (to applicants with a phone number).
summary:   a reminder or summary rather than a step in someone's work; people who switch
           off "reminders and summaries" stop getting these but still get their work emails.
"""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Kind:
    key: str
    label: str
    audience: str          # 'applicants', 'staff' or 'everyone'
    group: str
    essential: bool = False
    sms: bool = False
    summary: bool = False


KINDS = [
    # Accounts and sign-in
    Kind('otp', 'Email confirmation code', 'everyone', 'Accounts and sign-in', essential=True),
    Kind('phone_otp', 'Phone confirmation code (SMS)', 'everyone', 'Accounts and sign-in', essential=True, sms=True),
    Kind('password_reset', 'Password reset link', 'everyone', 'Accounts and sign-in', essential=True),
    Kind('account_created', 'New staff account details', 'staff', 'Accounts and sign-in', essential=True),
    Kind('legacy_invitation', 'Invitation for paper-record holders', 'applicants', 'Accounts and sign-in', essential=True),
    Kind('account_deactivated', 'Account deactivated by an Admin (with the reason)', 'everyone', 'Accounts and sign-in', essential=True),
    Kind('account_reactivated', 'Account reactivated (with the sign-in link)', 'everyone', 'Accounts and sign-in', essential=True),

    # To applicants
    Kind('registration_status', 'Profile verified or returned', 'applicants', 'To applicants', sms=True),
    Kind('application_status', 'Application moved to a new step', 'applicants', 'To applicants', sms=True),
    Kind('inspection_scheduled', 'Inspection date set', 'everyone', 'To applicants', sms=True),
    Kind('renewal_reminder', 'Certificate expires soon (90, 30, 7 days)', 'applicants', 'To applicants', sms=True, summary=True),
    Kind('certificate_expired', 'Certificate has expired', 'everyone', 'To applicants', sms=True),
    Kind('claim_decision', 'Request to link paper records decided', 'applicants', 'To applicants'),
    Kind('action_reminder', 'Reminder: a step waits for the applicant (7, 14, 30 days, then monthly)', 'applicants', 'To applicants', sms=True, summary=True),

    # To Council staff
    Kind('new_registration', 'New applicant profile to verify', 'staff', 'To Council staff'),
    Kind('payment_submitted', 'Payment submitted, to verify', 'staff', 'To Council staff'),
    Kind('payment_verified', 'Payment verified, application can move on', 'staff', 'To Council staff'),
    Kind('ready_for_inspection', 'Inspection fee paid, ready to inspect', 'staff', 'To Council staff'),
    Kind('inspection_report', 'Inspection report submitted', 'staff', 'To Council staff'),
    Kind('resubmitted', 'Applicant resubmitted corrections', 'staff', 'To Council staff'),
    Kind('ready_for_approval', 'Certificate waiting for Registrar approval', 'staff', 'To Council staff'),
    Kind('number_clash', 'Certificate number already used', 'staff', 'To Council staff'),
    Kind('legacy_entered', 'Paper record entered, to verify', 'staff', 'To Council staff'),
    Kind('legacy_returned', 'Paper record returned to the Data Clerk', 'staff', 'To Council staff'),
    Kind('claim_requested', 'Request to link paper records', 'staff', 'To Council staff'),
    Kind('staff_reminder', 'Reminder: work waiting for staff (7, 14, 30 days, then monthly; Admins copied from 30)', 'staff', 'To Council staff', summary=True),

    # Written by an Admin (Notifications -> Send a message)
    Kind('announcement', 'Message from the Council (written by an Admin)', 'everyone', 'Messages from the Council'),

    # Summaries
    Kind('monthly_summary', 'Monthly summary (1st of each month)', 'everyone', 'Summaries', summary=True),

    # Sent by an admin from the Notifications page to check the set-up; not listed there as a switch
    Kind('test', 'Test message', 'staff', 'Tests', essential=True, sms=True),
]

BY_KEY = {k.key: k for k in KINDS}
GROUPS = [g for g in dict.fromkeys(k.group for k in KINDS) if g != 'Tests']
SWITCHABLE = [k for k in KINDS if k.group != 'Tests']


def get(key):
    return BY_KEY.get(key)


def label(key):
    kind = BY_KEY.get(key)
    return kind.label if kind else (key or 'Other').replace('_', ' ').capitalize()


def short_label(key):
    """The label without its explanation in brackets, for log tables and filters:
    'Monthly summary (1st of each month)' -> 'Monthly summary'."""
    return re.sub(r'\s*\(.*\)\s*$', '', label(key))
