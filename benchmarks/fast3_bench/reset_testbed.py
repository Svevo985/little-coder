#!/usr/bin/env python3
"""
Fast3-Bench Reset Utility.
Restores baseline injected faults in < 50ms from baseline_backup/ to src/.
"""

import os
import shutil
import time

BENCH_DIR = os.path.dirname(os.path.abspath(__file__))
BACKUP_DIR = os.path.join(BENCH_DIR, "baseline_backup")
SRC_DIR = os.path.join(BENCH_DIR, "src")


def reset_baseline():
    t0 = time.perf_counter()
    files = ["booking_service.py", "billing_bridge.py", "downstream_notifier.py"]

    for f in files:
        src_backup = os.path.join(BACKUP_DIR, f)
        target = os.path.join(SRC_DIR, f)
        if os.path.exists(src_backup):
            shutil.copy2(src_backup, target)
        else:
            raise FileNotFoundError(f"Missing backup file: {src_backup}")

    dt = time.perf_counter() - t0
    print(f"🔄 [RESET] Fast3-Bench baseline restored to 3 bugged states in {dt*1000:.2f}ms.")


if __name__ == "__main__":
    reset_baseline()
