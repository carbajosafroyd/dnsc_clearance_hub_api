# Appendix E — Hub REST API Specification (`R7`)

- **Production Base URL:** `https://dnsc-clearance-hub-api.onrender.com/api/v1/`  
- **Authentication:** Stateless JWT Bearer (`Authorization: Bearer <access_token>`)  
- **Standard Response Envelope:** JSON responses follow `{"status_code": <int>, "message": "<str>", "data": <object|null>, "errors": <object|null>}` (file exports `?format=csv|xml` return raw streams).

---

## Table E.1 — Hub REST API Endpoint Summary

| # | Method | Path | Role | Request / Query Summary | Status Codes |
| :-: | :--- | :--- | :--- | :--- | :--- |
| 1 | `POST` | `/api/v1/login/` | Public | `{"username", "password"}` | `200`, `400`, `401` |
| 2 | `POST` | `/api/v1/logout/` | Auth | `{"refresh": "<token>"}` | `205`, `400`, `401` |
| 3 | `GET` | `/api/v1/me/` | Auth | User profile & role groups | `200`, `401` |
| 4 | `GET` | `/api/v1/hub/me/` | Auth | Hub role, `assigned_offices`, `student_id` | `200`, `401` |
| 5 | `POST` | `/api/v1/hub/sync/registrar/` | `admin` | Syncs 40 students from Registrar API | `200`, `401`, `403`, `502` |
| 6 | `POST` | `/api/v1/hub/drop-folder/process/` | `admin` | Processes staged XML/CSV + manifests | `200`, `401`, `403`, `500` |
| 7 | `POST` | `/api/v1/hub/drop-folder/upload/` | `admin` | Multipart: `data_file` + `manifest_file` | `200`, `400`, `401`, `403` |
| 8 | `GET` | `/api/v1/hub/deadline/` | Public | `?days=10&start_date=YYYY-MM-DD` | `200`, `400` |
| 9 | `GET` | `/api/v1/hub/students/` | `staff`, `admin` | `?status=&office=&office_status=&search=` | `200`, `400`, `401`, `403` |
| 10 | `POST` | `/api/v1/hub/students/create/` | `admin` | Creates student + linked `User` + clearance | `201`, `400`, `401`, `403` |
| 11 | `POST` | `/api/v1/hub/students/provision-accounts/` | `admin` | Optional `{"password"}` for unlinked students | `200`, `400`, `401`, `403` |
| 12 | `GET` | `/api/v1/hub/students/{student_id}/clearance/` | `student` (own), `staff`, `admin` | Per-office breakdown & `student_status` | `200`, `401`, `403`, `404` |
| 13 | `GET` | `/api/v1/hub/students/{student_id}/slip/` | `student` (own), `staff`, `admin` | Signed QR slip token (when `completed`) | `200`, `400`, `401`, `403`, `404` |
| 14 | `PATCH` | `/api/v1/hub/clearance/{item_id}/hold/` | `staff`, `admin` | `{"remarks", "amount_due"}` (office-scoped) | `200`, `400`, `401`, `403`, `404` |
| 15 | `PATCH` | `/api/v1/hub/clearance/{item_id}/clear/` | `staff`, `admin` | Optional `{"remarks"}` (office-scoped) | `200`, `400`, `401`, `403`, `404` |
| 16 | `GET` | `/api/v1/hub/reports/clearance/` | `staff`, `admin` | `?format=csv\|json\|xml&mask_id=true\|false` | `200`, `400`, `401`, `403` |
| 17 | `GET` | `/api/v1/hub/reports/reject-log/` | `staff`, `admin` | `?source=library\|accounting` | `200`, `400`, `401`, `403` |
| 18 | `GET` | `/api/v1/hub/reports/hold-summary/` | `staff`, `admin` | Live per-office `HOLD` summary | `200`, `401`, `403` |
| 19 | `GET` | `/api/v1/hub/audit-logs/` | `staff`, `admin` | Immutable hold/clear/create trail | `200`, `401`, `403` |
| 20 | `GET` | `/api/v1/hub/verify-slip/{token}/` | Public | Verifies HMAC-signed QR clearance token | `200`, `400`, `404` |

---

## Compact Request and Response Examples

- **Login (`POST /api/v1/login/`):**
  - Request: `{"username": "2023-59928", "password": "<password>"}`
  - Response (`200`): `{"data": {"access": "<jwt>", "refresh": "<jwt>"}}`
- **Place Hold (`PATCH /api/v1/hub/clearance/{item_id}/hold/`):**
  - Request: `{"remarks": "Unreturned book: Clean Code", "amount_due": "150.00"}`
  - Response (`200`): `{"data": {"message": "Hold placed...", "overall_status": "in_progress"}}`
- **Clear Requirement (`PATCH /api/v1/hub/clearance/{item_id}/clear/`):**
  - Request: `{"remarks": "Cleared by office staff."}`
  - Response (`200`): `{"data": {"message": "Requirement cleared...", "overall_status": "completed"}}`
- **Public Slip Verification (`GET /api/v1/hub/verify-slip/{token}/`):**
  - Response (`200`): `{"data": {"valid": true, "student_id": "2023-59928", "overall_status": "completed"}}`
  - Tampered (`400`): `{"errors": {"valid": false, "error": "Cryptographic signature invalid..."}}`
- **Manual Student Create (`POST /api/v1/hub/students/create/`):**
  - Request: `{"student_id": "2026-90001", "first_name": "Elena", "last_name": "Reyes", "program_code": "BSIT", "year_level": 1, "status": "enrolled", "password": "<password>"}`
  - Response (`201`): `{"data": {"username": "2026-90001", "clearance": {"student_id": "2026-90001", "status": "pending"}}}`
