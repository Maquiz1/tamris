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
        fields = ('name_prefix', 'first_name', 'last_name', 'sex', 'email', 'username', 'phone_number')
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
        fields = ('name_prefix', 'first_name', 'last_name', 'sex', 'email', 'username', 'phone_number', 'role', 'additional_roles')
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


class CompleteDetailsForm(forms.Form):
    """The fields users.details asks for, shown only to the people who need them."""
    name_prefix = forms.ChoiceField(label='Title', choices=[('', 'Choose…')] + CustomUser.NAME_PREFIXES,
                                    widget=forms.Select(attrs={'class': 'form-select'}))
    first_name = forms.CharField(label='First name', max_length=150, widget=forms.TextInput(attrs={'class': 'form-control'}))
    last_name = forms.CharField(label='Last name', max_length=150, widget=forms.TextInput(attrs={'class': 'form-control'}))
    phone_number = forms.CharField(label='Mobile phone number', max_length=13,
                                   widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '07XXXXXXXX', 'inputmode': 'tel'}))
    sex = forms.ChoiceField(label='Gender', choices=CustomUser.GENDERS, widget=forms.RadioSelect)

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from users.details import is_individual_applicant
        self.user = user
        self.individual = None
        if user.is_staff_member:
            keep = ['name_prefix', 'first_name', 'last_name', 'phone_number', 'sex']
            initial = {'name_prefix': user.name_prefix, 'first_name': user.first_name, 'last_name': user.last_name,
                       'phone_number': user.phone_number or '', 'sex': user.sex}
        elif is_individual_applicant(user):
            self.individual = user.applicant_profile.individual
            keep = ['name_prefix', 'sex']
            initial = {'name_prefix': user.name_prefix, 'sex': self.individual.sex}
        else:
            keep, initial = [], {}
        for name in list(self.fields):
            if name not in keep:
                del self.fields[name]
        for name, value in initial.items():
            self.fields[name].initial = value

    def clean_phone_number(self):
        phone = (self.cleaned_data.get('phone_number') or '').replace('-', '').replace(' ', '')
        if phone.startswith('+255'):
            phone = '0' + phone[4:]
        elif phone.startswith('255') and len(phone) == 12:
            phone = '0' + phone[3:]
        import re
        if not re.fullmatch(r'0\d{9}', phone):
            raise forms.ValidationError('Enter a 10-digit mobile number starting with 0, e.g. 0712345678.')
        return phone

    def save(self):
        user, data = self.user, self.cleaned_data
        fields = []
        for name in ('name_prefix', 'first_name', 'last_name'):
            if name in data:
                setattr(user, name, data[name].strip() if name != 'name_prefix' else data[name])
                fields.append(name)
        if 'phone_number' in data and data['phone_number'] != (user.phone_number or ''):
            user.phone_number = data['phone_number']
            user.is_phone_verified = False  # a new number has to be confirmed again
            fields += ['phone_number', 'is_phone_verified']
        if 'sex' in data:
            if self.individual is not None:
                self.individual.sex = data['sex']
                self.individual.save(update_fields=['sex'])
            else:
                user.sex = data['sex']
                fields.append('sex')
        if fields:
            user.save(update_fields=fields)
