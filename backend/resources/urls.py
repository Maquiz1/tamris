from django.urls import path

from . import views

app_name = 'resources'

urlpatterns = [
    path('', views.resource_list_view, name='list'),
    path('new/', views.resource_form_view, name='create'),
    path('<int:pk>/edit/', views.resource_form_view, name='update'),
    path('<int:pk>/delete/', views.resource_delete_view, name='delete'),
    path('<int:pk>/download/', views.resource_download_view, name='download'),
    path('<int:pk>/view/', views.resource_view_view, name='view'),
]
