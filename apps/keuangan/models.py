from django.db import models
from django.core.validators import MinValueValidator
from django.utils import timezone
from apps.accounts.models import CustomUser
from decimal import Decimal
from apps.warehouse.models import IndirectMaterialIssue
from apps.admin_produksi.models import Job
from django.db.models import Sum, Q
from dateutil.relativedelta import relativedelta


# ==================== WORK SCHEDULE CONFIG ====================
class WorkScheduleConfig(models.Model):
    """Konfigurasi jam kerja pabrik per bulan"""

    month = models.CharField(
        max_length=7,
        unique=True,
        help_text='Format: YYYY-MM (contoh: 2024-01)'
    )

    total_working_days = models.IntegerField(
        validators=[MinValueValidator(1)],
        help_text='Total hari kerja dalam bulan ini'
    )

    hours_per_day = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
        help_text='Rata-rata jam kerja per hari'
    )

    total_working_hours = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
        help_text='Total jam kerja dalam bulan'
    )

    # ✅ UPDATED: 2 overtime multipliers
    overtime_multiplier = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal('1.5'),
        validators=[MinValueValidator(1.0)],
        help_text='Multiplier untuk lembur hari kerja biasa'
    )

    special_overtime_multiplier = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal('3.0'),
        validators=[MinValueValidator(1.0)],
        help_text='Multiplier untuk lembur hari libur (holiday)'
    )

    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_work_schedules'
    )
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'work_schedule_configs'
        verbose_name = 'Work Schedule Configuration'
        verbose_name_plural = 'Work Schedule Configurations'
        ordering = ['-month']

    def __str__(self):
        return f"Schedule {self.month} - {self.total_working_hours}h (OT: {self.overtime_multiplier}x / {self.special_overtime_multiplier}x)"

    def save(self, *args, **kwargs):
        if not self.total_working_hours:
            self.total_working_hours = Decimal(
                self.total_working_days) * self.hours_per_day
        super().save(*args, **kwargs)

    def get_month_display(self):
        from datetime import datetime
        try:
            date = datetime.strptime(self.month, '%Y-%m')
            months_id = [
                'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
                'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'
            ]
            return f"{months_id[date.month - 1]} {date.year}"
        except:
            return self.month


# ==================== EMPLOYEE SALARY ====================
class EmployeeSalary(models.Model):
    """Gaji karyawan per bulan dengan auto-calculated hourly rate"""

    employee = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE,
        related_name='salaries'
    )

    month = models.CharField(max_length=7, help_text='Format: YYYY-MM')

    base_salary = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )

    allowances = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)]
    )

    deductions = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)]
    )

    total_salary = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )

    work_schedule = models.ForeignKey(
        WorkScheduleConfig,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='employee_salaries'
    )

    total_working_hours = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0.01)]
    )

    hourly_rate = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )

    # ✅ UPDATED: 2 overtime rates (no more overtime_multiplier field!)
    overtime_rate = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text='Rate untuk lembur hari kerja biasa'
    )

    special_overtime_rate = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        default=Decimal('0'),
        validators=[MinValueValidator(0)],
        help_text='Rate untuk lembur hari libur (holiday)'
    )

    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    created_by = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_salaries'
    )
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'employee_salaries'
        verbose_name = 'Employee Salary'
        verbose_name_plural = 'Employee Salaries'
        ordering = ['-month', 'employee__full_name']
        unique_together = [['employee', 'month']]

    def __str__(self):
        return f"{self.employee.full_name} - {self.month}"

    def save(self, *args, **kwargs):
        # Calculate total salary
        self.total_salary = self.base_salary + self.allowances - self.deductions

        # Auto-link work schedule if not set
        if not self.work_schedule:
            try:
                self.work_schedule = WorkScheduleConfig.objects.get(
                    month=self.month)
            except WorkScheduleConfig.DoesNotExist:
                pass

        # Auto-fill total working hours from schedule
        if not self.total_working_hours and self.work_schedule:
            self.total_working_hours = self.work_schedule.total_working_hours

        # ✅ UPDATED: Calculate hourly rate
        if self.total_working_hours and self.total_working_hours > 0:
            self.hourly_rate = self.total_salary / self.total_working_hours
        else:
            self.hourly_rate = Decimal('0')

        # ✅ UPDATED: Calculate BOTH overtime rates from WorkSchedule
        if self.work_schedule:
            self.overtime_rate = self.hourly_rate * self.work_schedule.overtime_multiplier
            self.special_overtime_rate = self.hourly_rate * \
                self.work_schedule.special_overtime_multiplier
        else:
            # Fallback if no work schedule (use defaults)
            self.overtime_rate = self.hourly_rate * Decimal('1.5')
            self.special_overtime_rate = self.hourly_rate * Decimal('3.0')

        super().save(*args, **kwargs)

        # Update user's default rate if this is current month
        if self.is_active and self.month == timezone.now().strftime('%Y-%m'):
            self.employee.rate = self.hourly_rate
            self.employee.save(update_fields=['rate'])


# ==================== SALARY HISTORY ====================
class SalaryHistory(models.Model):
    """Audit trail untuk perubahan salary"""

    employee_salary = models.ForeignKey(
        EmployeeSalary,
        on_delete=models.CASCADE,
        related_name='history'
    )

    action = models.CharField(
        max_length=20,
        choices=[
            ('created', 'Created'),
            ('updated', 'Updated'),
            ('deleted', 'Deleted'),
        ]
    )

    base_salary = models.DecimalField(max_digits=15, decimal_places=2)
    allowances = models.DecimalField(max_digits=15, decimal_places=2)
    deductions = models.DecimalField(max_digits=15, decimal_places=2)
    total_salary = models.DecimalField(max_digits=15, decimal_places=2)
    total_working_hours = models.DecimalField(max_digits=10, decimal_places=2)
    hourly_rate = models.DecimalField(max_digits=15, decimal_places=2)
    overtime_rate = models.DecimalField(max_digits=15, decimal_places=2)
    special_overtime_rate = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal('0'))  # ✅ NEW

    notes = models.TextField(blank=True)

    changed_by = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True,
        related_name='salary_changes'
    )
    changed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'salary_history'
        verbose_name = 'Salary History'
        verbose_name_plural = 'Salary Histories'
        ordering = ['-changed_at']

    def __str__(self):
        return f"{self.employee_salary.employee.full_name} - {self.action}"

    @staticmethod
    def create_from_salary(salary, action, changed_by=None):
        return SalaryHistory.objects.create(
            employee_salary=salary,
            action=action,
            base_salary=salary.base_salary,
            allowances=salary.allowances,
            deductions=salary.deductions,
            total_salary=salary.total_salary,
            total_working_hours=salary.total_working_hours,
            hourly_rate=salary.hourly_rate,
            overtime_rate=salary.overtime_rate,
            special_overtime_rate=salary.special_overtime_rate,  # ✅ NEW
            notes=salary.notes,
            changed_by=changed_by,
        )


# ==================== WIP CALCULATOR - UPDATED ====================
class WIPCalculator:
    """Helper class untuk kalkulasi Work in Process costs"""

    @staticmethod
    def get_employee_rate_for_month(employee_id, month_str):
        """
        ✅ UPDATED: Get employee rates including special overtime
        Returns: {
            'hourly_rate': Decimal,
            'overtime_rate': Decimal,
            'special_overtime_rate': Decimal
        } or None
        """
        try:
            salary = EmployeeSalary.objects.get(
                employee_id=employee_id,
                month=month_str,
                is_active=True
            )
            return {
                'hourly_rate': salary.hourly_rate,
                'overtime_rate': salary.overtime_rate,
                'special_overtime_rate': salary.special_overtime_rate  # ✅ NEW
            }
        except EmployeeSalary.DoesNotExist:
            try:
                employee = CustomUser.objects.get(id=employee_id)
                base_rate = employee.rate if employee.rate else Decimal('0')
                return {
                    'hourly_rate': base_rate,
                    'overtime_rate': base_rate * Decimal('1.5'),
                    # ✅ NEW
                    'special_overtime_rate': base_rate * Decimal('3.0')
                }
            except:
                return None

    @staticmethod
    def calculate_labor_cost_for_report(report):
        """
        ✅ UPDATED: Calculate labor cost dengan support 2 tipe overtime
        Returns: {
            'operator_cost': Decimal,
            'assistants_cost': Decimal,
            'total_labor_cost': Decimal,
            'details': {...}
        }
        """
        from apps.operators.models import SavedReport

        month_str = report.end_time.strftime('%Y-%m')

        # === OPERATOR COST ===
        operator_rate = WIPCalculator.get_employee_rate_for_month(
            report.operator.id, month_str
        )

        if operator_rate:
            # ✅ UPDATED: Check overtime type
            if report.is_special_overtime:
                rate_to_use = operator_rate['special_overtime_rate']
            elif report.is_overtime:
                rate_to_use = operator_rate['overtime_rate']
            else:
                rate_to_use = operator_rate['hourly_rate']

            operator_hours = Decimal(report.durasi) / Decimal('60')
            operator_cost = operator_hours * rate_to_use
        else:
            operator_cost = Decimal('0')
            rate_to_use = Decimal('0')

        # === ASSISTANTS COST ===
        assistants_cost = Decimal('0')
        assistant_details = []

        if report.assistant_data and isinstance(report.assistant_data, list):
            for assistant in report.assistant_data:
                try:
                    assistant_id = assistant.get('id')
                    assistant_name = assistant.get('name', 'Unknown')
                    assistant_duration = report.durasi  # Same as operator

                    if not assistant_id:
                        continue

                    assistant_rate = WIPCalculator.get_employee_rate_for_month(
                        assistant_id, month_str
                    )

                    if assistant_rate:
                        # ✅ UPDATED: Check overtime type (same as operator)
                        if report.is_special_overtime:
                            asst_rate_to_use = assistant_rate['special_overtime_rate']
                        elif report.is_overtime:
                            asst_rate_to_use = assistant_rate['overtime_rate']
                        else:
                            asst_rate_to_use = assistant_rate['hourly_rate']

                        assistant_hours = Decimal(
                            assistant_duration) / Decimal('60')
                        assistant_cost = assistant_hours * asst_rate_to_use
                        assistants_cost += assistant_cost

                        assistant_details.append({
                            'id': assistant_id,
                            'name': assistant_name,
                            'duration': assistant_duration,
                            'hours': assistant_hours,
                            'rate': asst_rate_to_use,
                            'cost': assistant_cost,
                            'is_overtime': report.is_overtime,
                            'is_special_overtime': report.is_special_overtime  # ✅ NEW
                        })
                except (KeyError, TypeError, ValueError) as e:
                    continue

        return {
            'operator_cost': operator_cost,
            'assistants_cost': assistants_cost,
            'total_labor_cost': operator_cost + assistants_cost,
            'details': {
                'operator': {
                    'id': report.operator.id,
                    'name': report.operator_name,
                    'duration': report.durasi,
                    'hours': Decimal(report.durasi) / Decimal('60'),
                    'is_overtime': report.is_overtime,
                    'is_special_overtime': report.is_special_overtime,  # ✅ NEW
                    'rate': rate_to_use,
                    'cost': operator_cost
                },
                'assistants': assistant_details
            }
        }

    @staticmethod
    def calculate_machine_cost_for_report(report):
        """
        Calculate machine cost for a single SavedReport
        Only applicable for operator jobs (not non-operator jobs)
        Duration machine = duration operator
        """
        if not report.machine:
            return Decimal('0')

        machine_hours = Decimal(report.durasi) / Decimal('60')
        machine_cost = machine_hours * report.machine.machine_rates

        return machine_cost

    @staticmethod
    def calculate_material_cost_for_job(job_number, start_date=None, end_date=None):
        """
        Calculate NET material cost for a job using NEW WORKFLOW

        Formula: Material Cost = Outgoing - Returns

        Source:
        - Outgoing: StockTransaction with transaction_type='outgoing_job'
        - Returns: StockTransaction with transaction_type='return_from_production'

        Returns: {
            'outgoing_cost': Decimal,
            'return_cost': Decimal,
            'net_material_cost': Decimal,
            'outgoing_transactions': QuerySet,
            'return_transactions': QuerySet
        }
        """
        from apps.warehouse.models import StockTransaction

        # Build query for outgoing materials (JobRequisition → Processed)
        outgoing_query = Q(
            job_number__job_number=job_number,
            transaction_type='outgoing_job'
        )

        if start_date:
            outgoing_query &= Q(transaction_date__gte=start_date)
        if end_date:
            outgoing_query &= Q(transaction_date__lte=end_date)

        # Get outgoing transactions
        outgoing_transactions = StockTransaction.objects.filter(
            outgoing_query
        ).select_related('item', 'location', 'batch').order_by('transaction_date')

        # Calculate outgoing cost (total_value is already stored)
        outgoing_cost = outgoing_transactions.aggregate(
            total=Sum('total_value')
        )['total'] or Decimal('0')

        # Build query for return materials (ProductionReturn → Completed)
        return_query = Q(
            job_number__job_number=job_number,
            transaction_type='return_from_production'
        )

        if start_date:
            return_query &= Q(transaction_date__gte=start_date)
        if end_date:
            return_query &= Q(transaction_date__lte=end_date)

        # Get return transactions
        return_transactions = StockTransaction.objects.filter(
            return_query
        ).select_related('item', 'location', 'batch').order_by('transaction_date')

        # Calculate return cost (credit back to job)
        return_cost = return_transactions.aggregate(
            total=Sum('total_value')
        )['total'] or Decimal('0')

        return {
            'outgoing_cost': outgoing_cost,
            'return_cost': return_cost,
            'net_material_cost': outgoing_cost - return_cost,
            'outgoing_transactions': outgoing_transactions,
            'return_transactions': return_transactions
        }

    @staticmethod
    def calculate_indirect_material_cost(start_date=None, end_date=None, category_type=None):
        """
        Calculate total indirect material cost (FOH) untuk periode tertentu

        Source: StockTransaction with transaction_type='outgoing_indirect'

        Returns: {
            'total_indirect_cost': Decimal,
            'transactions': QuerySet,
            'breakdown_by_category': dict
        }
        """
        from apps.warehouse.models import StockTransaction

        # Build query
        query = Q(transaction_type='outgoing_indirect')

        if start_date:
            query &= Q(transaction_date__gte=start_date)
        if end_date:
            query &= Q(transaction_date__lte=end_date)

        # Get transactions
        transactions = StockTransaction.objects.filter(
            query
        ).select_related('item', 'item__category', 'location').order_by('transaction_date')

        # Filter by category if specified
        if category_type:
            transactions = transactions.filter(
                item__category__category_type=category_type
            )

        # Calculate total
        total_cost = transactions.aggregate(
            total=Sum('total_value')
        )['total'] or Decimal('0')

        # Breakdown by category
        breakdown = {}
        for trx in transactions:
            cat = trx.item.category.get_category_type_display()
            if cat not in breakdown:
                breakdown[cat] = Decimal('0')
            breakdown[cat] += trx.total_value

        return {
            'total_indirect_cost': total_cost,
            'transactions': transactions,
            'breakdown_by_category': breakdown
        }

    @staticmethod
    def get_job_material_details(job_number, start_date=None, end_date=None):
        """
        Get detailed material transactions for a job
        Returns both outgoing and returns with item details
        """
        material_calc = WIPCalculator.calculate_material_cost_for_job(
            job_number, start_date, end_date
        )

        # Group by item
        outgoing_by_item = {}
        for trx in material_calc['outgoing_transactions']:
            key = trx.item.sku
            if key not in outgoing_by_item:
                outgoing_by_item[key] = {
                    'item': trx.item,
                    'quantity': Decimal('0'),
                    'cost': Decimal('0'),
                    'transactions': []
                }
            outgoing_by_item[key]['quantity'] += abs(trx.quantity)
            outgoing_by_item[key]['cost'] += trx.total_value
            outgoing_by_item[key]['transactions'].append(trx)

        return_by_item = {}
        for trx in material_calc['return_transactions']:
            key = trx.item.sku
            if key not in return_by_item:
                return_by_item[key] = {
                    'item': trx.item,
                    'quantity': Decimal('0'),
                    'cost': Decimal('0'),
                    'transactions': []
                }
            return_by_item[key]['quantity'] += abs(trx.quantity)
            return_by_item[key]['cost'] += trx.total_value
            return_by_item[key]['transactions'].append(trx)

        return {
            'outgoing_by_item': outgoing_by_item,
            'return_by_item': return_by_item,
            'net_material_cost': material_calc['net_material_cost']
        }


# ==================== COGM CALCULATION MODELS ====================

class COGMCalculation(models.Model):
    """
    Cost of Goods Manufactured - Perhitungan HPP Aktual untuk Job FINISH

    PENTING: Machine cost TIDAK ADA field terpisah!
    Machine cost masuk ke Total Overhead (FOH)

    Structure untuk match dengan BookBudget:
    - biaya_tenaga_kerja → total_labor_cost
    - biaya_bahan → direct_material_cost
    - (biaya_overhead + biaya_redaksional) → total_foh
    - hpp → total_manufacturing_cost
    """

    calculation_number = models.CharField(
        max_length=50, unique=True, primary_key=True,
        help_text='Format: COGM-YYYYMMDD-XXXX'
    )
    job = models.ForeignKey(
        'admin_produksi.Job', on_delete=models.PROTECT,
        related_name='cogm_calculations'
    )
    budget = models.ForeignKey(
        'supervisor.BookBudget', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='cogm_calculations'
    )
    calculation_date = models.DateField(default=timezone.now)

    # ==================== LABOR COST ====================
    total_labor_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0,
        help_text='Total biaya tenaga kerja (operator + assistant)'
    )
    operator_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0)
    assistant_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0)
    total_labor_hours = models.DecimalField(
        max_digits=10, decimal_places=2, default=0)

    # ==================== DIRECT MATERIAL COST ====================
    direct_material_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0,
        help_text='Net material cost (GI - PR)'
    )
    goods_issue_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0)
    production_return_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0)

    # ==================== FACTORY OVERHEAD (FOH) ====================
    # CATATAN: Machine cost + Indirect + Manual = Total FOH

    # FOH Machine (dari machine hours × rate)
    foh_machine_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0,
        help_text='Machine cost (masuk ke overhead)'
    )
    foh_machine_hours = models.DecimalField(
        max_digits=10, decimal_places=2, default=0)
    foh_machine_divider_type = models.CharField(
        max_length=20, default='direct')
    foh_machine_divider_value = models.DecimalField(
        max_digits=15, decimal_places=2, default=1)
    foh_machine_allocation = models.DecimalField(
        max_digits=18, decimal_places=2, default=0)

    # FOH Indirect Material
    foh_indirect_total = models.DecimalField(
        max_digits=18, decimal_places=2, default=0,
        help_text='Indirect material cost (masuk ke overhead)'
    )
    foh_indirect_start_date = models.DateField(null=True, blank=True)
    foh_indirect_end_date = models.DateField(null=True, blank=True)
    foh_indirect_divider_type = models.CharField(
        max_length=20, default='manual')
    foh_indirect_divider_value = models.DecimalField(
        max_digits=15, decimal_places=2, default=1)
    foh_indirect_allocation = models.DecimalField(
        max_digits=18, decimal_places=2, default=0)

    # FOH Manual Items (utilities, etc)
    foh_manual_total = models.DecimalField(
        max_digits=18, decimal_places=2, default=0)

    # TOTAL OVERHEAD = Machine + Indirect + Manual
    total_foh = models.DecimalField(
        max_digits=18, decimal_places=2, default=0,
        help_text='Total Factory Overhead (Machine + Indirect + Manual)'
    )

    # ==================== FINAL CALCULATION ====================
    total_manufacturing_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0,
        help_text='Labor + Material + FOH'
    )

    # Final divider: orders, oplagh, atau HASIL
    DIVIDER_CHOICES = [
        ('orders', 'Orders'),
        ('oplagh', 'Oplagh'),
        ('hasil', 'Hasil Produksi'),  # NEW!
    ]
    final_divider_type = models.CharField(
        max_length=20,
        choices=DIVIDER_CHOICES,
        default='oplagh'
    )
    final_divider_value = models.IntegerField(default=0)

    hpp_per_unit = models.DecimalField(
        max_digits=15, decimal_places=2, default=0,
        help_text='HPP per unit (total / divider)'
    )

    # ==================== STATUS & METADATA ====================
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('calculated', 'Calculated'),
        ('saved', 'Saved'),
    ]
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='draft')
    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        CustomUser, on_delete=models.PROTECT,
        related_name='created_cogm_calculations'
    )
    saved_by = models.ForeignKey(
        CustomUser, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='saved_cogm_calculations'
    )

    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    saved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'keuangan_cogm_calculations'
        verbose_name = 'COGM Calculation'
        verbose_name_plural = 'COGM Calculations'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['job']),
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return f"{self.calculation_number} - {self.job.job_number}"

    @classmethod
    def generate_calc_number(cls):
        """Generate unique calculation number"""
        today = timezone.now()
        prefix = f"COGM-{today.strftime('%Y%m%d')}"
        last = cls.objects.filter(
            calculation_number__startswith=prefix
        ).order_by('-calculation_number').first()

        if last:
            try:
                last_num = int(last.calculation_number.split('-')[-1])
                next_num = last_num + 1
            except:
                next_num = 1
        else:
            next_num = 1

        return f"{prefix}-{next_num:04d}"

    def get_variance_analysis(self):
        """
        Calculate variance with budget (if exists)
        Returns dict with variance data or None
        """
        if not self.budget or self.status != 'saved':
            return None

        budget = self.budget

        # Get budget values (dalam BigInteger, convert ke Decimal)
        budget_labor = Decimal(str(budget.biaya_tenaga_kerja))
        budget_material = Decimal(str(budget.biaya_bahan))
        budget_overhead = Decimal(
            str(budget.biaya_overhead + budget.biaya_redaksional))
        budget_total = Decimal(str(budget.hpp))
        budget_hpp = Decimal(str(budget.harga_per_unit))
        budget_qty = budget.oplagh if budget.final_divider == 'oplagh' else budget.total_order

        # Get actual values
        actual_labor = self.total_labor_cost
        actual_material = self.direct_material_cost
        actual_overhead = self.total_foh
        actual_total = self.total_manufacturing_cost
        actual_hpp = self.hpp_per_unit
        actual_qty = self.final_divider_value

        # Calculate variances
        labor_var = actual_labor - budget_labor
        material_var = actual_material - budget_material
        overhead_var = actual_overhead - budget_overhead
        total_var = actual_total - budget_total
        hpp_var = actual_hpp - budget_hpp
        qty_var = actual_qty - budget_qty

        # Calculate percentages
        labor_var_pct = (labor_var / budget_labor *
                         100) if budget_labor > 0 else Decimal('0')
        material_var_pct = (material_var / budget_material *
                            100) if budget_material > 0 else Decimal('0')
        overhead_var_pct = (overhead_var / budget_overhead *
                            100) if budget_overhead > 0 else Decimal('0')
        total_var_pct = (total_var / budget_total *
                         100) if budget_total > 0 else Decimal('0')
        hpp_var_pct = (hpp_var / budget_hpp *
                       100) if budget_hpp > 0 else Decimal('0')

        # Determine status
        if abs(total_var_pct) < 5:
            status = 'on_target'
        elif total_var < 0:
            status = 'favorable'
        else:
            status = 'unfavorable'

        # Check critical variances (>20%)
        critical_categories = []
        for cat, pct in [('Labor', labor_var_pct), ('Material', material_var_pct), ('Overhead', overhead_var_pct)]:
            if abs(pct) >= 20:
                critical_categories.append(cat)

        return {
            'budget': {
                'labor': budget_labor,
                'material': budget_material,
                'overhead': budget_overhead,
                'total': budget_total,
                'hpp': budget_hpp,
                'quantity': budget_qty,
            },
            'actual': {
                'labor': actual_labor,
                'material': actual_material,
                'overhead': actual_overhead,
                'total': actual_total,
                'hpp': actual_hpp,
                'quantity': actual_qty,
            },
            'variance': {
                'labor': labor_var,
                'material': material_var,
                'overhead': overhead_var,
                'total': total_var,
                'hpp': hpp_var,
                'quantity': qty_var,
            },
            'variance_pct': {
                'labor': labor_var_pct,
                'material': material_var_pct,
                'overhead': overhead_var_pct,
                'total': total_var_pct,
                'hpp': hpp_var_pct,
            },
            'status': status,
            'critical_categories': critical_categories,
            'has_critical': len(critical_categories) > 0,
        }


# ==================== COGMOverheadItem - Tetap sama ====================
class COGMOverheadItem(models.Model):
    """Manual FOH items untuk COGM calculation"""

    calculation = models.ForeignKey(
        COGMCalculation, on_delete=models.CASCADE,
        related_name='overhead_items'
    )
    description = models.CharField(max_length=200)
    total_cost = models.DecimalField(max_digits=18, decimal_places=2)
    divider_type = models.CharField(max_length=20, default='direct')
    divider_value = models.DecimalField(
        max_digits=15, decimal_places=2, default=1)
    allocated_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0)
    job = models.ForeignKey('admin_produksi.Job',
                            on_delete=models.CASCADE, null=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'keuangan_cogm_overhead_items'
        verbose_name = 'COGM Overhead Item'
        verbose_name_plural = 'COGM Overhead Items'
        ordering = ['created_at']

    def __str__(self):
        return f"{self.calculation.calculation_number} - {self.description}"

    def save(self, *args, **kwargs):
        """Auto-calculate allocated cost based on divider method"""
        if self.job:
            if self.divider_type == 'direct':
                self.allocated_cost = self.total_cost
            elif self.divider_type == 'oplagh' and self.divider_value > 0 and self.job.oplagh:
                self.allocated_cost = (
                    self.total_cost / self.divider_value) * Decimal(self.job.oplagh)
            elif self.divider_type == 'orders' and self.divider_value > 0 and self.job.orders:
                self.allocated_cost = (
                    self.total_cost / self.divider_value) * Decimal(self.job.orders)
            elif self.divider_type == 'hasil' and self.divider_value > 0 and self.job.hasil:
                self.allocated_cost = (
                    self.total_cost / self.divider_value) * Decimal(self.job.hasil)
            elif self.divider_type == 'manual' and self.divider_value > 0:
                self.allocated_cost = self.total_cost / self.divider_value
        super().save(*args, **kwargs)


# ==================== COGMActualResult - UPDATED ====================
class COGMActualResult(models.Model):
    """
    Actual result untuk variance analysis

    PENTING: Ini yang digunakan untuk compare dengan BookBudget!
    Field structure MATCH dengan BookBudget:
    - actual_labor_cost ↔ biaya_tenaga_kerja
    - actual_material_cost ↔ biaya_bahan
    - actual_overhead_cost ↔ (biaya_overhead + biaya_redaksional)
    - actual_total_cost ↔ hpp
    - actual_hpp_per_unit ↔ harga_per_unit
    """

    calculation = models.OneToOneField(
        COGMCalculation, on_delete=models.CASCADE,
        related_name='actual_result'
    )
    job_number = models.CharField(
        max_length=100, unique=True, primary_key=True, db_index=True
    )

    # Cost breakdown (MATCH dengan BookBudget)
    actual_labor_cost = models.DecimalField(
        max_digits=18, decimal_places=2,
        help_text='Match dengan biaya_tenaga_kerja'
    )
    actual_material_cost = models.DecimalField(
        max_digits=18, decimal_places=2,
        help_text='Match dengan biaya_bahan'
    )
    actual_overhead_cost = models.DecimalField(
        max_digits=18, decimal_places=2,
        help_text='Match dengan (biaya_overhead + biaya_redaksional)'
    )
    actual_total_cost = models.DecimalField(
        max_digits=18, decimal_places=2,
        help_text='Match dengan hpp'
    )
    actual_hpp_per_unit = models.DecimalField(
        max_digits=15, decimal_places=2,
        help_text='Match dengan harga_per_unit'
    )
    actual_quantity = models.IntegerField(
        help_text='Dari field hasil, oplagh, atau orders'
    )

    budget = models.ForeignKey(
        'supervisor.BookBudget', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='cogm_actual_results'
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'keuangan_cogm_actual_results'
        verbose_name = 'COGM Actual Result'
        verbose_name_plural = 'COGM Actual Results'
        ordering = ['-created_at']

    def __str__(self):
        return f"Actual: {self.job_number}"

    def get_variance_with_budget(self):
        """
        Calculate variance dengan budget
        Returns None jika tidak ada budget
        """
        if not self.budget:
            return None

        budget = self.budget

        # Get budget values
        budget_labor = Decimal(str(budget.biaya_tenaga_kerja))
        budget_material = Decimal(str(budget.biaya_bahan))
        budget_overhead = Decimal(
            str(budget.biaya_overhead + budget.biaya_redaksional))
        budget_total = Decimal(str(budget.hpp))
        budget_hpp = Decimal(str(budget.harga_per_unit))
        budget_qty = budget.oplagh if budget.final_divider == 'oplagh' else budget.total_order

        # Calculate variances
        labor_var = self.actual_labor_cost - budget_labor
        material_var = self.actual_material_cost - budget_material
        overhead_var = self.actual_overhead_cost - budget_overhead
        total_var = self.actual_total_cost - budget_total
        hpp_var = self.actual_hpp_per_unit - budget_hpp
        qty_var = self.actual_quantity - budget_qty

        # Calculate percentages
        labor_var_pct = (labor_var / budget_labor *
                         100) if budget_labor > 0 else Decimal('0')
        material_var_pct = (material_var / budget_material *
                            100) if budget_material > 0 else Decimal('0')
        overhead_var_pct = (overhead_var / budget_overhead *
                            100) if budget_overhead > 0 else Decimal('0')
        total_var_pct = (total_var / budget_total *
                         100) if budget_total > 0 else Decimal('0')
        hpp_var_pct = (hpp_var / budget_hpp *
                       100) if budget_hpp > 0 else Decimal('0')

        # Determine status
        if abs(total_var_pct) < 5:
            status = 'on_target'
        elif total_var < 0:
            status = 'favorable'
        else:
            status = 'unfavorable'

        # Check critical (>20%)
        critical_categories = []
        for cat, pct in [('Labor', labor_var_pct), ('Material', material_var_pct), ('Overhead', overhead_var_pct)]:
            if abs(pct) >= 20:
                critical_categories.append(cat)

        return {
            'budget': {
                'labor': budget_labor,
                'material': budget_material,
                'overhead': budget_overhead,
                'total': budget_total,
                'hpp': budget_hpp,
                'quantity': budget_qty,
            },
            'actual': {
                'labor': self.actual_labor_cost,
                'material': self.actual_material_cost,
                'overhead': self.actual_overhead_cost,
                'total': self.actual_total_cost,
                'hpp': self.actual_hpp_per_unit,
                'quantity': self.actual_quantity,
            },
            'variance': {
                'labor': labor_var,
                'material': material_var,
                'overhead': overhead_var,
                'total': total_var,
                'hpp': hpp_var,
                'quantity': qty_var,
            },
            'variance_pct': {
                'labor': float(labor_var_pct),
                'material': float(material_var_pct),
                'overhead': float(overhead_var_pct),
                'total': float(total_var_pct),
                'hpp': float(hpp_var_pct),
            },
            'status': status,
            'critical_categories': critical_categories,
            'has_critical': len(critical_categories) > 0,
        }


# ==================== COGMCalculationHistory - Tetap sama ====================
class COGMCalculationHistory(models.Model):
    """History/audit trail untuk COGM calculations"""

    calculation = models.ForeignKey(
        COGMCalculation, on_delete=models.CASCADE,
        related_name='history'
    )
    action = models.CharField(
        max_length=20,
        choices=[
            ('created', 'Created'),
            ('calculated', 'Calculated'),
            ('saved', 'Saved'),
            ('deleted', 'Deleted'),
        ]
    )

    total_labor_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0)
    direct_material_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0)
    total_foh = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    total_manufacturing_cost = models.DecimalField(
        max_digits=18, decimal_places=2, default=0)
    hpp_per_unit = models.DecimalField(
        max_digits=15, decimal_places=2, default=0)
    notes = models.TextField(blank=True)

    changed_by = models.ForeignKey(
        CustomUser, on_delete=models.SET_NULL,
        null=True, related_name='cogm_changes'
    )
    changed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'keuangan_cogm_calculation_history'
        verbose_name = 'COGM Calculation History'
        verbose_name_plural = 'COGM Calculation Histories'
        ordering = ['-changed_at']

    def __str__(self):
        return f"{self.calculation.calculation_number} - {self.action}"

    @classmethod
    def create_from_calculation(cls, calculation, action, changed_by):
        """Create history from calculation"""
        return cls.objects.create(
            calculation=calculation,
            action=action,
            total_labor_cost=calculation.total_labor_cost,
            direct_material_cost=calculation.direct_material_cost,
            total_foh=calculation.total_foh,
            total_manufacturing_cost=calculation.total_manufacturing_cost,
            hpp_per_unit=calculation.hpp_per_unit,
            notes=calculation.notes,
            changed_by=changed_by
        )
