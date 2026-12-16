from django.db.models import OuterRef, Subquery

from .models import DispatchAttempt, DispatchJob


def dispatch_jobs():
    selected_rider = DispatchAttempt.objects.filter(
        dispatch_job=OuterRef("pk"), outcome=DispatchAttempt.Outcome.CANDIDATE_READY
    ).order_by("-attempt_number").values("selected_rider_id")[:1]
    return (
        DispatchJob.objects.select_related("delivery")
        .annotate(ready_rider_id=Subquery(selected_rider))
        .order_by("-created_at", "-pk")
    )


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


def serialize_attempt(attempt):
    radius = attempt.search_radius_km
    return {
        "id": attempt.pk,
        "attempt_number": attempt.attempt_number,
        "search_radius_km": None if radius is None else float(radius),
        "candidates_found": attempt.candidates_found,
        "selected_rider_id": attempt.selected_rider_id,
        "outcome": attempt.outcome,
        "failure_reason": attempt.failure_reason,
        "started_at": attempt.started_at,
        "completed_at": attempt.completed_at,
    }
