from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from events.models import OutboxEvent, OutboxIntervention
from events.publisher import claim_next_event
from events.services import retry_failed_events
from events.tests.test_publisher import save_event

EVENT_LIST = reverse("admin:events_outboxevent_changelist")


class FailedEventRetryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username="outbox_admin", email="outbox-admin@example.test")
        cls.failed, cls.pending = save_event(101), save_event(102)
        OutboxEvent.objects.filter(pk=cls.failed.pk).update(
            status="FAILED", attempt_count=5, last_error="Local: Message timed out",
        )

    def retry(self, reason, *events):
        return self.client.post(EVENT_LIST, {
            "action": "retry_failed", "reason": reason, "_selected_action": [event.pk for event in events],
        }, follow=True)

    def failed_status(self):
        return OutboxEvent.objects.get(pk=self.failed.pk).status

    def test_admin_retries_a_failed_event_and_the_reason_is_recorded(self):
        self.client.force_login(self.admin)
        response = self.retry("  Kafka is back  ", self.failed, self.pending)
        self.assertContains(response, "1 failed event(s) will be published again.")

        event = OutboxEvent.objects.get(pk=self.failed.pk)
        self.assertEqual((event.status, event.attempt_count, event.event_id), ("PENDING", 0, self.failed.event_id))
        intervention = OutboxIntervention.objects.get()
        self.assertEqual(
            (intervention.event, intervention.actor, intervention.reason), (event, self.admin, "Kafka is back"),
        )
        with self.assertLogs("events.publisher", "INFO"):
            self.assertEqual(claim_next_event(), event)

        detail = self.client.get(reverse("admin:events_outboxevent_change", args=[event.pk]))
        self.assertContains(detail, "Kafka is back")

    def test_reason_is_required(self):
        self.client.force_login(self.admin)
        self.assertContains(self.retry("   ", self.failed), "Enter a reason before retrying.")
        with self.assertRaisesMessage(ValueError, "reason is required"):
            retry_failed_events([self.failed.pk], actor=self.admin, reason=" ")
        self.assertEqual(self.failed_status(), "FAILED")
        self.assertFalse(OutboxIntervention.objects.exists())

    def test_other_staff_cannot_see_or_retry_events(self):
        dispatcher = User.objects.create_user(
            username="outbox_dispatcher", email="outbox-dispatcher@example.test",
            role=User.Role.DISPATCHER, is_staff=True,
        )
        dispatcher.user_permissions.set(Permission.objects.filter(content_type__app_label="events"))
        self.client.force_login(dispatcher)
        self.assertEqual(self.client.get(EVENT_LIST).status_code, 403)
        self.assertEqual(self.retry("Let me in", self.failed).status_code, 403)
        self.assertEqual(self.failed_status(), "FAILED")

    def test_events_cannot_be_edited_or_deleted_in_the_admin(self):
        self.client.force_login(self.admin)
        edit = reverse("admin:events_outboxevent_change", args=[self.failed.pk])
        self.assertEqual(self.client.post(edit, {"status": "PUBLISHED"}).status_code, 403)
        delete = reverse("admin:events_outboxevent_delete", args=[self.failed.pk])
        self.assertEqual(self.client.post(delete, {"post": "yes"}).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:events_outboxevent_add")).status_code, 403)
        self.assertEqual(self.failed_status(), "FAILED")
