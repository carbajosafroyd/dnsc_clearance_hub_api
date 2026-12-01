import requests
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from api.hub.models import ClearanceDeadline

PH_TZ = ZoneInfo("Asia/Manila")


class HolidayClient:
    """
    R6: Consumes the Nager.Date public holidays API to set clearance deadlines:
    N working days, skipping weekends (Saturday, Sunday) and Philippine public holidays.
    """

    API_URL = "https://date.nager.at/api/v3/PublicHolidays/{year}/PH"

    def __init__(self, year=2026):
        self.year = year
        self.holidays = []

    def fetch_holidays(self):
        url = self.API_URL.format(year=self.year)
        try:
            resp = requests.get(url, timeout=5)
            if resp.status_code == 200:
                self.holidays = resp.json()
                return self.holidays
        except Exception as e:
            # Fallback to empty if offline
            pass
        return self.holidays

    def calculate_deadline(self, start_date=None, working_days=10, academic_year="2026-2027", semester="1st Semester"):
        if start_date is None:
            start_date = datetime.now(PH_TZ).date()
        elif isinstance(start_date, str):
            start_date = datetime.strptime(start_date, "%Y-%m-%d").date()

        if not self.holidays:
            self.fetch_holidays()

        holiday_map = {h["date"]: h["name"] for h in self.holidays}
        observed_holidays = []

        curr = start_date
        counted_days = 0

        while counted_days < working_days:
            curr += timedelta(days=1)
            # Weekend check: Monday=0, Sunday=6
            if curr.weekday() in (5, 6):
                continue
            iso_str = curr.isoformat()
            if iso_str in holiday_map:
                observed_holidays.append({
                    "date": iso_str,
                    "holiday": holiday_map[iso_str],
                })
                continue
            counted_days += 1

        # Record or update in ClearanceDeadline
        deadline_obj, _ = ClearanceDeadline.objects.update_or_create(
            academic_year=academic_year,
            semester=semester,
            defaults={
                "working_days": working_days,
                "start_date": start_date,
                "deadline_date": curr,
                "observed_holidays": observed_holidays,
            }
        )

        return {
            "academic_year": academic_year,
            "semester": semester,
            "start_date": start_date.isoformat(),
            "working_days": working_days,
            "deadline_date": curr.isoformat(),
            "observed_holidays": observed_holidays,
        }
