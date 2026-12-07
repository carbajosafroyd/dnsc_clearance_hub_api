import csv
import xml.etree.ElementTree as ET
from datetime import datetime
from django.db.models import Q
from django.http import HttpResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api.audits.models import AuditLog
from api.clearance.models import StudentClearance, StudentClearanceItem
from api.hub.clients.holiday_client import HolidayClient
from api.hub.clients.registrar_client import RegistrarApiClient
from api.hub.models import ImportRejectLog
from api.hub.permissions import (
    IsHubAdmin,
    IsHubStaffOrAdmin,
    IsHubStudentOwnerOrStaff,
    can_manage_office,
    get_assigned_offices,
    resolve_hub_role,
)
from api.hub.security.masking import mask_student_id
from api.hub.security.slip_signer import SlipSigner
from api.hub.serializers import (
    DropFolderUploadSerializer,
    HubAuditLogSerializer,
    HubClearanceItemSerializer,
    HubGenericPayloadSerializer,
    HubStudentClearanceSerializer,
    ImportRejectLogSerializer,
    ManualStudentCreateSerializer,
    OfficeClearInputSerializer,
    OfficeHoldInputSerializer,
    ProvisionStudentAccountsSerializer,
)
from api.hub.services.drop_folder_service import ingest_uploaded_drop_files, run_drop_folder_pipeline
from api.hub.services.student_account_service import create_manual_student_with_account, provision_all_student_accounts
from api.hub.services.hub_clearance_service import build_hold_summary_data, update_office_clearance

ALLOWED_CLEARANCE_STATUSES = {"pending", "in_progress", "completed", "rejected"}
ALLOWED_ITEM_STATUSES = {"pending", "cleared", "has_issue"}
ALLOWED_OFFICES = {"library", "accounting", "student affairs", "registrar"}
ALLOWED_EXPORT_FORMATS = {"csv", "json", "xml"}
ALLOWED_REJECT_SOURCES = {"library", "accounting"}
ALLOWED_AUDIT_ACTIONS = {choice[0] for choice in AuditLog.Action.choices}


@extend_schema(tags=["Hub - Auth & Context"], responses=HubGenericPayloadSerializer)
class HubMeView(APIView):
    """
    Returns authenticated caller's Hub role ('admin'|'staff'|'student'),
    assigned office scopes (if office-scoped staff), and linked student ID.
    """
    permission_classes = [IsAuthenticated]
    serializer_class = HubGenericPayloadSerializer

    def get(self, request):
        user = request.user
        student = getattr(user, "student", None)
        return Response({
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "hub_role": resolve_hub_role(user),
            "groups": list(user.groups.values_list("name", flat=True)),
            "assigned_offices": get_assigned_offices(user),
            "student_id": student.s_studentID if student else None,
        })


@extend_schema(tags=["Hub - Integration & Automation"], request=None, responses=HubGenericPayloadSerializer)
class RegistrarSyncView(APIView):
    """
    R5 & R12: Admin-only trigger to pull and synchronize the mock Registrar REST API.
    """
    permission_classes = [IsHubAdmin]
    serializer_class = HubGenericPayloadSerializer

    def post(self, request):
        client = RegistrarApiClient()
        try:
            res = client.sync_masterlist()
            return Response({
                "status": "success",
                "message": f"Successfully pulled and synchronized {res['synced_count']} students.",
                "data": res,
            }, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({
                "status": "error",
                "message": str(e),
            }, status=status.HTTP_502_BAD_GATEWAY)


@extend_schema(tags=["Hub - Integration & Automation"], request=None, responses=HubGenericPayloadSerializer)
class DropFolderProcessView(APIView):
    """
    R1 & R14: Admin-only trigger to verify manifests, import XML/CSV drop files, log, and archive.
    """
    permission_classes = [IsHubAdmin]
    serializer_class = HubGenericPayloadSerializer

    def post(self, request):
        result = run_drop_folder_pipeline()
        return Response({
            "processed_files": result["processed_files"],
            "rejected_files": result["rejected_files"],
            "log_file": result["log_file"],
        }, status=status.HTTP_200_OK)


@extend_schema(
    tags=["Hub - Integration & Automation"],
    request=DropFolderUploadSerializer,
    responses=HubGenericPayloadSerializer,
)
class DropFolderUploadView(APIView):
    """
    R1, R9, R14: Cloud-friendly Admin upload endpoint accepting multipart data_file (.csv|.xml)
    and manifest_file (.manifest.json), verifying HMAC/SHA256/nonce before importing.
    """
    permission_classes = [IsHubAdmin]
    parser_classes = [MultiPartParser, FormParser]
    serializer_class = DropFolderUploadSerializer

    def post(self, request):
        serializer = DropFolderUploadSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"error": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        ok, result_or_err = ingest_uploaded_drop_files(
            serializer.validated_data["data_file"],
            serializer.validated_data["manifest_file"],
        )
        if not ok:
            return Response({"error": result_or_err}, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            "status": "processed",
            "result": result_or_err,
        }, status=status.HTTP_200_OK)


@extend_schema(
    tags=["Hub - Clearances & Staff"],
    responses=HubStudentClearanceSerializer(many=True),
    parameters=[
        OpenApiParameter("status", str, description="Filter overall status: pending|in_progress|completed|rejected"),
        OpenApiParameter("office", str, description="Filter by office: Library|Accounting|Student Affairs|Registrar"),
        OpenApiParameter("office_status", str, description="Filter item status for selected office: pending|cleared|has_issue"),
        OpenApiParameter("search", str, description="Search by student ID or name"),
    ],
)
class HubStudentListView(APIView):
    """
    R7, R11, R12: Staff/Admin endpoint listing students with per-office breakdown.
    """
    permission_classes = [IsHubStaffOrAdmin]
    serializer_class = HubStudentClearanceSerializer

    def get(self, request):
        queryset = StudentClearance.objects.select_related("student__program").prefetch_related("items__requirement").all()

        status_filter = request.query_params.get("status")
        if status_filter is not None and status_filter != "":
            normalized = status_filter.strip().lower()
            if normalized not in ALLOWED_CLEARANCE_STATUSES:
                return Response(
                    {"error": f"Invalid status '{status_filter}'. Allowed values: {sorted(ALLOWED_CLEARANCE_STATUSES)}."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            queryset = queryset.filter(status=normalized)

        office_filter = request.query_params.get("office")
        office_status = request.query_params.get("office_status")
        if office_filter is not None and office_filter != "":
            normalized_office = office_filter.strip().lower()
            if normalized_office not in ALLOWED_OFFICES:
                return Response(
                    {"error": f"Invalid office '{office_filter}'. Allowed values: {sorted(ALLOWED_OFFICES)}."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            item_q = Q(items__requirement__name__iexact=office_filter.strip())
            if office_status is not None and office_status != "":
                normalized_item_status = office_status.strip().lower()
                if normalized_item_status not in ALLOWED_ITEM_STATUSES:
                    return Response(
                        {"error": f"Invalid office_status '{office_status}'. Allowed values: {sorted(ALLOWED_ITEM_STATUSES)}."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                item_q &= Q(items__status=normalized_item_status)
            queryset = queryset.filter(item_q).distinct()
        elif office_status is not None and office_status != "":
            normalized_item_status = office_status.strip().lower()
            if normalized_item_status not in ALLOWED_ITEM_STATUSES:
                return Response(
                    {"error": f"Invalid office_status '{office_status}'. Allowed values: {sorted(ALLOWED_ITEM_STATUSES)}."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            queryset = queryset.filter(items__status=normalized_item_status).distinct()

        search = request.query_params.get("search")
        if search:
            term = search.strip()[:100]
            queryset = queryset.filter(
                Q(student__s_studentID__icontains=term)
                | Q(student__s_lname__icontains=term)
                | Q(student__s_fname__icontains=term)
            )

        serializer = HubStudentClearanceSerializer(queryset, many=True)
        return Response({
            "count": queryset.count(),
            "results": serializer.data,
        })


@extend_schema(
    tags=["Hub - Integration & Automation"],
    request=ManualStudentCreateSerializer,
    responses=HubStudentClearanceSerializer,
)
class ManualStudentCreateView(APIView):
    """
    R7, R11, R12, R16: Admin-only endpoint to add a Student + linked User account
    and initialize their clearance checklist outside Registrar sync.
    """
    permission_classes = [IsHubAdmin]
    serializer_class = ManualStudentCreateSerializer

    def post(self, request):
        serializer = ManualStudentCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"error": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        student, user, clearance = create_manual_student_with_account(
            serializer.validated_data,
            actor_user=request.user,
        )
        return Response(
            {
                "message": f"Created student {student.s_studentID} with login account '{user.username}'.",
                "username": user.username,
                "email": user.email,
                "clearance": HubStudentClearanceSerializer(clearance).data,
            },
            status=status.HTTP_201_CREATED,
        )


@extend_schema(
    tags=["Hub - Integration & Automation"],
    request=ProvisionStudentAccountsSerializer,
    responses=HubGenericPayloadSerializer,
)
class ProvisionStudentAccountsView(APIView):
    """
    R12: Admin-only endpoint to provision login accounts for all synced students
    that do not yet have a linked User account.
    """
    permission_classes = [IsHubAdmin]
    serializer_class = ProvisionStudentAccountsSerializer

    def post(self, request):
        serializer = ProvisionStudentAccountsSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"error": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        result = provision_all_student_accounts(password=serializer.validated_data.get("password"))
        return Response(
            {
                "message": (
                    f"Provisioned {result['created_count']} student login accounts "
                    f"({result['already_linked_count']} already linked)."
                ),
                "data": result,
            },
            status=status.HTTP_200_OK,
        )


@extend_schema(tags=["Hub - Clearances & Staff"], responses=HubStudentClearanceSerializer)
class HubStudentDetailView(APIView):
    """
    R7 & R12: Returns clearance record for a student (Students see own only; Staff/Admin see any).
    """
    permission_classes = [IsHubStudentOwnerOrStaff]

    def get(self, request, student_id):
        try:
            sc = StudentClearance.objects.select_related("student__program").prefetch_related("items__requirement").get(
                student__s_studentID=student_id
            )
            serializer = HubStudentClearanceSerializer(sc)
            return Response(serializer.data)
        except StudentClearance.DoesNotExist:
            return Response({"error": f"Clearance record for student '{student_id}' not found."}, status=status.HTTP_404_NOT_FOUND)


@extend_schema(tags=["Hub - Slips & Verification"], responses=HubGenericPayloadSerializer)
class StudentSlipView(APIView):
    """
    R15: Generates the cryptographically signed clearance slip token for QR rendering.
    """
    permission_classes = [IsHubStudentOwnerOrStaff]
    serializer_class = HubGenericPayloadSerializer

    def get(self, request, student_id):
        try:
            sc = StudentClearance.objects.select_related("student__program").get(student__s_studentID=student_id)
        except StudentClearance.DoesNotExist:
            return Response({"error": f"Clearance record for student '{student_id}' not found."}, status=status.HTTP_404_NOT_FOUND)

        signed_token = SlipSigner().generate_signed_token(sc.student.s_studentID, str(sc.verification_token))
        return Response({
            "student_id": sc.student.s_studentID,
            "student_name": f"{sc.student.s_lname}, {sc.student.s_fname}",
            "overall_status": sc.status,
            "is_completed": sc.status == StudentClearance.ClearanceStatus.COMPLETED,
            "verification_token": str(sc.verification_token),
            "signed_token": signed_token,
            "verify_path": f"/api/v1/hub/verify-slip/{signed_token}/",
        })


@extend_schema(tags=["Hub - Clearances & Staff"], request=OfficeHoldInputSerializer, responses=HubClearanceItemSerializer)
class OfficeHoldView(APIView):
    """
    R7, R11, R12, R16: Staff/Admin endpoint to place a student on HOLD with validated remarks & amount.
    Office-scoped staff accounts can only update their assigned office.
    """
    permission_classes = [IsHubStaffOrAdmin]
    serializer_class = OfficeHoldInputSerializer

    def patch(self, request, item_id):
        try:
            item = StudentClearanceItem.objects.select_related("student_clearance__student", "requirement").get(id=item_id)
        except StudentClearanceItem.DoesNotExist:
            return Response({"error": f"Clearance item {item_id} not found."}, status=status.HTTP_404_NOT_FOUND)

        office_name = item.requirement.name
        allowed, deny_reason = can_manage_office(request.user, office_name)
        if not allowed:
            return Response({"error": deny_reason}, status=status.HTTP_403_FORBIDDEN)

        serializer = OfficeHoldInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"error": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        student_id = item.student_clearance.student.s_studentID

        update_office_clearance(
            student_id=student_id,
            office_name=office_name,
            is_cleared=False,
            amount_due=serializer.validated_data["amount_due"],
            remarks=serializer.validated_data["remarks"],
            actor_user=request.user,
        )

        item.refresh_from_db()
        return Response({
            "message": f"Hold placed on student {student_id} for {office_name}.",
            "item": HubClearanceItemSerializer(item).data,
            "overall_status": item.student_clearance.status,
        }, status=status.HTTP_200_OK)


@extend_schema(tags=["Hub - Clearances & Staff"], request=OfficeClearInputSerializer, responses=HubClearanceItemSerializer)
class OfficeClearView(APIView):
    """
    R7, R11, R12, R16: Staff/Admin endpoint to sign off student as CLEARED.
    Office-scoped staff accounts can only sign off their assigned office.
    """
    permission_classes = [IsHubStaffOrAdmin]
    serializer_class = OfficeClearInputSerializer

    def patch(self, request, item_id):
        try:
            item = StudentClearanceItem.objects.select_related("student_clearance__student", "requirement").get(id=item_id)
        except StudentClearanceItem.DoesNotExist:
            return Response({"error": f"Clearance item {item_id} not found."}, status=status.HTTP_404_NOT_FOUND)

        office_name = item.requirement.name
        allowed, deny_reason = can_manage_office(request.user, office_name)
        if not allowed:
            return Response({"error": deny_reason}, status=status.HTTP_403_FORBIDDEN)

        serializer = OfficeClearInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"error": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        remarks = serializer.validated_data.get("remarks") or "Signed off by office staff."
        student_id = item.student_clearance.student.s_studentID

        update_office_clearance(
            student_id=student_id,
            office_name=office_name,
            is_cleared=True,
            remarks=remarks,
            actor_user=request.user,
        )

        item.refresh_from_db()
        return Response({
            "message": f"Student {student_id} signed off as CLEARED for {office_name}.",
            "item": HubClearanceItemSerializer(item).data,
            "overall_status": item.student_clearance.status,
        }, status=status.HTTP_200_OK)


@extend_schema(
    tags=["Hub - Integration & Automation"],
    responses=HubGenericPayloadSerializer,
    parameters=[
        OpenApiParameter("days", int, description="Number of working days (1..180, default 10)"),
        OpenApiParameter("start_date", str, description="Start date YYYY-MM-DD (default today)"),
    ],
)
class ClearanceDeadlineView(APIView):
    """
    R6 & R11: Consumes Nager.Date API and returns calculated clearance deadline.
    """
    permission_classes = [AllowAny]
    serializer_class = HubGenericPayloadSerializer

    def get(self, request):
        raw_days = request.query_params.get("days", "10")
        try:
            working_days = int(raw_days)
            if not 1 <= working_days <= 180:
                raise ValueError()
        except ValueError:
            return Response({"error": "'days' must be an integer between 1 and 180."}, status=status.HTTP_400_BAD_REQUEST)

        start_date = request.query_params.get("start_date", None)
        if start_date is not None and start_date != "":
            try:
                datetime.strptime(start_date, "%Y-%m-%d")
            except ValueError:
                return Response({"error": "'start_date' must be formatted as YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
        else:
            start_date = None

        client = HolidayClient()
        data = client.calculate_deadline(start_date=start_date, working_days=working_days)
        return Response(data)


@extend_schema(
    tags=["Hub - Reports & Audit"],
    responses=HubGenericPayloadSerializer,
    parameters=[
        OpenApiParameter("format", str, description="Export format: json|csv|xml (default json)"),
        OpenApiParameter("mask_id", str, description="Mask student IDs: true|false (default true)"),
    ],
)
class ClearanceReportExportView(APIView):
    """
    R10, R11, R12, R16: Staff/Admin Registrar Report Export in CSV, JSON, and XML with ID masking.
    """
    permission_classes = [IsHubStaffOrAdmin]
    serializer_class = HubGenericPayloadSerializer

    def perform_content_negotiation(self, request, force=False):
        # Allow ?format=csv or ?format=xml without DRF format suffix 404
        renderer = self.get_renderers()[0]
        return (renderer, renderer.media_type)

    def get(self, request):
        export_format = request.query_params.get("format", "json").strip().lower()
        if export_format not in ALLOWED_EXPORT_FORMATS:
            return Response(
                {"error": f"Invalid format '{export_format}'. Allowed values: {sorted(ALLOWED_EXPORT_FORMATS)}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        mask_param = request.query_params.get("mask_id", "true").strip().lower()
        if mask_param not in {"true", "false"}:
            return Response({"error": "'mask_id' must be 'true' or 'false'."}, status=status.HTTP_400_BAD_REQUEST)
        should_mask = mask_param == "true"

        clearances = StudentClearance.objects.select_related("student__program").prefetch_related("items__requirement").all()

        rows = []
        for sc in clearances:
            s = sc.student
            s_id = mask_student_id(s.s_studentID) if should_mask else s.s_studentID
            item_map = {item.requirement.name.lower(): item.status for item in sc.items.all()}

            rows.append({
                "student_id": s_id,
                "name": f"{s.s_lname}, {s.s_fname}",
                "program": s.program.acronym,
                "year_level": s.s_lvl,
                "student_status": s.s_status.upper(),
                "overall_status": sc.status.upper(),
                "library_status": item_map.get("library", "PENDING").upper(),
                "accounting_status": item_map.get("accounting", "PENDING").upper(),
                "student_affairs_status": item_map.get("student affairs", "PENDING").upper(),
                "date_completed": sc.date_completed.isoformat() if sc.date_completed else "",
            })

        if export_format == "csv":
            response = HttpResponse(content_type="text/csv")
            response["Content-Disposition"] = 'attachment; filename="registrar_clearance_report.csv"'
            writer = csv.writer(response)
            writer.writerow([
                "Student ID", "Name", "Program", "Year Level", "Student Status",
                "Overall Status", "Library", "Accounting", "Student Affairs", "Date Completed",
            ])
            for r in rows:
                writer.writerow([
                    r["student_id"], r["name"], r["program"], r["year_level"], r["student_status"],
                    r["overall_status"], r["library_status"], r["accounting_status"],
                    r["student_affairs_status"], r["date_completed"],
                ])
            return response

        if export_format == "xml":
            root = ET.Element("clearanceReport", term="1S 2026-2027", total=str(len(rows)))
            for r in rows:
                item_el = ET.SubElement(root, "studentClearance")
                for k, v in r.items():
                    child = ET.SubElement(item_el, k)
                    child.text = str(v)
            xml_data = ET.tostring(root, encoding="utf-8")
            response = HttpResponse(xml_data, content_type="application/xml")
            response["Content-Disposition"] = 'attachment; filename="registrar_clearance_report.xml"'
            return response

        return Response({
            "term": "1S 2026-2027",
            "total": len(rows),
            "masked_ids": should_mask,
            "data": rows,
        })


@extend_schema(tags=["Hub - Slips & Verification"], responses=HubGenericPayloadSerializer)
class PublicSlipVerificationView(APIView):
    """
    R15: Public QR verification endpoint requiring a cryptographically signed clearance slip token
    (<student_id>.<verification_token>.<hmac16>). Rejects unsigned or tampered tokens.
    """
    permission_classes = [AllowAny]
    serializer_class = HubGenericPayloadSerializer

    def get(self, request, token):
        signer = SlipSigner()

        if "." not in token:
            return Response(
                {
                    "valid": False,
                    "error": "Unsigned slip token rejected; expected signed token format '<student_id>.<uuid>.<signature>'.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        ok, payload_or_err = signer.verify_signed_token(token)
        if not ok:
            return Response({"valid": False, "error": payload_or_err}, status=status.HTTP_400_BAD_REQUEST)

        uuid_str = payload_or_err["verification_token"]
        student_id = payload_or_err["student_id"]

        try:
            sc = StudentClearance.objects.select_related("student__program").prefetch_related("items__requirement").get(
                verification_token=uuid_str,
                student__s_studentID=student_id,
            )
            serializer = HubStudentClearanceSerializer(sc)
            return Response({
                "valid": True,
                "signed": True,
                "verified_at": sc.date_completed,
                "clearance": serializer.data,
            })
        except (StudentClearance.DoesNotExist, ValueError):
            return Response({"valid": False, "error": "Clearance slip token not found in registry."}, status=status.HTTP_404_NOT_FOUND)


@extend_schema(
    tags=["Hub - Reports & Audit"],
    parameters=[OpenApiParameter("source", str, description="Filter by source: library|accounting")],
    responses=ImportRejectLogSerializer(many=True),
)
class RejectLogListView(APIView):
    """
    R9 & R11 & R12: Staff/Admin endpoint returning rejected import records.
    """
    permission_classes = [IsHubStaffOrAdmin]

    def get(self, request):
        logs = ImportRejectLog.objects.all()
        source = request.query_params.get("source")
        if source is not None and source != "":
            normalized = source.strip().lower()
            if normalized not in ALLOWED_REJECT_SOURCES:
                return Response(
                    {"error": f"Invalid source '{source}'. Allowed values: {sorted(ALLOWED_REJECT_SOURCES)}."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            logs = logs.filter(source=normalized)
        serializer = ImportRejectLogSerializer(logs, many=True)
        return Response({
            "total_rejected": logs.count(),
            "results": serializer.data,
        })


@extend_schema(tags=["Hub - Reports & Audit"], responses=HubGenericPayloadSerializer)
class HoldSummaryView(APIView):
    """
    R2 & R12: Staff/Admin endpoint returning students currently on HOLD grouped by office.
    Office-scoped staff accounts see their assigned office(s) only.
    """
    permission_classes = [IsHubStaffOrAdmin]
    serializer_class = HubGenericPayloadSerializer

    def get(self, request):
        data = build_hold_summary_data()
        assigned = get_assigned_offices(request.user)
        if assigned is not None:
            allowed_lower = {o.lower() for o in assigned}
            filtered_offices = {
                office: students
                for office, students in data["offices"].items()
                if office.lower() in allowed_lower
            }
            data["offices"] = filtered_offices
            data["total_holds"] = sum(len(s) for s in filtered_offices.values())
        return Response(data)


@extend_schema(
    tags=["Hub - Reports & Audit"],
    parameters=[OpenApiParameter("action", str, description="Filter by action: approve|reject|create|update|delete|cancel")],
    responses=HubAuditLogSerializer(many=True),
)
class HubAuditLogListView(APIView):
    """
    R16 & R12: Staff/Admin endpoint exposing audit trail of sign-offs and holds.
    """
    permission_classes = [IsHubStaffOrAdmin]

    def get(self, request):
        logs = AuditLog.objects.filter(system=AuditLog.System.CLEARANCE).order_by("-created_at")
        action_filter = request.query_params.get("action")
        if action_filter is not None and action_filter != "":
            normalized = action_filter.strip().lower()
            if normalized not in ALLOWED_AUDIT_ACTIONS:
                return Response(
                    {"error": f"Invalid action '{action_filter}'. Allowed values: {sorted(ALLOWED_AUDIT_ACTIONS)}."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            logs = logs.filter(action=normalized)
        serializer = HubAuditLogSerializer(logs[:200], many=True)
        return Response({
            "count": logs.count(),
            "results": serializer.data,
        })
