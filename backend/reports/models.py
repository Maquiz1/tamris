from django.conf import settings
from django.db import models


class MonthlySummarySent(models.Model):
    """One row per person per month, so a summary is never sent twice (for example if the job runs again)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='monthly_summaries')
    month = models.DateField(help_text='First day of the month the summary covers')
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'month'], name='one_summary_per_user_per_month')]
        ordering = ['-month', 'user']

    def __str__(self):
        return f'{self.user} – {self.month:%B %Y}'
