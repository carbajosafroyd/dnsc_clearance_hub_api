# Member 2 — Sync, Automation & Security Under the Hood (`7:15 – 9:30`)

**Role:** Prove that the backend isn't just a CRUD app—it handles real integration failures, dirty files, tampering, and automated tests.

---

### `[7:15 – 7:55]` Resilient Registrar Sync
- **Screen:** Browser logged in as **`hub_admin`** on the Admin Integrations view. Click **Sync Registrar**.
- **Say (natural talking points):**
  > "Behind the scenes, everything starts with the Registrar masterlist. Clicking **Sync Registrar** pulls all 40 students from the Registrar API, handles pagination, automatically retries if the upstream server returns a `503` busy error, and provisions student login accounts in the background."

### `[7:55 – 8:55]` Signed Drop-Folder & Tamper Rejection
- **Screen:** Upload the valid signed CSV (`drop_folder/accounting_balances_2026-11-20.csv` + `.manifest.json`), then upload the tampered CSV (`tamper_tests/accounting_balances_2026-11-20.csv` + `.manifest.json`), then open **Reject Log**.
- **Say:**
  > "For offices that export files—like Library XML and Accounting CSV—we don't blindly trust uploads. Every file must come with an HMAC-SHA256 signed manifest.
  >
  > When I upload a valid signed Accounting export, it verifies the signature, parses formatting like thousands commas, and updates student balances. Any dirty rows—like unknown students, impossible dates, or negative fines—are isolated in our **Reject Log** instead of crashing the import.
  >
  > Now watch what happens if someone edits even one balance to `0.00` after signing..." *(upload tampered file)* "...our validator catches the SHA-256 mismatch and rejects the entire file before a single row is parsed. Replaying an old manifest is blocked too via nonce tracking."

### `[8:55 – 9:30]` Verified Reliability (`R17` & `R18`)
- **Screen:** Flash terminal / screenshot showing `manage.py test api.hub` (`Ran 44 tests ... OK`), plus a quick mention of the 30 raters.
- **Say:**
  > "We also backed this up with **44 automated tests** covering data mapping, RBAC, SQL injection defense, tampered files, and full end-to-end workflows—all 44 passing—plus real usability evaluations from **30 external raters** across different sets, year levels, and instructors."
- **Handoff:** *"Back to Member 1 to wrap it up."*
