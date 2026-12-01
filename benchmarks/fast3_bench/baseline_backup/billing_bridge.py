"""
Billing & Financial Ledger Bridge.
Handles invoice calculations, multi-tax aggregation, and webhook contract exports.
"""

from typing import Dict, List, Any


class BillingBridge:
    """
    BUG #2 (CALCULATION & CONTRACT):
    1. IEEE-754 precision loss: Uses standard float for monetary amounts,
       causing penny drift and banker's rounding discrepancies under multi-rate taxes.
    2. Contract key dropping: export_invoice_dto drops essential tracing and
       compliance fields (trace_id, client_vat_number, currency, items).
    """

    def calculate_invoice(
        self,
        invoice_id: str,
        customer_id: str,
        trace_id: str,
        client_vat_number: str,
        items: List[Dict[str, Any]],
        discount_rate: float = 0.05,
        tax_rate: float = 0.22,
        currency: str = "EUR",
    ) -> Dict[str, Any]:
        # BUG: Native float arithmetic on monetary calculations
        subtotal = 0.0
        for item in items:
            subtotal += float(item["unit_price"]) * int(item["quantity"])

        discount_amount = subtotal * float(discount_rate)
        taxable_base = subtotal - discount_amount
        tax_amount = taxable_base * float(tax_rate)
        total_amount = round(taxable_base + tax_amount, 2)

        invoice_data = {
            "invoice_id": invoice_id,
            "customer_id": customer_id,
            "trace_id": trace_id,
            "client_vat_number": client_vat_number,
            "currency": currency,
            "subtotal": round(subtotal, 2),
            "discount": round(discount_amount, 2),
            "tax": round(tax_amount, 2),
            "total": total_amount,
            "items": items,
        }
        return invoice_data

    def export_invoice_dto(self, invoice_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Exports invoice as external DTO for downstream webhook / accounting.
        BUG: Incomplete mapping drops essential compliance keys!
        """
        return {
            "invoice_id": invoice_data.get("invoice_id"),
            "customer_id": invoice_data.get("customer_id"),
            "total": invoice_data.get("total"),
        }
