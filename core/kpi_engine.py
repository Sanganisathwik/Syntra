"""
Autonomous KPI Engine & Synthetic Metric Derivation.
Identifies, ranks, and synthesizes key business metrics across multiple tabs
while preserving metric aggregation contracts (SUM, WEIGHTED_AVG, LAST).
"""

import re
from typing import Dict, List, Any, Optional, Tuple
from core.type_fingerprinter import ColumnProfile, ColumnRole
from core.semantic_domain import DOMAIN_TAXONOMY, BusinessDomain


class KPICandidate:
    def __init__(
        self,
        name: str,
        display_name: str,
        table_name: str,
        role: str,  # "NORTH_STAR", "VOLUME", "EFFICIENCY", "GUARDRAIL"
        metric_type: str,  # "ADDITIVE", "INTENSIVE", "STOCK", "SYNTHETIC"
        format_type: str,  # "CURRENCY", "PERCENTAGE", "NUMBER"
        priority_score: float,
        formula_expr: Optional[str] = None,
        source_columns: Optional[List[str]] = None,
        source_tables: Optional[List[str]] = None,
        is_count_distinct_denom: bool = False,
    ):
        self.name = name
        self.display_name = display_name
        self.table_name = table_name
        self.role = role
        self.metric_type = metric_type
        self.format_type = format_type
        self.priority_score = priority_score
        self.formula_expr = formula_expr
        self.source_columns = source_columns or [name]
        self.source_tables = source_tables or [table_name]
        self.is_count_distinct_denom = is_count_distinct_denom

    @property
    def contract_badge(self) -> str:
        if self.metric_type == "ADDITIVE":
            return "SUM"
        if self.metric_type == "INTENSIVE":
            return "WEIGHTED AVG"
        if self.metric_type == "STOCK":
            return "LAST"
        if self.name == "derived_unique_transactions":
            return "COUNT DISTINCT"
        return "DERIVED"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "display_name": self.display_name,
            "table_name": self.table_name,
            "role": self.role,
            "metric_type": self.metric_type,
            "contract_badge": self.contract_badge,
            "format_type": self.format_type,
            "priority_score": round(self.priority_score, 3),
            "formula_expr": self.formula_expr,
            "source_columns": self.source_columns,
            "source_tables": self.source_tables,
            "is_count_distinct_denom": self.is_count_distinct_denom,
        }


class KPIEngine:
    CURRENCY_INDICATORS = re.compile(
        r"(revenue|sales|mrr|arr|spend|cost|price|profit|amount|budget|gmv|income|margin|cac|ltv|cpa|cpc|gross[\s_-]?income|subtotal|cogs|tax)",
        re.IGNORECASE,
    )

    PERCENT_INDICATORS = re.compile(
        r"(rate|pct|percent|percentage|ratio|margin[\s_-]?pct|margin[\s_-]?%|margin[\s_-]?percentage|gross[\s_-]?margin|yield|roas|roi|churn|ctr)",
        re.IGNORECASE,
    )

    ACRONYMS = {"usd", "eur", "gbp", "km", "aov", "cac", "ltv", "ctr", "roi", "roas", "mrr", "arr", "kpi", "id", "sql", "bi", "sla", "gmv", "cogs", "ebitda", "dso", "pct"}

    @classmethod
    def _format_display_name(cls, col_name: str, is_binary_rate: bool = False) -> str:
        words = col_name.replace("_", " ").strip().split()
        formatted = [
            w.upper() if w.lower() in cls.ACRONYMS else w.capitalize()
            for w in words
        ]
        label = " ".join(formatted)
        if is_binary_rate and not any(tok in col_name.lower() for tok in ("rate", "pct", "ratio", "percent")):
            label = f"{label} Rate"
        return label

    @classmethod
    def _matches_kw(cls, kw: str, clean_col: str) -> bool:
        kw_clean = kw.replace("_", " ").strip()
        if kw_clean == "total":
            return clean_col in ("total", "grand total", "net total", "order total", "total sales", "total revenue")
        return kw_clean in clean_col

    @classmethod
    def discover_kpis(
        cls,
        table_profiles: Dict[str, Dict[str, ColumnProfile]],
        domain: str = BusinessDomain.GENERAL,
    ) -> List[KPICandidate]:
        candidates: List[KPICandidate] = []
        domain_info = DOMAIN_TAXONOMY.get(domain, DOMAIN_TAXONOMY[BusinessDomain.GENERAL])

        # 1. Inspect existing physical metrics
        for tbl_name, col_dict in table_profiles.items():
            for col_name, profile in col_dict.items():
                if profile.role not in (
                    ColumnRole.ADDITIVE_METRIC,
                    ColumnRole.INTENSIVE_METRIC,
                    ColumnRole.STOCK_METRIC,
                ):
                    continue

                clean_col = col_name.lower().replace("_", " ").strip()
                has_currency_sibling = any(
                    cls.CURRENCY_INDICATORS.search(other)
                    for other in col_dict.keys()
                    if other != col_name
                )
                is_tax_fee_amount = (
                    bool(re.search(r"\b(tax|vat|gst|hst|fee|surcharge)\b", clean_col))
                    and not bool(re.search(r"\b(rate|pct|percent|percentage|ratio)\b", clean_col))
                )
                is_binary_rate = bool(profile.summary_stats.get("is_binary_rate"))
                format_type = "NUMBER"
                if (cls.PERCENT_INDICATORS.search(col_name) and not is_tax_fee_amount) or is_binary_rate:
                    format_type = "PERCENTAGE"
                elif cls.CURRENCY_INDICATORS.search(col_name) or (
                    clean_col in ("total", "grand total", "net total", "order total")
                    and has_currency_sibling
                ):
                    format_type = "CURRENCY"

                base_score = 0.50
                base_score += (1.0 - profile.null_ratio) * 0.20

                is_north_star = False
                target_role = "EFFICIENCY" if is_binary_rate else "VOLUME"
                if is_binary_rate:
                    base_score += 0.16

                if profile.role == ColumnRole.ADDITIVE_METRIC:
                    for idx, ns_kw in enumerate(domain_info.get("primary_north_star", [])):
                        if cls._matches_kw(ns_kw, clean_col):
                            # Earlier entries in primary_north_star take higher precedence
                            rank_bonus = max(0.28, 0.42 - idx * 0.015)
                            base_score += rank_bonus
                            target_role = "NORTH_STAR"
                            is_north_star = True
                            break

                if not is_north_star:
                    for idx, eff_kw in enumerate(domain_info.get("efficiency_kpis", [])):
                        if cls._matches_kw(eff_kw, clean_col):
                            base_score += max(0.18, 0.26 - idx * 0.01)
                            target_role = "EFFICIENCY"
                            break

                if not is_north_star and target_role != "EFFICIENCY":
                    for grd_kw in domain_info.get("guardrail_kpis", []):
                        if cls._matches_kw(grd_kw, clean_col):
                            base_score += 0.14
                            target_role = "GUARDRAIL"
                            break

                # Slightly boost currency volume metrics (e.g. Total, Gross Income, COGS) over raw counts
                if format_type == "CURRENCY" and profile.role == ColumnRole.ADDITIVE_METRIC and target_role == "VOLUME":
                    base_score += 0.06

                zero_ratio = profile.summary_stats.get("zero_ratio", 0.0)
                if zero_ratio > 0.90:
                    base_score -= 0.30

                if profile.role == ColumnRole.ADDITIVE_METRIC:
                    m_type = "ADDITIVE"
                elif profile.role == ColumnRole.STOCK_METRIC:
                    m_type = "STOCK"
                else:
                    m_type = "INTENSIVE"

                display_name = cls._format_display_name(col_name, is_binary_rate=is_binary_rate)

                candidates.append(
                    KPICandidate(
                        name=col_name,
                        display_name=display_name,
                        table_name=tbl_name,
                        role=target_role,
                        metric_type=m_type,
                        format_type=format_type,
                        priority_score=min(1.0, max(0.05, base_score)),
                    )
                )

        # 2. Derive Synthetic KPIs
        synthetic_kpis = cls._derive_synthetic_kpis(table_profiles, domain)
        candidates.extend(synthetic_kpis)

        # 3. Entity / Directory fallback when dataset contains no numeric columns (e.g. CRM contacts, logs, tickets)
        if not candidates:
            candidates.extend(cls._derive_entity_kpis(table_profiles))

        candidates.sort(key=lambda x: x.priority_score, reverse=True)

        # Ensure strictly ONE top NORTH_STAR (highest priority additive metric when multiple matched)
        north_stars = [k for k in candidates if k.role == "NORTH_STAR"]
        if len(north_stars) > 1:
            # Keep only the highest-scored NORTH_STAR as NORTH_STAR; demote secondary ones to VOLUME
            for extra in north_stars[1:]:
                extra.role = "VOLUME"
        elif not north_stars:
            additive_candidates = [k for k in candidates if k.metric_type == "ADDITIVE"]
            if additive_candidates:
                additive_candidates[0].role = "NORTH_STAR"
            elif candidates:
                candidates[0].role = "NORTH_STAR"

        candidates.sort(key=lambda x: (x.role != "NORTH_STAR", -x.priority_score))
        return candidates

    @classmethod
    def _derive_synthetic_kpis(
        cls,
        table_profiles: Dict[str, Dict[str, ColumnProfile]],
        domain: str,
    ) -> List[KPICandidate]:
        """
        Synthesizes composite business ratios across available metrics with safe denominator contracts.
        """
        synthetics: List[KPICandidate] = []
        flat_cols: Dict[str, Tuple[str, ColumnProfile]] = {}
        for tbl, cols in table_profiles.items():
            for c_name, prof in cols.items():
                flat_cols[c_name.lower()] = (tbl, prof)

        # Pattern A: Gross Margin % = (Revenue - COGS) / Revenue
        # Never substitute Shipping / Freight / Delivery cost as COGS (prevents 99% fake margin!).
        has_physical_margin_pct = any(
            "margin" in k and prof.role == ColumnRole.INTENSIVE_METRIC
            for k, (_, prof) in flat_cols.items()
        )
        rev_match = next(
            (k for k, (tbl, prof) in flat_cols.items()
             if ("revenue" in k or "sales" in k or "gmv" in k) and prof.role == ColumnRole.ADDITIVE_METRIC),
            None,
        )
        if not rev_match:
            has_currency_context = any(cls.CURRENCY_INDICATORS.search(k) for k in flat_cols)
            if has_currency_context:
                rev_match = next(
                    (k for k, (tbl, prof) in flat_cols.items()
                     if k.replace("_", " ").strip() in ("total", "grand total", "net total", "order total")
                     and prof.role == ColumnRole.ADDITIVE_METRIC),
                    None,
                )

        _non_cogs_tokens = ("shipping", "freight", "delivery", "postage", "handling", "packaging", "ad_", "marketing", "cac")
        cogs_match = next(
            (
                k for k, (tbl, prof) in flat_cols.items()
                if prof.role == ColumnRole.ADDITIVE_METRIC
                and not any(bad in k for bad in _non_cogs_tokens)
                and (
                    "cogs" in k
                    or "cost_of_goods" in k
                    or "unit_cost" in k
                    or "product_cost" in k
                    or "manufacturing_cost" in k
                    or "landed_cost" in k
                    or "wholesale_cost" in k
                    or k.replace("_usd", "").replace("_local", "").strip() in ("cost", "total_cost", "direct_cost")
                )
            ),
            None,
        )
        ship_cost_match = next(
            (
                k for k, (tbl, prof) in flat_cols.items()
                if prof.role == ColumnRole.ADDITIVE_METRIC
                and any(tok in k for tok in ("shipping", "freight", "delivery_cost", "fulfillment_cost"))
            ),
            None,
        )
        cost_match = cogs_match or next(
            (k for k, (tbl, prof) in flat_cols.items()
             if ("cost" in k or "expense" in k or "cogs" in k) and prof.role == ColumnRole.ADDITIVE_METRIC),
            None,
        )

        if not has_physical_margin_pct and rev_match and cogs_match and rev_match != cogs_match:
            tbl_rev, prof_rev = flat_cols[rev_match]
            tbl_cost, prof_cost = flat_cols[cogs_match]
            if tbl_rev == tbl_cost:
                synthetics.append(
                    KPICandidate(
                        name="derived_gross_margin_pct",
                        display_name="Gross Margin % (Derived)",
                        table_name=tbl_rev,
                        role="EFFICIENCY",
                        metric_type="SYNTHETIC",
                        format_type="PERCENTAGE",
                        priority_score=0.88,
                        formula_expr=f"({prof_rev.name} - {prof_cost.name}) / {prof_rev.name}",
                        source_columns=[prof_rev.name, prof_cost.name],
                        source_tables=[tbl_rev, tbl_cost],
                    )
                )
        elif not has_physical_margin_pct and rev_match and ship_cost_match and not cogs_match:
            tbl_rev, prof_rev = flat_cols[rev_match]
            tbl_ship, prof_ship = flat_cols[ship_cost_match]
            if tbl_rev == tbl_ship:
                synthetics.append(
                    KPICandidate(
                        name="derived_shipping_pct_revenue",
                        display_name="Shipping % of Revenue",
                        table_name=tbl_rev,
                        role="EFFICIENCY",
                        metric_type="SYNTHETIC",
                        format_type="PERCENTAGE",
                        priority_score=0.84,
                        formula_expr=f"{prof_ship.name} / {prof_rev.name}",
                        source_columns=[prof_ship.name, prof_rev.name],
                        source_tables=[tbl_ship, tbl_rev],
                    )
                )

        # Pattern B: CAC = Spend / Conversions or Leads (aligned on shared date buckets if cross-table)
        spend_match = next(
            (k for k, (tbl, prof) in flat_cols.items()
             if ("spend" in k or "ad_spend" in k) and prof.role == ColumnRole.ADDITIVE_METRIC),
            None,
        )
        conv_match = next(
            (k for k, (tbl, prof) in flat_cols.items()
             if ("conversion" in k or "conversions" in k or "lead" in k or "signup" in k)
             and prof.role in (ColumnRole.ADDITIVE_METRIC, ColumnRole.INTENSIVE_METRIC)),
            None,
        )
        if not conv_match:
            conv_match = next(
                (k for k, (tbl, prof) in flat_cols.items()
                 if ("conversion" in k or "lead" in k or "deal" in k or "signup" in k)
                 and prof.is_identifier),
                None,
            )

        if spend_match and conv_match:
            tbl_spend, prof_spend = flat_cols[spend_match]
            tbl_conv, prof_conv = flat_cols[conv_match]
            synthetics.append(
                KPICandidate(
                    name="derived_cac",
                    display_name="Blended CAC (Derived)",
                    table_name=tbl_spend,
                    role="EFFICIENCY",
                    metric_type="SYNTHETIC",
                    format_type="CURRENCY",
                    priority_score=0.85,
                    formula_expr=f"{prof_spend.name} / {prof_conv.name}",
                    source_columns=[prof_spend.name, prof_conv.name],
                    source_tables=[tbl_spend, tbl_conv],
                    is_count_distinct_denom=prof_conv.is_identifier,
                )
            )

        # Pattern C: AOV = Revenue / Unique Orders or Invoices (uses nunique() if order/invoice column is an identifier)
        order_match = next(
            (k for k in flat_cols if any(tok in k for tok in ("order", "orders_count", "invoice", "transaction", "receipt", "ticket"))),
            None,
        )
        if rev_match and order_match and rev_match != order_match:
            tbl_rev, prof_rev = flat_cols[rev_match]
            tbl_ord, prof_ord = flat_cols[order_match]
            if tbl_rev == tbl_ord:
                is_id = prof_ord.is_identifier or prof_ord.role in (
                    ColumnRole.PRIMARY_KEY,
                    ColumnRole.FOREIGN_KEY,
                )
                is_invoice_style = "invoice" in order_match or "receipt" in order_match or "transaction" in order_match
                aov_label = "Avg Invoice Value (AOV)" if is_invoice_style else "Average Order Value (AOV)"
                synthetics.append(
                    KPICandidate(
                        name="derived_aov",
                        display_name=aov_label,
                        table_name=tbl_rev,
                        role="EFFICIENCY",
                        metric_type="SYNTHETIC",
                        format_type="CURRENCY",
                        priority_score=0.82,
                        formula_expr=(
                            f"SUM({prof_rev.name}) / COUNT_DISTINCT({prof_ord.name})"
                            if is_id
                            else f"SUM({prof_rev.name}) / SUM({prof_ord.name})"
                        ),
                        source_columns=[prof_rev.name, prof_ord.name],
                        source_tables=[tbl_rev, tbl_ord],
                        is_count_distinct_denom=is_id,
                    )
                )

                # Pattern D: Unique Transaction / Invoice / Order Count
                if is_id:
                    tx_label = "Unique Invoices" if "invoice" in order_match else "Unique Transactions" if "transaction" in order_match else "Total Orders"
                    synthetics.append(
                        KPICandidate(
                            name="derived_unique_transactions",
                            display_name=tx_label,
                            table_name=tbl_ord,
                            role="VOLUME",
                            metric_type="SYNTHETIC",
                            format_type="NUMBER",
                            priority_score=0.79,
                            formula_expr=f"COUNT_DISTINCT({prof_ord.name})",
                            source_columns=[prof_ord.name],
                            source_tables=[tbl_ord],
                            is_count_distinct_denom=True,
                        )
                    )

        # Pattern E: Avg Units / Basket = SUM(Quantity) / COUNT_DISTINCT(Invoice/Order ID)
        qty_match = next(
            (k for k, (_, prof) in flat_cols.items()
             if any(tok in k for tok in ("quantity", "units_sold", "units sold", "qty"))
             and prof.role == ColumnRole.ADDITIVE_METRIC),
            None,
        )
        if qty_match and order_match:
            tbl_qty, prof_qty = flat_cols[qty_match]
            tbl_ord, prof_ord = flat_cols[order_match]
            is_id = prof_ord.is_identifier or prof_ord.role in (ColumnRole.PRIMARY_KEY, ColumnRole.FOREIGN_KEY)
            if tbl_qty == tbl_ord and is_id:
                synthetics.append(
                    KPICandidate(
                        name="derived_avg_units_per_tx",
                        display_name="Avg Units / Basket",
                        table_name=tbl_qty,
                        role="EFFICIENCY",
                        metric_type="SYNTHETIC",
                        format_type="NUMBER",
                        priority_score=0.76,
                        formula_expr=f"SUM({prof_qty.name}) / COUNT_DISTINCT({prof_ord.name})",
                        source_columns=[prof_qty.name, prof_ord.name],
                        source_tables=[tbl_qty, tbl_ord],
                        is_count_distinct_denom=True,
                    )
                )

        # Pattern F: Operations / Logistics Efficiency (Cost / Distance and Cost / Shipment)
        if cost_match:
            tbl_cost, prof_cost = flat_cols[cost_match]
            dist_match = next(
                (k for k, (tbl, prof) in flat_cols.items()
                 if any(tok in k for tok in ("distance", "miles", "km"))
                 and prof.role == ColumnRole.ADDITIVE_METRIC
                 and tbl == tbl_cost),
                None,
            )
            if dist_match:
                _, prof_dist = flat_cols[dist_match]
                unit_lbl = "km" if "km" in dist_match else "mi" if "mile" in dist_match else "Distance"
                synthetics.append(
                    KPICandidate(
                        name="derived_cost_per_distance",
                        display_name=f"Cost / {unit_lbl}",
                        table_name=tbl_cost,
                        role="EFFICIENCY",
                        metric_type="SYNTHETIC",
                        format_type="CURRENCY",
                        priority_score=0.86,
                        formula_expr=f"SUM({prof_cost.name}) / SUM({prof_dist.name})",
                        source_columns=[prof_cost.name, prof_dist.name],
                        source_tables=[tbl_cost, tbl_cost],
                    )
                )

            ship_match = next(
                (k for k, (tbl, prof) in flat_cols.items()
                 if any(tok in k for tok in ("shipment", "delivery", "tracking", "dispatch"))
                 and prof.is_identifier
                 and tbl == tbl_cost),
                None,
            )
            if ship_match:
                _, prof_ship = flat_cols[ship_match]
                synthetics.append(
                    KPICandidate(
                        name="derived_cost_per_shipment",
                        display_name="Cost / Shipment",
                        table_name=tbl_cost,
                        role="EFFICIENCY",
                        metric_type="SYNTHETIC",
                        format_type="CURRENCY",
                        priority_score=0.83,
                        formula_expr=f"SUM({prof_cost.name}) / COUNT_DISTINCT({prof_ship.name})",
                        source_columns=[prof_cost.name, prof_ship.name],
                        source_tables=[tbl_cost, tbl_cost],
                        is_count_distinct_denom=True,
                    )
                )

        return synthetics

    @classmethod
    def _derive_entity_kpis(
        cls,
        table_profiles: Dict[str, Dict[str, ColumnProfile]],
    ) -> List[KPICandidate]:
        """
        Generates count, cardinality, and boolean-rate KPIs when a workbook contains only
        identifiers, timestamps, and categorical dimensions (e.g. CRM contacts, users, logs).
        """
        entity_kpis: List[KPICandidate] = []
        for idx_t, (tbl_name, cols) in enumerate(table_profiles.items()):
            pk_col = next((c for c, p in cols.items() if p.role == ColumnRole.PRIMARY_KEY), None)
            count_col = pk_col or next(iter(cols.keys()), None)
            if not count_col:
                continue

            clean_tbl = tbl_name.replace("_", " ").strip().title()
            plural_tbl = clean_tbl if clean_tbl.endswith("s") else f"{clean_tbl}s"
            entity_kpis.append(
                KPICandidate(
                    name=f"derived_total_{tbl_name}",
                    display_name=f"Total {plural_tbl}",
                    table_name=tbl_name,
                    role="NORTH_STAR" if idx_t == 0 else "VOLUME",
                    metric_type="SYNTHETIC",
                    format_type="NUMBER",
                    priority_score=0.95 - idx_t * 0.05,
                    formula_expr=f"COUNT_DISTINCT({count_col})" if pk_col else f"COUNT({count_col})",
                    source_columns=[count_col],
                    source_tables=[tbl_name],
                    is_count_distinct_denom=True,
                )
            )

            fk_cols = [c for c, p in cols.items() if p.role == ColumnRole.FOREIGN_KEY][:2]
            for fk_idx, fk_col in enumerate(fk_cols):
                base_lbl = re.sub(r"_id$", "", fk_col, flags=re.IGNORECASE).replace("_", " ").strip().title()
                plural_lbl = base_lbl if base_lbl.endswith("s") else f"{base_lbl}s"
                entity_kpis.append(
                    KPICandidate(
                        name=f"derived_unique_{fk_col}",
                        display_name=f"Unique {plural_lbl}",
                        table_name=tbl_name,
                        role="VOLUME",
                        metric_type="SYNTHETIC",
                        format_type="NUMBER",
                        priority_score=0.84 - fk_idx * 0.03,
                        formula_expr=f"COUNT_DISTINCT({fk_col})",
                        source_columns=[fk_col],
                        source_tables=[tbl_name],
                        is_count_distinct_denom=True,
                    )
                )

            # Boolean / binary string indicators like "is_primary" -> Rate %
            for col_name, prof in cols.items():
                if prof.role != ColumnRole.DIMENSION:
                    continue
                n_u = prof.summary_stats.get("n_unique", 0)
                low_c = col_name.lower()
                if n_u == 2 and (low_c.startswith("is_") or low_c.startswith("has_") or "primary" in low_c or "active" in low_c):
                    disp = re.sub(r"^(is|has)_", "", low_c).replace("_", " ").strip().title()
                    entity_kpis.append(
                        KPICandidate(
                            name=f"derived_rate_{col_name}",
                            display_name=f"{disp} Rate %",
                            table_name=tbl_name,
                            role="EFFICIENCY",
                            metric_type="SYNTHETIC",
                            format_type="PERCENTAGE",
                            priority_score=0.82,
                            formula_expr=f"RATE({col_name})",
                            source_columns=[col_name],
                            source_tables=[tbl_name],
                            is_count_distinct_denom=False,
                        )
                    )
                    break

            # Categorical breadth KPIs (e.g., Unique Lead Sources, Unique Departments)
            dim_candidates = [
                (c, p) for c, p in cols.items()
                if p.role == ColumnRole.DIMENSION
                and 2 <= p.summary_stats.get("n_unique", 0) <= 200
                and not any(pii in c.lower() for pii in ("first_name", "last_name", "email", "phone", "mobile"))
            ]
            dim_candidates.sort(key=lambda item: abs(item[1].summary_stats.get("n_unique", 0) - 10))
            for dim_idx, (d_col, _) in enumerate(dim_candidates[:2]):
                clean_dim = d_col.replace("_", " ").strip().title()
                plural_dim = clean_dim if clean_dim.endswith("s") else f"{clean_dim}s"
                entity_kpis.append(
                    KPICandidate(
                        name=f"derived_distinct_{d_col}",
                        display_name=f"Unique {plural_dim}",
                        table_name=tbl_name,
                        role="VOLUME",
                        metric_type="SYNTHETIC",
                        format_type="NUMBER",
                        priority_score=0.76 - dim_idx * 0.03,
                        formula_expr=f"COUNT_DISTINCT({d_col})",
                        source_columns=[d_col],
                        source_tables=[tbl_name],
                        is_count_distinct_denom=True,
                    )
                )

        return entity_kpis
