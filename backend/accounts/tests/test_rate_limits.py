from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from django.db import connections
from django.test import TransactionTestCase
from django.utils import timezone

from accounts.models import AuthRateBucket
from accounts.rate_limits import consume


class RateBucketTransactionTests(TransactionTestCase):
    def test_concurrent_first_requests_cannot_exceed_shared_limit(self):
        start = Barrier(4)

        def attempt():
            try:
                start.wait(timeout=5)
                return consume("concurrent-login", 2, 60)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=4) as workers:
            attempts = list(workers.map(lambda _: attempt(), range(4)))

        self.assertEqual(attempts.count(None), 2)
        self.assertTrue(all(wait is None or 1 <= wait <= 60 for wait in attempts))
        self.assertEqual(AuthRateBucket.objects.get(pk="concurrent-login").count, 2)

    def test_expired_bucket_starts_new_window(self):
        AuthRateBucket.objects.create(
            key="expired-login",
            count=2,
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        self.assertIsNone(consume("expired-login", 2, 60))
        self.assertEqual(AuthRateBucket.objects.get(pk="expired-login").count, 1)
