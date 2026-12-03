"""
What is waiting, and for whom: used by the daily send_action_reminders command.

Every application, applicant profile and link request that is stuck at a step gives one
Waiting: who has to act (the applicant, or staff with a given role), what they have to do,
and since when. The command remembers each item's step (notifications.WaitingItem) so it can
count the days, and sends reminders after 7, 14 and 30 days at the same step.

The rules follow the work lists staff already see (users.context_processors) and the
applicant's "Needs my action" list (MedicineApplication.requires_applicant_action).
"""
import re
from dataclasses import dataclass, field
from datetime import datetime

from django.conf import settings
from django.db.models import Q
from django.urls import reverse

from medicines.models import MedicineApplication

APPLICANT_ROLES = ['Individual Applicant', 'Company Applicant']
FEE_STATUSES = ['PENDING_APPLICATION_FEE', 'PENDING_EVALUATION_FEE', 'PENDING_INSPECTION_FEE',
                'PENDING_LISTING_FEE', 'PENDING_REGISTRATION_FEE', 'PROVISIONAL_REGISTRATION']


@dataclass
class Waiting:
    item: str                      # 'app:12', 'profile:40', 'claim:3'
    stage: str                     # changes whenever the item moves on
    since: datetime                # best estimate of when it reached this step
    task: str                      # what has to be done, for the email
    link: str                      # path of the page where it is done
    applicant: object = None       # set when the applicant has to act
    roles: list = field(default_factory=list)    # staff roles that can act
    people: list = field(default_factory=list)   # or these particular staff members

    @property
    def for_applicant(self):
        return self.applicant is not None

    @property
    def who(self):
        if self.applicant is not None:
            return f'Applicant: {self.applicant.greeting_name}'
        if self.people:
            return ', '.join(p.greeting_name for p in self.people)
        return ' / '.join(self.roles)

    @property
    def url(self):
        return getattr(settings, 'SITE_URL', 'http://localhost:8000').rstrip('/') + self.link


def fee_name(payment):
    """'Listing of Traditional Medicines: 2. Ada ya tathmini (Evaluation fee)' -> 'Ada ya tathmini (Evaluation fee)'."""
    label = payment.get_payment_type_display().split(': ', 1)[-1]
    return re.sub(r'^\d+\.\s*', '', label)


def _payment_step(app, payment):
    name = f"'{app.medicine_name}'"
    if not payment.control_number:
        return Waiting(
            f'app:{app.pk}', f'pay:{payment.pk}', payment.created_at,
            f'Pay the {fee_name(payment)} for {name} and enter the control number',
            reverse('medicines:applicant_application_detail', args=[app.pk]), applicant=app.applicant,
        )
    return Waiting(
        f'app:{app.pk}', f'verify:{payment.pk}', payment.updated_at,
        f'Verify the {fee_name(payment)} paid for {name}',
        reverse('medicines:staff_payment_detail', args=[payment.pk]), roles=['Accountant'],
    )


def _inspection_step(app):
    """Category II after preliminary screening: schedule the inspection, then report on it."""
    schedule = app.inspections.filter(status='SCHEDULED').order_by('-created_at').first()
    name = f"'{app.medicine_name}'"
    if schedule is None:
        return Waiting(f'app:{app.pk}', f'schedule:{app.status}', app.updated_at,
                       f'Schedule the site inspection for {name}',
                       reverse('medicines:inspection_dashboard') + '?tab=pending', roles=['Evaluator'])
    # The report is due once the inspection has taken place
    due = schedule.end_date_time or schedule.start_date_time or schedule.created_at
    inspectors = [u for u in schedule.assigned_inspectors.filter(is_active=True)]
    return Waiting(f'app:{app.pk}', f'report:{schedule.pk}:{due:%Y%m%d}', due,
                   f'Submit the inspection report for {name}',
                   reverse('medicines:inspection_dashboard') + '?tab=scheduled',
                   roles=[] if inspectors else ['Inspector'], people=inspectors)


def application_waiting(app):
    if app.is_void:
        return None
    name = f"'{app.medicine_name}'"
    status = app.status

    if app.is_legacy and status == 'FULL_REGISTRATION':
        if app.legacy_verification_status == 'PENDING':
            return Waiting(f'app:{app.pk}', 'legacy:PENDING', app.updated_at,
                           f'Verify the paper certificate for {name}',
                           reverse('medicines:legacy_verification_detail', args=[app.pk]), roles=['Registrar'])
        if app.legacy_verification_status == 'RETURNED':
            clerk = app.legacy_entered_by if app.legacy_entered_by and app.legacy_entered_by.is_active else None
            return Waiting(f'app:{app.pk}', 'legacy:RETURNED', app.updated_at,
                           f'Correct the paper record for {name} returned by the Registrar',
                           reverse('medicines:legacy_dashboard') + '?show=returned',
                           roles=[] if clerk else ['Data Clerk'], people=[clerk] if clerk else [])

    unpaid = app.payments.filter(is_verified=False).order_by('-created_at').first()

    if status in FEE_STATUSES or (status == 'FULL_REGISTRATION' and unpaid and unpaid.payment_type in unpaid.RENEWAL_TYPES):
        return _payment_step(app, unpaid) if unpaid else None
    if app.is_legacy:
        return None
    if status == 'DRAFT':
        return Waiting(f'app:{app.pk}', status, app.updated_at, f'Fill in and submit the application form for {name}',
                       reverse('medicines:applicant_application_detail', args=[app.pk]), applicant=app.applicant)
    if status == 'CONDITIONS_APPLIED':
        return Waiting(f'app:{app.pk}', status, app.updated_at, f'Make the corrections asked for {name} and resubmit',
                       reverse('medicines:applicant_application_detail', args=[app.pk]), applicant=app.applicant)
    if status == 'UNDER_REVIEW':
        return Waiting(f'app:{app.pk}', status, app.updated_at, f'Preliminary screening of {name}',
                       reverse('medicines:staff_preliminary_detail', args=[app.pk]), roles=['Evaluator'])
    if status == 'PRELIMINARY_APPROVED' and app.application_type == 'CATEGORY_II':
        return _payment_step(app, unpaid) if unpaid else _inspection_step(app)
    if status == 'READY_FOR_INSPECTION':
        return _inspection_step(app)
    if status in ('PRELIMINARY_APPROVED', 'INSPECTION_COMPLETED'):
        return Waiting(f'app:{app.pk}', status, app.updated_at, f'Scientific evaluation of {name}',
                       reverse('medicines:staff_scientific_detail', args=[app.pk]), roles=['Evaluator'])
    if status == 'PENDING_FINAL_APPROVAL':
        return Waiting(f'app:{app.pk}', status, app.updated_at, f'Final approval of the certificate for {name}',
                       reverse('medicines:final_approval_detail', args=[app.pk]), roles=['Registrar'])
    return None


def profile_waiting(user):
    profile = getattr(user, 'applicant_profile', None)
    since = profile.updated_at if profile else user.date_joined
    if user.is_onboarding_complete:
        if user.registration_status == 'PENDING':
            return Waiting(f'profile:{user.pk}', 'PENDING', since, f'Verify the applicant profile of {user.greeting_name}',
                           reverse('users:staff_registration_detail', args=[user.pk]), roles=['Evaluator'])
        if user.registration_status == 'REJECTED':
            return Waiting(f'profile:{user.pk}', 'RETURNED', since, 'Correct your applicant profile and send it again',
                           reverse('users:onboarding'), applicant=user)
        return None
    return Waiting(f'profile:{user.pk}', 'INCOMPLETE', since, 'Finish your applicant profile and submit it for verification',
                   reverse('users:onboarding'), applicant=user)


def claim_waiting(claim):
    return Waiting(f'claim:{claim.pk}', 'PENDING', claim.created_at,
                   f'Decide the request from {claim.new_user.email} to link paper records',
                   reverse('medicines:claim_list'), roles=['Registrar'])


def all_waiting():
    """Everything waiting at a step right now."""
    from users.models import CustomUser, LegacyClaim

    applications = (
        MedicineApplication.objects.filter(is_void=False, applicant__is_active=True)
        .exclude(status='REJECTED')
        .select_related('applicant', 'legacy_entered_by')
    )
    for app in applications:
        waiting = application_waiting(app)
        if waiting:
            yield waiting

    applicants = (
        CustomUser.objects.filter(is_active=True, is_email_verified=True, is_superuser=False)
        .filter(Q(role__name__in=APPLICANT_ROLES) | Q(applicant_profile__isnull=False))
        .exclude(registration_status='VERIFIED')
        .select_related('applicant_profile').distinct()
    )
    for user in applicants:
        if user.is_staff_member:
            continue
        waiting = profile_waiting(user)
        if waiting:
            yield waiting

    for claim in LegacyClaim.objects.filter(status='PENDING').select_related('new_user'):
        yield claim_waiting(claim)


def waiting_for(obj):
    """The Waiting for one application or applicant account, or None if nothing waits."""
    if isinstance(obj, MedicineApplication):
        if obj.status == 'REJECTED' or not obj.applicant.is_active:
            return None
        return application_waiting(obj)
    user = obj
    if (not user.is_active or not user.is_email_verified or user.is_superuser
            or user.registration_status == 'VERIFIED' or user.is_staff_member):
        return None
    return profile_waiting(user)
