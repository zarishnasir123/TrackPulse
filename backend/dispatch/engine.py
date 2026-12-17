import logging
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.models import RiderProfile
from orders.models import Delivery
from tracking.geo_distance import GeoDistanceService
from tracking.routing import GraphUnavailable, OutsideServiceArea

from .models import DispatchAttempt, DispatchJob
from .rider_search import RiderRankingService, eligible_locations
from .scheduler import DispatchScheduler
from .services import cancel_locked_job, escalate_expired_job, set_job_state


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SearchResult:
    outcome: DispatchAttempt.Outcome
    radius_km: float | None = None
    candidates: tuple[dict, ...] = ()
    search_history: tuple[dict, ...] = ()
    reason: str = ""


class DispatchEngine:
    def __init__(self, ranker=None):
        self.ranker = RiderRankingService() if ranker is None else ranker
        self.scheduler = DispatchScheduler()

    def process_next(self):
        claim = self.scheduler.claim_next()
        if claim is None:
            return False
        self.process_claim(claim)
        return True

    def process_claim(self, claim):
        # Both the queue claim and result save hold short transactions. Routing
        # runs between them and cannot keep the delivery or job row locked.
        result = self._search(claim)
        return self._save_result(claim, result)

    def _search(self, claim):
        try:
            ranked = self.ranker.rank_for_pickup(claim.pickup, include_search_history=True)
        except OutsideServiceArea:
            return SearchResult(
                DispatchAttempt.Outcome.OUTSIDE_SERVICE_AREA, reason="pickup_outside_service_area"
            )
        except GraphUnavailable:
            return SearchResult(
                DispatchAttempt.Outcome.ROUTING_UNAVAILABLE, reason="road_graph_unavailable"
            )
        except Exception as exc:
            logger.error("Dispatch search failed for job %s (%s).", claim.job_id, type(exc).__name__)
            return SearchResult(DispatchAttempt.Outcome.ERROR, reason="dispatch_search_failed")

        candidates = tuple(ranked["candidates"])
        search_history = tuple(ranked["search_history"])
        if candidates:
            return SearchResult(
                DispatchAttempt.Outcome.CANDIDATE_READY,
                ranked["search_radius_km"],
                candidates=candidates,
                search_history=search_history,
            )
        return SearchResult(
            DispatchAttempt.Outcome.NO_CANDIDATES,
            search_history[-1]["radius"],
            search_history=search_history,
            reason="no_routable_candidates",
        )

    @transaction.atomic
    def _save_result(self, claim, result):
        # Match order cancellation and manual retry lock ordering.
        delivery = Delivery.objects.select_for_update().filter(pk=claim.delivery_id).first()
        if delivery is None:
            return False
        job = DispatchJob.objects.select_for_update().filter(
            pk=claim.job_id, delivery=delivery, status=DispatchJob.Status.SEARCHING, claim_token=claim.token
        ).first()
        if job is None:
            return False

        locked_riders = ()
        if delivery.status == Delivery.Status.PLACED and result.candidates:
            rider_ids = [candidate["rider_id"] for candidate in result.candidates]
            locked_riders = tuple(
                RiderProfile.objects.select_for_update().filter(pk__in=rider_ids)
                .order_by("pk").values_list("pk", flat=True)
            )
        now = timezone.now()
        if job.lease_expires_at <= now:
            return False
        if delivery.status != Delivery.Status.PLACED:
            cancel_locked_job(job, now=now)
            return True
        if job.deadline_at <= now:
            escalate_expired_job(job, now=now)
            return True

        selected = _select_eligible_candidate(claim.pickup, result, locked_riders, now=now)
        outcome = result.outcome
        reason = result.reason
        if result.candidates and selected is None:
            outcome = DispatchAttempt.Outcome.NO_CANDIDATES
            reason = "ranked_riders_no_longer_eligible"
        updated_attempts = job.attempts.filter(pk=claim.attempt_id, outcome=DispatchAttempt.Outcome.RUNNING).update(
            search_radius_km=Decimal(str(result.radius_km)) if result.radius_km is not None else None,
            candidates_found=len(result.candidates),
            search_history=list(result.search_history),
            selected_rider_id=selected["rider_id"] if selected is not None else None,
            estimated_pickup_seconds=selected["estimated_duration_seconds"] if selected is not None else None,
            outcome=outcome,
            failure_reason=reason,
            completed_at=now,
        )
        if updated_attempts != 1:
            return False

        if selected is not None:
            set_job_state(job, DispatchJob.Status.CANDIDATE_READY)
        elif outcome == DispatchAttempt.Outcome.OUTSIDE_SERVICE_AREA:
            set_job_state(job, DispatchJob.Status.ESCALATED)
        else:
            retry_at = now + timedelta(seconds=settings.TRACKPULSE_DISPATCH_RETRY_SECONDS)
            set_job_state(job, DispatchJob.Status.RETRY_SCHEDULED, next_retry_at=min(retry_at, job.deadline_at))
        return True


def _select_eligible_candidate(pickup, result, locked_riders, *, now):
    if not locked_riders:
        return None
    locations = eligible_locations(now).filter(rider_id__in=locked_riders)
    eligible = {
        location.rider_id
        for location in locations
        if GeoDistanceService.distance_km(
            pickup, (float(location.latitude), float(location.longitude))
        ) <= result.radius_km
    }
    return next((candidate for candidate in result.candidates if candidate["rider_id"] in eligible), None)
