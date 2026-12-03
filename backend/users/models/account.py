from django.conf import settings
from django.db import models


class AccountStatusChange(models.Model):
    """Every time an Admin deactivates or reactivates an account: who, when and why."""
    ACTIONS = [
        ('deactivated', 'Deactivated'),
        ('reactivated', 'Reactivated'),
    ]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='status_changes')
    action = models.CharField(max_length=20, choices=ACTIONS)
    reason = models.TextField(blank=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    email_sent = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.user} {self.action} on {self.created_at:%Y-%m-%d}'
