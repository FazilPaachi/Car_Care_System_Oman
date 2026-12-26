from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.customers.models import Customer
from apps.jobcards.choices import Priority
from apps.jobcards.services import create_job_card
from apps.services.models import Service
from apps.vehicles.models import Vehicle

from .models import ItemCategory, ItemType, PaymentMethod, PaymentStatus, SaleType
from .selectors import get_billing_summary
from .services import (
    add_invoice_item,
    create_invoice_for_job_card,
    create_quick_sale,
    record_payment,
    remove_invoice_item,
    reverse_payment,
    update_invoice_terms,
    void_invoice,
)


class BillingTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="billing_staff",
            password="StrongPassword123!",
            role=User.Roles.RECEPTIONIST,
        )
        self.manager = User.objects.create_user(
            username="billing_mgr",
            password="StrongPassword123!",
            role=User.Roles.MANAGER,
        )
        self.mechanic = User.objects.create_user(
            username="billing_mech",
            password="StrongPassword123!",
            role=User.Roles.MECHANIC,
        )
        self.customer = Customer.objects.create(
            full_name="Test Customer",
            phone_number="+96891234567",
            email="test@example.com",
        )
        self.vehicle = Vehicle.objects.create(
            customer=self.customer,
            registration_number="12345",
            plate_code="AA",
            make="Honda",
            model="CR-V",
            category="SUV",
        )
        self.service = Service.objects.create(
            name="Periodic Service",
            estimated_duration=90,
            base_price=Decimal("20.000"),
        )
        self.job_card = create_job_card(
            vehicle=self.vehicle,
            services=[self.service],
            priority=Priority.NORMAL,
        )

    def test_price_snapshot_preserved_and_3dp_vat_calculation(self):
        self.service.base_price = Decimal("50.000")
        self.service.save()
        invoice = create_invoice_for_job_card(self.job_card, tax_rate=Decimal("5.00"))
        self.assertEqual(invoice.subtotal, Decimal("20.000"))
        self.assertEqual(invoice.tax_amount, Decimal("1.000"))
        self.assertEqual(invoice.total_amount, Decimal("21.000"))
        self.assertTrue(invoice.invoice_number.endswith("-0001"))

    def test_split_payments_create_ledger_rows_and_reversal_resyncs(self):
        invoice = create_invoice_for_job_card(
            self.job_card, tax_rate=Decimal("5.00"), discount_amount=Decimal("0.000")
        )
        invoice = add_invoice_item(
            invoice,
            item_type=ItemType.PART,
            item_category=ItemCategory.FILTER,
            description="Oil Filter",
            quantity=Decimal("2.000"),
            unit_price=Decimal("2.500"),
        )
        # Subtotal = 25.000, VAT 5% = 1.250, Total = 26.250
        self.assertEqual(invoice.total_amount, Decimal("26.250"))

        invoice = record_payment(
            invoice,
            amount=Decimal("10.000"),
            payment_method=PaymentMethod.CASH,
            recorded_by=self.staff,
        )
        self.assertEqual(invoice.payment_status, PaymentStatus.PARTIAL)
        self.assertEqual(invoice.payments.filter(is_active=True).count(), 1)

        invoice = record_payment(
            invoice,
            amount=Decimal("16.250"),
            payment_method=PaymentMethod.CARD,
            reference="NBO-123",
            recorded_by=self.staff,
        )
        self.assertEqual(invoice.payment_status, PaymentStatus.PAID)
        self.assertEqual(invoice.payments.filter(is_active=True).count(), 2)

        card_payment = invoice.payments.get(payment_method=PaymentMethod.CARD)
        invoice = reverse_payment(card_payment, reason="Wrong slip")
        self.assertEqual(invoice.payment_status, PaymentStatus.PARTIAL)
        self.assertEqual(invoice.balance_due, Decimal("16.250"))

        summary = get_billing_summary()
        self.assertEqual(summary["total_collected"], Decimal("10.000"))
        self.assertEqual(summary["total_outstanding"], Decimal("16.250"))

    def test_tax_override_requires_manager_permission(self):
        invoice = create_invoice_for_job_card(self.job_card, tax_rate=Decimal("5.00"))
        with self.assertRaises(ValidationError):
            update_invoice_terms(
                invoice,
                tax_rate=Decimal("5.00"),
                discount_amount=Decimal("0.000"),
                tax_amount_override=Decimal("0.500"),
                override_note="Rounded",
                can_override_tax=False,
            )

        updated = update_invoice_terms(
            invoice,
            tax_rate=Decimal("5.00"),
            discount_amount=Decimal("0.000"),
            tax_amount_override=Decimal("0.500"),
            override_note="Rounded",
            can_override_tax=True,
        )
        self.assertTrue(updated.tax_override)
        self.assertEqual(updated.tax_amount, Decimal("0.500"))
        self.assertEqual(updated.total_amount, Decimal("20.500"))

    def test_quick_sale_without_jobcard_or_customer(self):
        wash = create_quick_sale(
            sale_type=SaleType.WASH,
            items=[{
                "item_type": ItemType.SERVICE,
                "item_category": ItemCategory.WASH,
                "description": "Standard Wash",
                "quantity": Decimal("1.000"),
                "unit_price": Decimal("1.500"),
            }],
            external_bill_no="99001",
            tax_rate=Decimal("0.00"),
            payment_method=PaymentMethod.CASH,
            created_by=self.staff,
        )
        self.assertIsNone(wash.job_card)
        self.assertIsNone(wash.customer)
        self.assertEqual(wash.payment_status, PaymentStatus.PAID)
        self.assertEqual(wash.total_amount, Decimal("1.500"))

    def test_remove_item_and_void_blocks_payment(self):
        invoice = create_invoice_for_job_card(self.job_card, tax_rate=Decimal("5.00"))
        invoice = add_invoice_item(
            invoice,
            item_type=ItemType.PART,
            description="Wiper Blade",
            quantity=Decimal("1.000"),
            unit_price=Decimal("4.000"),
        )
        part_item = invoice.items.get(description="Wiper Blade")
        invoice = remove_invoice_item(part_item)
        self.assertEqual(invoice.subtotal, Decimal("20.000"))
        self.assertEqual(invoice.total_amount, Decimal("21.000"))

        invoice = void_invoice(invoice, note="Duplicate")
        self.assertEqual(invoice.payment_status, PaymentStatus.VOID)
        with self.assertRaises(ValidationError):
            record_payment(
                invoice, amount=Decimal("1.000"), payment_method=PaymentMethod.CASH
            )

    def test_mechanic_blocked_from_billing(self):
        self.client.force_login(self.mechanic)
        response = self.client.get(reverse("billing:list"))
        self.assertEqual(response.status_code, 403)
