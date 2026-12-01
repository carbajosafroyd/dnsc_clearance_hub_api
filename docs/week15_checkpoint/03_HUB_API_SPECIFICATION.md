# Hub REST API Specification: DNSC e-Clearance Hub (IT312 Track A)

**Course:** IT312 — Systems Integration and Architecture  
**Checkpoint:** Week 15 — Design Checkpoint (Requirement R7)  
**Base URL (Local):** `http://127.0.0.1:8000/api/v1/`  
**Interactive Docs (Swagger):** `http://127.0.0.1:8000/api/docs/swagger/`  

---

## 1. Authentication & Security Conventions (R11, R12, R13)

* **Authentication Scheme:** Stateless JWT Bearer Tokens (`Authorization: Bearer <access_token>`).
* **Roles (3 Roles for Group Scope — R12):**
  1. `student` (`Students` group): Can view their own clearance status, deadline, and request their signed QR slip.
  2. `staff` (`Office Signatory`, `Library Staff`, `Accounting Staff`, `Student Affairs Staff`, `Registrar Staff`): Can list students, view any student's clearance, view hold summaries, and download reports. **Office-scoped staff accounts** (e.g., `Library Staff`) are restricted to placing holds and signing off **only** their assigned office (`403 Forbidden` on other offices).
  3. `admin` (`Clearance Management System Admins` / `School Admins` / `superuser`): Full access across all offices, including syncing the Registrar masterlist, running drop-folder automation, viewing reject logs, and auditing sign-off trails.
* **Standardized Response Envelope (`CustomResponseRenderer`):**
  Every JSON response is wrapped consistently:
  ```json
  {
    "status_code": 200,
    "message": "Success",
    "data": { ... },
    "errors": null
  }
  ```
  *(File downloads such as `?format=csv` and `?format=xml` return raw `text/csv` and `application/xml` streams directly).*

---

## 2. API Specification Summary Table (R7 — 15 Endpoints)

| # | Method | Path | Required Role | Purpose | Status Codes |
| :-: | :--- | :--- | :--- | :--- | :--- |
| 1 | `POST` | `/api/v1/login/` | Public | Authenticate with username/password and obtain JWT pair | `200`, `400`, `401` |
| 2 | `GET` | `/api/v1/me/` | Authenticated | Return current user profile, role groups, and linked student info | `200`, `401` |
| 2b | `GET` | `/api/v1/hub/me/` | Authenticated | Return caller's Hub role (`admin`/`staff`/`student`), `assigned_offices`, and `student_id` | `200`, `401` |
| 3 | `POST` | `/api/v1/logout/` | Authenticated | Blacklist refresh token on sign-out | `205`, `400`, `401` |
| 4 | `POST` | `/api/v1/hub/sync/registrar/` | `admin` | Pull student masterlist from Registrar API (with 503 retry) & sync DB | `200`, `401`, `403`, `502` |
| 5 | `POST` | `/api/v1/hub/drop-folder/process/` | `admin` | Verify HMAC manifests, run XML/CSV importers, archive & log | `200`, `401`, `403`, `500` |
| 5b | `POST` | `/api/v1/hub/drop-folder/upload/` | `admin` | Upload `data_file` (`.csv`/`.xml`) + `manifest_file` (`.json`), verify HMAC/SHA-256/nonce, & import | `200`, `400`, `401`, `403` |
| 6 | `GET` | `/api/v1/hub/students/` | `staff`, `admin` | List students with per-office breakdown (`?status=`, `?office=`, `?office_status=`, `?search=`) | `200`, `400`, `401`, `403` |
| 7 | `GET` | `/api/v1/hub/students/{student_id}/clearance/` | `student` (own), `staff`, `admin` | Get per-office (`CLEARED` / `HOLD`) and overall status for a student | `200`, `401`, `403`, `404` |
| 8 | `GET` | `/api/v1/hub/students/{student_id}/slip/` | `student` (own), `staff`, `admin` | Generate/fetch signed QR clearance slip token & verification URL | `200`, `400`, `401`, `403`, `404` |
| 9 | `PATCH` | `/api/v1/hub/clearance/{item_id}/hold/` | `staff`, `admin` | Place an office `HOLD` with mandatory remarks & optional amount due | `200`, `400`, `401`, `403`, `404` |
| 10 | `PATCH` | `/api/v1/hub/clearance/{item_id}/clear/` | `staff`, `admin` | Sign off an office requirement as `CLEARED` & log audit entry | `200`, `400`, `401`, `403`, `404` |
| 11 | `GET` | `/api/v1/hub/deadline/` | Public / Authenticated | Calculate N-working-day deadline skipping weekends & PH holidays | `200`, `400` |
| 12 | `GET` | `/api/v1/hub/reports/clearance/` | `staff`, `admin` | Export Registrar clearance report (`?format=csv\|json\|xml`, masked IDs) | `200`, `400`, `401`, `403` |
| 13 | `GET` | `/api/v1/hub/reports/reject-log/` | `staff`, `admin` | View rejected dirty rows from XML/CSV imports (`?source=library\|accounting`) | `200`, `400`, `401`, `403` |
| 14 | `GET` | `/api/v1/hub/reports/hold-summary/` | `staff`, `admin` | View live summary of students currently on `HOLD` grouped by office | `200`, `401`, `403` |
| 15 | `GET` | `/api/v1/hub/audit-logs/` | `staff`, `admin` | View immutable audit log of sign-offs and holds (who, what, when) | `200`, `401`, `403` |
| 16 | `GET` | `/api/v1/hub/verify-slip/{token}/` | Public | Verify cryptographic HMAC signature of a student's clearance slip QR | `200`, `400`, `404` |

---

## 3. Detailed Endpoint Contracts (Request & Response Examples)

### 3.1 Authentication (`POST /api/v1/login/`)
* **Required Role:** Public
* **Request Body:**
  ```json
  {
    "username": "2023-59928",
    "password": "StrongPassword123!"
  }
  ```
* **Response (`200 OK`):**
  ```json
  {
    "status_code": 200,
    "message": "Success",
    "data": {
      "refresh": "eyJhbGciOiJIUzI1NiIs...",
      "access": "eyJhbGciOiJIUzI1NiIs..."
    },
    "errors": null
  }
  ```
* **Error (`401 Unauthorized`):** Returned when credentials fail PBKDF2 + pepper verification.

---

### 3.2 Sync Registrar Masterlist (`POST /api/v1/hub/sync/registrar/`)
* **Required Role:** `admin`
* **Response (`200 OK`):**
  ```json
  {
    "status_code": 200,
    "message": "Success",
    "data": {
      "status": "success",
      "message": "Successfully pulled and synchronized 40 students.",
      "data": {
        "total_fetched": 40,
        "synced_count": 40
      }
    },
    "errors": null
  }
  ```
* **Error (`403 Forbidden`):** Returned if called by `student` or `staff`.
* **Error (`502 Bad Gateway`):** Returned if Registrar API is unreachable after retries or rejects API key.

---

### 3.3 Trigger Drop-Folder Automation (`POST /api/v1/hub/drop-folder/process/`)
* **Required Role:** `admin`
* **Purpose:** Executes manifest HMAC/SHA-256/nonce validation, imports valid Library XML / Accounting CSV records, logs invalid rows, and moves processed files to `archive/`.
* **Response (`200 OK`):**
  ```json
  {
    "status_code": 200,
    "message": "Success",
    "data": {
      "processed_files": [
        {
          "file": "accounting_balances_2026-11-20.csv",
          "source": "accounting",
          "status": "processed",
          "valid_records": 40,
          "rejected_records": 2
        }
      ],
      "rejected_files": []
    },
    "errors": null
  }
  ```

---

### 3.4 Student Clearance Detail (`GET /api/v1/hub/students/{student_id}/clearance/`)
* **Required Role:** `student` (own `student_id` only; accessing another student returns `403 Forbidden`), `staff`, `admin`
* **Response (`200 OK`):**
  ```json
  {
    "status_code": 200,
    "message": "Success",
    "data": {
      "id": 1,
      "student_id": "2023-59928",
      "student_name": "Morales, Rhea",
      "program": "IT",
      "year_level": 4,
      "student_status": "enrolled",
      "status": "in_progress",
      "verification_token": "8d4b7c92-5c61-4d30-8f1f-20d0c7e62001",
      "date_completed": null,
      "items": [
        {
          "id": 1,
          "office_name": "Library",
          "sequence": 1,
          "status": "cleared",
          "amount_due": "0.00",
          "remarks": "Cleared with library.",
          "cleared_at": "2026-12-01T10:00:00Z"
        },
        {
          "id": 2,
          "office_name": "Accounting",
          "sequence": 2,
          "status": "has_issue",
          "amount_due": "1500.00",
          "remarks": "Outstanding cashier balance: Php 1,500.00",
          "cleared_at": null
        }
      ]
    },
    "errors": null
  }
  ```

---

### 3.5 Place Office Hold (`PATCH /api/v1/hub/clearance/{item_id}/hold/`)
* **Required Role:** `staff`, `admin`
* **Request Body:**
  ```json
  {
    "remarks": "Unreturned laboratory multimeter",
    "amount_due": "750.00"
  }
  ```
* **Response (`200 OK`):**
  ```json
  {
    "status_code": 200,
    "message": "Success",
    "data": {
      "message": "Hold placed on student 2023-59928 for Student Affairs.",
      "item": {
        "id": 3,
        "office_name": "Student Affairs",
        "sequence": 3,
        "status": "has_issue",
        "amount_due": "750.00",
        "remarks": "Unreturned laboratory multimeter",
        "cleared_at": null
      },
      "overall_status": "in_progress"
    },
    "errors": null
  }
  ```
* **Error (`400 Bad Request`):** Missing `remarks` or negative/non-numeric `amount_due`.

---

### 3.6 Sign Off Office Clearance (`PATCH /api/v1/hub/clearance/{item_id}/clear/`)
* **Required Role:** `staff`, `admin`
* **Request Body:**
  ```json
  {
    "remarks": "Equipment returned and verified."
  }
  ```
* **Response (`200 OK`):** Updates item status to `cleared`, records `cleared_by_user`, writes `AuditLog`, and transitions `overall_status` to `completed` if all requirements are cleared.

---

### 3.7 Clearance Deadline (`GET /api/v1/hub/deadline/?days=10&start_date=2026-11-25`)
* **Required Role:** Public / Authenticated
* **Query Allow-list:** `days` (`1..180`), `start_date` (`YYYY-MM-DD`). Invalid params return `400 Bad Request`.
* **Response (`200 OK`):**
  ```json
  {
    "status_code": 200,
    "message": "Success",
    "data": {
      "academic_year": "2026-2027",
      "semester": "1st Semester",
      "start_date": "2026-11-25",
      "working_days": 10,
      "deadline_date": "2026-12-10",
      "observed_holidays": [
        {
          "date": "2026-11-30",
          "holiday": "Bonifacio Day"
        }
      ]
    },
    "errors": null
  }
  ```

---

### 3.8 Export Registrar Report (`GET /api/v1/hub/reports/clearance/?format=csv&mask_id=true`)
* **Required Role:** `staff`, `admin`
* **Query Allow-list:** `format` in `{csv, json, xml}`; `mask_id` in `{true, false}`.
* **JSON Response (`200 OK`):**
  ```json
  {
    "status_code": 200,
    "message": "Success",
    "data": {
      "term": "1S 2026-2027",
      "total": 40,
      "masked_ids": true,
      "data": [
        {
          "student_id": "2023-*****",
          "name": "Morales, Rhea",
          "program": "IT",
          "year_level": 4,
          "student_status": "ENROLLED",
          "overall_status": "IN_PROGRESS",
          "library_status": "CLEARED",
          "accounting_status": "HAS_ISSUE",
          "student_affairs_status": "PENDING",
          "date_completed": ""
        }
      ]
    },
    "errors": null
  }
  ```

---

### 3.9 Signed QR Slip Token & Public Verification
* **Get Student Slip (`GET /api/v1/hub/students/{student_id}/slip/`):**
  Returns `{ "signed_token": "2023-59928.<uuid>.<hmac16>", "verify_path": "/api/v1/hub/verify-slip/2023-59928.<uuid>.<hmac16>/", "is_completed": true }`.
* **Verify Slip (`GET /api/v1/hub/verify-slip/{token}/` — Public):**
  * **`200 OK`:** Signature valid; returns verified student clearance summary.
  * **`400 Bad Request`:** `{ "valid": false, "error": "Cryptographic signature invalid or slip has been tampered with" }`
  * **`404 Not Found`:** Token UUID not registered.
