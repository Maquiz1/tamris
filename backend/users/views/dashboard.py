from rest_framework import status, generics
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth import authenticate
from users.models import CustomUser
from users.serializers import CustomUserSerializer, LoginSerializer, VerifyOTPSerializer, PasswordResetSerializer
import pyotp
from django.shortcuts import render, redirect
from django.utils import timezone
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.mail import send_mail
from django.conf import settings
from django.views.generic import CreateView
from django.urls import reverse_lazy
from users.forms import CustomUserCreationForm, CustomAuthenticationForm, OTPVerificationForm, PractitionerDocumentForm, CompanyDocumentForm, RoleSelectionForm, PractitionerDetailForm, CompanyDetailForm
from users.models import Applicant, Individual, Organization
from users.emails import notify_staff_new_registration, notify_applicant_registration_status

@login_required
def dashboard_view(request):
    if not request.user.is_email_verified:
        return redirect('users:frontend_verify_otp')
    context = {}
    is_superuser = request.user.is_superuser
    role_name = request.user.role.name if request.user.role else None
    
    # Handle staff users with unassigned roles
    if request.user.is_staff_member and not role_name and not is_superuser:
        return render(request, 'users/dashboards/staff_pending.html')
        
    from medicines.models import MedicineApplication, Payment, InspectionSchedule
    from users.models import CustomUser

    # Roles without a dashboard of their own go to their main work page
    if not (is_superuser or role_name in ('Admin', 'Evaluator', 'Inspector', 'Accountant')):
        if request.user.is_registrar:
            return redirect('medicines:registrar_dashboard')
        if request.user.is_data_clerk:
            return redirect('medicines:legacy_dashboard')
        if request.user.is_committee:
            return redirect('reports:dashboard')

    if is_superuser or role_name == 'Admin':
        context['admin_pending_users'] = CustomUser.objects.filter(is_onboarding_complete=True, registration_status='PENDING', role__name__in=['Individual Applicant', 'Company Applicant']).count()
        context['admin_pending_evaluations'] = MedicineApplication.objects.filter(status__in=['UNDER_REVIEW', 'PRELIMINARY_APPROVED', 'INSPECTION_COMPLETED'], is_legacy=False).count()
        context['admin_pending_inspections'] = InspectionSchedule.objects.filter(status='SCHEDULED').count()
        context['finance_pending_payments'] = Payment.objects.filter(is_verified=False).count()
        context['payments_submitted'] = Payment.objects.filter(is_verified=False, control_number__isnull=False).exclude(control_number='').count()
        from reports import metrics
        today = timezone.localdate()
        month_start = today.replace(day=1)
        context['month'] = metrics.period_figures(month_start, today)
        context['register'] = metrics.register_snapshot()
        context['pipeline'], context['pipeline_total'] = metrics.pipeline_now()
        context['month_label'] = today.strftime('%B %Y')
        context['recent_applications'] = (
            MedicineApplication.objects.filter(is_legacy=False).exclude(status__in=['PENDING_APPLICATION_FEE', 'DRAFT'])
            .select_related('applicant').order_by('-updated_at')[:6]
        )
        return render(request, 'users/dashboards/admin.html', context)
    elif role_name in ['Evaluator', 'Inspector']:
        from medicines.models import InspectionSchedule
        context['eval_pending_prelim'] = MedicineApplication.objects.filter(status='UNDER_REVIEW').count()
        
        # Inspections with assigned inspectors
        context['eval_pending_inspections'] = InspectionSchedule.objects.filter(status='SCHEDULED', assigned_inspectors__isnull=False).distinct().count()
        
        context['eval_pending_sci'] = MedicineApplication.objects.filter(status__in=['PRELIMINARY_APPROVED', 'INSPECTION_COMPLETED'], is_legacy=False).exclude(application_type='CATEGORY_II', status='PRELIMINARY_APPROVED').count()
        context['eval_pending_final'] = MedicineApplication.objects.filter(status='PENDING_FINAL_APPROVAL').count()
        context['eval_total_listings'] = MedicineApplication.objects.exclude(status='DRAFT').filter(application_type='LISTING').count()
        context['eval_total_cat_ii'] = MedicineApplication.objects.exclude(status='DRAFT').filter(application_type='CATEGORY_II').count()
        context['eval_pending_users'] = CustomUser.objects.filter(is_onboarding_complete=True, registration_status='PENDING', role__name__in=['Individual Applicant', 'Company Applicant']).count()
        from medicines.views.inspections import awaiting_scheduling
        context['inspector_pending_assignments'] = awaiting_scheduling().count()
        context['inspector_active_schedules'] = InspectionSchedule.objects.filter(status='SCHEDULED').count()
        context['inspector_completed_reports'] = InspectionSchedule.objects.filter(status='COMPLETED').count()
        return render(request, 'users/dashboards/evaluator.html', context)
    elif role_name == 'Accountant':
        context['finance_pending_payments'] = Payment.objects.filter(is_verified=False).count()
        context['finance_verified_payments'] = Payment.objects.filter(is_verified=True).count()
        context['payments_submitted'] = Payment.objects.filter(is_verified=False, control_number__isnull=False).exclude(control_number='').count()
        context['payments_awaiting'] = context['finance_pending_payments'] - context['payments_submitted']
        from reports import metrics
        today = timezone.localdate()
        context['month'] = metrics.period_figures(today.replace(day=1), today)
        context['services'] = metrics.revenue_by_service(today.replace(day=1), today)
        context['month_label'] = today.strftime('%B %Y')
        context['recent_payments'] = Payment.objects.filter(is_verified=False, control_number__isnull=False).exclude(control_number='').select_related('application', 'application__applicant').order_by('updated_at')[:6]
        return render(request, 'users/dashboards/finance.html', context)
    else:
        from medicines.legacy import find_legacy_matches
        context['applicant_inspection_count'] = InspectionSchedule.objects.filter(
            application__applicant=request.user
        ).count()
        context['legacy_matches'] = find_legacy_matches(request.user)
        if request.user.is_onboarding_complete:
            from users.details import missing
            context['missing_details'] = missing(request.user)
        from medicines.views.applicant import visible_applications
        context['my_applications'] = visible_applications(request.user).prefetch_related('payments').order_by('-created_at')
        return render(request, 'users/dashboards/applicant.html', context)

@login_required
def profile_view(request):
    if not request.user.is_email_verified:
        return redirect('users:frontend_verify_otp')
    if request.user.onboarding_step < 5:
        return redirect('users:onboarding')
        
    from django.contrib.auth.forms import PasswordChangeForm
    from django.contrib.auth import update_session_auth_hash
    from django.contrib import messages
    
    password_form = PasswordChangeForm(user=request.user)
    show_password_modal = False
    
    if request.method == 'POST' and request.POST.get('action') == 'edit_details':
        if request.user.registration_status != 'REJECTED':
            messages.error(request, "You can only edit your profile details when your registration is rejected.")
            return redirect('users:profile')
            
        phone_number = request.POST.get('phone_number', '').strip()
        user = request.user
        phone_changed = False
        if phone_number and phone_number != user.phone_number:
            user.phone_number = phone_number
            user.is_phone_verified = False  # Reset phone verification!
            phone_changed = True
            
        if 'Individual Applicant' in user.all_roles:
            if hasattr(user, 'applicant_profile') and hasattr(user.applicant_profile, 'individual'):
                applicant = user.applicant_profile
                individual = applicant.individual
                individual.first_name = request.POST.get('first_name', '').strip()
                individual.middle_name = request.POST.get('middle_name', '').strip()
                individual.last_name = request.POST.get('last_name', '').strip()
                individual.tin = request.POST.get('tin', '').strip()
                individual.save()
                
                identity = getattr(applicant, 'identity_obj', None)
                if identity:
                    identity.identity_number = request.POST.get('identity_number', '').strip()
                    identity.save()
                
                address = getattr(applicant, 'address_obj', None)
                if address:
                    address.physical_address = request.POST.get('physical_address', '').strip()
                    address.save()
                    
        elif 'Company Applicant' in user.all_roles:
            if hasattr(user, 'applicant_profile') and hasattr(user.applicant_profile, 'organization'):
                applicant = user.applicant_profile
                organization = applicant.organization
                organization.organization_name = request.POST.get('company_name', '').strip()
                organization.registration_number = request.POST.get('registration_number', '').strip()
                organization.tin = request.POST.get('tin', '').strip()
                organization.save()
                
                address = getattr(applicant, 'address_obj', None)
                if address:
                    address.physical_address = request.POST.get('physical_address', '').strip()
                    address.save()
                
        # Check if there are any remaining rejected documents
        has_rejected_docs = False
        if user.document_statuses:
            for (key, data) in user.document_statuses.items():
                if data.get('status') == 'REJECTED':
                    has_rejected_docs = True
                    break
                    
        if not has_rejected_docs:
            user.registration_status = 'PENDING'
            user.rejection_reason = None
            user.review_remarks = None
            
        user.save()
        if phone_changed:
            messages.success(request, 'Profile details updated and resubmitted. Since you changed your phone number, please verify it again.')
        else:
            messages.success(request, 'Profile details successfully updated and resubmitted for review.')
        return redirect('users:profile')

    if request.method == 'POST' and request.POST.get('action') == 'change_password':
        password_form = PasswordChangeForm(user=request.user, data=request.POST)
        if password_form.is_valid():
            user = password_form.save()
            update_session_auth_hash(request, user)
            messages.success(request, 'Your password was successfully updated!')
            return redirect('users:profile')
        else:
            messages.error(request, 'Please correct the errors in the password change form.')
            show_password_modal = True
            
    docs = {}
    if hasattr(request.user, 'applicant_profile'):
        docs = {doc.document_type: doc for doc in request.user.applicant_profile.documents.all()}

    return render(request, 'users/profile.html', {
        'password_form': password_form,
        'show_password_modal': show_password_modal,
        'docs': docs
    })
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.core.paginator import Paginator
from django.db.models import Q