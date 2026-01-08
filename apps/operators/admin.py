from django.contrib import admin
from .models import JobSession, JobSessionAssistant, SavedReport
import json


@admin.register(JobSession)
class JobSessionAdmin(admin.ModelAdmin):
    list_display = ('id', 'job', 'operator', 'machine', 'start_time', 'end_time',
                    'duration_minutes', 'report_sent')
    list_filter = ('report_sent', 'start_time', 'machine')
    search_fields = ('job__job_number', 'operator__full_name',
                     'machine__machine_name')
    readonly_fields = ('created_at', 'updated_at', 'hasil_display')

    fieldsets = (
        ('Session Info', {
            'fields': ('job', 'operator', 'machine')
        }),
        ('Time Tracking', {
            'fields': ('start_time', 'end_time', 'duration_minutes')
        }),
        ('Results', {
            'fields': ('hasil_display', 'keterangan', 'report_sent')
        }),
        ('Metadata', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )

    def hasil_display(self, obj):
        if obj.hasil:
            return json.dumps(obj.hasil, indent=2)
        return '-'
    hasil_display.short_description = 'Hasil (JSON)'


@admin.register(JobSessionAssistant)
class JobSessionAssistantAdmin(admin.ModelAdmin):
    list_display = ('id', 'session', 'assistant',
                    'duration_minutes', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('session__job__job_number', 'assistant__full_name')


@admin.register(SavedReport)
class SavedReportAdmin(admin.ModelAdmin):
    list_display = ('id', 'job_number', 'operator_name', 'machine_name',
                    'durasi', 'saved_at')
    list_filter = ('saved_at', 'machine', 'operator')
    search_fields = ('job_number', 'operator_name', 'machine_name')
    readonly_fields = ('saved_at', 'hasil_display', 'job_data_display')

    def hasil_display(self, obj):
        if obj.hasil:
            return json.dumps(obj.hasil, indent=2)
        return '-'
    hasil_display.short_description = 'Hasil (JSON)'

    def job_data_display(self, obj):
        if obj.job_data:
            return json.dumps(obj.job_data, indent=2)
        return '-'
    job_data_display.short_description = 'Job Data (JSON)'
