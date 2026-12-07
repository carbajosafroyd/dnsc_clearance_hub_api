import os
import time
import requests
import logging
from django.conf import settings
from api.students.models import Student
from api.programs.models import Program
from api.institutes.models import Institute
from api.hub.services.hub_clearance_service import ensure_student_clearance
from api.hub.services.student_account_service import ensure_student_user_account, get_or_create_default_institute

logger = logging.getLogger(__name__)


class RegistrarApiClient:
    """
    R5: Consumes the Registrar Mock REST API with error handling:
    - Retries on 503 Service Unavailable respecting Retry-After header
    - Handles timeouts, 401 Unauthorized, 400 Bad Request, 404 Not Found
    - Handles pagination (page, size)
    - Synchronizes students into the database
    """

    def __init__(self, base_url=None, api_key=None, timeout=None):
        self.base_url = (base_url or os.getenv("REGISTRAR_API_URL", "http://127.0.0.1:8001/api/v1")).rstrip("/")
        self.api_key = api_key or os.getenv("REGISTRAR_API_KEY", "it312-dev-key")
        self.timeout = int(timeout if timeout is not None else os.getenv("REGISTRAR_API_TIMEOUT", "15"))
        self.max_retries = 3

    def _get_headers(self):
        return {
            "X-API-Key": self.api_key,
            "Accept": "application/json",
        }

    def fetch_page(self, page=1, size=10):
        url = f"{self.base_url}/students"
        params = {"page": page, "size": size}
        headers = self._get_headers()

        for attempt in range(1, self.max_retries + 1):
            try:
                response = requests.get(url, params=params, headers=headers, timeout=self.timeout)
                
                # Check for 503 deliberate retry
                if response.status_code == 503:
                    retry_after = int(response.headers.get("Retry-After", "2"))
                    logger.warning(f"[RegistrarApiClient] 503 Service Unavailable (attempt {attempt}/{self.max_retries}). Sleeping {retry_after}s...")
                    time.sleep(retry_after)
                    continue

                if response.status_code == 401:
                    raise PermissionError("Invalid or missing X-API-Key for Registrar API")
                
                if response.status_code == 400:
                    raise ValueError(f"Bad pagination parameters: {response.json().get('error')}")

                response.raise_for_status()
                return response.json()

            except (requests.Timeout, requests.ConnectionError) as e:
                logger.warning(f"[RegistrarApiClient] Network error on attempt {attempt}: {e}")
                if attempt == self.max_retries:
                    raise ConnectionError(f"Could not reach Registrar API after {self.max_retries} attempts: {e}")
                time.sleep(1)

        raise RuntimeError(f"Failed to fetch page {page} from Registrar API after {self.max_retries} attempts.")

    def fetch_all_students(self, page_size=20):
        """
        Pages through all students until has_next is false.
        """
        all_students = []
        page = 1

        while True:
            payload = self.fetch_page(page=page, size=page_size)
            items = payload.get("data", [])
            all_students.extend(items)
            
            if not payload.get("has_next", False) or not items:
                break
            page += 1

        return all_students

    def sync_masterlist(self):
        """
        Pulls official student masterlist and synchronizes into Student table.
        Also instantiates clearance records for each active student.
        """
        raw_students = self.fetch_all_students(page_size=20)
        synced_count = 0
        provisioned_count = 0
        _, institute = get_or_create_default_institute()

        for data in raw_students:
            s_id = data["student_id"]
            prog_code = data.get("program_code", "UNKNOWN")
            prog_name = data.get("program_name", prog_code)

            program, _ = Program.objects.get_or_create(
                acronym=prog_code,
                defaults={
                    "name": prog_name,
                    "institute": institute,
                }
            )

            # Map status (ENROLLED vs LOA)
            status_raw = data.get("status", "ENROLLED").lower()
            if status_raw == "loa":
                student_status = Student.StudentStatus.LOA
            else:
                student_status = Student.StudentStatus.ENROLLED

            student, created = Student.objects.update_or_create(
                s_studentID=s_id,
                defaults={
                    "program": program,
                    "s_fname": data.get("first_name", ""),
                    "s_lname": data.get("last_name", ""),
                    "s_mname": data.get("middle_initial", ""),
                    "s_lvl": data.get("year_level", 1),
                    "s_status": student_status,
                }
            )

            # Instantiate clearance record and ensure login account for this student
            _, account_created, _ = ensure_student_user_account(student)
            if account_created:
                provisioned_count += 1
            ensure_student_clearance(student)
            synced_count += 1

        return {
            "total_fetched": len(raw_students),
            "synced_count": synced_count,
            "provisioned_accounts": provisioned_count,
        }
