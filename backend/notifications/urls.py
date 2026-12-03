from django.urls import path

from . import views

app_name = 'notifications'

urlpatterns = [
    path('', views.settings_view, name='settings'),
    path('emails/', views.email_log_view, name='email_log'),
    path('sms/', views.sms_log_view, name='sms_log'),
    path('waiting/', views.waiting_work_view, name='waiting_work'),
    path('waiting/pause/', views.pause_reminders_view, name='pause_reminders'),
    path('waiting/resume/', views.resume_reminders_view, name='resume_reminders'),
    path('preferences/<int:user_id>/', views.preferences_view, name='preferences'),
]
