"""
Master Test Suite for Fast3-Bench.
Aggregates all 3 benchmark test suites for lightning-fast execution (< 1.5s).
"""

import unittest
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))
from test_booking_concurrency import TestBookingConcurrency
from test_billing_precision import TestBillingPrecision
from test_notifier_resilience import TestNotifierResilience


def build_suite() -> unittest.TestSuite:
    suite = unittest.TestSuite()
    suite.addTest(unittest.makeSuite(TestBookingConcurrency))
    suite.addTest(unittest.makeSuite(TestBillingPrecision))
    suite.addTest(unittest.makeSuite(TestNotifierResilience))
    return suite


if __name__ == "__main__":
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(build_suite())
    sys.exit(0 if result.wasSuccessful() else 1)
