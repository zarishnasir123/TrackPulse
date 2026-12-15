import uuid

from django.contrib.auth.models import AbstractUser
from django.contrib.auth.models import UserManager as DjangoUserManager
from django.db import models
from django.db.models.functions import Lower, Trim
from django.db.models.lookups import Exact
from django.utils import timezone


class UserManager(DjangoUserManager):
    def for_login_email(self, email):
        return (
            self.alias(login_email=Lower(Trim("email")))
            .filter(login_email=email)
            .exclude(Exact(Trim("email"), models.Value("")))
        )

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
        default=Role.CUSTOMER,
    )

    objects = UserManager()

    class Meta(AbstractUser.Meta):
        constraints = [
            models.UniqueConstraint(
                Lower(Trim("email")),
                condition=~models.Q(Exact(Trim("email"), models.Value(""))),
                name="accounts_unique_login_email",
            ),
        ]

    def __str__(self):
        return self.username


class AuthRateBucket(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)


class AuthSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="auth_sessions")
    created_at = models.DateTimeField(default=timezone.now)
    last_refreshed_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(db_index=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    device = models.CharField(max_length=200, blank=True)
    password_state = models.CharField(max_length=64, editable=False)

    class Meta:
        indexes = [
            models.Index(
                fields=("user", "expires_at"),
                condition=models.Q(revoked_at__isnull=True),
                name="acct_unrevoked_session_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("created_at")),
                name="acct_session_expiry_valid",
            ),
        ]


class RefreshToken(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(AuthSession, on_delete=models.CASCADE, related_name="refresh_tokens")
    issued_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(db_index=True)
    consumed_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F("issued_at")),
                name="acct_refresh_expiry_valid",
            ),
            models.UniqueConstraint(
                fields=("session",),
                condition=models.Q(consumed_at__isnull=True, revoked_at__isnull=True),
                name="acct_one_current_refresh",
            ),
        ]


class RiderProfile(models.Model):
    class VehicleType(models.TextChoices):
        BICYCLE = "BICYCLE", "Bicycle"
        MOTORCYCLE = "MOTORCYCLE", "Motorcycle"
        CAR = "CAR", "Car"

    class AvailabilityStatus(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        RESERVED = "RESERVED", "Reserved"
        BUSY = "BUSY", "Busy"

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="rider_profile",
        limit_choices_to={"role": User.Role.RIDER},
    )
    vehicle_type = models.CharField(max_length=20, choices=VehicleType.choices, blank=True)
    is_online = models.BooleanField(default=False)
    availability_status = models.CharField(
        max_length=9, choices=AvailabilityStatus.choices, default=AvailabilityStatus.AVAILABLE
    )
    last_seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(availability_status__in=["AVAILABLE", "RESERVED", "BUSY"]),
                name="rider_availability_status_valid",
            ),
        ]

    def __str__(self):
        return f"Rider profile #{self.pk}"


class AuditLog(models.Model):
    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_entries",
    )
    action = models.CharField(max_length=64)
    resource_type = models.CharField(max_length=48)
    resource_id = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at", "-pk")

    def __str__(self):
        return self.action
