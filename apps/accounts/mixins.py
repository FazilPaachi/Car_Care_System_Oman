from django.contrib.auth.mixins import UserPassesTestMixin

from .models import User


class StaffRequiredMixin(UserPassesTestMixin):
    """
    Only admins, managers and receptionists may use the view.
    Mechanics (and anonymous users) are refused.
    """

    def test_func(self):
        user = self.request.user
        return user.is_authenticated and user.can_manage_jobs


def can_manage_users(user):
    """Admins, managers and superusers can manage staff accounts."""
    return user.is_authenticated and (
        user.is_superuser
        or user.role in (User.Roles.ADMIN, User.Roles.MANAGER)
    )


def can_edit_user(actor, target):
    """
    Superusers can edit anyone. Admins can edit anyone except superusers.
    Managers can edit everyone except admins and superusers.
    """
    if not can_manage_users(actor):
        return False

    if actor.is_superuser:
        return True

    if target.is_superuser:
        return False

    if target.role == User.Roles.ADMIN:
        return actor.role == User.Roles.ADMIN

    return True


class ManageUsersMixin(UserPassesTestMixin):
    """Only people who can manage staff accounts may use the view."""

    def test_func(self):
        return can_manage_users(self.request.user)