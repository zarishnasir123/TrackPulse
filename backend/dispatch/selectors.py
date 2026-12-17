from django.db.models import OuterRef, Subquery

from .models import DispatchAttempt, DispatchJob


def dispatch_jobs(*, include_rider_details=False):
    selected_attempt = DispatchAttempt.objects.filter(
        dispatch_job=OuterRef("pk"), outcome=DispatchAttempt.Outcome.CANDIDATE_READY
    ).order_by("-attempt_number")
    annotations = {"ready_rider_id": Subquery(selected_attempt.values("selected_rider_id")[:1])}
    if include_rider_details:
        annotations["ready_rider_name"] = Subquery(selected_attempt.values("selected_rider__user__username")[:1])
        annotations["ready_rider_pickup_seconds"] = Subquery(selected_attempt.values("estimated_pickup_seconds")[:1])
    return DispatchJob.objects.select_related("delivery").annotate(**annotations).order_by("-created_at", "-pk")


def serialize_job(job):
    return {
        "id": job.pk,
        "delivery_id": job.delivery_id,
        "delivery_status": job.delivery.status,
        "status": job.status,
        "mode": job.mode,
        "attempt_count": job.attempt_count,
        "next_retry_at": job.next_retry_at,
        "deadline_at": job.deadline_at,
        "selected_rider_id": job.ready_rider_id if job.status == DispatchJob.Status.CANDIDATE_READY else None,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
    }


def serialize_job_detail(job):
    data = serialize_job(job)
    data["selected_rider"] = None
    if data["selected_rider_id"] is not None:
        seconds = job.ready_rider_pickup_seconds
        data["selected_rider"] = {
            "id": data["selected_rider_id"],
            "name": job.ready_rider_name,
            "estimated_pickup_minutes": None if seconds is None else round(seconds / 60, 2),
        }
    last_intervention = job.interventions.values(
        "dispatch_job_id", "actor_id", "action", "previous_status", "new_status", "reason", "created_at"
    ).first()
    return {"job": data, "last_intervention": last_intervention}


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
