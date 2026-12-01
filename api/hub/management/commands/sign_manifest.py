import csv
import xml.etree.ElementTree as ET
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from api.hub.security.manifest_validator import sign_manifest_file


class Command(BaseCommand):
    help = "R14: Signs a .csv or .xml export file with HMAC_SECRET_KEY from .env, writing <file>.manifest.json."

    def add_arguments(self, parser):
        parser.add_argument("file_path", type=str, help="Path to the .csv or .xml file to sign")
        parser.add_argument("--source", type=str, default=None, help="Source label (e.g. library, accounting)")
        parser.add_argument("--key", type=str, default=None, help="Optional explicit HMAC key (defaults to .env HMAC_SECRET_KEY)")

    def handle(self, *args, **options):
        path = Path(options["file_path"])
        if not path.exists() or not path.is_file():
            raise CommandError(f"File not found: {path}")

        suffix = path.suffix.lower()
        source = options["source"]
        if suffix == ".xml":
            source = source or "library"
            record_count = len(ET.parse(path).getroot())
        elif suffix == ".csv":
            source = source or "accounting"
            with open(path, "r", encoding="utf-8") as f:
                reader = csv.reader(f)
                next(reader, None)
                record_count = sum(1 for row in reader if row and any(c.strip() for c in row))
        else:
            raise CommandError("Unsupported file extension; expected .csv or .xml")

        manifest_path = sign_manifest_file(
            data_file_path=path,
            source=source,
            record_count=record_count,
            key=options["key"],
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Signed {path.name} ({record_count} records, source={source}) -> {manifest_path}"
            )
        )
