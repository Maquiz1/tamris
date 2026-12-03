"""
Read-only figures for the Board Report and the admin dashboard.

Everything here only counts and sums: nothing is written. Periods are inclusive
date ranges. Where the system does not record the exact moment of an event,
the closest recorded date is used and the label says so.
"""
import datetime
from statistics import median

from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone

from medicines.models import MedicineApplication, Payment, InspectionSchedule
from reports.views.payments import RECEIVED, ZERO
from reports.views.utils import visible_applications
from users.models import CustomUser

IN_PROGRESS = {
    'Waiting for application fee': ['PENDING_APPLICATION_FEE'],
    'Form being filled by applicant': ['DRAFT'],
    'Waiting for evaluation fee': ['PENDING_EVALUATION_FEE'],
    'Preliminary screening': ['UNDER_REVIEW'],
    'Inspection fee and scheduling': ['PENDING_INSPECTION_FEE', 'READY_FOR_INSPECTION'],
    'Scientific evaluation': ['PRELIMINARY_APPROVED', 'INSPECTION_COMPLETED'],
    'Corrections by applicant': ['CONDITIONS_APPLIED'],
    'Waiting for final fee': ['PENDING_LISTING_FEE', 'PENDING_REGISTRATION_FEE', 'PROVISIONAL_REGISTRATION'],
    'Registrar approval': ['PENDING_FINAL_APPROVAL'],
}
# Steps where the Council (not the applicant) has to act
COUNCIL_STEPS = ['Preliminary screening', 'Inspection fee and scheduling', 'Scientific evaluation', 'Registrar approval']


def quarter_bounds(day):
    first_month = 3 * ((day.month - 1) // 3) + 1
    start = day.replace(month=first_month, day=1)
    end = (start + datetime.timedelta(days=95)).replace(day=1) - datetime.timedelta(days=1)
    return start, end


def resolve_period(key, start=None, end=None):
    """Period keys used by the report's selector. Returns (start, end, label, key)."""
    today = timezone.localdate()
    if key == 'custom' and start and end and start <= end:
        return start, end, f"{start:%d %b %Y} to {end:%d %b %Y}", key
    if key == 'last_quarter':
        s, _ = quarter_bounds(today)
        s, e = quarter_bounds(s - datetime.timedelta(days=1))
        return s, e, f"Q{(s.month - 1) // 3 + 1} {s.year}", key
    if key == 'this_year':
        return today.replace(month=1, day=1), today, f"{today.year} to date", key
    if key == 'last_year':
        y = today.year - 1
        return datetime.date(y, 1, 1), datetime.date(y, 12, 31), str(y), key
    if key == 'last_12_months':
        s = (today.replace(day=1) - datetime.timedelta(days=335)).replace(day=1)
        return s, today, 'Last 12 months', key
    s, _ = quarter_bounds(today)
    return s, today, f"Q{(s.month - 1) // 3 + 1} {s.year} to date", 'this_quarter'


def previous_period(start, end):
    length = (end - start).days + 1
    prev_end = start - datetime.timedelta(days=1)
    return prev_end - datetime.timedelta(days=length - 1), prev_end


def _dt_range(start, end):
    tz = timezone.get_current_timezone()
    return (datetime.datetime.combine(start, datetime.time.min, tzinfo=tz),
            datetime.datetime.combine(end, datetime.time.max, tzinfo=tz))


def period_figures(start, end):
    """The headline numbers for one period."""
    s, e = _dt_range(start, end)
    apps = visible_applications(MedicineApplication.objects.all())
    system = apps.filter(is_legacy=False)
    received = system.filter(submitted_at__range=(s, e))
    issued = system.filter(certificate_issued_on__range=(start, end))
    rejected = system.filter(status='REJECTED', updated_at__range=(s, e))
    revenue = Payment.objects.filter(is_verified=True, paid_before_system=False, verified_at__range=(s, e)).aggregate(v=Coalesce(Sum(RECEIVED), ZERO))['v']
    days = [
        (a.certificate_issued_on - timezone.localtime(a.submitted_at).date()).days
        for a in issued.exclude(submitted_at__isnull=True).only('certificate_issued_on', 'submitted_at')
    ]
    issued_n, rejected_n = issued.count(), rejected.count()
    return {
        'applications_received': received.count(),
        'started': system.filter(created_at__range=(s, e)).count(),
        'certificates_issued': issued_n,
        'issued_listing': issued.filter(application_type='LISTING').count(),
        'issued_category_ii': issued.filter(application_type='CATEGORY_II').count(),
        'rejected': rejected_n,
        'approval_rate': round(100 * issued_n / (issued_n + rejected_n)) if (issued_n + rejected_n) else None,
        'revenue': revenue,
        'median_days': round(median(days)) if days else None,
        'new_applicants': CustomUser.objects.filter(is_legacy=False, is_superuser=False, date_joined__range=(s, e))
                          .filter(Q(role__name__in=['Individual Applicant', 'Company Applicant']) | Q(role__isnull=True, is_staff=False)).count(),
        'renewals': Payment.objects.filter(is_verified=True, payment_type__in=Payment.RENEWAL_TYPES, verified_at__range=(s, e)).count(),
    }


def change(current, previous):
    """Percentage change for the trend arrow; None when there is nothing to compare."""
    if current is None or previous is None:
        return None
    if previous == 0:
        return None if current == 0 else 100
    return round(100 * (float(current) - float(previous)) / float(previous))


def register_snapshot():
    """The register today: valid, expiring and expired certificates."""
    today = timezone.localdate()
    certified = visible_applications(MedicineApplication.objects.filter(status='FULL_REGISTRATION')).exclude(certificate_expires_on__isnull=True)
    valid = certified.filter(certificate_expires_on__gte=today)
    return {
        'valid': valid.count(),
        'valid_listing': valid.filter(application_type='LISTING').count(),
        'valid_category_ii': valid.filter(application_type='CATEGORY_II').count(),
        'legacy_valid': valid.filter(is_legacy=True).count(),
        'expiring_90': valid.filter(certificate_expires_on__lte=today + datetime.timedelta(days=90)).count(),
        'expiring_30': valid.filter(certificate_expires_on__lte=today + datetime.timedelta(days=30)).count(),
        'expired': certified.filter(certificate_expires_on__lt=today).count(),
    }


def pipeline_now():
    """Applications in progress, by step, with how long they have waited since their last change."""
    now = timezone.now()
    apps = visible_applications(MedicineApplication.objects.filter(is_legacy=False))
    rows = []
    for label, statuses in IN_PROGRESS.items():
        qs = apps.filter(status__in=statuses)
        n = qs.count()
        rows.append({
            'label': label,
            'count': n,
            'council': label in COUNCIL_STEPS,
            'over_30': qs.filter(updated_at__lt=now - datetime.timedelta(days=30)).count(),
            'over_60': qs.filter(updated_at__lt=now - datetime.timedelta(days=60)).count(),
        })
    total = sum(r['count'] for r in rows)
    peak = max([r['count'] for r in rows] + [1])
    for r in rows:
        r['pct'] = round(100 * r['count'] / peak)
    return rows, total


def revenue_by_month(start, end):
    s, e = _dt_range(start, end)
    rows = (
        Payment.objects.filter(is_verified=True, paid_before_system=False, verified_at__range=(s, e))
        .annotate(month=TruncMonth('verified_at', tzinfo=timezone.get_current_timezone()))
        .values('month').annotate(v=Sum(RECEIVED)).order_by('month')
    )
    by_month = {r['month'].strftime('%Y-%m'): float(r['v']) for r in rows}
    months, current = [], start.replace(day=1)
    while current <= end:
        months.append(current)
        current = (current + datetime.timedelta(days=32)).replace(day=1)
    return [m.strftime('%b %Y') for m in months], [by_month.get(m.strftime('%Y-%m'), 0.0) for m in months]


def revenue_by_service(start, end):
    s, e = _dt_range(start, end)
    base = Payment.objects.filter(is_verified=True, paid_before_system=False, verified_at__range=(s, e))
    listing = base.filter(payment_type__startswith='LISTING').aggregate(v=Coalesce(Sum(RECEIVED), ZERO))['v']
    category_ii = base.filter(payment_type__startswith='CAT_II').aggregate(v=Coalesce(Sum(RECEIVED), ZERO))['v']
    outstanding = Payment.objects.filter(is_verified=False, paid_before_system=False).aggregate(v=Coalesce(Sum('amount'), ZERO))['v']
    return {'listing': listing, 'category_ii': category_ii, 'outstanding': outstanding}


def by_region(limit=10):
    """Valid certificates by the holder's region."""
    today = timezone.localdate()
    valid = (
        visible_applications(MedicineApplication.objects.filter(status='FULL_REGISTRATION', certificate_expires_on__gte=today))
        .values('applicant__applicant_profile__addresses__region').annotate(n=Count('id', distinct=True)).order_by('-n')
    )
    rows = [{'region': r['applicant__applicant_profile__addresses__region'] or 'Not recorded', 'n': r['n']} for r in valid]
    peak = max([r['n'] for r in rows] + [1])
    for r in rows:
        r['pct'] = round(100 * r['n'] / peak)
    return rows[:limit], len(rows)


def inspections(start, end):
    s, e = _dt_range(start, end)
    done = InspectionSchedule.objects.filter(status='COMPLETED', updated_at__range=(s, e))
    n = done.count()
    compliant = done.filter(gmp_compliant=True).count()
    return {
        'completed': n,
        'compliant': compliant,
        'not_compliant': n - compliant,
        'compliance_rate': round(100 * compliant / n) if n else None,
        'scheduled_now': InspectionSchedule.objects.filter(status='SCHEDULED').count(),
    }


def legacy_progress():
    legacy = MedicineApplication.all_objects.filter(is_legacy=True, is_void=False)
    return {
        'total': legacy.count(),
        'verified': legacy.filter(legacy_verification_status='VERIFIED').count(),
        'pending': legacy.filter(legacy_verification_status='PENDING').count(),
        'returned': legacy.filter(legacy_verification_status='RETURNED').count(),
        'rejected': legacy.filter(status='REJECTED').count(),
    }


def applicants_mix():
    users = CustomUser.objects.filter(is_superuser=False, is_active=True)
    return {
        'individual': users.filter(role__name='Individual Applicant').count(),
        'company': users.filter(role__name='Company Applicant').count(),
        'verified': users.filter(registration_status='VERIFIED', role__name__in=['Individual Applicant', 'Company Applicant']).count(),
        'awaiting_verification': users.filter(is_onboarding_complete=True, registration_status='PENDING', role__name__in=['Individual Applicant', 'Company Applicant']).count(),
    }
