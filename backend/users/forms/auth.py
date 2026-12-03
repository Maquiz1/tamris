from django import forms
from django.contrib.auth.forms import AuthenticationForm

class CustomAuthenticationForm(AuthenticationForm):
    username = forms.CharField(label='Email or username', max_length=254,
                               widget=forms.TextInput(attrs={'autofocus': True, 'autocomplete': 'username'}))

    error_messages = {
        **AuthenticationForm.error_messages,
        'invalid_login': 'Please enter a correct email or username and password. Both may be case-sensitive.',
        'inactive': 'This account has been deactivated by the Council, so it cannot sign in. '
                    'Check your email for the reason, or contact the Council to have it reopened.',
    }

    def clean(self):
        try:
            return super().clean()
        except forms.ValidationError:
            # Say so when the account is deactivated, but only to someone who knows its password
            login = (self.cleaned_data.get('username') or '').strip()
            password = self.cleaned_data.get('password')
            if login and password:
                from django.contrib.auth import get_user_model
                User = get_user_model()
                lookup = {'email__iexact': login} if '@' in login else {'username': login.lower()}
                person = User.objects.filter(is_active=False, **lookup).first()
                if person is not None and person.check_password(password):
                    raise forms.ValidationError(self.error_messages['inactive'], code='inactive')
            raise

class OTPVerificationForm(forms.Form):
    otp = forms.CharField(max_length=6, label='Enter 6-digit OTP')

