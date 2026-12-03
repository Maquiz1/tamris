from django.contrib import admin

from .models import Resource


@admin.register(Resource)
class ResourceAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'audience', 'is_published', 'download_count', 'updated_at')
    list_filter = ('category', 'audience', 'is_published')
    search_fields = ('title', 'description')
