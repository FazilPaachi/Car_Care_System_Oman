from django.test import TestCase
from django.urls import reverse

from .forms import assignable_roles
from .mixins import can_edit_user
from .models import User


class AccountsAccessTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin_user",
            password="StrongPassword123!",
            role=User.Roles.ADMIN,
        )
        self.manager = User.objects.create_user(
            username="manager_user",
            password="StrongPassword123!",
            role=User.Roles.MANAGER,
        )
        self.receptionist = User.objects.create_user(
            username="receptionist_user",
            password="StrongPassword123!",
            role=User.Roles.RECEPTIONIST,
        )
        self.mechanic = User.objects.create_user(
            username="mechanic_user",
            password="StrongPassword123!",
            role=User.Roles.MECHANIC,
        )

    def test_assignable_roles_handles_none_actor(self):
        roles = dict(assignable_roles(None))
        self.assertNotIn(User.Roles.ADMIN, roles)
        self.assertIn(User.Roles.MECHANIC, roles)

    def test_manager_cannot_assign_admin_role(self):
        roles = dict(assignable_roles(self.manager))
        self.assertNotIn(User.Roles.ADMIN, roles)
        self.assertIn(User.Roles.RECEPTIONIST, roles)

    def test_admin_can_assign_admin_role(self):
        roles = dict(assignable_roles(self.admin))
        self.assertIn(User.Roles.ADMIN, roles)

    def test_can_edit_user_hierarchy(self):
        self.assertFalse(can_edit_user(self.manager, self.admin))
        self.assertTrue(can_edit_user(self.manager, self.mechanic))
        self.assertTrue(can_edit_user(self.admin, self.manager))
        self.assertFalse(can_edit_user(self.receptionist, self.mechanic))

    def test_mechanic_blocked_from_restricted_namespaces(self):
        self.client.force_login(self.mechanic)
        for url_name in ("customers:list", "vehicles:list", "services:list"):
            response = self.client.get(reverse(url_name))
            self.assertEqual(response.status_code, 403, msg=url_name)

    def test_mechanic_blocked_from_admin_namespace(self):
        self.client.force_login(self.mechanic)
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 403)

    def test_mechanic_can_access_dashboard_and_my_work(self):
        self.client.force_login(self.mechanic)
        self.assertEqual(self.client.get(reverse("dashboard:dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("jobcards:my_work")).status_code, 200)
        self.assertEqual(self.client.get(reverse("accounts:settings")).status_code, 200)
