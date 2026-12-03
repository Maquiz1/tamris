"""
Resources: documents people need to use TAMRIS or to apply, such as application forms,
guidelines, fee schedules and user manuals. Admins upload them; signed-in users read
and download them. Files are served by the app (with access checks), not as public media.
"""
import os

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models

# Office documents, PDFs, images of forms and plain text. No HTML or scripts.
ALLOWED_EXTENSIONS = ['pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'odt', 'ods', 'odp', 'txt', 'jpg', 'jpeg', 'png']
MAX_UPLOAD_MB = 25


def validate_file_size(file):
    if file.size > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValidationError(f'The file is too large; the limit is {MAX_UPLOAD_MB} MB.')


class Resource(models.Model):
    CATEGORY_CHOICES = [
        ('forms', 'Application forms'),
        ('guidelines', 'Guidelines and regulations'),
        ('fees', 'Fees and payments'),
        ('manuals', 'User manuals'),
        ('templates', 'Templates and checklists'),
        ('other', 'Other'),
    ]
    AUDIENCE_CHOICES = [
        ('everyone', 'Everyone (applicants and staff)'),
        ('applicants', 'Applicants only'),
        ('staff', 'Council staff only'),
    ]

    title = models.CharField(max_length=200)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='forms')
    audience = models.CharField(max_length=20, choices=AUDIENCE_CHOICES, default='everyone')
    description = models.TextField(blank=True, help_text='Optional: what the document is for and when it is needed.')
    file = models.FileField(upload_to='resources/', validators=[FileExtensionValidator(ALLOWED_EXTENSIONS), validate_file_size])
    is_published = models.BooleanField(default=True, help_text='Unpublished documents are visible to admins only.')
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    uploaded_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    download_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['category', 'title']

    def __str__(self):
        return self.title

    @property
    def extension(self):
        return os.path.splitext(self.file.name)[1].lower().lstrip('.') if self.file else ''

    @property
    def is_pdf(self):
        return self.extension == 'pdf'

    @property
    def file_size(self):
        try:
            return self.file.size
        except (FileNotFoundError, OSError, ValueError):
            return None

    @property
    def download_name(self):
        safe = ''.join(c if c.isalnum() or c in ' -_.()' else '_' for c in self.title).strip() or 'document'
        return f'{safe}.{self.extension}' if self.extension else safe

    @property
    def icon(self):
        return {
            'pdf': 'ri-file-pdf-2-line', 'doc': 'ri-file-word-2-line', 'docx': 'ri-file-word-2-line', 'odt': 'ri-file-word-2-line',
            'xls': 'ri-file-excel-2-line', 'xlsx': 'ri-file-excel-2-line', 'ods': 'ri-file-excel-2-line',
            'ppt': 'ri-file-ppt-2-line', 'pptx': 'ri-file-ppt-2-line', 'odp': 'ri-file-ppt-2-line',
            'jpg': 'ri-file-image-line', 'jpeg': 'ri-file-image-line', 'png': 'ri-file-image-line',
        }.get(self.extension, 'ri-file-text-line')

    @classmethod
    def visible_to(cls, user):
        """What this person may see: admins see everything; others see published documents for them."""
        if user.is_admin:
            return cls.objects.all()
        audiences = ['everyone', 'staff'] if user.is_staff_member else ['everyone', 'applicants']
        return cls.objects.filter(is_published=True, audience__in=audiences)
