# apps/supervisor/forms_profile.py

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from apps.accounts.models import CustomUser, UserDocument


class ProfileEditForm(forms.ModelForm):
    """Form untuk edit profile supervisor/manager"""

    # Skills as comma-separated text for easier input
    skills_text = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white placeholder-slate-500',
            'placeholder': 'e.g., Team Leadership, Production Planning, Quality Management'
        }),
        help_text='Separate with comma (,)'
    )

    class Meta:
        model = CustomUser
        fields = [
            'email', 'phone', 'gender',
            'bio', 'address', 'city', 'country',
            'avatar', 'cover_image', 'signature'  # ✅ ADDED signature
        ]

        widgets = {
            'email': forms.EmailInput(attrs={
                'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white placeholder-slate-500',
                'placeholder': 'your.email@example.com'
            }),
            'phone': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white placeholder-slate-500',
                'placeholder': '+62 812 3456 7890'
            }),
            'gender': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white'
            }),
            'bio': forms.Textarea(attrs={
                'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white placeholder-slate-500',
                'rows': 4,
                'placeholder': 'Tell us about yourself...'
            }),
            'address': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white placeholder-slate-500',
                'placeholder': 'Your street address'
            }),
            'city': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white placeholder-slate-500',
                'placeholder': 'City'
            }),
            'country': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white placeholder-slate-500',
                'placeholder': 'Country'
            }),
            'avatar': forms.FileInput(attrs={
                'class': 'hidden',
                'accept': 'image/*',
                'id': 'avatar-input'
            }),
            'cover_image': forms.FileInput(attrs={
                'class': 'hidden',
                'accept': 'image/*',
                'id': 'cover-input'
            }),
            # ✅ NEW: Signature widget
            'signature': forms.FileInput(attrs={
                'class': 'hidden',
                'accept': 'image/png,image/jpeg,image/jpg',
                'id': 'signature-input'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Populate skills_text from skills JSON
        if self.instance and self.instance.skills:
            self.fields['skills_text'].initial = ', '.join(
                self.instance.skills)

    def clean_avatar(self):
        avatar = self.cleaned_data.get('avatar')

        # Hanya validasi jika ada file baru yang di-upload (UploadedFile)
        if avatar and isinstance(avatar, UploadedFile):
            # Check file size (max 2MB for avatar)
            if avatar.size > 2 * 1024 * 1024:
                raise ValidationError('Avatar image size cannot exceed 2MB')

            # Check file type
            if not avatar.content_type.startswith('image/'):
                raise ValidationError('File must be an image')

        return avatar

    def clean_cover_image(self):
        cover = self.cleaned_data.get('cover_image')

        # Hanya validasi jika ada file baru yang di-upload (UploadedFile)
        if cover and isinstance(cover, UploadedFile):
            # Check file size (max 3MB for cover)
            if cover.size > 3 * 1024 * 1024:
                raise ValidationError('Cover image size cannot exceed 3MB')

            # Check file type
            if not cover.content_type.startswith('image/'):
                raise ValidationError('File must be an image')

        return cover

    def clean_signature(self):
        """✅ NEW: Validate signature upload"""
        signature = self.cleaned_data.get('signature')

        # Hanya validasi jika ada file baru yang di-upload (UploadedFile)
        if signature and isinstance(signature, UploadedFile):
            # Check file size (max 1MB for signature)
            if signature.size > 1 * 1024 * 1024:
                raise ValidationError('Signature image size cannot exceed 1MB')

            # Check file type
            if not signature.content_type.startswith('image/'):
                raise ValidationError('Signature must be an image file')

            # Recommended: PNG for transparency
            if signature.content_type not in ['image/png', 'image/jpeg', 'image/jpg']:
                raise ValidationError(
                    'Signature must be PNG or JPEG format. PNG with transparent background is recommended.')

        return signature

    def save(self, commit=True):
        instance = super().save(commit=False)

        # Parse skills from comma-separated text
        skills_text = self.cleaned_data.get('skills_text', '')
        if skills_text:
            # Split by comma and clean up
            skills_list = [s.strip()
                           for s in skills_text.split(',') if s.strip()]
            instance.skills = skills_list
        else:
            instance.skills = []

        # Update profile_updated_at
        from django.utils import timezone
        instance.profile_updated_at = timezone.now()

        if commit:
            instance.save()

        return instance


class ChangePasswordForm(forms.Form):
    """Form untuk change password"""

    old_password = forms.CharField(
        min_length=5,
        widget=forms.PasswordInput(attrs={
            'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white placeholder-slate-500',
            'placeholder': 'Enter your current password'
        })
    )

    new_password = forms.CharField(
        min_length=5,
        widget=forms.PasswordInput(attrs={
            'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white placeholder-slate-500',
            'placeholder': 'Enter new password (min. 5 characters)'
        })
    )

    confirm_password = forms.CharField(
        min_length=5,
        widget=forms.PasswordInput(attrs={
            'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white placeholder-slate-500',
            'placeholder': 'Confirm new password'
        })
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_old_password(self):
        old_password = self.cleaned_data.get('old_password')
        if not self.user.check_password(old_password):
            raise ValidationError('Current password is incorrect')
        return old_password

    def clean(self):
        cleaned_data = super().clean()
        new_password = cleaned_data.get('new_password')
        confirm_password = cleaned_data.get('confirm_password')

        if new_password and confirm_password:
            if new_password != confirm_password:
                raise ValidationError('New passwords do not match')

        return cleaned_data


class UserDocumentForm(forms.ModelForm):
    """Form untuk upload dokumen"""

    class Meta:
        model = UserDocument
        fields = ['title', 'category', 'file', 'description']

        widgets = {
            'title': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white placeholder-slate-500',
                'placeholder': 'Document title'
            }),
            'category': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white'
            }),
            'file': forms.FileInput(attrs={
                'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white file:mr-4 file:py-2 file:px-4 file:rounded-lg file:border-0 file:text-sm file:font-semibold file:bg-orange-500/20 file:text-orange-400 hover:file:bg-orange-500/30',
                'accept': '.pdf,.doc,.docx,.xls,.xlsx,.jpg,.jpeg,.png'
            }),
            'description': forms.Textarea(attrs={
                'class': 'w-full px-4 py-2.5 border border-slate-700 bg-slate-800/50 rounded-lg focus:ring-2 focus:ring-orange-500 focus:border-orange-500 transition-all text-white placeholder-slate-500',
                'rows': 3,
                'placeholder': 'Optional description'
            }),
        }

    def clean_file(self):
        file = self.cleaned_data.get('file')

        if file and isinstance(file, UploadedFile):
            # Check file size (max 8MB)
            if file.size > 8 * 1024 * 1024:
                raise ValidationError('File size cannot exceed 8MB')

            # Check file extension
            allowed_extensions = ['.pdf', '.doc', '.docx',
                                  '.xls', '.xlsx', '.jpg', '.jpeg', '.png']
            file_ext = '.' + file.name.split('.')[-1].lower()

            if file_ext not in allowed_extensions:
                raise ValidationError(
                    f'File type not allowed. Allowed types: {", ".join(allowed_extensions)}')

        return file


class UserDocumentUploadForm(forms.ModelForm):
    """Form untuk upload dokumen user"""

    class Meta:
        model = UserDocument
        fields = ['title', 'category', 'file', 'description']
        widgets = {
            'title': forms.TextInput(attrs={
                'class': 'w-full bg-dark-800 border border-white/10 rounded-lg px-4 py-2.5 text-white focus:outline-none focus:border-orange-500 transition-colors',
                'placeholder': 'Document title'
            }),
            'category': forms.Select(attrs={
                'class': 'w-full bg-dark-800 border border-white/10 rounded-lg px-4 py-2.5 text-white focus:outline-none focus:border-orange-500 transition-colors'
            }),
            'description': forms.Textarea(attrs={
                'class': 'w-full bg-dark-800 border border-white/10 rounded-lg px-4 py-2.5 text-white focus:outline-none focus:border-orange-500 transition-colors',
                'placeholder': 'Document description (optional)',
                'rows': 3
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['description'].required = False
