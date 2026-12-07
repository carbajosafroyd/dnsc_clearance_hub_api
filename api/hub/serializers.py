import re
from decimal import Decimal
from rest_framework import serializers
from api.audits.models import AuditLog
from api.clearance.models import StudentClearance, StudentClearanceItem
from api.hub.models import ImportRejectLog, ProcessedManifest
from api.students.models import Student


class HubClearanceItemSerializer(serializers.ModelSerializer):
    office_name = serializers.CharField(source="requirement.name", read_only=True)
    sequence = serializers.IntegerField(source="requirement.order_sequence", read_only=True)

    class Meta:
        model = StudentClearanceItem
        fields = ["id", "office_name", "sequence", "status", "amount_due", "remarks", "cleared_at"]


class HubStudentClearanceSerializer(serializers.ModelSerializer):
    student_id = serializers.CharField(source="student.s_studentID", read_only=True)
    student_name = serializers.SerializerMethodField()
    program = serializers.CharField(source="student.program.acronym", read_only=True)
    year_level = serializers.IntegerField(source="student.s_lvl", read_only=True)
    student_status = serializers.CharField(source="student.s_status", read_only=True)
    items = HubClearanceItemSerializer(many=True, read_only=True)

    class Meta:
        model = StudentClearance
        fields = [
            "id",
            "student_id",
            "student_name",
            "program",
            "year_level",
            "student_status",
            "status",
            "verification_token",
            "date_completed",
            "items",
        ]

    def get_student_name(self, obj) -> str:
        return f"{obj.student.s_lname}, {obj.student.s_fname}"


class HubGenericPayloadSerializer(serializers.Serializer):
    """Generic JSON response schema for drf-spectacular OpenAPI documentation."""
    pass


class DropFolderUploadSerializer(serializers.Serializer):
    """R11 & R14: Allow-list validation for cloud/UI drop-folder file uploads."""
    MAX_DATA_BYTES = 5 * 1024 * 1024
    MAX_MANIFEST_BYTES = 1 * 1024 * 1024

    data_file = serializers.FileField()
    manifest_file = serializers.FileField()

    def validate_data_file(self, value):
        name_lower = value.name.lower()
        if not (name_lower.endswith(".csv") or name_lower.endswith(".xml")):
            raise serializers.ValidationError("Only .csv and .xml export files are allowed.")
        if value.size > self.MAX_DATA_BYTES:
            raise serializers.ValidationError("Data file exceeds 5 MB limit.")
        return value

    def validate_manifest_file(self, value):
        if not value.name.lower().endswith(".json"):
            raise serializers.ValidationError("Manifest file must be a .json file.")
        if value.size > self.MAX_MANIFEST_BYTES:
            raise serializers.ValidationError("Manifest file exceeds 1 MB limit.")
        return value


class OfficeHoldInputSerializer(serializers.Serializer):
    """R11: Allow-list input validation for placing a clearance hold."""
    remarks = serializers.CharField(required=True, allow_blank=False, trim_whitespace=True, max_length=500)
    amount_due = serializers.DecimalField(
        required=False,
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.00"),
        default=Decimal("0.00"),
    )


class OfficeClearInputSerializer(serializers.Serializer):
    """R11: Allow-list input validation for clearing a requirement."""
    remarks = serializers.CharField(
        required=False,
        allow_blank=True,
        trim_whitespace=True,
        max_length=500,
        default="Signed off by office staff.",
    )


class ImportRejectLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImportRejectLog
        fields = "__all__"


class ProcessedManifestSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProcessedManifest
        fields = "__all__"


class HubAuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = [
            "id",
            "system",
            "entity_type",
            "entity_id",
            "action",
            "actor_type",
            "actor_id",
            "old_values",
            "new_values",
            "created_at",
        ]


class ManualStudentCreateSerializer(serializers.Serializer):
    """R11, R12: Allow-list input validation for creating a student + User outside Registrar sync."""
    student_id = serializers.RegexField(
        regex=r"^\d{4}-\d{5}$",
        max_length=10,
        error_messages={"invalid": "student_id must follow YYYY-NNNNN format (e.g. 2026-12345)."},
    )
    first_name = serializers.CharField(max_length=100, trim_whitespace=True)
    last_name = serializers.CharField(max_length=100, trim_whitespace=True)
    middle_initial = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    program_code = serializers.RegexField(
        regex=r"^[A-Za-z0-9-]{2,20}$",
        max_length=20,
        error_messages={"invalid": "program_code must be 2-20 alphanumeric/hyphen characters."},
    )
    program_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    year_level = serializers.IntegerField(min_value=1, max_value=6, default=1)
    status = serializers.ChoiceField(
        choices=Student.StudentStatus.choices,
        default=Student.StudentStatus.ENROLLED,
    )
    email = serializers.EmailField(required=False, allow_blank=True)
    password = serializers.CharField(min_length=8, max_length=128, write_only=True)

    def validate_student_id(self, value):
        if Student.objects.filter(s_studentID=value).exists():
            raise serializers.ValidationError(f"Student {value} already exists.")
        return value


class ProvisionStudentAccountsSerializer(serializers.Serializer):
    """R11, R12: Allow-list input validation for batch-provisioning student login accounts."""
    password = serializers.CharField(min_length=8, max_length=128, required=False, write_only=True)
