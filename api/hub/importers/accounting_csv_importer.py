import csv
from decimal import Decimal, InvalidOperation
from datetime import datetime
from pathlib import Path
from api.students.models import Student
from api.hub.models import ImportRejectLog
from api.hub.services.hub_clearance_service import update_office_clearance


class AccountingCsvImporter:
    """
    R9: Parses and maps Accounting CSV export to common clearance schema.
    Detects and logs all deliberate data anomalies to ImportRejectLog.
    """

    def __init__(self, csv_file_path: str):
        self.file_path = Path(csv_file_path)
        self.batch_filename = self.file_path.name

    def process(self):
        valid_count = 0
        reject_count = 0
        total_rows = 0

        with open(self.file_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            header = next(reader, None)

            for row_idx, row in enumerate(reader, start=2):
                if not row or not any(field.strip() for field in row):
                    continue
                total_rows += 1
                raw_line = ",".join(f'"{c}"' if "," in c else c for c in row)

                # Expect columns: StudentNo, Name, Term, Assessed, Paid, Balance, LastPaymentDate
                if len(row) < 7:
                    ImportRejectLog.objects.create(
                        source="accounting",
                        batch_file=self.batch_filename,
                        record_identifier=f"Row {row_idx}",
                        raw_payload=raw_line,
                        reject_reason=f"Insufficient columns in row (expected 7, found {len(row)})",
                    )
                    reject_count += 1
                    continue

                student_no = row[0].strip()
                name = row[1].strip()
                term = row[2].strip()
                assessed_str = row[3].strip()
                paid_str = row[4].strip()
                balance_str = row[5].strip()
                payment_date_str = row[6].strip()

                rejection_reason = None

                # Check 1: Existence in Registrar masterlist
                if not Student.objects.filter(s_studentID=student_no).exists():
                    rejection_reason = f"Student {student_no} not found in Registrar masterlist (Ghost student)"

                # Check 2: Parse balance and amounts (strip thousands commas)
                cleaned_balance = balance_str.replace(",", "")
                try:
                    balance = Decimal(cleaned_balance)
                    if balance < Decimal("0.00"):
                        rejection_reason = f"Negative balance amount: {balance}"
                except (InvalidOperation, ValueError):
                    rejection_reason = f"Non-numeric balance amount: '{balance_str}'"

                # Check 3: Validate Payment Date if given
                if not rejection_reason and payment_date_str:
                    try:
                        datetime.strptime(payment_date_str, "%Y-%m-%d")
                    except ValueError:
                        rejection_reason = f"Invalid last payment date format: '{payment_date_str}' (expected YYYY-MM-DD)"

                # Route to Rejection or Clearance Update
                if rejection_reason:
                    ImportRejectLog.objects.create(
                        source="accounting",
                        batch_file=self.batch_filename,
                        record_identifier=f"{student_no} (Row {row_idx})",
                        raw_payload=raw_line,
                        reject_reason=rejection_reason,
                    )
                    reject_count += 1
                else:
                    is_cleared = (balance == Decimal("0.00"))
                    remarks = "Account fully settled." if is_cleared else f"Outstanding cashier balance: Php {balance:,.2f}"
                    update_office_clearance(
                        student_id=student_no,
                        office_name="Accounting",
                        is_cleared=is_cleared,
                        amount_due=balance,
                        remarks=remarks,
                    )
                    valid_count += 1

        return {
            "source": "accounting",
            "total_records": total_rows,
            "valid_records": valid_count,
            "rejected_records": reject_count,
        }
