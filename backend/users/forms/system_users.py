from django import forms
from users.models import CustomUser, Role


class NameAndUsernameMixin:
    """Title, names and an optional username, shared by the staff forms and Account settings."""

    def clean_username(self):
        username = (self.cleaned_data.get('username') or '').strip().lower()
        if not username:
            return None
        taken = CustomUser.all_objects.filter(username=username)
        if self.instance.pk:
            taken = taken.exclude(pk=self.instance.pk)
        if taken.exists():
            raise forms.ValidationError('This username is already taken.')
        return username

    def clean_first_name(self):
        return (self.cleaned_data.get('first_name') or '').strip()

    def clean_last_name(self):
        return (self.cleaned_data.get('last_name') or '').strip()

class StaffUserCreationForm(NameAndUsernameMixin, forms.ModelForm):
    class Meta:
        model = CustomUser
        fields = ('name_prefix', 'first_name', 'last_name', 'email', 'username', 'phone_number')
        widgets = {
            'phone_number': forms.TextInput(attrs={'placeholder': '0XXX-XXX-XXX (e.g. 0789-653-278)'}),
        }

    def clean_phone_number(self):
        phone = self.cleaned_data.get('phone_number')
        if phone:
            phone = phone.replace('-', '').replace(' ', '')
        return phone

    def __init__(self, *args, request_user=None, **kwargs):
        super().__init__(*args, **kwargs)

class StaffUserUpdateForm(NameAndUsernameMixin, forms.ModelForm):
    class Meta:
        model = CustomUser
        # Deactivating is done with the Deactivate button on the staff page, so the reason
        # is recorded and the person is told by email (users.account_status).
        fields = ('name_prefix', 'first_name', 'last_name', 'email', 'username', 'phone_number', 'role', 'additional_roles')
        widgets = {
            'phone_number': forms.TextInput(attrs={'placeholder': '0XXX-XXX-XXX (e.g. 0789-653-278)'}),
            'role': forms.Select(attrs={'class': 'form-select'}),
            'additional_roles': forms.CheckboxSelectMultiple(),
        }

    def clean_phone_number(self):
        phone = self.cleaned_data.get('phone_number')
        if phone:
            phone = phone.replace('-', '').replace(' ', '')
        return phone

    def __init__(self, *args, request_user=None, **kwargs):
        super().__init__(*args, **kwargs)
        staff_roles = Role.objects.exclude(name__in=['Individual Applicant', 'Company Applicant'])
        if request_user and not request_user.is_superuser:
            staff_roles = staff_roles.exclude(name='Admin')
            
        self.fields['role'].queryset = staff_roles
        self.fields['additional_roles'].queryset = staff_roles
        self.fields['role'].help_text = "Primary Role"
        self.fields['additional_roles'].help_text = "Select any additional roles for this staff member."




class AccountSettingsForm(NameAndUsernameMixin, forms.ModelForm):
    """What a signed-in person may change about their own account."""

    class Meta:
        model = CustomUser
        fields = ('name_prefix', 'first_name', 'last_name', 'username')
        labels = {'name_prefix': 'Title'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Applicants' names come from the profile the Council verified, so they are not edited here
        profile = getattr(self.instance, 'applicant_profile', None)
        if profile is not None and getattr(profile, 'individual', None) is not None:
            del self.fields['first_name']
            del self.fields['last_name']
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-select' if isinstance(field.widget, forms.Select) else 'form-control')
