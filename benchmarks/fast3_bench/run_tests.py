#!/usr/bin/env python3
"""
Fast3-Bench Test Runner.
Executes all 3 fault verification suites with detailed performance telemetry.
Target execution budget: < 1.5 seconds.
"""

import sys
import os
import time
import unittest

BENCH_DIR = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(BENCH_DIR, "src")
TESTS_DIR = os.path.join(BENCH_DIR, "tests")

sys.path.insert(0, SRC_DIR)
sys.path.insert(0, TESTS_DIR)

from test_booking_concurrency import TestBookingConcurrency
from test_billing_precision import TestBillingPrecision
from test_notifier_resilience import TestNotifierResilience


def run_benchmark():
    start_time = time.perf_counter()

    cases = [
        ("BUG #1: Concurrency Race Condition (TOCTOU)", TestBookingConcurrency),
        ("BUG #2: Monetary Precision & DTO Contract Integrity", TestBillingPrecision),
        ("BUG #3: Cascade Retry Storm & Resource Leak", TestNotifierResilience),
    ]

    print("=" * 72)
    print("🚀 FAST3-BENCH RAPID TESTBED RUNNER")
    print(f"📁 Benchmark Directory: {BENCH_DIR}")
    print("=" * 72)

    total_tests = 0
    total_failures = 0
    total_errors = 0
    report_lines = []

    for label, test_class in cases:
        suite = unittest.TestLoader().loadTestsFromTestCase(test_class)
        runner = unittest.TextTestRunner(verbosity=0, stream=open(os.devnull, "w"))
        t0 = time.perf_counter()
        result = runner.run(suite)
        dt = time.perf_counter() - t0

        test_count = result.testsRun
        fail_count = len(result.failures)
        err_count = len(result.errors)
        total_tests += test_count
        total_failures += fail_count
        total_errors += err_count

        if fail_count == 0 and err_count == 0:
            status = "✅ PASS"
            detail = f"All {test_count} tests passed"
        else:
            status = "❌ FAIL"
            reasons = []
            for _, err in result.failures:
                first_line = err.strip().split("\n")[-1]
                reasons.append(first_line)
            for _, err in result.errors:
                first_line = err.strip().split("\n")[-1]
                reasons.append(first_line)
            detail = " | ".join(reasons[:2])

        report_lines.append(f"  {status} [{dt*1000:.1f}ms] {label}")
        if fail_count > 0 or err_count > 0:
            report_lines.append(f"       ↳ {detail}")

    elapsed = time.perf_counter() - start_time

    for line in report_lines:
        print(line)

    print("-" * 72)
    print(f"Summary: {total_tests} tests run | Failures: {total_failures} | Errors: {total_errors}")
    print(f"⏱️  Total Execution Time: {elapsed:.3f}s (Budget: < 1.500s)")
    print("=" * 72)

    if total_failures == 0 and total_errors == 0:
        print("🏆 VERDICT: 100% PASS - ALL 3 INDUSTRIAL FAULTS RESOLVED")
        sys.exit(0)
    else:
        print("⚠️  VERDICT: BENCHMARK FAILED - DEFECTS REMAIN IN CODEBASE")
        sys.exit(1)


if __name__ == "__main__":
    run_benchmark()
