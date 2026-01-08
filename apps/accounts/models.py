# apps/accounts/models.py - UPDATED VERSION
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone


class CustomUserManager(BaseUserManager):
    """Manager untuk Custom User Model"""

    def create_user(self, username, password=None, **extra_fields):
        if not username:
            raise ValueError('Username harus diisi')

        user = self.model(username=username, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, username, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', 'superadmin')
        extra_fields.setdefault('status', 'active')

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser harus memiliki is_staff=True')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser harus memiliki is_superuser=True')

        return self.create_user(username, password, **extra_fields)


class CustomUser(AbstractBaseUser, PermissionsMixin):
    """
    Custom User Model untuk Manufacturing Tracking System
    Setiap user adalah karyawan dengan rate untuk labor cost calculation
    """

    ROLE_CHOICES = [
        ('superadmin', 'Super Admin'),
        ('manager', 'Manager'),
        ('admin', 'Admin Produksi'),
        ('operator', 'Operator'),
        ('supervisor', 'Supervisor'),
        ('non-operator', 'Non-Operator'),
        ('sirkulasi', 'Sirkulasi'),
        ('keuangan', 'Admin Keuangan'),
        ('staff_keuangan', 'Staff Keuangan'),
        ('maintenance', 'Maintenance'),
        ('ground', 'Ground'),
        ('head_maintenance', 'Head Maintenance'),
        ('warehouse_admin', 'Warehouse Admin'),
        ('staff_gudang', 'Staff Gudang'),
        ('staff_sirkulasi', 'Staff Sirkulasi'),
        ('staff_produksi', 'Staff Produksi'),
        ('chief_editorial', 'Chief Editorial'),
        ('team_editorial', 'Team Editorial'),
    ]

    STATUS_CHOICES = [
        ('active', 'Active'),
        ('inactive', 'Inactive'),
    ]

    # ✅ NEW: Gender choices
    GENDER_CHOICES = [
        ('male', 'Male'),
        ('female', 'Female'),
    ]

    username = models.CharField(max_length=50, unique=True)
    full_name = models.CharField(max_length=100)
    role = models.CharField(
        max_length=20, choices=ROLE_CHOICES, default='operator')
    status = models.CharField(
        max_length=10, choices=STATUS_CHOICES, default='active')
    rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0.00,
        help_text='Rate per jam untuk perhitungan labor cost'
    )

    # Profile Images
    avatar = models.ImageField(upload_to='avatars/', null=True, blank=True)
    cover_image = models.ImageField(upload_to='covers/', null=True, blank=True,
                                    help_text='Cover/background image for profile')

    # Personal Info
    bio = models.TextField(blank=True, null=True,
                           help_text='Short bio or description')
    email = models.EmailField(max_length=254, blank=True, null=True)
    phone = models.CharField(max_length=20, blank=True, null=True)

    # ✅ NEW: Gender field
    gender = models.CharField(
        max_length=10,
        choices=GENDER_CHOICES,
        blank=True,
        null=True,
        help_text='Gender'
    )

    # Location info
    address = models.CharField(max_length=255, blank=True, null=True,
                               help_text='Home address')
    city = models.CharField(max_length=100, blank=True, null=True)
    country = models.CharField(max_length=100, blank=True, null=True)

    # Skills - stored as JSON array
    skills = models.JSONField(default=list, blank=True,
                              help_text='List of skills (e.g., ["Python", "Django"])')

    # Digital Signature
    signature = models.ImageField(
        upload_to='signatures/',
        null=True,
        blank=True,
        help_text='Digital signature image (transparent PNG recommended)'
    )

    # Timestamps
    profile_updated_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_superuser = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)
    last_login = models.DateTimeField(null=True, blank=True)
    session_token = models.CharField(max_length=255, null=True, blank=True)

    objects = CustomUserManager()

    USERNAME_FIELD = 'username'
    REQUIRED_FIELDS = ['full_name']

    class Meta:
        db_table = 'users'
        verbose_name = 'User'
        verbose_name_plural = 'Users'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.username} - {self.full_name}"

    def get_full_name(self):
        return self.full_name

    def get_short_name(self):
        return self.username

    def get_profile_completion(self):
        """Calculate profile completion percentage"""
        fields_to_check = [
            self.avatar,
            self.email,
            self.phone,
            self.gender,  # ✅ NEW
            self.skills,  # Check if skills list is not empty
            bool(self.city or self.country or self.address),  # Any location info
        ]

        completed = sum(1 for field in fields_to_check if field)
        total = len(fields_to_check)

        return int((completed / total) * 100)

    def get_location_display(self):
        """Get formatted location string"""
        parts = [self.city, self.country]
        return ', '.join(filter(None, parts)) or None


# UserDocument model tetap sama seperti di document yang diberikan
class UserDocument(models.Model):
    """Model untuk dokumen yang di-upload oleh user"""

    CATEGORY_CHOICES = [
        ('identity', 'Identity Document'),
        ('certificate', 'Certificate'),
        ('contract', 'Work Contract'),
        ('report', 'Report'),
        ('other', 'Other'),
    ]

    user = models.ForeignKey(
        'CustomUser',
        on_delete=models.CASCADE,
        related_name='documents'
    )

    title = models.CharField(max_length=200)
    category = models.CharField(
        max_length=20,
        choices=CATEGORY_CHOICES,
        default='other'
    )
    file = models.FileField(
        upload_to='user_documents/%Y/%m/',
        help_text='Max 8MB. Allowed: PDF, DOC, DOCX, XLS, XLSX, JPG, PNG'
    )
    description = models.TextField(blank=True)
    file_size = models.IntegerField(default=0, help_text='File size in bytes')

    uploaded_by = models.ForeignKey(
        'CustomUser',
        on_delete=models.SET_NULL,
        null=True,
        related_name='documents_uploaded',
        help_text='User yang upload dokumen (bisa berbeda dengan user pemilik)'
    )

    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'user_documents'
        verbose_name = 'User Document'
        verbose_name_plural = 'User Documents'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', '-created_at']),
            models.Index(fields=['category']),
            models.Index(fields=['uploaded_by', '-created_at']),  # ✅ NEW INDEX
        ]

    def __str__(self):
        return f"{self.user.username} - {self.title}"

    # ========================================
    # FILE INFORMATION METHODS
    # ========================================

    def get_file_extension(self):
        """Get file extension"""
        import os
        if not self.file:
            return ''
        return os.path.splitext(self.file.name)[1].lower()

    def get_file_size_display(self):
        """Get human readable file size"""
        if not self.file_size:
            return 'Unknown'

        size = self.file_size
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} TB"

    def get_category_display_name(self):
        """Get category display name (alias untuk template)"""
        return dict(self.CATEGORY_CHOICES).get(self.category, self.category.title())

    # ========================================
    # FILE TYPE CHECKING METHODS
    # ========================================

    def is_image(self):
        """Check if file is an image"""
        ext = self.get_file_extension()
        return ext in ['.jpg', '.jpeg', '.png', '.gif', '.webp']

    def is_pdf(self):
        """Check if file is a PDF"""
        return self.get_file_extension() == '.pdf'

    def is_word(self):
        """Check if file is a Word document"""
        ext = self.get_file_extension()
        return ext in ['.doc', '.docx']

    def is_excel(self):
        """Check if file is an Excel document"""
        ext = self.get_file_extension()
        return ext in ['.xls', '.xlsx']

    def is_viewable(self):
        """Check if file can be viewed in browser (PDF or image)"""
        return self.is_image() or self.is_pdf()

    # ========================================
    # FILE EXISTENCE CHECKING
    # ========================================

    def file_exists(self):
        """Check if file exists on disk"""
        import os
        if not self.file:
            return False
        try:
            return os.path.exists(self.file.path)
        except Exception:
            return False

    # ========================================
    # UI HELPER METHODS
    # ========================================

    def get_icon_class(self):
        """Get Font Awesome icon class based on file type"""
        ext = self.get_file_extension()
        icon_map = {
            '.pdf': 'fa-file-pdf text-rose-400',
            '.doc': 'fa-file-word text-blue-400',
            '.docx': 'fa-file-word text-blue-400',
            '.xls': 'fa-file-excel text-emerald-400',
            '.xlsx': 'fa-file-excel text-emerald-400',
            '.jpg': 'fa-file-image text-purple-400',
            '.jpeg': 'fa-file-image text-purple-400',
            '.png': 'fa-file-image text-purple-400',
            '.gif': 'fa-file-image text-purple-400',
            '.webp': 'fa-file-image text-purple-400',
        }
        return icon_map.get(ext, 'fa-file text-gray-400')

    def get_icon_base(self):
        """Get base icon name without color class"""
        ext = self.get_file_extension()
        icon_map = {
            '.pdf': 'fa-file-pdf',
            '.doc': 'fa-file-word',
            '.docx': 'fa-file-word',
            '.xls': 'fa-file-excel',
            '.xlsx': 'fa-file-excel',
            '.jpg': 'fa-file-image',
            '.jpeg': 'fa-file-image',
            '.png': 'fa-file-image',
            '.gif': 'fa-file-image',
            '.webp': 'fa-file-image',
        }
        return icon_map.get(ext, 'fa-file')

    def get_icon_color_class(self):
        """Get color class for icon"""
        ext = self.get_file_extension()
        color_map = {
            '.pdf': 'text-rose-400',
            '.doc': 'text-blue-400',
            '.docx': 'text-blue-400',
            '.xls': 'text-emerald-400',
            '.xlsx': 'text-emerald-400',
            '.jpg': 'text-purple-400',
            '.jpeg': 'text-purple-400',
            '.png': 'text-purple-400',
            '.gif': 'text-purple-400',
            '.webp': 'text-purple-400',
        }
        return color_map.get(ext, 'text-gray-400')

    def get_file_type_display(self):
        """Get user-friendly file type name"""
        ext = self.get_file_extension()
        type_map = {
            '.pdf': 'PDF Document',
            '.doc': 'Word Document',
            '.docx': 'Word Document',
            '.xls': 'Excel Spreadsheet',
            '.xlsx': 'Excel Spreadsheet',
            '.jpg': 'JPEG Image',
            '.jpeg': 'JPEG Image',
            '.png': 'PNG Image',
            '.gif': 'GIF Image',
            '.webp': 'WebP Image',
        }
        return type_map.get(ext, 'Unknown File')

    # ========================================
    # PERMISSION CHECKING METHODS
    # ========================================

    def can_be_viewed_by(self, user):
        """Check if user can view this document"""
        if not user or not user.is_authenticated:
            return False

        # Superuser can view all
        if user.is_superuser:
            return True

        # Owner can view
        if self.user == user:
            return True

        # Uploader can view
        if self.uploaded_by == user:
            return True

        # Supervisor/Manager/Superadmin can view operator documents
        if user.role in ['manager', 'supervisor', 'superadmin']:
            return True

        return False

    def can_be_deleted_by(self, user):
        """Check if user can delete this document"""
        if not user or not user.is_authenticated:
            return False

        # Superuser can delete all
        if user.is_superuser:
            return True

        # Only uploader can delete
        if self.uploaded_by == user:
            return True

        return False

    def can_be_edited_by(self, user):
        """Check if user can edit this document metadata"""
        if not user or not user.is_authenticated:
            return False

        # Superuser can edit all
        if user.is_superuser:
            return True

        # Only uploader can edit
        if self.uploaded_by == user:
            return True

        return False

    # ========================================
    # MIME TYPE METHODS
    # ========================================

    def get_mime_type(self):
        """Get MIME type for the file"""
        import mimetypes
        if not self.file:
            return 'application/octet-stream'

        mime_type, _ = mimetypes.guess_type(self.file.name)
        return mime_type or 'application/octet-stream'

    def get_content_disposition(self, as_attachment=False):
        """Get Content-Disposition header value"""
        import os
        filename = os.path.basename(
            self.file.name) if self.file else 'document'
        disposition = 'attachment' if as_attachment else 'inline'
        return f'{disposition}; filename="{filename}"'

    # ========================================
    # VALIDATION METHODS
    # ========================================

    @staticmethod
    def get_allowed_extensions():
        """Get list of allowed file extensions"""
        return ['.pdf', '.doc', '.docx', '.xls', '.xlsx', '.jpg', '.jpeg', '.png']

    @staticmethod
    def get_max_file_size():
        """Get maximum allowed file size in bytes"""
        return 8 * 1024 * 1024  # 8MB

    @staticmethod
    def get_max_file_size_display():
        """Get maximum allowed file size in human readable format"""
        return "8 MB"

    def is_valid_file_size(self):
        """Check if file size is within allowed limit"""
        if not self.file:
            return False
        return self.file.size <= self.get_max_file_size()

    def is_valid_file_type(self):
        """Check if file type is allowed"""
        ext = self.get_file_extension()
        return ext in self.get_allowed_extensions()

    def clean(self):
        """Validate file"""
        from django.core.exceptions import ValidationError

        if self.file:
            # Validate file size (8MB)
            if not self.is_valid_file_size():
                size_mb = self.file.size / (1024 * 1024)
                raise ValidationError(
                    f'File size ({size_mb:.2f}MB) exceeds maximum allowed size ({self.get_max_file_size_display()})'
                )

            # Validate file type
            if not self.is_valid_file_type():
                ext = self.get_file_extension()
                allowed = ', '.join(self.get_allowed_extensions())
                raise ValidationError(
                    f'File type "{ext}" is not allowed. Allowed types: {allowed}'
                )

            # Set file size
            self.file_size = self.file.size

    def save(self, *args, **kwargs):
        """Override save to run validation"""
        self.clean()
        super().save(*args, **kwargs)

    # ========================================
    # DELETION METHODS
    # ========================================

    def delete(self, *args, **kwargs):
        """Override delete to remove file from storage"""
        import os

        # Delete file from storage first
        if self.file:
            try:
                if os.path.exists(self.file.path):
                    os.remove(self.file.path)
            except Exception as e:
                # Log error but continue with database deletion
                print(f"Error deleting file: {e}")

        # Delete database record
        super().delete(*args, **kwargs)

    # ========================================
    # METADATA METHODS
    # ========================================

    def get_uploaded_by_display(self):
        """Get uploader name or 'System' if None"""
        if self.uploaded_by:
            return self.uploaded_by.full_name or self.uploaded_by.username
        return 'System'

    def get_owner_display(self):
        """Get document owner name"""
        return self.user.full_name or self.user.username

    def is_uploaded_by_owner(self):
        """Check if document was uploaded by the owner"""
        return self.uploaded_by == self.user

    def get_age_days(self):
        """Get document age in days"""
        from django.utils import timezone
        delta = timezone.now() - self.created_at
        return delta.days

    def is_recent(self, days=7):
        """Check if document was uploaded recently (default: within 7 days)"""
        return self.get_age_days() <= days

    # ========================================
    # SEARCH & FILTER METHODS
    # ========================================

    @classmethod
    def search(cls, query, user=None):
        """Search documents by title or description"""
        from django.db.models import Q

        qs = cls.objects.all()

        # Filter by user if provided
        if user:
            qs = qs.filter(Q(user=user) | Q(uploaded_by=user))

        # Search by query
        if query:
            qs = qs.filter(
                Q(title__icontains=query) |
                Q(description__icontains=query) |
                Q(category__icontains=query)
            )

        return qs

    @classmethod
    def filter_by_category(cls, category, user=None):
        """Filter documents by category"""
        qs = cls.objects.filter(category=category)

        if user:
            qs = qs.filter(user=user)

        return qs

    @classmethod
    def filter_by_type(cls, file_type, user=None):
        """Filter documents by file type (image, pdf, word, excel)"""
        qs = cls.objects.all()

        if user:
            qs = qs.filter(user=user)

        # This requires filtering in Python since we can't query by file extension in DB
        # Use this method carefully with pagination
        documents = []
        for doc in qs:
            if file_type == 'image' and doc.is_image():
                documents.append(doc)
            elif file_type == 'pdf' and doc.is_pdf():
                documents.append(doc)
            elif file_type == 'word' and doc.is_word():
                documents.append(doc)
            elif file_type == 'excel' and doc.is_excel():
                documents.append(doc)

        return documents

    # ========================================
    # STATISTICS METHODS
    # ========================================

    @classmethod
    def get_total_size_for_user(cls, user):
        """Get total file size for a user in bytes"""
        from django.db.models import Sum
        total = cls.objects.filter(user=user).aggregate(
            total_size=Sum('file_size')
        )['total_size']
        return total or 0

    @classmethod
    def get_total_size_display_for_user(cls, user):
        """Get total file size for a user in human readable format"""
        total_bytes = cls.get_total_size_for_user(user)
        size = total_bytes
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} TB"

    @classmethod
    def get_document_count_by_category(cls, user):
        """Get document count grouped by category for a user"""
        from django.db.models import Count
        return cls.objects.filter(user=user).values('category').annotate(
            count=Count('id')
        ).order_by('-count')
