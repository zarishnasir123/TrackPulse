from django.contrib import admin

from accounts.admin import ProvisioningAdminPermissions, ReadOnlyAdmin

from .models import DeliveryTracking


@admin.register(DeliveryTracking)
class DeliveryTrackingAdmin(ReadOnlyAdmin, ProvisioningAdminPermissions, admin.ModelAdmin):
    list_display = (
        "order", "status", "status_changed_at", "rider", "latitude", "longitude", "location_recorded_at",
    )
    list_filter = ("status",)
    list_select_related = ("order", "rider__user")
