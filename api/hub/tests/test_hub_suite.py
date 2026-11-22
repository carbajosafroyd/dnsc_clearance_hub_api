import json
import tempfile
from decimal import Decimal
from datetime import date
from pathlib import Path
from unittest.mock import patch, MagicMock

from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from api.students.models import Student
from api.programs.models import Program
from api.institutes.models import Institute
from api.clearance.models import ClearanceType, ClearanceRequirement, StudentClearance, StudentClearanceItem
from api.hub.models import ProcessedManifest, ImportRejectLog, ClearanceDeadline
from api.hub.clients.registrar_client import RegistrarApiClient
from api.hub.clients.holiday_client import HolidayClient
from api.hub.security.manifest_validator import ManifestValidator
from api.hub.security.slip_signer import SlipSigner
from api.hub.security.masking import mask_student_id
from api.hub.importers.library_xml_importer import LibraryXmlImporter
from api.hub.importers.accounting_csv_importer import AccountingCsvImporter
from api.hub.services.hub_clearance_service import get_or_create_active_clearance_type, ensure_student_clearance, update_office_clearance


class HubMasterTestSuite(TestCase):
    """
    R17: Comprehensive automated test suite containing 22+ test cases covering:
    - Data mapping & dirty data rejections (M4)
    - External API consumption & error recovery (M3)
    - Security, HMAC verification, replay defense, token signing, ID masking (M4)
    """

    def setUp(self):
        self.client = APIClient()
        from api.schools.models import School
        self.school, _ = School.objects.get_or_create(
            school_name="Davao del Norte State College",
            defaults={"short_name": "DNSC", "location": "Panabo City"}
        )
        self.institute, _ = Institute.objects.get_or_create(
            institute_name="Institute of Computing",
            defaults={"acronym": "IC", "school": self.school}
        )
        self.program_it, _ = Program.objects.get_or_create(acronym="IT", defaults={"name": "BSIT", "institute": self.institute})
        self.program_ed, _ = Program.objects.get_or_create(acronym="EDMATH", defaults={"name": "BSED-MATH", "institute": self.institute})
        
        # Seed test student in masterlist
        self.student = Student.objects.create(
            s_studentID="2023-59928",
            program=self.program_it,
            s_fname="Rhea",
            s_lname="Morales",
            s_lvl=4,
            s_status=Student.StudentStatus.ENROLLED,
        )
        self.student_clearance = ensure_student_clearance(self.student)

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

        importer = LibraryXmlImporter(temp_path)
        res = importer.process()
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

        importer = LibraryXmlImporter(temp_path)
        res = importer.process()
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

        importer = LibraryXmlImporter(temp_path)
        res = importer.process()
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

        importer = LibraryXmlImporter(temp_path)
        res = importer.process()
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

        importer = LibraryXmlImporter(temp_path)
        res = importer.process()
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

        importer = LibraryXmlImporter(temp_path)
        res = importer.process()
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

        importer = AccountingCsvImporter(temp_path)
        res = importer.process()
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

        importer = AccountingCsvImporter(temp_path)
        res = importer.process()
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

        importer = AccountingCsvImporter(temp_path)
        res = importer.process()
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

        importer = AccountingCsvImporter(temp_path)
        res = importer.process()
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
            "data": [{"student_id": "2026-29417", "last_name": "Navarro", "first_name": "Mark", "program_code": "EDMATH", "year_level": 1, "status": "ENROLLED"}]
        }
        mock_resp_2 = MagicMock(status_code=200)
        mock_resp_2.json.return_value = {
            "page": 2, "size": 1, "has_next": False,
            "data": [{"student_id": "2023-25851", "last_name": "Morales", "first_name": "Paolo", "program_code": "EDMATH", "year_level": 4, "status": "ENROLLED"}]
        }
        mock_get.side_effect = [mock_resp_1, mock_resp_2]

        client = RegistrarApiClient()
        students = client.fetch_all_students(page_size=1)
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

        client = RegistrarApiClient()
        res = client.fetch_page(1, 10)
        self.assertEqual(res["page"], 1)
        mock_sleep.assert_called_with(2)

    def test_13_holiday_deadline_skips_weekends_and_holidays(self):
        """Calculates deadline skipping Saturdays, Sundays, and public holidays."""
        client = HolidayClient()
        client.holidays = [
            {"date": "2026-11-26", "name": "Test Public Holiday"},
        ]
        # Start on Wednesday 2026-11-25.
        # Day 1: Thu 2026-11-26 (Holiday! Skipped)
        # Day 2: Fri 2026-11-27 (Counted = 1)
        # Sat 28, Sun 29 (Weekend! Skipped)
        # Day 3: Mon 2026-11-30 (Counted = 2)
        # Day 4: Tue 2026-12-01 (Counted = 3)
        res = client.calculate_deadline(start_date="2026-11-25", working_days=3)
        self.assertEqual(res["deadline_date"], "2026-12-01")
        self.assertEqual(len(res["observed_holidays"]), 1)

    # =========================================================================
    # 3. SECURITY & INTEGRITY TESTS (R11, R13, R14, R15, R16)
    # =========================================================================

    def test_14_manifest_valid_file_accepted(self):
        """HMAC manifest validator accepts authentic manifest and matching file."""
        import hmac
        import hashlib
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

        validator = ManifestValidator(key="test-secret-key")
        is_valid, _ = validator.verify_file(data_path, record_if_valid=True)
        self.assertTrue(is_valid)
        self.assertTrue(ProcessedManifest.objects.filter(nonce="test_unique_nonce_12345").exists())

        Path(data_path).unlink()
        Path(f"{data_path}.manifest.json").unlink()

    def test_15_manifest_rejects_tampered_file(self):
        """HMAC manifest validator rejects file altered after signing (tamper test)."""
        import hmac
        import hashlib
        key = b"test-secret-key"
        original_content = b"original,data,1000\n"
        tampered_content = b"tampered,data,0000\n"
        sha256_hash = hashlib.sha256(original_content).hexdigest()

        with tempfile.NamedTemporaryFile("wb", suffix=".csv", delete=False) as f_data:
            f_data.write(tampered_content)  # Written with tampered content!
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

        validator = ManifestValidator(key="test-secret-key")
        is_valid, err = validator.verify_file(data_path)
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
            "nonce": "replayed_nonce_xyz",  # Already exists!
            "signature": "dummy",
        }
        with open(f"{data_path}.manifest.json", "w", encoding="utf-8") as f_man:
            json.dump(manifest_data, f_man)

        validator = ManifestValidator(key="test-key")
        is_valid, err = validator.verify_file(data_path)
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

        # Alter token signature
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
        resp = self.client.get(f"/api/v1/hub/students/{self.student.s_studentID}/clearance/")
        self.assertEqual(resp.status_code, 200)
        data = resp.json().get("data", resp.json())
        self.assertEqual(data["student_id"], self.student.s_studentID)
        self.assertEqual(len(data["items"]), 4)

    def test_20_api_office_hold_and_clear_flow(self):
        """Office staff can place hold with remarks, then clear it."""
        item = self.student_clearance.items.first()
        
        # 1. Place Hold
        hold_resp = self.client.patch(
            f"/api/v1/hub/clearance/{item.id}/hold/",
            data={"remarks": "Unreturned basketball equipment", "amount_due": "500.00"},
            format="json"
        )
        self.assertEqual(hold_resp.status_code, 200)
        hold_data = hold_resp.json().get("data", hold_resp.json())
        self.assertEqual(hold_data["overall_status"], "in_progress")

        # 2. Clear Hold
        clear_resp = self.client.patch(
            f"/api/v1/hub/clearance/{item.id}/clear/",
            data={"remarks": "Equipment returned in good condition"},
            format="json"
        )
        self.assertEqual(clear_resp.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.status, StudentClearanceItem.ItemStatus.CLEARED)

    def test_21_api_report_export_csv_json_xml(self):
        """R10: Clearance report exports in CSV, JSON, and XML formats."""
        # CSV
        csv_resp = self.client.get("/api/v1/hub/reports/clearance/?format=csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertEqual(csv_resp["Content-Type"], "text/csv")
        self.assertIn("2023-*****", csv_resp.content.decode("utf-8"))

        # JSON
        json_resp = self.client.get("/api/v1/hub/reports/clearance/?format=json")
        self.assertEqual(json_resp.status_code, 200)
        json_data = json_resp.json().get("data", json_resp.json())
        self.assertIn("data", json_data)

        # XML
        xml_resp = self.client.get("/api/v1/hub/reports/clearance/?format=xml")
        self.assertEqual(xml_resp.status_code, 200)
        self.assertEqual(xml_resp["Content-Type"], "application/xml")
        self.assertIn("<clearanceReport", xml_resp.content.decode("utf-8"))

    def test_22_api_public_slip_verification(self):
        """R15: Public QR verification returns authenticated clearance status."""
        url = f"/api/v1/hub/verify-slip/{self.student_clearance.verification_token}/"
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        data = resp.json().get("data", resp.json())
        self.assertTrue(data["valid"])
        self.assertEqual(data["clearance"]["student_id"], self.student.s_studentID)
