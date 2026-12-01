# Data Mapping Specification: DNSC e-Clearance Hub (IT312 Track A)

**Course:** IT312 — Systems Integration and Architecture  
**Checkpoint:** Week 15 — Design Checkpoint (Requirement R9)  
**Target Schema:** Unified DNSC Clearance Schema (`Student`, `StudentClearance`, `StudentClearanceItem`, `ImportRejectLog`)  

---

## 1. Target Common Clearance Schema

All external office data sources are normalized into the following relational target models in Django:

| Target Table | Key Fields | Purpose |
| :--- | :--- | :--- |
| `students` (`Student`) | `s_studentID` (`YYYY-XXXXX`), `s_fname`, `s_lname`, `s_mname`, `program` (FK), `s_lvl` (`1-5`), `s_status` (`enrolled` \| `loa`) | Official master record synced from Registrar API. |
| `student_clearances` (`StudentClearance`) | `student` (FK), `clearance_type` (FK), `status` (`pending` \| `in_progress` \| `completed`), `verification_token` (UUIDv4), `date_completed` | Overall clearance state per student per term. |
| `student_clearance_items` (`StudentClearanceItem`) | `student_clearance` (FK), `requirement` (`Library`, `Accounting`, `Student Affairs`, `Registrar`), `status` (`pending` \| `cleared` \| `has_issue`), `amount_due`, `remarks`, `cleared_at`, `cleared_by_user` | Normalized per-office status (`CLEARED` = `cleared`, `HOLD` = `has_issue`). |
| `hub_import_reject_logs` (`ImportRejectLog`) | `source` (`library` \| `accounting`), `batch_file`, `record_identifier`, `raw_payload`, `reject_reason`, `created_at` | Audit trail of every rejected dirty record. |

---

## 2. Source 1: Registrar REST API (`JSON` Masterlist)

* **Endpoint:** `GET /api/v1/students?page={n}&size={1..20}` (Header: `X-API-Key`)
* **Role:** Authoritative masterlist. Every Library and Accounting record must match an existing `s_studentID` pulled from this source.

| Source Field (`JSON`) | Target Field (`Student`) | Transformation / Normalization Rule | Reject / Error Condition |
| :--- | :--- | :--- | :--- |
| `student_id` | `Student.s_studentID` | Trim whitespace; match `^\d{4}-\d{5}$` | Missing or invalid format; logged as sync error. |
| `last_name` | `Student.s_lname` | Trim string, store as mixed case | Empty `last_name`. |
| `first_name` | `Student.s_fname` | Trim string, store as mixed case | Empty `first_name`. |
| `middle_initial` | `Student.s_mname` | Trim string (nullable/optional) | None. |
| `program_code` / `program_name` | `Program.acronym` / `Program.name` -> `Student.program` | `get_or_create` `Program` linked to DNSC institute (`AGRI`, `CRIM`, `EDMATH`, `IS`, `IT`) | Missing `program_code`. |
| `year_level` | `Student.s_lvl` | Cast to positive integer (`1`–`5`) | Non-integer or `< 1`. |
| `email` | `User.email` (when account linked) | Lowercase string | None (optional during sync). |
| `status` | `Student.s_status` | Map `"ENROLLED"` $\rightarrow$ `"enrolled"`; `"LOA"` $\rightarrow$ `"loa"` | Unknown status defaults or flags warning; `LOA` preserved and flagged on clearance payloads. |

---

## 3. Source 2: Library Nightly Export (`XML`)

* **File Pattern:** `drop_folder/library_export_YYYY-MM-DD.xml` + `.manifest.json`
* **Pre-Parse Security Gate (R14):** Must pass HMAC-SHA256 manifest signature verification, file SHA-256 hash match, and nonce replay check before any `<borrower>` element is parsed.
* **Target Office Item:** `ClearanceRequirement(name="Library")`

| Source Field (`XML`) | Target Field | Transformation / Mapping Rule | Reject Condition (Logged to `ImportRejectLog`) |
| :--- | :--- | :--- | :--- |
| `<borrower card="...">` | `record_identifier` & batch uniqueness | Track `card` in `seen_cards` set per batch | Duplicate `card` attribute within the same XML export. |
| `<studentNo>` | Lookup `Student.s_studentID` | Trim string; validate regex `^\d{4}-\d{5}$`; ensure unique per batch | 1. Malformed ID (e.g., `2026-1234` in `LIB-0027`).<br>2. Duplicate `studentNo` in same batch (e.g., `2023-59928` in `LIB-0029`).<br>3. Not found in Registrar masterlist (e.g., `2025-77777` in `LIB-0026`, `2024-99999` in `LIB-0028`). |
| `<name>` | Validation check | Trim; match `"LAST, First M."` regex `^[A-Z\s\-]+,\s+[A-Za-z\s]+(\s+[A-Z]\.?)?$` | Missing comma or invalid format (e.g., `PASCUAL Ramil` in `LIB-0026`). |
| `<program>` | Validation check | Uppercase; check membership in known DNSC/Library codes (`BSA`, `AGRI`, `BSCRIM`, `CRIM`, `BSED-MATH`, `EDMATH`, `BSIS`, `IS`, `BSIT`, `IT`) | Unknown program code (e.g., `BSHM` in `LIB-0028`). |
| `<yearLevel>` | Validation check | Parse integer if provided | Non-integer year level. |
| `<lastBorrowed>` | Date validation | If non-empty, parse strictly against `%m/%d/%Y` or `%d/%m/%Y` calendar rules | Impossible calendar date or malformed string (e.g., `31/09/2026` in `LIB-0028` — Sept has 30 days). |
| `<unreturnedBooks>` | `StudentClearanceItem.status` & `remarks` | Cast to `int`; if `> 0`, forces `HAS_ISSUE` (`HOLD`) | Non-integer or negative count (`< 0`). |
| `<unpaidFines>` | `StudentClearanceItem.amount_due` & `status` | Cast to `Decimal`; if `> 0.00` (or `unreturnedBooks > 0`), set `HAS_ISSUE` (`HOLD`) with `amount_due = unpaidFines` and descriptive `remarks`; if both are `0`, set `CLEARED` | Non-numeric string or negative fine (`< 0.00`, e.g., `-5.00` in `LIB-0029`). |

### Starter Kit Anomalies Caught by Library Mapping (`library_export_2026-11-20.xml`)
- **`LIB-0026` (`2025-77777`):** Rejected — invalid name format (`PASCUAL Ramil`) and not in Registrar masterlist.
- **`LIB-0027` (`2026-1234`):** Rejected — malformed student number (4 suffix digits instead of 5).
- **`LIB-0028` (`2024-99999`):** Rejected — unknown program (`BSHM`), impossible date (`31/09/2026`), and not in Registrar masterlist.
- **`LIB-0029` (`2023-59928`):** Rejected — duplicate borrower for student `2023-59928` and negative fine (`-5.00`).

---

## 4. Source 3: Accounting / Cashier Daily Export (`CSV`)

* **File Pattern:** `drop_folder/accounting_balances_YYYY-MM-DD.csv` + `.manifest.json`
* **Pre-Parse Security Gate (R14):** Must pass HMAC-SHA256 manifest signature, SHA-256 file hash (catches `tamper_tests/accounting_balances_2026-11-20.csv` where `2024-46072` balance was altered to `0.00`), and nonce replay check.
* **Target Office Item:** `ClearanceRequirement(name="Accounting")`

| Source Column (`CSV`) | Target Field | Transformation / Mapping Rule | Reject Condition (Logged to `ImportRejectLog`) |
| :--- | :--- | :--- | :--- |
| Row Structure | CSV parser check | Expect exactly 7 columns (`StudentNo,Name,Term,Assessed,Paid,Balance,LastPaymentDate`) | `len(row) < 7` (insufficient/corrupted columns). |
| `StudentNo` | Lookup `Student.s_studentID` | Trim whitespace; verify exists in Registrar masterlist | Student ID not in Registrar masterlist (e.g., `2023-55555` `"Ghost, Student"` in row 42). |
| `Name` | Reference check | Trim quoted `"Last, First"` string | Empty name on malformed row. |
| `Term` | Term reference | Trim string (e.g., `1S 2026-2027`) | None. |
| `Assessed`, `Paid` | Validation check | Strip quotes and thousands separators (`,`), e.g. `"10,450.50"` $\rightarrow$ `10450.50` | Non-numeric values when validated (e.g., `abc` in row 43). |
| `Balance` | `StudentClearanceItem.amount_due` & `status` | Strip quotes and `,`; parse `Decimal`.<br>• If `Balance == 0.00` $\rightarrow$ `CLEARED`, `remarks="Account fully settled."`<br>• If `Balance > 0.00` $\rightarrow$ `HAS_ISSUE` (`HOLD`), `amount_due=Balance`, `remarks="Outstanding cashier balance: Php {Balance:,.2f}"` | 1. Non-numeric balance (e.g., `x` in row 43).<br>2. Negative balance (`< 0.00`). |
| `LastPaymentDate` | Date validation | Empty string `""` is **allowed** (means unpaid/no payment yet). If non-empty, parse strictly as `%Y-%m-%d` | Invalid calendar date (e.g., `2026-13-01` in row 43). |

### Starter Kit Anomalies Caught by Accounting Mapping (`accounting_balances_2026-11-20.csv`)
- **Rows with `"10,450.50"` & empty `LastPaymentDate` (e.g., `2025-93355`):** Accepted! Commas stripped cleanly to `10450.50`; empty date allowed; item set to `HOLD` with `amount_due = 10450.50`.
- **Row 42 (`2023-55555`, `"Ghost, Student"`):** Rejected — student not in Registrar masterlist.
- **Row 43 (`2024-45481`, `dup row`, `abc`, `x`, `2026-13-01`):** Rejected — non-numeric balance (`x`) and invalid month in date (`2026-13-01`).
- **Tampered File (`tamper_tests/accounting_balances_2026-11-20.csv`):** Rejected before row parsing because SHA-256 hash does not match `.manifest.json`.

---

## 5. Source 4: Student Affairs (`Hub Web Form` — Groups Only)

* **Origin:** Manual entry by authenticated Student Affairs staff via the Hub REST API (`PATCH /api/v1/hub/clearance/{item_id}/hold/` or `/clear/`).
* **Target Office Item:** `ClearanceRequirement(name="Student Affairs")`

| Input Field (`JSON`) | Target Field | Transformation / Validation Rule | Reject Condition (`400 Bad Request`) |
| :--- | :--- | :--- | :--- |
| `remarks` | `StudentClearanceItem.remarks` | Trim string; max 500 chars | Mandatory for `hold` (empty remarks rejected with `400`). |
| `amount_due` | `StudentClearanceItem.amount_due` | Parse non-negative `Decimal` (`>= 0.00`, max 2 decimals) | Negative or non-numeric value. |
| Action (`hold` / `clear`) | `StudentClearanceItem.status` & `AuditLog` | `hold` $\rightarrow$ `has_issue`; `clear` $\rightarrow$ `cleared` + `cleared_at` + `cleared_by_user` + `AuditLog` entry | Unauthorized role (`403 Forbidden`). |

---

## 6. Outbound Registrar Report Mapping (`CSV`, `JSON`, `XML` — R10 & R16)

| Target Export Field | Source Model Path | Transformation & Masking Rule (R16) |
| :--- | :--- | :--- |
| `student_id` | `Student.s_studentID` | Masked when `mask_id=true` (default): `YYYY-XXXXX` $\rightarrow$ `YYYY-*****` (e.g., `2023-59928` $\rightarrow$ `2023-*****`). |
| `name` | `Student.s_lname`, `Student.s_fname` | Formatted as `"{s_lname}, {s_fname}"`. |
| `program` | `Student.program.acronym` | String acronym (e.g., `IT`, `EDMATH`). |
| `year_level` | `Student.s_lvl` | Integer (`1`–`4`). |
| `student_status` | `Student.s_status` | Uppercase (`ENROLLED`, `LOA`). |
| `overall_status` | `StudentClearance.status` | Uppercase (`PENDING`, `IN_PROGRESS`, `COMPLETED`). |
| `library_status` | Item(`Library`).status | Uppercase (`PENDING`, `CLEARED`, `HAS_ISSUE`). |
| `accounting_status` | Item(`Accounting`).status | Uppercase (`PENDING`, `CLEARED`, `HAS_ISSUE`). |
| `student_affairs_status` | Item(`Student Affairs`).status | Uppercase (`PENDING`, `CLEARED`, `HAS_ISSUE`). |
| `date_completed` | `StudentClearance.date_completed` | ISO-8601 timestamp or `""` if incomplete. |
