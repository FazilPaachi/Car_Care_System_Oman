from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.accounts.models import User
from apps.customers.models import Customer
from apps.services.models import Service
from apps.vehicles.models import Vehicle

from .choices import JobCardStatus, JobStatus, Priority
from .models import JobCard, JobCardStatusLog
from .selectors import get_job_cards, get_my_work_counts
from .services import (
    assign_technician,
    cancel_job_card,
    change_status,
    create_job_card,
    overall_status,
    update_job_card,
)


class JobCardTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="recep",
            password="StrongPassword123!",
            role=User.Roles.RECEPTIONIST,
        )
        self.mechanic = User.objects.create_user(
            username="mech1",
            password="StrongPassword123!",
            role=User.Roles.MECHANIC,
        )
        self.customer = Customer.objects.create(
            full_name="John Doe",
            phone_number="9876543210",
        )
        self.other_customer = Customer.objects.create(
            full_name="Jane Doe",
            phone_number="9876543299",
        )
        self.vehicle = Vehicle.objects.create(
            customer=self.customer,
            registration_number="KL01AA0001",
            make="Maruti",
            model="Swift",
            category="HATCHBACK",
        )
        self.oil = Service.objects.create(name="Oil Change", estimated_duration=30)
        self.brake = Service.objects.create(name="Brake Service", estimated_duration=60)

    def test_jobcard_clean_rejects_mismatched_customer_vehicle(self):
        card = JobCard(
            job_number="JC-2026-9999",
            customer=self.other_customer,
            vehicle=self.vehicle,
            priority=Priority.NORMAL,
        )
        with self.assertRaises(ValidationError):
            card.clean()

    def test_sequential_job_numbering(self):
        jc1 = create_job_card(
            vehicle=self.vehicle, services=[self.oil], priority=Priority.NORMAL
        )
        jc2 = create_job_card(
            vehicle=self.vehicle, services=[self.brake], priority=Priority.HIGH
        )
        self.assertTrue(jc1.job_number.endswith("-0001"))
        self.assertTrue(jc2.job_number.endswith("-0002"))

    def test_status_transitions_create_audit_log_and_preserve_remarks(self):
        card = create_job_card(
            vehicle=self.vehicle, services=[self.oil], priority=Priority.NORMAL
        )
        line = card.services.first()
        line.remarks = "Initial technician remark"
        line.save()

        line = assign_technician(line, self.mechanic)
        self.assertEqual(line.status, JobStatus.NOT_STARTED)

        line = change_status(line, JobStatus.IN_PROGRESS, self.mechanic, note="Started draining oil")
        self.assertIsNotNone(line.started_at)
        self.assertEqual(line.remarks, "Initial technician remark")

        line = change_status(line, JobStatus.CANCELLED, self.staff, note="Customer cancelled")
        line = change_status(line, JobStatus.NOT_STARTED, self.staff, note="Reopened")
        self.assertIsNone(line.started_at)
        self.assertIsNone(line.completed_at)
        self.assertEqual(JobCardStatusLog.objects.filter(job_card_service=line).count(), 3)

    def test_update_job_card_soft_deletes_and_reactivates_line(self):
        card = create_job_card(
            vehicle=self.vehicle,
            services=[self.oil, self.brake],
            priority=Priority.NORMAL,
        )
        update_job_card(
            job_card=card,
            services=[self.oil],
            priority=Priority.HIGH,
            remarks="Updated",
        )
        self.assertEqual(card.services.filter(is_active=True).count(), 1)
        self.assertEqual(card.services.filter(is_active=False).count(), 1)

        # Re-selecting reactivates cleanly without IntegrityError
        update_job_card(
            job_card=card,
            services=[self.oil, self.brake],
            priority=Priority.HIGH,
            remarks="Restored",
        )
        self.assertEqual(card.services.filter(is_active=True).count(), 2)

    def test_cancel_job_card_skips_completed_lines(self):
        card = create_job_card(
            vehicle=self.vehicle,
            services=[self.oil, self.brake],
            priority=Priority.NORMAL,
        )
        oil_line = card.services.get(service=self.oil)
        assign_technician(oil_line, self.mechanic)
        change_status(oil_line, JobStatus.IN_PROGRESS, self.mechanic)
        change_status(oil_line, JobStatus.COMPLETED, self.mechanic)

        cancelled = cancel_job_card(card, self.staff, note="Brake deferred")
        self.assertEqual(cancelled, 1)
        oil_line.refresh_from_db()
        brake_line = card.services.get(service=self.brake)
        self.assertEqual(oil_line.status, JobStatus.COMPLETED)
        self.assertEqual(brake_line.status, JobStatus.CANCELLED)

        # Overall status agrees between Python helper and SQL selector
        self.assertEqual(
            overall_status([oil_line.status, brake_line.status]),
            JobCardStatus.COMPLETED,
        )
        annotated = get_job_cards().get(pk=card.pk)
        self.assertEqual(annotated.job_status, JobCardStatus.COMPLETED)

    def test_get_my_work_counts_single_aggregate(self):
        card = create_job_card(
            vehicle=self.vehicle,
            services=[self.oil, self.brake],
            priority=Priority.URGENT,
        )
        oil_line = card.services.get(service=self.oil)
        brake_line = card.services.get(service=self.brake)
        assign_technician(oil_line, self.mechanic)
        assign_technician(brake_line, self.mechanic)
        change_status(oil_line, JobStatus.IN_PROGRESS, self.mechanic)

        with self.assertNumQueries(1):
            counts = get_my_work_counts(self.mechanic)

        self.assertEqual(counts[""], 2)
        self.assertEqual(counts["ALL"], 2)
        self.assertEqual(counts[JobStatus.IN_PROGRESS.value], 1)
        self.assertEqual(counts[JobStatus.NOT_STARTED.value], 1)

    def test_odometer_history_syncs_vehicle_when_higher(self):
        self.vehicle.odometer_reading = 45000
        self.vehicle.save()

        jc1 = create_job_card(
            vehicle=self.vehicle,
            services=[self.oil],
            priority=Priority.NORMAL,
            odometer_reading=46200,
        )
        self.vehicle.refresh_from_db()
        self.assertEqual(jc1.odometer_reading, 46200)
        self.assertEqual(self.vehicle.odometer_reading, 46200)

        # Lower reading is preserved on the job card without rolling back vehicle
        jc2 = create_job_card(
            vehicle=self.vehicle,
            services=[self.brake],
            priority=Priority.NORMAL,
            odometer_reading=45500,
        )
        self.vehicle.refresh_from_db()
        self.assertEqual(jc2.odometer_reading, 45500)
        self.assertEqual(self.vehicle.odometer_reading, 46200)

    def test_jobcards_export_xlsx_and_rbac(self):
        from io import BytesIO

        import openpyxl
        from django.urls import reverse

        jc = create_job_card(
            vehicle=self.vehicle, services=[self.oil], priority=Priority.HIGH
        )
        self.client.force_login(self.mechanic)
        self.assertEqual(self.client.get(reverse("jobcards:export_xlsx")).status_code, 403)

        self.client.force_login(self.staff)
        for rng in ("today", "week", "month"):
            res = self.client.get(reverse("jobcards:export_xlsx"), {"range": rng})
            self.assertEqual(res.status_code, 200)
            wb = openpyxl.load_workbook(BytesIO(res.content), data_only=False)
            self.assertEqual(wb.sheetnames, ["Job Cards", "Service Lines"])
            ws = wb["Job Cards"]
            flat = {str(c.value) for row in ws.iter_rows() for c in row if c.value is not None}
            self.assertIn(jc.job_number, flat)

    def test_live_snapshot_changes_when_mechanic_completes_service(self):
        from django.urls import reverse

        jc = create_job_card(
            vehicle=self.vehicle, services=[self.oil], priority=Priority.NORMAL
        )
        line = jc.services.first()
        assign_technician(line, self.mechanic)

        self.client.force_login(self.mechanic)
        self.assertEqual(self.client.get(reverse("jobcards:live_snapshot")).status_code, 403)

        self.client.force_login(self.staff)
        snap1 = self.client.get(reverse("jobcards:live_snapshot")).json()
        detail1 = self.client.get(reverse("jobcards:live_snapshot"), {"job_card": str(jc.pk)}).json()
        self.assertEqual(detail1["overall_status"], JobCardStatus.NOT_STARTED)

        change_status(line, JobStatus.IN_PROGRESS, self.mechanic)
        change_status(line, JobStatus.COMPLETED, self.mechanic)

        snap2 = self.client.get(reverse("jobcards:live_snapshot")).json()
        detail2 = self.client.get(reverse("jobcards:live_snapshot"), {"job_card": str(jc.pk)}).json()
        self.assertNotEqual(snap1["signature"], snap2["signature"])
        self.assertNotEqual(detail1["signature"], detail2["signature"])
        self.assertEqual(detail2["overall_status"], JobCardStatus.COMPLETED)
        self.assertEqual(detail2["completed_count"], 1)
