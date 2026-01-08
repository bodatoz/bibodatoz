import base64
from collections import defaultdict
from apps.accounts.models import CustomUser, UserDocument
from apps.maintenance.models import DailyMaintenanceReport
from apps.warehouse.helpers import check_can_approve_gr, check_can_approve_job_req, check_can_approve_indirect_req
from apps.warehouse.models_requisition import GeneralRequisition, GeneralRequisitionItem, JobRequisition, JobRequisitionItem, IndirectRequisition, IndirectRequisitionItem
from django.template.loader import render_to_string
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse, HttpResponse
from django.db import transaction
from django.db.models import Q, Count, Sum, F, Prefetch, Case, When, Value, IntegerField, DurationField, ExpressionWrapper, DecimalField, Avg
from django.db.models.functions import TruncDate, TruncMonth, Coalesce
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from decimal import Decimal
import json
from datetime import datetime, timedelta
from xhtml2pdf import pisa
import io
from apps.warehouse.models_requisition import GeneralRequisition, JobRequisition, IndirectRequisition, PurchaseOrder
from apps.admin_produksi.models import Job, JobWasteThreshold, Machine, Product, ProductWorkflow
from apps.operators.models import JobSession, JobSessionAssistant, SavedReport
from .utils.calculator_helpers import calculate_material_quantity
from django.views.decorators.http import require_POST
# Import models
from .models import (
    BookSizeCalculationModel, BookSize, MaterialCategory, MaterialLink,
    BookType, BookTypeRequiredMaterial, BookCalculationDraft,
    BookCalculationMaterial, BookBudget
)
from apps.warehouse.models import Item, Stock
from functools import wraps
from .helpers import (
    check_can_approve_gr,
    check_can_approve_po,
    check_can_approve_job_req_supervisor,
    check_can_approve_job_req_manager,
    check_can_approve_indirect_req_supervisor,
    check_can_approve_indirect_req_manager,
    get_pending_approvals_for_supervisor,
    get_pending_approvals_for_manager,
    get_pending_approvals_for_superadmin,
)


def supervisor_required(view_func):
    """Decorator untuk memastikan user supervisor, manager, atau superadmin"""

    @wraps(view_func)
    @login_required
    def wrapper(request, *args, **kwargs):
        allowed_roles = ['supervisor', 'manager', 'superadmin']

        if not (
            request.user.is_superuser or
            request.user.role in allowed_roles
        ):
            messages.error(request, "Akses ditolak.")
            return redirect('accounts:login')

        return view_func(request, *args, **kwargs)

    return wrapper


def check_supervisor_access(request):
    """Check if user has supervisor access"""
    if not request.user.is_authenticated:
        return False

    return (
        request.user.is_superuser or
        request.user.role in ['supervisor', 'manager', 'superadmin']
    )


@supervisor_required
def api_activity_center(request):
    """
    API: Global Activity Center content
    Returns: HTML content for activity center panel
    Used by: All supervisor pages to display real-time activity
    """
    try:
        user = request.user
        user_role = 'superadmin' if (
            user.is_superuser or user.role == 'superadmin') else user.role

        # ========== ACTIVE SESSIONS ==========
        active_sessions_count = JobSession.objects.filter(
            end_time__isnull=True).count()
        active_sessions_detail = []

        active_sessions_qs = JobSession.objects.filter(
            end_time__isnull=True
        ).select_related('operator', 'machine', 'non_operator_job_type', 'job').order_by('-start_time')[:8]

        for session in active_sessions_qs:
            duration = timezone.now() - session.start_time
            hours = int(duration.total_seconds() // 3600)
            minutes = int((duration.total_seconds() % 3600) // 60)

            if hours > 0:
                duration_display = f"{hours}h {minutes}m"
            else:
                duration_display = f"{minutes}m"

            active_sessions_detail.append({
                'operator': session.operator,
                'job_number': session.job.job_number if session.job else 'N/A',
                'item_name': session.job.item_name if session.job else 'N/A',
                'machine_or_type': session.machine.machine_name if session.machine else session.non_operator_job_type.job_type_name if session.non_operator_job_type else 'N/A',
                'session': session,
                'duration_display': duration_display,
            })

        # ========== PENDING APPROVALS (ROLE-BASED) ==========
        pending_gr_items = []
        pending_po_items = []
        pending_job_req_items = []
        pending_indirect_req_items = []

        if user_role == 'supervisor':
            approvals = get_pending_approvals_for_supervisor(user)
            total_pending_approvals = approvals['total']

            pending_gr_items = GeneralRequisition.objects.filter(
                status='pending_approval'
            ).select_related('created_by').prefetch_related('items__item').order_by('-created_at')[:5]

            pending_job_req_items = JobRequisition.objects.filter(
                status='pending_supervisor'
            ).select_related('created_by', 'job_number').prefetch_related('items__item').order_by('-created_at')[:5]

            pending_indirect_req_items = IndirectRequisition.objects.filter(
                status='pending_supervisor'
            ).select_related('created_by').prefetch_related('items__item').order_by('-created_at')[:5]

        elif user_role == 'manager':
            approvals = get_pending_approvals_for_manager(user)
            total_pending_approvals = approvals['total']

            pending_po_items = PurchaseOrder.objects.filter(
                status='pending_approval'
            ).select_related('supplier', 'created_by', 'gr').prefetch_related('items__item').order_by('-created_at')[:5]

            pending_job_req_items = JobRequisition.objects.filter(
                status='pending_manager'
            ).select_related('created_by', 'job_number').prefetch_related('items__item').order_by('-created_at')[:5]

            pending_indirect_req_items = IndirectRequisition.objects.filter(
                status='pending_manager'
            ).select_related('created_by').prefetch_related('items__item').order_by('-created_at')[:5]

        elif user_role == 'superadmin':
            approvals = get_pending_approvals_for_superadmin(user)
            total_pending_approvals = approvals['total']

            pending_gr_items = GeneralRequisition.objects.filter(
                status='pending_approval'
            ).select_related('created_by').prefetch_related('items__item').order_by('-created_at')[:3]

            pending_po_items = PurchaseOrder.objects.filter(
                status='pending_approval'
            ).select_related('supplier', 'created_by', 'gr').prefetch_related('items__item').order_by('-created_at')[:3]

            pending_job_req_items = list(
                JobRequisition.objects.filter(
                    status__in=['pending_supervisor', 'pending_manager']
                ).select_related('created_by', 'job_number').prefetch_related('items__item').order_by('-created_at')[:3]
            )

            pending_indirect_req_items = list(
                IndirectRequisition.objects.filter(
                    status__in=['pending_supervisor', 'pending_manager']
                ).select_related('created_by').prefetch_related('items__item').order_by('-created_at')[:3]
            )
        else:
            total_pending_approvals = 0

        # ========== RECENT ACTIVITY (OPERATOR TAB) ==========
        # Get latest completed session per operator (1 operator = 1 latest data)
        from django.db.models import Max

        # Get last completed session per operator
        latest_sessions_per_operator = SavedReport.objects.values('operator').annotate(
            last_session=Max('end_time')
        ).filter(operator__isnull=False)

        operator_recent_activity = []
        for item in latest_sessions_per_operator:
            operator_id = item['operator']
            last_session_time = item['last_session']

            # Get the actual saved report
            report = SavedReport.objects.filter(
                operator_id=operator_id,
                end_time=last_session_time
            ).select_related('operator', 'machine', 'non_operator_job_type').first()

            if report:
                operator_recent_activity.append({
                    'type': 'operator_session',
                    'timestamp': report.end_time,
                    'title': f"{report.job_number}",
                    'subtitle': report.job_data.get('item_name', 'N/A'),
                    'status': report.get_hasil_display(),
                    'user': report.operator,
                    'duration': report.get_duration_display(),
                    'machine_or_type': report.machine_name if report.is_operator_job() else report.non_operator_job_type_name,
                    'icon': 'fa-cog' if report.is_operator_job() else 'fa-briefcase',
                    'color': 'cyan'
                })

        # Sort by timestamp descending
        operator_recent_activity.sort(
            key=lambda x: x['timestamp'], reverse=True)

        # ========== RECENT ACTIVITY (MAINTENANCE & GROUND TAB) ==========
        maintenance_recent_activity = []

        # Only for manager and superadmin
        if user_role in ['manager', 'superadmin']:
            try:

                # Get latest report per maintenance/ground user (1 user = 1 latest report)
                latest_reports_per_user = DailyMaintenanceReport.objects.filter(
                    reported_by__role__in=[
                        'head_maintenance', 'maintenance', 'ground']
                ).values('reported_by').annotate(
                    last_report=Max('created_at')
                )

                for item in latest_reports_per_user:
                    user_id = item['reported_by']
                    last_report_time = item['last_report']

                    # Get the actual report
                    report = DailyMaintenanceReport.objects.filter(
                        reported_by_id=user_id,
                        created_at=last_report_time
                    ).select_related('reported_by', 'machine').first()

                    if report:
                        maintenance_recent_activity.append({
                            'type': 'maintenance_report',
                            'timestamp': report.created_at,
                            'title': report.title,
                            'subtitle': report.machine.machine_name if report.machine else report.get_report_type_display(),
                            'status': f"{report.report_date.strftime('%d %b %Y')}",
                            'user': report.reported_by,
                            'report_type': report.get_report_type_display(),
                            'icon': 'fa-wrench' if report.report_type == 'machine' else 'fa-clipboard-check',
                            'color': 'amber' if report.report_type == 'machine' else 'emerald'
                        })

                # Sort by timestamp descending
                maintenance_recent_activity.sort(
                    key=lambda x: x['timestamp'], reverse=True)

            except ImportError:
                # If maintenance app not available
                pass

        # ========== RENDER TEMPLATE ==========
        context = {
            'active_sessions_count': active_sessions_count,
            'active_sessions_detail': active_sessions_detail,
            'total_pending_approvals': total_pending_approvals,
            'pending_gr_items': pending_gr_items,
            'pending_po_items': pending_po_items,
            'pending_job_req_items': pending_job_req_items,
            'pending_indirect_req_items': pending_indirect_req_items,
            'operator_recent_activity': operator_recent_activity,
            'maintenance_recent_activity': maintenance_recent_activity,
            'user_role': user_role,
        }

        html = render_to_string(
            'supervisor/components/activity_center_content.html', context, request=request)

        return JsonResponse({
            'success': True,
            'html': html,
            'active_sessions_count': active_sessions_count,
            'total_pending_approvals': total_pending_approvals,
        })

    except Exception as e:
        print(f"ERROR in api_activity_center: {str(e)}")
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


@login_required
def dashboard(request):
    """
    Clean dashboard without right Activity Center sidebar
    Activity Center is now accessible globally from base template
    """
    if not check_supervisor_access(request):
        return redirect('landing:home')

    # ========== BASIC STATS ==========
    total_drafts = BookCalculationDraft.objects.count()
    pending_drafts = BookCalculationDraft.objects.filter(
        status='draft').count()
    approved_drafts = BookCalculationDraft.objects.filter(
        status='approved').count()

    approved_jobs = BookBudget.objects.count()
    jobs_in_production = BookBudget.objects.filter(
        in_production=True,
        production_completed=False
    ).count()
    jobs_completed = BookBudget.objects.filter(
        production_completed=True).count()

    # ========== APPROVAL COUNTS (FOR STATS CARD ONLY) ==========
    user = request.user
    user_role = 'superadmin' if (
        user.is_superuser or user.role == 'superadmin') else user.role

    if user_role == 'supervisor':
        approvals = get_pending_approvals_for_supervisor(user)
        total_pending_approvals = approvals['total']
    elif user_role == 'manager':
        approvals = get_pending_approvals_for_manager(user)
        total_pending_approvals = approvals['total']
    elif user_role == 'superadmin':
        approvals = get_pending_approvals_for_superadmin(user)
        total_pending_approvals = approvals['total']
    else:
        total_pending_approvals = 0

    # ========== PRODUCTION VALUE ==========
    budget_revenue_data = BookBudget.objects.filter(
        production_completed=True,
        harga_faktur__isnull=False,
        harga_faktur__gt=0,
        oplagh__isnull=False,
        oplagh__gt=0
    ).aggregate(
        total_revenue=Sum(
            F('harga_faktur') * F('oplagh'),
            output_field=DecimalField()
        ),
        count=Count('id')
    )

    total_revenue = budget_revenue_data['total_revenue'] or Decimal('0')

    job_cost_data = Job.objects.filter(
        status='FINISH',
        actual_hpp__isnull=False,
        actual_hpp__gt=0,
        hasil__isnull=False,
        hasil__gt=0
    ).aggregate(
        total_cost=Sum(
            F('actual_hpp') * F('hasil'),
            output_field=DecimalField()
        ),
        count=Count('job_number')
    )

    total_cost = job_cost_data['total_cost'] or Decimal('0')

    if total_revenue > 0:
        total_production_value = total_revenue
    elif total_cost > 0:
        total_production_value = total_cost
    else:
        total_production_value = Decimal('0')

    # Format display
    if total_production_value >= 1_000_000_000:
        production_value_display = f"Rp {total_production_value / 1_000_000_000:.2f}B"
    elif total_production_value >= 1_000_000:
        production_value_display = f"Rp {total_production_value / 1_000_000:.2f}M"
    elif total_production_value >= 1_000:
        production_value_display = f"Rp {total_production_value / 1_000:.2f}K"
    else:
        production_value_display = f"Rp {total_production_value:,.0f}"

    # ========== JOB STATS ==========
    total_jobs_stat = Job.objects.count()
    idle_jobs = Job.objects.filter(status='IDLE').count()
    ongoing_jobs = Job.objects.filter(status='ONGOING').count()
    finished_jobs_stat = Job.objects.filter(status='FINISH').count()

    # ========== ACTIVE SESSIONS (QUICK STAT ONLY) ==========
    active_sessions_count = JobSession.objects.filter(
        end_time__isnull=True).count()

    # ========== MACHINE STATUS ==========
    machines_active = Machine.objects.filter(status='ACTIVE').count()
    machines_inactive = Machine.objects.filter(status='INACTIVE').count()
    machines_maintenance = Machine.objects.filter(status='MAINTENANCE').count()
    total_machines = machines_active + machines_inactive + machines_maintenance

    # ========== RECENT ACTIVITY (FOR TIMELINE CARD) ==========
    recent_draft_activity = BookCalculationDraft.objects.select_related(
        'created_by', 'book_type', 'book_size'
    ).order_by('-created_at')[:5]

    recent_budget_activity = BookBudget.objects.select_related(
        'created_by'
    ).order_by('-created_at')[:5]

    combined_activity = []

    for draft in recent_draft_activity:
        combined_activity.append({
            'type': 'draft',
            'timestamp': draft.created_at,
            'title': draft.book_title,
            'status': draft.get_status_display(),
            'user': draft.created_by,
            'object': draft,
            'icon': 'fa-file-signature',
            'color': 'blue' if draft.status == 'draft' else 'emerald'
        })

    for budget in recent_budget_activity:
        combined_activity.append({
            'type': 'budget',
            'timestamp': budget.created_at,
            'title': budget.product_name,
            'status': budget.get_production_status_display(),
            'user': budget.created_by,
            'object': budget,
            'icon': 'fa-folder-open',
            'color': 'orange'
        })

    combined_activity.sort(key=lambda x: x['timestamp'], reverse=True)
    recent_activity = combined_activity[:10]

    # ========== RECENT PRODUCTION JOBS ==========
    recent_jobs = Job.objects.select_related(
        'product').order_by('-created_at')[:6]

    # ========== WEEKLY PERFORMANCE ==========
    seven_days_ago = timezone.now() - timedelta(days=7)
    jobs_completed_week = Job.objects.filter(
        status='FINISH',
        completed_at__gte=seven_days_ago
    ).count()

    week_before = timezone.now() - timedelta(days=14)
    jobs_previous_week = Job.objects.filter(
        status='FINISH',
        completed_at__gte=week_before,
        completed_at__lt=seven_days_ago
    ).count()

    if jobs_previous_week > 0:
        jobs_growth = (
            (jobs_completed_week - jobs_previous_week) / jobs_previous_week) * 100
    else:
        jobs_growth = 100 if jobs_completed_week > 0 else 0

    # ========== CONTEXT ==========
    context = {
        # Basic stats
        'total_drafts': total_drafts,
        'pending_drafts': pending_drafts,
        'approved_drafts': approved_drafts,
        'approved_jobs': approved_jobs,
        'jobs_in_production': jobs_in_production,
        'jobs_completed': jobs_completed,

        # Quick counts for banner
        'active_sessions_count': active_sessions_count,
        'total_pending_approvals': total_pending_approvals,

        # Production value
        'total_production_value': total_production_value,
        'production_value_display': production_value_display,

        # Job stats
        'total_jobs': total_jobs_stat,
        'idle_jobs': idle_jobs,
        'ongoing_jobs': ongoing_jobs,
        'finished_jobs': finished_jobs_stat,

        # Machine stats
        'machines_active': machines_active,
        'machines_inactive': machines_inactive,
        'machines_maintenance': machines_maintenance,
        'total_machines': total_machines,

        # Recent data for cards
        'recent_activity': recent_activity,
        'recent_jobs': recent_jobs,

        # Performance
        'jobs_completed_week': jobs_completed_week,
        'jobs_growth': round(jobs_growth, 1),
    }

    return render(request, 'supervisor/dashboard.html', context)


# ============================================
# 2. NEW: MACHINE ACTIVITY TODAY API
# ============================================

@supervisor_required
def api_machine_activity_today(request):
    """
    API: Real-time machine activity for today
    Snapshots every 15 minutes to track ongoing work
    Returns: Accumulated working hours per machine (includes ongoing sessions)
    """
    try:
        # Get today's date range (start of day to current time)
        now = timezone.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        # Get all machines
        machines = Machine.objects.all().order_by('machine_name')

        machine_data = []

        for machine in machines:
            # Get ALL sessions for this machine today (both finished and ongoing)
            sessions = JobSession.objects.filter(
                machine=machine,
                start_time__gte=today_start,
                start_time__lte=now
            ).select_related('operator').prefetch_related('breaks')

            total_minutes = 0
            active_sessions = 0
            finished_sessions = 0

            for session in sessions:
                if session.end_time:
                    # ===== FINISHED SESSION =====
                    # Use cached duration (already excludes breaks)
                    total_minutes += session.duration_minutes
                    finished_sessions += 1
                else:
                    # ===== ONGOING SESSION =====
                    # Calculate current duration (real-time, excludes breaks)
                    ongoing_duration = session.calculate_duration()
                    total_minutes += ongoing_duration
                    active_sessions += 1

            # Convert to hours (2 decimal places)
            total_hours = round(total_minutes / 60, 2)

            machine_data.append({
                'machine_id': machine.id,
                'machine_name': machine.machine_name,
                'hours': total_hours,
                'minutes': total_minutes,
                'status': machine.status,
                'active_sessions': active_sessions,
                'finished_sessions': finished_sessions,
                'total_sessions': active_sessions + finished_sessions
            })

        # Sort by hours descending
        machine_data.sort(key=lambda x: x['hours'], reverse=True)

        return JsonResponse({
            'success': True,
            'data': machine_data,
            'snapshot_time': now.isoformat(),
            'today_start': today_start.isoformat(),
            'total_machines': len(machine_data),
            'refresh_interval': 15  # minutes
        })

    except Exception as e:
        print(f"ERROR in api_machine_activity_today: {str(e)}")
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


# ============================================
# 3. NEW: JOB SEARCH AUTOCOMPLETE API
# ============================================

@supervisor_required
def api_search_jobs(request):
    """
    API: Search jobs for autocomplete
    Returns: List of matching jobs with URLs
    """
    try:
        query = request.GET.get('q', '').strip()

        if len(query) < 2:
            return JsonResponse({'results': []})

        # Search by job_number or item_name
        jobs = Job.objects.filter(
            Q(job_number__icontains=query) |
            Q(item_name__icontains=query)
        ).select_related('product').order_by('-created_at')[:10]

        results = []
        for job in jobs:
            results.append({
                'job_number': job.job_number,
                'item_name': job.item_name,
                'product_name': job.get_product_name(),
                'status': job.status,
                'status_display': job.get_status_display(),
                'url': f"/supervisor/jobs/{job.job_number}/progress/"
            })

        return JsonResponse({
            'success': True,
            'results': results,
            'count': len(results)
        })

    except Exception as e:
        print(f"ERROR in api_search_jobs: {str(e)}")
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


@supervisor_required
def api_monthly_jobs_chart(request):
    """
    API: Monthly jobs data for bar chart
    Returns total_orders and job_counts per month for selected year

    FINAL FIX: Group by month in Python to handle Django USE_TZ=True
    """
    try:
        # Get year parameter (default: current year)
        year = request.GET.get('year')
        if year:
            year = int(year)
        else:
            year = timezone.now().year

        # Create start and end dates for the year
        # Django will handle timezone conversion automatically
        start_date = datetime(year, 1, 1)
        end_date = datetime(year, 12, 31, 23, 59, 59)

        # Get all BookBudget records in date range
        budgets = BookBudget.objects.filter(
            created_at__gte=start_date,
            created_at__lte=end_date,
            created_at__isnull=False
        ).values('id', 'created_at', 'total_order')

        print(f"[API Monthly Chart] Year: {year}")
        print(f"[API Monthly Chart] Date range: {start_date} to {end_date}")
        print(f"[API Monthly Chart] Total records found: {budgets.count()}")

        # ✅ SOLUTION: Group by month in PYTHON
        # Django automatically converts UTC → local timezone (Asia/Jakarta)
        months_labels = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                         'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
        total_orders = [0] * 12
        job_counts = [0] * 12

        # Process each record
        for budget in budgets:
            created_at = budget['created_at']

            # Extract month from datetime (Python handles this correctly)
            if created_at:
                # Django auto-converts from UTC to Asia/Jakarta timezone
                month = created_at.month  # 1-12
                month_index = month - 1   # Convert to 0-11 for array

                total_orders[month_index] += budget['total_order'] or 0
                job_counts[month_index] += 1

                print(
                    f"[API Monthly Chart] Record: created_at={created_at}, month={month} ({months_labels[month_index]}), orders={budget['total_order']}")

        # Calculate summary
        total_orders_sum = sum(total_orders)
        total_jobs_sum = sum(job_counts)

        print(
            f"[API Monthly Chart] Result - Total orders array: {total_orders}")
        print(f"[API Monthly Chart] Result - Job counts array: {job_counts}")
        print(
            f"[API Monthly Chart] Result - Summary: {total_orders_sum} orders, {total_jobs_sum} jobs")

        return JsonResponse({
            'success': True,
            'year': year,
            'months': months_labels,
            'total_orders': total_orders,
            'job_counts': job_counts,
            'summary': {
                'total_orders': total_orders_sum,
                'total_jobs': total_jobs_sum,
                'avg_orders_per_job': round(total_orders_sum / total_jobs_sum, 2) if total_jobs_sum > 0 else 0
            }
        })

    except Exception as e:
        print(f"ERROR in api_monthly_jobs_chart: {str(e)}")
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


# ============================================
# TOP 10 RANKING API (ini tetap sama)
# ============================================

@supervisor_required
def api_top_jobs_ranking(request):
    """
    API: Top 10 jobs by total value (harga_faktur * total_order)
    Filter: year (optional, default: all time)
    """
    try:
        from django.db.models import F

        # Get year parameter (optional)
        year = request.GET.get('year')

        # Base query
        query = BookBudget.objects.all()

        # Apply year filter if provided
        if year:
            year = int(year)
            start_date = datetime(year, 1, 1)
            end_date = datetime(year, 12, 31, 23, 59, 59)
            query = query.filter(
                created_at__gte=start_date,
                created_at__lte=end_date
            )

        # Calculate total value and get top 10
        rankings = query.annotate(
            total_value=F('harga_faktur') * F('total_order')
        ).values(
            'job_number',
            'product_name',
            'product_category',
            'total_order',
            'harga_faktur',
            'total_value',
            'created_at'
        ).order_by('-total_value')[:10]

        # Convert to list and format
        ranking_list = []
        for idx, item in enumerate(rankings, 1):
            ranking_list.append({
                'rank': idx,
                'job_number': item['job_number'],
                'product_name': item['product_name'],
                'product_category': item['product_category'],
                'total_order': item['total_order'],
                'harga_faktur': item['harga_faktur'],
                'total_value': item['total_value'],
                'created_at': item['created_at'].isoformat()
            })

        return JsonResponse({
            'success': True,
            'rankings': ranking_list,
            'filter_year': year,
            'total_records': len(ranking_list)
        })

    except Exception as e:
        print(f"ERROR in api_top_jobs_ranking: {str(e)}")
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


# ============================================
# TOP 10 RANKING API (ini tetap sama)
# ============================================

@supervisor_required
def api_top_jobs_ranking(request):
    """
    API: Top 10 jobs by total value (harga_faktur * total_order)
    Filter: year (optional, default: all time)
    """
    try:
        from django.db.models import F

        # Get year parameter (optional)
        year = request.GET.get('year')

        # Base query
        query = BookBudget.objects.all()

        # Apply year filter if provided
        if year:
            year = int(year)
            start_date = datetime(year, 1, 1)
            end_date = datetime(year, 12, 31, 23, 59, 59)
            query = query.filter(
                created_at__gte=start_date,
                created_at__lte=end_date
            )

        # Calculate total value and get top 10
        rankings = query.annotate(
            total_value=F('harga_faktur') * F('total_order')
        ).values(
            'job_number',
            'product_name',
            'product_category',
            'total_order',
            'harga_faktur',
            'total_value',
            'created_at'
        ).order_by('-total_value')[:10]

        # Convert to list and format
        ranking_list = []
        for idx, item in enumerate(rankings, 1):
            ranking_list.append({
                'rank': idx,
                'job_number': item['job_number'],
                'product_name': item['product_name'],
                'product_category': item['product_category'],
                'total_order': item['total_order'],
                'harga_faktur': item['harga_faktur'],
                'total_value': item['total_value'],
                'created_at': item['created_at'].isoformat()
            })

        return JsonResponse({
            'success': True,
            'rankings': ranking_list,
            'filter_year': year,
            'total_records': len(ranking_list)
        })

    except Exception as e:
        print(f"ERROR in api_top_jobs_ranking: {str(e)}")
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)

# ============================================
# 4. NEW: FINANCIAL DASHBOARD MAIN VIEW
# ============================================


@supervisor_required
def financial_dashboard(request):
    """
    Financial Dashboard - Revenue, Cost, Profit Analysis
    """
    # Get filter parameters
    month_filter = request.GET.get('month', '')
    year_filter = request.GET.get('year', '')

    # Get available years from jobs
    first_job = Job.objects.filter(
        status='FINISH').order_by('completed_at').first()
    if first_job and first_job.completed_at:
        start_year = first_job.completed_at.year
    else:
        start_year = timezone.now().year

    current_year = timezone.now().year
    available_years = list(range(start_year, current_year + 1))

    context = {
        'month_filter': month_filter,
        'year_filter': year_filter,
        'available_years': available_years,
        'current_month': timezone.now().month,
        'current_year': current_year,
    }

    return render(request, 'supervisor/financial_dashboard.html', context)


# ============================================
# 5. NEW: FINANCIAL OVERVIEW API
# ============================================

"""
FIXED: Financial Dashboard API
Handles cases where actual_hpp might be missing
"""


@supervisor_required
def api_financial_overview(request):
    """
    API: Complete financial data for charts
    Returns: Revenue, Cost, Profit by product and time period

    FIXED: Better handling of missing actual_hpp data
    """
    try:
        month_filter = request.GET.get('month', '')
        year_filter = request.GET.get('year', '')

        print(f"\n{'='*70}")
        print(f"FINANCIAL OVERVIEW API")
        print(f"{'='*70}")
        print(
            f"Filters - Month: {month_filter or 'All'}, Year: {year_filter or 'All'}")

        # ===== STRATEGY: Use BookBudget as primary source =====
        # Get all completed budgets (these have both revenue and estimated cost data)
        query = BookBudget.objects.filter(
            production_completed=True
        ).select_related('draft_calculation')

        # Apply date filters on BookBudget.production_completed_at
        if year_filter:
            query = query.filter(
                production_completed_at__year=int(year_filter))
        if month_filter:
            query = query.filter(
                production_completed_at__month=int(month_filter))

        completed_budgets = query.order_by('-production_completed_at')

        print(f"Completed Budgets Found: {completed_budgets.count()}")

        # Calculate profit for each job
        job_profits = []
        total_revenue = Decimal('0')
        total_cost = Decimal('0')
        total_profit = Decimal('0')

        jobs_processed = 0
        jobs_skipped_no_job = 0
        jobs_skipped_no_hpp = 0
        jobs_with_actual_hpp = 0
        jobs_with_estimated_hpp = 0

        for budget in completed_budgets:
            try:
                # Calculate REVENUE (always available from budget)
                revenue = Decimal(str(budget.harga_faktur)) * \
                    Decimal(str(budget.oplagh))

                # Try to get ACTUAL COST from Job model
                try:
                    job = Job.objects.get(job_number=budget.job_number)

                    # Check if actual_hpp is available
                    if job.actual_hpp and job.hasil:
                        # Use ACTUAL cost (from Finance COGM calculation)
                        cost = job.actual_hpp * Decimal(str(job.hasil))
                        cost_type = 'actual'
                        jobs_with_actual_hpp += 1
                    else:
                        # Fallback to ESTIMATED cost (from budget)
                        cost = Decimal(str(budget.hpp))
                        cost_type = 'estimated'
                        jobs_with_estimated_hpp += 1
                        jobs_skipped_no_hpp += 1

                    # Calculate profit
                    profit = revenue - cost
                    margin = (profit / revenue *
                              100) if revenue > 0 else Decimal('0')

                    job_profits.append({
                        'job_number': budget.job_number,
                        'item_name': budget.product_name,
                        'product_name': budget.product_name,
                        'revenue': float(revenue),
                        'cost': float(cost),
                        'profit': float(profit),
                        'margin': float(margin),
                        'cost_type': cost_type,  # 'actual' or 'estimated'
                        'completed_at': budget.production_completed_at.isoformat() if budget.production_completed_at else None
                    })

                    total_revenue += revenue
                    total_cost += cost
                    total_profit += profit
                    jobs_processed += 1

                except Job.DoesNotExist:
                    # Job not found in production system
                    # Use ESTIMATED cost from budget
                    cost = Decimal(str(budget.hpp))
                    profit = revenue - cost
                    margin = (profit / revenue *
                              100) if revenue > 0 else Decimal('0')

                    job_profits.append({
                        'job_number': budget.job_number,
                        'item_name': budget.product_name,
                        'product_name': budget.product_name,
                        'revenue': float(revenue),
                        'cost': float(cost),
                        'profit': float(profit),
                        'margin': float(margin),
                        'cost_type': 'estimated',
                        'completed_at': budget.production_completed_at.isoformat() if budget.production_completed_at else None
                    })

                    total_revenue += revenue
                    total_cost += cost
                    total_profit += profit
                    jobs_processed += 1
                    jobs_skipped_no_job += 1

            except Exception as e:
                print(f"ERROR processing budget {budget.job_number}: {str(e)}")
                continue

        # Sort by profit descending
        job_profits.sort(key=lambda x: x['profit'], reverse=True)

        # Top 10 products
        top_10_products = job_profits[:10]

        # Monthly trend (if showing all time or specific year)
        monthly_trend = []
        if not month_filter:  # Only show monthly trend if not filtering by specific month
            if job_profits:
                # Group by month
                from collections import defaultdict
                monthly_data = defaultdict(
                    lambda: {'revenue': 0, 'cost': 0, 'profit': 0})

                for job_profit in job_profits:
                    if job_profit['completed_at']:
                        date = datetime.fromisoformat(
                            job_profit['completed_at'])
                        month_key = date.strftime('%Y-%m')
                        monthly_data[month_key]['revenue'] += job_profit['revenue']
                        monthly_data[month_key]['cost'] += job_profit['cost']
                        monthly_data[month_key]['profit'] += job_profit['profit']

                # Sort by month
                for month_key in sorted(monthly_data.keys()):
                    monthly_trend.append({
                        'month': month_key,
                        'revenue': monthly_data[month_key]['revenue'],
                        'cost': monthly_data[month_key]['cost'],
                        'profit': monthly_data[month_key]['profit']
                    })

        # Calculate summary stats
        avg_margin = (total_profit / total_revenue *
                      100) if total_revenue > 0 else 0
        profit_count = len([j for j in job_profits if j['profit'] > 0])
        loss_count = len([j for j in job_profits if j['profit'] < 0])

        # Debug summary
        print(f"\nProcessing Summary:")
        print(f"  Total Budgets Processed: {jobs_processed}")
        print(f"  - With Actual HPP: {jobs_with_actual_hpp}")
        print(f"  - With Estimated HPP: {jobs_with_estimated_hpp}")
        print(f"  Skipped (No Job): {jobs_skipped_no_job}")
        print(f"  Skipped (No HPP in Job): {jobs_skipped_no_hpp}")
        print(f"\nFinancial Summary:")
        print(f"  Total Revenue: Rp {total_revenue:,.2f}")
        print(f"  Total Cost: Rp {total_cost:,.2f}")
        print(f"  Total Profit: Rp {total_profit:,.2f}")
        print(f"  Avg Margin: {avg_margin:.2f}%")
        print(f"  Jobs with Profit: {profit_count}")
        print(f"  Jobs with Loss: {loss_count}")
        print(f"{'='*70}\n")

        return JsonResponse({
            'success': True,
            'summary': {
                'total_revenue': float(total_revenue),
                'total_cost': float(total_cost),
                'total_profit': float(total_profit),
                'avg_margin': float(avg_margin),
                'profit_count': profit_count,
                'loss_count': loss_count,
                'total_jobs': len(job_profits),
                # Additional metadata
                'jobs_with_actual_cost': jobs_with_actual_hpp,
                'jobs_with_estimated_cost': jobs_with_estimated_hpp,
            },
            'top_10_products': top_10_products,
            'monthly_trend': monthly_trend,
            'all_jobs': job_profits  # For detailed table
        })

    except Exception as e:
        print(f"ERROR in api_financial_overview: {str(e)}")
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': str(e),
            'traceback': traceback.format_exc()
        }, status=500)

# manutrack/apps/supervisor/views.py


def calculate_qc_totals(qc_reports):
    """Calculate total hasil from QC reports"""
    if not qc_reports:
        return {
            'has_data': False,
            'total_value': Decimal('0'),
            'unit': '',
            'count': 0,
            'breakdown': [],
            'formatted_total': '0'
        }

    total_value = Decimal('0')
    unit_name = ''
    breakdown = []

    for qc in qc_reports:
        qc_value = Decimal(str(qc.get_total_hasil_value()))
        qc_unit = qc.result_unit or 'pcs'

        total_value += qc_value

        if not unit_name and qc_unit:
            unit_name = qc_unit

        if qc.result_type == 'pel':
            pel_items = qc.result_detail.get('pel_items', [])
            pel_count = len(pel_items)
            formatted = f"{int(qc_value)} {qc_unit} ({pel_count} pel)"
        else:
            if qc_value % 1 == 0:
                formatted = f"{int(qc_value)} {qc_unit}"
            else:
                formatted = f"{qc_value:.2f} {qc_unit}"

        breakdown.append({
            'report_id': qc.id,
            'operator_name': qc.operator_name,
            'end_time': qc.end_time,
            'value': qc_value,
            'unit': qc_unit,
            'type': qc.result_type or 'unknown',
            'formatted': formatted,
            'durasi': qc.durasi
        })

    if total_value % 1 == 0:
        formatted_total = f"{int(total_value)} {unit_name}"
    else:
        formatted_total = f"{total_value:.2f} {unit_name}"

    return {
        'has_data': total_value > 0,
        'total_value': total_value,
        'unit': unit_name or 'pcs',
        'count': len(breakdown),
        'breakdown': breakdown,
        'formatted_total': formatted_total
    }


def _calculate_step_output(reports_for_step):
    """Calculate output summary for a workflow step"""
    if not reports_for_step:
        return {
            'has_data': False,
            'type': None,
            'formatted': 'No output data',
            'report_count': 0
        }

    # Get result type from first report
    first_report = reports_for_step[0]
    result_type = first_report.result_type

    if result_type == 'pel':
        # Sum all pel values
        total_sheets = Decimal('0')
        total_pel_count = 0
        for report in reports_for_step:
            total_sheets += Decimal(str(report.get_total_hasil_value()))
            if report.result_detail:
                pel_items = report.result_detail.get('pel_items', [])
                total_pel_count += len(pel_items)

        return {
            'has_data': True,
            'type': 'pel',
            'formatted': f"{int(total_sheets)} lembar",
            'pel_count': total_pel_count,
            'pel_details': f"{total_pel_count} pel",
            'report_count': len(reports_for_step)
        }

    elif result_type in ['unit', 'box', 'material', 'meter']:
        # Sum numeric values
        total = Decimal('0')
        unit = first_report.result_unit or 'pcs'
        for report in reports_for_step:
            total += Decimal(str(report.get_total_hasil_value()))

        if total % 1 == 0:
            formatted = f"{int(total)} {unit}"
        else:
            formatted = f"{total:.2f} {unit}"

        return {
            'has_data': True,
            'type': result_type,
            'formatted': formatted,
            'report_count': len(reports_for_step)
        }

    else:
        return {
            'has_data': False,
            'type': result_type,
            'formatted': 'Unknown type',
            'report_count': len(reports_for_step)
        }


# ==================== JOBS LIST VIEW ====================

@login_required
def jobs_list(request):
    """List all production jobs with filters - Supervisor View Only"""
    if not check_supervisor_access(request):
        return redirect('landing:home')

    # Get all jobs
    jobs = Job.objects.select_related('product').all()

    # Filter by product
    product_filter = request.GET.get('product', '')
    if product_filter:
        try:
            jobs = jobs.filter(product_id=int(product_filter))
        except (ValueError, TypeError):
            pass

    # Filter by status
    status_filter = request.GET.get('status', '')
    if status_filter:
        jobs = jobs.filter(status=status_filter)

    # Filter by period type
    period_filter = request.GET.get('period', '')
    if period_filter:
        jobs = jobs.filter(period_type=period_filter)

    # Search by job number or item name
    search_query = request.GET.get('search', '')
    if search_query:
        jobs = jobs.filter(
            Q(job_number__icontains=search_query) |
            Q(item_name__icontains=search_query) |
            Q(product_name_snapshot__icontains=search_query)
        )

    # Calculate progress for each job
    jobs_with_progress = []
    for job in jobs:
        workflow = None
        progress_percentage = 0
        completed_steps = 0
        total_steps = 0

        if job.product:
            workflow = ProductWorkflow.objects.filter(
                product=job.product,
                is_active=True
            ).first()

        if workflow:
            progress_data = workflow.calculate_job_progress(job.job_number)
            total_steps = progress_data.get('total_steps', 0)
            completed_steps = len(progress_data.get('completed_steps', []))

            if total_steps > 0:
                progress_percentage = round(
                    (completed_steps / total_steps) * 100, 1)

        jobs_with_progress.append({
            'job': job,
            'workflow': workflow,
            'has_workflow': workflow is not None,
            'progress_percentage': progress_percentage,
            'completed_steps': completed_steps,
            'total_steps': total_steps,
        })

    # Get filter options
    products = Product.objects.all()

    # Calculate stats
    idle_count = jobs.filter(status='IDLE').count()
    ongoing_count = jobs.filter(status='ONGOING').count()
    finish_count = jobs.filter(status='FINISH').count()

    context = {
        'jobs_with_progress': jobs_with_progress,
        'products': products,
        'search_query': search_query,
        'status_filter': status_filter,
        'period_filter': period_filter,
        'product_filter': product_filter,
        'idle_count': idle_count,
        'ongoing_count': ongoing_count,
        'finish_count': finish_count,
        'total_jobs': jobs.count(),
    }

    return render(request, 'supervisor/jobs_list.html', context)


# ==================== JOB PROGRESS DETAIL VIEW ====================

@login_required
def job_progress_detail(request, job_number):
    """View job progress detail - Supervisor Read Only"""
    if not check_supervisor_access(request):
        return redirect('landing:home')

    job = get_object_or_404(Job, job_number=job_number)

    # Get active workflow
    workflow = None
    if job.product:
        workflow = ProductWorkflow.objects.filter(
            product=job.product,
            is_active=True
        ).prefetch_related(
            'steps__machines',
            'steps__non_operator_job_types'
        ).first()

    # Calculate progress
    progress_data = None
    remaining_steps = 0
    total_duration_display = "0m"
    workflow_steps_with_status = []

    if workflow:
        progress_data = workflow.calculate_job_progress(job_number)

        remaining_steps = progress_data['total_steps'] - \
            len(progress_data['completed_steps'])

        # Calculate total duration
        total_duration_minutes = 0
        for step in progress_data['completed_steps']:
            total_duration_minutes += step.get('duration_minutes', 0)

        hours = total_duration_minutes // 60
        minutes = total_duration_minutes % 60
        if hours > 0:
            total_duration_display = f"{hours}h {minutes}m"
        else:
            total_duration_display = f"{minutes}m"

        # Get all reports for output calculation
        all_reports = SavedReport.objects.filter(
            job_number=job_number
        ).select_related('machine', 'non_operator_job_type', 'operator').order_by('end_time')

        # Add output data to each completed step
        for step_data in progress_data['completed_steps']:
            step = step_data['step']

            reports_for_step = []
            if step.is_operator_step():
                machine_ids = list(step.machines.values_list('id', flat=True))
                reports_for_step = [
                    r for r in all_reports if r.machine_id in machine_ids]
            elif step.is_non_operator_step():
                job_type_ids = list(
                    step.non_operator_job_types.values_list('id', flat=True))
                reports_for_step = [
                    r for r in all_reports if r.non_operator_job_type_id in job_type_ids]

            output_summary = _calculate_step_output(reports_for_step)
            step_data['output'] = output_summary

        # Add duration display to completed steps
        for step in progress_data['completed_steps']:
            duration_mins = step.get('duration_minutes', 0)
            step_hours = duration_mins // 60
            step_minutes = duration_mins % 60
            if step_hours > 0:
                step['duration_display'] = f"{step_hours}h {step_minutes}m"
            else:
                step['duration_display'] = f"{step_minutes}m"

        # ===== NEW: Prepare workflow steps with status for visualization =====
        completed_step_numbers = {s['step_number']
                                  for s in progress_data['completed_steps']}
        current_step_number = progress_data.get('current_step_number')
        is_job_completed = progress_data.get('is_completed', False)

        # Define color palette for steps (will cycle through these colors)
        color_palette = [
            {'bg': 'bg-emerald-500', 'border': 'border-emerald-500',
                'text': 'text-emerald-400', 'light': 'bg-emerald-500/10'},
            {'bg': 'bg-blue-500', 'border': 'border-blue-500',
                'text': 'text-blue-400', 'light': 'bg-blue-500/10'},
            {'bg': 'bg-cyan-500', 'border': 'border-cyan-500',
                'text': 'text-cyan-400', 'light': 'bg-cyan-500/10'},
            {'bg': 'bg-sky-500', 'border': 'border-sky-500',
                'text': 'text-sky-400', 'light': 'bg-sky-500/10'},
            {'bg': 'bg-violet-500', 'border': 'border-violet-500',
                'text': 'text-violet-400', 'light': 'bg-violet-500/10'},
            {'bg': 'bg-purple-500', 'border': 'border-purple-500',
                'text': 'text-purple-400', 'light': 'bg-purple-500/10'},
            {'bg': 'bg-fuchsia-500', 'border': 'border-fuchsia-500',
                'text': 'text-fuchsia-400', 'light': 'bg-fuchsia-500/10'},
            {'bg': 'bg-pink-500', 'border': 'border-pink-500',
                'text': 'text-pink-400', 'light': 'bg-pink-500/10'},
        ]

        for idx, step in enumerate(workflow.steps.all().order_by('step_number')):
            step_number = step.step_number
            colors = color_palette[idx % len(color_palette)]

            # Determine status - FIXED LOGIC HERE
            if step_number in completed_step_numbers:
                status = 'completed'
                status_icon = 'fa-check-circle'
                status_label = 'Completed'
            elif step_number == current_step_number and not is_job_completed:
                # Only show as in_progress if job is not completed
                status = 'in_progress'
                status_icon = 'fa-spinner fa-pulse'
                status_label = 'In Progress'
            else:
                status = 'pending'
                status_icon = 'fa-circle'
                status_label = 'Pending'

            # Get completed data if exists
            completed_data = None
            for comp_step in progress_data['completed_steps']:
                if comp_step['step_number'] == step_number:
                    completed_data = comp_step
                    break

            workflow_steps_with_status.append({
                'step': step,
                'step_number': step_number,
                'status': status,
                'status_icon': status_icon,
                'status_label': status_label,
                'colors': colors,
                'completed_data': completed_data,
                'is_operator': step.is_operator_step(),
                'is_last': step_number == progress_data['total_steps']
            })

    # QC Reports Reference
    qc_reports = SavedReport.objects.filter(
        job_number=job_number,
        non_operator_job_type__job_type_name__icontains='QC'
    ).select_related(
        'non_operator_job_type',
        'operator'
    ).order_by('-end_time')[:10]

    qc_summary = calculate_qc_totals(qc_reports)

    context = {
        'job': job,
        'workflow': workflow,
        'progress_data': progress_data,
        'remaining_steps': remaining_steps,
        'total_duration_display': total_duration_display,
        'qc_reports': qc_reports,
        'qc_summary': qc_summary,
        'workflow_steps_with_status': workflow_steps_with_status,  # NEW
    }

    return render(request, 'supervisor/job_progress_detail.html', context)


# ==================== LIVE MONITOR VIEW ====================

@login_required
def live_monitor(request):
    """Live monitoring dashboard for active machines and operators - OPTIMIZED"""
    if not check_supervisor_access(request):
        return redirect('landing:home')

    # Optimized: Use only() to limit fields fetched
    machines_active = Machine.objects.filter(
        status='ACTIVE'
    ).only(
        'id', 'machine_name', 'status', 'cctv_enabled'
    ).order_by('machine_name')

    machines_inactive = Machine.objects.filter(
        status='INACTIVE'
    ).only(
        'id', 'machine_name', 'status'
    ).order_by('machine_name')

    machines_maintenance = Machine.objects.filter(
        status='MAINTENANCE'
    ).only(
        'id', 'machine_name', 'status'
    ).order_by('machine_name')

    # Optimized: Get active sessions with select_related and prefetch_related
    from django.db.models import Prefetch

    active_sessions = JobSession.objects.filter(
        end_time__isnull=True
    ).select_related(
        'job',
        'operator',
        'machine',
        'non_operator_job_type'
    ).prefetch_related(
        Prefetch(
            'assistants',
            queryset=JobSessionAssistant.objects.select_related('assistant')
        )
    ).only(
        # Limit fields to reduce data transfer
        'id', 'start_time', 'machine_id', 'non_operator_job_type_id',
        'job__job_number', 'job__item_name',
        'operator__full_name',
        'machine__machine_name',
        'non_operator_job_type__job_type_name'
    ).order_by('-start_time')[:50]  # Limit to 50 most recent

    # Build machine session data - OPTIMIZED
    machine_sessions = {}
    for session in active_sessions:
        if session.machine_id:
            if session.machine_id not in machine_sessions:
                machine_sessions[session.machine_id] = {
                    'machine': session.machine,
                    'sessions': []
                }
            machine_sessions[session.machine_id]['sessions'].append(session)

    context = {
        'machines_active': machines_active,
        'machines_inactive': machines_inactive,
        'machines_maintenance': machines_maintenance,
        'machine_sessions': machine_sessions,
        'active_sessions': active_sessions,
        'total_active': machines_active.count(),
        'total_inactive': machines_inactive.count(),
        'total_maintenance': machines_maintenance.count(),
    }

    return render(request, 'supervisor/live_monitor.html', context)

# ============================================
# PRODUCT SIZE MANAGER (NEW - Multi Product)
# ============================================


@supervisor_required
def product_size_manager(request):
    """
    Unified Product Size Manager - SHOWS ALL (Active & Inactive)
    """
    # Get models (tetap hanya yang active untuk dropdown create)
    book_calculation_models = BookSizeCalculationModel.objects.filter(
        product_category='book', is_active=True
    )
    brochure_calculation_models = BookSizeCalculationModel.objects.filter(
        product_category='brochure', is_active=True
    )

    # --- UPDATE: HAPUS filter is_active=True agar semua tampil ---
    book_sizes = BookSize.objects.filter(
        product_category='book'
        # Urutkan active dulu
    ).select_related('calculation_model').order_by('-is_active', 'size_code')

    brochure_sizes = BookSize.objects.filter(
        product_category='brochure'
    ).select_related('calculation_model').order_by('-is_active', 'size_code')
    # ------------------------------------------------------------

    # Prepare JSON (sama seperti sebelumnya)
    book_models_json = json.dumps([
        {'id': model.id, 'name': model.name,
            'divisor': float(model.signature_divisor)}
        for model in book_calculation_models
    ])

    brochure_models_json = json.dumps([
        {'id': model.id, 'name': model.name,
            'plano_size': f"{model.plano_width}×{model.plano_height}cm"}
        for model in brochure_calculation_models
    ])

    context = {
        'book_calculation_models': book_calculation_models,
        'brochure_calculation_models': brochure_calculation_models,
        'book_sizes': book_sizes,
        'brochure_sizes': brochure_sizes,
        'book_models_json': book_models_json,
        'brochure_models_json': brochure_models_json,
    }

    return render(request, 'supervisor/product_size_manager.html', context)


@supervisor_required
def product_size_create(request):
    if request.method == 'POST':
        try:
            category = request.POST.get('category', 'book')
            size_code = request.POST.get('size_code')
            width = request.POST.get('width')
            height = request.POST.get('height')
            calculation_model_id = request.POST.get('calculation_model_id')
            description = request.POST.get('description', '')

            if not all([size_code, width, height, calculation_model_id]):
                messages.error(request, "Semua field wajib diisi.")
                return redirect('supervisor:product_size_manager')

            # --- UPDATE: Cek status inactive ---
            existing_size = BookSize.objects.filter(
                product_category=category, size_code=size_code).first()
            if existing_size:
                if not existing_size.is_active:
                    messages.warning(
                        request,
                        f"Ukuran {size_code} sudah ada tetapi NON-AKTIF. Silakan aktifkan kembali tombol toggle di tabel."
                    )
                else:
                    messages.error(
                        request,
                        f"Ukuran {size_code} untuk kategori {category} sudah terdaftar dan aktif."
                    )
                return redirect('supervisor:product_size_manager')
            # -----------------------------------

            calculation_model = get_object_or_404(
                BookSizeCalculationModel, id=calculation_model_id)

            BookSize.objects.create(
                product_category=category,
                size_code=size_code,
                width=Decimal(width),
                height=Decimal(height),
                calculation_model=calculation_model,
                description=description,
                created_by=request.user,
                is_active=True  # Default active
            )

            messages.success(
                request, f"✓ {category.capitalize()} size {size_code} berhasil ditambahkan.")
            return redirect('supervisor:product_size_manager')

        except Exception as e:
            messages.error(request, f"Error: {str(e)}")
            return redirect('supervisor:product_size_manager')


@supervisor_required
def product_size_detail_api(request, pk):
    """API endpoint to get product size details (for edit modal)"""
    try:
        size = get_object_or_404(BookSize, pk=pk)

        data = {
            'id': size.id,
            'category': size.product_category,
            'size_code': size.size_code,
            'width': float(size.width),
            'height': float(size.height),
            'calculation_model_id': size.calculation_model.id,
            'description': size.description,
        }

        # WRAP DALAM 'success' dan 'size'
        return JsonResponse({'success': True, 'size': data})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@supervisor_required
def product_size_update(request, pk):
    """Update existing product size"""
    product_size = get_object_or_404(BookSize, pk=pk)

    if request.method == 'POST':
        try:
            product_size.size_code = request.POST.get('size_code')
            product_size.width = Decimal(request.POST.get('width'))
            product_size.height = Decimal(request.POST.get('height'))
            product_size.calculation_model_id = request.POST.get(
                'calculation_model_id')
            product_size.description = request.POST.get('description', '')
            product_size.save()

            messages.success(
                request,
                f"✓ {product_size.product_category.capitalize()} size {product_size.size_code} berhasil diupdate."
            )
            return redirect('supervisor:product_size_manager')

        except Exception as e:
            messages.error(request, f"Error: {str(e)}")
            return redirect('supervisor:product_size_manager')


@supervisor_required
@require_POST
def product_size_toggle_status(request, pk):
    """Toggle active/inactive status instead of delete"""
    product_size = get_object_or_404(BookSize, pk=pk)

    # Toggle logic
    product_size.is_active = not product_size.is_active
    product_size.save()

    status_msg = "diaktifkan" if product_size.is_active else "dinonaktifkan"

    messages.success(
        request,
        f"✓ Status {product_size.product_category.capitalize()} size {product_size.size_code} berhasil {status_msg}."
    )
    return redirect('supervisor:product_size_manager')


# ============================================
# MATERIAL LINKS MANAGEMENT
# ============================================

@supervisor_required
def material_links_list(request):
    """List and manage material links separated by Product Type"""

    # 1. Base Query untuk optimasi database (Eager Loading)
    base_qs = MaterialCategory.objects.filter(is_active=True).prefetch_related(
        Prefetch(
            'material_links',
            queryset=MaterialLink.objects.filter(
                is_active=True).select_related('warehouse_item')
        )
    ).order_by('sort_order', 'display_name')

    # 2. Filter Kategori Buku
    # Logic: Field applicable_to mengandung kata 'book' ATAU bernilai 'all'
    book_categories = base_qs.filter(
        Q(applicable_to__icontains='book') |
        Q(applicable_to='all')
    ).distinct()

    # 3. Filter Kategori Brochure
    # Logic: Field applicable_to mengandung kata 'brochure' ATAU bernilai 'all'
    brochure_categories = base_qs.filter(
        Q(applicable_to__icontains='brochure') |
        Q(applicable_to='all')
    ).distinct()

    # 4. Gabungkan semua kategori unik untuk merender Panel Kanan (agar tidak error jika ID duplikat)
    all_unique_categories = (
        book_categories | brochure_categories).distinct().order_by('sort_order')

    # 5. Ambil item gudang untuk modal popup
    warehouse_items = Item.objects.filter(
        is_active=True).select_related('category')

    context = {
        'book_categories': book_categories,
        'brochure_categories': brochure_categories,
        'all_categories': all_unique_categories,  # Untuk loop panel detail
        'warehouse_items': warehouse_items,
    }
    return render(request, 'supervisor/material_links_list.html', context)


# REPLACE material_link_create view in supervisor/views.py dengan ini:

@supervisor_required
@require_http_methods(["POST"])
def material_link_create(request):
    """
    Membuat link material baru untuk MULTIPLE items sekaligus
    """
    try:
        category_id = request.POST.get('category_id')
        warehouse_item_skus = request.POST.getlist(
            'warehouse_item_skus')  # Get list of SKUs
        set_first_as_default = request.POST.get('set_first_as_default') == 'on'

        if not warehouse_item_skus:
            messages.error(
                request, "Pilih minimal satu warehouse item untuk di-link.")
            return redirect('supervisor:material_links_list')

        category = get_object_or_404(MaterialCategory, id=category_id)

        linked_count = 0
        activated_count = 0
        skipped_count = 0
        first_item = True

        with transaction.atomic():
            # If setting first as default, unset all current defaults
            if set_first_as_default:
                MaterialLink.objects.filter(
                    category=category,
                    is_active=True
                ).update(is_default=False)

            for sku in warehouse_item_skus:
                warehouse_item = get_object_or_404(Item, sku=sku)

                # Check if link already exists (active or inactive)
                existing_link = MaterialLink.objects.filter(
                    category=category,
                    warehouse_item=warehouse_item
                ).first()

                if existing_link:
                    if existing_link.is_active:
                        # Already active, skip
                        skipped_count += 1
                        continue
                    else:
                        # Reactivate inactive link
                        existing_link.is_active = True
                        if set_first_as_default and first_item:
                            existing_link.is_default = True
                            first_item = False
                        existing_link.save()
                        activated_count += 1
                else:
                    # Create new link
                    is_default = set_first_as_default and first_item
                    MaterialLink.objects.create(
                        category=category,
                        warehouse_item=warehouse_item,
                        is_default=is_default,
                        created_by=request.user
                    )
                    linked_count += 1
                    if is_default:
                        first_item = False

        # Build success message
        messages_parts = []
        if linked_count > 0:
            messages_parts.append(f"{linked_count} item(s) berhasil di-link")
        if activated_count > 0:
            messages_parts.append(
                f"{activated_count} item(s) diaktifkan kembali")
        if skipped_count > 0:
            messages_parts.append(
                f"{skipped_count} item(s) sudah aktif (dilewati)")

        if messages_parts:
            messages.success(
                request, f"✓ {', '.join(messages_parts)} ke {category.display_name}.")
        else:
            messages.info(request, "Tidak ada perubahan dilakukan.")

        return redirect('supervisor:material_links_list')

    except Exception as e:
        messages.error(request, f"Error: {str(e)}")
        return redirect('supervisor:material_links_list')


@supervisor_required
@require_http_methods(["POST"])
def material_link_delete(request, pk):
    """Delete material link"""
    link = get_object_or_404(MaterialLink, pk=pk)
    link.is_active = False
    link.save()
    messages.success(request, "Material link berhasil dihapus.")
    return redirect('supervisor:material_links_list')


@supervisor_required
@require_http_methods(["POST"])
def material_link_set_default(request, pk):
    """Set material as default for category"""
    link = get_object_or_404(MaterialLink, pk=pk)

    # Unset other defaults in same category
    MaterialLink.objects.filter(
        category=link.category,
        is_active=True
    ).update(is_default=False)

    # Set this as default
    link.is_default = True
    link.save()

    messages.success(
        request, f"{link.warehouse_item.name} set sebagai default untuk {link.category.display_name}.")
    return redirect('supervisor:material_links_list')


# ============================================
# PRICE CALCULATOR
# ============================================

def _calculate_material_quantity(material_type, product_category, **kwargs):
    """
    UPDATED: Universal material calculator using helper
    """
    return calculate_material_quantity(product_category, material_type, **kwargs)


@supervisor_required
def price_calculator(request):
    """Dynamic Price Calculator - Multi-Product Support"""
    product_category = request.GET.get('category', 'book')

    # Filter by product category
    product_sizes = BookSize.objects.filter(
        product_category=product_category,
        is_active=True
    ).select_related('calculation_model')

    product_types = BookType.objects.filter(
        product_category=product_category,
        is_active=True
    )

    product_sizes_json = json.dumps([
        {
            'id': size.id,
            'code': size.size_code,
            'display': f"{size.size_code} - {size.width}×{size.height}cm",
            'sig_divisor': float(size.calculation_model.signature_divisor) if product_category == 'book' else None,
            'cover_divisor': float(size.calculation_model.cover_divisor) if product_category == 'book' else None,
            'endsheet_divisor': float(size.calculation_model.endsheet_divisor) if product_category == 'book' else None,
            'plano_width': float(size.calculation_model.plano_width) if product_category == 'brochure' and size.calculation_model.plano_width else None,
            'plano_height': float(size.calculation_model.plano_height) if product_category == 'brochure' and size.calculation_model.plano_height else None,
        }
        for size in product_sizes
    ])

    product_types_json = json.dumps([
        {
            'id': ptype.id,
            'code': ptype.type_code,
            'display': ptype.display_name,
            'labor_percent': float(ptype.default_labor_percent),
            'aplaid_percent': float(ptype.default_aplaid_percent),
        }
        for ptype in product_types
    ])

    # Get material categories with links
    material_categories = MaterialCategory.objects.filter(
        is_active=True
    ).prefetch_related(
        Prefetch(
            'material_links',
            queryset=MaterialLink.objects.filter(
                is_active=True).select_related('warehouse_item')
        )
    )

    # Filter materials by product category
    filtered_materials = [
        cat for cat in material_categories
        if cat.is_applicable_for(product_category)
    ]

    # Prepare material categories data
    material_categories_data = []
    for category in filtered_materials:
        links_data = []
        default_link_id = None

        for link in category.material_links.all():
            # **TAMBAHAN: Ambil stok terkini**
            current_stock = link.warehouse_item.get_current_stock()

            link_data = {
                'id': link.id,
                'name': link.warehouse_item.name,
                'sku': link.warehouse_item.sku,
                'price': float(link.get_current_price()),
                'unit': link.warehouse_item.uom_usage,
                'current_stock': float(current_stock),  # **TAMBAHAN**
                'display': f"{link.warehouse_item.name} - Rp {link.get_current_price():,.0f}/{link.warehouse_item.uom_usage}"
            }
            links_data.append(link_data)

            if link.is_default:
                default_link_id = link.id

        material_categories_data.append({
            'code': category.category_code,
            'name': category.display_name,
            'links': links_data,
            'default_link': default_link_id
        })

    context = {
        'product_category': product_category,
        'product_sizes': product_sizes,
        'product_types': product_types,
        'product_sizes_json': product_sizes_json,
        'product_types_json': product_types_json,
        'material_categories': filtered_materials,
        'material_categories_json': json.dumps(material_categories_data),
    }

    return render(request, 'supervisor/price_calculator.html', context)


@supervisor_required
@require_http_methods(["POST"])
def calculate_price(request):
    """Calculate price - Multi-product support FIXED"""
    try:
        # Parse form data
        product_category = request.POST.get('product_category', 'book')
        product_name = request.POST.get('product_name')
        product_size_id = request.POST.get('product_size')
        product_type_id = request.POST.get('product_type')
        color_option = request.POST.get('color_option') == 'yes'
        total_order = int(request.POST.get('total_order'))
        oplagh = int(request.POST.get('oplagh'))

        # Get product size and type
        product_size = get_object_or_404(BookSize, id=product_size_id)
        product_type = get_object_or_404(BookType, id=product_type_id)

        # Initialize variables
        total_pages = None
        signature_count = None
        paper_data = None

        # === CALCULATE BASED ON PRODUCT CATEGORY ===

        if product_category == 'book':
            # BOOK LOGIC
            total_pages = int(request.POST.get('total_pages'))

            quantities = product_size.calculation_model.calculate_quantities(
                total_pages, oplagh, product_type.type_code
            )
            signature_count = quantities['signature']

        elif product_category == 'brochure':
            # BROCHURE LOGIC
            # Calculate plano capacity and paper
            paper_data = product_size.calculation_model.calculate_brochure_quantities(
                width=product_size.width,
                height=product_size.height,
                quantity=oplagh,
                fold_type=product_type.type_code
            )

            if not paper_data:
                messages.error(request, "Invalid brochure calculation model")
                return redirect('supervisor:price_calculator')

        else:
            messages.error(
                request, f"Product category '{product_category}' not supported yet")
            return redirect('supervisor:price_calculator')

        # Get required materials
        required_materials = BookTypeRequiredMaterial.objects.filter(
            book_type=product_type
        ).select_related('material_category')

        # Calculate materials
        calculated_materials = []
        total_material_cost = Decimal('0.00')

        for req_material in required_materials:
            category_code = req_material.material_category.category_code

            # Check if skipped
            skip_field = f'skip_{category_code}'
            if request.POST.get(skip_field) == 'on':
                continue

            # Get selected material
            material_link_id = request.POST.get(f'material_{category_code}')
            if not material_link_id:
                continue

            material_link = get_object_or_404(
                MaterialLink, id=material_link_id)

            # Calculate quantity using helper
            if product_category == 'book':
                quantity = calculate_material_quantity(
                    'book',
                    category_code,
                    oplagh=oplagh,
                    total_pages=total_pages,
                    signature_count=signature_count,
                    color_option=color_option,
                    book_type_code=product_type.type_code,
                    quantities=quantities
                )
            elif product_category == 'brochure':
                quantity = calculate_material_quantity(
                    'brochure',
                    category_code,
                    quantity=oplagh,
                    color_option=color_option,
                    brochure_type_code=product_type.type_code,
                    paper_data=paper_data
                )
            else:
                quantity = Decimal('0.00')

            price = material_link.get_current_price()
            subtotal = quantity * price

            calculated_materials.append({
                'category': req_material.material_category,
                'link': material_link,
                'quantity': quantity,
                'price': price,
                'subtotal': subtotal
            })

            total_material_cost += subtotal

        # === REST OF CALCULATION (SAME FOR ALL) ===

        # Get cost config
        labor_percent = Decimal(request.POST.get(
            'labor_percent', product_type.default_labor_percent))
        aplaid_percent = Decimal(request.POST.get(
            'aplaid_percent', product_type.default_aplaid_percent))

        # Editorial cost calculation
        if product_category == 'book' and total_pages:
            editorial_cost = Decimal(request.POST.get(
                'editorial_cost', str(total_pages * 100000)))
        else:
            editorial_cost = Decimal(request.POST.get('editorial_cost', '0'))

        final_divider = request.POST.get('final_divider', 'oplagh')

        # Calculate costs
        labor_cost = total_material_cost * (labor_percent / Decimal('100.0'))
        total_after_labor = total_material_cost + labor_cost
        aplaid_cost = total_after_labor * (aplaid_percent / Decimal('100.0'))
        total_after_aplaid = total_after_labor + aplaid_cost
        grand_total = total_after_aplaid + editorial_cost

        # Per unit price
        divider = oplagh if final_divider == 'oplagh' else total_order
        price_per_unit = grand_total / Decimal(str(divider))
        invoice_estimate = price_per_unit / Decimal('17.8') * Decimal('30')

        # Prepare result
        result = {
            'product_category': product_category,
            'product_name': product_name,
            'product_size': product_size,
            'product_type': product_type,
            'total_pages': total_pages,
            'color_option': color_option,
            'total_order': total_order,
            'oplagh': oplagh,
            'signature_count': signature_count,
            'paper_data': paper_data,
            'labor_percent': labor_percent,
            'aplaid_percent': aplaid_percent,
            'editorial_cost': editorial_cost,
            'final_divider': final_divider,
            'calculated_materials': calculated_materials,
            'total_material_cost': total_material_cost,
            'labor_cost': labor_cost,
            'total_after_labor': total_after_labor,
            'aplaid_cost': aplaid_cost,
            'total_after_aplaid': total_after_aplaid,
            'grand_total': grand_total,
            'price_per_unit': price_per_unit,
            'invoice_estimate': invoice_estimate,
        }

        # Store in session for later use
        request.session['calculation_result'] = {
            'product_category': product_category,
            'product_name': product_name,
            'product_size_id': product_size_id,
            'product_type_id': product_type_id,
            'total_pages': total_pages,
            'color_option': color_option,
            'total_order': total_order,
            'oplagh': oplagh,
            'signature_count': str(signature_count) if signature_count else None,
            'labor_percent': str(labor_percent),
            'aplaid_percent': str(aplaid_percent),
            'editorial_cost': str(editorial_cost),
            'final_divider': final_divider,
            'materials': [
                {
                    'category_id': m['category'].id,
                    'link_id': m['link'].id,
                    'quantity': str(m['quantity']),
                    'price': str(m['price']),
                    'subtotal': str(m['subtotal'])
                }
                for m in calculated_materials
            ]
        }

        return render(request, 'supervisor/price_calculator_result.html', {'result': result})

    except Exception as e:
        messages.error(request, f"Error: {str(e)}")
        import traceback
        traceback.print_exc()
        return redirect('supervisor:price_calculator')


# ============================================
# FIX 1: UPDATE save_as_draft
# ============================================

@supervisor_required
@require_http_methods(["POST"])
def save_as_draft(request):
    """Save calculation as draft - Multi-product support FIXED"""
    try:
        # Parse form data
        product_category = request.POST.get('product_category', 'book')
        product_name = request.POST.get('product_name')
        product_size_id = request.POST.get('product_size')
        product_type_id = request.POST.get('product_type')
        color_option = request.POST.get('color_option') == 'yes'
        total_order = int(request.POST.get('total_order', 0))
        oplagh = int(request.POST.get('oplagh', 0))

        # Validation
        if not all([product_name, product_size_id, product_type_id, total_order, oplagh]):
            messages.error(request, "All required fields must be filled.")
            return redirect('supervisor:price_calculator')

        # Optional fields based on product
        total_pages = None
        signature_count = None

        if product_category == 'book':
            total_pages = int(request.POST.get('total_pages', 0))
            if total_pages <= 0:
                messages.error(request, "Total pages is required for books.")
                return redirect('supervisor:price_calculator')
            signature_count = Decimal(request.POST.get('signature_count', '0'))
        elif product_category == 'brochure':
            # For brochures, set nullable defaults
            total_pages = None
            signature_count = None
        else:
            # Future product types
            total_pages = None
            signature_count = None

        # Cost configuration
        labor_percent = Decimal(request.POST.get('labor_percent', '0'))
        aplaid_percent = Decimal(request.POST.get('aplaid_percent', '0'))
        editorial_cost = Decimal(request.POST.get('editorial_cost', '0'))
        final_divider = request.POST.get('final_divider', 'oplagh')

        # Calculation results
        total_material_cost = Decimal(
            request.POST.get('total_material_cost', '0'))
        labor_cost = Decimal(request.POST.get('labor_cost', '0'))
        total_after_labor = Decimal(request.POST.get('total_after_labor', '0'))
        aplaid_cost = Decimal(request.POST.get('aplaid_cost', '0'))
        total_after_aplaid = Decimal(
            request.POST.get('total_after_aplaid', '0'))
        grand_total = Decimal(request.POST.get('grand_total', '0'))
        price_per_unit = Decimal(request.POST.get('price_per_unit', '0'))
        invoice_estimate = Decimal(request.POST.get('invoice_estimate', '0'))

        # Get models
        product_size = get_object_or_404(BookSize, id=product_size_id)
        product_type = get_object_or_404(BookType, id=product_type_id)

        # Verify product category matches
        if product_size.product_category != product_category or product_type.product_category != product_category:
            messages.error(
                request, f"Product size/type mismatch with category {product_category}")
            return redirect('supervisor:price_calculator')

        # Get required materials
        required_materials = BookTypeRequiredMaterial.objects.filter(
            book_type=product_type
        ).select_related('material_category')

        with transaction.atomic():
            # Create draft
            draft = BookCalculationDraft.objects.create(
                product_category=product_category,
                book_title=product_name,
                book_size=product_size,
                book_type=product_type,
                total_pages=total_pages,
                color_option=color_option,
                total_order=total_order,
                oplagh=oplagh,
                signature_count=signature_count,
                labor_percent=labor_percent,
                aplaid_percent=aplaid_percent,
                editorial_cost=editorial_cost,
                final_divider=final_divider,
                total_material_cost=total_material_cost,
                labor_cost=labor_cost,
                total_after_labor=total_after_labor,
                aplaid_cost=aplaid_cost,
                total_after_aplaid=total_after_aplaid,
                grand_total=grand_total,
                price_per_unit=price_per_unit,
                invoice_estimate=invoice_estimate,
                created_by=request.user,
                status='draft'
            )

            # Create material records
            materials_saved = 0
            for req_material in required_materials:
                category_code = req_material.material_category.category_code

                # Check if skipped
                skip_field = f'skip_{category_code}'
                if request.POST.get(skip_field) == 'on':
                    continue

                # Get material link
                material_link_id = request.POST.get(
                    f'material_{category_code}')
                if not material_link_id:
                    continue

                material_link = get_object_or_404(
                    MaterialLink, id=material_link_id)

                # Get calculation results
                quantity = Decimal(request.POST.get(
                    f'material_quantity_{category_code}', '0'))
                price = Decimal(request.POST.get(
                    f'material_price_{category_code}', '0'))
                subtotal = Decimal(request.POST.get(
                    f'material_subtotal_{category_code}', '0'))

                BookCalculationMaterial.objects.create(
                    calculation=draft,
                    material_category=req_material.material_category,
                    material_link=material_link,
                    material_name=material_link.warehouse_item.name,
                    material_sku=material_link.warehouse_item.sku,
                    quantity=quantity,
                    unit=material_link.warehouse_item.uom_usage,
                    unit_price=price,
                    subtotal=subtotal
                )
                materials_saved += 1

            messages.success(
                request,
                f"✓ {product_category.capitalize()} calculation saved as draft: {draft.draft_number} ({materials_saved} materials)"
            )
            return redirect('supervisor:draft_detail', pk=draft.id)

    except Exception as e:
        messages.error(request, f"Error saving draft: {str(e)}")
        import traceback
        traceback.print_exc()
        return redirect('supervisor:price_calculator')


# ============================================
# DRAFT MANAGEMENT
# ============================================

# ============================================
# DRAFT MANAGEMENT - UPDATED
# ============================================

@supervisor_required
def drafts_list(request):
    """
    UPDATED: List all calculation drafts from ALL supervisors
    Not just current user's drafts
    """
    status_filter = request.GET.get('status', '')

    # ✅ CHANGED: Remove created_by filter - show ALL supervisor drafts
    drafts = BookCalculationDraft.objects.select_related(
        'book_size',
        'book_type',
        'created_by'  # ✅ ADD: Include creator info
    )

    if status_filter:
        drafts = drafts.filter(status=status_filter)

    drafts = drafts.order_by('-created_at')

    context = {
        'drafts': drafts,
        'status_filter': status_filter,
    }
    return render(request, 'supervisor/drafts_list.html', context)


@supervisor_required
def draft_detail(request, pk):
    """
    UPDATED: View draft detail - accessible by ALL supervisors
    Can be approved by any supervisor (not just creator)
    """
    # ✅ CHANGED: Remove created_by filter - any supervisor can view
    draft = get_object_or_404(
        BookCalculationDraft.objects.prefetch_related(
            'materials__material_category'
        ).select_related(
            'created_by',  # ✅ ADD: Include creator info
            'approved_by'   # ✅ ADD: Include approver info
        ),
        id=pk
    )

    context = {'draft': draft}
    return render(request, 'supervisor/draft_detail.html', context)


@supervisor_required
@require_http_methods(["POST"])
def draft_approve(request, pk):
    """
    UPDATED: Approve draft - can be done by ANY supervisor
    Records who approved it
    """
    # ✅ CHANGED: Remove created_by filter - any supervisor can approve
    draft = get_object_or_404(BookCalculationDraft, id=pk)

    if draft.status == 'approved':
        messages.warning(request, "Draft ini sudah di-approve sebelumnya.")
        return redirect('supervisor:draft_detail', pk=pk)

    # Get job number from form
    job_number = request.POST.get('job_number', '').strip()
    if not job_number:
        messages.error(request, "Job number wajib diisi untuk approval.")
        return redirect('supervisor:draft_detail', pk=pk)

    # Check if job number already exists
    if BookBudget.objects.filter(job_number=job_number).exists():
        messages.error(request, f"Job number {job_number} sudah digunakan.")
        return redirect('supervisor:draft_detail', pk=pk)

    try:
        with transaction.atomic():
            # Update draft
            draft.job_number = job_number
            draft.status = 'approved'
            draft.approved_by = request.user  # ✅ Records current user as approver
            draft.approved_at = timezone.now()
            draft.save()

            # Create product budget from draft
            budget = BookBudget.create_from_draft(draft, job_number)

            # ✅ UPDATED: Success message with creator and approver info
            product_type = draft.get_product_category_display()
            creator_name = draft.created_by.get_full_name() if draft.created_by else "Unknown"
            approver_name = request.user.get_full_name()

            messages.success(
                request,
                f"✓ {product_type} draft created by {creator_name} has been approved by {approver_name} as job: {job_number}"
            )
            return redirect('supervisor:saved_jobs_detail', job_number=job_number)

    except Exception as e:
        messages.error(request, f"Error approving draft: {str(e)}")
        import traceback
        traceback.print_exc()
        return redirect('supervisor:draft_detail', pk=pk)


@supervisor_required
@require_http_methods(["POST"])
def draft_delete(request, pk):
    """
    UPDATED: Delete draft - can be done by ANY supervisor
    But only if status is 'draft' (not approved)
    """
    # ✅ CHANGED: Remove created_by filter - any supervisor can delete
    draft = get_object_or_404(BookCalculationDraft, id=pk)

    if draft.status == 'approved':
        messages.error(
            request,
            "Draft yang sudah approved tidak dapat dihapus. Gunakan fitur 'Revert to Draft' pada saved jobs jika diperlukan."
        )
        return redirect('supervisor:drafts_list')

    draft_number = draft.draft_number
    creator_name = draft.created_by.get_full_name() if draft.created_by else "Unknown"

    draft.delete()

    messages.success(
        request,
        f"Draft {draft_number} (created by {creator_name}) berhasil dihapus."
    )
    return redirect('supervisor:drafts_list')


@supervisor_required
@require_http_methods(["POST"])
def revert_to_draft(request, job_number):
    """
    UPDATED: Revert approved job back to draft status
    Can be done by ANY supervisor
    """
    # ✅ CHANGED: Remove created_by filter - any supervisor can revert
    job = get_object_or_404(BookBudget, job_number=job_number)

    # Check if can revert
    if not job.can_revert_to_draft():
        messages.error(
            request,
            f"Job {job_number} sudah dikirim ke produksi dan tidak dapat dikembalikan ke draft."
        )
        return redirect('supervisor:saved_jobs_detail', job_number=job_number)

    try:
        with transaction.atomic():
            # Get the draft
            draft = job.draft_calculation

            if not draft:
                messages.error(request, "Draft calculation tidak ditemukan.")
                return redirect('supervisor:saved_jobs_list')

            # Revert draft status
            draft.status = 'draft'
            draft.approved_by = None
            draft.approved_at = None
            draft.job_number = None
            draft.save()

            # Delete the approved job
            job_number_copy = job.job_number
            creator_name = job.created_by.get_full_name() if job.created_by else "Unknown"
            job.delete()

            messages.success(
                request,
                f"✓ Job {job_number_copy} (created by {creator_name}) berhasil dikembalikan ke draft. Draft sekarang dapat diedit atau dihapus oleh siapa saja."
            )
            return redirect('supervisor:draft_detail', pk=draft.id)

    except Exception as e:
        messages.error(request, f"Error: {str(e)}")
        return redirect('supervisor:saved_jobs_detail', job_number=job_number)


@supervisor_required
@require_http_methods(["POST"])
def send_to_production(request, job_number):
    """
    UPDATED: Send job to Admin Produksi
    Can be done by ANY supervisor
    """
    # ✅ CHANGED: Remove created_by filter - any supervisor can send
    job = get_object_or_404(BookBudget, job_number=job_number)

    if job.sent_to_production:
        messages.warning(
            request,
            f"Job {job_number} sudah dikirim ke Admin Produksi sebelumnya."
        )
        return redirect('supervisor:saved_jobs_detail', job_number=job_number)

    try:
        # Simply mark as sent to production
        job.sent_to_production = True
        job.sent_to_production_at = timezone.now()
        job.save()

        # Success message
        product_type = job.get_product_category_display()
        sender_name = request.user.get_full_name()

        messages.success(
            request,
            f"✓ {product_type} job {job_number} successfully sent to Production Admin by {sender_name}!"
        )
        return redirect('supervisor:saved_jobs_detail', job_number=job_number)

    except Exception as e:
        import traceback
        print("ERROR in send_to_production:")
        print(traceback.format_exc())
        messages.error(request, f"Error sending to production: {str(e)}")
        return redirect('supervisor:saved_jobs_detail', job_number=job_number)

# ============================================
# SAVED JOBS
# ============================================


@supervisor_required
def saved_jobs_list(request):
    """
    UPDATED: List all approved product budgets - SEMUA SUPERVISOR BISA LIHAT
    """
    # Get filter parameters
    search_query = request.GET.get('search', '')
    product_category = request.GET.get('category', '')
    status_filter = request.GET.get('status', '')
    creator_filter = request.GET.get('creator', '')

    # ✅ Base queryset - SEMUA SUPERVISOR bisa lihat SEMUA jobs
    jobs = BookBudget.objects.all().select_related(
        'draft_calculation',
        'created_by',
        'in_production_by'  # ✅ ADD: for timeline
    )

    # Auto-sync production status
    jobs_to_sync = jobs.filter(
        sent_to_production=True,
        production_completed=False
    )

    synced_count = 0
    for job in jobs_to_sync:
        try:
            if job.sync_production_status():
                synced_count += 1
        except Exception as e:
            print(f"Warning: Failed to sync job {job.job_number}: {e}")
            continue

    # Search filter
    if search_query:
        jobs = jobs.filter(
            Q(job_number__icontains=search_query) |
            Q(product_name__icontains=search_query)
        )

    # Product category filter
    if product_category:
        jobs = jobs.filter(product_category=product_category)

    # Creator filter
    if creator_filter:
        jobs = jobs.filter(created_by_id=creator_filter)

    # Status filter
    if status_filter == 'variance_ready':
        from apps.keuangan.models import COGMActualResult
        variance_job_numbers = COGMActualResult.objects.values_list(
            'job_number', flat=True)
        jobs = jobs.filter(job_number__in=variance_job_numbers)
    elif status_filter == 'waiting_hpp':
        from apps.keuangan.models import COGMActualResult
        variance_job_numbers = COGMActualResult.objects.values_list(
            'job_number', flat=True)
        jobs = jobs.filter(
            waiting_hpp_calculation=True
        ).exclude(job_number__in=variance_job_numbers)
    elif status_filter == 'completed':
        jobs = jobs.filter(production_completed=True,
                           waiting_hpp_calculation=False)
    elif status_filter == 'in_production':
        jobs = jobs.filter(in_production=True, production_completed=False)
    elif status_filter == 'sent':
        jobs = jobs.filter(sent_to_production=True, in_production=False)
    elif status_filter == 'approved':
        jobs = jobs.filter(sent_to_production=False)

    jobs = jobs.order_by('-created_at')

    # Category stats
    category_stats = {
        'all': BookBudget.objects.count(),
        'book': BookBudget.objects.filter(product_category='book').count(),
        'brochure': BookBudget.objects.filter(product_category='brochure').count(),
        'banner': BookBudget.objects.filter(product_category='banner').count(),
        'sticker': BookBudget.objects.filter(product_category='sticker').count(),
    }

    # Status stats
    from apps.keuangan.models import COGMActualResult
    variance_job_numbers = list(
        COGMActualResult.objects.values_list('job_number', flat=True))

    status_stats = {
        'all': BookBudget.objects.count(),
        'approved': BookBudget.objects.filter(
            sent_to_production=False
        ).count(),
        'sent': BookBudget.objects.filter(
            sent_to_production=True,
            in_production=False
        ).count(),
        'in_production': BookBudget.objects.filter(
            in_production=True,
            production_completed=False
        ).count(),
        'completed': BookBudget.objects.filter(
            production_completed=True,
            waiting_hpp_calculation=False
        ).count(),
        'waiting_hpp': BookBudget.objects.filter(
            waiting_hpp_calculation=True
        ).exclude(job_number__in=variance_job_numbers).count(),
        'variance_ready': BookBudget.objects.filter(
            job_number__in=variance_job_numbers
        ).count(),
    }

    # Get all active supervisors untuk filter
    from django.contrib.auth import get_user_model
    User = get_user_model()
    supervisors = User.objects.filter(
        role='supervisor',
        status='active'
    ).order_by('full_name')

    context = {
        'jobs': jobs,
        'search_query': search_query,
        'product_category': product_category,
        'status_filter': status_filter,
        'creator_filter': creator_filter,
        'category_stats': category_stats,
        'status_stats': status_stats,
        'supervisors': supervisors,
    }
    return render(request, 'supervisor/saved_jobs_list.html', context)


@supervisor_required
def saved_jobs_detail(request, job_number):
    """
    UPDATED: View saved job detail - SEMUA SUPERVISOR BISA LIHAT
    """
    try:
        # ✅ REMOVE created_by filter - semua supervisor bisa lihat
        job = get_object_or_404(
            BookBudget.objects.select_related(
                'draft_calculation',
                'created_by',
                'in_production_by'
            ),
            job_number=job_number
        )

        # Sync production status
        try:
            job.sync_production_status()
        except Exception as e:
            print(
                f"Warning: sync_production_status failed for {job_number}: {e}")

        # Get draft calculation details
        draft = job.draft_calculation
        materials = None
        if draft:
            materials = draft.materials.select_related(
                'material_category',
                'material_link__warehouse_item'
            ).all()

        # Get production timeline
        timeline = job.get_production_timeline()

        # Get variance-aware status
        current_status = job.get_variance_status()

        context = {
            'job': job,
            'draft': draft,
            'materials': materials,
            'timeline': timeline,
            'current_status': current_status,
        }
        return render(request, 'supervisor/saved_jobs_detail.html', context)

    except BookBudget.DoesNotExist:
        messages.error(
            request,
            f"Job number '{job_number}' tidak ditemukan. Silakan cek kembali job number."
        )
        return redirect('supervisor:saved_jobs_list')

    except Exception as e:
        import traceback
        print("="*80)
        print(f"ERROR in saved_jobs_detail for job {job_number}:")
        print(traceback.format_exc())
        print("="*80)
        messages.error(request, f"Error loading job detail: {str(e)}")
        return redirect('supervisor:saved_jobs_list')


@supervisor_required
def variance_analysis(request, job_number):
    """
    UPDATED: Variance Analysis - SEMUA SUPERVISOR BISA LIHAT
    """
    try:
        # ✅ REMOVE created_by filter
        job = get_object_or_404(
            BookBudget.objects.select_related(
                'draft_calculation', 'created_by'),
            job_number=job_number
        )

        # Check if variance data exists
        if not job.has_variance_data():
            messages.error(
                request,
                "❌ Data variance analysis belum tersedia untuk job ini. Silakan tunggu perhitungan HPP selesai."
            )
            return redirect('supervisor:saved_jobs_detail', job_number=job_number)

        # Get variance analysis data
        variance_data = job.get_variance_analysis()

        if not variance_data:
            messages.error(
                request,
                "❌ Gagal mengambil data variance analysis."
            )
            return redirect('supervisor:saved_jobs_detail', job_number=job_number)

        context = {
            'job': job,
            'variance': variance_data,
        }

        return render(request, 'supervisor/variance_analysis.html', context)

    except BookBudget.DoesNotExist:
        messages.error(request, f"Job number '{job_number}' tidak ditemukan.")
        return redirect('supervisor:saved_jobs_list')

    except Exception as e:
        import traceback
        print("="*80)
        print(f"ERROR in variance_analysis for job {job_number}:")
        print(traceback.format_exc())
        print("="*80)
        messages.error(request, f"Error: {str(e)}")
        return redirect('supervisor:saved_jobs_list')


@supervisor_required
def refresh_production_status(request, job_number):
    """
    UPDATED: AJAX endpoint untuk refresh production status
    SEMUA SUPERVISOR bisa refresh
    """
    try:
        # ✅ REMOVE created_by filter
        job = get_object_or_404(BookBudget, job_number=job_number)

        # Sync status
        synced = job.sync_production_status()

        # Get updated status
        status_info = job.get_production_status()
        timeline = job.get_production_timeline()

        return JsonResponse({
            'success': True,
            'synced': synced,
            'status': status_info,
            'timeline': timeline,
            'job': {
                'sent_to_production': job.sent_to_production,
                'in_production': job.in_production,
                'production_completed': job.production_completed,
                'waiting_hpp_calculation': job.waiting_hpp_calculation,
                'has_variance_data': job.has_variance_data(),
            }
        })

    except BookBudget.DoesNotExist:
        return JsonResponse({
            'success': False,
            'error': f'Job {job_number} not found'
        }, status=404)

    except Exception as e:
        import traceback
        print("="*80)
        print(f"ERROR in refresh_production_status for job {job_number}:")
        print(traceback.format_exc())
        print("="*80)
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


@supervisor_required
@require_http_methods(["POST"])
def batch_sync_production_status(request):
    """
    UPDATED: Batch sync SEMUA jobs yang sent_to_production
    (bukan hanya milik user saat ini)
    """
    try:
        # ✅ REMOVE created_by filter - sync ALL jobs
        jobs = BookBudget.objects.filter(
            sent_to_production=True,
            production_completed=False
        )

        synced_count = 0
        error_count = 0

        for job in jobs:
            try:
                if job.sync_production_status():
                    synced_count += 1
            except Exception as e:
                error_count += 1
                print(f"Error syncing job {job.job_number}: {e}")
                continue

        if synced_count > 0:
            messages.success(
                request,
                f"✓ Berhasil sync {synced_count} jobs dengan sistem produksi."
            )
        else:
            messages.info(
                request,
                "Tidak ada jobs yang perlu di-sync atau semua jobs sudah up-to-date."
            )

        if error_count > 0:
            messages.warning(
                request,
                f"⚠️ {error_count} jobs gagal di-sync. Cek console untuk detail."
            )

    except Exception as e:
        import traceback
        print("="*80)
        print("ERROR in batch_sync_production_status:")
        print(traceback.format_exc())
        print("="*80)
        messages.error(request, f"Error syncing jobs: {str(e)}")

    return redirect('supervisor:saved_jobs_list')


@supervisor_required
def export_job_pdf(request, job_number):
    """
    UPDATED: Export job detail as PDF - SEMUA SUPERVISOR bisa export
    """
    try:
        # ✅ REMOVE created_by filter
        job = get_object_or_404(
            BookBudget.objects.select_related(
                'draft_calculation',
                'created_by'
            ),
            job_number=job_number
        )

        # Get draft calculation details
        draft = job.draft_calculation
        materials = None
        if draft:
            materials = draft.materials.select_related(
                'material_category').all()

        context = {
            'job': job,
            'draft': draft,
            'materials': materials,
            'exported_by': request.user,  # ✅ ADD: track who exported
            'exported_at': timezone.now(),
        }

        # Render HTML template
        html_string = render_to_string(
            'supervisor/job_pdf_template.html', context)

        # Create PDF
        response = HttpResponse(content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="Job_{job_number}_{timezone.now().strftime("%Y%m%d")}.pdf"'

        # Generate PDF using xhtml2pdf
        from xhtml2pdf import pisa
        pisa_status = pisa.CreatePDF(
            html_string,
            dest=response,
            encoding='utf-8'
        )

        # Check for errors
        if pisa_status.err:
            messages.error(request, f'Error generating PDF: {pisa_status.err}')
            return redirect('supervisor:saved_jobs_detail', job_number=job_number)

        return response

    except BookBudget.DoesNotExist:
        messages.error(request, f"Job number '{job_number}' tidak ditemukan.")
        return redirect('supervisor:saved_jobs_list')

    except Exception as e:
        import traceback
        print("="*80)
        print(f"ERROR in export_job_pdf for job {job_number}:")
        print(traceback.format_exc())
        print("="*80)
        messages.error(request, f"Error generating PDF: {str(e)}")
        return redirect('supervisor:saved_jobs_detail', job_number=job_number)


# ============================================
# API ENDPOINTS FOR AJAX
# ============================================

@supervisor_required
def api_get_material_price(request):
    """API endpoint to get current material price"""
    link_id = request.GET.get('link_id')
    if not link_id:
        return JsonResponse({'error': 'link_id required'}, status=400)

    try:
        link = MaterialLink.objects.get(id=link_id)
        price = link.get_current_price()

        return JsonResponse({
            'success': True,
            'price': str(price),
            'unit': link.warehouse_item.uom_usage
        })
    except MaterialLink.DoesNotExist:
        return JsonResponse({'error': 'Material link not found'}, status=404)


@supervisor_required
def api_book_type_materials(request):
    """
    API to get required materials for a book type
    Returns materials with their links for dynamic selection
    """
    book_type_id = request.GET.get('book_type_id')

    if not book_type_id:
        return JsonResponse({'success': False, 'error': 'book_type_id required'})

    try:
        book_type = BookType.objects.get(id=book_type_id)

        # Get required materials
        required_materials = BookTypeRequiredMaterial.objects.filter(
            book_type=book_type
        ).select_related('material_category').order_by('sort_order')

        materials_data = []
        for req_mat in required_materials:
            materials_data.append({
                'material_category__category_code': req_mat.material_category.category_code,
                'material_category__display_name': req_mat.material_category.display_name,
                'is_mandatory': req_mat.is_mandatory,
                'sort_order': req_mat.sort_order
            })

        return JsonResponse({
            'success': True,
            'materials': materials_data,
            'book_type': {
                'id': book_type.id,
                'name': book_type.display_name,
                'labor_percent': float(book_type.default_labor_percent),
                'aplaid_percent': float(book_type.default_aplaid_percent)
            }
        })

    except BookType.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Book type not found'})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})


@supervisor_required
def api_recalculate_draft(request, pk):
    """API endpoint to recalculate draft costs"""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)

    try:
        draft = get_object_or_404(
            BookCalculationDraft, id=pk, created_by=request.user)

        # Get updated percentages from request
        labor_percent = request.POST.get('labor_percent')
        aplaid_percent = request.POST.get('aplaid_percent')
        editorial_cost = request.POST.get('editorial_cost')
        final_divider = request.POST.get('final_divider')

        if labor_percent:
            draft.labor_percent = Decimal(labor_percent)
        if aplaid_percent:
            draft.aplaid_percent = Decimal(aplaid_percent)
        if editorial_cost:
            draft.editorial_cost = Decimal(editorial_cost)
        if final_divider:
            draft.final_divider = final_divider

        draft.save()
        draft.recalculate_costs()

        return JsonResponse({
            'success': True,
            'total_material_cost': str(draft.total_material_cost),
            'labor_cost': str(draft.labor_cost),
            'total_after_labor': str(draft.total_after_labor),
            'aplaid_cost': str(draft.aplaid_cost),
            'total_after_aplaid': str(draft.total_after_aplaid),
            'grand_total': str(draft.grand_total),
            'price_per_unit': str(draft.price_per_unit),
            'invoice_estimate': str(draft.invoice_estimate),
        })
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)


@supervisor_required
def api_product_budget_info(request, job_number):
    """
    UPDATED: API endpoint untuk info budget - SEMUA SUPERVISOR bisa akses
    Digunakan oleh warehouse dan finance modules
    """
    try:
        # ✅ REMOVE created_by filter
        job = get_object_or_404(BookBudget, job_number=job_number)

        # Base info
        data = {
            'success': True,
            'job_number': job.job_number,
            'product_category': job.product_category,
            'product_name': job.product_name,
            'product_size': job.product_size,
            'product_type': job.product_type,
            'total_order': job.total_order,
            'oplagh': job.oplagh,
            'color_option': job.color_option,

            # Cost data
            'biaya_bahan': int(job.biaya_bahan),
            'biaya_tenaga_kerja': int(job.biaya_tenaga_kerja),
            'biaya_overhead': int(job.biaya_overhead),
            'biaya_redaksional': int(job.biaya_redaksional),
            'hpp': int(job.hpp),
            'harga_per_unit': int(job.harga_per_unit),

            # Production status
            'sent_to_production': job.sent_to_production,
            'in_production': job.in_production,
            'production_completed': job.production_completed,
            'waiting_hpp_calculation': job.waiting_hpp_calculation,

            # ✅ ADD: Creator info
            'created_by': job.created_by.get_full_name() if job.created_by else 'Unknown',
            'created_at': job.created_at.isoformat(),
        }

        # Product-specific data
        if job.is_book():
            data['book_info'] = {
                'total_pages': job.total_pages,
                'signature_count': float(job.signature_count) if job.signature_count else 0,
            }
        elif job.is_brochure():
            data['brochure_info'] = {
                'plano_capacity': job.plano_capacity,
                'total_planos': float(job.total_planos) if job.total_planos else 0,
            }

        return JsonResponse(data)

    except BookBudget.DoesNotExist:
        return JsonResponse({
            'success': False,
            'error': f'Job {job_number} not found'
        }, status=404)
    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


# ============================================
# API 2: Get Job Materials
# ============================================

@supervisor_required
def api_job_materials(request, job_number):
    """
    UPDATED: API endpoint untuk list materials - SEMUA SUPERVISOR bisa akses
    Digunakan oleh warehouse untuk material request
    """
    try:
        # ✅ REMOVE created_by filter
        job = get_object_or_404(BookBudget, job_number=job_number)
        draft = job.draft_calculation

        if not draft:
            return JsonResponse({
                'success': False,
                'error': 'Draft calculation not found'
            }, status=404)

        # Build materials list
        materials_list = []

        for material in draft.materials.select_related(
            'material_category',
            'material_link__warehouse_item'
        ).all():
            if material.is_skipped:
                continue

            material_data = {
                'category': material.material_category.display_name,
                'category_code': material.material_category.category_code,
                'item_name': material.material_name,
                'item_sku': material.material_sku,
                'quantity': float(material.quantity),
                'unit': material.unit,
                'unit_price': float(material.unit_price),
                'subtotal': float(material.subtotal),
                'warehouse_item_id': material.material_link.warehouse_item.id if material.material_link else None,
                'notes': material.notes or ''
            }

            materials_list.append(material_data)

        return JsonResponse({
            'success': True,
            'job_number': job.job_number,
            'product_category': job.product_category,
            'product_name': job.product_name,
            'materials': materials_list,
            'total_material_cost': int(job.biaya_bahan),
            'created_by': job.created_by.get_full_name() if job.created_by else 'Unknown',
        })

    except BookBudget.DoesNotExist:
        return JsonResponse({
            'success': False,
            'error': f'Job {job_number} not found'
        }, status=404)
    except Exception as e:
        import traceback
        print("="*80)
        print(f"ERROR in api_job_materials for job {job_number}:")
        print(traceback.format_exc())
        print("="*80)
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


# ============================================
# GENERAL REQUISITION APPROVAL (NEW)
# ============================================


@login_required
@supervisor_required
def gr_approval_list(request):
    """List General Requisitions yang perlu approval"""

    # Filters
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', '')
    jenis_filter = request.GET.get('jenis', '')

    # Get GRs (semua status, bukan hanya pending)
    grs = GeneralRequisition.objects.select_related(
        'created_by', 'approved_by', 'declined_by'
    ).all().order_by('-created_at')

    if search_query:
        grs = grs.filter(
            Q(gr_number__icontains=search_query) |
            Q(created_by_fullname__icontains=search_query)
        )

    if status_filter:
        grs = grs.filter(status=status_filter)

    if jenis_filter:
        grs = grs.filter(jenis_permintaan=jenis_filter)

    # Calculate stats
    stats = {
        'total': grs.count(),
        'draft': grs.filter(status='draft').count(),
        'pending': grs.filter(status='pending_approval').count(),
        'approved': grs.filter(status='approved').count(),
        'declined': grs.filter(status='declined').count(),
    }

    # Add item counts
    grs_with_details = []
    for gr in grs:
        grs_with_details.append({
            'gr': gr,
            'total_items': gr.get_total_items(),
        })

    context = {
        'grs': grs_with_details,
        'stats': stats,
        'search_query': search_query,
        'status_filter': status_filter,
        'jenis_filter': jenis_filter,
        'STATUS_CHOICES': GeneralRequisition.STATUS_CHOICES,
        'JENIS_CHOICES': GeneralRequisition.JENIS_PERMINTAAN_CHOICES,
    }

    return render(request, 'supervisor/gr_approval_list.html', context)


@login_required
@supervisor_required
def gr_approval_detail(request, gr_number):
    """Detail General Requisition untuk approval"""

    gr = get_object_or_404(
        GeneralRequisition.objects.select_related(
            'created_by', 'approved_by', 'declined_by'),
        gr_number=gr_number
    )

    items = gr.items.select_related('item', 'item__category').all()

    # Build timeline
    timeline = [
        {
            'status': 'draft',
            'label': 'Draft Created',
            'timestamp': gr.created_at,
            'user': gr.created_by,
            'completed': True,
            'icon': 'fa-file-alt',
            'color': 'slate',
        }
    ]

    if gr.status in ['pending_approval', 'approved', 'declined', 'completed']:
        timeline.append({
            'status': 'submitted',
            'label': 'Submitted with Digital Signature',
            'timestamp': gr.created_at,
            'user': gr.created_by,
            'completed': True,
            'icon': 'fa-signature',
            'color': 'blue',
        })

    if gr.status in ['pending_approval', 'approved', 'declined']:
        timeline.append({
            'status': 'pending_approval',
            'label': 'Pending Supervisor Approval',
            'timestamp': None,
            'user': None,
            'completed': gr.status in ['approved', 'declined'],
            'icon': 'fa-hourglass-half',
            'color': 'amber',
        })

    if gr.status == 'approved':
        timeline.append({
            'status': 'approved',
            'label': 'Approved by Supervisor',
            'timestamp': gr.approved_at,
            'user': gr.approved_by,
            'completed': True,
            'icon': 'fa-check-circle',
            'color': 'emerald',
        })

    if gr.status == 'declined':
        timeline.append({
            'status': 'declined',
            'label': 'Declined by Supervisor',
            'timestamp': gr.declined_at,
            'user': gr.declined_by,
            'completed': True,
            'icon': 'fa-times-circle',
            'color': 'rose',
        })

    context = {
        'gr': gr,
        'items': items,
        'timeline': timeline,
        'can_approve': gr.status == 'pending_approval',
    }

    return render(request, 'supervisor/gr_approval_detail.html', context)


@login_required
@supervisor_required
@require_POST
def gr_approve_action(request, gr_number):
    """Approve General Requisition with Digital Signature"""

    gr = get_object_or_404(GeneralRequisition, gr_number=gr_number)

    # ✅ Get signature data
    signature_data = request.POST.get('signature_data', '').strip()
    notes = request.POST.get('notes', '').strip()

    # ✅ Validate signature
    if not signature_data or not signature_data.startswith('data:image'):
        messages.error(
            request, '⚠️ Digital signature is required for approval!')
        return redirect('supervisor:gr_approval_detail', gr_number=gr_number)

    # ✅ Validate signature is not blank (check size)
    try:
        import base64
        if 'base64,' in signature_data:
            img_data = signature_data.split('base64,')[1]
        else:
            img_data = signature_data

        decoded = base64.b64decode(img_data)

        # Minimum 1KB for valid signature
        if len(decoded) < 1024:
            messages.error(
                request, '⚠️ Signature appears to be blank. Please sign properly.')
            return redirect('supervisor:gr_approval_detail', gr_number=gr_number)
    except Exception as e:
        messages.error(request, f'⚠️ Invalid signature data: {str(e)}')
        return redirect('supervisor:gr_approval_detail', gr_number=gr_number)

    # ✅ Save signature and approve
    gr.supervisor_signature = signature_data
    gr.approved_by = request.user
    gr.approved_at = timezone.now()
    gr.approval_notes = notes
    gr.status = 'approved'
    gr.save()

    messages.success(
        request,
        f'✓ GR {gr_number} has been APPROVED with your digital signature Purchase Order can now be created.'
    )

    return redirect('supervisor:gr_approval_detail', gr_number=gr_number)


@login_required
@supervisor_required
@require_POST
def gr_decline_action(request, gr_number):
    """Decline General Requisition"""

    gr = get_object_or_404(GeneralRequisition, gr_number=gr_number)
    reason = request.POST.get('reason', '').strip()

    if not reason:
        messages.error(request, '⚠️ Decline reason is required!')
        return redirect('supervisor:gr_approval_detail', gr_number=gr_number)

    gr.declined_by = request.user
    gr.declined_at = timezone.now()
    gr.decline_reason = reason
    gr.status = 'declined'
    gr.save()

    messages.success(
        request,
        f'✓ GR {gr_number} has been DECLINED.'
    )

    return redirect('supervisor:gr_approval_detail', gr_number=gr_number)


@login_required
def get_pending_gr_count(request):
    """API endpoint untuk badge count - used by sidebar"""
    count = GeneralRequisition.objects.filter(
        status='pending_approval').count()
    return JsonResponse({'count': count})


# ============================================
# JOB REQUISITION APPROVAL (UPDATED - 2 LEVEL)
# ============================================

# manutrack/apps/supervisor/views.py

@login_required
def job_req_approval_list(request):
    """
    List Job Requisitions untuk approval
    UPDATED: Support 2-level approval dengan tab filter untuk Supervisor & Manager

    - Supervisor: sees pending_supervisor + approved by supervisor
    - Manager: sees pending_manager + approved by manager
    - Superadmin: sees both
    """
    from apps.warehouse.models_requisition import JobRequisition
    from django.db.models import Q, Count

    user = request.user

    # Permission check
    can_approve_supervisor = check_can_approve_job_req_supervisor(user)
    can_approve_manager = check_can_approve_job_req_manager(user)

    if not (can_approve_supervisor or can_approve_manager):
        messages.error(
            request,
            '❌ Access denied. Only Supervisor, Manager, or Superadmin can access this page.'
        )
        return redirect('supervisor:dashboard')

    # Filters
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', '')
    # NEW: Tab filter (pending/approved/all)
    tab = request.GET.get('tab', 'pending')

    # Base queryset - berbeda tergantung role dan tab
    if user.is_superuser or user.role == 'superadmin':
        # Superadmin logic
        if tab == 'pending':
            requisitions = JobRequisition.objects.filter(
                Q(status='pending_supervisor') | Q(status='pending_manager')
            )
        elif tab == 'approved':
            requisitions = JobRequisition.objects.filter(
                status='approved'
            )
        elif tab == 'all':
            requisitions = JobRequisition.objects.all()
        else:
            requisitions = JobRequisition.objects.filter(
                Q(status='pending_supervisor') | Q(status='pending_manager')
            )
    elif can_approve_manager and not can_approve_supervisor:
        # Pure manager (not superadmin)
        if tab == 'pending':
            requisitions = JobRequisition.objects.filter(
                status='pending_manager')
        elif tab == 'approved':
            requisitions = JobRequisition.objects.filter(
                status='approved',
                manager_approved_by=user
            )
        elif tab == 'all':
            requisitions = JobRequisition.objects.filter(
                Q(status='pending_manager') |
                Q(status='approved', manager_approved_by=user) |
                Q(status='rejected', manager_rejected_by=user)
            )
        else:
            requisitions = JobRequisition.objects.filter(
                status='pending_manager')
    else:
        # Supervisor
        if tab == 'pending':
            requisitions = JobRequisition.objects.filter(
                status='pending_supervisor')
        elif tab == 'approved':
            # Show reqs approved by this supervisor (either still pending manager or fully approved)
            requisitions = JobRequisition.objects.filter(
                supervisor_approved_by=user
            ).exclude(status='rejected_supervisor')
        elif tab == 'all':
            requisitions = JobRequisition.objects.filter(
                Q(status='pending_supervisor') |
                Q(supervisor_approved_by=user) |
                Q(status='rejected_supervisor', supervisor_rejected_by=user)
            )
        else:
            requisitions = JobRequisition.objects.filter(
                status='pending_supervisor')

    # Apply search filter
    if search_query:
        requisitions = requisitions.filter(
            Q(req_number__icontains=search_query) |
            Q(job_number__job_number__icontains=search_query) |
            Q(manual_job_number__icontains=search_query) |
            Q(created_by_fullname__icontains=search_query)
        )

    # Apply status filter if provided
    if status_filter:
        requisitions = JobRequisition.objects.filter(status=status_filter)
        if search_query:
            requisitions = requisitions.filter(
                Q(req_number__icontains=search_query) |
                Q(job_number__job_number__icontains=search_query) |
                Q(manual_job_number__icontains=search_query) |
                Q(created_by_fullname__icontains=search_query)
            )

    requisitions = requisitions.select_related(
        'job_number', 'created_by',
        'supervisor_approved_by', 'manager_approved_by'
    ).prefetch_related('items').order_by('-created_at')

    # Stats for tabs
    if user.is_superuser or user.role == 'superadmin':
        stats = {
            'pending': JobRequisition.objects.filter(
                Q(status='pending_supervisor') | Q(status='pending_manager')
            ).count(),
            'approved': JobRequisition.objects.filter(status='approved').count(),
            'rejected': JobRequisition.objects.filter(
                Q(status='rejected_supervisor') | Q(status='rejected')
            ).count(),
        }
    elif can_approve_manager and not can_approve_supervisor:
        stats = {
            'pending': JobRequisition.objects.filter(status='pending_manager').count(),
            'approved': JobRequisition.objects.filter(
                status='approved',
                manager_approved_by=user
            ).count(),
            'rejected': JobRequisition.objects.filter(
                status='rejected',
                manager_rejected_by=user
            ).count(),
        }
    else:
        stats = {
            'pending': JobRequisition.objects.filter(status='pending_supervisor').count(),
            'approved': JobRequisition.objects.filter(
                supervisor_approved_by=user
            ).exclude(status='rejected_supervisor').count(),
            'rejected': JobRequisition.objects.filter(
                status='rejected_supervisor',
                supervisor_rejected_by=user
            ).count(),
        }

    # Overall stats
    all_reqs = JobRequisition.objects.all()
    overall_stats = {
        'total': all_reqs.count(),
        'draft': all_reqs.filter(status='draft').count(),
        'pending_supervisor': all_reqs.filter(status='pending_supervisor').count(),
        'pending_manager': all_reqs.filter(status='pending_manager').count(),
        'approved': all_reqs.filter(status='approved').count(),
        'processing': all_reqs.filter(status='processing').count(),
        'rejected_supervisor': all_reqs.filter(status='rejected_supervisor').count(),
        'rejected': all_reqs.filter(status='rejected').count(),
    }

    # Status choices for filter
    STATUS_CHOICES = JobRequisition.STATUS_CHOICES

    context = {
        'requisitions': requisitions,
        'stats': stats,
        'overall_stats': overall_stats,
        'search_query': search_query,
        'status_filter': status_filter,
        'tab': tab,
        'STATUS_CHOICES': STATUS_CHOICES,
        'can_approve_supervisor': can_approve_supervisor,
        'can_approve_manager': can_approve_manager,
    }

    return render(request, 'supervisor/job_req_approval_list.html', context)


# apps/supervisor/views.py

@login_required
def job_req_approval_detail(request, req_number):
    """
    Detail Job Requisition untuk approval
    UPDATED: Can view both pending and approved requisitions
    """
    from apps.warehouse.models_requisition import JobRequisition

    user = request.user

    req = get_object_or_404(
        JobRequisition.objects.select_related(
            'job_number', 'created_by',
            'supervisor_approved_by', 'supervisor_rejected_by',
            'manager_approved_by', 'manager_rejected_by',
            'processed_by'
        ),
        req_number=req_number
    )

    items = req.items.select_related('item', 'batch', 'location').all()

    # Permission & approval capability
    can_approve_supervisor = check_can_approve_job_req_supervisor(user)
    can_approve_manager = check_can_approve_job_req_manager(user)

    # Check if user has permission to view
    allowed_to_view = False

    if user.is_superuser or user.role == 'superadmin':
        allowed_to_view = True
    elif can_approve_supervisor:
        # Supervisor can view if pending supervisor OR if they approved it
        allowed_to_view = (
            req.status == 'pending_supervisor' or
            req.supervisor_approved_by == user or
            req.supervisor_rejected_by == user
        )
    elif can_approve_manager:
        # Manager can view if pending manager OR if they approved it
        allowed_to_view = (
            req.status == 'pending_manager' or
            req.manager_approved_by == user or
            req.manager_rejected_by == user
        )

    if not allowed_to_view:
        messages.error(
            request, '❌ You do not have permission to view this requisition.')
        return redirect('supervisor:job_req_approval_list')

    # Determine if current user can approve at current level
    can_approve = False
    approval_level = None

    if req.status == 'pending_supervisor' and can_approve_supervisor:
        can_approve = True
        approval_level = 'supervisor'
    elif req.status == 'pending_manager' and can_approve_manager:
        can_approve = True
        approval_level = 'manager'

    # Build timeline (same as before)
    timeline = []

    # 1. Created
    timeline.append({
        'status': 'draft',
        'label': 'Requisition Created',
        'timestamp': req.created_at,
        'user': req.created_by,
        'completed': True,
        'icon': 'fa-file-alt',
        'color': 'slate',
    })

    # 2. Submitted for Supervisor Approval
    if req.status != 'draft':
        timeline.append({
            'status': 'submitted',
            'label': 'Submitted with Digital Signature',
            'timestamp': req.created_at,
            'user': req.created_by,
            'completed': True,
            'icon': 'fa-signature',
            'color': 'blue',
        })

    # 3. Supervisor Approval
    if req.supervisor_approved_by:
        timeline.append({
            'status': 'approved_supervisor',
            'label': 'Approved by Supervisor (Level 1)',
            'timestamp': req.supervisor_approved_at,
            'user': req.supervisor_approved_by,
            'completed': True,
            'icon': 'fa-check-circle',
            'color': 'emerald',
            'notes': req.supervisor_approval_notes,
        })
    elif req.supervisor_rejected_by:
        timeline.append({
            'status': 'rejected_supervisor',
            'label': 'Rejected by Supervisor',
            'timestamp': req.supervisor_rejected_at,
            'user': req.supervisor_rejected_by,
            'completed': True,
            'icon': 'fa-times-circle',
            'color': 'rose',
            'notes': req.supervisor_rejection_reason,
        })
    elif req.status == 'pending_supervisor':
        timeline.append({
            'status': 'pending_supervisor',
            'label': 'Waiting Supervisor Approval (Level 1)',
            'timestamp': None,
            'user': None,
            'completed': False,
            'icon': 'fa-hourglass-half',
            'color': 'yellow',
        })

    # 4. Manager Approval (only if supervisor approved)
    if req.supervisor_approved_by and not req.supervisor_rejected_by:
        if req.manager_approved_by:
            timeline.append({
                'status': 'approved',
                'label': 'Approved by Manager (Level 2 - FINAL)',
                'timestamp': req.manager_approved_at,
                'user': req.manager_approved_by,
                'completed': True,
                'icon': 'fa-check-double',
                'color': 'emerald',
                'notes': req.manager_approval_notes,
            })
        elif req.manager_rejected_by:
            timeline.append({
                'status': 'rejected',
                'label': 'Rejected by Manager',
                'timestamp': req.manager_rejected_at,
                'user': req.manager_rejected_by,
                'completed': True,
                'icon': 'fa-times-circle',
                'color': 'rose',
                'notes': req.manager_rejection_reason,
            })
        elif req.status == 'pending_manager':
            timeline.append({
                'status': 'pending_manager',
                'label': 'Waiting Manager Approval (Level 2)',
                'timestamp': None,
                'user': None,
                'completed': False,
                'icon': 'fa-user-tie',
                'color': 'purple',
            })

    # 5. Processing (if approved by manager)
    if req.status in ['processing', 'completed'] or req.processed_by:
        timeline.append({
            'status': 'processing',
            'label': 'Processing by Warehouse',
            'timestamp': req.processed_at,
            'user': req.processed_by,
            'completed': req.status in ['processing', 'completed'],
            'icon': 'fa-cogs',
            'color': 'blue',
        })

    # 6. Completed
    if req.status == 'completed':
        timeline.append({
            'status': 'completed',
            'label': 'Completed',
            'timestamp': req.processed_at,
            'user': req.processed_by,
            'completed': True,
            'icon': 'fa-check-double',
            'color': 'indigo',
        })

    context = {
        'req': req,
        'items': items,
        'timeline': timeline,
        'can_approve': can_approve,
        'approval_level': approval_level,
        'can_approve_supervisor': can_approve_supervisor,
        'can_approve_manager': can_approve_manager,
    }

    return render(request, 'supervisor/job_req_approval_detail.html', context)


@login_required
@require_POST
def job_req_approve_action(request, req_number):
    """
    ✅ UPDATED: Approve Job Requisition WITH DIGITAL SIGNATURE
    Handle both supervisor and manager approval
    """
    from apps.warehouse.models_requisition import JobRequisition

    user = request.user
    req = get_object_or_404(JobRequisition, req_number=req_number)
    notes = request.POST.get('notes', '').strip()

    # ✅ Get signature data
    signature_data = request.POST.get('signature_data', '')

    # ✅ Validate signature
    if not signature_data or not signature_data.startswith('data:image'):
        messages.error(
            request, '❌ Digital signature is required to approve!')
        return redirect('supervisor:job_req_approval_detail', req_number=req_number)

    # ✅ Validate signature is not blank (minimum size check)
    try:
        import base64
        if 'base64,' in signature_data:
            sig_data = signature_data.split('base64,')[1]
            decoded = base64.b64decode(sig_data)
            if len(decoded) < 1000:  # Minimum 1KB to prevent blank signatures
                messages.error(
                    request, '❌ Please provide a valid signature (signature appears blank)')
                return redirect('supervisor:job_req_approval_detail', req_number=req_number)
    except Exception as e:
        messages.error(request, f'❌ Invalid signature data: {str(e)}')
        return redirect('supervisor:job_req_approval_detail', req_number=req_number)

    # Determine approval level
    if req.status == 'pending_supervisor':
        # Supervisor approval (Level 1)
        if not check_can_approve_job_req_supervisor(user):
            messages.error(
                request, '❌ Only Supervisor can approve at this level.')
            return redirect('supervisor:job_req_approval_detail', req_number=req_number)

        # ✅ Save supervisor signature
        req.supervisor_signature = signature_data

        if req.approve_by_supervisor(user, notes):
            messages.success(
                request,
                f'✅ Job Requisition {req_number} approved by Supervisor with digital signature! '
                f'Now pending Manager approval (Level 2).'
            )
        else:
            messages.error(request, f'❌ Failed to approve requisition.')

    elif req.status == 'pending_manager':
        # Manager approval (Level 2 - FINAL)
        if not check_can_approve_job_req_manager(user):
            messages.error(
                request, '❌ Only Manager can approve at this level.')
            return redirect('supervisor:job_req_approval_detail', req_number=req_number)

        # ✅ Save manager signature
        req.manager_signature = signature_data

        if req.approve_by_manager(user, notes):
            messages.success(
                request,
                f'✅ Job Requisition {req_number} FULLY APPROVED by Manager with digital signature! '
                f'Warehouse can now process this requisition.'
            )
        else:
            messages.error(request, f'❌ Failed to approve requisition.')
    else:
        messages.error(
            request,
            f'❌ Requisition {req_number} is not pending approval (status: {req.get_status_display()}).'
        )

    return redirect('supervisor:job_req_approval_list')


@login_required
@require_POST
def job_req_reject_action(request, req_number):
    """
    Reject Job Requisition
    Handle both supervisor and manager rejection
    """
    from apps.warehouse.models_requisition import JobRequisition

    user = request.user
    req = get_object_or_404(JobRequisition, req_number=req_number)
    reason = request.POST.get('reason', '').strip()

    if not reason:
        messages.error(request, '❌ Rejection reason is required!')
        return redirect('supervisor:job_req_approval_detail', req_number=req_number)

    # Determine rejection level
    if req.status == 'pending_supervisor':
        # Supervisor rejection (Level 1)
        if not check_can_approve_job_req_supervisor(user):
            messages.error(
                request, '❌ Only Supervisor can reject at this level.')
            return redirect('supervisor:job_req_approval_detail', req_number=req_number)

        if req.reject_by_supervisor(user, reason):
            messages.warning(
                request,
                f'⚠️ Job Requisition {req_number} rejected by Supervisor. '
                f'Creator will be notified.'
            )
        else:
            messages.error(request, f'❌ Failed to reject requisition.')

    elif req.status == 'pending_manager':
        # Manager rejection (Level 2)
        if not check_can_approve_job_req_manager(user):
            messages.error(request, '❌ Only Manager can reject at this level.')
            return redirect('supervisor:job_req_approval_detail', req_number=req_number)

        if req.reject_by_manager(user, reason):
            messages.warning(
                request,
                f'⚠️ Job Requisition {req_number} rejected by Manager. '
                f'Creator will be notified.'
            )
        else:
            messages.error(request, f'❌ Failed to reject requisition.')
    else:
        messages.error(
            request,
            f'❌ Requisition {req_number} is not pending approval (status: {req.get_status_display()}).'
        )

    return redirect('supervisor:job_req_approval_list')


# ✅ NEW: View PDF dari supervisor
@login_required
def job_req_pdf_view(request, req_number):
    """
    View Job Requisition PDF from Supervisor App
    """
    from apps.warehouse.models_requisition import JobRequisition
    from apps.warehouse.utils.pdf_generators import generate_job_req_pdf
    from django.http import HttpResponse

    user = request.user

    # Check permission
    can_approve_supervisor = check_can_approve_job_req_supervisor(user)
    can_approve_manager = check_can_approve_job_req_manager(user)

    if not (user.is_superuser or user.role == 'superadmin' or can_approve_supervisor or can_approve_manager):
        messages.error(
            request, '❌ You do not have permission to view this PDF.')
        return redirect('supervisor:job_req_approval_list')

    req = get_object_or_404(
        JobRequisition.objects.select_related(
            'job_number',
            'created_by',
            'supervisor_approved_by',
            'supervisor_rejected_by',
            'manager_approved_by',
            'manager_rejected_by'
        ),
        req_number=req_number
    )

    # Only allow PDF for non-draft status
    if req.status == 'draft':
        messages.warning(
            request,
            '⚠️ Cannot generate PDF for draft requisition.'
        )
        return redirect('supervisor:job_req_approval_detail', req_number=req_number)

    # Generate PDF
    pdf_data = generate_job_req_pdf(req, request=request)

    # Check if download mode or view mode
    download_mode = request.GET.get('download', '0') == '1'

    # Return PDF response
    response = HttpResponse(pdf_data, content_type='application/pdf')

    if download_mode:
        response['Content-Disposition'] = f'attachment; filename="JobReq-{req.req_number}.pdf"'
    else:
        response['Content-Disposition'] = f'inline; filename="JobReq-{req.req_number}.pdf"'

    return response


@login_required
def get_pending_job_req_count(request):
    """
    API endpoint untuk badge count Job Req pending approval
    UPDATED: Different counts for supervisor vs manager
    """
    from apps.warehouse.models_requisition import JobRequisition

    user = request.user

    if user.is_superuser or user.role == 'superadmin':
        # Superadmin sees both levels
        supervisor_count = JobRequisition.objects.filter(
            status='pending_supervisor').count()
        manager_count = JobRequisition.objects.filter(
            status='pending_manager').count()
        return JsonResponse({
            'supervisor_count': supervisor_count,
            'manager_count': manager_count,
            'total_count': supervisor_count + manager_count
        })
    elif check_can_approve_job_req_manager(user):
        # Manager sees only manager level
        count = JobRequisition.objects.filter(status='pending_manager').count()
        return JsonResponse({'count': count})
    elif check_can_approve_job_req_supervisor(user):
        # Supervisor sees only supervisor level
        count = JobRequisition.objects.filter(
            status='pending_supervisor').count()
        return JsonResponse({'count': count})
    else:
        return JsonResponse({'count': 0})


# ============================================
# INDIRECT REQUISITION APPROVAL (UPDATED - 2 LEVEL)
# ============================================

# manutrack/apps/supervisor/views.py
# UPDATE INDIRECT REQUISITION APPROVAL LIST

# manutrack/apps/supervisor/views.py
# UPDATE INDIRECT REQUISITION APPROVAL LIST

@login_required
def indirect_req_approval_list(request):
    """
    List Indirect Requisitions untuk approval
    UPDATED: Support 2-level approval dengan tab filter untuk Supervisor & Manager

    - Supervisor: sees pending_supervisor + approved by supervisor
    - Manager: sees pending_manager + approved by manager
    - Superadmin: sees both
    """
    from apps.warehouse.models_requisition import IndirectRequisition
    from django.db.models import Q, Count

    user = request.user

    # Permission check
    can_approve_supervisor = check_can_approve_indirect_req_supervisor(user)
    can_approve_manager = check_can_approve_indirect_req_manager(user)

    if not (can_approve_supervisor or can_approve_manager):
        messages.error(
            request,
            '❌ Access denied. Only Supervisor, Manager, or Superadmin can access this page.'
        )
        return redirect('supervisor:dashboard')

    # Filters
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', '')
    category_filter = request.GET.get('category', '')
    period_filter = request.GET.get('period', '')  # format: YYYY-MM
    # NEW: Tab filter (pending/approved/all)
    tab = request.GET.get('tab', 'pending')

    # Base queryset - berbeda tergantung role dan tab
    if user.is_superuser or user.role == 'superadmin':
        # Superadmin logic
        if tab == 'pending':
            requisitions = IndirectRequisition.objects.filter(
                Q(status='pending_supervisor') | Q(status='pending_manager')
            )
        elif tab == 'approved':
            requisitions = IndirectRequisition.objects.filter(
                status='approved'
            )
        elif tab == 'all':
            requisitions = IndirectRequisition.objects.all()
        else:
            requisitions = IndirectRequisition.objects.filter(
                Q(status='pending_supervisor') | Q(status='pending_manager')
            )
    elif can_approve_manager and not can_approve_supervisor:
        # Pure manager (not superadmin)
        if tab == 'pending':
            requisitions = IndirectRequisition.objects.filter(
                status='pending_manager')
        elif tab == 'approved':
            requisitions = IndirectRequisition.objects.filter(
                status='approved',
                manager_approved_by=user
            )
        elif tab == 'all':
            requisitions = IndirectRequisition.objects.filter(
                Q(status='pending_manager') |
                Q(status='approved', manager_approved_by=user) |
                Q(status='rejected', manager_rejected_by=user)
            )
        else:
            requisitions = IndirectRequisition.objects.filter(
                status='pending_manager')
    else:
        # Supervisor
        if tab == 'pending':
            requisitions = IndirectRequisition.objects.filter(
                status='pending_supervisor')
        elif tab == 'approved':
            # Show reqs approved by this supervisor (either still pending manager or fully approved)
            requisitions = IndirectRequisition.objects.filter(
                supervisor_approved_by=user
            ).exclude(status='rejected_supervisor')
        elif tab == 'all':
            requisitions = IndirectRequisition.objects.filter(
                Q(status='pending_supervisor') |
                Q(supervisor_approved_by=user) |
                Q(status='rejected_supervisor', supervisor_rejected_by=user)
            )
        else:
            requisitions = IndirectRequisition.objects.filter(
                status='pending_supervisor')

    # Apply search filter
    if search_query:
        requisitions = requisitions.filter(
            Q(req_number__icontains=search_query) |
            Q(purpose__icontains=search_query) |
            Q(department__icontains=search_query) |
            Q(created_by_fullname__icontains=search_query)
        )

    # Apply status filter if provided
    if status_filter:
        requisitions = IndirectRequisition.objects.filter(status=status_filter)
        if search_query:
            requisitions = requisitions.filter(
                Q(req_number__icontains=search_query) |
                Q(purpose__icontains=search_query) |
                Q(department__icontains=search_query) |
                Q(created_by_fullname__icontains=search_query)
            )

    # Apply category filter
    if category_filter:
        requisitions = requisitions.filter(category_type=category_filter)

    # Apply period filter
    if period_filter:
        try:
            year, month = period_filter.split('-')
            requisitions = requisitions.filter(
                period_year=int(year),
                period_month=int(month)
            )
        except:
            pass

    requisitions = requisitions.select_related(
        'created_by',
        'supervisor_approved_by', 'manager_approved_by'
    ).prefetch_related('items').order_by('-created_at')

    # Add total_items to each requisition
    requisitions_with_details = []
    for req in requisitions:
        requisitions_with_details.append({
            'requisition': req,
            'total_items': req.items.count(),
        })

    # Stats for tabs
    if user.is_superuser or user.role == 'superadmin':
        stats = {
            'pending': IndirectRequisition.objects.filter(
                Q(status='pending_supervisor') | Q(status='pending_manager')
            ).count(),
            'approved': IndirectRequisition.objects.filter(status='approved').count(),
            'rejected': IndirectRequisition.objects.filter(
                Q(status='rejected_supervisor') | Q(status='rejected')
            ).count(),
        }
    elif can_approve_manager and not can_approve_supervisor:
        stats = {
            'pending': IndirectRequisition.objects.filter(status='pending_manager').count(),
            'approved': IndirectRequisition.objects.filter(
                status='approved',
                manager_approved_by=user
            ).count(),
            'rejected': IndirectRequisition.objects.filter(
                status='rejected',
                manager_rejected_by=user
            ).count(),
        }
    else:
        stats = {
            'pending': IndirectRequisition.objects.filter(status='pending_supervisor').count(),
            'approved': IndirectRequisition.objects.filter(
                supervisor_approved_by=user
            ).exclude(status='rejected_supervisor').count(),
            'rejected': IndirectRequisition.objects.filter(
                status='rejected_supervisor',
                supervisor_rejected_by=user
            ).count(),
        }

    # Overall stats
    all_reqs = IndirectRequisition.objects.all()
    overall_stats = {
        'total': all_reqs.count(),
        'draft': all_reqs.filter(status='draft').count(),
        'pending_supervisor': all_reqs.filter(status='pending_supervisor').count(),
        'pending_manager': all_reqs.filter(status='pending_manager').count(),
        'approved': all_reqs.filter(status='approved').count(),
        'processing': all_reqs.filter(status='processing').count(),
        'rejected_supervisor': all_reqs.filter(status='rejected_supervisor').count(),
        'rejected': all_reqs.filter(status='rejected').count(),
    }

    # Choices for filters
    STATUS_CHOICES = IndirectRequisition.STATUS_CHOICES
    CATEGORY_CHOICES = IndirectRequisition.CATEGORY_TYPE_CHOICES

    context = {
        'requisitions': requisitions_with_details,
        'stats': stats,
        'overall_stats': overall_stats,
        'search_query': search_query,
        'status_filter': status_filter,
        'category_filter': category_filter,
        'period_filter': period_filter,
        'tab': tab,
        'STATUS_CHOICES': STATUS_CHOICES,
        'CATEGORY_CHOICES': CATEGORY_CHOICES,
        'can_approve_supervisor': can_approve_supervisor,
        'can_approve_manager': can_approve_manager,
    }

    return render(request, 'supervisor/indirect_req_approval_list.html', context)


# manutrack/apps/supervisor/views.py
# UPDATE INDIRECT REQUISITION APPROVAL DETAIL

@login_required
def indirect_req_approval_detail(request, req_number):
    """
    Detail Indirect Requisition untuk approval
    UPDATED: Can view both pending and approved requisitions
    """
    from apps.warehouse.models_requisition import IndirectRequisition

    user = request.user

    req = get_object_or_404(
        IndirectRequisition.objects.select_related(
            'created_by',
            'supervisor_approved_by', 'supervisor_rejected_by',
            'manager_approved_by', 'manager_rejected_by',
            'processed_by'
        ),
        req_number=req_number
    )

    items = req.items.select_related('item', 'batch', 'location').all()

    # Permission & approval capability
    can_approve_supervisor = check_can_approve_indirect_req_supervisor(user)
    can_approve_manager = check_can_approve_indirect_req_manager(user)

    # Check if user has permission to view
    allowed_to_view = False

    if user.is_superuser or user.role == 'superadmin':
        allowed_to_view = True
    elif can_approve_supervisor:
        # Supervisor can view if pending supervisor OR if they approved it
        allowed_to_view = (
            req.status == 'pending_supervisor' or
            req.supervisor_approved_by == user or
            req.supervisor_rejected_by == user
        )
    elif can_approve_manager:
        # Manager can view if pending manager OR if they approved it
        allowed_to_view = (
            req.status == 'pending_manager' or
            req.manager_approved_by == user or
            req.manager_rejected_by == user
        )

    if not allowed_to_view:
        messages.error(
            request, '❌ You do not have permission to view this requisition.')
        return redirect('supervisor:indirect_req_approval_list')

    # Determine if current user can approve at current level
    can_approve = False
    approval_level = None

    if req.status == 'pending_supervisor' and can_approve_supervisor:
        can_approve = True
        approval_level = 'supervisor'
    elif req.status == 'pending_manager' and can_approve_manager:
        can_approve = True
        approval_level = 'manager'

    # Build timeline (same as before)
    timeline = []

    # 1. Created
    timeline.append({
        'status': 'draft',
        'label': 'Requisition Created',
        'timestamp': req.created_at,
        'user': req.created_by,
        'completed': True,
        'icon': 'fa-file-alt',
        'color': 'slate',
    })

    # 2. Submitted for Supervisor Approval
    if req.status != 'draft':
        timeline.append({
            'status': 'submitted',
            'label': 'Submitted for Supervisor Approval',
            'timestamp': req.created_at,
            'user': req.created_by,
            'completed': True,
            'icon': 'fa-paper-plane',
            'color': 'amber',
        })

    # 3. Supervisor Approval
    if req.supervisor_approved_by:
        timeline.append({
            'status': 'approved_supervisor',
            'label': 'Approved by Supervisor (Level 1)',
            'timestamp': req.supervisor_approved_at,
            'user': req.supervisor_approved_by,
            'completed': True,
            'icon': 'fa-check-circle',
            'color': 'emerald',
            'notes': req.supervisor_approval_notes,
        })
    elif req.supervisor_rejected_by:
        timeline.append({
            'status': 'rejected_supervisor',
            'label': 'Rejected by Supervisor',
            'timestamp': req.supervisor_rejected_at,
            'user': req.supervisor_rejected_by,
            'completed': True,
            'icon': 'fa-times-circle',
            'color': 'rose',
            'notes': req.supervisor_rejection_reason,
        })
    elif req.status == 'pending_supervisor':
        timeline.append({
            'status': 'pending_supervisor',
            'label': 'Waiting Supervisor Approval (Level 1)',
            'timestamp': None,
            'user': None,
            'completed': False,
            'icon': 'fa-hourglass-half',
            'color': 'yellow',
        })

    # 4. Manager Approval (only if supervisor approved)
    if req.supervisor_approved_by and not req.supervisor_rejected_by:
        if req.manager_approved_by:
            timeline.append({
                'status': 'approved',
                'label': 'Approved by Manager (Level 2 - FINAL)',
                'timestamp': req.manager_approved_at,
                'user': req.manager_approved_by,
                'completed': True,
                'icon': 'fa-check-double',
                'color': 'emerald',
                'notes': req.manager_approval_notes,
            })
        elif req.manager_rejected_by:
            timeline.append({
                'status': 'rejected',
                'label': 'Rejected by Manager',
                'timestamp': req.manager_rejected_at,
                'user': req.manager_rejected_by,
                'completed': True,
                'icon': 'fa-times-circle',
                'color': 'rose',
                'notes': req.manager_rejection_reason,
            })
        elif req.status == 'pending_manager':
            timeline.append({
                'status': 'pending_manager',
                'label': 'Waiting Manager Approval (Level 2)',
                'timestamp': None,
                'user': None,
                'completed': False,
                'icon': 'fa-user-tie',
                'color': 'purple',
            })

    # 5. Processing (if approved by manager)
    if req.status in ['processing', 'completed'] or req.processed_by:
        timeline.append({
            'status': 'processing',
            'label': 'Processing by Warehouse',
            'timestamp': req.processed_at,
            'user': req.processed_by,
            'completed': req.status in ['processing', 'completed'],
            'icon': 'fa-cogs',
            'color': 'blue',
        })

    # 6. Completed
    if req.status == 'completed':
        timeline.append({
            'status': 'completed',
            'label': 'Completed',
            'timestamp': req.processed_at,
            'user': req.processed_by,
            'completed': True,
            'icon': 'fa-check-double',
            'color': 'indigo',
        })

    context = {
        'req': req,
        'items': items,
        'timeline': timeline,
        'can_approve': can_approve,
        'approval_level': approval_level,
        'can_approve_supervisor': can_approve_supervisor,
        'can_approve_manager': can_approve_manager,
    }

    return render(request, 'supervisor/indirect_req_approval_detail.html', context)


@login_required
@require_POST
def indirect_req_approve_action(request, req_number):
    """
    Approve Indirect Requisition
    UPDATED: Handle both supervisor and manager approval
    """
    from apps.warehouse.models_requisition import IndirectRequisition

    user = request.user
    req = get_object_or_404(IndirectRequisition, req_number=req_number)
    notes = request.POST.get('notes', '').strip()

    # Determine approval level
    if req.status == 'pending_supervisor':
        # Supervisor approval (Level 1)
        if not check_can_approve_indirect_req_supervisor(user):
            messages.error(
                request, '❌ Only Supervisor can approve at this level.')
            return redirect('supervisor:indirect_req_approval_detail', req_number=req_number)

        if req.approve_by_supervisor(user, notes):
            messages.success(
                request,
                f'✅ Indirect Requisition {req_number} approved by Supervisor! '
                f'Now pending Manager approval (Level 2).'
            )
        else:
            messages.error(request, f'❌ Failed to approve requisition.')

    elif req.status == 'pending_manager':
        # Manager approval (Level 2 - FINAL)
        if not check_can_approve_indirect_req_manager(user):
            messages.error(
                request, '❌ Only Manager can approve at this level.')
            return redirect('supervisor:indirect_req_approval_detail', req_number=req_number)

        if req.approve_by_manager(user, notes):
            messages.success(
                request,
                f'✅ Indirect Requisition {req_number} FULLY APPROVED by Manager! '
                f'Warehouse can now process this requisition.'
            )
        else:
            messages.error(request, f'❌ Failed to approve requisition.')
    else:
        messages.error(
            request,
            f'❌ Requisition {req_number} is not pending approval (status: {req.get_status_display()}).'
        )

    return redirect('supervisor:indirect_req_approval_list')


@login_required
@require_POST
def indirect_req_reject_action(request, req_number):
    """
    Reject Indirect Requisition
    UPDATED: Handle both supervisor and manager rejection
    """
    from apps.warehouse.models_requisition import IndirectRequisition

    user = request.user
    req = get_object_or_404(IndirectRequisition, req_number=req_number)
    reason = request.POST.get('reason', '').strip()

    if not reason:
        messages.error(request, '❌ Rejection reason is required!')
        return redirect('supervisor:indirect_req_approval_detail', req_number=req_number)

    # Determine rejection level
    if req.status == 'pending_supervisor':
        # Supervisor rejection (Level 1)
        if not check_can_approve_indirect_req_supervisor(user):
            messages.error(
                request, '❌ Only Supervisor can reject at this level.')
            return redirect('supervisor:indirect_req_approval_detail', req_number=req_number)

        if req.reject_by_supervisor(user, reason):
            messages.warning(
                request,
                f'⚠️ Indirect Requisition {req_number} rejected by Supervisor. '
                f'Creator will be notified.'
            )
        else:
            messages.error(request, f'❌ Failed to reject requisition.')

    elif req.status == 'pending_manager':
        # Manager rejection (Level 2)
        if not check_can_approve_indirect_req_manager(user):
            messages.error(request, '❌ Only Manager can reject at this level.')
            return redirect('supervisor:indirect_req_approval_detail', req_number=req_number)

        if req.reject_by_manager(user, reason):
            messages.warning(
                request,
                f'⚠️ Indirect Requisition {req_number} rejected by Manager. '
                f'Creator will be notified.'
            )
        else:
            messages.error(request, f'❌ Failed to reject requisition.')
    else:
        messages.error(
            request,
            f'❌ Requisition {req_number} is not pending approval (status: {req.get_status_display()}).'
        )

    return redirect('supervisor:indirect_req_approval_list')


@login_required
def get_pending_indirect_req_count(request):
    """
    API endpoint untuk badge count Indirect Req pending approval
    UPDATED: Different counts for supervisor vs manager
    """
    from apps.warehouse.models_requisition import IndirectRequisition

    user = request.user

    if user.is_superuser or user.role == 'superadmin':
        # Superadmin sees both levels
        supervisor_count = IndirectRequisition.objects.filter(
            status='pending_supervisor').count()
        manager_count = IndirectRequisition.objects.filter(
            status='pending_manager').count()
        return JsonResponse({
            'supervisor_count': supervisor_count,
            'manager_count': manager_count,
            'total_count': supervisor_count + manager_count
        })
    elif check_can_approve_indirect_req_manager(user):
        # Manager sees only manager level
        count = IndirectRequisition.objects.filter(
            status='pending_manager').count()
        return JsonResponse({'count': count})
    elif check_can_approve_indirect_req_supervisor(user):
        # Supervisor sees only supervisor level
        count = IndirectRequisition.objects.filter(
            status='pending_supervisor').count()
        return JsonResponse({'count': count})
    else:
        return JsonResponse({'count': 0})


# ============================================
# PURCHASE ORDER APPROVAL (UPDATED - MANAGER ONLY)
# ============================================

@login_required
def po_approval_list(request):
    """
    List Purchase Orders untuk Manager
    UPDATED: Show both pending and approved POs with tab filter
    """
    # Permission check - MANAGER ONLY
    if not check_can_approve_po(request.user):
        messages.error(
            request,
            '❌ Access denied. Only Manager can approve Purchase Orders.'
        )
        return redirect('supervisor:dashboard')

    # Filters
    search_query = request.GET.get('search', '')
    supplier_filter = request.GET.get('supplier', '')
    # NEW: Tab filter (pending/approved/all)
    tab = request.GET.get('tab', 'pending')

    # Base queryset berdasarkan tab
    if tab == 'pending':
        pos = PurchaseOrder.objects.filter(status='pending_approval')
    elif tab == 'approved':
        pos = PurchaseOrder.objects.filter(
            status='approved',
            approved_by=request.user  # Only show POs approved by current manager
        )
    elif tab == 'all':
        # Show all POs that current manager has access to
        pos = PurchaseOrder.objects.filter(
            Q(status='pending_approval') |
            Q(status='approved', approved_by=request.user) |
            Q(status='declined', declined_by=request.user)
        )
    else:
        pos = PurchaseOrder.objects.filter(status='pending_approval')

    pos = pos.select_related(
        'gr', 'supplier', 'created_by', 'approved_by').order_by('-created_at')

    # Apply search filter
    if search_query:
        pos = pos.filter(
            Q(po_number__icontains=search_query) |
            Q(gr__gr_number__icontains=search_query) |
            Q(supplier__name__icontains=search_query)
        )

    # Apply supplier filter
    if supplier_filter:
        pos = pos.filter(supplier__code=supplier_filter)

    # Get suppliers for filter
    from apps.warehouse.models import Supplier
    suppliers = Supplier.objects.filter(is_active=True).order_by('name')

    # Add details for each PO
    pos_with_details = []
    for po in pos:
        total_amount = po.items.aggregate(
            total=Sum(F('quantity_ordered') * F('unit_price'))
        )['total'] or 0

        pos_with_details.append({
            'po': po,
            'total_items': po.items.count(),
            'total_amount': total_amount,
        })

    # Stats for tabs
    stats = {
        'pending': PurchaseOrder.objects.filter(status='pending_approval').count(),
        'approved': PurchaseOrder.objects.filter(
            status='approved',
            approved_by=request.user
        ).count(),
        'declined': PurchaseOrder.objects.filter(
            status='declined',
            declined_by=request.user
        ).count(),
    }

    context = {
        'pos': pos_with_details,
        'search_query': search_query,
        'supplier_filter': supplier_filter,
        'suppliers': suppliers,
        'tab': tab,
        'stats': stats,
    }

    return render(request, 'supervisor/po_approval_list.html', context)


@login_required
def po_approval_detail(request, po_number):
    """
    Detail Purchase Order untuk Manager
    UPDATED: Can view both pending and approved POs
    """
    # Permission check - MANAGER ONLY
    if not check_can_approve_po(request.user):
        messages.error(
            request,
            '❌ Access denied. Only Manager can approve Purchase Orders.'
        )
        return redirect('supervisor:dashboard')

    from apps.warehouse.models_requisition import PurchaseOrder
    from django.db.models import Sum, F

    po = get_object_or_404(
        PurchaseOrder.objects.select_related(
            'gr', 'supplier', 'created_by', 'approved_by', 'declined_by'),
        po_number=po_number
    )

    # Manager can view:
    # 1. Pending POs (for approval)
    # 2. POs they approved
    # 3. POs they declined
    allowed_statuses = ['pending_approval',
                        'approved', 'declined', 'partial', 'completed']

    if po.status not in allowed_statuses:
        messages.warning(
            request,
            f'⚠️ Purchase Order {po_number} is not accessible.'
        )
        return redirect('supervisor:po_approval_list')

    # If PO is approved/declined, check if current user did it
    if po.status == 'approved' and po.approved_by != request.user and not (request.user.is_superuser or request.user.role == 'superadmin'):
        messages.warning(
            request,
            f'⚠️ This PO was approved by another manager.'
        )
        return redirect('supervisor:po_approval_list')

    if po.status == 'declined' and po.declined_by != request.user and not (request.user.is_superuser or request.user.role == 'superadmin'):
        messages.warning(
            request,
            f'⚠️ This PO was declined by another manager.'
        )
        return redirect('supervisor:po_approval_list')

    items = po.items.select_related('item').all()

    # Calculate total
    total_amount = po.items.aggregate(
        total=Sum(F('quantity_ordered') * F('unit_price'))
    )['total'] or 0

    # Build dynamic timeline based on PO status
    timeline = []

    # 1. Created
    timeline.append({
        'status': 'draft',
        'label': 'PO Created',
        'timestamp': po.created_at,
        'user': po.created_by,
        'completed': True,
        'icon': 'fa-file-alt',
        'color': 'slate',
    })

    # 2. Submitted
    if po.status != 'draft':
        timeline.append({
            'status': 'submitted',
            'label': 'Submitted for Manager Approval',
            'timestamp': po.created_at,
            'user': po.created_by,
            'completed': True,
            'icon': 'fa-paper-plane',
            'color': 'amber',
        })

    # 3. Approval/Decline Status
    if po.approved_by:
        timeline.append({
            'status': 'approved',
            'label': 'Approved by Manager',
            'timestamp': po.approved_at,
            'user': po.approved_by,
            'completed': True,
            'icon': 'fa-check-circle',
            'color': 'emerald',
            'notes': po.approval_notes,
        })
    elif po.declined_by:
        timeline.append({
            'status': 'declined',
            'label': 'Declined by Manager',
            'timestamp': po.declined_at,
            'user': po.declined_by,
            'completed': True,
            'icon': 'fa-times-circle',
            'color': 'rose',
            'notes': po.decline_reason,
        })
    elif po.status == 'pending_approval':
        timeline.append({
            'status': 'pending_approval',
            'label': 'Waiting Manager Approval',
            'timestamp': None,
            'user': None,
            'completed': False,
            'icon': 'fa-user-tie',
            'color': 'purple',
        })

    # 4. Processing (if approved and has received items)
    if po.status in ['partial', 'completed']:
        timeline.append({
            'status': 'processing',
            'label': 'Goods Receiving',
            'timestamp': None,
            'user': None,
            'completed': True,
            'icon': 'fa-boxes',
            'color': 'blue',
        })

    # 5. Completed
    if po.status == 'completed':
        timeline.append({
            'status': 'completed',
            'label': 'Completed',
            'timestamp': None,
            'user': None,
            'completed': True,
            'icon': 'fa-check-double',
            'color': 'indigo',
        })

    # Determine if user can approve (only if pending)
    can_approve = po.status == 'pending_approval'

    context = {
        'po': po,
        'items': items,
        'total_amount': total_amount,
        'timeline': timeline,
        'can_approve': can_approve,
    }

    return render(request, 'supervisor/po_approval_detail.html', context)


@login_required
def po_approval_export_excel(request):
    """
    Export PO list to Excel (for Manager)
    """
    if not check_can_approve_po(request.user):
        messages.error(request, '❌ Access denied.')
        return redirect('supervisor:dashboard')

    import openpyxl
    from openpyxl.styles import Font, Alignment, PatternFill
    from django.http import HttpResponse
    from apps.warehouse.models_requisition import PurchaseOrder
    from django.db.models import Sum, F

    # Get filters
    tab = request.GET.get('tab', 'approved')

    # Query POs
    if tab == 'approved':
        pos = PurchaseOrder.objects.filter(
            status='approved',
            approved_by=request.user
        ).select_related('gr', 'supplier', 'created_by', 'approved_by').order_by('-approved_at')
    else:
        pos = PurchaseOrder.objects.filter(
            status='pending_approval'
        ).select_related('gr', 'supplier', 'created_by').order_by('-created_at')

    # Create workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"PO {tab.title()}"

    # Header style
    header_fill = PatternFill(start_color="366092",
                              end_color="366092", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")

    # Headers
    headers = ['PO Number', 'PO Date', 'GR Number', 'Supplier',
               'Items', 'Total Amount', 'Created By', 'Created At']
    if tab == 'approved':
        headers.extend(['Approved By', 'Approved At'])

    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col)
        cell.value = header
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')

    # Data
    row = 2
    grand_total = 0

    for po in pos:
        total_amount = po.items.aggregate(
            total=Sum(F('quantity_ordered') * F('unit_price'))
        )['total'] or 0
        grand_total += total_amount

        ws.cell(row=row, column=1).value = po.po_number
        ws.cell(row=row, column=2).value = po.po_date.strftime('%d/%m/%Y')
        ws.cell(row=row, column=3).value = po.gr.gr_number
        ws.cell(row=row, column=4).value = po.supplier.name
        ws.cell(row=row, column=5).value = po.items.count()
        ws.cell(row=row, column=6).value = float(total_amount)
        ws.cell(row=row, column=6).number_format = '#,##0'
        ws.cell(row=row, column=7).value = po.created_by.full_name
        ws.cell(row=row, column=8).value = po.created_at.strftime(
            '%d/%m/%Y %H:%M')

        if tab == 'approved':
            ws.cell(
                row=row, column=9).value = po.approved_by.full_name if po.approved_by else '-'
            ws.cell(row=row, column=10).value = po.approved_at.strftime(
                '%d/%m/%Y %H:%M') if po.approved_at else '-'

        row += 1

    # Grand total
    total_row = row + 1
    ws.cell(row=total_row, column=5).value = "GRAND TOTAL:"
    ws.cell(row=total_row, column=5).font = Font(bold=True)
    ws.cell(row=total_row, column=6).value = float(grand_total)
    ws.cell(row=total_row, column=6).number_format = '#,##0'
    ws.cell(row=total_row, column=6).font = Font(bold=True)

    # Auto-fit columns
    for col in ws.columns:
        max_length = 0
        column = col[0].column_letter
        for cell in col:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(cell.value)
            except:
                pass
        adjusted_width = (max_length + 2)
        ws.column_dimensions[column].width = adjusted_width

    # Prepare response
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    filename = f"PO_{tab}_{request.user.username}_{timezone.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    wb.save(response)
    return response


@login_required
@require_POST
def po_approve_action(request, po_number):
    """
    Approve Purchase Order with Digital Signature
    UPDATED: Manager only action with signature capture
    """
    # Permission check - MANAGER ONLY
    if not check_can_approve_po(request.user):
        messages.error(
            request,
            '❌ Access denied. Only Manager can approve Purchase Orders.'
        )
        return redirect('supervisor:po_approval_list')

    from apps.warehouse.models_requisition import PurchaseOrder

    po = get_object_or_404(PurchaseOrder, po_number=po_number)

    # Check if PO is in correct status
    if po.status != 'pending_approval':
        messages.error(
            request,
            f'❌ PO {po_number} cannot be approved (status: {po.get_status_display()}).'
        )
        return redirect('supervisor:po_approval_detail', po_number=po_number)

    # ✅ Get and validate signature data
    signature_data = request.POST.get('signature_data', '').strip()

    if not signature_data:
        messages.error(
            request,
            '❌ Digital signature is required for approval. Please sign the document.'
        )
        return redirect('supervisor:po_approval_detail', po_number=po_number)

    # Validate signature format (should be base64 image data)
    if not signature_data.startswith('data:image'):
        messages.error(
            request,
            '❌ Invalid signature format. Please try signing again.'
        )
        return redirect('supervisor:po_approval_detail', po_number=po_number)

    # Validate signature is not empty/blank
    try:
        # Extract base64 data
        if 'base64,' in signature_data:
            base64_str = signature_data.split('base64,')[1]
            # Decode to check if valid
            decoded = base64.b64decode(base64_str)

            # Check if image has reasonable size (not just blank canvas)
            if len(decoded) < 1000:  # Less than 1KB likely means blank/minimal signature
                messages.warning(
                    request,
                    '⚠️ Please provide a clear signature. The signature appears to be blank.'
                )
                return redirect('supervisor:po_approval_detail', po_number=po_number)

    except Exception as e:
        messages.error(
            request,
            f'❌ Invalid signature data: {str(e)}'
        )
        return redirect('supervisor:po_approval_detail', po_number=po_number)

    # Get approval notes (optional)
    notes = request.POST.get('notes', '').strip()

    try:
        # ✅ Save approval signature to PO
        po.approval_signature = signature_data

        # ✅ Approve the PO
        po.status = 'approved'
        po.approved_by = request.user
        po.approved_at = timezone.now()
        po.approval_notes = notes if notes else None

        po.save()

        messages.success(
            request,
            f'✅ Purchase Order {po_number} has been APPROVED by Manager! '
            f'Warehouse can now process goods receipt.'
        )

        return redirect('supervisor:po_approval_list')

    except Exception as e:
        messages.error(
            request,
            f'❌ Failed to approve PO {po_number}: {str(e)}'
        )
        return redirect('supervisor:po_approval_detail', po_number=po_number)


@login_required
@require_POST
def po_decline_action(request, po_number):
    """
    Decline Purchase Order
    UPDATED: Manager only action
    """
    # Permission check - MANAGER ONLY
    if not check_can_approve_po(request.user):
        messages.error(
            request,
            '❌ Access denied. Only Manager can decline Purchase Orders.'
        )
        return redirect('supervisor:po_approval_list')

    from apps.warehouse.models_requisition import PurchaseOrder

    po = get_object_or_404(PurchaseOrder, po_number=po_number)

    if po.status != 'pending_approval':
        messages.error(
            request,
            f'❌ PO {po_number} cannot be declined (status: {po.get_status_display()}).'
        )
        return redirect('supervisor:po_approval_detail', po_number=po_number)

    reason = request.POST.get('reason', '').strip()

    if not reason:
        messages.error(
            request,
            '❌ Decline reason is required.'
        )
        return redirect('supervisor:po_approval_detail', po_number=po_number)

    try:
        # Decline the PO
        po.status = 'declined'
        po.declined_by = request.user
        po.declined_at = timezone.now()
        po.decline_reason = reason

        po.save()

        messages.warning(
            request,
            f'⚠️ Purchase Order {po_number} has been DECLINED by Manager.'
        )

        return redirect('supervisor:po_approval_list')

    except Exception as e:
        messages.error(
            request,
            f'❌ Failed to decline PO {po_number}: {str(e)}'
        )
        return redirect('supervisor:po_approval_detail', po_number=po_number)


@login_required
def po_approval_pdf(request, po_number):
    """
    Generate PDF for approved PO (Manager view)
    ONLY accessible by Manager/Superadmin

    ✅ Supports both view and download mode via query parameter
    - ?download=1 : Download PDF
    - No parameter or ?download=0 : View in browser
    """
    # Permission check - MANAGER ONLY
    if not check_can_approve_po(request.user):
        messages.error(
            request,
            '❌ Access denied. Only Manager can access Purchase Order PDFs.'
        )
        return redirect('supervisor:po_approval_list')

    from apps.warehouse.models_requisition import PurchaseOrder
    from apps.keuangan.pdf_generators import generate_po_pdf

    po = get_object_or_404(PurchaseOrder, po_number=po_number)

    # Manager can only view PDFs of POs they can access
    allowed_statuses = ['pending_approval',
                        'approved', 'declined', 'partial', 'completed']

    if po.status not in allowed_statuses:
        messages.warning(
            request,
            f'⚠️ Purchase Order {po_number} is not accessible.'
        )
        return redirect('supervisor:po_approval_list')

    # Check if manager is the one who approved/declined (unless superadmin)
    if po.status == 'approved' and po.approved_by != request.user:
        if not (request.user.is_superuser or request.user.role == 'superadmin'):
            messages.warning(
                request,
                f'⚠️ This PO was approved by another manager.'
            )
            return redirect('supervisor:po_approval_list')

    if po.status == 'declined' and po.declined_by != request.user:
        if not (request.user.is_superuser or request.user.role == 'superadmin'):
            messages.warning(
                request,
                f'⚠️ This PO was declined by another manager.'
            )
            return redirect('supervisor:po_approval_list')

    # ✅ Generate PDF dengan request object (untuk QR code URL yang benar)
    pdf_data = generate_po_pdf(po, request=request)

    # ✅ Check if download mode or view mode
    download_mode = request.GET.get('download', '0') == '1'

    # Return PDF response
    response = HttpResponse(pdf_data, content_type='application/pdf')

    if download_mode:
        # Download mode - use attachment
        response['Content-Disposition'] = f'attachment; filename="PO-{po.po_number}.pdf"'
    else:
        # View mode - use inline (display in browser)
        response['Content-Disposition'] = f'inline; filename="PO-{po.po_number}.pdf"'

    return response


@login_required
def get_pending_po_count(request):
    """
    API endpoint untuk badge count PO pending approval
    UPDATED: Manager only
    """
    # Manager only
    if not check_can_approve_po(request.user):
        return JsonResponse({'count': 0})

    from apps.warehouse.models_requisition import PurchaseOrder

    count = PurchaseOrder.objects.filter(status='pending_approval').count()

    return JsonResponse({'count': count})

# ANALYTIC DASHBOARD#


@supervisor_required
def analytics_dashboard_v2(request):
    """Main analytics dashboard with 3 tabs"""

    # Get current year for default
    current_year = timezone.now().year

    # Get available years (from first job to current year + 1)
    first_job = Job.objects.order_by('created_at').first()
    if first_job:
        start_year = first_job.created_at.year
    else:
        start_year = current_year

    available_years = list(
        range(start_year, current_year + 2))  # Include next year

    # Get operators for dropdown
    operators = CustomUser.objects.filter(
        role='operator'
    ).order_by('full_name')

    # Get machines for color mapping
    machines = Machine.objects.all().order_by('machine_name')

    context = {
        'current_year': current_year,
        'available_years': available_years,
        'operators': operators,
        'machines': machines,
    }

    return render(request, 'supervisor/analytics_v2.html', context)


# ==================== TAB 1: OVERVIEW MODE ====================

"""
FINAL VERSION - Analytics API
Updated based on confirmation:
- Q1: Use sent_to_production_at for grouping ✓
- Q2: Include ALL jobs (sent OR in_production OR completed)
- Q3: Budget filter by production_completed_at ✓
- Q4: Current features sufficient ✓
"""


@supervisor_required
def api_overview_monthly_production(request):
    """
    API: Monthly production trend - Jobs entering production system
    FINAL: Includes ALL jobs in production (sent/active/completed)
    """
    try:
        year = int(request.GET.get('year', timezone.now().year))

        print(f"[Monthly Production API] Loading data for year: {year}")

        # Query BookBudget - ALL jobs in production system
        # Include: sent_to_production OR in_production OR production_completed
        jobs_query = BookBudget.objects.filter(
            Q(sent_to_production=True) |
            Q(in_production=True) |
            Q(production_completed=True)
        ).filter(
            sent_to_production_at__year=year
        ).select_related('created_by').order_by('sent_to_production_at')

        total_jobs = jobs_query.count()
        print(f"[Monthly Production API] Total jobs found: {total_jobs}")

        # Group by month manually
        monthly_data = defaultdict(lambda: {
            'count': 0,
            'jobs': []
        })

        for job in jobs_query:
            if job.sent_to_production_at:
                month = job.sent_to_production_at.month

                # Determine current status (prioritize highest status)
                if job.production_completed:
                    status = 'COMPLETED'
                    status_color = 'emerald'
                elif job.in_production:
                    status = 'IN PRODUCTION'
                    status_color = 'blue'
                else:
                    status = 'SENT'
                    status_color = 'yellow'

                monthly_data[month]['count'] += 1
                monthly_data[month]['jobs'].append({
                    'job_number': job.job_number,
                    'product_name': job.product_name,
                    'product_category': job.product_category,
                    'total_order': job.total_order,
                    'harga_faktur': job.harga_faktur,
                    'status': status,
                    'status_color': status_color,
                    'sent_at': job.sent_to_production_at.isoformat(),
                    'created_by': job.created_by.full_name if job.created_by else 'N/A'
                })

        # Format for Chart.js (all 12 months)
        months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

        job_counts = []
        job_details = {}

        # Calculate additional metrics
        max_count = 0
        max_month = ''
        total_orders = 0
        total_value = 0

        for month_num in range(1, 13):
            data = monthly_data[month_num]
            count = data['count']
            job_counts.append(count)
            job_details[month_num] = data['jobs']

            # Track max
            if count > max_count:
                max_count = count
                max_month = months[month_num - 1]

            # Calculate totals
            for job in data['jobs']:
                total_orders += job['total_order']
                total_value += job['harga_faktur'] * job['total_order']

        # Calculate status breakdown for the year
        # FIXED: Use same base query to ensure consistency
        base_query = BookBudget.objects.filter(
            Q(sent_to_production=True) |
            Q(in_production=True) |
            Q(production_completed=True)
        ).filter(
            sent_to_production_at__year=year
        )

        status_breakdown = {
            'sent': base_query.filter(
                sent_to_production=True,
                in_production=False,
                production_completed=False
            ).count(),
            'in_production': base_query.filter(
                in_production=True,
                production_completed=False
            ).count(),
            'completed': base_query.filter(
                production_completed=True
            ).count()
        }

        # Format production value
        if total_value >= 1_000_000_000:
            value_display = f"Rp {total_value / 1_000_000_000:.2f}B"
        elif total_value >= 1_000_000:
            value_display = f"Rp {total_value / 1_000_000:.2f}M"
        elif total_value >= 1_000:
            value_display = f"Rp {total_value / 1_000:.2f}K"
        else:
            value_display = f"Rp {total_value:,.0f}"

        print(f"[Monthly Production API] Summary:")
        print(f"  - Total Jobs: {total_jobs}")
        print(f"  - Sent: {status_breakdown['sent']}")
        print(f"  - In Production: {status_breakdown['in_production']}")
        print(f"  - Completed: {status_breakdown['completed']}")
        print(f"  - Max Month: {max_month} ({max_count} jobs)")
        print(f"  - Total Value: {value_display}")

        return JsonResponse({
            'success': True,
            'data': {
                'labels': months,
                'job_counts': job_counts,
                'job_details': job_details,
                'summary': {
                    'total_jobs': total_jobs,
                    'total_orders': total_orders,
                    'total_value': total_value,
                    'value_display': value_display,
                    'avg_per_month': round(total_jobs / 12, 1),
                    'max_month': max_month,
                    'max_count': max_count,
                    'status_breakdown': status_breakdown
                }
            }
        })

    except Exception as e:
        print(f"ERROR in api_overview_monthly_production: {str(e)}")
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


@supervisor_required
def api_overview_machine_utilization(request):
    """
    Machine utilization for selected year
    Filters SavedReport by end_time__year
    """
    try:
        year = int(request.GET.get('year', timezone.now().year))
        month = request.GET.get('month')  # Optional

        print(f"[Machine Util API] Year: {year}, Month: {month}")

        # Base query for finished reports in selected year
        reports_query = SavedReport.objects.filter(
            machine__isnull=False,
            end_time__year=year
        )

        # Filter by specific month if clicked
        if month:
            month_num = int(month)
            reports_query = reports_query.filter(end_time__month=month_num)
            print(f"[Machine Util API] Filtering month: {month_num}")

        # Group by machine
        machine_stats = defaultdict(lambda: {
            'hours': 0,
            'jobs': 0,
            'machine_name': '',
            'machine_rate': 0
        })

        for report in reports_query:
            if report.machine:
                machine_id = report.machine_id
                machine_stats[machine_id]['machine_name'] = report.machine.machine_name
                machine_stats[machine_id]['machine_rate'] = float(
                    report.machine.machine_rates)
                machine_stats[machine_id]['hours'] += report.durasi / 60.0
                machine_stats[machine_id]['jobs'] += 1

        # Sort by hours descending
        sorted_machines = sorted(
            machine_stats.items(),
            key=lambda x: x[1]['hours'],
            reverse=True
        )

        # Prepare data
        labels = []
        hours = []
        job_counts = []
        rates = []

        for machine_id, stats in sorted_machines:
            labels.append(stats['machine_name'])
            hours.append(round(stats['hours'], 1))
            job_counts.append(stats['jobs'])
            rates.append(stats['machine_rate'])

        total_hours = sum(hours)
        total_jobs = sum(job_counts)

        print(
            f"[Machine Util API] Machines: {len(labels)}, Total Hours: {total_hours:.1f}")

        return JsonResponse({
            'success': True,
            'data': {
                'labels': labels,
                'hours': hours,
                'job_counts': job_counts,
                'rates': rates,
                'summary': {
                    'total_machines': len(labels),
                    'total_hours': round(total_hours, 1),
                    'total_jobs': total_jobs,
                    'avg_hours_per_machine': round(total_hours / len(labels), 1) if len(labels) > 0 else 0
                }
            }
        })

    except Exception as e:
        print(f"ERROR in api_overview_machine_utilization: {str(e)}")
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


@supervisor_required
def api_overview_budget_summary(request):
    """
    Budget vs Actual for selected year
    Filters by production_completed_at__year
    """
    try:
        year = int(request.GET.get('year', timezone.now().year))

        print(f"[Budget Summary API] Loading data for year: {year}")

        # Get budgets for jobs completed in selected year
        budgets = BookBudget.objects.filter(
            production_completed=True,
            production_completed_at__year=year
        )

        budget_count = budgets.count()
        print(f"[Budget Summary API] Budgets found: {budget_count}")

        # Aggregate budget data
        budget_summary = budgets.aggregate(
            total_material=Sum('biaya_bahan'),
            total_labor=Sum('biaya_tenaga_kerja'),
            total_overhead=Sum(F('biaya_overhead') + F('biaya_redaksional')),
            total_budget=Sum('hpp')
        )

        # Get actual costs for same jobs
        from apps.keuangan.models import COGMActualResult

        job_numbers = budgets.values_list('job_number', flat=True)
        actuals = COGMActualResult.objects.filter(
            job_number__in=job_numbers
        )

        actual_count = actuals.count()
        print(f"[Budget Summary API] Actuals found: {actual_count}")

        actual_summary = actuals.aggregate(
            total_material=Sum('actual_material_cost'),
            total_labor=Sum('actual_labor_cost'),
            total_overhead=Sum('actual_overhead_cost'),
            total_actual=Sum('actual_total_cost')
        )

        # Format data
        categories = ['Material', 'Labor', 'Overhead']
        budget_data = [
            float(budget_summary['total_material'] or 0),
            float(budget_summary['total_labor'] or 0),
            float(budget_summary['total_overhead'] or 0),
        ]
        actual_data = [
            float(actual_summary['total_material'] or 0),
            float(actual_summary['total_labor'] or 0),
            float(actual_summary['total_overhead'] or 0),
        ]

        # Calculate totals and variance
        total_budget = float(budget_summary['total_budget'] or 0)
        total_actual = float(actual_summary['total_actual'] or 0)
        variance = total_actual - total_budget
        variance_pct = (variance / total_budget *
                        100) if total_budget > 0 else 0

        # Determine status
        if abs(variance_pct) <= 5:
            status = 'on_target'
            status_color = 'emerald'
            status_label = 'On Target'
        elif variance < 0:
            status = 'under_budget'
            status_color = 'blue'
            status_label = 'Under Budget'
        else:
            status = 'over_budget'
            status_color = 'rose'
            status_label = 'Over Budget'

        print(
            f"[Budget Summary API] Budget: Rp {total_budget:,.0f}, Actual: Rp {total_actual:,.0f}")
        print(
            f"[Budget Summary API] Variance: {variance_pct:.1f}% ({status_label})")

        return JsonResponse({
            'success': True,
            'data': {
                'categories': categories,
                'budget': budget_data,
                'actual': actual_data,
                'summary': {
                    'total_budget': total_budget,
                    'total_actual': total_actual,
                    'variance': variance,
                    'variance_pct': round(variance_pct, 1),
                    'status': status,
                    'status_color': status_color,
                    'status_label': status_label,
                    'budget_count': budget_count,
                    'actual_count': actual_count
                }
            }
        })

    except Exception as e:
        print(f"ERROR in api_overview_budget_summary: {str(e)}")
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


# ==================== TAB 2: JOB ANALYSIS MODE ====================

@supervisor_required
def api_job_analysis(request):
    """
    API: Comprehensive job analysis
    Returns: All metrics for specific job
    """
    try:
        search_term = request.GET.get('search', '').strip()

        if not search_term:
            return JsonResponse({
                'success': False,
                'error': 'Search term required'
            }, status=400)

        print(f"DEBUG Job Analysis - Search: {search_term}")

        # Try to find job by job_number or item_name
        job = None
        try:
            job = Job.objects.get(job_number__iexact=search_term)
        except Job.DoesNotExist:
            # Try by item name
            jobs = Job.objects.filter(item_name__icontains=search_term)
            if jobs.count() == 1:
                job = jobs.first()
            elif jobs.count() > 1:
                # Multiple jobs found
                job_list = [{
                    'job_number': j.job_number,
                    'item_name': j.item_name,
                    'status': j.status
                } for j in jobs[:10]]
                return JsonResponse({
                    'success': False,
                    'multiple': True,
                    'jobs': job_list,
                    'message': f'Found {jobs.count()} jobs. Please select specific job number.'
                })
            else:
                return JsonResponse({
                    'success': False,
                    'error': f'Job not found: {search_term}'
                }, status=404)

        if not job:
            return JsonResponse({
                'success': False,
                'error': f'Job not found: {search_term}'
            }, status=404)

        print(f"DEBUG Job Analysis - Found job: {job.job_number}")

        # Get all reports for this job
        reports = SavedReport.objects.filter(
            job_number=job.job_number
        ).select_related('operator', 'machine', 'non_operator_job_type')

        # 1. Machine Utilization
        machine_util = defaultdict(lambda: {
            'hours': 0,
            'jobs': 0,
            'hasil': 0,
            'rate': 0,
            'avg_speed_rate': 0
        })

        for report in reports.filter(machine__isnull=False):
            m_id = report.machine_id
            machine_util[m_id]['machine_name'] = report.machine.machine_name
            machine_util[m_id]['hours'] += report.durasi / 60.0
            machine_util[m_id]['jobs'] += 1
            machine_util[m_id]['rate'] = float(report.machine.machine_rates)
            machine_util[m_id]['avg_speed_rate'] = float(
                report.machine.average_speed_rate)

            # Calculate hasil
            if report.result_type == 'pel':
                pel_items = report.result_detail.get('pel_items', [])
                machine_util[m_id]['hasil'] += sum(item['value']
                                                   for item in pel_items)
            elif report.result_value:
                machine_util[m_id]['hasil'] += float(report.result_value)

        machine_data = []
        for m_id, data in machine_util.items():
            # Calculate performance
            actual_speed = data['hasil'] / \
                data['hours'] if data['hours'] > 0 else 0
            expected_speed = data['avg_speed_rate']
            performance_pct = (actual_speed / expected_speed *
                               100) if expected_speed > 0 else 0

            machine_data.append({
                'machine_name': data['machine_name'],
                'hours': round(data['hours'], 2),
                'jobs': data['jobs'],
                'hasil': data['hasil'],
                'actual_speed': round(actual_speed, 2),
                'expected_speed': expected_speed,
                'performance_pct': round(performance_pct, 1),
                'cost': round(data['hours'] * data['rate'], 2)
            })

        # 2. Operator Utilization (per machine)
        operator_util = defaultdict(lambda: defaultdict(lambda: {
            'hours': 0,
            'hasil': 0
        }))

        for report in reports.filter(machine__isnull=False):
            op_name = report.operator_name
            m_name = report.machine.machine_name
            operator_util[op_name][m_name]['hours'] += report.durasi / 60.0

            if report.result_type == 'pel':
                pel_items = report.result_detail.get('pel_items', [])
                operator_util[op_name][m_name]['hasil'] += sum(
                    item['value'] for item in pel_items)
            elif report.result_value:
                operator_util[op_name][m_name]['hasil'] += float(
                    report.result_value)

        operator_data = []
        for op_name, machines in operator_util.items():
            for m_name, data in machines.items():
                operator_data.append({
                    'operator_name': op_name,
                    'machine_name': m_name,
                    'hours': round(data['hours'], 2),
                    'hasil': data['hasil']
                })

        # 3. Non-Operator Job Type Utilization
        non_op_util = defaultdict(lambda: {
            'hours': 0,
            'jobs': 0,
            'workers': set(),
            'avg_speed_rate': 0
        })

        for report in reports.filter(non_operator_job_type__isnull=False):
            job_type = report.non_operator_job_type.job_type_name
            non_op_util[job_type]['hours'] += report.durasi / 60.0
            non_op_util[job_type]['jobs'] += 1
            non_op_util[job_type]['workers'].add(report.operator_name)
            non_op_util[job_type]['avg_speed_rate'] = float(
                report.non_operator_job_type.average_speed_rate)

        non_op_data = []
        for job_type, data in non_op_util.items():
            non_op_data.append({
                'job_type': job_type,
                'hours': round(data['hours'], 2),
                'jobs': data['jobs'],
                'workers': list(data['workers']),
                'worker_count': len(data['workers']),
                'avg_speed_rate': data['avg_speed_rate']
            })

        # 4. Waste Analysis
        waste_data = []
        thresholds = JobWasteThreshold.objects.filter(
            job=job
        ).select_related('workflow_step')

        for threshold in thresholds:
            step = threshold.workflow_step

            # Get actual from reports
            machine_ids = list(step.machines.values_list('id', flat=True))
            job_type_ids = list(
                step.non_operator_job_types.values_list('id', flat=True))

            step_reports = reports.filter(
                Q(machine_id__in=machine_ids) |
                Q(non_operator_job_type_id__in=job_type_ids)
            )

            total_actual = 0
            for report in step_reports:
                if report.result_type == 'pel':
                    pel_items = report.result_detail.get('pel_items', [])
                    total_actual += sum(item['value'] for item in pel_items)
                elif report.result_value:
                    total_actual += float(report.result_value)

            expected = float(threshold.threshold_value)
            variance = total_actual - expected
            variance_pct = (variance / expected * 100) if expected > 0 else 0

            waste_data.append({
                'step_name': step.step_name,
                'threshold': expected,
                'actual': total_actual,
                'variance': variance,
                'variance_pct': round(variance_pct, 1),
                'status': 'over' if variance > 0 else 'under'
            })

        # 5. Budget vs Actual for this job
        budget_data = None
        try:
            budget = BookBudget.objects.get(job_number=job.job_number)

            # Try to get actual
            from apps.keuangan.models import COGMActualResult
            try:
                actual = COGMActualResult.objects.get(
                    job_number=job.job_number)
                budget_data = {
                    'budget': {
                        'material': budget.biaya_bahan,
                        'labor': budget.biaya_tenaga_kerja,
                        'overhead': budget.biaya_overhead + budget.biaya_redaksional,
                        'total': budget.hpp
                    },
                    'actual': {
                        'material': float(actual.actual_material_cost),
                        'labor': float(actual.actual_labor_cost),
                        'overhead': float(actual.actual_overhead_cost),
                        'total': float(actual.actual_total_cost)
                    }
                }
            except:
                # Budget only
                budget_data = {
                    'budget': {
                        'material': budget.biaya_bahan,
                        'labor': budget.biaya_tenaga_kerja,
                        'overhead': budget.biaya_overhead + budget.biaya_redaksional,
                        'total': budget.hpp
                    },
                    'actual': None
                }
        except BookBudget.DoesNotExist:
            pass

        # Job basic info
        job_info = {
            'job_number': job.job_number,
            'item_name': job.item_name,
            'product_name': job.get_product_name(),
            'status': job.status,
            'orders': job.orders,
            'oplagh': job.oplagh,
            'hasil': job.hasil or 0,
            'created_at': job.created_at.isoformat() if job.created_at else None,
            'completed_at': job.completed_at.isoformat() if job.completed_at else None,
        }

        return JsonResponse({
            'success': True,
            'data': {
                'job_info': job_info,
                'machine_utilization': machine_data,
                'operator_utilization': operator_data,
                'non_operator_utilization': non_op_data,
                'waste_analysis': waste_data,
                'budget': budget_data
            }
        })

    except Exception as e:
        print(f"ERROR in api_job_analysis: {str(e)}")
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


# ==================== TAB 3: OPERATOR PERFORMANCE MODE ====================

@supervisor_required
def api_operator_performance(request):
    """
    API: Individual operator performance analysis
    UPDATED: Follow admin_produksi logic with analyze_by and role_as
    """
    try:
        operator_id = request.GET.get('operator_id')
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')
        analyze_by = request.GET.get(
            'analyze_by', 'machine')  # machine or non_operator
        role_as = request.GET.get('role_as', 'head')  # head or assistant

        if not operator_id:
            return JsonResponse({
                'success': False,
                'error': 'Operator ID required'
            }, status=400)

        print(
            f"DEBUG Operator Performance - ID: {operator_id}, Analyze By: {analyze_by}, Role: {role_as}")

        # Get operator
        try:
            operator = CustomUser.objects.get(id=operator_id, role='operator')
        except CustomUser.DoesNotExist:
            return JsonResponse({
                'success': False,
                'error': 'Operator not found'
            }, status=404)

        # Parse dates
        if start_date and end_date:
            try:
                start_dt = datetime.fromisoformat(start_date.replace('T', ' '))
                end_dt = datetime.fromisoformat(end_date.replace('T', ' '))
            except ValueError:
                # Fallback to date only
                start_dt = timezone.make_aware(
                    datetime.strptime(start_date, '%Y-%m-%d'))
                end_dt = timezone.make_aware(datetime.strptime(
                    end_date, '%Y-%m-%d') + timedelta(days=1))
        else:
            # Default last 30 days
            end_dt = timezone.now()
            start_dt = end_dt - timedelta(days=30)

        # ========== QUERY SAVED REPORTS ==========
        if role_as == 'head':
            # Get reports where user is HEAD OPERATOR
            reports = SavedReport.objects.filter(
                operator_id=operator_id,
                end_time__gte=start_dt,
                end_time__lte=end_dt
            )
        else:
            # Get reports where user is ASSISTANT
            reports = SavedReport.objects.filter(
                end_time__gte=start_dt,
                end_time__lte=end_dt,
                assistant_data__isnull=False
            ).exclude(assistant_data=[])

            # Filter reports where selected_operator is in assistant_data
            assistant_reports = []
            for report in reports:
                if isinstance(report.assistant_data, list):
                    for asst in report.assistant_data:
                        if asst.get('id') == int(operator_id):
                            assistant_reports.append(report)
                            break

            reports = assistant_reports

        # ========== ANALYZE BY MACHINE ==========
        if analyze_by == 'machine':
            machine_data = {}

            for report in reports:
                if not report.machine:
                    continue

                machine_id = report.machine.id
                machine_name = report.machine.machine_name

                if machine_id not in machine_data:
                    machine_data[machine_id] = {
                        'machine_name': machine_name,
                        'machine_rate': float(report.machine.average_speed_rate or 0),
                        'total_hasil': 0,
                        'total_durasi_minutes': 0,
                        'report_count': 0,
                        'cost_rate': float(report.machine.machine_rates or 0)
                    }

                # Calculate hasil
                hasil_value = 0
                if report.result_type == 'pel':
                    pel_items = report.result_detail.get('pel_items', [])
                    hasil_value = sum(item.get('value', 0)
                                      for item in pel_items)
                elif report.result_value:
                    hasil_value = float(report.result_value)

                # Get duration based on role
                if role_as == 'assistant':
                    # Get assistant's duration
                    durasi = 0
                    for asst in report.assistant_data:
                        if asst.get('id') == int(operator_id):
                            durasi = asst.get('duration', 0)
                            break
                else:
                    durasi = report.durasi

                machine_data[machine_id]['total_hasil'] += hasil_value
                machine_data[machine_id]['total_durasi_minutes'] += durasi
                machine_data[machine_id]['report_count'] += 1

            # Calculate performance metrics
            analysis_results = []
            for machine_id, data in machine_data.items():
                if data['total_durasi_minutes'] > 0:
                    # Convert minutes to hours
                    total_hours = data['total_durasi_minutes'] / 60

                    # Actual performance (hasil per hour)
                    actual_performance = data['total_hasil'] / \
                        total_hours if total_hours > 0 else 0

                    # Expected performance (machine rate)
                    expected_performance = data['machine_rate']

                    # Performance percentage
                    if expected_performance > 0:
                        performance_percentage = (
                            actual_performance / expected_performance) * 100
                    else:
                        performance_percentage = 0

                    # Calculate cost
                    total_cost = total_hours * data['cost_rate']

                    analysis_results.append({
                        'name': data['machine_name'],
                        'actual_performance': round(actual_performance, 2),
                        'expected_performance': expected_performance,
                        'performance_percentage': round(performance_percentage, 2),
                        'total_hasil': data['total_hasil'],
                        'total_hours': round(total_hours, 2),
                        'report_count': data['report_count'],
                        'rate_per_hour': data['cost_rate'],
                        'total_cost': round(total_cost, 2),
                        'status': 'good' if performance_percentage >= 80 else 'warning' if performance_percentage >= 60 else 'poor'
                    })

            analysis_data = {
                'type': 'machine',
                'results': sorted(analysis_results, key=lambda x: x['performance_percentage'], reverse=True)
            }

        # ========== ANALYZE BY NON-OPERATOR JOB TYPE ==========
        elif analyze_by == 'non_operator':
            job_type_data = {}

            for report in reports:
                if not report.non_operator_job_type:
                    continue

                job_type_id = report.non_operator_job_type.id
                job_type_name = report.non_operator_job_type.job_type_name

                if job_type_id not in job_type_data:
                    job_type_data[job_type_id] = {
                        'job_type_name': job_type_name,
                        'job_type_rate': float(report.non_operator_job_type.average_speed_rate or 0),
                        'total_hasil': 0,
                        'total_durasi_minutes': 0,
                        'report_count': 0
                    }

                # Calculate hasil
                hasil_value = 0
                if report.result_type == 'pel':
                    pel_items = report.result_detail.get('pel_items', [])
                    hasil_value = sum(item.get('value', 0)
                                      for item in pel_items)
                elif report.result_value:
                    hasil_value = float(report.result_value)

                # Get duration based on role
                if role_as == 'assistant':
                    durasi = 0
                    for asst in report.assistant_data:
                        if asst.get('id') == int(operator_id):
                            durasi = asst.get('duration', 0)
                            break
                else:
                    durasi = report.durasi

                job_type_data[job_type_id]['total_hasil'] += hasil_value
                job_type_data[job_type_id]['total_durasi_minutes'] += durasi
                job_type_data[job_type_id]['report_count'] += 1

            # Calculate performance metrics
            analysis_results = []
            for job_type_id, data in job_type_data.items():
                if data['total_durasi_minutes'] > 0:
                    total_hours = data['total_durasi_minutes'] / 60
                    actual_performance = data['total_hasil'] / \
                        total_hours if total_hours > 0 else 0
                    expected_performance = data['job_type_rate']

                    if expected_performance > 0:
                        performance_percentage = (
                            actual_performance / expected_performance) * 100
                    else:
                        performance_percentage = 0

                    analysis_results.append({
                        'name': data['job_type_name'],
                        'actual_performance': round(actual_performance, 2),
                        'expected_performance': expected_performance,
                        'performance_percentage': round(performance_percentage, 2),
                        'total_hasil': data['total_hasil'],
                        'total_hours': round(total_hours, 2),
                        'report_count': data['report_count'],
                        'status': 'good' if performance_percentage >= 80 else 'warning' if performance_percentage >= 60 else 'poor'
                    })

            analysis_data = {
                'type': 'non_operator',
                'results': sorted(analysis_results, key=lambda x: x['performance_percentage'], reverse=True)
            }

        # Calculate summary
        if analysis_data['results']:
            total_hours = sum(r['total_hours']
                              for r in analysis_data['results'])
            total_hasil = sum(r['total_hasil']
                              for r in analysis_data['results'])
            total_jobs = sum(r['report_count']
                             for r in analysis_data['results'])
        else:
            total_hours = 0
            total_hasil = 0
            total_jobs = 0

        # Operator info
        operator_info = {
            'id': operator.id,
            'full_name': operator.full_name,
            'username': operator.username,
            'rate': float(operator.rate) if operator.rate else 0,
        }

        return JsonResponse({
            'success': True,
            'data': {
                'operator_info': operator_info,
                'analyze_by': analyze_by,
                'role_as': role_as,
                'analysis': analysis_data,
                'summary': {
                    'total_hours': round(total_hours, 2),
                    'total_jobs': total_jobs,
                    'total_hasil': total_hasil,
                    'avg_hours_per_job': round(total_hours / total_jobs, 2) if total_jobs > 0 else 0
                }
            }
        })

    except Exception as e:
        print(f"ERROR in api_operator_performance: {str(e)}")
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


# ==================== TEAMS MANAGEMENT ====================
# this is production teams#
@login_required
def teams_list(request):
    """View list of team members (operators) with stats"""

    # Check access: only manager and supervisor
    if request.user.role not in ['manager', 'supervisor', 'superadmin'] and not request.user.is_superuser:
        messages.error(
            request, 'You do not have permission to access this page.')
        return redirect('supervisor:dashboard')

    # Get all operators
    operators = CustomUser.objects.filter(
        role='operator',
        status='active'
    ).order_by('full_name')

    # Calculate stats for each operator
    team_data = []
    for operator in operators:
        # Count unique jobs
        unique_jobs = SavedReport.objects.filter(
            operator=operator
        ).values_list('job_number', flat=True).distinct().count()

        # Count total completed sessions/tasks
        total_tasks = SavedReport.objects.filter(
            operator=operator
        ).count()

        team_data.append({
            'user': operator,
            'projects': unique_jobs,
            'tasks': total_tasks,
        })

    context = {
        'team_data': team_data,
    }

    return render(request, 'supervisor/teams_list.html', context)


@login_required
def team_member_profile(request, user_id):
    """View detailed profile of team member"""

    # Check access
    if request.user.role not in ['manager', 'supervisor', 'superadmin'] and not request.user.is_superuser:
        messages.error(
            request, 'You do not have permission to access this page.')
        return redirect('supervisor:dashboard')

    # Get operator
    operator = get_object_or_404(CustomUser, id=user_id, role='operator')

    # Get stats
    unique_jobs = SavedReport.objects.filter(
        operator=operator
    ).values_list('job_number', flat=True).distinct().count()

    total_tasks = SavedReport.objects.filter(
        operator=operator
    ).count()

    # ✅ UPDATED: Recent activity for OVERVIEW tab (today only, max 3)
    from datetime import timedelta, datetime
    today_start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)

    recent_reports_overview = SavedReport.objects.filter(
        operator=operator,
        end_time__gte=today_start
    ).select_related('machine', 'non_operator_job_type').order_by('-end_time')[:3]

    # ✅ NEW: Activities for ACTIVITIES tab with filters
    activity_filter = request.GET.get('activity_filter', 'today')

    if activity_filter == 'today':
        # Today: all data from today
        activities = SavedReport.objects.filter(
            operator=operator,
            end_time__gte=today_start
        ).select_related('machine', 'non_operator_job_type').order_by('-end_time')

    elif activity_filter == 'yesterday':
        # Yesterday: all data from yesterday
        yesterday_start = today_start - timedelta(days=1)
        yesterday_end = today_start
        activities = SavedReport.objects.filter(
            operator=operator,
            end_time__gte=yesterday_start,
            end_time__lt=yesterday_end
        ).select_related('machine', 'non_operator_job_type').order_by('-end_time')

    elif activity_filter == 'last_week':
        # Last week: max 15 data from last 7 days
        seven_days_ago = today_start - timedelta(days=7)
        activities = SavedReport.objects.filter(
            operator=operator,
            end_time__gte=seven_days_ago
        ).select_related('machine', 'non_operator_job_type').order_by('-end_time')[:15]

    else:
        # Default to today
        activities = SavedReport.objects.filter(
            operator=operator,
            end_time__gte=today_start
        ).select_related('machine', 'non_operator_job_type').order_by('-end_time')

    # Get documents uploaded by operator
    uploaded_by_operator = UserDocument.objects.filter(
        user=operator,
        uploaded_by=operator
    ).order_by('-created_at')

    # Get documents sent to operator by supervisor/manager
    received_documents = UserDocument.objects.filter(
        user=operator
    ).exclude(
        uploaded_by=operator
    ).select_related('uploaded_by').order_by('-created_at')

    context = {
        'operator': operator,
        'unique_jobs': unique_jobs,
        'total_tasks': total_tasks,
        'recent_reports_overview': recent_reports_overview,  # ✅ RENAMED untuk overview
        'activities': activities,  # ✅ NEW untuk activities tab
        'activity_filter': activity_filter,  # ✅ NEW untuk active filter button
        'uploaded_by_operator': uploaded_by_operator,
        'received_documents': received_documents,
        'profile_completion': operator.get_profile_completion(),
    }

    return render(request, 'supervisor/team_member_profile.html', context)


@login_required
@require_POST
def team_upload_document(request, user_id):
    """Upload document to team member (operator)"""

    # Check access
    if request.user.role not in ['manager', 'supervisor', 'superadmin'] and not request.user.is_superuser:
        messages.error(
            request, 'You do not have permission to perform this action.')
        return redirect('supervisor:dashboard')

    operator = get_object_or_404(CustomUser, id=user_id, role='operator')

    # Validate inputs
    title = request.POST.get('title', '').strip()
    category = request.POST.get('category', '').strip()
    description = request.POST.get('description', '').strip()
    file = request.FILES.get('file')

    if not title or not category or not file:
        messages.error(request, 'Title, category, and file are required.')
        return redirect('supervisor:team_member_profile', user_id=user_id)

    # Validate file size (8MB)
    if file.size > 8 * 1024 * 1024:
        messages.error(request, 'File size cannot exceed 8MB.')
        return redirect('supervisor:team_member_profile', user_id=user_id)

    # Validate file extension
    import os
    ext = os.path.splitext(file.name)[1].lower()
    allowed = ['.pdf', '.doc', '.docx', '.xls',
               '.xlsx', '.jpg', '.jpeg', '.png']
    if ext not in allowed:
        messages.error(request, f'File type {ext} is not allowed.')
        return redirect('supervisor:team_member_profile', user_id=user_id)

    # Create document
    doc = UserDocument.objects.create(
        user=operator,
        title=title,
        category=category,
        file=file,
        description=description,
        file_size=file.size,
        uploaded_by=request.user  # supervisor/manager
    )

    messages.success(
        request, f'Document "{title}" has been sent to {operator.full_name}.')
    return redirect('supervisor:team_member_profile', user_id=user_id)


@login_required
@require_POST
def team_delete_document(request, doc_id):
    """Delete document (only uploader can delete)"""

    doc = get_object_or_404(UserDocument, id=doc_id)

    # Check permission: only uploader can delete
    if doc.uploaded_by != request.user:
        messages.error(
            request, 'You can only delete documents that you uploaded.')
        return redirect('supervisor:team_member_profile', user_id=doc.user.id)

    operator_id = doc.user.id
    doc_title = doc.title

    # Delete file from storage
    if doc.file:
        doc.file.delete()

    doc.delete()

    messages.success(request, f'Document "{doc_title}" has been deleted.')
    return redirect('supervisor:team_member_profile', user_id=operator_id)


# ==================== MAINTENANCE TEAMS MANAGEMENT ====================

@login_required
def maintenance_teams_list(request):
    """View list of maintenance team members with stats"""

    # Check access: only manager and supervisor
    if request.user.role not in ['manager', 'supervisor', 'superadmin'] and not request.user.is_superuser:
        messages.error(
            request, 'You do not have permission to access this page.')
        return redirect('supervisor:dashboard')

    # Get maintenance staff (head_maintenance + maintenance)
    from apps.maintenance.models import DailyMaintenanceReport

    maintenance_staff = CustomUser.objects.filter(
        role__in=['head_maintenance', 'maintenance'],
        status='active'
    ).order_by('full_name')

    # Calculate stats for each maintenance staff
    team_data = []
    for staff in maintenance_staff:
        # Count total reports created
        total_reports = DailyMaintenanceReport.objects.filter(
            reported_by=staff
        ).count()

        # Count reports this month
        from datetime import datetime
        current_month_start = timezone.now().replace(
            day=1, hour=0, minute=0, second=0, microsecond=0)
        monthly_reports = DailyMaintenanceReport.objects.filter(
            reported_by=staff,
            report_date__gte=current_month_start
        ).count()

        team_data.append({
            'user': staff,
            'projects': total_reports,  # Total reports as "projects"
            'tasks': monthly_reports,   # Monthly reports as "tasks"
        })

    context = {
        'team_data': team_data,
    }

    return render(request, 'supervisor/maintenance_teams_list.html', context)


@login_required
def maintenance_team_member_profile(request, user_id):
    """View detailed profile of maintenance team member"""

    # Check access
    if request.user.role not in ['manager', 'supervisor', 'superadmin'] and not request.user.is_superuser:
        messages.error(
            request, 'You do not have permission to access this page.')
        return redirect('supervisor:dashboard')

    # Get maintenance staff
    from apps.maintenance.models import DailyMaintenanceReport

    staff = get_object_or_404(
        CustomUser,
        id=user_id,
        role__in=['head_maintenance', 'maintenance']
    )

    # Get stats
    total_reports = DailyMaintenanceReport.objects.filter(
        reported_by=staff
    ).count()

    from datetime import datetime
    current_month_start = timezone.now().replace(
        day=1, hour=0, minute=0, second=0, microsecond=0)
    monthly_reports = DailyMaintenanceReport.objects.filter(
        reported_by=staff,
        report_date__gte=current_month_start
    ).count()

    # ✅ Recent activity for OVERVIEW tab (today only, max 3)
    from datetime import timedelta
    today_start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)

    recent_reports_overview = DailyMaintenanceReport.objects.filter(
        reported_by=staff,
        report_date__gte=today_start.date()
    ).select_related('machine').order_by('-created_at')[:3]

    # ✅ Activities for ACTIVITIES tab with filters
    activity_filter = request.GET.get('activity_filter', 'today')

    if activity_filter == 'today':
        # Today: all data from today
        activities = DailyMaintenanceReport.objects.filter(
            reported_by=staff,
            report_date__gte=today_start.date()
        ).select_related('machine').order_by('-created_at')

    elif activity_filter == 'yesterday':
        # Yesterday: all data from yesterday
        yesterday = (today_start - timedelta(days=1)).date()
        activities = DailyMaintenanceReport.objects.filter(
            reported_by=staff,
            report_date=yesterday
        ).select_related('machine').order_by('-created_at')

    elif activity_filter == 'last_week':
        # Last week: max 15 data from last 7 days
        seven_days_ago = (today_start - timedelta(days=7)).date()
        activities = DailyMaintenanceReport.objects.filter(
            reported_by=staff,
            report_date__gte=seven_days_ago
        ).select_related('machine').order_by('-created_at')[:15]

    else:
        # Default to today
        activities = DailyMaintenanceReport.objects.filter(
            reported_by=staff,
            report_date__gte=today_start.date()
        ).select_related('machine').order_by('-created_at')

    # Get documents uploaded by staff
    uploaded_by_staff = UserDocument.objects.filter(
        user=staff,
        uploaded_by=staff
    ).order_by('-created_at')

    # Get documents sent to staff by supervisor/manager
    received_documents = UserDocument.objects.filter(
        user=staff
    ).exclude(
        uploaded_by=staff
    ).select_related('uploaded_by').order_by('-created_at')

    context = {
        'staff': staff,
        'unique_jobs': total_reports,
        'total_tasks': monthly_reports,
        'recent_reports_overview': recent_reports_overview,
        'activities': activities,
        'activity_filter': activity_filter,
        'uploaded_by_staff': uploaded_by_staff,
        'received_documents': received_documents,
        'profile_completion': staff.get_profile_completion(),
    }

    return render(request, 'supervisor/maintenance_team_member_profile.html', context)


@login_required
@require_POST
def maintenance_team_upload_document(request, user_id):
    """Upload document to maintenance team member"""

    # Check access
    if request.user.role not in ['manager', 'supervisor', 'superadmin'] and not request.user.is_superuser:
        messages.error(
            request, 'You do not have permission to perform this action.')
        return redirect('supervisor:dashboard')

    staff = get_object_or_404(
        CustomUser,
        id=user_id,
        role__in=['head_maintenance', 'maintenance']
    )

    # Validate inputs
    title = request.POST.get('title', '').strip()
    category = request.POST.get('category', '').strip()
    description = request.POST.get('description', '').strip()
    file = request.FILES.get('file')

    if not title or not category or not file:
        messages.error(request, 'Title, category, and file are required.')
        return redirect('supervisor:maintenance_team_member_profile', user_id=user_id)

    # Validate file size (8MB)
    if file.size > 8 * 1024 * 1024:
        messages.error(request, 'File size cannot exceed 8MB.')
        return redirect('supervisor:maintenance_team_member_profile', user_id=user_id)

    # Validate file extension
    import os
    ext = os.path.splitext(file.name)[1].lower()
    allowed = ['.pdf', '.doc', '.docx', '.xls',
               '.xlsx', '.jpg', '.jpeg', '.png']
    if ext not in allowed:
        messages.error(request, f'File type {ext} is not allowed.')
        return redirect('supervisor:maintenance_team_member_profile', user_id=user_id)

    # Create document
    doc = UserDocument.objects.create(
        user=staff,
        title=title,
        category=category,
        file=file,
        description=description,
        file_size=file.size,
        uploaded_by=request.user
    )

    messages.success(
        request, f'Document "{title}" has been sent to {staff.full_name}.')
    return redirect('supervisor:maintenance_team_member_profile', user_id=user_id)


@login_required
@require_POST
def maintenance_team_delete_document(request, doc_id):
    """Delete document (only uploader can delete)"""

    doc = get_object_or_404(UserDocument, id=doc_id)

    # Check permission: only uploader can delete
    if doc.uploaded_by != request.user:
        messages.error(
            request, 'You can only delete documents that you uploaded.')
        return redirect('supervisor:maintenance_team_member_profile', user_id=doc.user.id)

    staff_id = doc.user.id
    doc_title = doc.title

    # Delete file from storage
    if doc.file:
        doc.file.delete()

    doc.delete()

    messages.success(request, f'Document "{doc_title}" has been deleted.')
    return redirect('supervisor:maintenance_team_member_profile', user_id=staff_id)


# ==================== HEAD DEPARTMENTS TEAMS MANAGEMENT ====================

@login_required
def head_departments_teams_list(request):
    """View list of head department members"""

    # Check access: only manager and superadmin
    if request.user.role not in ['manager', 'superadmin'] and not request.user.is_superuser:
        messages.error(
            request, 'You do not have permission to access this page.')
        return redirect('supervisor:dashboard')

    # Get head department staff
    head_dept_roles = ['supervisor', 'keuangan',
                       'admin', 'warehouse_admin', 'head_maintenance']

    head_dept_staff = CustomUser.objects.filter(
        role__in=head_dept_roles,
        status='active'
    ).order_by('role', 'full_name')

    # Simple list without stats
    team_data = []
    for staff in head_dept_staff:
        team_data.append({
            'user': staff,
        })

    context = {
        'team_data': team_data,
    }

    return render(request, 'supervisor/head_departments_teams_list.html', context)


@login_required
def head_department_member_profile(request, user_id):
    """View detailed profile of head department member"""

    # Check access: only manager and superadmin
    if request.user.role not in ['manager', 'superadmin'] and not request.user.is_superuser:
        messages.error(
            request, 'You do not have permission to access this page.')
        return redirect('supervisor:dashboard')

    # Get head department staff
    head_dept_roles = ['supervisor', 'keuangan',
                       'admin', 'warehouse_admin', 'head_maintenance']

    staff = get_object_or_404(
        CustomUser,
        id=user_id,
        role__in=head_dept_roles
    )

    # Get documents
    uploaded_by_staff = UserDocument.objects.filter(
        user=staff,
        uploaded_by=staff
    ).order_by('-created_at')

    received_documents = UserDocument.objects.filter(
        user=staff
    ).exclude(
        uploaded_by=staff
    ).select_related('uploaded_by').order_by('-created_at')

    context = {
        'staff': staff,
        'uploaded_by_staff': uploaded_by_staff,
        'received_documents': received_documents,
        'profile_completion': staff.get_profile_completion(),
    }

    return render(request, 'supervisor/head_department_member_profile.html', context)


@login_required
@require_POST
def head_dept_upload_document(request, user_id):
    """Upload document to head department member"""

    # Check access: only manager and superadmin
    if request.user.role not in ['manager', 'superadmin'] and not request.user.is_superuser:
        messages.error(
            request, 'You do not have permission to perform this action.')
        return redirect('supervisor:dashboard')

    head_dept_roles = ['supervisor', 'keuangan',
                       'admin', 'warehouse_admin', 'head_maintenance']

    staff = get_object_or_404(
        CustomUser,
        id=user_id,
        role__in=head_dept_roles
    )

    # Validate inputs
    title = request.POST.get('title', '').strip()
    category = request.POST.get('category', '').strip()
    description = request.POST.get('description', '').strip()
    file = request.FILES.get('file')

    if not title or not category or not file:
        messages.error(request, 'Title, category, and file are required.')
        return redirect('supervisor:head_department_member_profile', user_id=user_id)

    # Validate file size (8MB)
    if file.size > 8 * 1024 * 1024:
        messages.error(request, 'File size cannot exceed 8MB.')
        return redirect('supervisor:head_department_member_profile', user_id=user_id)

    # Validate file extension
    import os
    ext = os.path.splitext(file.name)[1].lower()
    allowed = ['.pdf', '.doc', '.docx', '.xls',
               '.xlsx', '.jpg', '.jpeg', '.png']
    if ext not in allowed:
        messages.error(request, f'File type {ext} is not allowed.')
        return redirect('supervisor:head_department_member_profile', user_id=user_id)

    # Create document
    doc = UserDocument.objects.create(
        user=staff,
        title=title,
        category=category,
        file=file,
        description=description,
        file_size=file.size,
        uploaded_by=request.user
    )

    messages.success(
        request, f'Document "{title}" has been sent to {staff.full_name}.')
    return redirect('supervisor:head_department_member_profile', user_id=user_id)


@login_required
@require_POST
def head_dept_delete_document(request, doc_id):
    """Delete document (only uploader can delete)"""

    doc = get_object_or_404(UserDocument, id=doc_id)

    # Check permission: only uploader can delete
    if doc.uploaded_by != request.user:
        messages.error(
            request, 'You can only delete documents that you uploaded.')
        return redirect('supervisor:head_department_member_profile', user_id=doc.user.id)

    staff_id = doc.user.id
    doc_title = doc.title

    # Delete file from storage
    if doc.file:
        doc.file.delete()

    doc.delete()

    messages.success(request, f'Document "{doc_title}" has been deleted.')
    return redirect('supervisor:head_department_member_profile', user_id=staff_id)
