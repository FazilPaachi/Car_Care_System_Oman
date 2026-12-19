from django.contrib.auth import views as auth_views
from django.urls import path

from .views import (
    PasswordChangeView,
    ProfileView,
    SettingsView,
    UserCreateView,
    UserEditView,
    UserListView,
    UserSetPasswordView,
)

app_name = "accounts"

urlpatterns = [
    path(
        "login/",
        auth_views.LoginView.as_view(template_name="accounts/login.html"),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),

    # Settings
    path("settings/", SettingsView.as_view(), name="settings"),
    path("settings/profile/", ProfileView.as_view(), name="profile"),
    path("settings/password/", PasswordChangeView.as_view(), name="password_change"),

    # Staff accounts (admin / manager)
    path("users/", UserListView.as_view(), name="user_list"),
    path("users/new/", UserCreateView.as_view(), name="user_create"),
    path("users/<int:pk>/edit/", UserEditView.as_view(), name="user_edit"),
    path(
        "users/<int:pk>/password/",
        UserSetPasswordView.as_view(),
        name="user_set_password",
    ),
]