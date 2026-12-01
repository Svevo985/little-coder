"""
Booking & Inventory Service.
Manages resource slots and concurrent reservations.
"""

import asyncio
from typing import Dict, List, Optional


class BookingSlot:
    def __init__(self, slot_id: str, capacity: int):
        self.slot_id = slot_id
        self.total_capacity = capacity
        self.available_capacity = capacity
        self.reservations: List[str] = []


class BookingService:
    def __init__(self):
        self.slots: Dict[str, BookingSlot] = {}

    def create_slot(self, slot_id: str, capacity: int) -> BookingSlot:
        slot = BookingSlot(slot_id, capacity)
        self.slots[slot_id] = slot
        return slot

    def get_slot(self, slot_id: str) -> Optional[BookingSlot]:
        return self.slots.get(slot_id)

    async def reserve_slot(self, slot_id: str, user_id: str) -> bool:
        """
        Attempts to reserve a slot for a user.
        
        BUG #1 (CONCURRENCY / TOCTOU):
        Non-atomic Check-Then-Act pattern without locking or synchronization.
        The async sleep simulates non-blocking token verification or database I/O.
        Multiple concurrent requests observe available_capacity > 0 simultaneously,
        leading to overbooking, negative capacity, and lost update anomalies.
        """
        slot = self.slots.get(slot_id)
        if not slot:
            return False

        # Non-atomic check:
        if slot.available_capacity > 0:
            # Context switch window: other coroutines enter before state updates
            await asyncio.sleep(0.005)
            slot.available_capacity -= 1
            slot.reservations.append(user_id)
            return True

        return False
