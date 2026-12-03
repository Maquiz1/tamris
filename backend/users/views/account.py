from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from users.forms.system_users import AccountSettingsForm

__all__ = ['account_settings_view', 'complete_details_view']


@login_required
def account_settings_view(request):
    """Title, name and username for the signed-in person."""
    form = AccountSettingsForm(request.POST or None, instance=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Your account details were saved.')
        return redirect('users:account_settings')
    return render(request, 'users/account_settings.html', {'form': form})


@login_required
def complete_details_view(request):
    """
    The details everyone must give before they continue (users.details): for staff their title,
    names, phone and gender; for individual applicants their title and gender; and, when switched on,
    a phone number confirmed with an SMS code.
    """
    import pyotp
    from django.conf import settings
    from django.utils.http import url_has_allowed_host_and_scheme
    from users import details
    from users.forms.system_users import CompleteDetailsForm

    user = request.user
    target = request.POST.get('next') or request.GET.get('next') or ''
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        target = ''
    form = CompleteDetailsForm(user)
    action = request.POST.get('action') if request.method == 'POST' else None

    if action == 'save':
        form = CompleteDetailsForm(user, request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Thank you, your details were saved.')
            return redirect(request.get_full_path())
    elif action == 'send_code':
        if not user.phone_number:
            messages.error(request, 'Add your phone number first.')
        else:
            if not user.phone_otp_secret:
                user.phone_otp_secret = pyotp.random_base32()
                user.save(update_fields=['phone_otp_secret'])
            code = pyotp.TOTP(user.phone_otp_secret).now()
            if settings.DEBUG:
                print(f'DEBUG: SMS code for {user.phone_number}: {code}')
            from notifications.service import send_sms
            entry = send_sms('phone_otp', f'TAMRIS: Your phone confirmation code is {code}. Do not share it.', user=user, phone=user.phone_number)
            if entry is None or entry.status == 'failed':
                messages.error(request, 'We could not send the SMS right now. Check the number and try again in a few minutes.')
            else:
                messages.success(request, f'A code was sent by SMS to {user.phone_number}. It is valid for a few minutes.')
        return redirect(request.get_full_path())
    elif action == 'verify_code':
        code = request.POST.get('code', '').strip()
        if user.phone_otp_secret and pyotp.TOTP(user.phone_otp_secret).verify(code, valid_window=2):
            user.is_phone_verified = True
            user.save(update_fields=['is_phone_verified'])
            messages.success(request, 'Your phone number is confirmed.')
        else:
            messages.error(request, 'That code is not right or has expired. Send a new code and try again.')
        return redirect(request.get_full_path())

    still_missing = details.missing(user)
    if not still_missing and request.method == 'GET':
        return redirect(target or 'users:dashboard')
    return render(request, 'users/complete_details.html', {
        'form': form, 'missing': still_missing, 'next': target,
        'phone_required': details.phone_required(user),
        'needs_fields': bool(form.fields),
    })
