from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models

# Create your models here.

class CustomUserManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        # Superusers created with `createsuperuser` are admins.
        extra_fields.setdefault("role", "ADMIN")
        return super().create_superuser(username, email, password, **extra_fields)

class User(AbstractUser):
    class Roles(models.TextChoices):
        ADMIN = 'ADMIN', 'Admin'
        MANAGER = 'MANAGER', 'Manager'
        RECEPTIONIST = 'RECEPTIONIST', 'Receptionist'
        MECHANIC = 'MECHANIC', 'Mechanic'
    
    role = models.CharField(
        max_length=20,
        choices=Roles.choices,
        default=Roles.RECEPTIONIST,
    )

    phone_number = models.CharField(max_length=15, blank=True)
    objects = CustomUserManager()

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    @property
    def is_mechanic(self):
        """True for mechanics. Superusers always count as full-access staff."""
        return self.role == self.Roles.MECHANIC and not self.is_superuser

    @property
    def can_manage_jobs(self):
        """Admins, managers and receptionists can edit and assign job cards."""
        return not self.is_mechanic

    def __str__(self):
        return self.get_full_name() or self.username