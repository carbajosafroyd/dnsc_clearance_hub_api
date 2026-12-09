# Appendix G — Automated Test Report (`R17`)

All 44 automated tests in `api.hub` (`python manage.py test api.hub`) executed cleanly with **44/44 passing** (`0` failures, `0` errors).

**Table G.1.** *Automated Test Cases Summary (`R17`)*

| ID | Test Case & Input | Expected Result | Actual Result | Status |
| :-: | :--- | :--- | :--- | :-: |
| T01 | Library XML: valid borrower (`0` books, `0.00` fine) | Marked `cleared` | Marked `cleared` | PASS |
| T02 | Library XML: valid borrower with unpaid fine | Marked `has_issue` with `amount_due` | Marked `has_issue` with exact fine | PASS |
| T03 | Library XML: impossible date (`31/09/2026`) | Row rejected & logged | Logged in `ImportRejectLog` | PASS |
| T04 | Library XML: negative fine amount | Row rejected & logged | Logged in `ImportRejectLog` | PASS |
| T05 | Library XML: unknown program (`BSHM`) | Row rejected & logged | Logged in `ImportRejectLog` | PASS |
| T06 | Library XML: duplicate borrower card ID | Second row rejected | Rejected & logged | PASS |
| T07 | Accounting CSV: `0.00` balance | Marked `cleared` | Marked `cleared` | PASS |
| T08 | Accounting CSV: thousands comma (`"1,500.00"`) | Comma stripped; `has_issue` (`1500.00`) | Parsed & marked `has_issue` | PASS |
| T09 | Accounting CSV: unknown student (`2023-55555`) | Row rejected & logged | Logged in `ImportRejectLog` | PASS |
| T10 | Accounting CSV: non-numeric amount & bad date | Row rejected & logged | Logged in `ImportRejectLog` | PASS |
| T11 | Registrar client: multi-page response | Pages fetched until `has_next=False` | All pages fetched | PASS |
| T12 | Registrar client: `503` with `Retry-After` | Sleeps & retries successfully | Retried & succeeded | PASS |
| T13 | Holiday client: `N=10` working days + PH holidays | Weekends & PH holidays skipped | Exact target date returned | PASS |
| T14 | Manifest validator: authentic CSV + HMAC manifest | Verification passes (`True`) | Accepted | PASS |
| T15 | Manifest validator: altered CSV after signing | Hash mismatch rejected | Rejected before import | PASS |
| T16 | Manifest validator: reused `nonce` | Replay attack rejected | Rejected | PASS |
| T17 | Slip signer: valid & tampered signed tokens | Authentic passes; tampered fails | Verified / rejected as expected | PASS |
| T18 | ID masking: `2023-59928` in public export | Masked as `2023-*****` | Returned `2023-*****` | PASS |
| T19 | Hub API: `GET /students/{id}/clearance/` | `200 OK` with per-office items | `200 OK` | PASS |
| T20 | Hub API: staff `PATCH .../hold/` then `.../clear/` | Transitions `has_issue` to `cleared` | Transitioned & updated | PASS |
| T21 | Hub API: export `?format=csv\|json\|xml` | Valid CSV, JSON, and XML files | All 3 formats valid | PASS |
| T22 | Hub API: `GET /verify-slip/{token}/` | `200 OK` with `valid=True` | `200 OK` | PASS |
| T23 | RBAC: unauthenticated request to protected route | `401 Unauthorized` | `401 Unauthorized` | PASS |
| T24 | RBAC: malformed/expired JWT Bearer token | `401 Unauthorized` | `401 Unauthorized` | PASS |
| T25 | RBAC: student accesses other student/staff route | `403 Forbidden` | `403 Forbidden` | PASS |
| T26 | RBAC: cleared student fetches own clearance & slip | `200 OK` + signed slip | `200 OK` | PASS |
| T27 | RBAC: staff calls admin-only sync/drop-folder | `403 Forbidden` | `403 Forbidden` | PASS |
| T28 | Allow-list: invalid query params & blank/negative body | `400 Bad Request` | `400 Bad Request` | PASS |
| T29 | SQL injection: `' OR '1'='1'; DROP TABLE...` in search | Parameterized ORM neutralizes safely | `200 OK` empty, no DB error | PASS |
| T30 | Audit log: staff places hold and clears item | `AuditLog` entries with actor & diffs | Logged accurately | PASS |
| T31 | Starter kit: `tamper_tests/accounting_balances...csv` | Rejected before parsing | Rejected | PASS |
| T32 | Automation: `run_drop_folder_pipeline` on valid CSV | Imported, logged, moved to `archive/` | Imported & archived | PASS |
| T33 | Upload API: valid CSV uploaded twice (same nonce) | First `200 OK`; replay `400` | `200` then `400` | PASS |
| T34 | Upload API: modified CSV with original manifest | `400 Bad Request` before parsing | `400 Bad Request` | PASS |
| T35 | Upload API: non-admin role & `.txt` file | `403` (role), `400` (`.txt`) | `403` and `400` | PASS |
| T36 | Slip verify: raw unsigned UUID token | `400 Bad Request` | `400 Bad Request` | PASS |
| T37 | Security fail-closed: deployed mode without HMAC key | Raises `ImproperlyConfigured` | Raised as expected | PASS |
| T38 | Manifest signing: `sign_manifest_file` roundtrip | Verified only by matching key | Passed roundtrip | PASS |
| T39 | E2E Admin: login, sync (`503`, `LOA`), import, export | Full admin workflow succeeds | Passed | PASS |
| T40 | E2E Staff: office-scoped isolation (`403`) & sign-off | Office isolation & completion verified | Passed | PASS |
| T41 | E2E Student: deadline, `403` checks, QR slip verify | Full student workflow succeeds | Passed | PASS |
| T42 | Sync provisioning: auto-creates missing `User` logins | New student linked; existing untouched | Passed | PASS |
| T43 | Provision API: staff `403`; admin batch-provisions | Staff blocked; unlinked provisioned | Passed | PASS |
| T44 | Manual create API: validation, `AuditLog`, student login | Created, audited, and logged in | Passed | PASS |
