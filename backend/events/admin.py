from django import forms
from django.contrib import admin, messages
from django.contrib.admin.helpers import ActionForm

from accounts.admin import ProvisioningAdminPermissions

from .models import OutboxEvent, OutboxIntervention
from .services import retry_failed_events


class ReadOnlyAdmin:
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class RetryActionForm(ActionForm):
    reason = forms.CharField(label="Reason:", max_length=500, required=False)


class OutboxInterventionInline(ReadOnlyAdmin, admin.TabularInline):
    model = OutboxIntervention
    fields = readonly_fields = ("created_at", "actor", "reason")


@admin.register(OutboxEvent)
class OutboxEventAdmin(ReadOnlyAdmin, ProvisioningAdminPermissions, admin.ModelAdmin):
    list_display = (
        "id", "event_type", "message_key", "status", "attempt_count", "next_retry_at", "published_at", "last_error",
    )
    list_filter = ("status", "topic", "event_type")
    search_fields = ("=event_id", "=message_key")
    action_form = RetryActionForm
    actions = ("retry_failed",)
    inlines = (OutboxInterventionInline,)

    def has_retry_permission(self, request):
        return self.has_view_permission(request)

    @admin.action(description="Retry failed events", permissions=("retry",))
    def retry_failed(self, request, queryset):
        reason = request.POST.get("reason", "").strip()
        if not reason:
            self.message_user(request, "Enter a reason before retrying.", messages.ERROR)
            return
        count = retry_failed_events(queryset.values_list("pk", flat=True), actor=request.user, reason=reason)
        level = messages.SUCCESS if count else messages.WARNING
        self.message_user(request, f"{count} failed event(s) will be published again.", level)
