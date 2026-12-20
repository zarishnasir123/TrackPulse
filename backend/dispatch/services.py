import logging
from datetime import timedelta
from functools import partial

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from events.factory import build_dispatch_escalated_event
from events.services import save_to_outbox
from orders.models import Delivery, DeliveryAssignmentHistory

from .models import DeliveryOffer, DispatchAttempt, DispatchIntervention, DispatchJob, RiderReservation


logger = logging.getLogger(__name__)


class DispatchConflict(Exception):
    pass


@transaction.atomic
def enqueue_delivery(delivery, *, now=None):
    delivery = Delivery.objects.select_for_update().get(pk=delivery.pk)
    if delivery.status != Delivery.Status.PLACED or delivery.assigned_rider_id is not None or delivery.assigned_at is not None:
        raise DispatchConflict("Only an unassigned placed delivery can be queued.")
    now = timezone.now() if now is None else now
    job, _ = DispatchJob.objects.exclude(status__in=DispatchJob.FINAL_STATUSES).get_or_create(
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


def escalate_job(job, *, reason):
    set_job_state(job, DispatchJob.Status.ESCALATED)
    save_to_outbox(build_dispatch_escalated_event(job, reason=reason))
    transaction.on_commit(
        partial(logger.info, "dispatch_job_escalated", extra={
            "dispatch_job_id": job.pk, "deadline_at": job.deadline_at, "conflict_code": reason,
        }),
        robust=True,
    )


def escalate_expired_job(job, *, now):
    close_running_attempt(
        job, DispatchAttempt.Outcome.DEADLINE_REACHED, "dispatch_deadline_reached", now=now
    )
    escalate_job(job, reason="dispatch_deadline_reached")


def schedule_dispatch_retry(job, *, now):
    if job.deadline_at <= now:
        escalate_expired_job(job, now=now)
        return
    retry_at = now + timedelta(seconds=settings.TRACKPULSE_DISPATCH_RETRY_SECONDS)
    set_job_state(job, DispatchJob.Status.RETRY_SCHEDULED, next_retry_at=min(retry_at, job.deadline_at))
    transaction.on_commit(
        partial(logger.info, "dispatch_retry_scheduled", extra={
            "dispatch_job_id": job.pk, "next_retry_at": job.next_retry_at, "deadline_at": job.deadline_at,
        }),
        robust=True,
    )


def outstanding_offer_holds(job_id):
    return RiderReservation.objects.filter(dispatch_job_id=job_id).filter(
        Q(status=RiderReservation.Status.ACTIVE) | Q(offer__status=DeliveryOffer.Status.PENDING)
    )


def redispatch_excluded_rider_ids(job_id):
    offers = DeliveryOffer.objects.filter(
        reservation__dispatch_job_id=job_id,
        status__in=(DeliveryOffer.Status.REJECTED, DeliveryOffer.Status.EXPIRED),
    )
    restarted_at = DispatchIntervention.objects.filter(
        dispatch_job_id=job_id, action=DispatchIntervention.Action.RETRY_REQUESTED,
    ).values_list("created_at", flat=True).first()
    if restarted_at is not None:
        offers = offers.filter(offered_at__gte=restarted_at)
    return tuple(offers.order_by("reservation__rider_id").values_list("reservation__rider_id", flat=True).distinct())


def reassigned_rider_ids(delivery_id):
    return tuple(DeliveryAssignmentHistory.objects.filter(
        delivery_id=delivery_id, end_reason=DeliveryAssignmentHistory.EndReason.REASSIGNED,
    ).order_by("rider_id").values_list("rider_id", flat=True).distinct())


@transaction.atomic
def cancel_delivery_dispatch(delivery):
    from .offer_lifecycle import cancel_job_offers

    delivery = Delivery.objects.select_for_update().get(pk=delivery.pk)
    job = (
        DispatchJob.objects.select_for_update().filter(delivery=delivery)
        .exclude(status__in=DispatchJob.FINAL_STATUSES).first()
    )
    if job is None:
        return
    now = timezone.now()
    # The scheduler may start an attempt before this transaction acquires the job lock.
    cancel_locked_job(job, now=now)
    cancel_job_offers(job, now=now)


@transaction.atomic
def retry_dispatch_job(job_id, *, actor, reason, now=None):
    delivery_id = DispatchJob.objects.values_list("delivery_id", flat=True).get(pk=job_id)
    delivery = Delivery.objects.select_for_update().filter(pk=delivery_id).first()
    if delivery is None:
        raise DispatchJob.DoesNotExist

    job = DispatchJob.objects.select_for_update().get(pk=job_id)
    if job.status != DispatchJob.Status.ESCALATED:
        raise DispatchConflict("Only an escalated dispatch job can be restarted.")
    if (
        delivery.status != Delivery.Status.PLACED
        or delivery.assigned_rider_id is not None
        or delivery.assigned_at is not None
    ):
        raise DispatchConflict("Only an unassigned placed delivery can be dispatched.")
    if outstanding_offer_holds(job.pk).exists():
        raise DispatchConflict("Wait for the previous rider offer to be recovered before retrying.")

    now = timezone.now() if now is None else now
    job.mode = DispatchJob.Mode.AUTOMATIC
    job.deadline_at = now + timedelta(seconds=settings.TRACKPULSE_DISPATCH_DEADLINE_SECONDS)
    previous_status = job.status
    set_job_state(job, DispatchJob.Status.PENDING, next_retry_at=now)
    DispatchIntervention.objects.create(
        dispatch_job=job, actor=actor, reason=reason, previous_status=previous_status, new_status=job.status
    )
    job.delivery = delivery
    transaction.on_commit(
        partial(logger.info, "dispatch_manually_restarted", extra={
            "dispatch_job_id": job.pk, "deadline_at": job.deadline_at,
        }),
        robust=True,
    )
    return job
