from rest_framework import serializers
from api.clearance.models import StudentClearance, StudentClearanceItem
from api.students.models import Student
from api.hub.models import ImportRejectLog, ClearanceDeadline, ProcessedManifest
from api.hub.security.masking import mask_student_id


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

    def get_student_name(self, obj):
        return f"{obj.student.s_lname}, {obj.student.s_fname}"


class ImportRejectLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImportRejectLog
        fields = "__all__"


class ProcessedManifestSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProcessedManifest
        fields = "__all__"
