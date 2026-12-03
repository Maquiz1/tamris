"""
Which sign-ups can be deleted safely: they never confirmed their email and have nothing attached
(no role, no profile, no applications, not staff, not a paper-record holder). Usually automated
sign-ups. Used by the purge_unverified_signups command and the Delete buttons on the Applicants page.
"""
import datetime

from django.utils import timezone

from users.models import CustomUser


def deletable_signups(older_than_days=None):
    qs = (
        CustomUser.objects.filter(
            is_email_verified=False, is_onboarding_complete=False, is_staff=False, is_superuser=False,
            is_legacy=False, role__isnull=True,
        )
        .filter(applicant_profile__isnull=True, medicine_applications__isnull=True)
        .exclude(additional_roles__isnull=False)
        .distinct()
        .order_by('date_joined')
    )
    if older_than_days is not None:
        qs = qs.filter(date_joined__lt=timezone.now() - datetime.timedelta(days=older_than_days))
    return qs


def delete_signups(users):
    """Hard delete (the model's delete() is a soft delete; these accounts should not linger). Returns how many."""
    deleted = 0
    for user in list(users):
        user.hard_delete()
        deleted += 1
    return deleted
