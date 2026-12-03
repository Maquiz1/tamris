"""
Monthly summary emails: on the first day of each month, everyone gets last month's
figures for the work they do.

Each role adds one block to the email; a person with several roles gets one email
with a block for each. Applicants get a summary of their own applications, and only
when they have applications. Everything here only reads.

Block: {'title', 'intro', 'rows': [(label, value, hint)], 'link': (label, url) or None}
"""
import datetime

from django.conf import settings
from django.db.models import Q, Sum
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.utils import timezone

from medicines.models import InspectionSchedule, MedicineApplication, Payment
from reports import metrics
from reports.views.payments import RECEIVED, ZERO
from users.models import CustomUser, LegacyClaim


def previous_month(today=None):
    """(first day, last day) of the month before `today`."""
    today = today or timezone.localdate()
    end = today.replace(day=1) - datetime.timedelta(days=1)
    return end.replace(day=1), end


def month_of(value):
    """'2026-11' -> (1 Nov 2026, 30 Nov 2026)."""
    start = datetime.datetime.strptime(value, '%Y-%m').date()
    end = (start + datetime.timedelta(days=32)).replace(day=1) - datetime.timedelta(days=1)
    return start, end


def site_link(name, query=''):
    return getattr(settings, 'SITE_URL', 'http://localhost:8000').rstrip('/') + reverse(name) + query


def money(value):
    return f"TZS {value or 0:,.0f}"


def _row(label, value, hint=''):
    return (label, value, hint)


def _dt(start, end):
    return metrics._dt_range(start, end)


# ── Blocks by role ──────────────────────────────────────────────────────────

def council_block(start, end):
    """Admin and Committee: how the Council did last month, and what is waiting."""
    f = metrics.period_figures(start, end)
    reg = metrics.register_snapshot()
    pipeline, total = metrics.pipeline_now()
    council_waiting = sum(r['count'] for r in pipeline if r['council'])
    late = sum(r['over_30'] for r in pipeline if r['council'])
    rows = [
        _row('Applications received', f['applications_received']),
        _row('Certificates issued', f['certificates_issued'], f"{f['issued_listing']} listing, {f['issued_category_ii']} Category II"),
        _row('Applications rejected', f['rejected']),
        _row('Approval rate', f"{f['approval_rate']}%" if f['approval_rate'] is not None else '–'),
        _row('Revenue received', money(f['revenue'])),
        _row('Median days to certificate', f['median_days'] if f['median_days'] is not None else '–'),
        _row('New applicant accounts', f['new_applicants']),
        _row('Renewals paid', f['renewals']),
        _row('Waiting for the Council now', council_waiting, f"{late} waiting more than 30 days" if late else ''),
        _row('Valid certificates on the register', reg['valid'], f"{reg['expiring_90']} expire in the next 90 days"),
    ]
    return {'title': 'Council overview', 'intro': 'The headline figures for the month.', 'rows': rows,
            'link': ('Open the Board Report', site_link('reports:board', '?period=custom&start_date=%s&end_date=%s' % (start, end)))}


def evaluator_block(user, start, end):
    s, e = _dt(start, end)
    apps = MedicineApplication.objects.filter(is_legacy=False, is_void=False)
    rows = [
        _row('Applications received', apps.filter(submitted_at__range=(s, e)).count()),
        _row('Inspection reports received', InspectionSchedule.objects.filter(status='COMPLETED', updated_at__range=(s, e)).count()),
        _row('Sent to the Registrar', apps.filter(status__in=['PENDING_FINAL_APPROVAL', 'FULL_REGISTRATION'], updated_at__range=(s, e)).count()),
        _row('Applicant profiles waiting for verification now', CustomUser.objects.filter(
            is_onboarding_complete=True, registration_status='PENDING', role__name__in=['Individual Applicant', 'Company Applicant']).count()),
        _row('Waiting for preliminary screening now', apps.filter(status='UNDER_REVIEW').count()),
        _row('Waiting for scientific evaluation now', apps.filter(status__in=['PRELIMINARY_APPROVED', 'INSPECTION_COMPLETED'])
             .exclude(application_type='CATEGORY_II', status='PRELIMINARY_APPROVED').count()),
    ]
    return {'title': 'Evaluation', 'intro': 'Applications moving through evaluation.', 'rows': rows,
            'link': ('Open preliminary screening', site_link('medicines:staff_preliminary_list'))}


def inspector_block(user, start, end):
    s, e = _dt(start, end)
    mine = InspectionSchedule.objects.filter(assigned_inspectors=user)
    done = mine.filter(status='COMPLETED', updated_at__range=(s, e))
    upcoming = mine.filter(status='SCHEDULED', start_date_time__gte=timezone.now()).order_by('start_date_time')
    first = upcoming.select_related('application').first()
    rows = [
        _row('Inspections you completed', done.count(), f"{done.filter(gmp_compliant=True).count()} found compliant" if done.exists() else ''),
        _row('Your inspections coming up', upcoming.count(),
             f"Next: {first.application.medicine_name}, {timezone.localtime(first.start_date_time):%d %b %Y}" if first else ''),
        _row('All inspections scheduled now', InspectionSchedule.objects.filter(status='SCHEDULED').count()),
    ]
    return {'title': 'Inspections', 'intro': 'Your inspection work.', 'rows': rows,
            'link': ('Open inspections', site_link('medicines:inspection_dashboard', '?tab=scheduled'))}


def finance_block(user, start, end):
    s, e = _dt(start, end)
    verified = Payment.objects.filter(is_verified=True, paid_before_system=False, verified_at__range=(s, e))
    service = metrics.revenue_by_service(start, end)
    waiting = Payment.objects.filter(is_verified=False, control_number__isnull=False).exclude(control_number='')
    rows = [
        _row('Payments verified', verified.count(), f"{verified.filter(verified_by=user).count()} by you"),
        _row('Revenue received', money(verified.aggregate(v=Coalesce(Sum(RECEIVED), ZERO))['v']),
             f"Listing {money(service['listing'])}, Category II {money(service['category_ii'])}"),
        _row('Payments waiting for verification now', waiting.count()),
        _row('Fees requested but not yet paid', money(service['outstanding'])),
    ]
    return {'title': 'Finance', 'intro': 'Payments and revenue.', 'rows': rows,
            'link': ('Open payment verification', site_link('medicines:staff_payment_list'))}


def registrar_block(user, start, end):
    s, e = _dt(start, end)
    legacy = MedicineApplication.all_objects.filter(is_legacy=True, is_void=False)
    reg = metrics.register_snapshot()
    rows = [
        _row('Certificates approved', MedicineApplication.objects.filter(final_approved_at__range=(s, e), is_legacy=False).count()),
        _row('Paper certificates verified', legacy.filter(legacy_verified_at__range=(s, e)).count()),
        _row('Waiting for your approval now', MedicineApplication.objects.filter(status='PENDING_FINAL_APPROVAL').count()),
        _row('Paper certificates to verify now', legacy.filter(legacy_verification_status='PENDING').count()),
        _row('Link requests waiting now', LegacyClaim.objects.filter(status='PENDING').count()),
        _row('Certificates expiring in the next 90 days', reg['expiring_90'], f"{reg['expired']} already expired"),
    ]
    return {'title': 'Registrar', 'intro': 'Approvals and the register.', 'rows': rows,
            'link': ('Open the Registrar desk', site_link('medicines:registrar_dashboard'))}


def clerk_block(user, start, end):
    s, e = _dt(start, end)
    mine = MedicineApplication.all_objects.filter(is_legacy=True, is_void=False, legacy_entered_by=user)
    progress = metrics.legacy_progress()
    rows = [
        _row('Paper records you entered', mine.filter(created_at__range=(s, e)).count()),
        _row('Your records verified by the Registrar', mine.filter(legacy_verified_at__range=(s, e)).count()),
        _row('Your records returned for correction now', mine.filter(legacy_verification_status='RETURNED').count()),
        _row('All paper records entered so far', progress['total'], f"{progress['verified']} verified, {progress['pending']} waiting"),
    ]
    return {'title': 'Paper records', 'intro': 'Entering the paper register.', 'rows': rows,
            'link': ('Open legacy records', site_link('medicines:legacy_dashboard'))}


def applicant_block(user, start, end):
    """None when the applicant has no applications: nothing to tell them."""
    from medicines.views.applicant import visible_applications
    s, e = _dt(start, end)
    apps = visible_applications(user).exclude(status='DRAFT')
    if not apps.exists():
        return None
    today = timezone.localdate()
    action = [a for a in visible_applications(user).prefetch_related('payments') if a.requires_applicant_action]
    in_progress = apps.exclude(status__in=['FULL_REGISTRATION', 'REJECTED'])
    expiring = apps.filter(status='FULL_REGISTRATION', certificate_expires_on__range=(today, today + datetime.timedelta(days=90)))
    paid = Payment.objects.filter(application__applicant=user, is_verified=True, verified_at__range=(s, e))
    rows = [
        _row('Applications submitted', apps.filter(submitted_at__range=(s, e)).count()),
        _row('Certificates issued to you', apps.filter(certificate_issued_on__range=(start, end)).count()),
        _row('Payments confirmed', paid.count(), money(paid.aggregate(v=Coalesce(Sum(RECEIVED), ZERO))['v']) if paid.exists() else ''),
        _row('Applications in progress', in_progress.count()),
        _row('Waiting for your action', len(action), 'Please sign in to continue them' if action else ''),
        _row('Certificates expiring in the next 90 days', expiring.count(), 'Renew them in TAMRIS' if expiring.exists() else ''),
    ]
    return {'title': 'Your applications', 'intro': 'Where your medicines stand.', 'rows': rows,
            'link': ('Open my applications', site_link('medicines:applicant_applications', '?filter=apps_all'))}


def blocks_for(user, start, end):
    """The blocks for one person, in a fixed order, each role once."""
    blocks = []
    if user.is_admin or user.is_committee:
        blocks.append(council_block(start, end))
    if user.is_registrar:
        blocks.append(registrar_block(user, start, end))
    if user.is_evaluator:
        blocks.append(evaluator_block(user, start, end))
    if user.is_inspector:
        blocks.append(inspector_block(user, start, end))
    if user.is_finance:
        blocks.append(finance_block(user, start, end))
    if user.is_data_clerk:
        blocks.append(clerk_block(user, start, end))
    if not user.is_staff_member:
        block = applicant_block(user, start, end)
        if block:
            blocks.append(block)
    return blocks


def _summary_people():
    staff_roles = CustomUser.STAFF_ROLES
    return (
        CustomUser.objects.filter(is_active=True)
        .filter(Q(is_superuser=True) | Q(role__name__in=staff_roles) | Q(additional_roles__name__in=staff_roles) |
                Q(role__name__in=['Individual Applicant', 'Company Applicant']))
    )


def recipients():
    """People who get a summary: active, email confirmed, and superusers, staff with a role or applicants."""
    return _summary_people().filter(is_email_verified=True).distinct().order_by('email')


def staff_left_out():
    """Staff (and superusers) who would get a summary but have not confirmed their email yet."""
    staff_roles = CustomUser.STAFF_ROLES
    return (
        _summary_people().filter(is_email_verified=False)
        .filter(Q(is_superuser=True) | Q(role__name__in=staff_roles) | Q(additional_roles__name__in=staff_roles))
        .distinct().order_by('email')
    )
