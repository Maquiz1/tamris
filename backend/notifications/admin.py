from django.contrib import admin

from .models import EmailLog, NotificationPreference, NotificationSwitch, SmsLog


@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'recipient', 'subject', 'kind', 'status')
    list_filter = ('status', 'kind')
    search_fields = ('recipient', 'subject')


@admin.register(SmsLog)
class SmsLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'phone', 'kind', 'status', 'provider')
    list_filter = ('status', 'kind', 'provider')
    search_fields = ('phone', 'message')


admin.site.register(NotificationSwitch)
admin.site.register(NotificationPreference)
