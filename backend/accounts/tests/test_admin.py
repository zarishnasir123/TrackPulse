from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings


User = get_user_model()
PASSWORD = "Admin-Provisioning-Test-481!"


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class AdminProvisioningTests(TestCase):
    def test_non_superuser_cannot_open_user_provisioning(self):
        permissions = Permission.objects.filter(
            content_type__app_label="accounts", content_type__model="user",
        )
        for role in (User.Role.RIDER, User.Role.ADMIN):
            with self.subTest(role=role):
                staff = User.objects.create_user(
                    username=f"staff_{role.lower()}", email=f"{role.lower()}@example.test",
                    password=PASSWORD, role=role, is_staff=True,
                )
                staff.user_permissions.set(permissions)
                self.client.force_login(staff)
                response = self.client.get("/admin/accounts/user/add/")
                self.assertEqual(response.status_code, 403)
                self.client.logout()

    def test_superuser_can_open_user_provisioning(self):
        admin = User.objects.create_superuser(username="fleet_admin", email="admin@example.test", password=PASSWORD)
        self.assertEqual(admin.role, User.Role.ADMIN)
        self.client.force_login(admin)
        self.assertEqual(self.client.get("/admin/accounts/user/add/").status_code, 200)
