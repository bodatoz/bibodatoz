from django.contrib import admin
from .models import WorkScheduleConfig, EmployeeSalary, SalaryHistory


@admin.register(WorkScheduleConfig)
class WorkScheduleConfigAdmin(admin.ModelAdmin):
    list_display = ['month', 'total_working_days', 'hours_per_day',
                    'total_working_hours', 'overtime_multiplier', 'created_at']
    list_filter = ['month', 'created_at']
    search_fields = ['month', 'notes']
    readonly_fields = ['created_at', 'updated_at']


@admin.register(EmployeeSalary)
class EmployeeSalaryAdmin(admin.ModelAdmin):
    list_display = ['employee', 'month', 'total_salary', 'total_working_hours',
                    'hourly_rate', 'overtime_rate', 'is_active']
    list_filter = ['month', 'is_active', 'created_at']
    search_fields = ['employee__full_name', 'employee__username']
    readonly_fields = ['total_salary', 'hourly_rate', 'overtime_rate',
                       'created_at', 'updated_at']

    fieldsets = (
        ('Employee Info', {
            'fields': ('employee', 'month', 'is_active')
        }),
        ('Salary Components', {
            'fields': ('base_salary', 'allowances', 'deductions', 'total_salary')
        }),
        ('Working Hours', {
            'fields': ('work_schedule', 'total_working_hours')
        }),
        ('Calculated Rates', {
            'fields': ('overtime_multiplier', 'hourly_rate', 'overtime_rate')
        }),
        ('Notes', {
            'fields': ('notes',)
        }),
        ('Metadata', {
            'fields': ('created_by', 'created_at', 'updated_at')
        }),
    )


@admin.register(SalaryHistory)
class SalaryHistoryAdmin(admin.ModelAdmin):
    list_display = ['employee_salary', 'action', 'hourly_rate',
                    'overtime_rate', 'changed_by', 'changed_at']
    list_filter = ['action', 'changed_at']
    search_fields = ['employee_salary__employee__full_name']
    readonly_fields = ['changed_at']
