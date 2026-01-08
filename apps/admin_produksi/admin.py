from django.contrib import admin
from .models import Product, ProductField, Job, Machine, NonOperatorJobType
import json


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'status', 'fields_count',
                    'jobs_count', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('name',)
    readonly_fields = ('created_at', 'updated_at')

    def fields_count(self, obj):
        return obj.fields.count()
    fields_count.short_description = 'Fields'

    def jobs_count(self, obj):
        return obj.jobs.count()
    jobs_count.short_description = 'Jobs'


@admin.register(ProductField)
class ProductFieldAdmin(admin.ModelAdmin):
    list_display = ('field_label', 'product', 'field_type',
                    'is_required', 'order', 'created_at')
    list_filter = ('product', 'field_type', 'is_required', 'created_at')
    search_fields = ('field_name', 'field_label', 'product__name')
    readonly_fields = ('created_at',)
    ordering = ('product', 'order', 'id')


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ('job_number', 'get_product_display',
                    'orders', 'status', 'deadline', 'created_at')
    list_filter = ('status', 'created_at', 'deadline')
    search_fields = ('job_number', 'product__name', 'product_name_snapshot')
    readonly_fields = ('created_at', 'completed_at', 'dynamic_data_display')

    fieldsets = (
        ('Product Information', {
            'fields': ('product', 'product_name_snapshot')
        }),
        ('Patent Fields', {
            'fields': ('job_number', 'orders', 'oplagh', 'status', 'deadline', 'hasil')
        }),
        ('Dynamic Data', {
            'fields': ('dynamic_data_display',),
            'classes': ('collapse',)
        }),
        ('Timestamps', {
            'fields': ('created_at', 'completed_at')
        }),
    )

    def get_product_display(self, obj):
        if obj.product:
            return obj.product.name
        return f"{obj.product_name_snapshot} (Deleted)"
    get_product_display.short_description = 'Product'

    def dynamic_data_display(self, obj):
        """Display formatted JSON data"""
        if obj.dynamic_data:
            return json.dumps(obj.dynamic_data, indent=2)
        return 'No dynamic data'
    dynamic_data_display.short_description = 'Dynamic Data (JSON)'


@admin.register(Machine)
class MachineAdmin(admin.ModelAdmin):
    list_display = ('machine_name', 'status', 'machine_rates', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('machine_name',)
    readonly_fields = ('created_at',)


@admin.register(NonOperatorJobType)
class NonOperatorJobTypeAdmin(admin.ModelAdmin):
    list_display = ('job_type_name', 'description', 'created_at')
    search_fields = ('job_type_name',)
    readonly_fields = ('created_at',)
