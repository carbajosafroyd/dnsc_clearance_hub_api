import json
from datetime import datetime
from pathlib import Path
from django.core.management.base import BaseCommand
from django.conf import settings
from api.clearance.models import StudentClearanceItem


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
        today_str = datetime.now().strftime("%Y-%m-%d")

        hold_items = StudentClearanceItem.objects.filter(
            status=StudentClearanceItem.ItemStatus.HAS_ISSUE
        ).select_related("student_clearance__student", "requirement")

        by_office = {}
        for item in hold_items:
            office = item.requirement.name
            student = item.student_clearance.student
            record = {
                "student_id": student.s_studentID,
                "name": f"{student.s_lname}, {student.s_fname}",
                "amount_due": float(item.amount_due or 0.0),
                "remarks": item.remarks or "Hold flag active",
            }
            by_office.setdefault(office, []).append(record)

        summary_data = {
            "report_date": today_str,
            "generated_at": datetime.now().isoformat(),
            "total_holds": hold_items.count(),
            "offices": by_office,
        }

        json_path = output_dir / f"hold_summary_{today_str}.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(summary_data, f, indent=2)

        self.stdout.write(self.style.SUCCESS(f"Daily HOLD Summary generated: {hold_items.count()} holds across {len(by_office)} offices."))
        for office, students in by_office.items():
            self.stdout.write(f"  * {office}: {len(students)} students on HOLD")
        self.stdout.write(f"Saved report to: {json_path}")
