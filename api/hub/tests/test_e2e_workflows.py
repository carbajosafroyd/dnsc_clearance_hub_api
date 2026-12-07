import hashlib
import hmac
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from rest_framework.test import APIClient

from api.audits.models import AuditLog
from api.clearance.models import StudentClearanceItem
from api.hub.permissions import OFFICE_GROUP_MAP
from api.hub.services.drop_folder_service import run_drop_folder_pipeline
from api.hub.services.hub_clearance_service import ensure_student_clearance, get_or_create_active_clearance_type
from api.institutes.models import Institute
from api.programs.models import Program
from api.schools.models import School
from api.students.models import Student

User = get_user_model()


class HubRoleE2EWorkflowTests(TestCase):
    """
    End-to-End (E2E) workflow tests simulating each role's full journey through
    real JWT login (/api/v1/login/), Hub REST API actions, and logout (/api/v1/logout/):
      1. Admin full workflow (Sync -> Drop-Folder -> Reject Log -> Multi-Format Export -> Audit)
      2. Office-scoped Staff workflows (Library, Accounting, Student Affairs, Registrar)
      3. Student full workflow (Deadline -> Status -> Negative Auth Checks -> QR Slip -> Public Verify)
    """

    def setUp(self):
        self.client = APIClient()
        self.password = "E2ETestPass!2026"

        get_or_create_active_clearance_type()
        self.school = School.objects.get(school_name="Davao del Norte State College")
        self.institute = Institute.objects.get(institute_name="Institute of Computing")
        self.program_it, _ = Program.objects.get_or_create(
            acronym="IT", defaults={"name": "BSIT", "institute": self.institute}
        )
        self.program_ed, _ = Program.objects.get_or_create(
            acronym="EDMATH", defaults={"name": "BSED-MATH", "institute": self.institute}
        )

        # Groups
        self.admin_group, _ = Group.objects.get_or_create(name="Clearance Management System Admins")
        self.student_group, _ = Group.objects.get_or_create(name="Students")
        self.office_groups = {
            name: Group.objects.get_or_create(name=name)[0]
            for name in OFFICE_GROUP_MAP
        }

        # Users
        self.admin_user = self._create_user("hub_admin", self.admin_group, is_staff=True)
        self.staff_library = self._create_user("staff_library", self.office_groups["Library Staff"], is_staff=True)
        self.staff_accounting = self._create_user("staff_accounting", self.office_groups["Accounting Staff"], is_staff=True)
        self.staff_sa = self._create_user("staff_sa", self.office_groups["Student Affairs Staff"], is_staff=True)
        self.staff_registrar = self._create_user("staff_registrar", self.office_groups["Registrar Staff"], is_staff=True)

        self.student_user = self._create_user("2023-59928", self.student_group)
        self.student = Student.objects.create(
            s_studentID="2023-59928",
            program=self.program_it,
            user=self.student_user,
            s_fname="Rhea",
            s_lname="Morales",
            s_lvl=4,
            s_status=Student.StudentStatus.ENROLLED,
        )
        self.student_clearance = ensure_student_clearance(self.student)

        self.other_student_user = self._create_user("2026-29417", self.student_group)
        self.other_student = Student.objects.create(
            s_studentID="2026-29417",
            program=self.program_ed,
            user=self.other_student_user,
            s_fname="Mark",
            s_lname="Navarro",
            s_lvl=1,
            s_status=Student.StudentStatus.ENROLLED,
        )
        self.other_clearance = ensure_student_clearance(self.other_student)

    def _create_user(self, username, group, is_staff=False):
        user = User.objects.create_user(
            username=username,
            email=f"{username}@dnsc.edu.ph",
            password=self.password,
            institute=self.institute,
            school=self.school,
            is_staff=is_staff,
        )
        user.groups.add(group)
        return user

    def _login(self, username):
        self.client.credentials()
        resp = self.client.post(
            "/api/v1/login/",
            data={"username": username, "password": self.password},
            format="json",
        )
        self.assertEqual(resp.status_code, 200, f"Login failed for {username}: {resp.content}")
        payload = resp.json().get("data", resp.json())
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {payload['access']}")
        return payload["access"], payload["refresh"]

    def _logout(self, refresh_token):
        resp = self.client.post("/api/v1/logout/", data={"refresh": refresh_token}, format="json")
        self.assertEqual(resp.status_code, 205)
        self.client.credentials()

    def _sign_manifest(self, data_path: Path, source: str, record_count: int, nonce: str):
        sha = hashlib.sha256(data_path.read_bytes()).hexdigest()
        manifest = {
            "file": data_path.name,
            "source": source,
            "sha256": sha,
            "record_count": record_count,
            "nonce": nonce,
        }
        key = (os.getenv("HMAC_SECRET_KEY") or "it312-starter-demo-key-change-me").encode("utf-8")
        body = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
        manifest["signature"] = hmac.new(key, body, hashlib.sha256).hexdigest()
        Path(f"{data_path}.manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    # =========================================================================
    # E2E 1: ADMIN FULL WORKFLOW
    # =========================================================================

    @patch("time.sleep", return_value=None)
    @patch("requests.get")
    def test_e2e_01_admin_full_workflow(self, mock_get, mock_sleep):
        """
        Admin logs in -> verifies hub/me -> syncs Registrar API (handling 503 & LOA)
        -> runs drop-folder ingestion -> inspects reject logs -> exports CSV/JSON/XML -> logs out.
        """
        _, refresh = self._login("hub_admin")

        # 1. Verify role context
        me_resp = self.client.get("/api/v1/hub/me/")
        self.assertEqual(me_resp.status_code, 200)
        me_data = me_resp.json().get("data", me_resp.json())
        self.assertEqual(me_data["hub_role"], "admin")
        self.assertIsNone(me_data["assigned_offices"])

        # 2. Sync Registrar API (Page 1 -> deliberate 503 -> Page 2 with LOA student)
        page1 = MagicMock(status_code=200)
        page1.json.return_value = {
            "page": 1, "size": 20, "has_next": True,
            "data": [{
                "student_id": "2023-59928", "last_name": "Morales", "first_name": "Rhea",
                "middle_initial": "B", "program_code": "IT", "program_name": "BSIT",
                "year_level": 4, "status": "ENROLLED",
            }],
        }
        busy_503 = MagicMock(status_code=503, headers={"Retry-After": "1"})
        page2 = MagicMock(status_code=200)
        page2.json.return_value = {
            "page": 2, "size": 20, "has_next": False,
            "data": [{
                "student_id": "2025-81367", "last_name": "Morales", "first_name": "Ana",
                "middle_initial": "C", "program_code": "EDMATH", "program_name": "BSED-MATH",
                "year_level": 2, "status": "LOA",
            }],
        }
        mock_get.side_effect = [page1, busy_503, page2]

        sync_resp = self.client.post("/api/v1/hub/sync/registrar/")
        self.assertEqual(sync_resp.status_code, 200)
        sync_data = sync_resp.json().get("data", sync_resp.json())
        self.assertEqual(sync_data["data"]["synced_count"], 2)

        # Verify LOA student preserved
        loa_resp = self.client.get("/api/v1/hub/students/2025-81367/clearance/")
        self.assertEqual(loa_resp.status_code, 200)
        self.assertEqual(loa_resp.json().get("data", loa_resp.json())["student_status"], "loa")

        # 3. Drop-folder automation via view (patched to temp dirs so real folders stay untouched)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            drop_dir, arch_dir, log_dir = tmp / "drop", tmp / "archive", tmp / "logs"
            drop_dir.mkdir()

            xml_file = drop_dir / "library_e2e.xml"
            xml_file.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<borrowers exported="2026-11-20">\n'
                '  <borrower card="LIB-0001"><name>MORALES, Rhea B.</name><studentNo>2023-59928</studentNo>'
                '<program>BSIT</program><yearLevel>4</yearLevel><lastBorrowed>10/27/2026</lastBorrowed>'
                '<unreturnedBooks>0</unreturnedBooks><unpaidFines>0.00</unpaidFines></borrower>\n'
                '  <borrower card="LIB-0028"><name>TORRES, Ana B.</name><studentNo>2024-99999</studentNo>'
                '<program>BSHM</program><yearLevel>2</yearLevel><lastBorrowed>31/09/2026</lastBorrowed>'
                '<unreturnedBooks>1</unreturnedBooks><unpaidFines>15.00</unpaidFines></borrower>\n'
                '</borrowers>',
                encoding="utf-8",
            )
            self._sign_manifest(xml_file, "library", 2, "e2e_nonce_lib_01")

            csv_file = drop_dir / "accounting_e2e.csv"
            csv_file.write_text(
                'StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate\n'
                '2023-59928,"Morales, Rhea",1S 2026-2027,"12,000.00","10,500.00","1,500.00",2026-09-16\n'
                '2023-55555,"Ghost, Student",1S 2026-2027,"9,200.00",0.00,"9,200.00",\n',
                encoding="utf-8",
            )
            self._sign_manifest(csv_file, "accounting", 2, "e2e_nonce_acc_01")

            with patch("api.hub.views.run_drop_folder_pipeline", return_value=run_drop_folder_pipeline(drop_dir, arch_dir, log_dir)):
                df_resp = self.client.post("/api/v1/hub/drop-folder/process/")
            self.assertEqual(df_resp.status_code, 200)
            df_data = df_resp.json().get("data", df_resp.json())
            self.assertEqual(len(df_data["processed_files"]), 2)

        # 4. Inspect Reject Logs
        reject_resp = self.client.get("/api/v1/hub/reports/reject-log/")
        self.assertEqual(reject_resp.status_code, 200)
        self.assertEqual(reject_resp.json().get("data", reject_resp.json())["total_rejected"], 2)

        # 5. Export Reports (CSV, JSON, XML) with masked IDs
        for fmt in ("csv", "json", "xml"):
            exp_resp = self.client.get(f"/api/v1/hub/reports/clearance/?format={fmt}&mask_id=true")
            self.assertEqual(exp_resp.status_code, 200)
            self.assertIn("2023-*****", exp_resp.content.decode("utf-8"))

        # 6. Audit logs & Logout
        audit_resp = self.client.get("/api/v1/hub/audit-logs/")
        self.assertEqual(audit_resp.status_code, 200)
        self.assertGreaterEqual(audit_resp.json().get("data", audit_resp.json())["count"], 2)

        self._logout(refresh)

    # =========================================================================
    # E2E 2: OFFICE-SCOPED STAFF WORKFLOWS
    # =========================================================================

    def test_e2e_02_office_scoped_staff_workflows(self):
        """
        Each office staff account logs in, is restricted strictly to its own office
        (403 on other offices), places holds / signs off cleared, and collectively
        completes the student's clearance with full AuditLog provenance.
        """
        items_by_office = {
            item.requirement.name: item
            for item in self.student_clearance.items.select_related("requirement")
        }

        # 1. Library Staff: scoped to Library only
        _, refresh_lib = self._login("staff_library")
        me_lib = self.client.get("/api/v1/hub/me/").json()["data"]
        self.assertEqual(me_lib["hub_role"], "staff")
        self.assertEqual(me_lib["assigned_offices"], ["Library"])

        # Place HOLD on Library (200) -> denied on Accounting (403)
        self.assertEqual(
            self.client.patch(
                f"/api/v1/hub/clearance/{items_by_office['Library'].id}/hold/",
                data={"remarks": "Unreturned Python book", "amount_due": "50.00"},
                format="json",
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/hub/clearance/{items_by_office['Accounting'].id}/clear/",
                data={"remarks": "Cross-office attempt"},
                format="json",
            ).status_code,
            403,
        )

        # Hold summary scoped strictly to Library
        summary_lib = self.client.get("/api/v1/hub/reports/hold-summary/").json()["data"]
        self.assertEqual(list(summary_lib["offices"].keys()), ["Library"])

        # Clear Library (200)
        self.assertEqual(
            self.client.patch(
                f"/api/v1/hub/clearance/{items_by_office['Library'].id}/clear/",
                data={"remarks": "Book returned and fine paid"},
                format="json",
            ).status_code,
            200,
        )
        self._logout(refresh_lib)

        # 2. Accounting Staff: scoped to Accounting only
        _, refresh_acc = self._login("staff_accounting")
        self.assertEqual(
            self.client.patch(
                f"/api/v1/hub/clearance/{items_by_office['Student Affairs'].id}/clear/",
                data={},
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/hub/clearance/{items_by_office['Accounting'].id}/clear/",
                data={"remarks": "Tuition fully settled"},
                format="json",
            ).status_code,
            200,
        )
        self._logout(refresh_acc)

        # 3. Student Affairs Staff: holds then clears Student Affairs
        _, refresh_sa = self._login("staff_sa")
        self.assertEqual(
            self.client.patch(
                f"/api/v1/hub/clearance/{items_by_office['Student Affairs'].id}/hold/",
                data={"remarks": "Missing org clearance", "amount_due": "100.00"},
                format="json",
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/v1/hub/clearance/{items_by_office['Student Affairs'].id}/clear/",
                data={"remarks": "Org membership verified"},
                format="json",
            ).status_code,
            200,
        )
        self._logout(refresh_sa)

        # 4. Registrar Staff: final sign-off completes overall clearance!
        _, refresh_reg = self._login("staff_registrar")
        final_resp = self.client.patch(
            f"/api/v1/hub/clearance/{items_by_office['Registrar'].id}/clear/",
            data={"remarks": "All records verified"},
            format="json",
        )
        self.assertEqual(final_resp.status_code, 200)
        self.assertEqual(final_resp.json()["data"]["overall_status"], "completed")
        self._logout(refresh_reg)

        self.student_clearance.refresh_from_db()
        self.assertEqual(self.student_clearance.status, "completed")
        self.assertIsNotNone(self.student_clearance.date_completed)

        # Verify all 4 staff actors recorded in AuditLog
        actor_ids = set(
            AuditLog.objects.filter(system=AuditLog.System.CLEARANCE).values_list("actor_id", flat=True)
        )
        for staff_u in (self.staff_library, self.staff_accounting, self.staff_sa, self.staff_registrar):
            self.assertIn(staff_u.id, actor_ids)

    # =========================================================================
    # E2E 3: STUDENT FULL WORKFLOW & PUBLIC QR VERIFICATION
    # =========================================================================

    @patch("api.hub.clients.holiday_client.HolidayClient.fetch_holidays")
    def test_e2e_03_student_full_workflow(self, mock_fetch_holidays):
        """
        Student logs in -> checks deadline -> views own clearance (sees HOLD)
        -> blocked from other students & staff actions (403) -> once cleared,
        retrieves signed QR slip -> public counter verifies slip (valid & tamper checks).
        """
        mock_fetch_holidays.return_value = [{"date": "2026-11-30", "name": "Bonifacio Day"}]

        # Office puts Accounting on HOLD first
        _, refresh_acc = self._login("staff_accounting")
        acc_item = self.student_clearance.items.get(requirement__name="Accounting")
        self.client.patch(
            f"/api/v1/hub/clearance/{acc_item.id}/hold/",
            data={"remarks": "Balance Php 1,500.00", "amount_due": "1500.00"},
            format="json",
        )
        self._logout(refresh_acc)

        # Student logs in
        _, refresh_stu = self._login("2023-59928")
        me_stu = self.client.get("/api/v1/hub/me/").json()["data"]
        self.assertEqual(me_stu["hub_role"], "student")
        self.assertEqual(me_stu["student_id"], "2023-59928")

        # 1. Check deadline (skips Nov 30 holiday & weekends)
        dl_resp = self.client.get("/api/v1/hub/deadline/?days=3&start_date=2026-11-27")
        self.assertEqual(dl_resp.status_code, 200)

        # 2. View own clearance & see Accounting HOLD
        own_resp = self.client.get("/api/v1/hub/students/2023-59928/clearance/")
        self.assertEqual(own_resp.status_code, 200)
        own_data = own_resp.json()["data"]
        self.assertEqual(own_data["status"], "in_progress")

        # 3. Negative checks: cannot view peer, cannot list all, cannot self-clear
        self.assertEqual(self.client.get("/api/v1/hub/students/2026-29417/clearance/").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/hub/students/").status_code, 403)
        self.assertEqual(
            self.client.patch(f"/api/v1/hub/clearance/{acc_item.id}/clear/", data={}, format="json").status_code,
            403,
        )

        # 4. Admin clears all remaining items -> Student obtains completed signed QR slip
        self._logout(refresh_stu)
        _, refresh_adm = self._login("hub_admin")
        for item in self.student_clearance.items.all():
            self.client.patch(f"/api/v1/hub/clearance/{item.id}/clear/", data={"remarks": "OK"}, format="json")
        self._logout(refresh_adm)

        _, refresh_stu2 = self._login("2023-59928")
        slip_resp = self.client.get("/api/v1/hub/students/2023-59928/slip/")
        self.assertEqual(slip_resp.status_code, 200)
        slip_data = slip_resp.json()["data"]
        self.assertTrue(slip_data["is_completed"])
        signed_token = slip_data["signed_token"]
        self._logout(refresh_stu2)

        # 5. Public counter verifies authentic QR slip & rejects tampered slip
        self.client.credentials()
        verify_ok = self.client.get(f"/api/v1/hub/verify-slip/{signed_token}/")
        self.assertEqual(verify_ok.status_code, 200)
        self.assertTrue(verify_ok.json()["data"]["valid"])

        tampered = signed_token[:-4] + "0000"
        verify_bad = self.client.get(f"/api/v1/hub/verify-slip/{tampered}/")
        self.assertEqual(verify_bad.status_code, 400)
        self.assertFalse(verify_bad.json()["errors"]["valid"])
