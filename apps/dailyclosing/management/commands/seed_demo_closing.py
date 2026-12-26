from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.billing.models import ItemCategory, ItemType, PaymentMethod, SaleType
from apps.billing.services import create_quick_sale
from apps.dailyclosing.models import ExpenseCategory
from apps.dailyclosing.services import create_expense, ensure_default_presets


class Command(BaseCommand):
    help = "Seed 100% synthetic (non-PII) demo wash, lube, material, and expense records for testing."

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            type=str,
            default="",
            help="Target business date in YYYY-MM-DD format (defaults to today).",
        )

    def handle(self, *args, **options):
        ensure_default_presets()
        raw_date = options["date"]
        target_date = date.fromisoformat(raw_date) if raw_date else timezone.localdate()

        # Synthetic standalone washes (fake bill numbers & prices)
        demo_washes = [
            ("90001", Decimal("1.500"), PaymentMethod.CASH, False),
            ("90002", Decimal("2.500"), PaymentMethod.CARD, False),
            ("90003", Decimal("4.000"), PaymentMethod.CARD, False),
            ("90004", Decimal("1.500"), PaymentMethod.CASH, False),
            ("90005", Decimal("3.000"), PaymentMethod.CASH, False),
            ("90006", Decimal("2.000"), None, False),  # Pending credit
            ("90007", Decimal("0.000"), None, True),   # Internal garage wash
        ]
        for bill, amt, method, is_garage in demo_washes:
            items = [] if is_garage else [{
                "item_type": ItemType.SERVICE,
                "item_category": ItemCategory.WASH,
                "description": "Demo Car Wash",
                "quantity": Decimal("1.000"),
                "unit_price": amt,
            }]
            create_quick_sale(
                sale_type=SaleType.WASH,
                items=items,
                sale_date=target_date,
                external_bill_no=bill,
                is_internal_garage=is_garage,
                tax_rate=Decimal("0.00"),
                payment_method=method,
            )

        # Synthetic lube jobs (including one combo lube + wash bill!)
        create_quick_sale(
            sale_type=SaleType.LUBE,
            items=[
                {"item_type": ItemType.PART, "item_category": ItemCategory.OIL, "description": "5W-30 Synthetic (Demo)", "quantity": Decimal("1.000"), "unit_price": Decimal("12.000")},
                {"item_type": ItemType.PART, "item_category": ItemCategory.FILTER, "description": "Oil Filter Std", "quantity": Decimal("1.000"), "unit_price": Decimal("2.500")},
                {"item_type": ItemType.SERVICE, "item_category": ItemCategory.LABOUR, "description": "Lube Labour", "quantity": Decimal("1.000"), "unit_price": Decimal("1.500")},
                {"item_type": ItemType.SERVICE, "item_category": ItemCategory.WASH, "description": "Wash Add-on", "quantity": Decimal("1.000"), "unit_price": Decimal("2.000")},
            ],
            sale_date=target_date,
            external_bill_no="90010",
            vehicle_plate="12345",
            vehicle_plate_code="AA",
            vehicle_make="Toyota",
            contact_phone="90000001",
            tax_rate=Decimal("5.00"),
            payment_method=PaymentMethod.CARD,
        )
        create_quick_sale(
            sale_type=SaleType.LUBE,
            items=[
                {"item_type": ItemType.PART, "item_category": ItemCategory.OIL, "description": "10000km Oil (Demo)", "quantity": Decimal("1.000"), "unit_price": Decimal("10.000")},
                {"item_type": ItemType.PART, "item_category": ItemCategory.FILTER, "description": "Filter Type B", "quantity": Decimal("1.000"), "unit_price": Decimal("2.000")},
                {"item_type": ItemType.PART, "item_category": ItemCategory.PLUG, "description": "Drain Plug", "quantity": Decimal("1.000"), "unit_price": Decimal("0.500")},
                {"item_type": ItemType.SERVICE, "item_category": ItemCategory.LABOUR, "description": "Lube Labour", "quantity": Decimal("1.000"), "unit_price": Decimal("1.000")},
            ],
            sale_date=target_date,
            external_bill_no="90011",
            vehicle_plate="54321",
            vehicle_plate_code="BB",
            vehicle_make="Hyundai",
            contact_phone="",
            tax_rate=Decimal("5.00"),
            payment_method=PaymentMethod.CASH,
        )

        # Synthetic counter materials
        create_quick_sale(
            sale_type=SaleType.MATERIAL,
            items=[{
                "item_type": ItemType.PART,
                "item_category": ItemCategory.MATERIAL,
                "description": "Air Freshener (Demo)",
                "quantity": Decimal("2.000"),
                "unit_price": Decimal("1.000"),
            }],
            sale_date=target_date,
            external_bill_no="90020",
            tax_rate=Decimal("0.00"),
            payment_method=PaymentMethod.CASH,
        )

        # Synthetic expenses (1 Cash, 1 Bank Transfer)
        create_expense(
            expense_date=target_date,
            category=ExpenseCategory.SUPPLIES,
            description="Car shampoo drums (Demo)",
            amount=Decimal("6.500"),
            payment_method=PaymentMethod.CASH,
        )
        create_expense(
            expense_date=target_date,
            category=ExpenseCategory.UTILITIES,
            description="Water bill transfer (Demo)",
            amount=Decimal("12.000"),
            payment_method=PaymentMethod.BANK_TRANSFER,
        )

        self.stdout.write(
            self.style.SUCCESS(f"Seeded synthetic demo daily closing data for {target_date}.")
        )
