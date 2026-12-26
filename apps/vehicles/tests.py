from datetime import date

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.customers.models import Customer

from .models import Vehicle, validate_max_manufacture_year


class VehicleTests(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(
            full_name="Priya",
            phone_number="9876543211",
        )

    def test_registration_normalized_on_save(self):
        vehicle = Vehicle.objects.create(
            customer=self.customer,
            registration_number="kl 09 ab 1234",
            make="Toyota",
            model="Innova",
            category="MUV",
        )
        self.assertEqual(vehicle.registration_number, "KL09AB1234")

    def test_validate_max_manufacture_year(self):
        validate_max_manufacture_year(date.today().year + 1)
        with self.assertRaises(ValidationError):
            validate_max_manufacture_year(date.today().year + 2)

    def test_vehicle_admin_search_fields_exist_on_model(self):
        model_admin = admin.site._registry[Vehicle]
        field_names = {f.name for f in Vehicle._meta.get_fields()}
        for search_field in model_admin.search_fields:
            root = search_field.split("__")[0]
            self.assertIn(root, field_names, msg=f"Invalid search_field: {search_field}")
