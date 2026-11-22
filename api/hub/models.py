from django.db import models
from core.BaseModel import TimeStampedModel


class ProcessedManifest(TimeStampedModel):
    """
    R14: Tracks all processed HMAC-signed manifests to prevent replay attacks.
    """
    source = models.CharField(max_length=50)  # 'library' | 'accounting'
    filename = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)
    nonce = models.CharField(max_length=64, unique=True, db_index=True)
    record_count = models.IntegerField()
    status = models.CharField(max_length=20, default="processed")

    class Meta:
        db_table = "hub_processed_manifests"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.source} - {self.filename} ({self.nonce[:8]})"


class ImportRejectLog(TimeStampedModel):
    """
    R9: Persists rejected dirty records from Library XML and Accounting CSV.
    """
    source = models.CharField(max_length=50)  # 'library' | 'accounting'
    batch_file = models.CharField(max_length=255)
    record_identifier = models.CharField(max_length=100, null=True, blank=True)
    raw_payload = models.TextField()
    reject_reason = models.TextField()

    class Meta:
        db_table = "hub_import_reject_logs"
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.source.upper()}] {self.record_identifier}: {self.reject_reason[:50]}"


class ClearanceDeadline(TimeStampedModel):
    """
    R6: Stores clearance deadline calculated using Nager.Date Philippine public holidays.
    """
    academic_year = models.CharField(max_length=20, default="2026-2027")
    semester = models.CharField(max_length=20, default="1st Semester")
    working_days = models.PositiveIntegerField(default=10)
    start_date = models.DateField()
    deadline_date = models.DateField()
    observed_holidays = models.JSONField(default=list)

    class Meta:
        db_table = "hub_clearance_deadlines"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Deadline {self.deadline_date} ({self.academic_year} {self.semester})"
