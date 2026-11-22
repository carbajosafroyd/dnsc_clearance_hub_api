from django.core.management.base import BaseCommand
from api.hub.clients.registrar_client import RegistrarApiClient


class Command(BaseCommand):
    help = "R5: Pulls official student masterlist from Registrar API and synchronizes clearance records."

    def add_arguments(self, parser):
        parser.add_argument("--page-size", type=int, default=20, help="Pagination size for Registrar API")

    def handle(self, *args, **options):
        self.stdout.write("Connecting to Registrar Mock REST API...")
        client = RegistrarApiClient()
        try:
            res = client.sync_masterlist()
            self.stdout.write(self.style.SUCCESS(f"Successfully synced {res['synced_count']} students from Registrar API!"))
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"Sync failed: {e}"))
