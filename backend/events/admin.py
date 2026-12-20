from django import forms
from django.contrib import admin, messages
from django.contrib.admin.helpers import ActionForm

from accounts.admin import ProvisioningAdminPermissions, ReadOnlyAdmin

from .failures import replay_failure
from .models import ConsumerFailure, OutboxEvent, OutboxIntervention
from .services import retry_failed_events


class ReasonActionForm(ActionForm):
    reason = forms.CharField(label="Reason:", max_length=500, required=False)


class ReasonActionAdmin(ReadOnlyAdmin, ProvisioningAdminPermissions, admin.ModelAdmin):
    """A read-only list whose actions need a reason. Whoever may see the list may use them."""

    action_form = ReasonActionForm

    def has_retry_permission(self, request):
        return self.has_view_permission(request)

    def get_reason(self, request):
        reason = request.POST.get("reason", "").strip()
        if not reason:
            self.message_user(request, "Enter a reason first.", messages.ERROR)
        return reason


class OutboxInterventionInline(ReadOnlyAdmin, admin.TabularInline):
    model = OutboxIntervention
    fields = readonly_fields = ("created_at", "actor", "reason")


@admin.register(OutboxEvent)
class OutboxEventAdmin(ReasonActionAdmin):
    list_display = (
        "id", "event_type", "message_key", "status", "attempt_count", "next_retry_at", "published_at", "last_error",
    )
    list_filter = ("status", "topic", "event_type")
    search_fields = ("=event_id", "=message_key")
    actions = ("retry_failed",)
    inlines = (OutboxInterventionInline,)

    @admin.action(description="Retry failed events", permissions=("retry",))
    def retry_failed(self, request, queryset):
        reason = self.get_reason(request)
        if reason:
            count = retry_failed_events(queryset.values_list("pk", flat=True), actor=request.user, reason=reason)
            level = messages.SUCCESS if count else messages.WARNING
            self.message_user(request, f"{count} failed event(s) will be published again.", level)


@admin.register(ConsumerFailure)
class ConsumerFailureAdmin(ReasonActionAdmin):
    list_display = (
        "id", "consumer_group", "event_type", "message_key", "status", "attempt_count", "last_error", "updated_at",
    )
    list_filter = ("status", "consumer_group", "event_type")
    search_fields = ("=event_id", "=message_key")
    actions = ("replay",)

    @admin.action(description="Replay dead lettered events", permissions=("retry",))
    def replay(self, request, queryset):
        reason = self.get_reason(request)
        if not reason:
            return
        failures = queryset.filter(status=ConsumerFailure.Status.DEAD_LETTERED).order_by("pk")
        replayed = 0
        for failure in failures:
            try:
                replay_failure(failure.pk, actor=request.user, reason=reason)
                replayed += 1
            except Exception as exc:
                # The failure stays dead lettered. One bad event must not stop the others.
                self.message_user(request, f"{failure} failed again: {exc}", messages.ERROR)
        self.message_user(request, f"{replayed} event(s) replayed.", messages.SUCCESS if replayed else messages.WARNING)
