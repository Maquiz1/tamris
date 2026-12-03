import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import kinds, sms as sms_provider
from .models import EmailLog, NotificationPreference, NotificationSettings, NotificationSwitch, SmsLog
from .service import send_email, send_sms, switch_for


def _admin_only(request):
    if not request.user.is_admin:
        return redirect('users:dashboard')
    return None


def _filtered(request, qs, search_fields):
    status = request.GET.get('status', '')
    kind = request.GET.get('kind', '')
    query = request.GET.get('q', '').strip()
    if status:
        qs = qs.filter(status=status)
    if kind:
        qs = qs.filter(kind=kind)
    if query:
        condition = Q()
        for field in search_fields:
            condition |= Q(**{f'{field}__icontains': query})
        qs = qs.filter(condition)
    return qs, status, kind, query


def _log_page(request, model, template, search_fields):
    denied = _admin_only(request)
    if denied:
        return denied
    since = timezone.now() - datetime.timedelta(days=30)
    recent = dict(model.objects.filter(created_at__gte=since).values_list('status').annotate(n=Count('id')))
    qs, status, kind, query = _filtered(request, model.objects.select_related('user'), search_fields)
    page = Paginator(qs, 50).get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)
    used_kinds = model.objects.order_by().values_list('kind', flat=True).distinct()
    return render(request, template, {
        'page': page, 'status': status, 'kind': kind, 'query': query, 'querystring': params.urlencode(),
        'recent': recent, 'recent_total': sum(recent.values()),
        'kind_choices': sorted(((k, kinds.label(k)) for k in used_kinds), key=lambda x: x[1]),
        'status_choices': model.STATUS_CHOICES,
        'sms_backend': sms_provider.backend(), 'sms_provider': sms_provider.provider_name(),
    })


@login_required
def email_log_view(request):
    return _log_page(request, EmailLog, 'notifications/email_log.html', ['recipient', 'subject'])


@login_required
def sms_log_view(request):
    return _log_page(request, SmsLog, 'notifications/sms_log.html', ['phone', 'message'])


@login_required
def settings_view(request):
    denied = _admin_only(request)
    if denied:
        return denied
    config = NotificationSettings.load()
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'save':
            for kind in kinds.SWITCHABLE:
                if kind.essential:
                    continue
                switch, _ = NotificationSwitch.objects.get_or_create(kind=kind.key, defaults={'sms_enabled': False})
                switch.email_enabled = f'email_{kind.key}' in request.POST
                switch.sms_enabled = kind.sms and f'sms_{kind.key}' in request.POST
                switch.updated_by = request.user
                switch.save()
            config.sms_verified_only = 'sms_verified_only' in request.POST
            config.save()
            messages.success(request, 'Notification settings saved.')
        elif action == 'test_email':
            address = request.POST.get('email', '').strip() or request.user.email
            try:
                send_email('test', 'TAMRIS - Test email', 'This is a test email from TAMRIS. If you can read it, email is working.',
                           [address], fail_silently=False, force=True)
                messages.success(request, f'Test email sent to {address}. Check the inbox (and spam folder); the Email log shows the result.')
            except Exception as exc:
                messages.error(request, f'The test email to {address} failed: {exc}')
        elif action == 'test_sms':
            phone = request.POST.get('phone', '').strip()
            entry = send_sms('test', 'TAMRIS: This is a test SMS. If you received it, SMS is working.', phone=phone)
            if entry is None:
                messages.error(request, 'Enter a phone number.')
            elif entry.status == 'failed':
                messages.error(request, f'The test SMS failed: {entry.error_message}')
            elif entry.provider == 'console':
                messages.warning(request, 'SMS is not connected to a provider yet, so the test was only recorded in the SMS log. Set SMS_BACKEND in .env to nextsms or africastalking.')
            else:
                messages.success(request, f'Test SMS sent to {entry.phone} through {sms_provider.provider_name()}.')
        return redirect('notifications:settings')

    groups = []
    for group in kinds.GROUPS:
        rows = [{'kind': k, 'switch': switch_for(k.key)} for k in kinds.SWITCHABLE if k.group == group]
        groups.append({'title': group, 'rows': rows})
    return render(request, 'notifications/settings.html', {
        'groups': groups, 'config': config,
        'sms_backend': sms_provider.backend(), 'sms_provider': sms_provider.provider_name(),
        'sms_sender': sms_provider.sender_id(), 'sms_test_mode': sms_provider.test_mode(),
    })


@login_required
@require_POST
def preferences_view(request, user_id):
    """Save one person's choices. Admins can change anyone's; everyone else only their own."""
    from users.models import CustomUser
    person = get_object_or_404(CustomUser, pk=user_id)
    if person.pk != request.user.pk and not request.user.is_admin:
        return redirect('users:dashboard')
    pref = NotificationPreference.for_user(person)
    pref.email_enabled = 'email_enabled' in request.POST
    pref.summaries_enabled = 'summaries_enabled' in request.POST
    pref.sms_enabled = 'sms_enabled' in request.POST
    pref.updated_by = request.user
    pref.save()
    who = 'Your' if person.pk == request.user.pk else f"{person.greeting_name}'s"
    messages.success(request, f'{who} notification choices were saved.')
    target = request.POST.get('next', '')
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        target = '/'
    return redirect(target)
