# apps/editorial/context_processors.py
from django.utils import timezone
from datetime import date, timedelta
from .models import EditorialJob, EditorialSession


def editorial_notifications(request):
    """
    Context processor untuk notifikasi Editorial
    Menambahkan data notifikasi ke semua template
    """
    if not request.user.is_authenticated:
        return {}

    # Only for editorial users
    allowed_roles = ['chief_editorial',
                     'team_editorial', 'manager', 'superadmin']
    if request.user.role not in allowed_roles and not request.user.is_superuser:
        return {}

    context = {}

    # Jobs approaching deadline (within 3 days)
    upcoming_deadline = date.today() + timedelta(days=3)
    approaching_deadlines = EditorialJob.objects.filter(
        deadline__lte=upcoming_deadline,
        deadline__gte=date.today(),
        status__in=['planning', 'in_progress', 'review']
    ).count()

    # Overdue jobs
    overdue_jobs = EditorialJob.objects.filter(
        deadline__lt=date.today(),
        status__in=['planning', 'in_progress', 'review']
    ).count()

    # Active sessions count (for monitoring)
    active_sessions_count = 0
    if request.user.role in ['chief_editorial', 'manager', 'superadmin'] or request.user.is_superuser:
        active_sessions_count = EditorialSession.objects.filter(
            status='active'
        ).count()

    # User's active session
    my_active_session = EditorialSession.objects.filter(
        user=request.user,
        status='active'
    ).first()

    # New jobs (created in last 7 days) - for team editorial
    new_jobs_count = 0
    if request.user.role == 'team_editorial':
        week_ago = date.today() - timedelta(days=7)
        new_jobs_count = EditorialJob.objects.filter(
            created_at__gte=week_ago,
            status__in=['planning', 'in_progress']
        ).count()

    context.update({
        'editorial_approaching_deadlines': approaching_deadlines,
        'editorial_overdue_jobs': overdue_jobs,
        'editorial_active_sessions': active_sessions_count,
        'editorial_my_session': my_active_session,
        'editorial_new_jobs': new_jobs_count,
    })

    return context
