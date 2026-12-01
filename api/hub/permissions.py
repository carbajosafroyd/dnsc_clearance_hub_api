from rest_framework.permissions import BasePermission
from api.audits.models import AuditLog

ADMIN_GROUPS = {
    "Clearance Management System Admins",
    "School Admins",
    "Institute Admins",
}

OFFICE_GROUP_MAP = {
    "Library Staff": "Library",
    "Accounting Staff": "Accounting",
    "Student Affairs Staff": "Student Affairs",
    "Registrar Staff": "Registrar",
}

STAFF_GROUPS = {
    "Office Signatory",
    "Librarians",
    "Cashiers",
    "Program Chairs",
    "Deans",
    "Advisers",
    "Governors",
    "Institute Staffs",
    *OFFICE_GROUP_MAP.keys(),
}


def is_hub_admin(user) -> bool:
    """True when user holds an administrative role or superuser flag."""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    return user.groups.filter(name__in=ADMIN_GROUPS).exists()


def is_hub_staff(user) -> bool:
    """True when user is an office staff signatory or an admin."""
    if not user or not user.is_authenticated:
        return False
    if is_hub_admin(user) or user.is_staff:
        return True
    return user.groups.filter(name__in=STAFF_GROUPS).exists()


def get_assigned_offices(user) -> list[str] | None:
    """
    Returns the list of office names this user is scoped to, or None if unrestricted
    (Admins and generic 'Office Signatory' accounts can act across all offices).
    """
    if not user or not user.is_authenticated:
        return []
    if is_hub_admin(user):
        return None
    user_groups = set(user.groups.values_list("name", flat=True))
    assigned = [office for group_name, office in OFFICE_GROUP_MAP.items() if group_name in user_groups]
    if assigned:
        return assigned
    if is_hub_staff(user):
        return None
    return []


def can_manage_office(user, office_name: str) -> tuple[bool, str | None]:
    """
    Checks whether a staff/admin user is allowed to sign off or hold the given office.
    """
    assigned = get_assigned_offices(user)
    if assigned is None:
        return True, None
    if any(office.lower() == office_name.lower() for office in assigned):
        return True, None
    return False, f"Your account is only authorized for {', '.join(assigned)}, not {office_name}."


def resolve_hub_role(user) -> str:
    """Returns canonical IT312 role label ('admin', 'staff', or 'student')."""
    if is_hub_admin(user):
        return "admin"
    if is_hub_staff(user):
        return "staff"
    return "student"


def resolve_actor_type(user) -> str:
    """Maps a Django User into an AuditLog.ActorTypeChoices value."""
    if not user or not getattr(user, "is_authenticated", False):
        return AuditLog.ActorTypeChoices.SYSTEM
    if is_hub_admin(user):
        return AuditLog.ActorTypeChoices.ADMIN
    if is_hub_staff(user):
        return AuditLog.ActorTypeChoices.STAFF
    return AuditLog.ActorTypeChoices.STUDENT


class IsHubAdmin(BasePermission):
    """R12: Restricts access exclusively to Admin role."""
    message = "Admin role is required to perform this action."

    def has_permission(self, request, view):
        return is_hub_admin(request.user)


class IsHubStaffOrAdmin(BasePermission):
    """R12: Allows Office Staff signatories and Admins."""
    message = "Staff or Admin role is required to perform this action."

    def has_permission(self, request, view):
        return is_hub_staff(request.user)


class IsHubStudentOwnerOrStaff(BasePermission):
    """
    R12: Staff/Admin can view any student; Students can ONLY view their own record.
    """
    message = "You do not have permission to access another student's clearance record."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if is_hub_staff(user):
            return True
        target_student_id = view.kwargs.get("student_id")
        student = getattr(user, "student", None)
        return bool(student and target_student_id and student.s_studentID == target_student_id)
