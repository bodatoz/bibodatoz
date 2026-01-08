"""
UPDATED OPERATORS VIEWS - WITH ORPHANED SESSIONS HANDLING
==========================================================

Changes:
1. Added orphaned_sessions view untuk menampilkan session yang terbengkalai
2. Added helper function get_orphaned_sessions()
3. Updated dashboard untuk show orphaned sessions warning
4. Fixed issue where logout during finish_job_form leaves unreachable sessions
"""

from datetime import datetime, timedelta
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.utils import timezone
from django.db.models import Q, Count, Sum
from django.views.decorators.http import require_POST
from django.db import transaction
from django.core.paginator import Paginator
from decimal import Decimal, InvalidOperation

from apps.admin_produksi.models import Product, Job, Machine, NonOperatorJobType
from apps.accounts.models import CustomUser, UserDocument
from apps.operators.forms import ChangePasswordForm, ProfileEditForm, UserDocumentForm
from .models import (
    JobSession, JobSessionAssistant, JobSessionBreak, SavedReport,
    JobSessionResult, PelResultItem
)


# ==================== HELPER FUNCTIONS ====================

def check_operator_access(request):
    """Helper function to check if user is operator"""
    if request.user.role != 'operator':
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return False
    return True


def get_active_session(operator):
    """Get active session for operator (session that's not finished)"""
    return JobSession.objects.filter(
        operator=operator,
        end_time__isnull=True
    ).select_related(
        'job', 'machine', 'non_operator_job_type', 'job__product'
    ).prefetch_related('assistants__assistant').first()


def get_orphaned_sessions(operator):
    """Get orphaned sessions (has end_time but report not sent)"""
    return JobSession.objects.filter(
        operator=operator,
        end_time__isnull=False,
        report_sent=False
    ).select_related(
        'job', 'machine', 'non_operator_job_type', 'job__product'
    ).prefetch_related(
        'assistants__assistant', 'result__pel_items'
    ).order_by('-end_time')


def check_and_redirect_active_session(request):
    """
    Check if operator has active session and redirect if needed.
    Returns (has_active_session, session_object)
    """
    active_session = get_active_session(request.user)
    return active_session is not None, active_session


# ==================== DASHBOARD (UPDATED - SHOWS ORPHANED WARNING) ====================

@login_required
def dashboard(request):
    """
    UPDATED Dashboard - Shows orphaned sessions warning
    """
    if not check_operator_access(request):
        return redirect('landing:home')

    # ✅ Check active session first
    has_active, active_session = check_and_redirect_active_session(request)

    if has_active:
        # Redirect to active session view
        return redirect('operators:active_session')

    # ✅ Check for orphaned sessions
    orphaned_sessions = get_orphaned_sessions(request.user)
    orphaned_count = orphaned_sessions.count()

    # Get all jobs (not filtered by product)
    jobs = Job.objects.select_related('product').all()

    # ========== FILTERS ==========

    # Search by job number or item name
    search = request.GET.get('search', '').strip()
    if search:
        jobs = jobs.filter(
            Q(job_number__icontains=search) |
            Q(item_name__icontains=search) |
            Q(product__name__icontains=search)
        )

    # Filter by product
    product_id = request.GET.get('product')
    if product_id:
        jobs = jobs.filter(product_id=product_id)

    # Filter by status
    status = request.GET.get('status')
    if status:
        jobs = jobs.filter(status=status)

    # Filter by period type
    period_type = request.GET.get('period_type')
    if period_type:
        jobs = jobs.filter(period_type=period_type)

    # Sort
    sort_by = request.GET.get('sort', '-created_at')
    jobs = jobs.order_by(sort_by)

    # Pagination
    paginator = Paginator(jobs, 20)  # 20 jobs per page
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    # Get filter options
    products = Product.objects.filter(status='published').order_by('name')

    # Get operator statistics
    total_sessions = JobSession.objects.filter(operator=request.user).count()
    completed_sessions = JobSession.objects.filter(
        operator=request.user,
        end_time__isnull=False
    ).count()
    total_reports = SavedReport.objects.filter(operator=request.user).count()

    context = {
        'jobs': page_obj,
        'products': products,
        'search': search,
        'selected_product': product_id,
        'selected_status': status,
        'selected_period_type': period_type,
        'sort_by': sort_by,
        'total_sessions': total_sessions,
        'completed_sessions': completed_sessions,
        'total_reports': total_reports,
        'orphaned_count': orphaned_count,  # ✅ NEW
    }

    return render(request, 'operators/dashboard.html', context)


# ==================== NEW: ORPHANED SESSIONS VIEW ====================

@login_required
def orphaned_sessions(request):
    """
    NEW: Tampilkan daftar session yang terbengkalai (orphaned)
    Session yang punya end_time tapi belum dikirim reportnya
    """
    if not check_operator_access(request):
        return redirect('landing:home')

    # Check if has active session
    has_active, active_session = check_and_redirect_active_session(request)
    if has_active:
        messages.warning(
            request,
            'Selesaikan pekerjaan aktif terlebih dahulu sebelum menangani laporan tertunda.'
        )
        return redirect('operators:active_session')

    # Get all orphaned sessions
    sessions = get_orphaned_sessions(request.user)

    context = {
        'sessions': sessions,
        'total_orphaned': sessions.count(),
    }

    return render(request, 'operators/orphaned_sessions.html', context)


# ==================== CHOOSE JOB TYPE ====================

@login_required
def choose_job_type(request, job_number):
    """Pilih jenis pekerjaan: Operator (mesin) atau Non-Operator"""
    if not check_operator_access(request):
        return redirect('landing:home')

    # Check active session
    has_active, active_session = check_and_redirect_active_session(request)
    if has_active:
        messages.warning(
            request, 'Anda masih memiliki pekerjaan aktif. Selesaikan terlebih dahulu.')
        return redirect('operators:active_session')

    job = get_object_or_404(Job, job_number=job_number)

    # Count available machines
    active_machine_ids = JobSession.objects.filter(
        end_time__isnull=True
    ).values_list('machine_id', flat=True)

    available_machines_count = Machine.objects.exclude(
        id__in=active_machine_ids
    ).filter(status__in=['INACTIVE', 'ACTIVE']).count()

    non_operator_job_types_count = NonOperatorJobType.objects.count()

    context = {
        'job': job,
        'available_machines_count': available_machines_count,
        'non_operator_job_types_count': non_operator_job_types_count,
    }

    return render(request, 'operators/choose_job_type.html', context)


# ==================== SELECT MACHINE + ASSISTANTS (NEW COMBINED) ====================

@login_required
def select_machine(request, job_number):
    """
    NEW: Pilih mesin + assistant SEKALIGUS sebelum start
    """
    if not check_operator_access(request):
        return redirect('landing:home')

    # Check active session
    has_active, active_session = check_and_redirect_active_session(request)
    if has_active:
        messages.warning(
            request, 'Anda masih memiliki pekerjaan aktif. Selesaikan terlebih dahulu.')
        return redirect('operators:active_session')

    job = get_object_or_404(Job, job_number=job_number)

    # Get available machines
    active_machine_ids = JobSession.objects.filter(
        end_time__isnull=True
    ).values_list('machine_id', flat=True)

    available_machines = Machine.objects.exclude(
        id__in=active_machine_ids
    ).filter(status__in=['INACTIVE', 'ACTIVE'])

    # Get all operators EXCEPT current user for assistant selection
    available_assistants = CustomUser.objects.filter(
        role='operator'
    ).exclude(id=request.user.id).order_by('full_name')

    if request.method == 'POST':
        machine_id = request.POST.get('machine_id')
        assistant_ids = request.POST.getlist('assistants[]')

        if not machine_id:
            messages.error(request, 'Pilih mesin terlebih dahulu.')
            return redirect('operators:select_machine', job_number=job_number)

        machine = get_object_or_404(Machine, id=machine_id)

        # Double check machine is available
        if machine.id in active_machine_ids:
            messages.error(
                request, 'Mesin sudah digunakan oleh operator lain.')
            return redirect('operators:select_machine', job_number=job_number)

        # Start session WITH assistants
        try:
            with transaction.atomic():
                # Create session
                session = JobSession.objects.create(
                    job=job,
                    operator=request.user,
                    machine=machine,
                    non_operator_job_type=None,
                    start_time=timezone.now()
                )

                # Add assistants IMMEDIATELY
                if assistant_ids:
                    for assistant_id in assistant_ids:
                        if assistant_id:
                            try:
                                assistant = CustomUser.objects.get(
                                    id=int(assistant_id),
                                    role='operator'
                                )
                                JobSessionAssistant.objects.create(
                                    session=session,
                                    assistant=assistant,
                                    duration_minutes=0  # Will be updated when session finishes
                                )
                            except (ValueError, CustomUser.DoesNotExist):
                                continue

                # Update machine status
                machine.status = 'ACTIVE'
                machine.save()

                messages.success(
                    request,
                    f'Pekerjaan {job.job_number} dimulai di mesin {machine.machine_name}!'
                )
                return redirect('operators:active_session')

        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            return redirect('operators:dashboard')

    context = {
        'job': job,
        'available_machines': available_machines,
        'available_assistants': available_assistants,
    }

    return render(request, 'operators/select_machine.html', context)


# ==================== SELECT NON-OPERATOR JOB TYPE + ASSISTANTS ====================

@login_required
def select_non_operator_job_type(request, job_number):
    """
    NEW: Pilih non-operator job type + assistant SEKALIGUS
    """
    if not check_operator_access(request):
        return redirect('landing:home')

    # Check active session
    has_active, active_session = check_and_redirect_active_session(request)
    if has_active:
        messages.warning(
            request, 'Anda masih memiliki pekerjaan aktif. Selesaikan terlebih dahulu.')
        return redirect('operators:active_session')

    job = get_object_or_404(Job, job_number=job_number)

    # Get all non-operator job types
    job_types = NonOperatorJobType.objects.all()

    # Get available assistants
    available_assistants = CustomUser.objects.filter(
        role='operator'
    ).exclude(id=request.user.id).order_by('full_name')

    if request.method == 'POST':
        job_type_id = request.POST.get('job_type_id')
        assistant_ids = request.POST.getlist('assistants[]')

        if not job_type_id:
            messages.error(request, 'Pilih jenis pekerjaan terlebih dahulu.')
            return redirect('operators:select_non_operator_job_type', job_number=job_number)

        job_type = get_object_or_404(NonOperatorJobType, id=job_type_id)

        # Start session WITH assistants
        try:
            with transaction.atomic():
                # Create session
                session = JobSession.objects.create(
                    job=job,
                    operator=request.user,
                    machine=None,
                    non_operator_job_type=job_type,
                    start_time=timezone.now()
                )

                # Add assistants
                if assistant_ids:
                    for assistant_id in assistant_ids:
                        if assistant_id:
                            try:
                                assistant = CustomUser.objects.get(
                                    id=int(assistant_id),
                                    role='operator'
                                )
                                JobSessionAssistant.objects.create(
                                    session=session,
                                    assistant=assistant,
                                    duration_minutes=0
                                )
                            except (ValueError, CustomUser.DoesNotExist):
                                continue

                messages.success(
                    request,
                    f'Pekerjaan {job.job_number} dimulai untuk {job_type.job_type_name}!'
                )
                return redirect('operators:active_session')

        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            return redirect('operators:dashboard')

    context = {
        'job': job,
        'job_types': job_types,
        'available_assistants': available_assistants,
    }

    return render(request, 'operators/select_non_operator_job_type.html', context)


# ==================== UPDATE: ACTIVE SESSION VIEW (PASS BREAK DATA) ====================

@login_required
def active_session(request):
    """Tampilkan job yang sedang dikerjakan - WITH ASSISTANTS & BREAK INFO"""
    if not check_operator_access(request):
        return redirect('landing:home')

    # Get active session
    session = get_active_session(request.user)

    if not session:
        messages.info(request, 'Tidak ada pekerjaan aktif.')
        return redirect('operators:dashboard')

    # Calculate current duration
    current_duration = session.calculate_duration()

    # Get assistants
    assistants = session.assistants.select_related('assistant').all()

    # ✅ Get break info
    active_break = session.get_active_break()
    total_break_minutes = session.get_total_break_minutes()
    completed_breaks = session.breaks.filter(break_end__isnull=False).count()

    # Get product fields for proper display
    product_fields = []
    if session.job.product:
        from apps.admin_produksi.models import ProductField
        fields = ProductField.objects.filter(
            product=session.job.product
        ).order_by('order', 'id')

        for field in fields:
            field_value = session.job.dynamic_data.get(field.field_name, None)
            if field_value is not None and field_value != '':
                product_fields.append({
                    'label': field.field_label,
                    'name': field.field_name,
                    'value': field_value,
                    'type': field.field_type,
                })

    context = {
        'session': session,
        'current_duration': current_duration,
        'assistants': assistants,
        'product_fields': product_fields,
        'is_on_break': active_break is not None,  # ✅ NEW
        'active_break': active_break,  # ✅ NEW
        'total_break_minutes': total_break_minutes,  # ✅ NEW
        'completed_breaks_count': completed_breaks,  # ✅ NEW
    }

    return render(request, 'operators/active_session.html', context)

# ==================== NEW: TOGGLE BREAK VIEW ====================


@login_required
@require_POST
def toggle_break(request):
    """Toggle break status - start or end break"""
    if not check_operator_access(request):
        return JsonResponse({'success': False, 'error': 'Unauthorized'}, status=403)

    session = get_active_session(request.user)

    if not session:
        return JsonResponse({'success': False, 'error': 'No active session'}, status=400)

    try:
        with transaction.atomic():
            # Check if there's an active break
            active_break = session.get_active_break()

            if active_break:
                # End the break
                active_break.finish_break()

                return JsonResponse({
                    'success': True,
                    'status': 'resumed',
                    'message': 'Istirahat selesai, kembali bekerja',
                    'break_duration': active_break.duration_minutes,
                    'total_break_time': session.get_total_break_minutes()
                })
            else:
                # Start new break
                new_break = JobSessionBreak.objects.create(
                    session=session,
                    break_start=timezone.now()
                )

                return JsonResponse({
                    'success': True,
                    'status': 'on_break',
                    'message': 'Istirahat dimulai',
                    'break_id': new_break.id
                })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': f'Terjadi kesalahan: {str(e)}'
        }, status=500)


# ==================== TOGGLE MAINTENANCE ====================

# @login_required
# @require_POST
# def toggle_maintenance(request):
#     """Toggle machine status between ACTIVE and MAINTENANCE"""
#     if not check_operator_access(request):
#         return JsonResponse({'success': False, 'error': 'Unauthorized'}, status=403)

#     session = get_active_session(request.user)

#     if not session:
#         return JsonResponse({'success': False, 'error': 'No active session'}, status=400)

#     if not session.is_operator_job():
#         return JsonResponse({
#             'success': False,
#             'error': 'Toggle maintenance hanya untuk pekerjaan operator'
#         }, status=400)

#     machine = session.machine

#     # Toggle status
#     if machine.status == 'ACTIVE':
#         machine.status = 'MAINTENANCE'
#         new_status = 'MAINTENANCE'
#         message = 'Status mesin diubah ke MAINTENANCE'
#     elif machine.status == 'MAINTENANCE':
#         machine.status = 'ACTIVE'
#         new_status = 'ACTIVE'
#         message = 'Status mesin diubah ke ACTIVE'
#     else:
#         return JsonResponse({'success': False, 'error': 'Invalid machine status'}, status=400)

#     machine.save()

#     return JsonResponse({
#         'success': True,
#         'new_status': new_status,
#         'message': message
#     })


# ==================== UPDATE: GET CURRENT DURATION (WITH BREAK INFO) ====================

@login_required
def get_current_duration(request):
    """API endpoint untuk get current duration + break status"""
    if not check_operator_access(request):
        return JsonResponse({'success': False, 'error': 'Unauthorized'}, status=403)

    session = get_active_session(request.user)

    if not session:
        return JsonResponse({'success': False, 'error': 'No active session'}, status=400)

    # Calculate work duration (excluding breaks)
    duration_minutes = session.calculate_duration()
    hours = duration_minutes // 60
    minutes = duration_minutes % 60

    # Get break info
    active_break = session.get_active_break()
    total_break_minutes = session.get_total_break_minutes()

    response_data = {
        'success': True,
        'duration_minutes': duration_minutes,
        'hours': hours,
        'minutes': minutes,
        'display': f"{hours}h {minutes}m" if hours > 0 else f"{minutes}m",
        'is_on_break': active_break is not None,
        'total_break_minutes': total_break_minutes,
    }

    if active_break:
        current_break_duration = active_break.calculate_duration()
        break_hours = current_break_duration // 60
        break_mins = current_break_duration % 60
        response_data['current_break_duration'] = current_break_duration
        response_data['current_break_display'] = f"{break_hours}h {break_mins}m" if break_hours > 0 else f"{break_mins}m"

    return JsonResponse(response_data)


# ==================== FINISH JOB - SHOW FORM (NO ASSISTANT SELECTION) ====================

@login_required
def finish_job_form(request):
    """
    NEW: Tampilkan form untuk finish job - TANPA ASSISTANT SELECTION
    Assistant sudah dipilih di awal, bisa di-edit di form ini
    """
    if not check_operator_access(request):
        return redirect('landing:home')

    session = get_active_session(request.user)

    if not session:
        messages.error(request, 'Tidak ada pekerjaan aktif.')
        return redirect('operators:dashboard')

    # Get assistants (already selected at start)
    current_assistants = session.assistants.select_related('assistant').all()

    # ✅ Get list of assistant IDs for auto-checking checkboxes
    current_assistant_ids = list(
        current_assistants.values_list('assistant_id', flat=True))

    # Get all operators for editing assistants
    all_operators = CustomUser.objects.filter(
        role='operator'
    ).exclude(id=request.user.id).order_by('full_name')

    context = {
        'session': session,
        'current_assistants': current_assistants,
        'current_assistant_ids': current_assistant_ids,
        'all_operators': all_operators,
        'current_duration': session.calculate_duration(),
    }

    return render(request, 'operators/finish_job_form.html', context)


# ==================== SAVE REPORT (FINISH JOB) ====================

@login_required
@require_POST
def save_report(request):
    """Save report after finishing job - Updated with manual pel number"""
    if not check_operator_access(request):
        return JsonResponse({'success': False, 'error': 'Unauthorized'}, status=403)

    session = get_active_session(request.user)

    if not session:
        return JsonResponse({'success': False, 'error': 'No active session'}, status=400)

    try:
        with transaction.atomic():
            # Get form data
            hasil_type = request.POST.get('hasil_type', '').strip()
            keterangan = request.POST.get('keterangan', '').strip()
            assistant_ids = request.POST.getlist('assistants[]')

            # Validate hasil_type
            if not hasil_type:
                return JsonResponse({
                    'success': False,
                    'error': 'Pilih jenis hasil terlebih dahulu'
                }, status=400)

            # Create JobSessionResult
            session_result = JobSessionResult.objects.create(
                session=session,
                result_type=hasil_type
            )

            # ✅✅✅ UPDATED PEL PROCESSING WITH MANUAL PEL NUMBERS ✅✅✅
            if hasil_type == 'pel':
                pel_row_count_str = request.POST.get('pel_row_count', '0')
                try:
                    pel_row_count = int(pel_row_count_str)
                except ValueError:
                    pel_row_count = 0

                if pel_row_count == 0:
                    return JsonResponse({
                        'success': False,
                        'error': 'Tambahkan minimal 1 pel'
                    }, status=400)

                # Collect all pel entries
                pel_entries = []
                pel_numbers_seen = set()

                for i in range(pel_row_count):
                    pel_number_str = request.POST.get(
                        f'pel_number_{i}', '').strip()
                    pel_value_str = request.POST.get(
                        f'pel_value_{i}', '').strip()

                    if pel_number_str and pel_value_str:
                        try:
                            pel_number = int(pel_number_str)
                            pel_value = int(pel_value_str)

                            if pel_number < 1:
                                return JsonResponse({
                                    'success': False,
                                    'error': f'Nomor pel harus lebih dari 0'
                                }, status=400)

                            if pel_value < 1:
                                return JsonResponse({
                                    'success': False,
                                    'error': f'Jumlah pel {pel_number} harus lebih dari 0'
                                }, status=400)

                            # Check for duplicate pel numbers
                            if pel_number in pel_numbers_seen:
                                return JsonResponse({
                                    'success': False,
                                    'error': f'Nomor pel {pel_number} terduplikat!'
                                }, status=400)

                            pel_numbers_seen.add(pel_number)
                            pel_entries.append((pel_number, pel_value))

                        except ValueError:
                            return JsonResponse({
                                'success': False,
                                'error': 'Format nomor atau jumlah pel tidak valid'
                            }, status=400)

                if not pel_entries:
                    return JsonResponse({
                        'success': False,
                        'error': 'Masukkan minimal 1 pel dengan nomor dan jumlah yang valid'
                    }, status=400)

                # Save all pel items
                for pel_number, pel_value in pel_entries:
                    PelResultItem.objects.create(
                        result=session_result,
                        pel_number=pel_number,
                        value=pel_value
                    )

            elif hasil_type == 'unit':
                value_str = request.POST.get('hasil_value', '').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah unit'}, status=400)
                try:
                    value_int = int(value_str)
                    if value_int < 0:
                        return JsonResponse({'success': False, 'error': 'Jumlah unit harus > 0'}, status=400)
                    session_result.value = Decimal(value_int)
                    session_result.unit = 'pcs'
                    session_result.save()
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Jumlah unit tidak valid'}, status=400)

            elif hasil_type == 'material':
                value_str = request.POST.get('hasil_value', '').strip()
                unit = request.POST.get('material_unit', 'rim').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah material'}, status=400)
                try:
                    value_decimal = Decimal(value_str)
                    if value_decimal <= 0:
                        return JsonResponse({'success': False, 'error': 'Jumlah material harus > 0'}, status=400)
                    session_result.value = value_decimal
                    session_result.unit = unit
                    session_result.save()
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Jumlah material tidak valid'}, status=400)

            elif hasil_type == 'meter':
                value_str = request.POST.get('hasil_value', '').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan panjang meter'}, status=400)
                try:
                    value_decimal = Decimal(value_str)
                    if value_decimal <= 0:
                        return JsonResponse({'success': False, 'error': 'Panjang meter harus > 0'}, status=400)
                    session_result.value = value_decimal
                    session_result.unit = 'meter'
                    session_result.save()
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Panjang meter tidak valid'}, status=400)

            elif hasil_type == 'box':
                value_str = request.POST.get('hasil_value', '').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah box'}, status=400)
                try:
                    value_int = int(value_str)
                    if value_int <= 0:
                        return JsonResponse({'success': False, 'error': 'Jumlah box harus > 0'}, status=400)
                    session_result.value = Decimal(value_int)
                    session_result.unit = 'box'
                    session_result.save()
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Jumlah box tidak valid'}, status=400)

            elif hasil_type == 'other':
                value_str = request.POST.get('hasil_value', '').strip()
                unit = request.POST.get('hasil_unit', '').strip()
                if not value_str or not unit:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah dan satuan'}, status=400)
                try:
                    value_decimal = Decimal(value_str)
                    session_result.value = value_decimal
                    session_result.unit = unit
                    session_result.save()
                except (ValueError, InvalidOperation):
                    return JsonResponse({
                        'success': False,
                        'error': 'Jumlah tidak valid'
                    }, status=400)

            # Finish session
            session.finish(keterangan=keterangan if keterangan else None)

            # Update assistants (allow editing)
            session.assistants.all().delete()
            if assistant_ids:
                for assistant_id in assistant_ids:
                    if assistant_id:
                        try:
                            assistant = CustomUser.objects.get(
                                id=int(assistant_id),
                                role='operator'
                            )
                            JobSessionAssistant.objects.create(
                                session=session,
                                assistant=assistant,
                                duration_minutes=session.duration_minutes
                            )
                        except (ValueError, CustomUser.DoesNotExist):
                            continue

            # Update machine/job status
            if session.is_operator_job():
                session.machine.status = 'INACTIVE'
                session.machine.save()

            session.job.status = 'ONGOING'
            session.job.save()

            return JsonResponse({
                'success': True,
                'message': 'Laporan berhasil dibuat!',
                'redirect_url': '/operators/report-preview/'
            })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': f'Terjadi kesalahan: {str(e)}'
        }, status=500)


# ==================== REPORT PREVIEW ====================

@login_required
def report_preview(request):
    """Preview report sebelum dikirim"""
    if not check_operator_access(request):
        return redirect('landing:home')

    # Get latest unsent report
    latest_session = JobSession.objects.filter(
        operator=request.user,
        end_time__isnull=False,
        report_sent=False
    ).select_related(
        'job', 'machine', 'non_operator_job_type'
    ).prefetch_related(
        'assistants__assistant',
        'result__pel_items'
    ).order_by('-end_time').first()

    if not latest_session:
        messages.info(request, 'Tidak ada laporan untuk ditampilkan.')
        return redirect('operators:dashboard')

    context = {
        'session': latest_session,
    }

    return render(request, 'operators/report_preview.html', context)


# ==================== SEND REPORT ====================

@login_required
@require_POST
def send_report(request, session_id):
    """Send report to saved_reports"""
    if not check_operator_access(request):
        return JsonResponse({'success': False, 'error': 'Unauthorized'}, status=403)

    session = get_object_or_404(
        JobSession, id=session_id, operator=request.user)

    if session.report_sent:
        return JsonResponse({'success': False, 'error': 'Report already sent'}, status=400)

    try:
        with transaction.atomic():
            saved_report = SavedReport.create_from_session(session)
            session.report_sent = True
            session.save()

            return JsonResponse({
                'success': True,
                'message': 'Laporan berhasil dikirim!',
                'redirect_url': '/operators/dashboard/'
            })

    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


# ==================== EDIT REPORT ====================

@login_required
def edit_report(request, session_id):
    """Edit report - can edit assistants too"""
    if not check_operator_access(request):
        return redirect('landing:home')

    session = get_object_or_404(
        JobSession.objects.select_related('result').prefetch_related(
            'result__pel_items', 'assistants__assistant'
        ),
        id=session_id,
        operator=request.user
    )

    if session.report_sent:
        messages.error(request, 'Laporan sudah dikirim, tidak bisa diedit.')
        return redirect('operators:dashboard')

    # Get current assistants
    current_assistants = session.assistants.all()
    current_assistant_ids = list(
        current_assistants.values_list('assistant_id', flat=True))

    # Get all operators
    all_operators = CustomUser.objects.filter(
        role='operator'
    ).exclude(id=request.user.id).order_by('full_name')

    context = {
        'session': session,
        'current_assistants': current_assistants,
        'current_assistant_ids': current_assistant_ids,
        'all_operators': all_operators,
        'is_edit': True,
    }

    return render(request, 'operators/finish_job_form.html', context)


# ==================== UPDATE REPORT ====================

@login_required
@require_POST
def update_report(request, session_id):
    """Update existing report - Updated with manual pel number"""
    if not check_operator_access(request):
        return JsonResponse({'success': False, 'error': 'Unauthorized'}, status=403)

    session = get_object_or_404(
        JobSession, id=session_id, operator=request.user)

    if session.report_sent:
        return JsonResponse({'success': False, 'error': 'Report already sent'}, status=400)

    try:
        with transaction.atomic():
            hasil_type = request.POST.get('hasil_type', '').strip()
            keterangan = request.POST.get('keterangan', '').strip()
            assistant_ids = request.POST.getlist('assistants[]')
            custom_duration = request.POST.get('duration_minutes', '').strip()

            if not hasil_type:
                return JsonResponse({'success': False, 'error': 'Pilih jenis hasil'}, status=400)

            # Delete/recreate result if type changed
            try:
                existing_result = session.result
                if existing_result.result_type != hasil_type:
                    existing_result.delete()
                    existing_result = None
            except JobSessionResult.DoesNotExist:
                existing_result = None

            if existing_result is None:
                session_result = JobSessionResult.objects.create(
                    session=session,
                    result_type=hasil_type
                )
            else:
                session_result = existing_result
                session_result.result_type = hasil_type
                session_result.value = None
                session_result.unit = None
                session_result.save()

                # Delete old pel items if updating pel result
                if hasil_type == 'pel':
                    session_result.pel_items.all().delete()

            # ✅✅✅ UPDATED PEL PROCESSING WITH MANUAL PEL NUMBERS ✅✅✅
            if hasil_type == 'pel':
                pel_row_count_str = request.POST.get('pel_row_count', '0')
                try:
                    pel_row_count = int(pel_row_count_str)
                except ValueError:
                    pel_row_count = 0

                if pel_row_count == 0:
                    return JsonResponse({
                        'success': False,
                        'error': 'Tambahkan minimal 1 pel'
                    }, status=400)

                # Collect all pel entries
                pel_entries = []
                pel_numbers_seen = set()

                for i in range(pel_row_count):
                    pel_number_str = request.POST.get(
                        f'pel_number_{i}', '').strip()
                    pel_value_str = request.POST.get(
                        f'pel_value_{i}', '').strip()

                    if pel_number_str and pel_value_str:
                        try:
                            pel_number = int(pel_number_str)
                            pel_value = int(pel_value_str)

                            if pel_number < 1:
                                return JsonResponse({
                                    'success': False,
                                    'error': f'Nomor pel harus lebih dari 0'
                                }, status=400)

                            if pel_value < 1:
                                return JsonResponse({
                                    'success': False,
                                    'error': f'Jumlah pel {pel_number} harus lebih dari 0'
                                }, status=400)

                            # Check for duplicate pel numbers
                            if pel_number in pel_numbers_seen:
                                return JsonResponse({
                                    'success': False,
                                    'error': f'Nomor pel {pel_number} terduplikat!'
                                }, status=400)

                            pel_numbers_seen.add(pel_number)
                            pel_entries.append((pel_number, pel_value))

                        except ValueError:
                            return JsonResponse({
                                'success': False,
                                'error': 'Format nomor atau jumlah pel tidak valid'
                            }, status=400)

                if not pel_entries:
                    return JsonResponse({
                        'success': False,
                        'error': 'Masukkan minimal 1 pel dengan nomor dan jumlah yang valid'
                    }, status=400)

                # Save all pel items
                for pel_number, pel_value in pel_entries:
                    PelResultItem.objects.create(
                        result=session_result,
                        pel_number=pel_number,
                        value=pel_value
                    )

            elif hasil_type == 'unit':
                value_str = request.POST.get('hasil_value', '').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah unit'}, status=400)
                try:
                    value_int = int(value_str)
                    if value_int < 0:
                        return JsonResponse({'success': False, 'error': 'Jumlah unit harus > 0'}, status=400)
                    session_result.value = Decimal(value_int)
                    session_result.unit = 'pcs'
                    session_result.save()
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Jumlah unit tidak valid'}, status=400)

            elif hasil_type == 'material':
                value_str = request.POST.get('hasil_value', '').strip()
                unit = request.POST.get('material_unit', 'rim').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah material'}, status=400)
                try:
                    value_decimal = Decimal(value_str)
                    if value_decimal <= 0:
                        return JsonResponse({'success': False, 'error': 'Jumlah material harus > 0'}, status=400)
                    session_result.value = value_decimal
                    session_result.unit = unit
                    session_result.save()
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Jumlah material tidak valid'}, status=400)

            elif hasil_type == 'meter':
                value_str = request.POST.get('hasil_value', '').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan panjang meter'}, status=400)
                try:
                    value_decimal = Decimal(value_str)
                    if value_decimal <= 0:
                        return JsonResponse({'success': False, 'error': 'Panjang meter harus > 0'}, status=400)
                    session_result.value = value_decimal
                    session_result.unit = 'meter'
                    session_result.save()
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Panjang meter tidak valid'}, status=400)

            elif hasil_type == 'box':
                value_str = request.POST.get('hasil_value', '').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah box'}, status=400)
                try:
                    value_int = int(value_str)
                    if value_int <= 0:
                        return JsonResponse({'success': False, 'error': 'Jumlah box harus > 0'}, status=400)
                    session_result.value = Decimal(value_int)
                    session_result.unit = 'box'
                    session_result.save()
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Jumlah box tidak valid'}, status=400)

            elif hasil_type == 'other':
                value_str = request.POST.get('hasil_value', '').strip()
                unit = request.POST.get('hasil_unit', '').strip()
                if not value_str or not unit:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah dan satuan'}, status=400)
                try:
                    value_decimal = Decimal(value_str)
                    session_result.value = value_decimal
                    session_result.unit = unit
                    session_result.save()
                except (ValueError, InvalidOperation):
                    return JsonResponse({
                        'success': False,
                        'error': 'Format jumlah tidak valid'
                    }, status=400)

            # Update session
            session.keterangan = keterangan if keterangan else None
            if custom_duration and custom_duration.isdigit():
                session.duration_minutes = int(custom_duration)
            session.save()

            # Update assistants
            session.assistants.all().delete()
            if assistant_ids:
                for assistant_id in assistant_ids:
                    if assistant_id:
                        try:
                            assistant = CustomUser.objects.get(
                                id=int(assistant_id),
                                role='operator'
                            )
                            JobSessionAssistant.objects.create(
                                session=session,
                                assistant=assistant,
                                duration_minutes=session.duration_minutes
                            )
                        except (ValueError, CustomUser.DoesNotExist):
                            continue

            return JsonResponse({
                'success': True,
                'message': 'Laporan berhasil diupdate!',
                'redirect_url': '/operators/report-preview/'
            })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


# ==================== DELETE REPORT ====================

@login_required
@require_POST
def delete_report(request, session_id):
    """Delete unsent report"""
    if not check_operator_access(request):
        return JsonResponse({'success': False, 'error': 'Unauthorized'}, status=403)

    session = get_object_or_404(
        JobSession, id=session_id, operator=request.user)

    if session.report_sent:
        return JsonResponse({'success': False, 'error': 'Cannot delete sent report'}, status=400)

    try:
        with transaction.atomic():
            if session.is_operator_job():
                session.machine.status = 'INACTIVE'
                session.machine.save()

            session.job.status = 'ONGOING'
            session.job.save()

            session.delete()

            return JsonResponse({
                'success': True,
                'message': 'Laporan berhasil dihapus!',
                'redirect_url': '/operators/dashboard/'
            })

    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


# ==================== HISTORY REPORTS (NO CSV EXPORT) ====================

@login_required
def history_reports(request):
    """Tampilkan history semua laporan yang sudah dikirim"""
    if not check_operator_access(request):
        return redirect('landing:home')

    reports = SavedReport.objects.filter(
        operator=request.user
    ).select_related('machine', 'non_operator_job_type', 'operator').order_by('-end_time')

    # Filters
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')

    if start_date:
        try:
            start = datetime.strptime(start_date, '%Y-%m-%d')
            reports = reports.filter(end_time__date__gte=start.date())
        except ValueError:
            pass

    if end_date:
        try:
            end = datetime.strptime(end_date, '%Y-%m-%d')
            reports = reports.filter(end_time__date__lte=end.date())
        except ValueError:
            pass

    job_type = request.GET.get('job_type')
    if job_type == 'operator':
        reports = reports.filter(machine__isnull=False)
    elif job_type == 'non_operator':
        reports = reports.filter(non_operator_job_type__isnull=False)

    search = request.GET.get('search')
    if search:
        reports = reports.filter(
            Q(job_number__icontains=search) |
            Q(job_data__product_name__icontains=search)
        )

    # Statistics
    total_reports = reports.count()
    total_duration = reports.aggregate(total=Sum('durasi'))['total'] or 0
    operator_jobs = reports.filter(machine__isnull=False).count()
    non_operator_jobs = reports.filter(
        non_operator_job_type__isnull=False).count()

    # Pagination
    paginator = Paginator(reports, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'reports': page_obj,
        'total_reports': total_reports,
        'total_duration': total_duration,
        'total_hours': total_duration // 60,
        'operator_jobs': operator_jobs,
        'non_operator_jobs': non_operator_jobs,
        'start_date': start_date,
        'end_date': end_date,
        'job_type': job_type,
        'search': search,
    }

    return render(request, 'operators/history_reports.html', context)


@login_required
def report_detail(request, report_id):
    """Detail view untuk saved report"""
    if not check_operator_access(request):
        return redirect('landing:home')

    report = get_object_or_404(
        SavedReport, id=report_id, operator=request.user)

    context = {
        'report': report,
    }

    return render(request, 'operators/report_detail.html', context)


# ==================== MANUAL REPORT FEATURE ====================

@login_required
def manual_report_form(request):
    """Form untuk membuat laporan manual (untuk kasus lupa start job)"""
    if not check_operator_access(request):
        return redirect('landing:home')

    # Check active session - tidak boleh buat manual report jika ada session aktif
    has_active, active_session = check_and_redirect_active_session(request)
    if has_active:
        messages.warning(
            request,
            'Selesaikan pekerjaan aktif terlebih dahulu sebelum membuat laporan manual.'
        )
        return redirect('operators:active_session')

    # Get all jobs
    jobs = Job.objects.select_related('product').all().order_by('-created_at')

    # Get all machines
    machines = Machine.objects.filter(
        status__in=['INACTIVE', 'ACTIVE']
    ).order_by('machine_name')

    # Get all non-operator job types
    non_operator_job_types = NonOperatorJobType.objects.all().order_by('job_type_name')

    # Get all operators for assistant selection
    available_assistants = CustomUser.objects.filter(
        role='operator'
    ).exclude(id=request.user.id).order_by('full_name')

    # ✅ TAMBAHKAN INI
    from datetime import date

    context = {
        'jobs': jobs,
        'machines': machines,
        'non_operator_job_types': non_operator_job_types,
        'available_assistants': available_assistants,
        'today': date.today().isoformat(),  # ✅ NEW
    }

    return render(request, 'operators/manual_report_form.html', context)


@login_required
@require_POST
def save_manual_report(request):
    """Save manual report directly to SavedReport"""
    if not check_operator_access(request):
        return JsonResponse({'success': False, 'error': 'Unauthorized'}, status=403)

    # Check active session
    has_active, active_session = check_and_redirect_active_session(request)
    if has_active:
        return JsonResponse({
            'success': False,
            'error': 'Selesaikan pekerjaan aktif terlebih dahulu'
        }, status=400)

    try:
        with transaction.atomic():
            # ===== 1. GET FORM DATA =====
            # ✅ DEBUG: Print all POST data
            print("=== DEBUG POST DATA ===")
            for key, value in request.POST.items():
                print(f"{key}: {value}")
            print("======================")

            job_id = request.POST.get('job_id', '').strip()
            job_type = request.POST.get('job_type', '').strip()
            machine_id = request.POST.get('machine_id', '').strip()
            non_operator_job_type_id = request.POST.get(
                'non_operator_job_type_id', '').strip()

            report_date = request.POST.get('report_date', '').strip()
            start_time_str = request.POST.get('start_time', '').strip()
            end_time_str = request.POST.get('end_time', '').strip()

            hasil_type = request.POST.get('hasil_type', '').strip()
            keterangan = request.POST.get('keterangan', '').strip()
            assistant_ids = request.POST.getlist('assistants[]')

            # ===== 2. VALIDATIONS =====
            if not job_id:
                print(
                    f"ERROR: job_id is empty. POST data: {dict(request.POST)}")
                return JsonResponse({
                    'success': False,
                    'error': 'Pilih job terlebih dahulu'
                }, status=400)

            if not job_type:
                return JsonResponse({'success': False, 'error': 'Pilih tipe pekerjaan'}, status=400)

            if job_type == 'operator' and not machine_id:
                return JsonResponse({'success': False, 'error': 'Pilih mesin untuk pekerjaan operator'}, status=400)

            if job_type == 'non_operator' and not non_operator_job_type_id:
                return JsonResponse({'success': False, 'error': 'Pilih jenis pekerjaan non-operator'}, status=400)

            if not report_date or not start_time_str or not end_time_str:
                return JsonResponse({'success': False, 'error': 'Lengkapi tanggal dan waktu'}, status=400)

            if not hasil_type:
                return JsonResponse({'success': False, 'error': 'Pilih jenis hasil'}, status=400)

            # ✅ FIX: Get job menggunakan job_number (primary key)
            try:
                job = Job.objects.get(job_number=job_id)
            except Job.DoesNotExist:
                return JsonResponse({
                    'success': False,
                    'error': f'Job dengan nomor {job_id} tidak ditemukan'
                }, status=400)

            # ===== 3. PARSE DATETIME =====
            try:
                # Combine date and time
                start_datetime = timezone.make_aware(
                    datetime.strptime(
                        f"{report_date} {start_time_str}", "%Y-%m-%d %H:%M")
                )
                end_datetime = timezone.make_aware(
                    datetime.strptime(
                        f"{report_date} {end_time_str}", "%Y-%m-%d %H:%M")
                )
            except ValueError as e:
                return JsonResponse({
                    'success': False,
                    'error': f'Format tanggal/waktu tidak valid: {str(e)}'
                }, status=400)

            # Validate times
            if end_datetime <= start_datetime:
                return JsonResponse({
                    'success': False,
                    'error': 'Waktu selesai harus lebih besar dari waktu mulai'
                }, status=400)

            if start_datetime > timezone.now():
                return JsonResponse({
                    'success': False,
                    'error': 'Waktu mulai tidak boleh di masa depan'
                }, status=400)

            if end_datetime > timezone.now():
                return JsonResponse({
                    'success': False,
                    'error': 'Waktu selesai tidak boleh di masa depan'
                }, status=400)

            # Calculate duration
            duration_delta = end_datetime - start_datetime
            duration_minutes = int(duration_delta.total_seconds() / 60)

            # ===== 4. PROCESS HASIL (SAME AS REGULAR FLOW) =====
            result_type = hasil_type
            result_value = None
            result_unit = None
            result_detail = {}

            if hasil_type == 'pel':
                pel_row_count_str = request.POST.get('pel_row_count', '0')
                try:
                    pel_row_count = int(pel_row_count_str)
                except ValueError:
                    pel_row_count = 0

                if pel_row_count == 0:
                    return JsonResponse({'success': False, 'error': 'Tambahkan minimal 1 pel'}, status=400)

                pel_entries = []
                pel_numbers_seen = set()

                for i in range(pel_row_count):
                    pel_number_str = request.POST.get(
                        f'pel_number_{i}', '').strip()
                    pel_value_str = request.POST.get(
                        f'pel_value_{i}', '').strip()

                    if pel_number_str and pel_value_str:
                        try:
                            pel_number = int(pel_number_str)
                            pel_value = int(pel_value_str)

                            if pel_number < 1:
                                return JsonResponse({
                                    'success': False,
                                    'error': f'Nomor pel harus lebih dari 0'
                                }, status=400)

                            if pel_value < 1:
                                return JsonResponse({
                                    'success': False,
                                    'error': f'Jumlah pel {pel_number} harus lebih dari 0'
                                }, status=400)

                            if pel_number in pel_numbers_seen:
                                return JsonResponse({
                                    'success': False,
                                    'error': f'Nomor pel {pel_number} terduplikat!'
                                }, status=400)

                            pel_numbers_seen.add(pel_number)
                            pel_entries.append(
                                {'pel_number': pel_number, 'value': pel_value})

                        except ValueError:
                            return JsonResponse({
                                'success': False,
                                'error': 'Format nomor atau jumlah pel tidak valid'
                            }, status=400)

                if not pel_entries:
                    return JsonResponse({
                        'success': False,
                        'error': 'Masukkan minimal 1 pel dengan nomor dan jumlah yang valid'
                    }, status=400)

                result_detail = {'pel_items': pel_entries}
                result_value = sum(item['value'] for item in pel_entries)
                result_unit = 'lembar'

            elif hasil_type == 'unit':
                value_str = request.POST.get('hasil_value', '').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah unit'}, status=400)
                try:
                    value_int = int(value_str)
                    if value_int < 0:
                        return JsonResponse({'success': False, 'error': 'Jumlah unit harus > 0'}, status=400)
                    result_value = Decimal(value_int)
                    result_unit = 'pcs'
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Jumlah unit tidak valid'}, status=400)

            elif hasil_type == 'material':
                value_str = request.POST.get('hasil_value', '').strip()
                unit = request.POST.get('material_unit', 'rim').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah material'}, status=400)
                try:
                    value_decimal = Decimal(value_str)
                    if value_decimal <= 0:
                        return JsonResponse({'success': False, 'error': 'Jumlah material harus > 0'}, status=400)
                    result_value = value_decimal
                    result_unit = unit
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Jumlah material tidak valid'}, status=400)

            elif hasil_type == 'meter':
                value_str = request.POST.get('hasil_value', '').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan panjang meter'}, status=400)
                try:
                    value_decimal = Decimal(value_str)
                    if value_decimal <= 0:
                        return JsonResponse({'success': False, 'error': 'Panjang meter harus > 0'}, status=400)
                    result_value = value_decimal
                    result_unit = 'meter'
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Panjang meter tidak valid'}, status=400)

            elif hasil_type == 'box':
                value_str = request.POST.get('hasil_value', '').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah box'}, status=400)
                try:
                    value_int = int(value_str)
                    if value_int <= 0:
                        return JsonResponse({'success': False, 'error': 'Jumlah box harus > 0'}, status=400)
                    result_value = Decimal(value_int)
                    result_unit = 'box'
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Jumlah box tidak valid'}, status=400)

            elif hasil_type == 'other':
                value_str = request.POST.get('hasil_value', '').strip()
                unit = request.POST.get('hasil_unit', '').strip()
                if not value_str or not unit:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah dan satuan'}, status=400)
                try:
                    value_decimal = Decimal(value_str)
                    result_value = value_decimal
                    result_unit = unit
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Format jumlah tidak valid'}, status=400)

            # ===== 5. PREPARE JOB DATA SNAPSHOT =====
            job_data = {
                'job_number': job.job_number,
                'item_name': job.item_name,
                'product_name': job.get_product_name(),
                'orders': job.orders,
                'deadline': str(job.deadline) if job.deadline else None,
                'dynamic_data': job.dynamic_data,
            }

            # ===== 6. PREPARE ASSISTANT DATA =====
            assistant_data = []
            if assistant_ids:
                for assistant_id in assistant_ids:
                    if assistant_id:
                        try:
                            assistant = CustomUser.objects.get(
                                id=int(assistant_id),
                                role='operator'
                            )
                            assistant_data.append({
                                'id': assistant.id,
                                'name': assistant.full_name,
                                'duration': duration_minutes,
                            })
                        except (ValueError, CustomUser.DoesNotExist):
                            continue

            # ===== 7. CREATE SAVED REPORT =====
            report_data = {
                'session_id': 0,  # Manual report has no session
                'job_number': job.job_number,  # ✅ Sudah benar
                'job_data': job_data,
                'operator': request.user,
                'operator_name': request.user.full_name,
                'start_time': start_datetime,
                'end_time': end_datetime,
                'durasi': duration_minutes,
                'is_overtime': False,
                'is_special_overtime': False,
                'result_type': result_type,
                'result_value': result_value,
                'result_unit': result_unit,
                'result_detail': result_detail,
                'keterangan': keterangan if keterangan else None,
                'assistant_data': assistant_data,
            }

            # Add machine or non_operator_job_type
            if job_type == 'operator':
                machine = get_object_or_404(Machine, id=machine_id)
                report_data['machine'] = machine
                report_data['machine_name'] = machine.machine_name
            else:
                non_op_job_type = get_object_or_404(
                    NonOperatorJobType, id=non_operator_job_type_id)
                report_data['non_operator_job_type'] = non_op_job_type
                report_data['non_operator_job_type_name'] = non_op_job_type.job_type_name

            report = SavedReport.objects.create(**report_data)

            return JsonResponse({
                'success': True,
                'message': 'Laporan manual berhasil disimpan!',
                'redirect_url': '/operators/history-reports/'
            })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': f'Terjadi kesalahan: {str(e)}'
        }, status=500)


# ==================== PROFILE VIEWS ====================

@login_required
def profile_view(request):
    """View profile operator"""
    if not check_operator_access(request):
        return redirect('landing:home')

    user = request.user

    # My Documents: dokumen yang di-upload oleh user sendiri
    uploaded_docs = UserDocument.objects.filter(
        uploaded_by=user
    ).order_by('-created_at')

    # Received Documents: dokumen yang dikirim ke user ini oleh orang lain
    received_docs = UserDocument.objects.filter(
        user=user
    ).exclude(
        uploaded_by=user
    ).select_related('uploaded_by').order_by('-created_at')

    context = {
        'user_profile': user,
        'uploaded_docs': uploaded_docs,
        'received_docs': received_docs,
        'profile_completion': user.get_profile_completion(),
    }

    return render(request, 'operators/profile_view.html', context)


@login_required
def profile_edit(request):
    """Edit profile operator"""
    if not check_operator_access(request):
        return redirect('landing:home')

    if request.method == 'POST':
        form = ProfileEditForm(
            request.POST, request.FILES, instance=request.user)

        if form.is_valid():
            user = form.save(commit=False)

            # Optimize images if uploaded
            if 'avatar' in request.FILES:
                from .utils import optimize_image
                user.avatar = optimize_image(
                    request.FILES['avatar'], max_width=400)

            if 'cover_image' in request.FILES:
                from .utils import optimize_cover_image
                user.cover_image = optimize_cover_image(
                    request.FILES['cover_image'], max_width=1200)

            user.save()

            messages.success(request, 'Profile updated successfully!')
            return redirect('operators:profile_view')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = ProfileEditForm(instance=request.user)

    context = {
        'form': form,
    }

    return render(request, 'operators/profile_edit.html', context)


@login_required
@require_POST
def change_password(request):
    """Change password"""
    if not check_operator_access(request):
        return redirect('landing:home')

    form = ChangePasswordForm(request.user, request.POST)

    if form.is_valid():
        # Set new password
        new_password = form.cleaned_data['new_password']
        request.user.set_password(new_password)
        request.user.save()

        # Update session to prevent logout
        from django.contrib.auth import update_session_auth_hash
        update_session_auth_hash(request, request.user)

        messages.success(request, 'Password changed successfully!')
        return redirect('operators:profile_edit')
    else:
        # Pass errors back
        for field, errors in form.errors.items():
            for error in errors:
                messages.error(request, error)

        return redirect('operators:profile_edit')


@login_required
def upload_document(request):
    """Upload dokumen"""
    if not check_operator_access(request):
        return redirect('landing:home')

    if request.method == 'POST':
        form = UserDocumentForm(request.POST, request.FILES)

        if form.is_valid():
            try:
                doc = form.save(commit=False)
                doc.user = request.user  # Pemilik dokumen
                doc.uploaded_by = request.user  # Yang upload
                doc.save()

                messages.success(request, 'Document uploaded successfully!')
                return redirect('operators:profile_view')
            except Exception as e:
                messages.error(request, f'Error uploading document: {str(e)}')
        else:
            # Display form errors
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f'{field}: {error}')

    return redirect('operators:profile_view')


@login_required
@require_POST
def delete_document(request, doc_id):
    """Delete dokumen - hanya bisa dilakukan oleh uploader"""
    if not check_operator_access(request):
        return redirect('landing:home')

    try:
        # Hanya bisa delete dokumen yang di-upload oleh user sendiri
        doc = get_object_or_404(UserDocument, id=doc_id,
                                uploaded_by=request.user)

        # Delete file from storage
        if doc.file:
            try:
                doc.file.delete()
            except Exception as e:
                print(f"Error deleting file: {e}")

        doc.delete()

        messages.success(request, 'Document deleted successfully!')
    except UserDocument.DoesNotExist:
        messages.error(
            request, 'Document not found or you do not have permission to delete it.')
    except Exception as e:
        messages.error(request, f'Error deleting document: {str(e)}')

    return redirect('operators:profile_view')
