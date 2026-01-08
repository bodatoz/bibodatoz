from apps.supervisor.models import BookBudget
from apps.admin_produksi.models import Job


def admin_produksi_notifications(request):
    """Add notification counts for admin produksi (simplified)"""
    if not request.user.is_authenticated or request.user.role != 'admin':
        return {
            'pending_supervisor_jobs_count': 0,
        }

    # Count pending supervisor jobs (not yet in production)
    existing_job_numbers = Job.objects.values_list('job_number', flat=True)
    pending_supervisor_jobs_count = BookBudget.objects.filter(
        sent_to_production=True
    ).exclude(
        job_number__in=existing_job_numbers
    ).count()

    return {
        'pending_supervisor_jobs_count': pending_supervisor_jobs_count,
    }
