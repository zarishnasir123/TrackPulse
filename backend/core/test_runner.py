"""In-memory stand-ins for Kafka and Redis, so that tests never reach a real server."""
from contextlib import ExitStack
from unittest.mock import Mock, patch

from django.test.runner import DiscoverRunner
from django.test.utils import iter_test_cases, override_settings
from fakeredis import FakeRedis, FakeServer

from events.consumer_groups import CONSUMER_GROUPS
from events.idempotency import process_once
from events.producer import PublishError
from events.schemas import parse_event


class LoopbackProducer:
    """Gives every GPS reading straight to the tracking handler, as if Kafka and the worker took no time."""

    def publish(self, *, topic, key, value):
        process_once(
            CONSUMER_GROUPS["trackpulse-tracking-v1"], parse_event(value), topic=topic, partition=0, offset=0,
        )


class TrackPulseTestRunner(DiscoverRunner):
    """Replaces Kafka and Redis for all tests, as Django itself does with outgoing email.

    The fake Redis runs the real Lua script, and it is empty again after every test.
    """

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        self._redis = FakeRedis(decode_responses=True)
        self._replacements = ExitStack()
        for replacement in (
            patch("core.redis_client.get_redis", return_value=self._redis),
            patch("events.telemetry._shared_producer", return_value=LoopbackProducer()),
            override_settings(CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}),
        ):
            self._replacements.enter_context(replacement)

    def build_suite(self, *args, **kwargs):
        suite = super().build_suite(*args, **kwargs)
        for test in iter_test_cases(suite):
            test.addCleanup(self._redis.flushall)
        return suite

    def teardown_test_environment(self, **kwargs):
        self._replacements.close()
        super().teardown_test_environment(**kwargs)


def kafka_down():
    producer = Mock(**{"publish.side_effect": PublishError("Local: Message timed out")})
    return patch("events.telemetry._shared_producer", return_value=producer)


def redis_down():
    server = FakeServer()
    server.connected = False
    return patch("core.redis_client.get_redis", return_value=FakeRedis(server=server, decode_responses=True))
