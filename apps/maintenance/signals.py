"""
MAINTENANCE SIGNALS
Auto-update metrics when maintenance activities occur
"""

from django.db.models.signals import post_save, post_delete, pre_save
from django.dispatch import receiver
from django.db.models import F, Sum

from apps.admin_produksi.models import Machine
from apps.operators.models import SavedReport
from .models import (
    MaintenanceLog,
    MachineHealthMetrics,
    MaintenanceSchedule,
    SparePartUsage
)


# ========== AUTO-CREATE HEALTH METRICS ==========

@receiver(post_save, sender=Machine)
def create_machine_health_metrics(sender, instance, created, **kwargs):
    """
    Auto-create MachineHealthMetrics when new Machine is created
    """
    if created:
        MachineHealthMetrics.objects.get_or_create(machine=instance)


# ========== UPDATE METRICS ON MAINTENANCE COMPLETION ==========

@receiver(post_save, sender=MaintenanceLog)
def update_metrics_on_maintenance(sender, instance, created, **kwargs):
    """
    Update machine health metrics when maintenance is completed
    """
    if instance.status == 'completed':
        # Get or create metrics
        metrics, _ = MachineHealthMetrics.objects.get_or_create(
            machine=instance.machine
        )

        # Recalculate all metrics
        metrics.calculate_all_metrics()

        # Update related schedule if exists
        if hasattr(instance, 'schedule_completed'):
            schedule = MaintenanceSchedule.objects.filter(
                machine=instance.machine,
                maintenance_type=instance.maintenance_type,
                status='active'
            ).first()

            if schedule:
                schedule.mark_completed()


# ========== UPDATE PARTS COST WHEN SPARE PART ADDED ==========

@receiver(post_save, sender=SparePartUsage)
def update_maintenance_parts_cost(sender, instance, **kwargs):
    """
    Auto-update parts_cost in MaintenanceLog when spare parts added/updated
    """
    # Calculate total parts cost: SUM(quantity × unit_price)
    result = instance.maintenance_log.spare_parts_used.aggregate(
        total=Sum(F('unit_price') * F('quantity'))
    )

    # PENTING: Ambil value dari dictionary, bukan dictionary-nya!
    total_parts_cost = result['total'] or 0

    # Update maintenance log
    instance.maintenance_log.parts_cost = total_parts_cost
    instance.maintenance_log.save(update_fields=['parts_cost'])


@receiver(post_delete, sender=SparePartUsage)
def recalculate_parts_cost_on_delete(sender, instance, **kwargs):
    """
    Recalculate parts cost when spare part is deleted
    """
    try:
        maintenance_log = instance.maintenance_log

        # Recalculate total parts cost
        result = maintenance_log.spare_parts_used.aggregate(
            total=Sum(F('unit_price') * F('quantity'))
        )

        total_parts_cost = result['total'] or 0

        maintenance_log.parts_cost = total_parts_cost
        maintenance_log.save(update_fields=['parts_cost'])
    except MaintenanceLog.DoesNotExist:
        pass


# ========== UPDATE METRICS WHEN OPERATING HOURS CHANGE ==========

@receiver(post_save, sender=SavedReport)
def update_metrics_on_new_report(sender, instance, created, **kwargs):
    """
    Update machine metrics when new operating report is added
    Only if it's machine-related (operator job)
    """
    if created and instance.machine:
        try:
            metrics = MachineHealthMetrics.objects.get(
                machine=instance.machine)

            # Update operating hours (incremental for performance)
            from decimal import Decimal
            hours_added = Decimal(str(instance.durasi / 60))

            metrics.total_operating_hours = F(
                'total_operating_hours') + hours_added
            metrics.operating_hours_30d = F(
                'operating_hours_30d') + hours_added
            metrics.operating_hours_7d = F('operating_hours_7d') + hours_added
            metrics.save()

            # Refresh from DB to get actual values
            metrics.refresh_from_db()

            # Check overdue schedules based on new hours
            for schedule in instance.machine.maintenance_schedules.filter(
                status='active',
                schedule_type='hours'
            ):
                schedule.update_overdue_status()

        except MachineHealthMetrics.DoesNotExist:
            # Create metrics if not exists
            MachineHealthMetrics.objects.create(machine=instance.machine)


# ========== UPDATE SCHEDULE OVERDUE STATUS PERIODICALLY ==========

@receiver(post_save, sender=MaintenanceSchedule)
def check_schedule_overdue(sender, instance, created, **kwargs):
    """
    Check and update overdue status when schedule is saved
    """
    # ✅ PERBAIKAN: Hindari infinite loop dengan mengecek update_fields
    # Jika save() dipanggil dengan update_fields, skip signal ini
    if kwargs.get('update_fields'):
        return
    
    if instance.status == 'active':
        instance.update_overdue_status()


# ========== HANDLE MACHINE STATUS CHANGES ==========

@receiver(pre_save, sender=Machine)
def handle_machine_status_change(sender, instance, **kwargs):
    """
    Track machine status changes for analytics
    """
    if instance.pk:  # If updating existing machine
        try:
            old_machine = Machine.objects.get(pk=instance.pk)

            # If status changed from ACTIVE to MAINTENANCE
            if old_machine.status == 'ACTIVE' and instance.status == 'MAINTENANCE':
                # Could log this event or create auto maintenance log
                pass

            # If status changed from MAINTENANCE back to ACTIVE
            elif old_machine.status == 'MAINTENANCE' and instance.status == 'ACTIVE':
                # Recalculate metrics
                try:
                    metrics = MachineHealthMetrics.objects.get(
                        machine=instance)
                    metrics.calculate_all_metrics()
                except MachineHealthMetrics.DoesNotExist:
                    pass

        except Machine.DoesNotExist:
            pass
