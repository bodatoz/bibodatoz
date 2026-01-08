from django.core.management.base import BaseCommand
from apps.supervisor.models import BookBudget
from apps.admin_produksi.models import Job


class Command(BaseCommand):
    help = 'Sync production status from admin_produksi.Job to BookBudget'

    def handle(self, *args, **options):
        self.stdout.write('Syncing production status...')

        # Get all jobs yang sudah sent to production tapi belum sync
        budgets = BookBudget.objects.filter(sent_to_production=True)

        synced = 0
        for budget in budgets:
            if budget.sync_production_status():
                synced += 1
                self.stdout.write(
                    self.style.SUCCESS(f'✓ Synced: {budget.job_number}')
                )

        self.stdout.write(
            self.style.SUCCESS(f'\\nDone! Synced {synced} jobs.')
        )

# Run dengan: python manage.py sync_production_status
