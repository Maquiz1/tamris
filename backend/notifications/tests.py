import json
from io import BytesIO
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from notifications import service, sms
from notifications.models import EmailLog, NotificationPreference, NotificationSettings, NotificationSwitch, SmsLog
from users.models import CustomUser, Role

LOGGING_BACKEND = dict(EMAIL_BACKEND='notifications.backends.LoggingEmailBackend',
                       EMAIL_DELIVERY_BACKEND='django.core.mail.backends.locmem.EmailBackend')


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        role = lambda n: Role.objects.get_or_create(name=n)[0]
        cls.admin = CustomUser.objects.create_user(email='admin@n.test', password='x', role=role('Admin'), is_email_verified=True)
        cls.evaluator = CustomUser.objects.create_user(email='eval@n.test', password='x', role=role('Evaluator'), is_email_verified=True)
        cls.applicant = CustomUser.objects.create_user(email='app@n.test', password='x', role=role('Individual Applicant'),
                                                       is_email_verified=True, phone_number='0712345678')


@override_settings(**LOGGING_BACKEND)
class EmailLogTests(Base):
    def test_every_email_is_logged_with_its_kind(self):
        service.send_email('application_status', 'Update', 'Body', ['app@n.test', 'other@n.test'])
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual([m.to for m in mail.outbox], [['app@n.test'], ['other@n.test']])  # one each, no shared addresses
        rows = EmailLog.objects.order_by('recipient')
        self.assertEqual([(r.recipient, r.status, r.kind) for r in rows],
                         [('app@n.test', 'sent', 'application_status'), ('other@n.test', 'sent', 'application_status')])
        self.assertEqual(rows[0].user, self.applicant)
        self.assertNotIn('X-TAMRIS-Kind', mail.outbox[0].extra_headers)

    def test_django_emails_are_logged_too(self):
        from django.core.mail import send_mail
        send_mail('Password reset on TAMRIS', 'link', 'noreply@x', ['app@n.test'])
        self.assertEqual(EmailLog.objects.get().kind, 'password_reset')

    def test_failures_are_logged_with_the_reason(self):
        with mock.patch('django.core.mail.backends.locmem.EmailBackend.send_messages', side_effect=OSError('SMTP login refused')):
            service.send_email('application_status', 'Update', 'Body', ['app@n.test'])
            with self.assertRaises(OSError):
                service.send_email('otp', 'Code', 'Body', ['app@n.test'], fail_silently=False)
        failed = EmailLog.objects.filter(status='failed')
        self.assertEqual(failed.count(), 2)
        self.assertIn('SMTP login refused', failed.first().error_message)

    def test_switched_off_for_everyone(self):
        NotificationSwitch.objects.create(kind='application_status', email_enabled=False)
        service.send_email('application_status', 'Update', 'Body', ['app@n.test'])
        self.assertEqual(len(mail.outbox), 0)
        row = EmailLog.objects.get()
        self.assertEqual(row.status, 'skipped')
        self.assertIn('everyone', row.error_message)

    def test_essential_messages_ignore_every_switch(self):
        NotificationSwitch.objects.create(kind='otp', email_enabled=False)
        NotificationPreference.objects.create(user=self.applicant, email_enabled=False, summaries_enabled=False)
        service.send_email('otp', 'Code', 'Body', ['app@n.test'])
        self.assertEqual(len(mail.outbox), 1)

    def test_person_can_stop_reminders_but_keep_work_emails(self):
        NotificationPreference.objects.create(user=self.applicant, summaries_enabled=False)
        service.send_email('renewal_reminder', 'Renew', 'Body', ['app@n.test'])
        service.send_email('application_status', 'Update', 'Body', ['app@n.test'])
        self.assertEqual([m.subject for m in mail.outbox], ['Update'])
        self.assertIn('reminders', EmailLog.objects.get(status='skipped').error_message)


@override_settings(SMS_BACKEND='console')
class SmsTests(Base):
    def test_numbers(self):
        self.assertEqual(sms.to_msisdn('0712 345 678'), '255712345678')
        self.assertEqual(sms.to_msisdn('+255 612 345 678'), '255612345678')
        self.assertIsNone(sms.to_msisdn('0222 123 456'))
        self.assertIsNone(sms.to_msisdn(''))

    def test_sms_is_off_until_switched_on(self):
        service.send_sms('application_status', 'Hello', user=self.applicant)
        self.assertEqual(SmsLog.objects.get().status, 'skipped')
        NotificationSwitch.objects.create(kind='application_status', sms_enabled=True)
        entry = service.send_sms('application_status', 'Hello', user=self.applicant)
        self.assertEqual((entry.status, entry.provider, entry.phone), ('sent', 'console', '255712345678'))

    def test_person_can_switch_sms_off(self):
        NotificationSwitch.objects.create(kind='application_status', sms_enabled=True)
        NotificationPreference.objects.create(user=self.applicant, sms_enabled=False)
        self.assertEqual(service.send_sms('application_status', 'Hello', user=self.applicant).status, 'skipped')

    def test_only_confirmed_numbers_when_asked(self):
        NotificationSwitch.objects.create(kind='application_status', sms_enabled=True)
        config = NotificationSettings.load(); config.sms_verified_only = True; config.save()
        self.assertIsNone(service.send_sms('application_status', 'Hello', user=self.applicant))
        self.applicant.is_phone_verified = True; self.applicant.save()
        self.assertEqual(service.send_sms('application_status', 'Hello', user=self.applicant).status, 'sent')

    def test_bad_number_is_logged_as_failed(self):
        entry = service.send_sms('test', 'Hello', phone='12345')
        self.assertEqual(entry.status, 'failed')
        self.assertIn('Not a Tanzanian mobile number', entry.error_message)

    def test_registration_decision_also_goes_by_sms(self):
        from users.emails import notify_applicant_registration_status
        NotificationSwitch.objects.create(kind='registration_status', sms_enabled=True)
        notify_applicant_registration_status(self.applicant, 'VERIFIED')
        self.assertIn('verified', SmsLog.objects.get().message)

    @override_settings(SMS_BACKEND='nextsms', NEXTSMS_API_TOKEN='token', NEXTSMS_SENDER_ID='TAMRIS')
    def test_nextsms_reply_is_read(self):
        reply = mock.MagicMock()
        reply.__enter__.return_value = reply
        reply.status = 200
        reply.read.return_value = json.dumps({'messages': [{'messageId': 'abc123', 'status': {'groupName': 'PENDING'}}]}).encode()
        with mock.patch('urllib.request.urlopen', return_value=reply) as urlopen:
            entry = service.send_sms('test', 'Hello', phone='0712345678')
        self.assertEqual((entry.status, entry.provider, entry.provider_message_id), ('sent', 'nextsms', 'abc123'))
        sent = json.loads(urlopen.call_args[0][0].data)
        self.assertEqual(sent, {'from': 'TAMRIS', 'to': '255712345678', 'text': 'Hello'})

    @override_settings(SMS_BACKEND='nextsms', NEXTSMS_API_TOKEN='')
    def test_missing_provider_details_fail_clearly(self):
        entry = service.send_sms('test', 'Hello', phone='0712345678')
        self.assertEqual(entry.status, 'failed')
        self.assertIn('NEXTSMS_API_TOKEN', entry.error_message)


@override_settings(SMS_BACKEND='console', **LOGGING_BACKEND)
class PagesTests(Base):
    def test_only_admins_see_logs_and_settings(self):
        for name in ('notifications:settings', 'notifications:email_log', 'notifications:sms_log'):
            self.client.force_login(self.evaluator)
            self.assertRedirects(self.client.get(reverse(name)), reverse('users:dashboard'), fetch_redirect_response=False)
            self.client.force_login(self.admin)
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_admin_switches_messages_off_and_on(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('notifications:settings'), {'action': 'save', 'email_new_registration': 'on', 'sms_application_status': 'on'})
        self.assertFalse(service.switch_for('application_status').email_enabled)
        self.assertTrue(service.switch_for('application_status').sms_enabled)
        self.assertTrue(service.switch_for('new_registration').email_enabled)
        self.assertFalse(NotificationSwitch.objects.filter(kind='otp').exists())  # essential: never stored as off

    def test_test_email_and_test_sms(self):
        self.client.force_login(self.admin)
        NotificationSwitch.objects.create(kind='test', email_enabled=False)  # ignored: tests always go out
        self.client.post(reverse('notifications:settings'), {'action': 'test_email', 'email': 'me@n.test'})
        self.assertEqual(mail.outbox[-1].to, ['me@n.test'])
        page = self.client.post(reverse('notifications:settings'), {'action': 'test_sms', 'phone': '0712345678'}, follow=True)
        self.assertContains(page, 'only recorded in the SMS log')
        self.assertEqual(SmsLog.objects.get().kind, 'test')
        log_page = self.client.get(reverse('notifications:email_log'), {'q': 'me@n.test'})
        self.assertContains(log_page, 'TAMRIS - Test email')

    def test_people_change_their_own_choices_and_admins_anyones(self):
        url = reverse('notifications:preferences', args=[self.applicant.pk])
        self.client.force_login(self.evaluator)
        self.client.post(url, {'next': '/account/'})
        self.assertFalse(NotificationPreference.objects.filter(user=self.applicant).exists())
        self.client.force_login(self.applicant)
        self.client.post(url, {'email_enabled': 'on', 'next': '/account/'})
        pref = NotificationPreference.objects.get(user=self.applicant)
        self.assertEqual((pref.email_enabled, pref.summaries_enabled, pref.sms_enabled), (True, False, False))
        self.client.force_login(self.admin)
        response = self.client.post(url, {'email_enabled': 'on', 'sms_enabled': 'on', 'next': 'https://evil.example.com/'})
        self.assertEqual(response.url, '/')
        pref.refresh_from_db()
        self.assertTrue(pref.sms_enabled)
        self.assertEqual(pref.updated_by, self.admin)

    def test_switches_show_on_account_and_profile_pages(self):
        self.client.force_login(self.applicant)
        self.assertContains(self.client.get(reverse('users:account_settings')), 'SMS messages to 0712345678')
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('users:system_user_detail', args=[self.evaluator.pk])), 'Reminders and monthly summaries')

    def test_monthly_summary_respects_the_persons_choice(self):
        from django.core.management import call_command
        from io import StringIO
        NotificationPreference.objects.create(user=self.admin, summaries_enabled=False)
        call_command('send_monthly_summaries', stdout=StringIO())
        self.assertNotIn(['admin@n.test'], [m.to for m in mail.outbox])
        self.assertTrue(EmailLog.objects.filter(recipient='admin@n.test', status='skipped', kind='monthly_summary').exists())
        call_command('send_monthly_summaries', '--email', 'admin@n.test', stdout=StringIO())  # a test still goes out
        self.assertEqual(mail.outbox[-1].to, ['admin@n.test'])


@override_settings(**LOGGING_BACKEND)
class BroadcastTests(TestCase):
    """Admins write one message to a group; only active, confirmed accounts get it; each person their own email."""

    def setUp(self):
        from users.models import CustomUser, Role
        role = lambda n: Role.objects.get_or_create(name=n)[0]
        make = lambda email, r, **kw: CustomUser.objects.create_user(email=email, password='x', role=role(r), **{'is_email_verified': True, **kw})
        self.admin = make('admin@msg.test', 'Admin')
        self.evaluator = make('eval@msg.test', 'Evaluator')
        self.finance = make('fin@msg.test', 'Accountant')
        self.unconfirmed = make('new@msg.test', 'Registrar', is_email_verified=False)
        self.inactive = make('gone@msg.test', 'Evaluator', is_active=False)
        self.applicant = make('app@msg.test', 'Individual Applicant', registration_status='VERIFIED', is_onboarding_complete=True)
        self.client.force_login(self.admin)

    def post(self, action, **data):
        payload = {'audience': 'staff', 'subject': 'Office closed on Friday', 'body': 'Dear colleagues,\n\nThe office is closed.', 'action': action}
        payload.update(data)
        return self.client.post(reverse('notifications:message_new'), payload)

    def test_preview_sends_nothing_then_send_reaches_only_active_confirmed_staff(self):
        from django.core import mail
        from notifications.models import Broadcast, EmailLog
        page = self.post('preview')
        self.assertContains(page, '3 people')                               # admin, evaluator, finance
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(Broadcast.objects.exists())

        self.post('send')
        broadcast = Broadcast.objects.get()
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ['admin@msg.test', 'eval@msg.test', 'fin@msg.test'])
        self.assertTrue(all(len(m.to) == 1 for m in mail.outbox))           # nobody sees the others
        self.assertIn('The office is closed.', mail.outbox[0].body)
        self.assertEqual(broadcast.status, 'sent')
        self.assertEqual(broadcast.counts()['sent'], 3)
        self.assertEqual(EmailLog.objects.filter(kind='announcement', status='sent').count(), 3)

    def test_roles_and_applicants(self):
        from notifications import broadcasts
        self.assertEqual(list(broadcasts.audience_users('roles', ['Accountant']).values_list('email', flat=True)), ['fin@msg.test'])
        self.assertEqual(list(broadcasts.audience_users('applicants').values_list('email', flat=True)), ['app@msg.test'])
        self.assertEqual(broadcasts.audience_users('everyone').count(), 4)
        page = self.post('preview', audience='roles')
        self.assertContains(page, 'Tick at least one role')

    def test_only_admins(self):
        from users.models import CustomUser
        self.client.force_login(self.evaluator)
        self.assertEqual(self.post('send').status_code, 302)
        from notifications.models import Broadcast
        self.assertFalse(Broadcast.objects.exists())

    def test_staff_emails_skip_unconfirmed_accounts(self):
        from users.emails import staff_emails
        self.assertEqual(staff_emails(['Registrar']), [])
        self.assertEqual(staff_emails(['Evaluator']), ['eval@msg.test'])
