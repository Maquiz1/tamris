


from django.test import TestCase
from django.urls import reverse

from users.models import CustomUser, Role


class SuperuserHiddenTests(TestCase):
    """Superusers are managed in Django admin only; staff screens never show or edit them."""

    @classmethod
    def setUpTestData(cls):
        cls.admin_role = Role.objects.create(name='Admin')
        cls.applicant_role = Role.objects.create(name='Individual Applicant')
        cls.registrar_role = Role.objects.create(name='Registrar')
        cls.admin = CustomUser.objects.create_user(email='admin@example.com', password='x', role=cls.admin_role, is_email_verified=True)
        cls.root = CustomUser.objects.create_superuser(email='root@example.com', password='x')
        cls.root_applicant = CustomUser.objects.create_superuser(email='root2@example.com', password='x', role=cls.applicant_role)
        cls.registrar = CustomUser.objects.create_user(email='registrar@example.com', password='x', role=cls.registrar_role)

    def test_lists_hide_superusers(self):
        self.client.force_login(self.admin)
        staff = self.client.get(reverse('users:system_users_list'))
        self.assertNotContains(staff, 'root@example.com')
        self.assertContains(staff, 'registrar@example.com')
        applicants = self.client.get(reverse('users:applicant_users_list'), {'q': 'root'})
        self.assertNotContains(applicants, 'root2@example.com')
        self.assertNotContains(self.client.get(reverse('reports:users')), 'root@example.com')

    def test_superuser_pages_not_found(self):
        self.client.force_login(self.admin)
        for name in ('users:system_user_detail', 'users:system_user_update', 'users:resend_staff_activation'):
            self.assertEqual(self.client.get(reverse(name, args=[self.root.pk])).status_code, 404, name)

    def test_superuser_also_does_not_see_superusers_in_lists(self):
        self.client.force_login(self.root)
        self.assertNotContains(self.client.get(reverse('users:system_users_list')), 'root2@example.com')


class ApplicantNameDisplayTests(TestCase):
    """Applicant names, phone and region show on staff screens (they read the current profile models)."""

    def test_names_show_in_applicants_list_and_payment_page(self):
        from users.models import Applicant, Individual, Organization, ApplicantContact, ApplicantAddress
        from medicines.models import MedicineApplication, Payment
        admin = CustomUser.objects.create_user(email='a@example.com', password='x', role=Role.objects.create(name='Admin'), is_email_verified=True)
        finance = CustomUser.objects.create_user(email='f@example.com', password='x', role=Role.objects.create(name='Accountant'), is_email_verified=True)
        person = CustomUser.objects.create_user(email='p@example.com', password='x', role=Role.objects.create(name='Individual Applicant'), phone_number='0712345678')
        company = CustomUser.objects.create_user(email='c@example.com', password='x', role=Role.objects.create(name='Company Applicant'))
        p = Applicant.objects.create(user=person, applicant_type='Individual')
        Individual.objects.create(applicant=p, first_name='Asha', last_name='Juma')
        ApplicantAddress.objects.create(applicant=p, region='Tabora', district='Urambo')
        c = Applicant.objects.create(user=company, applicant_type='Organization')
        Organization.objects.create(applicant=c, organization_name='Wabeloya Natural Therapies')
        ApplicantContact.objects.create(applicant=c, mobile_phone='0755000111', email='c@example.com')

        self.client.force_login(admin)
        page = self.client.get(reverse('users:applicant_users_list'))
        self.assertContains(page, 'Asha Juma')
        self.assertContains(page, 'Wabeloya Natural Therapies')
        self.assertContains(self.client.get(reverse('users:applicant_users_list'), {'q': 'Wabeloya'}), 'c@example.com')

        app = MedicineApplication.objects.create(applicant=person, application_type='LISTING', medicine_name='Jocha', indications='x', dosage_form='UNGA', status='PENDING_APPLICATION_FEE')
        payment = Payment.objects.create(application=app, payment_type='LISTING_APP_FEE', amount=1000)
        self.client.force_login(finance)
        page = self.client.get(reverse('medicines:staff_payment_detail', args=[payment.pk]))
        self.assertContains(page, 'Asha Juma')
        self.assertContains(page, '0712345678')
        self.assertContains(page, 'Urambo, Tabora')


class UnverifiedApplicantTests(TestCase):
    """People who never received their email code can be found and helped by staff."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = CustomUser.objects.create_user(email='admin@x.com', password='x', role=Role.objects.create(name='Admin'), is_email_verified=True)
        cls.evaluator = CustomUser.objects.create_user(email='ev@x.com', password='x', role=Role.objects.create(name='Evaluator'), is_email_verified=True)
        Role.objects.create(name='Individual Applicant')
        cls.stuck = CustomUser.objects.create_user(email='stuck@x.com', password='x')  # registered, no code, no type yet

    def test_unverified_registrant_listed_and_filtered(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse('users:applicant_users_list'), {'status': 'unverified'})
        self.assertContains(page, 'stuck@x.com')
        self.assertContains(page, 'Waiting for email code')
        self.assertEqual(page.context['unverified_count'], 1)
        self.assertNotContains(page, 'ev@x.com')

    def test_resend_code_sends_email(self):
        from django.core import mail
        self.client.force_login(self.evaluator)
        self.client.post(reverse('users:resend_applicant_otp', args=[self.stuck.pk]))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('verification code', mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to, ['stuck@x.com'])

    def test_failed_email_is_reported_not_hidden(self):
        from unittest import mock
        self.client.force_login(self.admin)
        with mock.patch('django.core.mail.message.EmailMessage.send', side_effect=OSError('SMTP login refused')):
            response = self.client.post(reverse('users:resend_applicant_otp', args=[self.stuck.pk]), follow=True)
        self.assertContains(response, 'SMTP login refused')

    def test_only_admin_can_verify_manually(self):
        self.client.force_login(self.evaluator)
        self.client.post(reverse('users:verify_applicant_email', args=[self.stuck.pk]))
        self.stuck.refresh_from_db()
        self.assertFalse(self.stuck.is_email_verified)
        self.client.force_login(self.admin)
        self.client.post(reverse('users:verify_applicant_email', args=[self.stuck.pk]), {'next': 'https://evil.example.com/'})
        self.stuck.refresh_from_db()
        self.assertTrue(self.stuck.is_email_verified)
        self.assertIn('verified manually by admin@x.com', self.stuck.review_remarks)


class RegistrationBotProtectionTests(TestCase):
    """The public sign-up form turns away automated submissions without bothering real people."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def form(self, email, seconds_ago=10, **extra):
        import secrets
        import time
        from django.core import signing
        from users import antibot
        nonce = secrets.token_hex(12)
        data = {
            'email': email, 'password1': 'Dawa-Asili-2026!', 'password2': 'Dawa-Asili-2026!',
            'form_token': signing.dumps({'t': time.time() - seconds_ago, 'n': nonce}, salt='tamris.register'),
            'captcha': antibot.captcha_answer(nonce).lower(),
        }
        data.update(extra)
        return data

    def test_wrong_or_missing_captcha_is_blocked(self):
        self.client.post(reverse('users:frontend_register'), self.form('wrong@example.com', captcha='AAAAA'))
        data = self.form('nocaptcha@example.com'); data.pop('captcha')
        self.client.post(reverse('users:frontend_register'), data)
        self.assertFalse(CustomUser.objects.filter(email__in=['wrong@example.com', 'nocaptcha@example.com']).exists())

    def test_wrong_captcha_shows_clear_message_and_new_picture(self):
        response = self.client.post(reverse('users:frontend_register'), self.form('typo@example.com', captcha='AAAAA'), follow=True)
        self.assertContains(response, 'did not match the picture')
        self.assertContains(response, 'data:image/png;base64,')

    def test_captcha_picture_cannot_be_reused(self):
        first = self.form('first@example.com')
        self.client.post(reverse('users:frontend_register'), first)
        self.client.logout()
        again = dict(first, email='second@example.com')
        self.client.post(reverse('users:frontend_register'), again)
        self.assertTrue(CustomUser.objects.filter(email='first@example.com').exists())
        self.assertFalse(CustomUser.objects.filter(email='second@example.com').exists())

    def test_old_token_without_captcha_is_blocked(self):
        import time
        from django.core import signing
        data = self.form('old@example.com')
        data['form_token'] = signing.dumps({'t': time.time() - 10}, salt='tamris.register')
        self.client.post(reverse('users:frontend_register'), data)
        self.assertFalse(CustomUser.objects.filter(email='old@example.com').exists())

    def test_real_person_can_register(self):
        response = self.client.post(reverse('users:frontend_register'), self.form('mganga@example.com'))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(CustomUser.objects.filter(email='mganga@example.com').exists())

    def test_hidden_field_blocks_bot_and_sends_no_email(self):
        from django.core import mail
        self.client.post(reverse('users:frontend_register'), self.form('bot@example.com', website='http://spam.example'))
        self.assertFalse(CustomUser.objects.filter(email='bot@example.com').exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_too_fast_or_without_token_is_blocked(self):
        self.client.post(reverse('users:frontend_register'), self.form('fast@example.com', seconds_ago=0))
        data = self.form('notoken@example.com'); data.pop('form_token')
        self.client.post(reverse('users:frontend_register'), data)
        self.assertFalse(CustomUser.objects.filter(email__in=['fast@example.com', 'notoken@example.com']).exists())

    def test_sign_ups_per_address_are_limited(self):
        for i in range(7):
            self.client.logout()
            self.client.post(reverse('users:frontend_register'), self.form(f'many{i}@example.com'), REMOTE_ADDR='10.0.0.9')
        self.assertEqual(CustomUser.objects.filter(email__startswith='many').count(), 5)

    def test_form_page_has_token_and_trap(self):
        page = self.client.get(reverse('users:frontend_register'))
        self.assertContains(page, 'name="form_token"')
        self.assertContains(page, 'name="website"')
        self.assertContains(page, 'name="captcha"')
        self.assertContains(page, 'data:image/png;base64,')
        self.assertNotContains(page, 'captcha_answer')


class PurgeUnverifiedSignupsTests(TestCase):
    def test_lists_first_and_deletes_only_empty_unconfirmed_accounts(self):
        import datetime
        from io import StringIO
        from django.core.management import call_command
        from django.utils import timezone
        old = timezone.now() - datetime.timedelta(days=10)
        bot = CustomUser.objects.create_user(email='bot@spam.com', password='x')
        recent = CustomUser.objects.create_user(email='recent@spam.com', password='x')
        confirmed = CustomUser.objects.create_user(email='real@example.com', password='x', is_email_verified=True)
        CustomUser.objects.filter(pk__in=[bot.pk, confirmed.pk]).update(date_joined=old)

        out = StringIO()
        call_command('purge_unverified_signups', stdout=out)
        self.assertIn('bot@spam.com', out.getvalue())
        self.assertIn('Nothing was changed', out.getvalue())
        self.assertTrue(CustomUser.objects.filter(email='bot@spam.com').exists())

        call_command('purge_unverified_signups', '--confirm', stdout=StringIO())
        self.assertFalse(CustomUser.all_objects.filter(email='bot@spam.com').exists())
        self.assertTrue(CustomUser.objects.filter(email='recent@spam.com').exists())
        self.assertTrue(CustomUser.objects.filter(email='real@example.com').exists())


class GreetingAndUsernameLoginTests(TestCase):
    def setUp(self):
        from users.models import CustomUser
        self.User = CustomUser
        self.user = CustomUser.objects.create_user(email='Jane@Example.com', password='Pass-12345', is_email_verified=True)

    def test_greeting_order(self):
        u = self.user
        self.assertEqual(u.greeting_name, 'Jane@example.com')          # nothing else known: email
        u.username = 'Jane.M'; u.save()
        self.assertEqual(u.username, 'jane.m')                           # stored in lower case
        self.assertEqual(u.greeting_name, 'jane.m')                      # username next
        u.first_name, u.last_name = 'Jane', 'Mushi'; u.save()
        self.assertEqual(u.greeting_name, 'Jane Mushi')                  # full name first
        u.name_prefix = 'Dr.'; u.save()
        self.assertEqual(u.greeting_name, 'Dr. Jane Mushi')              # with title
        self.assertEqual(u.avatar_initial, 'J')
        u.username = ''; u.save()
        self.assertIsNone(self.User.objects.get(pk=u.pk).username)       # blank is stored as empty, not ''

    def test_sign_in_with_email_or_username(self):
        self.user.username = 'jmushi'; self.user.save()
        login = reverse('users:frontend_login')
        for value in ('Jane@Example.com', 'jane@example.com', 'jmushi', 'JMushi'):
            self.client.logout()
            page = self.client.post(login, {'username': value, 'password': 'Pass-12345'})
            self.assertRedirects(page, reverse('users:dashboard'), fetch_redirect_response=False, msg_prefix=value)
        self.client.logout()
        page = self.client.post(login, {'username': 'jmushi', 'password': 'wrong'})
        self.assertContains(page, 'correct email or username')

    def test_username_does_not_work_before_email_is_confirmed(self):
        u = self.User.objects.create_user(email='new@example.com', password='Pass-12345', username='newbie')
        page = self.client.post(reverse('users:frontend_login'), {'username': 'newbie', 'password': 'Pass-12345'})
        self.assertEqual(page.status_code, 200)  # form shown again with an error
        page = self.client.post(reverse('users:frontend_login'), {'username': u.email, 'password': 'Pass-12345'})
        self.assertRedirects(page, reverse('users:frontend_verify_otp'), fetch_redirect_response=False)

    def test_unconfirmed_account_can_only_reach_the_code_page(self):
        u = self.User.objects.create_user(email='new@example.com', password='Pass-12345')
        self.client.force_login(u)
        for url in (reverse('users:dashboard'), reverse('users:account_settings'), reverse('users:onboarding'), '/medicines/'):
            page = self.client.get(url)
            self.assertRedirects(page, reverse('users:frontend_verify_otp'), fetch_redirect_response=False, msg_prefix=url)
        self.assertEqual(self.client.get(reverse('users:frontend_verify_otp')).status_code, 200)
        self.assertEqual(self.client.get(reverse('users:frontend_logout')).status_code, 302)

    def test_account_settings(self):
        other = self.User.objects.create_user(email='o@example.com', password='x', username='taken', is_email_verified=True)
        self.client.force_login(self.user)
        url = reverse('users:account_settings')
        self.assertContains(self.client.get(url), 'You will be greeted as')
        page = self.client.post(url, {'name_prefix': 'Prof.', 'first_name': 'Jane', 'last_name': 'Mushi', 'username': 'TAKEN'})
        self.assertContains(page, 'already taken')
        page = self.client.post(url, {'name_prefix': 'Prof.', 'first_name': 'Jane', 'last_name': 'Mushi', 'username': 'jane_m'})
        self.assertRedirects(page, url)
        self.user.refresh_from_db()
        self.assertEqual((self.user.greeting_name, self.user.username), ('Prof. Jane Mushi', 'jane_m'))
        page = self.client.post(url, {'username': 'bad name!'})
        self.assertContains(page, 'starting with a letter')


class ExistingSessionsSurviveTests(TestCase):
    def test_session_from_before_the_new_backend_still_works(self):
        from django.contrib.auth import SESSION_KEY, BACKEND_SESSION_KEY, HASH_SESSION_KEY
        u = CustomUser.objects.create_user(email='old@example.com', password='x', is_email_verified=True)
        session = self.client.session
        session[SESSION_KEY] = str(u.pk)
        session[BACKEND_SESSION_KEY] = 'django.contrib.auth.backends.ModelBackend'
        session[HASH_SESSION_KEY] = u.get_session_auth_hash()
        session.save()
        page = self.client.get(reverse('users:account_settings'))
        self.assertEqual(page.status_code, 200)


class SidebarMenuTests(TestCase):
    """Each role sees its own menu, in sections, and every link it sees opens for that role."""

    ROLES = ['Admin', 'Evaluator', 'Inspector', 'Accountant', 'Registrar', 'Committee', 'Data Clerk']

    @classmethod
    def setUpTestData(cls):
        cls.users = {}
        for name in cls.ROLES:
            role, _ = Role.objects.get_or_create(name=name)
            cls.users[name] = CustomUser.objects.create_user(
                email=f"{name.lower().replace(' ', '')}@menu.test", password='x', role=role, is_email_verified=True)
        from users.models import Applicant, Individual
        role, _ = Role.objects.get_or_create(name='Individual Applicant')
        cls.applicant = CustomUser.objects.create_user(
            email='applicant@menu.test', password='x', role=role, is_email_verified=True,
            is_onboarding_complete=True, registration_status='VERIFIED')
        profile = Applicant.objects.create(user=cls.applicant, applicant_type='Individual')
        Individual.objects.create(applicant=profile, first_name='Neema', last_name='Saidi')
        cls.root = CustomUser.objects.create_superuser(email='root@menu.test', password='x', is_email_verified=True)

    def menu(self, user):
        self.client.force_login(user)
        response = self.client.get(reverse('users:dashboard'), follow=True)
        self.assertEqual(response.status_code, 200)
        return response.context['nav_sections']

    @staticmethod
    def links(sections):
        for section in sections:
            for item in section['items']:
                if item['url']:
                    yield item['label'], item['url']
                for child in item['children']:
                    yield child['label'], child['url']

    @staticmethod
    def titles(sections):
        return [s['title'] for s in sections]

    def assert_links_open(self, user):
        dashboard = reverse('users:dashboard')
        for label, url in self.links(self.menu(user)):
            if url.startswith('/admin/'):
                continue
            response = self.client.get(url)
            if response.status_code == 302:
                self.assertNotEqual(response.url.split('?')[0], dashboard, f'{user.email}: "{label}" sends them back to the dashboard')
            else:
                self.assertEqual(response.status_code, 200, f'{user.email}: "{label}" ({url})')

    def test_every_link_opens_for_every_role(self):
        for user in list(self.users.values()) + [self.applicant, self.root]:
            with self.subTest(user=user.email):
                self.assert_links_open(user)

    def test_sections_follow_the_role(self):
        self.assertEqual(self.titles(self.menu(self.users['Accountant'])), [None, 'Finance', 'Reports', 'Resources', 'My account'])
        self.assertEqual(self.titles(self.menu(self.users['Data Clerk'])), [None, 'Applicants', 'Paper records', 'Reports', 'Resources', 'My account'])
        self.assertEqual(self.titles(self.menu(self.users['Inspector'])), [None, 'Evaluation', 'Reports', 'Resources', 'My account'])
        admin = self.titles(self.menu(self.users['Admin']))
        for title in ('Applicants', 'Evaluation', 'Registrar', 'Paper records', 'Finance', 'Reports', 'Administration'):
            self.assertIn(title, admin)
        self.assertEqual(self.titles(self.menu(self.applicant)), [None, 'My work', 'Apply', 'Records', 'Resources', 'My account'])

    def test_staff_do_not_see_applicant_pages_and_applicants_do_not_see_staff_pages(self):
        staff_labels = {label for label, _ in self.links(self.menu(self.users['Admin']))}
        self.assertNotIn('My applications', staff_labels)
        applicant_labels = {label for label, _ in self.links(self.menu(self.applicant))}
        for label in ('Payment verification', 'Board report', 'Staff accounts', 'Preliminary screening'):
            self.assertNotIn(label, applicant_labels)

    def test_unverified_applicant_cannot_see_apply(self):
        self.applicant.registration_status = 'PENDING'
        self.applicant.save()
        self.assertNotIn('Apply', self.titles(self.menu(self.applicant)))

    def test_no_coming_soon_links(self):
        self.client.force_login(self.root)
        page = self.client.get(reverse('users:dashboard'))
        self.assertNotContains(page, 'Coming Soon')
        self.assertContains(page, 'class="menu-header"')


class DeleteSignupsTests(TestCase):
    """Admins can delete sign-ups that never confirmed their email and have nothing attached; nothing else."""

    @classmethod
    def setUpTestData(cls):
        import datetime
        from django.utils import timezone
        role = lambda n: Role.objects.get_or_create(name=n)[0]
        cls.admin = CustomUser.objects.create_user(email='admin@del.test', password='x', role=role('Admin'), is_email_verified=True)
        cls.evaluator = CustomUser.objects.create_user(email='eval@del.test', password='x', role=role('Evaluator'), is_email_verified=True)
        old = timezone.now() - datetime.timedelta(days=10)
        cls.bot_old = CustomUser.objects.create_user(email='bot-old@del.test', password='x')
        cls.bot_new = CustomUser.objects.create_user(email='bot-new@del.test', password='x')
        CustomUser.objects.filter(pk=cls.bot_old.pk).update(date_joined=old)
        cls.real = CustomUser.objects.create_user(email='real@del.test', password='x', role=role('Individual Applicant'))  # chose a type
        CustomUser.objects.filter(pk=cls.real.pk).update(date_joined=old)
        cls.confirmed = CustomUser.objects.create_user(email='ok@del.test', password='x', is_email_verified=True)

    def exists(self, user):
        return CustomUser.all_objects.filter(pk=user.pk).exists()

    def test_admin_deletes_one_signup_completely(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse('users:applicant_users_list'), {'status': 'unverified'})
        self.assertContains(page, reverse('users:delete_signup', args=[self.bot_new.pk]))
        self.assertNotContains(page, reverse('users:delete_signup', args=[self.real.pk]))
        self.client.post(reverse('users:delete_signup', args=[self.bot_new.pk]))
        self.assertFalse(self.exists(self.bot_new))

    def test_accounts_with_anything_attached_are_refused(self):
        self.client.force_login(self.admin)
        for user in (self.real, self.confirmed, self.evaluator):
            self.client.post(reverse('users:delete_signup', args=[user.pk]))
            self.assertTrue(self.exists(user), user.email)

    def test_bulk_delete_respects_age_and_rules(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('users:purge_signups'), {'days': 7})
        self.assertFalse(self.exists(self.bot_old))
        self.assertTrue(self.exists(self.bot_new))
        self.assertTrue(self.exists(self.real))

    def test_only_admins(self):
        self.client.force_login(self.evaluator)
        self.client.post(reverse('users:delete_signup', args=[self.bot_new.pk]))
        self.client.post(reverse('users:purge_signups'), {'days': 0})
        self.assertTrue(self.exists(self.bot_new) and self.exists(self.bot_old))
        self.assertNotContains(self.client.get(reverse('users:applicant_users_list')), 'Remove automated sign-ups')


class DeactivateReactivateTests(TestCase):
    """Admins deactivate and reactivate accounts; the person is told by email; every change is recorded."""

    def setUp(self):
        from django.core import mail
        role = lambda n: Role.objects.get_or_create(name=n)[0]
        self.admin = CustomUser.objects.create_user(email='admin@acct.test', password='Pass-12345', role=role('Admin'), is_email_verified=True)
        self.evaluator = CustomUser.objects.create_user(email='eval@acct.test', password='Pass-12345', role=role('Evaluator'), is_email_verified=True)
        self.person = CustomUser.objects.create_user(email='person@acct.test', password='Pass-12345', role=role('Individual Applicant'),
                                                     is_email_verified=True, first_name='Asha', last_name='Juma')
        mail.outbox = []

    def test_deactivate_needs_a_reason_then_blocks_sign_in_and_emails_the_reason(self):
        from django.core import mail
        from users.models import AccountStatusChange
        self.client.force_login(self.admin)
        url = reverse('users:deactivate_user', args=[self.person.pk])
        self.client.post(url, {'reason': ''})
        self.person.refresh_from_db()
        self.assertTrue(self.person.is_active)

        self.client.post(url, {'reason': 'Duplicate account'})
        self.person.refresh_from_db()
        self.assertFalse(self.person.is_active)
        record = AccountStatusChange.objects.get(user=self.person)
        self.assertEqual((record.action, record.reason, record.by, record.email_sent), ('deactivated', 'Duplicate account', self.admin, True))
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ['person@acct.test'])
        self.assertIn('Duplicate account', message.body)
        self.assertIn('Duplicate account', message.alternatives[0][0])   # HTML version too

        self.client.logout()
        page = self.client.post(reverse('users:frontend_login'), {'username': 'person@acct.test', 'password': 'Pass-12345'})
        self.assertContains(page, 'has been deactivated')
        page = self.client.post(reverse('users:frontend_login'), {'username': 'person@acct.test', 'password': 'wrong'})
        self.assertNotContains(page, 'has been deactivated')              # only told with the right password

    def test_reactivate_sends_the_sign_in_link(self):
        from django.core import mail
        from users import account_status
        account_status.deactivate(self.person, self.admin, 'Left')
        mail.outbox = []
        self.client.force_login(self.admin)
        self.client.post(reverse('users:reactivate_user', args=[self.person.pk]), {'note': 'Welcome back'})
        self.person.refresh_from_db()
        self.assertTrue(self.person.is_active)
        body = mail.outbox[0].body
        self.assertIn(reverse('users:frontend_login'), body)
        self.assertIn(reverse('users:password_reset'), body)
        self.assertIn('Welcome back', body)
        self.assertEqual(list(self.person.status_changes.values_list('action', flat=True)), ['reactivated', 'deactivated'])

    def test_only_admins_and_never_yourself_or_the_last_admin(self):
        from users import account_status
        self.client.force_login(self.evaluator)
        self.client.post(reverse('users:deactivate_user', args=[self.person.pk]), {'reason': 'x'})
        self.person.refresh_from_db()
        self.assertTrue(self.person.is_active)
        with self.assertRaises(account_status.StatusError):
            account_status.deactivate(self.admin, self.admin, 'x')
        other = CustomUser.objects.create_user(email='admin2@acct.test', password='x', is_email_verified=True)
        other.additional_roles.add(Role.objects.get(name='Admin'))
        account_status.deactivate(self.admin, other, 'Moved on')     # another Admin is left
        with self.assertRaises(account_status.StatusError):
            account_status.deactivate(other, self.evaluator, 'x')     # would leave no Admin

    def test_account_box_on_staff_page_and_deactivated_filter(self):
        from users import account_status
        self.client.force_login(self.admin)
        page = self.client.get(reverse('users:system_user_detail', args=[self.evaluator.pk]))
        self.assertContains(page, 'Deactivate account')
        account_status.deactivate(self.evaluator, self.admin, 'On leave')
        page = self.client.get(reverse('users:system_user_detail', args=[self.evaluator.pk]))
        self.assertContains(page, 'Reactivate account')
        self.assertContains(page, 'On leave')
        account_status.deactivate(self.person, self.admin, 'Duplicate')
        page = self.client.get(reverse('users:applicant_users_list') + '?status=deactivated')
        self.assertContains(page, 'person@acct.test')

    def test_emails_have_a_named_sender_and_a_message_id_on_the_sending_domain(self):
        from django.core import mail
        from django.test import override_settings
        from users import account_status
        with override_settings(DEFAULT_FROM_EMAIL='info@tamris.org'):
            account_status.deactivate(self.person, self.admin, 'Duplicate')
        message = mail.outbox[0]
        self.assertEqual(message.from_email, 'TAMRIS <info@tamris.org>')
        self.assertTrue(message.extra_headers['Message-ID'].endswith('@tamris.org>'))


from django.test import override_settings


@override_settings(REQUIRE_COMPLETE_DETAILS=True)
class CompleteDetailsTests(TestCase):
    """Staff give title, names, phone and gender before using TAMRIS; individual applicants give title
    and gender before applying or paying; phone confirmation only when switched on."""

    def setUp(self):
        from users.models import Applicant, Individual
        role = lambda n: Role.objects.get_or_create(name=n)[0]
        self.staff = CustomUser.objects.create_user(email='staff@det.test', password='x', role=role('Evaluator'), is_email_verified=True)
        self.applicant = CustomUser.objects.create_user(
            email='app@det.test', password='x', role=role('Individual Applicant'), is_email_verified=True,
            is_onboarding_complete=True, registration_status='VERIFIED')
        profile = Applicant.objects.create(user=self.applicant, applicant_type='Individual')
        self.individual = Individual.objects.create(applicant=profile, first_name='Asha', last_name='Juma')
        self.details_url = reverse('users:complete_details')

    def give_staff_details(self, **extra):
        data = {'action': 'save', 'name_prefix': 'Dr.', 'first_name': 'Neema', 'last_name': 'Ali', 'phone_number': '0712 345 678', 'sex': 'Female'}
        data.update(extra)
        return self.client.post(self.details_url, data)

    def test_staff_must_complete_details_before_anything_else(self):
        self.client.force_login(self.staff)
        page = self.client.get(reverse('users:dashboard'))
        self.assertRedirects(page, self.details_url + '?next=/dashboard/', fetch_redirect_response=False)
        page = self.client.get(self.details_url)
        self.assertContains(page, 'Title, First name, Last name, Phone number, Gender')
        self.give_staff_details(phone_number='12345')                 # bad number: nothing saved
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.first_name, '')
        self.give_staff_details()
        self.staff.refresh_from_db()
        self.assertEqual((self.staff.name_prefix, self.staff.first_name, self.staff.phone_number, self.staff.sex), ('Dr.', 'Neema', '0712345678', 'Female'))
        self.assertEqual(self.client.get(reverse('users:dashboard')).status_code, 200)

    def test_applicant_sees_dashboard_but_cannot_apply_or_pay_until_title_and_gender_given(self):
        self.client.force_login(self.applicant)
        self.assertContains(self.client.get(reverse('users:dashboard')), 'Please complete your details')
        page = self.client.get(reverse('medicines:initiate_application', args=['LISTING']))
        self.assertTrue(page['Location'].startswith(self.details_url))
        self.client.post(self.details_url, {'action': 'save', 'name_prefix': 'Mrs.', 'sex': 'Female'})
        self.applicant.refresh_from_db()
        self.individual.refresh_from_db()
        self.assertEqual((self.applicant.name_prefix, self.individual.sex), ('Mrs.', 'Female'))
        self.assertEqual(self.client.get(reverse('medicines:initiate_application', args=['LISTING'])).status_code, 200)

    def test_phone_confirmation_only_when_switched_on_and_never_for_superusers(self):
        import pyotp
        from medicines.models import SystemSettings
        from notifications.models import SmsLog
        self.client.force_login(self.staff)
        self.give_staff_details()
        self.assertEqual(self.client.get(reverse('users:dashboard')).status_code, 200)   # switch off: fine

        SystemSettings.objects.filter(pk=SystemSettings.load().pk).update(require_phone_staff=True)
        self.assertEqual(self.client.get(reverse('users:dashboard')).status_code, 302)
        self.client.post(self.details_url, {'action': 'send_code'})
        self.assertTrue(SmsLog.objects.filter(kind='phone_otp', user=self.staff).exists())
        self.staff.refresh_from_db()
        self.client.post(self.details_url, {'action': 'verify_code', 'code': '000000'})
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_phone_verified)
        self.client.post(self.details_url, {'action': 'verify_code', 'code': pyotp.TOTP(self.staff.phone_otp_secret).now()})
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_phone_verified)
        self.assertEqual(self.client.get(reverse('users:dashboard')).status_code, 200)

        self.give_staff_details(phone_number='0799999999')                  # a new number must be confirmed again
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_phone_verified)

        root = CustomUser.objects.create_superuser(email='root@det.test', password='x', is_email_verified=True,
                                                   name_prefix='Mr.', first_name='R', last_name='T', phone_number='0711111111', sex='Male')
        self.client.force_login(root)
        self.assertEqual(self.client.get(reverse('users:dashboard')).status_code, 200)   # never held back by the phone

    def test_phone_switch_cannot_be_turned_on_while_sms_is_not_connected(self):
        from medicines.forms.legacy import SystemSettingsForm
        from medicines.models import SystemSettings
        config = SystemSettings.load()
        data = {f: getattr(config, f) for f in ('category_ii_certificate_code', 'listing_certificate_code', 'certificate_digits',
                                                'reference_prefix', 'listing_reference_code', 'category_ii_reference_code')}
        with override_settings(SMS_BACKEND='console'):
            form = SystemSettingsForm({**data, 'require_phone_applicants': 'on'}, instance=config)
            self.assertFalse(form.is_valid())
            self.assertIn('require_phone_applicants', form.errors)
        with override_settings(SMS_BACKEND='nextsms'):
            form = SystemSettingsForm({**data, 'require_phone_applicants': 'on'}, instance=config)
            self.assertTrue(form.is_valid(), form.errors)
