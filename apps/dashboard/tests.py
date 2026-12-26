from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.customers.models import Customer
from apps.jobcards.choices import JobStatus, Priority
from apps.jobcards.services import assign_technician, change_status, create_job_card
from apps.services.models import Service
from apps.vehicles.models import Vehicle


class DashboardTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="staff_dash",
            password="StrongPassword123!",
            role=User.Roles.RECEPTIONIST,
        )
        self.mechanic = User.objects.create_user(
            username="mech_dash",
            password="StrongPassword123!",
            role=User.Roles.MECHANIC,
        )
        customer = Customer.objects.create(
            full_name="Dash Customer",
            phone_number="9876543222",
        )
        vehicle = Vehicle.objects.create(
            customer=customer,
            registration_number="KL02BB2222",
            make="Hyundai",
            model="i20",
            category="HATCHBACK",
        )
        service = Service.objects.create(name="Wash", estimated_duration=20)
        card = create_job_card(
            vehicle=vehicle, services=[service], priority=Priority.NORMAL
        )
        line = card.services.first()
        assign_technician(line, self.mechanic)
        change_status(line, JobStatus.IN_PROGRESS, self.mechanic)
        change_status(line, JobStatus.COMPLETED, self.mechanic)

    def test_staff_dashboard_shows_real_completed_count(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("dashboard:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["is_mechanic_dashboard"])
        self.assertEqual(response.context["completed_jobs_count"], 1)

    def test_mechanic_dashboard_shows_personal_metrics(self):
        self.client.force_login(self.mechanic)
        response = self.client.get(reverse("dashboard:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["is_mechanic_dashboard"])
        self.assertEqual(response.context["my_completed_count"], 1)
        self.assertNotIn("customer_count", response.context)
