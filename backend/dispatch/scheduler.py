from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from orders.models import Delivery

from .models import DispatchAttempt, DispatchJob
from .services import cancel_locked_job, close_running_attempt, escalate_expired_job, set_job_state


@dataclass(frozen=True)
class DispatchClaim:
    job_id: int
    delivery_id: int
    attempt_id: int
    token: UUID
    pickup: tuple[float, float]


class DispatchScheduler:
    def claim_next(self, *, now=None):
        while True:
            handled, claim = self._claim_one(timezone.now() if now is None else now)
            if not handled or claim is not None:
                return claim

    @transaction.atomic
    def _claim_one(self, now):
        due = Q(
            status__in=(DispatchJob.Status.PENDING, DispatchJob.Status.RETRY_SCHEDULED)
        ) & (Q(next_retry_at__lte=now) | Q(deadline_at__lte=now))
        expired = Q(status=DispatchJob.Status.SEARCHING) & (
            Q(lease_expires_at__lte=now) | Q(deadline_at__lte=now)
        )
        job = (
            DispatchJob.objects.select_for_update(of=("self",), skip_locked=True)
            .select_related("delivery__order")
            .filter(due | expired, mode=DispatchJob.Mode.AUTOMATIC)
            .order_by("deadline_at", "pk")
            .first()
        )
        if job is None:
            return False, None

        if job.delivery.status != Delivery.Status.PLACED:
            cancel_locked_job(job, now=now)
            return True, None

        if job.deadline_at <= now:
            escalate_expired_job(job, now=now)
            return True, None

        if job.status == DispatchJob.Status.SEARCHING:
            close_running_attempt(
                job, DispatchAttempt.Outcome.LEASE_EXPIRED, "worker_lease_expired", now=now
            )

        job.attempt_count += 1
        token = uuid4()
        lease_expires_at = now + timedelta(seconds=settings.TRACKPULSE_DISPATCH_LEASE_SECONDS)
        set_job_state(
            job, DispatchJob.Status.SEARCHING, claim_token=token, lease_expires_at=lease_expires_at
        )
        attempt = job.attempts.create(attempt_number=job.attempt_count, started_at=now)
        order = job.delivery.order
        return True, DispatchClaim(
            job_id=job.pk,
            delivery_id=job.delivery_id,
            attempt_id=attempt.pk,
            token=token,
            pickup=(float(order.pickup_latitude), float(order.pickup_longitude)),
        )
