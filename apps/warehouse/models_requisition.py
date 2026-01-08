"""
Models untuk workflow baru: General Requisition → Purchase Order → Incoming Goods → Job Requisition → Outgoing Goods
DITAMBAH: Indirect Requisition → Outgoing Goods (untuk FOH, Spare Parts, Consumables, Packaging)
"""
# manutrack/apps/warehouse/models_requisition.py
from django.db import models
from django.core.validators import MinValueValidator
from django.utils import timezone
from decimal import Decimal


# ============================================================
# GENERAL REQUISITION MODELS
# ============================================================

class GeneralRequisition(models.Model):
    """
    General Requisition - Permintaan Pengadaan Barang
    Dibuat oleh: admin_produksi, admin_gudang, head_maintenance, keuangan, staff_gudang
    Di-approve oleh: supervisor, setelah itu dibuat PO oleh staff_keuangan atau keuangan dan disubmit, baru harus di approve oleh manager, baru bisa diterima barangnya
    """

    JENIS_PERMINTAAN_CHOICES = [
        ('raw_material', 'Raw Material'),
        ('spareparts', 'Spare Part Mesin'),
    ]

    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('pending_approval', 'Pending Approval'),
        ('approved', 'Approved'),
        ('declined', 'Declined'),
        ('completed', 'Completed'),  # Setelah PO dibuat
    ]

    gr_number = models.CharField(
        max_length=50,
        unique=True,
        primary_key=True,
        help_text='Format: GR-25-0001'
    )

    jenis_permintaan = models.CharField(
        max_length=20,
        choices=JENIS_PERMINTAAN_CHOICES,
        help_text='Jenis permintaan pengadaan'
    )

    # Meta data pembuat
    created_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        related_name='created_grs',
        help_text='User yang membuat GR'
    )
    created_by_role = models.CharField(
        max_length=50,
        help_text='Role user saat membuat GR'
    )
    created_by_fullname = models.CharField(
        max_length=100,
        help_text='Full name user saat membuat GR'
    )

    # ✅ NEW: Digital Signatures
    submitter_signature = models.TextField(
        blank=True,
        null=True,
        help_text='Base64 encoded signature image from submit action'
    )

    supervisor_signature = models.TextField(
        blank=True,
        null=True,
        help_text='Base64 encoded signature image from supervisor approval'
    )

    # Approval workflow
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='draft'
    )

    approved_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='approved_grs',
        help_text='Supervisor yang approve'
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    approval_notes = models.TextField(blank=True)

    declined_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='declined_grs',
        help_text='Supervisor yang decline'
    )
    declined_at = models.DateTimeField(null=True, blank=True)
    decline_reason = models.TextField(blank=True)

    # Timestamps
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'warehouse_general_requisitions'
        verbose_name = 'General Requisition'
        verbose_name_plural = 'General Requisitions'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['jenis_permintaan']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f"{self.gr_number} - {self.get_jenis_permintaan_display()}"

    def get_total_items(self):
        """Get total number of items"""
        return self.items.count()

    def can_be_submitted(self):
        """Check if GR can be submitted for approval"""
        return self.status == 'draft' and self.items.exists()

    def can_be_approved(self):
        """Check if GR can be approved"""
        return self.status == 'pending_approval'

    def submit_for_approval(self):
        """Submit GR for approval"""
        if self.can_be_submitted():
            self.status = 'pending_approval'
            self.save()
            return True
        return False

    def approve(self, approved_by_user, notes=''):
        """Approve GR"""
        if self.can_be_approved():
            self.status = 'approved'
            self.approved_by = approved_by_user
            self.approved_at = timezone.now()
            self.approval_notes = notes
            self.save()
            return True
        return False

    def decline(self, declined_by_user, reason):
        """Decline GR"""
        if self.can_be_approved():
            self.status = 'declined'
            self.declined_by = declined_by_user
            self.declined_at = timezone.now()
            self.decline_reason = reason
            self.save()
            return True
        return False


class GeneralRequisitionItem(models.Model):
    """Detail items dalam General Requisition"""

    gr = models.ForeignKey(
        GeneralRequisition,
        on_delete=models.CASCADE,
        related_name='items'
    )

    item = models.ForeignKey(
        'Item',
        on_delete=models.PROTECT,
        related_name='gr_items'
    )

    quantity_requested = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
        help_text='Quantity yang diminta'
    )

    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'warehouse_gr_items'
        verbose_name = 'GR Item'
        verbose_name_plural = 'GR Items'
        ordering = ['created_at']

    def __str__(self):
        return f"{self.gr.gr_number} - {self.item.sku}"


# ============================================================
# PURCHASE ORDER MODELS (UPDATED - MANAGER ONLY APPROVAL)
# ============================================================

class PurchaseOrder(models.Model):
    """
    Purchase Order - Order Pembelian dari GR yang approved
    Dibuat oleh: staff_keuangan, keuangan
    Di-approve oleh: manager (1 level - CHANGED from supervisor)
    """

    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('pending_approval', 'Pending Manager Approval'),  # CHANGED
        ('approved', 'Approved by Manager'),  # CHANGED
        ('declined', 'Declined'),
        ('partial', 'Partial Received'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    po_number = models.CharField(
        max_length=50,
        unique=True,
        primary_key=True,
        help_text='Format: PO-25-0001'
    )

    gr = models.ForeignKey(
        GeneralRequisition,
        on_delete=models.PROTECT,
        related_name='purchase_orders',
        help_text='General Requisition yang menjadi dasar PO'
    )

    supplier = models.ForeignKey(
        'Supplier',
        on_delete=models.PROTECT,
        related_name='purchase_orders',
        help_text='Supplier yang dipilih'
    )

    po_date = models.DateField(
        help_text='Tanggal PO (bisa bulan lalu/depan)'
    )

    expected_delivery_date = models.DateField(
        null=True,
        blank=True,
        help_text='Estimasi tanggal pengiriman'
    )

    created_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        related_name='created_pos',
        help_text='Staff keuangan yang membuat PO'
    )

    status = models.CharField(
        max_length=30,  # INCREASED from 20 to 30
        choices=STATUS_CHOICES,
        default='draft'
    )

    approval_signature = models.TextField(
        blank=True,
        null=True,
        help_text='Base64 encoded signature image from approval action'
    )

    # CHANGED: Manager approval (not supervisor)
    approved_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='approved_pos',
        help_text='Manager yang approve'
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    approval_notes = models.TextField(blank=True)

    declined_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='declined_pos',
        help_text='Manager yang decline PO'
    )
    declined_at = models.DateTimeField(null=True, blank=True)
    decline_reason = models.TextField(blank=True)

    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'warehouse_purchase_orders'
        verbose_name = 'Purchase Order'
        verbose_name_plural = 'Purchase Orders'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['po_date']),
            models.Index(fields=['supplier']),
        ]

    def __str__(self):
        return f"{self.po_number} - {self.supplier.name}"

    def get_total_amount(self):
        from django.db.models import Sum, F
        total = self.items.aggregate(
            total=Sum(F('quantity_ordered') * F('unit_price'))
        )['total']
        return total or Decimal('0.00')

    def get_total_items(self):
        return self.items.count()

    def get_received_percentage(self):
        total_ordered = sum(float(item.quantity_ordered)
                            for item in self.items.all())
        total_received = sum(float(item.quantity_received)
                             for item in self.items.all())

        if total_ordered == 0:
            return 0

        return (total_received / total_ordered) * 100

    def is_fully_received(self):
        for item in self.items.all():
            if item.quantity_received < item.quantity_ordered:
                return False
        return True

    def update_completion_status(self):
        if self.is_fully_received():
            self.status = 'completed'
        elif self.get_received_percentage() > 0:
            self.status = 'partial'
        self.save()

    def can_be_submitted(self):
        return self.status == 'draft' and self.items.exists()

    def can_be_approved(self):
        return self.status == 'pending_approval'

    def submit_for_approval(self):
        if self.can_be_submitted():
            self.status = 'pending_approval'
            self.save()
            return True
        return False

    def approve(self, approved_by_user, notes=''):
        """Approve PO (Manager only)"""
        if self.can_be_approved():
            self.status = 'approved'
            self.approved_by = approved_by_user
            self.approved_at = timezone.now()
            self.approval_notes = notes
            self.save()
            return True
        return False

    def decline(self, declined_by_user, reason):
        """Decline PO (Manager only)"""
        if self.can_be_approved():
            self.status = 'declined'
            self.declined_by = declined_by_user
            self.declined_at = timezone.now()
            self.decline_reason = reason
            self.save()
            return True
        return False


class PurchaseOrderItem(models.Model):
    """Detail items dalam Purchase Order"""

    po = models.ForeignKey(
        PurchaseOrder,
        on_delete=models.CASCADE,
        related_name='items'
    )

    item = models.ForeignKey(
        'Item',
        on_delete=models.PROTECT,
        related_name='po_items'
    )

    quantity_ordered = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
        help_text='Quantity yang dipesan (dari GR)'
    )

    unit_price = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text='Harga per unit'
    )

    total_amount = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=0.00,
        help_text='Total: quantity * unit_price'
    )

    quantity_received = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        help_text='Quantity yang sudah diterima'
    )

    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'warehouse_po_items'
        verbose_name = 'PO Item'
        verbose_name_plural = 'PO Items'
        ordering = ['created_at']

    def __str__(self):
        return f"{self.po.po_number} - {self.item.sku}"

    def save(self, *args, **kwargs):
        self.total_amount = self.quantity_ordered * self.unit_price
        super().save(*args, **kwargs)

    def get_remaining_quantity(self):
        return self.quantity_ordered - self.quantity_received

    def is_fully_received(self):
        return self.quantity_received >= self.quantity_ordered


# ============================================================
# JOB REQUISITION MODELS (UPDATED - 2 LEVEL APPROVAL)
# ============================================================

class JobRequisition(models.Model):
    """
    Job Requisition - Permintaan Pengambilan Barang untuk Job
    Dibuat oleh: admin_produksi, head_maintenance, staff_sirkulasi, staff_produksi
    2-LEVEL APPROVAL:
      1. Supervisor approval
      2. Manager approval
    Diproses di: Outgoing Goods (setelah approved by manager)
    """

    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('pending_supervisor', 'Pending Supervisor Approval'),  # NEW
        ('approved_supervisor', 'Approved by Supervisor'),      # NEW
        ('rejected_supervisor', 'Rejected by Supervisor'),      # NEW
        ('pending_manager', 'Pending Manager Approval'),        # NEW
        ('approved', 'Approved by Manager'),                     # FINAL STATUS
        ('rejected', 'Rejected by Manager'),                     # FINAL REJECT
        ('processing', 'Processing'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    req_number = models.CharField(
        max_length=50,
        unique=True,
        primary_key=True,
        help_text='Format: REQ-25-0001'
    )

    job_number = models.ForeignKey(
        'admin_produksi.Job',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='job_requisitions',
        help_text='Job Number terkait'
    )

    manual_job_number = models.CharField(
        max_length=50,
        blank=True,
        help_text='Job number manual (superadmin only)'
    )

    created_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        related_name='created_job_reqs',
        help_text='User yang membuat requisition'
    )
    created_by_role = models.CharField(
        max_length=50,
        help_text='Role user saat membuat'
    )
    created_by_fullname = models.CharField(
        max_length=100,
        help_text='Full name user saat membuat'
    )

    # ✅ NEW: Digital Signatures
    submitter_signature = models.TextField(
        blank=True,
        null=True,
        help_text='Base64 encoded signature image from submit action'
    )

    supervisor_signature = models.TextField(
        blank=True,
        null=True,
        help_text='Base64 encoded signature image from supervisor approval'
    )

    manager_signature = models.TextField(
        blank=True,
        null=True,
        help_text='Base64 encoded signature image from manager approval'
    )

    status = models.CharField(
        max_length=30,  # INCREASED from 20 to 30
        choices=STATUS_CHOICES,
        default='draft'
    )

    # ===== LEVEL 1: SUPERVISOR APPROVAL =====
    supervisor_approved_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='supervisor_approved_job_reqs',
        help_text='Supervisor yang approve level 1'
    )
    supervisor_approved_at = models.DateTimeField(null=True, blank=True)
    supervisor_approval_notes = models.TextField(blank=True)

    supervisor_rejected_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='supervisor_rejected_job_reqs',
        help_text='Supervisor yang reject'
    )
    supervisor_rejected_at = models.DateTimeField(null=True, blank=True)
    supervisor_rejection_reason = models.TextField(blank=True)

    # ===== LEVEL 2: MANAGER APPROVAL =====
    manager_approved_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='manager_approved_job_reqs',
        help_text='Manager yang approve level 2'
    )
    manager_approved_at = models.DateTimeField(null=True, blank=True)
    manager_approval_notes = models.TextField(blank=True)

    manager_rejected_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='manager_rejected_job_reqs',
        help_text='Manager yang reject'
    )
    manager_rejected_at = models.DateTimeField(null=True, blank=True)
    manager_rejection_reason = models.TextField(blank=True)

    # ===== PROCESSING (di Outgoing Goods) =====
    processed_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='processed_job_reqs',
        help_text='Admin gudang yang memproses'
    )
    processed_at = models.DateTimeField(null=True, blank=True)

    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'warehouse_job_requisitions'
        verbose_name = 'Job Requisition'
        verbose_name_plural = 'Job Requisitions'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        job_ref = self.job_number.job_number if self.job_number else self.manual_job_number
        return f"{self.req_number} - Job: {job_ref}"

    def get_job_reference(self):
        if self.job_number:
            return self.job_number.job_number
        return self.manual_job_number or 'N/A'

    def get_total_items(self):
        return self.items.count()

    def can_be_submitted(self):
        return self.status == 'draft' and self.items.exists()

    def can_be_approved_by_supervisor(self):
        return self.status == 'pending_supervisor'

    def can_be_approved_by_manager(self):
        return self.status == 'pending_manager'

    def submit_for_approval(self):
        """Submit for supervisor approval (level 1)"""
        if self.can_be_submitted():
            self.status = 'pending_supervisor'
            self.save()
            return True
        return False

    def approve_by_supervisor(self, supervisor_user, notes=''):
        """Approve by supervisor (level 1) → go to manager"""
        if self.can_be_approved_by_supervisor():
            self.status = 'pending_manager'  # Go to manager approval
            self.supervisor_approved_by = supervisor_user
            self.supervisor_approved_at = timezone.now()
            self.supervisor_approval_notes = notes
            self.save()
            return True
        return False

    def reject_by_supervisor(self, supervisor_user, reason):
        """Reject by supervisor (level 1) → FINAL REJECT"""
        if self.can_be_approved_by_supervisor():
            self.status = 'rejected_supervisor'
            self.supervisor_rejected_by = supervisor_user
            self.supervisor_rejected_at = timezone.now()
            self.supervisor_rejection_reason = reason
            self.save()
            return True
        return False

    def approve_by_manager(self, manager_user, notes=''):
        """Approve by manager (level 2) → FINAL APPROVAL"""
        if self.can_be_approved_by_manager():
            self.status = 'approved'  # FINAL APPROVED STATUS
            self.manager_approved_by = manager_user
            self.manager_approved_at = timezone.now()
            self.manager_approval_notes = notes
            self.save()
            return True
        return False

    def reject_by_manager(self, manager_user, reason):
        """Reject by manager (level 2) → FINAL REJECT"""
        if self.can_be_approved_by_manager():
            self.status = 'rejected'  # FINAL REJECTED STATUS
            self.manager_rejected_by = manager_user
            self.manager_rejected_at = timezone.now()
            self.manager_rejection_reason = reason
            self.save()
            return True
        return False

    # Backward compatibility (deprecated, keep for safety)
    def approve(self, approved_by_user, notes=''):
        """DEPRECATED: Use approve_by_supervisor or approve_by_manager"""
        if self.can_be_approved_by_supervisor():
            return self.approve_by_supervisor(approved_by_user, notes)
        elif self.can_be_approved_by_manager():
            return self.approve_by_manager(approved_by_user, notes)
        return False

    def reject(self, rejected_by_user, reason):
        """DEPRECATED: Use reject_by_supervisor or reject_by_manager"""
        if self.can_be_approved_by_supervisor():
            return self.reject_by_supervisor(rejected_by_user, reason)
        elif self.can_be_approved_by_manager():
            return self.reject_by_manager(rejected_by_user, reason)
        return False


class JobRequisitionItem(models.Model):
    """Detail items dalam Job Requisition"""

    requisition = models.ForeignKey(
        JobRequisition,
        on_delete=models.CASCADE,
        related_name='items'
    )

    item = models.ForeignKey(
        'Item',
        on_delete=models.PROTECT,
        related_name='job_req_items'
    )

    batch = models.ForeignKey(
        'StockBatch',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='job_req_items'
    )

    quantity_requested = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
        help_text='Quantity yang diminta'
    )

    quantity_issued = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        help_text='Quantity yang dikeluarkan'
    )

    location = models.ForeignKey(
        'WarehouseLocation',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='job_req_items',
        help_text='Lokasi pengambilan (filled saat processing)'
    )

    unit_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        help_text='Unit cost dari stock (filled saat processing)'
    )

    total_cost = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=0.00,
        help_text='Total cost (filled saat processing)'
    )

    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'warehouse_job_req_items'
        verbose_name = 'Job Requisition Item'
        verbose_name_plural = 'Job Requisition Items'
        ordering = ['created_at']

    def __str__(self):
        return f"{self.requisition.req_number} - {self.item.sku}"

    def is_fully_issued(self):
        return self.quantity_issued >= self.quantity_requested

    def get_remaining_quantity(self):
        return self.quantity_requested - self.quantity_issued


# ============================================================
# INDIRECT REQUISITION MODELS (UPDATED - 2 LEVEL APPROVAL)
# ============================================================

class IndirectRequisition(models.Model):
    """
    Indirect Requisition - Permintaan Pengambilan Barang Indirect (Tanpa Job Number)
    Untuk: FOH Material, Spare Parts, Consumables, Packaging
    Dibuat oleh: admin_produksi, admin_gudang, head_maintenance, staff_gudang
    2-LEVEL APPROVAL:
      1. Supervisor approval
      2. Manager approval
    Diproses di: Outgoing Goods (setelah approved by manager)
    """

    CATEGORY_TYPE_CHOICES = [
        ('indirect_material', 'Indirect Material/FOH'),
        ('spare_parts', 'Spare Parts'),
        ('packaging', 'Packaging Material'),
        ('consumables', 'Consumables'),
    ]

    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('pending_supervisor', 'Pending Supervisor Approval'),  # NEW
        ('approved_supervisor', 'Approved by Supervisor'),      # NEW
        ('rejected_supervisor', 'Rejected by Supervisor'),      # NEW
        ('pending_manager', 'Pending Manager Approval'),        # NEW
        ('approved', 'Approved by Manager'),                     # FINAL STATUS
        ('rejected', 'Rejected by Manager'),                     # FINAL REJECT
        ('processing', 'Processing'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    req_number = models.CharField(
        max_length=50,
        unique=True,
        primary_key=True,
        help_text='Format: IRQ-25-0001'
    )

    category_type = models.CharField(
        max_length=30,
        choices=CATEGORY_TYPE_CHOICES,
        help_text='Tipe kategori material indirect'
    )

    issue_date = models.DateField(
        default=timezone.now,
        help_text='Tanggal permintaan'
    )
    period_month = models.IntegerField(
        help_text='Bulan periode (1-12) untuk alokasi biaya'
    )
    period_year = models.IntegerField(
        help_text='Tahun periode untuk alokasi biaya'
    )

    department = models.CharField(
        max_length=100,
        blank=True,
        help_text='Departemen/Cost Center yang menggunakan (optional)'
    )

    purpose = models.CharField(
        max_length=200,
        help_text='Tujuan penggunaan material indirect'
    )

    created_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        related_name='created_indirect_reqs',
        help_text='User yang membuat requisition'
    )
    created_by_role = models.CharField(
        max_length=50,
        help_text='Role user saat membuat'
    )
    created_by_fullname = models.CharField(
        max_length=100,
        help_text='Full name user saat membuat'
    )

    status = models.CharField(
        max_length=30,  # INCREASED from 20 to 30
        choices=STATUS_CHOICES,
        default='draft'
    )

    # ===== LEVEL 1: SUPERVISOR APPROVAL =====
    supervisor_approved_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='supervisor_approved_indirect_reqs',
        help_text='Supervisor yang approve level 1'
    )
    supervisor_approved_at = models.DateTimeField(null=True, blank=True)
    supervisor_approval_notes = models.TextField(blank=True)

    supervisor_rejected_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='supervisor_rejected_indirect_reqs',
        help_text='Supervisor yang reject'
    )
    supervisor_rejected_at = models.DateTimeField(null=True, blank=True)
    supervisor_rejection_reason = models.TextField(blank=True)

    # ===== LEVEL 2: MANAGER APPROVAL =====
    manager_approved_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='manager_approved_indirect_reqs',
        help_text='Manager yang approve level 2'
    )
    manager_approved_at = models.DateTimeField(null=True, blank=True)
    manager_approval_notes = models.TextField(blank=True)

    manager_rejected_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='manager_rejected_indirect_reqs',
        help_text='Manager yang reject'
    )
    manager_rejected_at = models.DateTimeField(null=True, blank=True)
    manager_rejection_reason = models.TextField(blank=True)

    # ===== PROCESSING (di Outgoing Goods) =====
    processed_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='processed_indirect_reqs',
        help_text='Admin gudang yang memproses'
    )
    processed_at = models.DateTimeField(null=True, blank=True)

    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'warehouse_indirect_requisitions'
        verbose_name = 'Indirect Requisition'
        verbose_name_plural = 'Indirect Requisitions'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['category_type']),
            models.Index(fields=['period_year', 'period_month']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f"{self.req_number} - {self.get_category_type_display()}"

    def get_period_display(self):
        months = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
        return f"{months[self.period_month]} {self.period_year}"

    def get_total_items(self):
        return self.items.count()

    def can_be_submitted(self):
        return self.status == 'draft' and self.items.exists()

    def can_be_approved_by_supervisor(self):
        return self.status == 'pending_supervisor'

    def can_be_approved_by_manager(self):
        return self.status == 'pending_manager'

    def submit_for_approval(self):
        """Submit for supervisor approval (level 1)"""
        if self.can_be_submitted():
            self.status = 'pending_supervisor'
            self.save()
            return True
        return False

    def approve_by_supervisor(self, supervisor_user, notes=''):
        """Approve by supervisor (level 1) → go to manager"""
        if self.can_be_approved_by_supervisor():
            self.status = 'pending_manager'  # Go to manager approval
            self.supervisor_approved_by = supervisor_user
            self.supervisor_approved_at = timezone.now()
            self.supervisor_approval_notes = notes
            self.save()
            return True
        return False

    def reject_by_supervisor(self, supervisor_user, reason):
        """Reject by supervisor (level 1) → FINAL REJECT"""
        if self.can_be_approved_by_supervisor():
            self.status = 'rejected_supervisor'
            self.supervisor_rejected_by = supervisor_user
            self.supervisor_rejected_at = timezone.now()
            self.supervisor_rejection_reason = reason
            self.save()
            return True
        return False

    def approve_by_manager(self, manager_user, notes=''):
        """Approve by manager (level 2) → FINAL APPROVAL"""
        if self.can_be_approved_by_manager():
            self.status = 'approved'  # FINAL APPROVED STATUS
            self.manager_approved_by = manager_user
            self.manager_approved_at = timezone.now()
            self.manager_approval_notes = notes
            self.save()
            return True
        return False

    def reject_by_manager(self, manager_user, reason):
        """Reject by manager (level 2) → FINAL REJECT"""
        if self.can_be_approved_by_manager():
            self.status = 'rejected'  # FINAL REJECTED STATUS
            self.manager_rejected_by = manager_user
            self.manager_rejected_at = timezone.now()
            self.manager_rejection_reason = reason
            self.save()
            return True
        return False

    # Backward compatibility (deprecated, keep for safety)
    def approve(self, approved_by_user, notes=''):
        """DEPRECATED: Use approve_by_supervisor or approve_by_manager"""
        if self.can_be_approved_by_supervisor():
            return self.approve_by_supervisor(approved_by_user, notes)
        elif self.can_be_approved_by_manager():
            return self.approve_by_manager(approved_by_user, notes)
        return False

    def reject(self, rejected_by_user, reason):
        """DEPRECATED: Use reject_by_supervisor or reject_by_manager"""
        if self.can_be_approved_by_supervisor():
            return self.reject_by_supervisor(rejected_by_user, reason)
        elif self.can_be_approved_by_manager():
            return self.reject_by_manager(rejected_by_user, reason)
        return False


class IndirectRequisitionItem(models.Model):
    """Detail items dalam Indirect Requisition"""

    requisition = models.ForeignKey(
        IndirectRequisition,
        on_delete=models.CASCADE,
        related_name='items'
    )

    item = models.ForeignKey(
        'Item',
        on_delete=models.PROTECT,
        related_name='indirect_req_items'
    )

    batch = models.ForeignKey(
        'StockBatch',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='indirect_req_items'
    )

    quantity_requested = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
        help_text='Quantity yang diminta'
    )

    quantity_issued = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        help_text='Quantity yang dikeluarkan'
    )

    location = models.ForeignKey(
        'WarehouseLocation',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='indirect_req_items',
        help_text='Lokasi pengambilan (filled saat processing)'
    )

    unit_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        help_text='Unit cost dari stock (filled saat processing)'
    )

    total_cost = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=0.00,
        help_text='Total cost (filled saat processing)'
    )

    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'warehouse_indirect_req_items'
        verbose_name = 'Indirect Requisition Item'
        verbose_name_plural = 'Indirect Requisition Items'
        ordering = ['created_at']

    def __str__(self):
        return f"{self.requisition.req_number} - {self.item.sku}"

    def is_fully_issued(self):
        return self.quantity_issued >= self.quantity_requested

    def get_remaining_quantity(self):
        return self.quantity_requested - self.quantity_issued
