from django import template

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
