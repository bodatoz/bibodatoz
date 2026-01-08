# apps/maintenance/views_profile.py - NEW FILE

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.views.decorators.http import require_POST
from apps.accounts.models import CustomUser, UserDocument
from .forms_profile import ProfileEditForm, ChangePasswordForm, UserDocumentForm
from .decorators import maintenance_access_required


def check_maintenance_profile_access(request):
    """Check if user is maintenance or head_maintenance"""
    return request.user.is_authenticated and request.user.role in ['maintenance', 'head_maintenance']


@login_required
@maintenance_access_required
def profile_view(request):
    """View profile maintenance staff"""

    user = request.user

    # My Documents: dokumen yang di-upload oleh user sendiri
    uploaded_docs = UserDocument.objects.filter(
        uploaded_by=user
    ).order_by('-created_at')

    # Received Documents: dokumen yang dikirim ke user ini oleh orang lain
    received_docs = UserDocument.objects.filter(
        user=user
    ).exclude(
        uploaded_by=user
    ).select_related('uploaded_by').order_by('-created_at')

    context = {
        'user_profile': user,
        'uploaded_docs': uploaded_docs,
        'received_docs': received_docs,
        'profile_completion': user.get_profile_completion(),
    }

    return render(request, 'maintenance/profile_view.html', context)


@login_required
@maintenance_access_required
def profile_edit(request):
    """Edit profile maintenance staff"""

    if request.method == 'POST':
        form = ProfileEditForm(
            request.POST, request.FILES, instance=request.user)

        if form.is_valid():
            # Simpan files yang di-upload sebelum di-optimize
            uploaded_avatar = request.FILES.get('avatar')
            uploaded_cover = request.FILES.get('cover_image')

            # Save form tanpa commit dulu
            user = form.save(commit=False)

            # Optimize images jika ada upload baru
            if uploaded_avatar:
                from .utils_profile import optimize_image
                user.avatar = optimize_image(uploaded_avatar, max_width=400)

            if uploaded_cover:
                from .utils_profile import optimize_cover_image
                user.cover_image = optimize_cover_image(
                    uploaded_cover, max_width=1200)

            user.save()

            messages.success(request, 'Profile updated successfully!')
            return redirect('maintenance:profile_view')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = ProfileEditForm(instance=request.user)

    context = {
        'form': form,
    }

    return render(request, 'maintenance/profile_edit.html', context)


@login_required
@maintenance_access_required
@require_POST
def change_password(request):
    """Change password"""

    form = ChangePasswordForm(request.user, request.POST)

    if form.is_valid():
        # Set new password
        new_password = form.cleaned_data['new_password']
        request.user.set_password(new_password)
        request.user.save()

        # Update session to prevent logout
        from django.contrib.auth import update_session_auth_hash
        update_session_auth_hash(request, request.user)

        messages.success(request, 'Password changed successfully!')
        return redirect('maintenance:profile_edit')
    else:
        # Pass errors back
        for field, errors in form.errors.items():
            for error in errors:
                messages.error(request, error)

        return redirect('maintenance:profile_edit')


@login_required
@maintenance_access_required
def upload_document(request):
    """Upload dokumen"""

    if request.method == 'POST':
        form = UserDocumentForm(request.POST, request.FILES)

        if form.is_valid():
            try:
                doc = form.save(commit=False)
                doc.user = request.user  # Pemilik dokumen
                doc.uploaded_by = request.user  # Yang upload
                doc.save()

                messages.success(request, 'Document uploaded successfully!')
                return redirect('maintenance:profile_view')
            except Exception as e:
                messages.error(request, f'Error uploading document: {str(e)}')
        else:
            # Display form errors
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f'{field}: {error}')

    return redirect('maintenance:profile_view')


@login_required
@maintenance_access_required
@require_POST
def delete_document(request, doc_id):
    """Delete dokumen - hanya bisa dilakukan oleh uploader"""

    try:
        # Hanya bisa delete dokumen yang di-upload oleh user sendiri
        doc = get_object_or_404(UserDocument, id=doc_id,
                                uploaded_by=request.user)

        # Delete file from storage
        if doc.file:
            try:
                doc.file.delete()
            except Exception as e:
                print(f"Error deleting file: {e}")

        doc.delete()

        messages.success(request, 'Document deleted successfully!')
    except UserDocument.DoesNotExist:
        messages.error(
            request, 'Document not found or you do not have permission to delete it.')
    except Exception as e:
        messages.error(request, f'Error deleting document: {str(e)}')

    return redirect('maintenance:profile_view')
