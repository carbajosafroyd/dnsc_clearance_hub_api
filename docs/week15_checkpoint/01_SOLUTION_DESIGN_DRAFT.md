# Solution Design Draft: DNSC e-Clearance Hub (IT312 Track A)

**Course:** IT312 — Systems Integration and Architecture  
**Project Title:** DNSC e-Clearance Hub  
**Track:** Track A (4-Member Group)  
**Target Institution:** Davao del Norte State College (DNSC)  
**Checkpoint:** Week 15 — Design Checkpoint (Requirements R3, R4)  

---

## 1. Problem Statement & Background

At the end of every semester at Davao del Norte State College (DNSC), students must obtain clearance from multiple administrative offices—specifically the **Registrar**, **Library**, **Accounting / Cashier**, and **Student Affairs**—before they can sit for final examinations, enroll in the next term, or process graduation credentials.

### Current Pain Points
1. **Manual Paper Routing:** Students carry a physical clearance paper form from office to office for manual record checks and handwritten signatures.
2. **Siloed Office Systems & Incompatible Data Formats:** Each office maintains records in a separate system and format:
   - **Registrar:** Masterlist served via REST API (`JSON`).
   - **Library:** Nightly borrower/fine export dropped as `XML`.
   - **Accounting / Cashier:** Daily tuition balance spreadsheet exported as `CSV`.
   - **Student Affairs:** Manual verification of org memberships and borrowed equipment.
3. **Long Queues, Office Closures & Lost Forms:** Students wait in long lines during finals week, visit offices unaware of Philippine public holidays, and must restart from scratch if a paper form is lost.
4. **Lack of Verification & Auditability:** Physical signatures can be forged, and offices have no centralized real-time visibility into which students are on `HOLD` and why.

### Proposed Solution
The **DNSC e-Clearance Hub** replaces paper clearance with a centralized integration hub. Automated scripts verify signed office drop-folder exports, map heterogeneous formats (`JSON`, `XML`, `CSV`) into one unified clearance schema, compute per-office (`CLEARED` or `HOLD` with reason) and overall statuses, enforce role-based access control, compute holiday-aware clearance deadlines, and issue cryptographically signed QR clearance slips.

---

## 2. Stakeholders

| Stakeholder | Role in System | Primary Goals & Interactions |
| :--- | :--- | :--- |
| **DNSC Students** | `student` role | Log in from web/mobile browser, view real-time clearance status per office (`CLEARED` / `HOLD` with reasons and balances), check the clearance deadline, and obtain a verifiable QR clearance slip upon completion. |
| **Office Staff (Library, Accounting, Student Affairs)** | `staff` role | View actionable clearance records for their office, place a `HOLD` with mandatory remarks and amount due, sign off students as `CLEARED`, and verify QR slips at counters. |
| **Registrar / System Administrator** | `admin` role | Synchronize the official student masterlist from the Registrar API, trigger/monitor drop-folder automation, review rejected import logs, audit sign-off/hold trails, and export Registrar reports in `CSV`, `JSON`, and `XML` (with masked IDs for public posting). |
| **IT312 External Office Systems** | Upstream Data Sources | Remain unchanged in their own formats (`Registrar API`, `Library XML`, `Accounting CSV`, `Nager.Date Public Holidays API`); the Hub adapts to them. |

---

## 3. System Architecture Diagram (R3)

Every external office keeps its own system; the Hub's automation layer, security layer, and adapters perform the verification and translation. Clients communicate strictly through the Hub REST API (no direct database access).

```mermaid
flowchart TD
    subgraph Sources["Upstream Data Sources (4 External Systems)"]
        REG["Registrar Mock REST API\n(JSON · Port 8001 · X-API-Key)"]
        LIB["Library Shared Drop Folder\n(Nightly XML + .manifest.json)"]
        ACC["Accounting Shared Drop Folder\n(Daily CSV + .manifest.json)"]
        NAGER["Nager.Date Public API\n(JSON · 2026 PH Public Holidays)"]
    end

    subgraph M1_Automation["Automation Layer (Module 1)"]
        WATCH["process_drop_folder\nVerifies manifests, runs importers,\nwrites logs, moves files to archive/"]
        SCHED["generate_hold_summary\nScheduled daily 'students on HOLD'\nsummary per office"]
    end

    subgraph Hub["DNSC e-Clearance Hub (Django 6 + DRF + MySQL/SQLite)"]
        REG_CLIENT["Registrar Client (M3)\nPaging, 503 Retry-After,\ntimeout & 401/400/404 handling"]
        HOL_CLIENT["Deadline Service (M3)\nN working days skipping weekends\n& Philippine holidays"]
        MAPPERS["Importers + Mappers (M4)\nXML & CSV -> Common Schema\nDirty-data validation -> Reject Log"]
        SEC["Security Layer (M4)\nPBKDF2 + versioned pepper, JWT RBAC,\nAllow-list validation, HMAC manifests,\nReplay nonce check, Signed QR slips, ID masking"]
        DB[("Relational Database (R13)\nParameterized ORM queries only\nStudents, Clearances, Items,\nRejectLogs, ProcessedManifests, AuditLogs")]
        API["Hub REST API (M3)\n8+ JSON/Export endpoints\nStrict RBAC & Standardized Envelopes"]
    end

    subgraph Clients["Decoupled Client Layer (Separate Vue 3 + Vite Repo)"]
        C_STU["Student Portal (R8)\nPer-office status, deadline,\nQR Clearance Slip (M2)"]
        C_STAFF["Office Staff Portal (R8)\nSign off CLEARED or flag HOLD,\nQR Slip Counter Verification"]
        C_ADMIN["Admin / Registrar Portal (R8)\nSync Registrar, Run Drop-Folder,\nReject Logs, Export CSV/JSON/XML"]
    end

    REG -->|JSON Masterlist| REG_CLIENT --> DB
    NAGER -->|PH Holidays JSON| HOL_CLIENT --> DB
    LIB -->|XML + Manifest| WATCH
    ACC -->|CSV + Manifest| WATCH
    WATCH --> SEC --> MAPPERS --> DB
    DB --> SCHED
    DB <--> API
    API <-->|HTTPS / JWT Bearer| C_STU
    API <-->|HTTPS / JWT Bearer| C_STAFF
    API <-->|HTTPS / JWT Bearer| C_ADMIN
```

---

## 4. End-to-End Data Flow

```mermaid
sequenceDiagram
    autonumber
    participant RegAPI as Registrar API (JSON)
    participant Nager as Nager.Date API
    participant Drop as Drop Folder (XML/CSV)
    participant Hub as Hub Backend (DRF)
    participant DB as Database (ORM)
    participant Client as Vue 3 Client

    Note over Hub,RegAPI: 1. Masterlist & Deadline Sync
    Hub->>RegAPI: GET /api/v1/students?page=1&size=20 (X-API-Key)
    RegAPI-->>Hub: 503 Busy (Retry-After: 2) -> Backoff -> 200 OK JSON
    Hub->>DB: Upsert 40 Students (ENROLLED / LOA) + Init 4 Office Items
    Hub->>Nager: GET /api/v3/PublicHolidays/2026/PH
    Nager-->>Hub: 18 PH Holidays -> Compute N working-day deadline

    Note over Drop,DB: 2. Automated Drop-Folder Ingestion
    Hub->>Drop: Scan .xml / .csv + .manifest.json
    Hub->>Hub: Verify HMAC-SHA256 signature, SHA-256 hash & nonce replay check
    alt Tampered or Replayed File
        Hub-->>Hub: Log SECURITY ALERT & reject entire file before parsing
    else Valid Manifest
        Hub->>Hub: Parse & validate each row against Registrar masterlist
        Hub->>DB: Valid rows -> Update Library/Accounting item (CLEARED or HOLD)
        Hub->>DB: Invalid rows -> Write to ImportRejectLog with reason
        Hub->>Drop: Move processed files to archive/ & write timestamped log
    end

    Note over Client,DB: 3. Client Interactions & Verification
    Client->>Hub: POST /api/v1/login/ -> JWT Access + Refresh Tokens
    Client->>Hub: GET /api/v1/hub/students/{id}/clearance/
    Hub-->>Client: Per-office status (CLEARED / HOLD) + overall status
    Client->>Hub: PATCH /api/v1/hub/clearance/{item_id}/clear/ (Staff)
    Hub->>DB: Update item, re-evaluate overall status, write AuditLog
    Client->>Hub: GET /api/v1/hub/verify-slip/{signed_token}/ (Public QR Scan)
    Hub-->>Client: HMAC signature verified -> Authentic Clearance Status
```

---

## 5. Leave of Absence (`LOA`) Student Policy

The Registrar masterlist (`registrar_students.json`) includes one student with `status: "LOA"` (`2025-81367`, Morales, Ana C.). To ensure consistent behavior across all offices:
- **Masterlist Sync:** The student is imported into the Hub database with `s_status = "loa"` (recognized as a valid Registrar masterlist member, so Library/Accounting records for this student are **not** rejected as "unknown student").
- **Clearance Processing:** The student's clearance items are still evaluated from Library and Accounting imports (e.g., `2025-81367` has unreturned books/fines in `library_export_2026-11-20.xml` that must be tracked).
- **Clearance Slip Visibility:** The API explicitly exposes `student_status: "loa"` on all clearance payloads and reports so office staff and the Registrar know the student is on Leave of Absence rather than actively enrolled for the next semester.

---

## 6. Emerging Technology Justification (R4 — 2 Components)

Because our team is a **4-member group**, we selected and justified **two** emerging technology components:

### Component 1: Cryptographic QR Clearance Slip Verification
* **What it is:** Upon clearance completion, the Hub generates an HMAC-SHA256 signed verification token (`{student_id}.{uuid}.{hmac_sig}`) rendered as a high-error-correction **Level-H QR code** on the student's digital clearance slip.
* **Why it fits DNSC:** Paper signatures are trivial to forge or photocopy. A signed QR code lets any office clerk, guard, or enrollment officer scan a student's phone screen and verify clearance authenticity against `/api/v1/hub/verify-slip/{token}/` in under one second—without needing paper stamps or direct database access.
* **Security guarantee:** Even if someone guesses a student ID or alters a token character, HMAC verification fails immediately (`400 Bad Request`).

### Component 2: Decoupled Cloud-Ready API + Mobile-Friendly Vue 3 PWA Client
* **What it is:** A headless Django REST Framework API (container-ready via `Dockerfile`, CORS-enabled, stateless JWT auth) paired with a separate mobile-first **Vue 3 + Vite** web client that students can open from any smartphone browser.
* **Why it fits DNSC:** The core problem states *"shows every student a single clearance status they can check from a phone."* Separating the REST API from the Vue 3 SPA lets students check holds on mobile devices while offices and automated scripts integrate cleanly via REST without coupling UI logic to backend data pipelines.

---

## 7. Digital Transformation Impact

| Dimension | Before (Manual Paper Clearance) | After (DNSC e-Clearance Hub) |
| :--- | :--- | :--- |
| **Student Effort** | Multiple physical trips across campus; waits in queues; lost paper restarts entire process. | Checks unified clearance status per office on phone; sees exact hold reason and balance immediately. |
| **Office Synchronization** | Zero cross-office communication; incompatible `JSON`/`XML`/`CSV` silos. | Automated nightly/daily drop-folder ingestion maps all office records into one schema automatically. |
| **Holiday & Deadline Awareness** | Students arrive on closed holidays; inconsistent deadline notices. | Dynamic deadline engine automatically skips weekends and Philippine public holidays via Nager.Date. |
| **Data Integrity & Audit** | Unverified paper signatures; no central log of who cleared whom. | HMAC-signed import manifests prevent tampering/replay; immutable `AuditLog` tracks every sign-off and hold. |
| **Registrar Reporting** | Manual tallying of physical slips before enrollment. | One-click `CSV`, `JSON`, and `XML` exports with student ID masking (`2023-*****`) for privacy compliance. |
