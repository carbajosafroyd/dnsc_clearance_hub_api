from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from rest_framework.test import APIClient

from api.audits.models import AuditLog
from api.hub.clients.registrar_client import RegistrarApiClient
from api.hub.services.hub_clearance_service import get_or_create_active_clearance_type
from api.institutes.models import Institute
from api.programs.models import Program
from api.schools.models import School
from api.students.models import Student

User = get_user_model()


class StudentAccountProvisioningTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.password = "ProvTestPass!2026"

        get_or_create_active_clearance_type()
        self.school, _ = School.objects.get_or_create(
            school_name="Davao del Norte State College",
            defaults={"short_name": "DNSC", "location": "Panabo City"},
        )
        self.institute, _ = Institute.objects.get_or_create(
            institute_name="Institute of Computing",
            defaults={"acronym": "IC", "school": self.school},
        )
        self.program_it, _ = Program.objects.get_or_create(
            acronym="BSIT",
            defaults={"name": "Bachelor of Science in Information Technology", "institute": self.institute},
        )

        self.admin_group, _ = Group.objects.get_or_create(name="Clearance Management System Admins")
        self.staff_group, _ = Group.objects.get_or_create(name="Office Signatory")
        self.student_group, _ = Group.objects.get_or_create(name="Students")

        self.admin_user = User.objects.create_user(
            username="prov_admin",
            email="prov_admin@dnsc.edu.ph",
            password=self.password,
            school=self.school,
            institute=self.institute,
            is_staff=True,
        )
        self.admin_user.groups.set([self.admin_group])

        self.staff_user = User.objects.create_user(
            username="prov_staff",
            email="prov_staff@dnsc.edu.ph",
            password=self.password,
            school=self.school,
            institute=self.institute,
            is_staff=True,
        )
        self.staff_user.groups.set([self.staff_group])

    @patch("api.hub.clients.registrar_client.requests.get")
    def test_sync_provisions_student_login_accounts_idempotently(self, mock_get):
        existing_user = User.objects.create_user(
            username="2023-59928",
            email="rhea.existing@dnsc.edu.ph",
            password="KeepExistingPassword1!",
            school=self.school,
            institute=self.institute,
        )
        existing_user.groups.set([self.student_group])
        Student.objects.create(
            s_studentID="2023-59928",
            program=self.program_it,
            user=existing_user,
            s_fname="Rhea",
            s_lname="Morales",
            s_lvl=4,
            s_status=Student.StudentStatus.ENROLLED,
        )

        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {
            "page": 1,
            "size": 20,
            "has_next": False,
            "data": [
                {
                    "student_id": "2023-59928",
                    "last_name": "Morales",
                    "first_name": "Rhea",
                    "middle_initial": "B",
                    "program_code": "BSIT",
                    "program_name": "BSIT",
                    "year_level": 4,
                    "status": "ENROLLED",
                },
                {
                    "student_id": "2025-81367",
                    "last_name": "Santos",
                    "first_name": "Leo",
                    "middle_initial": "C",
                    "program_code": "BSIT",
                    "program_name": "BSIT",
                    "year_level": 2,
                    "status": "LOA",
                },
            ],
        }
        mock_get.return_value = mock_resp

        res = RegistrarApiClient().sync_masterlist()
        self.assertEqual(res["synced_count"], 2)
        self.assertEqual(res["provisioned_accounts"], 1)

        existing_user.refresh_from_db()
        self.assertTrue(existing_user.check_password("KeepExistingPassword1!"))

        new_student = Student.objects.get(s_studentID="2025-81367")
        self.assertIsNotNone(new_student.user)
        self.assertEqual(new_student.user.username, "2025-81367")
        self.assertTrue(new_student.user.groups.filter(name="Students").exists())

    def test_provision_accounts_endpoint_and_rbac(self):
        unlinked = Student.objects.create(
            s_studentID="2024-77771",
            program=self.program_it,
            s_fname="Mia",
            s_lname="Cruz",
            s_lvl=3,
            s_status=Student.StudentStatus.ENROLLED,
        )

        # Staff forbidden
        self.client.force_authenticate(user=self.staff_user)
        resp_forbidden = self.client.post("/api/v1/hub/students/provision-accounts/", {}, format="json")
        self.assertEqual(resp_forbidden.status_code, 403)

        # Admin provisions unlinked students
        self.client.force_authenticate(user=self.admin_user)
        resp_ok = self.client.post(
            "/api/v1/hub/students/provision-accounts/",
            {"password": "SyncedPass!2026"},
            format="json",
        )
        self.assertEqual(resp_ok.status_code, 200)
        payload = resp_ok.json().get("data", resp_ok.json())
        self.assertEqual(payload["data"]["created_count"], 1)

        unlinked.refresh_from_db()
        self.assertIsNotNone(unlinked.user)
        self.assertTrue(unlinked.user.check_password("SyncedPass!2026"))

    def test_manual_student_create_endpoint_and_login(self):
        self.client.force_authenticate(user=self.admin_user)

        # Invalid student_id format rejected (R11)
        bad_resp = self.client.post(
            "/api/v1/hub/students/create/",
            {
                "student_id": "BAD-ID",
                "first_name": "Test",
                "last_name": "User",
                "program_code": "BSIT",
                "year_level": 1,
                "password": "ManualPass!2026",
            },
            format="json",
        )
        self.assertEqual(bad_resp.status_code, 400)

        # Valid manual student + account creation
        create_resp = self.client.post(
            "/api/v1/hub/students/create/",
            {
                "student_id": "2026-90001",
                "first_name": "Elena",
                "last_name": "Reyes",
                "middle_initial": "M",
                "program_code": "BSIT",
                "year_level": 1,
                "status": "enrolled",
                "email": "elena.reyes@dnsc.edu.ph",
                "password": "ManualPass!2026",
            },
            format="json",
        )
        self.assertEqual(create_resp.status_code, 201)
        body = create_resp.json().get("data", create_resp.json())
        self.assertEqual(body["username"], "2026-90001")
        self.assertEqual(body["clearance"]["student_id"], "2026-90001")
        self.assertTrue(AuditLog.objects.filter(entity_type="Student", action=AuditLog.Action.CREATE).exists())

        # Duplicate student_id rejected
        dup_resp = self.client.post(
            "/api/v1/hub/students/create/",
            {
                "student_id": "2026-90001",
                "first_name": "Elena",
                "last_name": "Reyes",
                "program_code": "BSIT",
                "year_level": 1,
                "password": "ManualPass!2026",
            },
            format="json",
        )
        self.assertEqual(dup_resp.status_code, 400)

        # New student can log in via /api/v1/login/ and access own clearance
        self.client.force_authenticate(user=None)
        login_resp = self.client.post(
            "/api/v1/login/",
            {"username": "2026-90001", "password": "ManualPass!2026"},
            format="json",
        )
        self.assertEqual(login_resp.status_code, 200)
        token = login_resp.json().get("access") or login_resp.json().get("data", {}).get("access")
        self.assertTrue(token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        own_resp = self.client.get("/api/v1/hub/students/2026-90001/clearance/")
        self.assertEqual(own_resp.status_code, 200)
        own_data = own_resp.json().get("data", own_resp.json())
        self.assertEqual(own_data["student_id"], "2026-90001")
