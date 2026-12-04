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
        return kinds.short_label(self.kind)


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
        return kinds.short_label(self.kind)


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
    Something waiting at the same step, tracked so reminders go out after 7, 14 and 30 days
    and then every 30 days until it moves on (notifications.reminders).

    item:  what is waiting, e.g. 'app:12', 'profile:40', 'claim:3'
    stage: the step it is waiting at, e.g. 'pay:88' or 'UNDER_REVIEW'. When the stage changes
           the clock starts again, the reminders already sent are forgotten and a pause ends.
    """
    item = models.CharField(max_length=40, unique=True)
    stage = models.CharField(max_length=60)
    waiting_since = models.DateTimeField()
    reminders_sent = models.JSONField(default=list, blank=True)
    last_reminder_at = models.DateTimeField(null=True, blank=True)

    # Shown on the Waiting work page; refreshed whenever the item is checked
    task = models.CharField(max_length=255, blank=True)
    who = models.CharField(max_length=160, blank=True)
    link = models.CharField(max_length=255, blank=True)
    for_applicant = models.BooleanField(default=False)

    # An Admin can pause the reminders for this item at this step
    paused = models.BooleanField(default=False)
    auto_paused = models.BooleanField(default=False, help_text='Paused by TAMRIS after 90 days without a response')
    pause_reason = models.TextField(blank=True)
    paused_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    paused_at = models.DateTimeField(null=True, blank=True)
    resume_on = models.DateField(null=True, blank=True)
    keep_reminding = models.BooleanField(default=False, help_text='An Admin resumed it: do not pause it automatically again at this step')

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.item} at {self.stage} since {self.waiting_since:%Y-%m-%d}'


class ReminderPauseLog(models.Model):
    """Every pause and resume of an item's reminders, for the History tab."""
    ACTIONS = [
        ('paused', 'Paused'),
        ('auto_paused', 'Paused by TAMRIS'),
        ('resumed', 'Resumed'),
        ('ended', 'Pause ended'),
    ]
    item = models.CharField(max_length=40, db_index=True)
    task = models.CharField(max_length=255, blank=True)
    action = models.CharField(max_length=20, choices=ACTIONS)
    reason = models.TextField(blank=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.item}: {self.action}'


class Broadcast(models.Model):
    """A message an Admin writes and sends to a group (Administration -> Notifications -> Send a message)."""
    AUDIENCES = [
        ('staff', 'All staff'),
        ('roles', 'Staff with chosen roles'),
        ('applicants', 'All applicants'),
        ('verified_applicants', 'Applicants verified by the Council'),
        ('everyone', 'Everyone (staff and applicants)'),
    ]
    STATUS_CHOICES = [('sending', 'Sending'), ('sent', 'Sent')]
    subject = models.CharField(max_length=200)
    body = models.TextField()
    audience = models.CharField(max_length=30, choices=AUDIENCES)
    roles = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='sending')
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.subject

    @property
    def audience_label(self):
        label = dict(self.AUDIENCES).get(self.audience, self.audience)
        return f"{label}: {', '.join(self.roles)}" if self.audience == 'roles' and self.roles else label

    def counts(self):
        from django.db.models import Count
        found = dict(self.recipients.values_list('status').annotate(n=Count('id')))
        return {'total': sum(found.values()), 'sent': found.get('sent', 0), 'failed': found.get('failed', 0),
                'skipped': found.get('skipped', 0), 'pending': found.get('pending', 0)}


class BroadcastRecipient(models.Model):
    """One person a Broadcast goes to, and what happened. Pending ones are picked up again if sending stopped."""
    STATUS_CHOICES = [('pending', 'Waiting'), ('sending', 'Sending'), ('sent', 'Sent'), ('failed', 'Failed'), ('skipped', 'Not sent')]
    broadcast = models.ForeignKey(Broadcast, on_delete=models.CASCADE, related_name='recipients')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    email = models.EmailField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    error_message = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['email']
        unique_together = [('broadcast', 'email')]
