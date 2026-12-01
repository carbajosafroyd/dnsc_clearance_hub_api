from pathlib import Path
from django.core.management.base import BaseCommand
from django.conf import settings
from api.hub.services.drop_folder_service import run_drop_folder_pipeline, stage_starter_kit_files


class Command(BaseCommand):
    help = "R1: Automation script that processes drop folder, validates HMAC manifests, runs importers, logs, and archives."

    def add_arguments(self, parser):
        parser.add_argument(
            "--drop-dir",
            type=str,
            default=str(settings.BASE_DIR / "drop_folder"),
            help="Directory to scan for dropped import files",
        )
        parser.add_argument(
            "--archive-dir",
            type=str,
            default=str(settings.BASE_DIR / "archive"),
            help="Directory to move processed files to",
        )
        parser.add_argument(
            "--stage-starter-kit",
            action="store_true",
            help="Copy pristine files from IT312_Final_Project_Starter_Kit/drop_folder before processing",
        )

    def handle(self, *args, **options):
        drop_dir = Path(options["drop_dir"])
        archive_dir = Path(options["archive_dir"])

        if options["stage_starter_kit"]:
            copied = stage_starter_kit_files(drop_dir)
            self.stdout.write(f"Staged {len(copied)} starter kit files into {drop_dir}.")

        result = run_drop_folder_pipeline(drop_dir=drop_dir, archive_dir=archive_dir)
        for line in result["logs"]:
            self.stdout.write(line)
