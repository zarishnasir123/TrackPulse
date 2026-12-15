from django.db import models
from django.contrib.auth.models import AbstractUser
from django.contrib.auth.models import UserManager as DjangoUserManager


class UserManager(DjangoUserManager):

    def create_superuser(
        self, username, email=None, password=None, **extra_fields
    ):
        extra_fields["role"] = "ADMIN"

        return super().create_superuser(
            username, email, password, **extra_fields
        )


class User(AbstractUser):

    class Role(models.TextChoices):
        CUSTOMER = "CUSTOMER", "Customer"
        RIDER = "RIDER", "Rider"
        DISPATCHER = "DISPATCHER", "Dispatcher"
        ADMIN = "ADMIN", "Admin"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CUSTOMER
    )

    objects = UserManager()

    def __str__(self):
        return self.username