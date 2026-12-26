# GarageOS — Car Service Management System

A Django web application for managing a car service / repair workshop: customers, vehicles, service catalog, job cards, mechanic workflows, role-based access control, and status audit trails.

## Features

### Workshop Operations
- **Role-aware Dashboard** — Live customer, vehicle, in-progress, today's jobs, and completed metrics for staff; personal queue counts and next tasks for mechanics.
- **Customer Management** — Search, create, edit, view (with active vehicles), paginate, and safely archive customers (blocked while open job cards exist). Unified international/formatted phone validation (`+` and 8–15 digits).
- **Vehicle Management** — Search, create, edit, view (with active service history), paginate, and safely archive vehicles. Automatic registration normalization and runtime manufacture-year validation.
- **Service Catalog** — Create, edit, paginate, and activate/deactivate services with estimated durations.
- **Job Cards & Workflow** — Create and edit job cards with priority ordering (`Urgent` → `Low`), check-in **odometer reading** (auto-updates vehicle odometer when higher), atomic `JC-YYYY-XXXX` numbering, price-snapshotted service lines, soft-removal/reactivation of unstarted services, mechanic assignment, status transitions with **full `JobCardStatusLog` audit history**, bulk cancel with optional reason note, and A4 print-friendly job cards.
- **Invoicing & Billing** — Create GST invoices (`INV-YYYY-XXXX`) from job cards, add/remove parts & consumables, configure GST % & discount (CGST/SGST split display), record partial or full payments (`Cash`, `UPI`, `Card`, `Bank Transfer`), void invoices, track collected/outstanding revenue on the dashboard, and print A4 Tax Invoices.
- **Customer Notifications** — Send real Email alerts (Django email backend / SMTP) and log WhatsApp/SMS notifications (`Ready for Pickup`, `Job Card Created`, `Invoice Ready`, `Custom`) with zero-config one-click **WhatsApp Web (`wa.me`)** launch links and full notification history.
- **Mechanic "My Work" View** — Focused task queue with single-query tab counts and quick status updates.
- **Authentication & RBAC** — Global login enforcement (`LoginRequiredMiddleware`), custom `User` model (`Admin`, `Manager`, `Receptionist`, `Mechanic`), `MechanicAccessMiddleware` (blocks restricted namespaces including `/admin/`, `/billing/`, `/notifications/`), profile editing, password change, and staff account management.

### UI / UX
- Built with **Tailwind CSS** (replaces Bootstrap), inline SVG icons, responsive collapsible mobile sidebar drawer, active navigation states, soft-tinted semantic badges, accessible native `<dialog>` confirmation modals, dismissible notifications, and clean A4 print styling.

## Tech Stack

- **Backend:** Python 3.12+, Django 6.0.7, PostgreSQL (`psycopg2-binary`), `django-environ`, Pillow
- **Frontend:** Tailwind CSS (`v3.4` config + Play CDN default; optional local CLI build for production/offline)

## Project Structure

```text
Car_Service_System/
├── manage.py
├── requirements.txt
├── package.json                  # Optional Tailwind CSS build scripts
├── tailwind.config.js
├── config/
│   ├── settings/                 # base.py, development.py, production.py
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
└── apps/
    ├── accounts/                 # Custom User, roles, RBAC middleware/mixins, staff management
    ├── billing/                  # Invoice, InvoiceItem, GST/discount calculation, payments, print
    ├── core/                     # BaseModel, shared constants/normalizers, Tailwind form helpers
    ├── customers/                # Customer CRUD, soft-archive service, selectors
    ├── notifications/            # NotificationLog, email delivery, WhatsApp deep-links
    ├── vehicles/                 # Vehicle CRUD, runtime validators, odometer history
    ├── services/                 # Service catalog CRUD, base_price & active toggle
    ├── jobcards/                 # JobCard, JobCardService, JobCardStatusLog, workflow services
    └── dashboard/                # Role-aware dashboard, static assets, Tailwind templates
```

## Getting Started

### Prerequisites
- Python 3.12+
- PostgreSQL running locally or reachable over the network
- *(Optional)* Node.js 18+ if compiling Tailwind CSS locally for production/offline hosting

### 1. Clone and install dependencies

```bash
git clone https://github.com/FazilPaachi/Car_Service_System.git
cd Car_Service_System

python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Create the database

```bash
createdb car_service_db
```

### 3. Configure environment variables

Create a `.env` file in the project root (git-ignored):

```env
SECRET_KEY=change-me-to-a-long-random-string
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

DB_NAME=car_service_db
DB_USER=postgres
DB_PASSWORD=your_password
DB_HOST=localhost
DB_PORT=5432

# Optional email settings (defaults to console backend in dev)
EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
DEFAULT_FROM_EMAIL=no-reply@garageos.local
```

For production (`DJANGO_SETTINGS_MODULE=config.settings.production`), also set:

```env
ALLOWED_HOSTS=your-domain.com
CSRF_TRUSTED_ORIGINS=https://your-domain.com
SECURE_SSL_REDIRECT=True

EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.your-provider.com
EMAIL_PORT=587
EMAIL_HOST_USER=your-smtp-user
EMAIL_HOST_PASSWORD=your-smtp-password
EMAIL_USE_TLS=True
```

Time zone defaults to `Asia/Kolkata`.

### 4. Migrate and run

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

### 5. *(Optional)* Build Tailwind CSS locally

Templates currently load Tailwind Play CDN so the app renders immediately without a Node build step. For production or offline workshop networks:

```bash
npm install
npm run build:css
```

Then replace the CDN `<script>` tag in `base.html`, `accounts/login.html`, `jobcards/jobcard_print.html`, and `billing/invoice_print.html` with:

```html
<link rel="stylesheet" href="{% static 'css/output.css' %}">
```

## Running Tests

```bash
python manage.py check
python manage.py test
```

Test suites cover `accounts`, `billing`, `customers`, `dashboard`, `jobcards`, `notifications`, `services`, and `vehicles`.

## Roadmap

- [ ] SMS / WhatsApp Business API webhook integration for automated delivery
- [ ] Parts inventory stock tracking linked to invoice items
- [ ] Manager workload & turnaround-time analytics

## License

No license has been specified yet.
