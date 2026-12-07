from django.urls import path
from api.hub import views

urlpatterns = [
    # Caller role & office scope context
    path("me/", views.HubMeView.as_view(), name="hub-me"),

    # External APIs & Automation (Admin)
    path("sync/registrar/", views.RegistrarSyncView.as_view(), name="hub-sync-registrar"),
    path("drop-folder/process/", views.DropFolderProcessView.as_view(), name="hub-drop-folder-process"),
    path("drop-folder/upload/", views.DropFolderUploadView.as_view(), name="hub-drop-folder-upload"),
    path("deadline/", views.ClearanceDeadlineView.as_view(), name="hub-deadline"),

    # Clearance records, Sign-offs & Slips
    path("students/", views.HubStudentListView.as_view(), name="hub-student-list"),
    path("students/create/", views.ManualStudentCreateView.as_view(), name="hub-student-create"),
    path("students/provision-accounts/", views.ProvisionStudentAccountsView.as_view(), name="hub-student-provision-accounts"),
    path("students/<str:student_id>/clearance/", views.HubStudentDetailView.as_view(), name="hub-student-detail"),
    path("students/<str:student_id>/slip/", views.StudentSlipView.as_view(), name="hub-student-slip"),
    path("clearance/<int:item_id>/hold/", views.OfficeHoldView.as_view(), name="hub-office-hold"),
    path("clearance/<int:item_id>/clear/", views.OfficeClearView.as_view(), name="hub-office-clear"),

    # Reports (CSV, JSON, XML), Hold Summary, Reject Log & Audit Log
    path("reports/clearance/", views.ClearanceReportExportView.as_view(), name="hub-report-clearance"),
    path("reports/reject-log/", views.RejectLogListView.as_view(), name="hub-reject-log"),
    path("reports/hold-summary/", views.HoldSummaryView.as_view(), name="hub-hold-summary"),
    path("audit-logs/", views.HubAuditLogListView.as_view(), name="hub-audit-logs"),

    # Public Slip & QR Verification
    path("verify-slip/<str:token>/", views.PublicSlipVerificationView.as_view(), name="hub-verify-slip"),
]
