"""
MAINTENANCE MODULE VIEWS
All views for maintenance features
"""

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.db.models import Q, Sum, Avg, Count, F
from django.utils import timezone
from datetime import date, timedelta, datetime
from decimal import Decimal

from apps.operators.models import JobSession

from .models import (
    Machine,
    MaintenanceLog,
    MaintenanceSchedule,
    MaintenanceType,
    SparePartUsage,
    DailyMaintenanceReport,
    MachineHealthMetrics,
)
from .forms import (
    MaintenanceLogForm,
    MaintenanceCompleteForm,
    MaintenanceScheduleForm,
    SparePartUsageForm,
    DailyMaintenanceReportForm,
    QuickDailyReportForm,
    MaintenanceFilterForm,
)
from .decorators import (
    maintenance_access_required,
    head_maintenance_required,
    can_edit_maintenance,
)
from .utils import (
    get_dashboard_summary,
    get_recent_alerts,
    get_analytics_data,
    get_machine_comparison,
    format_duration,
    format_cost,
)


# ========================================
# MAIN DASHBOARD
# ========================================

@login_required
@maintenance_access_required
def dashboard(request):
    """
    Enhanced Main Dashboard with Active Machines & Operators
    """

    # ========== TIME RANGES ==========
    now = timezone.now()
    today = now.date()
    thirty_days_ago = now - timedelta(days=30)
    seven_days_ago = now - timedelta(days=7)

    # ========== SUMMARY STATISTICS ==========
    # Total Machines
    total_machines = Machine.objects.count()
    active_machines = Machine.objects.filter(status='ACTIVE').count()
    maintenance_machines = Machine.objects.filter(status='MAINTENANCE').count()

    # Average Health Score
    health_metrics = MachineHealthMetrics.objects.all()
    avg_health = health_metrics.aggregate(Avg('health_score'))[
        'health_score__avg'] or 100
    low_health_count = health_metrics.filter(health_score__lt=70).count()

    # Overdue Schedules
    overdue_schedules = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    # Maintenance This Month
    completed_this_month = MaintenanceLog.objects.filter(
        status='completed',
        completed_at__gte=thirty_days_ago
    ).count()

    pending_maintenance = MaintenanceLog.objects.filter(
        status__in=['scheduled', 'in_progress']
    ).count()

    summary = {
        'total_machines': total_machines,
        'active_machines': active_machines,
        'maintenance_machines': maintenance_machines,
        'avg_health_score': round(avg_health, 1),
        'low_health_machines': low_health_count,
        'overdue_schedules': overdue_schedules,
        'completed_this_month': completed_this_month,
        'pending_maintenance': pending_maintenance,
    }

    # ========== ACTIVE MACHINES WITH OPERATORS ==========
    # Get currently active job sessions (end_time is null)
    active_sessions = JobSession.objects.filter(
        end_time__isnull=True,
        machine__isnull=False  # Only machine-based jobs
    ).select_related(
        'machine',
        'operator',
        'job'
    ).order_by('-start_time')[:10]

    # Format active machines data
    active_machines_data = []
    for session in active_sessions:
        # Calculate current session duration
        duration = now - session.start_time
        hours = duration.total_seconds() / 3600

        # Get machine health if available
        try:
            health_score = session.machine.health_metrics.health_score
            health_status = 'excellent' if health_score >= 85 else 'good' if health_score >= 70 else 'warning'
        except:
            health_score = None
            health_status = 'unknown'

        active_machines_data.append({
            'machine': session.machine,
            'operator': session.operator,
            'job': session.job,
            'start_time': session.start_time,
            'duration_hours': round(hours, 1),
            'health_score': health_score,
            'health_status': health_status,
        })

    # ========== RECENT ALERTS ==========
    alerts = []

    # Critical: Machines in maintenance
    if maintenance_machines > 0:
        machines_list = Machine.objects.filter(status='MAINTENANCE')[:3]
        alerts.append({
            'type': 'danger',
            'icon': 'tools',
            'title': f'{maintenance_machines} Machine(s) in Maintenance',
            'message': ', '.join([m.machine_name for m in machines_list]),
            'time': 'Now'
        })

    # Overdue schedules
    if overdue_schedules > 0:
        overdue_list = MaintenanceSchedule.objects.filter(
            status='active',
            is_overdue=True
        ).select_related('machine')[:3]

        for schedule in overdue_list:
            alerts.append({
                'type': 'warning',
                'icon': 'calendar-times',
                'title': f'Overdue: {schedule.machine.machine_name}',
                'message': schedule.title,
                'time': 'Overdue'
            })

    # Low health machines
    low_health_machines = MachineHealthMetrics.objects.filter(
        health_score__lt=70
    ).select_related('machine').order_by('health_score')[:5]

    for metrics in low_health_machines:
        alerts.append({
            'type': 'info',
            'icon': 'heartbeat',
            'title': f'{metrics.machine.machine_name} - Low Health',
            'message': f'Health score: {metrics.health_score}%',
            'time': 'Monitor'
        })

    # ========== RECENT DAILY REPORTS ==========
    recent_reports = DailyMaintenanceReport.objects.select_related(
        'machine', 'reported_by'
    ).order_by('-report_date', '-created_at')[:5]

    # ========== UPCOMING MAINTENANCE ==========
    upcoming_date = now + timedelta(days=7)
    upcoming_maintenance = MaintenanceLog.objects.filter(
        status='scheduled',
        scheduled_date__gte=now,
        scheduled_date__lte=upcoming_date
    ).select_related('machine', 'maintenance_type').order_by('scheduled_date')[:5]

    # ========== MAINTENANCE STATISTICS (Last 30 Days) ==========
    maintenance_stats = {
        'total_completed': MaintenanceLog.objects.filter(
            status='completed',
            completed_at__gte=thirty_days_ago
        ).count(),

        'preventive': MaintenanceLog.objects.filter(
            status='completed',
            completed_at__gte=thirty_days_ago,
            maintenance_type__category='preventive'
        ).count(),

        'corrective': MaintenanceLog.objects.filter(
            status='completed',
            completed_at__gte=thirty_days_ago,
            maintenance_type__category='corrective'
        ).count(),

        'breakdown': MaintenanceLog.objects.filter(
            status='completed',
            completed_at__gte=thirty_days_ago,
            maintenance_type__category='breakdown'
        ).count(),

        'total_downtime': MaintenanceLog.objects.filter(
            status='completed',
            completed_at__gte=thirty_days_ago
        ).aggregate(total=Sum('downtime_minutes'))['total'] or 0,

        'total_cost': MaintenanceLog.objects.filter(
            status='completed',
            completed_at__gte=thirty_days_ago
        ).aggregate(
            labor=Sum('labor_cost'),
            parts=Sum('parts_cost'),
            other=Sum('other_cost')
        )
    }

    # Calculate total cost
    costs = maintenance_stats['total_cost']
    maintenance_stats['total_cost'] = (
        (costs['labor'] or 0) +
        (costs['parts'] or 0) +
        (costs['other'] or 0)
    )

    # ========== CHART DATA: Maintenance Trend (Last 7 Days) ==========
    maintenance_trend = []
    for i in range(6, -1, -1):
        date = (now - timedelta(days=i)).date()
        count = MaintenanceLog.objects.filter(
            completed_at__date=date
        ).count()
        maintenance_trend.append({
            'date': date.strftime('%a'),
            'count': count
        })

    # ========== MACHINE HEALTH DISTRIBUTION ==========
    excellent_count = health_metrics.filter(health_score__gte=85).count()
    good_count = health_metrics.filter(
        health_score__gte=70, health_score__lt=85).count()
    fair_count = health_metrics.filter(
        health_score__gte=50, health_score__lt=70).count()
    poor_count = health_metrics.filter(health_score__lt=50).count()

    health_distribution = {
        'excellent': excellent_count,
        'good': good_count,
        'fair': fair_count,
        'poor': poor_count,
    }

    # ========== TOP MACHINES BY OPERATING HOURS (This Month) ==========
    top_machines = MachineHealthMetrics.objects.select_related(
        'machine'
    ).order_by('-operating_hours_30d')[:5]

    # ========== RECENT MAINTENANCE LOGS ==========
    recent_maintenance = MaintenanceLog.objects.select_related(
        'machine', 'maintenance_type', 'performed_by'
    ).filter(
        status='completed'
    ).order_by('-completed_at')[:5]

    context = {
        'summary': summary,
        'active_machines_data': active_machines_data,
        'alerts': alerts[:10],  # Top 10 alerts
        'recent_reports': recent_reports,
        'upcoming_maintenance': upcoming_maintenance,
        'low_health_machines': low_health_machines,
        'maintenance_stats': maintenance_stats,
        'maintenance_trend': maintenance_trend,
        'health_distribution': health_distribution,
        'top_machines': top_machines,
        'recent_maintenance': recent_maintenance,
        'overdue_count': overdue_schedules,  # For sidebar badge
    }

    return render(request, 'maintenance/dashboard.html', context)


# ========================================
# ANALYTICS DASHBOARD
# ========================================

@login_required
@head_maintenance_required
def analytics_dashboard(request):
    """
    Analytics dashboard with charts and machine comparisons
    FIXED: Better data handling and All Machines view
    """
    from apps.admin_produksi.models import Machine

    # Get filter parameters
    machine_id = request.GET.get('machine', None)
    days = int(request.GET.get('days', 30))

    # Handle machine_id conversion
    selected_machine = None
    if machine_id and machine_id != 'None' and str(machine_id).strip() and machine_id != '':
        try:
            machine_id = int(machine_id)
            selected_machine = Machine.objects.get(id=machine_id)
        except (ValueError, TypeError, Machine.DoesNotExist):
            machine_id = None
            selected_machine = None
    else:
        machine_id = None
        selected_machine = None

    # Get machines list
    machines = Machine.objects.all().order_by('machine_name')

    # Get machine summary if specific machine selected
    machine_summary = None
    if machine_id and selected_machine:
        try:
            metrics = selected_machine.health_metrics
            machine_summary = {
                'machine': selected_machine,
                'health_score': metrics.health_score,
                'availability': metrics.availability_30d,
                'operating_hours': metrics.total_operating_hours if days > 30 else metrics.operating_hours_30d,
                'downtime_hours': metrics.total_downtime_hours if days > 30 else metrics.downtime_hours_30d,
                'maintenance_count': metrics.total_maintenances if days > 30 else metrics.maintenances_30d,
                'mtbf': metrics.mtbf_hours,
                'mttr': metrics.mttr_hours,
                'total_cost': metrics.total_maintenance_cost if days > 30 else metrics.maintenance_cost_30d,
            }
        except Exception as e:
            print(f"Error getting machine summary: {e}")
            machine_summary = None
    elif not machine_id:
        # ALL MACHINES summary
        try:
            all_metrics = MachineHealthMetrics.objects.all()

            total_operating = sum(float(m.operating_hours_30d)
                                  for m in all_metrics)
            total_downtime = sum(float(m.downtime_hours_30d)
                                 for m in all_metrics)
            total_maintenance = sum(m.maintenances_30d for m in all_metrics)
            total_cost = sum(float(m.maintenance_cost_30d)
                             for m in all_metrics)
            avg_health = all_metrics.aggregate(Avg('health_score'))[
                'health_score__avg'] or 100
            avg_availability = all_metrics.aggregate(Avg('availability_30d'))[
                'availability_30d__avg'] or 100
            avg_mtbf = all_metrics.aggregate(Avg('mtbf_hours'))[
                'mtbf_hours__avg'] or 0
            avg_mttr = all_metrics.aggregate(Avg('mttr_hours'))[
                'mttr_hours__avg'] or 0

            machine_summary = {
                'machine': None,
                'health_score': round(avg_health),
                'availability': round(avg_availability, 1),
                'operating_hours': round(total_operating, 1),
                'downtime_hours': round(total_downtime, 1),
                'maintenance_count': total_maintenance,
                'mtbf': round(avg_mtbf, 1),
                'mttr': round(avg_mttr, 1),
                'total_cost': round(total_cost, 2),
            }
        except Exception as e:
            print(f"Error getting all machines summary: {e}")
            machine_summary = None

    # Get machine comparison data for table
    machine_comparison = get_machine_comparison()

    # Top performing machines (by health score)
    top_machines = sorted(
        machine_comparison,
        key=lambda x: x['health_score'],
        reverse=True
    )[:5]

    # Machines needing attention
    from apps.maintenance.models import MaintenanceSchedule
    attention_machines = []
    for machine in machines:
        try:
            metrics = machine.health_metrics
            overdue_count = MaintenanceSchedule.objects.filter(
                machine=machine,
                is_overdue=True,
                status='active'
            ).count()

            if metrics.health_score < 70 or overdue_count > 0:
                attention_machines.append({
                    'machine': machine,
                    'health': metrics.health_score,
                    'overdue_schedules': overdue_count,
                })
        except Exception as e:
            continue

    attention_machines = sorted(
        attention_machines,
        key=lambda x: (x['overdue_schedules'], -x['health']),
        reverse=True
    )[:5]

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    context = {
        'machines': machines,
        'selected_machine_id': machine_id,  # FIXED: Use correct variable name
        'selected_machine': selected_machine,
        'days': days,
        'machine_summary': machine_summary,
        'machine_comparison': machine_comparison,
        'top_machines': top_machines,
        'attention_machines': attention_machines,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/analytics.html', context)


@login_required
@head_maintenance_required
def analytics_data_api(request):
    """
    API endpoint for chart data
    Returns JSON data for Chart.js
    FIXED: Better data formatting and error handling
    """
    machine_id = request.GET.get('machine', '')
    days = int(request.GET.get('days', 30))
    chart_type = request.GET.get('type', 'all')

    # Handle machine_id properly
    if machine_id and machine_id != 'None' and machine_id != '' and machine_id != 'null':
        try:
            machine_id = int(machine_id)
        except (ValueError, TypeError):
            machine_id = None
    else:
        machine_id = None

    # Get analytics data
    data = get_analytics_data(machine_id, days)

    # Format data for Chart.js
    response_data = {}

    if chart_type in ['all', 'operating_hours']:
        # Daily operating hours chart
        if data['daily_hours'] and len(data['daily_hours']) > 0:
            dates = []
            hours = []
            for item in data['daily_hours']:
                # Handle both date object and string
                if isinstance(item['date'], date):
                    dates.append(item['date'].strftime('%Y-%m-%d'))
                else:
                    dates.append(str(item['date']))
                hours.append(float(item['hours']))

            response_data['operating_hours'] = {
                'labels': dates,
                'datasets': [{
                    'label': 'Operating Hours',
                    'data': hours,
                    'borderColor': 'rgb(59, 130, 246)',
                    'backgroundColor': 'rgba(59, 130, 246, 0.1)',
                    'tension': 0.4,
                    'fill': True,
                }]
            }
        else:
            # Empty data
            response_data['operating_hours'] = {
                'labels': [],
                'datasets': [{
                    'label': 'Operating Hours',
                    'data': [],
                    'borderColor': 'rgb(59, 130, 246)',
                    'backgroundColor': 'rgba(59, 130, 246, 0.1)',
                    'tension': 0.4,
                    'fill': True,
                }]
            }

    if chart_type in ['all', 'downtime']:
        # Daily downtime chart
        if data['daily_downtime'] and len(data['daily_downtime']) > 0:
            dates = []
            hours = []
            for item in data['daily_downtime']:
                if isinstance(item['date'], date):
                    dates.append(item['date'].strftime('%Y-%m-%d'))
                else:
                    dates.append(str(item['date']))
                hours.append(float(item['hours']))

            response_data['downtime'] = {
                'labels': dates,
                'datasets': [{
                    'label': 'Downtime Hours',
                    'data': hours,
                    'borderColor': 'rgb(239, 68, 68)',
                    'backgroundColor': 'rgba(239, 68, 68, 0.1)',
                    'tension': 0.4,
                    'fill': True,
                }]
            }
        else:
            response_data['downtime'] = {
                'labels': [],
                'datasets': [{
                    'label': 'Downtime Hours',
                    'data': [],
                    'borderColor': 'rgb(239, 68, 68)',
                    'backgroundColor': 'rgba(239, 68, 68, 0.1)',
                    'tension': 0.4,
                    'fill': True,
                }]
            }

    if chart_type in ['all', 'maintenance_type']:
        # Maintenance by type pie chart
        if data['maintenance_by_type'] and len(data['maintenance_by_type']) > 0:
            labels = []
            values = []
            colors = []

            color_map = {
                'preventive': 'rgb(16, 185, 129)',
                'corrective': 'rgb(245, 158, 11)',
                'breakdown': 'rgb(239, 68, 68)',
                'inspection': 'rgb(59, 130, 246)',
                'calibration': 'rgb(139, 92, 246)',
            }

            for item in data['maintenance_by_type']:
                category = item.get('maintenance_type__category', 'unknown')
                labels.append(category.replace('_', ' ').title())
                values.append(item.get('count', 0))
                colors.append(color_map.get(category, 'rgb(148, 163, 184)'))

            response_data['maintenance_type'] = {
                'labels': labels,
                'datasets': [{
                    'data': values,
                    'backgroundColor': colors,
                }]
            }
        else:
            response_data['maintenance_type'] = {
                'labels': ['No Data'],
                'datasets': [{
                    'data': [1],
                    'backgroundColor': ['rgb(148, 163, 184)'],
                }]
            }

    if chart_type in ['all', 'costs']:
        # Monthly costs chart
        if data['monthly_costs'] and len(data['monthly_costs']) > 0:
            months = []
            labor = []
            parts = []
            other = []

            for item in data['monthly_costs']:
                if item.get('month'):
                    months.append(item['month'].strftime('%b %Y'))
                    labor.append(float(item.get('labor') or 0))
                    parts.append(float(item.get('parts') or 0))
                    other.append(float(item.get('other') or 0))

            response_data['costs'] = {
                'labels': months,
                'datasets': [
                    {
                        'label': 'Labor Cost',
                        'data': labor,
                        'backgroundColor': 'rgba(59, 130, 246, 0.8)',
                    },
                    {
                        'label': 'Parts Cost',
                        'data': parts,
                        'backgroundColor': 'rgba(245, 158, 11, 0.8)',
                    },
                    {
                        'label': 'Other Cost',
                        'data': other,
                        'backgroundColor': 'rgba(139, 92, 246, 0.8)',
                    }
                ]
            }
        else:
            response_data['costs'] = {
                'labels': [],
                'datasets': [
                    {
                        'label': 'Labor Cost',
                        'data': [],
                        'backgroundColor': 'rgba(59, 130, 246, 0.8)',
                    },
                    {
                        'label': 'Parts Cost',
                        'data': [],
                        'backgroundColor': 'rgba(245, 158, 11, 0.8)',
                    },
                    {
                        'label': 'Other Cost',
                        'data': [],
                        'backgroundColor': 'rgba(139, 92, 246, 0.8)',
                    }
                ]
            }

    return JsonResponse(response_data)


# ========================================
# DAILY REPORTS
# ========================================

@login_required
@maintenance_access_required
def daily_report_list(request):
    """List all daily maintenance reports with filters"""

    # Get filter parameters
    search = request.GET.get('search', '')
    report_type = request.GET.get('report_type', '')
    machine_id = request.GET.get('machine', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')

    # Base queryset
    reports = DailyMaintenanceReport.objects.select_related(
        'machine', 'reported_by'
    ).order_by('-report_date', '-created_at')

    # Apply filters
    if search:
        reports = reports.filter(
            Q(title__icontains=search) |
            Q(description__icontains=search)
        )

    if report_type:
        reports = reports.filter(report_type=report_type)

    if machine_id:
        reports = reports.filter(machine_id=machine_id)

    if date_from:
        reports = reports.filter(report_date__gte=date_from)

    if date_to:
        reports = reports.filter(report_date__lte=date_to)

    # Get machines for filter dropdown
    machines = Machine.objects.all().order_by('machine_name')

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    context = {
        'reports': reports,
        'machines': machines,
        'search': search,
        'report_type': report_type,
        'machine_id': machine_id,
        'date_from': date_from,
        'date_to': date_to,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/daily_report_list.html', context)


@login_required
@maintenance_access_required
def daily_report_create(request):
    """Create new daily maintenance report"""

    if request.method == 'POST':
        form = DailyMaintenanceReportForm(request.POST, request.FILES)

        if form.is_valid():
            report = form.save(commit=False)
            report.reported_by = request.user
            report.save()

            messages.success(
                request,
                f'✅ Daily report "{report.title}" created successfully!'
            )
            return redirect('maintenance:daily_report_list')
    else:
        form = DailyMaintenanceReportForm()

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    context = {
        'form': form,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/daily_report_form.html', context)


@login_required
@maintenance_access_required
def daily_report_detail(request, report_id):
    """View daily report detail"""

    report = get_object_or_404(
        DailyMaintenanceReport.objects.select_related(
            'machine', 'reported_by'),
        id=report_id
    )

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    context = {
        'report': report,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/daily_report_detail.html', context)


@login_required
@maintenance_access_required
def daily_report_edit(request, report_id):
    """Edit daily report"""

    report = get_object_or_404(DailyMaintenanceReport, id=report_id)

    # Check permission - only creator, head_maintenance, supervisor, superadmin can edit
    if request.user.role not in ['head_maintenance', 'supervisor', 'superadmin']:
        if report.reported_by != request.user:
            messages.error(request, 'You can only edit your own reports.')
            return redirect('maintenance:daily_report_detail', report_id=report_id)

    if request.method == 'POST':
        form = DailyMaintenanceReportForm(
            request.POST, request.FILES, instance=report)

        if form.is_valid():
            form.save()
            messages.success(request, '✅ Report updated successfully!')
            return redirect('maintenance:daily_report_detail', report_id=report_id)
    else:
        form = DailyMaintenanceReportForm(instance=report)

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    context = {
        'form': form,
        'report': report,
        'is_edit': True,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/daily_report_form.html', context)


@login_required
@can_edit_maintenance
def daily_report_delete(request, report_id):
    """Delete daily report (head_maintenance only)"""

    report = get_object_or_404(DailyMaintenanceReport, id=report_id)

    if request.method == 'POST':
        report.delete()
        messages.success(request, '🗑️ Report deleted successfully!')
        return redirect('maintenance:daily_report_list')

    return redirect('maintenance:daily_report_detail', report_id=report_id)


@login_required
@maintenance_access_required
def quick_daily_report(request):
    """Quick daily report form (modal/popup)"""

    if request.method == 'POST':
        form = QuickDailyReportForm(request.POST)

        if form.is_valid():
            # Create report from quick form
            DailyMaintenanceReport.objects.create(
                report_date=form.cleaned_data['report_date'],
                report_type=form.cleaned_data['report_type'],
                machine=form.cleaned_data.get('machine'),
                title=form.cleaned_data['title'],
                description=form.cleaned_data['description'],
                reported_by=request.user
            )

            messages.success(request, '✅ Quick report submitted!')
            return redirect('maintenance:dashboard')

    return redirect('maintenance:dashboard')


# ========================================
# MACHINE STATUS TOGGLE
# ========================================

@login_required
@maintenance_access_required
def toggle_machine_status(request, machine_id):
    """Toggle machine status between ACTIVE and MAINTENANCE"""

    machine = get_object_or_404(Machine, id=machine_id)

    if request.method == 'POST':
        if machine.status == 'ACTIVE':
            machine.status = 'MAINTENANCE'
            messages.warning(
                request,
                f'⚠️ {machine.machine_name} set to MAINTENANCE mode'
            )
        elif machine.status == 'MAINTENANCE':
            machine.status = 'ACTIVE'
            messages.success(
                request,
                f'✅ {machine.machine_name} is now ACTIVE'
            )

        machine.save()

        # Update metrics
        try:
            metrics = machine.health_metrics
            metrics.calculate_all_metrics()
        except MachineHealthMetrics.DoesNotExist:
            pass

    # Redirect back to referring page or dashboard
    return redirect(request.META.get('HTTP_REFERER', 'maintenance:dashboard'))


# NOTE: Maintenance History, Schedules, and Spare Parts views will be in next part
# This file is getting long, so I'll split into multiple files if needed


# ========================================
# MAINTENANCE HISTORY
# ========================================

@login_required
@maintenance_access_required
def maintenance_history(request):
    """List all maintenance logs with filters"""

    # Get filter parameters
    form = MaintenanceFilterForm(request.GET)

    # Base queryset
    logs = MaintenanceLog.objects.select_related(
        'machine',
        'maintenance_type',
        'performed_by',
        'approved_by'
    ).order_by('-scheduled_date')

    # Apply filters
    if form.is_valid():
        machine = form.cleaned_data.get('machine')
        maintenance_type = form.cleaned_data.get('maintenance_type')
        status = form.cleaned_data.get('status')
        priority = form.cleaned_data.get('priority')
        date_from = form.cleaned_data.get('date_from')
        date_to = form.cleaned_data.get('date_to')

        if machine:
            logs = logs.filter(machine=machine)

        if maintenance_type:
            logs = logs.filter(maintenance_type=maintenance_type)

        if status:
            logs = logs.filter(status=status)

        if priority:
            logs = logs.filter(priority=priority)

        if date_from:
            logs = logs.filter(scheduled_date__gte=date_from)

        if date_to:
            logs = logs.filter(scheduled_date__lte=date_to)

    # Search
    search = request.GET.get('search', '')
    if search:
        logs = logs.filter(
            Q(problem_description__icontains=search) |
            Q(action_taken__icontains=search) |
            Q(machine__machine_name__icontains=search)
        )

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    # Statistics
    total_logs = logs.count()
    completed = logs.filter(status='completed').count()
    in_progress = logs.filter(status='in_progress').count()
    scheduled = logs.filter(status='scheduled').count()

    context = {
        'logs': logs,
        'form': form,
        'search': search,
        'overdue_count': overdue_count,
        'total_logs': total_logs,
        'completed': completed,
        'in_progress': in_progress,
        'scheduled': scheduled,
    }

    return render(request, 'maintenance/maintenance_history.html', context)


@login_required
@head_maintenance_required
def maintenance_create(request):
    """Create new maintenance log"""

    if request.method == 'POST':
        form = MaintenanceLogForm(request.POST, request.FILES)

        if form.is_valid():
            log = form.save(commit=False)
            log.performed_by = request.user
            log.save()

            messages.success(
                request,
                f'✅ Maintenance log created for {log.machine.machine_name}!'
            )
            return redirect('maintenance:maintenance_detail', log_id=log.id)
    else:
        form = MaintenanceLogForm()

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    context = {
        'form': form,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/maintenance_form.html', context)


@login_required
@maintenance_access_required
def maintenance_detail(request, log_id):
    """View maintenance log detail with spare parts"""

    log = get_object_or_404(
        MaintenanceLog.objects.select_related(
            'machine',
            'maintenance_type',
            'performed_by',
            'approved_by'
        ).prefetch_related('spare_parts_used'),
        id=log_id
    )

    # Get spare parts used - PERBAIKAN DI SINI!
    spare_parts_used = log.spare_parts_used.all()

    # Calculate total cost
    total_cost = log.get_total_cost()

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    context = {
        'log': log,
        'spare_parts_used': spare_parts_used,  # ← PERBAIKAN: Ubah dari 'spare_parts'
        'total_cost': total_cost,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/maintenance_detail.html', context)


@login_required
@can_edit_maintenance
def maintenance_edit(request, log_id):
    """Edit maintenance log"""

    log = get_object_or_404(MaintenanceLog, id=log_id)

    if request.method == 'POST':
        form = MaintenanceLogForm(request.POST, request.FILES, instance=log)

        if form.is_valid():
            form.save()
            messages.success(request, '✅ Maintenance log updated!')
            return redirect('maintenance:maintenance_detail', log_id=log_id)
    else:
        form = MaintenanceLogForm(instance=log)

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    context = {
        'form': form,
        'log': log,
        'is_edit': True,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/maintenance_form.html', context)


@login_required
@can_edit_maintenance
def maintenance_delete(request, log_id):
    """Delete maintenance log"""

    log = get_object_or_404(MaintenanceLog, id=log_id)

    if request.method == 'POST':
        machine_name = log.machine.machine_name
        log.delete()
        messages.success(
            request, f'🗑️ Maintenance log for {machine_name} deleted!')
        return redirect('maintenance:maintenance_history')

    return redirect('maintenance:maintenance_detail', log_id=log_id)


@login_required
@maintenance_access_required
def maintenance_start(request, log_id):
    """Start maintenance (mark as in progress)"""

    log = get_object_or_404(MaintenanceLog, id=log_id)

    if request.method == 'POST':
        if log.status == 'scheduled':
            log.mark_in_progress(request.user)

            # Set machine to MAINTENANCE status
            log.machine.status = 'MAINTENANCE'
            log.machine.save()

            messages.success(
                request,
                f'✅ Maintenance started for {log.machine.machine_name}'
            )
        else:
            messages.warning(
                request, 'Maintenance is not in scheduled status.')

    return redirect('maintenance:maintenance_detail', log_id=log_id)


@login_required
@maintenance_access_required
def maintenance_complete(request, log_id):
    """Complete maintenance with downtime info"""

    log = get_object_or_404(MaintenanceLog, id=log_id)

    if request.method == 'POST':
        form = MaintenanceCompleteForm(request.POST, request.FILES)

        if form.is_valid():
            downtime = form.cleaned_data['downtime_minutes']
            action_taken = form.cleaned_data['action_taken']
            technician_notes = form.cleaned_data.get('technician_notes', '')
            after_photo = form.cleaned_data.get('after_photo')

            # Update log
            log.action_taken = action_taken
            log.technician_notes = technician_notes
            if after_photo:
                log.after_photo = after_photo
            log.mark_completed(downtime)

            messages.success(
                request,
                f'✅ Maintenance completed for {log.machine.machine_name}'
            )
            return redirect('maintenance:maintenance_detail', log_id=log_id)
    else:
        form = MaintenanceCompleteForm()

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    context = {
        'form': form,
        'log': log,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/maintenance_complete_form.html', context)


# ========================================
# MAINTENANCE SCHEDULES
# ========================================

@login_required
@head_maintenance_required
def schedule_list(request):
    """List all maintenance schedules"""

    # Get filter parameters
    status = request.GET.get('status', 'active')
    machine_id = request.GET.get('machine', '')

    # Base queryset
    schedules = MaintenanceSchedule.objects.select_related(
        'machine',
        'maintenance_type',
        'created_by'
    ).order_by('is_overdue', 'next_due_date')

    # Apply filters
    if status:
        schedules = schedules.filter(status=status)

    if machine_id:
        schedules = schedules.filter(machine_id=machine_id)

    # Get machines for filter
    machines = Machine.objects.all().order_by('machine_name')

    # Update overdue status for all active schedules
    for schedule in schedules.filter(status='active'):
        schedule.update_overdue_status()

    # Statistics
    total_schedules = schedules.count()
    active_schedules = schedules.filter(status='active').count()
    overdue_schedules = schedules.filter(
        is_overdue=True, status='active').count()

    # Get overdue count for sidebar
    overdue_count = overdue_schedules

    context = {
        'schedules': schedules,
        'machines': machines,
        'status': status,
        'machine_id': machine_id,
        'total_schedules': total_schedules,
        'active_schedules': active_schedules,
        'overdue_schedules': overdue_schedules,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/schedule_list.html', context)


@login_required
@head_maintenance_required
def schedule_create(request):
    """Create new maintenance schedule"""

    if request.method == 'POST':
        form = MaintenanceScheduleForm(request.POST)

        if form.is_valid():
            schedule = form.save(commit=False)
            schedule.created_by = request.user
            schedule.last_maintenance_date = timezone.now()
            schedule.save()

            # Calculate next due date
            schedule.calculate_next_due_date()

            messages.success(
                request,
                f'✅ Schedule created for {schedule.machine.machine_name}'
            )
            return redirect('maintenance:schedule_detail', schedule_id=schedule.id)
    else:
        form = MaintenanceScheduleForm()

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    context = {
        'form': form,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/schedule_form.html', context)


@login_required
@head_maintenance_required
def schedule_detail(request, schedule_id):
    """View schedule detail"""

    schedule = get_object_or_404(
        MaintenanceSchedule.objects.select_related(
            'machine',
            'maintenance_type',
            'created_by'
        ),
        id=schedule_id
    )

    # Update overdue status
    schedule.update_overdue_status()

    # Get related maintenance logs
    related_logs = MaintenanceLog.objects.filter(
        machine=schedule.machine,
        maintenance_type=schedule.maintenance_type,
        status='completed'
    ).order_by('-completed_at')[:5]

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    context = {
        'schedule': schedule,
        'related_logs': related_logs,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/schedule_detail.html', context)


@login_required
@head_maintenance_required
def schedule_edit(request, schedule_id):
    """Edit schedule"""

    schedule = get_object_or_404(MaintenanceSchedule, id=schedule_id)

    if request.method == 'POST':
        form = MaintenanceScheduleForm(request.POST, instance=schedule)

        if form.is_valid():
            form.save()

            # Recalculate next due date if interval changed
            schedule.calculate_next_due_date()

            messages.success(request, '✅ Schedule updated!')
            return redirect('maintenance:schedule_detail', schedule_id=schedule_id)
    else:
        form = MaintenanceScheduleForm(instance=schedule)

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    context = {
        'form': form,
        'schedule': schedule,
        'is_edit': True,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/schedule_form.html', context)


@login_required
@head_maintenance_required
def schedule_delete(request, schedule_id):
    """Delete schedule"""

    schedule = get_object_or_404(MaintenanceSchedule, id=schedule_id)

    if request.method == 'POST':
        machine_name = schedule.machine.machine_name
        schedule.delete()
        messages.success(request, f'🗑️ Schedule for {machine_name} deleted!')
        return redirect('maintenance:schedule_list')

    return redirect('maintenance:schedule_detail', schedule_id=schedule_id)


@login_required
@head_maintenance_required
def schedule_mark_complete(request, schedule_id):
    """Mark schedule as completed and create maintenance log"""

    schedule = get_object_or_404(MaintenanceSchedule, id=schedule_id)

    if request.method == 'POST':
        # Create maintenance log
        log = MaintenanceLog.objects.create(
            machine=schedule.machine,
            maintenance_type=schedule.maintenance_type,
            scheduled_date=timezone.now(),
            status='completed',
            completed_at=timezone.now(),
            priority='medium',
            problem_description=f"Scheduled: {schedule.title}",
            action_taken=f"Completed scheduled maintenance: {schedule.title}",
            performed_by=request.user,
        )

        # Mark schedule as completed
        schedule.mark_completed()

        messages.success(
            request,
            f'✅ Schedule completed and maintenance log created!'
        )
        return redirect('maintenance:maintenance_detail', log_id=log.id)

    return redirect('maintenance:schedule_detail', schedule_id=schedule_id)


# ========================================
# SPARE PARTS
# ========================================

@login_required
@head_maintenance_required
def spare_parts_log(request):
    """View all spare parts usage log"""

    # Get filter parameters
    search = request.GET.get('search', '')
    machine_id = request.GET.get('machine', '')

    # Base queryset
    parts = SparePartUsage.objects.select_related(
        'maintenance_log',
        'maintenance_log__machine'
    ).order_by('-created_at')

    # Apply filters
    if search:
        parts = parts.filter(
            Q(part_name__icontains=search) |
            Q(part_number__icontains=search)
        )

    if machine_id:
        parts = parts.filter(maintenance_log__machine_id=machine_id)

    # Get machines for filter
    machines = Machine.objects.all().order_by('machine_name')

    # Statistics
    from django.db.models import Sum, Count
    stats = parts.aggregate(
        total_parts=Count('id'),
        total_cost=Sum('unit_price')
    )

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    context = {
        'parts': parts,
        'machines': machines,
        'search': search,
        'machine_id': machine_id,
        'stats': stats,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/spare_parts_log.html', context)


@login_required
@head_maintenance_required
def spare_part_add(request, log_id):
    """Add spare part to maintenance log"""

    log = get_object_or_404(MaintenanceLog, id=log_id)

    if request.method == 'POST':
        form = SparePartUsageForm(request.POST)

        if form.is_valid():
            part = form.save(commit=False)
            part.maintenance_log = log
            part.save()

            messages.success(request, '✅ Spare part added!')
            return redirect('maintenance:maintenance_detail', log_id=log_id)
    else:
        form = SparePartUsageForm()

    # Get overdue count for sidebar
    overdue_count = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    context = {
        'form': form,
        'log': log,
        'overdue_count': overdue_count,
    }

    return render(request, 'maintenance/spare_part_form.html', context)


@login_required
@head_maintenance_required
def spare_part_delete(request, part_id):
    """Delete spare part"""

    part = get_object_or_404(SparePartUsage, id=part_id)
    log_id = part.maintenance_log.id

    if request.method == 'POST':
        part.delete()
        messages.success(request, '🗑️ Spare part removed!')
        return redirect('maintenance:maintenance_detail', log_id=log_id)

    return redirect('maintenance:maintenance_detail', log_id=log_id)
