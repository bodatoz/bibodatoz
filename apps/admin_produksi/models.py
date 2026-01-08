from decimal import Decimal
from django.db import models
from django.db.models import Sum, Q
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator
import json
import re
import socket
import requests
from urllib.parse import urlparse
from apps.supervisor.models import BookBudget
from config import settings


class Product(models.Model):
    """Model untuk kategori produk dengan dynamic fields"""

    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('published', 'Published'),
    ]

    name = models.CharField(max_length=100, unique=True)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='draft')
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'products'
        verbose_name = 'Product'
        verbose_name_plural = 'Products'
        ordering = ['name']

    def __str__(self):
        return self.name

    def can_edit_fields(self):
        """Check if product fields can be edited"""
        return self.status == 'draft'

    def has_jobs(self):
        """Check if product has any jobs"""
        return self.jobs.exists()


class ProductField(models.Model):
    """Model untuk dynamic fields dari setiap product"""

    FIELD_TYPE_CHOICES = [
        ('text', 'Text (Short)'),
        ('textarea', 'Text (Long)'),
        ('integer', 'Integer'),
        ('decimal', 'Decimal'),
        ('boolean', 'Yes/No'),
        ('choice', 'Choice (Dropdown)'),
        ('date', 'Date'),
    ]

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name='fields')
    field_name = models.CharField(
        max_length=100, help_text='Internal field name (e.g., book_size)')
    field_label = models.CharField(
        max_length=100, help_text='Display label (e.g., Book Size)')
    field_type = models.CharField(max_length=20, choices=FIELD_TYPE_CHOICES)
    is_required = models.BooleanField(default=True)
    help_text = models.CharField(max_length=255, blank=True, null=True)

    # For choice field type - JSON format: ["option1", "option2"]
    choices = models.TextField(blank=True, null=True,
                               help_text='For choice type: enter options separated by comma (e.g., Hardcover,Softcover,Stitching)')

    # For decimal field
    max_digits = models.IntegerField(default=10, null=True, blank=True)
    decimal_places = models.IntegerField(default=2, null=True, blank=True)

    # For ordering
    order = models.IntegerField(default=0)

    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'product_fields'
        verbose_name = 'Product Field'
        verbose_name_plural = 'Product Fields'
        ordering = ['product', 'order', 'id']
        unique_together = ['product', 'field_name']

    def __str__(self):
        return f"{self.product.name} - {self.field_label}"

    def get_choices_list(self):
        """Convert comma-separated choices to list"""
        if self.choices:
            return [choice.strip() for choice in self.choices.split(',') if choice.strip()]
        return []


class Job(models.Model):
    """Model untuk job/order produksi dengan patent fields + dynamic data"""

    STATUS_CHOICES = [
        ('IDLE', 'IDLE'),
        ('ONGOING', 'ONGOING'),
        ('FINISH', 'FINISH'),
    ]

    # ========== NEW: PERIOD TYPE CHOICES ==========
    PERIOD_TYPE_CHOICES = [
        ('periodik', 'Periodik'),
        ('non_periodik', 'Non Periodik'),
    ]

    # Relationship to product (nullable jika product dihapus)
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='jobs'
    )

    # Snapshot of product name when job created (backup jika product dihapus)
    product_name_snapshot = models.CharField(max_length=100, blank=True)

    # ==================== PATENT FIELDS (Hardcoded - Required for all jobs) ====================
    job_number = models.CharField(max_length=50, primary_key=True)

    # ========== NEW FIELD 1: Item Name / Nama Barang ==========
    item_name = models.CharField(
        max_length=200,
        verbose_name='Item Name',
        help_text='Nama spesifik item/barang yang diproduksi'
    )

    # ========== NEW FIELD 2: Period Type / Tipe Periode ==========
    period_type = models.CharField(
        max_length=20,
        choices=PERIOD_TYPE_CHOICES,
        default='non_periodik',
        verbose_name='Period Type',
        help_text='Jenis periode produksi: periodik atau non-periodik'
    )

    orders = models.IntegerField(validators=[MinValueValidator(1)])
    oplagh = models.IntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)])
    status = models.CharField(
        max_length=10, choices=STATUS_CHOICES, default='IDLE')
    deadline = models.DateField(null=True, blank=True)
    hasil = models.IntegerField(
        null=True, blank=True, validators=[MinValueValidator(0)])

    # Field untuk menyimpan actual HPP dari COGM calculation
    actual_hpp = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        verbose_name='Actual HPP',
        help_text='HPP aktual dari perhitungan COGM (diisi otomatis oleh Finance)'
    )

    # DYNAMIC DATA (JSON field untuk menyimpan data dari product fields)
    dynamic_data = models.JSONField(default=dict, blank=True)

    # Timestamps
    created_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'jobs'
        verbose_name = 'Job'
        verbose_name_plural = 'Jobs'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['period_type']),  # NEW INDEX
            models.Index(fields=['completed_at']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f"{self.job_number} - {self.item_name}"

    def get_product_name(self):
        """Get product name (from product or snapshot)"""
        if self.product:
            return self.product.name
        return self.product_name_snapshot or 'Product Deleted'

    def get_dynamic_value(self, field_name, default='-'):
        """Get value from dynamic_data"""
        return self.dynamic_data.get(field_name, default)

    def get_period_type_display_custom(self):
        """Get human-readable period type"""
        return dict(self.PERIOD_TYPE_CHOICES).get(self.period_type, self.period_type)


class Machine(models.Model):
    """
    Enhanced Machine Model dengan CCTV DVR Integration
    Supports: Dahua, Hikvision, TP-Link, Xiaomi, Generic IP Cameras
    """

    STATUS_CHOICES = [
        ('ACTIVE', 'Active'),
        ('INACTIVE', 'Inactive'),
        ('MAINTENANCE', 'Maintenance'),
    ]

    # ========== CCTV BRAND CHOICES ==========
    CCTV_BRAND_CHOICES = [
        ('dahua', 'Dahua DVR/NVR'),
        ('hikvision', 'Hikvision DVR/NVR'),
        ('tp-link', 'TP-Link (Tapo/Vigi)'),
        ('xiaomi', 'Xiaomi/Yi Camera'),
        ('generic', 'Generic ONVIF Camera'),
        ('manual', 'Manual URL Configuration'),
    ]

    # ========== CCTV TYPE CHOICES ==========
    CCTV_TYPE_CHOICES = [
        ('rtsp', 'RTSP Stream (DVR/NVR)'),
        ('http', 'HTTP/HTTPS Stream'),
        ('hls', 'HLS Stream (M3U8)'),
        ('mjpeg', 'MJPEG Stream'),
    ]

    # ========== CONNECTION METHOD CHOICES ==========
    CONNECTION_METHOD_CHOICES = [
        ('local', 'Local Network (Same WiFi/LAN)'),
        ('public_ip', 'Public IP + Port Forwarding'),
        ('vpn', 'VPN Connection'),
    ]

    # ========== STREAM QUALITY CHOICES ==========
    STREAM_QUALITY_CHOICES = [
        ('main', 'Main Stream (High Quality)'),
        ('sub', 'Sub Stream (Low Bandwidth)'),
    ]

    # ==================== BASIC FIELDS ====================
    machine_name = models.CharField(max_length=100, unique=True)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='INACTIVE')
    machine_rates = models.DecimalField(
        max_digits=12, decimal_places=2, default=0.00,
        help_text='Rate per jam untuk perhitungan biaya mesin')
    average_speed_rate = models.DecimalField(
        max_digits=12, decimal_places=2, default=0.00,
        help_text='Kecepatan rata-rata mesin per jam')

    # ==================== CCTV CONFIGURATION ====================
    cctv_enabled = models.BooleanField(
        default=False,
        verbose_name='Enable CCTV Monitoring',
        help_text='Aktifkan live monitoring CCTV untuk mesin ini'
    )

    # DVR/NVR Configuration
    cctv_brand = models.CharField(
        max_length=20,
        choices=CCTV_BRAND_CHOICES,
        default='dahua',
        verbose_name='CCTV Brand/DVR Type',
        help_text='Pilih brand DVR/NVR atau camera'
    )

    connection_method = models.CharField(
        max_length=20,
        choices=CONNECTION_METHOD_CHOICES,
        default='local',
        verbose_name='Connection Method',
        help_text='Metode koneksi ke DVR/Camera'
    )

    # DVR Network Settings
    dvr_ip = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        verbose_name='DVR IP Address',
        help_text='IP Address DVR/NVR (contoh: 192.168.1.100 atau domain)'
    )

    dvr_port = models.IntegerField(
        default=554,
        verbose_name='DVR RTSP Port',
        help_text='Port RTSP (default: 554 untuk Dahua/Hikvision)'
    )

    dvr_http_port = models.IntegerField(
        default=80,
        blank=True,
        null=True,
        verbose_name='DVR HTTP Port (Optional)',
        help_text='Port HTTP untuk web interface (default: 80)'
    )

    # Authentication
    cctv_username = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        verbose_name='DVR Username',
        help_text='Username untuk login ke DVR'
    )

    cctv_password = models.CharField(
        max_length=200,
        blank=True,
        null=True,
        verbose_name='DVR Password',
        help_text='Password DVR (akan disimpan dengan aman)'
    )

    # Camera Channel Settings
    camera_channel = models.IntegerField(
        default=1,
        verbose_name='Camera Channel Number',
        help_text='Nomor channel kamera di DVR (1, 2, 3, dst)'
    )

    stream_quality = models.CharField(
        max_length=10,
        choices=STREAM_QUALITY_CHOICES,
        default='sub',
        verbose_name='Stream Quality',
        help_text='Main = High Quality, Sub = Low Bandwidth (recommended)'
    )

    # Advanced Settings
    cctv_type = models.CharField(
        max_length=20,
        choices=CCTV_TYPE_CHOICES,
        default='rtsp',
        verbose_name='Stream Protocol',
        help_text='Protocol streaming (auto-detected dari brand)'
    )

    custom_rtsp_url = models.CharField(
        max_length=1000,
        blank=True,
        null=True,
        verbose_name='Custom RTSP URL (Optional)',
        help_text='Override auto-generated URL jika diperlukan'
    )

    # Technical Notes
    cctv_notes = models.TextField(
        blank=True,
        null=True,
        verbose_name='Technical Notes',
        help_text='Catatan teknis: codec, resolution, troubleshooting, dll'
    )

    # Connection Status
    last_test_status = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        verbose_name='Last Test Status',
        help_text='Status terakhir connection test'
    )

    last_test_time = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Last Test Time',
        help_text='Waktu terakhir test connection'
    )

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'machines'
        verbose_name = 'Machine'
        verbose_name_plural = 'Machines'
        ordering = ['machine_name']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['cctv_enabled']),
            models.Index(fields=['cctv_brand']),
        ]

    def __str__(self):
        return f"{self.machine_name} - {self.get_status_display()}"

    def has_cctv(self):
        """Check if machine has CCTV configured and enabled"""
        if not self.cctv_enabled:
            return False

        # Check if using custom URL
        if self.custom_rtsp_url:
            return True

        # Check if DVR settings are complete
        return bool(self.dvr_ip and self.cctv_username and self.cctv_password)

    def get_rtsp_url(self):
        """
        Auto-generate RTSP URL based on brand and settings
        Returns formatted RTSP URL ready for streaming
        """
        if not self.has_cctv():
            return None

        # Use custom URL if provided
        if self.custom_rtsp_url:
            return self.custom_rtsp_url

        # Build URL based on brand
        ip = self.dvr_ip
        port = self.dvr_port
        username = self.cctv_username
        password = self.cctv_password
        channel = self.camera_channel
        subtype = 1 if self.stream_quality == 'sub' else 0

        # Dahua DVR/NVR Format
        if self.cctv_brand == 'dahua':
            # Format: rtsp://username:password@ip:port/cam/realmonitor?channel=X&subtype=Y
            return f"rtsp://{username}:{password}@{ip}:{port}/cam/realmonitor?channel={channel}&subtype={subtype}"

        # Hikvision DVR/NVR Format
        elif self.cctv_brand == 'hikvision':
            # Format: rtsp://username:password@ip:port/Streaming/Channels/X0Y
            # X = channel, Y = 1 (main) or 2 (sub)
            stream_code = '1' if self.stream_quality == 'main' else '2'
            return f"rtsp://{username}:{password}@{ip}:{port}/Streaming/Channels/{channel}0{stream_code}"

        # TP-Link Format
        elif self.cctv_brand == 'tp-link':
            # Format: rtsp://username:password@ip:port/stream1 or stream2
            stream_num = 1 if self.stream_quality == 'main' else 2
            return f"rtsp://{username}:{password}@{ip}:{port}/stream{stream_num}"

        # Xiaomi/Yi Format
        elif self.cctv_brand == 'xiaomi':
            # Format: rtsp://ip/live/ch00_0 or ch00_1
            stream_code = '0' if self.stream_quality == 'main' else '1'
            return f"rtsp://{ip}/live/ch{str(channel-1).zfill(2)}_{stream_code}"

        # Generic ONVIF Format
        elif self.cctv_brand == 'generic':
            # Standard ONVIF format
            profile = 1 if self.stream_quality == 'main' else 2
            return f"rtsp://{username}:{password}@{ip}:{port}/profile{profile}"

        return None

    def get_cctv_stream_url(self):
        """Alias for get_rtsp_url for backward compatibility"""
        return self.get_rtsp_url()

    def get_web_interface_url(self):
        """Get URL to DVR web interface for management"""
        if not self.dvr_ip:
            return None

        port = self.dvr_http_port or 80
        protocol = 'https' if port == 443 else 'http'

        if port in [80, 443]:
            return f"{protocol}://{self.dvr_ip}"
        else:
            return f"{protocol}://{self.dvr_ip}:{port}"

    def get_cctv_display_info(self):
        """Get display-friendly CCTV info (without password)"""
        if not self.has_cctv():
            return None

        return {
            'brand': self.get_cctv_brand_display(),
            'connection': self.get_connection_method_display(),
            'dvr_ip': self.dvr_ip,
            'channel': self.camera_channel,
            'quality': self.get_stream_quality_display(),
            'has_auth': bool(self.cctv_username),
            'url_preview': self._get_safe_url_preview(),
            'web_interface': self.get_web_interface_url(),
        }

    def _get_safe_url_preview(self):
        """Get URL preview with password masked"""
        url = self.get_rtsp_url()
        if not url:
            return 'Not configured'

        # Mask password in URL
        if self.cctv_password and self.cctv_password in url:
            url = url.replace(self.cctv_password, '****')

        # Truncate if too long
        if len(url) > 60:
            return url[:57] + '...'
        return url

    def validate_rtsp_url(self, url):
        """Validate RTSP URL format"""
        if not url:
            return False

        # Basic RTSP URL validation
        rtsp_pattern = r'^rtsp://[^\s]+$'
        return bool(re.match(rtsp_pattern, url))

    def get_connection_guide(self):
        """Get brand-specific connection guide"""
        guides = {
            'dahua': {
                'default_port': 554,
                'default_http': 80,
                'url_format': 'rtsp://username:password@ip:554/cam/realmonitor?channel=X&subtype=Y',
                'notes': 'Channel dimulai dari 1. Subtype: 0=main, 1=sub',
                'web_login': 'http://ip:80 (default: admin/admin)',
            },
            'hikvision': {
                'default_port': 554,
                'default_http': 80,
                'url_format': 'rtsp://username:password@ip:554/Streaming/Channels/X0Y',
                'notes': 'Format: X=channel, Y=1(main) atau 2(sub)',
                'web_login': 'http://ip:80 (default: admin/12345)',
            },
            'tp-link': {
                'default_port': 554,
                'default_http': 80,
                'url_format': 'rtsp://username:password@ip:554/stream1',
                'notes': 'stream1=main, stream2=sub',
                'web_login': 'http://ip atau Tapo App',
            },
        }

        return guides.get(self.cctv_brand, {})


class NonOperatorJobType(models.Model):
    """Model untuk jenis pekerjaan non-operator (QC, Packing, dll)"""

    job_type_name = models.CharField(max_length=100, unique=True,
                                     help_text='Nama jenis pekerjaan (contoh: QC, Packing, Finishing)')
    description = models.TextField(blank=True, null=True,
                                   help_text='Deskripsi jenis pekerjaan (opsional)')
    average_speed_rate = models.DecimalField(
        max_digits=12, decimal_places=2, default=0.00,
        help_text='Kecepatan rata-rata per jam (untuk production standard)')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'non_operator_job_types'
        verbose_name = 'Non-Operator Job Type'
        verbose_name_plural = 'Non-Operator Job Types'
        ordering = ['job_type_name']

    def __str__(self):
        return self.job_type_name


class ProductWorkflow(models.Model):
    """Model untuk workflow produk (rangkaian station kerja)"""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name='workflows'
    )
    workflow_name = models.CharField(
        max_length=200,
        help_text='Nama workflow (contoh: Standard Process, Fast Track)'
    )
    is_active = models.BooleanField(
        default=True,
        help_text='Hanya 1 workflow aktif per product'
    )
    description = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'product_workflows'
        verbose_name = 'Product Workflow'
        verbose_name_plural = 'Product Workflows'
        ordering = ['product', '-is_active', 'workflow_name']

    def __str__(self):
        return f"{self.product.name} - {self.workflow_name}"

    def get_total_steps(self):
        """Get total number of steps in workflow"""
        return self.steps.count()

    def save(self, *args, **kwargs):
        """Ensure only one active workflow per product"""
        if self.is_active:
            # Deactivate other workflows for this product
            ProductWorkflow.objects.filter(
                product=self.product,
                is_active=True
            ).exclude(id=self.id).update(is_active=False)
        super().save(*args, **kwargs)

    def calculate_job_progress(self, job_number):
        """
        Calculate progress for a job based on SavedReport data
        UPDATED: Support untuk many-to-many machines dan job types

        Returns: {
            'completed_steps': [...],
            'current_step_number': int,
            'progress_percentage': int,
            'is_completed': bool
        }
        """
        from apps.operators.models import SavedReport

        # Get all reports for this job
        reports = SavedReport.objects.filter(
            job_number=job_number
        ).order_by('end_time')

        # Get workflow steps
        workflow_steps = self.steps.all().order_by('step_number')
        total_steps = workflow_steps.count()

        if total_steps == 0:
            return {
                'completed_steps': [],
                'current_step_number': 0,
                'progress_percentage': 0,
                'is_completed': False,
                'next_step': None
            }

        # Match reports with workflow steps
        completed_steps = []
        completed_step_numbers = set()

        for report in reports:
            # Find matching workflow step
            for step in workflow_steps:
                matched = False

                # ========== UPDATED: Check M2M relationships ==========
                # Check if report matches this step
                if step.is_operator_step() and report.is_operator_job():
                    # Get all machine IDs for this step
                    machine_ids = list(
                        step.machines.values_list('id', flat=True))
                    # Check if report's machine is in the list
                    if report.machine_id in machine_ids:
                        matched = True

                elif step.is_non_operator_step() and report.is_non_operator_job():
                    # Get all job type IDs for this step
                    job_type_ids = list(
                        step.non_operator_job_types.values_list('id', flat=True))
                    # Check if report's job type is in the list
                    if report.non_operator_job_type_id in job_type_ids:
                        matched = True

                if matched and step.step_number not in completed_step_numbers:
                    completed_steps.append({
                        'step': step,
                        'report': report,
                        'step_number': step.step_number,
                        'completed_at': report.end_time,
                        'operator_name': report.operator_name,
                        'duration_minutes': report.durasi
                    })
                    completed_step_numbers.add(step.step_number)
                    break

        # Sort by step number
        completed_steps.sort(key=lambda x: x['step_number'])

        # Determine current step (next incomplete step)
        current_step_number = 1
        for step_num in range(1, total_steps + 1):
            if step_num not in completed_step_numbers:
                current_step_number = step_num
                break
        else:
            # All steps completed
            current_step_number = total_steps

        # Calculate progress
        progress_percentage = int((len(completed_steps) / total_steps) * 100)
        is_completed = len(completed_steps) == total_steps

        # Get next step
        next_step = None
        if not is_completed:
            next_step = workflow_steps.filter(
                step_number=current_step_number).first()

        return {
            'completed_steps': completed_steps,
            'current_step_number': current_step_number,
            'progress_percentage': progress_percentage,
            'is_completed': is_completed,
            'next_step': next_step,
            'total_steps': total_steps
        }


class ProductWorkflowStep(models.Model):
    """Model untuk step dalam workflow - UPDATED with Many-to-Many"""

    workflow = models.ForeignKey(
        ProductWorkflow,
        on_delete=models.CASCADE,
        related_name='steps'
    )
    step_number = models.IntegerField(
        help_text='Urutan step (1, 2, 3, ...)'
    )
    step_name = models.CharField(
        max_length=200,
        help_text='Nama station (contoh: Cutting, Printing, QC, Packing)'
    )

    # UPDATED: Many-to-Many untuk machines (bisa pilih beberapa mesin)
    machines = models.ManyToManyField(
        Machine,
        blank=True,
        related_name='workflow_steps',
        help_text='Pilih mesin-mesin yang bisa digunakan untuk step ini'
    )

    # UPDATED: Many-to-Many untuk non_operator_job_types
    non_operator_job_types = models.ManyToManyField(
        NonOperatorJobType,
        blank=True,
        related_name='workflow_steps',
        help_text='Pilih job types yang bisa digunakan untuk step ini'
    )

    notes = models.TextField(
        blank=True,
        null=True,
        help_text='Catatan untuk step ini'
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'product_workflow_steps'
        verbose_name = 'Product Workflow Step'
        verbose_name_plural = 'Product Workflow Steps'
        ordering = ['workflow', 'step_number']
        unique_together = ['workflow', 'step_number']

    def __str__(self):
        return f"Step {self.step_number}: {self.step_name}"

    def clean(self):
        """Validate that either machines OR non_operator_job_types is filled"""
        from django.core.exceptions import ValidationError

        # Note: Validation untuk M2M harus dilakukan setelah save
        # Ini akan di-handle di view level
        pass

    def is_operator_step(self):
        """Check if this is operator step (uses machines)"""
        return self.machines.exists()

    def is_non_operator_step(self):
        """Check if this is non-operator step"""
        return self.non_operator_job_types.exists()

    def get_station_names(self):
        """Get all station names (machines or job types)"""
        if self.is_operator_step():
            return ", ".join([m.machine_name for m in self.machines.all()])
        elif self.is_non_operator_step():
            return ", ".join([jt.job_type_name for jt in self.non_operator_job_types.all()])
        return "Unknown"

    def get_station_type(self):
        """Get station type"""
        if self.is_operator_step():
            return "operator"
        elif self.is_non_operator_step():
            return "non-operator"
        return "unknown"

    def get_machine_ids(self):
        """Get list of machine IDs for this step"""
        return list(self.machines.values_list('id', flat=True))

    def get_job_type_ids(self):
        """Get list of job type IDs for this step"""
        return list(self.non_operator_job_types.values_list('id', flat=True))


class JobWasteThreshold(models.Model):
    """Model untuk menyimpan threshold waste analysis per job per step"""

    job = models.ForeignKey(
        Job,
        on_delete=models.CASCADE,
        related_name='waste_thresholds',
        help_text='Job yang di-set threshold-nya'
    )

    workflow_step = models.ForeignKey(
        ProductWorkflowStep,
        on_delete=models.CASCADE,
        related_name='waste_thresholds',
        help_text='Step workflow yang di-set threshold-nya'
    )

    # Threshold configuration
    result_type = models.CharField(
        max_length=20,
        choices=[
            ('pel', 'Pel/Lembar'),
            ('unit', 'Unit/Pcs'),
            ('material', 'Material (Rim/Kg/Pack)'),
            ('meter', 'Meter'),
            ('box', 'Box/Karton'),
            ('other', 'Lainnya'),
        ],
        help_text='Tipe hasil yang diexpect untuk step ini'
    )

    threshold_value = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text='Nilai threshold'
    )

    threshold_unit = models.CharField(
        max_length=50,
        help_text='Satuan threshold (lembar, rim, pcs, kg, dll)'
    )

    # Special handling untuk tipe pel
    is_per_item = models.BooleanField(
        default=False,
        help_text='True jika threshold per item (untuk pel: per pel, untuk lainnya biasanya total)'
    )

    expected_item_count = models.IntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
        help_text='Expected jumlah item (misal: expected 3 pel). Opsional, untuk validation warning saja.'
    )

    notes = models.TextField(
        blank=True,
        null=True,
        help_text='Catatan untuk threshold ini'
    )

    # Metadata
    created_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_waste_thresholds'
    )

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'job_waste_thresholds'
        verbose_name = 'Job Waste Threshold'
        verbose_name_plural = 'Job Waste Thresholds'
        unique_together = ['job', 'workflow_step']
        ordering = ['job', 'workflow_step__step_number']
        indexes = [
            models.Index(fields=['job', 'workflow_step']),
            models.Index(fields=['result_type']),
        ]

    def __str__(self):
        return f"{self.job.job_number} - Step {self.workflow_step.step_number}: {self.threshold_value} {self.threshold_unit}"

    def get_display_threshold(self):
        """Get human-readable threshold display"""
        if self.is_per_item and self.result_type == 'pel':
            return f"{self.threshold_value:,.0f} {self.threshold_unit}/pel"
        else:
            return f"{self.threshold_value:,.0f} {self.threshold_unit}"

    def get_expected_total(self, actual_item_count=None):
        """
        Calculate expected total based on threshold

        Args:
            actual_item_count: Jumlah item actual (misal: jumlah pel dari report)

        Returns:
            Expected total value
        """
        if self.is_per_item and actual_item_count:
            return self.threshold_value * actual_item_count
        else:
            return self.threshold_value


class WorkDurationSettings(models.Model):
    """Global settings untuk target durasi kerja"""

    # Target durasi (dalam jam)
    monthly_target_hours = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=160.00,
        help_text='Target jam kerja per bulan (contoh: 160 jam)'
    )
    weekly_target_hours = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=40.00,
        help_text='Target jam kerja per minggu (contoh: 40 jam)'
    )

    # Threshold untuk warning (dalam persen)
    warning_threshold = models.IntegerField(
        default=80,
        help_text='Persentase warning (contoh: 80% dari target)',
        validators=[MinValueValidator(0), MaxValueValidator(100)]
    )

    # Metadata
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.SET_NULL,
        null=True,
        related_name='work_duration_settings_updates'
    )

    class Meta:
        db_table = 'work_duration_settings'
        verbose_name = 'Work Duration Setting'
        verbose_name_plural = 'Work Duration Settings'

    def __str__(self):
        return f"Monthly: {self.monthly_target_hours}h | Weekly: {self.weekly_target_hours}h"

    @classmethod
    def get_settings(cls):
        """Get or create settings instance"""
        settings, created = cls.objects.get_or_create(pk=1)
        return settings


class DailyWorkSchedule(models.Model):
    """Setting jam kerja per hari dalam seminggu"""

    DAY_CHOICES = [
        (0, 'Senin'),
        (1, 'Selasa'),
        (2, 'Rabu'),
        (3, 'Kamis'),
        (4, 'Jumat'),
        (5, 'Sabtu'),
        (6, 'Minggu'),
    ]

    day_of_week = models.IntegerField(
        choices=DAY_CHOICES,
        unique=True,
        help_text='Hari dalam seminggu (0=Senin, 6=Minggu)'
    )
    work_hours = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=8.00,
        help_text='Jam kerja untuk hari ini (contoh: 8.00 jam)',
        validators=[MinValueValidator(0), MaxValueValidator(24)]
    )
    is_work_day = models.BooleanField(
        default=True,
        help_text='Apakah hari ini hari kerja?'
    )

    class Meta:
        db_table = 'daily_work_schedules'
        verbose_name = 'Daily Work Schedule'
        verbose_name_plural = 'Daily Work Schedules'
        ordering = ['day_of_week']

    def __str__(self):
        return f"{self.get_day_of_week_display()}: {self.work_hours}h"

    @classmethod
    def get_weekly_hours(cls):
        """Calculate total hours per week"""
        return cls.objects.filter(is_work_day=True).aggregate(
            total=Sum('work_hours')
        )['total'] or 0

    @classmethod
    def initialize_defaults(cls):
        """Initialize default schedule (Senin-Jumat 8 jam)"""
        defaults = [
            (0, 8.00, True),   # Senin
            (1, 8.00, True),   # Selasa
            (2, 8.00, True),   # Rabu
            (3, 8.00, True),   # Kamis
            (4, 8.00, True),   # Jumat
            (5, 0.00, False),  # Sabtu
            (6, 0.00, False),  # Minggu
        ]

        for day, hours, is_work in defaults:
            cls.objects.get_or_create(
                day_of_week=day,
                defaults={'work_hours': hours, 'is_work_day': is_work}
            )


class ProductionInventory(models.Model):
    """
    Model untuk inventory item produksi
    Otomatis terisi dari Job yang berstatus FINISH
    """

    job = models.OneToOneField(
        Job,
        on_delete=models.CASCADE,
        related_name='inventory_item',
        primary_key=True
    )

    # Snapshot data saat item masuk inventory
    item_name = models.CharField(max_length=200)
    product_name = models.CharField(max_length=100, blank=True)

    # Stock tracking
    initial_quantity = models.IntegerField(
        default=0,
        help_text='Jumlah hasil produksi awal dari Job'
    )

    current_stock = models.IntegerField(
        default=0,
        help_text='Stok saat ini (berkurang saat ada pengambilan)'
    )

    # Pricing (dari Finance)
    unit_price = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True,
        help_text='HPP per unit (dari actual_hpp Job)'
    )

    total_value = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        help_text='Nilai total inventory (current_stock * unit_price)'
    )

    # Location tracking
    storage_location = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text='Lokasi penyimpanan (contoh: Area A, Area B)'
    )

    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_stock_update = models.DateTimeField(null=True, blank=True)

    # Notes
    notes = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'production_inventory'
        verbose_name = 'Production Inventory Item'
        verbose_name_plural = 'Production Inventory Items'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['current_stock']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f"{self.job.job_number} - {self.item_name}"

    def has_hpp(self):
        """Check if HPP sudah dihitung"""
        return self.unit_price is not None and self.unit_price > 0

    def calculate_total_value(self):
        """Calculate total inventory value"""
        if self.unit_price:
            return self.current_stock * self.unit_price
        return Decimal('0.00')

    def update_stock_from_job(self):
        """Update stock based on latest Job.hasil"""
        if self.job.hasil:
            # Hitung selisih hasil baru dengan initial
            difference = self.job.hasil - self.initial_quantity

            # Update initial dan current stock
            self.initial_quantity = self.job.hasil
            self.current_stock += difference  # Tambahkan selisih ke current stock

            # Update pricing jika ada
            if self.job.actual_hpp:
                self.unit_price = self.job.actual_hpp

            self.total_value = self.calculate_total_value()
            self.last_stock_update = timezone.now()
            self.save()


class StockMovement(models.Model):
    """
    Model untuk tracking semua pergerakan stock (IN/OUT)
    """

    MOVEMENT_TYPE_CHOICES = [
        ('IN', 'Stock In (Production)'),
        ('OUT', 'Stock Out (Pengambilan)'),
        ('ADJUSTMENT', 'Stock Adjustment'),
    ]

    inventory_item = models.ForeignKey(
        ProductionInventory,
        on_delete=models.CASCADE,
        related_name='movements'
    )

    movement_type = models.CharField(
        max_length=20, choices=MOVEMENT_TYPE_CHOICES)

    # Reference number (untuk batch pengambilan)
    reference_number = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text='Nomor referensi pengambilan/batch'
    )

    # Quantity
    quantity = models.IntegerField(
        validators=[MinValueValidator(1)],
        help_text='Jumlah yang diambil/ditambahkan'
    )

    # Stock sebelum dan sesudah movement
    stock_before = models.IntegerField(default=0)
    stock_after = models.IntegerField(default=0)

    # User info (siapa yang ambil/input)
    performed_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.SET_NULL,
        null=True,
        related_name='stock_movements'
    )

    # Keterangan
    notes = models.TextField(blank=True, null=True)

    # Timestamp
    movement_date = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'stock_movements'
        verbose_name = 'Stock Movement'
        verbose_name_plural = 'Stock Movements'
        ordering = ['-movement_date', '-created_at']
        indexes = [
            models.Index(fields=['movement_type']),
            models.Index(fields=['movement_date']),
            models.Index(fields=['reference_number']),
        ]

    def __str__(self):
        return f"{self.movement_type} - {self.inventory_item.job.job_number} - {self.quantity} pcs"


class StockOutBatch(models.Model):
    """
    Model untuk batch pengambilan barang
    Satu batch bisa mengambil dari beberapa job number sekaligus
    """

    batch_number = models.CharField(
        max_length=100,
        unique=True,
        help_text='Nomor referensi batch pengambilan'
    )

    # User yang melakukan pengambilan
    taken_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.SET_NULL,
        null=True,
        related_name='stock_out_batches'
    )

    # Metadata
    taken_date = models.DateTimeField(default=timezone.now)
    notes = models.TextField(blank=True, null=True)

    # Total items in batch
    total_items = models.IntegerField(default=0)
    total_quantity = models.IntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'stock_out_batches'
        verbose_name = 'Stock Out Batch'
        verbose_name_plural = 'Stock Out Batches'
        ordering = ['-taken_date']

    def __str__(self):
        return f"Batch {self.batch_number} - {self.total_items} items"
