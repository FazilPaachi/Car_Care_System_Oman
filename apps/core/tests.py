from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from apps.accounts.models import User
from apps.billing.models import Invoice
from apps.customers.models import Customer
from apps.dailyclosing.models import DailyClosing, DailyClosingStatus
from apps.inventory.models import StockItem
from apps.jobcards.models import JobCard
from apps.vehicles.models import Vehicle


class SeedDemoDataTests(TestCase):
    def test_seed_demo_data_is_complete_and_idempotent(self):
        out = StringIO()
        call_command("seed_demo_data", password="TestDemoPassword123!", stdout=out)

        self.assertTrue(User.objects.filter(username="demo_manager", role=User.Roles.MANAGER).exists())
        self.assertTrue(User.objects.filter(username="demo_mechanic", role=User.Roles.MECHANIC).exists())
        self.assertGreaterEqual(Customer.objects.count(), 6)
        self.assertGreaterEqual(Vehicle.objects.count(), 7)
        self.assertGreaterEqual(JobCard.objects.count(), 5)
        self.assertGreaterEqual(StockItem.objects.count(), 8)
        self.assertTrue(any(item.is_low_stock for item in StockItem.objects.all()))
        self.assertTrue(DailyClosing.objects.filter(status=DailyClosingStatus.CLOSED).exists())

        invoice_count = Invoice.objects.count()
        job_count = JobCard.objects.count()
        stock_count = StockItem.objects.count()

        # Running a second time must not duplicate records
        call_command("seed_demo_data", password="TestDemoPassword123!", stdout=StringIO())
        self.assertEqual(Invoice.objects.count(), invoice_count)
        self.assertEqual(JobCard.objects.count(), job_count)
        self.assertEqual(StockItem.objects.count(), stock_count)
