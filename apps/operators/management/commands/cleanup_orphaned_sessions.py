from django.core.management.base import BaseCommand
from apps.operators.models import JobSession
from django.utils import timezone
from datetime import timedelta


class Command(BaseCommand):
    help = 'Cleanup orphaned job sessions (finished but not sent)'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be deleted without actually deleting',
        )
        parser.add_argument(
            '--days',
            type=int,
            default=7,
            help='Delete sessions older than N days (default: 7)',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        days = options['days']
        cutoff_date = timezone.now() - timedelta(days=days)

        # Find orphaned sessions:
        # - end_time is set (finished)
        # - report_sent is False (not sent)
        # - older than cutoff date
        orphaned_sessions = JobSession.objects.filter(
            end_time__isnull=False,
            report_sent=False,
            end_time__lt=cutoff_date
        ).select_related('job', 'operator', 'machine', 'non_operator_job_type')

        count = orphaned_sessions.count()

        if count == 0:
            self.stdout.write(self.style.SUCCESS(
                '✅ No orphaned sessions found!'))
            return

        self.stdout.write(self.style.WARNING(
            f'Found {count} orphaned session(s):'))
        self.stdout.write('')

        for session in orphaned_sessions:
            job_type = 'Operator' if session.is_operator_job() else 'Non-Operator'
            machine_or_type = session.machine.machine_name if session.is_operator_job(
            ) else session.non_operator_job_type.job_type_name

            self.stdout.write(
                f'  - Session #{session.id}: {session.job.job_number} | '
                f'{session.operator.full_name} | {job_type} ({machine_or_type}) | '
                f'Ended: {session.end_time.strftime("%Y-%m-%d %H:%M")}'
            )

        if dry_run:
            self.stdout.write('')
            self.stdout.write(self.style.WARNING(
                'DRY RUN - No sessions deleted'))
            self.stdout.write(self.style.WARNING(
                f'Run without --dry-run to delete {count} session(s)'))
        else:
            self.stdout.write('')
            confirm = input(f'Delete {count} orphaned session(s)? [y/N]: ')

            if confirm.lower() == 'y':
                # Reset machine status if needed before deleting
                for session in orphaned_sessions:
                    if session.is_operator_job() and session.machine:
                        session.machine.status = 'INACTIVE'
                        session.machine.save()
                        self.stdout.write(
                            f'  ✓ Reset machine {session.machine.machine_name} to INACTIVE')

                # Delete sessions
                deleted_count, _ = orphaned_sessions.delete()
                self.stdout.write('')
                self.stdout.write(self.style.SUCCESS(
                    f'✅ Deleted {deleted_count} orphaned session(s)'))
            else:
                self.stdout.write(self.style.WARNING(
                    'Cancelled - No sessions deleted'))
