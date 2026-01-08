from django.apps import AppConfig


class NonOperatorConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.non_operator'
    verbose_name = 'Non Operator'
