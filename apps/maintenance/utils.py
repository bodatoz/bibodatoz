"""
MAINTENANCE UTILITY FUNCTIONS
Helper functions for calculations and data processing
"""

from datetime import datetime, timedelta, date
from decimal import Decimal
from django.utils import timezone
from django.db.models import Sum, Avg, Count, Q, F
from django.db.models.functions import TruncDate, TruncMonth

from apps.admin_produksi.models import Machine
from apps.operators.models import SavedReport
from .models import (
    MaintenanceLog,
    MachineHealthMetrics,
    MaintenanceSchedule,
    DailyMaintenanceReport,
    SparePartUsage
)


def get_dashboard_summary():
    """
    Get summary statistics for main dashboard
    Returns dict with key metrics
    """
    # Total machines
    total_machines = Machine.objects.count()
    active_machines = Machine.objects.filter(status='ACTIVE').count()
    maintenance_machines = Machine.objects.filter(status='MAINTENANCE').count()

    # Overdue schedules
    overdue_schedules = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).count()

    # Maintenance this month
    now = timezone.now()
    start_of_month = now.replace(
        day=1, hour=0, minute=0, second=0, microsecond=0)

    maintenance_this_month = MaintenanceLog.objects.filter(
        scheduled_date__gte=start_of_month
    ).count()

    completed_this_month = MaintenanceLog.objects.filter(
        status='completed',
        completed_at__gte=start_of_month
    ).count()

    # Pending maintenance
    pending_maintenance = MaintenanceLog.objects.filter(
        status__in=['scheduled', 'in_progress']
    ).count()

    # Average health score
    avg_health = MachineHealthMetrics.objects.aggregate(
        avg=Avg('health_score')
    )['avg'] or 100

    # Low health machines (health < 70)
    low_health_machines = MachineHealthMetrics.objects.filter(
        health_score__lt=70
    ).count()

    return {
        'total_machines': total_machines,
        'active_machines': active_machines,
        'maintenance_machines': maintenance_machines,
        'overdue_schedules': overdue_schedules,
        'maintenance_this_month': maintenance_this_month,
        'completed_this_month': completed_this_month,
        'pending_maintenance': pending_maintenance,
        'avg_health_score': round(avg_health, 1),
        'low_health_machines': low_health_machines,
    }


def get_recent_alerts():
    """
    Get recent alerts for dashboard
    Returns list of alert dicts
    """
    alerts = []

    # Overdue schedules
    overdue = MaintenanceSchedule.objects.filter(
        status='active',
        is_overdue=True
    ).select_related('machine', 'maintenance_type')[:5]

    for schedule in overdue:
        alerts.append({
            'type': 'danger',
            'icon': 'fa-clock',
            'title': 'Maintenance Overdue',
            'message': f"{schedule.machine.machine_name} - {schedule.title}",
            'time': schedule.next_due_date,
            'link': f"/maintenance/schedules/{schedule.id}/"
        })

    # Low health machines
    low_health = MachineHealthMetrics.objects.filter(
        health_score__lt=70
    ).select_related('machine')[:5]

    for metrics in low_health:
        alerts.append({
            'type': 'warning',
            'icon': 'fa-exclamation-triangle',
            'title': 'Low Machine Health',
            'message': f"{metrics.machine.machine_name} - Health: {metrics.health_score}%",
            'time': metrics.last_calculated_at,
            'link': f"/maintenance/analytics/?machine={metrics.machine.id}"
        })

    # Upcoming maintenance (next 3 days)
    upcoming_date = timezone.now() + timedelta(days=3)
    upcoming = MaintenanceLog.objects.filter(
        status='scheduled',
        scheduled_date__lte=upcoming_date,
        scheduled_date__gte=timezone.now()
    ).select_related('machine')[:5]

    for log in upcoming:
        alerts.append({
            'type': 'info',
            'icon': 'fa-calendar',
            'title': 'Upcoming Maintenance',
            'message': f"{log.machine.machine_name} - {log.maintenance_type.name}",
            'time': log.scheduled_date,
            'link': f"/maintenance/history/{log.id}/"
        })

    # Sort by time (most recent first)
    alerts.sort(key=lambda x: x['time'], reverse=True)

    return alerts[:10]


def get_analytics_data(machine_id=None, days=30):
    """
    Get analytics data for charts
    FIXED: Proper timezone handling and data formatting
    """
    # Calculate date range - USE DATE ONLY, not datetime
    end_date = timezone.now().date()
    start_date = end_date - timedelta(days=days)

    # Convert to datetime for filtering (start of day and end of day)
    start_datetime = timezone.make_aware(
        datetime.combine(start_date, datetime.min.time())
    )
    end_datetime = timezone.make_aware(
        datetime.combine(end_date, datetime.max.time())
    )

    # Build machine filter
    if machine_id:
        machine_filter = Q(machine_id=machine_id)
        maint_filter = Q(machine_id=machine_id)
    else:
        machine_filter = Q()
        maint_filter = Q()

    # ========== DAILY OPERATING HOURS ==========
    # Group by date and sum operating hours
    reports_by_date = SavedReport.objects.filter(
        machine_filter,
        end_time__gte=start_datetime,
        end_time__lte=end_datetime
    ).extra(
        select={'date': 'DATE(end_time)'}
    ).values('date').annotate(
        total_minutes=Sum('durasi')
    ).order_by('date')

    daily_hours = []
    for item in reports_by_date:
        if item['date'] and item['total_minutes']:
            daily_hours.append({
                'date': item['date'],
                'hours': float(item['total_minutes']) / 60.0
            })

    # ========== DAILY DOWNTIME ==========
    downtime_by_date = MaintenanceLog.objects.filter(
        maint_filter,
        status='completed',
        completed_at__gte=start_datetime,
        completed_at__lte=end_datetime
    ).extra(
        select={'date': 'DATE(completed_at)'}
    ).values('date').annotate(
        total_minutes=Sum('downtime_minutes')
    ).order_by('date')

    daily_downtime = []
    for item in downtime_by_date:
        if item['date'] and item['total_minutes']:
            daily_downtime.append({
                'date': item['date'],
                'hours': float(item['total_minutes']) / 60.0
            })

    # ========== MAINTENANCE BY TYPE ==========
    maintenance_by_type = MaintenanceLog.objects.filter(
        maint_filter,
        status='completed',
        completed_at__gte=start_datetime,
        completed_at__lte=end_datetime
    ).values(
        'maintenance_type__category'
    ).annotate(
        count=Count('id')
    )

    # ========== MONTHLY COSTS ==========
    monthly_costs = MaintenanceLog.objects.filter(
        maint_filter,
        status='completed',
        completed_at__gte=start_datetime,
        completed_at__lte=end_datetime
    ).annotate(
        month=TruncMonth('completed_at')
    ).values('month').annotate(
        labor=Sum('labor_cost'),
        parts=Sum('parts_cost'),
        other=Sum('other_cost')
    ).order_by('month')

    return {
        'daily_hours': daily_hours,
        'daily_downtime': daily_downtime,
        'maintenance_by_type': list(maintenance_by_type),
        'monthly_costs': list(monthly_costs),
    }


def get_machine_comparison():
    """
    Get comparison data for all machines (30 days)
    """
    machines = Machine.objects.all()
    comparison_data = []

    for machine in machines:
        try:
            metrics = machine.health_metrics
            comparison_data.append({
                'id': machine.id,
                'machine_name': machine.machine_name,
                'health_score': int(metrics.health_score),
                'availability': float(metrics.availability_30d),
                'operating_hours': float(metrics.operating_hours_30d),
                'downtime_hours': float(metrics.downtime_hours_30d),
                'maintenance_count': metrics.maintenances_30d,
                'total_cost': float(metrics.maintenance_cost_30d),
            })
        except MachineHealthMetrics.DoesNotExist:
            # Create default metrics
            comparison_data.append({
                'id': machine.id,
                'machine_name': machine.machine_name,
                'health_score': 100,
                'availability': 100.0,
                'operating_hours': 0.0,
                'downtime_hours': 0.0,
                'maintenance_count': 0,
                'total_cost': 0.0,
            })

    return comparison_data


def recalculate_all_metrics():
    """
    Recalculate metrics for all machines
    Should be called periodically (e.g., daily via cron job)
    """
    machines = Machine.objects.all()

    for machine in machines:
        metrics, created = MachineHealthMetrics.objects.get_or_create(
            machine=machine
        )
        metrics.calculate_all_metrics()

    # Update all schedule overdue statuses
    schedules = MaintenanceSchedule.objects.filter(status='active')
    for schedule in schedules:
        schedule.update_overdue_status()


def format_duration(minutes):
    """Format minutes to human readable duration"""
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    mins = minutes % 60
    if mins == 0:
        return f"{hours}h"
    return f"{hours}h {mins}m"


def format_cost(value):
    """Format currency value"""
    if value is None:
        return "Rp 0"
    return f"Rp {value:,.0f}"


def get_status_color(status):
    """Get Bootstrap color class for status"""
    colors = {
        'scheduled': 'primary',
        'in_progress': 'warning',
        'completed': 'success',
        'cancelled': 'secondary',
        'active': 'success',
        'inactive': 'secondary',
    }
    return colors.get(status, 'secondary')


def get_priority_color(priority):
    """Get Bootstrap color class for priority"""
    colors = {
        'low': 'info',
        'medium': 'primary',
        'high': 'warning',
        'critical': 'danger',
    }
    return colors.get(priority, 'secondary')
