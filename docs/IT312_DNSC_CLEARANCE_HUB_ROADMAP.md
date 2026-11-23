# IT312 DNSC e-Clearance Hub — Master Engineering Roadmap & Group Playbook

**Document Code:** IT312-ROADMAP-2026  
**Project Track:** Track A — DNSC e-Clearance Hub  
**Team Composition:** 4 Members  
**Backend Stack:** Python 3.13, Django 6.0, Django REST Framework 3.16.1, MySQL / SQLite  
**Frontend Stack:** Vue 3, Vite, Tailwind CSS, Axios  
**Academic Target:** Davao del Norte State College (DNSC) | IT312: Systems Integration & Architecture  

---

## 1. Executive Timeline & Deliverables Overview

The IT312 project lifecycle spans 5 academic weeks (Weeks 14 to 18). Code is frozen at the end of Week 17, and the live demo/oral defense is conducted in Week 18.

```mermaid
gantt
    title IT312 5-Week Master Engineering Timeline
    dateFormat  YYYY-MM-DD
    section Week 14: Kick-Off & Setup
    Team Formation, Role Contracts & Stack Agreement :done,    w14_1, 2026-11-23, 2d
    LMS Submission: Team List, Repo Link, Stack Note  :active,  w14_2, 2026-11-24, 2d
    Backend Scaffolding (api.hub) & DB Configuration  :         w14_3, 2026-11-25, 3d
    Frontend Repo Initialization (Vue 3 + Vite)       :         w14_4, 2026-11-26, 2d

    section Week 15: Design Checkpoint
    Solution Design Document (R3, R4)                 :         w15_1, 2026-11-28, 4d
    Data Mapping Specification Matrix (R9)            :         w15_2, 2026-11-30, 3d
    Hub REST API Specification Table (R7)             :         w15_3, 2026-12-01, 3d
    LMS Design Checkpoint Submission (5-Pt Penalty)   :milestone, w15_m, 2026-12-04, 0d

    section Week 16: Progress Demo in Lab
    Registrar API Client with 503 Retry & Paging (R5) :         w16_1, 2026-12-05, 3d
    XML & CSV Importers with Reject Logging (R9)      :         w16_2, 2026-12-06, 4d
    Initial 3+ Hub REST API Endpoints Working         :         w16_3, 2026-12-08, 3d
    Live 5-Minute Lab Demo (Working Importers + API)   :milestone, w16_m, 2026-12-10, 0d

    section Week 17: Feature Complete & Freeze
    Drop-Folder Automation & Scheduled Summary (R1,R2):        w17_1, 2026-12-11, 3d
    HMAC Manifest Validator & Replay Defense (R14)    :        w17_2, 2026-12-12, 3d
    Signed Slip Verification & Masked Reports (R15,R16):       w17_3, 2026-12-14, 2d
    Vue 3 Frontend Views (Student, Staff, Admin) (R8) :        w17_4, 2026-12-12, 5d
    Execute 20+ Automated Unit/Security Tests (R17)   :        w17_5, 2026-12-15, 3d
    Outside Evaluation: 30 Raters, Sheets & Photos(R18):       w17_6, 2026-12-15, 4d
    LMS Checkpoint Submission & CODE FREEZE           :milestone, w17_m, 2026-12-18, 0d

    section Week 18: Final Assessment & Defense
    Compile Final Documentation PDF (Chapters 1-5)    :        w18_1, 2026-12-19, 3d
    Consolidate Appendices A-I & Backup Video         :        w18_2, 2026-12-21, 2d
    Live 10-Min Demo + 5-Min Q&A Defense (100 Points) :milestone, w18_m, 2026-12-23, 0d
```

---

## 2. The 4-Member Role Ownership & Commit Attribution Matrix

> [!CAUTION]
> **Academic Integrity & Grading Rule (Course Syllabus Page 4 & 9):**  
> *"Every group member owns one role and must commit their own code. The instructor checks the Git history, and during the demo any member may be asked to explain any part of the system. A member with no commits in their role gets 0 for the individual score."*  
> Work must be strictly committed by each member under their own Git author name and institutional email.

| Role | Assigned Requirements | Modules & Files Owned | Key Deliverables & Git Branches |
| :--- | :--- | :--- | :--- |
| **Member 1 (Lead & Frontend/QA)** | R3, R4, R8, R17 | `docs/`, `dnsc_clearance_hub_web/` (Vue 3 frontend), `api/hub/tests/test_e2e.py`, `README.md` | Architecture doc, Vue 3 client portal, master test runner, project management. Branch: `feature/frontend-ui` |
| **Member 2 (API Developer)** | R5, R6, R7 | `api/hub/clients/registrar_client.py`, `api/hub/clients/holiday_client.py`, `api/hub/views/`, `api/hub/urls.py` | External API clients (paging, 503 retry, holidays), Hub REST API endpoints (8+), API spec table. Branch: `feature/api-clients` |
| **Member 3 (Data Integration Engineer)** | R1, R2, R9, R10 | `api/hub/importers/xml_importer.py`, `api/hub/importers/csv_importer.py`, `api/hub/automation/`, `api/hub/exports/` | XML & CSV adapters, dirty data reject logging, drop folder watcher, scheduled hold summary, CSV/JSON/XML exports. Branch: `feature/data-importers` |
| **Member 4 (Security Engineer)** | R11, R12, R13, R14, R15, R16 | `api/hub/security/manifest_validator.py`, `api/hub/security/slip_signer.py`, `api/hub/security/masking.py`, `api/hub/tests/test_security.py` | HMAC manifest verification, tamper/replay defense, signed slip token & QR verification, student ID masking, security test suite. Branch: `feature/security-manifests` |

---

## 3. Week-by-Week Detailed Engineering Roadmap

### 🏁 Week 14: Kick-Off, Environment Setup & Stack Alignment
*Target: Baseline working, team assigned, LMS Kick-Off submitted.*

#### Team Deliverables:
- [ ] **Initial Group Meeting:** Present project strategy, assign the 4 roles, confirm responsibilities.
- [ ] **LMS Submission (Week 14):**
  - Team member roster and assigned roles.
  - Track chosen: Track A (DNSC e-Clearance Hub).
  - GitHub repository link (invite instructor as collaborator).
  - Stack notification: *"Python 3 with Django REST Framework and MySQL/SQLite backend; Vue 3 + Vite frontend."*
- [ ] **Git Configuration on All Member Laptops:**
  ```bash
  git config user.name "Your Full Name"
  git config user.email "your.id@dnsc.edu.ph"
  ```
- [ ] **Backend Baseline Setup:**
  - Create and activate Python virtual environment (`python -m venv .venv`).
  - Configure `.env` from `.env.example` (MySQL credentials or `USE_SQLITE=True`).
  - Run initial migrations: `python manage.py migrate`.
  - Start development server: `python manage.py runserver`.
- [ ] **Scaffold Dedicated Hub App:**
  - Create app: `python manage.py startapp hub api/hub`.
  - Register `"api.hub"` in `config/settings/base.py`.
  - Initialize models for `ProcessedManifest` and `ImportRejectLog`.
- [ ] **Frontend Initialization (Member 1):**
  - Initialize Vue 3 + Vite in dedicated repository `dnsc_clearance_hub_web`:
    ```bash
    npm create vite@latest dnsc_clearance_hub_web -- --template vue
    cd dnsc_clearance_hub_web
    npm install axios vue-router pinia lucide-vue-next
    npm install -D tailwindcss postcss autoprefixer
    ```

---

### 📐 Week 15: Design Checkpoint & Formal Specifications
*Target: Solution Design, Mapping Specification, and API Specification submitted on LMS.*  
*(Note: 5-point deduction for missing this checkpoint!)*

#### Team Deliverables:
- [ ] **Solution Design Draft (R3, R4 — Member 1):**
  - **Problem Statement:** Bottlenecks of end-of-semester paper clearances, signature lines, lost forms.
  - **Architecture Diagram:** Comprehensive Mermaid flow of the 4 sources, Hub adapters, SQLite/MySQL persistence, and Vue 3 frontend.
  - **Emerging Technology Justifications (2 selected):**
    1. *Cryptographic QR Clearance Slip (R4, R15):* Segno-rendered Level-H QR code carrying HMAC-signed tokens for real-time mobile verification by office clerks.
    2. *Cloud Microservices / PWA Deployment (R4):* Deployment on Render/Vercel with containerized environment (`Dockerfile`).
- [ ] **Data Mapping Specification Table (R9 — Member 3):**
  - Formulate mapping matrices for Library XML and Accounting CSV:
    - *Source Field $\rightarrow$ Common Schema Field $\rightarrow$ Transformation Rule $\rightarrow$ Reject Condition.*
    - Document handling for anomalies discovered in starter kit:
      - Library: Malformed names (`PASCUAL Ramil`), bad student IDs (`2026-1234`), unknown programs (`BSHM`), invalid dates (`31/09/2026`), negative fines (`-5.00`), duplicate cards (`LIB-0029`), ghost IDs not in masterlist (`2025-77777`).
      - Accounting: Currency thousands separators (`"10,450.50"`), corrupted rows with non-numeric text (`abc`), ghost students (`2023-55555`).
      - Registrar: Student on Leave of Absence (`LOA`).
- [ ] **Hub REST API Specification Table (R7 — Member 2):**
  - Document all endpoints with HTTP methods, paths, request payloads, response schemas, and status codes (`200 OK`, `201 Created`, `400 Bad Request`, `401 Unauthorized`, `403 Forbidden`, `404 Not Found`, `503 Service Unavailable`).
- [ ] **Submit Week 15 Design Package to LMS.**

---

### 🧪 Week 16: Progress Demo in the Lab
*Target: 5-minute live lab demo: working importers, Registrar API client, and at least 3 Hub endpoints.*  
*(Note: 5-point deduction for missing this checkpoint!)*

#### Team Deliverables:
- [ ] **Registrar API Client (R5 — Member 2):**
  - Implement `api/hub/clients/registrar_client.py`:
    - Connects to mock server `http://127.0.0.1:8001/api/v1/students`.
    - Transmits header `X-API-Key`.
    - Handles pagination loops (`page`, `size`) until `has_next == False`.
    - Exponential backoff handling for deliberate `503 Service Unavailable` respecting `Retry-After` header.
    - Synchronizes 40 students into the local database.
- [ ] **XML & CSV Importers (R9 — Member 3):**
  - Implement `api/hub/importers/xml_importer.py` (Library XML).
  - Implement `api/hub/importers/csv_importer.py` (Accounting CSV).
  - Connect error handlers to write invalid records into `ImportRejectLog`.
- [ ] **First 3+ Hub Endpoints Operational (R7 — Member 2):**
  1. `POST /api/v1/hub/sync/registrar/`: Triggers Registrar sync and returns count of imported students.
  2. `GET /api/v1/hub/students/`: Lists students with computed clearance status.
  3. `GET /api/v1/hub/students/{student_id}/clearance/`: Returns status per office (Library, Accounting, Student Affairs).
- [ ] **Execute Live 5-Minute Lab Demo with Instructor.**

---

### 🔒 Week 17: Feature Complete, Security Hardening & Code Freeze
*Target: Complete all R1–R16 features, run 20+ automated test cases, start 30 outside user evaluations, freeze code.*

#### Team Deliverables:
- [ ] **Drop Folder Automation Script (R1 — Member 3):**
  - `api/hub/automation/process_drop_folder.py`:
    - Scans `drop_folder/`.
    - Verifies manifest HMAC and file hash via `ManifestValidator` (R14).
    - Rejects tampered files (`tamper_tests/`) and replayed nonces.
    - Invokes XML and CSV importers.
    - Writes timestamped log: `logs/drop_folder_YYYY-MM-DD.log`.
    - Moves clean files to `archive/`.
- [ ] **Scheduled Hold Summary (R2 — Member 3):**
  - `api/hub/automation/generate_hold_summary.py`: Generates daily breakdown of students on `HOLD` per office.
  - Document Windows Task Scheduler / cron invocation command.
- [ ] **Public Holidays API Integration (R6 — Member 2):**
  - `api/hub/clients/holiday_client.py`: Fetches `https://date.nager.at/api/v3/PublicHolidays/2026/PH`.
  - Calculates clearance deadline: $N$ working days, skipping Saturdays, Sundays, and Philippine holidays.
- [ ] **Registrar Multi-Format Report Exports (R10, R16 — Member 3 & Member 4):**
  - `GET /api/v1/hub/reports/clearance/?format=csv`
  - `GET /api/v1/hub/reports/clearance/?format=json`
  - `GET /api/v1/hub/reports/clearance/?format=xml`
  - All public reports feature masked student IDs: `2023-*****` (R16).
- [ ] **Signed Slip & Public QR Verification (R15 — Member 4):**
  - Generates HMAC-signed clearance slip token.
  - Public endpoint `GET /api/v1/hub/verify-slip/{token}/` validates authentic slips.
- [ ] **Client UI per Role (R8 — Member 1):**
  - Student Dashboard (status per office, hold remarks, downloadable QR slip).
  - Staff Dashboard (sign-off / hold interface per office).
  - Admin Dashboard (sync masterlist, process drop folder, view reject log, export reports).
- [ ] **Automated Test Suite Execution (R17 — All Members, 20+ Test Cases):**
  - Run `python manage.py test api.hub`.
  - Verify mapping tests, API retry tests, SQL injection immunity, tampered file rejection, unauthorized access rejection.
- [ ] **Outside User Evaluation (R18 — All Members):**
  - Conduct live evaluation with **30 outside raters**:
    - 15 students from other IT312 sets (5 each from Sets A–D).
    - 3 DNSC faculty instructors.
    - 12 students from other year levels/institutes.
  - Collect signed rating sheets and take 30 matching photos with the system on screen.
- [ ] **CODE FREEZE:** Tag release `v1.0.0-final` in Git.

---

### 🏆 Week 18: Final Documentation, Demo Video & Oral Defense
*Target: 100-point final presentation, 10-minute live demo + 5-minute Q&A defense.*

#### Team Deliverables:
- [ ] **Compile Master Final Documentation PDF (Chapters 1–5 & Appendices A–I):**
  - *Title Page & Abstract (max 250 words)*
  - *Chapter 1:* Introduction, problem statement, objectives, scope.
  - *Chapter 2:* Solution design, architecture diagram, emerging tech justification.
  - *Chapter 3:* Implementation (Automation R1–R2, APIs R5–R8, Data Mapping R9–R10, Security R11–R16).
  - *Chapter 4:* Testing results (R17) & Rater Evaluation statistical analysis with weighted mean (R18).
  - *Chapter 5:* Conclusion, future enhancements.
  - *Appendix A:* Summary of Ratings (Mean per item and verbal interpretation).
  - *Appendix B:* 30 Accomplished Rating Sheets (scanned).
  - *Appendix C:* Photo Documentation (30 photos with captions).
  - *Appendix D:* Rater Masterlist.
  - *Appendix E:* Complete API Specification Table.
  - *Appendix F:* Data Mapping Specification Tables.
  - *Appendix G:* Test Report Matrix (20+ test cases).
  - *Appendix H:* User Guide with Screenshots.
  - *Appendix I:* Team Contributions Table with commit hashes.
- [ ] **Record Backup Demo Video:** 5–7 minute screen recording demonstrating all flows in case of live network failure.
- [ ] **Peer Evaluation Forms:** Submitted individually by each member.
- [ ] **Live 10-Minute Demo & 5-Minute Individual Q&A Defense.**

---

## 4. Immediate Next Steps: What To Do & Prepare First

Follow this numbered pre-flight checklist immediately to kick off the project smoothly:

```mermaid
flowchart TD
    S1["1. Conduct Team Kick-Off Meeting\n(Assign the 4 Roles & Share this Roadmap)"] --> S2["2. Week 14 LMS Kick-Off Submission\n(Team list, roles, repo link, stack note)"]
    S2 --> S3["3. Configure Git Attribution\n(Set git name and email on all 4 laptops)"]
    S3 --> S4["4. Setup Local Environment\n(Virtualenv, dependencies, .env, DB migrate)"]
    S4 --> S5["5. Scaffold api.hub Module\n(Create models, run migrations, verify boot)"]
    S5 --> S6["6. Branch Out to Work\n(api-clients, data-importers, security, frontend)"]
```

### Action Items:

1. **Step 1: Host Your Team Meeting**
   - Share this roadmap document with your 3 groupmates.
   - Walk through the 4 roles and secure verbal agreement on who owns which role.
2. **Step 2: Submit Week 14 Kick-Off to LMS**
   - Template note for your instructor:
     > *"Good day, Sir/Ma'am. For our IT312 Final Project, our team is choosing **Track A: DNSC e-Clearance Hub**. Our group consists of 4 members: [Name 1] (Lead & Frontend/QA), [Name 2] (API Developer), [Name 3] (Data Integration Engineer), and [Name 4] (Security Engineer).  
     > Our repository is available at [GitHub Repo URL]. For our architecture, we are utilizing **Python 3 with Django REST Framework and MySQL/SQLite** for our backend Hub REST API, and **Vue 3 + Vite** for our client portal."*
3. **Step 3: Enforce Git Author Configuration**
   - Each member runs `git config user.name "Full Name"` and `git config user.email "id@dnsc.edu.ph"`.
   - Create the 4 feature branches: `feature/frontend-ui`, `feature/api-clients`, `feature/data-importers`, `feature/security-manifests`.
4. **Step 4: Verify Local Backend & Mock Server**
   - Terminal 1 (Mock Registrar API):
     ```bash
     cd IT312_Final_Project_Starter_Kit
     REGISTRAR_API_KEY=it312-dev-key python registrar_mock_api.py
     ```
   - Terminal 2 (Django Backend Server):
     ```bash
     python manage.py migrate
     python manage.py runserver
     ```
5. **Step 5: Scaffold `api.hub` & Start Week 15 Tasks**
   - We will create `api/hub` with models for manifests and reject logs, enabling your API Developer and Data Integration Engineer to write clean, modular code!



i want to change thi