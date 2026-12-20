"""The newest position of every rider in Redis: one hash per rider, overwritten by each reading."""
import logging
from datetime import datetime

from django.conf import settings

from core import redis_client
from core.redis_client import RedisUnavailable, redis_outage_reported

from .models import LatestRiderLocation
from .positions import RiderPosition

logger = logging.getLogger(__name__)

# Redis runs a script as one step, so two consumers cannot interleave the comparison and the write.
SAVE_IF_NEWER = """
local previous = tonumber(redis.call('HGET', KEYS[1], 'sequence') or '0')
if tonumber(ARGV[1]) > previous then
    redis.call('HSET', KEYS[1], 'sequence', ARGV[1], 'latitude', ARGV[2], 'longitude', ARGV[3],
        'recorded_at', ARGV[4], 'received_at', ARGV[5], 'accuracy_meters', ARGV[6])
    redis.call('EXPIRE', KEYS[1], ARGV[7])
end
return {previous, tonumber(redis.call('HGET', KEYS[1], 'persisted_sequence') or '0')}
"""


@redis_outage_reported()
def save_if_newer(position):
    """Store a reading, unless Redis already has the same or a newer one.

    Without a new reading the key expires, because an old position no longer counts as live.
    Return the sequence that was stored before, and the sequence that PostgreSQL got last.
    """
    previous, persisted = redis_client.get_redis().eval(
        SAVE_IF_NEWER, 1, _key(position.rider_id),
        position.sequence, position.latitude, position.longitude,
        position.recorded_at.isoformat(), position.received_at.isoformat(),
        "" if position.accuracy_meters is None else position.accuracy_meters,
        settings.TRACKPULSE_LOCATION_CACHE_SECONDS,
    )
    return previous, persisted


@redis_outage_reported()
def mark_persisted(position):
    """Remember which reading PostgreSQL got last. It decides when the next sample is due."""
    redis_client.get_redis().hset(_key(position.rider_id), "persisted_sequence", position.sequence)


def latest_positions(rider_ids):
    """Return the newest known position by rider ID: from Redis, else the last PostgreSQL sample.

    A position can be old. Callers look at recorded_at and decide whether it is fresh enough.
    """
    rider_ids = set(rider_ids)
    try:
        positions = _read_redis(rider_ids)
    except RedisUnavailable:
        logger.warning("location_store_unavailable")
        positions = {}
    missing = rider_ids - positions.keys()
    if missing:
        for row in LatestRiderLocation.objects.filter(rider_id__in=missing):
            positions[row.rider_id] = RiderPosition(
                row.rider_id, float(row.latitude), float(row.longitude),
                row.recorded_at, row.received_at, row.accuracy_meters,
            )
    return positions


@redis_outage_reported()
def _read_redis(rider_ids):
    # One round trip for all riders instead of one per rider.
    pipeline = redis_client.get_redis().pipeline(transaction=False)
    for rider_id in rider_ids:
        pipeline.hgetall(_key(rider_id))
    return {
        rider_id: RiderPosition(
            rider_id=rider_id,
            latitude=float(fields["latitude"]),
            longitude=float(fields["longitude"]),
            recorded_at=datetime.fromisoformat(fields["recorded_at"]),
            received_at=datetime.fromisoformat(fields["received_at"]),
            accuracy_meters=float(fields["accuracy_meters"]) if fields["accuracy_meters"] else None,
        )
        for rider_id, fields in zip(rider_ids, pipeline.execute()) if "sequence" in fields
    }


def _key(rider_id):
    return f"rider:{rider_id}:location"
