# manutrack/apps/warehouse/models.py
from django.conf import settings
from .models_requisition import (
    GeneralRequisition,
    GeneralRequisitionItem,
    PurchaseOrder,
    PurchaseOrderItem,
    JobRequisition,
    JobRequisitionItem,
)
from django.db import models
from django.core.validators import MinValueValidator
from django.utils import timezone
from decimal import Decimal
from django.db.models import Sum, Avg, Count, Q, F


class ItemCategory(models.Model):
    """Kategori item yang fleksibel dan dinamis"""

    CATEGORY_TYPE_CHOICES = [
        ('direct_material', 'Direct Material'),
        ('indirect_material', 'Indirect/FOH'),
        ('spare_parts', 'Spare Parts'),
        ('packaging', 'Packaging Material'),
        ('consumables', 'Consumables'),
    ]

    code = models.CharField(max_length=20, unique=True,
                            help_text='Kode kategori (contoh: DM-PAPER)')
    name = models.CharField(max_length=100)
    category_type = models.CharField(
        max_length=30, choices=CATEGORY_TYPE_CHOICES)
    description = models.TextField(blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'warehouse_item_categories'
        verbose_name = 'Item Category'
        verbose_name_plural = 'Item Categories'
        ordering = ['name']

    def __str__(self):
        return f"{self.code} - {self.name}"


class Supplier(models.Model):
    """Master Supplier yang dinamis"""

    code = models.CharField(max_length=20, unique=True,
                            help_text='Kode supplier (contoh: SUP-001)')
    name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)

    # Performance tracking
    delivery_rating = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        default=0.00,
        validators=[MinValueValidator(0), MinValueValidator(10)],
        help_text='Rating pengiriman (0-10)'
    )
    quality_rating = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        default=0.00,
        validators=[MinValueValidator(0), MinValueValidator(10)],
        help_text='Rating kualitas (0-10)'
    )

    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'warehouse_suppliers'
        verbose_name = 'Supplier'
        verbose_name_plural = 'Suppliers'
        ordering = ['name']

    def __str__(self):
        return f"{self.code} - {self.name}"


class WarehouseLocation(models.Model):
    """Lokasi penyimpanan di gudang (Rak, Lorong, Bin)"""

    LOCATION_TYPE_CHOICES = [
        ('zone', 'Zone'),
        ('aisle', 'Aisle/Lorong'),
        ('rack', 'Rack/Rak'),
        ('bin', 'Bin/Slot'),
    ]

    code = models.CharField(max_length=30, unique=True,
                            help_text='Kode lokasi (contoh: A-01-R1-B05)')
    name = models.CharField(max_length=100)
    location_type = models.CharField(
        max_length=20, choices=LOCATION_TYPE_CHOICES)
    parent_location = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='sub_locations',
        help_text='Lokasi parent (misal: Rack parent-nya adalah Aisle)'
    )
    capacity = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text='Kapasitas maksimal (opsional, dalam m³ atau kg)'
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'warehouse_locations'
        verbose_name = 'Warehouse Location'
        verbose_name_plural = 'Warehouse Locations'
        ordering = ['code']

    def __str__(self):
        return f"{self.code} - {self.name}"

    def get_full_path(self):
        """Get full hierarchical path"""
        if self.parent_location:
            return f"{self.parent_location.get_full_path()} > {self.code}"
        return self.code


class Item(models.Model):
    """Master Item/SKU dengan UoM"""

    sku = models.CharField(max_length=50, unique=True,
                           primary_key=True, help_text='Stock Keeping Unit')
    name = models.CharField(max_length=200)
    category = models.ForeignKey(
        ItemCategory,
        on_delete=models.PROTECT,
        related_name='items'
    )
    description = models.TextField(blank=True)

    # Unit of Measure
    uom_purchase = models.CharField(
        max_length=20, help_text='Unit untuk pembelian (contoh: Rim, Ton, Kaleng)')
    uom_stock = models.CharField(
        max_length=20, help_text='Unit untuk penyimpanan')
    uom_usage = models.CharField(
        max_length=20, help_text='Unit untuk pemakaian')

    # Conversion factors (jika berbeda)
    purchase_to_stock_factor = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        default=1.0000,
        help_text='Konversi dari UoM pembelian ke UoM stock'
    )
    stock_to_usage_factor = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        default=1.0000,
        help_text='Konversi dari UoM stock ke UoM usage'
    )

    # Inventory control
    minimum_stock = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        help_text='Minimum stock level untuk notifikasi'
    )
    reorder_point = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        help_text='Reorder point'
    )

    # Default location
    default_location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='default_items'
    )

    # Batch/Lot tracking
    is_batch_tracked = models.BooleanField(
        default=False,
        help_text='Apakah item ini menggunakan batch/lot number?'
    )

    # Metadata
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'warehouse_items'
        verbose_name = 'Item'
        verbose_name_plural = 'Items'
        ordering = ['name']
        indexes = [
            models.Index(fields=['category']),
            models.Index(fields=['is_active']),
        ]

    def __str__(self):
        return f"{self.sku} - {self.name}"

    def get_current_stock(self):
        """Get current stock quantity"""
        from django.db.models import Sum
        total = self.stock_records.filter(is_active=True).aggregate(
            total=Sum('quantity_on_hand')
        )['total']
        return total or Decimal('0.00')

    def is_low_stock(self):
        """Check if current stock is below minimum"""
        return self.get_current_stock() < self.minimum_stock


class StockBatch(models.Model):
    """Batch/Lot tracking untuk item"""

    batch_number = models.CharField(max_length=50, unique=True)
    item = models.ForeignKey(
        Item, on_delete=models.CASCADE, related_name='batches')
    supplier = models.ForeignKey(
        Supplier, on_delete=models.SET_NULL, null=True, blank=True)

    manufacture_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)

    # Initial receipt info
    received_quantity = models.DecimalField(max_digits=15, decimal_places=2)
    received_date = models.DateTimeField(default=timezone.now)

    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'warehouse_stock_batches'
        verbose_name = 'Stock Batch'
        verbose_name_plural = 'Stock Batches'
        ordering = ['-received_date']

    def __str__(self):
        return f"{self.batch_number} - {self.item.name}"

    def get_remaining_quantity(self):
        """Get remaining quantity in this batch"""
        from django.db.models import Sum
        # Will be calculated from stock records
        return Decimal('0.00')  # Placeholder


class Stock(models.Model):
    """Current stock levels per item per location"""

    item = models.ForeignKey(
        Item, on_delete=models.CASCADE, related_name='stock_records')
    location = models.ForeignKey(
        WarehouseLocation, on_delete=models.CASCADE, related_name='stocks')
    batch = models.ForeignKey(
        StockBatch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='stock_records'
    )

    quantity_on_hand = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        help_text='Quantity available'
    )
    quantity_allocated = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        help_text='Quantity allocated to jobs'
    )

    # Valuation (untuk FIFO/Average calculation)
    unit_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        help_text='Cost per unit saat ini'
    )
    total_value = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=0.00,
        help_text='Total nilai stock (quantity * unit_cost)'
    )

    last_updated = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'warehouse_stocks'
        verbose_name = 'Stock'
        verbose_name_plural = 'Stocks'
        unique_together = [['item', 'location', 'batch']]
        indexes = [
            models.Index(fields=['item', 'location']),
            models.Index(fields=['last_updated']),
        ]

    def __str__(self):
        return f"{self.item.sku} @ {self.location.code}: {self.quantity_on_hand}"

    def get_available_quantity(self):
        """Get quantity available for allocation"""
        return self.quantity_on_hand - self.quantity_allocated

    def save(self, *args, **kwargs):
        # Auto-calculate total value
        self.total_value = self.quantity_on_hand * self.unit_cost
        super().save(*args, **kwargs)


class GoodsReceiptNote(models.Model):
    """
    Goods Receipt Note - PRINT DOCUMENT ONLY

    IMPORTANT - WORKFLOW EXPLANATION:
    ================================
    GRN adalah dokumen CETAK untuk keperluan administrasi gudang, bukan business logic.

    FLOW:
    1. Purchase Order (PO) created → harga ditentukan
    2. Incoming Goods Receive → Stock UPDATED di sini (weighted average calculated)
    3. GRN Generated → HANYA copy data dari PO untuk print dokumen

    GRN TIDAK:
    - ❌ Mengubah stock quantity
    - ❌ Menghitung weighted average cost
    - ❌ Update Stock model
    - ❌ Create StockTransaction

    GRN HANYA:
    - ✅ Copy data dari PO yang sudah completed
    - ✅ Generate nomor dokumen GRN
    - ✅ Untuk print dan dokumentasi
    - ✅ Backup dokumen jika PO hilang

    Stock sudah di-update di views_requisition.incoming_goods_receive()
    """

    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    # ✅ GUNAKAN grn_number sebagai PRIMARY KEY (konsisten dengan PO, Job, dll)
    grn_number = models.CharField(
        max_length=50,
        primary_key=True,  # ← PRIMARY KEY
        verbose_name='GRN Number'
    )

    purchase_order = models.ForeignKey(
        'PurchaseOrder',
        on_delete=models.PROTECT,
        related_name='grns',
        null=True,
        blank=True,
        verbose_name='Purchase Order'
    )
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name='grns'
    )
    receipt_date = models.DateField(verbose_name='Receipt Date')

    # Supplier documents reference
    supplier_invoice_number = models.CharField(
        max_length=100,
        blank=True,
        verbose_name='Supplier Invoice Number'
    )
    supplier_delivery_note = models.CharField(
        max_length=100,
        blank=True,
        verbose_name='Supplier Delivery Note'
    )

    notes = models.TextField(blank=True, verbose_name='Notes')

    # User tracking
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='received_grns',
        verbose_name='Received By'
    )

    # Status
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='draft'
    )

    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'warehouse_goodsreceiptnote'  # ← Explicitly set table name
        ordering = ['-created_at']
        verbose_name = 'Goods Receipt Note'
        verbose_name_plural = 'Goods Receipt Notes'

    def __str__(self):
        return f"GRN-{self.grn_number}"

    def get_total_items(self):
        """Get total number of items"""
        return self.items.count()

    def get_total_value(self):
        """Get total value of all items"""
        from django.db.models import Sum, F
        from decimal import Decimal

        return self.items.aggregate(
            total=Sum(F('quantity_received') * F('unit_cost'))
        )['total'] or Decimal('0.00')


class GRNItem(models.Model):
    """
    GRN Item - DOCUMENTATION ONLY

    IMPORTANT:
    ==========
    Class ini HANYA untuk menyimpan data dokumentasi penerimaan barang.
    TIDAK ada business logic untuk update stock di sini.

    Stock update dilakukan di: views_requisition.incoming_goods_receive()
    Weighted average calculated di: views_requisition.incoming_goods_receive()

    GRNItem hanya COPY data dari PurchaseOrderItem untuk keperluan print.
    """

    QUALITY_STATUS_CHOICES = [
        ('accepted', 'Accepted'),
        ('rejected', 'Rejected'),
        ('on_hold', 'On Hold'),
    ]

    grn = models.ForeignKey(
        GoodsReceiptNote,
        on_delete=models.CASCADE,
        related_name='items'
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.PROTECT,
        related_name='grn_items'
    )
    batch = models.ForeignKey(
        StockBatch,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='grn_items'
    )

    # Quantities (copied from PO for documentation)
    quantity_received = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        verbose_name='Quantity Received'
    )

    # Cost (copied from PO for documentation)
    unit_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        verbose_name='Unit Cost'
    )

    # Location info (where stock was placed)
    location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.PROTECT,
        related_name='grn_items',
        verbose_name='Storage Location'
    )

    # Quality control
    quality_status = models.CharField(
        max_length=20,
        choices=QUALITY_STATUS_CHOICES,
        default='accepted',
        verbose_name='Quality Status'
    )

    notes = models.TextField(blank=True, verbose_name='Notes')

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'warehouse_grnitem'  # ← Explicitly set table name
        ordering = ['item__name']
        verbose_name = 'GRN Item'
        verbose_name_plural = 'GRN Items'

    def __str__(self):
        return f"{self.grn.grn_number} - {self.item.sku}"

    @property
    def total_cost(self):
        """Calculate total cost for this line item"""
        return self.quantity_received * self.unit_cost


# DO NOT USE GOOD ISSUE DEPRECATED #

class GoodsIssue(models.Model):
    """Header untuk pengeluaran barang dari gudang"""

    gi_number = models.CharField(max_length=50, unique=True, primary_key=True)

    # CRITICAL: Link to Job Number
    job_number = models.ForeignKey(
        'admin_produksi.Job',
        on_delete=models.PROTECT,
        related_name='goods_issues',
        help_text='Job Number yang menggunakan material ini'
    )

    # Issue info
    issue_date = models.DateField(
        default=timezone.now,
        help_text='Tanggal pengeluaran barang'
    )

    # Requester (bisa operator/supervisor yang request)
    requested_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        related_name='requested_issues',
        null=True,
        blank=True,
        help_text='User yang request material'
    )

    # Issuer (warehouse admin yang mengeluarkan)
    issued_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        related_name='issued_gis',
        help_text='Warehouse admin yang mengeluarkan barang'
    )

    # Status
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('issued', 'Issued'),
        ('cancelled', 'Cancelled'),
    ]
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='draft')

    # Purpose/notes
    purpose = models.CharField(
        max_length=200,
        blank=True,
        help_text='Tujuan penggunaan material'
    )
    notes = models.TextField(blank=True)

    # Timestamps
    created_at = models.DateTimeField(default=timezone.now)
    issued_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'warehouse_gi'
        verbose_name = 'Goods Issue'
        verbose_name_plural = 'Goods Issues'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['job_number', 'issue_date']),
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return f"{self.gi_number} - Job: {self.job_number}"

    def get_total_items(self):
        """Get total number of items in this GI"""
        return self.items.count()

    def get_total_cost(self):
        """Get total cost of all items issued (untuk job costing)"""
        from django.db.models import Sum, F
        total = self.items.aggregate(
            total=Sum(F('quantity_issued') * F('unit_cost'))
        )['total']
        return total or Decimal('0.00')

    def complete_issue(self):
        """Mark GI as issued and update stock"""
        if self.status == 'issued':
            return

        # Update all stock records
        for gi_item in self.items.all():
            gi_item.update_stock()

        self.status = 'issued'
        self.issued_at = timezone.now()
        self.save()

# DO NOT USE DEPRECATED #


class GIItem(models.Model):
    """Detail items dalam GI"""

    gi = models.ForeignKey(
        GoodsIssue,
        on_delete=models.CASCADE,
        related_name='items'
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.PROTECT,
        related_name='gi_items'
    )

    # Batch tracking (untuk FIFO)
    batch = models.ForeignKey(
        StockBatch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='gi_items'
    )

    # Source location
    location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.PROTECT,
        related_name='gi_items',
        help_text='Lokasi asal barang'
    )

    # Quantities
    quantity_issued = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
        help_text='Quantity yang dikeluarkan (dalam UoM usage)'
    )

    # Costing (diambil dari stock record)
    unit_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        help_text='Unit cost dari stock (untuk job costing)'
    )
    total_cost = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=0.00,
        help_text='Total cost yang dibebankan ke job'
    )

    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'warehouse_gi_items'
        verbose_name = 'GI Item'
        verbose_name_plural = 'GI Items'
        ordering = ['created_at']

    def __str__(self):
        return f"{self.gi.gi_number} - {self.item.sku}"

    def save(self, *args, **kwargs):
        # Auto-calculate total cost
        self.total_cost = self.quantity_issued * self.unit_cost
        super().save(*args, **kwargs)

    def get_available_stock(self):
        """Get available stock for this item at location"""
        stock = Stock.objects.filter(
            item=self.item,
            location=self.location,
            batch=self.batch,
            is_active=True
        ).first()

        if stock:
            return stock.get_available_quantity()
        return Decimal('0.00')

    def update_stock(self):
        """Update stock record when GI is issued (mengurangi stock)"""
        # Convert quantity to stock UoM
        quantity_in_stock_uom = self.quantity_issued * self.item.stock_to_usage_factor

        # Get stock record
        try:
            stock = Stock.objects.get(
                item=self.item,
                location=self.location,
                batch=self.batch,
                is_active=True
            )
        except Stock.DoesNotExist:
            raise ValueError(
                f"Stock tidak ditemukan untuk {self.item.sku} di {self.location.code}")

        # Check availability
        if stock.get_available_quantity() < quantity_in_stock_uom:
            raise ValueError(
                f"Stock tidak cukup untuk {self.item.sku}. "
                f"Tersedia: {stock.get_available_quantity()}, Diminta: {quantity_in_stock_uom}"
            )

        # Get unit cost from stock for job costing
        self.unit_cost = stock.unit_cost
        self.save()

        # Reduce stock
        stock.quantity_on_hand -= quantity_in_stock_uom

        # If stock becomes zero, can optionally mark as inactive
        if stock.quantity_on_hand <= 0:
            stock.quantity_on_hand = Decimal('0.00')

        stock.save()

# manutrack/apps/warehouse/models.py


class StockTransaction(models.Model):
    """
    Ledger untuk semua transaksi stock movement.
    Mirip sistem SUNPLUS - mencatat setiap IN/OUT/RETURN/ADJUSTMENT.
    """

    TRANSACTION_TYPE_CHOICES = [
        # INCOMING
        ('incoming', 'Incoming Goods'),           # Dari PO
        ('return_from_production', 'Return from Production'),  # Return dari produksi
        ('adjustment_in', 'Adjustment In'),       # Stock adjustment (tambah)

        # OUTGOING
        ('outgoing_job', 'Outgoing - Job Material'),      # Untuk job (direct)
        ('outgoing_indirect', 'Outgoing - Indirect Material'),  # Untuk overhead
        ('adjustment_out', 'Adjustment Out'),     # Stock adjustment (kurang)

        # TRANSFER
        # Transfer antar lokasi (masuk)
        ('transfer_in', 'Transfer In'),
        # Transfer antar lokasi (keluar)
        ('transfer_out', 'Transfer Out'),
    ]

    # Unique transaction number
    transaction_number = models.CharField(
        max_length=50,
        unique=True,
        db_index=True,
        help_text='Format: TRX-YYYYMMDD-XXXX'
    )

    # Transaction info
    transaction_type = models.CharField(
        max_length=30,
        choices=TRANSACTION_TYPE_CHOICES,
        db_index=True
    )

    transaction_date = models.DateField(
        default=timezone.now,
        db_index=True
    )

    # Item & Location
    item = models.ForeignKey(
        'Item',
        on_delete=models.PROTECT,
        related_name='stock_transactions'
    )

    location = models.ForeignKey(
        'WarehouseLocation',
        on_delete=models.PROTECT,
        related_name='stock_transactions'
    )

    batch = models.ForeignKey(
        'StockBatch',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='stock_transactions'
    )

    # Quantity (positive for IN, negative for OUT)
    quantity = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        help_text='Positive = IN, Negative = OUT'
    )

    # UoM used in transaction
    uom = models.CharField(max_length=20)

    # Costing
    unit_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00
    )

    total_value = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=0.00
    )

    # Running balance (stock after transaction)
    balance_after = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        help_text='Stock quantity setelah transaksi ini'
    )

    # Reference to source document
    reference_type = models.CharField(
        max_length=50,
        help_text='Type of source document (GRN, GI, ProductionReturn, etc)'
    )

    reference_number = models.CharField(
        max_length=50,
        db_index=True,
        help_text='Number dari source document'
    )

    # Job tracking (for job-related transactions)
    job_number = models.ForeignKey(
        'admin_produksi.Job',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='stock_transactions',
        help_text='Job terkait (jika ada)'
    )

    # User tracking
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_transactions'
    )

    # Notes
    notes = models.TextField(blank=True)

    # Timestamps
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'warehouse_stock_transactions'
        verbose_name = 'Stock Transaction'
        verbose_name_plural = 'Stock Transactions'
        ordering = ['-transaction_date', '-created_at']
        indexes = [
            models.Index(fields=['item', 'transaction_date']),
            models.Index(fields=['location', 'transaction_date']),
            models.Index(fields=['transaction_type', 'transaction_date']),
            models.Index(fields=['reference_type', 'reference_number']),
            models.Index(fields=['job_number', 'transaction_date']),
        ]

    def __str__(self):
        return f"{self.transaction_number} - {self.get_transaction_type_display()}"

    def save(self, *args, **kwargs):
        # Auto-calculate total value
        self.total_value = abs(self.quantity) * self.unit_cost
        super().save(*args, **kwargs)

    @classmethod
    def generate_transaction_number(cls):
        """Generate unique transaction number: TRX-YYYYMMDD-XXXX"""
        from datetime import datetime
        today = datetime.now()
        prefix = f"TRX-{today.strftime('%Y%m%d')}"

        last_trx = cls.objects.filter(
            transaction_number__startswith=prefix
        ).order_by('-transaction_number').first()

        if last_trx:
            try:
                last_seq = int(last_trx.transaction_number.split('-')[-1])
                next_seq = last_seq + 1
            except:
                next_seq = 1
        else:
            next_seq = 1

        return f"{prefix}-{next_seq:04d}"

    @classmethod
    def log_incoming(cls, item, location, batch, quantity, unit_cost, reference_number, user, job=None, notes=''):
        """Log incoming transaction (PO, Return from Production)"""
        trx_number = cls.generate_transaction_number()

        # Determine transaction type
        if 'PR-' in reference_number:
            trx_type = 'return_from_production'
        else:
            trx_type = 'incoming'

        # Get current stock for balance
        from .models import Stock
        stock = Stock.objects.filter(
            item=item,
            location=location,
            batch=batch
        ).first()

        balance_after = (
            stock.quantity_on_hand if stock else Decimal('0.00')) + quantity

        return cls.objects.create(
            transaction_number=trx_number,
            transaction_type=trx_type,
            transaction_date=timezone.now().date(),
            item=item,
            location=location,
            batch=batch,
            quantity=quantity,  # Positive
            uom=item.uom_stock,
            unit_cost=unit_cost,
            balance_after=balance_after,
            reference_type=reference_number.split('-')[0],
            reference_number=reference_number,
            job_number=job,
            created_by=user,
            notes=notes
        )

    @classmethod
    def log_outgoing(cls, item, location, batch, quantity, unit_cost, reference_number, user, job=None, is_indirect=False, notes=''):
        """Log outgoing transaction (GI for Job or Indirect)"""
        trx_number = cls.generate_transaction_number()

        # Determine transaction type
        if is_indirect:
            trx_type = 'outgoing_indirect'
        else:
            trx_type = 'outgoing_job'

        # Get current stock for balance
        from .models import Stock
        stock = Stock.objects.filter(
            item=item,
            location=location,
            batch=batch
        ).first()

        balance_after = (
            stock.quantity_on_hand if stock else Decimal('0.00')) - quantity

        return cls.objects.create(
            transaction_number=trx_number,
            transaction_type=trx_type,
            transaction_date=timezone.now().date(),
            item=item,
            location=location,
            batch=batch,
            quantity=-quantity,  # Negative for OUT
            uom=item.uom_stock,
            unit_cost=unit_cost,
            balance_after=balance_after,
            reference_type=reference_number.split('-')[0],
            reference_number=reference_number,
            job_number=job,
            created_by=user,
            notes=notes
        )


# ============================================================
# UPDATED PRODUCTION RETURN MODELS
# ============================================================

class ProductionReturn(models.Model):
    """
    Return material dari produksi kembali ke gudang.
    Hanya untuk material yang berasal dari Job Requisition (direct material).
    Workflow: Draft → Pending Approval → Approved → Completed
    """

    return_number = models.CharField(
        max_length=50,
        unique=True,
        primary_key=True
    )

    # Link to Job Number (WAJIB - return hanya untuk job material)
    job_number = models.ForeignKey(
        'admin_produksi.Job',
        on_delete=models.PROTECT,
        related_name='production_returns',
        help_text='Job Number yang mengembalikan material'
    )

    # Return info
    return_date = models.DateField(
        default=timezone.now,
        help_text='Tanggal pengembalian material'
    )

    # Workflow users
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_returns',
        help_text='User yang membuat return (admin/staff produksi)'
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='approved_returns',
        help_text='Warehouse admin yang approve'
    )

    approved_at = models.DateTimeField(null=True, blank=True)

    rejected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='rejected_returns'
    )

    rejected_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)

    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='completed_returns',
        help_text='User yang complete return'
    )

    completed_at = models.DateTimeField(null=True, blank=True)

    # Status workflow
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('pending_approval', 'Pending Approval'),
        ('approved', 'Approved'),
        ('completed', 'Completed'),
        ('rejected', 'Rejected'),
        ('cancelled', 'Cancelled'),
    ]
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='draft',
        db_index=True
    )

    # Reason for return
    return_reason = models.CharField(
        max_length=200,
        blank=True,
        help_text='Alasan pengembalian (kelebihan material, salah ambil, dll)'
    )

    notes = models.TextField(blank=True)
    approval_notes = models.TextField(blank=True)

    # Timestamps
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'warehouse_production_return'
        verbose_name = 'Production Return'
        verbose_name_plural = 'Production Returns'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['job_number', 'return_date']),
            models.Index(fields=['status', 'created_at']),
        ]

    def __str__(self):
        return f"{self.return_number} - Job: {self.job_number.job_number}"

    def get_total_items(self):
        """Get total number of items returned"""
        return self.items.count()

    def get_total_cost_reduction(self):
        """Get total cost reduction for the job (credit back to job)"""
        from django.db.models import Sum, F
        total = self.items.aggregate(
            total=Sum(F('quantity_returned') * F('unit_cost'))
        )['total']
        return total or Decimal('0.00')

    def can_be_submitted(self):
        """Check if return can be submitted for approval"""
        return self.status == 'draft' and self.items.exists()

    def can_be_approved(self):
        """Check if return can be approved"""
        return self.status == 'pending_approval'

    def can_be_completed(self):
        """Check if return can be completed"""
        return self.status == 'approved'

    def submit_for_approval(self):
        """Submit return for approval"""
        if not self.can_be_submitted():
            raise ValueError("Return cannot be submitted in current state")

        self.status = 'pending_approval'
        self.save()

    def approve(self, approved_by, notes=''):
        """Approve return"""
        if not self.can_be_approved():
            raise ValueError("Return cannot be approved in current state")

        self.status = 'approved'
        self.approved_by = approved_by
        self.approved_at = timezone.now()
        self.approval_notes = notes
        self.save()

    def reject(self, rejected_by, reason):
        """Reject return"""
        if self.status != 'pending_approval':
            raise ValueError("Only pending returns can be rejected")

        self.status = 'rejected'
        self.rejected_by = rejected_by
        self.rejected_at = timezone.now()
        self.rejection_reason = reason
        self.save()

    def complete_return(self, completed_by):
        """
        Mark return as completed and update stock (add back).
        Log to StockTransaction ledger.
        """
        if not self.can_be_completed():
            raise ValueError("Return cannot be completed in current state")

        from django.db import transaction

        with transaction.atomic():
            # Update all stock records and log transactions
            for return_item in self.items.all():
                return_item.update_stock()

                # Log to transaction ledger
                StockTransaction.log_incoming(
                    item=return_item.item,
                    location=return_item.location,
                    batch=return_item.batch,
                    quantity=return_item.quantity_in_stock_uom(),
                    unit_cost=return_item.unit_cost,
                    reference_number=self.return_number,
                    user=completed_by,
                    job=self.job_number,
                    notes=f"Return from production - {return_item.get_condition_display()}"
                )

            self.status = 'completed'
            self.completed_by = completed_by
            self.completed_at = timezone.now()
            self.save()


class ProductionReturnItem(models.Model):
    """Detail items dalam Production Return"""

    production_return = models.ForeignKey(
        ProductionReturn,
        on_delete=models.CASCADE,
        related_name='items'
    )

    item = models.ForeignKey(
        'Item',
        on_delete=models.PROTECT,
        related_name='return_items'
    )

    # Link to original JobRequisitionItem (untuk traceability)
    # Note: original_gi_item deprecated, gunakan JobRequisition tracking
    original_gi_item = models.ForeignKey(
        'GIItem',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='returned_items',
        help_text='DEPRECATED: GI Item asli (legacy support only)'
    )

    # Batch tracking (ambil dari JobRequisition)
    batch = models.ForeignKey(
        'StockBatch',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='return_items'
    )

    # Return to location
    location = models.ForeignKey(
        'WarehouseLocation',
        on_delete=models.PROTECT,
        related_name='return_items',
        help_text='Lokasi penyimpanan kembali'
    )

    # Quantities
    quantity_returned = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
        help_text='Quantity yang dikembalikan (dalam UoM usage)'
    )

    # Costing (ambil dari JobRequisitionItem - FIFO)
    unit_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        help_text='Unit cost dari JobRequisition asli (FIFO)'
    )

    total_cost = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=0.00,
        help_text='Total cost yang dikurangi dari job'
    )

    # Condition of returned material
    CONDITION_CHOICES = [
        ('good', 'Good Condition - Dapat digunakan kembali'),
        ('damaged', 'Damaged - Rusak/tidak dapat digunakan'),
        ('expired', 'Expired - Kadaluarsa'),
    ]
    condition = models.CharField(
        max_length=20,
        choices=CONDITION_CHOICES,
        default='good'
    )

    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'warehouse_production_return_items'
        verbose_name = 'Production Return Item'
        verbose_name_plural = 'Production Return Items'
        ordering = ['created_at']

    def __str__(self):
        return f"{self.production_return.return_number} - {self.item.sku}"

    def save(self, *args, **kwargs):
        # Auto-calculate total cost
        self.total_cost = self.quantity_returned * self.unit_cost
        super().save(*args, **kwargs)

    def quantity_in_stock_uom(self):
        """Convert quantity to stock UoM"""
        return self.quantity_returned * self.item.stock_to_usage_factor

    def update_stock(self):
        """
        Update stock record when return is completed (menambah stock).
        Use weighted average for unit cost calculation.
        """
        from .models import Stock

        # Convert quantity to stock UoM
        quantity_in_stock_uom = self.quantity_in_stock_uom()

        # Get or create stock record
        stock, created = Stock.objects.get_or_create(
            item=self.item,
            location=self.location,
            batch=self.batch,
            defaults={
                'quantity_on_hand': Decimal('0.00'),
                'quantity_allocated': Decimal('0.00'),
                'unit_cost': self.unit_cost,
                'total_value': Decimal('0.00'),
            }
        )

        # Calculate new weighted average cost
        old_value = stock.total_value
        old_qty = stock.quantity_on_hand

        new_qty = old_qty + quantity_in_stock_uom
        return_value = quantity_in_stock_uom * self.unit_cost
        new_value = old_value + return_value

        # Update stock
        stock.quantity_on_hand = new_qty

        if new_qty > 0:
            stock.unit_cost = new_value / new_qty
            stock.total_value = new_value

        stock.save()


class IndirectMaterialIssue(models.Model):
    """
    Pengeluaran material indirect (FOH, Spare Parts, Consumables, Packaging)
    yang tidak terkait dengan Job Number tertentu.

    Digunakan untuk tracking material overhead yang akan dialokasikan
    ke job-job yang selesai dalam periode tertentu.
    """

    issue_number = models.CharField(
        max_length=50, unique=True, primary_key=True)

    # Period tracking untuk alokasi biaya nanti
    issue_date = models.DateField(
        default=timezone.now,
        help_text='Tanggal pengeluaran material'
    )
    period_month = models.IntegerField(
        help_text='Bulan periode (1-12) untuk alokasi biaya'
    )
    period_year = models.IntegerField(
        help_text='Tahun periode untuk alokasi biaya'
    )

    # Department/Cost Center (optional)
    department = models.CharField(
        max_length=100,
        blank=True,
        help_text='Departemen/Cost Center yang menggunakan (optional)'
    )

    # Category type untuk filtering
    CATEGORY_TYPE_CHOICES = [
        ('indirect_material', 'Indirect Material/FOH'),
        ('spare_parts', 'Spare Parts'),
        ('packaging', 'Packaging Material'),
        ('consumables', 'Consumables'),
    ]
    category_type = models.CharField(
        max_length=30,
        choices=CATEGORY_TYPE_CHOICES,
        help_text='Tipe kategori material'
    )

    # Who issued
    issued_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        related_name='issued_indirect_materials',
        help_text='Warehouse admin yang mengeluarkan barang'
    )

    # Status
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('issued', 'Issued'),
        ('cancelled', 'Cancelled'),
    ]
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='draft')

    # Purpose/notes
    purpose = models.CharField(
        max_length=200,
        help_text='Tujuan penggunaan material indirect'
    )
    notes = models.TextField(blank=True)

    # Timestamps
    created_at = models.DateTimeField(default=timezone.now)
    issued_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'warehouse_indirect_material_issue'
        verbose_name = 'Indirect Material Issue'
        verbose_name_plural = 'Indirect Material Issues'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['period_year', 'period_month']),
            models.Index(fields=['status']),
            models.Index(fields=['issue_date']),
            models.Index(fields=['category_type']),
        ]

    def __str__(self):
        return f"{self.issue_number} - {self.get_period_display()}"

    def get_period_display(self):
        """Get formatted period display"""
        months = ['', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
        return f"{months[self.period_month]} {self.period_year}"

    def get_total_items(self):
        """Get total number of items in this issue"""
        return self.items.count()

    def get_total_cost(self):
        """Get total cost of all items issued"""
        from django.db.models import Sum, F
        total = self.items.aggregate(
            total=Sum(F('quantity_issued') * F('unit_cost'))
        )['total']
        return total or Decimal('0.00')

    def complete_issue(self):
        """Mark issue as issued and update stock"""
        if self.status == 'issued':
            return

        # Update all stock records
        for issue_item in self.items.all():
            issue_item.update_stock()

        self.status = 'issued'
        self.issued_at = timezone.now()
        self.save()


class IndirectMaterialIssueItem(models.Model):
    """Detail items dalam Indirect Material Issue"""

    indirect_issue = models.ForeignKey(
        IndirectMaterialIssue,
        on_delete=models.CASCADE,
        related_name='items'
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.PROTECT,
        related_name='indirect_issue_items'
    )

    # Batch tracking (untuk FIFO)
    batch = models.ForeignKey(
        StockBatch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='indirect_issue_items'
    )

    # Source location
    location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.PROTECT,
        related_name='indirect_issue_items',
        help_text='Lokasi asal barang'
    )

    # Quantities
    quantity_issued = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
        help_text='Quantity yang dikeluarkan'
    )

    # Costing (diambil dari stock record)
    unit_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0.00,
        help_text='Unit cost dari stock (untuk cost tracking)'
    )
    total_cost = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=0.00,
        help_text='Total cost untuk finance'
    )

    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'warehouse_indirect_material_issue_items'
        verbose_name = 'Indirect Material Issue Item'
        verbose_name_plural = 'Indirect Material Issue Items'
        ordering = ['created_at']

    def __str__(self):
        return f"{self.indirect_issue.issue_number} - {self.item.sku}"

    def save(self, *args, **kwargs):
        # Auto-calculate total cost
        self.total_cost = self.quantity_issued * self.unit_cost
        super().save(*args, **kwargs)

    def get_available_stock(self):
        """Get available stock for this item at location"""
        stock = Stock.objects.filter(
            item=self.item,
            location=self.location,
            batch=self.batch,
            is_active=True
        ).first()

        if stock:
            return stock.get_available_quantity()
        return Decimal('0.00')

    def update_stock(self):
        """Update stock record when issue is completed (mengurangi stock)"""
        # Convert quantity to stock UoM
        quantity_in_stock_uom = self.quantity_issued * self.item.stock_to_usage_factor

        # Get stock record
        try:
            stock = Stock.objects.get(
                item=self.item,
                location=self.location,
                batch=self.batch,
                is_active=True
            )
        except Stock.DoesNotExist:
            raise ValueError(
                f"Stock tidak ditemukan untuk {self.item.sku} di {self.location.code}")

        # Check availability
        if stock.get_available_quantity() < quantity_in_stock_uom:
            raise ValueError(
                f"Stock tidak cukup untuk {self.item.sku}. "
                f"Tersedia: {stock.get_available_quantity()}, Diminta: {quantity_in_stock_uom}"
            )

        # Get unit cost from stock
        self.unit_cost = stock.unit_cost
        self.save()

        # Reduce stock
        stock.quantity_on_hand -= quantity_in_stock_uom

        # If stock becomes zero, can optionally mark as inactive
        if stock.quantity_on_hand <= 0:
            stock.quantity_on_hand = Decimal('0.00')

        stock.save()


# ============================================================
# STOCK ADJUSTMENT MODELS - UPDATED FOR NEW WORKFLOW
# ============================================================
# Integration dengan StockTransaction Ledger untuk complete audit trail
# Support SUNPLUS-style reporting dengan precision costing


class StockAdjustment(models.Model):
    """
    Stock Adjustment untuk mengoreksi perbedaan antara stock sistem dan fisik.

    Use Cases:
    1. Physical stock opname/count (perbedaan sistem vs fisik)
    2. Koreksi kesalahan input
    3. Material hilang/rusak yang tidak terdokumentasi
    4. Material ditemukan yang tidak tercatat
    5. Damage/expired write-off

    CRITICAL RULES:
    - Hanya SUPERADMIN yang bisa create & approve
    - Harga WAJIB input manual (tidak auto-calculate)
    - Semua adjustment LOG ke StockTransaction ledger
    - Full audit trail untuk financial reporting
    - Terintegrasi dengan SUNPLUS-style stock card

    Workflow: Draft → Pending Approval → Approved (by another superadmin)
    """

    ADJUSTMENT_TYPE_CHOICES = [
        ('physical_count', 'Physical Stock Count/Opname'),
        ('loss', 'Loss/Hilang'),
        ('damage', 'Damage/Rusak'),
        ('found', 'Found/Ditemukan'),
        ('theft', 'Theft/Pencurian'),
        ('expiry', 'Expiry/Kadaluarsa'),
        ('system_error', 'System Error Correction'),
        ('transfer', 'Location Transfer'),
        ('other', 'Other/Lainnya'),
    ]

    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('pending_approval', 'Pending Approval'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('cancelled', 'Cancelled'),
    ]

    adjustment_number = models.CharField(
        max_length=50,
        unique=True,
        primary_key=True,
        help_text='Format: ADJ-YYYYMMDD-XXXX'
    )

    adjustment_date = models.DateField(
        default=timezone.now,
        help_text='Tanggal adjustment dilakukan'
    )

    adjustment_type = models.CharField(
        max_length=30,
        choices=ADJUSTMENT_TYPE_CHOICES,
        help_text='Tipe adjustment'
    )

    # Reference information
    reference_number = models.CharField(
        max_length=100,
        blank=True,
        help_text='Nomor referensi eksternal (BA stock opname, dll)'
    )

    # Reason dan investigation (MANDATORY)
    reason = models.TextField(
        help_text='Alasan DETAIL kenapa perlu adjustment (WAJIB diisi lengkap)'
    )

    investigation_notes = models.TextField(
        blank=True,
        help_text='Catatan hasil investigasi internal (untuk management review)'
    )

    # Workflow
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='draft',
        db_index=True
    )

    # User tracking - SUPERADMIN ONLY
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_adjustments',
        help_text='Superadmin yang membuat adjustment'
    )

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='approved_adjustments',
        help_text='Superadmin yang approve (harus berbeda dari creator)'
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    rejected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='rejected_adjustments',
        help_text='Superadmin yang reject'
    )
    rejected_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)

    # Timestamps
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'warehouse_stock_adjustments'
        verbose_name = 'Stock Adjustment'
        verbose_name_plural = 'Stock Adjustments'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['adjustment_date', '-created_at']),
            models.Index(fields=['status', '-created_at']),
            models.Index(fields=['adjustment_type']),
        ]

    def __str__(self):
        return f"{self.adjustment_number} - {self.get_adjustment_type_display()}"

    def get_total_items(self):
        """Get total number of items in this adjustment"""
        return self.items.count()

    def get_total_value_impact(self):
        """
        Get total value impact (positive or negative).
        Positive = nilai inventory bertambah
        Negative = nilai inventory berkurang
        """
        from django.db.models import Sum
        total = self.items.aggregate(
            total=Sum('total_value_impact')
        )['total']
        return total or Decimal('0.00')

    def get_items_increase_count(self):
        """Count items dengan quantity increase"""
        return self.items.filter(quantity_difference__gt=0).count()

    def get_items_decrease_count(self):
        """Count items dengan quantity decrease"""
        return self.items.filter(quantity_difference__lt=0).count()

    def can_be_submitted(self):
        """Check if adjustment can be submitted"""
        return self.status == 'draft' and self.items.exists()

    def can_be_approved(self):
        """Check if adjustment can be approved"""
        return self.status == 'pending_approval'

    def submit_for_approval(self):
        """Submit adjustment for approval by another superadmin"""
        if self.can_be_submitted():
            self.status = 'pending_approval'
            self.save()
            return True
        return False

    def approve(self, approved_by_user):
        """
        Approve adjustment dan update stock records.
        CRITICAL: This changes actual stock levels & logs to transaction ledger!

        Rules:
        - Approver must be different from creator (4-eyes principle)
        - All items will be applied to stock
        - Transactions logged to StockTransaction ledger
        """
        if not self.can_be_approved():
            raise ValueError("Adjustment cannot be approved in current status")

        # 4-eyes principle: approver harus berbeda dari creator
        if approved_by_user == self.created_by:
            raise ValueError(
                "Approver must be different from creator (4-eyes principle)")

        from django.db import transaction as db_transaction

        with db_transaction.atomic():
            # Apply all adjustment items
            for adj_item in self.items.all():
                adj_item.apply_adjustment()

                # Log to StockTransaction ledger
                adj_item.log_to_transaction_ledger(approved_by_user)

            # Update status
            self.status = 'approved'
            self.approved_by = approved_by_user
            self.approved_at = timezone.now()
            self.save()

        return True

    def reject(self, rejected_by_user, reason):
        """Reject adjustment with reason"""
        if not self.can_be_approved():
            raise ValueError("Adjustment cannot be rejected in current status")

        self.status = 'rejected'
        self.rejected_by = rejected_by_user
        self.rejected_at = timezone.now()
        self.rejection_reason = reason
        self.save()

        return True


class StockAdjustmentItem(models.Model):
    """
    Detail item dalam Stock Adjustment.
    Mencatat perbedaan antara quantity sistem vs fisik/corrected.

    IMPORTANT:
    - Unit cost MUST be input manually by superadmin
    - Tidak auto-calculate dari stock (untuk transparency & audit)
    - Support weighted average costing untuk stock update
    """

    adjustment = models.ForeignKey(
        StockAdjustment,
        on_delete=models.CASCADE,
        related_name='items'
    )

    item = models.ForeignKey(
        'Item',
        on_delete=models.PROTECT,
        related_name='adjustment_items'
    )

    location = models.ForeignKey(
        'WarehouseLocation',
        on_delete=models.PROTECT,
        related_name='adjustment_items',
        help_text='Lokasi stock yang di-adjust'
    )

    batch = models.ForeignKey(
        'StockBatch',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='adjustment_items'
    )

    # Quantities
    quantity_system = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        help_text='Quantity di sistem sebelum adjustment (current stock)'
    )

    quantity_physical = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        help_text='Quantity setelah adjustment (hasil count/correction)'
    )

    quantity_difference = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        help_text='Selisih: physical - system (+ untuk tambah, - untuk kurang)'
    )

    # Costing - MANUAL INPUT by superadmin
    unit_cost = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text='Unit cost untuk adjustment (INPUT MANUAL, tidak auto-calculate)'
    )

    total_value_impact = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        help_text='Impact ke nilai inventory: difference * unit_cost'
    )

    # Additional info
    notes = models.TextField(
        blank=True,
        help_text='Catatan khusus untuk item ini'
    )

    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'warehouse_stock_adjustment_items'
        verbose_name = 'Stock Adjustment Item'
        verbose_name_plural = 'Stock Adjustment Items'
        ordering = ['created_at']
        unique_together = [['adjustment', 'item', 'location', 'batch']]

    def __str__(self):
        return f"{self.adjustment.adjustment_number} - {self.item.sku}"

    def save(self, *args, **kwargs):
        """Auto-calculate difference and value impact"""
        self.quantity_difference = self.quantity_physical - self.quantity_system
        self.total_value_impact = self.quantity_difference * self.unit_cost
        super().save(*args, **kwargs)

    def get_adjustment_direction(self):
        """Get whether this is increase, decrease, or no change"""
        if self.quantity_difference > 0:
            return 'increase'
        elif self.quantity_difference < 0:
            return 'decrease'
        return 'no_change'

    def apply_adjustment(self):
        """
        Apply this adjustment to actual stock record.
        CRITICAL: This method changes real stock levels!

        Uses WEIGHTED AVERAGE for unit cost calculation:
        - If quantity increases: add value at adjustment unit cost
        - If quantity decreases: remove quantity at current stock unit cost
        - Final unit cost = total value / total quantity

        Should only be called when adjustment is approved.
        """
        from .models import Stock

        # Get or create stock record
        stock, created = Stock.objects.get_or_create(
            item=self.item,
            location=self.location,
            batch=self.batch,
            defaults={
                'quantity_on_hand': Decimal('0.00'),
                'quantity_allocated': Decimal('0.00'),
                'unit_cost': self.unit_cost,
                'total_value': Decimal('0.00'),
            }
        )

        # Calculate weighted average
        old_quantity = stock.quantity_on_hand
        old_value = stock.total_value

        # Apply adjustment
        new_quantity = self.quantity_physical

        if self.quantity_difference > 0:
            # INCREASE: Add value at adjustment unit cost
            adjustment_value = abs(self.quantity_difference) * self.unit_cost
            new_value = old_value + adjustment_value
        elif self.quantity_difference < 0:
            # DECREASE: Remove value proportionally
            if old_quantity > 0:
                # Use current stock unit cost for removal
                adjustment_value = abs(
                    self.quantity_difference) * stock.unit_cost
                new_value = old_value - adjustment_value
            else:
                new_value = Decimal('0.00')
        else:
            # NO CHANGE
            new_value = old_value

        # Update stock
        stock.quantity_on_hand = new_quantity
        stock.total_value = max(new_value, Decimal(
            '0.00'))  # Prevent negative value

        # Recalculate unit cost (weighted average)
        if stock.quantity_on_hand > 0:
            stock.unit_cost = stock.total_value / stock.quantity_on_hand
        else:
            stock.unit_cost = self.unit_cost  # Use adjustment cost as base

        stock.save()

        return {
            'old_quantity': old_quantity,
            'new_quantity': stock.quantity_on_hand,
            'difference': self.quantity_difference,
            'old_value': old_value,
            'new_value': stock.total_value,
        }

    def log_to_transaction_ledger(self, approved_by_user):
        """
        Log adjustment to StockTransaction ledger for complete audit trail.

        Transaction type:
        - adjustment_in: jika quantity bertambah
        - adjustment_out: jika quantity berkurang
        """
        from .models import StockTransaction

        if self.quantity_difference == 0:
            return None  # No transaction if no change

        # Determine transaction type
        if self.quantity_difference > 0:
            transaction_type = 'adjustment_in'
            quantity = abs(self.quantity_difference)  # Positive
        else:
            transaction_type = 'adjustment_out'
            quantity = -abs(self.quantity_difference)  # Negative

        # Generate transaction number
        trx_number = StockTransaction.generate_transaction_number()

        # Get balance after (from updated stock)
        from .models import Stock
        stock = Stock.objects.filter(
            item=self.item,
            location=self.location,
            batch=self.batch
        ).first()

        balance_after = stock.quantity_on_hand if stock else Decimal('0.00')

        # Create transaction record
        transaction = StockTransaction.objects.create(
            transaction_number=trx_number,
            transaction_type=transaction_type,
            transaction_date=self.adjustment.adjustment_date,
            item=self.item,
            location=self.location,
            batch=self.batch,
            quantity=quantity,  # Positive for IN, Negative for OUT
            uom=self.item.uom_stock,
            unit_cost=self.unit_cost,
            balance_after=balance_after,
            reference_type='ADJ',
            reference_number=self.adjustment.adjustment_number,
            job_number=None,  # Adjustment tidak terkait job
            created_by=approved_by_user,
            notes=f"Stock Adjustment: {self.adjustment.get_adjustment_type_display()} - {self.adjustment.reason[:100]}"
        )

        return transaction
