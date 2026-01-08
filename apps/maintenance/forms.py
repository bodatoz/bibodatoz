"""
MAINTENANCE MODULE FORMS
All forms for maintenance features
"""

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from datetime import datetime

from .models import (
    MaintenanceLog,
    MaintenanceSchedule,
    MaintenanceType,
    SparePartUsage,
    DailyMaintenanceReport,
)
from apps.admin_produksi.models import Machine


class MaintenanceLogForm(forms.ModelForm):
    """Form for creating/editing maintenance logs"""

    class Meta:
        model = MaintenanceLog
        fields = [
            'machine',
            'maintenance_type',
            'scheduled_date',
            'priority',
            'problem_description',
            'action_taken',
            'technician_notes',
            'labor_cost',
            'parts_cost',
            'other_cost',
            'before_photo',
            'after_photo',
        ]
        widgets = {
            'machine': forms.Select(attrs={
                'class': 'form-select bg-dark text-light border-secondary'
            }),
            'maintenance_type': forms.Select(attrs={
                'class': 'form-select bg-dark text-light border-secondary'
            }),
            'scheduled_date': forms.DateTimeInput(attrs={
                'type': 'datetime-local',
                'class': 'form-control bg-dark text-light border-secondary'
            }),
            'priority': forms.Select(attrs={
                'class': 'form-select bg-dark text-light border-secondary'
            }),
            'problem_description': forms.Textarea(attrs={
                'rows': 3,
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'Deskripsi masalah atau alasan maintenance...'
            }),
            'action_taken': forms.Textarea(attrs={
                'rows': 3,
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'Tindakan yang dilakukan...'
            }),
            'technician_notes': forms.Textarea(attrs={
                'rows': 2,
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'Catatan teknisi...'
            }),
            'labor_cost': forms.NumberInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': '0'
            }),
            'parts_cost': forms.NumberInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': '0'
            }),
            'other_cost': forms.NumberInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': '0'
            }),
            'before_photo': forms.FileInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'accept': 'image/*'
            }),
            'after_photo': forms.FileInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'accept': 'image/*'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Set default scheduled_date to now if creating new
        if not self.instance.pk:
            self.initial['scheduled_date'] = timezone.now().strftime(
                '%Y-%m-%dT%H:%M')


class MaintenanceCompleteForm(forms.Form):
    """Form for completing maintenance"""

    downtime_minutes = forms.IntegerField(
        label='Downtime (minutes)',
        min_value=0,
        required=True,
        widget=forms.NumberInput(attrs={
            'class': 'form-control bg-dark text-light border-secondary',
            'placeholder': 'Total downtime in minutes'
        })
    )

    action_taken = forms.CharField(
        label='Action Taken',
        required=True,
        widget=forms.Textarea(attrs={
            'rows': 3,
            'class': 'form-control bg-dark text-light border-secondary',
            'placeholder': 'Describe what was done...'
        })
    )

    technician_notes = forms.CharField(
        label='Technician Notes',
        required=False,
        widget=forms.Textarea(attrs={
            'rows': 2,
            'class': 'form-control bg-dark text-light border-secondary',
            'placeholder': 'Additional notes...'
        })
    )

    after_photo = forms.ImageField(
        label='After Photo',
        required=False,
        widget=forms.FileInput(attrs={
            'class': 'form-control bg-dark text-light border-secondary',
            'accept': 'image/*'
        })
    )


class MaintenanceScheduleForm(forms.ModelForm):
    """Form for creating/editing maintenance schedules"""

    class Meta:
        model = MaintenanceSchedule
        fields = [
            'machine',
            'maintenance_type',
            'title',
            'description',
            'schedule_type',
            'interval_value',
            'status',
        ]
        widgets = {
            'machine': forms.Select(attrs={
                'class': 'form-select bg-dark text-light border-secondary'
            }),
            'maintenance_type': forms.Select(attrs={
                'class': 'form-select bg-dark text-light border-secondary'
            }),
            'title': forms.TextInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'Contoh: Ganti Oli Mesin, Cleaning Recovery Roll'
            }),
            'description': forms.Textarea(attrs={
                'rows': 2,
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'Deskripsi detail schedule...'
            }),
            'schedule_type': forms.Select(attrs={
                'class': 'form-select bg-dark text-light border-secondary'
            }),
            'interval_value': forms.NumberInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': '100'
            }),
            'status': forms.Select(attrs={
                'class': 'form-select bg-dark text-light border-secondary'
            }),
        }

    def clean(self):
        cleaned_data = super().clean()
        schedule_type = cleaned_data.get('schedule_type')
        interval_value = cleaned_data.get('interval_value')

        if interval_value and interval_value < 1:
            raise ValidationError('Interval value must be at least 1')

        return cleaned_data


class SparePartUsageForm(forms.ModelForm):
    """Form for adding spare parts to maintenance log"""

    class Meta:
        model = SparePartUsage
        fields = [
            'part_name',
            'part_number',
            'quantity',
            'unit',
            'unit_price',
            'notes',
            'warehouse_reference',
        ]
        widgets = {
            'part_name': forms.TextInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'Nama spare part'
            }),
            'part_number': forms.TextInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'Part number / SKU (opsional)'
            }),
            'quantity': forms.NumberInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': '1',
                'step': '0.01'
            }),
            'unit': forms.TextInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'pcs, meter, liter, kg'
            }),
            'unit_price': forms.NumberInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': '0',
                'step': '0.01'
            }),
            'notes': forms.Textarea(attrs={
                'rows': 2,
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'Catatan tambahan...'
            }),
            'warehouse_reference': forms.TextInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'Nomor transaksi warehouse (opsional)'
            }),
        }


class DailyMaintenanceReportForm(forms.ModelForm):
    """Form for creating daily maintenance reports"""

    class Meta:
        model = DailyMaintenanceReport
        fields = [
            'report_date',
            'report_type',
            'machine',
            'title',
            'description',
            'issues_found',
            'actions_taken',
            'recommendations',
            'photo1',
            'photo2',
            'photo3',
        ]
        widgets = {
            'report_date': forms.DateInput(attrs={
                'type': 'date',
                'class': 'form-control bg-dark text-light border-secondary'
            }),
            'report_type': forms.Select(attrs={
                'class': 'form-select bg-dark text-light border-secondary'
            }),
            'machine': forms.Select(attrs={
                'class': 'form-select bg-dark text-light border-secondary'
            }),
            'title': forms.TextInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'Judul laporan'
            }),
            'description': forms.Textarea(attrs={
                'rows': 4,
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'Deskripsi detail aktivitas/temuan hari ini...'
            }),
            'issues_found': forms.Textarea(attrs={
                'rows': 3,
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'Masalah yang ditemukan (jika ada)...'
            }),
            'actions_taken': forms.Textarea(attrs={
                'rows': 3,
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'Tindakan yang sudah dilakukan...'
            }),
            'recommendations': forms.Textarea(attrs={
                'rows': 2,
                'class': 'form-control bg-dark text-light border-secondary',
                'placeholder': 'Rekomendasi untuk perbaikan/tindak lanjut...'
            }),
            'photo1': forms.FileInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'accept': 'image/*'
            }),
            'photo2': forms.FileInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'accept': 'image/*'
            }),
            'photo3': forms.FileInput(attrs={
                'class': 'form-control bg-dark text-light border-secondary',
                'accept': 'image/*'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Set default report_date to today if creating new
        if not self.instance.pk:
            self.initial['report_date'] = timezone.now().date()

        # Make machine optional for general reports
        self.fields['machine'].required = False

    def clean(self):
        cleaned_data = super().clean()
        report_type = cleaned_data.get('report_type')
        machine = cleaned_data.get('machine')

        # If report type is 'machine', machine is required
        if report_type == 'machine' and not machine:
            raise ValidationError({
                'machine': 'Machine is required for machine report type'
            })

        return cleaned_data


class QuickDailyReportForm(forms.Form):
    """Quick form for daily report (simplified)"""

    report_date = forms.DateField(
        label='Report Date',
        widget=forms.DateInput(attrs={
            'type': 'date',
            'class': 'form-control bg-dark text-light border-secondary'
        }),
        initial=timezone.now().date()
    )

    report_type = forms.ChoiceField(
        label='Report Type',
        choices=DailyMaintenanceReport.REPORT_TYPE_CHOICES,
        widget=forms.Select(attrs={
            'class': 'form-select bg-dark text-light border-secondary'
        })
    )

    machine = forms.ModelChoiceField(
        label='Machine',
        queryset=Machine.objects.all(),
        required=False,
        widget=forms.Select(attrs={
            'class': 'form-select bg-dark text-light border-secondary'
        })
    )

    title = forms.CharField(
        label='Title',
        max_length=200,
        widget=forms.TextInput(attrs={
            'class': 'form-control bg-dark text-light border-secondary',
            'placeholder': 'Brief title...'
        })
    )

    description = forms.CharField(
        label='Description',
        widget=forms.Textarea(attrs={
            'rows': 4,
            'class': 'form-control bg-dark text-light border-secondary',
            'placeholder': 'Describe what you did today...'
        })
    )


class MaintenanceFilterForm(forms.Form):
    """Filter form for maintenance history"""

    machine = forms.ModelChoiceField(
        label='Machine',
        queryset=Machine.objects.all(),
        required=False,
        empty_label='All Machines',
        widget=forms.Select(attrs={
            'class': 'form-select bg-dark text-light border-secondary'
        })
    )

    maintenance_type = forms.ModelChoiceField(
        label='Type',
        queryset=MaintenanceType.objects.filter(is_active=True),
        required=False,
        empty_label='All Types',
        widget=forms.Select(attrs={
            'class': 'form-select bg-dark text-light border-secondary'
        })
    )

    status = forms.ChoiceField(
        label='Status',
        choices=[('', 'All Status')] + MaintenanceLog.STATUS_CHOICES,
        required=False,
        widget=forms.Select(attrs={
            'class': 'form-select bg-dark text-light border-secondary'
        })
    )

    priority = forms.ChoiceField(
        label='Priority',
        choices=[('', 'All Priorities')] + MaintenanceLog.PRIORITY_CHOICES,
        required=False,
        widget=forms.Select(attrs={
            'class': 'form-select bg-dark text-light border-secondary'
        })
    )

    date_from = forms.DateField(
        label='From Date',
        required=False,
        widget=forms.DateInput(attrs={
            'type': 'date',
            'class': 'form-control bg-dark text-light border-secondary'
        })
    )

    date_to = forms.DateField(
        label='To Date',
        required=False,
        widget=forms.DateInput(attrs={
            'type': 'date',
            'class': 'form-control bg-dark text-light border-secondary'
        })
    )
