from django.apps import AppConfig


class MaintenanceConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.maintenance'
    verbose_name = 'Maintenance Management'

    def ready(self):
        # Import signals
        import apps.maintenance.signals

        # Inject method to Machine model
        from apps.admin_produksi.models import Machine
        from apps.operators.models import SavedReport
        from django.db.models import Sum
        from decimal import Decimal

        def get_total_operating_hours(self):
            """Get total operating hours for this machine from SavedReport"""
            total_minutes = SavedReport.objects.filter(
                machine=self
            ).aggregate(total=Sum('durasi'))['total'] or 0

            return Decimal(str(total_minutes / 60))  # Convert to hours

        # Add method to Machine model
        Machine.get_total_operating_hours = get_total_operating_hours
