from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from orders.models import Delivery

from .models import DispatchAttempt, DispatchIntervention, DispatchJob


class DispatchConflict(Exception):
    pass


def enqueue_delivery(delivery, *, now=None):
    now = timezone.now() if now is None else now
    job, _ = DispatchJob.objects.get_or_create(
        delivery=delivery,
        defaults={
            "next_retry_at": now,
            "deadline_at": now + timedelta(seconds=settings.TRACKPULSE_DISPATCH_DEADLINE_SECONDS),
        },
    )
    return job


def set_job_state(job, status, *, next_retry_at=None, claim_token=None, lease_expires_at=None):
    job.status = status
    job.next_retry_at = next_retry_at
    job.claim_token = claim_token
    job.lease_expires_at = lease_expires_at
    job.save(update_fields=(
        "status", "next_retry_at", "claim_token", "lease_expires_at",
        "attempt_count", "deadline_at", "mode", "updated_at",
    ))


def close_running_attempt(job, outcome, reason, *, now):
    job.attempts.filter(outcome=DispatchAttempt.Outcome.RUNNING).update(
        outcome=outcome,
        failure_reason=reason,
        completed_at=now,
    )


def cancel_locked_job(job, *, now):
    close_running_attempt(
        job, DispatchAttempt.Outcome.CANCELLED, "delivery_no_longer_dispatchable", now=now
    )
    set_job_state(job, DispatchJob.Status.CANCELLED)


def escalate_expired_job(job, *, now):
    close_running_attempt(
        job, DispatchAttempt.Outcome.DEADLINE_REACHED, "dispatch_deadline_reached", now=now
    )
    set_job_state(job, DispatchJob.Status.ESCALATED)


@transaction.atomic
def cancel_delivery_dispatch(delivery):
    job = DispatchJob.objects.select_for_update().filter(delivery=delivery).first()
    if job is not None and job.status != DispatchJob.Status.CANCELLED:
        # The scheduler may start an attempt before this transaction acquires the job lock.
        cancel_locked_job(job, now=timezone.now())


@transaction.atomic
def retry_dispatch_job(job_id, *, actor, reason, now=None):
    delivery_id = DispatchJob.objects.values_list("delivery_id", flat=True).get(pk=job_id)
    delivery = Delivery.objects.select_for_update().filter(pk=delivery_id).first()
    if delivery is None:
        raise DispatchJob.DoesNotExist

    job = DispatchJob.objects.select_for_update().get(pk=job_id)
    if job.status != DispatchJob.Status.ESCALATED:
        raise DispatchConflict("Only an escalated dispatch job can be restarted.")
    if delivery.status != Delivery.Status.PLACED:
        raise DispatchConflict("Only a placed delivery can be dispatched.")

    now = timezone.now() if now is None else now
    job.mode = DispatchJob.Mode.AUTOMATIC
    job.deadline_at = now + timedelta(seconds=settings.TRACKPULSE_DISPATCH_DEADLINE_SECONDS)
    previous_status = job.status
    set_job_state(job, DispatchJob.Status.PENDING, next_retry_at=now)
    DispatchIntervention.objects.create(
        dispatch_job=job, actor=actor, reason=reason, previous_status=previous_status, new_status=job.status
    )
    job.delivery = delivery
    return job
