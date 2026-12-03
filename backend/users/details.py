"""
Details everyone must give before they continue (the "Complete your details" page).

Staff (and superusers):    title, first and last name, phone number and gender.
Individual applicants:     title and gender (names come from their profile).
Phone confirmation:        an SMS code, only when switched on in System settings
                           (separately for applicants and staff). Superusers are never
                           held back by it, so someone can always reach the settings.

Staff cannot use TAMRIS until these are done (users.middleware.CompleteDetailsMiddleware).
Applicants can still see their dashboard, letters and certificates, but cannot start an
application or submit a payment until they are done.
"""

APPLICANT_ROLES = ('Individual Applicant', 'Company Applicant')


def _settings():
    from medicines.models import SystemSettings
    return SystemSettings.load()


def is_individual_applicant(user):
    profile = getattr(user, 'applicant_profile', None)
    return profile is not None and profile.applicant_type == 'Individual' and hasattr(profile, 'individual')


def phone_required(user):
    if user.is_superuser:
        return False
    config = _settings()
    return config.require_phone_staff if user.is_staff_member else config.require_phone_applicants


def missing(user):
    """What this person still has to give, as short labels; empty when nothing is missing."""
    from django.conf import settings
    if not getattr(settings, 'REQUIRE_COMPLETE_DETAILS', True):
        return []
    items = []
    if user.is_staff_member:
        if not user.name_prefix:
            items.append('Title')
        if not (user.first_name or '').strip():
            items.append('First name')
        if not (user.last_name or '').strip():
            items.append('Last name')
        if not (user.phone_number or '').strip():
            items.append('Phone number')
        if not user.sex:
            items.append('Gender')
    elif is_individual_applicant(user):
        if not user.name_prefix:
            items.append('Title')
        if not user.applicant_profile.individual.sex:
            items.append('Gender')
    if phone_required(user) and not user.is_phone_verified:
        items.append('Phone confirmation')
    return items


def hold_back(request, doing='continue'):
    """For applicant actions: a redirect to the details page when something is missing, else None."""
    items = missing(request.user)
    if not items:
        return None
    from urllib.parse import quote
    from django.contrib import messages
    from django.shortcuts import redirect
    from django.urls import reverse
    messages.warning(request, f"Before you {doing}, please add: {', '.join(items)}.")
    return redirect(f"{reverse('users:complete_details')}?next={quote(request.get_full_path())}")
