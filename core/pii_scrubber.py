"""
SYNTRA PII Auto-Masking Guardrail.

Detects sensitive Personal Identifiable Information (PII) columns and sample values
so raw emails, phone numbers, street addresses, SSNs, or personal names are redacted
before metadata or distinct values reach external LLM providers (Gemini / OpenAI).
"""

import copy
import re
from typing import Any, Dict, List, Optional, Set

REDACTED_PLACEHOLDER = "[REDACTED_PII]"

_EXACT_OR_TOKEN_PII_RE = re.compile(
    r"(?:^|[_\s-])("
    r"email|e_mail|email_address|"
    r"phone|phone_number|mobile|mobile_number|telephone|cell_phone|tel|"
    r"ssn|social_security|social_security_number|sin|tin|passport|national_id|tax_id|"
    r"address|street_address|home_address|mailing_address|billing_address|shipping_address|address_line|"
    r"first_name|last_name|middle_name|full_name|surname|given_name|family_name|"
    r"customer_name|contact_name|client_name|employee_name|user_name|patient_name|person_name|"
    r"dob|date_of_birth|birth_date|"
    r"credit_card|card_number|cvv|iban|bank_account|routing_number"
    r")(?:$|[_\s-])",
    re.IGNORECASE,
)

_EMAIL_VALUE_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_EMAIL_INLINE_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
_SSN_VALUE_RE = re.compile(r"^\d{3}-\d{2}-\d{4}$")
_SSN_INLINE_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")


def is_pii_column(column_name: str) -> bool:
    """Returns True when a column name clearly represents personal/contact PII."""
    normalized = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(column_name or "")).strip().lower()
    normalized = normalized.replace("-", "_").replace(" ", "_")
    return bool(_EXACT_OR_TOKEN_PII_RE.search(normalized))


def looks_like_pii_values(values: List[Any]) -> bool:
    """Detects obvious email or SSN patterns in sampled strings when column names are generic."""
    sample = [str(v).strip() for v in (values or [])[:10] if v is not None and str(v).strip()]
    if not sample:
        return False
    hits = sum(
        1
        for val in sample
        if _EMAIL_VALUE_RE.match(val) or _SSN_VALUE_RE.match(val)
    )
    return hits >= max(1, len(sample) // 2)


def is_sensitive_column(column_name: str, sample_values: Optional[List[Any]] = None) -> bool:
    """Combines column-name detection and sampled-value detection for PII."""
    if is_pii_column(column_name):
        return True
    if sample_values and looks_like_pii_values(sample_values):
        return True
    return False


def scrub_inline_pii_text(text: str, extra_literals: Optional[Set[str]] = None) -> str:
    """Replaces inline email/SSN patterns and collected PII segment literals in prose strings."""
    if not text:
        return text
    out = _EMAIL_INLINE_RE.sub(REDACTED_PLACEHOLDER, text)
    out = _SSN_INLINE_RE.sub(REDACTED_PLACEHOLDER, out)
    for lit in extra_literals or ():
        if lit and len(lit) >= 3 and lit in out:
            out = out.replace(lit, REDACTED_PLACEHOLDER)
    return out


def _scrub_recursive(node: Any, extra_literals: Optional[Set[str]] = None) -> Any:
    if isinstance(node, str):
        return scrub_inline_pii_text(node, extra_literals)
    if isinstance(node, list):
        return [_scrub_recursive(x, extra_literals) for x in node]
    if isinstance(node, dict):
        return {k: _scrub_recursive(v, extra_literals) for k, v in node.items()}
    return node


def redact_column_profile_dict(
    col_dict: Dict[str, Any],
    collected_literals: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """Returns a deep-copied column profile dict with PII sample/top/extremum values redacted."""
    out = copy.deepcopy(col_dict)
    col_name = str(out.get("name", ""))
    samples = out.get("sample_values") or []
    stats = out.get("summary_stats") or {}
    top_vals = list((stats.get("top_values") or {}).keys()) if isinstance(stats.get("top_values"), dict) else []

    if is_sensitive_column(col_name, samples or top_vals):
        if collected_literals is not None:
            for v in list(samples) + list(top_vals):
                sv = str(v).strip()
                if sv and sv != REDACTED_PLACEHOLDER:
                    collected_literals.add(sv)
        if "sample_values" in out and out["sample_values"]:
            out["sample_values"] = [REDACTED_PLACEHOLDER]
        if isinstance(stats, dict):
            if "top_values" in stats and isinstance(stats["top_values"], dict):
                stats["top_values"] = {REDACTED_PLACEHOLDER: sum(stats["top_values"].values())}
            for key in ("min", "max", "mode", "median"):
                if key in stats and stats[key] is not None:
                    stats[key] = REDACTED_PLACEHOLDER
        out["pii_redacted"] = True
    return out


def redact_schema_context(schema_ctx: Dict[str, Any]) -> Dict[str, Any]:
    """
    Deep-copies a schema/intelligence payload and scrubs sample/top values, segment extremes,
    and inline PII literals before sending JSON to an external LLM. Preserves column names
    and roles so SQL generation still works while blocking personal values from leaving.
    """
    cleaned = copy.deepcopy(schema_ctx)
    pii_col_names: Set[str] = set()
    collected_literals: Set[str] = set()

    tables = cleaned.get("tables")
    if isinstance(tables, dict):
        for tbl_name, tbl_info in tables.items():
            if not isinstance(tbl_info, dict):
                continue
            cols = tbl_info.get("columns")
            if isinstance(cols, list):
                new_cols = []
                for c in cols:
                    if isinstance(c, dict):
                        redacted_col = redact_column_profile_dict(c, collected_literals=collected_literals)
                        if redacted_col.get("pii_redacted"):
                            pii_col_names.add(str(redacted_col.get("name", "")))
                        new_cols.append(redacted_col)
                    else:
                        new_cols.append(c)
                tbl_info["columns"] = new_cols

    # Scrub PII segment extremes (and harvest their literal values so prose findings are scrubbed too)
    seg_ext = cleaned.get("segment_extremes")
    if isinstance(seg_ext, dict):
        by_dim = seg_ext.get("by_dimension")
        if isinstance(by_dim, list):
            for entry in by_dim:
                if not isinstance(entry, dict):
                    continue
                dim = str(entry.get("dimension", ""))
                if dim in pii_col_names or is_pii_column(dim):
                    for key in ("strongest", "weakest"):
                        seg = entry.get(key)
                        if isinstance(seg, dict) and seg.get("segment") is not None:
                            collected_literals.add(str(seg["segment"]))
                            seg["segment"] = REDACTED_PLACEHOLDER
        highest = seg_ext.get("highest_sold_item")
        if isinstance(highest, dict):
            h_dim = str(highest.get("dimension", ""))
            if h_dim in pii_col_names or is_pii_column(h_dim):
                if highest.get("item") is not None:
                    collected_literals.add(str(highest["item"]))
                    highest["item"] = REDACTED_PLACEHOLDER

    # Scrub PII-named keys in report_context.active_filters if present
    report_ctx = cleaned.get("report_context")
    if isinstance(report_ctx, dict):
        filters = report_ctx.get("active_filters")
        if isinstance(filters, dict):
            report_ctx["active_filters"] = {
                k: ([REDACTED_PLACEHOLDER] if (k in pii_col_names or is_pii_column(k)) else v)
                for k, v in filters.items()
            }

    # Scrub Kitagawa dimension breakdown if its dimension itself is PII
    kita = cleaned.get("kitagawa_drivers")
    if isinstance(kita, dict):
        k_dim = str(kita.get("dimension", ""))
        if k_dim in pii_col_names or is_pii_column(k_dim):
            for d in kita.get("dimensions", []) or []:
                if isinstance(d, dict) and d.get("segment") is not None:
                    collected_literals.add(str(d["segment"]))
                    d["segment"] = REDACTED_PLACEHOLDER

    # Recursively scrub inline emails/SSNs/collected literals across narrative sections
    for section in (
        "findings",
        "eda_observations",
        "hypothesis_tests",
        "recommendations",
        "executive_summary",
        "unresolved_hitl",
    ):
        if section in cleaned and cleaned[section] is not None:
            cleaned[section] = _scrub_recursive(cleaned[section], collected_literals)

    return cleaned
