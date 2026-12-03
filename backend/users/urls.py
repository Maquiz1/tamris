from django.urls import path, reverse_lazy
from django.views.generic.base import RedirectView
from django.contrib.auth import views as auth_views
from rest_framework_simplejwt.views import TokenRefreshView
from .views import (
    RegisterView, LoginView, VerifyOTPView, PasswordResetRequestView,
    FrontendRegisterView, frontend_login_view, frontend_logout_view,
    verify_otp_view, dashboard_view, onboarding_wizard_view, profile_view,
    staff_registration_list_view, staff_registration_detail_view, staff_registration_action_view,
    reupload_document_view, system_users_list_view, system_user_create_view,
    system_user_update_view, system_user_detail_view, applicant_users_list_view,
    send_phone_otp_view, verify_phone_otp_view, resend_email_otp_view,
    resend_staff_activation_view, resend_applicant_otp_view, verify_applicant_email_view,
    delete_signup_view, purge_signups_view, deactivate_user_view, reactivate_user_view,
    account_settings_view, complete_details_view,
)

app_name = 'users'

urlpatterns = [
    # API endpoints
    path('api/register/', RegisterView.as_view(), name='api_register'),
    path('api/login/', LoginView.as_view(), name='api_login'),
    path('api/token/refresh/', TokenRefreshView.as_view(), name='api_token_refresh'),
    path('api/verify-otp/', VerifyOTPView.as_view(), name='api_verify_otp'),
    path('api/password-reset/', PasswordResetRequestView.as_view(), name='api_password_reset'),

    # Frontend template URLs
    path('', RedirectView.as_view(pattern_name='users:frontend_login'), name='root'),
    path('register/', FrontendRegisterView.as_view(), name='frontend_register'),
    path('login/', frontend_login_view, name='frontend_login'),
    path('logout/', frontend_logout_view, name='frontend_logout'),

    # Password Reset URLs
    path('password-reset/', auth_views.PasswordResetView.as_view(
        template_name='registration/password_reset_form.html',
        email_template_name='registration/password_reset_email.html',
        subject_template_name='registration/password_reset_subject.txt',
        success_url=reverse_lazy('users:password_reset_done')
    ), name='password_reset'),
    path('password-reset/done/', auth_views.PasswordResetDoneView.as_view(
        template_name='registration/password_reset_done.html'
    ), name='password_reset_done'),
    path('password-reset/confirm/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(
        template_name='registration/password_reset_confirm.html',
        success_url=reverse_lazy('users:password_reset_complete')
    ), name='password_reset_confirm'),
    path('password-reset/complete/', auth_views.PasswordResetCompleteView.as_view(
        template_name='registration/password_reset_complete.html'
    ), name='password_reset_complete'),
    path('verify-otp/', verify_otp_view, name='frontend_verify_otp'),
    path('verify-otp/resend/', resend_email_otp_view, name='resend_email_otp'),
    path('onboarding/', onboarding_wizard_view, name='onboarding'),
    path('dashboard/', dashboard_view, name='dashboard'),
    path('profile/', profile_view, name='profile'),
    path('account/', account_settings_view, name='account_settings'),
    path('profile/send-phone-otp/', send_phone_otp_view, name='send_phone_otp'),
    path('profile/verify-phone-otp/', verify_phone_otp_view, name='verify_phone_otp'),
    
    # Staff / Evaluator URLs for Registration Verification
    path('staff/registrations/', staff_registration_list_view, name='staff_registration_list'),
    path('staff/registrations/<int:pk>/', staff_registration_detail_view, name='staff_registration_detail'),
    path('staff/registrations/<int:pk>/action/', staff_registration_action_view, name='staff_registration_action'),
    path('applicants/', applicant_users_list_view, name='applicant_users_list'),
    path('applicants/<int:pk>/resend-code/', resend_applicant_otp_view, name='resend_applicant_otp'),
    path('applicants/<int:pk>/verify-email/', verify_applicant_email_view, name='verify_applicant_email'),
    path('applicants/<int:pk>/delete/', delete_signup_view, name='delete_signup'),
    path('applicants/delete-unconfirmed/', purge_signups_view, name='purge_signups'),
    path('system-users/', system_users_list_view, name='system_users_list'),
    path('system-users/create/', system_user_create_view, name='system_user_create'),
    path('system-users/<int:pk>/', system_user_detail_view, name='system_user_detail'),
    path('system-users/<int:pk>/edit/', system_user_update_view, name='system_user_update'),
    path('system-users/<int:pk>/resend-activation/', resend_staff_activation_view, name='resend_staff_activation'),
    path('accounts/<int:pk>/deactivate/', deactivate_user_view, name='deactivate_user'),
    path('complete-details/', complete_details_view, name='complete_details'),
    path('accounts/<int:pk>/reactivate/', reactivate_user_view, name='reactivate_user'),
    path('reupload-document/', reupload_document_view, name='reupload_document'),
]
