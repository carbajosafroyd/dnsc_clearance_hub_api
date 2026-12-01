import os
import secrets
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand
from api.students.models import Student
from api.programs.models import Program
from api.institutes.models import Institute
from api.schools.models import School
from api.hub.permissions import OFFICE_GROUP_MAP
from api.hub.services.hub_clearance_service import ensure_student_clearance, get_or_create_active_clearance_type

User = get_user_model()


class Command(BaseCommand):
    help = "Seeds the IT312 Hub roles (student, general & office-specific staff, admin) and local demo accounts."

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

        get_or_create_active_clearance_type()
        school = School.objects.get(school_name="Davao del Norte State College")
        institute = Institute.objects.get(institute_name="Institute of Computing")
        program_it, _ = Program.objects.get_or_create(
            acronym="IT",
            defaults={"name": "Bachelor of Science in Information Technology", "institute": institute},
        )
        program_ed, _ = Program.objects.get_or_create(
            acronym="EDMATH",
            defaults={"name": "Bachelor of Secondary Education major in Mathematics", "institute": institute},
        )

        # Core 3 roles + Office-specific staff groups
        student_group, _ = Group.objects.get_or_create(name="Students")
        staff_group, _ = Group.objects.get_or_create(name="Office Signatory")
        admin_group, _ = Group.objects.get_or_create(name="Clearance Management System Admins")

        office_groups = {
            group_name: Group.objects.get_or_create(name=group_name)[0]
            for group_name in OFFICE_GROUP_MAP
        }

        def upsert_user(username, email, first_name, last_name, group, is_staff=False):
            user, _ = User.objects.get_or_create(
                username=username,
                defaults={
                    "email": email,
                    "first_name": first_name,
                    "last_name": last_name,
                    "institute": institute,
                    "school": school,
                    "is_staff": is_staff,
                },
            )
            user.set_password(password)
            user.is_staff = is_staff
            user.save()
            user.groups.set([group])
            return user

        # 1. Admin account
        upsert_user("hub_admin", "hub_admin@dnsc.edu.ph", "Registrar", "Admin", admin_group, is_staff=True)

        # 2. General signatory + 4 Office-specific staff accounts
        upsert_user("hub_staff", "hub_staff@dnsc.edu.ph", "Office", "Signatory", staff_group, is_staff=True)
        office_accounts = [
            ("staff_library", "library.staff@dnsc.edu.ph", "Library", "Staff", "Library Staff"),
            ("staff_accounting", "accounting.staff@dnsc.edu.ph", "Accounting", "Staff", "Accounting Staff"),
            ("staff_sa", "sa.staff@dnsc.edu.ph", "Student Affairs", "Staff", "Student Affairs Staff"),
            ("staff_registrar", "registrar.staff@dnsc.edu.ph", "Registrar", "Staff", "Registrar Staff"),
        ]
        for uname, mail, fname, lname, grp_name in office_accounts:
            upsert_user(uname, mail, fname, lname, office_groups[grp_name], is_staff=True)

        # 3. Demo student accounts
        demo_students = [
            ("2023-59928", "rhea.morales@dnsc.edu.ph", "Rhea", "Morales", "B", 4, program_it),
            ("2026-29417", "mark.navarro@dnsc.edu.ph", "Mark", "Navarro", "D", 1, program_ed),
        ]
        for sid, mail, fname, lname, mname, lvl, prog in demo_students:
            s_user = upsert_user(sid, mail, fname, lname, student_group, is_staff=False)
            student_obj, _ = Student.objects.get_or_create(
                s_studentID=sid,
                defaults={
                    "program": prog,
                    "s_fname": fname,
                    "s_lname": lname,
                    "s_mname": mname,
                    "s_lvl": lvl,
                    "s_status": Student.StudentStatus.ENROLLED,
                },
            )
            student_obj.user = s_user
            student_obj.save()
            ensure_student_clearance(student_obj)

        self.stdout.write(self.style.SUCCESS("Seeded IT312 Hub roles and demo accounts:"))
        self.stdout.write("  * Admin:            hub_admin")
        self.stdout.write("  * General Staff:    hub_staff")
        self.stdout.write("  * Office Staff:     staff_library, staff_accounting, staff_sa, staff_registrar")
        self.stdout.write("  * Students:         2023-59928, 2026-29417")
        if generated:
            self.stdout.write(f"  * Generated local dev password: {password}")
        else:
            self.stdout.write("  * Password set from --password / HUB_DEMO_PASSWORD")
