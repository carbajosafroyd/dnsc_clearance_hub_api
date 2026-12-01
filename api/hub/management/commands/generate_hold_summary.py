import json
from pathlib import Path
from django.core.management.base import BaseCommand
from django.conf import settings
from api.hub.services.hub_clearance_service import build_hold_summary_data


class Command(BaseCommand):
    help = "R2: Scheduled job producing a daily 'students on HOLD' summary for each office."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output-dir",
            type=str,
            default=str(settings.BASE_DIR / "reports"),
            help="Directory to store hold summary reports",
        )

    def handle(self, *args, **options):
        output_dir = Path(options["output_dir"])
        output_dir.mkdir(parents=True, exist_ok=True)

        summary_data = build_hold_summary_data()
        json_path = output_dir / f"hold_summary_{summary_data['report_date']}.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(summary_data, f, indent=2)

        by_office = summary_data["offices"]
        self.stdout.write(
            self.style.SUCCESS(
                f"Daily HOLD Summary generated: {summary_data['total_holds']} holds across {len(by_office)} offices."
            )
        )
        for office, students in by_office.items():
            self.stdout.write(f"  * {office}: {len(students)} students on HOLD")
        self.stdout.write(f"Saved report to: {json_path}")
