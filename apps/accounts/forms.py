from django import forms
from django.contrib.auth.forms import AdminPasswordChangeForm, UserCreationForm

from .models import User


def style_fields(form):
    """Give every field its Bootstrap class."""
    for field in form.fields.values():
        widget = field.widget

        if isinstance(widget, forms.CheckboxInput):
            css = "form-check-input"
        elif isinstance(widget, forms.Select):
            css = "form-select"
        else:
            css = "form-control"

        widget.attrs["class"] = css


def assignable_roles(actor):
    """Roles that `actor` is allowed to give to someone."""
    if actor.is_superuser or actor.role == User.Roles.ADMIN:
        return User.Roles.choices

    # Managers can't create admins.
    return [
        (value, label)
        for value, label in User.Roles.choices
        if value != User.Roles.ADMIN
    ]


class ProfileForm(forms.ModelForm):
    """What a person can change about themselves."""

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "phone_number"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)


class UserCreateForm(UserCreationForm):
    role = forms.ChoiceField(choices=User.Roles.choices)

    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "role",
        ]

    def __init__(self, *args, actor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].choices = assignable_roles(actor)
        self.fields["role"].initial = User.Roles.RECEPTIONIST
        style_fields(self)


class UserEditForm(forms.ModelForm):
    class Meta:
        model = User
        fields = [
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "role",
            "is_active",
        ]
        labels = {"is_active": "Active (can sign in)"}

    def __init__(self, *args, actor=None, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["role"].choices = assignable_roles(actor)

        # Keep a person's current role selectable even if the actor couldn't
        # have given it (only matters for superusers viewing an Admin).
        current = self.instance.role
        if current not in dict(self.fields["role"].choices):
            self.fields["role"].choices = list(self.fields["role"].choices) + [
                (current, self.instance.get_role_display())
            ]

        # Nobody can demote or deactivate themselves; that could lock the
        # garage out of its own system.
        if actor is not None and actor.pk == self.instance.pk:
            for name in ("role", "is_active"):
                self.fields[name].disabled = True
                self.fields[name].help_text = "You can't change this for yourself."

        style_fields(self)


class UserSetPasswordForm(AdminPasswordChangeForm):
    """Lets an admin/manager set a new password for someone else."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)