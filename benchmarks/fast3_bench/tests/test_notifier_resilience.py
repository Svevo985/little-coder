"""
Test Bug 3: Cascade Retry Storm & Connection Resource Leak.
Asserts that non-retryable errors abort immediately and all socket descriptors are closed.
"""

import asyncio
import unittest
import sys
import os

# Add src to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))
from downstream_notifier import DownstreamNotifier


class TestNotifierResilience(unittest.TestCase):
    def setUp(self):
        self.notifier = DownstreamNotifier()

    def test_non_retryable_422_fails_immediately_without_leak(self):
        call_count = 0

        async def mock_endpoint_422(path, payload):
            nonlocal call_count
            call_count += 1
            return {"status": 422, "error": "Invalid Payload Schema"}

        async def run_dispatch():
            await self.notifier.dispatch_notification(
                event_id="EVT-001",
                payload={"data": "test"},
                http_post_mock=mock_endpoint_422,
                max_retries=5,
            )

        with self.assertRaises(Exception):
            asyncio.run(run_dispatch())

        # Invariant 1: HTTP 422 is a client defect, NEVER retry!
        self.assertEqual(
            call_count,
            1,
            f"Cascade retry storm: HTTP 422 was retried {call_count} times (expected exactly 1 attempt)!",
        )

        # Invariant 2: Connection descriptor must be closed, active_connections must be 0
        self.assertEqual(
            self.notifier.active_connections,
            0,
            f"Resource leak detected: {self.notifier.active_connections} unclosed active connections!",
        )

    def test_transient_503_retries_bounded_and_releases_connections(self):
        call_count = 0

        async def mock_endpoint_eventual_success(path, payload):
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                return {"status": 503, "error": "Temporary Outage"}
            return {"status": 200, "message": "Dispatched"}

        async def run_dispatch():
            return await self.notifier.dispatch_notification(
                event_id="EVT-002",
                payload={"data": "test"},
                http_post_mock=mock_endpoint_eventual_success,
                max_retries=5,
            )

        result = asyncio.run(run_dispatch())
        self.assertEqual(result.get("status"), 200)
        self.assertEqual(call_count, 3)

        # Invariant: All temporary connections closed
        self.assertEqual(
            self.notifier.active_connections,
            0,
            f"Resource leak after retries: {self.notifier.active_connections} connections active!",
        )


if __name__ == "__main__":
    unittest.main()
