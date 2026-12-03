"""Sign in with email or username."""
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class EmailOrUsernameBackend(ModelBackend):
    """
    Anything containing "@" is treated as an email; anything else as a username.
    A username works only once the account's email has been confirmed, so a
    sign-up that never confirmed its email can only be reached by its email.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        login = (username or kwargs.get('email') or '').strip()
        if not login or password is None:
            return None
        User = get_user_model()
        if '@' in login:
            user = User.objects.filter(email=login).first()
            if user is None:
                matches = list(User.objects.filter(email__iexact=login)[:2])
                user = matches[0] if len(matches) == 1 else None
        else:
            user = User.objects.filter(username=login.lower(), is_email_verified=True).first()
        if user is None:
            User().set_password(password)  # same work as a real check, so timing does not reveal accounts
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
