from decimal import Decimal
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils import timezone
from apps.accounts.models import CustomUser
from apps.warehouse.models import Item


class BookSizeCalculationModel(models.Model):
    """
    UPDATED: Now supports multiple product types
    Keep existing fields, add new ones
    """
    # === EXISTING FIELDS - KEEP AS IS ===
    MODEL_TYPE_CHOICES = [
        ('model_1', 'Model 1 (sig = pages/16)'),
        ('model_2', 'Model 2 (sig = pages/8)'),
        ('model_3', 'Model 3 (sig = pages/32)'),
    ]

    name = models.CharField(max_length=100)
    model_type = models.CharField(max_length=20, choices=MODEL_TYPE_CHOICES)
    signature_divisor = models.DecimalField(max_digits=10, decimal_places=2)
    cover_divisor = models.DecimalField(max_digits=10, decimal_places=2)
    endsheet_divisor = models.DecimalField(max_digits=10, decimal_places=2)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    # === NEW FIELDS - ADD THESE ===
    product_category = models.CharField(
        max_length=20,
        default='book',  # DEFAULT for existing data
        choices=[
            ('book', 'Book'),
            ('brochure', 'Brochure/Flyer'),
            ('banner', 'Banner'),
            ('sticker', 'Sticker'),
        ],
        help_text='Product category'
    )

    formula_type = models.CharField(
        max_length=20,
        default='signature',  # DEFAULT for existing data
        choices=[
            ('signature', 'Signature Based (Books)'),
            ('sheet', 'Sheet Based (Brochures)'),
            ('roll', 'Roll Based (Banners)'),
        ],
        help_text='Formula type'
    )

    # For brochure/flyer calculations
    plano_width = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        help_text='Plano width in cm (for brochures)'
    )
    plano_height = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        help_text='Plano height in cm (for brochures)'
    )

    class Meta:
        db_table = 'supervisor_book_size_calc_models'  # KEEP SAME TABLE NAME
        verbose_name = 'Product Calculation Model'  # Updated name
        verbose_name_plural = 'Product Calculation Models'
        ordering = ['product_category', 'name']  # Updated ordering
        indexes = [
            models.Index(fields=['product_category', 'is_active']),
        ]

    def __str__(self):
        return f"{self.get_product_category_display()} - {self.name}"

    # === EXISTING METHOD ===
    def calculate_quantities(self, total_pages, oplagh, book_type):
        """Calculate signature and quantities based on this model"""
        sig = Decimal(str(total_pages)) / self.signature_divisor
        qty_content = (Decimal(str(oplagh)) / Decimal('1000.0')) * sig
        # ← TAMBAHKAN INI
        print(f"DEBUG calculate_quantities:")
        print(f"  total_pages: {total_pages}")
        print(f"  oplagh: {oplagh}")
        print(f"  signature_divisor: {self.signature_divisor}")
        print(f"  sig: {sig}")
        print(f"  qty_content: {qty_content}")
        qty_cover = (Decimal(str(oplagh)) /
                     self.cover_divisor) / Decimal('500.0')
        qty_endsheet = (Decimal(str(oplagh)) * Decimal('2')) / \
            self.endsheet_divisor / Decimal('500.0')

        if book_type and book_type.lower() == 'imitasi':
            qty_cover = Decimal(str(oplagh))

        return {
            'signature': round(sig, 1),
            'content_paper': round(qty_content, 2),
            'cover': round(qty_cover, 3),
            'end_sheet': round(qty_endsheet, 3)
        }

    # === NEW METHOD - ADD THIS ===
    def calculate_brochure_quantities(self, width, height, quantity, fold_type):
        """
        NEW: Calculate quantities for brochures
        """
        if self.formula_type != 'sheet' or not self.plano_width or not self.plano_height:
            return None

        # Calculate plano capacity
        brochures_per_row = int(self.plano_width // Decimal(str(width)))
        brochures_per_col = int(self.plano_height // Decimal(str(height)))
        plano_capacity = brochures_per_row * brochures_per_col

        if plano_capacity == 0:
            plano_capacity = 1

        # Calculate paper needed
        sides_multiplier = 2 if fold_type == 'duplex' else 1
        total_planos = (Decimal(
            str(quantity)) * Decimal(str(sides_multiplier))) / Decimal(str(plano_capacity))
        paper_reams = total_planos / Decimal('500.0')

        return {
            'plano_capacity': plano_capacity,
            'paper_reams': round(paper_reams, 4),
            'total_planos': round(total_planos, 2),
            'brochures_per_plano': plano_capacity
        }


class BookSize(models.Model):
    """
    UPDATED: Now generic ProductSize
    Keep existing fields, add product_category
    """
    # === EXISTING FIELDS - KEEP AS IS ===
    # Will change to non-unique
    size_code = models.CharField(max_length=20, unique=True)
    width = models.DecimalField(
        max_digits=6, decimal_places=2, validators=[MinValueValidator(1)])
    height = models.DecimalField(
        max_digits=6, decimal_places=2, validators=[MinValueValidator(1)])
    calculation_model = models.ForeignKey(
        BookSizeCalculationModel,
        on_delete=models.PROTECT,
        related_name='book_sizes'
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        CustomUser, on_delete=models.SET_NULL, null=True, related_name='created_book_sizes')
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    # === NEW FIELD - ADD THIS ===
    product_category = models.CharField(
        max_length=20,
        default='book',  # DEFAULT for existing data
        choices=[
            ('book', 'Book'),
            ('brochure', 'Brochure/Flyer'),
            ('banner', 'Banner'),
            ('sticker', 'Sticker'),
        ],
        help_text='Product category'
    )

    class Meta:
        db_table = 'supervisor_book_sizes'  # KEEP SAME TABLE NAME
        verbose_name = 'Product Size'  # Updated name
        verbose_name_plural = 'Product Sizes'
        ordering = ['product_category', 'size_code']
        # IMPORTANT: Update unique constraint
        # Changed from just size_code
        unique_together = [['product_category', 'size_code']]
        indexes = [
            models.Index(fields=['product_category', 'is_active']),
        ]

    def __str__(self):
        return f"{self.get_product_category_display()} - {self.size_code} ({self.width}×{self.height}cm)"


# ===================================================================
# STEP 4: UPDATE MaterialCategory - ADD NEW FIELD
# ===================================================================

class MaterialCategory(models.Model):
    """
    UPDATED: Add applicable_to field
    """
    CATEGORY_CHOICES = [
        # === EXISTING - KEEP ALL ===
        ('content_paper', 'Content Paper'),
        ('cover', 'Cover Paper'),
        ('plat', 'Plat'),
        ('tinta_black', 'Tinta Black'),
        ('tinta_yellow', 'Tinta Yellow'),
        ('tinta_magenta', 'Tinta Magenta'),
        ('tinta_cyan', 'Tinta Cyan'),
        ('kawat', 'Kawat'),
        ('lem_panas', 'Lem Panas'),
        ('lem_dingin', 'Lem Dingin'),
        ('end_sheet', 'End Sheet'),
        ('karton', 'Karton'),
        ('laminating', 'Laminating'),
        ('kelambu', 'Kelambu'),
        ('pita', 'Pita'),
        ('benang', 'Benang'),

        # === NEW - ADD THESE ===
        ('brochure_paper', 'Brochure Paper'),
        ('cutting', 'Cutting/Trimming'),
        ('folding', 'Folding'),
    ]

    # === EXISTING FIELDS - KEEP AS IS ===
    category_code = models.CharField(
        max_length=30, choices=CATEGORY_CHOICES, unique=True)
    display_name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    sort_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)

    # === NEW FIELD - ADD THIS ===
    applicable_to = models.CharField(
        max_length=200,
        default='book',  # DEFAULT for existing categories
        help_text='Comma-separated: book,brochure,banner or "all"'
    )

    class Meta:
        db_table = 'supervisor_material_categories'
        verbose_name = 'Material Category'
        verbose_name_plural = 'Material Categories'
        ordering = ['sort_order', 'display_name']

    def __str__(self):
        return self.display_name

    # === NEW METHOD - ADD THIS ===
    def is_applicable_for(self, product_category):
        """Check if material applicable for product"""
        if self.applicable_to == 'all':
            return True
        return product_category in self.applicable_to.split(',')


class MaterialLink(models.Model):
    """
    Link antara material category dengan warehouse item
    User manually link material category ke actual warehouse items
    """
    category = models.ForeignKey(
        MaterialCategory,
        on_delete=models.CASCADE,
        related_name='material_links'
    )
    warehouse_item = models.ForeignKey(
        Item,
        on_delete=models.CASCADE,
        related_name='book_material_links',
        help_text='Link ke warehouse item'
    )

    is_default = models.BooleanField(
        default=False,
        help_text='Material default untuk kategori ini'
    )
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'supervisor_material_links'
        verbose_name = 'Material Link'
        verbose_name_plural = 'Material Links'
        unique_together = [['category', 'warehouse_item']]
        ordering = ['-is_default', 'warehouse_item__name']

    def __str__(self):
        return f"{self.category.display_name} → {self.warehouse_item.name}"

    def get_current_price(self):
        """Get current price from linked warehouse item"""
        # Get latest stock record with price
        from apps.warehouse.models import Stock
        latest_stock = Stock.objects.filter(
            item=self.warehouse_item,
            is_active=True
        ).order_by('-last_updated').first()

        if latest_stock:
            return latest_stock.unit_cost
        return Decimal('0.00')


# ===================================================================
# STEP 5: UPDATE BookType - ADD NEW FIELDS
# ===================================================================

class BookType(models.Model):
    """
    UPDATED: Now generic ProductType
    """
    # === EXISTING CHOICES - KEEP ===
    BOOK_TYPE_CHOICES = [
        ('stitching', 'Stitching'),
        ('softcover', 'Softcover'),
        ('hardcover', 'Hardcover'),
        ('imitasi', 'Imitasi'),
    ]

    # === EXISTING FIELDS - KEEP AS IS ===
    type_code = models.CharField(
        max_length=20, choices=BOOK_TYPE_CHOICES, unique=True)  # Will change
    display_name = models.CharField(max_length=100)
    default_labor_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=40.00,
        validators=[MinValueValidator(0), MaxValueValidator(100)]
    )
    default_aplaid_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=50.00,
        validators=[MinValueValidator(0), MaxValueValidator(100)]
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    # === NEW FIELD - ADD THIS ===
    product_category = models.CharField(
        max_length=20,
        default='book',  # DEFAULT for existing data
        choices=[
            ('book', 'Book'),
            ('brochure', 'Brochure/Flyer'),
            ('banner', 'Banner'),
            ('sticker', 'Sticker'),
        ]
    )

    class Meta:
        db_table = 'supervisor_book_types'
        verbose_name = 'Product Type'
        verbose_name_plural = 'Product Types'
        ordering = ['product_category', 'display_name']
        # IMPORTANT: Update unique constraint
        unique_together = [['product_category', 'type_code']]
        indexes = [
            models.Index(fields=['product_category', 'is_active']),
        ]

    def __str__(self):
        return f"{self.get_product_category_display()} - {self.display_name}"


class BookTypeRequiredMaterial(models.Model):
    """
    Required materials per book type
    """
    book_type = models.ForeignKey(
        BookType,
        on_delete=models.CASCADE,
        related_name='required_materials'
    )
    material_category = models.ForeignKey(
        MaterialCategory,
        on_delete=models.CASCADE,
        related_name='book_type_requirements'
    )
    is_mandatory = models.BooleanField(
        default=True,
        help_text='Material wajib atau optional'
    )
    sort_order = models.IntegerField(default=0)

    class Meta:
        db_table = 'supervisor_book_type_required_materials'
        verbose_name = 'Book Type Required Material'
        verbose_name_plural = 'Book Type Required Materials'
        unique_together = [['book_type', 'material_category']]
        ordering = ['sort_order', 'material_category__display_name']

    def __str__(self):
        return f"{self.book_type.display_name} - {self.material_category.display_name}"


# ===================================================================
# STEP 6: UPDATE BookCalculationDraft - ADD NEW FIELDS
# ===================================================================

class BookCalculationDraft(models.Model):
    """
    UPDATED: Now generic CalculationDraft
    """
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('review', 'Under Review'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ]

    # === NEW FIELD - ADD AT TOP ===
    product_category = models.CharField(
        max_length=20,
        default='book',
        choices=[
            ('book', 'Book'),
            ('brochure', 'Brochure/Flyer'),
            ('banner', 'Banner'),
            ('sticker', 'Sticker'),
        ]
    )

    # === EXISTING FIELDS - KEEP ALL AS IS ===
    draft_number = models.CharField(max_length=50, unique=True)
    book_title = models.CharField(max_length=255)
    job_number = models.CharField(max_length=100, blank=True, null=True)
    book_size = models.ForeignKey(
        BookSize, on_delete=models.PROTECT, related_name='calculation_drafts')
    book_type = models.ForeignKey(
        BookType, on_delete=models.PROTECT, related_name='calculation_drafts')

    # IMPORTANT: Make total_pages and signature_count NULLABLE for brochures
    total_pages = models.IntegerField(
        validators=[MinValueValidator(1)],
        null=True,  # ADD THIS
        blank=True  # ADD THIS
    )
    signature_count = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,  # ADD THIS
        blank=True  # ADD THIS
    )

    color_option = models.BooleanField(default=False)
    total_order = models.IntegerField(validators=[MinValueValidator(1)])
    oplagh = models.IntegerField(validators=[MinValueValidator(1)])
    labor_percent = models.DecimalField(max_digits=5, decimal_places=2, validators=[
                                        MinValueValidator(0), MaxValueValidator(100)])
    aplaid_percent = models.DecimalField(max_digits=5, decimal_places=2, validators=[
                                         MinValueValidator(0), MaxValueValidator(100)])
    editorial_cost = models.DecimalField(
        max_digits=15, decimal_places=2, default=0.00)

    DIVIDER_CHOICES = [
        ('orders', 'Total Order'),
        ('oplagh', 'Oplagh'),
    ]
    final_divider = models.CharField(
        max_length=10, choices=DIVIDER_CHOICES, default='oplagh')

    # Calculated costs
    total_material_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0.00)
    labor_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0.00)
    total_after_labor = models.DecimalField(
        max_digits=18, decimal_places=2, default=0.00)
    aplaid_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0.00)
    total_after_aplaid = models.DecimalField(
        max_digits=18, decimal_places=2, default=0.00)
    grand_total = models.DecimalField(
        max_digits=18, decimal_places=2, default=0.00)
    price_per_unit = models.DecimalField(
        max_digits=15, decimal_places=2, default=0.00)
    invoice_estimate = models.DecimalField(
        max_digits=15, decimal_places=2, default=0.00)

    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='draft')
    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        CustomUser, on_delete=models.PROTECT, related_name='created_book_calculations')
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    approved_by = models.ForeignKey(CustomUser, on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name='approved_book_calculations')
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'supervisor_book_calculation_drafts'
        verbose_name = 'Calculation Draft'
        verbose_name_plural = 'Calculation Drafts'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['product_category', 'status']),  # Updated
            models.Index(fields=['status', 'created_at']),
            models.Index(fields=['job_number']),
        ]

    def __str__(self):
        return f"{self.draft_number} - {self.book_title}"

    def save(self, *args, **kwargs):
        if not self.draft_number:
            from datetime import datetime
            timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
            category_prefix = self.product_category.upper()[:3]
            self.draft_number = f"DRAFT-{category_prefix}-{timestamp}"
        super().save(*args, **kwargs)

    # === EXISTING METHOD - KEEP AS IS ===
    def recalculate_costs(self):
        """Recalculate all costs based on materials and percentages"""
        total_material = self.materials.aggregate(total=models.Sum('subtotal'))[
            'total'] or Decimal('0.00')
        self.total_material_cost = total_material
        self.labor_cost = total_material * \
            (self.labor_percent / Decimal('100.0'))
        self.total_after_labor = total_material + self.labor_cost
        self.aplaid_cost = self.total_after_labor * \
            (self.aplaid_percent / Decimal('100.0'))
        self.total_after_aplaid = self.total_after_labor + self.aplaid_cost
        self.grand_total = self.total_after_aplaid + self.editorial_cost
        divider = self.oplagh if self.final_divider == 'oplagh' else self.total_order
        if divider > 0:
            self.price_per_unit = self.grand_total / Decimal(str(divider))
            self.invoice_estimate = self.price_per_unit / \
                Decimal('17.8') * Decimal('30')
        else:
            self.price_per_unit = Decimal('0.00')
            self.invoice_estimate = Decimal('0.00')
        self.save()


class BookCalculationMaterial(models.Model):
    """
    Materials used in a book calculation
    """
    calculation = models.ForeignKey(
        BookCalculationDraft,
        on_delete=models.CASCADE,
        related_name='materials'
    )
    material_category = models.ForeignKey(
        MaterialCategory,
        on_delete=models.PROTECT
    )

    # Material selection - can be null if skipped
    material_link = models.ForeignKey(
        MaterialLink,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text='Selected material from linked warehouse items'
    )

    # Store material info at calculation time (for history)
    material_name = models.CharField(max_length=200)
    material_sku = models.CharField(max_length=50, blank=True)

    # Quantity and pricing
    quantity = models.DecimalField(
        max_digits=15,
        decimal_places=4,
        validators=[MinValueValidator(0)]
    )
    unit = models.CharField(max_length=20)
    unit_price = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )
    subtotal = models.DecimalField(
        max_digits=18,
        decimal_places=2,
        default=0.00
    )

    # Flag if material was skipped by user
    is_skipped = models.BooleanField(
        default=False,
        help_text='User chose to skip this material'
    )

    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'supervisor_book_calculation_materials'
        verbose_name = 'Book Calculation Material'
        verbose_name_plural = 'Book Calculation Materials'
        ordering = ['material_category__sort_order']

    def __str__(self):
        return f"{self.calculation.draft_number} - {self.material_name}"

    def save(self, *args, **kwargs):
        # Auto-calculate subtotal
        self.subtotal = self.quantity * self.unit_price
        super().save(*args, **kwargs)


class BookBudget(models.Model):
    """
    UPDATED: Now supports multiple product types
    Generic budget/HPP record for any product
    """

    # ✅ NEW FIELD - CRITICAL!
    product_category = models.CharField(
        max_length=20,
        default='book',
        choices=[
            ('book', 'Book'),
            ('brochure', 'Brochure/Flyer'),
            ('banner', 'Banner'),
            ('sticker', 'Sticker'),
        ],
        db_index=True,  # For filtering
        help_text='Product category'
    )

    # Link to original draft calculation
    draft_calculation = models.OneToOneField(
        BookCalculationDraft,
        on_delete=models.PROTECT,
        related_name='approved_budget',
        null=True,
        blank=True
    )

    # Job identification
    job_number = models.CharField(
        max_length=100,
        unique=True,
        db_index=True
    )

    # Product Information (GENERIC NAMES)
    # ✅ RENAMED: nama_buku → product_name (more generic)
    product_name = models.CharField(
        max_length=255,
        help_text='Product name (book title, brochure name, etc)'
    )

    # Product specifications
    product_size = models.CharField(
        max_length=50,
        blank=True,
        help_text='Size code (e.g., A4, 14x20cm)'
    )
    product_type = models.CharField(
        max_length=50,
        blank=True,
        help_text='Type (Softcover, Duplex, etc)'
    )

    # ✅ MADE NULLABLE - For brochures this will be NULL
    total_pages = models.IntegerField(
        default=0,
        null=True,      # ✅ CRITICAL FOR BROCHURES
        blank=True,     # ✅ CRITICAL FOR BROCHURES
        help_text='Total pages (for books only)'
    )

    color_option = models.BooleanField(default=False)

    # Production quantities
    total_order = models.IntegerField(default=0)
    oplagh = models.IntegerField(default=0)

    # ✅ MADE NULLABLE - For brochures this will be NULL
    signature_count = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        null=True,      # ✅ CRITICAL FOR BROCHURES
        blank=True,     # ✅ CRITICAL FOR BROCHURES
        help_text='Signature count (for books only)'
    )

    # ✅ NEW FIELDS - For brochures (optional but recommended)
    plano_capacity = models.IntegerField(
        null=True,
        blank=True,
        help_text='Brochures per plano sheet'
    )
    total_planos = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text='Total plano sheets needed'
    )

    # Cost percentages
    labor_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=0)
    aplaid_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=0)

    # Cost breakdown (Indonesian names - KEEP AS IS)
    biaya_bahan = models.BigIntegerField(default=0)
    biaya_tenaga_kerja = models.BigIntegerField(default=0)
    biaya_overhead = models.BigIntegerField(default=0)
    biaya_redaksional = models.BigIntegerField(default=0)

    # Subtotals
    total_after_labor = models.BigIntegerField(default=0)
    total_after_overhead = models.BigIntegerField(default=0)

    # Final calculations
    hpp = models.BigIntegerField(default=0)
    harga_per_unit = models.BigIntegerField(default=0)
    harga_faktur = models.BigIntegerField(default=0)

    # Divider setting
    DIVIDER_CHOICES = [
        ('orders', 'Total Order'),
        ('oplagh', 'Oplagh'),
    ]
    final_divider = models.CharField(
        max_length=10,
        choices=DIVIDER_CHOICES,
        default='oplagh'
    )

    # Timestamps
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_book_budgets'
    )

    # Production Workflow Fields
    sent_to_production = models.BooleanField(
        default=False,
        help_text='Job sudah dikirim ke Admin Produksi'
    )
    sent_to_production_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text='Waktu dikirim ke produksi'
    )

    in_production = models.BooleanField(
        default=False,
        help_text='Job sudah didaftarkan ke produksi oleh Admin'
    )
    in_production_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text='Waktu didaftarkan ke produksi'
    )
    in_production_by = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='confirmed_production_jobs',
        help_text='Admin Produksi yang konfirmasi'
    )

    production_job_number = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text='Job number di sistem produksi (opsional)'
    )

    # NEW

    production_completed = models.BooleanField(
        default=False,
        help_text='Production stage sudah selesai (status FINISH di Jobs)'
    )

    production_completed_at = models.DateTimeField(
        blank=True,
        null=True,
        help_text='Waktu production selesai'
    )

    waiting_hpp_calculation = models.BooleanField(
        default=False,
        help_text='Menunggu perhitungan HPP aktual dari Finance'
    )

    waiting_hpp_calculation_at = models.DateTimeField(
        blank=True,
        null=True,
        help_text='Waktu status waiting HPP calculation'
    )

    class Meta:
        db_table = 'book_budget'
        verbose_name = 'Product Budget'
        verbose_name_plural = 'Product Budgets'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['job_number']),
            models.Index(fields=['created_at']),
            models.Index(fields=['sent_to_production']),
            models.Index(fields=['in_production']),
            models.Index(fields=['product_category']),
            # NEW INDEXES untuk performance query
            models.Index(fields=['production_completed']),
            models.Index(fields=['waiting_hpp_calculation']),
            models.Index(fields=['production_completed_at']),
        ]

    def __str__(self):
        return f"{self.job_number} - {self.product_name}"

    def get_production_status(self):
        """
        Get current production status (1-4)
        Returns: dict with status info
        """
        if self.waiting_hpp_calculation:
            return {
                'level': 4,
                'status': 'waiting_hpp',
                'label': 'Waiting HPP Calculation',
                'color': 'purple',
                'icon': 'fa-calculator',
                'timestamp': self.waiting_hpp_calculation_at
            }
        elif self.production_completed:
            return {
                'level': 3,
                'status': 'completed',
                'label': 'Production Completed',
                'color': 'green',
                'icon': 'fa-check-circle',
                'timestamp': self.production_completed_at
            }
        elif self.in_production:
            return {
                'level': 2,
                'status': 'in_production',
                'label': 'In Production',
                'color': 'blue',
                'icon': 'fa-industry',
                'timestamp': self.in_production_at
            }
        elif self.sent_to_production:
            return {
                'level': 1,
                'status': 'sent',
                'label': 'Sent to Production',
                'color': 'yellow',
                'icon': 'fa-paper-plane',
                'timestamp': self.sent_to_production_at
            }
        else:
            return {
                'level': 0,
                'status': 'approved',
                'label': 'Approved',
                'color': 'gray',
                'icon': 'fa-check',
                'timestamp': self.created_at
            }

    def sync_production_status(self):
        """
        CRITICAL: Sync status dengan Job di admin_produksi
        Method ini akan dipanggil untuk update status otomatis
        """
        from apps.admin_produksi.models import Job

        # Cek apakah job sudah terdaftar di production
        try:
            production_job = Job.objects.get(job_number=self.job_number)

            # STATUS 2: Update In Production jika belum
            if not self.in_production:
                self.in_production = True
                if not self.in_production_at:
                    self.in_production_at = production_job.created_at or timezone.now()
                self.save(update_fields=['in_production', 'in_production_at'])

            # STATUS 3: Update Production Completed jika status FINISH
            if production_job.status == 'FINISH' and not self.production_completed:
                self.production_completed = True
                self.production_completed_at = production_job.completed_at or timezone.now()

                # Otomatis set waiting HPP calculation setelah production completed
                self.waiting_hpp_calculation = True
                self.waiting_hpp_calculation_at = timezone.now()

                self.save(update_fields=[
                    'production_completed',
                    'production_completed_at',
                    'waiting_hpp_calculation',
                    'waiting_hpp_calculation_at'
                ])

            return True

        except Job.DoesNotExist:
            # Job belum terdaftar di production
            return False

    def get_production_timeline(self):
        """
        Get timeline of all production stages (FIXED: Always return 6 stages)
        Returns: list of timeline events
        """
        timeline = []

        # ===== Stage 1: Approved (Always completed) =====
        timeline.append({
            'stage': 'Approved',
            'status': 'completed',
            'timestamp': self.created_at,
            # ✅ SAFE: Handle null created_by
            'user': self.created_by.get_full_name() if self.created_by else 'System',
            'icon': 'fa-check',
            'color': 'green'
        })

        # ===== Stage 2: Sent to Production =====
        if self.sent_to_production:
            timeline.append({
                'stage': 'Sent to Production',
                'status': 'completed',
                'timestamp': self.sent_to_production_at,
                'user': None,
                'icon': 'fa-paper-plane',
                'color': 'blue'
            })
        else:
            timeline.append({
                'stage': 'Sent to Production',
                'status': 'pending',
                'timestamp': None,
                'user': None,
                'icon': 'fa-paper-plane',
                'color': 'gray'
            })

        # ===== Stage 3: In Production =====
        if self.in_production:
            timeline.append({
                'stage': 'In Production',
                'status': 'completed' if self.production_completed else 'active',
                'timestamp': self.in_production_at,
                # ✅ SAFE: Handle null in_production_by
                'user': self.in_production_by.get_full_name() if self.in_production_by else None,
                'icon': 'fa-industry',
                'color': 'green' if self.production_completed else 'blue'
            })
        else:
            timeline.append({
                'stage': 'In Production',
                'status': 'pending',
                'timestamp': None,
                'user': None,
                'icon': 'fa-industry',
                'color': 'gray'
            })

        # ===== Stage 4: Production Completed =====
        if self.production_completed:
            timeline.append({
                'stage': 'Production Completed',
                'status': 'completed',
                'timestamp': self.production_completed_at,
                'user': None,
                'icon': 'fa-check-circle',
                'color': 'green'
            })
        else:
            timeline.append({
                'stage': 'Production Completed',
                'status': 'pending',
                'timestamp': None,
                'user': None,
                'icon': 'fa-check-circle',
                'color': 'gray'
            })

        # ===== Stage 5: Waiting HPP Calculation =====
        if self.waiting_hpp_calculation or self.has_variance_data():
            timeline.append({
                'stage': 'Waiting HPP Calculation',
                'status': 'completed' if self.has_variance_data() else 'waiting',
                'timestamp': self.waiting_hpp_calculation_at,
                'user': None,
                'icon': 'fa-calculator',
                'color': 'green' if self.has_variance_data() else 'purple'
            })
        else:
            timeline.append({
                'stage': 'Waiting HPP Calculation',
                'status': 'pending',
                'timestamp': None,
                'user': None,
                'icon': 'fa-calculator',
                'color': 'gray'
            })

        # ===== Stage 6: Variance Analysis Ready =====
        if self.has_variance_data():
            timeline.append({
                'stage': 'Variance Analysis Ready',
                'status': 'completed',
                'timestamp': self.waiting_hpp_calculation_at,
                'user': None,
                'icon': 'fa-chart-line',
                'color': 'indigo'
            })
        else:
            timeline.append({
                'stage': 'Variance Analysis Ready',
                'status': 'pending',
                'timestamp': None,
                'user': None,
                'icon': 'fa-chart-line',
                'color': 'gray'
            })

        return timeline

    def has_variance_data(self):
        """
        Check if variance analysis data is available
        Returns True if COGMActualResult exists for this job
        """
        from apps.keuangan.models import COGMActualResult
        return COGMActualResult.objects.filter(job_number=self.job_number).exists()

    def get_variance_status(self):
        """
        Get variance-aware production status
        Returns updated status dict that includes variance_ready
        """
        if self.has_variance_data():
            return {
                'level': 5,
                'status': 'variance_ready',
                'label': 'Variance Analysis Ready',
                'color': 'indigo',
                'icon': 'fa-chart-line',
                'timestamp': self.waiting_hpp_calculation_at
            }
        elif self.waiting_hpp_calculation:
            return {
                'level': 4,
                'status': 'waiting_hpp',
                'label': 'Waiting HPP Calculation',
                'color': 'purple',
                'icon': 'fa-calculator',
                'timestamp': self.waiting_hpp_calculation_at
            }
        elif self.production_completed:
            return {
                'level': 3,
                'status': 'completed',
                'label': 'Production Completed',
                'color': 'green',
                'icon': 'fa-check-circle',
                'timestamp': self.production_completed_at
            }
        elif self.in_production:
            return {
                'level': 2,
                'status': 'in_production',
                'label': 'In Production',
                'color': 'blue',
                'icon': 'fa-industry',
                'timestamp': self.in_production_at
            }
        elif self.sent_to_production:
            return {
                'level': 1,
                'status': 'sent',
                'label': 'Sent to Production',
                'color': 'yellow',
                'icon': 'fa-paper-plane',
                'timestamp': self.sent_to_production_at
            }
        else:
            return {
                'level': 0,
                'status': 'approved',
                'label': 'Approved',
                'color': 'gray',
                'icon': 'fa-check',
                'timestamp': self.created_at
            }

    def get_variance_analysis(self):
        """
        Get complete variance analysis data
        Returns dict with budget vs actual comparison
        """
        from apps.keuangan.models import COGMActualResult
        from decimal import Decimal

        try:
            actual = COGMActualResult.objects.get(job_number=self.job_number)
        except COGMActualResult.DoesNotExist:
            return None

        # Budget values
        budget_labor = Decimal(str(self.biaya_tenaga_kerja))
        budget_material = Decimal(str(self.biaya_bahan))
        budget_overhead = Decimal(
            str(self.biaya_overhead + self.biaya_redaksional))
        budget_total = Decimal(str(self.hpp))
        budget_hpp_unit = Decimal(str(self.harga_per_unit))
        budget_qty = self.oplagh if self.final_divider == 'oplagh' else self.total_order

        # Actual values
        actual_labor = actual.actual_labor_cost
        actual_material = actual.actual_material_cost
        actual_overhead = actual.actual_overhead_cost
        actual_total = actual.actual_total_cost
        actual_hpp_unit = actual.actual_hpp_per_unit
        actual_qty = actual.actual_quantity

        # Calculate variances (Actual - Budget, negative = favorable)
        labor_var = actual_labor - budget_labor
        material_var = actual_material - budget_material
        overhead_var = actual_overhead - budget_overhead
        total_var = actual_total - budget_total
        hpp_var = actual_hpp_unit - budget_hpp_unit
        qty_var = actual_qty - budget_qty

        # Calculate percentages
        def safe_percentage(variance, budget):
            if budget > 0:
                return float((variance / budget * 100))
            return 0.0

        labor_var_pct = safe_percentage(labor_var, budget_labor)
        material_var_pct = safe_percentage(material_var, budget_material)
        overhead_var_pct = safe_percentage(overhead_var, budget_overhead)
        total_var_pct = safe_percentage(total_var, budget_total)
        hpp_var_pct = safe_percentage(hpp_var, budget_hpp_unit)

        # Overall status determination
        if abs(total_var_pct) < 5:
            overall_status = 'on_target'
            overall_label = 'On Target'
            overall_color = 'green'
            overall_icon = 'fa-bullseye'
        elif total_var < 0:
            overall_status = 'favorable'
            overall_label = 'Under Budget (Favorable)'
            overall_color = 'emerald'
            overall_icon = 'fa-arrow-down'
        else:
            overall_status = 'unfavorable'
            overall_label = 'Over Budget (Unfavorable)'
            overall_color = 'red'
            overall_icon = 'fa-arrow-up'

        # Calculate score (0-100, where 100 is perfect)
        # Score formula: 100 - abs(total_var_pct), capped at 0
        score = max(0, min(100, 100 - abs(total_var_pct)))

        # Score grade
        if score >= 95:
            score_grade = 'A+'
            score_color = 'emerald'
        elif score >= 90:
            score_grade = 'A'
            score_color = 'green'
        elif score >= 85:
            score_grade = 'B+'
            score_color = 'lime'
        elif score >= 80:
            score_grade = 'B'
            score_color = 'yellow'
        elif score >= 75:
            score_grade = 'C+'
            score_color = 'orange'
        elif score >= 70:
            score_grade = 'C'
            score_color = 'orange'
        else:
            score_grade = 'D'
            score_color = 'red'

        # Critical categories (>20% variance)
        critical_items = []
        if abs(labor_var_pct) >= 20:
            critical_items.append({
                'category': 'Labor Cost',
                'variance_pct': labor_var_pct,
                'status': 'favorable' if labor_var < 0 else 'unfavorable'
            })
        if abs(material_var_pct) >= 20:
            critical_items.append({
                'category': 'Material Cost',
                'variance_pct': material_var_pct,
                'status': 'favorable' if material_var < 0 else 'unfavorable'
            })
        if abs(overhead_var_pct) >= 20:
            critical_items.append({
                'category': 'Overhead Cost',
                'variance_pct': overhead_var_pct,
                'status': 'favorable' if overhead_var < 0 else 'unfavorable'
            })

        return {
            'budget': {
                'labor': float(budget_labor),
                'material': float(budget_material),
                'overhead': float(budget_overhead),
                'total': float(budget_total),
                'hpp_unit': float(budget_hpp_unit),
                'quantity': budget_qty,
            },
            'actual': {
                'labor': float(actual_labor),
                'material': float(actual_material),
                'overhead': float(actual_overhead),
                'total': float(actual_total),
                'hpp_unit': float(actual_hpp_unit),
                'quantity': actual_qty,
            },
            'variance': {
                'labor': float(labor_var),
                'material': float(material_var),
                'overhead': float(overhead_var),
                'total': float(total_var),
                'hpp_unit': float(hpp_var),
                'quantity': qty_var,
            },
            'variance_pct': {
                'labor': labor_var_pct,
                'material': material_var_pct,
                'overhead': overhead_var_pct,
                'total': total_var_pct,
                'hpp_unit': hpp_var_pct,
            },
            'overall_status': overall_status,
            'overall_label': overall_label,
            'overall_color': overall_color,
            'overall_icon': overall_icon,
            'score': score,
            'score_grade': score_grade,
            'score_color': score_color,
            'critical_items': critical_items,
            'has_critical': len(critical_items) > 0,
        }

    def can_revert_to_draft(self):
        """Check if job can be reverted to draft - UPDATED"""
        # Tidak bisa revert jika sudah masuk production
        return not self.in_production

    def get_production_status_display(self):
        """Get human-readable production status - UPDATED"""
        if self.waiting_hpp_calculation:
            return 'Waiting HPP Calculation'
        elif self.production_completed:
            return 'Production Completed'
        elif self.in_production:
            return 'In Production'
        elif self.sent_to_production:
            return 'Sent to Production'
        else:
            return 'Approved'

    def get_production_status_color(self):
        """Get color for status badge - UPDATED"""
        if self.waiting_hpp_calculation:
            return 'purple'
        elif self.production_completed:
            return 'green'
        elif self.in_production:
            return 'blue'
        elif self.sent_to_production:
            return 'yellow'
        else:
            return 'gray'

    # ============================================
    # ✅ UPDATED: create_from_draft Method
    # ============================================

    @classmethod
    def create_from_draft(cls, draft: BookCalculationDraft, job_number: str):
        """
        UPDATED: Create approved budget from draft calculation
        Now handles both books and brochures properly
        """

        # ✅ Handle nullable fields properly
        total_pages = draft.total_pages if draft.total_pages is not None else 0
        signature_count = draft.signature_count if draft.signature_count is not None else Decimal(
            '0')

        # ✅ Calculate brochure-specific data if applicable
        plano_capacity = None
        total_planos = None

        if draft.product_category == 'brochure' and draft.book_size:
            # Get plano data from calculation model
            calc_model = draft.book_size.calculation_model
            if calc_model and calc_model.plano_width and calc_model.plano_height:
                # Calculate capacity
                brochures_per_row = int(
                    calc_model.plano_width // draft.book_size.width)
                brochures_per_col = int(
                    calc_model.plano_height // draft.book_size.height)
                plano_capacity = brochures_per_row * brochures_per_col or 1

                # Calculate total planos
                sides = 2 if draft.book_type.type_code == 'duplex' else 1
                total_planos = (Decimal(str(draft.oplagh)) *
                                Decimal(str(sides))) / Decimal(str(plano_capacity))

        budget = cls.objects.create(
            # ✅ NEW FIELD
            product_category=draft.product_category,

            draft_calculation=draft,
            job_number=job_number,

            # Product information
            product_name=draft.book_title,  # Generic field name
            product_size=draft.book_size.size_code,
            product_type=draft.book_type.display_name,

            # ✅ NULLABLE fields - safe for brochures
            total_pages=total_pages,
            signature_count=signature_count,

            color_option=draft.color_option,

            # Production quantities
            total_order=draft.total_order,
            oplagh=draft.oplagh,

            # ✅ NEW: Brochure-specific data
            plano_capacity=plano_capacity,
            total_planos=total_planos,

            # Cost percentages
            labor_percent=draft.labor_percent,
            aplaid_percent=draft.aplaid_percent,

            # Cost breakdown
            biaya_bahan=int(draft.total_material_cost),
            biaya_tenaga_kerja=int(draft.labor_cost),
            biaya_overhead=int(draft.aplaid_cost),
            biaya_redaksional=int(draft.editorial_cost),

            # Subtotals
            total_after_labor=int(draft.total_after_labor),
            total_after_overhead=int(draft.total_after_aplaid),

            # Final calculations
            hpp=int(draft.grand_total),
            harga_per_unit=int(draft.price_per_unit),
            harga_faktur=int(draft.invoice_estimate),

            # Divider
            final_divider=draft.final_divider,

            # Metadata
            created_by=draft.created_by,

            # Production workflow - default values
            sent_to_production=False,
            in_production=False,
        )
        return budget

    # ============================================
    # ✅ NEW METHODS - Product-specific helpers
    # ============================================

    def is_book(self):
        """Check if this is a book product"""
        return self.product_category == 'book'

    def is_brochure(self):
        """Check if this is a brochure product"""
        return self.product_category == 'brochure'

    def get_product_icon(self):
        """Get icon class for product type"""
        icons = {
            'book': 'fa-book',
            'brochure': 'fa-file-alt',
            'banner': 'fa-flag',
            'sticker': 'fa-sticky-note',
        }
        return icons.get(self.product_category, 'fa-box')

    def get_product_color(self):
        """Get color class for product type"""
        colors = {
            'book': 'blue',
            'brochure': 'green',
            'banner': 'purple',
            'sticker': 'orange',
        }
        return colors.get(self.product_category, 'gray')

    def get_specifications_display(self):
        """Get formatted specifications based on product type"""
        if self.is_book():
            return f"{self.total_pages} pages, {self.signature_count} signatures"
        elif self.is_brochure():
            if self.plano_capacity:
                return f"{self.plano_capacity} per plano, {self.total_planos:.2f} planos total"
            else:
                return f"{self.oplagh} quantity"
        else:
            return f"{self.oplagh} quantity"
