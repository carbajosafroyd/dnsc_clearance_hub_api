import re
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from datetime import datetime
from pathlib import Path
from api.students.models import Student
from api.hub.models import ImportRejectLog
from api.hub.services.hub_clearance_service import update_office_clearance

VALID_PROGRAM_CODES = {"BSA", "AGRI", "BSCRIM", "CRIM", "BSED-MATH", "EDMATH", "BSIS", "IS", "BSIT", "IT"}
STUDENT_ID_REGEX = re.compile(r"^\d{4}-\d{5}$")
NAME_FORMAT_REGEX = re.compile(r"^[A-Z\s\-]+,\s+[A-Za-z\s]+(\s+[A-Z]\.?)?$")


class LibraryXmlImporter:
    """
    R9: Parses and maps Library XML export to common clearance schema.
    Detects and logs all deliberate data anomalies to ImportRejectLog.
    """

    def __init__(self, xml_file_path: str):
        self.file_path = Path(xml_file_path)
        self.batch_filename = self.file_path.name
        self.seen_cards = set()
        self.seen_students = set()

    def process(self):
        tree = ET.parse(self.file_path)
        root = tree.getroot()

        valid_count = 0
        reject_count = 0

        for borrower in root.findall("borrower"):
            card = borrower.attrib.get("card", "")
            raw_xml = ET.tostring(borrower, encoding="unicode").strip()

            name = (borrower.findtext("name") or "").strip()
            student_no = (borrower.findtext("studentNo") or "").strip()
            program = (borrower.findtext("program") or "").strip()
            last_borrowed = (borrower.findtext("lastBorrowed") or "").strip()
            unreturned_str = (borrower.findtext("unreturnedBooks") or "0").strip()
            unpaid_str = (borrower.findtext("unpaidFines") or "0.00").strip()

            rejection_reason = None

            # Check 1: Card uniqueness
            if card in self.seen_cards:
                rejection_reason = f"Duplicate borrower card ID: {card}"
            self.seen_cards.add(card)

            # Check 2: Duplicate student in batch
            if not rejection_reason and student_no in self.seen_students:
                rejection_reason = f"Duplicate borrower record for student {student_no}"
            self.seen_students.add(student_no)

            # Check 3: Student number format (YYYY-XXXXX)
            if not rejection_reason and not STUDENT_ID_REGEX.match(student_no):
                rejection_reason = f"Malformed student number: '{student_no}' (must be YYYY-XXXXX)"

            # Check 4: Name format ("LAST, First M.")
            if not rejection_reason and not NAME_FORMAT_REGEX.match(name):
                rejection_reason = f"Invalid name format: '{name}' (must be 'LAST, First M.')"

            # Check 5: Known program code
            if not rejection_reason and program.upper() not in VALID_PROGRAM_CODES:
                rejection_reason = f"Unknown program code: '{program}'"

            # Check 6: Valid date format (MM/DD/YYYY or DD/MM/YYYY)
            if not rejection_reason and last_borrowed:
                date_valid = False
                for fmt in ("%m/%d/%Y", "%d/%m/%Y"):
                    try:
                        datetime.strptime(last_borrowed, fmt)
                        date_valid = True
                        break
                    except ValueError:
                        pass
                if not date_valid:
                    rejection_reason = f"Impossible/malformed last borrowed date: '{last_borrowed}'"

            # Check 7: Non-negative fines & integer unreturned books
            if not rejection_reason:
                try:
                    fines = Decimal(unpaid_str)
                    if fines < Decimal("0.00"):
                        rejection_reason = f"Negative unpaid fines amount: {fines}"
                except InvalidOperation:
                    rejection_reason = f"Non-numeric unpaid fines amount: '{unpaid_str}'"

            if not rejection_reason:
                try:
                    unreturned = int(unreturned_str)
                    if unreturned < 0:
                        rejection_reason = f"Negative unreturned books count: {unreturned}"
                except ValueError:
                    rejection_reason = f"Non-integer unreturned books count: '{unreturned_str}'"

            # Check 8: Existence in Registrar masterlist
            if not rejection_reason:
                if not Student.objects.filter(s_studentID=student_no).exists():
                    rejection_reason = f"Student {student_no} not found in Registrar masterlist"

            # Route to Rejection or Approval
            if rejection_reason:
                ImportRejectLog.objects.create(
                    source="library",
                    batch_file=self.batch_filename,
                    record_identifier=f"{card} ({student_no})",
                    raw_payload=raw_xml,
                    reject_reason=rejection_reason,
                )
                reject_count += 1
            else:
                is_cleared = (unreturned == 0 and fines == Decimal("0.00"))
                remarks = "Cleared with library." if is_cleared else f"Unreturned books: {unreturned}. Unpaid fines: Php {fines:.2f}"
                update_office_clearance(
                    student_id=student_no,
                    office_name="Library",
                    is_cleared=is_cleared,
                    amount_due=fines,
                    remarks=remarks,
                )
                valid_count += 1

        return {
            "source": "library",
            "total_records": len(root),
            "valid_records": valid_count,
            "rejected_records": reject_count,
        }
