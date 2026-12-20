from django.contrib import admin

from accounts.admin import ProvisioningAdminPermissions, ReadOnlyAdmin

from .models import DailyAnalytics


@admin.register(DailyAnalytics)
class DailyAnalyticsAdmin(ReadOnlyAdmin, ProvisioningAdminPermissions, admin.ModelAdmin):
    list_display = ("date", "total_orders", "cancelled_orders", "assigned_deliveries", "completed_deliveries")
