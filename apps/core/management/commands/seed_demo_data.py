import os
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.billing.models import (
    Invoice,
    ItemCategory,
    ItemType,
    PaymentMethod,
)
from apps.billing.models import SaleType
from apps.billing.services import (
    create_invoice_for_job_card,
    create_quick_sale,
    record_payment,
)
from apps.customers.models import Customer
from apps.dailyclosing.models import DailyClosing, ExpenseCategory
from apps.dailyclosing.selectors import compute_daily_summary
from apps.dailyclosing.services import (
    close_day,
    create_expense,
    ensure_default_presets,
)
from apps.inventory.models import StockCategory, StockItem, StockMovementType, StockUnit
from apps.inventory.services import adjust_stock
from apps.jobcards.choices import JobStatus, Priority
from apps.jobcards.services import assign_technician, change_status, create_job_card
from apps.services.models import Service
from apps.vehicles.choices import FuelType, Transmission, VehicleCategory
from apps.vehicles.models import Vehicle


class Command(BaseCommand):
    help = (
        "Seed idempotent Oman workshop demo data (fake customers, vehicles, "
        "job cards, wash/lube/material sales, expenses, stocks, and demo logins) "
        "for client staging previews."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            dest="password",
            default=os.environ.get("DEMO_PASSWORD", "DemoCare@2026!"),
            help="Password to assign to newly created demo accounts (or override with --reset-passwords).",
        )
        parser.add_argument(
            "--reset-passwords",
            action="store_true",
            help="Reset passwords on existing demo_manager and demo_mechanic accounts.",
        )

    def handle(self, *args, **options):
        password = options["password"]
        reset_passwords = options["reset_passwords"]

        with transaction.atomic():
            manager, mgr_created = self._ensure_user(
                username="demo_manager",
                first_name="Salim",
                last_name="Al-Harthi",
                role=User.Roles.MANAGER,
                phone="+96890001001",
                password=password,
                reset_password=reset_passwords,
            )
            mechanic, mech_created = self._ensure_user(
                username="demo_mechanic",
                first_name="Rashid",
                last_name="Al-Balushi",
                role=User.Roles.MECHANIC,
                phone="+96890001002",
                password=password,
                reset_password=reset_passwords,
            )

            ensure_default_presets()
            services = self._seed_services()
            customers = self._seed_customers()
            vehicles = self._seed_vehicles(customers)
            self._seed_stocks(manager)

            seeded_transactions = False
            if not Invoice.objects.filter(external_bill_no__startswith="DM-").exists():
                self._seed_job_cards(vehicles, services, manager, mechanic)
                self._seed_sales_and_closing(manager)
                seeded_transactions = True

        self.stdout.write(self.style.SUCCESS("Demo data check complete."))
        if seeded_transactions:
            self.stdout.write(self.style.SUCCESS("Seeded sample job cards, sales, expenses, and yesterday's closing."))
        else:
            self.stdout.write("Sample transactions already exist (skipped duplicates).")

        if mgr_created or mech_created or reset_passwords:
            self.stdout.write(
                f"Demo logins -> Manager: demo_manager | Mechanic: demo_mechanic | Password: {password}"
            )
        else:
            self.stdout.write("Demo logins ready: demo_manager (Manager), demo_mechanic (Mechanic).")

    def _ensure_user(self, *, username, first_name, last_name, role, phone, password, reset_password):
        user, created = User.objects.get_or_create(
            username=username,
            defaults={
                "first_name": first_name,
                "last_name": last_name,
                "role": role,
                "phone_number": phone,
                "email": f"{username}@example.com",
            },
        )
        if created or reset_password:
            user.set_password(password)
            user.save(update_fields=["password", "updated_at"])
        return user, created

    def _seed_services(self):
        specs = [
            ("Engine Oil & Filter Change", "Full oil drain, filter swap, and fluid top-up.", 35, Decimal("12.000")),
            ("Full Car Wash & Vacuum", "Exterior foam wash, interior vacuum, and tire shine.", 25, Decimal("2.500")),
            ("Brake Pad Replacement", "Front or rear brake pad replacement with rotor check.", 60, Decimal("18.500")),
            ("AC Gas Refill & Leak Check", "R134a AC pressure test and recharge.", 45, Decimal("15.000")),
            ("Wheel Alignment & Balancing", "4-wheel computerized alignment and balancing.", 50, Decimal("10.000")),
            ("40,000 km Periodic Service", "Comprehensive multi-point inspection and service.", 120, Decimal("45.000")),
            ("Battery Test & Replacement", "Load test, terminal cleaning, and battery swap.", 20, Decimal("5.000")),
        ]
        services = {}
        for name, desc, duration, price in specs:
            obj, _ = Service.objects.get_or_create(
                name=name,
                defaults={
                    "description": desc,
                    "estimated_duration": duration,
                    "base_price": price,
                },
            )
            services[name] = obj
        return services

    def _seed_customers(self):
        specs = [
            ("Tariq Al-Kindi", "+96891110001", "tariq.demo@example.com", "Al Khuwair, Muscat"),
            ("Amina Al-Lawati", "+96891110002", "amina.demo@example.com", "Qurum, Muscat"),
            ("Hassan Al-Zadjali", "+96891110003", "hassan.demo@example.com", "Al Seeb, Muscat"),
            ("Fatima Al-Hinai", "+96891110004", "fatima.demo@example.com", "Bawshar, Muscat"),
            ("Yusuf Al-Mawali", "+96891110005", "yusuf.demo@example.com", "Ruwi, Muscat"),
            ("Noor Al-Said", "+96891110006", "noor.demo@example.com", "Al Mouj, Muscat"),
        ]
        customers = []
        for full_name, phone, email, address in specs:
            obj, _ = Customer.objects.get_or_create(
                phone_number=phone,
                defaults={
                    "full_name": full_name,
                    "email": email,
                    "address": address,
                },
            )
            customers.append(obj)
        return customers

    def _seed_vehicles(self, customers):
        specs = [
            (customers[0], "12458", "AA", "Toyota", "Land Cruiser", 2022, "White", VehicleCategory.SUV, FuelType.PETROL, Transmission.AUTOMATIC, 64200),
            (customers[1], "88412", "BB", "Nissan", "Patrol", 2023, "Silver", VehicleCategory.SUV, FuelType.PETROL, Transmission.AUTOMATIC, 38500),
            (customers[2], "55109", "D", "Lexus", "LX570", 2021, "Black", VehicleCategory.SUV, FuelType.PETROL, Transmission.AUTOMATIC, 81400),
            (customers[3], "33920", "Y", "Hyundai", "Tucson", 2020, "Blue", VehicleCategory.SUV, FuelType.PETROL, Transmission.AUTOMATIC, 52800),
            (customers[4], "77401", "A", "Toyota", "Hilux", 2019, "Grey", VehicleCategory.PICKUP, FuelType.DIESEL, Transmission.MANUAL, 112500),
            (customers[5], "44218", "H", "Kia", "Sportage", 2024, "Red", VehicleCategory.SUV, FuelType.PETROL, Transmission.AUTOMATIC, 14600),
            (customers[0], "66015", "AA", "Toyota", "Corolla", 2021, "Pearl", VehicleCategory.SEDAN, FuelType.HYBRID, Transmission.AUTOMATIC, 47300),
        ]
        vehicles = []
        for cust, reg, code, make, model, year, color, cat, fuel, trans, odo in specs:
            obj, _ = Vehicle.objects.get_or_create(
                registration_number=reg,
                defaults={
                    "customer": cust,
                    "plate_code": code,
                    "make": make,
                    "model": model,
                    "manufacture_year": year,
                    "color": color,
                    "category": cat,
                    "fuel_type": fuel,
                    "transmission": trans,
                    "odometer_reading": odo,
                },
            )
            vehicles.append(obj)
        return vehicles

    def _seed_stocks(self, manager):
        specs = [
            ("Shell Helix Ultra 5W-30", "OIL-SH530", StockCategory.OIL, StockUnit.LTR, Decimal("48.000"), Decimal("10.000"), Decimal("2.400"), Decimal("3.800"), "Muscat Lubricants LLC"),
            ("Castrol GTX 10W-40", "OIL-CX1040", StockCategory.OIL, StockUnit.LTR, Decimal("6.000"), Decimal("10.000"), Decimal("1.900"), Decimal("3.200"), "Gulf Oil Traders"),  # Low stock
            ("Toyota Oil Filter 90915", "FLT-TOY01", StockCategory.FILTER, StockUnit.PCS, Decimal("22.000"), Decimal("5.000"), Decimal("1.500"), Decimal("2.750"), "Saud Bahwan Parts"),
            ("Nissan Oil Filter 15208", "FLT-NSN02", StockCategory.FILTER, StockUnit.PCS, Decimal("3.000"), Decimal("5.000"), Decimal("1.400"), Decimal("2.500"), "Oman Auto Parts"),  # Low stock
            ("Drain Plug Washer 12mm", "PLG-W12", StockCategory.PLUG, StockUnit.PCS, Decimal("60.000"), Decimal("15.000"), Decimal("0.150"), Decimal("0.500"), "Saud Bahwan Parts"),
            ("Air Freshener Ocean", "MAT-AF01", StockCategory.MATERIAL, StockUnit.PCS, Decimal("35.000"), Decimal("8.000"), Decimal("0.450"), Decimal("1.000"), "Muscat Care Supplies"),
            ("Brake Fluid DOT 4", "MAT-BF04", StockCategory.MATERIAL, StockUnit.BTL, Decimal("18.000"), Decimal("5.000"), Decimal("0.900"), Decimal("1.500"), "Gulf Oil Traders"),
            ("Dashboard Polish Spray", "CON-DP01", StockCategory.CONSUMABLE, StockUnit.CAN, Decimal("14.000"), Decimal("4.000"), Decimal("0.600"), Decimal("1.000"), "Muscat Care Supplies"),
        ]
        for name, sku, cat, unit, qty, reorder, cost, sell, supplier in specs:
            item, created = StockItem.objects.get_or_create(
                category=cat,
                name=name,
                defaults={
                    "sku": sku,
                    "unit": unit,
                    "quantity": Decimal("0.000"),
                    "reorder_level": reorder,
                    "cost_price": cost,
                    "selling_price": sell,
                    "supplier_name": supplier,
                },
            )
            if created:
                adjust_stock(
                    item,
                    movement_type=StockMovementType.RESTOCK,
                    quantity=qty,
                    reference="INIT-DEMO",
                    note="Opening demo inventory",
                    user=manager,
                )

    def _seed_job_cards(self, vehicles, services, manager, mechanic):
        today = timezone.localdate()

        # 1. Urgent IN_PROGRESS card assigned to demo_mechanic (ideal to test Completed live sync!)
        jc1 = create_job_card(
            vehicle=vehicles[0],
            services=[services["Engine Oil & Filter Change"], services["Full Car Wash & Vacuum"]],
            priority=Priority.URGENT,
            remarks="Customer waiting at lounge — test marking Completed as demo_mechanic.",
            odometer_reading=64500,
        )
        for line in jc1.services.all():
            assign_technician(line, mechanic)
        first_line = jc1.services.first()
        change_status(first_line, JobStatus.IN_PROGRESS, mechanic, note="Draining old engine oil.")

        # 2. High NOT_STARTED card assigned to demo_mechanic
        jc2 = create_job_card(
            vehicle=vehicles[1],
            services=[services["Brake Pad Replacement"]],
            priority=Priority.HIGH,
            remarks="Squeaking sound from front brakes.",
            odometer_reading=38900,
        )
        assign_technician(jc2.services.first(), mechanic)

        # 3. Normal WAITING_FOR_PARTS card
        jc3 = create_job_card(
            vehicle=vehicles[2],
            services=[services["AC Gas Refill & Leak Check"]],
            priority=Priority.NORMAL,
            remarks="Checking compressor valve stock.",
            odometer_reading=81650,
        )
        l3 = jc3.services.first()
        assign_technician(l3, mechanic)
        change_status(l3, JobStatus.IN_PROGRESS, mechanic, note="Pressure test started.")
        change_status(l3, JobStatus.WAITING_FOR_PARTS, mechanic, note="Waiting for O-ring seal.")

        # 4. Completed & PAID job card invoice (today)
        jc4 = create_job_card(
            vehicle=vehicles[3],
            services=[services["Wheel Alignment & Balancing"], services["Battery Test & Replacement"]],
            priority=Priority.NORMAL,
            remarks="Completed on schedule.",
            odometer_reading=53000,
        )
        for line in jc4.services.all():
            assign_technician(line, mechanic)
            change_status(line, JobStatus.IN_PROGRESS, mechanic, note="Started.")
            change_status(line, JobStatus.COMPLETED, mechanic, note="Verified and done.")
        inv4 = create_invoice_for_job_card(jc4, tax_rate=Decimal("5.00"), sale_date=today, created_by=manager)
        inv4.external_bill_no = "DM-JC-101"
        inv4.save(update_fields=["external_bill_no", "updated_at"])
        record_payment(
            inv4,
            amount=inv4.total_amount,
            payment_method=PaymentMethod.CARD,
            payment_date=today,
            reference="NBO-POS-4401",
            recorded_by=manager,
        )

        # 5. Completed & UNPAID job card invoice (yesterday — shows in Pending Credit!)
        jc5 = create_job_card(
            vehicle=vehicles[4],
            services=[services["40,000 km Periodic Service"]],
            priority=Priority.LOW,
            remarks="Fleet account — invoice pending collection.",
            odometer_reading=112850,
        )
        for line in jc5.services.all():
            assign_technician(line, mechanic)
            change_status(line, JobStatus.IN_PROGRESS, mechanic)
            change_status(line, JobStatus.COMPLETED, mechanic)
        inv5 = create_invoice_for_job_card(
            jc5,
            tax_rate=Decimal("5.00"),
            discount_amount=Decimal("2.000"),
            sale_date=today - timedelta(days=1),
            created_by=manager,
        )
        inv5.external_bill_no = "DM-JC-100"
        inv5.save(update_fields=["external_bill_no", "updated_at"])

    def _seed_sales_and_closing(self, manager):
        today = timezone.localdate()
        yesterday = today - timedelta(days=1)

        # Spread sample quick sales over the last 6 days + today for weekly/monthly reports
        for days_ago in range(5, 0, -1):
            sale_day = today - timedelta(days=days_ago)
            create_quick_sale(
                sale_type=SaleType.WASH,
                items=[{
                    "item_type": ItemType.SERVICE,
                    "item_category": ItemCategory.WASH,
                    "description": "SUV / Saloon Wash",
                    "quantity": Decimal("1.000"),
                    "unit_price": Decimal("2.000"),
                }],
                sale_date=sale_day,
                external_bill_no=f"DM-W-{days_ago}01",
                tax_rate=Decimal("0.00"),
                payment_method=PaymentMethod.CASH,
                created_by=manager,
            )
            create_quick_sale(
                sale_type=SaleType.LUBE,
                items=[
                    {"item_type": ItemType.PART, "item_category": ItemCategory.OIL, "description": "Shell Helix Ultra 5W-30", "quantity": Decimal("4.000"), "unit_price": Decimal("3.800")},
                    {"item_type": ItemType.PART, "item_category": ItemCategory.FILTER, "description": "Toyota Oil Filter 90915", "quantity": Decimal("1.000"), "unit_price": Decimal("2.750")},
                    {"item_type": ItemType.SERVICE, "item_category": ItemCategory.LABOUR, "description": "Lube Service Labour", "quantity": Decimal("1.000"), "unit_price": Decimal("2.000")},
                ],
                sale_date=sale_day,
                external_bill_no=f"DM-L-{days_ago}01",
                vehicle_plate=f"10{days_ago}22",
                vehicle_plate_code="AA",
                vehicle_make="Toyota",
                contact_phone=f"+9689222000{days_ago}",
                tax_rate=Decimal("5.00"),
                payment_method=PaymentMethod.CARD if days_ago % 2 == 0 else PaymentMethod.CASH,
                created_by=manager,
            )

        # Today's rich mix: Cash wash, Pending wash, Internal Garage wash, Combo Lube+Wash with discount & material, Material sale
        create_quick_sale(
            sale_type=SaleType.WASH,
            items=[{"item_type": ItemType.SERVICE, "item_category": ItemCategory.WASH, "description": "4x4 / Full Wash", "quantity": Decimal("1.000"), "unit_price": Decimal("2.500")}],
            sale_date=today,
            external_bill_no="DM-W-001",
            tax_rate=Decimal("0.00"),
            payment_method=PaymentMethod.CASH,
            created_by=manager,
        )
        create_quick_sale(
            sale_type=SaleType.WASH,
            items=[{"item_type": ItemType.SERVICE, "item_category": ItemCategory.WASH, "description": "Premium Wash", "quantity": Decimal("1.000"), "unit_price": Decimal("4.000")}],
            sale_date=today,
            external_bill_no="DM-W-002",
            tax_rate=Decimal("0.00"),
            payment_method=None,  # Pending credit wash
            notes="Regular customer — pay at evening pickup",
            created_by=manager,
        )
        create_quick_sale(
            sale_type=SaleType.WASH,
            items=[],
            sale_date=today,
            external_bill_no="DM-W-003",
            is_internal_garage=True,
            notes="Courtesy wash after brake job",
            created_by=manager,
        )
        create_quick_sale(
            sale_type=SaleType.LUBE,
            items=[
                {"item_type": ItemType.PART, "item_category": ItemCategory.OIL, "description": "Castrol GTX 10W-40", "quantity": Decimal("4.000"), "unit_price": Decimal("3.200")},
                {"item_type": ItemType.PART, "item_category": ItemCategory.FILTER, "description": "Nissan Oil Filter 15208", "quantity": Decimal("1.000"), "unit_price": Decimal("2.500")},
                {"item_type": ItemType.PART, "item_category": ItemCategory.PLUG, "description": "Drain Plug Washer 12mm", "quantity": Decimal("1.000"), "unit_price": Decimal("0.500")},
                {"item_type": ItemType.PART, "item_category": ItemCategory.MATERIAL, "description": "Brake Fluid DOT 4", "quantity": Decimal("1.000"), "unit_price": Decimal("1.500")},
                {"item_type": ItemType.SERVICE, "item_category": ItemCategory.LABOUR, "description": "Lube Service Labour", "quantity": Decimal("1.000"), "unit_price": Decimal("2.500")},
                {"item_type": ItemType.SERVICE, "item_category": ItemCategory.WASH, "description": "Car Wash (add-on)", "quantity": Decimal("1.000"), "unit_price": Decimal("2.000")},
            ],
            sale_date=today,
            external_bill_no="DM-L-001",
            vehicle_plate="90415",
            vehicle_plate_code="BB",
            vehicle_make="Nissan",
            contact_phone="+96893334444",
            discount_amount=Decimal("1.000"),
            tax_rate=Decimal("5.00"),
            payment_method=PaymentMethod.CARD,
            payment_reference="NBO-POS-4402",
            created_by=manager,
        )
        create_quick_sale(
            sale_type=SaleType.MATERIAL,
            items=[{"item_type": ItemType.PART, "item_category": ItemCategory.MATERIAL, "description": "Air Freshener Ocean", "quantity": Decimal("2.000"), "unit_price": Decimal("1.000")}],
            sale_date=today,
            external_bill_no="DM-M-001",
            tax_rate=Decimal("0.00"),
            payment_method=PaymentMethod.CASH,
            created_by=manager,
        )

        # Sample expenses (yesterday & today)
        create_expense(
            expense_date=yesterday,
            category=ExpenseCategory.SUPPLIES,
            description="Car shampoo & microfiber cloths",
            amount=Decimal("4.500"),
            payment_method=PaymentMethod.CASH,
            receipt_ref="REC-109",
            recorded_by=manager,
        )
        create_expense(
            expense_date=today,
            category=ExpenseCategory.PETTY_CASH,
            description="Staff drinking water & tea",
            amount=Decimal("2.000"),
            payment_method=PaymentMethod.CASH,
            receipt_ref="REC-110",
            recorded_by=manager,
        )
        create_expense(
            expense_date=today,
            category=ExpenseCategory.UTILITIES,
            description="Monthly water tanker refill",
            amount=Decimal("18.000"),
            payment_method=PaymentMethod.BANK_TRANSFER,
            receipt_ref="BNK-208",
            recorded_by=manager,
        )

        # Close yesterday cleanly so Closing History shows a balanced record (today remains open!)
        if not DailyClosing.objects.filter(closing_date=yesterday, is_active=True).exists():
            y_summary = compute_daily_summary(yesterday, opening_cash=Decimal("25.000"))
            close_day(
                yesterday,
                opening_cash=Decimal("25.000"),
                counted_cash=y_summary["expected_cash"],
                notes="Demo closed day — balanced.",
                bank_name="NBO",
                bank_balance=Decimal("420.500"),
                custodian_name="Salim",
                custodian_cash_balance=Decimal("50.000"),
                closed_by=manager,
            )
