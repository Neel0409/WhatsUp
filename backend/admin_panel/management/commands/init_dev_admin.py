from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

User = get_user_model()


class Command(BaseCommand):
    help = "Initialize local development superuser if it does not already exist (DEBUG only)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            self.stdout.write(self.style.WARNING("Skipped: init_dev_admin only runs in DEBUG mode."))
            return
        if User.objects.filter(username="admin").exists():
            self.stdout.write(self.style.SUCCESS("Admin user already exists; preserving existing account."))
            return
        user = User.objects.create_superuser(
            username="admin",
            email="admin@nexuschat.local",
            full_name="NexusChat Admin",
            password="123456",
        )
        user.must_change_password = True
        user.save(update_fields=["must_change_password"])
        self.stdout.write(self.style.SUCCESS("Created local dev admin (username: admin)."))
