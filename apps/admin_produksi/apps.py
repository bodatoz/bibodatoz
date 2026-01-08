from django.apps import AppConfig


class AdminProduksiConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.admin_produksi'
    verbose_name = 'Admin Produksi'

    def ready(self):
        import apps.admin_produksi.signals  # Import signals
