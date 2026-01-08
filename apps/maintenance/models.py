"""
apps/maintenance/models.py
MAINTENANCE MODULE MODELS
Comprehensive maintenance tracking with analytics support
"""

from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils import timezone
from django.db.models import Sum, Avg, Count, Q, F
from django.db.models.functions import TruncDate
from decimal import Decimal
from datetime import timedelta, datetime

from apps.admin_produksi.models import Machine
from apps.operators.models import SavedReport
from apps.accounts.models import CustomUser


class MaintenanceType(models.Model):
    """
    Master data untuk tipe maintenance (Preventive, Corrective, Breakdown, etc)
    """

    TYPE_CATEGORY_CHOICES = [
        ('preventive', 'Preventive Maintenance'),
        ('corrective', 'Corrective Maintenance'),
        ('breakdown', 'Breakdown Maintenance'),
        ('inspection', 'Inspection'),
        ('calibration', 'Calibration'),
    ]

    name = models.CharField(max_length=100, unique=True)
    category = models.CharField(max_length=20, choices=TYPE_CATEGORY_CHOICES)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'maintenance_types'
        verbose_name = 'Maintenance Type'
        verbose_name_plural = 'Maintenance Types'
        ordering = ['category', 'name']

    def __str__(self):
        return f"{self.name} ({self.get_category_display()})"


class MaintenanceLog(models.Model):
    """
    Log semua maintenance activities
    Digunakan untuk tracking history dan analytics
    """

    STATUS_CHOICES = [
        ('scheduled', 'Scheduled'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    PRIORITY_CHOICES = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
        ('critical', 'Critical'),
    ]

    # Basic Info
    machine = models.ForeignKey(
        Machine,
        on_delete=models.CASCADE,
        related_name='maintenance_logs'
    )
    maintenance_type = models.ForeignKey(
        MaintenanceType,
        on_delete=models.PROTECT,
        related_name='logs'
    )

    # Scheduling
    scheduled_date = models.DateTimeField()
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    # Status & Priority
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='scheduled')
    priority = models.CharField(
        max_length=20, choices=PRIORITY_CHOICES, default='medium')

    # Details
    problem_description = models.TextField(
        help_text='Deskripsi masalah atau alasan maintenance'
    )
    action_taken = models.TextField(
        blank=True,
        help_text='Tindakan yang dilakukan'
    )
    technician_notes = models.TextField(
        blank=True,
        help_text='Catatan teknisi'
    )

    # Time Tracking
    downtime_minutes = models.IntegerField(
        default=0,
        validators=[MinValueValidator(0)],
        help_text='Durasi downtime mesin dalam menit'
    )

    # Cost Tracking
    labor_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)]
    )
    parts_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)]
    )
    other_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)]
    )

    # Personnel
    performed_by = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='maintenance_performed'
    )
    approved_by = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='maintenance_approved'
    )

    # Photos (optional)
    before_photo = models.ImageField(
        upload_to='maintenance/photos/before/%Y/%m/',
        null=True,
        blank=True
    )
    after_photo = models.ImageField(
        upload_to='maintenance/photos/after/%Y/%m/',
        null=True,
        blank=True
    )

    # Metadata
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'maintenance_logs'
        verbose_name = 'Maintenance Log'
        verbose_name_plural = 'Maintenance Logs'
        ordering = ['-scheduled_date']
        indexes = [
            models.Index(fields=['machine', '-scheduled_date']),
            models.Index(fields=['status', 'priority']),
            models.Index(fields=['maintenance_type']),
            models.Index(fields=['-created_at']),
        ]

    def __str__(self):
        return f"{self.machine.machine_name} - {self.maintenance_type.name} ({self.scheduled_date.date()})"

    def get_total_cost(self):
        """Calculate total maintenance cost"""
        return self.labor_cost + self.parts_cost + self.other_cost

    def get_duration_display(self):
        """Get human readable duration"""
        if not self.started_at or not self.completed_at:
            return "-"

        delta = self.completed_at - self.started_at
        hours = delta.total_seconds() / 3600

        if hours < 1:
            return f"{int(delta.total_seconds() / 60)}m"
        return f"{hours:.1f}h"

    def is_overdue(self):
        """Check if maintenance is overdue"""
        if self.status in ['completed', 'cancelled']:
            return False
        return timezone.now() > self.scheduled_date

    def mark_in_progress(self, user):
        """Start maintenance"""
        self.status = 'in_progress'
        self.started_at = timezone.now()
        self.performed_by = user
        self.save()

    def mark_completed(self, downtime_minutes=0):
        """Complete maintenance"""
        self.status = 'completed'
        self.completed_at = timezone.now()
        self.downtime_minutes = downtime_minutes
        self.save()

        # Set machine back to ACTIVE if it was in MAINTENANCE
        if self.machine.status == 'MAINTENANCE':
            self.machine.status = 'INACTIVE'
            self.machine.save()


class MaintenanceSchedule(models.Model):
    """
    Dynamic maintenance schedule per machine
    Auto-reminder based on operating hours or time interval
    """

    SCHEDULE_TYPE_CHOICES = [
        ('hours', 'Based on Operating Hours'),
        ('days', 'Based on Days Interval'),
        ('weeks', 'Based on Weeks Interval'),
        ('months', 'Based on Months Interval'),
    ]

    STATUS_CHOICES = [
        ('active', 'Active'),
        ('inactive', 'Inactive'),
        ('completed', 'Completed'),
    ]

    # Basic Info
    machine = models.ForeignKey(
        Machine,
        on_delete=models.CASCADE,
        related_name='maintenance_schedules'
    )
    maintenance_type = models.ForeignKey(
        MaintenanceType,
        on_delete=models.PROTECT,
        related_name='schedules'
    )

    title = models.CharField(
        max_length=200,
        help_text='Contoh: Ganti Oli Mesin, Cleaning Recovery Roll'
    )
    description = models.TextField(blank=True)

    # Schedule Settings
    schedule_type = models.CharField(
        max_length=20,
        choices=SCHEDULE_TYPE_CHOICES,
        default='hours'
    )
    interval_value = models.IntegerField(
        validators=[MinValueValidator(1)],
        help_text='Contoh: 100 (jam), 7 (hari), 2 (minggu), 1 (bulan)'
    )

    # Tracking
    last_maintenance_date = models.DateTimeField(
        null=True,
        blank=True,
        help_text='Terakhir kali maintenance dilakukan'
    )
    last_operating_hours = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text='Total operating hours saat maintenance terakhir'
    )
    next_due_date = models.DateTimeField(
        null=True,
        blank=True,
        help_text='Estimasi tanggal maintenance berikutnya'
    )

    # Status
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='active'
    )
    is_overdue = models.BooleanField(default=False)

    # Metadata
    created_by = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True,
        related_name='schedules_created'
    )
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'maintenance_schedules'
        verbose_name = 'Maintenance Schedule'
        verbose_name_plural = 'Maintenance Schedules'
        ordering = ['machine', 'next_due_date']
        indexes = [
            models.Index(fields=['machine', 'status']),
            models.Index(fields=['is_overdue']),
            models.Index(fields=['next_due_date']),
        ]

    def __str__(self):
        return f"{self.machine.machine_name} - {self.title}"

    def calculate_next_due_date(self):
        """Calculate next maintenance due date"""
        if not self.last_maintenance_date:
            self.last_maintenance_date = timezone.now()

        if self.schedule_type == 'days':
            self.next_due_date = self.last_maintenance_date + \
                timedelta(days=self.interval_value)
        elif self.schedule_type == 'weeks':
            self.next_due_date = self.last_maintenance_date + \
                timedelta(weeks=self.interval_value)
        elif self.schedule_type == 'months':
            # Approximate: 30 days per month
            self.next_due_date = self.last_maintenance_date + \
                timedelta(days=self.interval_value * 30)
        elif self.schedule_type == 'hours':
            # For hours-based, we can't auto-calculate without current operating hours
            # Will be calculated in update_overdue_status()
            pass

        # ✅ PERBAIKAN: Gunakan update_fields untuk menghindari trigger signal
        self.save(update_fields=['last_maintenance_date', 'next_due_date'])

    def update_overdue_status(self):
        """Check and update overdue status"""
        if self.status != 'active':
            return

        if self.schedule_type == 'hours':
            # Get current total operating hours for this machine
            current_hours = self.machine.get_total_operating_hours()
            hours_since_last = current_hours - self.last_operating_hours

            if hours_since_last >= self.interval_value:
                self.is_overdue = True
            else:
                self.is_overdue = False  # Reset jika belum overdue
        else:
            # Time-based schedules
            if self.next_due_date and timezone.now() > self.next_due_date:
                self.is_overdue = True
            else:
                self.is_overdue = False  # Reset jika belum overdue

        # ✅ PERBAIKAN: Gunakan update_fields untuk menghindari trigger signal
        self.save(update_fields=['is_overdue'])

    def mark_completed(self):
        """Mark schedule as completed and create new schedule"""
        # Record completion
        self.last_maintenance_date = timezone.now()
        self.last_operating_hours = self.machine.get_total_operating_hours()
        self.is_overdue = False

        # Calculate next due date
        self.calculate_next_due_date()

        # ✅ PERBAIKAN: Sudah di-save di calculate_next_due_date()
        # Tidak perlu save lagi di sini


class SparePartUsage(models.Model):
    """
    Track spare parts yang diganti saat maintenance
    Manual input (tidak integrate dengan warehouse)
    """

    maintenance_log = models.ForeignKey(
        MaintenanceLog,
        on_delete=models.CASCADE,
        related_name='spare_parts_used'
    )

    # Spare Part Info (manual input)
    part_name = models.CharField(max_length=200)
    part_number = models.CharField(
        max_length=100,
        blank=True,
        help_text='Part number / SKU jika ada'
    )
    quantity = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0.01)]
    )
    unit = models.CharField(
        max_length=50,
        default='pcs',
        help_text='Contoh: pcs, meter, liter, kg'
    )

    # Cost
    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)]
    )

    # Notes
    notes = models.TextField(
        blank=True,
        help_text='Catatan tambahan tentang spare part'
    )

    # Reference (optional link to warehouse if needed later)
    warehouse_reference = models.CharField(
        max_length=100,
        blank=True,
        help_text='Nomor transaksi keluar dari warehouse (opsional)'
    )

    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'spare_part_usages'
        verbose_name = 'Spare Part Usage'
        verbose_name_plural = 'Spare Part Usages'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['maintenance_log']),
            models.Index(fields=['part_name']),
        ]

    def __str__(self):
        return f"{self.part_name} - {self.quantity} {self.unit}"

    def get_total_cost(self):
        """Calculate total cost for this part"""
        return self.quantity * self.unit_price


class DailyMaintenanceReport(models.Model):
    """
    Laporan harian maintenance (bisa tentang mesin atau bukan)
    Dibuat oleh maintenance staff setiap hari
    """

    REPORT_TYPE_CHOICES = [
        ('machine', 'Laporan Mesin'),
        ('general', 'Laporan Umum'),
        ('inspection', 'Inspection Report'),
    ]

    # Basic Info
    report_date = models.DateField(default=timezone.now)
    report_type = models.CharField(
        max_length=20,
        choices=REPORT_TYPE_CHOICES,
        default='machine'
    )

    # Machine (nullable untuk general reports)
    machine = models.ForeignKey(
        Machine,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='daily_reports'
    )

    # Report Content
    title = models.CharField(max_length=200)
    description = models.TextField(
        help_text='Deskripsi detail aktivitas/temuan')

    # Issues Found (optional)
    issues_found = models.TextField(
        blank=True,
        help_text='Masalah yang ditemukan (jika ada)'
    )
    actions_taken = models.TextField(
        blank=True,
        help_text='Tindakan yang sudah dilakukan'
    )
    recommendations = models.TextField(
        blank=True,
        help_text='Rekomendasi untuk perbaikan/tindak lanjut'
    )

    # Photos (optional)
    photo1 = models.ImageField(
        upload_to='maintenance/daily_reports/%Y/%m/',
        null=True,
        blank=True
    )
    photo2 = models.ImageField(
        upload_to='maintenance/daily_reports/%Y/%m/',
        null=True,
        blank=True
    )
    photo3 = models.ImageField(
        upload_to='maintenance/daily_reports/%Y/%m/',
        null=True,
        blank=True
    )

    # Personnel
    reported_by = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True,
        related_name='daily_reports_created'
    )

    # Metadata
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'daily_maintenance_reports'
        verbose_name = 'Daily Maintenance Report'
        verbose_name_plural = 'Daily Maintenance Reports'
        ordering = ['-report_date', '-created_at']
        indexes = [
            models.Index(fields=['-report_date']),
            models.Index(fields=['machine', '-report_date']),
            models.Index(fields=['reported_by', '-report_date']),
        ]

    def __str__(self):
        machine_name = self.machine.machine_name if self.machine else "General"
        return f"{self.report_date} - {machine_name} - {self.title}"


class MachineHealthMetrics(models.Model):
    """
    Pre-calculated analytics metrics per machine
    Auto-updated untuk performance optimization
    """

    machine = models.OneToOneField(
        Machine,
        on_delete=models.CASCADE,
        related_name='health_metrics',
        primary_key=True
    )

    # ========== OPERATING HOURS ==========
    total_operating_hours = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text='Total jam operasi sepanjang masa (dari SavedReport)'
    )
    operating_hours_30d = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text='Total jam operasi 30 hari terakhir'
    )
    operating_hours_7d = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text='Total jam operasi 7 hari terakhir'
    )

    # ========== DOWNTIME TRACKING ==========
    total_downtime_hours = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text='Total downtime sepanjang masa (jam)'
    )
    downtime_hours_30d = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text='Downtime 30 hari terakhir (jam)'
    )
    downtime_hours_7d = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text='Downtime 7 hari terakhir (jam)'
    )

    # ========== AVAILABILITY METRICS ==========
    availability_30d = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=100,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text='Availability % dalam 30 hari terakhir'
    )

    # ========== RELIABILITY METRICS ==========
    mtbf_hours = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text='Mean Time Between Failures (hours)'
    )
    mttr_hours = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text='Mean Time To Repair (hours)'
    )

    # ========== MAINTENANCE STATS ==========
    total_maintenances = models.IntegerField(
        default=0,
        help_text='Total maintenance activities'
    )
    maintenances_30d = models.IntegerField(
        default=0,
        help_text='Maintenance activities dalam 30 hari'
    )
    preventive_maintenances = models.IntegerField(
        default=0,
        help_text='Total preventive maintenance'
    )
    breakdown_maintenances = models.IntegerField(
        default=0,
        help_text='Total breakdown maintenance'
    )

    # ========== COST TRACKING ==========
    total_maintenance_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        help_text='Total biaya maintenance sepanjang masa'
    )
    maintenance_cost_30d = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text='Total biaya maintenance 30 hari terakhir'
    )

    # ========== HEALTH SCORE (0-100) ==========
    health_score = models.IntegerField(
        default=100,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text='Overall machine health score (composite metric)'
    )

    # ========== OEE (Overall Equipment Effectiveness) ==========
    oee_score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=100,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text='OEE = Availability × Performance × Quality'
    )

    # Last calculation timestamp
    last_calculated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'machine_health_metrics'
        verbose_name = 'Machine Health Metrics'
        verbose_name_plural = 'Machine Health Metrics'

    def __str__(self):
        return f"{self.machine.machine_name} - Health: {self.health_score}%"

    def calculate_all_metrics(self):
        """
        Calculate all metrics for this machine
        Should be called periodically or after maintenance activities
        """
        from django.db.models import Sum
        from datetime import timedelta

        now = timezone.now()
        thirty_days_ago = now - timedelta(days=30)
        seven_days_ago = now - timedelta(days=7)

        # ========== OPERATING HOURS ==========
        # Total from SavedReport (durasi in minutes)
        total_reports = SavedReport.objects.filter(machine=self.machine)

        total_minutes = total_reports.aggregate(
            total=Sum('durasi')
        )['total'] or 0
        self.total_operating_hours = Decimal(str(total_minutes / 60))

        # Last 30 days
        minutes_30d = total_reports.filter(
            end_time__gte=thirty_days_ago
        ).aggregate(total=Sum('durasi'))['total'] or 0
        self.operating_hours_30d = Decimal(str(minutes_30d / 60))

        # Last 7 days
        minutes_7d = total_reports.filter(
            end_time__gte=seven_days_ago
        ).aggregate(total=Sum('durasi'))['total'] or 0
        self.operating_hours_7d = Decimal(str(minutes_7d / 60))

        # ========== DOWNTIME ==========
        maintenance_logs = MaintenanceLog.objects.filter(
            machine=self.machine,
            status='completed'
        )

        # Total downtime
        total_downtime = maintenance_logs.aggregate(
            total=Sum('downtime_minutes')
        )['total'] or 0
        self.total_downtime_hours = Decimal(str(total_downtime / 60))

        # Last 30 days downtime
        downtime_30d = maintenance_logs.filter(
            completed_at__gte=thirty_days_ago
        ).aggregate(total=Sum('downtime_minutes'))['total'] or 0
        self.downtime_hours_30d = Decimal(str(downtime_30d / 60))

        # Last 7 days downtime
        downtime_7d = maintenance_logs.filter(
            completed_at__gte=seven_days_ago
        ).aggregate(total=Sum('downtime_minutes'))['total'] or 0
        self.downtime_hours_7d = Decimal(str(downtime_7d / 60))

        # ========== AVAILABILITY ==========
        # Availability = (Operating Time - Downtime) / Operating Time × 100
        if self.operating_hours_30d > 0:
            uptime = float(self.operating_hours_30d - self.downtime_hours_30d)
            self.availability_30d = Decimal(str(
                (uptime / float(self.operating_hours_30d)) * 100
            ))
        else:
            self.availability_30d = Decimal('100')

        # ========== MTBF & MTTR ==========
        breakdown_count = maintenance_logs.filter(
            maintenance_type__category='breakdown'
        ).count()

        if breakdown_count > 0:
            # MTBF = Operating Hours / Number of Failures
            self.mtbf_hours = self.total_operating_hours / breakdown_count

            # MTTR = Total Repair Time / Number of Repairs
            total_repair_time = maintenance_logs.filter(
                maintenance_type__category='breakdown'
            ).aggregate(total=Sum('downtime_minutes'))['total'] or 0
            self.mttr_hours = Decimal(
                str((total_repair_time / 60) / breakdown_count))
        else:
            self.mtbf_hours = self.total_operating_hours  # No failures
            self.mttr_hours = Decimal('0')

        # ========== MAINTENANCE STATS ==========
        self.total_maintenances = maintenance_logs.count()
        self.maintenances_30d = maintenance_logs.filter(
            completed_at__gte=thirty_days_ago
        ).count()

        self.preventive_maintenances = maintenance_logs.filter(
            maintenance_type__category='preventive'
        ).count()

        self.breakdown_maintenances = breakdown_count

        # ========== COSTS ==========
        total_costs = maintenance_logs.aggregate(
            labor=Sum('labor_cost'),
            parts=Sum('parts_cost'),
            other=Sum('other_cost')
        )

        self.total_maintenance_cost = (
            (total_costs['labor'] or 0) +
            (total_costs['parts'] or 0) +
            (total_costs['other'] or 0)
        )

        costs_30d = maintenance_logs.filter(
            completed_at__gte=thirty_days_ago
        ).aggregate(
            labor=Sum('labor_cost'),
            parts=Sum('parts_cost'),
            other=Sum('other_cost')
        )

        self.maintenance_cost_30d = (
            (costs_30d['labor'] or 0) +
            (costs_30d['parts'] or 0) +
            (costs_30d['other'] or 0)
        )

        # ========== HEALTH SCORE ==========
        # Composite score based on multiple factors
        health = 100

        # Deduct for high breakdown rate
        if self.total_maintenances > 0:
            breakdown_ratio = self.breakdown_maintenances / self.total_maintenances
            health -= int(breakdown_ratio * 30)  # Max -30 points

        # Deduct for low availability
        if self.availability_30d < 95:
            health -= int((95 - float(self.availability_30d))
                          * 2)  # Max -20 points

        # Deduct for overdue schedules
        overdue_schedules = self.machine.maintenance_schedules.filter(
            is_overdue=True,
            status='active'
        ).count()
        health -= min(overdue_schedules * 10, 20)  # Max -20 points

        self.health_score = max(0, min(100, health))

        # ========== OEE ==========
        # Simplified OEE calculation
        # OEE = Availability × Performance × Quality
        # For now, we'll use Availability as primary factor
        self.oee_score = self.availability_30d

        self.save()


# ========== HELPER METHOD FOR MACHINE MODEL ==========
# Add this method to Machine model via monkey patching in apps.py

def get_total_operating_hours(self):
    """Get total operating hours for this machine from SavedReport"""
    from apps.operators.models import SavedReport
    from django.db.models import Sum

    total_minutes = SavedReport.objects.filter(
        machine=self
    ).aggregate(total=Sum('durasi'))['total'] or 0

    return Decimal(str(total_minutes / 60))  # Convert to hours

# This will be added in apps.py ready() method
