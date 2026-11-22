import os
import shutil
import logging
from datetime import datetime
from pathlib import Path
from django.core.management.base import BaseCommand
from django.conf import settings
from api.hub.security.manifest_validator import ManifestValidator
from api.hub.importers.library_xml_importer import LibraryXmlImporter
from api.hub.importers.accounting_csv_importer import AccountingCsvImporter

logger = logging.getLogger("hub_automation")


class Command(BaseCommand):
    help = "R1: Automation script that processes drop folder, validates HMAC manifests, runs importers, logs, and archives."

    def add_arguments(self, parser):
        parser.add_argument(
            "--drop-dir",
            type=str,
            default=str(settings.BASE_DIR / "IT312_Final_Project_Starter_Kit" / "drop_folder"),
            help="Directory to scan for dropped import files",
        )
        parser.add_argument(
            "--archive-dir",
            type=str,
            default=str(settings.BASE_DIR / "archive"),
            help="Directory to move processed files to",
        )

    def handle(self, *args, **options):
        drop_dir = Path(options["drop_dir"])
        archive_dir = Path(options["archive_dir"])
        archive_dir.mkdir(parents=True, exist_ok=True)

        logs_dir = settings.BASE_DIR / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        log_file = logs_dir / f"drop_folder_{datetime.now().strftime('%Y-%m-%d')}.log"

        def write_log(msg):
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            line = f"[{timestamp}] {msg}"
            self.stdout.write(line)
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(line + "\n")

        write_log(f"=== Starting Drop Folder Processing: {drop_dir} ===")

        if not drop_dir.exists():
            write_log(f"ERROR: Drop directory {drop_dir} does not exist.")
            return

        validator = ManifestValidator()
        data_files = [f for f in drop_dir.iterdir() if f.is_file() and not f.name.endswith(".manifest.json")]

        if not data_files:
            write_log("No dropped export files found to process.")
            return

        for data_file in data_files:
            manifest_file = drop_dir / f"{data_file.name}.manifest.json"
            write_log(f"Processing candidate file: {data_file.name}")

            # 1. Verify Manifest
            is_valid, manifest_or_error = validator.verify_file(str(data_file), record_if_valid=True)
            if not is_valid:
                write_log(f"SECURITY ALERT - {manifest_or_error}")
                continue

            manifest = manifest_or_error
            source = manifest.get("source", "").lower()
            write_log(f"Manifest verified OK (Nonce: {manifest.get('nonce')[:8]}..., Source: {source}, Hash: {manifest.get('sha256')[:10]}...)")

            # 2. Run Importer
            try:
                if source == "library" or data_file.suffix.lower() == ".xml":
                    importer = LibraryXmlImporter(str(data_file))
                    results = importer.process()
                    write_log(f"Library import complete: {results['valid_records']} valid, {results['rejected_records']} rejected.")

                elif source == "accounting" or data_file.suffix.lower() == ".csv":
                    importer = AccountingCsvImporter(str(data_file))
                    results = importer.process()
                    write_log(f"Accounting import complete: {results['valid_records']} valid, {results['rejected_records']} rejected.")

                else:
                    write_log(f"WARNING: Unknown source '{source}' for file {data_file.name}")
                    continue

                # 3. Move processed files to archive/
                timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
                archived_data_name = f"{data_file.stem}_{timestamp_str}{data_file.suffix}"
                archived_manifest_name = f"{data_file.stem}_{timestamp_str}{data_file.suffix}.manifest.json"

                shutil.move(str(data_file), str(archive_dir / archived_data_name))
                if manifest_file.exists():
                    shutil.move(str(manifest_file), str(archive_dir / archived_manifest_name))

                write_log(f"Successfully archived to {archived_data_name}")

            except Exception as e:
                write_log(f"EXCEPTION while processing {data_file.name}: {e}")

        write_log("=== Drop Folder Processing Finished ===")
