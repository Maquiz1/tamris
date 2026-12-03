from django import template

register = template.Library()


@register.inclusion_tag('users/_account_status.html', takes_context=True)
def account_status(context, person):
    """Active or deactivated, the history of changes, and (for Admins) the Deactivate / Reactivate button."""
    from users import account_status as status
    request = context['request']
    viewer = request.user
    can_manage = viewer.is_authenticated and viewer.is_admin
    blocked = ''
    if can_manage:
        try:
            if person.is_active:
                status.check_can_deactivate(person, viewer)
            else:
                status.check_can_reactivate(person)
        except status.StatusError as exc:
            blocked = str(exc)
    return {
        'person': person, 'request': request, 'csrf_token': context.get('csrf_token'),
        'can_manage': can_manage, 'blocked': blocked,
        'history': person.status_changes.select_related('by')[:10],
    }
