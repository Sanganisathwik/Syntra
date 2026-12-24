"""
Schema & Semantic-Model Contract Exporters for Verified (SYNTRA).

Exports grounded column contracts, data-quality tests, joins, and KPI formulas
as standard dbt v2 `schema.yml` or MetricFlow-style Semantic Model YAML.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

import yaml

from core.orchestrator import AnalysisSession


def _safe_identifier(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "_", str(name or "model").strip()).lower()
    return re.sub(r"_+", "_", cleaned).strip("_") or "model"


class ContractExporter:
    """Serializes verified schema profiles and KPI definitions to dbt or semantic-model YAML."""

    @staticmethod
    def to_dbt_schema_yaml(session: AnalysisSession) -> str:
        """Generates a dbt `version: 2` `schema.yml` covering models, column tests, and meta."""
        models: List[Dict[str, Any]] = []
        grains = {
            g.get("table_name"): g.get("grain_description", "")
            for g in (session.eda_summary or {}).get("table_grains", [])
        }
        joins_by_tbl: Dict[str, List[Dict[str, Any]]] = {}
        for j in session.joins or []:
            if j.is_safe:
                joins_by_tbl.setdefault(j.from_table, []).append(
                    {
                        "to_table": _safe_identifier(j.to_table),
                        "from_column": j.from_col,
                        "to_column": j.to_col,
                        "cardinality": j.cardinality,
                        "match_rate": round(float(j.match_rate), 4),
                    }
                )

        for tbl_name, col_profiles in (session.profiles or {}).items():
            cols_out: List[Dict[str, Any]] = []
            for col_name, prof in col_profiles.items():
                role_val = prof.role.value if hasattr(prof.role, "value") else str(prof.role)
                tests: List[Any] = []
                if prof.null_ratio == 0.0:
                    tests.append("not_null")
                if role_val == "PRIMARY_KEY" and prof.uniqueness_ratio >= 0.99:
                    tests.append("unique")

                col_entry: Dict[str, Any] = {
                    "name": col_name,
                    "description": f"Verified {role_val} column ({prof.dtype})",
                    "meta": {
                        "verified_role": role_val,
                        "dtype": prof.dtype,
                        "allowed_aggregations": list(prof.allowed_aggregations),
                        "confidence": round(float(getattr(prof, "confidence", 0.95)), 3),
                    },
                }
                if tests:
                    col_entry["data_tests"] = tests
                cols_out.append(col_entry)

            model_entry: Dict[str, Any] = {
                "name": _safe_identifier(tbl_name),
                "description": grains.get(tbl_name) or f"Verified dataset table '{tbl_name}' ({session.domain})",
                "meta": {
                    "source_table_name": tbl_name,
                    "domain": session.domain,
                    "confidence_pct": round(session.confidence_score * 100),
                    "safe_joins": joins_by_tbl.get(tbl_name, []),
                },
                "columns": cols_out,
            }
            models.append(model_entry)

        payload = {
            "version": 2,
            "models": models,
        }
        return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)

    @staticmethod
    def to_semantic_model_yaml(session: AnalysisSession) -> str:
        """Generates a MetricFlow-style Semantic Model + Verified Metrics YAML contract."""
        semantic_models: List[Dict[str, Any]] = []
        for tbl_name, col_profiles in (session.profiles or {}).items():
            entities: List[Dict[str, Any]] = []
            dimensions: List[Dict[str, Any]] = []
            measures: List[Dict[str, Any]] = []

            for col_name, prof in col_profiles.items():
                role_val = prof.role.value if hasattr(prof.role, "value") else str(prof.role)
                if role_val in ("PRIMARY_KEY", "FOREIGN_KEY"):
                    entities.append(
                        {
                            "name": _safe_identifier(col_name),
                            "type": "primary" if role_val == "PRIMARY_KEY" else "foreign",
                            "expr": col_name,
                        }
                    )
                elif role_val in ("TIME_DIMENSION", "DIMENSION"):
                    dimensions.append(
                        {
                            "name": _safe_identifier(col_name),
                            "type": "time" if role_val == "TIME_DIMENSION" else "categorical",
                            "expr": col_name,
                        }
                    )
                elif role_val in ("ADDITIVE_METRIC", "INTENSIVE_METRIC", "SEMI_ADDITIVE_METRIC"):
                    agg = (prof.allowed_aggregations[0] if prof.allowed_aggregations else "sum").lower()
                    measures.append(
                        {
                            "name": _safe_identifier(col_name),
                            "agg": "average" if agg == "mean" else agg,
                            "expr": col_name,
                            "create_metric": True,
                        }
                    )

            semantic_models.append(
                {
                    "name": _safe_identifier(tbl_name),
                    "description": f"Verified semantic model for '{tbl_name}'",
                    "model": f"ref('{_safe_identifier(tbl_name)}')",
                    "entities": entities,
                    "dimensions": dimensions,
                    "measures": measures,
                }
            )

        metrics: List[Dict[str, Any]] = []
        for kpi in session.kpis or []:
            formula_expr = getattr(kpi, "formula_expr", None)
            src_cols = getattr(kpi, "source_columns", None) or [kpi.name]
            metrics.append(
                {
                    "name": _safe_identifier(kpi.name),
                    "label": getattr(kpi, "display_name", kpi.name),
                    "description": f"Verified {getattr(kpi, 'role', 'METRIC')} KPI on {kpi.table_name}",
                    "type": "derived" if formula_expr else "simple",
                    "type_params": {
                        "expr": formula_expr or src_cols[0],
                    },
                    "meta": {
                        "table_name": kpi.table_name,
                        "default_aggregation": getattr(kpi, "contract_badge", "SUM"),
                        "metric_type": getattr(kpi, "metric_type", "ADDITIVE"),
                        "format_type": kpi.format_type,
                    },
                }
            )

        payload = {
            "verified_semantic_version": "1.0",
            "domain": session.domain,
            "semantic_models": semantic_models,
            "metrics": metrics,
        }
        return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
