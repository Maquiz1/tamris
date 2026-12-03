from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from users.forms.system_users import AccountSettingsForm

__all__ = ['account_settings_view']


@login_required
def account_settings_view(request):
    """Title, name and username for the signed-in person."""
    form = AccountSettingsForm(request.POST or None, instance=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Your account details were saved.')
        return redirect('users:account_settings')
    return render(request, 'users/account_settings.html', {'form': form})
