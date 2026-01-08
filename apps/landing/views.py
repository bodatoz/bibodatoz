from django.shortcuts import redirect, render
from django.db.models import Count, Q
from django.utils import timezone
from apps.admin_produksi.models import Job
from apps.accounts.models import CustomUser
from apps.warehouse.models import Item


def home(request):
    """Landing page with real statistics"""

    # Get real statistics
    total_jobs = Job.objects.count()
    jobs_this_month = Job.objects.filter(
        created_at__year=timezone.now().year,
        created_at__month=timezone.now().month
    ).count()

    active_users = CustomUser.objects.filter(
        status='active',
        is_active=True
    ).count()

    total_items = Item.objects.filter(is_active=True).count()

    # Job status breakdown
    jobs_ongoing = Job.objects.filter(status='ONGOING').count()
    jobs_finish = Job.objects.filter(status='FINISH').count()

    context = {
        'total_jobs': total_jobs,
        'jobs_this_month': jobs_this_month,
        'active_users': active_users,
        'total_items': total_items,
        'jobs_ongoing': jobs_ongoing,
        'jobs_finish': jobs_finish,
    }

    return render(request, 'landing/home.html', context)


def solutions(request):
    """Solutions page showcasing all 6 modules"""
    return render(request, 'landing/solutions.html')


def workflow(request):
    """Workflow page showing production process"""
    return render(request, 'landing/workflow.html')


def finance(request):
    """Finance & COGS page with calculator"""
    return render(request, 'landing/finance.html')


def contact(request):
    """Contact page with form and information"""
    context = {
        'company_name': 'Indonesia Publishing House',
        'address': 'Jl. Jend. H. Amir Machmud No.72, Campaka, Bandung, Jawa Barat 40184',
        'email': 'manutrackiph@gmail.com',
        'phone': '+62 821-1821-1804',
    }
    return render(request, 'landing/contact.html', context)


def login_portal(request):
    """
    ✅ UPDATED: Login portal with next parameter support
    """
    # Check if user already logged in
    if request.user.is_authenticated:
        # Get next parameter
        next_url = request.GET.get('next')
        if next_url:
            return redirect(next_url)

        # Redirect based on role
        role = request.user.role
        if role in ['operator', 'non-operator']:
            return redirect('operator:dashboard')
        elif role in ['supervisor', 'manager']:
            return redirect('supervisor:dashboard')
        elif role in ['admin', 'admin_produksi']:
            return redirect('admin_produksi:dashboard')
        elif role in ['keuangan', 'staff_keuangan']:
            return redirect('keuangan:dashboard')
        elif role == 'warehouse_admin':
            return redirect('warehouse:dashboard')
        elif role in ['maintenance', 'head_maintenance']:
            return redirect('maintenance:dashboard')
        elif role in ['chief_editorial', 'team_editorial']:
            return redirect('editorial:dashboard')
        else:
            return redirect('landing:home')

    # Get next parameter to pass to login forms
    next_url = request.GET.get('next', '')

    context = {
        'next_url': next_url,  # Pass to template
    }

    return render(request, 'landing/login_portal.html', context)
