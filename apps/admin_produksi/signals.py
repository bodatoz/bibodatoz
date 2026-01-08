from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import Job, ProductionInventory, StockMovement
from django.db import transaction


@receiver(post_save, sender=Job)
def auto_sync_inventory(sender, instance, created, **kwargs):
    """
    Auto-sync inventory when Job status changes to FINISH
    or when hasil is updated
    """

    # Only process FINISH jobs with hasil > 0
    if instance.status == 'FINISH' and instance.hasil and instance.hasil > 0:

        with transaction.atomic():
            # Check if inventory item exists
            inventory_item, item_created = ProductionInventory.objects.get_or_create(
                job=instance,
                defaults={
                    'item_name': instance.item_name,
                    'product_name': instance.get_product_name(),
                    'initial_quantity': instance.hasil,
                    'current_stock': instance.hasil,
                    'unit_price': instance.actual_hpp,
                }
            )

            if item_created:
                # New item - create initial stock IN movement
                StockMovement.objects.create(
                    inventory_item=inventory_item,
                    movement_type='IN',
                    quantity=instance.hasil,
                    stock_before=0,
                    stock_after=instance.hasil,
                    performed_by=None,  # System auto
                    notes='Auto-sync from Job FINISH'
                )
            else:
                # Existing item - update if hasil changed
                if inventory_item.initial_quantity != instance.hasil:
                    inventory_item.update_stock_from_job()

            # Always update pricing if available
            if instance.actual_hpp:
                inventory_item.unit_price = instance.actual_hpp
                inventory_item.total_value = inventory_item.calculate_total_value()
                inventory_item.save()
