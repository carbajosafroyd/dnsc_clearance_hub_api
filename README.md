# DNSC e-Clearance Hub API (IT312 Track A)

[![Django](https://img.shields.io/badge/Django-6.0-092E20?style=for-the-badge&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![DRF](https://img.shields.io/badge/DRF-3.16-red?style=for-the-badge&logo=django&logoColor=white)](https://www.django-rest-framework.org/)
[![MySQL](https://img.shields.io/badge/Database-MySQL%20%7C%20SQLite-4479A1?style=for-the-badge&logo=mysql&logoColor=white)](https://www.mysql.com/)

Backend integration hub and REST API for the **IT312 Final Project: DNSC e-Clearance Hub** (Track A, 4-member group).  
This service integrates heterogeneous office data sources (`Registrar JSON API`, `Library XML`, `Accounting CSV`, `Student Affairs` manual entries, and `Nager.Date` Philippine public holidays), validates signed manifests, maps records into a unified clearance schema, enforces 3-role RBAC, and issues cryptographically signed QR clearance slips.

> **Architecture Note:** The frontend client (Vue 3 + Vite) lives in a separate repository and communicates exclusively with this backend via REST (`/api/v1/`).

---

## 1. System Overview & Integrated Sources

| Office / External System | Format | Ingestion / Integration Mechanism |
| :--- | :--- | :--- |
| **Registrar Masterlist** | `JSON` | Read-only REST API (`IT312_Final_Project_Starter_Kit/registrar_mock_api.py`) with `X-API-Key`, paging, and `503` retry (`Retry-After`). |
| **Library** | `XML` | Nightly export dropped into `drop_folder/` with `.manifest.json` (HMAC-SHA256 + SHA-256 + nonce replay check). |
| **Accounting / Cashier** | `CSV` | Daily balance export dropped into `drop_folder/` with `.manifest.json` (strips thousands commas, logs invalid rows). |
| **Student Affairs** | `JSON` | Manual sign-off / hold entries via Hub REST API (`PATCH /api/v1/hub/clearance/{item_id}/hold\|clear/`). |
| **Nager.Date Public Holidays** | `JSON` | `https://date.nager.at/api/v3/PublicHolidays/2026/PH` for computing N-working-day clearance deadlines skipping weekends & PH holidays. |

---

## 2. Prerequisites

* **Python** `3.13`
* **Database:** MySQL / MariaDB (e.g., XAMPP) **or** SQLite (`USE_SQLITE=True` for zero-setup local runs)
* **Git**

---

## 3. Environment Variables (Names Only)

Copy `.env.example` to `.env` and populate values locally (**never commit `.env` or real secrets**):

```powershell
Copy-Item .env.example .env
```

### Required & Integration Variables
* **Core Django & Security:** `DJANGO_ENV`, `DEBUG`, `DJANGO_SECRET_KEY`, `PASSWORD_PEPPER_1`, `DJANGO_ALLOWED_HOSTS`, `IS_DEPLOYED`
* **Database:** `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `USE_SQLITE`
* **JWT & CORS:** `JWT_SIGNING_KEY`, `JWT_ACCESS_TOKEN_LIFETIME_MINUTES`, `JWT_REFRESH_TOKEN_LIFETIME_DAYS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`
* **IT312 Clearance Hub Integration:** `HMAC_SECRET_KEY`, `REGISTRAR_API_URL`, `REGISTRAR_API_KEY`
* **Optional Services:** `REDIS_URL`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`, `EMAIL_SECRETS_KEY`, `CLOUDINARY_CLOUD_NAME_1`, `CLOUDINARY_API_KEY_1`, `CLOUDINARY_API_SECRET_1`

Generate strong local secrets with:
```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

---

## 4. Setup Steps

1. **Clone the repository and create a virtual environment:**
   ```powershell
   git clone https://github.com/carbajosafroyd/dnsc_clearance_hub_api.git
   cd dnsc_clearance_hub_api
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. **Install dependencies:**
   ```powershell
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

3. **Configure `.env` and run migrations:**
   * If using XAMPP MySQL (`USE_SQLITE=False`), ensure MySQL is started and create database `dnsc_clearance_hub_db`.
   * If using SQLite, set `USE_SQLITE=True` in `.env`.
   ```powershell
   python manage.py check
   python manage.py migrate
   ```

4. **Seed IT312 roles and demo accounts:**
   ```powershell
   python manage.py seed_hub_demo
   ```
   *(Pass `--password <your_dev_password>` or set `HUB_DEMO_PASSWORD` in your shell; otherwise a random local password is generated and printed.)*

   **Seeded Role Accounts:**
   * **Admin (`admin`):** `hub_admin` (`Clearance Management System Admins`)
   * **Office-Scoped Staff (`staff`):** `staff_library`, `staff_accounting`, `staff_sa`, `staff_registrar`
   * **General Signatory Staff (`staff`):** `hub_staff` (`Office Signatory`)
   * **Students (`student`):** `2023-59928` (*Morales, Rhea*), `2026-29417` (*Navarro, Mark*)

---

## 5. How to Run the Mock Registrar API, Importers, Scheduler & Server

### A. Start the Mock Registrar REST API (Terminal 1)
```powershell
cd IT312_Final_Project_Starter_Kit
$env:REGISTRAR_API_KEY="it312-dev-key"
python registrar_mock_api.py
```
Listens on `http://127.0.0.1:8001/api/v1` (requires `X-API-Key` header; deliberately returns `503` on every 10th request).

### B. Pull Official Masterlist from Registrar API (Terminal 2)
```powershell
.\.venv\Scripts\python manage.py sync_registrar
```

### C. Run the Drop-Folder Automation Script (Importer + Manifest Check + Archiver)
Place `.xml` / `.csv` files and their `.manifest.json` files inside `drop_folder/`, or stage the starter kit files automatically:
```powershell
.\.venv\Scripts\python manage.py process_drop_folder --stage-starter-kit
```
* Verifies HMAC-SHA256 manifest signature, SHA-256 file hash, and replay nonce (`ProcessedManifest`).
* Rejects tampered files (such as `IT312_Final_Project_Starter_Kit/tamper_tests/accounting_balances_2026-11-20.csv`).
* Logs dirty records to `ImportRejectLog`, writes timestamped logs to `logs/`, and moves processed files to `archive/`.

### D. Run the Daily "Students on HOLD" Scheduled Summary
```powershell
.\.venv\Scripts\python manage.py generate_hold_summary
```
Generates `reports/hold_summary_YYYY-MM-DD.json` grouped by office (suitable for `cron` or Windows Task Scheduler).

### E. Start the Hub REST API Server
```powershell
.\.venv\Scripts\python manage.py runserver
```
* **API Root:** `http://127.0.0.1:8000/api/v1/`
* **Swagger UI:** `http://127.0.0.1:8000/api/docs/swagger/`
* **ReDoc:** `http://127.0.0.1:8000/api/docs/redoc/`

---

## 6. Running the Automated Test Suite (R17)

Run all unit, security, RBAC, importer, API, and role-based E2E workflow tests:
```powershell
.\.venv\Scripts\python manage.py test api.hub
```

---

## 7. Project Documentation & Postman Artifacts

* **Master Roadmap & Role Ownership:** [docs/IT312_DNSC_CLEARANCE_HUB_ROADMAP.md](docs/IT312_DNSC_CLEARANCE_HUB_ROADMAP.md)
* **Week 15 Checkpoint Specs:**
  * [Solution Design Draft (R3, R4)](docs/week15_checkpoint/01_SOLUTION_DESIGN_DRAFT.md)
  * [Data Mapping Specification (R9)](docs/week15_checkpoint/02_DATA_MAPPING_SPECIFICATION.md)
  * [Hub REST API Specification (R7)](docs/week15_checkpoint/03_HUB_API_SPECIFICATION.md)
* **OpenAPI Schemas:** [openapi-schema.yaml](openapi-schema.yaml) & [openapi-schema.json](openapi-schema.json)
* **Postman Collection & Environment:** [docs/postman/](docs/postman/)
