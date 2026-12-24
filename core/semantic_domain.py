"""
Semantic Business Domain Classification Engine.
Determines business archetype and matches against industry taxonomy.
"""

import re
from typing import Dict, List, Any, Optional, Tuple


class BusinessDomain:
    B2B_SAAS = "B2B_SAAS"
    ECOMMERCE_RETAIL = "ECOMMERCE_RETAIL"
    INDUSTRIAL_MANUFACTURING = "INDUSTRIAL_MANUFACTURING"
    DIGITAL_MARKETING = "DIGITAL_MARKETING"
    FINANCE_ACCOUNTING = "FINANCE_ACCOUNTING"
    OPERATIONS_LOGISTICS = "OPERATIONS_LOGISTICS"
    GENERAL = "GENERAL_ANALYTICS"


DOMAIN_DISPLAY_LABELS = {
    BusinessDomain.B2B_SAAS: "B2B SaaS & Revenue",
    BusinessDomain.ECOMMERCE_RETAIL: "E-Commerce & Retail",
    BusinessDomain.INDUSTRIAL_MANUFACTURING: "Industrial & Commercial Sales",
    BusinessDomain.DIGITAL_MARKETING: "Digital Marketing & Growth",
    BusinessDomain.FINANCE_ACCOUNTING: "Finance & Accounting",
    BusinessDomain.OPERATIONS_LOGISTICS: "Supply Chain & Logistics",
    BusinessDomain.GENERAL: "General Analytics",
}


DOMAIN_TAXONOMY = {
    BusinessDomain.B2B_SAAS: {
        "keywords": [
            "mrr", "arr", "deal", "lead", "pipeline", "stage", "subscription",
            "plan", "account", "churn", "renewal", "contract", "quota", "rep"
        ],
        "primary_north_star": ["arr", "mrr", "revenue", "won_amount", "closed_deals", "deal_amount", "amount"],
        "efficiency_kpis": ["churn_rate", "cac", "ltv", "win_rate", "sales_cycle_days"],
        "guardrail_kpis": ["lost_deals", "overdue_invoices", "support_tickets"]
    },
    BusinessDomain.ECOMMERCE_RETAIL: {
        "keywords": [
            "order", "sku", "product", "product line", "cart", "shipping", "customer",
            "customer type", "discount", "gmv", "fulfillment", "return", "refund",
            "inventory", "category", "branch", "sales channel", "unit price",
            "quantity", "cogs", "gross income", "gross margin", "payment", "rating",
            "market", "city", "country", "invoice", "tax", "total"
        ],
        "primary_north_star": [
            "total revenue", "gross revenue", "revenue", "gmv", "total sales",
            "sales", "total", "gross income", "order count"
        ],
        "efficiency_kpis": [
            "aov", "conversion rate", "return rate", "gross margin pct",
            "gross margin percentage", "unit price", "rating"
        ],
        "guardrail_kpis": ["returns count", "out of stock count", "refund amount", "cogs", "tax"]
    },
    BusinessDomain.INDUSTRIAL_MANUFACTURING: {
        "keywords": [
            "manufacturing", "machinery", "industrial", "factory", "plant", "part",
            "batch", "lot", "scrap", "defect", "bom", "unit price", "quantity",
            "shipping cost", "return flag", "total revenue"
        ],
        "primary_north_star": ["total revenue", "revenue", "total sales", "output_value"],
        "efficiency_kpis": ["aov", "unit price", "shipping pct of revenue", "defect rate"],
        "guardrail_kpis": ["return flag", "defect rate", "scrap", "shipping cost"]
    },
    BusinessDomain.DIGITAL_MARKETING: {
        "keywords": [
            "campaign", "ad_spend", "spend", "impression", "click", "ctr",
            "cpc", "roas", "channel", "ad_group", "attribution", "conversion"
        ],
        "primary_north_star": ["conversions", "attributed_revenue", "new_leads"],
        "efficiency_kpis": ["roas", "cac", "cpc", "cpa", "ctr"],
        "guardrail_kpis": ["bounce_rate", "unsubscribes", "cost_overrun"]
    },
    BusinessDomain.FINANCE_ACCOUNTING: {
        "keywords": [
            "invoice", "expense", "budget", "pnl", "ebitda", "ledger", "debit",
            "credit", "cash_flow", "receivable", "payable", "tax", "profit"
        ],
        "primary_north_star": ["net_income", "ebitda", "operating_cashflow", "total_revenue"],
        "efficiency_kpis": ["operating_margin", "quick_ratio", "dso"],
        "guardrail_kpis": ["aging_receivables", "burn_rate", "variance_to_budget"]
    },
    BusinessDomain.OPERATIONS_LOGISTICS: {
        "keywords": [
            "shipment", "warehouse", "tracking", "carrier", "lead_time", "delivery",
            "transit", "freight", "pallet", "dispatch", "damage", "sla"
        ],
        "primary_north_star": ["delivered_volume", "on_time_deliveries"],
        "efficiency_kpis": ["on_time_rate", "cost_per_shipment", "transit_time_avg"],
        "guardrail_kpis": ["sla_breaches", "damaged_units", "delayed_shipments"]
    },
    BusinessDomain.GENERAL: {
        "keywords": ["id", "date", "name", "value", "total", "count", "metric", "status"],
        "primary_north_star": ["total", "amount", "value", "count", "volume"],
        "efficiency_kpis": ["average", "ratio", "rate", "percentage"],
        "guardrail_kpis": ["error", "defect", "loss", "delayed"]
    }
}


class DomainClassifier:
    @staticmethod
    def display_label(domain: Optional[str]) -> str:
        key = str(domain or "").strip().upper()
        if key in DOMAIN_DISPLAY_LABELS:
            return DOMAIN_DISPLAY_LABELS[key]
        return key.replace("_", " ").title() or "General Analytics"

    @classmethod
    def classify_domain(cls, table_names: List[str], column_names: List[str]) -> Tuple[str, float]:
        """
        Classifies overall workbook domain and returns (domain_name, confidence).
        """
        all_text_raw = " ".join(table_names + column_names).lower()
        all_text = all_text_raw.replace("_", " ")

        domain_scores = {}
        for domain, profile in DOMAIN_TAXONOMY.items():
            matches = sum(
                1 for kw in profile["keywords"]
                if kw.replace("_", " ") in all_text or kw in all_text_raw
            )
            domain_scores[domain] = matches

        best_domain = max(domain_scores, key=domain_scores.get)
        max_score = domain_scores[best_domain]

        if max_score < 2:
            return BusinessDomain.GENERAL, 0.50

        confidence = min(0.98, 0.50 + (max_score * 0.08))
        return best_domain, round(confidence, 2)
