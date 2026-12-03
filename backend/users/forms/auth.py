from django import forms
from django.contrib.auth.forms import AuthenticationForm

class CustomAuthenticationForm(AuthenticationForm):
    username = forms.CharField(label='Email or username', max_length=254,
                               widget=forms.TextInput(attrs={'autofocus': True, 'autocomplete': 'username'}))

    error_messages = {
        **AuthenticationForm.error_messages,
        'invalid_login': 'Please enter a correct email or username and password. Both may be case-sensitive.',
    }

class OTPVerificationForm(forms.Form):
    otp = forms.CharField(max_length=6, label='Enter 6-digit OTP')

