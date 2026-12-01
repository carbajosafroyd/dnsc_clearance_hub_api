import uuid
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo
from django.db import transaction
from django.utils import timezone
from django.contrib.auth.models import Group

from api.audits.models import AuditLog
from api.audits.services import AuditLogService
from api.clearance.models import ClearanceType, ClearanceRequirement, StudentClearance, StudentClearanceItem
from api.students.models import Student
from api.schools.models import School
from api.institutes.models import Institute
from api.hub.permissions import resolve_actor_type


OFFICES = [
    {"name": "Library", "sequence": 1},
    {"name": "Accounting", "sequence": 2},
    {"name": "Student Affairs", "sequence": 3},
    {"name": "Registrar", "sequence": 4},
]


def get_or_create_active_clearance_type():
    """
    Ensures an active ClearanceType exists along with requirements for the 4 offices.
    """
    school, _ = School.objects.get_or_create(
        school_name="Davao del Norte State College",
        defaults={"short_name": "DNSC", "location": "Panabo City"}
    )
    institute, _ = Institute.objects.get_or_create(
        institute_name="Institute of Computing",
        defaults={"acronym": "IC", "school": school}
    )

    group, _ = Group.objects.get_or_create(name="Office Signatory")

    clearance_type, _ = ClearanceType.objects.get_or_create(
        academic_year="2026-2027",
        semester="1st Semester",
        name="DNSC 1st Semester Clearance 2026-2027",
        defaults={
            "institute": institute,
            "clearance_category": "semestral",
            "is_active": True,
            "target_year_levels": [1, 2, 3, 4],
        }
    )

    for off in OFFICES:
        req, created = ClearanceRequirement.objects.get_or_create(
            clearance_type=clearance_type,
            name=off["name"],
            defaults={
                "order_sequence": off["sequence"],
                "authorizing_role": group,
            }
        )
        if created:
            req.authorizing_roles.add(group)

    return clearance_type


def ensure_student_clearance(student: Student):
    """
    Idempotently creates a StudentClearance and 4 StudentClearanceItem records.
    """
    clearance_type = get_or_create_active_clearance_type()

    with transaction.atomic():
        sc, _ = StudentClearance.objects.get_or_create(
            student=student,
            clearance_type=clearance_type,
            defaults={
                "status": StudentClearance.ClearanceStatus.PENDING,
                "verification_token": uuid.uuid4(),
            }
        )

        for req in clearance_type.requirements.all():
            StudentClearanceItem.objects.get_or_create(
                student_clearance=sc,
                requirement=req,
                defaults={
                    "status": StudentClearanceItem.ItemStatus.PENDING,
                }
            )

    return sc


def update_office_clearance(
    student_id: str,
    office_name: str,
    is_cleared: bool,
    amount_due: Decimal = Decimal("0.00"),
    remarks: str = "",
    actor_user=None,
):
    """
    Updates the clearance status of an office item (CLEARED or HOLD with reason),
    re-evaluates overall student clearance status, and writes an immutable AuditLog entry.
    """
    try:
        student = Student.objects.get(s_studentID=student_id)
    except Student.DoesNotExist:
        return False, f"Student {student_id} not found"

    sc = ensure_student_clearance(student)

    try:
        item = sc.items.get(requirement__name__iexact=office_name)
    except StudentClearanceItem.DoesNotExist:
        return False, f"Office requirement '{office_name}' not found for student {student_id}"

    old_values = {
        "status": item.status,
        "amount_due": str(item.amount_due) if item.amount_due is not None else None,
        "remarks": item.remarks,
    }

    with transaction.atomic():
        if is_cleared:
            item.status = StudentClearanceItem.ItemStatus.CLEARED
            item.amount_due = Decimal("0.00")
            item.remarks = remarks or "No outstanding obligations."
            item.cleared_at = timezone.now()
            if actor_user and getattr(actor_user, "is_authenticated", False):
                item.cleared_by_user = actor_user
        else:
            item.status = StudentClearanceItem.ItemStatus.HAS_ISSUE
            item.amount_due = amount_due
            item.remarks = remarks or "Obligations pending settlement."
            item.cleared_at = None
            item.cleared_by_user = None

        item.save()

        # Re-evaluate overall status
        items = sc.items.all()
        all_cleared = all(i.status == StudentClearanceItem.ItemStatus.CLEARED for i in items)
        has_hold = any(i.status == StudentClearanceItem.ItemStatus.HAS_ISSUE for i in items)

        if all_cleared:
            sc.status = StudentClearance.ClearanceStatus.COMPLETED
            sc.date_completed = timezone.now()
        elif has_hold:
            sc.status = StudentClearance.ClearanceStatus.IN_PROGRESS
            sc.date_completed = None
        else:
            sc.status = StudentClearance.ClearanceStatus.PENDING
            sc.date_completed = None

        sc.save()

        # R16: Audit log of every sign-off and hold (who, what, when)
        AuditLogService.log_action(
            system=AuditLog.System.CLEARANCE,
            entity_type="StudentClearanceItem",
            entity_id=item.id,
            action=AuditLog.Action.APPROVE if is_cleared else AuditLog.Action.REJECT,
            actor_type=resolve_actor_type(actor_user),
            actor_id=actor_user.id if (actor_user and getattr(actor_user, "is_authenticated", False)) else None,
            old_values=old_values,
            new_values={
                "student_id": student_id,
                "office": office_name,
                "status": item.status,
                "amount_due": str(item.amount_due),
                "remarks": item.remarks,
                "actor_username": getattr(actor_user, "username", "automation") if actor_user else "automation",
            },
        )

    return True, sc


def build_hold_summary_data() -> dict:
    """
    R2: Builds the 'students on HOLD' breakdown grouped by office.
    Shared by both the scheduled CLI command and the Hub REST endpoint.
    """
    now_local = datetime.now(ZoneInfo("Asia/Manila"))
    today_str = now_local.strftime("%Y-%m-%d")
    hold_items = (
        StudentClearanceItem.objects.filter(status=StudentClearanceItem.ItemStatus.HAS_ISSUE)
        .select_related("student_clearance__student", "requirement")
        .order_by("requirement__order_sequence", "student_clearance__student__s_lname")
    )

    by_office = {}
    for item in hold_items:
        office = item.requirement.name
        student = item.student_clearance.student
        by_office.setdefault(office, []).append({
            "student_id": student.s_studentID,
            "name": f"{student.s_lname}, {student.s_fname}",
            "amount_due": float(item.amount_due or 0.0),
            "remarks": item.remarks or "Hold flag active",
        })

    return {
        "report_date": today_str,
        "generated_at": now_local.isoformat(),
        "total_holds": hold_items.count(),
        "offices": by_office,
    }
