# apps/editorial/models.py
from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator
from apps.accounts.models import CustomUser


class EditorialJob(models.Model):
    """
    Model untuk Job/Buku yang dikerjakan tim editorial
    Dibuat oleh Chief Editorial
    """
    STATUS_CHOICES = [
        ('planning', 'Planning'),
        ('in_progress', 'In Progress'),
        ('review', 'Review'),
        ('completed', 'Completed'),
    ]

    PRIORITY_CHOICES = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
        ('urgent', 'Urgent'),
    ]

    # Basic Info
    book_name = models.CharField(
        max_length=255,
        unique=True,
        verbose_name='Book Name',
        help_text='Nama buku/item yang akan dikerjakan (harus unique)'
    )
    total_pages = models.PositiveIntegerField(
        verbose_name='Total Pages',
        help_text='Jumlah halaman buku'
    )
    deadline = models.DateField(
        verbose_name='Deadline',
        help_text='Target tanggal selesai'
    )
    description = models.TextField(
        blank=True,
        null=True,
        verbose_name='Description/Notes',
        help_text='Catatan atau deskripsi tambahan tentang job ini'
    )

    # Status & Priority
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='planning',
        verbose_name='Status'
    )
    priority = models.CharField(
        max_length=20,
        choices=PRIORITY_CHOICES,
        default='medium',
        verbose_name='Priority'
    )

    # Assignment
    created_by = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True,
        related_name='editorial_jobs_created',
        verbose_name='Created By',
        help_text='Chief Editorial yang membuat job ini'
    )
    assigned_to = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='editorial_jobs_assigned',
        verbose_name='Assigned To',
        help_text='Team member yang di-assign (optional, tidak membatasi yang lain)'
    )

    # Timestamps
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'editorial_jobs'
        verbose_name = 'Editorial Job'
        verbose_name_plural = 'Editorial Jobs'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', '-created_at']),
            models.Index(fields=['deadline']),
            models.Index(fields=['assigned_to', 'status']),
        ]

    def __str__(self):
        return f"{self.book_name} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        # Auto set completed_at when status changes to completed
        if self.status == 'completed' and not self.completed_at:
            self.completed_at = timezone.now()
        elif self.status != 'completed':
            self.completed_at = None
        super().save(*args, **kwargs)

    # ========================================
    # PROGRESS & STATISTICS
    # ========================================

    def get_total_progress(self):
        """Calculate average progress from all daily reports"""
        reports = self.editorial_reports.all()
        if not reports.exists():
            return 0

        total = sum(report.progress_percentage for report in reports)
        return round(total / reports.count(), 1)

    def get_total_duration_minutes(self):
        """Get total duration from all daily reports in minutes"""
        from django.db.models import Sum
        total = self.editorial_reports.aggregate(
            total=Sum('duration_minutes')
        )['total']
        return total or 0

    def get_total_duration_display(self):
        """Get total duration in human readable format"""
        minutes = self.get_total_duration_minutes()
        hours = minutes // 60
        mins = minutes % 60
        return f"{hours}h {mins}m" if hours > 0 else f"{mins}m"

    def get_workers_count(self):
        """Get count of unique workers who reported on this job"""
        return self.editorial_reports.values('reported_by').distinct().count()

    def get_reports_count(self):
        """Get total number of daily reports"""
        return self.editorial_reports.count()

    def get_days_until_deadline(self):
        """Get days remaining until deadline (negative if overdue)"""
        from datetime import date
        delta = self.deadline - date.today()
        return delta.days

    def is_overdue(self):
        """Check if job is past deadline and not completed"""
        from datetime import date
        return self.deadline < date.today() and self.status != 'completed'

    def get_deadline_status(self):
        """Get deadline status label"""
        days = self.get_days_until_deadline()
        if self.status == 'completed':
            return 'completed'
        elif days < 0:
            return 'overdue'
        elif days <= 3:
            return 'urgent'
        elif days <= 7:
            return 'approaching'
        else:
            return 'normal'

    def auto_update_status(self):
        """Auto update status based on activity"""
        # Only auto-update if currently in 'planning'
        if self.status == 'planning':
            # Check if there are any reports or sessions
            has_activity = (
                self.editorial_reports.exists() or
                self.editorial_sessions.exists()
            )

            if has_activity:
                self.status = 'in_progress'
                self.save(update_fields=['status', 'updated_at'])
                return True

        return False

    def can_change_status_to(self, new_status, user):
        """Check if status can be changed to new_status"""
        # Only Chief, Manager, Superadmin can change status
        if user.role not in ['chief_editorial', 'manager', 'superadmin'] and not user.is_superuser:
            return False, "Only Chief Editorial can change job status"

        current = self.status

        # Define allowed transitions
        allowed_transitions = {
            'planning': ['in_progress'],
            'in_progress': ['review', 'completed'],
            'review': ['in_progress', 'completed'],
            'completed': ['in_progress', 'review'],  # Allow reopening
        }

        if new_status not in allowed_transitions.get(current, []):
            return False, f"Cannot change from {current} to {new_status}"

        return True, ""

    def change_status(self, new_status, user):
        """Change job status with validation"""
        can_change, message = self.can_change_status_to(new_status, user)

        if not can_change:
            return False, message

        old_status = self.status
        self.status = new_status

        # Set completed_at if status becomes completed
        if new_status == 'completed' and not self.completed_at:
            self.completed_at = timezone.now()
        elif new_status != 'completed':
            self.completed_at = None

        self.save()

        return True, f"Status changed from {old_status} to {new_status}"


class EditorialDailyReport(models.Model):
    """
    Model untuk Laporan Harian Editorial
    Dibuat oleh Team Editorial (termasuk Chief)
    """
    ACTIVITY_CHOICES = [
        ('editing', 'Editing'),
        ('proofreading', 'Proofreading'),
        ('layout', 'Layout Design'),
        ('illustration', 'Illustration'),
        ('content_writing', 'Content Writing'),
        ('fact_checking', 'Fact Checking'),
        ('indexing', 'Indexing'),
        ('other', 'Other'),
    ]

    # Relation
    job = models.ForeignKey(
        EditorialJob,
        on_delete=models.CASCADE,
        related_name='editorial_reports',
        verbose_name='Job'
    )
    reported_by = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE,
        related_name='editorial_reports',
        verbose_name='Reported By'
    )

    # Work Details
    work_date = models.DateField(
        default=timezone.now,
        verbose_name='Work Date'
    )
    activity_type = models.CharField(
        max_length=50,
        choices=ACTIVITY_CHOICES,
        verbose_name='Activity Type'
    )

    # Duration (calculated from start_time and end_time)
    start_time = models.TimeField(
        verbose_name='Start Time',
        help_text='Jam mulai kerja'
    )
    end_time = models.TimeField(
        verbose_name='End Time',
        help_text='Jam selesai kerja'
    )
    duration_minutes = models.PositiveIntegerField(
        default=0,
        verbose_name='Duration (Minutes)',
        help_text='Durasi kerja dalam menit (auto-calculated)'
    )

    # Progress
    progress_percentage = models.PositiveIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        default=0,
        verbose_name='Progress (%)',
        help_text='Persentase kemajuan pekerjaan (0-100)'
    )

    # Optional Fields
    description = models.TextField(
        blank=True,
        null=True,
        verbose_name='Description',
        help_text='Catatan atau deskripsi pekerjaan hari ini (optional)'
    )
    attachment = models.FileField(
        upload_to='editorial/reports/%Y/%m/',
        blank=True,
        null=True,
        verbose_name='Attachment',
        help_text='File hasil kerja (optional, max 10MB)'
    )

    # Timestamps
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'editorial_daily_reports'
        verbose_name = 'Editorial Daily Report'
        verbose_name_plural = 'Editorial Daily Reports'
        ordering = ['-work_date', '-created_at']
        indexes = [
            models.Index(fields=['job', '-work_date']),
            models.Index(fields=['reported_by', '-work_date']),
            models.Index(fields=['work_date']),
        ]
        unique_together = [
            ['job', 'reported_by', 'work_date', 'activity_type']]

    def __str__(self):
        return f"{self.job.book_name} - {self.reported_by.full_name} ({self.work_date})"

    def save(self, *args, **kwargs):
        # Calculate duration in minutes
        if self.start_time and self.end_time:
            from datetime import datetime, timedelta

            start = datetime.combine(datetime.today(), self.start_time)
            end = datetime.combine(datetime.today(), self.end_time)

            # Handle overnight work (end_time < start_time)
            if end < start:
                end += timedelta(days=1)

            duration = (end - start).total_seconds() / 60
            self.duration_minutes = int(duration)

        super().save(*args, **kwargs)

        # ✅ AUTO UPDATE JOB STATUS TO IN_PROGRESS
        if self.job and self.job.status == 'planning':
            self.job.auto_update_status()

    # ========================================
    # DISPLAY METHODS
    # ========================================

    def get_duration_display(self):
        """Get duration in human readable format"""
        hours = self.duration_minutes // 60
        mins = self.duration_minutes % 60
        return f"{hours}h {mins}m" if hours > 0 else f"{mins}m"

    def get_time_range_display(self):
        """Get time range display"""
        return f"{self.start_time.strftime('%H:%M')} - {self.end_time.strftime('%H:%M')}"

    def has_attachment(self):
        """Check if report has attachment"""
        return bool(self.attachment)

    def get_attachment_filename(self):
        """Get attachment filename"""
        if self.attachment:
            import os
            return os.path.basename(self.attachment.name)
        return None

    def get_attachment_size(self):
        """Get attachment size in human readable format"""
        if not self.attachment:
            return None

        size = self.attachment.size
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} TB"


class EditorialSession(models.Model):
    """
    Model untuk Session Tracking - Real-time status update
    Untuk monitoring apa yang sedang dikerjakan team
    """
    STATUS_CHOICES = [
        ('active', 'Active'),
        ('break', 'Break'),
        ('completed', 'Completed'),
    ]

    # Relation
    user = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE,
        related_name='editorial_sessions',
        verbose_name='User'
    )
    job = models.ForeignKey(
        EditorialJob,
        on_delete=models.CASCADE,
        related_name='editorial_sessions',
        verbose_name='Job',
        null=True,
        blank=True
    )

    # Session Info
    current_activity = models.CharField(
        max_length=255,
        verbose_name='Current Activity',
        help_text='Apa yang sedang dikerjakan saat ini'
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='active',
        verbose_name='Status'
    )

    # Timestamps
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'editorial_sessions'
        verbose_name = 'Editorial Session'
        verbose_name_plural = 'Editorial Sessions'
        ordering = ['-started_at']
        indexes = [
            models.Index(fields=['user', '-started_at']),
            models.Index(fields=['status', '-started_at']),
            models.Index(fields=['job', 'status']),
        ]

    def __str__(self):
        return f"{self.user.full_name} - {self.current_activity} ({self.get_status_display()})"

    def get_duration_minutes(self):
        """Get session duration in minutes"""
        if self.status == 'completed' and self.ended_at:
            delta = self.ended_at - self.started_at
        else:
            delta = timezone.now() - self.started_at

        return int(delta.total_seconds() / 60)

    def get_duration_display(self):
        """Get duration in human readable format"""
        minutes = self.get_duration_minutes()
        hours = minutes // 60
        mins = minutes % 60

        if hours > 0:
            return f"{hours}h {mins}m"
        else:
            return f"{mins}m"

    def is_active(self):
        """Check if session is currently active"""
        return self.status == 'active'

    def end_session(self):
        """End the current session"""
        self.status = 'completed'
        self.ended_at = timezone.now()
        self.save()

    @classmethod
    def get_active_sessions(cls):
        """Get all currently active sessions"""
        return cls.objects.filter(status='active').select_related('user', 'job')

    @classmethod
    def get_user_active_session(cls, user):
        """Get user's current active session"""
        return cls.objects.filter(user=user, status='active').first()
