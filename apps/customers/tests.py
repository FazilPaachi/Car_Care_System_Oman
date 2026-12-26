from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.services.models import Service
from apps.vehicles.models import Vehicle

from .forms import CustomerForm
from .models import Customer
from .services import deactivate_customer


class CustomerTests(TestCase):
    def setUp(self):
        self.receptionist = User.objects.create_user(
            username="recep",
            password="StrongPassword123!",
            role=User.Roles.RECEPTIONIST,
        )
        self.client.force_login(self.receptionist)

    def test_form_accepts_international_and_formatted_phone(self):
        form = CustomerForm(
            data={
                "full_name": "Arjun Menon",
                "phone_number": "+91 98765-43210",
                "email": "arjun@example.com",
                "address": "Kochi",
            }
        )
        self.assertTrue(form.is_valid(), msg=form.errors)
        self.assertEqual(form.cleaned_data["phone_number"], "+919876543210")

    def test_form_rejects_short_phone(self):
        form = CustomerForm(
            data={"full_name": "Test", "phone_number": "12345"}
        )
        self.assertFalse(form.is_valid())
        self.assertIn("phone_number", form.errors)

    def test_customer_update_view(self):
        customer = Customer.objects.create(
            full_name="Old Name",
            phone_number="9876543210",
        )
        response = self.client.post(
            reverse("customers:update", kwargs={"pk": customer.pk}),
            {
                "full_name": "New Name",
                "phone_number": "9876543210",
                "email": "",
                "address": "Calicut",
            },
        )
        self.assertEqual(response.status_code, 302)
        customer.refresh_from_db()
        self.assertEqual(customer.full_name, "New Name")

    def test_inactive_customer_hidden_from_detail_view(self):
        customer = Customer.objects.create(
            full_name="Archived",
            phone_number="9998887776",
            is_active=False,
        )
        response = self.client.get(
            reverse("customers:detail", kwargs={"pk": customer.pk})
        )
        self.assertEqual(response.status_code, 404)

    def test_deactivate_customer_blocked_when_open_job_exists(self):
        from apps.jobcards.choices import Priority
        from apps.jobcards.services import create_job_card

        customer = Customer.objects.create(
            full_name="Busy Owner",
            phone_number="9876501234",
        )
        vehicle = Vehicle.objects.create(
            customer=customer,
            registration_number="KL07AB1234",
            make="Honda",
            model="City",
            category="SEDAN",
        )
        service = Service.objects.create(name="General Checkup", estimated_duration=45)
        create_job_card(vehicle=vehicle, services=[service], priority=Priority.NORMAL)

        with self.assertRaises(ValidationError):
            deactivate_customer(customer)
