import hashlib
import hmac
import json
import os
import tempfile
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from api.audits.models import AuditLog
from api.clearance.models import StudentClearanceItem
from api.hub.clients.holiday_client import HolidayClient
from api.hub.clients.registrar_client import RegistrarApiClient
from api.hub.importers.accounting_csv_importer import AccountingCsvImporter
from api.hub.importers.library_xml_importer import LibraryXmlImporter
from api.hub.models import ImportRejectLog, ProcessedManifest
from api.hub.security.manifest_validator import ManifestValidator
from api.hub.security.masking import mask_student_id
from api.hub.security.slip_signer import SlipSigner
from api.hub.services.drop_folder_service import run_drop_folder_pipeline
from api.hub.services.hub_clearance_service import ensure_student_clearance
from api.institutes.models import Institute
from api.programs.models import Program
from api.schools.models import School
from api.students.models import Student

User = get_user_model()


class HubMasterTestSuite(TestCase):
    """
    R17: Comprehensive automated test suite (32 test cases) covering:
    - Data mapping & dirty data rejections (R9)
    - External API consumption & error recovery (R5, R6)
    - Security, RBAC (3 roles), allow-list validation, SQLi, HMAC verification,
      replay defense, signed slip tokens, ID masking, and audit logging (R11-R16)
    """

    def setUp(self):
        self.client = APIClient()
        self.school, _ = School.objects.get_or_create(
            school_name="Davao del Norte State College",
            defaults={"short_name": "DNSC", "location": "Panabo City"},
        )
        self.institute, _ = Institute.objects.get_or_create(
            institute_name="Institute of Computing",
            defaults={"acronym": "IC", "school": self.school},
        )
        self.program_it, _ = Program.objects.get_or_create(
            acronym="IT", defaults={"name": "BSIT", "institute": self.institute}
        )
        self.program_ed, _ = Program.objects.get_or_create(
            acronym="EDMATH", defaults={"name": "BSED-MATH", "institute": self.institute}
        )

        # Roles (R12)
        self.student_group, _ = Group.objects.get_or_create(name="Students")
        self.staff_group, _ = Group.objects.get_or_create(name="Office Signatory")
        self.admin_group, _ = Group.objects.get_or_create(name="Clearance Management System Admins")

        # Users for the 3 roles
        self.admin_user = User.objects.create_user(
            username="admin_test", email="admin@dnsc.edu.ph", password="TestPassword123!"
        )
        self.admin_user.groups.add(self.admin_group)

        self.staff_user = User.objects.create_user(
            username="staff_test", email="staff@dnsc.edu.ph", password="TestPassword123!"
        )
        self.staff_user.groups.add(self.staff_group)

        self.student_user = User.objects.create_user(
            username="2023-59928", email="rhea@dnsc.edu.ph", password="TestPassword123!"
        )
        self.student_user.groups.add(self.student_group)

        self.other_student_user = User.objects.create_user(
            username="2026-29417", email="mark@dnsc.edu.ph", password="TestPassword123!"
        )
        self.other_student_user.groups.add(self.student_group)

        # Seed test students in masterlist
        self.student = Student.objects.create(
            s_studentID="2023-59928",
            program=self.program_it,
            user=self.student_user,
            s_fname="Rhea",
            s_lname="Morales",
            s_lvl=4,
            s_status=Student.StudentStatus.ENROLLED,
        )
        self.other_student = Student.objects.create(
            s_studentID="2026-29417",
            program=self.program_ed,
            user=self.other_student_user,
            s_fname="Mark",
            s_lname="Navarro",
            s_lvl=1,
            s_status=Student.StudentStatus.ENROLLED,
        )
        self.student_clearance = ensure_student_clearance(self.student)
        self.other_clearance = ensure_student_clearance(self.other_student)

    def _auth_as(self, user):
        token = str(AccessToken.for_user(user))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    # =========================================================================
    # 1. DATA MAPPING & IMPORTER TESTS (R9)
    # =========================================================================

    def test_01_library_xml_valid_cleared(self):
        """Valid borrower with 0 unreturned books and 0 fines is marked CLEARED."""
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
        <borrowers exported="2026-11-20">
          <borrower card="LIB-0001">
            <name>MORALES, Rhea B.</name>
            <studentNo>2023-59928</studentNo>
            <program>BSIT</program>
            <yearLevel>4</yearLevel>
            <lastBorrowed>10/27/2026</lastBorrowed>
            <unreturnedBooks>0</unreturnedBooks>
            <unpaidFines>0.00</unpaidFines>
          </borrower>
        </borrowers>"""
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as f:
            f.write(xml_content)
            temp_path = f.name

        res = LibraryXmlImporter(temp_path).process()
        self.assertEqual(res["valid_records"], 1)
        self.assertEqual(res["rejected_records"], 0)

        item = self.student_clearance.items.get(requirement__name__iexact="Library")
        self.assertEqual(item.status, StudentClearanceItem.ItemStatus.CLEARED)
        Path(temp_path).unlink()

    def test_02_library_xml_valid_hold(self):
        """Valid borrower with unpaid fines is marked HAS_ISSUE (HOLD) with amount due."""
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
        <borrowers exported="2026-11-20">
          <borrower card="LIB-0001">
            <name>MORALES, Rhea B.</name>
            <studentNo>2023-59928</studentNo>
            <program>BSIT</program>
            <yearLevel>4</yearLevel>
            <lastBorrowed>10/27/2026</lastBorrowed>
            <unreturnedBooks>1</unreturnedBooks>
            <unpaidFines>40.50</unpaidFines>
          </borrower>
        </borrowers>"""
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as f:
            f.write(xml_content)
            temp_path = f.name

        res = LibraryXmlImporter(temp_path).process()
        self.assertEqual(res["valid_records"], 1)

        item = self.student_clearance.items.get(requirement__name__iexact="Library")
        self.assertEqual(item.status, StudentClearanceItem.ItemStatus.HAS_ISSUE)
        self.assertEqual(item.amount_due, Decimal("40.50"))
        Path(temp_path).unlink()

    def test_03_library_xml_rejects_impossible_date(self):
        """Rejects impossible date (31/09/2026) and writes to ImportRejectLog."""
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
        <borrowers exported="2026-11-20">
          <borrower card="LIB-0028">
            <name>MORALES, Rhea B.</name>
            <studentNo>2023-59928</studentNo>
            <program>BSIT</program>
            <yearLevel>4</yearLevel>
            <lastBorrowed>31/09/2026</lastBorrowed>
            <unreturnedBooks>0</unreturnedBooks>
            <unpaidFines>0.00</unpaidFines>
          </borrower>
        </borrowers>"""
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as f:
            f.write(xml_content)
            temp_path = f.name

        res = LibraryXmlImporter(temp_path).process()
        self.assertEqual(res["rejected_records"], 1)
        self.assertTrue(ImportRejectLog.objects.filter(reject_reason__icontains="date").exists())
        Path(temp_path).unlink()

    def test_04_library_xml_rejects_negative_fines(self):
        """Rejects negative fine amounts."""
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
        <borrowers exported="2026-11-20">
          <borrower card="LIB-0029">
            <name>MORALES, Rhea B.</name>
            <studentNo>2023-59928</studentNo>
            <program>BSIT</program>
            <yearLevel>4</yearLevel>
            <lastBorrowed>10/20/2026</lastBorrowed>
            <unreturnedBooks>0</unreturnedBooks>
            <unpaidFines>-5.00</unpaidFines>
          </borrower>
        </borrowers>"""
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as f:
            f.write(xml_content)
            temp_path = f.name

        res = LibraryXmlImporter(temp_path).process()
        self.assertEqual(res["rejected_records"], 1)
        self.assertTrue(ImportRejectLog.objects.filter(reject_reason__icontains="negative").exists())
        Path(temp_path).unlink()

    def test_05_library_xml_rejects_unknown_program(self):
        """Rejects unknown program code (BSHM)."""
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
        <borrowers exported="2026-11-20">
          <borrower card="LIB-0028">
            <name>MORALES, Rhea B.</name>
            <studentNo>2023-59928</studentNo>
            <program>BSHM</program>
            <yearLevel>4</yearLevel>
            <lastBorrowed>10/20/2026</lastBorrowed>
            <unreturnedBooks>0</unreturnedBooks>
            <unpaidFines>0.00</unpaidFines>
          </borrower>
        </borrowers>"""
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as f:
            f.write(xml_content)
            temp_path = f.name

        res = LibraryXmlImporter(temp_path).process()
        self.assertEqual(res["rejected_records"], 1)
        self.assertTrue(ImportRejectLog.objects.filter(reject_reason__icontains="Unknown program").exists())
        Path(temp_path).unlink()

    def test_06_library_xml_rejects_duplicate_cards(self):
        """Rejects second occurrence of duplicate borrower card."""
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
        <borrowers exported="2026-11-20">
          <borrower card="LIB-0001">
            <name>MORALES, Rhea B.</name>
            <studentNo>2023-59928</studentNo>
            <program>BSIT</program>
            <yearLevel>4</yearLevel>
            <lastBorrowed>10/20/2026</lastBorrowed>
            <unreturnedBooks>0</unreturnedBooks>
            <unpaidFines>0.00</unpaidFines>
          </borrower>
          <borrower card="LIB-0001">
            <name>MORALES, Rhea B.</name>
            <studentNo>2023-59928</studentNo>
            <program>BSIT</program>
            <yearLevel>4</yearLevel>
            <lastBorrowed>10/20/2026</lastBorrowed>
            <unreturnedBooks>0</unreturnedBooks>
            <unpaidFines>0.00</unpaidFines>
          </borrower>
        </borrowers>"""
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as f:
            f.write(xml_content)
            temp_path = f.name

        res = LibraryXmlImporter(temp_path).process()
        self.assertEqual(res["valid_records"], 1)
        self.assertEqual(res["rejected_records"], 1)
        self.assertTrue(ImportRejectLog.objects.filter(reject_reason__icontains="Duplicate borrower card").exists())
        Path(temp_path).unlink()

    def test_07_accounting_csv_valid_cleared(self):
        """Accounting CSV with 0.00 balance sets Accounting status to CLEARED."""
        csv_content = """StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate
2023-59928,"Morales, Rhea",1S 2026-2027,"9,200.00","9,200.00",0.00,2026-09-11
"""
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write(csv_content)
            temp_path = f.name

        res = AccountingCsvImporter(temp_path).process()
        self.assertEqual(res["valid_records"], 1)

        item = self.student_clearance.items.get(requirement__name__iexact="Accounting")
        self.assertEqual(item.status, StudentClearanceItem.ItemStatus.CLEARED)
        Path(temp_path).unlink()

    def test_08_accounting_csv_thousands_separator_hold(self):
        """Correctly strips thousands comma ('1,500.00') and sets HAS_ISSUE (HOLD)."""
        csv_content = """StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate
2023-59928,"Morales, Rhea",1S 2026-2027,"9,200.00","7,700.00","1,500.00",2026-10-27
"""
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write(csv_content)
            temp_path = f.name

        res = AccountingCsvImporter(temp_path).process()
        self.assertEqual(res["valid_records"], 1)

        item = self.student_clearance.items.get(requirement__name__iexact="Accounting")
        self.assertEqual(item.status, StudentClearanceItem.ItemStatus.HAS_ISSUE)
        self.assertEqual(item.amount_due, Decimal("1500.00"))
        Path(temp_path).unlink()

    def test_09_accounting_csv_rejects_ghost_student(self):
        """Rejects student number not found in Registrar masterlist (e.g. 2023-55555)."""
        csv_content = """StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate
2023-55555,"Ghost, Student",1S 2026-2027,"9,200.00",0.00,"9,200.00",
"""
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write(csv_content)
            temp_path = f.name

        res = AccountingCsvImporter(temp_path).process()
        self.assertEqual(res["rejected_records"], 1)
        self.assertTrue(ImportRejectLog.objects.filter(reject_reason__icontains="Ghost student").exists())
        Path(temp_path).unlink()

    def test_10_accounting_csv_rejects_corrupted_row(self):
        """Rejects corrupted row with non-numeric text amounts and invalid date (2026-13-01)."""
        csv_content = """StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate
2023-59928,dup row,1S 2026-2027,"9,200.00",abc,x,2026-13-01
"""
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write(csv_content)
            temp_path = f.name

        res = AccountingCsvImporter(temp_path).process()
        self.assertEqual(res["rejected_records"], 1)
        self.assertTrue(ImportRejectLog.objects.filter(reject_reason__icontains="Non-numeric").exists())
        Path(temp_path).unlink()

    # =========================================================================
    # 2. EXTERNAL APIS & CLIENT TESTS (R5, R6)
    # =========================================================================

    @patch("requests.get")
    def test_11_registrar_client_paging(self, mock_get):
        """Registrar API client pages until has_next is False."""
        mock_resp_1 = MagicMock(status_code=200)
        mock_resp_1.json.return_value = {
            "page": 1, "size": 1, "has_next": True,
            "data": [{"student_id": "2026-29417", "last_name": "Navarro", "first_name": "Mark", "program_code": "EDMATH", "year_level": 1, "status": "ENROLLED"}],
        }
        mock_resp_2 = MagicMock(status_code=200)
        mock_resp_2.json.return_value = {
            "page": 2, "size": 1, "has_next": False,
            "data": [{"student_id": "2023-25851", "last_name": "Morales", "first_name": "Paolo", "program_code": "EDMATH", "year_level": 4, "status": "ENROLLED"}],
        }
        mock_get.side_effect = [mock_resp_1, mock_resp_2]

        students = RegistrarApiClient().fetch_all_students(page_size=1)
        self.assertEqual(len(students), 2)
        self.assertEqual(students[0]["student_id"], "2026-29417")
        self.assertEqual(students[1]["student_id"], "2023-25851")

    @patch("requests.get")
    @patch("time.sleep", return_value=None)
    def test_12_registrar_client_503_retry(self, mock_sleep, mock_get):
        """Registrar API client backs off and retries on 503 with Retry-After header."""
        mock_503 = MagicMock(status_code=503, headers={"Retry-After": "2"})
        mock_200 = MagicMock(status_code=200)
        mock_200.json.return_value = {"page": 1, "size": 10, "has_next": False, "data": []}
        mock_get.side_effect = [mock_503, mock_200]

        res = RegistrarApiClient().fetch_page(1, 10)
        self.assertEqual(res["page"], 1)
        mock_sleep.assert_called_with(2)

    def test_13_holiday_deadline_skips_weekends_and_holidays(self):
        """Calculates deadline skipping Saturdays, Sundays, and public holidays."""
        client = HolidayClient()
        client.holidays = [{"date": "2026-11-26", "name": "Test Public Holiday"}]
        res = client.calculate_deadline(start_date="2026-11-25", working_days=3)
        self.assertEqual(res["deadline_date"], "2026-12-01")
        self.assertEqual(len(res["observed_holidays"]), 1)

    # =========================================================================
    # 3. SECURITY & INTEGRITY TESTS (R11, R12, R13, R14, R15, R16)
    # =========================================================================

    def test_14_manifest_valid_file_accepted(self):
        """HMAC manifest validator accepts authentic manifest and matching file."""
        key = b"test-secret-key"
        content = b"sample,csv,data\n"
        sha256_hash = hashlib.sha256(content).hexdigest()

        with tempfile.NamedTemporaryFile("wb", suffix=".csv", delete=False) as f_data:
            f_data.write(content)
            data_path = f_data.name

        manifest_data = {
            "file": Path(data_path).name,
            "source": "accounting",
            "sha256": sha256_hash,
            "record_count": 1,
            "created_at": "2026-11-20T22:00:00+08:00",
            "nonce": "test_unique_nonce_12345",
        }
        body = json.dumps(manifest_data, sort_keys=True, separators=(",", ":")).encode("utf-8")
        manifest_data["signature"] = hmac.new(key, body, hashlib.sha256).hexdigest()

        with open(f"{data_path}.manifest.json", "w", encoding="utf-8") as f_man:
            json.dump(manifest_data, f_man)

        is_valid, _ = ManifestValidator(key="test-secret-key").verify_file(data_path, record_if_valid=True)
        self.assertTrue(is_valid)
        self.assertTrue(ProcessedManifest.objects.filter(nonce="test_unique_nonce_12345").exists())

        Path(data_path).unlink()
        Path(f"{data_path}.manifest.json").unlink()

    def test_15_manifest_rejects_tampered_file(self):
        """HMAC manifest validator rejects file altered after signing (tamper test)."""
        key = b"test-secret-key"
        original_content = b"original,data,1000\n"
        tampered_content = b"tampered,data,0000\n"
        sha256_hash = hashlib.sha256(original_content).hexdigest()

        with tempfile.NamedTemporaryFile("wb", suffix=".csv", delete=False) as f_data:
            f_data.write(tampered_content)
            data_path = f_data.name

        manifest_data = {
            "file": Path(data_path).name,
            "source": "accounting",
            "sha256": sha256_hash,
            "record_count": 1,
            "nonce": "nonce_tampered_999",
        }
        body = json.dumps(manifest_data, sort_keys=True, separators=(",", ":")).encode("utf-8")
        manifest_data["signature"] = hmac.new(key, body, hashlib.sha256).hexdigest()

        with open(f"{data_path}.manifest.json", "w", encoding="utf-8") as f_man:
            json.dump(manifest_data, f_man)

        is_valid, err = ManifestValidator(key="test-secret-key").verify_file(data_path)
        self.assertFalse(is_valid)
        self.assertIn("File altered after signing", err)

        Path(data_path).unlink()
        Path(f"{data_path}.manifest.json").unlink()

    def test_16_manifest_rejects_replay_attack(self):
        """HMAC manifest validator rejects replayed manifest with already processed nonce."""
        ProcessedManifest.objects.create(
            source="library",
            filename="test.xml",
            sha256="abc",
            nonce="replayed_nonce_xyz",
            record_count=10,
        )

        with tempfile.NamedTemporaryFile("wb", suffix=".xml", delete=False) as f_data:
            f_data.write(b"<xml></xml>")
            data_path = f_data.name

        manifest_data = {
            "file": Path(data_path).name,
            "source": "library",
            "sha256": "abc",
            "record_count": 1,
            "nonce": "replayed_nonce_xyz",
            "signature": "dummy",
        }
        with open(f"{data_path}.manifest.json", "w", encoding="utf-8") as f_man:
            json.dump(manifest_data, f_man)

        is_valid, err = ManifestValidator(key="test-key").verify_file(data_path)
        self.assertFalse(is_valid)
        self.assertIn("Replay attack detected", err)

        Path(data_path).unlink()
        Path(f"{data_path}.manifest.json").unlink()

    def test_17_slip_signed_token_verification(self):
        """SlipSigner generates valid signed token and verifies authentic tokens."""
        signer = SlipSigner(secret="test-slip-secret")
        token = signer.generate_signed_token(self.student.s_studentID, str(self.student_clearance.verification_token))

        ok, payload = signer.verify_signed_token(token)
        self.assertTrue(ok)
        self.assertEqual(payload["student_id"], self.student.s_studentID)

        tampered_token = token[:-4] + "ffff"
        bad_ok, err = signer.verify_signed_token(tampered_token)
        self.assertFalse(bad_ok)
        self.assertIn("invalid or slip has been tampered", err)

    def test_18_student_id_masking(self):
        """Masks student ID in public exports."""
        self.assertEqual(mask_student_id("2023-59928"), "2023-*****")
        self.assertEqual(mask_student_id("2026-12345"), "2026-*****")

    # =========================================================================
    # 4. HUB REST API ENDPOINT TESTS (R7, R10)
    # =========================================================================

    def test_19_api_student_clearance_detail(self):
        """GET /api/v1/hub/students/{id}/clearance/ returns complete clearance structure."""
        self._auth_as(self.staff_user)
        resp = self.client.get(f"/api/v1/hub/students/{self.student.s_studentID}/clearance/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json().get("data", resp.json())
        self.assertEqual(data["student_id"], self.student.s_studentID)
        self.assertEqual(len(data["items"]), 4)

    def test_20_api_office_hold_and_clear_flow(self):
        """Office staff can place hold with remarks, then clear it."""
        self._auth_as(self.staff_user)
        item = self.student_clearance.items.first()

        hold_resp = self.client.patch(
            f"/api/v1/hub/clearance/{item.id}/hold/",
            data={"remarks": "Unreturned basketball equipment", "amount_due": "500.00"},
            format="json",
        )
        self.assertEqual(hold_resp.status_code, 200)
        hold_data = hold_resp.json().get("data", hold_resp.json())
        self.assertEqual(hold_data["overall_status"], "in_progress")

        clear_resp = self.client.patch(
            f"/api/v1/hub/clearance/{item.id}/clear/",
            data={"remarks": "Equipment returned in good condition"},
            format="json",
        )
        self.assertEqual(clear_resp.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.status, StudentClearanceItem.ItemStatus.CLEARED)
        self.assertEqual(item.cleared_by_user, self.staff_user)

    def test_21_api_report_export_csv_json_xml(self):
        """R10: Clearance report exports in CSV, JSON, and XML formats."""
        self._auth_as(self.staff_user)
        csv_resp = self.client.get("/api/v1/hub/reports/clearance/?format=csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertEqual(csv_resp["Content-Type"], "text/csv")
        self.assertIn("2023-*****", csv_resp.content.decode("utf-8"))

        json_resp = self.client.get("/api/v1/hub/reports/clearance/?format=json")
        self.assertEqual(json_resp.status_code, 200)
        json_data = json_resp.json().get("data", json_resp.json())
        self.assertIn("data", json_data)

        xml_resp = self.client.get("/api/v1/hub/reports/clearance/?format=xml")
        self.assertEqual(xml_resp.status_code, 200)
        self.assertEqual(xml_resp["Content-Type"], "application/xml")
        self.assertIn("<clearanceReport", xml_resp.content.decode("utf-8"))

    def test_22_api_public_slip_verification(self):
        """R15: Public QR verification validates signed token and returns clearance status."""
        signed_token = SlipSigner().generate_signed_token(
            self.student.s_studentID, str(self.student_clearance.verification_token)
        )
        url = f"/api/v1/hub/verify-slip/{signed_token}/"
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        data = resp.json().get("data", resp.json())
        self.assertTrue(data["valid"])
        self.assertTrue(data["signed"])
        self.assertEqual(data["clearance"]["student_id"], self.student.s_studentID)

    # =========================================================================
    # 5. RBAC, INPUT ALLOW-LIST, SQLi & AUDIT SECURITY TESTS (R11-R17)
    # =========================================================================

    def test_23_rbac_unauthenticated_rejected_401(self):
        """Protected Hub endpoints reject unauthenticated requests with 401."""
        self.client.credentials()
        self.assertEqual(self.client.get("/api/v1/hub/students/").status_code, 401)
        self.assertEqual(self.client.post("/api/v1/hub/sync/registrar/").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/hub/reports/clearance/").status_code, 401)

    def test_24_rbac_invalid_jwt_rejected_401(self):
        """Malformed or expired JWT Bearer token is rejected with 401."""
        self.client.credentials(HTTP_AUTHORIZATION="Bearer invalid.expired.token")
        resp = self.client.get(f"/api/v1/hub/students/{self.student.s_studentID}/clearance/")
        self.assertEqual(resp.status_code, 401)

    def test_25_rbac_student_cannot_access_other_student_or_staff_routes_403(self):
        """Student role gets 403 on other student records, staff sign-offs, and admin endpoints."""
        self._auth_as(self.student_user)
        item = self.student_clearance.items.first()

        self.assertEqual(self.client.get("/api/v1/hub/students/").status_code, 403)
        self.assertEqual(self.client.get(f"/api/v1/hub/students/{self.other_student.s_studentID}/clearance/").status_code, 403)
        self.assertEqual(self.client.patch(f"/api/v1/hub/clearance/{item.id}/clear/", data={}, format="json").status_code, 403)
        self.assertEqual(self.client.post("/api/v1/hub/sync/registrar/").status_code, 403)

    def test_26_rbac_student_can_access_own_clearance_and_signed_slip(self):
        """Student role can fetch own clearance and signed QR slip token, and verify it publicly."""
        self._auth_as(self.student_user)
        detail_resp = self.client.get(f"/api/v1/hub/students/{self.student.s_studentID}/clearance/")
        self.assertEqual(detail_resp.status_code, 200)

        slip_resp = self.client.get(f"/api/v1/hub/students/{self.student.s_studentID}/slip/")
        self.assertEqual(slip_resp.status_code, 200)
        slip_data = slip_resp.json().get("data", slip_resp.json())
        signed_token = slip_data["signed_token"]

        self.client.credentials()  # Public verification requires no auth
        verify_resp = self.client.get(f"/api/v1/hub/verify-slip/{signed_token}/")
        self.assertEqual(verify_resp.status_code, 200)
        self.assertTrue(verify_resp.json().get("data", verify_resp.json())["valid"])

    def test_27_rbac_staff_cannot_call_admin_only_endpoints_403(self):
        """Staff role gets 403 on admin-only Registrar sync and drop-folder triggers."""
        self._auth_as(self.staff_user)
        self.assertEqual(self.client.post("/api/v1/hub/sync/registrar/").status_code, 403)
        self.assertEqual(self.client.post("/api/v1/hub/drop-folder/process/").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/hub/reports/hold-summary/").status_code, 200)

    def test_28_allowlist_input_validation_rejects_bad_params_400(self):
        """R11: Allow-list validation rejects invalid query params and negative/blank bodies with 400."""
        self._auth_as(self.staff_user)
        item = self.student_clearance.items.first()

        self.assertEqual(self.client.get("/api/v1/hub/students/?status=hacked").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/hub/reports/clearance/?format=pdf").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/hub/reports/reject-log/?source=unknown").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/hub/deadline/?days=abc").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/hub/deadline/?start_date=2026-99-99").status_code, 400)
        self.assertEqual(
            self.client.patch(
                f"/api/v1/hub/clearance/{item.id}/hold/",
                data={"remarks": "   ", "amount_due": "-10.00"},
                format="json",
            ).status_code,
            400,
        )

    def test_29_sql_injection_payload_safely_handled(self):
        """R13: Parameterized ORM queries neutralize SQL injection payloads in search."""
        self._auth_as(self.staff_user)
        sqli_payload = "' OR '1'='1'; DROP TABLE students; --"
        resp = self.client.get("/api/v1/hub/students/", {"search": sqli_payload})
        self.assertEqual(resp.status_code, 200)
        data = resp.json().get("data", resp.json())
        self.assertEqual(data["count"], 0)
        self.assertEqual(Student.objects.count(), 2)

    def test_30_audit_log_records_sign_off_and_hold(self):
        """R16: AuditLog captures who, what, and when on every hold and sign-off."""
        self._auth_as(self.staff_user)
        item = self.student_clearance.items.first()

        self.client.patch(
            f"/api/v1/hub/clearance/{item.id}/hold/",
            data={"remarks": "Missing org fee", "amount_due": "100.00"},
            format="json",
        )
        self.client.patch(
            f"/api/v1/hub/clearance/{item.id}/clear/",
            data={"remarks": "Settled"},
            format="json",
        )

        logs_resp = self.client.get("/api/v1/hub/audit-logs/")
        self.assertEqual(logs_resp.status_code, 200)
        results = logs_resp.json().get("data", logs_resp.json())["results"]
        self.assertGreaterEqual(len(results), 2)
        actions = {entry["action"] for entry in results}
        self.assertIn(AuditLog.Action.REJECT, actions)
        self.assertIn(AuditLog.Action.APPROVE, actions)
        self.assertTrue(all(entry["actor_id"] == self.staff_user.id for entry in results[:2]))

    def test_31_starter_kit_tampered_file_rejected(self):
        """R14: Real starter kit tamper_tests CSV is rejected before parsing."""
        tampered_csv = settings.BASE_DIR / "IT312_Final_Project_Starter_Kit" / "tamper_tests" / "accounting_balances_2026-11-20.csv"
        if tampered_csv.exists():
            is_valid, err = ManifestValidator(key="it312-starter-demo-key-change-me").verify_file(str(tampered_csv))
            self.assertFalse(is_valid)
            self.assertIn("File altered after signing", err)

    def test_32_drop_folder_pipeline_archives_and_logs(self):
        """R1: Automation pipeline verifies manifest, imports CSV, writes log, and moves files to archive/."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            drop_dir = tmp / "drop"
            archive_dir = tmp / "archive"
            logs_dir = tmp / "logs"
            drop_dir.mkdir()

            csv_path = drop_dir / "accounting_test.csv"
            csv_bytes = (
                b'StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate\n'
                b'2023-59928,"Morales, Rhea",1S 2026-2027,"9,200.00","9,200.00",0.00,2026-09-11\n'
            )
            csv_path.write_bytes(csv_bytes)

            manifest_data = {
                "file": csv_path.name,
                "source": "accounting",
                "sha256": hashlib.sha256(csv_bytes).hexdigest(),
                "record_count": 1,
                "nonce": "pipeline_nonce_test_001",
            }
            key = (os.getenv("HMAC_SECRET_KEY") or "it312-starter-demo-key-change-me").encode("utf-8")
            body = json.dumps(manifest_data, sort_keys=True, separators=(",", ":")).encode("utf-8")
            manifest_data["signature"] = hmac.new(key, body, hashlib.sha256).hexdigest()
            (drop_dir / f"{csv_path.name}.manifest.json").write_text(json.dumps(manifest_data), encoding="utf-8")

            res = run_drop_folder_pipeline(drop_dir=drop_dir, archive_dir=archive_dir, logs_dir=logs_dir)
            self.assertEqual(len(res["processed_files"]), 1)
            self.assertEqual(res["processed_files"][0]["valid_records"], 1)
            self.assertFalse(csv_path.exists())
            self.assertTrue(any(archive_dir.iterdir()))
            self.assertTrue(Path(res["log_file"]).exists())

    def test_33_drop_folder_upload_valid_and_replay_rejected(self):
        """Admin upload endpoint ingests valid signed CSV, then blocks replay of same manifest."""
        self._auth_as(self.admin_user)
        csv_bytes = (
            b'StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate\n'
            b'2023-59928,"Morales, Rhea",1S 2026-2027,"9,200.00","9,200.00",0.00,2026-09-11\n'
        )
        manifest_data = {
            "file": "upload_test.csv",
            "source": "accounting",
            "sha256": hashlib.sha256(csv_bytes).hexdigest(),
            "record_count": 1,
            "nonce": "upload_nonce_valid_001",
        }
        key = (os.getenv("HMAC_SECRET_KEY") or "it312-starter-demo-key-change-me").encode("utf-8")
        body = json.dumps(manifest_data, sort_keys=True, separators=(",", ":")).encode("utf-8")
        manifest_data["signature"] = hmac.new(key, body, hashlib.sha256).hexdigest()
        manifest_bytes = json.dumps(manifest_data).encode("utf-8")

        resp = self.client.post(
            "/api/v1/hub/drop-folder/upload/",
            data={
                "data_file": SimpleUploadedFile("upload_test.csv", csv_bytes, content_type="text/csv"),
                "manifest_file": SimpleUploadedFile("upload_test.csv.manifest.json", manifest_bytes, content_type="application/json"),
            },
            format="multipart",
        )
        self.assertEqual(resp.status_code, 200)
        res_data = resp.json().get("data", resp.json())
        self.assertEqual(res_data["result"]["valid_records"], 1)

        # Replay same file + manifest -> rejected 400
        replay_resp = self.client.post(
            "/api/v1/hub/drop-folder/upload/",
            data={
                "data_file": SimpleUploadedFile("upload_test.csv", csv_bytes, content_type="text/csv"),
                "manifest_file": SimpleUploadedFile("upload_test.csv.manifest.json", manifest_bytes, content_type="application/json"),
            },
            format="multipart",
        )
        self.assertEqual(replay_resp.status_code, 400)
        self.assertIn("Replay attack detected", str(replay_resp.json()))

    def test_34_drop_folder_upload_tampered_file_rejected(self):
        """Admin upload endpoint rejects tampered CSV before parsing."""
        self._auth_as(self.admin_user)
        original_bytes = b'StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate\n2023-59928,"Morales, Rhea",1S,"9,200","7,700","1,500.00",2026-10-27\n'
        tampered_bytes = b'StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate\n2023-59928,"Morales, Rhea",1S,"9,200","9,200",0.00,2026-10-27\n'

        manifest_data = {
            "file": "tampered_upload.csv",
            "source": "accounting",
            "sha256": hashlib.sha256(original_bytes).hexdigest(),
            "record_count": 1,
            "nonce": "upload_nonce_tamper_002",
        }
        key = (os.getenv("HMAC_SECRET_KEY") or "it312-starter-demo-key-change-me").encode("utf-8")
        body = json.dumps(manifest_data, sort_keys=True, separators=(",", ":")).encode("utf-8")
        manifest_data["signature"] = hmac.new(key, body, hashlib.sha256).hexdigest()

        resp = self.client.post(
            "/api/v1/hub/drop-folder/upload/",
            data={
                "data_file": SimpleUploadedFile("tampered_upload.csv", tampered_bytes, content_type="text/csv"),
                "manifest_file": SimpleUploadedFile("tampered_upload.csv.manifest.json", json.dumps(manifest_data).encode("utf-8"), content_type="application/json"),
            },
            format="multipart",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("File altered after signing", str(resp.json()))

    def test_35_drop_folder_upload_rbac_and_file_allowlist(self):
        """Non-admins get 403; disallowed file extensions (.txt) get 400."""
        self._auth_as(self.staff_user)
        forbidden = self.client.post(
            "/api/v1/hub/drop-folder/upload/",
            data={
                "data_file": SimpleUploadedFile("test.csv", b"a,b\n", content_type="text/csv"),
                "manifest_file": SimpleUploadedFile("test.csv.manifest.json", b"{}", content_type="application/json"),
            },
            format="multipart",
        )
        self.assertEqual(forbidden.status_code, 403)

        self._auth_as(self.admin_user)
        bad_ext = self.client.post(
            "/api/v1/hub/drop-folder/upload/",
            data={
                "data_file": SimpleUploadedFile("malware.txt", b"hello", content_type="text/plain"),
                "manifest_file": SimpleUploadedFile("test.json", b"{}", content_type="application/json"),
            },
            format="multipart",
        )
        self.assertEqual(bad_ext.status_code, 400)

    def test_36_public_slip_rejects_unsigned_uuid(self):
        """R15: Public verification rejects raw unsigned UUID tokens with 400."""
        url = f"/api/v1/hub/verify-slip/{self.student_clearance.verification_token}/"
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Unsigned slip token rejected", str(resp.json()))

    def test_37_manifest_validator_fails_closed_when_deployed_without_key(self):
        """R13 & R14: Deployed environment refuses missing HMAC_SECRET_KEY."""
        from django.core.exceptions import ImproperlyConfigured
        from django.test import override_settings
        import os

        with override_settings(IS_DEPLOYED=True), patch.dict(os.environ, {"HMAC_SECRET_KEY": ""}, clear=False):
            with self.assertRaises(ImproperlyConfigured):
                ManifestValidator()

    def test_38_sign_manifest_roundtrip_with_custom_key(self):
        """R14: sign_manifest_file creates a valid manifest verified only by the matching key."""
        from api.hub.security.manifest_validator import sign_manifest_file

        with tempfile.NamedTemporaryFile("wb", suffix=".csv", delete=False) as f:
            f.write(b'StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate\n2023-59928,"Morales, Rhea",1S,"9,200","9,200",0.00,2026-09-11\n')
            csv_path = Path(f.name)

        manifest_path = sign_manifest_file(csv_path, source="accounting", record_count=1, key="team-custom-env-key")
        ok, _ = ManifestValidator(key="team-custom-env-key").verify_file(str(csv_path))
        self.assertTrue(ok)

        wrong_ok, err = ManifestValidator(key="wrong-key").verify_file(str(csv_path))
        self.assertFalse(wrong_ok)
        self.assertIn("signature invalid", err)

        csv_path.unlink()
        manifest_path.unlink()
