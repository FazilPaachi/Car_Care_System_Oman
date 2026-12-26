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

from .models import ItemType, PaymentMethod, PaymentStatus
from .selectors import get_billing_summary
from .services import (
    add_invoice_item,
    create_invoice_for_job_card,
    record_payment,
    remove_invoice_item,
    void_invoice,
)


class BillingTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="billing_staff",
            password="StrongPassword123!",
            role=User.Roles.RECEPTIONIST,
        )
        self.mechanic = User.objects.create_user(
            username="billing_mech",
            password="StrongPassword123!",
            role=User.Roles.MECHANIC,
        )
        self.customer = Customer.objects.create(
            full_name="Meera Krishnan",
            phone_number="+919876500001",
            email="meera@example.com",
        )
        self.vehicle = Vehicle.objects.create(
            customer=self.customer,
            registration_number="KL07CD5678",
            make="Honda",
            model="Elevate",
            category="SUV",
        )
        self.service = Service.objects.create(
            name="Periodic Service",
            estimated_duration=90,
            base_price=Decimal("1000.00"),
        )
        self.job_card = create_job_card(
            vehicle=self.vehicle,
            services=[self.service],
            priority=Priority.NORMAL,
        )

    def test_price_snapshot_preserved_when_service_price_changes(self):
        self.service.base_price = Decimal("2500.00")
        self.service.save()
        invoice = create_invoice_for_job_card(self.job_card, tax_rate=Decimal("18.00"))
        self.assertEqual(invoice.subtotal, Decimal("1000.00"))
        self.assertEqual(invoice.tax_amount, Decimal("180.00"))
        self.assertEqual(invoice.total_amount, Decimal("1180.00"))
        self.assertTrue(invoice.invoice_number.endswith("-0001"))

    def test_add_remove_item_and_partial_full_payment(self):
        invoice = create_invoice_for_job_card(
            self.job_card, tax_rate=Decimal("18.00"), discount_amount=Decimal("0.00")
        )
        invoice = add_invoice_item(
            invoice,
            item_type=ItemType.PART,
            description="Oil Filter",
            quantity=Decimal("2.00"),
            unit_price=Decimal("250.00"),
        )
        # Subtotal = 1000 + 500 = 1500, GST 18% = 270, Total = 1770
        self.assertEqual(invoice.subtotal, Decimal("1500.00"))
        self.assertEqual(invoice.total_amount, Decimal("1770.00"))

        invoice = record_payment(
            invoice, amount=Decimal("770.00"), payment_method=PaymentMethod.UPI
        )
        self.assertEqual(invoice.payment_status, PaymentStatus.PARTIAL)
        self.assertEqual(invoice.balance_due, Decimal("1000.00"))

        summary = get_billing_summary()
        self.assertEqual(summary["total_collected"], Decimal("770.00"))
        self.assertEqual(summary["total_outstanding"], Decimal("1000.00"))

        invoice = record_payment(
            invoice, amount=Decimal("1000.00"), payment_method=PaymentMethod.CARD
        )
        self.assertEqual(invoice.payment_status, PaymentStatus.PAID)
        self.assertIsNotNone(invoice.paid_at)

        with self.assertRaises(ValidationError):
            add_invoice_item(
                invoice,
                item_type=ItemType.PART,
                description="Should fail",
                quantity=Decimal("1.00"),
                unit_price=Decimal("50.00"),
            )

    def test_remove_item_recalculates_and_void_blocks_payment(self):
        invoice = create_invoice_for_job_card(self.job_card, tax_rate=Decimal("10.00"))
        invoice = add_invoice_item(
            invoice,
            item_type=ItemType.PART,
            description="Wiper Blade",
            quantity=Decimal("1.00"),
            unit_price=Decimal("500.00"),
        )
        part_item = invoice.items.get(description="Wiper Blade")
        invoice = remove_invoice_item(part_item)
        self.assertEqual(invoice.subtotal, Decimal("1000.00"))
        self.assertEqual(invoice.total_amount, Decimal("1100.00"))

        invoice = void_invoice(invoice, note="Duplicate")
        self.assertEqual(invoice.payment_status, PaymentStatus.VOID)
        with self.assertRaises(ValidationError):
            record_payment(
                invoice, amount=Decimal("100.00"), payment_method=PaymentMethod.CASH
            )

    def test_mechanic_blocked_from_billing(self):
        self.client.force_login(self.mechanic)
        response = self.client.get(reverse("billing:list"))
        self.assertEqual(response.status_code, 403)
