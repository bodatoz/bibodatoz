# manutrack/apps/keuangan/views.py
import traceback

from django.urls import reverse
from apps.keuangan.helpers import check_can_approve_gr_finance, check_can_approve_po_finance, check_can_create_po_finance, check_finance_staff
from apps.keuangan.pdf_generators import generate_po_pdf
from apps.warehouse.models_requisition import GeneralRequisition, PurchaseOrder
from .utils.wip_exports import WIPExcelExporter, WIPPDFExporter
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q, Sum, Avg, Count, F
from django.http import HttpResponse, JsonResponse, FileResponse
from django.utils import timezone
from decimal import Decimal
from apps.operators.models import SavedReport
from apps.admin_produksi.models import Job, Machine
from apps.warehouse.models import GoodsIssue, ProductionReturn
from datetime import date, datetime, timedelta
import calendar
from apps.accounts.models import CustomUser
from .models import COGMCalculation, WIPCalculator, WorkScheduleConfig, EmployeeSalary, SalaryHistory
import tempfile
from django.template.loader import render_to_string
from django.contrib.auth.views import redirect_to_login


def role_required(allowed_roles):
    """Decorator untuk memastikan user memiliki role yang sesuai"""
    def decorator(view_func):
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                messages.error(request, 'Silakan login terlebih dahulu.')
                return redirect('accounts:login_keuangan')

            if request.user.role not in allowed_roles:
                messages.error(
                    request, 'Anda tidak memiliki akses ke halaman ini.')
                return redirect('accounts:logout')

            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator


def po_verify_approval(request, po_number):
    """
    ✅ FIXED: PO Verification Page
    - Redirect to login portal if not authenticated
    - Multi-role access control
    """

    # Check if user is authenticated
    if not request.user.is_authenticated:
        # ✅ Redirect to login portal with next parameter
        login_portal_url = reverse('landing:login_portal')
        next_url = request.get_full_path()
        return redirect(f'{login_portal_url}?next={next_url}')

    # ✅ Check user role - only specific roles can verify
    ALLOWED_VERIFY_ROLES = [
        'superadmin',
        'manager',
        'admin',
        'warehouse_admin',
        'head_maintenance',
        'supervisor',
        'chief_editorial',
        'keuangan',
        'staff_keuangan',
    ]

    if request.user.role not in ALLOWED_VERIFY_ROLES and not request.user.is_superuser:
        messages.error(
            request,
            f'❌ Access Denied. Only authorized personnel can verify PO documents.<br>'
            f'Your role: <strong>{request.user.get_role_display()}</strong><br>'
            f'Allowed roles: Manager, Supervisor, Keuangan, Warehouse Admin, etc.'
        )

        # Redirect to appropriate dashboard based on role
        if request.user.role in ['operator', 'non-operator']:
            return redirect('operator:dashboard')
        elif request.user.role in ['supervisor', 'manager']:
            return redirect('supervisor:dashboard')
        elif request.user.role in ['keuangan', 'staff_keuangan']:
            return redirect('keuangan:dashboard')
        elif request.user.role == 'warehouse_admin':
            return redirect('warehouse:dashboard')
        elif request.user.role in ['maintenance', 'head_maintenance']:
            return redirect('maintenance:dashboard')
        else:
            # Fallback to login portal
            return redirect('landing:login_portal')

    from apps.warehouse.models_requisition import PurchaseOrder

    po = get_object_or_404(PurchaseOrder, po_number=po_number)

    # ✅ Check if PO is approved
    if po.status not in ['approved', 'partial', 'completed']:
        messages.warning(
            request,
            f'⚠️ This PO ({po_number}) has not been approved yet.<br>'
            f'Current status: <strong>{po.get_status_display()}</strong>'
        )

    # ✅ Compare signatures if both exist
    signature_match = None
    if po.approval_signature and po.approved_by and po.approved_by.signature:
        # Both signatures exist - can compare
        signature_match = {
            'approval_exists': True,
            'profile_exists': True,
            'can_compare': True,
        }
    elif po.approval_signature:
        signature_match = {
            'approval_exists': True,
            'profile_exists': False,
            'can_compare': False,
            'note': 'Profile signature not uploaded by approver'
        }
    elif po.approved_by and po.approved_by.signature:
        signature_match = {
            'approval_exists': False,
            'profile_exists': True,
            'can_compare': False,
            'note': 'Document approved before digital signature feature was implemented'
        }
    else:
        signature_match = {
            'approval_exists': False,
            'profile_exists': False,
            'can_compare': False,
            'note': 'No signatures available'
        }

    context = {
        'po': po,
        'page_title': f'Verification - {po_number}',
        'signature_match': signature_match,
        'verifier': request.user,
        'verification_time': timezone.now(),
    }

    return render(request, 'keuangan/po_verify.html', context)


@login_required
def po_pdf(request, po_number):
    """Generate PDF for PO"""
    po = get_object_or_404(PurchaseOrder, po_number=po_number)

    # Generate PDF dengan request object
    pdf_data = generate_po_pdf(po, request=request)

    response = HttpResponse(pdf_data, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="PO-{po.po_number}.pdf"'

    return response

# ==================== DASHBOARD ====================


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def dashboard(request):
    """Dashboard Admin Keuangan"""

    # Get current month
    current_month = timezone.now().strftime('%Y-%m')

    # Get statistics
    total_employees = CustomUser.objects.filter(status='active').count()
    total_operators = CustomUser.objects.filter(
        role='operator', status='active').count()
    total_non_operators = CustomUser.objects.filter(
        role='non-operator', status='active').count()

    # Get current month's work schedule
    try:
        current_schedule = WorkScheduleConfig.objects.get(month=current_month)
    except WorkScheduleConfig.DoesNotExist:
        current_schedule = None

    # Get salary stats for current month
    current_salaries = EmployeeSalary.objects.filter(
        month=current_month,
        is_active=True
    )

    salary_stats = current_salaries.aggregate(
        total_payroll=Sum('total_salary'),
        avg_salary=Avg('total_salary'),
        total_count=Count('id')
    )

    # Calculate total rate
    active_users = CustomUser.objects.filter(status='active')
    total_rate = sum(user.rate for user in active_users)

    context = {
        'total_employees': total_employees,
        'total_operators': total_operators,
        'total_non_operators': total_non_operators,
        'total_rate': total_rate,
        'current_month': current_month,
        'current_schedule': current_schedule,
        'salary_stats': salary_stats,
    }

    return render(request, 'keuangan/dashboard.html', context)


@login_required
def api_activity_center(request):
    """
    API endpoint for Activity Center content
    Returns role-based data for finance users
    """
    try:
        user = request.user

        # Check access
        if not check_finance_staff(user):
            return JsonResponse({
                'success': False,
                'error': 'Access denied'
            }, status=403)

        # === PERMISSIONS ===
        can_approve_gr = check_can_approve_gr_finance(user)
        can_create_po = check_can_create_po_finance(user)
        can_approve_po = check_can_approve_po_finance(user)

        # === 1. PENDING GRs (for approval) ===
        pending_grs = []
        if can_approve_gr:
            pending_grs = GeneralRequisition.objects.filter(
                status='pending_approval'
            ).select_related('created_by').order_by('-created_at')[:5]

        # === 2. PENDING POs (for approval) ===
        pending_pos = []
        if can_approve_po:
            pending_pos = PurchaseOrder.objects.filter(
                status='pending_approval'
            ).select_related('supplier', 'gr').order_by('-created_at')[:5]

        # === 3. APPROVED GRs (ready for PO creation) ===
        approved_grs = []
        if can_create_po:
            approved_grs = GeneralRequisition.objects.filter(
                status='approved'
            ).select_related('created_by').order_by('-approved_at')[:5]

        # === 4. READY COGM JOBS ===
        # Jobs with status='FINISH' that don't have COGM calculation yet
        ready_cogm_jobs = Job.objects.filter(
            status='FINISH'
        ).exclude(
            job_number__in=COGMCalculation.objects.values_list(
                'job__job_number', flat=True)
        ).order_by('-completed_at', '-created_at')[:10]

        # === 5. RECENT ACTIVITY TIMELINE ===
        recent_activities = []

        # Recent GR approvals
        recent_gr_approvals = GeneralRequisition.objects.filter(
            status__in=['approved', 'declined'],
            approved_at__isnull=False
        ).select_related('approved_by').order_by('-approved_at')[:5]

        for gr in recent_gr_approvals:
            if gr.status == 'approved':
                recent_activities.append({
                    'type': 'gr_approved',
                    'title': f'GR {gr.gr_number} Approved',
                    'description': f'by {gr.approved_by.full_name if gr.approved_by else "System"}',
                    'timestamp': gr.approved_at,
                    'icon': 'fas fa-check-circle',
                    'icon_color': 'text-emerald-600',
                    'bg_color': 'linear-gradient(135deg, #d1fae5, #a7f3d0)',
                })
            else:
                recent_activities.append({
                    'type': 'gr_declined',
                    'title': f'GR {gr.gr_number} Declined',
                    'description': f'by {gr.declined_by.full_name if gr.declined_by else "System"}',
                    'timestamp': gr.declined_at,
                    'icon': 'fas fa-times-circle',
                    'icon_color': 'text-rose-600',
                    'bg_color': 'linear-gradient(135deg, #fee2e2, #fecaca)',
                })

        # Recent PO creations
        recent_pos = PurchaseOrder.objects.filter(
            created_at__gte=timezone.now() - timedelta(days=7)
        ).select_related('created_by', 'supplier').order_by('-created_at')[:5]

        for po in recent_pos:
            recent_activities.append({
                'type': 'po_created',
                'title': f'PO {po.po_number} Created',
                'description': f'Supplier: {po.supplier.name}',
                'timestamp': po.created_at,
                'icon': 'fas fa-shopping-cart',
                'icon_color': 'text-blue-600',
                'bg_color': 'linear-gradient(135deg, #dbeafe, #bfdbfe)',
            })

        # Recent COGM calculations
        recent_cogm = COGMCalculation.objects.select_related(
            'job'
        ).order_by('-created_at')[:5]

        for cogm in recent_cogm:
            recent_activities.append({
                'type': 'cogm_created',
                'title': f'COGM {cogm.calculation_number}',
                'description': f'Job: {cogm.job_number}',
                'timestamp': cogm.created_at,
                'icon': 'fas fa-calculator',
                'icon_color': 'text-teal-600',
                'bg_color': 'linear-gradient(135deg, #ccfbf1, #99f6e4)',
            })

        # Recent finished jobs
        recent_finished = Job.objects.filter(
            status='FINISH',
            completed_at__isnull=False,
            completed_at__gte=timezone.now() - timedelta(days=3)
        ).order_by('-completed_at')[:5]

        for job in recent_finished:
            recent_activities.append({
                'type': 'job_finished',
                'title': f'Job {job.job_number} Finished',
                'description': job.item_name[:40],
                'timestamp': job.completed_at,
                'icon': 'fas fa-flag-checkered',
                'icon_color': 'text-purple-600',
                'bg_color': 'linear-gradient(135deg, #f3e8ff, #e9d5ff)',
            })

        # Sort all activities by timestamp
        recent_activities.sort(key=lambda x: x['timestamp'], reverse=True)
        recent_activities = recent_activities[:15]  # Limit to 15 most recent

        # === CALCULATE COUNTS ===
        ready_cogm_count = ready_cogm_jobs.count()

        # Total pending actions depends on role
        total_pending_actions = 0
        if can_approve_gr:
            total_pending_actions += len(pending_grs)
        if can_approve_po:
            total_pending_actions += len(pending_pos)
        if can_create_po:
            total_pending_actions += len(approved_grs)

        # === RENDER TEMPLATE ===
        context = {
            'can_approve_gr': can_approve_gr,
            'can_create_po': can_create_po,
            'can_approve_po': can_approve_po,
            'pending_grs': pending_grs,
            'pending_pos': pending_pos,
            'approved_grs': approved_grs,
            'ready_cogm_jobs': ready_cogm_jobs,
            'ready_cogm_count': ready_cogm_count,
            'total_pending_actions': total_pending_actions,
            'recent_activities': recent_activities,
        }

        html = render_to_string(
            'keuangan/components/activity_center_content.html',
            context
        )

        return JsonResponse({
            'success': True,
            'html': html,
            'ready_cogm_count': ready_cogm_count,
            'pending_actions_count': total_pending_actions,
        })

    except Exception as e:
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)

# ==================== EMPLOYEE RATES (Legacy) ====================


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def employee_rates(request):
    """Halaman untuk mengelola employee rates (Legacy)"""

    # Get search query
    search_query = request.GET.get('search', '')
    role_filter = request.GET.get('role', '')
    status_filter = request.GET.get('status', 'active')

    # Base queryset
    employees = CustomUser.objects.all()

    # Apply filters
    if search_query:
        employees = employees.filter(
            Q(username__icontains=search_query) |
            Q(full_name__icontains=search_query)
        )

    if role_filter:
        employees = employees.filter(role=role_filter)

    if status_filter:
        employees = employees.filter(status=status_filter)

    # Order by role and name
    employees = employees.order_by('role', 'full_name')

    # Get role choices for filter
    role_choices = CustomUser.ROLE_CHOICES

    context = {
        'employees': employees,
        'search_query': search_query,
        'role_filter': role_filter,
        'status_filter': status_filter,
        'role_choices': role_choices,
    }

    return render(request, 'keuangan/employee_rates.html', context)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def update_employee_rate(request, employee_id):
    """Update employee rate via AJAX"""
    if request.method == 'POST':
        employee = get_object_or_404(CustomUser, id=employee_id)

        try:
            new_rate = float(request.POST.get('rate', 0))
            employee.rate = new_rate
            employee.save()

            messages.success(
                request, f'Rate untuk {employee.full_name} berhasil diupdate.')
            return redirect('keuangan:employee_rates')
        except ValueError:
            messages.error(request, 'Rate harus berupa angka yang valid.')
            return redirect('keuangan:employee_rates')

    return redirect('keuangan:employee_rates')


# ==================== WORK SCHEDULE ====================
@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def work_schedule_list(request):
    """List semua work schedule configuration"""
    schedules = WorkScheduleConfig.objects.all().order_by('-month')
    context = {
        'schedules': schedules,
    }
    return render(request, 'keuangan/work_schedule_list.html', context)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def work_schedule_create(request):
    """Create new work schedule configuration"""
    default_month = date.today().strftime('%Y-%m')

    if request.method == 'POST':
        try:
            month = request.POST.get('month')
            total_working_days = int(request.POST.get('total_working_days'))
            hours_per_day = float(request.POST.get('hours_per_day'))
            total_working_hours = float(
                request.POST.get('total_working_hours'))
            overtime_multiplier = float(
                request.POST.get('overtime_multiplier', 1.5))
            special_overtime_multiplier = float(request.POST.get(
                'special_overtime_multiplier', 3.0))  # ✅ NEW
            notes = request.POST.get('notes', '')

            # Check if schedule for this month already exists
            if WorkScheduleConfig.objects.filter(month=month).exists():
                messages.error(
                    request, f'Schedule untuk bulan {month} sudah ada!')
                return redirect('keuangan:work_schedule_list')

            # Create schedule
            WorkScheduleConfig.objects.create(
                month=month,
                total_working_days=total_working_days,
                hours_per_day=hours_per_day,
                total_working_hours=total_working_hours,
                overtime_multiplier=overtime_multiplier,
                special_overtime_multiplier=special_overtime_multiplier,  # ✅ NEW
                notes=notes,
                created_by=request.user
            )

            messages.success(
                request, f'Work schedule untuk {month} berhasil dibuat!')
            return redirect('keuangan:work_schedule_list')

        except Exception as e:
            messages.error(request, f'Error: {str(e)}')

    context = {
        'is_edit': False,
        'default_month': default_month,
    }
    return render(request, 'keuangan/work_schedule_form.html', context)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def work_schedule_edit(request, schedule_id):
    """Edit work schedule configuration"""
    schedule = get_object_or_404(WorkScheduleConfig, id=schedule_id)
    default_month = date.today().strftime('%Y-%m')

    if request.method == 'POST':
        try:
            total_working_days = int(request.POST.get('total_working_days'))
            hours_per_day = float(request.POST.get('hours_per_day'))
            total_working_hours = float(
                request.POST.get('total_working_hours'))
            overtime_multiplier = float(
                request.POST.get('overtime_multiplier', 1.5))
            special_overtime_multiplier = float(request.POST.get(
                'special_overtime_multiplier', 3.0))  # ✅ NEW
            notes = request.POST.get('notes', '')

            # Update schedule
            schedule.total_working_days = total_working_days
            schedule.hours_per_day = hours_per_day
            schedule.total_working_hours = total_working_hours
            schedule.overtime_multiplier = overtime_multiplier
            schedule.special_overtime_multiplier = special_overtime_multiplier  # ✅ NEW
            schedule.notes = notes
            schedule.save()

            messages.success(
                request, f'Work schedule untuk {schedule.get_month_display()} berhasil diupdate!')
            return redirect('keuangan:work_schedule_list')

        except Exception as e:
            messages.error(request, f'Error: {str(e)}')

    context = {
        'schedule': schedule,
        'is_edit': True,
        'default_month': default_month,
    }
    return render(request, 'keuangan/work_schedule_form.html', context)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def work_schedule_delete(request, schedule_id):
    """Delete work schedule configuration"""
    schedule = get_object_or_404(WorkScheduleConfig, id=schedule_id)

    if request.method == 'POST':
        month_display = schedule.get_month_display()
        schedule.delete()
        messages.success(
            request, f'Work schedule untuk {month_display} berhasil dihapus!')

    return redirect('keuangan:work_schedule_list')


# ==================== EMPLOYEE SALARIES ====================
@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def employee_salaries(request):
    """List employee salaries dengan filter"""

    # Get filters
    month_filter = request.GET.get('month', timezone.now().strftime('%Y-%m'))
    employee_filter = request.GET.get('employee', '')
    status_filter = request.GET.get('status', 'active')

    # Base queryset
    salaries = EmployeeSalary.objects.select_related(
        'employee', 'work_schedule').all()

    # Apply filters
    if month_filter:
        salaries = salaries.filter(month=month_filter)

    if employee_filter:
        salaries = salaries.filter(
            Q(employee__full_name__icontains=employee_filter) |
            Q(employee__username__icontains=employee_filter)
        )

    if status_filter:
        salaries = salaries.filter(is_active=(status_filter == 'active'))

    salaries = salaries.order_by('employee__full_name')

    # Get statistics
    stats = salaries.aggregate(
        total_payroll=Sum('total_salary'),
        avg_salary=Avg('total_salary'),
        avg_hourly_rate=Avg('hourly_rate'),
        total_count=Count('id')
    )

    # Get available months
    available_months = EmployeeSalary.objects.values_list(
        'month', flat=True).distinct().order_by('-month')

    # Get employees
    employees = CustomUser.objects.filter(
        status='active').order_by('full_name')

    context = {
        'salaries': salaries,
        'month_filter': month_filter,
        'employee_filter': employee_filter,
        'status_filter': status_filter,
        'stats': stats,
        'available_months': available_months,
        'employees': employees,
    }

    return render(request, 'keuangan/employee_salaries.html', context)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def salary_create(request):
    """Create new salary for single employee"""

    if request.method == 'POST':
        try:
            employee_id = request.POST.get('employee')
            month = request.POST.get('month')
            base_salary = Decimal(request.POST.get('base_salary'))
            allowances = Decimal(request.POST.get('allowances', 0))
            deductions = Decimal(request.POST.get('deductions', 0))
            total_working_hours = request.POST.get('total_working_hours')
            # ✅ REMOVED: overtime_multiplier input (auto from work_schedule)
            notes = request.POST.get('notes', '')

            employee = get_object_or_404(CustomUser, id=employee_id)

            # Check if salary already exists
            if EmployeeSalary.objects.filter(employee=employee, month=month).exists():
                messages.error(
                    request, f'Salary untuk {employee.full_name} di bulan {month} sudah ada!')
                return redirect('keuangan:employee_salaries')

            # Get work schedule for month
            try:
                work_schedule = WorkScheduleConfig.objects.get(month=month)
            except WorkScheduleConfig.DoesNotExist:
                messages.error(
                    request,
                    f'Work schedule untuk bulan {month} belum dibuat! Silakan buat work schedule terlebih dahulu.'
                )
                return redirect('keuangan:work_schedule_create')

            # Create salary (overtime rates auto-calculated in model.save())
            salary = EmployeeSalary.objects.create(
                employee=employee,
                month=month,
                base_salary=base_salary,
                allowances=allowances,
                deductions=deductions,
                work_schedule=work_schedule,
                total_working_hours=Decimal(
                    total_working_hours) if total_working_hours else work_schedule.total_working_hours,
                # ✅ No need to set overtime_multiplier - removed from model
                notes=notes,
                created_by=request.user
            )

            # Create history
            SalaryHistory.create_from_salary(salary, 'created', request.user)

            messages.success(
                request, f'Salary untuk {employee.full_name} berhasil dibuat!')
            return redirect('keuangan:employee_salaries')

        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            return redirect('keuangan:salary_create')

    # GET: prepare form data
    employees = CustomUser.objects.filter(
        status='active').order_by('full_name')
    work_schedules = WorkScheduleConfig.objects.all().order_by('-month')
    default_month = timezone.now().strftime('%Y-%m')

    context = {
        'employees': employees,
        'work_schedules': work_schedules,
        'default_month': default_month,
    }

    return render(request, 'keuangan/salary_form.html', context)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def salary_edit(request, salary_id):
    """Edit existing salary"""

    salary = get_object_or_404(EmployeeSalary, id=salary_id)

    if request.method == 'POST':
        try:
            salary.base_salary = Decimal(request.POST.get('base_salary'))
            salary.allowances = Decimal(request.POST.get('allowances', 0))
            salary.deductions = Decimal(request.POST.get('deductions', 0))

            total_working_hours = request.POST.get('total_working_hours')
            if total_working_hours:
                salary.total_working_hours = Decimal(total_working_hours)

            salary.overtime_multiplier = Decimal(
                request.POST.get('overtime_multiplier', '1.5'))
            salary.notes = request.POST.get('notes', '')
            salary.save()

            # Create history
            SalaryHistory.create_from_salary(salary, 'updated', request.user)

            messages.success(
                request, f'Salary untuk {salary.employee.full_name} berhasil diupdate!')
            return redirect('keuangan:employee_salaries')

        except Exception as e:
            messages.error(request, f'Error: {str(e)}')

    context = {
        'salary': salary,
        'is_edit': True,
    }

    return render(request, 'keuangan/salary_form.html', context)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def salary_delete(request, salary_id):
    """Delete salary"""

    salary = get_object_or_404(EmployeeSalary, id=salary_id)

    # Create history before delete
    SalaryHistory.create_from_salary(salary, 'deleted', request.user)

    employee_name = salary.employee.full_name
    month = salary.get_month_display()

    salary.delete()

    messages.success(
        request, f'Salary untuk {employee_name} di bulan {month} berhasil dihapus!')
    return redirect('keuangan:employee_salaries')


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def salary_bulk_create(request):
    """Bulk create salaries for all active employees"""

    if request.method == 'POST':
        try:
            month = request.POST.get('month')

            # Get work schedule
            try:
                work_schedule = WorkScheduleConfig.objects.get(month=month)
            except WorkScheduleConfig.DoesNotExist:
                messages.error(
                    request,
                    f'Work schedule untuk bulan {month} belum dibuat! Silakan buat work schedule terlebih dahulu.'
                )
                return redirect('keuangan:work_schedule_create')

            # Get all active employees
            employees = CustomUser.objects.filter(status='active')

            created_count = 0
            skipped_count = 0

            for employee in employees:
                # Skip if salary already exists
                if EmployeeSalary.objects.filter(employee=employee, month=month).exists():
                    skipped_count += 1
                    continue

                # Get individual data from POST
                base_salary = request.POST.get(f'base_salary_{employee.id}', 0)
                allowances = request.POST.get(f'allowances_{employee.id}', 0)
                deductions = request.POST.get(f'deductions_{employee.id}', 0)

                if not base_salary or Decimal(base_salary) == 0:
                    skipped_count += 1
                    continue

                # Create salary
                salary = EmployeeSalary.objects.create(
                    employee=employee,
                    month=month,
                    base_salary=Decimal(base_salary),
                    allowances=Decimal(allowances),
                    deductions=Decimal(deductions),
                    work_schedule=work_schedule,
                    total_working_hours=work_schedule.total_working_hours,
                    overtime_multiplier=work_schedule.overtime_multiplier,
                    created_by=request.user
                )

                # Create history
                SalaryHistory.create_from_salary(
                    salary, 'created', request.user)

                created_count += 1

            messages.success(
                request,
                f'Berhasil membuat {created_count} salary. Dilewati: {skipped_count}'
            )
            return redirect('keuangan:employee_salaries')

        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            return redirect('keuangan:salary_bulk_create')

    # Get month from query param or default to current
    month = request.GET.get('month', timezone.now().strftime('%Y-%m'))

    # Get work schedule for month
    try:
        work_schedule = WorkScheduleConfig.objects.get(month=month)
    except WorkScheduleConfig.DoesNotExist:
        messages.warning(
            request,
            f'Work schedule untuk bulan {month} belum dibuat! Silakan buat work schedule terlebih dahulu.'
        )
        return redirect('keuangan:work_schedule_create')

    # Get all active employees
    employees = CustomUser.objects.filter(
        status='active').order_by('role', 'full_name')

    # Check which employees already have salaries
    existing_salaries = EmployeeSalary.objects.filter(
        month=month).values_list('employee_id', flat=True)

    context = {
        'month': month,
        'work_schedule': work_schedule,
        'employees': employees,
        'existing_salaries': list(existing_salaries),
    }

    return render(request, 'keuangan/salary_bulk_form.html', context)


# ==================== SALARY HISTORY ====================
@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def salary_history(request):
    """View salary history/audit trail"""

    # Get filters
    employee_filter = request.GET.get('employee', '')
    action_filter = request.GET.get('action', '')
    month_filter = request.GET.get('month', '')

    # Base queryset
    history = SalaryHistory.objects.select_related(
        'employee_salary__employee',
        'changed_by'
    ).all()

    # Apply filters
    if employee_filter:
        history = history.filter(
            Q(employee_salary__employee__full_name__icontains=employee_filter) |
            Q(employee_salary__employee__username__icontains=employee_filter)
        )

    if action_filter:
        history = history.filter(action=action_filter)

    if month_filter:
        history = history.filter(employee_salary__month=month_filter)

    history = history.order_by('-changed_at')

    # Pagination
    from django.core.paginator import Paginator
    paginator = Paginator(history, 20)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    # Get available months
    available_months = EmployeeSalary.objects.values_list(
        'month', flat=True).distinct().order_by('-month')

    context = {
        'page_obj': page_obj,
        'history': page_obj.object_list,
        'employee_filter': employee_filter,
        'action_filter': action_filter,
        'month_filter': month_filter,
        'available_months': available_months,
    }

    return render(request, 'keuangan/salary_history.html', context)


# ==================== AJAX HELPERS ====================
@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def get_work_schedule_ajax(request):
    """Get work schedule data via AJAX"""
    month = request.GET.get('month')

    try:
        schedule = WorkScheduleConfig.objects.get(month=month)
        return JsonResponse({
            'success': True,
            'data': {
                'total_working_days': str(schedule.total_working_days),
                'hours_per_day': str(schedule.hours_per_day),
                'total_working_hours': str(schedule.total_working_hours),
                'overtime_multiplier': str(schedule.overtime_multiplier),
                # ✅ NEW
                'special_overtime_multiplier': str(schedule.special_overtime_multiplier),
            }
        })
    except WorkScheduleConfig.DoesNotExist:
        return JsonResponse({
            'success': False,
            'message': 'Work schedule not found'
        }, status=404)


# ==================== WORK IN PROCESS (WIP) REPORT ====================

@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def wip_report_dashboard(request):
    """WIP Report Dashboard - Empty by default, requires filter application"""

    # 1. Cek apakah ada parameter GET (User sudah klik Filter/Search)
    # Jika halaman baru dibuka (kosong), jangan load data berat
    if not request.GET:
        # Set default dates hanya untuk tampilan di form (UI), tapi tidak load data
        today = timezone.now()
        start_date = today.replace(day=1).strftime('%Y-%m-%d')
        last_day = calendar.monthrange(today.year, today.month)[1]
        end_date = today.replace(day=last_day).strftime('%Y-%m-%d')

        context = {
            'job_costs': [],
            'total_labor': 0, 'total_machine': 0, 'total_material': 0, 'grand_total': 0,
            'start_date': start_date, 'end_date': end_date,
            'cost_type': 'all',
            'job_statuses': Job.STATUS_CHOICES,
            'all_jobs': Job.objects.all().order_by('-created_at')[:50],
            'is_initial_load': True,  # Penanda untuk template
        }
        return render(request, 'keuangan/wip_report_dashboard.html', context)

    # --- JIKA USER SUDAH KLIK FILTER ---

    # Get filter parameters
    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')
    job_filter = request.GET.get('job', '').strip()  # Strip whitespace
    status_filter = request.GET.get('status', '')
    cost_type = request.GET.get('cost_type', 'all')

    # Convert to datetime
    try:
        start_dt = datetime.strptime(
            start_date, '%Y-%m-%d') if start_date else None
        end_dt = datetime.strptime(end_date, '%Y-%m-%d') if end_date else None
    except:
        start_dt = None
        end_dt = None

    # Base Jobs Query
    # Kita filter Job dulu untuk mengurangi query ke SavedReport
    jobs = Job.objects.all().order_by('-created_at')

    # Filter Job Number Spesifik (Exact or Contains)
    if job_filter:
        jobs = jobs.filter(job_number__icontains=job_filter)

    if status_filter:
        jobs = jobs.filter(status=status_filter)

    # Determine Active Cost Columns
    show_labor = cost_type in ['all', 'labor']
    show_machine = cost_type in ['all', 'machine']
    show_material = cost_type in ['all', 'material']

    # Calculate costs
    job_costs = []
    total_labor = Decimal('0')
    total_machine = Decimal('0')
    total_material = Decimal('0')

    for job in jobs:
        # Optimization: Jika filter job number spesifik tidak dipakai,
        # kita bisa skip job yang TIDAK punya activity di range tanggal tersebut (opsional, tapi bagus untuk performa)
        # Tapi logic di bawah sudah menghandle dengan memfilter SavedReport berdasarkan tanggal.

        # 1. LABOR & MACHINE
        reports = SavedReport.objects.filter(job_number=job.job_number)
        if start_dt:
            reports = reports.filter(end_time__gte=start_dt)
        if end_dt:
            reports = reports.filter(end_time__lte=end_dt)

        # Jika tidak ada report di range tanggal ini, dan kita tidak filter material, skip job ini
        # (Kecuali user mencari Job specific, kita tetap cek material)
        if not reports.exists() and not show_material and not job_filter:
            continue

        job_labor_cost = Decimal('0')
        job_machine_cost = Decimal('0')
        total_hours = Decimal('0')

        if show_labor or show_machine:
            for report in reports:
                if show_labor:
                    job_labor_cost += WIPCalculator.calculate_labor_cost_for_report(report)[
                        'total_labor_cost']
                if show_machine:
                    job_machine_cost += WIPCalculator.calculate_machine_cost_for_report(
                        report)
                total_hours += Decimal(report.durasi) / Decimal('60')

        # 2. MATERIAL
        job_material_cost = Decimal('0')
        if show_material:
            # Material calculation needs separate optimization usually, but using existing util
            mat_calc = WIPCalculator.calculate_material_cost_for_job(
                job.job_number, start_date=start_date, end_date=end_date
            )
            job_material_cost = mat_calc['net_material_cost']

        # 3. TOTAL & CLEANUP
        job_total_cost = job_labor_cost + job_machine_cost + job_material_cost

        # Hapus job yang nilainya 0 (Zero Cost) agar tidak memenuhi dashboard
        if job_total_cost == 0:
            continue

        job_costs.append({
            'job': job,
            'labor_cost': job_labor_cost,
            'machine_cost': job_machine_cost,
            'material_cost': job_material_cost,
            'total_cost': job_total_cost,
            'total_hours': total_hours,
        })

        total_labor += job_labor_cost
        total_machine += job_machine_cost
        total_material += job_material_cost

    # Sort
    job_costs.sort(key=lambda x: x['total_cost'], reverse=True)
    grand_total = total_labor + total_machine + total_material

    context = {
        'job_costs': job_costs,
        'total_labor': total_labor, 'total_machine': total_machine,
        'total_material': total_material, 'grand_total': grand_total,
        'start_date': start_date, 'end_date': end_date,
        'job_filter': job_filter, 'status_filter': status_filter,
        'cost_type': cost_type,
        'show_labor': show_labor, 'show_machine': show_machine, 'show_material': show_material,
        'job_statuses': Job.STATUS_CHOICES,
        'total_jobs': len(job_costs),
        'all_jobs': Job.objects.all().order_by('-created_at')[:50],
        'is_initial_load': False,
    }

    return render(request, 'keuangan/wip_report_dashboard.html', context)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def indirect_material_report(request):
    """Report for Indirect Materials (FOH, Spare Parts, etc)"""

    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')
    category_filter = request.GET.get('category', '')

    today = timezone.now()
    if not start_date and not end_date:
        start_date = today.replace(day=1).strftime('%Y-%m-%d')
        last_day = calendar.monthrange(today.year, today.month)[1]
        end_date = today.replace(day=last_day).strftime('%Y-%m-%d')

    # Calculate indirect material cost
    indirect_calc = WIPCalculator.calculate_indirect_material_cost(
        start_date=start_date if start_date else None,
        end_date=end_date if end_date else None,
        category_type=category_filter if category_filter else None
    )

    context = {
        'total_indirect_cost': indirect_calc['total_indirect_cost'],
        'transactions': indirect_calc['transactions'],
        'breakdown': indirect_calc['breakdown_by_category'],
        'start_date': start_date,
        'end_date': end_date,
        'category_filter': category_filter,
    }

    return render(request, 'keuangan/indirect_material_report.html', context)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def wip_report_export_excel(request):
    """Export WIP Dashboard to Excel"""
    # ... (Logic duplicate of dashboard to prepare data) ...
    # Simplified here: reuse the same logic as dashboard to get `job_costs` and `summary`
    # Ideally, you refactor the calculation logic into a service function to avoid duplication.

    # [RE-COPYING LOGIC FROM DASHBOARD FOR COMPLETENESS AS REQUESTED]
    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')
    job_filter = request.GET.get('job', '')
    status_filter = request.GET.get('status', '')
    cost_type = request.GET.get('cost_type', 'all')

    today = timezone.now()
    if not start_date and not end_date:
        start_date = today.replace(day=1).strftime('%Y-%m-%d')
        last_day = calendar.monthrange(today.year, today.month)[1]
        end_date = today.replace(day=last_day).strftime('%Y-%m-%d')

    try:
        start_dt = datetime.strptime(
            start_date, '%Y-%m-%d') if start_date else None
        end_dt = datetime.strptime(end_date, '%Y-%m-%d') if end_date else None
    except:
        start_dt = None
        end_dt = None

    jobs = Job.objects.all().order_by('-created_at')
    if job_filter:
        jobs = jobs.filter(job_number__icontains=job_filter)
    if status_filter:
        jobs = jobs.filter(status=status_filter)

    show_labor = cost_type in ['all', 'labor']
    show_machine = cost_type in ['all', 'machine']
    show_material = cost_type in ['all', 'material']

    job_costs = []
    total_labor = Decimal('0')
    total_machine = Decimal('0')
    total_material = Decimal('0')

    for job in jobs:
        reports = SavedReport.objects.filter(job_number=job.job_number)
        if start_dt:
            reports = reports.filter(end_time__gte=start_dt)
        if end_dt:
            reports = reports.filter(end_time__lte=end_dt)

        job_labor_cost = Decimal('0')
        job_machine_cost = Decimal('0')
        total_hours = Decimal('0')

        if show_labor or show_machine:
            for report in reports:
                if show_labor:
                    job_labor_cost += WIPCalculator.calculate_labor_cost_for_report(report)[
                        'total_labor_cost']
                if show_machine:
                    job_machine_cost += WIPCalculator.calculate_machine_cost_for_report(
                        report)
                total_hours += Decimal(report.durasi) / Decimal('60')

        job_material_cost = Decimal('0')
        if show_material:
            job_material_cost = WIPCalculator.calculate_material_cost_for_job(
                job.job_number, start_date=start_date, end_date=end_date)['net_material_cost']

        job_total_cost = job_labor_cost + job_machine_cost + job_material_cost

        if job_total_cost == 0 and cost_type != 'all':
            continue

        job_costs.append({
            'job': job,
            'labor_cost': job_labor_cost,
            'machine_cost': job_machine_cost,
            'material_cost': job_material_cost,
            'total_cost': job_total_cost,
            'total_hours': total_hours,
        })
        total_labor += job_labor_cost
        total_machine += job_machine_cost
        total_material += job_material_cost

    job_costs.sort(key=lambda x: x['total_cost'], reverse=True)
    grand_total = total_labor + total_machine + total_material

    summary = {'total_labor': total_labor, 'total_machine': total_machine,
               'total_material': total_material, 'grand_total': grand_total}
    filters = {'start_date': start_date,
               'end_date': end_date, 'cost_type': cost_type}

    try:
        exporter = WIPExcelExporter(
            organization_name="ManuTrack Manufacturing System")
        with tempfile.NamedTemporaryFile(delete=False, suffix='.xlsx') as tmp_file:
            exporter.generate_dashboard_excel(
                tmp_file.name, job_costs, summary, filters)
            response = FileResponse(open(
                tmp_file.name, 'rb'), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            filename = f"WIP_Report_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            return response
    except Exception as e:
        messages.error(request, f'Error generating Excel: {str(e)}')
        return redirect('keuangan:wip_report_dashboard')


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def wip_report_export_pdf(request):
    """Export WIP Dashboard to PDF"""
    # Logic duplication for data preparation same as Excel
    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')
    job_filter = request.GET.get('job', '')
    status_filter = request.GET.get('status', '')
    cost_type = request.GET.get('cost_type', 'all')

    today = timezone.now()
    if not start_date and not end_date:
        start_date = today.replace(day=1).strftime('%Y-%m-%d')
        last_day = calendar.monthrange(today.year, today.month)[1]
        end_date = today.replace(day=last_day).strftime('%Y-%m-%d')

    try:
        start_dt = datetime.strptime(
            start_date, '%Y-%m-%d') if start_date else None
        end_dt = datetime.strptime(end_date, '%Y-%m-%d') if end_date else None
    except:
        start_dt = None
        end_dt = None

    jobs = Job.objects.all().order_by('-created_at')
    if job_filter:
        jobs = jobs.filter(job_number__icontains=job_filter)
    if status_filter:
        jobs = jobs.filter(status=status_filter)

    show_labor = cost_type in ['all', 'labor']
    show_machine = cost_type in ['all', 'machine']
    show_material = cost_type in ['all', 'material']

    job_costs = []
    total_labor = Decimal('0')
    total_machine = Decimal('0')
    total_material = Decimal('0')

    for job in jobs:
        reports = SavedReport.objects.filter(job_number=job.job_number)
        if start_dt:
            reports = reports.filter(end_time__gte=start_dt)
        if end_dt:
            reports = reports.filter(end_time__lte=end_dt)

        job_labor_cost = Decimal('0')
        job_machine_cost = Decimal('0')
        total_hours = Decimal('0')

        if show_labor or show_machine:
            for report in reports:
                if show_labor:
                    job_labor_cost += WIPCalculator.calculate_labor_cost_for_report(report)[
                        'total_labor_cost']
                if show_machine:
                    job_machine_cost += WIPCalculator.calculate_machine_cost_for_report(
                        report)
                total_hours += Decimal(report.durasi) / Decimal('60')

        job_material_cost = Decimal('0')
        if show_material:
            job_material_cost = WIPCalculator.calculate_material_cost_for_job(
                job.job_number, start_date=start_date, end_date=end_date)['net_material_cost']

        job_total_cost = job_labor_cost + job_machine_cost + job_material_cost
        if job_total_cost == 0 and cost_type != 'all':
            continue

        job_costs.append({'job': job, 'labor_cost': job_labor_cost, 'machine_cost': job_machine_cost,
                         'material_cost': job_material_cost, 'total_cost': job_total_cost, 'total_hours': total_hours})
        total_labor += job_labor_cost
        total_machine += job_machine_cost
        total_material += job_material_cost

    job_costs.sort(key=lambda x: x['total_cost'], reverse=True)
    grand_total = total_labor + total_machine + total_material

    summary = {'total_labor': total_labor, 'total_machine': total_machine,
               'total_material': total_material, 'grand_total': grand_total}
    filters = {'start_date': start_date,
               'end_date': end_date, 'cost_type': cost_type}

    try:
        exporter = WIPPDFExporter(
            organization_name="ManuTrack Manufacturing System")
        with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as tmp_file:
            exporter.generate_dashboard_pdf(
                tmp_file.name, job_costs, summary, filters)
            response = FileResponse(
                open(tmp_file.name, 'rb'), content_type='application/pdf')
            filename = f"WIP_Report_{timezone.now().strftime('%Y%m%d_%H%M%S')}.pdf"
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            return response
    except Exception as e:
        messages.error(request, f'Error generating PDF: {str(e)}')
        return redirect('keuangan:wip_report_dashboard')


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def wip_report_detail(request, job_number):
    """Detailed WIP Report for specific job"""
    job = get_object_or_404(Job, job_number=job_number)
    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')

    try:
        start_dt = datetime.strptime(
            start_date, '%Y-%m-%d') if start_date else None
        end_dt = datetime.strptime(end_date, '%Y-%m-%d') if end_date else None
    except:
        start_dt = None
        end_dt = None

    # Labor Cost
    reports = SavedReport.objects.filter(
        job_number=job_number).order_by('end_time')
    if start_dt:
        reports = reports.filter(end_time__gte=start_dt)
    if end_dt:
        reports = reports.filter(end_time__lte=end_dt)

    report_costs = []
    total_labor_cost = Decimal('0')
    total_machine_cost = Decimal('0')
    total_operator_cost = Decimal('0')
    total_assistant_cost = Decimal('0')
    total_hours = Decimal('0')

    for report in reports:
        labor_calc = WIPCalculator.calculate_labor_cost_for_report(report)
        machine_cost = WIPCalculator.calculate_machine_cost_for_report(report)
        hours = Decimal(report.durasi) / Decimal('60')

        report_costs.append({'report': report, 'labor_calc': labor_calc, 'machine_cost': machine_cost,
                            'hours': hours, 'total_cost': labor_calc['total_labor_cost'] + machine_cost})
        total_labor_cost += labor_calc['total_labor_cost']
        total_machine_cost += machine_cost
        total_operator_cost += labor_calc['operator_cost']
        total_assistant_cost += labor_calc['assistants_cost']
        total_hours += hours

    # Material Cost
    material_details = WIPCalculator.get_job_material_details(
        job_number, start_date=start_date if start_date else None, end_date=end_date if end_date else None)
    grand_total = total_labor_cost + total_machine_cost + \
        material_details['net_material_cost']

    context = {
        'job': job,
        'report_costs': report_costs,
        'total_labor_cost': total_labor_cost,
        'total_machine_cost': total_machine_cost,
        'total_operator_cost': total_operator_cost,
        'total_assistant_cost': total_assistant_cost,
        'total_hours': total_hours,
        'material_details': material_details,
        'net_material_cost': material_details['net_material_cost'],
        'grand_total': grand_total,
        'start_date': start_date,
        'end_date': end_date,
    }
    return render(request, 'keuangan/wip_report_detail.html', context)


# ... (Detail Exports Logic: wip_report_detail_export_excel & pdf - keep similar to original request as detail usually shows all components) ...
@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def wip_report_detail_export_excel(request, job_number):
    """Export WIP Detail to Excel"""
    # Logic reuse from detail view...
    job = get_object_or_404(Job, job_number=job_number)
    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')

    try:
        start_dt = datetime.strptime(
            start_date, '%Y-%m-%d') if start_date else None
        end_dt = datetime.strptime(end_date, '%Y-%m-%d') if end_date else None
    except:
        start_dt = None
        end_dt = None

    reports = SavedReport.objects.filter(
        job_number=job_number).order_by('end_time')
    if start_dt:
        reports = reports.filter(end_time__gte=start_dt)
    if end_dt:
        reports = reports.filter(end_time__lte=end_dt)

    report_costs = []
    total_labor = Decimal('0')
    total_machine = Decimal('0')
    total_op = Decimal('0')
    total_asst = Decimal('0')

    for report in reports:
        labor = WIPCalculator.calculate_labor_cost_for_report(report)
        machine = WIPCalculator.calculate_machine_cost_for_report(report)
        report_costs.append({'report': report, 'labor_calc': labor, 'machine_cost': machine, 'hours': Decimal(
            report.durasi)/Decimal('60'), 'total_cost': labor['total_labor_cost'] + machine})
        total_labor += labor['total_labor_cost']
        total_machine += machine
        total_op += labor['operator_cost']
        total_asst += labor['assistants_cost']

    material = WIPCalculator.get_job_material_details(
        job_number, start_date=start_date, end_date=end_date)
    totals = {'total_labor_cost': total_labor, 'total_machine_cost': total_machine,
              'total_operator_cost': total_op, 'total_assistant_cost': total_asst}

    try:
        exporter = WIPExcelExporter(organization_name="ManuTrack")
        with tempfile.NamedTemporaryFile(delete=False, suffix='.xlsx') as tmp_file:
            exporter.generate_detail_excel(
                tmp_file.name, job, report_costs, material, totals)
            response = FileResponse(open(
                tmp_file.name, 'rb'), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            filename = f"WIP_Detail_{job_number}.xlsx"
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            return response
    except Exception as e:
        messages.error(request, str(e))
        return redirect('keuangan:wip_report_detail', job_number=job_number)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def wip_report_detail_export_pdf(request, job_number):
    """Export WIP Detail to PDF"""
    # Logic reuse from detail view...
    job = get_object_or_404(Job, job_number=job_number)
    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')

    try:
        start_dt = datetime.strptime(
            start_date, '%Y-%m-%d') if start_date else None
        end_dt = datetime.strptime(end_date, '%Y-%m-%d') if end_date else None
    except:
        start_dt = None
        end_dt = None

    reports = SavedReport.objects.filter(
        job_number=job_number).order_by('end_time')
    if start_dt:
        reports = reports.filter(end_time__gte=start_dt)
    if end_dt:
        reports = reports.filter(end_time__lte=end_dt)

    report_costs = []
    total_labor = Decimal('0')
    total_machine = Decimal('0')
    total_op = Decimal('0')
    total_asst = Decimal('0')

    for report in reports:
        labor = WIPCalculator.calculate_labor_cost_for_report(report)
        machine = WIPCalculator.calculate_machine_cost_for_report(report)
        report_costs.append({'report': report, 'labor_calc': labor, 'machine_cost': machine, 'hours': Decimal(
            report.durasi)/Decimal('60'), 'total_cost': labor['total_labor_cost'] + machine})
        total_labor += labor['total_labor_cost']
        total_machine += machine
        total_op += labor['operator_cost']
        total_asst += labor['assistants_cost']

    material = WIPCalculator.get_job_material_details(
        job_number, start_date=start_date, end_date=end_date)
    totals = {'total_labor_cost': total_labor, 'total_machine_cost': total_machine,
              'total_operator_cost': total_op, 'total_assistant_cost': total_asst}

    try:
        exporter = WIPPDFExporter(organization_name="ManuTrack")
        with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as tmp_file:
            exporter.generate_detail_pdf(
                tmp_file.name, job, report_costs, material, totals)
            response = FileResponse(
                open(tmp_file.name, 'rb'), content_type='application/pdf')
            filename = f"WIP_Detail_{job_number}.pdf"
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            return response
    except Exception as e:
        messages.error(request, str(e))
        return redirect('keuangan:wip_report_detail', job_number=job_number)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin', 'staff_keuangan'])
def ajax_get_jobs(request):
    """AJAX endpoint to get jobs for modal selection"""
    search = request.GET.get('search', '')
    status = request.GET.get('status', '')
    jobs = Job.objects.all()
    if search:
        jobs = jobs.filter(Q(job_number__icontains=search) | Q(
            item_name__icontains=search) | Q(product_name_snapshot__icontains=search))
    if status:
        jobs = jobs.filter(status=status)
    jobs = jobs.order_by('-created_at')[:50]
    data = []
    for job in jobs:
        data.append({'job_number': job.job_number, 'item_name': job.item_name, 'status': job.status, 'status_display': job.get_status_display(
        ), 'orders': str(job.orders), 'deadline': str(job.deadline) if job.deadline else '-'})
    return JsonResponse({'jobs': data})
