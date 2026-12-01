import os
import secrets
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand
from api.students.models import Student
from api.programs.models import Program
from api.institutes.models import Institute
from api.schools.models import School
from api.hub.services.hub_clearance_service import ensure_student_clearance, get_or_create_active_clearance_type

User = get_user_model()


class Command(BaseCommand):
    help = "Seeds the 3 IT312 Hub roles (student, staff, admin) and local demo accounts."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            type=str,
            default=None,
            help="Optional password for local demo accounts (defaults to HUB_DEMO_PASSWORD env var or generated random).",
        )

    def handle(self, *args, **options):
        password = options["password"] or os.getenv("HUB_DEMO_PASSWORD")
        generated = False
        if not password:
            password = secrets.token_urlsafe(10)
            generated = True

        # Ensure academic hierarchy & clearance template exist
        get_or_create_active_clearance_type()
        school = School.objects.get(school_name="Davao del Norte State College")
        institute = Institute.objects.get(institute_name="Institute of Computing")
        program, _ = Program.objects.get_or_create(
            acronym="IT",
            defaults={"name": "Bachelor of Science in Information Technology", "institute": institute},
        )

        # Ensure the 3 IT312 groups exist
        student_group, _ = Group.objects.get_or_create(name="Students")
        staff_group, _ = Group.objects.get_or_create(name="Office Signatory")
        admin_group, _ = Group.objects.get_or_create(name="Clearance Management System Admins")

        # 1. Admin account
        admin_user, _ = User.objects.get_or_create(
            username="hub_admin",
            defaults={
                "email": "hub_admin@dnsc.edu.ph",
                "first_name": "Registrar",
                "last_name": "Admin",
                "institute": institute,
                "school": school,
                "is_staff": True,
            },
        )
        admin_user.set_password(password)
        admin_user.is_staff = True
        admin_user.save()
        admin_user.groups.add(admin_group)

        # 2. Staff account
        staff_user, _ = User.objects.get_or_create(
            username="hub_staff",
            defaults={
                "email": "hub_staff@dnsc.edu.ph",
                "first_name": "Office",
                "last_name": "Signatory",
                "institute": institute,
                "school": school,
                "is_staff": True,
            },
        )
        staff_user.set_password(password)
        staff_user.is_staff = True
        staff_user.save()
        staff_user.groups.add(staff_group)

        # 3. Student account linked to 2023-59928 (Morales, Rhea)
        student_user, _ = User.objects.get_or_create(
            username="2023-59928",
            defaults={
                "email": "rhea.morales@dnsc.edu.ph",
                "first_name": "Rhea",
                "last_name": "Morales",
                "institute": institute,
                "school": school,
            },
        )
        student_user.set_password(password)
        student_user.save()
        student_user.groups.add(student_group)

        student_obj, _ = Student.objects.get_or_create(
            s_studentID="2023-59928",
            defaults={
                "program": program,
                "s_fname": "Rhea",
                "s_lname": "Morales",
                "s_mname": "B",
                "s_lvl": 4,
                "s_status": Student.StudentStatus.ENROLLED,
            },
        )
        student_obj.user = student_user
        student_obj.save()
        ensure_student_clearance(student_obj)

        self.stdout.write(self.style.SUCCESS("Seeded IT312 Hub roles and demo accounts:"))
        self.stdout.write("  * Admin:   hub_admin")
        self.stdout.write("  * Staff:   hub_staff")
        self.stdout.write("  * Student: 2023-59928")
        if generated:
            self.stdout.write(f"  * Generated local dev password: {password}")
        else:
            self.stdout.write("  * Password set from --password / HUB_DEMO_PASSWORD")
