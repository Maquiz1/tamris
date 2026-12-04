import datetime

from django.core.management.base import BaseCommand
from django.utils import timezone

from notifications import broadcasts
from notifications.models import Broadcast, BroadcastRecipient


class Command(BaseCommand):
    help = ('Finish sending Admin messages (Notifications -> Send a message) that stopped part-way, '
            'for example because the app restarted. Run every 10 minutes; usually there is nothing to do.')

    def handle(self, *args, **options):
        stale = timezone.now() - datetime.timedelta(minutes=10)
        # People claimed by a sender that stopped before finishing go back in the queue
        BroadcastRecipient.objects.filter(status='sending', broadcast__created_at__lt=stale, sent_at__isnull=True).update(status='pending')
        resumed = 0
        for broadcast in Broadcast.objects.filter(status='sending', created_at__lt=stale):
            broadcasts.deliver(broadcast)
            resumed += 1
        self.stdout.write(f'Messages resumed: {resumed}')
