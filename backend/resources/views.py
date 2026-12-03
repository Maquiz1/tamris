import mimetypes

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, F, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from .forms import ResourceForm
from .models import Resource


@login_required
def resource_list_view(request):
    visible = Resource.visible_to(request.user)
    category = request.GET.get('category', '')
    query = request.GET.get('q', '').strip()
    qs = visible
    if category in dict(Resource.CATEGORY_CHOICES):
        qs = qs.filter(category=category)
    else:
        category = ''
    if query:
        qs = qs.filter(Q(title__icontains=query) | Q(description__icontains=query))
    counts = dict(visible.values_list('category').annotate(n=Count('id')))
    groups = []
    for key, label in Resource.CATEGORY_CHOICES:
        items = [r for r in qs if r.category == key]
        if items:
            groups.append({'key': key, 'label': label, 'items': items})
    return render(request, 'resources/list.html', {
        'groups': groups,
        'tabs': [(key, label, counts.get(key, 0)) for key, label in Resource.CATEGORY_CHOICES if counts.get(key)],
        'total': sum(counts.values()),
        'category': category,
        'query': query,
        'can_manage': request.user.is_admin,
    })


def _admin_only(request):
    if not request.user.is_admin:
        messages.error(request, 'Only administrators can manage resources.')
        return redirect('resources:list')
    return None


@login_required
def resource_form_view(request, pk=None):
    denied = _admin_only(request)
    if denied:
        return denied
    resource = get_object_or_404(Resource, pk=pk) if pk else None
    old_file = resource.file.name if resource else None
    form = ResourceForm(request.POST or None, request.FILES or None, instance=resource)
    if request.method == 'POST' and form.is_valid():
        item = form.save(commit=False)
        if not pk or 'file' in form.changed_data:
            item.uploaded_by = request.user
        item.save()
        if old_file and 'file' in form.changed_data and old_file != item.file.name:
            item.file.storage.delete(old_file)  # a new file replaces the old one
        messages.success(request, f'"{item.title}" was {"updated" if pk else "added"}.')
        return redirect('resources:list')
    return render(request, 'resources/form.html', {'form': form, 'resource': resource})


@login_required
@require_POST
def resource_delete_view(request, pk):
    denied = _admin_only(request)
    if denied:
        return denied
    resource = get_object_or_404(Resource, pk=pk)
    if resource.file:
        resource.file.storage.delete(resource.file.name)
    title = resource.title
    resource.delete()
    messages.success(request, f'"{title}" was deleted.')
    return redirect('resources:list')


def _file_response(request, pk, inline):
    resource = get_object_or_404(Resource.visible_to(request.user), pk=pk)
    if not resource.file or not resource.file.storage.exists(resource.file.name):
        raise Http404('This document is missing. Please tell the Council so it can be uploaded again.')
    if not inline:
        Resource.objects.filter(pk=pk).update(download_count=F('download_count') + 1)
    show_inline = inline and resource.is_pdf  # only PDFs open in the page
    response = FileResponse(resource.file.open('rb'), as_attachment=not show_inline, filename=resource.download_name,
                            content_type=mimetypes.guess_type(resource.file.name)[0] or 'application/octet-stream')
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
def resource_download_view(request, pk):
    return _file_response(request, pk, inline=False)


@login_required
@xframe_options_sameorigin
def resource_view_view(request, pk):
    return _file_response(request, pk, inline=True)
