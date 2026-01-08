# apps/editorial/views.py
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q, Sum, Count, Avg
from django.http import JsonResponse, HttpResponse
from django.utils import timezone
from django.core.paginator import Paginator
from datetime import date, timedelta, datetime
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

from .models import EditorialJob, EditorialDailyReport, EditorialSession
from .forms import (
    EditorialJobForm, EditorialJobUpdateForm, EditorialDailyReportForm,
    EditorialSessionForm, EditorialSessionStartForm, QuickSessionUpdateForm, DateRangeFilterForm
)
from apps.accounts.models import CustomUser


# ============================================
# HELPER FUNCTIONS & DECORATORS
# ============================================

def editorial_access_required(view_func):
    """Decorator to check if user has editorial access"""
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.error(request, 'Please login to access Editorial System.')
            return redirect('accounts:login_editorial')

        allowed_roles = ['chief_editorial',
                         'team_editorial', 'manager', 'superadmin']
        if request.user.role not in allowed_roles and not request.user.is_superuser:
            messages.error(
                request, 'You do not have access to Editorial System.')
            return redirect('landing:home')

        return view_func(request, *args, **kwargs)

    return wrapper


def chief_required(view_func):
    """Decorator to check if user is Chief Editorial or higher"""
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('accounts:login_editorial')

        allowed_roles = ['chief_editorial', 'manager', 'superadmin']
        if request.user.role not in allowed_roles and not request.user.is_superuser:
            messages.error(
                request, 'Only Chief Editorial can access this page.')
            return redirect('editorial:dashboard')

        return view_func(request, *args, **kwargs)

    return wrapper


# ============================================
# DASHBOARD
# ============================================

@login_required
@editorial_access_required
def dashboard(request):
    """Main Dashboard for Editorial System"""
    user = request.user

    # Get statistics based on role
    if user.role in ['chief_editorial', 'manager', 'superadmin'] or user.is_superuser:
        # Chief/Manager view - all data
        total_jobs = EditorialJob.objects.count()
        active_jobs = EditorialJob.objects.exclude(status='completed').count()
        completed_jobs = EditorialJob.objects.filter(
            status='completed').count()
        overdue_jobs = EditorialJob.objects.filter(
            deadline__lt=date.today(),
            status__in=['planning', 'in_progress', 'review']
        ).count()

        # Recent jobs
        recent_jobs = EditorialJob.objects.all().select_related(
            'created_by', 'assigned_to'
        )[:10]

        # Team statistics
        team_members = CustomUser.objects.filter(
            role__in=['chief_editorial', 'team_editorial'],
            status='active'
        )

        # Active sessions
        active_sessions = EditorialSession.objects.filter(
            status='active'
        ).select_related('user', 'job')[:10]

        # Recent reports
        recent_reports = EditorialDailyReport.objects.all().select_related(
            'job', 'reported_by'
        )[:10]

        context = {
            'total_jobs': total_jobs,
            'active_jobs': active_jobs,
            'completed_jobs': completed_jobs,
            'overdue_jobs': overdue_jobs,
            'recent_jobs': recent_jobs,
            'team_members': team_members,
            'active_sessions': active_sessions,
            'recent_reports': recent_reports,
            'is_chief': True,
        }

    else:
        # Team Editorial view - personal data
        my_jobs = EditorialJob.objects.filter(
            Q(assigned_to=user) | Q(editorial_reports__reported_by=user)
        ).distinct()

        total_jobs = my_jobs.count()
        active_jobs = my_jobs.exclude(status='completed').count()

        # My reports
        my_reports = EditorialDailyReport.objects.filter(
            reported_by=user
        )
        total_reports = my_reports.count()

        # My total hours this month
        this_month_reports = my_reports.filter(
            work_date__year=date.today().year,
            work_date__month=date.today().month
        )
        total_hours = (this_month_reports.aggregate(
            total=Sum('duration_minutes')
        )['total'] or 0) / 60

        # My active session
        my_session = EditorialSession.objects.filter(
            user=user,
            status='active'
        ).first()

        # Available jobs to work on
        available_jobs = EditorialJob.objects.exclude(
            status='completed'
        ).order_by('-created_at')[:10]

        context = {
            'total_jobs': total_jobs,
            'active_jobs': active_jobs,
            'total_reports': total_reports,
            'total_hours': round(total_hours, 1),
            'my_session': my_session,
            'available_jobs': available_jobs,
            'recent_reports': my_reports[:10],
            'is_chief': False,
        }

    return render(request, 'editorial/dashboard.html', context)


# ============================================
# JOBS MANAGEMENT
# ============================================

@login_required
@editorial_access_required
def job_list(request):
    """List all jobs with filters"""
    jobs = EditorialJob.objects.all().select_related(
        'created_by', 'assigned_to'
    )

    # Filters
    status_filter = request.GET.get('status', '')
    priority_filter = request.GET.get('priority', '')
    search = request.GET.get('search', '')

    if status_filter:
        jobs = jobs.filter(status=status_filter)

    if priority_filter:
        jobs = jobs.filter(priority=priority_filter)

    if search:
        jobs = jobs.filter(
            Q(book_name__icontains=search) |
            Q(description__icontains=search)
        )

    # Pagination
    paginator = Paginator(jobs, 15)
    page = request.GET.get('page', 1)
    jobs_page = paginator.get_page(page)

    context = {
        'jobs': jobs_page,
        'status_filter': status_filter,
        'priority_filter': priority_filter,
        'search': search,
        'status_choices': EditorialJob.STATUS_CHOICES,
        'priority_choices': EditorialJob.PRIORITY_CHOICES,
    }

    return render(request, 'editorial/job_list.html', context)


@login_required
@chief_required
def job_create(request):
    """Create new job (Chief only)"""
    if request.method == 'POST':
        form = EditorialJobForm(request.POST)
        if form.is_valid():
            job = form.save(commit=False)
            job.created_by = request.user
            job.save()

            messages.success(
                request,
                f'Job "{job.book_name}" has been created successfully!'
            )
            return redirect('editorial:job_detail', pk=job.pk)
    else:
        form = EditorialJobForm()

    context = {
        'form': form,
        'title': 'Create New Job',
    }

    return render(request, 'editorial/job_form.html', context)


@login_required
@editorial_access_required
def job_detail(request, pk):
    """View job details"""
    job = get_object_or_404(
        EditorialJob.objects.select_related('created_by', 'assigned_to'),
        pk=pk
    )

    # Get all reports for this job
    reports = job.editorial_reports.all().select_related('reported_by')

    # Get all sessions for this job
    sessions = job.editorial_sessions.all().select_related('user')

    # Statistics
    stats = {
        'total_workers': reports.values('reported_by').distinct().count(),
        'total_reports': reports.count(),
        'total_duration': job.get_total_duration_display(),
        'avg_progress': job.get_total_progress(),
        'active_sessions': sessions.filter(status='active').count(),
    }

    context = {
        'job': job,
        'reports': reports[:10],  # Latest 10 reports
        'sessions': sessions[:10],  # Latest 10 sessions
        'stats': stats,
    }

    return render(request, 'editorial/job_detail.html', context)


@login_required
@chief_required
def job_update(request, pk):
    """Update job (Chief only)"""
    job = get_object_or_404(EditorialJob, pk=pk)

    if request.method == 'POST':
        form = EditorialJobUpdateForm(request.POST, instance=job)
        if form.is_valid():
            form.save()
            messages.success(
                request, f'Job "{job.book_name}" has been updated!')
            return redirect('editorial:job_detail', pk=job.pk)
    else:
        form = EditorialJobUpdateForm(instance=job)

    context = {
        'form': form,
        'job': job,
        'title': f'Update Job: {job.book_name}',
    }

    return render(request, 'editorial/job_form.html', context)


@login_required
@chief_required
def job_change_status(request, pk):
    """Change job status (Chief only)"""
    job = get_object_or_404(EditorialJob, pk=pk)

    if request.method == 'POST':
        new_status = request.POST.get('status')

        if not new_status:
            messages.error(request, 'Please select a status.')
            return redirect('editorial:job_detail', pk=pk)

        success, message = job.change_status(new_status, request.user)

        if success:
            messages.success(request, message)
        else:
            messages.error(request, message)

        return redirect('editorial:job_detail', pk=pk)

    # Show available status options
    current_status = job.status
    available_statuses = []

    transitions = {
        'planning': ['in_progress'],
        'in_progress': ['review', 'completed'],
        'review': ['in_progress', 'completed'],
        'completed': ['in_progress', 'review'],
    }

    available = transitions.get(current_status, [])

    for status_value, status_label in EditorialJob.STATUS_CHOICES:
        if status_value in available:
            available_statuses.append((status_value, status_label))

    context = {
        'job': job,
        'available_statuses': available_statuses,
    }

    return render(request, 'editorial/job_change_status.html', context)


@login_required
@chief_required
def job_delete(request, pk):
    """Delete job (Chief only)"""
    job = get_object_or_404(EditorialJob, pk=pk)

    if request.method == 'POST':
        job_name = job.book_name
        job.delete()
        messages.success(request, f'Job "{job_name}" has been deleted.')
        return redirect('editorial:job_list')

    context = {
        'job': job,
    }

    return render(request, 'editorial/job_confirm_delete.html', context)


# ============================================
# DAILY REPORTS
# ============================================

@login_required
@editorial_access_required
def report_list(request):
    """List all daily reports"""
    user = request.user

    # Base queryset
    if user.role in ['chief_editorial', 'manager', 'superadmin'] or user.is_superuser:
        reports = EditorialDailyReport.objects.all()
    else:
        reports = EditorialDailyReport.objects.filter(reported_by=user)

    reports = reports.select_related('job', 'reported_by')

    # Filters
    job_filter = request.GET.get('job', '')
    activity_filter = request.GET.get('activity', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')

    if job_filter:
        reports = reports.filter(job_id=job_filter)

    if activity_filter:
        reports = reports.filter(activity_type=activity_filter)

    if date_from:
        reports = reports.filter(work_date__gte=date_from)

    if date_to:
        reports = reports.filter(work_date__lte=date_to)

    # Pagination
    paginator = Paginator(reports, 20)
    page = request.GET.get('page', 1)
    reports_page = paginator.get_page(page)

    # Get jobs for filter dropdown
    jobs = EditorialJob.objects.all().order_by('-created_at')

    context = {
        'reports': reports_page,
        'jobs': jobs,
        'activity_choices': EditorialDailyReport.ACTIVITY_CHOICES,
        'job_filter': job_filter,
        'activity_filter': activity_filter,
        'date_from': date_from,
        'date_to': date_to,
    }

    return render(request, 'editorial/report_list.html', context)


@login_required
@editorial_access_required
def report_create(request):
    """Create daily report"""
    if request.method == 'POST':
        form = EditorialDailyReportForm(request.POST, request.FILES)
        if form.is_valid():
            report = form.save(commit=False)
            report.reported_by = request.user
            report.save()

            messages.success(
                request,
                f'Daily report for "{report.job.book_name}" has been submitted!'
            )
            return redirect('editorial:report_list')
    else:
        form = EditorialDailyReportForm()

    context = {
        'form': form,
        'title': 'Create Daily Report',
    }

    return render(request, 'editorial/report_form.html', context)


@login_required
@editorial_access_required
def report_detail(request, pk):
    """View report detail"""
    report = get_object_or_404(
        EditorialDailyReport.objects.select_related('job', 'reported_by'),
        pk=pk
    )

    # Check permission
    user = request.user
    can_edit = (
        user == report.reported_by or
        user.role in ['chief_editorial', 'manager', 'superadmin'] or
        user.is_superuser
    )

    context = {
        'report': report,
        'can_edit': can_edit,
    }

    return render(request, 'editorial/report_detail.html', context)


@login_required
@editorial_access_required
def report_update(request, pk):
    """Update daily report"""
    report = get_object_or_404(EditorialDailyReport, pk=pk)

    # Check permission
    user = request.user
    if (user != report.reported_by and
        user.role not in ['chief_editorial', 'manager', 'superadmin'] and
            not user.is_superuser):
        messages.error(request, 'You can only edit your own reports.')
        return redirect('editorial:report_list')

    if request.method == 'POST':
        form = EditorialDailyReportForm(
            request.POST, request.FILES, instance=report)
        if form.is_valid():
            form.save()
            messages.success(request, 'Report has been updated!')
            return redirect('editorial:report_detail', pk=report.pk)
    else:
        form = EditorialDailyReportForm(instance=report)

    context = {
        'form': form,
        'report': report,
        'title': f'Update Report',
    }

    return render(request, 'editorial/report_form.html', context)


@login_required
@editorial_access_required
def report_delete(request, pk):
    """Delete daily report"""
    report = get_object_or_404(EditorialDailyReport, pk=pk)

    # Check permission
    user = request.user
    if (user != report.reported_by and
        user.role not in ['chief_editorial', 'manager', 'superadmin'] and
            not user.is_superuser):
        messages.error(request, 'You can only delete your own reports.')
        return redirect('editorial:report_list')

    if request.method == 'POST':
        job_name = report.job.book_name
        report.delete()
        messages.success(request, f'Report for "{job_name}" has been deleted.')
        return redirect('editorial:report_list')

    context = {
        'report': report,
    }

    return render(request, 'editorial/report_confirm_delete.html', context)


# ============================================
# SESSION MANAGEMENT
# ============================================

@login_required
@editorial_access_required
def session_start(request):
    """Start a new work session"""
    # Check if user already has an active session
    existing_session = EditorialSession.objects.filter(
        user=request.user,
        status='active'
    ).first()

    if existing_session:
        messages.warning(
            request,
            'You already have an active session. Please end it first.'
        )
        return redirect('editorial:session_my_current')

    if request.method == 'POST':
        form = EditorialSessionStartForm(request.POST)  # ← CHANGE THIS
        if form.is_valid():
            session = form.save(commit=False)
            session.user = request.user
            session.status = 'active'  # ← SET DEFAULT STATUS
            session.save()

            messages.success(request, 'Work session started!')
            return redirect('editorial:session_my_current')
    else:
        form = EditorialSessionStartForm()  # ← CHANGE THIS

    context = {
        'form': form,
        'title': 'Start Work Session',
    }

    return render(request, 'editorial/session_form.html', context)


@login_required
@editorial_access_required
def session_my_current(request):
    """View and manage current session"""
    session = EditorialSession.objects.filter(
        user=request.user,
        status='active'
    ).select_related('job').first()

    if not session:
        messages.info(request, 'You do not have an active session.')
        return redirect('editorial:session_start')

    # Handle quick update
    if request.method == 'POST':
        form = QuickSessionUpdateForm(request.POST)
        if form.is_valid():
            session.current_activity = form.cleaned_data['current_activity']
            session.save()
            messages.success(request, 'Session updated!')
            return redirect('editorial:session_my_current')
    else:
        form = QuickSessionUpdateForm(
            initial={'current_activity': session.current_activity}
        )

    context = {
        'session': session,
        'form': form,
    }

    return render(request, 'editorial/session_current.html', context)


@login_required
@editorial_access_required
def session_end(request, pk):
    """End a work session"""
    session = get_object_or_404(EditorialSession, pk=pk)

    # Check permission
    if session.user != request.user and request.user.role not in ['chief_editorial', 'manager', 'superadmin']:
        messages.error(request, 'You can only end your own session.')
        return redirect('editorial:dashboard')

    if request.method == 'POST':
        session.end_session()
        messages.success(request, 'Session ended successfully!')
        return redirect('editorial:dashboard')

    context = {
        'session': session,
    }

    return render(request, 'editorial/session_confirm_end.html', context)


@login_required
@editorial_access_required
def session_update(request, pk):
    """Update session details"""
    session = get_object_or_404(EditorialSession, pk=pk)

    # Check permission
    if session.user != request.user and request.user.role not in ['chief_editorial', 'manager', 'superadmin']:
        messages.error(request, 'You can only update your own session.')
        return redirect('editorial:dashboard')

    if request.method == 'POST':
        form = EditorialSessionForm(request.POST, instance=session)
        if form.is_valid():
            form.save()
            messages.success(request, 'Session updated!')
            return redirect('editorial:session_my_current')
    else:
        form = EditorialSessionForm(instance=session)

    context = {
        'form': form,
        'session': session,
        'title': 'Update Session',
    }

    return render(request, 'editorial/session_form.html', context)


@login_required
@editorial_access_required
def session_list(request):
    """View session history"""
    user = request.user

    # Base queryset
    if user.role in ['chief_editorial', 'manager', 'superadmin'] or user.is_superuser:
        sessions = EditorialSession.objects.all()
    else:
        sessions = EditorialSession.objects.filter(user=user)

    sessions = sessions.select_related('user', 'job')

    # Filters
    status_filter = request.GET.get('status', '')
    user_filter = request.GET.get('user', '')

    if status_filter:
        sessions = sessions.filter(status=status_filter)

    if user_filter:
        sessions = sessions.filter(user_id=user_filter)

    # Pagination
    paginator = Paginator(sessions, 20)
    page = request.GET.get('page', 1)
    sessions_page = paginator.get_page(page)

    # Get users for filter (if chief/manager)
    users = None
    if user.role in ['chief_editorial', 'manager', 'superadmin'] or user.is_superuser:
        users = CustomUser.objects.filter(
            role__in=['chief_editorial', 'team_editorial'],
            status='active'
        ).order_by('full_name')

    context = {
        'sessions': sessions_page,
        'users': users,
        'status_choices': EditorialSession.STATUS_CHOICES,
        'status_filter': status_filter,
        'user_filter': user_filter,
    }

    return render(request, 'editorial/session_list.html', context)


# ============================================
# TEAM MONITORING (Chief & Manager only)
# ============================================

@login_required
@chief_required
def team_monitoring(request):
    """Monitor team activity in real-time"""
    # Get all active sessions
    active_sessions = EditorialSession.objects.filter(
        status='active'
    ).select_related('user', 'job').order_by('-last_updated')

    # Get team members
    team_members = CustomUser.objects.filter(
        role__in=['chief_editorial', 'team_editorial'],
        status='active'
    ).order_by('full_name')

    # Get today's reports
    today_reports = EditorialDailyReport.objects.filter(
        work_date=date.today()
    ).select_related('job', 'reported_by')

    # Team statistics
    team_stats = []
    for member in team_members:
        # Get member's reports this month
        month_reports = EditorialDailyReport.objects.filter(
            reported_by=member,
            work_date__year=date.today().year,
            work_date__month=date.today().month
        )

        total_hours = (month_reports.aggregate(
            total=Sum('duration_minutes')
        )['total'] or 0) / 60

        # Active session
        active_session = active_sessions.filter(user=member).first()

        team_stats.append({
            'member': member,
            'total_hours': round(total_hours, 1),
            'reports_count': month_reports.count(),
            'active_session': active_session,
        })

    context = {
        'active_sessions': active_sessions,
        'team_stats': team_stats,
        'today_reports': today_reports,
    }

    return render(request, 'editorial/team_monitoring.html', context)


@login_required
@chief_required
def team_member_detail(request, user_id):
    """View detailed stats for a team member"""
    member = get_object_or_404(
        CustomUser.objects.filter(
            role__in=['chief_editorial', 'team_editorial'],
            status='active'
        ),
        id=user_id
    )

    # Get member's reports
    reports = EditorialDailyReport.objects.filter(
        reported_by=member
    ).select_related('job').order_by('-work_date')

    # Get member's sessions
    sessions = EditorialSession.objects.filter(
        user=member
    ).select_related('job').order_by('-started_at')[:20]

    # Statistics
    # This month
    this_month_reports = reports.filter(
        work_date__year=date.today().year,
        work_date__month=date.today().month
    )
    this_month_hours = (this_month_reports.aggregate(
        total=Sum('duration_minutes')
    )['total'] or 0) / 60

    # All time
    total_reports = reports.count()
    total_hours = (reports.aggregate(
        total=Sum('duration_minutes')
    )['total'] or 0) / 60

    # Active jobs
    active_jobs = EditorialJob.objects.filter(
        Q(assigned_to=member) | Q(editorial_reports__reported_by=member)
    ).distinct().exclude(status='completed')

    stats = {
        'this_month_hours': round(this_month_hours, 1),
        'this_month_reports': this_month_reports.count(),
        'total_reports': total_reports,
        'total_hours': round(total_hours, 1),
        'active_jobs': active_jobs.count(),
    }

    # Pagination for reports
    paginator = Paginator(reports, 15)
    page = request.GET.get('page', 1)
    reports_page = paginator.get_page(page)

    context = {
        'member': member,
        'stats': stats,
        'reports': reports_page,
        'sessions': sessions,
        'active_jobs': active_jobs,
    }

    return render(request, 'editorial/team_member_detail.html', context)


# ============================================
# EXPORT TO EXCEL
# ============================================

@login_required
@chief_required
def export_reports_excel(request):
    """Export daily reports to Excel"""
    # Get filters from query params
    job_id = request.GET.get('job', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    user_id = request.GET.get('user', '')

    # Build queryset
    reports = EditorialDailyReport.objects.all().select_related(
        'job', 'reported_by'
    ).order_by('work_date', 'job__book_name')

    if job_id:
        reports = reports.filter(job_id=job_id)

    if date_from:
        reports = reports.filter(work_date__gte=date_from)

    if date_to:
        reports = reports.filter(work_date__lte=date_to)

    if user_id:
        reports = reports.filter(reported_by_id=user_id)

    # Create workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Daily Reports"

    # Styling
    header_fill = PatternFill(start_color="0ea5a4",
                              end_color="0ea5a4", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF", size=11)
    border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )

    # Headers
    headers = [
        'Date',
        'Book Name',
        'Reported By',
        'Activity Type',
        'Start Time',
        'End Time',
        'Duration (Minutes)',
        'Duration (Hours)',
        'Progress (%)',
        'Description',
    ]

    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = border

    # Data rows
    row = 2
    total_minutes = 0

    for report in reports:
        ws.cell(row=row, column=1, value=report.work_date.strftime(
            '%Y-%m-%d')).border = border
        ws.cell(row=row, column=2, value=report.job.book_name).border = border
        ws.cell(row=row, column=3,
                value=report.reported_by.full_name).border = border
        ws.cell(row=row, column=4,
                value=report.get_activity_type_display()).border = border
        ws.cell(row=row, column=5, value=report.start_time.strftime(
            '%H:%M')).border = border
        ws.cell(row=row, column=6, value=report.end_time.strftime(
            '%H:%M')).border = border
        ws.cell(row=row, column=7, value=report.duration_minutes).border = border
        ws.cell(row=row, column=8, value=round(
            report.duration_minutes / 60, 2)).border = border
        ws.cell(row=row, column=9,
                value=report.progress_percentage).border = border
        ws.cell(row=row, column=10, value=report.description or '').border = border

        total_minutes += report.duration_minutes
        row += 1

    # Summary row
    row += 1
    ws.cell(row=row, column=1, value="TOTAL").font = Font(bold=True)
    ws.cell(row=row, column=7, value=total_minutes).font = Font(bold=True)
    ws.cell(row=row, column=8, value=round(
        total_minutes / 60, 2)).font = Font(bold=True)

    # Adjust column widths
    ws.column_dimensions['A'].width = 12
    ws.column_dimensions['B'].width = 30
    ws.column_dimensions['C'].width = 20
    ws.column_dimensions['D'].width = 18
    ws.column_dimensions['E'].width = 12
    ws.column_dimensions['F'].width = 12
    ws.column_dimensions['G'].width = 18
    ws.column_dimensions['H'].width = 18
    ws.column_dimensions['I'].width = 12
    ws.column_dimensions['J'].width = 40

    # Create response
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )

    filename = f'Editorial_Reports_{date.today().strftime("%Y%m%d")}.xlsx'
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    wb.save(response)
    return response


@login_required
@chief_required
def export_jobs_excel(request):
    """Export jobs to Excel"""
    jobs = EditorialJob.objects.all().select_related(
        'created_by', 'assigned_to'
    ).order_by('-created_at')

    # Create workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Jobs"

    # Styling
    header_fill = PatternFill(start_color="0ea5a4",
                              end_color="0ea5a4", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF", size=11)
    border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )

    # Headers
    headers = [
        'Book Name',
        'Total Pages',
        'Deadline',
        'Status',
        'Priority',
        'Created By',
        'Assigned To',
        'Total Workers',
        'Total Reports',
        'Total Duration (Hours)',
        'Average Progress (%)',
        'Created At',
    ]

    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = border

    # Data rows
    row = 2
    for job in jobs:
        ws.cell(row=row, column=1, value=job.book_name).border = border
        ws.cell(row=row, column=2, value=job.total_pages).border = border
        ws.cell(row=row, column=3, value=job.deadline.strftime(
            '%Y-%m-%d')).border = border
        ws.cell(row=row, column=4, value=job.get_status_display()).border = border
        ws.cell(row=row, column=5,
                value=job.get_priority_display()).border = border
        ws.cell(row=row, column=6,
                value=job.created_by.full_name if job.created_by else '').border = border
        ws.cell(row=row, column=7,
                value=job.assigned_to.full_name if job.assigned_to else 'Unassigned').border = border
        ws.cell(row=row, column=8, value=job.get_workers_count()).border = border
        ws.cell(row=row, column=9, value=job.get_reports_count()).border = border
        ws.cell(row=row, column=10, value=round(
            job.get_total_duration_minutes() / 60, 2)).border = border
        ws.cell(row=row, column=11, value=job.get_total_progress()).border = border
        ws.cell(row=row, column=12, value=job.created_at.strftime(
            '%Y-%m-%d %H:%M')).border = border

        row += 1

    # Adjust column widths
    for col in ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L']:
        ws.column_dimensions[col].width = 18
    ws.column_dimensions['A'].width = 30

    # Create response
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )

    filename = f'Editorial_Jobs_{date.today().strftime("%Y%m%d")}.xlsx'
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    wb.save(response)
    return response
