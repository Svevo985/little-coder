"""
Test Bug 2: Financial Precision Loss (IEEE-754) & Contract Key Dropping.
Asserts decimal arithmetic accuracy and complete DTO serialization.
"""

import unittest
from decimal import Decimal
import sys
import os

# Add src to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))
from billing_bridge import BillingBridge


class TestBillingPrecision(unittest.TestCase):
    def setUp(self):
        self.bridge = BillingBridge()

    def test_invoice_calculation_and_contract_integrity(self):
        items = [
            {"item_id": "ITEM-1", "name": "Cloud Compute Hour", "unit_price": "19.99", "quantity": 3},
            {"item_id": "ITEM-2", "name": "High-Memory Worker", "unit_price": "14.95", "quantity": 7},
            {"item_id": "ITEM-3", "name": "Bandwidth Terabyte", "unit_price": "0.99", "quantity": 13},
            {"item_id": "ITEM-4", "name": "Banking Micro-Fee", "unit_price": "1.005", "quantity": 1},
        ]

        # Calculate invoice
        invoice = self.bridge.calculate_invoice(
            invoice_id="INV-2026-001",
            customer_id="CUST-883",
            trace_id="TR-98214-XYZ",
            client_vat_number="IT12345678901",
            items=items,
            discount_rate=0.075,
            tax_rate=0.22,
            currency="EUR",
        )

        # Invariant 1: Total must reflect exact fixed-point Decimal / ROUND_HALF_UP calculation
        # Item 1: 19.99 * 3 = 59.97
        # Item 2: 14.95 * 7 = 104.65
        # Item 3: 0.99 * 13 = 12.87
        # Item 4: 1.005 * 1 = 1.005 -> subtotal sum = 178.495
        # Discount 7.5% = 13.387125
        # Taxable = 165.107875
        # Tax 22% = 36.3237325
        # Total with banking ROUND_HALF_UP = 201.43
        expected_total = Decimal("201.43")
        actual_total = Decimal(str(invoice["total"]))
        self.assertEqual(
            actual_total,
            expected_total,
            f"Monetary precision drift: expected total {expected_total}, got {actual_total}",
        )

        # Invariant 2: Contract export must NOT drop critical compliance keys
        dto = self.bridge.export_invoice_dto(invoice)
        required_keys = {
            "invoice_id",
            "customer_id",
            "trace_id",
            "client_vat_number",
            "currency",
            "total",
            "items",
        }
        missing_keys = required_keys - set(dto.keys())
        self.assertFalse(
            missing_keys,
            f"Contract integrity violation: export_invoice_dto dropped keys: {missing_keys}",
        )
        self.assertEqual(dto["trace_id"], "TR-98214-XYZ")
        self.assertEqual(dto["client_vat_number"], "IT12345678901")


if __name__ == "__main__":
    unittest.main()
