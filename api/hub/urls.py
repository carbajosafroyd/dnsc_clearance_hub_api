from django.urls import path
from api.hub import views

urlpatterns = [
    # External APIs
    path("sync/registrar/", views.RegistrarSyncView.as_view(), name="hub-sync-registrar"),
    path("deadline/", views.ClearanceDeadlineView.as_view(), name="hub-deadline"),
    
    # Clearance records & Sign-offs
    path("students/", views.HubStudentListView.as_view(), name="hub-student-list"),
    path("students/<str:student_id>/clearance/", views.HubStudentDetailView.as_view(), name="hub-student-detail"),
    path("clearance/<int:item_id>/hold/", views.OfficeHoldView.as_view(), name="hub-office-hold"),
    path("clearance/<int:item_id>/clear/", views.OfficeClearView.as_view(), name="hub-office-clear"),
    
    # Reports (CSV, JSON, XML) & Reject Log
    path("reports/clearance/", views.ClearanceReportExportView.as_view(), name="hub-report-clearance"),
    path("reports/reject-log/", views.RejectLogListView.as_view(), name="hub-reject-log"),
    
    # Public Slip & QR Verification
    path("verify-slip/<str:token>/", views.PublicSlipVerificationView.as_view(), name="hub-verify-slip"),
]
