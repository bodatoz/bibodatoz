# apps/keuangan/views_cogm.py


from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q, Sum, Count, F, DecimalField, Avg
from django.http import JsonResponse, FileResponse
from django.utils import timezone
from decimal import Decimal
from datetime import datetime, timedelta
from dateutil.relativedelta import relativedelta
import tempfile
from collections import defaultdict
from apps.accounts.models import CustomUser
from apps.admin_produksi.models import Job
from apps.operators.models import SavedReport
from apps.warehouse.models import GoodsIssue, ProductionReturn, StockTransaction
from apps.supervisor.models import BookBudget
from .models import COGMCalculation, COGMCalculationHistory, COGMOverheadItem, COGMActualResult


def role_required(allowed_roles):
    """Decorator untuk memastikan user memiliki role yang sesuai"""
    def decorator(view_func):
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                messages.error(request, 'Silakan login terlebih dahulu.')
                return redirect('accounts:login_keuangan')

            if request.user.role not in allowed_roles:
                messages.error(
                    request, 'Anda tidak memiliki akses ke halaman ini.')
                return redirect('accounts:logout')

            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator



# ==================== HELPER FUNCTIONS ====================

def calculate_labor_cost_for_job(job_number):
    """
    ✅ FIXED: Menghitung total labor cost dengan support 2 tipe overtime
    CRITICAL FIX: TIDAK ADA logic terpisah untuk non_operator_job_type!
    Semua report menggunakan salary rate dari operator tersebut.
    """
    from .models import EmployeeSalary

    reports = SavedReport.objects.filter(
        job_number=job_number).order_by('end_time')

    operator_cost_total = Decimal('0')
    assistant_cost_total = Decimal('0')
    total_hours = Decimal('0')

    operator_details = []
    assistant_details = []

    for report in reports:
        duration_hours = Decimal(report.durasi) / Decimal('60')
        total_hours += duration_hours

        report_month_str = report.end_time.strftime('%Y-%m')

        # ==================== OPERATOR COST ====================
        # ✅ SEMUA report (termasuk non-operator job type) menggunakan salary rate
        if report.operator:
            try:
                salary = EmployeeSalary.objects.get(
                    employee=report.operator,
                    month=report_month_str
                )
                # ✅ Check overtime type untuk operator
                if report.is_special_overtime:
                    operator_rate = salary.special_overtime_rate
                elif report.is_overtime:
                    operator_rate = salary.overtime_rate
                else:
                    operator_rate = salary.hourly_rate
            except EmployeeSalary.DoesNotExist:
                # Fallback to user's default rate
                base_rate = report.operator.rate if report.operator.rate else Decimal(
                    '0')
                if report.is_special_overtime:
                    operator_rate = base_rate * Decimal('3.0')
                elif report.is_overtime:
                    operator_rate = base_rate * Decimal('1.5')
                else:
                    operator_rate = base_rate

            operator_cost = duration_hours * operator_rate
            operator_cost_total += operator_cost

            # ✅ Display name: tambahkan job type info jika ada
            if report.non_operator_job_type:
                display_name = f"{report.operator_name} ({report.non_operator_job_type_name})"
            else:
                display_name = report.operator_name

            operator_details.append({
                'name': display_name,
                'month': report_month_str,
                'hours': duration_hours,
                'rate': operator_rate,
                'cost': operator_cost,
                'is_overtime': report.is_overtime,
                'is_special_overtime': report.is_special_overtime,
            })

        # ==================== ASSISTANT COST ====================
        for asst_data in report.assistant_data:
            asst_duration_hours = Decimal(
                asst_data.get('duration', 0)) / Decimal('60')

            try:
                assistant_user = CustomUser.objects.get(id=asst_data['id'])

                try:
                    salary = EmployeeSalary.objects.get(
                        employee=assistant_user,
                        month=report_month_str
                    )
                    # ✅ Check overtime type untuk assistant
                    if report.is_special_overtime:
                        asst_rate = salary.special_overtime_rate
                    elif report.is_overtime:
                        asst_rate = salary.overtime_rate
                    else:
                        asst_rate = salary.hourly_rate
                except EmployeeSalary.DoesNotExist:
                    base_rate = assistant_user.rate if assistant_user.rate else Decimal(
                        '0')
                    if report.is_special_overtime:
                        asst_rate = base_rate * Decimal('3.0')
                    elif report.is_overtime:
                        asst_rate = base_rate * Decimal('1.5')
                    else:
                        asst_rate = base_rate

                asst_cost = asst_duration_hours * asst_rate
                assistant_cost_total += asst_cost

                assistant_details.append({
                    'name': asst_data['name'],
                    'month': report_month_str,
                    'hours': asst_duration_hours,
                    'rate': asst_rate,
                    'cost': asst_cost,
                    'is_overtime': report.is_overtime,
                    'is_special_overtime': report.is_special_overtime,
                })
            except CustomUser.DoesNotExist:
                pass

    # ==================== AGGREGATE DETAILS ====================
    def aggregate_details(details):
        aggregated = {}
        for d in details:
            key = (d['name'], d['month'])
            if key not in aggregated:
                aggregated[key] = {
                    'name': d['name'],
                    'month': d['month'],
                    'hours': Decimal('0'),
                    'rate': d['rate'],
                    'cost': Decimal('0')
                }
            aggregated[key]['hours'] += d['hours']
            aggregated[key]['cost'] += d['cost']
        return list(aggregated.values())

    return {
        'operator_cost': operator_cost_total,
        'assistant_cost': assistant_cost_total,
        'total_labor_cost': operator_cost_total + assistant_cost_total,
        'total_hours': total_hours,
        'operator_details': aggregate_details(operator_details),
        'assistant_details': aggregate_details(assistant_details)
    }


def calculate_machine_cost_for_job(job_number):
    """
    Menghitung machine cost berdasarkan durasi mesin dan rate listrik
    """
    reports = SavedReport.objects.filter(
        job_number=job_number,
        machine__isnull=False
    ).select_related('machine')

    machine_costs = {}
    total_machine_cost = Decimal('0')
    total_machine_hours = Decimal('0')

    for report in reports:
        duration_hours = Decimal(report.durasi) / Decimal('60')
        machine_rate = report.machine.machine_rates
        cost = duration_hours * machine_rate

        machine_name = report.machine.machine_name
        if machine_name not in machine_costs:
            machine_costs[machine_name] = {
                'machine_name': machine_name,
                'hours': Decimal('0'),
                'rate': machine_rate,
                'cost': Decimal('0')
            }

        machine_costs[machine_name]['hours'] += duration_hours
        machine_costs[machine_name]['cost'] += cost

        total_machine_cost += cost
        total_machine_hours += duration_hours

    return {
        'total_machine_cost': total_machine_cost,
        'total_machine_hours': total_machine_hours,
        'machine_details': list(machine_costs.values())
    }


def calculate_direct_material_cost_for_job(job_number):
    """
    Menghitung direct material cost dari StockTransaction
    Formula: GI (outgoing_job) - PR (return_from_production)
    """
    # Get GI transactions (outgoing for this job)
    gi_transactions = StockTransaction.objects.filter(
        job_number__job_number=job_number,
        transaction_type='outgoing_job'
    ).select_related('item')

    # Get PR transactions (returns for this job)
    pr_transactions = StockTransaction.objects.filter(
        job_number__job_number=job_number,
        transaction_type='return_from_production'
    ).select_related('item')

    # Calculate GI cost (negative quantity, so abs)
    gi_total = Decimal('0')
    gi_details = []
    for trx in gi_transactions:
        cost = abs(trx.quantity) * trx.unit_cost
        gi_total += cost
        gi_details.append({
            'item_sku': trx.item.sku,
            'item_name': trx.item.name,  # Changed from item_name to name
            'quantity': abs(trx.quantity),
            'uom': trx.uom,
            'unit_cost': trx.unit_cost,
            'total_cost': cost,
            'transaction_date': trx.transaction_date,
            'reference': trx.reference_number
        })

    # Calculate PR cost (positive quantity for returns)
    pr_total = Decimal('0')
    pr_details = []
    for trx in pr_transactions:
        cost = abs(trx.quantity) * trx.unit_cost
        pr_total += cost
        pr_details.append({
            'item_sku': trx.item.sku,
            'item_name': trx.item.name,  # Changed from item_name to name
            'quantity': abs(trx.quantity),
            'uom': trx.uom,
            'unit_cost': trx.unit_cost,
            'total_cost': cost,
            'transaction_date': trx.transaction_date,
            'reference': trx.reference_number
        })

    net_material_cost = gi_total - pr_total

    return {
        'gi_cost': gi_total,
        'pr_cost': pr_total,
        'net_material_cost': net_material_cost,
        'gi_details': gi_details,
        'pr_details': pr_details
    }


def get_indirect_material_data(start_date, end_date):
    """
    Get indirect material yang keluar dalam date range tertentu
    Dari IndirectRequisition yang sudah completed
    """
    # Get transactions for indirect materials
    indirect_transactions = StockTransaction.objects.filter(
        transaction_type='outgoing_indirect',
        transaction_date__gte=start_date,
        transaction_date__lte=end_date
    ).select_related('item')

    total_indirect = Decimal('0')
    indirect_details = []

    for trx in indirect_transactions:
        cost = abs(trx.quantity) * trx.unit_cost
        total_indirect += cost
        indirect_details.append({
            'item_sku': trx.item.sku,
            'item_name': trx.item.name,  # Changed from item_name to name
            'quantity': abs(trx.quantity),
            'uom': trx.uom,
            'unit_cost': trx.unit_cost,
            'total_cost': cost,
            'transaction_date': trx.transaction_date,
            'reference': trx.reference_number
        })

    return {
        'total_indirect': total_indirect,
        'indirect_details': indirect_details
    }


def get_finished_jobs_count_in_period(start_date, end_date):
    """
    Hitung jumlah job yang FINISH dalam periode tertentu
    Untuk hint pembagi FOH
    """
    return Job.objects.filter(
        status='FINISH',
        completed_at__gte=start_date,
        completed_at__lte=end_date
    ).count()


# ==================== VIEWS ====================

@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin'])
def cogm_calculation_list(request):
    """List job yang finished dan list perhitungan COGM"""

    # Finished jobs yang belum ada COGM Actual Result
    finished_jobs = Job.objects.filter(
        status='FINISH').order_by('-completed_at')
    calculated_job_numbers = COGMActualResult.objects.values_list(
        'job_number', flat=True)
    available_jobs = finished_jobs.exclude(
        job_number__in=calculated_job_numbers)

    # Existing calculations (semua status)
    calculations = COGMCalculation.objects.select_related(
        'job', 'created_by', 'saved_by'
    ).order_by('-created_at')

    # Filters
    status_filter = request.GET.get('status', '')
    job_filter = request.GET.get('job', '')

    if status_filter:
        calculations = calculations.filter(status=status_filter)
    if job_filter:
        calculations = calculations.filter(
            Q(job__job_number__icontains=job_filter) |
            Q(calculation_number__icontains=job_filter)
        )

    # Statistics
    calculated_count = calculations.filter(status='calculated').count()
    saved_count = calculations.filter(status='saved').count()

    context = {
        'available_jobs': available_jobs[:20],
        'calculations': calculations,
        'status_filter': status_filter,
        'job_filter': job_filter,
        'calculated_count': calculated_count,
        'saved_count': saved_count,
    }

    return render(request, 'keuangan/cogm_calculation_list.html', context)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin'])
def cogm_calculation_create(request, job_number):
    """Create/edit COGM calculation untuk job"""

    job = get_object_or_404(Job, job_number=job_number, status='FINISH')

    # Check if already saved
    if COGMActualResult.objects.filter(job_number=job_number).exists():
        messages.warning(
            request, 'Job ini sudah memiliki perhitungan final yang tersimpan!')
        return redirect('keuangan:cogm_calculation_list')

    # Get or create draft/calculated calculation
    calculation, created = COGMCalculation.objects.get_or_create(
        job=job,
        status__in=['draft', 'calculated'],
        defaults={
            'calculation_number': COGMCalculation.generate_calc_number(),
            'calculation_date': timezone.now().date(),
            'created_by': request.user,
            'status': 'draft'
        }
    )

    # Try to get budget
    try:
        budget = BookBudget.objects.get(job_number=job_number)
        if not calculation.budget:
            calculation.budget = budget
            calculation.save(update_fields=['budget'])
    except BookBudget.DoesNotExist:
        budget = None

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'calculate':
            # ========== 1. LABOR COST (Tetap sama) ==========
            labor_data = calculate_labor_cost_for_job(job_number)
            calculation.total_labor_cost = labor_data['total_labor_cost']
            calculation.operator_cost = labor_data['operator_cost']
            calculation.assistant_cost = labor_data['assistant_cost']
            calculation.total_labor_hours = labor_data['total_hours']

            # ========== 2. DIRECT MATERIAL COST (Tetap sama) ==========
            material_data = calculate_direct_material_cost_for_job(job_number)
            calculation.direct_material_cost = material_data['net_material_cost']
            calculation.goods_issue_cost = material_data['gi_cost']
            calculation.production_return_cost = material_data['pr_cost']

            # ========== 3. FACTORY OVERHEAD (UPDATED!) ==========
            # PENTING: Machine cost MASUK ke overhead, bukan field terpisah!

            # 3A. Machine Cost (masuk FOH)
            machine_data = calculate_machine_cost_for_job(job_number)
            calculation.foh_machine_cost = machine_data['total_machine_cost']
            calculation.foh_machine_hours = machine_data['total_machine_hours']

            foh_machine_method = request.POST.get(
                'foh_machine_divider', 'direct')
            foh_machine_value = Decimal(
                request.POST.get('foh_machine_divider_value', '1'))

            calculation.foh_machine_divider_type = foh_machine_method
            calculation.foh_machine_divider_value = foh_machine_value

            # Calculate allocation
            if foh_machine_method == 'direct':
                calculation.foh_machine_allocation = calculation.foh_machine_cost
            elif foh_machine_method == 'oplagh' and job.oplagh:
                calculation.foh_machine_allocation = (
                    calculation.foh_machine_cost / foh_machine_value) * Decimal(job.oplagh)
            elif foh_machine_method == 'orders' and job.orders:
                calculation.foh_machine_allocation = (
                    calculation.foh_machine_cost / foh_machine_value) * Decimal(job.orders)
            elif foh_machine_method == 'hasil' and job.hasil:
                calculation.foh_machine_allocation = (
                    calculation.foh_machine_cost / foh_machine_value) * Decimal(job.hasil)
            else:
                calculation.foh_machine_allocation = calculation.foh_machine_cost / foh_machine_value

            # 3B. FOH Indirect Material (masuk FOH)
            if request.POST.get('foh_indirect_total'):
                calculation.foh_indirect_total = Decimal(
                    request.POST.get('foh_indirect_total'))
                calculation.foh_indirect_start_date = request.POST.get(
                    'foh_indirect_start_date')
                calculation.foh_indirect_end_date = request.POST.get(
                    'foh_indirect_end_date')

                foh_indirect_method = request.POST.get(
                    'foh_indirect_divider', 'manual')
                foh_indirect_value = Decimal(
                    request.POST.get('foh_indirect_divider_value', '1'))

                calculation.foh_indirect_divider_type = foh_indirect_method
                calculation.foh_indirect_divider_value = foh_indirect_value

                if foh_indirect_method == 'oplagh' and job.oplagh:
                    calculation.foh_indirect_allocation = (
                        calculation.foh_indirect_total / foh_indirect_value) * Decimal(job.oplagh)
                elif foh_indirect_method == 'orders' and job.orders:
                    calculation.foh_indirect_allocation = (
                        calculation.foh_indirect_total / foh_indirect_value) * Decimal(job.orders)
                elif foh_indirect_method == 'hasil' and job.hasil:
                    calculation.foh_indirect_allocation = (
                        calculation.foh_indirect_total / foh_indirect_value) * Decimal(job.hasil)
                else:
                    calculation.foh_indirect_allocation = calculation.foh_indirect_total / foh_indirect_value

            # 3C. Manual FOH Items (utilities, etc)
            calculation.overhead_items.all().delete()

            overhead_count = int(request.POST.get('overhead_count', 0))
            for i in range(overhead_count):
                desc = request.POST.get(f'overhead_desc_{i}')
                cost = request.POST.get(f'overhead_cost_{i}')
                method = request.POST.get(f'overhead_divider_{i}')
                value = request.POST.get(f'overhead_divider_value_{i}', '1')

                if desc and cost:
                    COGMOverheadItem.objects.create(
                        calculation=calculation,
                        description=desc,
                        total_cost=Decimal(cost),
                        divider_type=method,
                        divider_value=Decimal(value),
                        job=job
                    )

            # 3D. Calculate Total FOH (Machine + Indirect + Manual)
            foh_manual_total = sum(
                item.allocated_cost for item in calculation.overhead_items.all())
            calculation.foh_manual_total = foh_manual_total

            calculation.total_foh = (
                calculation.foh_machine_allocation +
                calculation.foh_indirect_allocation +
                foh_manual_total
            )

            # ========== 4. FINAL DIVIDER (UPDATED - Tambah 'hasil') ==========
            final_divider_type = request.POST.get('final_divider', 'oplagh')
            calculation.final_divider_type = final_divider_type

            if final_divider_type == 'oplagh':
                calculation.final_divider_value = job.oplagh or 0
            elif final_divider_type == 'orders':
                calculation.final_divider_value = job.orders or 0
            elif final_divider_type == 'hasil':
                calculation.final_divider_value = job.hasil or 0

            # ========== 5. TOTAL MANUFACTURING COST & HPP ==========
            # Formula: Labor + Material + Overhead
            calculation.total_manufacturing_cost = (
                calculation.total_labor_cost +
                calculation.direct_material_cost +
                calculation.total_foh  # Overhead sudah include machine!
            )

            if calculation.final_divider_value > 0:
                calculation.hpp_per_unit = calculation.total_manufacturing_cost / \
                    Decimal(calculation.final_divider_value)
            else:
                calculation.hpp_per_unit = Decimal('0')

            calculation.status = 'calculated'
            calculation.notes = request.POST.get('notes', '')
            calculation.save()

            # Create history
            COGMCalculationHistory.create_from_calculation(
                calculation, 'calculated', request.user)

            messages.success(
                request, 'Perhitungan COGM berhasil! Silakan review hasil.')
            return redirect('keuangan:cogm_calculation_detail', calculation_number=calculation.calculation_number)

        elif action == 'reset':
            # Delete calculation and start fresh
            COGMCalculationHistory.create_from_calculation(
                calculation, 'deleted', request.user)
            calculation.delete()
            messages.info(request, 'Perhitungan direset.')
            return redirect('keuangan:cogm_calculation_create', job_number=job_number)

    # GET: Prepare preview data
    labor_preview = calculate_labor_cost_for_job(job_number)
    machine_preview = calculate_machine_cost_for_job(job_number)
    material_preview = calculate_direct_material_cost_for_job(job_number)

    # FOH hints - current month
    today = timezone.now().date()
    month_start = today.replace(day=1)
    finished_jobs_this_month = get_finished_jobs_count_in_period(
        month_start, today)

    context = {
        'job': job,
        'budget': budget,
        'calculation': calculation,
        'labor_preview': labor_preview,
        'machine_preview': machine_preview,
        'material_preview': material_preview,
        'finished_jobs_hint': finished_jobs_this_month,
        'today': today,
    }

    return render(request, 'keuangan/cogm_calculation_form.html', context)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin'])
def cogm_calculation_detail(request, calculation_number):
    """Detail view perhitungan COGM"""

    calculation = get_object_or_404(
        COGMCalculation.objects.select_related(
            'job', 'budget', 'created_by', 'saved_by'),
        calculation_number=calculation_number
    )

    # Get detailed breakdowns
    labor_data = calculate_labor_cost_for_job(calculation.job.job_number)
    machine_data = calculate_machine_cost_for_job(calculation.job.job_number)
    material_data = calculate_direct_material_cost_for_job(
        calculation.job.job_number)

    # FOH indirect details (if exists)
    indirect_data = None
    if calculation.foh_indirect_start_date and calculation.foh_indirect_end_date:
        indirect_data = get_indirect_material_data(
            calculation.foh_indirect_start_date,
            calculation.foh_indirect_end_date
        )

    # Get history
    history = calculation.history.all().order_by('-changed_at')

    context = {
        'calculation': calculation,
        'labor_data': labor_data,
        'machine_data': machine_data,
        'material_data': material_data,
        'indirect_data': indirect_data,
        'overhead_items': calculation.overhead_items.all(),
        'history': history,
    }

    return render(request, 'keuangan/cogm_calculation_detail.html', context)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin'])
def cogm_calculation_save(request, calculation_number):
    """
    Save calculation dan create actual result
    UPDATED: Juga update Job.actual_hpp
    """

    if request.method != 'POST':
        return redirect('keuangan:cogm_calculation_detail', calculation_number=calculation_number)

    calculation = get_object_or_404(
        COGMCalculation, calculation_number=calculation_number)

    if calculation.status != 'calculated':
        messages.error(
            request, 'Hanya calculation dengan status "calculated" yang bisa disave!')
        return redirect('keuangan:cogm_calculation_detail', calculation_number=calculation_number)

    try:
        # ========== 1. CREATE/UPDATE ACTUAL RESULT ==========
        # PENTING: Structure MATCH dengan BookBudget!
        COGMActualResult.objects.update_or_create(
            job_number=calculation.job.job_number,
            defaults={
                'calculation': calculation,
                # Match dengan BookBudget fields
                'actual_labor_cost': calculation.total_labor_cost,  # → biaya_tenaga_kerja
                'actual_material_cost': calculation.direct_material_cost,  # → biaya_bahan
                # → (biaya_overhead + biaya_redaksional)
                'actual_overhead_cost': calculation.total_foh,
                'actual_total_cost': calculation.total_manufacturing_cost,  # → hpp
                'actual_hpp_per_unit': calculation.hpp_per_unit,  # → harga_per_unit
                'actual_quantity': calculation.final_divider_value,
                'budget': calculation.budget,
            }
        )

        # ========== 2. UPDATE JOB ACTUAL_HPP (NEW!) ==========
        job = calculation.job
        job.actual_hpp = calculation.hpp_per_unit
        job.save(update_fields=['actual_hpp'])

        # ========== 3. UPDATE CALCULATION STATUS ==========
        calculation.status = 'saved'
        calculation.saved_by = request.user
        calculation.saved_at = timezone.now()
        calculation.save()

        # ========== 4. CREATE HISTORY ==========
        COGMCalculationHistory.create_from_calculation(
            calculation, 'saved', request.user)

        # ========== 5. UPDATE BUDGET STATUS (if exists) ==========
        if calculation.budget:
            calculation.budget.waiting_hpp_calculation = False
            calculation.budget.save(update_fields=['waiting_hpp_calculation'])

        messages.success(
            request,
            f'✅ Calculation {calculation_number} berhasil disimpan!\n'
            f'📊 Actual Result tersimpan\n'
            f'💰 Job HPP updated: Rp {calculation.hpp_per_unit:,.0f}'
        )
        return redirect('keuangan:cogm_calculation_detail', calculation_number=calculation_number)

    except Exception as e:
        messages.error(request, f'Error: {str(e)}')
        return redirect('keuangan:cogm_calculation_detail', calculation_number=calculation_number)


@login_required(login_url='accounts:login_keuangan')
@role_required(['keuangan', 'superadmin'])
def cogm_calculation_delete(request, calculation_number):
    """Delete draft/calculated calculation"""

    calculation = get_object_or_404(
        COGMCalculation, calculation_number=calculation_number)

    if calculation.status == 'saved':
        messages.error(
            request, 'Tidak bisa hapus calculation yang sudah saved!')
        return redirect('keuangan:cogm_calculation_detail', calculation_number=calculation_number)

    job_number = calculation.job.job_number

    # Create history before delete
    COGMCalculationHistory.create_from_calculation(
        calculation, 'deleted', request.user)

    calculation.delete()

    messages.success(request, 'Calculation berhasil dihapus!')
    return redirect('keuangan:cogm_calculation_list')


# ==================== AJAX ENDPOINTS ====================

@login_required
def ajax_filter_indirect_material(request):
    """AJAX endpoint untuk filter indirect material dalam date range"""

    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')

    if not start_date or not end_date:
        return JsonResponse({'error': 'Date range required'}, status=400)

    data = get_indirect_material_data(start_date, end_date)
    finished_jobs = get_finished_jobs_count_in_period(start_date, end_date)

    return JsonResponse({
        'success': True,
        'total_indirect': str(data['total_indirect']),
        'finished_jobs_count': finished_jobs,
        'details_count': len(data['indirect_details']),
        'details': [
            {
                'item_name': d['item_name'],
                'quantity': str(d['quantity']),
                'cost': str(d['total_cost']),
                'date': d['transaction_date'].strftime('%Y-%m-%d')
            }
            for d in data['indirect_details'][:10]  # Limit for performance
        ]
    })


@login_required
def ajax_get_job_values(request):
    """AJAX endpoint untuk get oplagh/orders values"""

    job_number = request.GET.get('job_number')

    if not job_number:
        return JsonResponse({'error': 'Job number required'}, status=400)

    try:
        job = Job.objects.get(job_number=job_number)
        return JsonResponse({
            'success': True,
            'oplagh': job.oplagh or 0,
            'orders': job.orders or 0
        })
    except Job.DoesNotExist:
        return JsonResponse({'error': 'Job not found'}, status=404)


@login_required
def variance_analysis_list(request):
    """
    List all COGM actual results dengan variance analysis
    UPDATED: Menggunakan COGMActualResult, bukan VarianceAnalysis model
    """
    # Get filter parameters
    status_filter = request.GET.get('status', '')
    search = request.GET.get('search', '')
    critical_only = request.GET.get('critical', '') == 'true'

    # Base query - semua actual results yang punya budget
    results = COGMActualResult.objects.select_related(
        'calculation',
        'calculation__job',
        'budget',
        'calculation__created_by'
    ).filter(budget__isnull=False).order_by('-created_at')

    # Apply search
    if search:
        results = results.filter(
            Q(job_number__icontains=search) |
            Q(budget__product_name__icontains=search)
        )

    # Calculate variances for filtering
    results_with_variance = []
    for result in results:
        variance = result.get_variance_with_budget()
        if variance:
            result.variance_data = variance

            # Apply filters
            if status_filter and variance['status'] != status_filter:
                continue
            if critical_only and not variance['has_critical']:
                continue

            results_with_variance.append(result)

    # Calculate statistics
    total_count = COGMActualResult.objects.filter(budget__isnull=False).count()

    favorable_count = sum(
        1 for r in results_with_variance if r.variance_data['status'] == 'favorable')
    unfavorable_count = sum(
        1 for r in results_with_variance if r.variance_data['status'] == 'unfavorable')
    on_target_count = sum(
        1 for r in results_with_variance if r.variance_data['status'] == 'on_target')
    critical_count = sum(
        1 for r in results_with_variance if r.variance_data['has_critical'])

    # Calculate averages
    if results_with_variance:
        avg_labor = sum(r.variance_data['variance_pct']['labor']
                        for r in results_with_variance) / len(results_with_variance)
        avg_material = sum(r.variance_data['variance_pct']['material']
                           for r in results_with_variance) / len(results_with_variance)
        avg_overhead = sum(r.variance_data['variance_pct']['overhead']
                           for r in results_with_variance) / len(results_with_variance)
        avg_total = sum(r.variance_data['variance_pct']['total']
                        for r in results_with_variance) / len(results_with_variance)
    else:
        avg_labor = avg_material = avg_overhead = avg_total = 0

    context = {
        'results': results_with_variance,
        'stats': {
            'total': total_count,
            'favorable': favorable_count,
            'unfavorable': unfavorable_count,
            'on_target': on_target_count,
            'critical': critical_count,
        },
        'avg_variances': {
            'avg_labor': avg_labor,
            'avg_material': avg_material,
            'avg_overhead': avg_overhead,
            'avg_total': avg_total,
        },
        'status_filter': status_filter,
        'search': search,
        'critical_only': critical_only,
    }

    return render(request, 'keuangan/variance/list.html', context)


@login_required
def variance_analysis_detail(request, job_number):
    """
    Detailed variance analysis untuk specific job
    UPDATED: Menggunakan COGMActualResult
    """
    result = get_object_or_404(
        COGMActualResult.objects.select_related(
            'calculation',
            'calculation__job',
            'calculation__created_by',
            'calculation__saved_by',
            'budget'
        ),
        job_number=job_number
    )

    # Get variance analysis
    variance = result.get_variance_with_budget()

    if not variance:
        messages.warning(
            request, 'Job ini tidak memiliki budget untuk comparison')
        return redirect('keuangan:variance_analysis_list')

    # Prepare category data for charts
    categories = [
        {
            'name': 'Labor Cost',
            'budget': float(variance['budget']['labor']),
            'actual': float(variance['actual']['labor']),
            'variance': float(variance['variance']['labor']),
            'variance_pct': variance['variance_pct']['labor'],
            'status': 'critical' if abs(variance['variance_pct']['labor']) >= 20 else
            'warning' if abs(variance['variance_pct']
                             ['labor']) >= 10 else 'normal',
            'icon': 'fa-users',
            'color': 'blue'
        },
        {
            'name': 'Material Cost',
            'budget': float(variance['budget']['material']),
            'actual': float(variance['actual']['material']),
            'variance': float(variance['variance']['material']),
            'variance_pct': variance['variance_pct']['material'],
            'status': 'critical' if abs(variance['variance_pct']['material']) >= 20 else
            'warning' if abs(variance['variance_pct']
                             ['material']) >= 10 else 'normal',
            'icon': 'fa-boxes',
            'color': 'amber'
        },
        {
            'name': 'Overhead Cost',
            'budget': float(variance['budget']['overhead']),
            'actual': float(variance['actual']['overhead']),
            'variance': float(variance['variance']['overhead']),
            'variance_pct': variance['variance_pct']['overhead'],
            'status': 'critical' if abs(variance['variance_pct']['overhead']) >= 20 else
            'warning' if abs(variance['variance_pct']
                             ['overhead']) >= 10 else 'normal',
            'icon': 'fa-industry',
            'color': 'purple'
        },
    ]

    # Chart data
    chart_data = {
        'labels': [cat['name'] for cat in categories],
        'budget': [cat['budget'] for cat in categories],
        'actual': [cat['actual'] for cat in categories],
        'variance_pct': [cat['variance_pct'] for cat in categories],
    }

    context = {
        'result': result,
        'variance': variance,
        'categories': categories,
        'chart_data': chart_data,
    }

    return render(request, 'keuangan/variance/detail.html', context)


@login_required
def variance_dashboard(request):
    """
    Variance analysis dashboard
    UPDATED: Menggunakan COGMActualResult
    """
    # Get all results with budget
    all_results = COGMActualResult.objects.select_related(
        'calculation__job',
        'budget'
    ).filter(budget__isnull=False).order_by('-created_at')

    # Calculate variances
    results_with_variance = []
    for result in all_results:
        variance = result.get_variance_with_budget()
        if variance:
            result.variance_data = variance
            results_with_variance.append(result)

    # Recent analyses (top 10)
    recent_analyses = results_with_variance[:10]

    # Critical variances
    critical_variances = [
        r for r in results_with_variance if r.variance_data['has_critical']][:5]

    # Top variances (highest absolute)
    top_variances = sorted(
        results_with_variance,
        key=lambda r: abs(r.variance_data['variance_pct']['total']),
        reverse=True
    )[:10]

    # Statistics
    status_stats = {
        'favorable': sum(1 for r in results_with_variance if r.variance_data['status'] == 'favorable'),
        'unfavorable': sum(1 for r in results_with_variance if r.variance_data['status'] == 'unfavorable'),
        'on_target': sum(1 for r in results_with_variance if r.variance_data['status'] == 'on_target'),
    }

    # Average variances
    if results_with_variance:
        avg_variances = {
            'avg_labor': sum(r.variance_data['variance_pct']['labor'] for r in results_with_variance) / len(results_with_variance),
            'avg_material': sum(r.variance_data['variance_pct']['material'] for r in results_with_variance) / len(results_with_variance),
            'avg_overhead': sum(r.variance_data['variance_pct']['overhead'] for r in results_with_variance) / len(results_with_variance),
            'avg_total': sum(r.variance_data['variance_pct']['total'] for r in results_with_variance) / len(results_with_variance),
        }
    else:
        avg_variances = {'avg_labor': 0, 'avg_material': 0,
                         'avg_overhead': 0, 'avg_total': 0}

    context = {
        'recent_analyses': recent_analyses,
        'critical_variances': critical_variances,
        'top_variances': top_variances,
        'status_stats': status_stats,
        'avg_variances': avg_variances,
    }

    return render(request, 'keuangan/variance/dashboard.html', context)


@login_required
def ajax_variance_chart_data(request, job_number):
    """
    AJAX endpoint untuk chart data
    UPDATED: Parameter job_number (bukan analysis_number)
    """
    try:
        result = COGMActualResult.objects.select_related(
            'budget'
        ).get(job_number=job_number)

        variance = result.get_variance_with_budget()

        if not variance:
            return JsonResponse({
                'success': False,
                'message': 'No budget data available for comparison'
            }, status=404)

        # Prepare chart data
        data = {
            'success': True,
            'labels': ['Labor Cost', 'Material Cost', 'Overhead Cost'],
            'budget': [
                float(variance['budget']['labor']),
                float(variance['budget']['material']),
                float(variance['budget']['overhead']),
            ],
            'actual': [
                float(variance['actual']['labor']),
                float(variance['actual']['material']),
                float(variance['actual']['overhead']),
            ],
            'variance': [
                float(variance['variance']['labor']),
                float(variance['variance']['material']),
                float(variance['variance']['overhead']),
            ],
            'variance_pct': [
                variance['variance_pct']['labor'],
                variance['variance_pct']['material'],
                variance['variance_pct']['overhead'],
            ],
        }

        return JsonResponse(data)

    except COGMActualResult.DoesNotExist:
        return JsonResponse({
            'success': False,
            'message': f'COGM result not found for job {job_number}'
        }, status=404)
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': str(e)
        }, status=500)
