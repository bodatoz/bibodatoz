# manutrack/apps/operators
from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator
from django.core.exceptions import ValidationError
from apps.admin_produksi.models import Job, Machine, NonOperatorJobType
from apps.accounts.models import CustomUser
import json


class JobSession(models.Model):
    """Model untuk tracking session pekerjaan operator di mesin ATAU non-operator job"""

    # Relations
    job = models.ForeignKey(
        Job, on_delete=models.CASCADE, related_name='sessions')
    operator = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name='operator_sessions',
                                 limit_choices_to={'role': 'operator'})

    # EITHER machine OR non_operator_job_type (one must be filled, not both)
    machine = models.ForeignKey(
        Machine, on_delete=models.RESTRICT, related_name='sessions',
        null=True, blank=True,
        help_text='Diisi jika pekerjaan operator (menggunakan mesin)')

    non_operator_job_type = models.ForeignKey(
        NonOperatorJobType, on_delete=models.RESTRICT, related_name='sessions',
        null=True, blank=True,
        help_text='Diisi jika pekerjaan non-operator (QC, Packing, dll)')

    # Time tracking
    start_time = models.DateTimeField(default=timezone.now)
    end_time = models.DateTimeField(null=True, blank=True)

    # Notes
    keterangan = models.TextField(blank=True, null=True)

    # Report status
    report_sent = models.BooleanField(default=False)

    # Cached data untuk performa
    duration_minutes = models.IntegerField(default=0, validators=[MinValueValidator(0)],
                                           help_text='Durasi dalam menit')

    # Timestamps
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'job_sessions'
        verbose_name = 'Job Session'
        verbose_name_plural = 'Job Sessions'
        ordering = ['-start_time']
        indexes = [
            models.Index(fields=['operator', 'end_time']),
            models.Index(fields=['machine', 'end_time']),
            models.Index(fields=['non_operator_job_type', 'end_time']),
            models.Index(fields=['job', 'end_time']),
            models.Index(fields=['report_sent']),
            models.Index(fields=['-start_time']),
        ]

    def __str__(self):
        job_type = self.get_job_type_display()
        return f"Session #{self.id} - {self.job.job_number} - {self.operator.full_name} ({job_type})"

    def clean(self):
        """Validate that either machine OR non_operator_job_type is filled, not both"""
        if self.machine and self.non_operator_job_type:
            raise ValidationError(
                'Session tidak bisa memiliki machine DAN non_operator_job_type sekaligus. Pilih salah satu.'
            )
        if not self.machine and not self.non_operator_job_type:
            raise ValidationError(
                'Session harus memiliki machine ATAU non_operator_job_type.'
            )

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)

    def is_active(self):
        """Check if session is still active (not finished)"""
        return self.end_time is None

    def is_operator_job(self):
        """Check if this is operator job (using machine)"""
        return self.machine is not None

    def is_non_operator_job(self):
        """Check if this is non-operator job"""
        return self.non_operator_job_type is not None

    def get_job_type_display(self):
        """Get job type for display"""
        if self.is_operator_job():
            return f"Operator - {self.machine.machine_name}"
        elif self.is_non_operator_job():
            return f"Non-Operator - {self.non_operator_job_type.job_type_name}"
        return "Unknown"

    def get_total_break_minutes(self):
        """Get total break time in minutes"""
        total = 0
        for break_session in self.breaks.all():
            if break_session.break_end:
                # Completed breaks
                total += break_session.duration_minutes
            else:
                # Ongoing break
                total += break_session.calculate_duration()
        return total

    def get_active_break(self):
        """Get currently active break if any"""
        return self.breaks.filter(break_end__isnull=True).first()

    def is_on_break(self):
        """Check if operator is currently on break"""
        return self.get_active_break() is not None

    def calculate_duration(self):
        """Calculate duration in minutes - EXCLUDING break time"""
        if self.end_time:
            delta = self.end_time - self.start_time
        else:
            delta = timezone.now() - self.start_time

        total_minutes = int(delta.total_seconds() / 60)

        # Subtract break time
        break_minutes = self.get_total_break_minutes()

        return max(0, total_minutes - break_minutes)

    def get_duration_display(self):
        """Get human readable duration"""
        minutes = self.calculate_duration()
        hours = minutes // 60
        mins = minutes % 60
        return f"{hours}h {mins}m" if hours > 0 else f"{mins}m"

    def finish(self, keterangan=None, custom_duration=None):
        """Finish the session"""
        self.end_time = timezone.now()
        self.keterangan = keterangan

        # Use custom duration if provided (for manual correction)
        if custom_duration:
            self.duration_minutes = custom_duration
        else:
            self.duration_minutes = self.calculate_duration()

        self.save()

        # Update assistants duration
        for assistant in self.assistants.all():
            assistant.duration_minutes = self.duration_minutes
            assistant.save()

    # Helper methods for hasil (backward compatibility)
    def get_hasil_display(self):
        """Get formatted hasil for display"""
        try:
            result = self.result
            if result.result_type == 'pel':
                pel_items = result.pel_items.all()
                total = sum(item.value for item in pel_items)
                return f"{total} lembar ({pel_items.count()} pel)"
            elif result.result_type in ['unit', 'box']:
                if result.value is None:
                    return f"0 {result.unit or 'pcs'}"
                return f"{int(result.value)} {result.unit}"
            elif result.result_type in ['material', 'meter']:
                if result.value is None:
                    return f"0 {result.unit or ''}"
                return f"{result.value} {result.unit}"
            elif result.result_type == 'other':
                if result.value is None:
                    return f"0 {result.unit or ''}"
                return f"{result.value} {result.unit}"
            return "-"
        except JobSessionResult.DoesNotExist:
            return "-"

    def get_total_hasil_value(self):
        """Get total numeric value for aggregation"""
        try:
            result = self.result
            if result.result_type == 'pel':
                return sum(item.value for item in result.pel_items.all())
            elif result.value:
                try:
                    return float(result.value)
                except (ValueError, TypeError):
                    return 0
            return 0
        except JobSessionResult.DoesNotExist:
            return 0


class JobSessionResult(models.Model):
    """Model untuk menyimpan hasil pekerjaan - ROBUST RELATIONAL APPROACH"""

    RESULT_TYPE_CHOICES = [
        ('pel', 'Pel/Lembar'),
        ('unit', 'Unit/Pcs'),
        ('material', 'Material (Rim/Kg/Pack)'),
        ('meter', 'Meter (Banner/Roll)'),
        ('box', 'Box/Karton'),
        ('other', 'Lainnya'),
    ]

    session = models.OneToOneField(
        JobSession, on_delete=models.CASCADE, related_name='result')

    result_type = models.CharField(
        max_length=20, choices=RESULT_TYPE_CHOICES,
        help_text='Jenis hasil pekerjaan')

    # For single value types (unit, material, meter, box, other)
    value = models.DecimalField(
        max_digits=10, decimal_places=2,
        null=True, blank=True,
        validators=[MinValueValidator(0)],
        help_text='Nilai hasil (untuk non-pel types)')

    unit = models.CharField(
        max_length=50, null=True, blank=True,
        help_text='Satuan (pcs, rim, kg, meter, box, dll)')

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'job_session_results'
        verbose_name = 'Job Session Result'
        verbose_name_plural = 'Job Session Results'
        indexes = [
            models.Index(fields=['session', 'result_type']),
            models.Index(fields=['result_type']),
        ]

    def __str__(self):
        return f"Result for Session #{self.session.id} - {self.result_type}"

    def get_display_value(self):
        """Get formatted display value - WITH DEFENSIVE CHECKS"""
        if self.result_type == 'pel':
            pel_items = self.pel_items.all()
            total = sum(item.value for item in pel_items)
            return f"{total} lembar ({pel_items.count()} pel)"
        elif self.result_type in ['unit', 'box']:
            # ✅ DEFENSIVE CHECK FOR None
            if self.value is None:
                return f"0 {self.unit or 'pcs'}"
            return f"{int(self.value)} {self.unit}"
        elif self.result_type in ['material', 'meter']:
            # ✅ DEFENSIVE CHECK FOR None
            if self.value is None:
                return f"0 {self.unit or ''}"
            return f"{self.value} {self.unit}"
        elif self.result_type == 'other':
            # ✅ DEFENSIVE CHECK FOR None
            if self.value is None:
                return f"0 {self.unit or ''}"
            return f"{self.value} {self.unit}"
        return "-"

    def get_total_numeric_value(self):
        """Get total numeric value for aggregation"""
        if self.result_type == 'pel':
            return sum(item.value for item in self.pel_items.all())
        elif self.value:
            return float(self.value)
        return 0


class PelResultItem(models.Model):
    """Model untuk menyimpan detail pel (multiple items)"""

    result = models.ForeignKey(
        JobSessionResult, on_delete=models.CASCADE, related_name='pel_items')

    pel_number = models.PositiveIntegerField(
        help_text='Nomor urut pel (1, 2, 3, ...)')

    value = models.PositiveIntegerField(
        validators=[MinValueValidator(0)],
        help_text='Jumlah lembar per pel')

    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'pel_result_items'
        verbose_name = 'Pel Result Item'
        verbose_name_plural = 'Pel Result Items'
        ordering = ['pel_number']
        unique_together = ['result', 'pel_number']
        indexes = [
            models.Index(fields=['result', 'pel_number']),
        ]

    def __str__(self):
        return f"Pel {self.pel_number}: {self.value} lembar"


class JobSessionAssistant(models.Model):
    """Model untuk assistant/helper dalam session pekerjaan"""

    session = models.ForeignKey(
        JobSession, on_delete=models.CASCADE, related_name='assistants')
    assistant = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name='assistant_sessions',
                                  limit_choices_to={'role': 'operator'})
    duration_minutes = models.IntegerField(
        default=0, validators=[MinValueValidator(0)])
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'job_session_assistants'
        verbose_name = 'Job Session Assistant'
        verbose_name_plural = 'Job Session Assistants'
        ordering = ['created_at']
        unique_together = ['session', 'assistant']
        indexes = [
            models.Index(fields=['session', 'assistant']),
            models.Index(fields=['assistant', 'created_at']),
        ]

    def __str__(self):
        return f"Assistant {self.assistant.full_name} - Session #{self.session.id}"


class JobSessionBreak(models.Model):
    """Model untuk tracking istirahat operator selama session"""

    session = models.ForeignKey(
        JobSession, on_delete=models.CASCADE, related_name='breaks')

    break_start = models.DateTimeField(default=timezone.now)
    break_end = models.DateTimeField(null=True, blank=True)

    duration_minutes = models.IntegerField(
        default=0,
        validators=[MinValueValidator(0)],
        help_text='Durasi istirahat dalam menit (auto-calculated)')

    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'job_session_breaks'
        verbose_name = 'Job Session Break'
        verbose_name_plural = 'Job Session Breaks'
        ordering = ['-break_start']
        indexes = [
            models.Index(fields=['session', 'break_end']),
            models.Index(fields=['-break_start']),
        ]

    def __str__(self):
        status = "Ongoing" if self.break_end is None else "Completed"
        return f"Break #{self.id} - Session #{self.session.id} ({status})"

    def is_active(self):
        """Check if break is still ongoing"""
        return self.break_end is None

    def calculate_duration(self):
        """Calculate break duration in minutes"""
        if self.break_end:
            delta = self.break_end - self.break_start
        else:
            delta = timezone.now() - self.break_start
        return int(delta.total_seconds() / 60)

    def finish_break(self):
        """Finish the break and calculate duration"""
        if not self.break_end:
            self.break_end = timezone.now()
            self.duration_minutes = self.calculate_duration()
            self.save()


class SavedReport(models.Model):
    """Model untuk menyimpan laporan operator yang sudah dikirim (backup & history)"""

    # Reference ke session (not FK, karena session bisa dihapus)
    session_id = models.IntegerField(help_text='Reference to original session')

    # Job info (snapshot)
    job_number = models.CharField(max_length=50)
    job_data = models.JSONField(
        default=dict, help_text='Snapshot of job data including dynamic fields')

    # Machine info (nullable untuk non-operator jobs)
    machine = models.ForeignKey(Machine, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='saved_reports')
    machine_name = models.CharField(
        max_length=100, null=True, blank=True)

    # Non-operator job type info (nullable untuk operator jobs)
    non_operator_job_type = models.ForeignKey(
        NonOperatorJobType, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='saved_reports')
    non_operator_job_type_name = models.CharField(
        max_length=100, null=True, blank=True)

    # Operator info
    operator = models.ForeignKey(CustomUser, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='operator_reports')
    operator_name = models.CharField(max_length=100)

    # Time tracking
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    durasi = models.IntegerField(
        validators=[MinValueValidator(0)], help_text='Durasi dalam menit')

    # ✅ UPDATED: Two types of overtime
    is_overtime = models.BooleanField(
        default=False,
        help_text='Tandai sebagai laporan lembur biasa (overtime hari kerja)'
    )
    is_special_overtime = models.BooleanField(
        default=False,
        help_text='Tandai sebagai laporan lembur hari libur (overtime special/holiday)'
    )

    # Results - NEW STRUCTURE (relational snapshot)
    result_type = models.CharField(max_length=20, null=True, blank=True)
    result_value = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True)
    result_unit = models.CharField(max_length=50, null=True, blank=True)
    result_detail = models.JSONField(
        default=dict, blank=True,
        help_text='Detail hasil (untuk pel multiple atau data tambahan)')

    keterangan = models.TextField(blank=True, null=True)

    # Assistants info (stored as JSON for flexibility)
    assistant_data = models.JSONField(default=list,
                                      help_text='[{"id": 1, "name": "John", "duration": 120}, ...]')

    # Metadata
    saved_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'saved_reports'
        verbose_name = 'Saved Report'
        verbose_name_plural = 'Saved Reports'
        ordering = ['-end_time']
        indexes = [
            models.Index(fields=['job_number', 'end_time']),
            models.Index(fields=['operator', 'end_time']),
            models.Index(fields=['machine', 'end_time']),
            models.Index(fields=['non_operator_job_type', 'end_time']),
            models.Index(fields=['-saved_at']),
            models.Index(fields=['result_type']),
            models.Index(fields=['is_overtime']),
            models.Index(fields=['is_special_overtime']),  # ✅ NEW INDEX
        ]

    def __str__(self):
        return f"Report #{self.id} - {self.job_number} - {self.operator_name}"

    def is_operator_job(self):
        """Check if this is operator job report"""
        return self.machine is not None

    def is_non_operator_job(self):
        """Check if this is non-operator job report"""
        return self.non_operator_job_type is not None

    def get_job_type_display(self):
        """Get job type for display"""
        if self.is_operator_job():
            return f"Operator - {self.machine_name}"
        elif self.is_non_operator_job():
            return f"Non-Operator - {self.non_operator_job_type_name}"
        return "Unknown"

    def get_duration_display(self):
        """Get human readable duration"""
        hours = self.durasi // 60
        mins = self.durasi % 60
        return f"{hours}h {mins}m" if hours > 0 else f"{mins}m"

    # ✅ NEW METHOD: Get overtime type display
    def get_overtime_type_display(self):
        """Get overtime type for display"""
        if self.is_special_overtime:
            return "Lembur Hari Libur"
        elif self.is_overtime:
            return "Lembur Biasa"
        return "Normal"

    def get_overtime_badge_class(self):
        """Get CSS class for overtime badge"""
        if self.is_special_overtime:
            return "special-overtime"
        elif self.is_overtime:
            return "normal-overtime"
        return ""

    def get_hasil_display(self):
        """Get formatted hasil for display"""
        if self.result_type == 'pel':
            pel_items = self.result_detail.get('pel_items', [])
            total = sum(item['value'] for item in pel_items)
            return f"{total} lembar ({len(pel_items)} pel)"
        elif self.result_type in ['unit', 'box']:
            if self.result_value is None:
                return f"0 {self.result_unit or 'pcs'}"
            return f"{int(self.result_value)} {self.result_unit}"
        elif self.result_type in ['material', 'meter']:
            if self.result_value is None:
                return f"0 {self.result_unit or ''}"
            return f"{self.result_value} {self.result_unit}"
        elif self.result_type == 'other':
            if self.result_value is None:
                return f"0 {self.result_unit or ''}"
            return f"{self.result_value} {self.result_unit}"
        return "-"

    def get_total_hasil_value(self):
        """Get total numeric value for aggregation"""
        if self.result_type == 'pel':
            pel_items = self.result_detail.get('pel_items', [])
            return sum(item['value'] for item in pel_items)
        elif self.result_value:
            return float(self.result_value)
        return 0

    @staticmethod
    def create_from_session(session):
        """Create saved report from JobSession"""

        # Get job data snapshot - ✅ UPDATED: Include item_name
        job_data = {
            'job_number': session.job.job_number,
            'item_name': session.job.item_name,  # ✅ TAMBAHKAN INI
            'product_name': session.job.get_product_name(),
            'orders': session.job.orders,
            'deadline': str(session.job.deadline) if session.job.deadline else None,
            'dynamic_data': session.job.dynamic_data,
        }

        # Get assistants data
        assistant_data = []
        for asst in session.assistants.all():
            assistant_data.append({
                'id': asst.assistant.id,
                'name': asst.assistant.full_name,
                'duration': asst.duration_minutes,
            })

        # Get result data
        result_type = None
        result_value = None
        result_unit = None
        result_detail = {}

        try:
            session_result = session.result
            result_type = session_result.result_type

            if result_type == 'pel':
                # Store pel items as JSON for saved report
                pel_items = []
                for item in session_result.pel_items.all():
                    pel_items.append({
                        'pel_number': item.pel_number,
                        'value': item.value
                    })
                result_detail = {'pel_items': pel_items}
                # Total value untuk aggregation
                result_value = sum(item['value'] for item in pel_items)
                result_unit = 'lembar'
            else:
                result_value = session_result.value
                result_unit = session_result.unit

        except JobSessionResult.DoesNotExist:
            pass  # No result, leave as None

        # Create report with either machine or non_operator_job_type
        report_data = {
            'session_id': session.id,
            'job_number': session.job.job_number,
            'job_data': job_data,
            'operator': session.operator,
            'operator_name': session.operator.full_name,
            'start_time': session.start_time,
            'end_time': session.end_time,
            'durasi': session.duration_minutes,
            'is_overtime': False,  # Default both overtime to False
            'is_special_overtime': False,  # ✅ NEW FIELD
            'result_type': result_type,
            'result_value': result_value,
            'result_unit': result_unit,
            'result_detail': result_detail,
            'keterangan': session.keterangan,
            'assistant_data': assistant_data,
        }

        # Add machine or non_operator_job_type
        if session.is_operator_job():
            report_data['machine'] = session.machine
            report_data['machine_name'] = session.machine.machine_name
        elif session.is_non_operator_job():
            report_data['non_operator_job_type'] = session.non_operator_job_type
            report_data['non_operator_job_type_name'] = session.non_operator_job_type.job_type_name

        report = SavedReport.objects.create(**report_data)
        return report
