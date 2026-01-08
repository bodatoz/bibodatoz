from django.apps import AppConfig


class SupervisorConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.supervisor'
    verbose_name = 'Supervisor'

    def ready(self):
        # Import signals
        import apps.supervisor.signals  # <-- TAMBAHKAN INI
