# Final Documentation: Chapters 2 and 3

> **Formatting Standard:** Short bond paper (`8.5 × 11 in`), `1-inch` margins, formal academic past tense, with numbered Figures and Tables.

---

## Chapter 2 — Solution Design

### 2.1 System Overview and Architectural Principles

The **DNSC e-Clearance Hub** was designed and developed as an enterprise-style systems integration platform to replace manual, paper-based end-of-semester clearance at Davao del Norte State College (DNSC). Rather than requiring administrative offices to abandon their existing tools and data formats, the Hub served as a centralized integration and translation layer that ingested heterogeneous office records, normalized them into a unified relational clearance schema, enforced security and audit controls, and exposed a stateless REST API to decoupled client interfaces.

The architecture was structured around three core engineering principles:
1. **Adapter-Driven Integration:** Upstream offices retained their native export formats—JSON REST API (Registrar), nightly XML drop files (Library), daily CSV drop files (Accounting/Cashier), and direct web-form entry (Student Affairs). Dedicated importer and client adapters translated these formats into one common schema.
2. **Strict Decoupling via REST:** The frontend web application (Vue 3 + Vite) was maintained in a separate repository and communicated exclusively with the Hub REST API (`/api/v1/hub/`) over HTTPS using JSON Web Tokens (JWT), with zero direct database access.
3. **Defense-in-Depth Security:** Every ingestion path and API endpoint enforced allow-list input validation, role-based access control (RBAC), cryptographic manifest verification (HMAC-SHA256 + SHA-256 + replay nonce tracking), parameterized ORM queries, and immutable audit logging.

### 2.2 Stakeholders and Role Matrix

Table 2.1 summarizes the primary stakeholders and their corresponding system roles.

**Table 2.1.** *System Stakeholders and Role Matrix*

| Stakeholder | System Role | Primary Responsibilities and Interactions |
| :--- | :--- | :--- |
| **DNSC Students** | `student` (`Students`) | Authenticated via web or mobile browser, inspected per-office clearance status (`CLEARED`, `HOLD`, or `PENDING`), reviewed hold remarks and outstanding balances, monitored the holiday-aware working-day deadline, and retrieved or printed a digitally signed QR clearance slip upon completion. |
| **Office Signatory Staff** | `staff` (`Office Signatory` / office-scoped groups) | Accessed office-scoped clearance queues (Library, Accounting, Student Affairs, Registrar), placed holds with mandatory remarks and fee amounts, signed off cleared requirements, and verified student QR clearance slips at service counters. |
| **Registrar / System Administrator** | `admin` (`Clearance Management System Admins`) | Synchronized the official student masterlist from the Registrar API, uploaded or triggered signed drop-folder imports, inspected rejected import logs and audit trails, provisioned or created student accounts, and exported Registrar reports in `CSV`, `JSON`, and `XML` formats. |
| **External Systems** | Upstream Data Sources | Provided source data in native formats: Registrar Mock REST API (`JSON`), Library Export (`XML`), Accounting Export (`CSV`), and Nager.Date Public Holidays API (`JSON`). |

### 2.3 System Architecture (`R3`)

As illustrated in Figure 2.1, all external office files entered the Hub through verified automation and importer pipelines, while all client applications accessed system state strictly through the secured Hub REST API.

![Figure 2.1 — DNSC e-Clearance Hub System Architecture](images/fig_2_1_system_architecture.png)

**Figure 2.1.** *DNSC e-Clearance Hub System Architecture (`R3`)*

### 2.4 End-to-End Data Flow

Figure 2.2 illustrates the end-to-end sequence across masterlist and holiday synchronization, cryptographic drop-folder ingestion, and role-based API verification.

![Figure 2.2 — End-to-End System Data Flow](images/fig_2_2_data_flow.png)

**Figure 2.2.** *End-to-End System Data Flow Sequence*

### 2.5 Leave of Absence (`LOA`) Student Handling Policy

Because the official Registrar dataset included a student on Leave of Absence (`status: "LOA"`), the Hub implemented a deterministic policy across all modules:
- **Masterlist Inclusion:** `RegistrarApiClient` mapped `"LOA"` to `Student.StudentStatus.LOA` (`"loa"`) and persisted the student alongside enrolled students so valid Library or Accounting records for that student were not misclassified as unknown-student rejects.
- **Clearance Evaluation and Transparency:** Clearance items remained auditable, and the API explicitly exposed `student_status: "loa"`. On the Student Dashboard, LOA students received a dedicated `LOA` status badge and informational notice directing them to coordinate with the Registrar.

### 2.6 Emerging Technology Components and Justification (`R4`)

To satisfy the two-component emerging technology requirement for a four-member team, the system integrated:

1. **Cloud-Hosted Decoupled Architecture (Render + Vercel over HTTPS):**
   - *Implementation:* The Django/DRF backend was deployed as a cloud web service (`https://dnsc-clearance-hub-api.onrender.com/api/v1/`), while the Vue 3 SPA was deployed on Vercel (`https://e-clearance-alpha.vercel.app/`), enforced with CORS/CSRF origin allow-lists and HTTPS encryption in transit.
   - *Justification:* Traditional campus clearance tools fail when restricted to an on-premise LAN. Cloud deployment enabled students to check holds and deadlines from any mobile device off-campus while allowing automated and external REST integrations without exposing internal database ports.
2. **Cryptographically Signed QR Clearance Slips (`SlipSigner` + Client-Side QR Generation):**
   - *Implementation:* Once all four office requirements were cleared (`status = "completed"`), the Hub generated an HMAC-SHA256 signed verification token (`{student_id}.{verification_token}.{hmac_sig}`) via `SlipSigner`. The Student Dashboard rendered this verification URL as a scannable QR code using `qrcode`, alongside a printable slip view and fallback verification link.
   - *Justification:* Physical clearance forms were vulnerable to forged signatures and loss. A cryptographically signed QR slip allowed any office or enrollment officer to verify authenticity in real time via `/api/v1/hub/verify-slip/{token}/`, where any single-character modification invalidated the HMAC digest.

### 2.7 Digital Transformation Impact

Table 2.2 contrasts the legacy manual clearance workflow against the implemented DNSC e-Clearance Hub.

**Table 2.2.** *Digital Transformation Impact Comparison*

| Dimension | Legacy Manual Paper Process | DNSC e-Clearance Hub |
| :--- | :--- | :--- |
| **Student Experience** | Multiple physical queues across campus; lost forms forced restarts. | Provided a single mobile-friendly dashboard showing per-office holds, balances, and clear timestamps. |
| **Cross-Office Integration** | Siloed `JSON`, `XML`, and `CSV` records with no shared schema. | Automated drop-folder and API adapters normalized all four offices into one unified schema. |
| **Deadline Accuracy** | Students visited closed offices on unannounced public holidays. | Nager.Date PH holiday integration calculated exact working days and surfaced skipped holidays. |
| **Security & Auditability** | Unverified handwritten signatures; no central accountability log. | HMAC-signed manifests, replay nonces, signed QR slips, masked public reports, and immutable audit trails enforced integrity. |

---

## Chapter 3 — Implementation

### 3.1 Automation and Scheduling (`R1`, `R2`)

#### 3.1.1 Drop-Folder Automation Pipeline (`R1`)
The drop-folder pipeline was implemented in `api/hub/management/commands/process_drop_folder.py` and `api/hub/services/drop_folder_service.py`:
- **Candidate Discovery and Staging:** The command scanned `drop_folder/` for `.xml` and `.csv` exports (supporting `--stage-starter-kit` to copy starter fixtures without mutating originals).
- **Pre-Parse Security Gate:** Before any parser read a file, `ManifestValidator.verify_file(..., record_if_valid=True)` verified the companion `.manifest.json`. Tampered files, mismatched HMAC signatures, or reused nonces were rejected prior to parsing.
- **Importer Dispatch and Archiving:** Valid `.xml` files were routed to `LibraryXmlImporter` and `.csv` files to `AccountingCsvImporter`. Timestamped execution logs were written to `logs/`, and processed files along with their manifests were moved to `archive/` with timestamp suffixes to prevent duplicate reprocessing.
- **Cloud-Compatible Upload Path:** `DropFolderUploadView` (`POST /api/v1/hub/drop-folder/upload/`) reused the `ingest_uploaded_drop_files()` pipeline with temporary directories so cloud deployments on Render could ingest signed exports without persistent local filesystem mounts.

#### 3.1.2 Scheduled Daily Hold Summary (`R2`)
The scheduled reporting job was implemented in `api/hub/management/commands/generate_hold_summary.py` and `build_hold_summary_data()`:
- Built for scheduled execution via `cron` or Windows Task Scheduler, and exposed to authorized staff/admins via `GET /api/v1/hub/reports/hold-summary/`.
- Aggregated all `StudentClearanceItem` records in `has_issue` (`HOLD`) status grouped by office (`Library`, `Accounting`, `Student Affairs`, `Registrar`), writing `reports/hold_summary_YYYY-MM-DD.json` with total hold counts and per-office student lists.

---

### 3.2 External APIs, Hub REST API, and Decoupled Client (`R5`, `R6`, `R7`, `R8`)

#### 3.2.1 Registrar REST API Client (`R5`)
Implemented in `api/hub/clients/registrar_client.py` (`RegistrarApiClient`) and invoked via `manage.py sync_registrar` or `POST /api/v1/hub/sync/registrar/`:
- **Authentication and Paging:** Sent `X-API-Key` headers and iterated across paginated responses (`page`, `size=20`) until `has_next` became `false`.
- **Resilient Error Handling:**
  - `503 Service Unavailable`: Read the `Retry-After` header, logged a warning, slept for the requested interval, and retried up to `max_retries = 3`.
  - `401 Unauthorized`: Raised `PermissionError` for invalid or missing API keys.
  - `400 Bad Request`: Raised `ValueError` with the upstream error payload on invalid paging parameters.
  - `Timeout` / `ConnectionError`: Retried transient network failures before raising `ConnectionError`.
- **Idempotent Sync and Account Provisioning:** Upserted `Student` records (`enrolled` / `loa`), initialized all four office `StudentClearanceItem` rows via `ensure_student_clearance()`, and idempotently provisioned linked `User` accounts in the `Students` group via `ensure_student_user_account()` without overwriting existing passwords.

#### 3.2.2 Philippine Public Holidays Deadline Engine (`R6`)
Implemented in `api/hub/clients/holiday_client.py` (`HolidayClient`) and exposed via `GET /api/v1/hub/deadline/`:
- Consumed `https://date.nager.at/api/v3/PublicHolidays/2026/PH` (with graceful offline fallback) in the `Asia/Manila` (`PH_TZ`) timezone.
- Stepped forward day-by-day from `start_date`, incrementing the working-day counter only when a date was neither a weekend (`weekday() >= 5`) nor present in the Nager.Date Philippine holiday map, recording skipped holidays in `observed_holidays`.
- **Client-Side Clarity:** In `StudentDashboardView.vue`, local calendar-date parsing (`parseLocalDate`) eliminated UTC midnight off-by-one shifts and computed both **working days remaining** (excluding weekends and `observed_holidays`) and **calendar days remaining**, displaying skipped PH holidays as chips.

#### 3.2.3 Hub REST API (`R7`)
Implemented in `api/hub/urls.py`, `api/hub/views.py`, and `api/hub/serializers.py` with standardized JSON response envelopes (`CustomResponseRenderer`) and interactive OpenAPI/Swagger documentation (`/api/docs/swagger/`, `/api/docs/redoc/`):
- **Auth and Context:** `GET /api/v1/hub/me/`.
- **Integration and Automation (Admin):** `POST /api/v1/hub/sync/registrar/`, `POST /api/v1/hub/drop-folder/process/`, `POST /api/v1/hub/drop-folder/upload/`, `GET /api/v1/hub/deadline/`.
- **Clearances, Students, and Sign-Offs:** `GET /api/v1/hub/students/`, `POST /api/v1/hub/students/create/`, `POST /api/v1/hub/students/provision-accounts/`, `GET /api/v1/hub/students/<student_id>/clearance/`, `GET /api/v1/hub/students/<student_id>/slip/`, `PATCH /api/v1/hub/clearance/<item_id>/hold/`, `PATCH /api/v1/hub/clearance/<item_id>/clear/`.
- **Reports, Logs, and Verification:** `GET /api/v1/hub/reports/clearance/`, `GET /api/v1/hub/reports/reject-log/`, `GET /api/v1/hub/reports/hold-summary/`, `GET /api/v1/hub/audit-logs/`, and `GET /api/v1/hub/verify-slip/<token>/` *(full endpoint contract documented in Appendix E)*.

#### 3.2.4 Decoupled Vue 3 Client (`R8`)
Implemented in the separate `IT312_e-Clearance` repository (`src/services/api.js`, `src/services/hubApi.js`):
- Used Axios with JWT `Authorization: Bearer <token>` interceptors and automatic envelope unwrapping (`unwrapEnvelope`).
- Provided dedicated role views: `StudentDashboardView.vue` (progress, checklist, working-day deadline, QR slip, print view), `StaffDashboardView.vue` (office-scoped hold/clear actions), `AdminOverviewView.vue` / `AdminIntegrationsView.vue` / `AdminClearancesView.vue` / `AdminReportsView.vue` / `AdminLogsView.vue`, and public `VerifySlipView.vue`.

---

### 3.3 Data Mapping and Report Formats (`R9`, `R10`)

#### 3.3.1 XML and CSV Mapping Adapters (`R9`)
All office records mapped into `StudentClearanceItem` (`status`: `pending` | `cleared` | `has_issue`, `amount_due`, `remarks`, `cleared_at`), while invalid rows were isolated into `ImportRejectLog` (`source`, `raw_payload`, `reason`, `logged_at`):
- **Library XML (`LibraryXmlImporter` — 29 starter rows):** Validated `studentNo` format (`YYYY-NNNNN`) and existence in the synced `Student` masterlist, enforced `"LAST, First M."` naming format, validated program codes against known programs (rejecting unknown codes such as `BSHM`), rejected impossible dates (e.g., `31/09/2026`), rejected negative fines, and detected duplicate borrower cards. Valid rows with unreturned books or unpaid fines set `has_issue` (`HOLD`); zero-obligation rows set `cleared`.
- **Accounting CSV (`AccountingCsvImporter` — 42 starter rows):** Normalized formatted currency strings containing thousands separators (e.g., `"10,450.50"` → `Decimal("10450.50")`), handled empty `LastPaymentDate` values gracefully, rejected students absent from the Registrar masterlist, and logged corrupted rows containing non-numeric amounts or invalid dates *(complete field-by-field mapping tables documented in Appendix F)*.

#### 3.3.2 Multi-Format Registrar Report Export (`R10`)
Implemented in `ClearanceReportExportView` (`GET /api/v1/hub/reports/clearance/?format=csv|json|xml&mask_id=true|false`), which serialized consolidated student clearance statuses and per-office breakdowns into downloadable **CSV**, **JSON**, or **XML** payloads.

---

### 3.4 Security Controls and Secure Data Exchange (`R11–R16`)

Table 3.1 summarizes the security controls implemented across the Hub backend and API layer.

**Table 3.1.** *Implemented Security Controls (`R11–R16`)*

| Requirement | Control Implemented | Code Location / Mechanism |
| :--- | :--- | :--- |
| **R11 — Allow-List Validation** | Strict DRF serializers and query-parameter allow-lists validated all API bodies, query filters (`status`, `office`, `office_status`, `format`, `source`), and uploaded file extensions/sizes (`.csv`/`.xml` ≤ 5 MB, `.json` ≤ 1 MB). | `api/hub/serializers.py` (`DropFolderUploadSerializer`, `OfficeHoldInputSerializer`, `OfficeClearInputSerializer`, `ManualStudentCreateSerializer`), `api/hub/views.py` |
| **R12 — Authentication & 3-Role RBAC** | Passwords were stored using salted PBKDF2 combined with a versioned environment pepper (`PASSWORD_PEPPER_1`). Stateless JWT tokens carried user identity, and custom DRF permissions enforced `student` (owner-only), `staff` (office-scoped), and `admin` roles. | `api/hub/permissions.py` (`IsHubAdmin`, `IsHubStaffOrAdmin`, `IsHubStudentOwnerOrStaff`, `can_manage_office`) |
| **R13 — Injection Defense & Secrets Hygiene** | All database reads/writes used parameterized Django ORM queries (neutralizing SQL injection payloads). Secrets (`DJANGO_SECRET_KEY`, `PASSWORD_PEPPER_1`, `HMAC_SECRET_KEY`, `JWT_SIGNING_KEY`, `REGISTRAR_API_KEY`) were loaded strictly from `.env` / Render environment variables, with `.env.example` containing placeholders only. Production traffic ran over HTTPS. | `config/settings/base.py`, `config/settings/production.py`, `.env.example` |
| **R14 — HMAC Manifests & Replay Protection** | Every drop-folder export required a companion `.manifest.json` signed with HMAC-SHA256 over canonical JSON (`sort_keys=True, separators=(",", ":")`). `ManifestValidator` verified the HMAC signature, recomputed the file's SHA-256 digest to block tampered files, and recorded each `nonce` in `ProcessedManifest` to block replay attacks. | `api/hub/security/manifest_validator.py`, `api/hub/management/commands/sign_manifest.py` |
| **R15 — Signed QR Clearance Slip** | `SlipSigner` generated `{student_id}.{verification_token}.{hmac_sig}` using `DJANGO_SECRET_KEY` and verified tokens in constant time via `hmac.compare_digest` on `GET /api/v1/hub/verify-slip/<token>/`. | `api/hub/security/slip_signer.py`, `PublicSlipVerificationView` |
| **R16 — ID Masking & Audit Trail** | `mask_student_id()` masked student numbers in public/posted exports (e.g., `2023-59928` → `2023-*****`). Every office hold, clear sign-off, and manual student creation wrote an immutable `AuditLog` entry capturing system, entity, action, actor type/ID, old values, new values, and timestamp. | `api/hub/security/masking.py`, `AuditLogService.log_action` in `hub_clearance_service.py` & `student_account_service.py` |
