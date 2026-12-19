from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.urls import reverse_lazy
from django.utils.functional import cached_property
from django.views.generic import (
    CreateView,
    FormView,
    ListView,
    TemplateView,
    UpdateView,
)

from .forms import (
    ProfileForm,
    UserCreateForm,
    UserEditForm,
    UserSetPasswordForm,
)
from .mixins import ManageUsersMixin, can_edit_user, can_manage_users
from .models import User


class SettingsView(TemplateView):
    template_name = "accounts/settings.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["can_manage_users"] = can_manage_users(self.request.user)
        return context


class ProfileView(UpdateView):
    form_class = ProfileForm
    template_name = "accounts/profile_form.html"
    success_url = reverse_lazy("accounts:settings")

    def get_object(self, queryset=None):
        return self.request.user

    def form_valid(self, form):
        messages.success(self.request, "Your profile was updated.")
        return super().form_valid(form)


class PasswordChangeView(auth_views.PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:settings")

    def get_form(self, form_class=None):
        form = super().get_form(form_class)

        for field in form.fields.values():
            field.widget.attrs["class"] = "form-control"

        return form

    def form_valid(self, form):
        messages.success(self.request, "Your password was changed.")
        return super().form_valid(form)


class UserListView(ManageUsersMixin, ListView):
    model = User
    template_name = "accounts/user_list.html"
    context_object_name = "users"

    def get_queryset(self):
        return User.objects.order_by("-is_active", "role", "first_name", "username")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        for person in context["users"]:
            person.editable = can_edit_user(self.request.user, person)

        return context


class UserCreateView(ManageUsersMixin, CreateView):
    form_class = UserCreateForm
    template_name = "accounts/user_form.html"
    success_url = reverse_lazy("accounts:user_list")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["actor"] = self.request.user
        return kwargs

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"User {self.object.username} created.")
        return response


class UserEditView(ManageUsersMixin, UpdateView):
    form_class = UserEditForm
    template_name = "accounts/user_form.html"
    success_url = reverse_lazy("accounts:user_list")

    def get_object(self, queryset=None):
        target = get_object_or_404(User, pk=self.kwargs["pk"])

        if not can_edit_user(self.request.user, target):
            raise PermissionDenied

        return target

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["actor"] = self.request.user
        return kwargs

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"User {self.object.username} updated.")
        return response


class UserSetPasswordView(ManageUsersMixin, FormView):
    """Set a new password for another user."""

    form_class = UserSetPasswordForm
    template_name = "accounts/user_set_password.html"
    success_url = reverse_lazy("accounts:user_list")

    @cached_property
    def target(self):
        target = get_object_or_404(User, pk=self.kwargs["pk"])

        if not can_edit_user(self.request.user, target):
            raise PermissionDenied

        return target

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.target
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["target"] = self.target
        return context

    def form_valid(self, form):
        form.save()
        messages.success(
            self.request,
            f"New password set for {self.target.username}.",
        )
        return super().form_valid(form)