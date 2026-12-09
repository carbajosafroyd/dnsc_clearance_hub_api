# 10-Minute Promo & Demo Video — Setup & Timeline

**Goal:** Pitch **DNSC e-Clearance Hub** like a real product ready for campus rollout while proving all core features work live in under 10 minutes.

## Timeline (10:00 Total)
| Time | Who | Focus | Screen |
| :-: | :--- | :--- | :--- |
| `0:00 – 2:15` | **Member 1** | Problem, Pitch & Architecture | Landing page + Architecture diagram |
| `2:15 – 4:45` | **Member 4** | Student Mobile Experience & QR Slip | Mobile viewport (`2023-59928`) + `/verify/` |
| `4:45 – 7:15` | **Member 3** | Staff Sign-Off, Audit Log & Exports | Staff (`staff_sa`) + Export CSV/JSON/XML |
| `7:15 – 9:30` | **Member 2** | Registrar Sync, Tamper Block & Tests | Admin (`hub_admin`) + `44/44` test output |
| `9:30 – 10:00` | **Member 1** | Closing Pitch | Landing / Live site recap |

## 5-Minute Pre-Recording Checklist
1. **Wake up Render (2 mins early):**
   - Open `https://e-clearance-alpha.vercel.app/`
   - Open `https://dnsc-registrar-mock-api.onrender.com/api/v1/health` (wait for `{"status": "ok"}`)
2. **Pre-open 3 Browser Windows (so nobody wastes time logging in on camera):**
   - **Window 1 (Normal):** `hub_admin` logged in on Admin Dashboard
   - **Window 2 (Incognito):** `staff_sa` (or `staff_library`) logged in on Staff Dashboard
   - **Window 3 (Mobile-sized or Phone):** `2023-59928` logged in on Student Dashboard
3. **Prepare Upload Files in One Folder (`drop_folder/`):**
   - `drop_folder/accounting_balances_2026-11-20.csv` + `.manifest.json` (freshly signed so it won't trigger replay on the first upload)
   - `IT312_Final_Project_Starter_Kit/tamper_tests/accounting_balances_2026-11-20.csv` + your signed `.manifest.json` (for the tamper test)
4. **Terminal Ready (for Member 2):** Have your `manage.py test api.hub` (`44 tests OK`) screenshot or terminal output ready to flash for 5 seconds.
5. **Audio & Video:** Record `1080p` MP4, speak naturally (don't read word-for-word), and keep transitions under 3 seconds.
