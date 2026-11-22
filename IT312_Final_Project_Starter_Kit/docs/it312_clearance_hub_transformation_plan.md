# IT312 DNSC e-Clearance Hub: Transformation Plan & Group Roadmap

## 1. Executive Summary & Feasibility Assessment

### 1.1 Is It Possible and Doable?
**Yes, 100% doable and highly advantageous.** 
Reusing the current ITELEC3 backend (`e-clearance_system_api` / `dnsc_clearance_hub_api`) provides a massive competitive advantage for your group project. Rather than building authentication, token lifecycles, database structures, PDF slip generation, and audit logging from scratch in four weeks, your group can start from a verified, production-grade foundation and focus directly on the **core IT312 learning objectives: systems integration, data mapping, format conversion, automation scripting, and API consumption**.

### 1.2 Comparison: What We Already Have vs. What Needs to Be Built

| Requirement Area | IT312 Spec (R1–R18) | Current Codebase Status | Effort Needed |
| :--- | :--- | :--- | :--- |
| **Authentication & RBAC** | PBKDF2/bcrypt, JWT/session, 3 roles: Student, Staff, Admin (R12) | **Fully built** (`SimpleJWT`, `User`, `Student`, `rbac`) with versioned password pepper | Minimal (seed IT312 roles & users) |
| **Database Security** | Parameterized queries only, secrets via `.env` (R13) | **Fully built** (Django ORM 100% parameterized, `.env` config) | Zero (ready out of the box) |
| **Audit Logging** | Audit log of sign-offs/holds (who, what, when) (R16) | **Fully built** (`api.audits.models.AuditLog`, `AuditLogService`) | Minimal (integrate with office actions) |
| **Clearance Slip & QR** | Signed token shown as QR / short code verified via API (R15) | **Fully built** (`verification_token` UUIDv4 + Segno Level-H QR code + certificate service) | Add HMAC signature to slip token |
| **Registrar Masterlist API** | Consume mock API with paging, 503 retry, timeouts (R5) | **Missing** (students stored locally; external API not consumed yet) | **To build**: `RegistrarApiClient` |
| **Nager.Date Holiday API** | Calculate deadline skipping weekends & PH holidays (R6) | **Missing** | **To build**: `HolidayClient` & deadline service |
| **HMAC Manifest Verification**| Verify signed manifest, SHA256 file hash, prevent replay (R14) | **Starter reference exists** (`verify_manifest.py`) | **To build**: `ManifestValidator` service |
| **XML / CSV Data Importers** | Adapters for Library XML & Accounting CSV with reject log (R9) | **Missing** | **To build**: Importers + dirty data handling + reject log |
| **Drop Folder Automation** | Watch/process drop folder, log, archive processed files (R1) | **Missing** | **To build**: Automation command & watcher script |
| **Scheduled Hold Summary** | Cron / Task Scheduler summary of students on HOLD per office (R2)| **Missing** | **To build**: `hold_summary` report job |
| **Registrar Report Export** | Multi-format export: CSV, JSON, and XML with masked IDs (R10, R16)| PDF/Excel exist; CSV/JSON/XML clearance report needed | **To build**: Export views + ID masking |
| **Hub REST API** | 8+ clean endpoints with status codes & spec table (R7) | 20+ endpoints exist; need streamlining for IT312 | Expose clean IT312 Hub endpoints |
| **Emerging Tech (2 choices)** | Cloud deploy, PWA, QR slip, AI FAQ, RFID, or Hash ledger (R4) | QR Slip + Cloud Deploy already pre-architected | Document & polish for Week 15 checkpoint |
| **Testing Suite** | 20+ test cases across mapping, APIs, and security (R17) | Tests exist for core; need specific IT312 test suite | **To build**: 20+ automated test cases |

---

## 2. User Review Required & Critical Decisions

> [!IMPORTANT]
> **Instructor Alignment on Tech Stack (Week 14 Requirement):**  
> The course syllabus states: *"Recommended stack: Python 3 with Flask or FastAPI and SQLite. Another stack needs instructor approval in Week 14."*  
> Because our project is built in **Python 3 with Django REST Framework (DRF)**, you must notify your instructor during the Week 14 kick-off.  
> **Recommended message to instructor:**  
> *"Sir/Ma'am, for our Track A DNSC e-Clearance Hub, our group is using Python 3 with Django REST Framework and SQLite. We chose DRF because of its enterprise-grade serialization (allow-list validation for R11), built-in PBKDF2 password hashing with salted peppers (R12), and ORM parameterized queries (R13)."*  
> *(Instructors almost universally approve this because Django REST Framework is the standard enterprise Python REST framework).*

> [!WARNING]
> **Database Configuration: Switching to SQLite for Zero-Friction Group Collaboration:**  
> The existing project defaults to MySQL, which requires XAMPP MySQL running, creating a database, and compiling `mysqlclient` on Windows.  
> We should configure `USE_SQLITE=True` as default for local development. SQLite is completely file-based (`db.sqlite3`), zero setup for your groupmates, and explicitly recommended by the course syllabus!

> [!CAUTION]
> **Git History & Individual Grading Warning:**  
> Page 4 & 9 of the course specification states:  
> *"Every group member owns one role and must commit their own code. The instructor checks the Git history... A member with no commits in their role gets 0 for the individual score."*  
> Because you disconnected this repo from your old project, **do not write all the code alone under your Git username**. Each group member must clone the new repo, configure their Git name/email, and push commits for the files assigned to their specific role.

---

## 3. Architecture & Data Flow

```mermaid
flowchart TD
    subgraph External_Offices["External Systems & Upstream Data (The 4 Offices)"]
        REG["Registrar Mock REST API\n(Port 8001 / JSON / Masterlist)"]
        LIB["Library Shared Drop Folder\n(library_export_*.xml + manifest)"]
        ACC["Accounting Shared Drop Folder\n(accounting_balances_*.csv + manifest)"]
        SA["Student Affairs\n(Hub Web Form Manual Entry)"]
        NAGER["Nager.Date Public API\n(Philippine Public Holidays 2026)"]
    end

    subgraph Automation_Layer["Automation & Secure Exchange (M1 & M4)"]
        WATCH["Automation Script (R1)\n(drop_folder watcher & archiver)"]
        SCHED["Scheduler (R2)\n(Daily students on HOLD summary)"]
        HMAC_CHECK["Manifest Validator (R14)\n(HMAC-SHA256, sha256 hash, replay check)"]
    end

    subgraph Hub_Backend["DNSC e-Clearance Hub Core API (Django REST Framework + SQLite)"]
        subgraph Importers["Mappers & Adapters (R9)"]
            IMP_LIB["Library XML Adapter\n(Validates dirty data & reject log)"]
            IMP_ACC["Accounting CSV Adapter\n(Validates dirty data & reject log)"]
            REJECT_LOG[("Import Reject Log")]
        end

        subgraph Integration_Clients["External API Clients (R5, R6)"]
            REG_CLIENT["Registrar API Client\n(Paging, 503 retry, timeouts)"]
            HOL_CLIENT["Holiday Deadline Service\n(Skips weekends & PH holidays)"]
        end

        subgraph Database["Hub Persistence Layer (R13)"]
            DB_STUDENTS[("Student Masterlist")]
            DB_CLEARANCE[("Clearance Records\nper Office & Overall")]
            DB_AUDIT[("Audit Log\n(Sign-offs & Holds)")]
            DB_MANIFESTS[("Processed Nonces\n(Replay Protection)")]
        end

        subgraph Hub_API["Hub REST API Endpoints (R7)"]
            API_AUTH["/api/v1/auth/* (R12)"]
            API_STUDENT["/api/v1/students/* (R7)"]
            API_OFFICE["/api/v1/clearance/offices/* (R7)"]
            API_EXPORT["/api/v1/clearance/reports/*\n(CSV, JSON, XML) (R10, R16)"]
            API_VERIFY["/api/v1/clearance/verify/{token}/\n(Public QR Verification) (R15)"]
        end
    end

    subgraph Clients["Frontend Clients (R8)"]
        UI_STUDENT["Student Portal\n(Check status, view QR slip)"]
        UI_STAFF["Office Staff Dashboard\n(Sign off / Hold with reasons)"]
        UI_ADMIN["Admin / Registrar Portal\n(Sync masterlist, export reports)"]
    end

    REG -->|R5: Polled JSON Masterlist| REG_CLIENT --> DB_STUDENTS
    LIB --> WATCH
    ACC --> WATCH
    WATCH --> HMAC_CHECK --> Importers
    IMP_LIB -->|Clean Records| DB_CLEARANCE
    IMP_ACC -->|Clean Records| DB_CLEARANCE
    IMP_LIB -->|Invalid Records| REJECT_LOG
    IMP_ACC -->|Invalid Records| REJECT_LOG
    SA -->|Manual Sign-off / Hold| API_OFFICE --> DB_CLEARANCE
    NAGER -->|PH Holidays| HOL_CLIENT
    DB_CLEARANCE --> SCHED -->|Daily Summary| UI_STAFF
    DB_CLEARANCE --> API_EXPORT
    API_STUDENT --> UI_STUDENT
    API_OFFICE --> UI_STAFF
    API_EXPORT --> UI_ADMIN
```

---

## 4. Group Delegation & File Ownership Matrix

To guarantee maximum score for all 4–5 members during the instructor's Git audit and individual Q&A demo, here is the exact role distribution:

| Role | Member Name (Placeholders) | Assigned Requirements | Files & Modules Owned |
| :--- | :--- | :--- | :--- |
| **1. Project Lead / Solution Architect** | Group Lead (You) | R3, R4, Schedule, Final Presentation | `docs/solution_design.md`, `README.md`, System architecture, Docker/Cloud deployment, QR slip integration |
| **2. API Developer** | Group Member 2 | R5, R6, R7 | `api/hub/clients/registrar_client.py`, `api/hub/clients/holiday_client.py`, `api/hub/views.py`, `api/hub/urls.py`, API Spec doc |
| **3. Data Integration Engineer** | Group Member 3 | R1, R2, R9, R10 | `api/hub/importers/xml_importer.py`, `api/hub/importers/csv_importer.py`, `api/hub/exports/report_exporter.py`, `api/hub/management/commands/process_drop_folder.py`, `api/hub/management/commands/generate_hold_summary.py` |
| **4. Security Engineer** | Group Member 4 | R11, R12, R13, R14, R15, R16 | `api/hub/security/manifest_validator.py`, `api/hub/security/slip_signer.py`, `api/hub/security/masking.py`, `api/hub/models.py` (RejectLog, Manifest), Security test cases |
| **5. Frontend / QA Developer** (or shared by Lead in a group of 4) | Group Member 5 | R8, R17 | Frontend Client repository (React/Vite/Tailwind), `api/hub/tests/` (20+ automated test cases), Test evidence documentation |

---

## 5. Proposed Changes: Component-by-Component

### Component 1: Environment & Settings (`config/settings/`)
Make SQLite the out-of-the-box zero-setup database while keeping production MySQL compatibility.

#### [MODIFY] `config/settings/local.py`
- Default `USE_SQLITE = True` if not specified in `.env`, eliminating MySQL dependency for local running.
- Add `HMAC_SIGNING_KEY` configuration for drop folder manifest verification.
- Add `REGISTRAR_API_URL` and `REGISTRAR_API_KEY` configurations.

```python
# config/settings/local.py addition
USE_SQLITE = env_bool("USE_SQLITE", "True") # Default to SQLite for seamless portability
if USE_SQLITE:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

REGISTRAR_API_URL = os.getenv("REGISTRAR_API_URL", "http://127.0.0.1:8001/api/v1")
REGISTRAR_API_KEY = os.getenv("REGISTRAR_API_KEY", "it312-dev-key")
DROP_FOLDER_DIR = BASE_DIR / os.getenv("DROP_FOLDER_DIR", "IT312_Final_Project_Starter_Kit/drop_folder")
ARCHIVE_FOLDER_DIR = BASE_DIR / os.getenv("ARCHIVE_FOLDER_DIR", "archive")
HMAC_SECRET_KEY = os.getenv("HMAC_SECRET_KEY", "it312-starter-demo-key-change-me")
```

---

### Component 2: Dedicated Integration Module (`api/hub/`)
Create a clean, dedicated Django app `api.hub` to cleanly encapsulate all IT312 integration logic without cluttering the existing clearance apps.

#### [NEW] `api/hub/models.py`
Data persistence for:
1. `ProcessedManifest`: records manifest nonces, file hashes, and timestamps to prevent replay attacks (R14).
2. `ImportRejectLog`: records rejected records from Library XML and Accounting CSV with detailed failure reasons (R9).
3. `ClearanceDeadline`: stores calculated deadline and PH holidays cache (R6).

```python
# api/hub/models.py
from django.db import models
from core.BaseModel import TimeStampedModel

class ProcessedManifest(TimeStampedModel):
    source = models.CharField(max_length=50) # 'library' | 'accounting'
    filename = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)
    nonce = models.CharField(max_length=64, unique=True, db_index=True)
    record_count = models.IntegerField()
    status = models.CharField(max_length=20, default="processed")

    class Meta:
        db_table = "hub_processed_manifests"

class ImportRejectLog(TimeStampedModel):
    source = models.CharField(max_length=50) # 'library' | 'accounting'
    batch_file = models.CharField(max_length=255)
    record_identifier = models.CharField(max_length=100, null=True, blank=True)
    raw_payload = models.TextField()
    reject_reason = models.TextField()

    class Meta:
        db_table = "hub_import_reject_logs"
```

#### [NEW] `api/hub/clients/registrar_client.py` (R5: API Developer)
- Consumes `http://127.0.0.1:8001/api/v1/students`.
- Handles pagination (`page`, `size`) until `has_next` is false.
- Robust retry on `503 Service Unavailable` with `Retry-After` header parsing.
- Handles timeouts, `401 Unauthorized`, `400 Bad Request`, `404 Not Found`.
- Synchronizes students into local masterlist (`api.students.models.Student`), marking status (`ENROLLED`, `LOA`).

#### [NEW] `api/hub/clients/holiday_client.py` (R6: API Developer)
- Consumes `https://date.nager.at/api/v3/PublicHolidays/2026/PH`.
- Function: `calculate_clearance_deadline(start_date, working_days=10)`:
  - Iterates day by day.
  - Skips Saturdays and Sundays.
  - Skips Philippine public holidays.
  - Returns calculated deadline date.

#### [NEW] `api/hub/security/manifest_validator.py` (R14: Security Engineer)
- Implements HMAC-SHA256 signature verification over canonicalized manifest JSON (keys sorted, separators `(',', ':')` without `signature`).
- Computes SHA-256 hash of incoming data file and compares against manifest.
- Checks `ProcessedManifest` table to reject replayed nonces.

#### [NEW] `api/hub/importers/xml_importer.py` & `csv_importer.py` (R9: Data Integration Engineer)
- **Library XML Importer**:
  - Validates borrower records against Registrar masterlist.
  - Rejects: name format violations, malformed student numbers, unknown program codes (e.g. `BSHM`), invalid dates (`31/09/2026`), negative fines, duplicate cards.
  - For valid records: if `unreturnedBooks > 0` or `unpaidFines > 0`, creates/updates Library clearance item to `HOLD` with reasons and `amount_due`. Otherwise `CLEARED`.
  - Logs every rejected row to `ImportRejectLog`.
- **Accounting CSV Importer**:
  - Strips thousands separators (`"10,450.50"` $\rightarrow$ `Decimal("10450.50")`).
  - Rejects: non-numeric amounts, invalid dates, unknown student numbers not in masterlist.
  - For valid records: if `Balance > 0`, sets Accounting item to `HOLD` with balance and reason. Otherwise `CLEARED`.
  - Logs rejected rows to `ImportRejectLog`.

#### [NEW] `api/hub/automation/` (R1, R2: Data Integration Engineer)
- `process_drop_folder.py` (Django command & automation script):
  - Scans `drop_folder/`.
  - Pairs `.csv` and `.xml` with their `.manifest.json`.
  - Verifies manifest with `ManifestValidator`.
  - Executes appropriate importer.
  - Writes timestamped execution log to `logs/automation_YYYY-MM-DD.log`.
  - Moves processed files to `archive/`.
- `generate_hold_summary.py` (Scheduled job):
  - Generates a breakdown of all students on `HOLD` grouped by office (Library, Accounting, Student Affairs).
  - Exports summary to JSON/text for office coordinators.

#### [NEW] `api/hub/exports/report_exporter.py` & `views.py` (R10, R16: Data Integration & API Dev)
- Endpoints to export the official Registrar clearance report in three formats:
  - `GET /api/v1/hub/reports/clearance/?format=csv`
  - `GET /api/v1/hub/reports/clearance/?format=json`
  - `GET /api/v1/hub/reports/clearance/?format=xml`
- Implements ID masking for public exports: `2023-59928` $\rightarrow$ `2023-*****` or `2***-**928` (R16).

#### [NEW] `api/hub/security/slip_signer.py` (R15: Security Engineer)
- Signs clearance slip token with HMAC secret key.
- Endpoint: `GET /api/v1/hub/verify-slip/{token}/`:
  - Verifies signature.
  - Returns student name, program, completion date, and office sign-offs.

---

### Component 3: Hub REST Endpoints Specification (R7)

The Hub exposes a standardized REST API documented in the project API spec:

| Method | Endpoint | Allowed Role | Purpose |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/login/` | Any | JWT Token authentication (R12) |
| `GET` | `/api/v1/auth/me/` | Authenticated | Current user profile, role, and permissions |
| `POST` | `/api/v1/hub/sync/registrar/` | Admin | Trigger Registrar API masterlist sync (R5) |
| `POST` | `/api/v1/hub/drop-folder/process/` | Admin | Manually trigger drop folder automation (R1) |
| `GET` | `/api/v1/hub/students/` | Staff, Admin | List students with overall clearance status |
| `GET` | `/api/v1/hub/students/{id}/clearance/`| Student (own), Staff, Admin | Detailed status per office (CLEARED / HOLD) |
| `PATCH`| `/api/v1/hub/clearance/{item_id}/hold/`| Staff (office), Admin | Put student on HOLD with reason and amount due |
| `PATCH`| `/api/v1/hub/clearance/{item_id}/clear/`| Staff (office), Admin | Sign off student as CLEARED |
| `GET` | `/api/v1/hub/deadline/` | Any | Get clearance deadline computed via Nager.Date (R6) |
| `GET` | `/api/v1/hub/reports/clearance/` | Registrar, Admin | Export reports in CSV, JSON, XML with masked IDs (R10, R16) |
| `GET` | `/api/v1/hub/reports/reject-log/` | Admin | View rejected records log (R9) |
| `GET` | `/api/v1/hub/verify-slip/{token}/` | Public / Counter Staff | Verify QR clearance slip signed token (R15) |

---

## 6. Implementation Milestones & Roadmap (5-Week Timeline)

Aligned with the course syllabus milestone dates:

```mermaid
gantt
    title IT312 Final Project Roadmap (5 Weeks)
    dateFormat  YYYY-MM-DD
    section Week 14: Kick-off
    Finalize Team Roles & Git Repo Setup           :done,    w14_1, 2026-11-23, 2d
    Submit Track A Choice & Stack Notification     :active,  w14_2, 2026-11-24, 2d
    Configure SQLite & Environment Baseline        :         w14_3, 2026-11-25, 3d

    section Week 15: Design Checkpoint
    Draft Solution Design Document (R3, R4)        :         w15_1, 2026-11-28, 4d
    Formulate Data Mapping Specification (R9)      :         w15_2, 2026-11-30, 3d
    Finalize Hub REST API Specification (R7)       :         w15_3, 2026-12-01, 3d
    LMS Design Checkpoint Submission               :milestone, w15_m, 2026-12-04, 0d

    section Week 16: Progress Demo (Lab)
    Build Registrar Client with 503 Retry (R5)     :         w16_1, 2026-12-05, 3d
    Build XML & CSV Importers with Reject Log (R9) :         w16_2, 2026-12-06, 4d
    Deliver Working Importers & 3+ Hub Endpoints   :milestone, w16_m, 2026-12-10, 0d

    section Week 17: Feature Complete & Freeze
    Build Drop Folder Automation & Scheduler (R1,R2):        w17_1, 2026-12-11, 3d
    Implement Manifest HMAC & Signed Slip (R14,R15):        w17_2, 2026-12-13, 3d
    Develop Frontend Views (Student/Staff/Admin) (R8):       w17_3, 2026-12-12, 5d
    Execute 20+ Automated Test Cases (R17)         :         w17_4, 2026-12-15, 3d
    Start Outside Rater Evaluation (30 Raters) (R18):        w17_5, 2026-12-16, 5d
    Code Freeze                                    :milestone, w17_m, 2026-12-18, 0d

    section Week 18: Demo & Final Submission
    Compile Final Documentation PDF (Chapters 1-5) :         w18_1, 2026-12-19, 3d
    Appendices A-I & Scanned 30 Rater Sheets       :         w18_2, 2026-12-21, 2d
    Live Demo & Individual Q&A Defense             :milestone, w18_m, 2026-12-23, 0d
```

---

## 7. Verification & Testing Plan

### 7.1 Automated Test Suite (`api/hub/tests/`) (20+ Cases)
The test suite will be automated via Django test runner (`python manage.py test api.hub`):

1. **Mapping & Importer Tests:**
   - Valid Library XML record imported and status set to `HOLD` (fines > 0).
   - Valid Library XML record with 0 fines and 0 unreturned books set to `CLEARED`.
   - Reject Library record with malformed date (`31/09/2026`) and verify log entry.
   - Reject Library record with negative fines (`-15.00`) and verify log entry.
   - Reject Library record with unknown program (`BSHM`) and verify log entry.
   - Reject duplicate borrower cards.
   - Valid Accounting CSV record with balance > 0 set to `HOLD`.
   - Valid Accounting CSV record with 0 balance set to `CLEARED`.
   - Accounting currency parsing with thousands separators (`"10,450.50"` $\rightarrow$ `10450.50`).
   - Reject corrupted row with non-numeric amount (`abc`) and invalid date.
   - Reject ghost student not in Registrar masterlist (`2023-55555`).
2. **API & Integration Tests:**
   - Registrar API client parses paging correctly across multiple pages.
   - Registrar API client encounters 503, backs off per `Retry-After`, and retries successfully.
   - Nager.Date holiday client correctly skips weekends and PH holidays in deadline calculation.
   - Multi-format report export outputs valid CSV, JSON, and XML.
3. **Security & Tamper Tests:**
   - Manifest validation accepts genuine signed manifest.
   - Manifest validation rejects tampered file (`tamper_tests/accounting_balances_2026-11-20.csv`).
   - Replayed manifest with previously processed nonce is rejected.
   - Public report export masks student IDs (`2023-*****`).
   - Clearance slip QR signed token verification returns authentic payload; modified token returns 400/403.
   - Role-based access enforcement: Student forbidden from signing off clearance items (`403 Forbidden`).
   - Parameterized queries proof: SQL injection payload in search/filter parameters safely handled without syntax error.

### 7.2 Manual & Live Demo Verification
1. Run mock Registrar API on port 8001: `REGISTRAR_API_KEY=it312-dev-key python registrar_mock_api.py`.
2. Run drop folder automation script and observe log output and moving files to `archive/`.
3. Test deliberately tampered file from `tamper_tests/` and verify immediate rejection.
4. Scan the clearance slip QR code using a phone camera and confirm it redirects to the verification page showing verified sign-offs.
