from django import template
from django.utils import timezone

register = template.Library()


@register.inclusion_tag('notifications/_preferences.html', takes_context=True)
def notification_preferences(context, person):
    """The notification switches for `person`. Admins and the person themself can change them."""
    from notifications.models import NotificationPreference
    from notifications.service import user_phone
    request = context['request']
    viewer = request.user
    pref = NotificationPreference.objects.filter(user=person).first() or NotificationPreference(user=person)
    return {
        'request': request, 'person': person, 'pref': pref,
        'can_edit': viewer.is_authenticated and (viewer.pk == person.pk or viewer.is_admin),
        'phone': getattr(person, 'phone_number', '') or user_phone(person),
        'csrf_token': context.get('csrf_token'),
    }


@register.inclusion_tag('notifications/_reminder_control.html', takes_context=True)
def reminder_control(context, obj):
    """For Admins on a staff page: how long this application or applicant profile has been waiting,
    and a button to pause or resume its reminders. Shows nothing to anyone else, or when nothing waits."""
    request = context['request']
    if not (request.user.is_authenticated and request.user.is_admin):
        return {'row': None}
    from notifications import reminders
    try:
        row = reminders.track(obj)
    except Exception:  # never break the page this sits on
        import logging
        logging.getLogger('tamris.notifications').exception('Reminder status for %s could not be shown', obj)
        row = None
    if row is None:
        return {'row': None}
    return {
        'row': row, 'days': reminders.days_waiting(row), 'next_on': reminders.next_reminder_on(row),
        'request': request, 'csrf_token': context.get('csrf_token'),
        'today': timezone.localdate(),
    }
