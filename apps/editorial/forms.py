# apps/editorial/forms.py
from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from datetime import date, time, datetime
from .models import EditorialJob, EditorialDailyReport, EditorialSession
from apps.accounts.models import CustomUser


class EditorialJobForm(forms.ModelForm):
    """Form untuk Chief Editorial membuat Job/Buku baru"""

    class Meta:
        model = EditorialJob
        fields = [
            'book_name',
            'total_pages',
            'deadline',
            'description',
            'priority',
            'assigned_to',
        ]
        widgets = {
            'book_name': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
                'placeholder': 'Enter book name...',
            }),
            'total_pages': forms.NumberInput(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
                'placeholder': '0',
                'min': '1',
            }),
            'deadline': forms.DateInput(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
                'type': 'date',
            }),
            'description': forms.Textarea(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
                'placeholder': 'Additional notes or description...',
                'rows': 4,
            }),
            'priority': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
            }),
            'assigned_to': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Filter assigned_to to only show chief_editorial and team_editorial
        self.fields['assigned_to'].queryset = CustomUser.objects.filter(
            role__in=['chief_editorial', 'team_editorial'],
            status='active'
        ).order_by('full_name')

        self.fields['assigned_to'].required = False
        self.fields['assigned_to'].empty_label = '-- Optional: Assign to team member --'
        self.fields['description'].required = False

    def clean_deadline(self):
        """Validate deadline is not in the past"""
        deadline = self.cleaned_data.get('deadline')
        if deadline and deadline < date.today():
            raise ValidationError('Deadline cannot be in the past.')
        return deadline

    def clean_total_pages(self):
        """Validate total pages is positive"""
        total_pages = self.cleaned_data.get('total_pages')
        if total_pages and total_pages < 1:
            raise ValidationError('Total pages must be at least 1.')
        return total_pages


class EditorialJobUpdateForm(forms.ModelForm):
    """Form untuk update Job (status, priority, assignment)"""

    class Meta:
        model = EditorialJob
        fields = ['status', 'priority', 'assigned_to', 'description']
        widgets = {
            'status': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
            }),
            'priority': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
            }),
            'assigned_to': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
            }),
            'description': forms.Textarea(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
                'rows': 4,
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['assigned_to'].queryset = CustomUser.objects.filter(
            role__in=['chief_editorial', 'team_editorial'],
            status='active'
        ).order_by('full_name')

        self.fields['assigned_to'].required = False
        self.fields['assigned_to'].empty_label = '-- No specific assignment --'


class EditorialDailyReportForm(forms.ModelForm):
    """Form untuk Team Editorial membuat Laporan Harian"""

    class Meta:
        model = EditorialDailyReport
        fields = [
            'job',
            'work_date',
            'activity_type',
            'start_time',
            'end_time',
            'progress_percentage',
            'description',
            'attachment',
        ]
        widgets = {
            'job': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
            }),
            'work_date': forms.DateInput(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
                'type': 'date',
            }),
            'activity_type': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
            }),
            'start_time': forms.TimeInput(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
                'type': 'time',
            }),
            'end_time': forms.TimeInput(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
                'type': 'time',
            }),
            'progress_percentage': forms.NumberInput(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
                'min': '0',
                'max': '100',
                'placeholder': '0',
            }),
            'description': forms.Textarea(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
                'placeholder': 'Optional: Describe your work today...',
                'rows': 3,
            }),
            'attachment': forms.FileInput(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Only show active jobs (not completed)
        self.fields['job'].queryset = EditorialJob.objects.exclude(
            status='completed'
        ).order_by('-created_at')

        self.fields['description'].required = False
        self.fields['attachment'].required = False

        # Set default work_date to today
        if not self.instance.pk:
            self.initial['work_date'] = date.today()

    def clean_work_date(self):
        """Validate work date is not in the future"""
        work_date = self.cleaned_data.get('work_date')
        if work_date and work_date > date.today():
            raise ValidationError('Work date cannot be in the future.')
        return work_date

    def clean(self):
        """Validate time range and attachment size"""
        cleaned_data = super().clean()
        start_time = cleaned_data.get('start_time')
        end_time = cleaned_data.get('end_time')
        attachment = cleaned_data.get('attachment')

        # Validate time range
        if start_time and end_time:
            # Convert to datetime for comparison
            start = datetime.combine(date.today(), start_time)
            end = datetime.combine(date.today(), end_time)

            # Calculate duration (handle overnight work)
            if end < start:
                # Assume overnight work, add 24 hours to end
                from datetime import timedelta
                end += timedelta(days=1)

            duration_minutes = (end - start).total_seconds() / 60

            if duration_minutes < 1:
                raise ValidationError('Duration must be at least 1 minute.')

            if duration_minutes > 1440:  # 24 hours
                raise ValidationError('Duration cannot exceed 24 hours.')

        # Validate attachment size (max 10MB)
        if attachment:
            if attachment.size > 10 * 1024 * 1024:  # 10MB
                raise ValidationError('Attachment size cannot exceed 10MB.')

        return cleaned_data


class EditorialSessionStartForm(forms.ModelForm):
    """Form untuk START session (tanpa field status)"""

    class Meta:
        model = EditorialSession
        fields = ['job', 'current_activity']  # ← HAPUS 'status'
        widgets = {
            'job': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
            }),
            'current_activity': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
                'placeholder': 'What are you working on right now?',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Only show active jobs
        self.fields['job'].queryset = EditorialJob.objects.exclude(
            status='completed'
        ).order_by('-created_at')

        self.fields['job'].required = False
        self.fields['job'].empty_label = '-- General work (not job specific) --'


# Keep EditorialSessionForm untuk UPDATE (dengan status)
class EditorialSessionForm(forms.ModelForm):
    """Form untuk UPDATE session (dengan status)"""

    class Meta:
        model = EditorialSession
        fields = ['job', 'current_activity', 'status']
        widgets = {
            'job': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
            }),
            'current_activity': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
                'placeholder': 'What are you working on right now?',
            }),
            'status': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Only show active jobs
        self.fields['job'].queryset = EditorialJob.objects.exclude(
            status='completed'
        ).order_by('-created_at')

        self.fields['job'].required = False
        self.fields['job'].empty_label = '-- General work (not job specific) --'


class QuickSessionUpdateForm(forms.Form):
    """Quick form untuk update current activity"""

    current_activity = forms.CharField(
        max_length=255,
        widget=forms.TextInput(attrs={
            'class': 'w-full px-4 py-2.5 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
            'placeholder': 'Update your current activity...',
        })
    )


class DateRangeFilterForm(forms.Form):
    """Form untuk filter by date range"""

    start_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            'class': 'px-4 py-2 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
            'type': 'date',
        })
    )
    end_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            'class': 'px-4 py-2 rounded-lg border border-gray-300 focus:ring-2 focus:ring-teal-500 focus:border-transparent',
            'type': 'date',
        })
    )

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get('start_date')
        end_date = cleaned_data.get('end_date')

        if start_date and end_date:
            if start_date > end_date:
                raise ValidationError('Start date must be before end date.')

        return cleaned_data
