import os
import secrets
from django.core.management.base import BaseCommand
from api.hub.services.student_account_service import provision_all_student_accounts


class Command(BaseCommand):
    help = "R12: Provisions Student login accounts for all synced students missing a linked User."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            type=str,
            default=None,
            help="Password for newly provisioned student accounts (defaults to HUB_DEMO_PASSWORD or a generated random password).",
        )

    def handle(self, *args, **options):
        password = options["password"] or os.getenv("HUB_DEMO_PASSWORD")
        generated = False
        if not password:
            password = secrets.token_urlsafe(10)
            generated = True

        result = provision_all_student_accounts(password=password)
        self.stdout.write(
            self.style.SUCCESS(
                f"Provisioned {result['created_count']} student login accounts "
                f"({result['already_linked_count']} already linked, {result['total_students']} total)."
            )
        )
        if result["created_count"] > 0:
            if generated:
                self.stdout.write(f"  * Password for newly created accounts: {password}")
            else:
                self.stdout.write("  * Password set from --password / HUB_DEMO_PASSWORD")
