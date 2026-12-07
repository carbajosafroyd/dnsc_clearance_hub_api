import os
import secrets
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction

from api.audits.models import AuditLog
from api.audits.services import AuditLogService
from api.hub.services.hub_clearance_service import ensure_student_clearance, resolve_actor_type
from api.institutes.models import Institute
from api.programs.models import Program
from api.schools.models import School
from api.students.models import Student

User = get_user_model()


def get_or_create_default_institute():
    """Returns the default DNSC School and Institute of Computing."""
    school, _ = School.objects.get_or_create(
        school_name="Davao del Norte State College",
        defaults={"short_name": "DNSC", "location": "Panabo City"},
    )
    institute, _ = Institute.objects.get_or_create(
        institute_name="Institute of Computing",
        defaults={"acronym": "IC", "school": school},
    )
    return school, institute


def _resolve_unique_email(student_id: str, preferred_email: str | None = None) -> str:
    base_email = (preferred_email or f"{student_id.lower()}@student.dnsc.edu.ph").strip().lower()
    if not User.objects.filter(email__iexact=base_email).exists():
        return base_email
    local_part, _, domain = base_email.partition("@")
    suffix = 1
    while True:
        candidate = f"{local_part}+{suffix}@{domain or 'student.dnsc.edu.ph'}"
        if not User.objects.filter(email__iexact=candidate).exists():
            return candidate
        suffix += 1


def ensure_student_user_account(
    student: Student,
    email: str | None = None,
    password: str | None = None,
) -> tuple[object, bool, str | None]:
    """
    R12: Idempotently creates and links a Student login account in the 'Students' group.
    Never overwrites an existing linked user's password.
    Returns (user, created_or_linked_new, raw_password_used_or_none).
    """
    if student.user_id is not None:
        return student.user, False, None

    student_group, _ = Group.objects.get_or_create(name="Students")
    existing_user = User.objects.filter(username=student.s_studentID).first()
    if existing_user is not None:
        if not existing_user.groups.filter(id=student_group.id).exists():
            existing_user.groups.add(student_group)
        student.user = existing_user
        student.save(update_fields=["user"])
        return existing_user, False, None

    raw_password = password or os.getenv("HUB_DEMO_PASSWORD") or secrets.token_urlsafe(10)
    institute = student.program.institute if student.program_id else get_or_create_default_institute()[1]
    school = institute.school
    resolved_email = _resolve_unique_email(student.s_studentID, email)

    user = User(
        username=student.s_studentID,
        email=resolved_email,
        first_name=student.s_fname,
        last_name=student.s_lname,
        institute=institute,
        school=school,
        is_staff=False,
    )
    user.set_password(raw_password)
    user.save()
    user.groups.set([student_group])

    student.user = user
    student.save(update_fields=["user"])
    return user, True, raw_password


def provision_all_student_accounts(password: str | None = None) -> dict:
    """
    Provisions login accounts for all synced/existing Student records missing a linked User.
    """
    students = Student.objects.select_related("user", "program__institute__school").order_by("s_studentID")
    created_ids = []
    already_linked_count = 0

    for student in students:
        _, created, _ = ensure_student_user_account(student, password=password)
        if created:
            created_ids.append(student.s_studentID)
        else:
            already_linked_count += 1

    return {
        "total_students": len(created_ids) + already_linked_count,
        "created_count": len(created_ids),
        "already_linked_count": already_linked_count,
        "created_student_ids": created_ids,
    }


@transaction.atomic
def create_manual_student_with_account(validated_data: dict, actor_user=None) -> tuple[Student, object, object]:
    """
    R11, R12, R16: Creates a Student outside Registrar sync, links a salted User account
    in the 'Students' group, initializes their StudentClearance checklist, and logs an audit entry.
    """
    _, default_institute = get_or_create_default_institute()
    prog_code = validated_data["program_code"].strip().upper()
    prog_name = (validated_data.get("program_name") or prog_code).strip()

    program, _ = Program.objects.get_or_create(
        acronym=prog_code,
        defaults={
            "name": prog_name,
            "institute": default_institute,
        },
    )

    student = Student.objects.create(
        s_studentID=validated_data["student_id"],
        program=program,
        s_fname=validated_data["first_name"],
        s_lname=validated_data["last_name"],
        s_mname=validated_data.get("middle_initial") or "",
        s_lvl=validated_data["year_level"],
        s_status=validated_data["status"],
    )

    user, _, _ = ensure_student_user_account(
        student,
        email=validated_data.get("email"),
        password=validated_data["password"],
    )
    clearance = ensure_student_clearance(student)

    AuditLogService.log_action(
        system=AuditLog.System.CLEARANCE,
        entity_type="Student",
        entity_id=student.id,
        action=AuditLog.Action.CREATE,
        actor_type=resolve_actor_type(actor_user),
        actor_id=actor_user.id if (actor_user and getattr(actor_user, "is_authenticated", False)) else None,
        old_values={},
        new_values={
            "student_id": student.s_studentID,
            "program": prog_code,
            "status": student.s_status,
            "username": user.username,
        },
    )
    return student, user, clearance
