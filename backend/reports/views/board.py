import datetime

from django.shortcuts import render
from django.utils import timezone

from reports import metrics
from reports.views.utils import report_access, as_json, export_csv

PERIODS = [
    ('this_quarter', 'This quarter'),
    ('last_quarter', 'Last quarter'),
    ('this_year', 'This year'),
    ('last_year', 'Last year'),
    ('last_12_months', 'Last 12 months'),
]


def _date(value):
    try:
        return datetime.date.fromisoformat(value) if value else None
    except ValueError:
        return None


@report_access('board')
def board_report_view(request):
    """One page for the Council board: the period's results, the register, the pipeline and money."""
    key = request.GET.get('period', 'this_quarter')
    start, end, label, key = metrics.resolve_period(key, _date(request.GET.get('start_date')), _date(request.GET.get('end_date')))
    prev_start, prev_end = metrics.previous_period(start, end)

    now = metrics.period_figures(start, end)
    before = metrics.period_figures(prev_start, prev_end)
    headline = [
        ('Applications received', now['applications_received'], before['applications_received'], 'ri-inbox-archive-line', 'tone-sky', 'Submitted for evaluation in the period', ''),
        ('Certificates issued', now['certificates_issued'], before['certificates_issued'], 'ri-award-line', 'tone-green', f"{now['issued_listing']} listing · {now['issued_category_ii']} Category II", ''),
        ('Revenue received', now['revenue'], before['revenue'], 'ri-money-dollar-circle-line', 'tone-brand', 'Verified by Finance in the period', 'TZS'),
        ('Approval rate', now['approval_rate'], before['approval_rate'], 'ri-checkbox-circle-line', 'tone-violet', f"{now['certificates_issued']} issued · {now['rejected']} rejected", '%'),
        ('Median days to certificate', now['median_days'], before['median_days'], 'ri-timer-line', 'tone-amber', 'From submission to certificate', 'days'),
        ('New applicant accounts', now['new_applicants'], before['new_applicants'], 'ri-user-add-line', 'tone-slate', 'Registered in the period', ''),
    ]
    cards = []
    for title, value, prev, icon, tone, hint, unit in headline:
        pct = metrics.change(value, prev)
        lower_is_better = title.startswith('Median days')
        trend = 'flat' if not pct else ('up' if (pct > 0) != lower_is_better else 'down')
        cards.append({'title': title, 'value': value, 'prev': prev, 'pct': pct, 'trend': trend,
                      'icon': icon, 'tone': tone, 'hint': hint, 'unit': unit})

    register = metrics.register_snapshot()
    pipeline, pipeline_total = metrics.pipeline_now()
    month_labels, month_values = metrics.revenue_by_month(start, end)
    services = metrics.revenue_by_service(start, end)
    regions, region_count = metrics.by_region()
    inspections = metrics.inspections(start, end)
    legacy = metrics.legacy_progress()
    applicants = metrics.applicants_mix()

    if request.GET.get('export') == 'csv':
        rows = [(c['title'], c['value'], c['prev']) for c in cards]
        rows += [
            ('Valid certificates (today)', register['valid'], ''),
            ('Expiring within 90 days (today)', register['expiring_90'], ''),
            ('Expired, not renewed (today)', register['expired'], ''),
            ('Applications in progress (today)', pipeline_total, ''),
            ('Renewals paid', now['renewals'], before['renewals']),
            ('Inspections completed', inspections['completed'], ''),
            ('GMP compliance rate %', inspections['compliance_rate'], ''),
            ('Revenue Listing TZS', services['listing'], ''),
            ('Revenue Category II TZS', services['category_ii'], ''),
            ('Billed, not yet paid TZS (today)', services['outstanding'], ''),
        ]
        rows += [(f"Step: {r['label']}", r['count'], '') for r in pipeline]
        rows += [(f"Region: {r['region']}", r['n'], '') for r in regions]
        return export_csv(rows, f"board_report_{start:%Y%m%d}_{end:%Y%m%d}", [
            ('Measure', lambda r: r[0]),
            (f'{label}', lambda r: r[1]),
            (f'Previous period ({prev_start:%d %b %Y} to {prev_end:%d %b %Y})', lambda r: r[2]),
        ])

    attention = []
    stuck = sum(r['over_30'] for r in pipeline if r['council'])
    if stuck:
        attention.append(('ri-time-line', 'tone-amber', f'{stuck} application{"s" if stuck != 1 else ""} waiting more than 30 days at a Council step.'))
    if register['expired']:
        attention.append(('ri-alarm-warning-line', 'tone-red', f"{register['expired']} certificate{'s' if register['expired'] != 1 else ''} expired and not renewed."))
    if register['expiring_30']:
        attention.append(('ri-calendar-event-line', 'tone-amber', f"{register['expiring_30']} certificate{'s' if register['expiring_30'] != 1 else ''} expire within 30 days."))
    if applicants['awaiting_verification']:
        attention.append(('ri-user-search-line', 'tone-sky', f"{applicants['awaiting_verification']} applicant account{'s' if applicants['awaiting_verification'] != 1 else ''} waiting for verification."))
    if inspections['not_compliant']:
        attention.append(('ri-shield-cross-line', 'tone-red', f"{inspections['not_compliant']} site{'s' if inspections['not_compliant'] != 1 else ''} found not GMP compliant in the period."))

    return render(request, 'reports/board.html', {
        'period_key': key, 'period_label': label, 'periods': PERIODS,
        'start': start, 'end': end, 'prev_start': prev_start, 'prev_end': prev_end,
        'cards': cards, 'now': now, 'before': before,
        'register': register, 'pipeline': pipeline, 'pipeline_total': pipeline_total,
        'services': services, 'regions': regions, 'region_count': region_count,
        'inspections': inspections, 'legacy': legacy, 'applicants': applicants, 'attention': attention,
        'chart_labels': as_json(month_labels), 'chart_values': as_json(month_values),
        'generated': timezone.localtime(),
    })
