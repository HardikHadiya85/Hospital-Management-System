# CareCore Hospital Management System (HMS)

A modular Hospital Management System built with **Python Flask**, **SQLAlchemy + MySQL**, and **HTML5 / CSS3 / JavaScript**.

## Completed Modules

- **Modern Hospital Dashboard**: Role-specific KPI cards, live department overview, quick actions, and interactive 30-day charts (`/dashboard`).
- **Auth & RBAC**: `bcrypt` password hashing, CSRF protection, HTTP-only session cookies, and role-based access for `Admin`, `Doctor`, `Receptionist`, and `Patient`.
- **Patient Management**: Auto-generated `HMS-P-XXXXX` MRN, patient registration, search/pagination, allergies, baseline notes, visit history, and ownership-safe portal profile editing.
- **Doctor, Department & Schedule Management**: Department CRUD, doctor onboarding, consultation fees, and overlap-safe weekly schedule blocks.
- **Appointments & Consultations**: Real-time slot availability API, concurrent double-booking prevention, daily queue tokens, status lifecycle, vitals, diagnosis, and medical history.
- **Pharmacy & Medicine Inventory**: Medicine catalog, batch & expiry tracking, low-stock/near-expiry alerts, multi-item prescriptions, atomic stock dispensing, and stock ledger.
- **Billing & Payments**: Itemized invoices (auto-populated from consultation fees & dispensed medicines + custom charges), tax/discount math, partial & full payments, overpayment prevention, and printable receipts.
- **Reports, Analytics & Audit Logs**: Date-filtered operational, financial, and pharmacy analytics, charts, CSV exports (`appointments`, `revenue`, `inventory`), and admin audit trail.

---

## Local Development

1. Create and activate a virtual environment:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. Configure `.env` from `.env.example` and initialize MySQL:
   ```bash
   cp .env.example .env
   flask --app app init-db
   ```
3. Start the server:
   ```bash
   python app.py
   ```
4. Run tests:
   ```bash
   pytest -v
   ```

---

## Hosting on PythonAnywhere (Flask + MySQL)

1. **Upload / Clone Code**:
   Upload this folder (excluding `.venv` and local `.env`) or clone via Git into `/home/<username>/hospital-dbms`.

2. **Create Virtual Environment & Install Dependencies** (PythonAnywhere **Bash** console):
   ```bash
   cd ~/hospital-dbms
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. **Create MySQL Database**:
   - Open the **Databases** tab in PythonAnywhere, set your MySQL password, and create a database named `hospital_hms` (PythonAnywhere creates `<username>$hospital_hms`).
   - Note your MySQL host shown on that page (`<username>.mysql.pythonanywhere-services.com`).

4. **Create Production `.env`**:
   ```bash
   cd ~/hospital-dbms
   cp .env.example .env
   ```
   Generate a strong secret key:
   ```bash
   python3 -c "import secrets; print(secrets.token_hex(32))"
   ```
   Edit `.env` with production values:
   ```env
   FLASK_ENV=production
   FLASK_DEBUG=0
   SECRET_KEY=<paste-generated-hex-key>
   TRUST_PROXY=true
   SESSION_COOKIE_SECURE=true

   DB_HOST=<username>.mysql.pythonanywhere-services.com
   DB_PORT=3306
   DB_USER=<username>
   DB_PASSWORD=<your-pythonanywhere-mysql-password>
   DB_NAME=<username>$hospital_hms
   DB_UNIX_SOCKET=
   ```

5. **Initialize Schema & Seed Demo Accounts**:
   ```bash
   cd ~/hospital-dbms
   source .venv/bin/activate
   flask --app app init-db
   ```

6. **Configure the Web App** (PythonAnywhere **Web** tab):
   - Add a new web app -> **Manual configuration** -> choose matching Python version (e.g. 3.12 / 3.11).
   - **Virtualenv**: `/home/<username>/hospital-dbms/.venv`
   - **Static files**: URL `/static/` -> Directory `/home/<username>/hospital-dbms/static`
   - **WSGI configuration file** (replace its contents with):
     ```python
     import sys
     from pathlib import Path

     project_home = Path("/home/<username>/hospital-dbms")
     if str(project_home) not in sys.path:
         sys.path.insert(0, str(project_home))

     from wsgi import application
     ```

7. **Reload & Verify**:
   - Click **Reload** in the Web tab.
   - Visit `https://<username>.pythonanywhere.com/health` and confirm `"database": "connected"`.
   - Visit `https://<username>.pythonanywhere.com/login` and sign in (change seeded demo passwords in production).
