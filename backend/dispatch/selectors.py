from django.db.models import BigIntegerField, Case, CharField, F, IntegerField, OuterRef, Subquery, When
from django.db.models.functions import Coalesce, JSONObject

from .models import DeliveryOffer, DispatchAttempt, DispatchJob, RiderReservation


def _offers_for_job(job_id):
    return DeliveryOffer.objects.filter(reservation__dispatch_job_id=job_id).order_by("-offered_at", "-pk")


def dispatch_jobs(*, include_rider_details=False):
    selected_attempt = DispatchAttempt.objects.filter(
        dispatch_job=OuterRef("pk"), outcome=DispatchAttempt.Outcome.CANDIDATE_READY
    ).order_by("-attempt_number")
    offers = _offers_for_job(OuterRef("pk"))
    pending_offer = offers.filter(
        status=DeliveryOffer.Status.PENDING, reservation__status=RiderReservation.Status.ACTIVE
    )
    assigned_offer = offers.filter(status=DeliveryOffer.Status.ACCEPTED)
    annotations = {
        "effective_rider_id": Case(
            When(
                status=DispatchJob.Status.CANDIDATE_READY,
                then=Subquery(selected_attempt.values("selected_rider_id")[:1]),
            ),
            When(
                status=DispatchJob.Status.WAITING_FOR_RESPONSE,
                then=Subquery(pending_offer.values("reservation__rider_id")[:1]),
            ),
            When(status=DispatchJob.Status.ASSIGNED, then=Coalesce(
                "assignment__rider_id",
                Subquery(assigned_offer.values("reservation__rider_id")[:1]),
                "delivery__assigned_rider_id",
            )),
            output_field=BigIntegerField(),
        ),
    }
    if include_rider_details:
        annotations.update(
            latest_offer=Subquery(
                offers.annotate(summary=JSONObject(
                    id=F("id"),
                    status=F("status"),
                    rider_id=F("reservation__rider_id"),
                    expires_at=F("expires_at"),
                    responded_at=F("responded_at"),
                )).values("summary")[:1],
            ),
            effective_rider_name=Case(
                When(
                    status=DispatchJob.Status.CANDIDATE_READY,
                    then=Subquery(selected_attempt.values("selected_rider__user__username")[:1]),
                ),
                When(
                    status=DispatchJob.Status.WAITING_FOR_RESPONSE,
                    then=Subquery(pending_offer.values("reservation__rider__user__username")[:1]),
                ),
                When(status=DispatchJob.Status.ASSIGNED, then=Coalesce(
                    "assignment__rider__user__username",
                    Subquery(assigned_offer.values("reservation__rider__user__username")[:1]),
                    "delivery__assigned_rider__user__username",
                )),
                output_field=CharField(),
            ),
            effective_pickup_seconds=Case(
                When(
                    status=DispatchJob.Status.CANDIDATE_READY,
                    then=Subquery(selected_attempt.values("estimated_pickup_seconds")[:1]),
                ),
                When(
                    status=DispatchJob.Status.WAITING_FOR_RESPONSE,
                    then=Subquery(pending_offer.values("estimated_duration_seconds")[:1]),
                ),
                When(
                    status=DispatchJob.Status.ASSIGNED,
                    then=Subquery(assigned_offer.values("estimated_duration_seconds")[:1]),
                ),
                output_field=IntegerField(),
            ),
        )
    return DispatchJob.objects.select_related("delivery").annotate(**annotations).order_by("-created_at", "-pk")


def serialize_job(job):
    return {
        "id": job.pk,
        "delivery_id": job.delivery_id,
        "order_id": job.delivery.order_id,
        "delivery_status": job.delivery.status,
        "status": job.status,
        "mode": job.mode,
        "attempt_count": job.attempt_count,
        "next_retry_at": job.next_retry_at,
        "deadline_at": job.deadline_at,
        "selected_rider_id": getattr(job, "effective_rider_id", None),
        "created_at": job.created_at,
        "updated_at": job.updated_at,
    }


def serialize_job_detail(job):
    data = serialize_job(job)
    data["selected_rider"] = None
    if data["selected_rider_id"] is not None:
        seconds = job.effective_pickup_seconds
        data["selected_rider"] = {
            "id": data["selected_rider_id"],
            "name": job.effective_rider_name,
            "estimated_pickup_minutes": None if seconds is None else round(seconds / 60, 2),
        }

    last_intervention = job.interventions.values(
        "dispatch_job_id", "actor_id", "action", "previous_status", "new_status", "reason", "created_at"
    ).first()
    offers = _offers_for_job(job.pk).values(
        "id", "status", "offered_at", "expires_at", "responded_at", "rejection_reason",
        rider_id=F("reservation__rider_id"), rider_name=F("reservation__rider__user__username"),
    )
    return {
        "job": data, "last_intervention": last_intervention, "latest_offer": job.latest_offer, "offers": list(offers),
    }


def serialize_attempt(attempt):
    radius = attempt.search_radius_km
    return {
        "id": attempt.pk,
        "attempt_number": attempt.attempt_number,
        "search_radius_km": None if radius is None else float(radius),
        "search_history": attempt.search_history,
        "candidates_found": attempt.candidates_found,
        "selected_rider_id": attempt.selected_rider_id,
        "outcome": attempt.outcome,
        "failure_reason": attempt.failure_reason,
        "started_at": attempt.started_at,
        "completed_at": attempt.completed_at,
    }
