"""An account is only usable once its email is confirmed."""
from django.shortcuts import redirect
from django.urls import reverse


class EmailVerifiedRequiredMiddleware:
    """
    Signed-in users who have not confirmed their email can only reach the
    email-code page, sign-out, password reset and static files. Everything
    else sends them back to the code page. Superusers are not affected.
    """

    ALLOWED_NAMES = ('users:frontend_verify_otp', 'users:resend_email_otp', 'users:frontend_logout',
                     'users:frontend_login', 'users:frontend_register')
    ALLOWED_PREFIXES = ('/static/', '/media/', '/admin/', '/api/', '/password-reset/')

    def __init__(self, get_response):
        self.get_response = get_response
        self._allowed_paths = None

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated and not user.is_superuser and not user.is_email_verified:
            if self._allowed_paths is None:
                self._allowed_paths = {reverse(name) for name in self.ALLOWED_NAMES}
            path = request.path
            if path not in self._allowed_paths and not path.startswith(self.ALLOWED_PREFIXES):
                request.session['verify_email'] = user.email
                return redirect('users:frontend_verify_otp')
        return self.get_response(request)


class CompleteDetailsMiddleware:
    """
    Staff who have not given their title, names, phone and gender (and, when switched on,
    confirmed their phone) are sent to the "Complete your details" page before anything else.
    Applicants are checked where they start an application or submit a payment instead.
    """

    ALLOWED_NAMES = ('users:complete_details', 'users:frontend_logout', 'users:frontend_login')
    ALLOWED_PREFIXES = ('/static/', '/media/', '/admin/', '/api/', '/password-reset/')

    def __init__(self, get_response):
        self.get_response = get_response
        self._allowed_paths = None

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if (user is not None and user.is_authenticated and (user.is_email_verified or user.is_superuser)
                and user.is_staff_member):
            if self._allowed_paths is None:
                self._allowed_paths = {reverse(name) for name in self.ALLOWED_NAMES}
            path = request.path
            if path not in self._allowed_paths and not path.startswith(self.ALLOWED_PREFIXES):
                from users.details import missing
                if missing(user):
                    from urllib.parse import quote
                    return redirect(f"{reverse('users:complete_details')}?next={quote(request.get_full_path())}")
        return self.get_response(request)
