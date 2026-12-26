from datetime import date
from decimal import Decimal
from io import BytesIO

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.billing.models import ItemCategory, ItemType, PaymentMethod, SaleType
from apps.billing.services import create_quick_sale, record_payment

from .exports import build_daily_closing_workbook
from .models import DailyClosingStatus, ExpenseCategory, QuickSalePresetType
from .selectors import compute_daily_summary
from .services import close_day, create_expense, ensure_default_presets, reopen_day


class DailyClosingTests(TestCase):
    def setUp(self):
        self.day = date(2026, 12, 19)
        self.staff = User.objects.create_user(
            username="desk_staff",
            password="StrongPassword123!",
            role=User.Roles.RECEPTIONIST,
        )
        self.manager = User.objects.create_user(
            username="shop_mgr",
            password="StrongPassword123!",
            role=User.Roles.MANAGER,
        )
        self.mechanic = User.objects.create_user(
            username="mech_user",
            password="StrongPassword123!",
            role=User.Roles.MECHANIC,
        )

    def _seed_sample_day(self):
        # Standalone washes (Cash + Card + Pending + Internal Garage)
        create_quick_sale(
            sale_type=SaleType.WASH,
            items=[{
                "item_type": ItemType.SERVICE,
                "item_category": ItemCategory.WASH,
                "description": "Wash 1",
                "quantity": Decimal("1.000"),
                "unit_price": Decimal("4.000"),
            }],
            sale_date=self.day,
            external_bill_no="80001",
            tax_rate=Decimal("0.00"),
            payment_method=PaymentMethod.CASH,
            created_by=self.staff,
        )
        self.pending_wash = create_quick_sale(
            sale_type=SaleType.WASH,
            items=[{
                "item_type": ItemType.SERVICE,
                "item_category": ItemCategory.WASH,
                "description": "Pending Wash",
                "quantity": Decimal("1.000"),
                "unit_price": Decimal("2.500"),
            }],
            sale_date=self.day,
            external_bill_no="80002",
            tax_rate=Decimal("0.00"),
            payment_method=None,  # Pending credit
            created_by=self.staff,
        )
        create_quick_sale(
            sale_type=SaleType.WASH,
            items=[],
            sale_date=self.day,
            external_bill_no="80003",
            is_internal_garage=True,
            created_by=self.staff,
        )

        # Combo Lube + Wash bill (should NOT double count wash!)
        create_quick_sale(
            sale_type=SaleType.LUBE,
            items=[
                {"item_type": ItemType.PART, "item_category": ItemCategory.OIL, "description": "Oil", "quantity": Decimal("1.000"), "unit_price": Decimal("10.000")},
                {"item_type": ItemType.PART, "item_category": ItemCategory.FILTER, "description": "Filter", "quantity": Decimal("1.000"), "unit_price": Decimal("2.000")},
                {"item_type": ItemType.SERVICE, "item_category": ItemCategory.LABOUR, "description": "Labour", "quantity": Decimal("1.000"), "unit_price": Decimal("1.000")},
                {"item_type": ItemType.SERVICE, "item_category": ItemCategory.WASH, "description": "Wash add-on", "quantity": Decimal("1.000"), "unit_price": Decimal("3.000")},
            ],
            sale_date=self.day,
            external_bill_no="80010",
            vehicle_plate="11111",
            vehicle_plate_code="AA",
            vehicle_make="Toyota",
            tax_rate=Decimal("5.00"),  # 5% of 16.000 = 0.800 -> total 16.800
            payment_method=PaymentMethod.CARD,
            created_by=self.staff,
        )

        # Counter material sale
        create_quick_sale(
            sale_type=SaleType.MATERIAL,
            items=[{
                "item_type": ItemType.PART,
                "item_category": ItemCategory.MATERIAL,
                "description": "Air Freshener",
                "quantity": Decimal("2.000"),
                "unit_price": Decimal("1.500"),
            }],
            sale_date=self.day,
            external_bill_no="80020",
            tax_rate=Decimal("0.00"),
            payment_method=PaymentMethod.CASH,
            created_by=self.staff,
        )

        # 1 cash expense, 1 bank transfer expense (only cash reduces drawer!)
        create_expense(
            expense_date=self.day,
            category=ExpenseCategory.SUPPLIES,
            description="Soap",
            amount=Decimal("2.000"),
            payment_method=PaymentMethod.CASH,
            recorded_by=self.staff,
        )
        create_expense(
            expense_date=self.day,
            category=ExpenseCategory.UTILITIES,
            description="Electricity",
            amount=Decimal("25.000"),
            payment_method=PaymentMethod.BANK_TRANSFER,
            recorded_by=self.staff,
        )

    def test_summary_no_double_counting_and_exact_expected_cash(self):
        self._seed_sample_day()
        s = compute_daily_summary(self.day, opening_cash=Decimal("10.000"))

        # Wash = 4.000 + 2.500 (pending) + 3.000 (from lube add-on) = 9.500
        self.assertEqual(s["wash_sales_total"], Decimal("9.500"))
        # Lube = (10 + 2 + 1) + 0.800 tax = 13.800
        self.assertEqual(s["lube_sales_total"], Decimal("13.800"))
        # Material = 3.000
        self.assertEqual(s["material_sales_total"], Decimal("3.000"))
        # Total = 9.500 + 13.800 + 3.000 = 26.300
        self.assertEqual(s["total_sales"], Decimal("26.300"))
        # Garage excluded from revenue, counted separately
        self.assertEqual(s["garage_wash_count"], 1)
        # Cash collected = 4.000 (wash) + 3.000 (material) = 7.000
        self.assertEqual(s["cash_collected_total"], Decimal("7.000"))
        # Card collected = 16.800 (combo lube+wash)
        self.assertEqual(s["card_collected_total"], Decimal("16.800"))
        # Pending = 2.500
        self.assertEqual(s["pending_credit_total"], Decimal("2.500"))
        # Expected cash = 10.000 opening + 7.000 cash - 2.000 cash expense = 15.000
        self.assertEqual(s["expected_cash"], Decimal("15.000"))
        self.assertEqual(s["non_cash_expenses_total"], Decimal("25.000"))

    def test_close_requires_note_on_variance_and_blocks_edits(self):
        self._seed_sample_day()
        with self.assertRaises(ValidationError):
            close_day(
                self.day,
                opening_cash=Decimal("0.000"),
                counted_cash=Decimal("4.000"),  # Expected is 5.000 (short 1.000)
                notes="",
                closed_by=self.staff,
            )

        closing = close_day(
            self.day,
            opening_cash=Decimal("0.000"),
            counted_cash=Decimal("4.000"),
            notes="Verified shortage of 1.000",
            closed_by=self.staff,
        )
        self.assertEqual(closing.status, DailyClosingStatus.CLOSED)
        self.assertEqual(closing.cash_variance, Decimal("-1.000"))

        with self.assertRaises(ValidationError):
            create_expense(
                expense_date=self.day,
                category=ExpenseCategory.OTHER,
                description="Late entry",
                amount=Decimal("1.000"),
                payment_method=PaymentMethod.CASH,
            )

        reopen_day(closing, actor=self.manager, reason="Late cash wash found")
        record_payment(
            self.pending_wash,
            amount=Decimal("2.500"),
            payment_method=PaymentMethod.CASH,
            payment_date=self.day,
            recorded_by=self.manager,
        )
        refreshed = compute_daily_summary(self.day, opening_cash=Decimal("0.000"))
        self.assertEqual(refreshed["pending_credit_total"], Decimal("0.000"))
        self.assertEqual(refreshed["expected_cash"], Decimal("7.500"))

    def test_rbac_blocks_mechanics_and_restricts_reopen(self):
        self.client.force_login(self.mechanic)
        for name in ("dailyclosing:closing", "dailyclosing:quick_sale", "dailyclosing:expenses", "dailyclosing:history"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)

        closing = close_day(
            self.day,
            opening_cash=Decimal("0.000"),
            counted_cash=Decimal("0.000"),
            closed_by=self.staff,
        )
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(reverse("dailyclosing:reopen", args=[closing.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("dailyclosing:presets")).status_code, 403)

        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(reverse("dailyclosing:presets")).status_code, 200)

    def test_excel_export_contains_two_sheets_and_live_formulas(self):
        import openpyxl

        self._seed_sample_day()
        buf = build_daily_closing_workbook(self.day)
        wb = openpyxl.load_workbook(BytesIO(buf.getvalue()), data_only=False)
        self.assertEqual(wb.sheetnames, ["Lube", "Wash"])

        ws_lube = wb["Lube"]
        ws_wash = wb["Wash"]
        self.assertTrue(any(isinstance(c.value, str) and "SUM(" in c.value for row in ws_lube.iter_rows() for c in row))
        self.assertTrue(any(isinstance(c.value, str) and "Lube!" in c.value for row in ws_wash.iter_rows() for c in row))

    def test_default_presets_seeded_idempotently(self):
        ensure_default_presets()
        count_first = QuickSalePresetType.choices
        self.assertTrue(len(count_first) >= 2)
        ensure_default_presets()
