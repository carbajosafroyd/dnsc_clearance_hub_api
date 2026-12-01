from rest_framework.permissions import BasePermission
from api.audits.models import AuditLog

ADMIN_GROUPS = {
    "Clearance Management System Admins",
    "School Admins",
    "Institute Admins",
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
