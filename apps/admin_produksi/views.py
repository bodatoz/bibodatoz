from datetime import datetime, timedelta, time
from apps.accounts.models import CustomUser
from apps.supervisor.models import BookBudget
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from .models import DailyWorkSchedule, JobWasteThreshold, Product, ProductField, Job, Machine, NonOperatorJobType, ProductWorkflow, ProductWorkflowStep, ProductionInventory, StockMovement, StockOutBatch, WorkDurationSettings
from django.db.models import Q, Count, Sum, F, Avg
from django.utils import timezone
from django.db import transaction
from apps.operators.models import JobSession, SavedReport
import json
from decimal import Decimal, InvalidOperation
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
import socket
import subprocess
import platform
from django.template.loader import render_to_string


# ==================== HELPER FUNCTIONS ====================


def check_admin_access(request):
    """Helper function to check if user is admin or superadmin"""
    # Menambahkan pengecekan untuk role 'superadmin'
    if request.user.role not in ['admin', 'superadmin']:
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return False
    return True


@login_required
def main_dashboard(request):
    """
    Main Dashboard dengan Live Monitoring & Analytics
    Menampilkan KPI, Charts, Recent Activities
    """
    # ========== KPI CALCULATIONS ==========

    # 1. Jobs Statistics
    total_jobs = Job.objects.count()
    idle_jobs = Job.objects.filter(status='IDLE').count()
    ongoing_jobs = Job.objects.filter(status='ONGOING').count()
    finished_jobs = Job.objects.filter(status='FINISH').count()

    # Jobs dengan deadline < 7 hari
    today = timezone.now().date()
    urgent_deadline = today + timedelta(days=7)
    urgent_jobs = Job.objects.filter(
        deadline__lte=urgent_deadline,
        deadline__gte=today,
        status__in=['IDLE', 'ONGOING']
    ).count()

    # 2. Machine Statistics
    total_machines = Machine.objects.count()
    active_machines = Machine.objects.filter(status='ACTIVE').count()
    inactive_machines = Machine.objects.filter(status='INACTIVE').count()
    maintenance_machines = Machine.objects.filter(status='MAINTENANCE').count()

    # Machine utilization percentage
    machine_utilization = 0
    if total_machines > 0:
        # Get machines currently being used (from ongoing job sessions)
        machines_in_use = JobSession.objects.filter(
            end_time__isnull=True
        ).values('machine').distinct().count()
        machine_utilization = int((machines_in_use / total_machines) * 100)

    # 3. Production Statistics (Last 7 Days)
    last_7_days = today - timedelta(days=7)
    jobs_completed_7days = Job.objects.filter(
        status='FINISH',
        completed_at__date__gte=last_7_days
    ).count()

    # Total hasil produksi 7 hari terakhir
    total_output_7days = Job.objects.filter(
        status='FINISH',
        completed_at__date__gte=last_7_days,
        hasil__isnull=False
    ).aggregate(total=Sum('hasil'))['total'] or 0

    # 4. Inventory Statistics
    total_inventory_items = ProductionInventory.objects.count()
    total_inventory_value = ProductionInventory.objects.aggregate(
        total=Sum('total_value')
    )['total'] or Decimal('0.00')

    low_stock_items = ProductionInventory.objects.filter(
        current_stock__lt=F('initial_quantity') * 0.1,
        current_stock__gt=0
    ).count()

    # 5. Operator Statistics
    total_operators = CustomUser.objects.filter(role='operator').count()

    # Operators currently working (have active job sessions)
    active_operators = JobSession.objects.filter(
        end_time__isnull=True
    ).values('operator').distinct().count()

    # 6. Product Statistics
    total_products = Product.objects.count()
    published_products = Product.objects.filter(status='published').count()

    # ========== CHART DATA ==========

    # Chart 1: Jobs by Status (Pie Chart)
    jobs_by_status = {
        'labels': ['IDLE', 'ONGOING', 'FINISH'],
        'data': [idle_jobs, ongoing_jobs, finished_jobs],
        'colors': ['#94a3b8', '#3b82f6', '#10b981']
    }

    # Chart 2: Production Trend (Last 30 Days - Line Chart)
    production_trend = []
    production_labels = []
    last_30_days = today - timedelta(days=29)

    for i in range(30):
        date = last_30_days + timedelta(days=i)
        count = Job.objects.filter(
            status='FINISH',
            completed_at__date=date
        ).count()
        production_trend.append(count)
        production_labels.append(date.strftime('%d/%m'))

    # Chart 3: Top 5 Products (Bar Chart)
    top_products = Job.objects.values('product_name_snapshot').annotate(
        total=Count('job_number')
    ).order_by('-total')[:5]

    top_products_labels = [p['product_name_snapshot']
                           or 'Unknown' for p in top_products]
    top_products_data = [p['total'] for p in top_products]

    # Chart 4: Daily Production Output (Last 7 Days - Bar Chart)
    daily_output_labels = []
    daily_output_data = []

    for i in range(7):
        date = last_7_days + timedelta(days=i)
        output = Job.objects.filter(
            status='FINISH',
            completed_at__date=date,
            hasil__isnull=False
        ).aggregate(total=Sum('hasil'))['total'] or 0

        daily_output_labels.append(date.strftime('%a %d/%m'))
        daily_output_data.append(output)

    # Chart 5: Machine Status (Doughnut Chart)
    machine_status = {
        'labels': ['Active', 'Inactive', 'Maintenance'],
        'data': [active_machines, inactive_machines, maintenance_machines],
        'colors': ['#10b981', '#ef4444', '#f59e0b']
    }

    # ========== LIVE MONITORING ==========

    # Active Job Sessions (Currently Running)
    active_sessions = JobSession.objects.filter(
        end_time__isnull=True
    ).select_related('operator', 'machine', 'non_operator_job_type').order_by('-start_time')[:20]

    # ========== CONTEXT DATA ==========
    context = {
        # KPIs
        'total_jobs': total_jobs,
        'idle_jobs': idle_jobs,
        'ongoing_jobs': ongoing_jobs,
        'finished_jobs': finished_jobs,
        'urgent_jobs': urgent_jobs,
        'total_machines': total_machines,
        'active_machines': active_machines,
        'inactive_machines': inactive_machines,
        'maintenance_machines': maintenance_machines,
        'machine_utilization': machine_utilization,
        'jobs_completed_7days': jobs_completed_7days,
        'total_output_7days': total_output_7days,
        'total_inventory_items': total_inventory_items,
        'total_inventory_value': total_inventory_value,
        'low_stock_items': low_stock_items,
        'total_operators': total_operators,
        'active_operators': active_operators,
        'total_products': total_products,
        'published_products': published_products,

        # Chart Data (JSON)
        'jobs_by_status': json.dumps(jobs_by_status),
        'production_trend_labels': json.dumps(production_labels),
        'production_trend_data': json.dumps(production_trend),
        'top_products_labels': json.dumps(top_products_labels),
        'top_products_data': json.dumps(top_products_data),
        'daily_output_labels': json.dumps(daily_output_labels),
        'daily_output_data': json.dumps(daily_output_data),
        'machine_status': json.dumps(machine_status),

        # Live Monitoring
        'active_sessions': active_sessions,

        # Current date/time
        'current_date': today,
        'current_time': timezone.now(),
    }

    return render(request, 'admin_produksi/dashboard.html', context)


@login_required
def api_activity_center(request):
    """
    API endpoint untuk load Activity Center content
    Returns: JSON with HTML content and quick stats
    """
    try:
        from django.db.models import Max

        today = timezone.now().date()
        today_start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = timezone.now()

        # ========== ACTIVE OPERATORS COUNT ==========
        active_operators_count = JobSession.objects.filter(
            end_time__isnull=True
        ).count()

        # ========== UNIQUE JOBS BEING WORKED ON (Jobs Today) ==========
        active_sessions = JobSession.objects.filter(
            end_time__isnull=True
        ).select_related('job').values_list('job__job_number', 'job__item_name').distinct()

        unique_jobs_count = active_sessions.count()

        # Build list of unique jobs with item names
        unique_jobs_detail = []
        seen_job_numbers = set()
        for job_number, item_name in active_sessions:
            if job_number not in seen_job_numbers:
                unique_jobs_detail.append({
                    'job_number': job_number,
                    'item_name': item_name
                })
                seen_job_numbers.add(job_number)

        # ========== ACTIVE OPERATORS DETAIL ==========
        active_operators_detail = []
        active_sessions_qs = JobSession.objects.filter(
            end_time__isnull=True
        ).select_related('operator', 'machine', 'non_operator_job_type', 'job')

        for session in active_sessions_qs:
            duration_minutes = session.calculate_duration()
            active_operators_detail.append({
                'operator': session.operator,
                'session': session,
                'duration_minutes': duration_minutes,
                'duration_display': session.get_duration_display(),
                'job_number': session.job.job_number,
                'item_name': session.job.item_name,
                'machine_or_type': session.machine.machine_name if session.machine else session.non_operator_job_type.job_type_name,
            })

        # ========== TODAY'S QUICK STATS ==========
        # Total Reports Completed Today (instead of Jobs Selesai)
        total_reports_today = SavedReport.objects.filter(
            end_time__gte=today_start,
            end_time__lte=today_end
        ).count()

        # ========== TOP PERFORMERS TODAY ==========
        top_performers_today = SavedReport.objects.filter(
            end_time__gte=today_start,
            end_time__lte=today_end
        ).values(
            'operator_id', 'operator_name'
        ).annotate(
            total_duration=Sum('durasi')
        ).order_by('-total_duration')[:5]

        # ========== MOST ACTIVE MACHINES TODAY ==========
        today_machine_usage = SavedReport.objects.filter(
            end_time__gte=today_start,
            end_time__lte=today_end,
            machine__isnull=False
        ).values(
            'machine_id', 'machine_name'
        ).annotate(
            total_duration=Sum('durasi'),
            report_count=Count('id')
        ).order_by('-total_duration')[:5]

        # ========== RECENT ACTIVITY (1 operator = 1 latest data) ==========
        # Get latest completed session per operator
        latest_sessions_per_operator = SavedReport.objects.values('operator').annotate(
            last_session=Max('end_time')
        ).filter(operator__isnull=False)

        recent_activity = []
        for item in latest_sessions_per_operator:
            operator_id = item['operator']
            last_session_time = item['last_session']

            # Get the actual saved report
            report = SavedReport.objects.filter(
                operator_id=operator_id,
                end_time=last_session_time
            ).select_related('operator', 'machine', 'non_operator_job_type').first()

            if report:
                recent_activity.append({
                    'type': 'operator_session',
                    'timestamp': report.end_time,
                    'title': f"{report.job_number}",
                    'description': report.job_data.get('item_name', 'N/A'),
                    'detail': f"{report.get_duration_display()} • {report.get_hasil_display()}",
                    'operator_name': report.operator_name,
                    'machine_or_type': report.machine_name if report.is_operator_job() else report.non_operator_job_type_name,
                    'icon': 'fa-cog' if report.is_operator_job() else 'fa-briefcase',
                    'color': 'green',
                    'time_display': report.end_time.strftime('%H:%M'),
                    'date_display': report.end_time.strftime('%d %b'),
                })

        # Sort by timestamp descending
        recent_activity.sort(key=lambda x: x['timestamp'], reverse=True)

        # ========== RENDER TEMPLATE ==========
        context = {
            'active_operators_count': active_operators_count,
            'unique_jobs_count': unique_jobs_count,
            'unique_jobs_detail': unique_jobs_detail,
            'active_operators_detail': active_operators_detail,
            'total_reports_today': total_reports_today,
            'top_performers_today': top_performers_today,
            'today_machine_usage': today_machine_usage,
            'recent_activity': recent_activity,
        }

        html = render_to_string(
            'admin_produksi/components/activity_center_content.html', context, request=request)

        return JsonResponse({
            'success': True,
            'html': html,
            'active_operators_count': active_operators_count,
            'unique_jobs_count': unique_jobs_count,
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse({
            'success': False,
            'error': str(e)
        }, status=500)


@login_required
def analytic_dashboard(request):
    """
    Analytic Dashboard dengan Multiple Tabs:
    1. Main Tab (Overview)
    2. Operator Performance Analysis
    """

    # ========== GET ALL OPERATORS FOR FILTER ==========
    operators = CustomUser.objects.filter(
        role='operator',
        status='active'
    ).order_by('full_name')

    # ========== MAIN TAB DATA (Simple Overview) ==========
    today = timezone.now().date()
    last_30_days = today - timedelta(days=30)

    # Quick stats for main tab
    total_reports_30days = SavedReport.objects.filter(
        end_time__date__gte=last_30_days
    ).count()

    total_operators_worked = SavedReport.objects.filter(
        end_time__date__gte=last_30_days
    ).values('operator').distinct().count()

    avg_work_duration = SavedReport.objects.filter(
        end_time__date__gte=last_30_days
    ).aggregate(avg=Avg('durasi'))['avg'] or 0

    # Top performers (by total hasil)
    top_performers = SavedReport.objects.filter(
        end_time__date__gte=last_30_days,
        result_type__isnull=False
    ).values(
        'operator_name'
    ).annotate(
        total_work_minutes=Sum('durasi'),
        report_count=Count('id')
    ).order_by('-total_work_minutes')[:5]

    # ========== OPERATOR PERFORMANCE ANALYSIS (Tab 2) ==========
    analysis_data = None
    selected_operator = None
    analyze_by = None
    role_as = None
    date_start = None
    date_end = None

    # Check if form submitted
    if request.method == 'POST' or request.GET.get('operator_id'):
        # Get filter parameters
        operator_id = request.POST.get(
            'operator_id') or request.GET.get('operator_id')
        analyze_by = request.POST.get(
            'analyze_by') or request.GET.get('analyze_by', 'machine')
        role_as = request.POST.get(
            'role_as') or request.GET.get('role_as', 'head')
        date_start_str = request.POST.get(
            'date_start') or request.GET.get('date_start')
        date_end_str = request.POST.get(
            'date_end') or request.GET.get('date_end')

        # Validate operator
        if operator_id:
            try:
                selected_operator = CustomUser.objects.get(
                    id=operator_id, role='operator')

                # Parse dates (timezone-aware)
                if date_start_str:
                    date_start = datetime.strptime(
                        date_start_str, '%Y-%m-%d').date()
                else:
                    date_start = today - timedelta(days=30)

                if date_end_str:
                    date_end = datetime.strptime(
                        date_end_str, '%Y-%m-%d').date()
                else:
                    date_end = today

                # Convert to timezone-aware datetime for filtering
                date_start_dt = timezone.make_aware(
                    datetime.combine(date_start, datetime.min.time()))
                date_end_dt = timezone.make_aware(
                    datetime.combine(date_end, datetime.max.time()))

                # ========== QUERY SAVED REPORTS ==========
                if role_as == 'head':
                    # Get reports where user is HEAD OPERATOR (not assistant)
                    reports = SavedReport.objects.filter(
                        operator=selected_operator,
                        end_time__gte=date_start_dt,
                        end_time__lte=date_end_dt
                    )
                else:
                    # Get reports where user is ASSISTANT
                    # Filter by assistant_data JSON field
                    reports = SavedReport.objects.filter(
                        end_time__gte=date_start_dt,
                        end_time__lte=date_end_dt,
                        assistant_data__isnull=False
                    ).exclude(assistant_data=[])

                    # Filter reports where selected_operator is in assistant_data
                    assistant_reports = []
                    for report in reports:
                        if isinstance(report.assistant_data, list):
                            for asst in report.assistant_data:
                                if asst.get('id') == selected_operator.id:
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
                                'reports': []
                            }

                        # Calculate hasil (handle 'pel' type)
                        hasil_value = 0
                        if report.result_type == 'pel':
                            # Sum dari pel_items
                            pel_items = report.result_detail.get(
                                'pel_items', [])
                            hasil_value = sum(item.get('value', 0)
                                              for item in pel_items)
                        elif report.result_value:
                            hasil_value = float(report.result_value)

                        # Get duration for this report
                        if role_as == 'assistant':
                            # Get assistant's duration from assistant_data
                            for asst in report.assistant_data:
                                if asst.get('id') == selected_operator.id:
                                    durasi = asst.get('duration', 0)
                                    break
                        else:
                            durasi = report.durasi

                        machine_data[machine_id]['total_hasil'] += hasil_value
                        machine_data[machine_id]['total_durasi_minutes'] += durasi
                        machine_data[machine_id]['report_count'] += 1
                        machine_data[machine_id]['reports'].append(report)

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

                            analysis_results.append({
                                'name': data['machine_name'],
                                'actual_performance': round(actual_performance, 2),
                                'expected_performance': expected_performance,
                                'performance_percentage': round(performance_percentage, 2),
                                'total_hasil': data['total_hasil'],
                                'total_hours': round(total_hours, 2),
                                'report_count': data['report_count'],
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
                                'report_count': 0,
                                'reports': []
                            }

                        # Calculate hasil (handle 'pel' type)
                        hasil_value = 0
                        if report.result_type == 'pel':
                            pel_items = report.result_detail.get(
                                'pel_items', [])
                            hasil_value = sum(item.get('value', 0)
                                              for item in pel_items)
                        elif report.result_value:
                            hasil_value = float(report.result_value)

                        # Get duration for this report
                        if role_as == 'assistant':
                            for asst in report.assistant_data:
                                if asst.get('id') == selected_operator.id:
                                    durasi = asst.get('duration', 0)
                                    break
                        else:
                            durasi = report.durasi

                        job_type_data[job_type_id]['total_hasil'] += hasil_value
                        job_type_data[job_type_id]['total_durasi_minutes'] += durasi
                        job_type_data[job_type_id]['report_count'] += 1
                        job_type_data[job_type_id]['reports'].append(report)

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

            except CustomUser.DoesNotExist:
                messages.error(request, 'Operator tidak ditemukan.')
            except Exception as e:
                messages.error(
                    request, f'Error saat menganalisa data: {str(e)}')

    # ========== CONTEXT ==========
    context = {
        # Main tab data
        'total_reports_30days': total_reports_30days,
        'total_operators_worked': total_operators_worked,
        'avg_work_duration': round(avg_work_duration, 2) if avg_work_duration else 0,
        'top_performers': top_performers,

        # Operator performance filters
        'operators': operators,
        'selected_operator': selected_operator,
        'analyze_by': analyze_by or 'machine',
        'role_as': role_as or 'head',
        'date_start': date_start or (today - timedelta(days=30)),
        'date_end': date_end or today,

        # Analysis data
        'analysis_data': analysis_data,
        'analysis_json': json.dumps(analysis_data) if analysis_data else None,
    }

    return render(request, 'admin_produksi/analytic_dashboard.html', context)


@login_required
def dashboard_live_monitoring(request):
    """
    Dashboard Live Monitoring - Production Floor Status with Enhanced CCTV
    - Menampilkan SEMUA mesin dengan status realtime
    - Integrated dengan CCTV streaming (Dahua/Hikvision/etc)
    - Support multiple connection methods
    """
    if not check_admin_access(request):
        return redirect('landing:home')

    # ========== 1. GET ALL MACHINES WITH OPTIMIZED QUERIES ==========
    all_machines = Machine.objects.select_related().all().order_by('machine_name')

    # ========== 2. GET ACTIVE OPERATOR SESSIONS (yang pakai mesin) ==========
    active_operator_sessions = JobSession.objects.filter(
        end_time__isnull=True,
        machine__isnull=False
    ).select_related(
        'job', 'job__product', 'operator', 'machine'
    ).prefetch_related(
        'assistants__assistant'
    )

    # Create mapping: machine_id -> session data
    machine_sessions = {}
    for session in active_operator_sessions:
        item_name = session.job.item_name
        book_name = session.job.dynamic_data.get('book_name', None)

        duration_minutes = session.calculate_duration()
        hours = duration_minutes // 60
        minutes = duration_minutes % 60
        duration_display = f"{hours}h {minutes}m" if hours > 0 else f"{minutes}m"

        assistants = []
        for assist in session.assistants.all():
            assistants.append({
                'id': assist.assistant.id,
                'name': assist.assistant.full_name,
                'initial': assist.assistant.full_name[0].upper(),
            })

        machine_sessions[session.machine.id] = {
            'session_id': session.id,
            'job_number': session.job.job_number,
            'product_name': session.job.get_product_name(),
            'item_name': item_name,
            'book_name': book_name,
            'operator_name': session.operator.full_name,
            'operator_initial': session.operator.full_name[0].upper(),
            'assistants': assistants,
            'team_size': len(assistants) + 1,
            'start_time': session.start_time,
            'duration_minutes': duration_minutes,
            'duration_display': duration_display,
            'orders': session.job.orders,
        }

    # ========== 3. BUILD MACHINE CARDS WITH ENHANCED CCTV DATA ==========
    machine_cards = []
    for machine in all_machines:
        session_data = machine_sessions.get(machine.id)

        # IMPORTANT: Get machine status as lowercase string
        # This ensures consistent comparison in template
        machine_status = str(machine.status).lower(
        ) if machine.status else 'idle'

        # Base machine data
        machine_data = {
            'machine_id': machine.id,
            'machine_name': machine.machine_name,
            'machine_status': machine_status,  # ← NORMALIZED TO LOWERCASE
            'has_cctv': machine.has_cctv(),
            'is_active': bool(session_data),
        }

        # ========== ENHANCED CCTV DATA ==========
        if machine.has_cctv():
            # Get CCTV display info
            cctv_info = machine.get_cctv_display_info()

            machine_data.update({
                'cctv_enabled': True,
                'cctv_brand': machine.cctv_brand,
                'cctv_brand_display': machine.get_cctv_brand_display(),
                'cctv_type': machine.cctv_type,
                'cctv_url': machine.get_rtsp_url(),  # Auto-generated RTSP URL
                'cctv_stream_quality': machine.stream_quality,
                'connection_method': machine.connection_method,
                'connection_method_display': machine.get_connection_method_display(),

                # Additional info for troubleshooting
                'dvr_ip': machine.dvr_ip,
                'dvr_port': machine.dvr_port,
                'camera_channel': machine.camera_channel,
                'has_custom_url': bool(machine.custom_rtsp_url),

                # Display info
                'cctv_info': cctv_info,
            })
        else:
            machine_data.update({
                'cctv_enabled': False,
                'cctv_brand': None,
                'cctv_brand_display': None,
                'cctv_type': None,
                'cctv_url': None,
                'cctv_stream_quality': None,
                'connection_method': None,
                'connection_method_display': None,
                'dvr_ip': None,
                'dvr_port': None,
                'camera_channel': None,
                'has_custom_url': False,
                'cctv_info': None,
            })

        # Add session data if machine is active
        machine_data['session'] = session_data

        machine_cards.append(machine_data)

    # ========== 4. GET ACTIVE NON-OPERATOR SESSIONS ==========
    active_non_operator_sessions = JobSession.objects.filter(
        end_time__isnull=True,
        non_operator_job_type__isnull=False
    ).select_related(
        'job', 'job__product', 'operator', 'non_operator_job_type'
    ).prefetch_related(
        'assistants__assistant'
    ).order_by('-start_time')

    # Build non-operator jobs data
    non_operator_jobs = []
    for session in active_non_operator_sessions:
        item_name = session.job.item_name
        book_name = session.job.dynamic_data.get('book_name', None)

        duration_minutes = session.calculate_duration()
        hours = duration_minutes // 60
        minutes = duration_minutes % 60
        duration_display = f"{hours}h {minutes}m" if hours > 0 else f"{minutes}m"

        assistants = []
        for assist in session.assistants.all():
            assistants.append({
                'id': assist.assistant.id,
                'name': assist.assistant.full_name,
                'initial': assist.assistant.full_name[0].upper(),
            })

        non_operator_jobs.append({
            'session_id': session.id,
            'job_number': session.job.job_number,
            'product_name': session.job.get_product_name(),
            'item_name': item_name,
            'book_name': book_name,
            'operator_name': session.operator.full_name,
            'operator_initial': session.operator.full_name[0].upper(),
            'assistants': assistants,
            'team_size': len(assistants) + 1,
            'job_type_display': session.non_operator_job_type.job_type_name,
            'start_time': session.start_time,
            'duration_minutes': duration_minutes,
            'duration_display': duration_display,
            'orders': session.job.orders,
        })

    # ========== 5. STATISTICS ==========
    total_machines = len(machine_cards)
    active_machines = sum(1 for m in machine_cards if m['is_active'])
    idle_machines = total_machines - active_machines
    active_non_operator_count = len(non_operator_jobs)

    # CCTV Statistics
    machines_with_cctv = sum(1 for m in machine_cards if m['has_cctv'])
    active_cctv_streams = sum(
        1 for m in machine_cards if m['has_cctv'] and m['is_active'])

    # Count machines by status
    maintenance_count = sum(
        1 for m in machine_cards if m['machine_status'] == 'maintenance')

    context = {
        'machine_cards': machine_cards,
        'non_operator_jobs': non_operator_jobs,
        'total_machines': total_machines,
        'active_machines': active_machines,
        'idle_machines': idle_machines,
        'maintenance_count': maintenance_count,  # ← NEW
        'active_non_operator_count': active_non_operator_count,
        'total_active_sessions': active_machines + active_non_operator_count,

        # CCTV Stats
        'machines_with_cctv': machines_with_cctv,
        'active_cctv_streams': active_cctv_streams,
    }

    return render(request, 'admin_produksi/dashboard_live_monitoring.html', context)


# ==================== CCTV CONNECTION TESTER ====================


@login_required
@require_POST
def test_cctv_connection(request):
    """
    AJAX endpoint untuk test koneksi ke DVR/Camera
    Checks: Network reachability, port accessibility, RTSP stream validation
    """
    if not check_admin_access(request):
        return JsonResponse({'success': False, 'error': 'Unauthorized'}, status=403)

    try:
        dvr_ip = request.POST.get('dvr_ip', '').strip()
        dvr_port = int(request.POST.get('dvr_port', 554))
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()
        brand = request.POST.get('brand', 'dahua')
        channel = int(request.POST.get('channel', 1))
        stream_quality = request.POST.get('stream_quality', 'sub')

        if not dvr_ip:
            return JsonResponse({
                'success': False,
                'error': 'IP Address tidak boleh kosong'
            })

        # ========== STEP 1: Network Reachability Test ==========
        network_status = test_network_reachability(dvr_ip)

        if not network_status['reachable']:
            return JsonResponse({
                'success': False,
                'error': f'DVR tidak dapat dijangkau: {network_status["message"]}',
                'details': {
                    'step': 'network_check',
                    'reachable': False,
                    'latency': None,
                    'port_open': False,
                }
            })

        # ========== STEP 2: Port Accessibility Test ==========
        port_status = test_port_open(dvr_ip, dvr_port)

        if not port_status['open']:
            return JsonResponse({
                'success': False,
                'error': f'Port {dvr_port} tidak dapat diakses. Pastikan DVR aktif dan firewall tidak memblokir.',
                'details': {
                    'step': 'port_check',
                    'reachable': True,
                    'latency': network_status.get('latency'),
                    'port_open': False,
                }
            })

        # ========== STEP 3: Generate RTSP URL ==========
        rtsp_url = build_rtsp_url(
            brand, dvr_ip, dvr_port, username, password, channel, stream_quality)

        # ========== SUCCESS RESPONSE ==========
        return JsonResponse({
            'success': True,
            'message': 'Koneksi berhasil! DVR dapat dijangkau.',
            'details': {
                'step': 'complete',
                'reachable': True,
                'latency': network_status.get('latency'),
                'port_open': True,
                'rtsp_url': mask_password_in_url(rtsp_url),
                'recommendations': get_stream_recommendations(brand),
            }
        })

    except ValueError as e:
        return JsonResponse({
            'success': False,
            'error': f'Data tidak valid: {str(e)}'
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': f'Error saat testing koneksi: {str(e)}'
        })


def test_network_reachability(ip_address):
    """
    Test network reachability menggunakan ping
    Returns: {'reachable': bool, 'latency': float, 'message': str}
    """
    try:
        # Determine ping command based on OS
        param = '-n' if platform.system().lower() == 'windows' else '-c'
        count = '2'  # Send 2 packets

        # Execute ping command
        command = ['ping', param, count, ip_address]
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=5,
            text=True
        )

        if result.returncode == 0:
            # Parse latency from output (simplified)
            output = result.stdout.lower()
            if 'time=' in output or 'tempo=' in output:
                return {
                    'reachable': True,
                    'latency': '< 100ms',
                    'message': 'Host aktif dan dapat dijangkau'
                }
            return {
                'reachable': True,
                'latency': 'unknown',
                'message': 'Host aktif'
            }
        else:
            return {
                'reachable': False,
                'latency': None,
                'message': 'Host tidak merespon. Pastikan DVR aktif dan dalam satu network.'
            }

    except subprocess.TimeoutExpired:
        return {
            'reachable': False,
            'latency': None,
            'message': 'Timeout. DVR terlalu lama merespon atau tidak dapat dijangkau.'
        }
    except Exception as e:
        return {
            'reachable': False,
            'latency': None,
            'message': f'Error: {str(e)}'
        }


def test_port_open(ip_address, port, timeout=3):
    """
    Test apakah port dapat diakses menggunakan socket
    Returns: {'open': bool, 'message': str}
    """
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        result = sock.connect_ex((ip_address, port))
        sock.close()

        if result == 0:
            return {
                'open': True,
                'message': f'Port {port} terbuka dan dapat diakses'
            }
        else:
            return {
                'open': False,
                'message': f'Port {port} tertutup atau diblokir firewall'
            }

    except socket.timeout:
        return {
            'open': False,
            'message': f'Timeout saat mengakses port {port}'
        }
    except Exception as e:
        return {
            'open': False,
            'message': f'Error: {str(e)}'
        }


def build_rtsp_url(brand, ip, port, username, password, channel, quality):
    """Build RTSP URL based on brand"""
    subtype = 1 if quality == 'sub' else 0

    url_formats = {
        'dahua': f"rtsp://{username}:{password}@{ip}:{port}/cam/realmonitor?channel={channel}&subtype={subtype}",
        'hikvision': f"rtsp://{username}:{password}@{ip}:{port}/Streaming/Channels/{channel}0{1 if quality == 'main' else 2}",
        'tp-link': f"rtsp://{username}:{password}@{ip}:{port}/stream{1 if quality == 'main' else 2}",
        'xiaomi': f"rtsp://{ip}/live/ch{str(channel-1).zfill(2)}_{0 if quality == 'main' else 1}",
        'generic': f"rtsp://{username}:{password}@{ip}:{port}/profile{1 if quality == 'main' else 2}",
    }

    return url_formats.get(brand, url_formats['dahua'])


def mask_password_in_url(url):
    """Mask password in RTSP URL for display"""
    import re
    # Replace password with asterisks
    pattern = r'(rtsp://[^:]+:)([^@]+)(@.+)'
    return re.sub(pattern, r'\1****\3', url)


def get_stream_recommendations(brand):
    """Get brand-specific recommendations"""
    recommendations = {
        'dahua': [
            'Gunakan Sub Stream untuk monitoring dashboard (hemat bandwidth)',
            'Main Stream hanya untuk recording atau analisis detail',
            'Default port RTSP: 554, HTTP: 80',
        ],
        'hikvision': [
            'Sub Stream (02) direkomendasikan untuk live monitoring',
            'Pastikan RTSP enable di DVR settings',
            'Default login: admin/12345 (ubah untuk keamanan)',
        ],
        'tp-link': [
            'Stream 2 lebih ringan untuk multiple viewer',
            'Aktifkan RTSP di Tapo App jika menggunakan Tapo camera',
        ],
    }

    return recommendations.get(brand, ['Gunakan Sub Stream untuk performa optimal'])


# ==================== MACHINE MANAGEMENT ====================

@login_required
def machines(request):
    """Manage Machines with Enhanced CCTV Integration"""
    if not check_admin_access(request):
        return redirect('landing:home')

    # Add new machine
    if request.method == 'POST':
        try:
            machine_name = request.POST.get('machine_name', '').strip()
            machine_rates = request.POST.get('machine_rates', '0')
            average_speed_rate = request.POST.get('average_speed_rate', '0')

            # ========== CCTV Fields ==========
            cctv_enabled = request.POST.get('cctv_enabled') == 'on'
            cctv_brand = request.POST.get('cctv_brand', 'dahua')
            connection_method = request.POST.get('connection_method', 'local')
            dvr_ip = request.POST.get('dvr_ip', '').strip()
            dvr_port = int(request.POST.get('dvr_port', 554))
            dvr_http_port = request.POST.get('dvr_http_port', '')
            cctv_username = request.POST.get('cctv_username', '').strip()
            cctv_password = request.POST.get('cctv_password', '').strip()
            camera_channel = int(request.POST.get('camera_channel', 1))
            stream_quality = request.POST.get('stream_quality', 'sub')
            custom_rtsp_url = request.POST.get('custom_rtsp_url', '').strip()
            cctv_notes = request.POST.get('cctv_notes', '').strip()

            # Validation
            if not machine_name:
                messages.error(request, 'Nama mesin wajib diisi.')
                return redirect('admin_produksi:machines')

            if Machine.objects.filter(machine_name__iexact=machine_name).exists():
                messages.error(request, f'Mesin "{machine_name}" sudah ada.')
                return redirect('admin_produksi:machines')

            # CCTV Validation
            if cctv_enabled:
                if not custom_rtsp_url:  # If not using custom URL
                    if not dvr_ip or not cctv_username or not cctv_password:
                        messages.error(
                            request,
                            'DVR IP, Username, dan Password wajib diisi jika CCTV diaktifkan.'
                        )
                        return redirect('admin_produksi:machines')

            # Create Machine
            Machine.objects.create(
                machine_name=machine_name,
                machine_rates=float(machine_rates),
                average_speed_rate=float(average_speed_rate),
                status='INACTIVE',
                # CCTV fields
                cctv_enabled=cctv_enabled,
                cctv_brand=cctv_brand,
                connection_method=connection_method,
                dvr_ip=dvr_ip if dvr_ip else None,
                dvr_port=dvr_port,
                dvr_http_port=int(dvr_http_port) if dvr_http_port else None,
                cctv_username=cctv_username if cctv_username else None,
                cctv_password=cctv_password if cctv_password else None,
                camera_channel=camera_channel,
                stream_quality=stream_quality,
                custom_rtsp_url=custom_rtsp_url if custom_rtsp_url else None,
                cctv_notes=cctv_notes if cctv_notes else None,
            )

            success_msg = f'✅ Mesin "{machine_name}" berhasil ditambahkan.'
            if cctv_enabled:
                success_msg += ' CCTV telah dikonfigurasi.'
            messages.success(request, success_msg)

        except ValueError as e:
            messages.error(request, f'Data tidak valid: {str(e)}')
        except Exception as e:
            messages.error(request, f'Error: {str(e)}')

        return redirect('admin_produksi:machines')

    # Search and filter
    search_query = request.GET.get('search', '')
    machines_list = Machine.objects.all()

    if search_query:
        machines_list = machines_list.filter(
            Q(machine_name__icontains=search_query) |
            Q(dvr_ip__icontains=search_query)
        )

    # Filter by status
    status_filter = request.GET.get('status', '')
    if status_filter:
        machines_list = machines_list.filter(status=status_filter)

    # Filter by CCTV
    cctv_filter = request.GET.get('cctv', '')
    if cctv_filter == 'yes':
        machines_list = machines_list.filter(cctv_enabled=True)
    elif cctv_filter == 'no':
        machines_list = machines_list.filter(cctv_enabled=False)

    context = {
        'machines': machines_list,
        'search_query': search_query,
        'status_filter': status_filter,
        'cctv_filter': cctv_filter,
        'total_machines': machines_list.count(),
        'machines_with_cctv': machines_list.filter(cctv_enabled=True).count(),
    }

    return render(request, 'admin_produksi/machines.html', context)


@login_required
def edit_machine(request, machine_id):
    """Edit Machine with Enhanced CCTV Configuration - FIXED VERSION"""
    if not check_admin_access(request):
        return redirect('landing:home')

    machine = get_object_or_404(Machine, id=machine_id)

    if request.method == 'POST':
        try:
            machine_name = request.POST.get('machine_name', '').strip()
            machine_rates = request.POST.get('machine_rates', '0')
            average_speed_rate = request.POST.get('average_speed_rate', '0')

            # ========== CCTV Fields - GET from POST ==========
            cctv_enabled = request.POST.get('cctv_enabled') == 'on'
            cctv_brand = request.POST.get('cctv_brand', '').strip()
            connection_method = request.POST.get(
                'connection_method', '').strip()
            dvr_ip = request.POST.get('dvr_ip', '').strip()
            dvr_port = request.POST.get('dvr_port', '').strip()
            dvr_http_port = request.POST.get('dvr_http_port', '').strip()
            cctv_username = request.POST.get('cctv_username', '').strip()
            cctv_password = request.POST.get('cctv_password', '').strip()
            camera_channel = request.POST.get('camera_channel', '').strip()
            stream_quality = request.POST.get('stream_quality', '').strip()
            custom_rtsp_url = request.POST.get('custom_rtsp_url', '').strip()
            cctv_notes = request.POST.get('cctv_notes', '').strip()

            # ========== DEBUG: LOG RECEIVED DATA ==========
            print(f"\n{'='*60}")
            print(
                f"[EDIT MACHINE] Processing update for Machine ID: {machine_id}")
            print(f"{'='*60}")
            print(f"CCTV Enabled: {cctv_enabled}")
            print(f"DVR IP received: '{dvr_ip}'")
            print(f"Username received: '{cctv_username}'")
            print(
                f"Password received: {'YES (length=' + str(len(cctv_password)) + ')' if cctv_password else 'NO (empty)'}")
            print(f"{'='*60}\n")

            # ========== BASIC VALIDATION ==========
            if not machine_name:
                messages.error(request, 'Nama mesin wajib diisi.')
                return render(request, 'admin_produksi/edit_machine.html', {'machine': machine})

            if Machine.objects.filter(machine_name__iexact=machine_name).exclude(id=machine_id).exists():
                messages.error(request, f'Mesin "{machine_name}" sudah ada.')
                return render(request, 'admin_produksi/edit_machine.html', {'machine': machine})

            # ========== CCTV VALIDATION (only if enabling CCTV) ==========
            if cctv_enabled:
                if not custom_rtsp_url:  # If not using custom URL
                    # Validate required fields
                    if not dvr_ip:
                        messages.error(
                            request, '❌ DVR IP wajib diisi jika CCTV diaktifkan.')
                        return render(request, 'admin_produksi/edit_machine.html', {'machine': machine})

                    if not cctv_username:
                        messages.error(
                            request, '❌ Username wajib diisi jika CCTV diaktifkan.')
                        return render(request, 'admin_produksi/edit_machine.html', {'machine': machine})

                    # ========== CRITICAL: PASSWORD VALIDATION ==========
                    has_existing_password = bool(machine.cctv_password)

                    print(
                        f"[PASSWORD CHECK] Has existing password: {has_existing_password}")
                    print(
                        f"[PASSWORD CHECK] New password provided: {bool(cctv_password)}")

                    if not has_existing_password and not cctv_password:
                        # New CCTV config - password required
                        messages.error(
                            request,
                            '❌ Password wajib diisi untuk konfigurasi CCTV baru!'
                        )
                        return render(request, 'admin_produksi/edit_machine.html', {'machine': machine})

            # ========== UPDATE BASIC FIELDS ==========
            machine.machine_name = machine_name
            machine.machine_rates = float(machine_rates)
            machine.average_speed_rate = float(average_speed_rate)

            # ========== UPDATE CCTV FIELDS - CRITICAL FIX ==========
            machine.cctv_enabled = cctv_enabled

            if cctv_enabled:
                # Brand and connection method
                machine.cctv_brand = cctv_brand if cctv_brand else machine.cctv_brand
                machine.connection_method = connection_method if connection_method else machine.connection_method

                # DVR settings
                machine.dvr_ip = dvr_ip if dvr_ip else machine.dvr_ip
                machine.dvr_port = int(
                    dvr_port) if dvr_port else machine.dvr_port

                if dvr_http_port:
                    machine.dvr_http_port = int(dvr_http_port)

                # Username
                machine.cctv_username = cctv_username if cctv_username else machine.cctv_username

                # ========== CRITICAL FIX: PASSWORD HANDLING ==========
                # This is the most important part!
                if cctv_password:
                    # User provided new password - UPDATE IT
                    machine.cctv_password = cctv_password
                    print(
                        f"[PASSWORD] ✅ NEW password SET for machine {machine_id}")
                    print(f"[PASSWORD] Length: {len(cctv_password)}")
                else:
                    # No password provided in form
                    if machine.cctv_password:
                        # Keep existing password (edit scenario)
                        print(
                            f"[PASSWORD] ℹ️ KEEPING existing password for machine {machine_id}")
                        print(
                            f"[PASSWORD] Existing length: {len(machine.cctv_password)}")
                    else:
                        # This should never happen due to validation above
                        messages.error(
                            request,
                            '❌ CRITICAL: Password tidak boleh kosong!'
                        )
                        return render(request, 'admin_produksi/edit_machine.html', {'machine': machine})

                # Camera settings
                machine.camera_channel = int(
                    camera_channel) if camera_channel else machine.camera_channel
                machine.stream_quality = stream_quality if stream_quality else machine.stream_quality

                # Custom URL and notes
                machine.custom_rtsp_url = custom_rtsp_url if custom_rtsp_url else None
                machine.cctv_notes = cctv_notes if cctv_notes else None

            # ========== PRE-SAVE VERIFICATION ==========
            if cctv_enabled:
                print(f"\n[PRE-SAVE CHECK] Machine {machine_id}:")
                print(f"  - DVR IP: {machine.dvr_ip}")
                print(f"  - Username: {machine.cctv_username}")
                print(f"  - Password SET: {bool(machine.cctv_password)}")
                print(
                    f"  - Password Length: {len(machine.cctv_password) if machine.cctv_password else 0}")
                print(f"  - Brand: {machine.cctv_brand}")
                print(f"  - Channel: {machine.camera_channel}\n")

                # Final failsafe
                if not machine.dvr_ip or not machine.cctv_username or not machine.cctv_password:
                    error_parts = []
                    if not machine.dvr_ip:
                        error_parts.append("DVR IP")
                    if not machine.cctv_username:
                        error_parts.append("Username")
                    if not machine.cctv_password:
                        error_parts.append("Password")

                    messages.error(
                        request,
                        f'❌ SAVE BLOCKED: Missing {", ".join(error_parts)}!'
                    )
                    return render(request, 'admin_produksi/edit_machine.html', {'machine': machine})

            # ========== SAVE TO DATABASE ==========
            machine.save()
            print(f"[SAVE] ✅ Machine {machine_id} SAVED to database!\n")

            # ========== POST-SAVE VERIFICATION ==========
            machine.refresh_from_db()

            if cctv_enabled:
                print(f"[POST-SAVE VERIFY] Reading from database:")
                print(
                    f"  - Password in DB: {'SET' if machine.cctv_password else 'NOT SET'}")
                print(
                    f"  - Password length in DB: {len(machine.cctv_password) if machine.cctv_password else 0}")
                print(f"  - has_cctv() returns: {machine.has_cctv()}\n")

                if not machine.has_cctv():
                    messages.warning(
                        request,
                        f'⚠️ Mesin "{machine_name}" saved, tapi CCTV configuration tidak lengkap!'
                    )
                else:
                    messages.success(
                        request,
                        f'✅ Mesin "{machine_name}" berhasil diupdate dengan CCTV configuration!'
                    )
            else:
                messages.success(
                    request, f'✅ Mesin "{machine_name}" berhasil diupdate.')

            return redirect('admin_produksi:machines')

        except ValueError as e:
            print(f"[ERROR] ValueError: {str(e)}")
            messages.error(request, f'Data tidak valid: {str(e)}')
            return render(request, 'admin_produksi/edit_machine.html', {'machine': machine})
        except Exception as e:
            print(f"[ERROR] Exception: {str(e)}")
            import traceback
            traceback.print_exc()
            messages.error(request, f'Error: {str(e)}')
            return render(request, 'admin_produksi/edit_machine.html', {'machine': machine})

    # GET request - show form
    connection_guide = machine.get_connection_guide()

    context = {
        'machine': machine,
        'connection_guide': connection_guide,
    }

    return render(request, 'admin_produksi/edit_machine.html', context)


@login_required
def debug_machine_cctv(request, machine_id):
    """DEBUG: Check actual database values"""
    try:
        machine = Machine.objects.get(id=machine_id)

        # Check each field individually
        debug_data = {
            'machine_id': machine.id,
            'machine_name': machine.machine_name,

            # Check booleans
            'cctv_enabled': machine.cctv_enabled,
            'cctv_enabled_type': type(machine.cctv_enabled).__name__,

            # Check strings - IMPORTANT: Show None vs empty string
            'dvr_ip': repr(machine.dvr_ip),  # repr shows None vs ''
            'dvr_ip_is_none': machine.dvr_ip is None,
            'dvr_ip_length': len(machine.dvr_ip) if machine.dvr_ip else 0,

            'cctv_username': repr(machine.cctv_username),
            'cctv_username_is_none': machine.cctv_username is None,
            'cctv_username_length': len(machine.cctv_username) if machine.cctv_username else 0,

            'cctv_password': '***SET***' if machine.cctv_password else 'NOT SET',
            'cctv_password_is_none': machine.cctv_password is None,
            'cctv_password_length': len(machine.cctv_password) if machine.cctv_password else 0,

            'cctv_brand': repr(machine.cctv_brand),
            'camera_channel': machine.camera_channel,
            'stream_quality': repr(machine.stream_quality),

            # Method results
            'has_cctv_result': machine.has_cctv(),
            # Show actual string
            'get_rtsp_url_result': repr(machine.get_rtsp_url()),
        }

        # Additional checks
        debug_data['WARNING'] = []

        if machine.cctv_enabled:
            if machine.dvr_ip is None:
                debug_data['WARNING'].append('❌ dvr_ip is None!')
            if machine.cctv_username is None:
                debug_data['WARNING'].append('❌ cctv_username is None!')
            if machine.cctv_password is None:
                debug_data['WARNING'].append('❌ cctv_password is None!')

        return JsonResponse(debug_data, json_dumps_params={'indent': 2})

    except Machine.DoesNotExist:
        return JsonResponse({'error': 'Machine not found'}, status=404)


@login_required
def delete_machine(request, machine_id):
    """Delete Machine"""
    if not check_admin_access(request):
        return redirect('landing:home')

    machine = get_object_or_404(Machine, id=machine_id)
    machine_name = machine.machine_name
    machine.delete()
    messages.success(request, f'🗑️ Mesin "{machine_name}" berhasil dihapus.')

    return redirect('admin_produksi:machines')

# ==================== PRODUCTS ====================


@login_required
def products(request):
    """Manage Products"""
    if not check_admin_access(request):
        return redirect('landing:home')

    # Add new product
    if request.method == 'POST':
        product_name = request.POST.get('product_name', '').strip()
        if product_name:
            if Product.objects.filter(name__iexact=product_name).exists():
                messages.error(request, f'Produk "{product_name}" sudah ada.')
            else:
                product = Product.objects.create(
                    name=product_name, status='draft')
                messages.success(
                    request, f'Produk "{product_name}" berhasil ditambahkan. Silakan tambahkan fields untuk produk ini.')
                return redirect('admin_produksi:product_fields', product_id=product.id)
            return redirect('admin_produksi:products')

    products_list = Product.objects.all().prefetch_related('fields', 'jobs')
    return render(request, 'admin_produksi/products.html', {'products': products_list})


@login_required
def delete_product(request, product_id):
    """Delete Product"""
    if not check_admin_access(request):
        return redirect('landing:home')

    product = get_object_or_404(Product, id=product_id)
    product_name = product.name

    # Product can be deleted even if it has jobs (jobs will have product=NULL)
    product.delete()
    messages.success(request, f'Produk "{product_name}" berhasil dihapus.')

    return redirect('admin_produksi:products')


@login_required
def publish_product(request, product_id):
    """Publish product (change status from draft to published)"""
    if not check_admin_access(request):
        return redirect('landing:home')

    product = get_object_or_404(Product, id=product_id)

    if product.status == 'draft':
        # Check if product has at least one field
        if not product.fields.exists():
            messages.error(
                request, f'Produk "{product.name}" harus memiliki minimal 1 field sebelum dipublish.')
            return redirect('admin_produksi:product_fields', product_id=product.id)

        product.status = 'published'
        product.save()
        messages.success(
            request, f'Produk "{product.name}" berhasil dipublish dan siap digunakan untuk membuat job.')
    else:
        messages.info(
            request, f'Produk "{product.name}" sudah dalam status published.')

    return redirect('admin_produksi:products')


@login_required
def unpublish_product(request, product_id):
    """Unpublish product (change status from published to draft)"""
    if not check_admin_access(request):
        return redirect('landing:home')

    product = get_object_or_404(Product, id=product_id)

    if product.status == 'published':
        product.status = 'draft'
        product.save()
        messages.success(
            request, f'Produk "{product.name}" berhasil di-unpublish. Anda bisa edit fields sekarang.')
    else:
        messages.info(
            request, f'Produk "{product.name}" sudah dalam status draft.')

    return redirect('admin_produksi:products')


# ==================== PRODUCT FIELDS ====================

@login_required
def product_fields(request, product_id):
    """Manage fields for a product"""
    if not check_admin_access(request):
        return redirect('landing:home')

    product = get_object_or_404(Product, id=product_id)

    # Check if product can be edited
    if not product.can_edit_fields():
        messages.error(
            request, 'Produk sudah dipublish. Silakan unpublish terlebih dahulu untuk edit fields.')
        return redirect('admin_produksi:products')

    # Add new field
    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'add_field':
            field_name = request.POST.get(
                'field_name', '').strip().lower().replace(' ', '_')
            field_label = request.POST.get('field_label', '').strip()
            field_type = request.POST.get('field_type')
            is_required = request.POST.get('is_required') == 'on'
            help_text = request.POST.get('help_text', '').strip()
            choices = request.POST.get('choices', '').strip()

            if not field_name or not field_label or not field_type:
                messages.error(
                    request, 'Field name, label, dan type harus diisi.')
            elif ProductField.objects.filter(product=product, field_name=field_name).exists():
                messages.error(
                    request, f'Field dengan nama "{field_name}" sudah ada.')
            else:
                # Get max order
                max_order = ProductField.objects.filter(
                    product=product).count()

                ProductField.objects.create(
                    product=product,
                    field_name=field_name,
                    field_label=field_label,
                    field_type=field_type,
                    is_required=is_required,
                    help_text=help_text if help_text else None,
                    choices=choices if choices and field_type == 'choice' else None,
                    order=max_order
                )
                messages.success(
                    request, f'Field "{field_label}" berhasil ditambahkan.')

            return redirect('admin_produksi:product_fields', product_id=product.id)

    fields_list = ProductField.objects.filter(
        product=product).order_by('order', 'id')

    context = {
        'product': product,
        'fields': fields_list,
    }
    return render(request, 'admin_produksi/product_fields.html', context)


@login_required
def delete_product_field(request, field_id):
    """Delete a product field"""
    if not check_admin_access(request):
        return redirect('landing:home')

    field = get_object_or_404(ProductField, id=field_id)
    product = field.product

    if not product.can_edit_fields():
        messages.error(
            request, 'Produk sudah dipublish. Tidak bisa menghapus field.')
        return redirect('admin_produksi:products')

    field_label = field.field_label
    field.delete()
    messages.success(request, f'Field "{field_label}" berhasil dihapus.')

    return redirect('admin_produksi:product_fields', product_id=product.id)


# ==================== CREATE JOBS - UPDATED WITH SUPERVISOR INTEGRATION ====================

@login_required
def create_jobs(request):
    """Select Product for Creating Jobs - Show published products AND pending supervisor jobs"""
    if not check_admin_access(request):
        return redirect('landing:home')

    # Only show published products
    products_list = Product.objects.filter(
        status='published').prefetch_related('fields', 'jobs')

    # ========== PENDING JOBS FROM SUPERVISOR ==========
    # Get jobs sent from supervisor that haven't been created in production yet
    pending_supervisor_jobs = BookBudget.objects.filter(
        sent_to_production=True
    ).select_related('created_by')

    # Exclude jobs that already exist in production Job table
    existing_job_numbers = Job.objects.values_list('job_number', flat=True)
    pending_supervisor_jobs = pending_supervisor_jobs.exclude(
        job_number__in=existing_job_numbers
    ).order_by('-sent_to_production_at')

    context = {
        'products': products_list,
        'pending_supervisor_jobs': pending_supervisor_jobs,
        'pending_count': pending_supervisor_jobs.count(),
    }
    return render(request, 'admin_produksi/create_jobs.html', context)


@login_required
def create_job_form(request, product_id):
    """Form untuk create job - UPDATED with auto-fill from supervisor job"""
    if not check_admin_access(request):
        return redirect('landing:home')

    product = get_object_or_404(Product, id=product_id)

    # Check if product is published
    if product.status != 'published':
        messages.error(
            request, 'Produk belum dipublish. Silakan publish produk terlebih dahulu.')
        return redirect('admin_produksi:products')

    # Get product fields
    product_fields = ProductField.objects.filter(
        product=product).order_by('order', 'id')

    # ========== GET PENDING SUPERVISOR JOBS ==========
    pending_supervisor_jobs = BookBudget.objects.filter(
        sent_to_production=True
    ).select_related('created_by')

    # Exclude jobs already in production
    existing_job_numbers = Job.objects.values_list('job_number', flat=True)
    pending_supervisor_jobs = pending_supervisor_jobs.exclude(
        job_number__in=existing_job_numbers
    ).order_by('-sent_to_production_at')

    # Get selected supervisor job for auto-fill (if any)
    selected_supervisor_job = None
    supervisor_job_number = request.GET.get('from_supervisor')
    if supervisor_job_number:
        try:
            selected_supervisor_job = BookBudget.objects.get(
                job_number=supervisor_job_number,
                sent_to_production=True
            )
        except BookBudget.DoesNotExist:
            pass

    if request.method == 'POST':
        # ========== GET PATENT FIELDS ==========
        job_number = request.POST.get('job_number', '').strip()
        item_name = request.POST.get('item_name', '').strip()  # NEW
        period_type = request.POST.get('period_type', '').strip()  # NEW
        orders = request.POST.get('orders', '').strip()
        oplagh = request.POST.get('oplagh', '').strip()
        deadline = request.POST.get('deadline', '').strip()

        # Get supervisor job reference if exists
        from_supervisor_job = request.POST.get(
            'from_supervisor_job', '').strip()

        # ========== VALIDATION FOR PATENT FIELDS ==========
        validation_errors = []

        if not job_number:
            validation_errors.append('Job number harus diisi.')

        if Job.objects.filter(job_number=job_number).exists():
            validation_errors.append(f'Job number "{job_number}" sudah ada.')

        # NEW: Validation for item_name
        if not item_name:
            validation_errors.append('Item name / Nama barang harus diisi.')

        # NEW: Validation for period_type
        if not period_type:
            validation_errors.append('Period type harus dipilih.')
        elif period_type not in ['periodik', 'non_periodik']:
            validation_errors.append(
                'Period type tidak valid. Pilih "periodik" atau "non_periodik".')

        if not orders or not orders.isdigit() or int(orders) < 1:
            validation_errors.append('Orders harus berupa angka positif.')

        # Show all validation errors at once
        if validation_errors:
            for error in validation_errors:
                messages.error(request, error)
            return redirect('admin_produksi:create_job_form', product_id=product.id)

        # ========== COLLECT DYNAMIC DATA ==========
        dynamic_data = {}
        dynamic_validation_errors = []

        for field in product_fields:
            field_value = request.POST.get(
                f'dynamic_{field.field_name}', '').strip()

            # Check required fields
            if field.is_required and not field_value:
                dynamic_validation_errors.append(
                    f'Field "{field.field_label}" harus diisi.')
                continue

            # Store value based on type
            if field_value:
                if field.field_type == 'integer':
                    try:
                        dynamic_data[field.field_name] = int(field_value)
                    except ValueError:
                        dynamic_validation_errors.append(
                            f'Field "{field.field_label}" harus berupa angka.')
                elif field.field_type == 'decimal':
                    try:
                        dynamic_data[field.field_name] = float(field_value)
                    except ValueError:
                        dynamic_validation_errors.append(
                            f'Field "{field.field_label}" harus berupa angka desimal.')
                elif field.field_type == 'boolean':
                    dynamic_data[field.field_name] = field_value == 'yes'
                else:
                    dynamic_data[field.field_name] = field_value
            else:
                # Store None or empty value for optional fields
                dynamic_data[field.field_name] = None

        if dynamic_validation_errors:
            for error in dynamic_validation_errors:
                messages.error(request, error)
            return redirect('admin_produksi:create_job_form', product_id=product.id)

        # ========== CREATE JOB ==========
        try:
            with transaction.atomic():
                # Create job - status auto IDLE, hasil auto None
                job = Job.objects.create(
                    product=product,
                    product_name_snapshot=product.name,
                    job_number=job_number,
                    item_name=item_name,  # NEW FIELD
                    period_type=period_type,  # NEW FIELD
                    orders=int(orders),
                    oplagh=int(
                        oplagh) if oplagh and oplagh.isdigit() else None,
                    status='IDLE',  # Auto set IDLE saat create
                    deadline=deadline if deadline else None,
                    hasil=None,     # Auto None, diisi nanti saat FINISH
                    dynamic_data=dynamic_data
                )

                # Mark supervisor job as in_production if came from supervisor
                if from_supervisor_job:
                    try:
                        supervisor_job = BookBudget.objects.get(
                            job_number=from_supervisor_job,
                            sent_to_production=True
                        )
                        supervisor_job.in_production = True
                        supervisor_job.in_production_at = timezone.now()
                        supervisor_job.in_production_by = request.user
                        supervisor_job.production_job_number = job_number
                        supervisor_job.save()
                    except BookBudget.DoesNotExist:
                        pass

                messages.success(
                    request, f'✓ Job "{job_number}" ({item_name}) berhasil dibuat di produksi.')
                return redirect('admin_produksi:job_list')

        except Exception as e:
            messages.error(request, f'Error saat membuat job: {str(e)}')
            return redirect('admin_produksi:create_job_form', product_id=product.id)

    # Get existing jobs for this product
    jobs_list = Job.objects.filter(product=product).order_by('-created_at')

    context = {
        'product': product,
        'product_fields': product_fields,
        'jobs': jobs_list,
        'pending_supervisor_jobs': pending_supervisor_jobs,
        'selected_supervisor_job': selected_supervisor_job,
    }
    return render(request, 'admin_produksi/create_job_form.html', context)


# ==================== JOB LIST ====================

@login_required
def job_list(request):
    """Display all jobs with filtering and search"""
    if not check_admin_access(request):
        return redirect('landing:home')

    # Get all jobs
    jobs = Job.objects.select_related('product').all()

    # Search functionality
    search_query = request.GET.get('search', '')
    if search_query:
        jobs = jobs.filter(
            Q(job_number__icontains=search_query) |
            Q(item_name__icontains=search_query) |  # NEW: Search by item name
            Q(product_name_snapshot__icontains=search_query)
        )

    # Filter by status
    status_filter = request.GET.get('status', '')
    if status_filter:
        jobs = jobs.filter(status=status_filter)

    # Filter by product
    product_filter = request.GET.get('product', '')
    if product_filter:
        jobs = jobs.filter(product_id=product_filter)

    # NEW: Filter by period type
    period_filter = request.GET.get('period_type', '')
    if period_filter:
        jobs = jobs.filter(period_type=period_filter)

    # Get filter options
    products = Product.objects.all()

    context = {
        'jobs': jobs,
        'products': products,
        'search_query': search_query,
        'status_filter': status_filter,
        'product_filter': product_filter,
        'period_filter': period_filter,  # NEW
        'total_jobs': jobs.count(),
    }

    return render(request, 'admin_produksi/job_list.html', context)


@login_required
def job_detail(request, job_number):
    """Display detailed job information"""
    if not check_admin_access(request):
        return redirect('landing:home')

    job = get_object_or_404(Job, job_number=job_number)

    # Get product fields if product still exists
    product_fields = []
    if job.product:
        product_fields = ProductField.objects.filter(
            product=job.product).order_by('order', 'id')

    context = {
        'job': job,
        'product_fields': product_fields,
    }
    return render(request, 'admin_produksi/job_detail.html', context)


@login_required
def delete_job(request, job_number):
    """Delete job logic with status validation"""
    # Cek akses admin (sesuaikan dengan decorator/mixin Anda)
    if not request.user.role in ['superadmin', 'admin']:
        messages.error(request, "Unauthorized access.")
        return redirect('admin_produksi:job_list')

    job = get_object_or_404(Job, job_number=job_number)

    # Validasi Status
    if job.status != 'IDLE':
        messages.error(
            request, f"Gagal menghapus Job {job_number}. Hanya Job dengan status IDLE yang dapat dihapus.")
        return redirect('admin_produksi:job_list')

    if request.method == 'POST':
        try:
            item_name = job.item_name
            job.delete()
            messages.success(
                request, f"Job {job_number} - {item_name} berhasil dihapus.")
        except Exception as e:
            messages.error(
                request, f"Terjadi kesalahan saat menghapus: {str(e)}")

    return redirect('admin_produksi:job_list')


@login_required
def edit_job(request, job_number):
    """Edit job basic info"""
    job = get_object_or_404(Job, job_number=job_number)

    if request.method == 'POST':
        try:
            # Ambil data standard
            job.item_name = request.POST.get('item_name')
            job.orders = request.POST.get('orders')
            job.period_type = request.POST.get('period_type')

            # === FIX: LOGIC OPLAGH ===
            # Ambil nilai oplagh, pastikan tidak error jika string kosong
            oplagh_val = request.POST.get('oplagh')
            if oplagh_val and oplagh_val.strip():
                job.oplagh = int(oplagh_val)
            else:
                job.oplagh = None  # Set None jika input dikosongkan
            # =========================

            # Handle Deadline
            deadline_str = request.POST.get('deadline')
            if deadline_str:
                job.deadline = deadline_str
            else:
                job.deadline = None

            job.save()
            messages.success(
                request, f"Perubahan pada Job {job_number} berhasil disimpan.")
            return redirect('admin_produksi:job_detail', job_number=job.job_number)

        except ValueError:
            messages.error(
                request, "Gagal menyimpan: Pastikan input angka (Orders/Oplagh) valid.")
        except Exception as e:
            messages.error(request, f"Gagal menyimpan perubahan: {str(e)}")

    context = {
        'job': job,
    }
    return render(request, 'admin_produksi/job_edit.html', context)


# ==================== NON-OPERATOR JOB TYPES ====================

@login_required
def non_operator_job_types(request):
    """Manage Non-Operator Job Types"""
    if not check_admin_access(request):
        return redirect('landing:home')

    # Add new job type
    if request.method == 'POST':
        job_type_name = request.POST.get('job_type_name', '').strip()
        description = request.POST.get('description', '').strip()
        average_speed_rate = request.POST.get('average_speed_rate', '0')

        if job_type_name:
            if NonOperatorJobType.objects.filter(job_type_name__iexact=job_type_name).exists():
                messages.error(
                    request, f'Jenis pekerjaan "{job_type_name}" sudah ada.')
            else:
                try:
                    NonOperatorJobType.objects.create(
                        job_type_name=job_type_name,
                        description=description if description else None,
                        average_speed_rate=float(average_speed_rate)
                    )
                    messages.success(
                        request, f'Jenis pekerjaan "{job_type_name}" berhasil ditambahkan.')
                except ValueError:
                    messages.error(
                        request, 'Average speed harus berupa angka.')
            return redirect('admin_produksi:non_operator_job_types')

    # Search functionality
    search_query = request.GET.get('search', '')
    job_types_list = NonOperatorJobType.objects.all()

    if search_query:
        job_types_list = job_types_list.filter(
            Q(job_type_name__icontains=search_query) |
            Q(description__icontains=search_query)
        )

    context = {
        'job_types': job_types_list,
        'search_query': search_query,
        'total_job_types': job_types_list.count(),
    }

    return render(request, 'admin_produksi/non_operator_job_types.html', context)


@login_required
def edit_non_operator_job_type(request, job_type_id):
    """Edit Non-Operator Job Type"""
    if not check_admin_access(request):
        return redirect('landing:home')

    job_type = get_object_or_404(NonOperatorJobType, id=job_type_id)

    if request.method == 'POST':
        job_type_name = request.POST.get('job_type_name', '').strip()
        description = request.POST.get('description', '').strip()
        average_speed_rate = request.POST.get('average_speed_rate', '0')

        if job_type_name:
            if NonOperatorJobType.objects.filter(job_type_name__iexact=job_type_name).exclude(id=job_type_id).exists():
                messages.error(
                    request, f'Jenis pekerjaan "{job_type_name}" sudah ada.')
            else:
                try:
                    job_type.job_type_name = job_type_name
                    job_type.description = description if description else None
                    job_type.average_speed_rate = float(average_speed_rate)
                    job_type.save()
                    messages.success(
                        request, f'Jenis pekerjaan "{job_type_name}" berhasil diupdate.')
                    return redirect('admin_produksi:non_operator_job_types')
                except ValueError:
                    messages.error(
                        request, 'Average speed harus berupa angka.')

    return render(request, 'admin_produksi/edit_non_operator_job_type.html', {'job_type': job_type})


@login_required
def delete_non_operator_job_type(request, job_type_id):
    """Delete Non-Operator Job Type"""
    if not check_admin_access(request):
        return redirect('landing:home')

    job_type = get_object_or_404(NonOperatorJobType, id=job_type_id)
    job_type_name = job_type.job_type_name
    job_type.delete()
    messages.success(
        request, f'Jenis pekerjaan "{job_type_name}" berhasil dihapus.')

    return redirect('admin_produksi:non_operator_job_types')


# ==================== PRODUCT WORKFLOWS ====================

@login_required
def product_workflows(request):
    """Manage Product Workflows - FIXED for M2M & UI Separation"""
    if not check_admin_access(request):
        return redirect('landing:home')

    # 1. Ambil Workflow (M2M prefetch sudah benar)
    # Tambahkan .order_by agar workflow terbaru muncul di atas
    workflows = ProductWorkflow.objects.select_related(
        'product'
    ).prefetch_related(
        'steps__machines',
        'steps__non_operator_job_types'
    ).all().order_by('-created_at')  # <--- Tambahan: Urutkan dari terbaru

    # 2. Logika BARU: Memisahkan produk yang belum punya workflow

    # Ambil ID produk yang SUDAH ada di tabel workflow
    existing_workflow_product_ids = workflows.values_list(
        'product_id', flat=True)

    # Ambil produk published, TAPI kecualikan (exclude) yang ID-nya sudah ada di atas
    products_no_workflow = Product.objects.filter(
        status='published'
    ).exclude(
        id__in=existing_workflow_product_ids
    )

    context = {
        'workflows': workflows,
        # <--- Ini variabel kunci untuk UI baru
        'products_no_workflow': products_no_workflow,
    }

    return render(request, 'admin_produksi/product_workflows.html', context)


@login_required
def create_workflow(request, product_id):
    """Create workflow for a product - UPDATED with M2M support"""
    if not check_admin_access(request):
        return redirect('landing:home')

    product = get_object_or_404(Product, id=product_id)

    if product.status != 'published':
        messages.error(
            request, 'Hanya product yang sudah published yang bisa dibuat workflow.')
        return redirect('admin_produksi:product_workflows')

    # Get available stations
    machines = Machine.objects.all().order_by('machine_name')
    job_types = NonOperatorJobType.objects.all().order_by('job_type_name')

    if request.method == 'POST':
        workflow_name = request.POST.get('workflow_name', '').strip()
        description = request.POST.get('description', '').strip()
        is_active = request.POST.get('is_active') == 'on'

        if not workflow_name:
            messages.error(request, 'Nama workflow harus diisi.')
            return redirect('admin_produksi:create_workflow', product_id=product_id)

        try:
            with transaction.atomic():
                # Create workflow
                workflow = ProductWorkflow.objects.create(
                    product=product,
                    workflow_name=workflow_name,
                    description=description if description else None,
                    is_active=is_active
                )

                # Create steps
                step_number = 1
                step_count = 0

                while True:
                    step_name = request.POST.get(
                        f'step_name_{step_number}', '').strip()
                    if not step_name:
                        break

                    step_type = request.POST.get(f'step_type_{step_number}')
                    step_notes = request.POST.get(
                        f'step_notes_{step_number}', '').strip()

                    if not step_type:
                        break

                    # Create step
                    step = ProductWorkflowStep.objects.create(
                        workflow=workflow,
                        step_number=step_number,
                        step_name=step_name,
                        notes=step_notes if step_notes else None
                    )

                    # Add machines or job types (M2M)
                    if step_type == 'machine':
                        # Get list of selected machine IDs
                        machine_ids = request.POST.getlist(
                            f'machine_ids_{step_number}')
                        if machine_ids:
                            step.machines.set(machine_ids)
                            step_count += 1
                        else:
                            step.delete()  # Delete if no machines selected

                    elif step_type == 'job_type':
                        # Get list of selected job type IDs
                        job_type_ids = request.POST.getlist(
                            f'job_type_ids_{step_number}')
                        if job_type_ids:
                            step.non_operator_job_types.set(job_type_ids)
                            step_count += 1
                        else:
                            step.delete()  # Delete if no job types selected

                    step_number += 1

                if step_count == 0:
                    workflow.delete()
                    messages.error(
                        request, 'Workflow harus memiliki minimal 1 step dengan station yang dipilih.')
                    return redirect('admin_produksi:create_workflow', product_id=product_id)

                messages.success(
                    request,
                    f'Workflow "{workflow_name}" berhasil dibuat dengan {step_count} steps.'
                )
                return redirect('admin_produksi:product_workflows')

        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            return redirect('admin_produksi:create_workflow', product_id=product_id)

    context = {
        'product': product,
        'machines': machines,
        'job_types': job_types,
    }

    return render(request, 'admin_produksi/create_workflow.html', context)


@login_required
def edit_workflow(request, workflow_id):
    """Edit existing workflow - UPDATED with M2M support"""
    if not check_admin_access(request):
        return redirect('landing:home')

    workflow = get_object_or_404(
        ProductWorkflow.objects.prefetch_related(
            'steps__machines', 'steps__non_operator_job_types'),
        id=workflow_id
    )

    # Get available stations
    machines = Machine.objects.all().order_by('machine_name')
    job_types = NonOperatorJobType.objects.all().order_by('job_type_name')

    # Get existing steps with their M2M relations
    existing_steps = []
    for step in workflow.steps.all().order_by('step_number'):
        step_data = {
            'step': step,
            'step_number': step.step_number,
            'step_name': step.step_name,
            'notes': step.notes or '',
        }

        if step.is_operator_step():
            step_data['step_type'] = 'machine'
            step_data['selected_ids'] = list(
                step.machines.values_list('id', flat=True))
        elif step.is_non_operator_step():
            step_data['step_type'] = 'job_type'
            step_data['selected_ids'] = list(
                step.non_operator_job_types.values_list('id', flat=True))

        existing_steps.append(step_data)

    if request.method == 'POST':
        workflow_name = request.POST.get('workflow_name', '').strip()
        description = request.POST.get('description', '').strip()
        is_active = request.POST.get('is_active') == 'on'

        if not workflow_name:
            messages.error(request, 'Nama workflow harus diisi.')
            return redirect('admin_produksi:edit_workflow', workflow_id=workflow_id)

        try:
            with transaction.atomic():
                # Update workflow
                workflow.workflow_name = workflow_name
                workflow.description = description if description else None
                workflow.is_active = is_active
                workflow.save()

                # Delete all existing steps
                workflow.steps.all().delete()

                # Create new steps
                step_number = 1
                step_count = 0

                while True:
                    step_name = request.POST.get(
                        f'step_name_{step_number}', '').strip()
                    if not step_name:
                        break

                    step_type = request.POST.get(f'step_type_{step_number}')
                    step_notes = request.POST.get(
                        f'step_notes_{step_number}', '').strip()

                    if not step_type:
                        break

                    # Create step
                    step = ProductWorkflowStep.objects.create(
                        workflow=workflow,
                        step_number=step_number,
                        step_name=step_name,
                        notes=step_notes if step_notes else None
                    )

                    # Add machines or job types (M2M)
                    if step_type == 'machine':
                        machine_ids = request.POST.getlist(
                            f'machine_ids_{step_number}')
                        if machine_ids:
                            step.machines.set(machine_ids)
                            step_count += 1
                        else:
                            step.delete()

                    elif step_type == 'job_type':
                        job_type_ids = request.POST.getlist(
                            f'job_type_ids_{step_number}')
                        if job_type_ids:
                            step.non_operator_job_types.set(job_type_ids)
                            step_count += 1
                        else:
                            step.delete()

                    step_number += 1

                if step_count == 0:
                    messages.error(
                        request, 'Workflow harus memiliki minimal 1 step dengan station yang dipilih.')
                    return redirect('admin_produksi:edit_workflow', workflow_id=workflow_id)

                messages.success(
                    request,
                    f'Workflow "{workflow_name}" berhasil diupdate dengan {step_count} steps.'
                )
                return redirect('admin_produksi:product_workflows')

        except Exception as e:
            messages.error(request, f'Error: {str(e)}')
            return redirect('admin_produksi:edit_workflow', workflow_id=workflow_id)

    context = {
        'workflow': workflow,
        'product': workflow.product,
        'machines': machines,
        'job_types': job_types,
        'existing_steps': existing_steps,
        'is_edit': True,
    }

    return render(request, 'admin_produksi/create_workflow.html', context)


@login_required
def delete_workflow(request, workflow_id):
    """Delete workflow"""
    if not check_admin_access(request):
        return redirect('landing:home')

    workflow = get_object_or_404(ProductWorkflow, id=workflow_id)
    workflow_name = workflow.workflow_name

    workflow.delete()
    messages.success(request, f'Workflow "{workflow_name}" berhasil dihapus.')

    return redirect('admin_produksi:product_workflows')


# ==================== JOB PROGRESS TRACKING ====================

@login_required
def job_progress_list(request):
    """List all jobs with SIMPLIFIED progress tracking - NO VERBOSE DATA"""
    if not check_admin_access(request):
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

    # Search by job number
    search_query = request.GET.get('search', '')
    if search_query:
        jobs = jobs.filter(
            Q(job_number__icontains=search_query) |
            Q(product_name_snapshot__icontains=search_query)
        )

    # Calculate SIMPLE progress for each job
    jobs_with_progress = []
    for job in jobs:
        # Get active workflow for this product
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
            # Calculate progress using workflow method
            progress_data = workflow.calculate_job_progress(job.job_number)

            # Extract ONLY the numbers we need
            total_steps = progress_data.get('total_steps', 0)
            completed_steps = len(progress_data.get('completed_steps', []))

            # Calculate percentage
            if total_steps > 0:
                progress_percentage = round(
                    (completed_steps / total_steps) * 100, 1)
            else:
                progress_percentage = 0

        # Build SIMPLE data structure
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
        'product_filter': product_filter,
        'idle_count': idle_count,
        'ongoing_count': ongoing_count,
        'finish_count': finish_count,
    }

    return render(request, 'admin_produksi/job_progress_list.html', context)

# ==================== HELPER FUNCTION FOR QC CALCULATION ====================


def calculate_qc_totals(qc_reports):
    """
    Calculate total hasil from QC reports using NEW RELATIONAL structure.

    SavedReport fields yang digunakan:
    - result_type: 'pel', 'unit', 'box', 'material', 'meter', etc
    - result_value: Decimal (sudah total untuk pel)
    - result_unit: String unit
    - result_detail: JSON (hanya untuk pel items)

    Returns: {
        'has_data': bool,
        'total_value': Decimal,
        'unit': str,
        'count': int,
        'breakdown': list of dicts,
        'formatted_total': str
    }
    """
    from decimal import Decimal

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
        # Get value using model's method
        qc_value = Decimal(str(qc.get_total_hasil_value()))
        qc_unit = qc.result_unit or 'pcs'

        # Accumulate total
        total_value += qc_value

        # Set unit from first report with valid unit
        if not unit_name and qc_unit:
            unit_name = qc_unit

        # Format display based on type
        if qc.result_type == 'pel':
            # For pel, show breakdown
            pel_items = qc.result_detail.get('pel_items', [])
            pel_count = len(pel_items)
            formatted = f"{int(qc_value)} {qc_unit} ({pel_count} pel)"
        else:
            # For other types, simple format
            if qc_value % 1 == 0:
                formatted = f"{int(qc_value)} {qc_unit}"
            else:
                formatted = f"{qc_value:.2f} {qc_unit}"

        # Add to breakdown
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

    # Format total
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


@login_required
def job_progress_detail(request, job_number):
    """Detail progress tracking for a specific job - WITH OUTPUT ACCUMULATION"""
    if not check_admin_access(request):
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

    if workflow:
        progress_data = workflow.calculate_job_progress(job_number)

        # Calculate remaining steps
        remaining_steps = progress_data['total_steps'] - \
            len(progress_data['completed_steps'])

        # Calculate total duration from completed steps
        total_duration_minutes = 0
        for step in progress_data['completed_steps']:
            total_duration_minutes += step.get('duration_minutes', 0)

        # Format duration display
        hours = total_duration_minutes // 60
        minutes = total_duration_minutes % 60
        if hours > 0:
            total_duration_display = f"{hours}h {minutes}m"
        else:
            total_duration_display = f"{minutes}m"

        # ========== NEW: Calculate OUTPUT for each completed step ==========
        # Get all reports for this job
        all_reports = SavedReport.objects.filter(
            job_number=job_number
        ).select_related('machine', 'non_operator_job_type', 'operator').order_by('end_time')

        # Add output data to each completed step
        for step_data in progress_data['completed_steps']:
            step = step_data['step']

            # Get reports for this step (M2M support)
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

            # Calculate output based on report type
            output_summary = _calculate_step_output(reports_for_step)
            step_data['output'] = output_summary

        # Add duration display to each completed step
        for step in progress_data['completed_steps']:
            duration_mins = step.get('duration_minutes', 0)
            step_hours = duration_mins // 60
            step_minutes = duration_mins % 60
            if step_hours > 0:
                step['duration_display'] = f"{step_hours}h {step_minutes}m"
            else:
                step['duration_display'] = f"{step_minutes}m"

    # ========== QC REPORTS REFERENCE (CORRECTED) ==========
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
    }

    return render(request, 'admin_produksi/job_progress_detail.html', context)


# ========== NEW HELPER FUNCTION ==========
def _calculate_step_output(reports):
    """
    Calculate output summary for a workflow step
    Returns simplified output data for display in progress tracking
    """
    if not reports:
        return {
            'has_data': False,
            'total': 0,
            'unit': 'pcs',
            'type': 'none',
            'report_count': 0,
            'formatted': '-'
        }

    # Check if it's pel type
    is_pel = any(r.result_type == 'pel' for r in reports)

    if is_pel:
        # PEL TYPE: Accumulate by pel_number
        pel_accumulator = {}

        for report in reports:
            if report.result_type == 'pel' and report.result_detail:
                pel_items = report.result_detail.get('pel_items', [])
                for item in pel_items:
                    pel_num = item['pel_number']
                    pel_value = Decimal(str(item['value']))

                    if pel_num not in pel_accumulator:
                        pel_accumulator[pel_num] = Decimal('0')
                    pel_accumulator[pel_num] += pel_value

        total_output = sum(pel_accumulator.values())
        pel_count = len(pel_accumulator)
        unit = reports[0].result_unit or 'lembar'

        return {
            'has_data': True,
            'total': total_output,
            'unit': unit,
            'type': 'pel',
            'pel_count': pel_count,
            'report_count': len(reports),
            'formatted': f"{int(total_output)} {unit} ({pel_count} pel)"
        }

    else:
        # STANDARD TYPE: Simple accumulation
        total_output = Decimal('0')
        unit = 'pcs'

        for report in reports:
            output_value = Decimal(str(report.get_total_hasil_value()))
            total_output += output_value

            # Get unit from first report with valid unit
            if not unit or unit == 'pcs':
                unit = report.result_unit or 'pcs'

        # Format output
        if total_output % 1 == 0:
            formatted = f"{int(total_output)} {unit}"
        else:
            formatted = f"{total_output:.2f} {unit}"

        return {
            'has_data': True,
            'total': total_output,
            'unit': unit,
            'type': 'standard',
            'report_count': len(reports),
            'formatted': formatted
        }


@login_required
def update_job_status_hasil(request, job_number):
    """Update job status and hasil"""
    if not check_admin_access(request):
        return redirect('landing:home')

    if request.method != 'POST':
        return redirect('admin_produksi:job_progress_detail', job_number=job_number)

    job = get_object_or_404(Job, job_number=job_number)

    # Get form data
    new_status = request.POST.get('status', '').strip()
    hasil_value = request.POST.get('hasil', '').strip()

    # Validation
    if new_status not in ['IDLE', 'ONGOING', 'FINISH']:
        messages.error(request, 'Status tidak valid.')
        return redirect('admin_produksi:job_progress_detail', job_number=job_number)

    # Update status
    old_status = job.status
    job.status = new_status

    # Update hasil if provided
    if hasil_value:
        try:
            hasil_int = int(hasil_value)
            if hasil_int < 0:
                messages.error(request, 'Hasil harus berupa angka positif.')
                return redirect('admin_produksi:job_progress_detail', job_number=job_number)
            job.hasil = hasil_int
        except ValueError:
            messages.error(request, 'Hasil harus berupa angka.')
            return redirect('admin_produksi:job_progress_detail', job_number=job_number)
    else:
        # If hasil is empty, set to None
        job.hasil = None

    # Set completed_at timestamp if status changed to FINISH
    if new_status == 'FINISH' and old_status != 'FINISH':
        if not job.completed_at:
            job.completed_at = timezone.now()
    # Clear completed_at if status changed from FINISH to other
    elif old_status == 'FINISH' and new_status != 'FINISH':
        job.completed_at = None

    job.save()

    # Success message
    if old_status != new_status:
        messages.success(
            request,
            f'Status job "{job_number}" berhasil diupdate dari {old_status} ke {new_status}.'
        )
    else:
        messages.success(
            request,
            f'Job "{job_number}" berhasil diupdate.'
        )

    return redirect('admin_produksi:job_progress_detail', job_number=job_number)


# ============================================================
# DAILY WORK REPORTS - VIEW FUNCTIONS (UPDATED)
# ============================================================

@login_required
def daily_work_reports(request):
    """Display all operator reports with filtering"""
    if not check_admin_access(request):
        return redirect('landing:home')

    # Get all saved reports
    reports = SavedReport.objects.select_related(
        'operator',
        'machine',
        'non_operator_job_type'
    ).all().order_by('-end_time')

    # ========== FILTERS ==========

    # Job Number Filter
    job_number_filter = request.GET.get('job_number', '').strip()
    if job_number_filter:
        reports = reports.filter(job_number__icontains=job_number_filter)

    # ✅ NEW: Item Name Filter
    item_name_filter = request.GET.get('item_name', '').strip()
    if item_name_filter:
        from django.db.models import Q
        reports = reports.filter(
            Q(job_data__item_name__icontains=item_name_filter)
        )

    # Machine Filter
    machine_filter = request.GET.get('machine', '')
    if machine_filter:
        try:
            reports = reports.filter(machine_id=int(machine_filter))
        except (ValueError, TypeError):
            pass

    # Non-Operator Job Type Filter
    job_type_filter = request.GET.get('job_type', '')
    if job_type_filter:
        try:
            reports = reports.filter(
                non_operator_job_type_id=int(job_type_filter))
        except (ValueError, TypeError):
            pass

    # ✅ UPDATED: Person Filter (Operator OR Assistant)
    person_filter = request.GET.get('person', '')
    if person_filter:
        try:
            person_id = int(person_filter)
            from django.db.models import Q
            reports = reports.filter(
                Q(operator_id=person_id) |
                Q(assistant_data__contains=[{'id': person_id}])
            )
        except (ValueError, TypeError):
            pass

    # Date Range Filter (start_date and end_date)
    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')
    if start_date:
        try:
            from datetime import datetime
            start = datetime.strptime(start_date, '%Y-%m-%d')
            reports = reports.filter(end_time__gte=start)
        except ValueError:
            pass
    if end_date:
        try:
            from datetime import datetime
            end = datetime.strptime(end_date, '%Y-%m-%d')
            from datetime import timedelta
            end = end + timedelta(days=1)
            reports = reports.filter(end_time__lt=end)
        except ValueError:
            pass

    # ========== PAGINATION ==========
    from django.core.paginator import Paginator
    paginator = Paginator(reports, 20)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    # ========== FILTER OPTIONS ==========
    from apps.accounts.models import CustomUser

    # Get unique machines for filter dropdown
    machines = Machine.objects.all().order_by('machine_name')

    # Get unique job types for filter dropdown
    job_types = NonOperatorJobType.objects.all().order_by('job_type_name')

    # ✅ UPDATED: Get ALL people (operators + assistants)
    # Collect all unique person IDs
    all_person_ids = set()

    # Get IDs of operators who have reports as main operator
    main_operator_ids = SavedReport.objects.filter(
        operator__isnull=False
    ).values_list('operator_id', flat=True).distinct()
    all_person_ids.update(main_operator_ids)

    # Get IDs of operators who appear in assistant_data
    all_reports_with_assistants = SavedReport.objects.exclude(
        assistant_data=[]
    ).values_list('assistant_data', flat=True)

    for asst_data in all_reports_with_assistants:
        if asst_data:
            for asst in asst_data:
                asst_id = asst.get('id')
                if asst_id:
                    all_person_ids.add(asst_id)

    # Get all people in one queryset
    all_people = CustomUser.objects.filter(
        id__in=all_person_ids,
        role='operator'
    ).order_by('full_name')

    # ========== STATISTICS ==========
    total_reports = reports.count()

    # Calculate totals
    from django.db.models import Sum, Avg
    stats = reports.aggregate(
        total_duration=Sum('durasi'),
        avg_duration=Avg('durasi'),
    )

    total_duration_hours = (stats['total_duration'] or 0) // 60
    total_duration_minutes = (stats['total_duration'] or 0) % 60
    avg_duration_minutes = stats['avg_duration'] or 0

    context = {
        'page_obj': page_obj,
        'reports': page_obj.object_list,
        'total_reports': total_reports,
        'total_duration_hours': total_duration_hours,
        'total_duration_minutes': total_duration_minutes,
        'avg_duration_minutes': round(avg_duration_minutes, 1),

        # Filter options
        'machines': machines,
        'job_types': job_types,
        'all_people': all_people,  # ✅ PENTING: Variabel ini

        # Current filters
        'job_number_filter': job_number_filter,
        'item_name_filter': item_name_filter,  # ✅ NEW
        'machine_filter': machine_filter,
        'job_type_filter': job_type_filter,
        'person_filter': person_filter,  # ✅ Changed from operator_filter
        'start_date': start_date,
        'end_date': end_date,
    }

    return render(request, 'admin_produksi/daily_work_reports.html', context)


@login_required
def daily_work_report_detail(request, report_id):
    """Get detailed report data for modal (AJAX endpoint)"""
    if not check_admin_access(request):
        from django.http import JsonResponse
        return JsonResponse({'error': 'Access denied'}, status=403)

    try:
        report = SavedReport.objects.select_related(
            'operator',
            'machine',
            'non_operator_job_type'
        ).get(id=report_id)

        # Build detailed data
        data = {
            'id': report.id,
            'job_number': report.job_number,
            'job_data': report.job_data,

            # Operator info
            'operator_name': report.operator_name,
            'operator_id': report.operator.id if report.operator else None,

            # Job type info
            'is_operator_job': report.is_operator_job(),
            'is_non_operator_job': report.is_non_operator_job(),
            'machine_name': report.machine_name,
            'machine_id': report.machine.id if report.machine else None,
            'job_type_name': report.non_operator_job_type_name,
            'job_type_id': report.non_operator_job_type.id if report.non_operator_job_type else None,

            # Time tracking
            'start_time': report.start_time.strftime('%Y-%m-%d %H:%M:%S'),
            'end_time': report.end_time.strftime('%Y-%m-%d %H:%M:%S'),
            'durasi': report.durasi,
            'duration_display': report.get_duration_display(),

            # ✅ UPDATED: Include both overtime types
            'is_overtime': report.is_overtime,
            'is_special_overtime': report.is_special_overtime,
            'overtime_type_display': report.get_overtime_type_display(),

            # Results
            'result_type': report.result_type,
            'result_value': float(report.result_value) if report.result_value else 0,
            'result_unit': report.result_unit,
            'result_detail': report.result_detail,
            'hasil_display': report.get_hasil_display(),

            # Notes
            'keterangan': report.keterangan or '',

            # Assistants
            'assistant_data': report.assistant_data,

            # Metadata
            'saved_at': report.saved_at.strftime('%Y-%m-%d %H:%M:%S'),
        }

        from django.http import JsonResponse
        return JsonResponse(data)

    except SavedReport.DoesNotExist:
        from django.http import JsonResponse
        return JsonResponse({'error': 'Report not found'}, status=404)


# ============================================================
# ✅ UPDATED: EXPORT TO EXCEL WITH OVERTIME TYPES
# ============================================================

@login_required
def export_daily_reports_excel(request):
    """
    Export daily work reports to Excel with INDIVIDUAL separation:
    - Each person (operator + assistants) gets separate row
    - Duration is the same for all (they worked together)
    - Includes overtime type (Normal/Holiday)
    """
    if not check_admin_access(request):
        return redirect('landing:home')

    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
        from django.http import HttpResponse
        from datetime import datetime

        # Get filtered reports (same filters as main view)
        reports = SavedReport.objects.select_related(
            'operator',
            'machine',
            'non_operator_job_type'
        ).all().order_by('-end_time')

        # Apply same filters
        job_number_filter = request.GET.get('job_number', '').strip()
        if job_number_filter:
            reports = reports.filter(job_number__icontains=job_number_filter)

        item_name_filter = request.GET.get('item_name', '').strip()
        if item_name_filter:
            from django.db.models import Q
            reports = reports.filter(
                Q(job_data__item_name__icontains=item_name_filter)
            )

        machine_filter = request.GET.get('machine', '')
        if machine_filter:
            try:
                reports = reports.filter(machine_id=int(machine_filter))
            except (ValueError, TypeError):
                pass

        job_type_filter = request.GET.get('job_type', '')
        if job_type_filter:
            try:
                reports = reports.filter(
                    non_operator_job_type_id=int(job_type_filter))
            except (ValueError, TypeError):
                pass

        person_filter = request.GET.get('person', '')
        if person_filter:
            try:
                person_id = int(person_filter)
                from django.db.models import Q
                reports = reports.filter(
                    Q(operator_id=person_id) |
                    Q(assistant_data__contains=[{'id': person_id}])
                )
            except (ValueError, TypeError):
                pass

        start_date = request.GET.get('start_date', '')
        end_date = request.GET.get('end_date', '')
        if start_date:
            try:
                start = datetime.strptime(start_date, '%Y-%m-%d')
                reports = reports.filter(end_time__gte=start)
            except ValueError:
                pass
        if end_date:
            try:
                from datetime import timedelta
                end = datetime.strptime(end_date, '%Y-%m-%d')
                end = end + timedelta(days=1)
                reports = reports.filter(end_time__lt=end)
            except ValueError:
                pass

        # Create workbook
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Laporan Kerja Harian"

        # ========== STYLING ==========
        header_font = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
        header_fill = PatternFill(
            start_color='2563EB', end_color='2563EB', fill_type='solid')
        header_alignment = Alignment(
            horizontal='center', vertical='center', wrap_text=True)

        cell_font = Font(name='Calibri', size=10)
        cell_alignment = Alignment(horizontal='left', vertical='center')
        center_alignment = Alignment(horizontal='center', vertical='center')

        thin_border = Border(
            left=Side(style='thin', color='D1D5DB'),
            right=Side(style='thin', color='D1D5DB'),
            top=Side(style='thin', color='D1D5DB'),
            bottom=Side(style='thin', color='D1D5DB')
        )

        # ========== HEADERS ==========
        headers = [
            'No',
            'Tanggal',
            'Nama Pekerja',
            'Peran',
            'Job Number',
            'Item Name',
            'Jenis Pekerjaan',
            'Mesin/Tipe',
            'Durasi (menit)',
            'Durasi (jam)',
            'Hasil',
            'Tipe Lembur',  # ✅ UPDATED: Changed from "Status Lembur"
            'Keterangan'
        ]

        for col_num, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_num)
            cell.value = header
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_alignment
            cell.border = thin_border

        # Set column widths
        column_widths = [5, 12, 20, 12, 15, 25, 20,
                         20, 12, 10, 15, 18, 30]  # ✅ Adjusted width for "Tipe Lembur"
        for i, width in enumerate(column_widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = width

        # ========== DATA ROWS WITH INDIVIDUAL SEPARATION ==========
        row_num = 2
        counter = 1

        for report in reports:
            # Get basic info
            tanggal = report.end_time.strftime('%d/%m/%Y')
            job_number = report.job_number
            item_name = report.job_data.get(
                'item_name', '-') if report.job_data else '-'

            if report.is_operator_job():
                jenis_pekerjaan = "Operator"
                mesin_tipe = report.machine_name or '-'
            elif report.is_non_operator_job():
                jenis_pekerjaan = "Non-Operator"
                mesin_tipe = report.non_operator_job_type_name or '-'
            else:
                jenis_pekerjaan = "-"
                mesin_tipe = "-"

            durasi_menit = report.durasi
            durasi_jam = f"{durasi_menit // 60}h {durasi_menit % 60}m"
            hasil = report.get_hasil_display()

            # ✅ UPDATED: Get overtime type
            if report.is_special_overtime:
                tipe_lembur = "Lembur Hari Libur"
            elif report.is_overtime:
                tipe_lembur = "Lembur Biasa"
            else:
                tipe_lembur = "Normal"

            keterangan = report.keterangan or '-'

            # ✅ ROW 1: MAIN OPERATOR
            ws.cell(row=row_num, column=1, value=counter)
            ws.cell(row=row_num, column=2, value=tanggal)
            ws.cell(row=row_num, column=3, value=report.operator_name)
            ws.cell(row=row_num, column=4, value="Operator Kepala")
            ws.cell(row=row_num, column=5, value=job_number)
            ws.cell(row=row_num, column=6, value=item_name)
            ws.cell(row=row_num, column=7, value=jenis_pekerjaan)
            ws.cell(row=row_num, column=8, value=mesin_tipe)
            ws.cell(row=row_num, column=9, value=durasi_menit)
            ws.cell(row=row_num, column=10, value=durasi_jam)
            ws.cell(row=row_num, column=11, value=hasil)
            ws.cell(row=row_num, column=12, value=tipe_lembur)  # ✅ UPDATED
            ws.cell(row=row_num, column=13, value=keterangan)

            # Apply styling
            for col in range(1, 14):
                cell = ws.cell(row=row_num, column=col)
                cell.font = cell_font
                cell.alignment = cell_alignment if col > 2 else center_alignment
                cell.border = thin_border

            row_num += 1
            counter += 1

            # ✅ ROW 2+: ASSISTANTS (SEPARATE ROWS)
            if report.assistant_data:
                for assistant in report.assistant_data:
                    ws.cell(row=row_num, column=1, value=counter)
                    ws.cell(row=row_num, column=2, value=tanggal)
                    ws.cell(row=row_num, column=3,
                            value=assistant.get('name', '-'))
                    ws.cell(row=row_num, column=4, value="Asisten")
                    ws.cell(row=row_num, column=5, value=job_number)
                    ws.cell(row=row_num, column=6, value=item_name)
                    ws.cell(row=row_num, column=7, value=jenis_pekerjaan)
                    ws.cell(row=row_num, column=8, value=mesin_tipe)
                    ws.cell(row=row_num, column=9, value=durasi_menit)
                    ws.cell(row=row_num, column=10, value=durasi_jam)
                    ws.cell(row=row_num, column=11, value=hasil)
                    ws.cell(row=row_num, column=12,
                            value=tipe_lembur)  # ✅ UPDATED
                    ws.cell(row=row_num, column=13, value=keterangan)

                    # Apply styling
                    for col in range(1, 14):
                        cell = ws.cell(row=row_num, column=col)
                        cell.font = cell_font
                        cell.alignment = cell_alignment if col > 2 else center_alignment
                        cell.border = thin_border

                    row_num += 1
                    counter += 1

        # ========== SUMMARY ROW ==========
        summary_row = row_num + 1
        ws.cell(row=summary_row, column=1, value="TOTAL")
        ws.cell(row=summary_row, column=1).font = Font(
            name='Calibri', size=11, bold=True)

        # Apply summary styling
        for col in range(1, 14):
            cell = ws.cell(row=summary_row, column=col)
            cell.fill = PatternFill(
                start_color='F3F4F6', end_color='F3F4F6', fill_type='solid')
            cell.border = thin_border

        # Freeze first row
        ws.freeze_panes = 'A2'

        # ========== PREPARE RESPONSE ==========
        response = HttpResponse(
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )

        # Generate filename
        date_str = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'Laporan_Kerja_Harian_{date_str}.xlsx'
        response['Content-Disposition'] = f'attachment; filename="{filename}"'

        # Save workbook to response
        wb.save(response)

        return response

    except ImportError:
        from django.contrib import messages
        messages.error(
            request, 'Library openpyxl tidak terinstall. Install dengan: pip install openpyxl')
        return redirect('admin_produksi:daily_work_reports')

    except Exception as e:
        from django.contrib import messages
        import traceback
        traceback.print_exc()
        messages.error(request, f'Gagal export Excel: {str(e)}')
        return redirect('admin_produksi:daily_work_reports')


@login_required
def edit_daily_report(request, report_id):
    """Edit existing daily work report"""
    if not check_admin_access(request):
        return redirect('landing:home')

    report = get_object_or_404(
        SavedReport.objects.select_related(
            'machine', 'non_operator_job_type', 'operator'),
        id=report_id
    )

    # Get all operators for assistant selection
    from apps.accounts.models import CustomUser
    all_operators = CustomUser.objects.filter(
        role='operator'
    ).exclude(id=report.operator.id if report.operator else None).order_by('full_name')

    # Get current assistant IDs
    current_assistant_ids = [asst['id']
                             for asst in report.assistant_data] if report.assistant_data else []

    context = {
        'report': report,
        'all_operators': all_operators,
        'current_assistant_ids': current_assistant_ids,
    }

    return render(request, 'admin_produksi/edit_daily_report.html', context)


@login_required
@require_POST
def update_daily_report(request, report_id):
    """Update daily work report"""
    if not check_admin_access(request):
        return JsonResponse({'error': 'Access denied'}, status=403)

    report = get_object_or_404(SavedReport, id=report_id)

    try:
        with transaction.atomic():
            # Get form data
            hasil_type = request.POST.get('hasil_type', '').strip()
            keterangan = request.POST.get('keterangan', '').strip()
            assistant_ids = request.POST.getlist('assistants[]')
            duration_minutes = request.POST.get(
                'duration_minutes', '').strip()

            # Validate
            if not hasil_type:
                return JsonResponse({'success': False, 'error': 'Pilih jenis hasil terlebih dahulu'}, status=400)

            # Update duration
            if duration_minutes and duration_minutes.isdigit():
                report.durasi = int(duration_minutes)

            # Update result based on type
            if hasil_type == 'pel':
                pel_count_str = request.POST.get('pel_count', '0')
                try:
                    pel_count = int(pel_count_str)
                except ValueError:
                    pel_count = 0

                if pel_count == 0:
                    return JsonResponse({'success': False, 'error': 'Tambahkan minimal 1 pel'}, status=400)

                pel_items = []
                total_value = 0
                for i in range(1, pel_count + 1):
                    pel_value_str = request.POST.get(
                        f'pel_{i}', '').strip()
                    if pel_value_str:
                        try:
                            value_int = int(pel_value_str)
                            if value_int > 0:
                                pel_items.append({
                                    'pel_number': i,
                                    'value': value_int
                                })
                                total_value += value_int
                        except ValueError:
                            pass

                if not pel_items:
                    return JsonResponse({'success': False, 'error': 'Masukkan nilai pel yang valid'}, status=400)

                report.result_type = 'pel'
                report.result_value = Decimal(total_value)
                report.result_unit = 'lembar'
                report.result_detail = {'pel_items': pel_items}

            elif hasil_type == 'unit':
                value_str = request.POST.get(
                    'hasil_value_unit', '').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah unit'}, status=400)
                try:
                    value_int = int(value_str)
                    if value_int <= 0:
                        return JsonResponse({'success': False, 'error': 'Jumlah unit harus > 0'}, status=400)
                    report.result_type = 'unit'
                    report.result_value = Decimal(value_int)
                    report.result_unit = 'pcs'
                    report.result_detail = {}
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Jumlah unit tidak valid'}, status=400)

            elif hasil_type == 'material':
                value_str = request.POST.get(
                    'hasil_value_material', '').strip()
                unit = request.POST.get('material_unit', 'rim').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah material'}, status=400)
                try:
                    value_decimal = Decimal(value_str)
                    if value_decimal <= 0:
                        return JsonResponse({'success': False, 'error': 'Jumlah material harus > 0'}, status=400)
                    report.result_type = 'material'
                    report.result_value = value_decimal
                    report.result_unit = unit
                    report.result_detail = {}
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Jumlah material tidak valid'}, status=400)

            elif hasil_type == 'meter':
                value_str = request.POST.get(
                    'hasil_value_meter', '').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan panjang meter'}, status=400)
                try:
                    value_decimal = Decimal(value_str)
                    if value_decimal <= 0:
                        return JsonResponse({'success': False, 'error': 'Panjang meter harus > 0'}, status=400)
                    report.result_type = 'meter'
                    report.result_value = value_decimal
                    report.result_unit = 'meter'
                    report.result_detail = {}
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Panjang meter tidak valid'}, status=400)

            elif hasil_type == 'box':
                value_str = request.POST.get('hasil_value_box', '').strip()
                if not value_str:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah box'}, status=400)
                try:
                    value_int = int(value_str)
                    if value_int <= 0:
                        return JsonResponse({'success': False, 'error': 'Jumlah box harus > 0'}, status=400)
                    report.result_type = 'box'
                    report.result_value = Decimal(value_int)
                    report.result_unit = 'box'
                    report.result_detail = {}
                except (ValueError, InvalidOperation):
                    return JsonResponse({'success': False, 'error': 'Jumlah box tidak valid'}, status=400)

            elif hasil_type == 'other':
                value_str = request.POST.get(
                    'hasil_value_other', '').strip()
                unit = request.POST.get('hasil_unit_other', '').strip()
                if not value_str or not unit:
                    return JsonResponse({'success': False, 'error': 'Masukkan jumlah dan satuan'}, status=400)
                try:
                    value_decimal = Decimal(value_str)
                    report.result_type = 'other'
                    report.result_value = value_decimal
                    report.result_unit = unit
                    report.result_detail = {}
                except (ValueError, InvalidOperation):
                    report.result_type = 'other'
                    report.result_value = Decimal('0')
                    report.result_unit = unit
                    report.result_detail = {}

            # Update keterangan
            report.keterangan = keterangan if keterangan else None

            # Update assistants
            from apps.accounts.models import CustomUser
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
                                'duration': report.durasi
                            })
                        except (ValueError, CustomUser.DoesNotExist):
                            continue
            report.assistant_data = assistant_data

            # Save
            report.save()

            return JsonResponse({
                'success': True,
                'message': 'Laporan berhasil diupdate!',
                'redirect_url': '/admin-produksi/daily-work-reports/'
            })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
def toggle_overtime(request, report_id):
    """Toggle normal overtime status (lembur biasa)"""
    if not check_admin_access(request):
        return JsonResponse({'error': 'Access denied'}, status=403)

    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    try:
        report = SavedReport.objects.get(id=report_id)

        # Toggle is_overtime, dan pastikan is_special_overtime False
        report.is_overtime = not report.is_overtime

        # Jika mengaktifkan lembur biasa, matikan lembur special
        if report.is_overtime:
            report.is_special_overtime = False

        report.save()

        return JsonResponse({
            'success': True,
            'is_overtime': report.is_overtime,
            'is_special_overtime': report.is_special_overtime,
            'message': f'Status lembur biasa {"diaktifkan" if report.is_overtime else "dinonaktifkan"}'
        })

    except SavedReport.DoesNotExist:
        return JsonResponse({'error': 'Report not found'}, status=404)
    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse({'error': str(e)}, status=500)


@login_required
def toggle_special_overtime(request, report_id):
    """Toggle special overtime status (lembur hari libur)"""
    if not check_admin_access(request):
        return JsonResponse({'error': 'Access denied'}, status=403)

    if request.method != 'POST':
        return JsonResponse({'error': 'Method not allowed'}, status=405)

    try:
        report = SavedReport.objects.get(id=report_id)

        # Toggle is_special_overtime, dan pastikan is_overtime False
        report.is_special_overtime = not report.is_special_overtime

        # Jika mengaktifkan lembur special, matikan lembur biasa
        if report.is_special_overtime:
            report.is_overtime = False

        report.save()

        return JsonResponse({
            'success': True,
            'is_overtime': report.is_overtime,
            'is_special_overtime': report.is_special_overtime,
            'message': f'Status lembur hari libur {"diaktifkan" if report.is_special_overtime else "dinonaktifkan"}'
        })

    except SavedReport.DoesNotExist:
        return JsonResponse({'error': 'Report not found'}, status=404)
    except Exception as e:
        import traceback
        traceback.print_exc()
        return JsonResponse({'error': str(e)}, status=500)

# ============================================================================
# HELPER FUNCTIONS for Waste Analysis Calculation
# Add to apps/admin_produksi/views.py (sebelum view functions)
# ============================================================================


def calculate_waste_with_threshold(threshold, reports, step):
    """
    Calculate waste comparison antara actual vs threshold

    Args:
        threshold: JobWasteThreshold object (bisa None)
        reports: List of SavedReport untuk step ini
        step: ProductWorkflowStep object

    Returns:
        dict dengan analysis data
    """
    if not threshold:
        # Jika tidak ada threshold, return data kosong
        return {
            'has_threshold': False,
            'threshold': None,
            'reports': reports,
            'report_count': len(reports),
            'status': 'no_threshold',
            'message': 'Threshold belum di-set untuk step ini'
        }

    result_type = threshold.result_type

    # Handle different result types
    if result_type == 'pel':
        return _calculate_pel_waste(threshold, reports, step)
    else:
        return _calculate_standard_waste(threshold, reports, step)


def _calculate_pel_waste(threshold, reports, step):
    """
    Calculate waste untuk tipe PEL dengan per-pel breakdown
    FIXED: Akumulasi per pel_number dari multiple reports
    """

    # ========== STEP 1: Collect and ACCUMULATE pel items by pel_number ==========
    pel_accumulator = {}  # {pel_number: {'total_value': X, 'operators': [], 'report_ids': []}}

    for report in reports:
        if report.result_type == 'pel' and report.result_detail:
            pel_items = report.result_detail.get('pel_items', [])
            for item in pel_items:
                pel_num = item['pel_number']
                pel_value = Decimal(str(item['value']))

                if pel_num not in pel_accumulator:
                    pel_accumulator[pel_num] = {
                        'total_value': Decimal('0'),
                        'operators': [],
                        'report_ids': []
                    }

                # Accumulate value
                pel_accumulator[pel_num]['total_value'] += pel_value

                # Track operators (avoid duplicates)
                if report.operator_name not in pel_accumulator[pel_num]['operators']:
                    pel_accumulator[pel_num]['operators'].append(
                        report.operator_name)

                # Track report IDs
                if report.id not in pel_accumulator[pel_num]['report_ids']:
                    pel_accumulator[pel_num]['report_ids'].append(report.id)

    if not pel_accumulator:
        return {
            'has_threshold': True,
            'threshold': threshold,
            'result_type': 'pel',
            'has_data': False,
            'message': 'Tidak ada data pel dari reports',
            'status': 'no_data'
        }

    # ========== STEP 2: Calculate per-pel comparison ==========
    threshold_per_pel = Decimal(str(threshold.threshold_value))
    per_pel_breakdown = []

    # Sort pel numbers
    sorted_pel_numbers = sorted(pel_accumulator.keys())

    for pel_num in sorted_pel_numbers:
        actual = pel_accumulator[pel_num]['total_value']
        waste = threshold_per_pel - actual
        waste_percent = float((waste / threshold_per_pel * 100)
                              ) if threshold_per_pel > 0 else 0

        # Determine status
        if waste_percent < 0:
            status = 'surplus'
            status_color = 'blue'
            status_icon = 'fa-arrow-up'
        elif waste_percent == 0:
            status = 'perfect'
            status_color = 'green'
            status_icon = 'fa-check'
        elif waste_percent < 5:
            status = 'good'
            status_color = 'green'
            status_icon = 'fa-check-circle'
        elif waste_percent < 10:
            status = 'acceptable'
            status_color = 'yellow'
            status_icon = 'fa-exclamation-circle'
        else:
            status = 'critical'
            status_color = 'red'
            status_icon = 'fa-exclamation-triangle'

        # Format operators display
        operators_display = ", ".join(pel_accumulator[pel_num]['operators'])
        report_count = len(pel_accumulator[pel_num]['report_ids'])

        per_pel_breakdown.append({
            'pel_number': pel_num,
            'actual': actual,
            'threshold': threshold_per_pel,
            'waste': waste,
            'waste_percent': waste_percent,
            'status': status,
            'status_color': status_color,
            'status_icon': status_icon,
            'operators': operators_display,
            'report_count': report_count,  # How many reports contributed to this pel
        })

    # ========== STEP 3: Calculate totals ==========
    total_actual = sum(item['total_value']
                       for item in pel_accumulator.values())
    pel_count = len(pel_accumulator)
    total_threshold = threshold_per_pel * pel_count
    total_waste = total_threshold - total_actual
    total_waste_percent = float(
        (total_waste / total_threshold * 100)) if total_threshold > 0 else 0

    # Determine overall status
    if abs(total_waste_percent) < 5:
        overall_status = 'good'
        overall_color = 'green'
        overall_icon = 'fa-check-circle'
    elif abs(total_waste_percent) < 10:
        overall_status = 'acceptable'
        overall_color = 'yellow'
        overall_icon = 'fa-exclamation-circle'
    else:
        overall_status = 'critical'
        overall_color = 'red'
        overall_icon = 'fa-exclamation-triangle'

    # Check pel count match
    expected_count = threshold.expected_item_count
    pel_count_match = (expected_count is None) or (pel_count == expected_count)

    return {
        'has_threshold': True,
        'threshold': threshold,
        'result_type': 'pel',
        'has_data': True,

        # Per-pel data
        'per_pel_breakdown': per_pel_breakdown,

        # Totals
        'total_actual': total_actual,
        'total_threshold': total_threshold,
        'total_waste': total_waste,
        'total_waste_percent': total_waste_percent,

        # Pel count
        'pel_count': pel_count,
        'expected_pel_count': expected_count,
        'pel_count_match': pel_count_match,

        # Averages
        'average_per_pel': total_actual / pel_count if pel_count > 0 else 0,

        # Status
        'status': overall_status,
        'status_color': overall_color,
        'status_icon': overall_icon,

        # Raw reports
        'reports': reports,
        'report_count': len(reports),
    }


def _calculate_standard_waste(threshold, reports, step):
    """
    Calculate waste untuk tipe non-pel (unit, material, meter, box, other)
    FIXED: No unit conversion - use actual values as-is
    """

    # ========== Aggregate total dari reports (NO CONVERSION) ==========
    total_actual = Decimal('0')
    total_duration = 0
    report_details = []

    # Get threshold unit for validation
    threshold_unit = threshold.threshold_unit.lower()

    for report in reports:
        # Get raw value WITHOUT conversion
        output_value = Decimal(str(report.get_total_hasil_value()))
        output_unit = (report.result_unit or 'pcs').lower()

        # Add to total (no conversion)
        total_actual += output_value
        total_duration += report.durasi

        # Check unit mismatch warning
        unit_mismatch = (threshold_unit != output_unit)

        report_details.append({
            'id': report.id,
            'operator_name': report.operator_name,
            'hasil': output_value,
            'unit': report.result_unit or 'pcs',
            'station_name': report.machine_name if report.is_operator_job() else report.non_operator_job_type_name,
            'unit_mismatch': unit_mismatch,  # Flag for warning
        })

    if total_actual == 0:
        return {
            'has_threshold': True,
            'threshold': threshold,
            'result_type': threshold.result_type,
            'has_data': False,
            'message': 'Tidak ada data dari reports',
            'status': 'no_data'
        }

    # ========== Calculate waste (same unit comparison) ==========
    threshold_value = Decimal(str(threshold.threshold_value))
    waste = threshold_value - total_actual
    waste_percent = float((waste / threshold_value * 100)
                          ) if threshold_value > 0 else 0

    # Determine status
    if waste_percent < 0:
        status = 'surplus'
        status_color = 'blue'
        status_icon = 'fa-arrow-up'
    elif waste_percent == 0:
        status = 'perfect'
        status_color = 'green'
        status_icon = 'fa-check'
    elif waste_percent < 5:
        status = 'good'
        status_color = 'green'
        status_icon = 'fa-check-circle'
    elif waste_percent < 10:
        status = 'acceptable'
        status_color = 'yellow'
        status_icon = 'fa-exclamation-circle'
    else:
        status = 'critical'
        status_color = 'red'
        status_icon = 'fa-exclamation-triangle'

    return {
        'has_threshold': True,
        'threshold': threshold,
        'result_type': threshold.result_type,
        'has_data': True,

        # Values
        'total_actual': total_actual,
        'total_threshold': threshold_value,
        'total_waste': waste,
        'total_waste_percent': waste_percent,

        # Status
        'status': status,
        'status_color': status_color,
        'status_icon': status_icon,

        # Reports
        'reports': reports,
        'report_count': len(reports),
        'report_details': report_details,
        'total_duration': total_duration,
    }

# ==================== WASTE ANALYSIS ====================


@login_required
def waste_analysis(request):
    """
    Waste Analysis - List semua jobs yang bisa dianalisis
    """
    if not check_admin_access(request):
        return redirect('landing:home')

    # Get filter parameters
    search_query = request.GET.get('search', '').strip()
    status_filter = request.GET.get('status', '')
    product_filter = request.GET.get('product', '')

    # Base queryset - hanya jobs yang punya product dengan workflow aktif
    jobs_query = Job.objects.select_related('product').filter(
        product__isnull=False,  # Product harus ada
        product__workflows__is_active=True  # Product punya active workflow
    ).distinct()

    # Apply filters
    if search_query:
        jobs_query = jobs_query.filter(
            Q(job_number__icontains=search_query) |
            Q(product__name__icontains=search_query) |
            # ✅ TAMBAHKAN: Search by item_name
            Q(item_name__icontains=search_query) |
            Q(dynamic_data__book_name__icontains=search_query)
        )

    if status_filter:
        jobs_query = jobs_query.filter(status=status_filter)

    if product_filter:
        jobs_query = jobs_query.filter(product_id=product_filter)

    # Get all products untuk filter dropdown
    products_with_workflow = Product.objects.filter(
        workflows__is_active=True
    ).distinct()

    # Prepare jobs data
    jobs_list = []
    for job in jobs_query:
        # Count reports untuk job ini
        report_count = SavedReport.objects.filter(
            job_number=job.job_number).count()

        # Get active workflow
        workflow = ProductWorkflow.objects.filter(
            product=job.product,
            is_active=True
        ).first()

        # Get book name dari dynamic_data
        book_name = job.dynamic_data.get('book_name', '-')

        jobs_list.append({
            'job': job,
            'item_name': job.item_name,  # ✅ TAMBAHKAN: Include item_name
            'book_name': book_name,
            'report_count': report_count,
            'workflow': workflow,
            'has_reports': report_count > 0,
            'can_analyze': workflow is not None and report_count > 0
        })

    context = {
        'jobs': jobs_list,
        'products': products_with_workflow,
        'search_query': search_query,
        'status_filter': status_filter,
        'product_filter': product_filter,
        'STATUS_CHOICES': Job.STATUS_CHOICES,
    }
    return render(request, 'admin_produksi/waste_analysis_list.html', context)


@login_required
def waste_analysis_threshold_form(request, job_number):
    """
    Form untuk set/edit threshold per step untuk waste analysis
    """
    if not check_admin_access(request):
        return redirect('landing:home')

    # Get job
    job = get_object_or_404(Job, job_number=job_number)

    if not job.product:
        messages.error(
            request, f'Job {job_number} tidak memiliki product yang valid.')
        return redirect('admin_produksi:waste_analysis')

    # Get active workflow
    workflow = ProductWorkflow.objects.filter(
        product=job.product,
        is_active=True
    ).prefetch_related('steps__machines', 'steps__non_operator_job_types').first()

    if not workflow:
        messages.error(
            request, f'Product "{job.get_product_name()}" tidak memiliki workflow aktif.')
        return redirect('admin_produksi:waste_analysis')

    # Get workflow steps
    workflow_steps = workflow.steps.all().order_by('step_number')

    if not workflow_steps.exists():
        messages.warning(
            request, f'Workflow untuk product "{job.get_product_name()}" tidak memiliki langkah kerja.')
        return redirect('admin_produksi:waste_analysis')

    # Get existing thresholds
    existing_thresholds = {}
    for threshold in job.waste_thresholds.all():
        existing_thresholds[threshold.workflow_step_id] = threshold

    # Prepare steps data
    steps_data = []
    for step in workflow_steps:
        existing_threshold = existing_thresholds.get(step.id)

        steps_data.append({
            'step': step,
            'existing_threshold': existing_threshold,
            'has_threshold': existing_threshold is not None,
        })

    # Get book name
    book_name = job.dynamic_data.get('book_name', '-')

    context = {
        'job': job,
        'book_name': book_name,
        'workflow': workflow,
        'steps_data': steps_data,
        'RESULT_TYPE_CHOICES': JobWasteThreshold._meta.get_field('result_type').choices,
    }

    return render(request, 'admin_produksi/waste_analysis_threshold_form.html', context)


# ==================== SAVE WASTE THRESHOLDS ====================

@login_required
@require_POST
def save_waste_thresholds(request, job_number):
    """Save threshold data untuk waste analysis"""
    if not check_admin_access(request):
        return redirect('landing:home')

    job = get_object_or_404(Job, job_number=job_number)

    try:
        with transaction.atomic():
            # Get workflow
            workflow = ProductWorkflow.objects.filter(
                product=job.product,
                is_active=True
            ).first()

            if not workflow:
                messages.error(request, 'Workflow tidak ditemukan.')
                return redirect('admin_produksi:waste_analysis')

            workflow_steps = workflow.steps.all()
            saved_count = 0

            # Loop through each step
            for step in workflow_steps:
                step_id = step.id

                # Get form data for this step
                result_type = request.POST.get(
                    f'result_type_{step_id}', '').strip()
                threshold_value = request.POST.get(
                    f'threshold_value_{step_id}', '').strip()
                threshold_unit = request.POST.get(
                    f'threshold_unit_{step_id}', '').strip()
                is_per_item = request.POST.get(
                    f'is_per_item_{step_id}') == 'on'
                expected_count = request.POST.get(
                    f'expected_count_{step_id}', '').strip()
                notes = request.POST.get(f'notes_{step_id}', '').strip()

                # Skip if no threshold value
                if not threshold_value or not result_type:
                    # Delete existing threshold if any
                    JobWasteThreshold.objects.filter(
                        job=job, workflow_step=step).delete()
                    continue

                # Validate threshold value
                try:
                    threshold_value_decimal = Decimal(threshold_value)
                    if threshold_value_decimal <= 0:
                        continue
                except (ValueError, InvalidOperation):
                    continue

                # Validate expected count
                expected_count_int = None
                if expected_count:
                    try:
                        expected_count_int = int(expected_count)
                        if expected_count_int < 1:
                            expected_count_int = None
                    except ValueError:
                        expected_count_int = None

                # Create or update threshold
                threshold, created = JobWasteThreshold.objects.update_or_create(
                    job=job,
                    workflow_step=step,
                    defaults={
                        'result_type': result_type,
                        'threshold_value': threshold_value_decimal,
                        'threshold_unit': threshold_unit if threshold_unit else 'pcs',
                        'is_per_item': is_per_item,
                        'expected_item_count': expected_count_int,
                        'notes': notes if notes else None,
                        'created_by': request.user,
                    }
                )

                saved_count += 1

            if saved_count > 0:
                messages.success(
                    request,
                    f'Threshold berhasil disimpan untuk {saved_count} step(s).'
                )
            else:
                messages.warning(request, 'Tidak ada threshold yang disimpan.')

            # Redirect to waste analysis detail
            return redirect('admin_produksi:waste_analysis_detail', job_number=job_number)

    except Exception as e:
        messages.error(request, f'Error: {str(e)}')
        return redirect('admin_produksi:waste_analysis_threshold_form', job_number=job_number)


@login_required
def waste_analysis_detail(request, job_number):
    """
    Waste Analysis Detail - UPDATED with Threshold Comparison
    """
    if not check_admin_access(request):
        return redirect('landing:home')

    # Get job
    job = get_object_or_404(Job, job_number=job_number)

    if not job.product:
        messages.error(
            request, f'Job {job_number} tidak memiliki product yang valid.')
        return redirect('admin_produksi:waste_analysis')

    # Get active workflow
    workflow = ProductWorkflow.objects.filter(
        product=job.product,
        is_active=True
    ).prefetch_related('steps__machines', 'steps__non_operator_job_types').first()

    if not workflow:
        messages.error(
            request, f'Product "{job.get_product_name()}" tidak memiliki workflow aktif.')
        return redirect('admin_produksi:waste_analysis')

    # Get workflow steps
    workflow_steps = workflow.steps.all().order_by('step_number')

    if not workflow_steps.exists():
        messages.warning(
            request, f'Workflow untuk product "{job.get_product_name()}" tidak memiliki langkah kerja.')
        return redirect('admin_produksi:waste_analysis')

    # Check if thresholds exist
    thresholds_exist = job.waste_thresholds.exists()

    if not thresholds_exist:
        # Redirect to threshold form
        messages.info(
            request, 'Silakan set threshold terlebih dahulu untuk menganalisis waste.')
        return redirect('admin_produksi:waste_analysis_threshold_form', job_number=job_number)

    # Get all thresholds for this job
    thresholds_dict = {}
    for threshold in job.waste_thresholds.select_related('workflow_step'):
        thresholds_dict[threshold.workflow_step_id] = threshold

    # Fetch ALL reports untuk job ini
    all_reports = SavedReport.objects.filter(
        job_number=job.job_number
    ).select_related('machine', 'non_operator_job_type', 'operator').order_by('end_time')

    # Process each step with threshold comparison
    analysis_data = []

    for step in workflow_steps:
        # Get threshold for this step
        threshold = thresholds_dict.get(step.id)

        # Filter reports for this step (M2M support)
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

        # Calculate waste with threshold
        waste_analysis = calculate_waste_with_threshold(
            threshold, reports_for_step, step)

        # Add step info
        waste_analysis['step_number'] = step.step_number
        waste_analysis['step_name'] = step.step_name
        waste_analysis['station_names'] = step.get_station_names()
        waste_analysis['station_type'] = step.get_station_type()

        analysis_data.append(waste_analysis)

    # Calculate summary
    total_steps = len(analysis_data)
    steps_with_threshold = sum(
        1 for step in analysis_data if step.get('has_threshold'))
    steps_with_data = sum(1 for step in analysis_data if step.get('has_data'))

    # Get book name
    book_name = job.dynamic_data.get('book_name', '-')

    context = {
        'job': job,
        'book_name': book_name,
        'workflow': workflow,
        'analysis_data': analysis_data,
        'summary': {
            'total_steps': total_steps,
            'steps_with_threshold': steps_with_threshold,
            'steps_with_data': steps_with_data,
            'total_reports': all_reports.count(),
        }
    }

    return render(request, 'admin_produksi/waste_analysis_detail.html', context)


# ==================== PRINT WASTE REPORT ====================

@login_required
def print_waste_report(request, job_number):
    """Generate printable waste analysis report"""
    if not check_admin_access(request):
        return redirect('landing:home')

    # Reuse same logic as waste_analysis_detail
    # Get job
    job = get_object_or_404(Job, job_number=job_number)

    if not job.product:
        messages.error(request, 'Job tidak valid.')
        return redirect('admin_produksi:waste_analysis')

    workflow = ProductWorkflow.objects.filter(
        product=job.product,
        is_active=True
    ).prefetch_related('steps__machines', 'steps__non_operator_job_types').first()

    if not workflow:
        messages.error(request, 'Workflow tidak ditemukan.')
        return redirect('admin_produksi:waste_analysis')

    workflow_steps = workflow.steps.all().order_by('step_number')

    # Get thresholds
    thresholds_dict = {}
    for threshold in job.waste_thresholds.select_related('workflow_step'):
        thresholds_dict[threshold.workflow_step_id] = threshold

    # Fetch reports
    all_reports = SavedReport.objects.filter(
        job_number=job.job_number
    ).select_related('machine', 'non_operator_job_type', 'operator').order_by('end_time')

    # Process steps
    analysis_data = []
    for step in workflow_steps:
        threshold = thresholds_dict.get(step.id)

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

        waste_analysis = calculate_waste_with_threshold(
            threshold, reports_for_step, step)
        waste_analysis['step_number'] = step.step_number
        waste_analysis['step_name'] = step.step_name
        waste_analysis['station_names'] = step.get_station_names()

        analysis_data.append(waste_analysis)

    book_name = job.dynamic_data.get('book_name', '-')

    context = {
        'job': job,
        'book_name': book_name,
        'workflow': workflow,
        'analysis_data': analysis_data,
        'print_date': timezone.now(),
        'printed_by': request.user.full_name,
    }

    return render(request, 'admin_produksi/print_waste_report.html', context)


# ==================== WORK DURATION TRACKING ====================

@login_required
def work_duration_tracking(request):
    """Main work duration tracking page"""
    if not check_admin_access(request):
        return redirect('accounts:login')

    # Get settings
    settings = WorkDurationSettings.get_settings()

    # Get filter parameters
    period_type = request.GET.get('period', 'monthly')
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')
    operator_id = request.GET.get('operator')

    # Calculate date range based on period
    today = timezone.now().date()

    if period_type == 'daily':
        date_from = today
        date_to = today
    elif period_type == 'weekly':
        date_from = today - timedelta(days=today.weekday())
        date_to = date_from + timedelta(days=6)
    elif period_type == 'monthly':
        date_from = today.replace(day=1)
        if today.month == 12:
            date_to = today.replace(day=31)
        else:
            date_to = (today.replace(month=today.month +
                       1, day=1) - timedelta(days=1))
    elif period_type == 'custom' and start_date and end_date:
        try:
            date_from = datetime.strptime(start_date, '%Y-%m-%d').date()
            date_to = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            date_from = today.replace(day=1)
            date_to = today
    else:
        date_from = today.replace(day=1)
        if today.month == 12:
            date_to = today.replace(day=31)
        else:
            date_to = (today.replace(month=today.month +
                       1, day=1) - timedelta(days=1))

    # ✅ Convert date to datetime with timezone
    datetime_from = timezone.make_aware(datetime.combine(date_from, time.min))
    datetime_to = timezone.make_aware(datetime.combine(date_to, time.max))

    # DEBUG
    print(f"\n=== DEBUG DATE RANGE ===")
    print(f"Period Type: {period_type}")
    print(f"Date From: {date_from} → DateTime: {datetime_from}")
    print(f"Date To: {date_to} → DateTime: {datetime_to}")

    # Get all operators
    operators_query = CustomUser.objects.filter(
        role='operator',
        status='active'
    ).order_by('full_name')

    if operator_id:
        operators_query = operators_query.filter(id=operator_id)

    # Get all reports in date range
    all_reports = SavedReport.objects.filter(
        end_time__gte=datetime_from,
        end_time__lte=datetime_to
    )

    print(f"Total reports in range: {all_reports.count()}")
    for r in all_reports[:5]:
        print(
            f"  - Report #{r.id}: {r.operator_name}, durasi={r.durasi}, "
            f"overtime={r.is_overtime}, special_overtime={r.is_special_overtime}, "
            f"end_time={r.end_time}")

    # Build operator stats
    operator_stats = []

    for operator in operators_query:
        print(
            f"\n--- Processing: {operator.full_name} (ID: {operator.id}) ---")

        # ✅ UPDATED: Separate normal, normal overtime, and special overtime reports
        main_reports_normal = all_reports.filter(
            operator_id=operator.id,
            is_overtime=False,
            is_special_overtime=False
        )

        main_reports_normal_overtime = all_reports.filter(
            operator_id=operator.id,
            is_overtime=True,
            is_special_overtime=False
        )

        main_reports_special_overtime = all_reports.filter(
            operator_id=operator.id,
            is_special_overtime=True
        )

        print(f"Main reports normal: {main_reports_normal.count()}")
        print(
            f"Main reports normal overtime: {main_reports_normal_overtime.count()}")
        print(
            f"Main reports special overtime: {main_reports_special_overtime.count()}")

        # Manually filter reports where operator is assistant
        assistant_reports_normal = []
        assistant_reports_normal_overtime = []
        assistant_reports_special_overtime = []

        for report in all_reports:
            if report.assistant_data and isinstance(report.assistant_data, list):
                for assistant in report.assistant_data:
                    if isinstance(assistant, dict) and assistant.get('id') == operator.id:
                        if report.is_special_overtime:
                            assistant_reports_special_overtime.append(report)
                            print(
                                f"  ✓ Found as assistant in Special Overtime Report #{report.id}")
                        elif report.is_overtime:
                            assistant_reports_normal_overtime.append(report)
                            print(
                                f"  ✓ Found as assistant in Normal Overtime Report #{report.id}")
                        else:
                            assistant_reports_normal.append(report)
                            print(
                                f"  ✓ Found as assistant in Normal Report #{report.id}")
                        break

        # Calculate normal hours (convert minutes to hours)
        normal_hours_main = sum(
            report.durasi for report in main_reports_normal) / 60.0
        normal_hours_assistant = sum(
            report.durasi for report in assistant_reports_normal) / 60.0
        total_normal_hours = normal_hours_main + normal_hours_assistant

        print(f"Total normal hours: {total_normal_hours:.2f}")

        # ✅ Calculate NORMAL overtime hours (lembur biasa)
        normal_overtime_hours_main = sum(
            report.durasi for report in main_reports_normal_overtime) / 60.0
        normal_overtime_hours_assistant = sum(
            report.durasi for report in assistant_reports_normal_overtime) / 60.0
        total_normal_overtime_hours = normal_overtime_hours_main + \
            normal_overtime_hours_assistant

        print(
            f"Total normal overtime hours: {total_normal_overtime_hours:.2f}")

        # ✅ Calculate SPECIAL overtime hours (lembur hari libur)
        special_overtime_hours_main = sum(
            report.durasi for report in main_reports_special_overtime) / 60.0
        special_overtime_hours_assistant = sum(
            report.durasi for report in assistant_reports_special_overtime) / 60.0
        total_special_overtime_hours = special_overtime_hours_main + \
            special_overtime_hours_assistant

        print(
            f"Total special overtime hours: {total_special_overtime_hours:.2f}")

        # Total overtime (both types)
        total_overtime_hours = total_normal_overtime_hours + total_special_overtime_hours

        # Get target based on period
        if period_type == 'daily':
            day_of_week = date_from.weekday()
            schedule = DailyWorkSchedule.objects.filter(
                day_of_week=day_of_week).first()
            target_hours = float(schedule.work_hours) if schedule else 8.0
        elif period_type == 'weekly':
            target_hours = float(settings.weekly_target_hours)
        else:  # monthly or custom
            total_days = (date_to - date_from).days + 1
            target_hours = float(settings.monthly_target_hours)

            if period_type == 'custom':
                days_in_month = 30
                target_hours = (total_days / days_in_month) * \
                    float(settings.monthly_target_hours)

        # Calculate compliance
        compliance_percentage = (
            total_normal_hours / target_hours * 100) if target_hours > 0 else 0

        # Determine status
        if compliance_percentage >= 100:
            status = 'compliant'
            status_label = 'Memenuhi'
            status_color = 'green'
        elif compliance_percentage >= settings.warning_threshold:
            status = 'warning'
            status_label = 'Mendekati'
            status_color = 'yellow'
        else:
            status = 'non-compliant'
            status_label = 'Kurang'
            status_color = 'red'

        # ✅ UPDATED: Include both overtime types in stats
        operator_stats.append({
            'operator': operator,
            'normal_hours': round(total_normal_hours, 2),
            'normal_overtime_hours': round(total_normal_overtime_hours, 2),
            'special_overtime_hours': round(total_special_overtime_hours, 2),
            'total_overtime_hours': round(total_overtime_hours, 2),
            'total_hours': round(total_normal_hours + total_overtime_hours, 2),
            'target_hours': round(target_hours, 2),
            'compliance_percentage': round(compliance_percentage, 2),
            'status': status,
            'status_label': status_label,
            'status_color': status_color,
            'hours_difference': round(total_normal_hours - target_hours, 2),
            'report_count': (
                main_reports_normal.count() +
                len(assistant_reports_normal) +
                main_reports_normal_overtime.count() +
                len(assistant_reports_normal_overtime) +
                main_reports_special_overtime.count() +
                len(assistant_reports_special_overtime)
            ),
        })

    # Calculate summary
    total_operators = len(operator_stats)
    compliant_count = sum(
        1 for s in operator_stats if s['status'] == 'compliant')
    warning_count = sum(1 for s in operator_stats if s['status'] == 'warning')
    non_compliant_count = sum(
        1 for s in operator_stats if s['status'] == 'non-compliant')

    avg_compliance = sum(s['compliance_percentage']
                         for s in operator_stats) / total_operators if total_operators > 0 else 0

    # ✅ UPDATED: Add overtime breakdown to summary
    total_normal_overtime = sum(s['normal_overtime_hours']
                                for s in operator_stats)
    total_special_overtime = sum(s['special_overtime_hours']
                                 for s in operator_stats)

    # Get all operators for filter dropdown
    all_operators = CustomUser.objects.filter(
        role='operator',
        status='active'
    ).order_by('full_name')

    context = {
        'operator_stats': operator_stats,
        'settings': settings,
        'period_type': period_type,
        'date_from': date_from,
        'date_to': date_to,
        'selected_operator': int(operator_id) if operator_id else None,
        'all_operators': all_operators,
        'summary': {
            'total_operators': total_operators,
            'compliant_count': compliant_count,
            'warning_count': warning_count,
            'non_compliant_count': non_compliant_count,
            'avg_compliance': round(avg_compliance, 2),
            'total_normal_overtime': round(total_normal_overtime, 2),
            'total_special_overtime': round(total_special_overtime, 2),
        }
    }

    return render(request, 'admin_produksi/work_duration_tracking.html', context)


@login_required
def work_duration_detail(request, user_id):
    """Detail work duration for specific operator"""
    if not check_admin_access(request):
        return redirect('accounts:login')

    operator = get_object_or_404(CustomUser, id=user_id, role='operator')
    settings = WorkDurationSettings.get_settings()

    # Get filter parameters
    period_type = request.GET.get('period', 'monthly')
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')

    # Calculate date range
    today = timezone.now().date()

    if period_type == 'daily':
        date_from = today
        date_to = today
    elif period_type == 'weekly':
        date_from = today - timedelta(days=today.weekday())
        date_to = date_from + timedelta(days=6)
    elif period_type == 'monthly':
        date_from = today.replace(day=1)
        if today.month == 12:
            date_to = today.replace(day=31)
        else:
            date_to = (today.replace(month=today.month +
                       1, day=1) - timedelta(days=1))
    elif period_type == 'custom' and start_date and end_date:
        try:
            date_from = datetime.strptime(start_date, '%Y-%m-%d').date()
            date_to = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            date_from = today.replace(day=1)
            date_to = today
    else:
        date_from = today.replace(day=1)
        if today.month == 12:
            date_to = today.replace(day=31)
        else:
            date_to = (today.replace(month=today.month +
                       1, day=1) - timedelta(days=1))

    # Convert to datetime with timezone
    datetime_from = timezone.make_aware(datetime.combine(date_from, time.min))
    datetime_to = timezone.make_aware(datetime.combine(date_to, time.max))

    # Get all reports in range
    all_reports = SavedReport.objects.filter(
        end_time__gte=datetime_from,
        end_time__lte=datetime_to
    ).order_by('-end_time')

    # Get reports where operator is main
    main_reports = all_reports.filter(operator_id=operator.id)

    # Prepare detailed report list
    detailed_reports = []

    # Add main operator reports
    for report in main_reports:
        # ✅ UPDATED: Determine overtime type
        overtime_type = 'normal'
        if report.is_special_overtime:
            overtime_type = 'special'
        elif report.is_overtime:
            overtime_type = 'normal_overtime'

        detailed_reports.append({
            'report': report,
            'role': 'Operator Utama',
            'duration_hours': round(report.durasi / 60.0, 2),
            'is_overtime': report.is_overtime,
            'is_special_overtime': report.is_special_overtime,
            'overtime_type': overtime_type,
            'overtime_type_display': report.get_overtime_type_display(),
        })

    # Find reports where operator is assistant
    for report in all_reports:
        if report.assistant_data and isinstance(report.assistant_data, list):
            for assistant in report.assistant_data:
                if isinstance(assistant, dict) and assistant.get('id') == operator.id:
                    # ✅ UPDATED: Determine overtime type
                    overtime_type = 'normal'
                    if report.is_special_overtime:
                        overtime_type = 'special'
                    elif report.is_overtime:
                        overtime_type = 'normal_overtime'

                    detailed_reports.append({
                        'report': report,
                        'role': 'Assistant',
                        'duration_hours': round(report.durasi / 60.0, 2),
                        'is_overtime': report.is_overtime,
                        'is_special_overtime': report.is_special_overtime,
                        'overtime_type': overtime_type,
                        'overtime_type_display': report.get_overtime_type_display(),
                    })
                    break

    # Sort by date descending
    detailed_reports.sort(key=lambda x: x['report'].end_time, reverse=True)

    # ✅ UPDATED: Calculate totals with overtime breakdown
    normal_hours = sum(
        r['duration_hours'] for r in detailed_reports
        if not r['is_overtime'] and not r['is_special_overtime']
    )

    normal_overtime_hours = sum(
        r['duration_hours'] for r in detailed_reports
        if r['is_overtime'] and not r['is_special_overtime']
    )

    special_overtime_hours = sum(
        r['duration_hours'] for r in detailed_reports
        if r['is_special_overtime']
    )

    total_overtime_hours = normal_overtime_hours + special_overtime_hours
    total_hours = normal_hours + total_overtime_hours

    # Get target
    if period_type == 'daily':
        day_of_week = date_from.weekday()
        schedule = DailyWorkSchedule.objects.filter(
            day_of_week=day_of_week).first()
        target_hours = float(schedule.work_hours) if schedule else 8.0
    elif period_type == 'weekly':
        target_hours = float(settings.weekly_target_hours)
    else:
        total_days = (date_to - date_from).days + 1
        target_hours = float(settings.monthly_target_hours)
        if period_type == 'custom':
            days_in_month = 30
            target_hours = (total_days / days_in_month) * \
                float(settings.monthly_target_hours)

    compliance_percentage = (
        normal_hours / target_hours * 100) if target_hours > 0 else 0

    context = {
        'operator': operator,
        'settings': settings,
        'period_type': period_type,
        'date_from': date_from,
        'date_to': date_to,
        'detailed_reports': detailed_reports,
        'normal_hours': round(normal_hours, 2),
        'normal_overtime_hours': round(normal_overtime_hours, 2),
        'special_overtime_hours': round(special_overtime_hours, 2),
        'total_overtime_hours': round(total_overtime_hours, 2),
        'total_hours': round(total_hours, 2),
        'target_hours': round(target_hours, 2),
        'compliance_percentage': round(compliance_percentage, 2),
        'hours_difference': round(normal_hours - target_hours, 2),
    }

    return render(request, 'admin_produksi/work_duration_detail.html', context)


@login_required
def work_duration_settings(request):
    """Settings page for work duration configuration"""
    if not check_admin_access(request):
        return redirect('accounts:login')

    settings = WorkDurationSettings.get_settings()

    # Initialize daily schedules if not exist
    DailyWorkSchedule.initialize_defaults()
    daily_schedules = DailyWorkSchedule.objects.all().order_by('day_of_week')

    context = {
        'settings': settings,
        'daily_schedules': daily_schedules,
    }

    return render(request, 'admin_produksi/work_duration_settings.html', context)


@login_required
@require_POST
def save_work_duration_settings(request):
    """Save work duration settings"""
    if not check_admin_access(request):
        return JsonResponse({'success': False, 'message': 'Unauthorized'}, status=403)

    try:
        settings = WorkDurationSettings.get_settings()

        # Update main settings
        settings.monthly_target_hours = Decimal(
            request.POST.get('monthly_target_hours', 160))
        settings.weekly_target_hours = Decimal(
            request.POST.get('weekly_target_hours', 40))
        settings.warning_threshold = int(
            request.POST.get('warning_threshold', 80))
        settings.updated_by = request.user
        settings.save()

        # Update daily schedules
        for day in range(7):
            work_hours = request.POST.get(f'day_{day}_hours', 0)
            is_work_day = request.POST.get(f'day_{day}_work', 'off') == 'on'

            schedule, created = DailyWorkSchedule.objects.get_or_create(
                day_of_week=day)
            schedule.work_hours = Decimal(work_hours) if work_hours else 0
            schedule.is_work_day = is_work_day
            schedule.save()

        messages.success(request, 'Pengaturan durasi kerja berhasil disimpan!')
        return redirect('admin_produksi:work_duration_settings')

    except Exception as e:
        messages.error(request, f'Gagal menyimpan pengaturan: {str(e)}')
        return redirect('admin_produksi:work_duration_settings')


@login_required
def export_work_duration_excel(request):
    """Export work duration report to Excel for HRD"""
    if not check_admin_access(request):
        return redirect('accounts:login')

    # Get same filters as tracking page
    period_type = request.GET.get('period', 'monthly')
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')

    # Calculate date range
    today = timezone.now().date()

    if period_type == 'daily':
        date_from = today
        date_to = today
    elif period_type == 'weekly':
        date_from = today - timedelta(days=today.weekday())
        date_to = date_from + timedelta(days=6)
    elif period_type == 'monthly':
        date_from = today.replace(day=1)
        if today.month == 12:
            date_to = today.replace(day=31)
        else:
            date_to = (today.replace(month=today.month +
                       1, day=1) - timedelta(days=1))
    elif period_type == 'custom' and start_date and end_date:
        try:
            date_from = datetime.strptime(start_date, '%Y-%m-%d').date()
            date_to = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            date_from = today.replace(day=1)
            date_to = today
    else:
        date_from = today.replace(day=1)
        if today.month == 12:
            date_to = today.replace(day=31)
        else:
            date_to = (today.replace(month=today.month +
                       1, day=1) - timedelta(days=1))

    settings = WorkDurationSettings.get_settings()

    # Get all operators
    operators = CustomUser.objects.filter(
        role='operator',
        status='active'
    ).order_by('full_name')

    # Convert to datetime with timezone
    datetime_from = timezone.make_aware(datetime.combine(date_from, time.min))
    datetime_to = timezone.make_aware(datetime.combine(date_to, time.max))

    # Get all reports once
    all_reports = SavedReport.objects.filter(
        end_time__gte=datetime_from,
        end_time__lte=datetime_to
    ).select_related('operator')

    # Create workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Laporan Durasi Kerja"

    # Styles
    header_fill = PatternFill(start_color="2563EB",
                              end_color="2563EB", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF", size=11)
    border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )

    # Title
    ws.merge_cells('A1:K1')  # ✅ UPDATED: Extended to K (2 more columns)
    title_cell = ws['A1']
    title_cell.value = "LAPORAN DURASI KERJA OPERATOR"
    title_cell.font = Font(bold=True, size=14)
    title_cell.alignment = Alignment(horizontal='center', vertical='center')

    # Period info
    ws.merge_cells('A2:K2')
    period_cell = ws['A2']
    period_cell.value = f"Periode: {date_from.strftime('%d %B %Y')} - {date_to.strftime('%d %B %Y')}"
    period_cell.font = Font(italic=True, size=10)
    period_cell.alignment = Alignment(horizontal='center')

    # Target info
    ws.merge_cells('A3:K3')
    if period_type == 'weekly':
        target_hours = float(settings.weekly_target_hours)
    else:
        total_days = (date_to - date_from).days + 1
        target_hours = float(settings.monthly_target_hours)
        if period_type == 'custom':
            days_in_month = 30
            target_hours = (total_days / days_in_month) * \
                float(settings.monthly_target_hours)

    target_cell = ws['A3']
    target_cell.value = f"Target Durasi: {target_hours} jam"
    target_cell.font = Font(italic=True, size=10, color="2563EB")
    target_cell.alignment = Alignment(horizontal='center')

    # ✅ UPDATED: Headers with 2 overtime columns
    headers = [
        'No',
        'Username',
        'Nama Lengkap',
        'Jam Normal',
        'Lembur Biasa',
        'Lembur Libur',
        'Total Lembur',
        'Total Jam',
        'Target',
        'Selisih',
        'Status'
    ]

    for col_num, header in enumerate(headers, 1):
        cell = ws.cell(row=5, column=col_num)
        cell.value = header
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = border

    # Data
    row_num = 6
    for idx, operator in enumerate(operators, 1):
        # ✅ UPDATED: Separate normal and special overtime
        main_reports_normal = all_reports.filter(
            operator_id=operator.id,
            is_overtime=False,
            is_special_overtime=False
        )

        main_reports_normal_overtime = all_reports.filter(
            operator_id=operator.id,
            is_overtime=True,
            is_special_overtime=False
        )

        main_reports_special_overtime = all_reports.filter(
            operator_id=operator.id,
            is_special_overtime=True
        )

        # Find assistant reports manually
        assistant_reports_normal = []
        assistant_reports_normal_overtime = []
        assistant_reports_special_overtime = []

        for report in all_reports:
            if report.assistant_data and isinstance(report.assistant_data, list):
                for assistant in report.assistant_data:
                    if isinstance(assistant, dict) and assistant.get('id') == operator.id:
                        if report.is_special_overtime:
                            assistant_reports_special_overtime.append(report)
                        elif report.is_overtime:
                            assistant_reports_normal_overtime.append(report)
                        else:
                            assistant_reports_normal.append(report)
                        break

        # Calculate hours
        normal_hours = sum(
            report.durasi for report in main_reports_normal) / 60.0
        normal_hours += sum(report.durasi for report in assistant_reports_normal) / 60.0

        normal_overtime_hours = sum(
            report.durasi for report in main_reports_normal_overtime) / 60.0
        normal_overtime_hours += sum(
            report.durasi for report in assistant_reports_normal_overtime) / 60.0

        special_overtime_hours = sum(
            report.durasi for report in main_reports_special_overtime) / 60.0
        special_overtime_hours += sum(
            report.durasi for report in assistant_reports_special_overtime) / 60.0

        total_overtime_hours = normal_overtime_hours + special_overtime_hours
        total_hours = normal_hours + total_overtime_hours
        hours_difference = normal_hours - target_hours

        compliance_percentage = (
            normal_hours / target_hours * 100) if target_hours > 0 else 0

        if compliance_percentage >= 100:
            status = 'Memenuhi'
            status_color = "10B981"  # Green
        elif compliance_percentage >= settings.warning_threshold:
            status = 'Mendekati'
            status_color = "F59E0B"  # Yellow
        else:
            status = 'Kurang'
            status_color = "EF4444"  # Red

        # ✅ UPDATED: Write data with separate overtime columns
        data_row = [
            idx,
            operator.username,
            operator.full_name,
            round(normal_hours, 2),
            round(normal_overtime_hours, 2),
            round(special_overtime_hours, 2),
            round(total_overtime_hours, 2),
            round(total_hours, 2),
            round(target_hours, 2),
            round(hours_difference, 2),
            status
        ]

        for col_num, value in enumerate(data_row, 1):
            cell = ws.cell(row=row_num, column=col_num)
            cell.value = value
            cell.border = border
            cell.alignment = Alignment(
                horizontal='center' if col_num in [1, 11] else 'left',
                vertical='center'
            )

            # Color code status
            if col_num == 11:
                cell.fill = PatternFill(
                    start_color=status_color, end_color=status_color, fill_type="solid")
                cell.font = Font(bold=True, color="FFFFFF")

            # ✅ Color code overtime columns
            elif col_num == 5:  # Normal overtime - yellow
                if value > 0:
                    cell.font = Font(color="F59E0B", bold=True)
            elif col_num == 6:  # Special overtime - orange
                if value > 0:
                    cell.font = Font(color="EA580C", bold=True)

        row_num += 1

    # Auto-adjust column widths
    for col in range(1, 12):  # ✅ UPDATED: 11 columns
        column_letter = get_column_letter(col)
        max_length = 0
        for cell in ws[column_letter]:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 50)
        ws.column_dimensions[column_letter].width = adjusted_width

    # Set row heights
    ws.row_dimensions[1].height = 25
    ws.row_dimensions[5].height = 30

    # Prepare response
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    filename = f'Laporan_Durasi_Kerja_{date_from.strftime("%Y%m%d")}_{date_to.strftime("%Y%m%d")}.xlsx'
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    wb.save(response)
    return response


# ==================== INVENTORY PRODUKSI ====================

@login_required
def inventory_dashboard(request):
    """Dashboard utama inventory produksi"""

    # Check role access
    allowed_roles = ['admin', 'superadmin', 'sirkulasi']
    if request.user.role not in allowed_roles:
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('accounts:login')

    # Get all inventory items
    inventory_items = ProductionInventory.objects.select_related(
        'job', 'job__product').all()

    # Statistics
    total_items = inventory_items.count()
    total_value = inventory_items.aggregate(
        total=Sum('total_value')
    )['total'] or Decimal('0.00')

    items_without_hpp = inventory_items.filter(
        Q(unit_price__isnull=True) | Q(unit_price=0)
    ).count()

    items_out_of_stock = inventory_items.filter(current_stock=0).count()
    items_in_stock = inventory_items.filter(current_stock__gt=0).count()

    # Filter
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', 'all')

    if search_query:
        inventory_items = inventory_items.filter(
            Q(job__job_number__icontains=search_query) |
            Q(item_name__icontains=search_query) |
            Q(product_name__icontains=search_query) |
            Q(storage_location__icontains=search_query)
        )

    if status_filter == 'in_stock':
        inventory_items = inventory_items.filter(current_stock__gt=0)
    elif status_filter == 'out_of_stock':
        inventory_items = inventory_items.filter(current_stock=0)
    elif status_filter == 'no_hpp':
        inventory_items = inventory_items.filter(
            Q(unit_price__isnull=True) | Q(unit_price=0)
        )

    context = {
        'inventory_items': inventory_items,
        'total_items': total_items,
        'total_value': total_value,
        'items_without_hpp': items_without_hpp,
        'items_out_of_stock': items_out_of_stock,
        'items_in_stock': items_in_stock,
        'search_query': search_query,
        'status_filter': status_filter,
    }

    return render(request, 'admin_produksi/inventory/dashboard.html', context)


@login_required
def inventory_item_detail(request, job_number):
    """Detail inventory item dengan movement history"""

    allowed_roles = ['admin', 'superadmin', 'sirkulasi']
    if request.user.role not in allowed_roles:
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('accounts:login')

    inventory_item = get_object_or_404(
        ProductionInventory.objects.select_related('job', 'job__product'),
        job__job_number=job_number
    )

    # Get movement history
    movements = inventory_item.movements.select_related('performed_by').all()

    # Calculate statistics
    total_in = movements.filter(movement_type='IN').aggregate(
        total=Sum('quantity')
    )['total'] or 0

    total_out = movements.filter(movement_type='OUT').aggregate(
        total=Sum('quantity')
    )['total'] or 0

    context = {
        'item': inventory_item,
        'movements': movements,
        'total_in': total_in,
        'total_out': total_out,
    }

    return render(request, 'admin_produksi/inventory/item_detail.html', context)


@login_required
def update_inventory_location(request, job_number):
    """Update lokasi penyimpanan inventory item"""

    if request.user.role not in ['admin', 'superadmin']:
        messages.error(request, 'Anda tidak memiliki akses.')
        return redirect('admin_produksi:inventory_dashboard')

    inventory_item = get_object_or_404(
        ProductionInventory, job__job_number=job_number)

    if request.method == 'POST':
        location = request.POST.get('storage_location', '').strip()
        notes = request.POST.get('notes', '').strip()

        inventory_item.storage_location = location
        if notes:
            inventory_item.notes = notes

        inventory_item.save()

        messages.success(
            request, f'Lokasi penyimpanan untuk {inventory_item.job.job_number} berhasil diupdate.')
        return redirect('admin_produksi:inventory_item_detail', job_number=job_number)

    context = {
        'item': inventory_item,
    }

    return render(request, 'admin_produksi/inventory/update_location.html', context)


@login_required
def stock_out_form(request):
    """Form untuk pengambilan barang (stock out)"""

    allowed_roles = ['admin', 'superadmin', 'sirkulasi']
    if request.user.role not in allowed_roles:
        messages.error(request, 'Anda tidak memiliki akses ke halaman ini.')
        return redirect('accounts:login')

    # Get available inventory items (stock > 0)
    available_items = ProductionInventory.objects.filter(
        current_stock__gt=0
    ).select_related('job', 'job__product').order_by('-created_at')

    context = {
        'available_items': available_items,
    }

    return render(request, 'admin_produksi/inventory/stock_out_form.html', context)


@login_required
@require_POST
def process_stock_out(request):
    """Process batch stock out"""

    allowed_roles = ['admin', 'superadmin', 'sirkulasi']
    if request.user.role not in allowed_roles:
        messages.error(request, 'Anda tidak memiliki akses.')
        return redirect('admin_produksi:inventory_dashboard')

    try:
        with transaction.atomic():
            # Get form data
            batch_number = request.POST.get('batch_number', '').strip()
            notes = request.POST.get('batch_notes', '').strip()

            if not batch_number:
                messages.error(request, 'Nomor referensi batch harus diisi.')
                return redirect('admin_produksi:stock_out_form')

            # Check if batch number already exists
            if StockOutBatch.objects.filter(batch_number=batch_number).exists():
                messages.error(
                    request, f'Nomor batch "{batch_number}" sudah digunakan. Gunakan nomor lain.')
                return redirect('admin_produksi:stock_out_form')

            # Get selected items from POST
            items_data = []
            for key in request.POST:
                if key.startswith('quantity_'):
                    job_number = key.replace('quantity_', '')
                    quantity = request.POST.get(key)
                    item_notes = request.POST.get(f'notes_{job_number}', '')

                    if quantity and int(quantity) > 0:
                        items_data.append({
                            'job_number': job_number,
                            'quantity': int(quantity),
                            'notes': item_notes
                        })

            if not items_data:
                messages.error(
                    request, 'Tidak ada item yang dipilih untuk diambil.')
                return redirect('admin_produksi:stock_out_form')

            # Create batch
            batch = StockOutBatch.objects.create(
                batch_number=batch_number,
                taken_by=request.user,
                notes=notes,
                total_items=len(items_data),
                total_quantity=sum(item['quantity'] for item in items_data)
            )

            # Process each item
            for item_data in items_data:
                inventory_item = ProductionInventory.objects.get(
                    job__job_number=item_data['job_number']
                )

                quantity = item_data['quantity']

                # Validate stock
                if quantity > inventory_item.current_stock:
                    raise ValueError(
                        f'Stok {inventory_item.job.job_number} tidak cukup. '
                        f'Tersedia: {inventory_item.current_stock}, Diminta: {quantity}'
                    )

                # Record movement
                stock_before = inventory_item.current_stock

                StockMovement.objects.create(
                    inventory_item=inventory_item,
                    movement_type='OUT',
                    reference_number=batch_number,
                    quantity=quantity,
                    stock_before=stock_before,
                    stock_after=stock_before - quantity,
                    performed_by=request.user,
                    notes=item_data['notes']
                )

                # Update stock
                inventory_item.current_stock -= quantity
                inventory_item.total_value = inventory_item.calculate_total_value()
                inventory_item.last_stock_update = timezone.now()
                inventory_item.save()

            messages.success(
                request,
                f'✅ Pengambilan barang berhasil! Batch: {batch_number} | '
                f'Total {batch.total_items} item | {batch.total_quantity} pcs'
            )

            return redirect('admin_produksi:stock_out_batch_detail', batch_id=batch.id)

    except ValueError as e:
        messages.error(request, str(e))
        return redirect('admin_produksi:stock_out_form')

    except Exception as e:
        messages.error(request, f'Terjadi kesalahan: {str(e)}')
        return redirect('admin_produksi:stock_out_form')


@login_required
def stock_out_history(request):
    """History pengambilan barang (batch list)"""

    allowed_roles = ['admin', 'superadmin', 'sirkulasi']
    if request.user.role not in allowed_roles:
        messages.error(request, 'Anda tidak memiliki akses.')
        return redirect('accounts:login')

    batches = StockOutBatch.objects.select_related('taken_by').all()

    # Filter
    search_query = request.GET.get('search', '')
    if search_query:
        batches = batches.filter(
            Q(batch_number__icontains=search_query) |
            Q(taken_by__full_name__icontains=search_query)
        )

    context = {
        'batches': batches,
        'search_query': search_query,
    }

    return render(request, 'admin_produksi/inventory/stock_out_history.html', context)


@login_required
def stock_out_batch_detail(request, batch_id):
    """Detail batch pengambilan"""

    allowed_roles = ['admin', 'superadmin', 'sirkulasi']
    if request.user.role not in allowed_roles:
        messages.error(request, 'Anda tidak memiliki akses.')
        return redirect('accounts:login')

    batch = get_object_or_404(
        StockOutBatch.objects.select_related('taken_by'),
        id=batch_id
    )

    # Get movements in this batch
    movements = StockMovement.objects.filter(
        reference_number=batch.batch_number
    ).select_related('inventory_item', 'inventory_item__job').order_by('created_at')

    context = {
        'batch': batch,
        'movements': movements,
    }

    return render(request, 'admin_produksi/inventory/batch_detail.html', context)


@login_required
def inventory_reports(request):
    """Halaman laporan inventory dengan movement details"""

    if request.user.role not in ['admin', 'superadmin', 'sirkulasi', 'keuangan', 'staff_keuangan']:
        messages.error(request, 'Anda tidak memiliki akses.')
        return redirect('accounts:login')

    # Get ALL inventory dengan stock > 0 (default: tampilkan semua)
    inventory_items = ProductionInventory.objects.filter(
        current_stock__gt=0
    ).select_related('job', 'job__product').prefetch_related(
        'movements',
        'movements__performed_by'
    ).order_by('job__job_number')

    # Filter by specific job number
    search_query = request.GET.get('search', '')
    if search_query:
        inventory_items = inventory_items.filter(
            Q(job__job_number__icontains=search_query) |
            Q(item_name__icontains=search_query) |
            Q(product_name__icontains=search_query)
        )

    # Calculate totals
    total_quantity = inventory_items.aggregate(
        total=Sum('current_stock'))['total'] or 0
    total_value = inventory_items.aggregate(total=Sum('total_value'))[
        'total'] or Decimal('0.00')

    # Prepare data with movements and running totals
    items_with_movements = []
    for item in inventory_items:
        movements = item.movements.all().order_by('movement_date')

        # Calculate movement totals
        total_in = movements.filter(movement_type='IN').aggregate(
            total=Sum('quantity')
        )['total'] or 0

        total_out = movements.filter(movement_type='OUT').aggregate(
            total=Sum('quantity')
        )['total'] or 0

        # Calculate running total (saldo) for each movement
        movements_with_saldo = []
        for movement in movements:
            # Saldo = stock_after × unit_price
            unit_price = item.unit_price if item.unit_price else Decimal(
                '0.00')
            saldo = Decimal(movement.stock_after) * unit_price

            movements_with_saldo.append({
                'movement': movement,
                'saldo': saldo
            })

        items_with_movements.append({
            'item': item,
            'movements': movements_with_saldo,
            'total_in': total_in,
            'total_out': total_out,
        })

    context = {
        'items_with_movements': items_with_movements,
        'total_quantity': total_quantity,
        'total_value': total_value,
        'search_query': search_query,
        'total_items': inventory_items.count(),
    }

    return render(request, 'admin_produksi/inventory/reports.html', context)


@login_required
def export_inventory_excel(request):
    """Export inventory report with movements to Excel (SUNPLUS format)"""

    if request.user.role not in ['admin', 'superadmin', 'keuangan', 'staff_keuangan']:
        messages.error(request, 'Anda tidak memiliki akses.')
        return redirect('accounts:login')

    # Get inventory dengan stock > 0
    inventory_items = ProductionInventory.objects.filter(
        current_stock__gt=0
    ).select_related('job', 'job__product').prefetch_related(
        'movements',
        'movements__performed_by'
    ).order_by('job__job_number')

    # Filter
    search_query = request.GET.get('search', '')
    if search_query:
        inventory_items = inventory_items.filter(
            Q(job__job_number__icontains=search_query) |
            Q(item_name__icontains=search_query) |
            Q(product_name__icontains=search_query)
        )

    # Create workbook
    wb = Workbook()

    # ========== SHEET 1: SUMMARY ==========
    ws_summary = wb.active
    ws_summary.title = "Summary"

    # Styling
    header_fill = PatternFill(start_color="2563EB",
                              end_color="2563EB", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF", size=11)
    border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )

    # Title
    ws_summary.merge_cells('A1:J1')
    title_cell = ws_summary['A1']
    title_cell.value = "LAPORAN INVENTORY PRODUKSI - SUMMARY"
    title_cell.font = Font(bold=True, size=14)
    title_cell.alignment = Alignment(horizontal='center', vertical='center')

    ws_summary.merge_cells('A2:J2')
    date_cell = ws_summary['A2']
    date_cell.value = f"Per Tanggal: {timezone.now().strftime('%d %B %Y %H:%M')}"
    date_cell.alignment = Alignment(horizontal='center')

    ws_summary.append([])

    # Headers
    headers = [
        'No',
        'Job Number',
        'Item Name',
        'Product',
        'Initial Qty',
        'Total In',
        'Total Out',
        'Current Stock',
        'Unit Price (Rp)',
        'Total Value (Rp)',
        'Location'
    ]

    ws_summary.append(headers)
    for cell in ws_summary[4]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = border

    # Data rows
    total_qty = 0
    total_value = Decimal('0.00')

    for idx, item in enumerate(inventory_items, start=1):
        # Calculate movements
        movements = item.movements.all()
        total_in = movements.filter(movement_type='IN').aggregate(
            total=Sum('quantity')
        )['total'] or 0

        total_out = movements.filter(movement_type='OUT').aggregate(
            total=Sum('quantity')
        )['total'] or 0

        unit_price = item.unit_price if item.unit_price else Decimal('0.00')
        item_value = item.total_value if item.total_value else Decimal('0.00')

        row = [
            idx,
            item.job.job_number,
            item.item_name,
            item.product_name or '-',
            item.initial_quantity,
            total_in,
            total_out,
            item.current_stock,
            float(unit_price),
            float(item_value),
            item.storage_location or '-'
        ]

        ws_summary.append(row)

        total_qty += item.current_stock
        total_value += item_value

        # Styling
        for cell in ws_summary[ws_summary.max_row]:
            cell.border = border
            cell.alignment = Alignment(vertical='center')

        # Number formatting
        ws_summary.cell(row=ws_summary.max_row,
                        column=9).number_format = '#,##0.00'
        ws_summary.cell(row=ws_summary.max_row,
                        column=10).number_format = '#,##0.00'

    # Total row
    ws_summary.append([])
    ws_summary.append([
        '', '', '', 'TOTAL:', '', '', '',
        total_qty,
        '',
        float(total_value),
        ''
    ])

    for cell in ws_summary[ws_summary.max_row]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="EFF6FF",
                                end_color="EFF6FF", fill_type="solid")
        cell.border = border

    ws_summary.cell(row=ws_summary.max_row,
                    column=10).number_format = '#,##0.00'

    # Column widths
    column_widths = [5, 15, 30, 20, 12, 12, 12, 12, 18, 18, 15]
    for idx, width in enumerate(column_widths, start=1):
        ws_summary.column_dimensions[get_column_letter(idx)].width = width

    # ========== SHEET 2: DETAILED MOVEMENTS (STOCK CARD) ==========
    ws_movements = wb.create_sheet(title="Stock Card")

    # Title
    ws_movements.merge_cells('A1:I1')
    title_cell = ws_movements['A1']
    title_cell.value = "STOCK CARD - DETAIL PERGERAKAN BARANG (FORMAT SUNPLUS)"
    title_cell.font = Font(bold=True, size=14)
    title_cell.alignment = Alignment(horizontal='center', vertical='center')

    ws_movements.merge_cells('A2:I2')
    date_cell = ws_movements['A2']
    date_cell.value = f"Per Tanggal: {timezone.now().strftime('%d %B %Y %H:%M')}"
    date_cell.alignment = Alignment(horizontal='center')

    ws_movements.append([])

    row_num = 4

    for item in inventory_items:
        # Item Header
        ws_movements.merge_cells(f'A{row_num}:I{row_num}')
        item_header = ws_movements[f'A{row_num}']
        item_header.value = f"{item.job.job_number} - {item.item_name} | Unit Price: Rp {item.unit_price if item.unit_price else 0:,.2f}"
        item_header.font = Font(bold=True, size=12, color="FFFFFF")
        item_header.fill = PatternFill(
            start_color="1E40AF", end_color="1E40AF", fill_type="solid")
        item_header.alignment = Alignment(horizontal='left', vertical='center')
        row_num += 1

        # Movement table headers
        movement_headers = [
            'Tanggal',
            'Jenis',
            'Keterangan',
            'Ref. Number',
            'Masuk (+)',
            'Keluar (-)',
            'Stock (pcs)',
            'Saldo (Rp)',
            'User'
        ]

        ws_movements.append(movement_headers)
        for cell in ws_movements[row_num]:
            cell.fill = PatternFill(
                start_color="DBEAFE", end_color="DBEAFE", fill_type="solid")
            cell.font = Font(bold=True)
            cell.alignment = Alignment(horizontal='center', vertical='center')
            cell.border = border
        row_num += 1

        # Movements data
        movements = item.movements.all().order_by('movement_date')
        unit_price = item.unit_price if item.unit_price else Decimal('0.00')

        for movement in movements:
            masuk = movement.quantity if movement.movement_type == 'IN' else '-'
            keluar = movement.quantity if movement.movement_type == 'OUT' else '-'
            user = movement.performed_by.full_name if movement.performed_by else 'System'

            # Calculate saldo (running total)
            saldo = Decimal(movement.stock_after) * unit_price

            row = [
                movement.movement_date.strftime('%d/%m/%Y %H:%M'),
                movement.get_movement_type_display(),
                movement.notes or '-',
                movement.reference_number or '-',
                masuk,
                keluar,
                movement.stock_after,
                float(saldo),
                user
            ]

            ws_movements.append(row)

            for cell in ws_movements[row_num]:
                cell.border = border
                cell.alignment = Alignment(vertical='center')

            # Color coding
            if movement.movement_type == 'IN':
                ws_movements.cell(row=row_num, column=5).font = Font(
                    color="059669", bold=True)
            elif movement.movement_type == 'OUT':
                ws_movements.cell(row=row_num, column=6).font = Font(
                    color="DC2626", bold=True)

            ws_movements.cell(row=row_num, column=7).font = Font(
                bold=True, color="1E40AF")
            ws_movements.cell(row=row_num, column=8).font = Font(
                bold=True, color="D97706")
            ws_movements.cell(row=row_num, column=8).number_format = '#,##0.00'

            row_num += 1

        # Empty row between items
        ws_movements.append([])
        row_num += 1

    # Column widths for movements sheet
    movement_widths = [18, 12, 35, 15, 12, 12, 12, 18, 20]
    for idx, width in enumerate(movement_widths, start=1):
        ws_movements.column_dimensions[get_column_letter(idx)].width = width

    # Response
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )

    filename = f'Inventory_Report_Full_{timezone.now().strftime("%Y%m%d_%H%M")}'
    if search_query:
        filename = f'Inventory_Report_{search_query}_{timezone.now().strftime("%Y%m%d_%H%M")}'

    response['Content-Disposition'] = f'attachment; filename={filename}.xlsx'

    wb.save(response)
    return response


@login_required
def sync_inventory_from_jobs(request):
    """
    Sync inventory from all FINISH jobs
    Create/update inventory items based on Job data
    """

    if request.user.role not in ['admin', 'superadmin']:
        messages.error(request, 'Anda tidak memiliki akses.')
        return redirect('admin_produksi:inventory_dashboard')

    try:
        with transaction.atomic():
            # Get all FINISH jobs
            finished_jobs = Job.objects.filter(status='FINISH', hasil__gt=0)

            created_count = 0
            updated_count = 0

            for job in finished_jobs:
                # Check if inventory item exists
                inventory_item, created = ProductionInventory.objects.get_or_create(
                    job=job,
                    defaults={
                        'item_name': job.item_name,
                        'product_name': job.get_product_name(),
                        'initial_quantity': job.hasil,
                        'current_stock': job.hasil,
                        'unit_price': job.actual_hpp,
                        'storage_location': '',
                    }
                )

                if created:
                    # Record initial stock IN movement
                    StockMovement.objects.create(
                        inventory_item=inventory_item,
                        movement_type='IN',
                        quantity=job.hasil,
                        stock_before=0,
                        stock_after=job.hasil,
                        performed_by=request.user,
                        notes='Initial stock from production'
                    )

                    created_count += 1
                else:
                    # Update existing item if hasil changed
                    if inventory_item.initial_quantity != job.hasil:
                        inventory_item.update_stock_from_job()
                        updated_count += 1

                # Update total value
                inventory_item.total_value = inventory_item.calculate_total_value()
                inventory_item.save()

            messages.success(
                request,
                f'✅ Sinkronisasi berhasil! {created_count} item baru ditambahkan, '
                f'{updated_count} item diupdate.'
            )

    except Exception as e:
        messages.error(
            request, f'Terjadi kesalahan saat sinkronisasi: {str(e)}')

    return redirect('admin_produksi:inventory_dashboard')
