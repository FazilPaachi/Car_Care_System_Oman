from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.customers.models import Customer
from apps.jobcards.choices import Priority
from apps.jobcards.services import create_job_card
from apps.services.models import Service
from apps.vehicles.models import Vehicle

from .models import NotificationChannel, NotificationEvent, NotificationStatus
from .services import send_notification


class NotificationTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            username="notif_staff",
            password="StrongPassword123!",
            role=User.Roles.RECEPTIONIST,
        )
        self.mechanic = User.objects.create_user(
            username="notif_mech",
            password="StrongPassword123!",
            role=User.Roles.MECHANIC,
        )
        self.customer = Customer.objects.create(
            full_name="Anand",
            phone_number="+919876543210",
            email="anand@example.com",
        )
        self.no_email_customer = Customer.objects.create(
            full_name="No Email",
            phone_number="+919876543299",
            email="",
        )
        self.vehicle = Vehicle.objects.create(
            customer=self.customer,
            registration_number="KL08EF1234",
            make="Tata",
            model="Nexon",
            category="SUV",
        )
        self.service = Service.objects.create(name="Wash", estimated_duration=25)
        self.job_card = create_job_card(
            vehicle=self.vehicle,
            services=[self.service],
            priority=Priority.NORMAL,
        )

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_send_email_notification_delivers_and_logs_sent(self):
        log = send_notification(
            job_card=self.job_card,
            channel=NotificationChannel.EMAIL,
            event=NotificationEvent.READY_FOR_PICKUP,
            sent_by=self.staff,
        )
        self.assertEqual(log.status, NotificationStatus.SENT)
        self.assertIsNotNone(log.sent_at)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("KL08EF1234", mail.outbox[0].subject)

    def test_whatsapp_notification_queues_with_deep_link(self):
        log = send_notification(
            job_card=self.job_card,
            channel=NotificationChannel.WHATSAPP,
            event=NotificationEvent.READY_FOR_PICKUP,
            sent_by=self.staff,
        )
        self.assertEqual(log.status, NotificationStatus.QUEUED)
        self.assertTrue(log.whatsapp_url.startswith("https://wa.me/919876543210?text="))

    def test_email_without_customer_email_raises(self):
        vehicle2 = Vehicle.objects.create(
            customer=self.no_email_customer,
            registration_number="KL08EF9999",
            make="Kia",
            model="Sonet",
            category="SUV",
        )
        card2 = create_job_card(
            vehicle=vehicle2, services=[self.service], priority=Priority.LOW
        )
        with self.assertRaises(ValidationError):
            send_notification(
                job_card=card2,
                channel=NotificationChannel.EMAIL,
                event=NotificationEvent.READY_FOR_PICKUP,
                sent_by=self.staff,
            )

    def test_mechanic_blocked_from_notifications(self):
        self.client.force_login(self.mechanic)
        response = self.client.get(reverse("notifications:list"))
        self.assertEqual(response.status_code, 403)
