import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from resources.models import Resource
from users.models import CustomUser, Role

MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=MEDIA)
class ResourceTests(TestCase):
    """Admins share documents; each person sees and downloads only what is meant for them."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        role = lambda n: Role.objects.get_or_create(name=n)[0]
        cls.admin = CustomUser.objects.create_user(email='admin@res.test', password='x', role=role('Admin'), is_email_verified=True)
        cls.evaluator = CustomUser.objects.create_user(email='eval@res.test', password='x', role=role('Evaluator'), is_email_verified=True)
        cls.applicant = CustomUser.objects.create_user(email='app@res.test', password='x', role=role('Individual Applicant'), is_email_verified=True)

    def add(self, title, audience='everyone', published=True, name='form.pdf'):
        return Resource.objects.create(title=title, audience=audience, is_published=published,
                                       file=SimpleUploadedFile(name, b'%PDF-1.4 test', content_type='application/pdf'))

    def test_each_person_sees_what_is_meant_for_them(self):
        self.add('Listing form')
        self.add('Inspection checklist', audience='staff')
        self.add('Applicant guide', audience='applicants')
        self.add('Draft fee schedule', published=False)
        seen = lambda u: set(Resource.visible_to(u).values_list('title', flat=True))
        self.assertEqual(seen(self.applicant), {'Listing form', 'Applicant guide'})
        self.assertEqual(seen(self.evaluator), {'Listing form', 'Inspection checklist'})
        self.assertEqual(seen(self.admin), {'Listing form', 'Inspection checklist', 'Applicant guide', 'Draft fee schedule'})
        self.client.force_login(self.applicant)
        page = self.client.get(reverse('resources:list'))
        self.assertContains(page, 'Listing form')
        self.assertNotContains(page, 'Inspection checklist')

    def test_hidden_documents_cannot_be_downloaded_by_guessing_the_link(self):
        internal = self.add('Inspection checklist', audience='staff')
        self.client.force_login(self.applicant)
        self.assertEqual(self.client.get(reverse('resources:download', args=[internal.pk])).status_code, 404)
        self.client.force_login(self.evaluator)
        response = self.client.get(reverse('resources:download', args=[internal.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertEqual(Resource.objects.get(pk=internal.pk).download_count, 1)

    def test_pdf_opens_in_the_browser(self):
        doc = self.add('Listing form')
        self.client.force_login(self.applicant)
        response = self.client.get(reverse('resources:view', args=[doc.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn('inline', response['Content-Disposition'])

    def test_only_admins_manage(self):
        doc = self.add('Listing form')
        self.client.force_login(self.evaluator)
        self.assertRedirects(self.client.get(reverse('resources:create')), reverse('resources:list'))
        self.client.post(reverse('resources:delete', args=[doc.pk]))
        self.assertTrue(Resource.objects.filter(pk=doc.pk).exists())

        self.client.force_login(self.admin)
        response = self.client.post(reverse('resources:create'), {
            'title': 'Category II guideline', 'category': 'guidelines', 'audience': 'everyone', 'is_published': 'on',
            'file': SimpleUploadedFile('guide.pdf', b'%PDF-1.4 guide', content_type='application/pdf'),
        })
        self.assertRedirects(response, reverse('resources:list'))
        self.assertEqual(Resource.objects.get(title='Category II guideline').uploaded_by, self.admin)
        self.client.post(reverse('resources:delete', args=[doc.pk]))
        self.assertFalse(Resource.objects.filter(pk=doc.pk).exists())

    def test_scripts_and_web_pages_are_refused(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('resources:create'), {
            'title': 'Bad', 'category': 'other', 'audience': 'everyone',
            'file': SimpleUploadedFile('page.html', b'<script>alert(1)</script>', content_type='text/html'),
        })
        self.assertFalse(Resource.objects.filter(title='Bad').exists())
