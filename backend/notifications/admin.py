from django.contrib import admin

from accounts.admin import ProvisioningAdminPermissions, ReadOnlyAdmin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(ReadOnlyAdmin, ProvisioningAdminPermissions, admin.ModelAdmin):
    list_display = ("occurred_at", "recipient", "title", "message")
    list_filter = ("event_type",)
    list_select_related = ("recipient",)
