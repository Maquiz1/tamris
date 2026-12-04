"""
The sidebar menu, by role.

One place decides what each person sees in the menu. Every rule here matches
the check in the view the link opens, so nobody is shown a link that only sends
them back to their dashboard (users.tests.SidebarMenuTests checks this for every role).

build_menu() returns sections:
    [{'title': 'Evaluation', 'items': [item, ...]}, ...]
and each item is
    {'label', 'icon', 'url', 'badge', 'tone', 'children': [{'label', 'url', 'badge', 'tone'}]}
Sections and groups with nothing visible in them are left out.
"""
from django.urls import reverse

from reports.views.utils import REPORT_ACCESS


def _url(name, query='', *args):
    return reverse(name, args=args) + query


def _item(label, icon, url=None, badge=0, tone='brand', children=None):
    children = [c for c in (children or []) if c]
    if url is None and not children:
        return None
    if url is None:  # a group: its badge is the sum of its children's
        badge = badge or sum(c['badge'] or 0 for c in children)
    return {'label': label, 'icon': icon, 'url': url, 'badge': badge or 0, 'tone': tone, 'children': children}


def _child(label, url, badge=0, tone='brand'):
    return {'label': label, 'url': url, 'badge': badge or 0, 'tone': tone}


def _section(title, *items):
    items = [i for i in items if i]
    return {'title': title, 'items': items} if items else None


def _can_report(user, name):
    return user.is_superuser or REPORT_ACCESS[name](user)


def staff_menu(user, c):
    """c: the badge counts from users.context_processors."""
    admin = user.is_admin
    evaluator = user.is_evaluator or admin
    inspections = user.is_inspector or evaluator
    registrar = user.is_registrar or admin
    clerk = user.is_data_clerk or admin
    finance = user.is_finance or admin
    applicants_list = admin or user.is_evaluator or user.is_registrar or user.is_data_clerk

    sections = [
        _section(None, _item('Dashboard', 'ri-home-5-line', _url('users:dashboard'))),

        _section(
            'Applicants',
            evaluator and _item('Profiles to verify', 'ri-user-follow-line', _url('users:staff_registration_list'), c['reviews'], 'amber'),
            applicants_list and _item('All applicants', 'ri-group-line', _url('users:applicant_users_list')),
        ),

        _section(
            'Evaluation',
            evaluator and _item('Preliminary screening', 'ri-file-search-line', _url('medicines:staff_preliminary_list'), c['preliminary'], 'amber'),
            evaluator and _item('Scientific evaluation', 'ri-flask-line', _url('medicines:staff_scientific_list'), c['scientific'], 'sky'),
            inspections and _item('Inspections', 'ri-calendar-check-line', children=[
                _child('To schedule', _url('medicines:inspection_dashboard', '?tab=pending'), c['scheduling'], 'red'),
                _child('Scheduled', _url('medicines:inspection_dashboard', '?tab=scheduled')),
                _child('Reports submitted', _url('medicines:inspection_dashboard', '?tab=reports')),
                _child('All inspections', _url('medicines:inspection_dashboard', '?tab=all')),
            ]),
        ),

        _section(
            'Registrar',
            registrar and _item('Registrar desk', 'ri-quill-pen-line', _url('medicines:registrar_dashboard')),
            registrar and _item('Final approvals', 'ri-checkbox-circle-line', _url('medicines:final_approval_list'), c['final'], 'green'),
            registrar and _item('Legacy certificates', 'ri-file-shield-2-line', _url('medicines:legacy_verification_list'), c['legacy'], 'amber'),
            registrar and _item('Link requests', 'ri-links-line', _url('medicines:claim_list'), c['claims'], 'sky'),
        ),

        _section(
            'Paper records',
            clerk and _item('Legacy records', 'ri-archive-drawer-line', _url('medicines:legacy_dashboard'), c['returned'], 'red'),
            clerk and _item('Add applicant', 'ri-user-add-line', _url('medicines:legacy_applicant_create')),
            clerk and _item('Add medicine record', 'ri-file-add-line', _url('medicines:legacy_medicine_create')),
        ),

        _section(
            'Finance',
            finance and _item('Payment verification', 'ri-secure-payment-line', _url('medicines:staff_payment_list'), c['payments'], 'red'),
            finance and _item('Fees', 'ri-price-tag-3-line', _url('medicines:finance_fee_configuration')),
        ),

        _section(
            'Reports',
            _can_report(user, 'board') and _item('Board report', 'ri-presentation-line', _url('reports:board')),
            _can_report(user, 'dashboard') and _item('Reports overview', 'ri-bar-chart-box-line', _url('reports:dashboard')),
            _item('Registers', 'ri-book-2-line', children=[
                _can_report(user, 'medicines') and _child('Listed medicines', _url('reports:medicines', '?type=LISTING')),
                _can_report(user, 'medicines') and _child('Registered Category II', _url('reports:medicines', '?type=CATEGORY_II')),
                _can_report(user, 'renewals') and _child('Renewals due', _url('reports:renewals')),
            ]),
            _item('Activity', 'ri-pulse-line', children=[
                _can_report(user, 'applications') and _child('Applications', _url('reports:applications')),
                _can_report(user, 'evaluations') and _child('Evaluations', _url('reports:evaluations')),
                _can_report(user, 'inspections') and _child('Inspections', _url('reports:inspections')),
                _can_report(user, 'users') and _child('Users', _url('reports:users')),
            ]),
            _item('Money', 'ri-money-dollar-circle-line', children=[
                _can_report(user, 'payments') and _child('Payments', _url('reports:payments')),
                _can_report(user, 'revenue') and _child('Revenue by month', _url('reports:revenue')),
            ]),
        ),

        _section(
            'Administration',
            admin and _item('Staff accounts', 'ri-team-line', _url('users:system_users_list')),
            admin and _item('System settings', 'ri-settings-3-line', _url('medicines:system_settings')),
            admin and _item('Notifications', 'ri-notification-3-line', children=[
                _child('Settings', _url('notifications:settings')),
                _child('Waiting work', _url('notifications:waiting_work')),
                _child('Send a message', _url('notifications:messages')),
                _child('Email log', _url('notifications:email_log')),
                _child('SMS log', _url('notifications:sms_log')),
            ]),
            user.is_superuser and _item('Django admin', 'ri-shield-user-line', _url('admin:index')),
        ),

        _section('Resources', _item('Forms & documents', 'ri-folder-open-line', _url('resources:list'))),
        _section('My account', _item('Account settings', 'ri-user-settings-line', _url('users:account_settings'))),
    ]
    return [s for s in sections if s]


def applicant_menu(user, c):
    verified = user.registration_status == 'VERIFIED'
    has_profile = user.is_applicant
    sections = [
        _section(None, _item('Dashboard', 'ri-home-5-line', _url('users:dashboard'))),
        has_profile and _section(
            'My work',
            _item('Needs my action', 'ri-task-line', _url('medicines:applicant_applications', '?filter=tasks_all'), c.get('my_tasks_all_count'), 'red'),
            _item('My applications', 'ri-folder-open-line', _url('medicines:applicant_applications', '?filter=apps_all')),
        ),
        has_profile and verified and _section(
            'Apply',
            _item('List a medicine', 'ri-file-list-3-line', _url('medicines:initiate_application', '', 'LISTING')),
            _item('Register Category II', 'ri-file-add-line', _url('medicines:initiate_application', '', 'CATEGORY_II')),
        ),
        has_profile and _section(
            'Records',
            _item('Payments', 'ri-bank-card-line', _url('medicines:applicant_payment_list')),
            _item('Letters & certificates', 'ri-medal-line', _url('medicines:applicant_certificate_list')),
            _item('My reports', 'ri-bar-chart-2-line', _url('medicines:applicant_reports')),
        ),
        _section('Resources', _item('Forms & documents', 'ri-folder-open-line', _url('resources:list'))),
        _section(
            'My account',
            _item('My profile', 'ri-profile-line', _url('users:onboarding')),
            _item('Account settings', 'ri-user-settings-line', _url('users:account_settings')),
        ),
    ]
    return [s for s in sections if s]


def build_menu(user, counts):
    if user.is_staff_member:
        return staff_menu(user, counts)
    return applicant_menu(user, counts)
