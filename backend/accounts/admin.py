from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import AuditLog, RiderProfile, User


def _is_provisioning_admin(request):
    user = request.user
    return user.is_active and user.is_staff and user.is_superuser and user.role == User.Role.ADMIN


class ProvisioningAdminPermissions:
    def has_module_permission(self, request):
        return _is_provisioning_admin(request) and super().has_module_permission(request)

    def has_add_permission(self, request):
        return _is_provisioning_admin(request) and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        return _is_provisioning_admin(request) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return _is_provisioning_admin(request) and super().has_delete_permission(request, obj)

    def has_view_permission(self, request, obj=None):
        return _is_provisioning_admin(request) and super().has_view_permission(request, obj)


class ReadOnlyAdmin:
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(User)
class CustomUserAdmin(ProvisioningAdminPermissions, UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("TrackPulse Role", {"fields": ("role",)}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("TrackPulse Identity", {"fields": ("email", "role")}),
    )
    list_display = (
        "username",
        "email",
        "role",
        "is_active",
        "is_staff",
    )
    list_filter = UserAdmin.list_filter + ("role",)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.role == User.Role.RIDER:
            RiderProfile.objects.get_or_create(user=obj)
        actions = []
        if not change:
            actions.append("ACCOUNT_PROVISIONED")
        if change and "role" in form.changed_data:
            actions.append("ACCOUNT_ROLE_CHANGED")
        if change and "is_active" in form.changed_data:
            actions.append("ACCOUNT_ACTIVATED" if obj.is_active else "ACCOUNT_DEACTIVATED")

        for action in actions:
            AuditLog.objects.create(
                actor=request.user,
                action=action,
                resource_type="user",
                resource_id=str(obj.pk),
            )


@admin.register(RiderProfile)
class RiderProfileAdmin(ProvisioningAdminPermissions, admin.ModelAdmin):
    list_display = ("user", "vehicle_type", "is_online")
    list_filter = ("vehicle_type", "is_online")
    list_select_related = ("user",)


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyAdmin, ProvisioningAdminPermissions, admin.ModelAdmin):
    list_display = ("created_at", "actor", "action", "resource_type", "resource_id")
    list_filter = ("action", "resource_type")
    list_select_related = ("actor",)
    readonly_fields = list_display
