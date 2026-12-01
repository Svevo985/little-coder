"""
Downstream Notification Dispatch Client.
Handles HTTP dispatch of transactional notifications to external gateways.
"""

import asyncio
from typing import Dict, Any, Optional, Callable, Awaitable


class DownstreamNotifier:
    """
    BUG #3 (FAULT PROPAGATION & RESOURCE LEAK):
    1. Cascade Retry Storm: Retries non-retryable 4xx client errors (e.g. HTTP 422
       Unprocessable Entity) repeatedly without backoff.
    2. Connection Leak: On failed attempts, network connection descriptors are
       not released in a finally block, causing active_connections to accumulate.
    """

    def __init__(self):
        self.active_connections = 0
        self.total_attempts = 0

    async def dispatch_notification(
        self,
        event_id: str,
        payload: Dict[str, Any],
        http_post_mock: Callable[[str, Dict[str, Any]], Awaitable[Dict[str, Any]]],
        max_retries: int = 5,
    ) -> Dict[str, Any]:
        self.total_attempts = 0
        last_error: Optional[Exception] = None

        for attempt in range(max_retries):
            self.total_attempts += 1
            # Simulate acquiring socket / HTTP connection
            self.active_connections += 1

            try:
                resp = await http_post_mock(f"/events/{event_id}", payload)
                status_code = resp.get("status", 200)

                if status_code >= 400:
                    # BUG: Retries blindly on ALL status codes, including HTTP 422!
                    # BUG: Does NOT decrement active_connections on error before retry!
                    raise RuntimeError(f"HTTP Error {status_code}: {resp.get('error', 'Unknown')}")

                # Success path
                self.active_connections -= 1
                return resp

            except Exception as e:
                last_error = e
                # Context switch without closing active_connections or applying exponential backoff
                await asyncio.sleep(0.001)

        raise RuntimeError(f"Dispatch failed after {self.total_attempts} attempts: {last_error}")
