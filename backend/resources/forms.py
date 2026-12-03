from django import forms

from .models import ALLOWED_EXTENSIONS, MAX_UPLOAD_MB, Resource


class ResourceForm(forms.ModelForm):
    """Upload or edit a document. On edit, leaving the file empty keeps the current one."""

    class Meta:
        model = Resource
        fields = ['title', 'category', 'audience', 'description', 'file', 'is_published']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Fomu ya Maombi ya Uorodheshaji (Listing application form)'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'audience': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'file': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': ','.join(f'.{e}' for e in ALLOWED_EXTENSIONS)}),
            'is_published': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        labels = {'is_published': 'Published (people can see it)'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['file'].help_text = (
            f'PDF, Word, Excel, PowerPoint, OpenDocument, image or text, up to {MAX_UPLOAD_MB} MB.'
            + (' Leave empty to keep the current file.' if self.instance.pk else '')
        )

    def clean_title(self):
        title = self.cleaned_data['title'].strip()
        if Resource.objects.filter(title__iexact=title).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('A document with this title already exists.')
        return title
