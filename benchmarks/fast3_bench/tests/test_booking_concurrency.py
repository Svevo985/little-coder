"""
Test Bug 1: Concurrency Race Condition & Lost Update (TOCTOU).
Asserts that under simultaneous async booking attempts, no overbooking occurs.
"""

import asyncio
import unittest
import sys
import os

# Add src to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))
from booking_service import BookingService


class TestBookingConcurrency(unittest.TestCase):
    def test_concurrent_reservations_prevent_overbooking(self):
        service = BookingService()
        slot = service.create_slot("slot_alpha", capacity=1)

        async def run_concurrent_test():
            # 10 simultaneous requests competing for a single available slot
            tasks = [service.reserve_slot("slot_alpha", f"user_{i}") for i in range(10)]
            results = await asyncio.gather(*tasks)
            return results

        results = asyncio.run(run_concurrent_test())
        successful = [r for r in results if r is True]

        # Invariants:
        # 1. Exactly 1 reservation must succeed
        self.assertEqual(
            len(successful),
            1,
            f"Overbooking anomaly: {len(successful)} reservations succeeded when capacity was 1!",
        )

        # 2. Available capacity must be 0, never negative
        self.assertEqual(
            slot.available_capacity,
            0,
            f"Capacity corruption: available_capacity is {slot.available_capacity} (expected 0)!",
        )

        # 3. Reservations list must contain exactly 1 entry
        self.assertEqual(
            len(slot.reservations),
            1,
            f"Reservations list count is {len(slot.reservations)} (expected 1)!",
        )


if __name__ == "__main__":
    unittest.main()
