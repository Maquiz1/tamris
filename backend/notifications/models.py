from django.conf import settings
from django.db import models

from . import kinds


class EmailLog(models.Model):
    """Every email TAMRIS tried to send, one row per recipient, and the ones it held back on purpose."""
    STATUS_CHOICES = [('sent', 'Sent'), ('failed', 'Failed'), ('skipped', 'Not sent (switched off)')]

    recipient = models.EmailField()
    subject = models.CharField(max_length=255)
    kind = models.CharField(max_length=40, blank=True, default='', db_index=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, db_index=True)
    error_message = models.TextField(blank=True, default='')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.subject} -> {self.recipient} ({self.status})'

    @property
    def kind_label(self):
        return kinds.label(self.kind)


class SmsLog(models.Model):
    """Every SMS TAMRIS tried to send."""
    STATUS_CHOICES = [('sending', 'Sending'), ('sent', 'Sent'), ('failed', 'Failed'), ('skipped', 'Not sent (switched off)')]

    phone = models.CharField(max_length=20)
    message = models.TextField()
    kind = models.CharField(max_length=40, blank=True, default='', db_index=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, db_index=True)
    error_message = models.TextField(blank=True, default='')
    provider = models.CharField(max_length=20, blank=True, default='')
    provider_message_id = models.CharField(max_length=100, blank=True, default='')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.kind} -> {self.phone} ({self.status})'

    @property
    def kind_label(self):
        return kinds.label(self.kind)


class NotificationSwitch(models.Model):
    """System-wide on/off for one kind of message (Administration -> Notifications)."""
    kind = models.CharField(max_length=40, unique=True)
    email_enabled = models.BooleanField(default=True)
    sms_enabled = models.BooleanField(default=False)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return kinds.label(self.kind)


class NotificationSettings(models.Model):
    """Single row: general notification settings."""
    sms_verified_only = models.BooleanField(
        default=False, help_text='Send SMS only to phone numbers the person has confirmed with a code.')
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class NotificationPreference(models.Model):
    """What one person agrees to receive. Essential messages (codes, password reset) ignore these."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notification_preference')
    email_enabled = models.BooleanField('Emails about my work and applications', default=True)
    summaries_enabled = models.BooleanField('Reminders and monthly summaries by email', default=True)
    sms_enabled = models.BooleanField('SMS messages', default=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Notification preferences of {self.user}'

    @classmethod
    def for_user(cls, user):
        obj, _ = cls.objects.get_or_create(user=user)
        return obj


class WaitingItem(models.Model):
    """
    Something that has been waiting at the same step, tracked by the daily
    send_action_reminders command so reminders go out after 7, 14 and 30 days.

    item:  what is waiting, e.g. 'app:12', 'profile:40', 'claim:3'
    stage: the step it is waiting at, e.g. 'pay:88' or 'UNDER_REVIEW'. When the stage
           changes the clock starts again and the reminders already sent are forgotten.
    """
    item = models.CharField(max_length=40, unique=True)
    stage = models.CharField(max_length=60)
    waiting_since = models.DateTimeField()
    reminders_sent = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.item} at {self.stage} since {self.waiting_since:%Y-%m-%d}'
