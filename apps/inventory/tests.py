from datetime import date
from decimal import Decimal
from io import BytesIO

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.billing.models import ItemCategory, ItemType, PaymentMethod, SaleType
from apps.billing.services import add_invoice_item, create_quick_sale

from .models import StockCategory, StockItem, StockMovement, StockMovementType, StockUnit
from .services import adjust_stock, build_stock_workbook, deduct_stock_for_sale_item, delete_stock_item


class InventoryTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="inv_staff",
            password="StrongPassword123!",
            role=User.Roles.RECEPTIONIST,
        )
        self.mechanic = User.objects.create_user(
            username="inv_mech",
            password="StrongPassword123!",
            role=User.Roles.MECHANIC,
        )
        self.oil = StockItem.objects.create(
            name="Shell Helix 5W-30",
            sku="OIL-5W30",
            category=StockCategory.OIL,
            unit=StockUnit.LTR,
            quantity=Decimal("20.000"),
            reorder_level=Decimal("5.000"),
            cost_price=Decimal("2.500"),
            selling_price=Decimal("4.000"),
        )

    def test_adjust_stock_restock_sale_and_overdraw_guard(self):
        item, mv = adjust_stock(
            self.oil,
            movement_type=StockMovementType.RESTOCK,
            quantity=Decimal("10.000"),
            reference="PO-101",
            user=self.staff,
        )
        self.assertEqual(item.quantity, Decimal("30.000"))
        self.assertEqual(mv.balance_after, Decimal("30.000"))

        item, mv = adjust_stock(
            item,
            movement_type=StockMovementType.SALE,
            quantity=Decimal("26.000"),
            reference="BILL-1",
            user=self.staff,
        )
        self.assertEqual(item.quantity, Decimal("4.000"))
        self.assertTrue(item.is_low_stock)
        self.assertEqual(mv.quantity_change, Decimal("-26.000"))

        with self.assertRaises(ValidationError):
            adjust_stock(
                item,
                movement_type=StockMovementType.SALE,
                quantity=Decimal("10.000"),
                user=self.staff,
            )

    def test_quick_sale_and_invoice_item_auto_deduct_stock(self):
        create_quick_sale(
            sale_type=SaleType.LUBE,
            items=[
                {
                    "item_type": ItemType.PART,
                    "item_category": ItemCategory.OIL,
                    "description": "Shell Helix 5W-30",
                    "quantity": Decimal("4.000"),
                    "unit_price": Decimal("4.000"),
                }
            ],
            sale_date=date(2026, 12, 20),
            external_bill_no="90001",
            tax_rate=Decimal("5.00"),
            payment_method=PaymentMethod.CASH,
            created_by=self.staff,
        )
        self.oil.refresh_from_db()
        self.assertEqual(self.oil.quantity, Decimal("16.000"))

        unpaid_inv = create_quick_sale(
            sale_type=SaleType.MATERIAL,
            items=[
                {
                    "item_type": ItemType.SERVICE,
                    "item_category": ItemCategory.GENERAL,
                    "description": "Inspection",
                    "quantity": Decimal("1.000"),
                    "unit_price": Decimal("1.000"),
                }
            ],
            sale_date=date(2026, 12, 20),
            external_bill_no="90002",
            payment_method=None,
            created_by=self.staff,
        )
        add_invoice_item(
            unpaid_inv,
            item_type=ItemType.PART,
            item_category=ItemCategory.OIL,
            description="shell helix 5w-30",
            quantity=Decimal("2.000"),
            unit_price=Decimal("4.000"),
        )
        self.oil.refresh_from_db()
        self.assertEqual(self.oil.quantity, Decimal("14.000"))
        self.assertEqual(StockMovement.objects.filter(stock_item=self.oil).count(), 2)

        # Clamping at 0 never blocks a sale
        deduct_stock_for_sale_item(
            description="Shell Helix 5W-30",
            quantity=Decimal("50.000"),
            category=ItemCategory.OIL,
            user=self.staff,
        )
        self.oil.refresh_from_db()
        self.assertEqual(self.oil.quantity, Decimal("0.000"))

    def test_stock_views_crud_export_and_mechanic_rbac(self):
        self.client.force_login(self.mechanic)
        self.assertEqual(self.client.get(reverse("inventory:list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("inventory:export_xlsx")).status_code, 403)

        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("inventory:list")).status_code, 200)

        res = self.client.post(
            reverse("inventory:create"),
            {
                "name": "Oil Filter Toyota",
                "sku": "FLT-001",
                "category": StockCategory.FILTER,
                "unit": StockUnit.PCS,
                "quantity": "15.000",
                "reorder_level": "3.000",
                "cost_price": "1.200",
                "selling_price": "2.500",
                "supplier_name": "Muscat Auto",
                "notes": "",
            },
        )
        self.assertEqual(res.status_code, 302)
        flt = StockItem.objects.get(name="Oil Filter Toyota")

        res = self.client.post(
            reverse("inventory:update", args=[flt.pk]),
            {
                "name": "Oil Filter Toyota OEM",
                "sku": "FLT-001",
                "category": StockCategory.FILTER,
                "unit": StockUnit.PCS,
                "quantity": "15.000",
                "reorder_level": "4.000",
                "cost_price": "1.500",
                "selling_price": "3.000",
                "supplier_name": "Muscat Auto",
                "notes": "Updated",
            },
        )
        self.assertEqual(res.status_code, 302)
        flt.refresh_from_db()
        self.assertEqual(flt.name, "Oil Filter Toyota OEM")

        export_res = self.client.get(reverse("inventory:export_xlsx"))
        self.assertEqual(export_res.status_code, 200)
        import openpyxl

        wb = openpyxl.load_workbook(BytesIO(export_res.content), data_only=False)
        self.assertIn("Stock Inventory", wb.sheetnames)

        del_res = self.client.post(reverse("inventory:delete", args=[flt.pk]))
        self.assertEqual(del_res.status_code, 302)
        flt.refresh_from_db()
        self.assertFalse(flt.is_active)

    def test_delete_stock_item_soft_deletes(self):
        delete_stock_item(self.oil)
        self.oil.refresh_from_db()
        self.assertFalse(self.oil.is_active)
        buf = build_stock_workbook()
        self.assertTrue(len(buf.getvalue()) > 0)
