import datetime
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from medicines.models import MedicineApplication, Payment, InspectionSchedule
from users.models import CustomUser, Role

TODAY = timezone.localdate()


class ReportTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_roles', verbosity=0)
        role = lambda n: Role.objects.get(name=n)
        cls.admin = CustomUser.objects.create_user(email='admin@x.com', password='x', role=role('Admin'), is_email_verified=True)
        cls.finance = CustomUser.objects.create_user(email='fin@x.com', password='x', role=role('Accountant'), is_email_verified=True)
        cls.clerk = CustomUser.objects.create_user(email='clerk@x.com', password='x', role=role('Data Clerk'), is_email_verified=True)
        cls.committee = CustomUser.objects.create_user(email='com@x.com', password='x', role=role('Committee'), is_email_verified=True)
        cls.applicant = CustomUser.objects.create_user(email='app@x.com', password='x', role=role('Individual Applicant'))

    def app(self, **kw):
        defaults = dict(applicant=self.applicant, application_type='LISTING', status='UNDER_REVIEW',
                        medicine_name=f'Dawa {MedicineApplication.all_objects.count()}', indications='x', dosage_form='UNGA')
        defaults.update(kw)
        return MedicineApplication.objects.create(**defaults)

    def pay(self, app, **kw):
        defaults = dict(application=app, payment_type='LISTING_APP_FEE', amount=Decimal('10000'))
        defaults.update(kw)
        return Payment.objects.create(**defaults)


class AccessTests(ReportTestCase):
    def test_roles_only_open_their_reports(self):
        self.client.force_login(self.clerk)
        self.assertEqual(self.client.get(reverse('reports:payments')).status_code, 302)
        self.assertEqual(self.client.get(reverse('reports:revenue')).status_code, 302)
        self.assertEqual(self.client.get(reverse('reports:medicines')).status_code, 200)
        self.client.force_login(self.finance)
        self.assertEqual(self.client.get(reverse('reports:payments')).status_code, 200)
        self.assertEqual(self.client.get(reverse('reports:applications')).status_code, 302)
        self.client.force_login(self.applicant)
        self.assertEqual(self.client.get(reverse('reports:dashboard')).status_code, 302)

    def test_every_report_and_export_loads_for_committee(self):
        self.client.force_login(self.committee)
        for name in ('dashboard', 'applications', 'payments', 'revenue', 'renewals', 'medicines', 'evaluations', 'inspections', 'users'):
            self.assertEqual(self.client.get(reverse(f'reports:{name}')).status_code, 200, name)
            if name != 'dashboard':
                response = self.client.get(reverse(f'reports:{name}'), {'export': 'csv'})
                self.assertEqual(response['Content-Type'], 'text/csv', name)

    def test_dashboard_hides_cards_the_user_cannot_open(self):
        self.client.force_login(self.clerk)
        page = self.client.get(reverse('reports:dashboard'))
        self.assertNotContains(page, reverse('reports:payments'))
        self.assertContains(page, reverse('reports:medicines'))


class PaymentReportTests(ReportTestCase):
    def test_status_uses_control_number_and_totals_follow_filters(self):
        a = self.app()
        self.pay(a)  # awaiting
        self.pay(a, control_number='123456789012')  # submitted, no receipt yet
        self.pay(a, control_number='123456789013', is_verified=True, amount_paid=Decimal('9000'), verified_at=timezone.now())
        old = self.pay(a, control_number='123456789014', is_verified=True, verified_at=timezone.now())
        Payment.objects.filter(pk=old.pk).update(created_at=timezone.now() - datetime.timedelta(days=400))
        self.pay(a, paid_before_system=True, is_verified=True, amount_paid=Decimal('5000'))
        self.client.force_login(self.finance)

        page = self.client.get(reverse('reports:payments'))
        self.assertEqual(page.context['awaiting_count'], 1)
        self.assertEqual(page.context['pending_count'], 1)
        self.assertEqual(page.context['total_verified_amount'], Decimal('19000'))  # 9000 paid + 10000 billed (no amount entered)
        self.assertEqual(page.context['total_legacy_amount'], Decimal('5000'))

        since = (TODAY - datetime.timedelta(days=30)).isoformat()
        page = self.client.get(reverse('reports:payments'), {'start_date': since, 'source': 'system'})
        self.assertEqual(page.context['total_verified_amount'], Decimal('9000'))
        self.assertEqual(page.context['total_legacy_amount'], 0)
        self.assertContains(page, f'value="{since}"')

    def test_revenue_by_month_counts_received_money_by_verification_date(self):
        a = self.app()
        self.pay(a, control_number='123456789012', is_verified=True, amount_paid=Decimal('7000'), verified_at=timezone.now())
        self.pay(a, payment_type='LISTING_FEE', amount=Decimal('20000'), control_number='123456789013', is_verified=True, verified_at=timezone.now())
        self.pay(a, paid_before_system=True, is_verified=True, amount_paid=Decimal('3000'), verified_at=timezone.now())
        self.pay(a, control_number='123456789014')  # not verified: not revenue
        self.client.force_login(self.finance)
        page = self.client.get(reverse('reports:revenue'))
        self.assertEqual(page.context['grand_total'], Decimal('27000'))
        self.assertEqual(page.context['legacy_total'], Decimal('3000'))
        self.assertEqual(len(page.context['month_labels']), 12)
        self.assertEqual(page.context['month_totals'][-1], Decimal('27000'))


class RegisterAndRenewalTests(ReportTestCase):
    def test_renewal_windows(self):
        cert = lambda days, **kw: self.app(status='FULL_REGISTRATION', certificate_number=f'TZ26TL{9000 + days + 500:04d}',
                                          certificate_issued_on=TODAY - datetime.timedelta(days=300),
                                          certificate_expires_on=TODAY + datetime.timedelta(days=days), **kw)
        cert(-5)
        cert(5)
        cert(25)
        cert(80)
        cert(200)
        cert(10, is_legacy=True, legacy_verification_status='PENDING')  # not verified yet: left out
        self.client.force_login(self.committee)
        page = self.client.get(reverse('reports:renewals'))
        self.assertEqual(page.context['counts'], {'expired': 1, '7': 1, '30': 2, '90': 3})
        self.assertEqual(page.context['certificates'].paginator.count, 3)
        self.assertEqual(self.client.get(reverse('reports:renewals'), {'window': 'expired'}).context['certificates'].paginator.count, 1)

        register = self.client.get(reverse('reports:medicines'))
        self.assertEqual(register.context['full_count'], 4)
        self.assertEqual(register.context['provisional_count'], 1)

    def test_void_and_unverified_legacy_left_out_and_labels_readable(self):
        self.app(status='PENDING_EVALUATION_FEE')
        self.app(is_void=True)
        self.app(status='FULL_REGISTRATION', is_legacy=True, legacy_verification_status='PENDING', certificate_number='TZ26TM0001')
        self.client.force_login(self.admin)
        page = self.client.get(reverse('reports:applications'))
        self.assertEqual(page.context['total_count'], 1)
        dashboard = self.client.get(reverse('reports:dashboard'))
        self.assertIn('Pending: Ada ya tathmini', dashboard.context['status_labels'])
        self.assertNotIn('PENDING_EVALUATION_FEE', dashboard.context['status_labels'])

    def test_lists_are_paged(self):
        for _ in range(30):
            self.app()
        self.client.force_login(self.admin)
        page = self.client.get(reverse('reports:applications'), {'type': 'LISTING'})
        self.assertEqual(len(page.context['applications'].object_list), 25)
        self.assertContains(page, 'type=LISTING&page=2')


class InspectionReportTests(ReportTestCase):
    def test_outcomes_counted(self):
        a = self.app(application_type='CATEGORY_II', status='INSPECTION_COMPLETED')
        b = self.app(application_type='CATEGORY_II', status='INSPECTION_COMPLETED')
        start = timezone.now()
        InspectionSchedule.objects.create(application=a, status='COMPLETED', gmp_compliant=False, start_date_time=start)
        InspectionSchedule.objects.create(application=a, status='COMPLETED', gmp_compliant=True, start_date_time=start)
        InspectionSchedule.objects.create(application=b, status='COMPLETED', gmp_compliant=True, start_date_time=start)
        InspectionSchedule.objects.create(application=b, status='SCHEDULED', start_date_time=start)
        self.client.force_login(self.committee)
        page = self.client.get(reverse('reports:inspections'))
        self.assertEqual(page.context['compliant_count'], 2)
        self.assertEqual(page.context['not_compliant_count'], 1)
        self.assertEqual(page.context['reinspection_count'], 1)
        self.assertEqual(self.client.get(reverse('reports:inspections'), {'result': 'not_compliant'}).context['inspections'].paginator.count, 1)


class BoardReportTests(ReportTestCase):
    def test_board_report_figures_and_access(self):
        registrar = CustomUser.objects.create_user(email='reg@x.com', password='x', role=Role.objects.get(name='Registrar'), is_email_verified=True)
        submitted = timezone.now() - datetime.timedelta(days=20)
        issued = self.app(status='FULL_REGISTRATION', certificate_number='TZ26TL0901', submitted_at=submitted,
                          certificate_issued_on=TODAY, certificate_expires_on=TODAY + datetime.timedelta(days=365))
        self.app(status='UNDER_REVIEW', submitted_at=timezone.now())
        self.pay(issued, control_number='123456789012', is_verified=True, amount_paid=Decimal('5000'), verified_at=timezone.now())

        for user in (self.admin, self.committee, registrar):
            self.client.force_login(user)
            page = self.client.get(reverse('reports:board'))
            self.assertEqual(page.status_code, 200, user.email)
        now = page.context['now']
        self.assertEqual(now['certificates_issued'], 1)
        self.assertEqual(now['median_days'], 20)
        self.assertEqual(now['revenue'], Decimal('5000'))
        self.assertEqual(page.context['register']['valid'], 1)
        self.assertEqual(page.context['pipeline_total'], 1)
        self.assertEqual(self.client.get(reverse('reports:board'), {'export': 'csv'})['Content-Type'], 'text/csv')
        self.assertEqual(self.client.get(reverse('reports:board'), {'period': 'custom', 'start_date': '2026-01-01', 'end_date': '2026-03-31'}).status_code, 200)

        for user in (self.finance, self.clerk):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse('reports:board')).status_code, 302)


class RedesignedPagesTests(ReportTestCase):
    def test_pages_render_for_each_role(self):
        from users.models import CustomUser as U
        evaluator = U.objects.create_user(email='ev@x.com', password='x', role=Role.objects.get(name='Evaluator'), is_email_verified=True)
        for user, name in ((self.admin, 'users:dashboard'), (self.finance, 'users:dashboard'), (evaluator, 'users:dashboard'),
                           (self.admin, 'users:system_users_list'), (self.admin, 'users:applicant_users_list'),
                           (self.admin, 'reports:board')):
            self.client.force_login(user)
            page = self.client.get(reverse(name))
            self.assertEqual(page.status_code, 200, f'{name} as {user.email}')
            self.assertContains(page, 'tamris-enterprise.css')
            self.assertNotContains(page, 'doctors-cards.html')  # old theme demo links are gone

    def test_sign_in_pages_render(self):
        self.client.logout()
        for name in ('users:frontend_login', 'users:frontend_register', 'users:password_reset'):
            page = self.client.get(reverse(name))
            self.assertEqual(page.status_code, 200, name)
            self.assertContains(page, 'auth-brand')
        page = self.client.post(reverse('users:frontend_login'), {'username': 'admin@x.com', 'password': 'wrong'})
        self.assertContains(page, 'Please enter a correct')
        page = self.client.post(reverse('users:frontend_login'), {'username': 'admin@x.com', 'password': 'x'})
        self.assertRedirects(page, reverse('users:dashboard'), fetch_redirect_response=False)

    def test_applicant_counters_at_top_of_table(self):
        self.client.force_login(self.admin)
        before = self.client.get(reverse('users:applicant_users_list')).context['counters']['unverified']
        CustomUser.objects.create_user(email='bot1@spam.com', password='x')
        page = self.client.get(reverse('users:applicant_users_list'))
        self.assertEqual(page.context['counters']['unverified'], before + 1)
        self.assertContains(page, 'Waiting for email code')


class MonthlySummaryTests(TestCase):
    """On the first of the month everyone gets last month's figures for their role, once."""

    @classmethod
    def setUpTestData(cls):
        role = lambda n: Role.objects.get_or_create(name=n)[0]
        make = lambda email, r, **kw: CustomUser.objects.create_user(email=email, password='x', role=role(r), is_email_verified=True, **kw)
        cls.admin = make('admin@sum.test', 'Admin', first_name='Amina', last_name='Mushi', name_prefix='Dr.')
        cls.finance = make('fin@sum.test', 'Accountant')
        cls.inspector = make('insp@sum.test', 'Inspector')
        cls.registrar = make('reg@sum.test', 'Registrar')
        cls.clerk = make('clerk@sum.test', 'Data Clerk')
        cls.applicant = make('app@sum.test', 'Individual Applicant')
        cls.idle_applicant = make('idle@sum.test', 'Individual Applicant')
        cls.unconfirmed = CustomUser.objects.create_user(email='bot@sum.test', password='x', role=role('Evaluator'), is_email_verified=False)
        cls.root = CustomUser.objects.create_superuser(email='root@sum.test', password='x', is_email_verified=True)
        from reports import monthly
        cls.start, cls.end = monthly.previous_month()
        in_month = timezone.make_aware(datetime.datetime.combine(cls.start + datetime.timedelta(days=3), datetime.time(10)))
        app = MedicineApplication.objects.create(applicant=cls.applicant, application_type='LISTING', status='UNDER_REVIEW',
                                                 medicine_name='Dawa ya Kikohozi', indications='x', dosage_form='UNGA')
        MedicineApplication.objects.filter(pk=app.pk).update(submitted_at=in_month)

    def run_command(self, *args):
        from io import StringIO
        out = StringIO()
        call_command('send_monthly_summaries', *args, stdout=out)
        return out.getvalue()

    def test_previous_month_bounds(self):
        from reports import monthly
        self.assertEqual(monthly.previous_month(datetime.date(2027, 1, 1)), (datetime.date(2026, 12, 1), datetime.date(2026, 12, 31)))
        self.assertEqual(monthly.previous_month(datetime.date(2026, 3, 15)), (datetime.date(2026, 2, 1), datetime.date(2026, 2, 28)))

    def test_each_role_gets_its_own_blocks(self):
        from reports import monthly
        titles = lambda u: [b['title'] for b in monthly.blocks_for(u, self.start, self.end)]
        self.assertEqual(titles(self.admin), ['Council overview'])
        self.assertEqual(titles(self.finance), ['Finance'])
        self.assertEqual(titles(self.inspector), ['Inspections'])
        self.assertEqual(titles(self.registrar), ['Registrar'])
        self.assertEqual(titles(self.clerk), ['Paper records'])
        self.assertEqual(titles(self.applicant), ['Your applications'])
        self.assertEqual(titles(self.idle_applicant), [])
        self.finance.additional_roles.add(Role.objects.get(name='Registrar'))
        self.assertEqual(titles(CustomUser.objects.get(pk=self.finance.pk)), ['Registrar', 'Finance'])

    def test_sends_one_email_per_person_with_figures_and_never_twice(self):
        from django.core import mail
        self.run_command()
        to = sorted(m.to[0] for m in mail.outbox)
        self.assertEqual(to, sorted(['admin@sum.test', 'fin@sum.test', 'insp@sum.test', 'reg@sum.test', 'clerk@sum.test', 'app@sum.test', 'root@sum.test']))
        applicant_mail = next(m for m in mail.outbox if m.to == ['app@sum.test'])
        self.assertIn(f'{self.start:%B %Y}', applicant_mail.subject)
        self.assertIn('Applications submitted: 1', applicant_mail.body)
        html = applicant_mail.alternatives[0][0]
        self.assertIn('Your applications', html)
        admin_mail = next(m for m in mail.outbox if m.to == ['admin@sum.test'])
        self.assertIn('Hello Dr. Amina Mushi', admin_mail.body)
        self.assertIn('Applications received: 1', admin_mail.body)

        mail.outbox.clear()
        output = self.run_command()
        self.assertEqual(len(mail.outbox), 0)
        self.assertIn('0 sent', output)

    def test_dry_run_sends_and_records_nothing(self):
        from django.core import mail
        from reports.models import MonthlySummarySent
        output = self.run_command('--dry-run')
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(MonthlySummarySent.objects.exists())
        self.assertIn('app@sum.test: Your applications', output)
        self.assertIn('root@sum.test: Council overview', output)  # superusers get the Admin summary
        self.assertNotIn('bot@sum.test:', output)
        self.assertIn('email not confirmed yet', output)  # unconfirmed staff are named, not silently left out
        self.assertIn('bot@sum.test', output.split('email not confirmed yet')[1].splitlines()[0])

    def test_single_test_email_and_unfinished_month_refused(self):
        from django.core import mail
        from django.core.management.base import CommandError
        self.run_command('--email', 'fin@sum.test')
        self.run_command('--email', 'fin@sum.test')
        self.assertEqual([m.to for m in mail.outbox], [['fin@sum.test'], ['fin@sum.test']])
        with self.assertRaises(CommandError):
            self.run_command('--month', f'{TODAY:%Y-%m}')
        self.run_command('--email', 'root@sum.test')
        self.assertEqual(mail.outbox[-1].to, ['root@sum.test'])
        self.assertIn('COUNCIL OVERVIEW', mail.outbox[-1].body)
