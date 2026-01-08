# apps/editorial/admin.py
from django.contrib import admin
from django.utils.html import format_html
from .models import EditorialJob, EditorialDailyReport, EditorialSession


@admin.register(EditorialJob)
class EditorialJobAdmin(admin.ModelAdmin):
    list_display = [
        'book_name',
        'status_badge',
        'priority_badge',
        'total_pages',
        'deadline',
        'assigned_to',
        'created_by',
        'created_at',
    ]
    list_filter = ['status', 'priority', 'created_at', 'deadline']
    search_fields = ['book_name', 'description']
    readonly_fields = ['created_at', 'updated_at', 'completed_at']
    date_hierarchy = 'created_at'

    fieldsets = (
        ('Basic Information', {
            'fields': ('book_name', 'total_pages', 'deadline', 'description')
        }),
        ('Status & Priority', {
            'fields': ('status', 'priority')
        }),
        ('Assignment', {
            'fields': ('created_by', 'assigned_to')
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at', 'completed_at'),
            'classes': ('collapse',)
        }),
    )

    def status_badge(self, obj):
        colors = {
            'planning': '#94a3b8',
            'in_progress': '#3b82f6',
            'review': '#f59e0b',
            'completed': '#10b981',
        }
        color = colors.get(obj.status, '#6b7280')
        return format_html(
            '<span style="background: {}; color: white; padding: 4px 8px; border-radius: 4px; font-size: 11px; font-weight: 600;">{}</span>',
            color, obj.get_status_display()
        )
    status_badge.short_description = 'Status'

    def priority_badge(self, obj):
        colors = {
            'low': '#6b7280',
            'medium': '#3b82f6',
            'high': '#f59e0b',
            'urgent': '#ef4444',
        }
        color = colors.get(obj.priority, '#6b7280')
        return format_html(
            '<span style="background: {}; color: white; padding: 4px 8px; border-radius: 4px; font-size: 11px; font-weight: 600;">{}</span>',
            color, obj.get_priority_display()
        )
    priority_badge.short_description = 'Priority'


@admin.register(EditorialDailyReport)
class EditorialDailyReportAdmin(admin.ModelAdmin):
    list_display = [
        'job',
        'reported_by',
        'work_date',
        'activity_type',
        'duration_display',
        'progress_percentage',
        'created_at',
    ]
    list_filter = ['work_date', 'activity_type', 'reported_by']
    search_fields = ['job__book_name', 'reported_by__full_name', 'description']
    readonly_fields = ['duration_minutes', 'created_at', 'updated_at']
    date_hierarchy = 'work_date'

    fieldsets = (
        ('Job & Reporter', {
            'fields': ('job', 'reported_by', 'work_date')
        }),
        ('Work Details', {
            'fields': ('activity_type', 'start_time', 'end_time', 'duration_minutes', 'progress_percentage')
        }),
        ('Additional Info', {
            'fields': ('description', 'attachment')
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )

    def duration_display(self, obj):
        return obj.get_duration_display()
    duration_display.short_description = 'Duration'


@admin.register(EditorialSession)
class EditorialSessionAdmin(admin.ModelAdmin):
    list_display = [
        'user',
        'job',
        'current_activity',
        'status_badge',
        'duration_display',
        'started_at',
        'ended_at',
    ]
    list_filter = ['status', 'started_at']
    search_fields = ['user__full_name', 'job__book_name', 'current_activity']
    readonly_fields = ['started_at', 'last_updated']
    date_hierarchy = 'started_at'

    fieldsets = (
        ('Session Info', {
            'fields': ('user', 'job', 'current_activity', 'status')
        }),
        ('Timestamps', {
            'fields': ('started_at', 'ended_at', 'last_updated')
        }),
    )

    def status_badge(self, obj):
        colors = {
            'active': '#10b981',
            'break': '#f59e0b',
            'completed': '#6b7280',
        }
        color = colors.get(obj.status, '#6b7280')
        return format_html(
            '<span style="background: {}; color: white; padding: 4px 8px; border-radius: 4px; font-size: 11px; font-weight: 600;">{}</span>',
            color, obj.get_status_display()
        )
    status_badge.short_description = 'Status'

    def duration_display(self, obj):
        return obj.get_duration_display()
    duration_display.short_description = 'Duration'
