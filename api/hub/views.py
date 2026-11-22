import csv
import io
import xml.etree.ElementTree as ET
from decimal import Decimal
from django.http import HttpResponse, JsonResponse
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated

from api.clearance.models import StudentClearance, StudentClearanceItem
from api.students.models import Student
from api.hub.models import ImportRejectLog, ClearanceDeadline, ProcessedManifest
from api.hub.serializers import (
    HubStudentClearanceSerializer,
    HubClearanceItemSerializer,
    ImportRejectLogSerializer,
    ProcessedManifestSerializer,
)
from api.hub.clients.registrar_client import RegistrarApiClient
from api.hub.clients.holiday_client import HolidayClient
from api.hub.security.slip_signer import SlipSigner
from api.hub.security.masking import mask_student_id
from api.hub.services.hub_clearance_service import update_office_clearance


class RegistrarSyncView(APIView):
    """
    R5: Triggers pull and synchronization from mock Registrar REST API.
    """
    permission_classes = [AllowAny]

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


class HubStudentListView(APIView):
    """
    R7: Lists all students with overall clearance status and per-office breakdown.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        queryset = StudentClearance.objects.select_related("student__program").prefetch_related("items__requirement").all()
        
        # Optional filter by overall status
        status_filter = request.query_params.get("status")
        if status_filter:
            queryset = queryset.filter(status=status_filter.lower())

        serializer = HubStudentClearanceSerializer(queryset, many=True)
        return Response({
            "count": queryset.count(),
            "results": serializer.data,
        })


class HubStudentDetailView(APIView):
    """
    R7: Returns full clearance record of a specific student.
    """
    permission_classes = [AllowAny]

    def get(self, request, student_id):
        try:
            sc = StudentClearance.objects.select_related("student__program").prefetch_related("items__requirement").get(
                student__s_studentID=student_id
            )
            serializer = HubStudentClearanceSerializer(sc)
            return Response(serializer.data)
        except StudentClearance.DoesNotExist:
            return Response({"error": f"Clearance record for student '{student_id}' not found."}, status=status.HTTP_404_NOT_FOUND)


class OfficeHoldView(APIView):
    """
    R7: Allows office staff to place student on HOLD with reason and amount due.
    """
    permission_classes = [AllowAny]

    def patch(self, request, item_id):
        try:
            item = StudentClearanceItem.objects.select_related("student_clearance__student", "requirement").get(id=item_id)
        except StudentClearanceItem.DoesNotExist:
            return Response({"error": f"Clearance item {item_id} not found."}, status=status.HTTP_404_NOT_FOUND)

        remarks = request.data.get("remarks", "").strip()
        amount_due = request.data.get("amount_due", "0.00")

        if not remarks:
            return Response({"error": "Remarks are mandatory when placing a hold."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            decimal_amount = Decimal(str(amount_due))
        except Exception:
            return Response({"error": "amount_due must be a valid number."}, status=status.HTTP_400_BAD_REQUEST)

        student_id = item.student_clearance.student.s_studentID
        office_name = item.requirement.name

        ok, res = update_office_clearance(
            student_id=student_id,
            office_name=office_name,
            is_cleared=False,
            amount_due=decimal_amount,
            remarks=remarks,
        )

        item.refresh_from_db()
        return Response({
            "message": f"Hold placed on student {student_id} for {office_name}.",
            "item": HubClearanceItemSerializer(item).data,
            "overall_status": item.student_clearance.status,
        }, status=status.HTTP_200_OK)


class OfficeClearView(APIView):
    """
    R7: Allows office staff to sign off student as CLEARED.
    """
    permission_classes = [AllowAny]

    def patch(self, request, item_id):
        try:
            item = StudentClearanceItem.objects.select_related("student_clearance__student", "requirement").get(id=item_id)
        except StudentClearanceItem.DoesNotExist:
            return Response({"error": f"Clearance item {item_id} not found."}, status=status.HTTP_404_NOT_FOUND)

        remarks = request.data.get("remarks", "Signed off by office staff.").strip()
        student_id = item.student_clearance.student.s_studentID
        office_name = item.requirement.name

        ok, res = update_office_clearance(
            student_id=student_id,
            office_name=office_name,
            is_cleared=True,
            amount_due=Decimal("0.00"),
            remarks=remarks,
        )

        item.refresh_from_db()
        return Response({
            "message": f"Student {student_id} signed off as CLEARED for {office_name}.",
            "item": HubClearanceItemSerializer(item).data,
            "overall_status": item.student_clearance.status,
        }, status=status.HTTP_200_OK)


class ClearanceDeadlineView(APIView):
    """
    R6: Consumes Nager.Date API and returns calculated clearance deadline.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        working_days = int(request.query_params.get("days", 10))
        start_date = request.query_params.get("start_date", None)

        client = HolidayClient()
        data = client.calculate_deadline(start_date=start_date, working_days=working_days)
        return Response(data)


class ClearanceReportExportView(APIView):
    """
    R10 & R16: Registrar Report Export in CSV, JSON, and XML format with student ID masking.
    """
    permission_classes = [AllowAny]

    def perform_content_negotiation(self, request, force=False):
        # Allow ?format=csv or ?format=xml without DRF format suffix 404
        renderer = self.get_renderers()[0]
        return (renderer, renderer.media_type)

    def get(self, request):
        export_format = request.query_params.get("format", "json").lower()
        should_mask = request.query_params.get("mask_id", "true").lower() == "true"

        clearances = StudentClearance.objects.select_related("student__program").prefetch_related("items__requirement").all()

        rows = []
        for sc in clearances:
            s = sc.student
            s_id = mask_student_id(s.s_studentID) if should_mask else s.s_studentID
            
            # Map offices
            item_map = {item.requirement.name.lower(): item.status for item in sc.items.all()}
            
            rows.append({
                "student_id": s_id,
                "name": f"{s.s_lname}, {s.s_fname}",
                "program": s.program.acronym,
                "year_level": s.s_lvl,
                "overall_status": sc.status.upper(),
                "library_status": item_map.get("library", "PENDING").upper(),
                "accounting_status": item_map.get("accounting", "PENDING").upper(),
                "student_affairs_status": item_map.get("student affairs", "PENDING").upper(),
                "date_completed": sc.date_completed.isoformat() if sc.date_completed else "",
            })

        # 1. CSV Format
        if export_format == "csv":
            response = HttpResponse(content_type="text/csv")
            response["Content-Disposition"] = 'attachment; filename="registrar_clearance_report.csv"'
            writer = csv.writer(response)
            writer.writerow(["Student ID", "Name", "Program", "Year Level", "Overall Status", "Library", "Accounting", "Student Affairs", "Date Completed"])
            for r in rows:
                writer.writerow([r["student_id"], r["name"], r["program"], r["year_level"], r["overall_status"], r["library_status"], r["accounting_status"], r["student_affairs_status"], r["date_completed"]])
            return response

        # 2. XML Format
        elif export_format == "xml":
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

        # 3. JSON Format (Default)
        return Response({
            "term": "1S 2026-2027",
            "total": len(rows),
            "masked_ids": should_mask,
            "data": rows,
        })


class PublicSlipVerificationView(APIView):
    """
    R15: Public QR verification endpoint to validate clearance slip authenticity.
    """
    permission_classes = [AllowAny]

    def get(self, request, token):
        signer = SlipSigner()
        
        # Check if full HMAC token (id.uuid.sig) or UUID
        if "." in token:
            ok, payload_or_err = signer.verify_signed_token(token)
            if not ok:
                return Response({"valid": False, "error": payload_or_err}, status=status.HTTP_400_BAD_REQUEST)
            uuid_str = payload_or_err["verification_token"]
        else:
            uuid_str = token

        try:
            sc = StudentClearance.objects.select_related("student__program").prefetch_related("items__requirement").get(
                verification_token=uuid_str
            )
            serializer = HubStudentClearanceSerializer(sc)
            return Response({
                "valid": True,
                "verified_at": sc.date_completed,
                "clearance": serializer.data,
            })
        except StudentClearance.DoesNotExist:
            return Response({"valid": False, "error": "Clearance slip token not found in registry."}, status=status.HTTP_404_NOT_FOUND)


class RejectLogListView(APIView):
    """
    R9: Returns rejected records log.
    """
    permission_classes = [AllowAny]

    def get(self, request):
        logs = ImportRejectLog.objects.all()
        source = request.query_params.get("source")
        if source:
            logs = logs.filter(source=source.lower())
        serializer = ImportRejectLogSerializer(logs, many=True)
        return Response({
            "total_rejected": logs.count(),
            "results": serializer.data,
        })
