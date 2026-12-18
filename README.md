# Car Service System

A Django web application for managing a car service / repair shop: customers, their vehicles, the services offered, and job cards that track work through the workshop.

> **Status:** early development. Customer management and the vehicle foundation are in place; job cards, services and accounts are modelled but not yet exposed through views.

## Features

### Implemented
- **Customer management** – list, create and view customers (UUID primary keys, unique validated phone numbers, soft-active flag).
- **Vehicle data model** – registration number (auto-normalised to uppercase, no spaces), make, model, variant, manufacture year, colour, category, fuel type, transmission, odometer reading, chassis and engine numbers. Each vehicle belongs to a customer.
- **Dashboard shell** – base layout, navbar, sidebar and reusable template components (search bar, pagination, form fields, messages, empty state, customer card).
- **Role-based user model** – custom `User` with roles: Admin, Manager, Receptionist, Mechanic.

### Modelled, UI pending
- **Service catalog** – named services with estimated duration (minutes).
- **Job cards** – link a customer and vehicle, with job number, priority and remarks.
- **Job card services** – each service line on a job card has an assigned mechanic, status, remarks, and start/completion timestamps.

## Tech stack

- Python 3
- Django 6.0
- PostgreSQL (via `psycopg2-binary`)
- `django-environ` for configuration
- Pillow

## Project structure

```
car_service_system/
├── manage.py
├── requirements.txt
├── config/
│   ├── settings/          # base.py, development.py, production.py
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
└── apps/
    ├── accounts/          # custom User model with roles
    ├── core/              # BaseModel (UUID pk, timestamps, is_active), constants
    ├── customers/         # models, forms, views, urls, services, selectors
    ├── vehicles/          # models, forms, choices
    ├── services/          # service catalog
    ├── jobcards/          # JobCard, JobCardService, status/priority choices
    └── dashboard/         # templates and dashboard view
```

## Getting started

### Prerequisites
- Python 3.12+
- PostgreSQL running locally or reachable over the network

### 1. Clone and create a virtual environment

```bash
git clone https://github.com/FazilPaachi/Car_Service_System.git
cd Car_Service_System

python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Create the database

```bash
createdb car_service_db         # or create it with your preferred PostgreSQL tool
```

### 3. Configure environment variables

Create a `.env` file in the project root (it is git-ignored):

```env
SECRET_KEY=change-me-to-a-long-random-string
DEBUG=True

DB_NAME=car_service_db
DB_USER=postgres
DB_PASSWORD=your_password
DB_HOST=localhost
DB_PORT=5432
```

`SECRET_KEY` and all `DB_*` variables are required. `DEBUG` defaults to `True` if omitted.

### 4. Migrate and run

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Then open:

| URL | Description |
|---|---|
| http://127.0.0.1:8000/ | Dashboard |
| http://127.0.0.1:8000/customers/ | Customer list |
| http://127.0.0.1:8000/customers/new/ | Add a customer |
| http://127.0.0.1:8000/admin/ | Django admin |

Until the vehicle, service and job card screens are built, use the Django admin to manage those records.

## Data model overview

```
Customer 1───* Vehicle
Customer 1───* JobCard *───1 Vehicle
JobCard  1───* JobCardService *───1 Service
JobCardService *───0..1 User (role = Mechanic)
```

All domain models inherit from `BaseModel`, which provides a UUID primary key, `created_at`, `updated_at` and an indexed `is_active` flag.

## Roadmap

- [ ] Vehicle routes (add / edit / list per customer)
- [ ] Customer edit view
- [ ] Authentication, login-required views and role-based permissions
- [ ] Job card creation and workflow (assign mechanics, track status)
- [ ] Service catalog management screens
- [ ] Dashboard metrics (open jobs, completed today, etc.)
- [ ] Invoicing and billing
- [ ] Tests

## Running tests

```bash
python manage.py test
```

## License

No license has been specified yet.
