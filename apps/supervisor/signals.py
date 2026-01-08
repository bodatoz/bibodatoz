# ===================================================================
# FILE: manutrack/apps/supervisor/signals.py
# ===================================================================
"""
Signal handlers untuk auto-update production status dari admin_produksi.Job
"""

from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.utils import timezone
from django.db import transaction


@receiver(post_save, sender='admin_produksi.Job')
def sync_job_production_status(sender, instance, created, **kwargs):
    """
    AUTO-UPDATE BookBudget status ketika Job dibuat/diupdate di admin_produksi

    Triggers:
    - STATUS 2: Job created → set in_production = True
    - STATUS 3: Job.status = 'FINISH' → set production_completed = True
    - STATUS 4: Auto set waiting_hpp_calculation setelah production completed
    """
    from apps.supervisor.models import BookBudget

    try:
        # Cari BookBudget dengan job_number yang sama
        budget = BookBudget.objects.select_for_update().get(
            job_number=instance.job_number
        )

        with transaction.atomic():
            updated = False

            # ===== STATUS 2: IN PRODUCTION =====
            if not budget.in_production:
                budget.in_production = True
                budget.in_production_at = instance.created_at or timezone.now()
                # Jika ada info user yang register (dari instance), simpan
                # Note: Perlu tambahkan field created_by di Job model jika mau track user
                updated = True
                print(f"✓ Job {instance.job_number} set to IN PRODUCTION")

            # ===== STATUS 3: PRODUCTION COMPLETED =====
            if instance.status == 'FINISH' and not budget.production_completed:
                budget.production_completed = True
                budget.production_completed_at = instance.completed_at or timezone.now()

                # ===== STATUS 4: AUTO SET WAITING HPP CALCULATION =====
                budget.waiting_hpp_calculation = True
                budget.waiting_hpp_calculation_at = timezone.now()

                updated = True
                print(
                    f"✓ Job {instance.job_number} PRODUCTION COMPLETED → Waiting HPP Calculation")

            if updated:
                budget.save()

    except BookBudget.DoesNotExist:
        # Job number belum ada di BookBudget (normal, karena mungkin job diinput manual)
        pass
    except Exception as e:
        print(f"ERROR syncing job status: {str(e)}")
        import traceback
        traceback.print_exc()


@receiver(post_delete, sender='admin_produksi.Job')
def revert_job_production_status(sender, instance, **kwargs):
    """
    OPTIONAL: Revert status jika Job dihapus dari admin_produksi
    Uncomment jika ingin fitur ini aktif
    """
    from apps.supervisor.models import BookBudget

    try:
        budget = BookBudget.objects.get(job_number=instance.job_number)

        # Revert ke status sent_to_production
        budget.in_production = False
        budget.in_production_at = None
        budget.production_completed = False
        budget.production_completed_at = None
        budget.waiting_hpp_calculation = False
        budget.waiting_hpp_calculation_at = None
        budget.save()

        print(f"✓ Job {instance.job_number} status reverted (Job deleted)")

    except BookBudget.DoesNotExist:
        pass
    except Exception as e:
        print(f"ERROR reverting job status: {str(e)}")
