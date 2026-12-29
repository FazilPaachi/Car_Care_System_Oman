# Car Care Centre — Workshop & Daily Cash Closing System

A Django web application for managing a car care / lube & wash workshop: customers, vehicles, job cards, **quick counter sales (Wash / Lube / Materials)**, split **Payment ledger**, itemized **Expenses**, **Daily Cash Closing reconciliation**, **two-sheet Excel (`.xlsx`) export**, RBAC, and audit trails.

Defaults to **Oman (`OMR`, 3 decimal places, `5%` VAT, `Asia/Muscat`)** and can be switched to any currency/tax regime (including `INR` / `18%` GST) via `.env`.

## New Features Added in This Edition

- **Configurable Currency & Tax (`.env`-driven)** — `WORKSHOP_NAME`, `CURRENCY_CODE`, `CURRENCY_SYMBOL`, `CURRENCY_DECIMALS` (`3` for `OMR`, `2` for `INR`), `TAX_LABEL` (`VAT`/`GST`), `DEFAULT_TAX_RATE`, `TAX_SPLIT_CGST_SGST`, and `TIME_ZONE`.
- **Quick Counter Sales (`/closing/quick-sale/`)** — Fast 1-tap preset entry for **Car Wash** (with `Internal Garage` and `Pending` credit toggles), **Lube Service** (optional Wash add-on on the same bill — zero double-counting), and **Counter Materials** without requiring a `JobCard` or `Customer`.
- **Payment Ledger (`Payment` model)** — Tracks every Cash / Card / Bank Transfer / UPI payment separately with `payment_date`, POS reference, staff user, and Manager/Admin reversal.
- **Expenses (`/closing/expenses/`)** — Itemized daily expenses split into **Cash** vs **Card/Bank** so only cash expenses reduce expected drawer cash.
- **Daily Cash Closing (`/closing/`)** — Calculates `Opening Cash + Cash Collected − Cash Expenses = Expected Cash`, includes an optional OMR denomination helper, flags Short/Excess variance (requiring a note before closing), supports optional Bank & Custodian balances, locks closed days, and lets Managers/Admins reopen with an audit note.
- **Dashboard Snapshot & Reports** — Live "Today's Sales & Cash Closing" panel on the staff dashboard (hidden from mechanics), Closing History, and date-range Sales Reports (`/closing/reports/`).
- **Excel Export (`/closing/<YYYY-MM-DD>/export.xlsx`)** — Clean two-sheet (`Lube` + `Wash`) `.xlsx` workbook with live `SUM` formulas, cross-sheet links, itemized expenses, and `0.000` formatting.
- **Synthetic Demo Seed** — Run `python manage.py seed_demo_closing` for anonymized demo data (zero real PII).

## First-Time Setup

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # Configure DB & currency/tax settings

python manage.py makemigrations
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_demo_closing   # Optional anonymized sample day
python manage.py runserver
```

## Running Tests

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

## Client Demo / Staging Preview

Seed a full, realistic Oman workshop dataset (customers, vehicles, job cards, multi-day wash/lube/material sales, expenses, stocks with low-stock alerts, yesterday's closed report, and demo Manager/Mechanic logins):

```bash
python manage.py seed_demo_data --password "YourStrongDemoPassword!"
```

- Demo logins created: `demo_manager` (Manager) and `demo_mechanic` (Mechanic).
- Open `demo_mechanic` in a second tab or phone to mark a job **Completed** and watch the `demo_manager` Dashboard / Job Card screens auto-update.
- Safe to run repeatedly — skips duplicate transactions if demo bills (`DM-*`) already exist.

### Deploy to Render (24/7 Blueprint)
This repo includes `Dockerfile`, `entrypoint.sh`, and `render.yaml`. Connect the GitHub repo in Render → **New Blueprint Instance** to provision a PostgreSQL database and web service automatically with `SEED_DEMO_DATA=true`. Check `DEMO_PASSWORD` in your Render service's Environment tab for the generated demo password.

### Deploy with Docker / Google Cloud Run
```bash
docker build -t car-care-oman .
docker run -p 8080:8080 \
  -e SECRET_KEY="long-random-secret" \
  -e ALLOWED_HOSTS="*" \
  -e CSRF_TRUSTED_ORIGINS="https://your-service-url.run.app" \
  -e DATABASE_URL="postgres://user:pass@host:5432/dbname" \
  -e SEED_DEMO_DATA="true" \
  -e DEMO_PASSWORD="YourStrongDemoPassword!" \
  car-care-oman
```

> **Privacy Note:** Real workshop spreadsheets (`*.xlsx`, `*.xls`) are ignored via `.gitignore` and must never be committed.
