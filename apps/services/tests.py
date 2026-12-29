from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User

from .models import Service


class ServiceTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            username="mgr",
            password="StrongPassword123!",
            role=User.Roles.MANAGER,
        )
        self.client.force_login(self.manager)

    def test_service_update_and_toggle_active(self):
        service = Service.objects.create(
            name="Wheel Alignment",
            estimated_duration=40,
        )
        response = self.client.post(
            reverse("services:update", kwargs={"pk": service.pk}),
            {
                "name": "3D Wheel Alignment",
                "description": "Front & rear alignment",
                "estimated_duration": 50,
                "base_price": "750.00",
            },
        )
        self.assertEqual(response.status_code, 302)
        service.refresh_from_db()
        self.assertEqual(service.name, "3D Wheel Alignment")
        self.assertEqual(service.base_price, Decimal("750.000"))

        toggle = self.client.post(
            reverse("services:toggle_active", kwargs={"pk": service.pk})
        )
        self.assertEqual(toggle.status_code, 302)
        service.refresh_from_db()
        self.assertFalse(service.is_active)
