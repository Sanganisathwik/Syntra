"""
Recurring Scheduled Briefs & Anomaly Alerting for Verified (SYNTRA).

Supports Slack incoming webhooks and Email (Resend API / SMTP) with:
- Period-over-period "What Changed" KPI diffs against last snapshot
- Alert threshold breaches & anomaly count notices (with mute toggle)
- SSRF-safe source URL refresh & SchemaMemory contract re-application
"""

from __future__ import annotations

import base64
import html
import ipaddress
import os
import smtplib
import socket
import time
from email.message import EmailMessage
from typing import Any, Dict, List, Optional, Union
from urllib.parse import urlparse

import httpx

from core.chart_snapshot import render_headless_charts_from_specs
from core.orchestrator import AnalysisSession, Orchestrator
from core.report_generator import ReportGenerator
from core.schema_memory import SchemaMemory
from core.storage import PersistentStore
from core.visual_grammar import VisualGrammarEngine


_CADENCE_SECONDS = {
    "daily": 86400,
    "weekly": 7 * 86400,
    "monthly": 30 * 86400,
}


def validate_slack_webhook_url(url: str) -> str:
    """Rejects non-HTTPS URLs and internal/private IPs before dispatching Slack webhooks."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("Slack webhook URL must use HTTPS.")
    host = (parsed.hostname or "").lower()
    if host in ("localhost", "127.0.0.1", "0.0.0.0") or host.endswith((".local", ".internal")):
        raise ValueError("Slack webhook cannot target localhost or internal hosts.")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("Slack webhook IP is private or reserved.")
    except ValueError as exc:
        if "private" in str(exc).lower() or "reserved" in str(exc).lower():
            raise
    return url.strip()


class ScheduledBriefManager:
    """Coordinates recurring KPI brief generation, instant export emails, delta comparisons, and delivery."""

    def __init__(self, store: PersistentStore, schema_memory: Optional[SchemaMemory] = None):
        self.store = store
        self.schema_memory = schema_memory or SchemaMemory()

    @staticmethod
    def get_email_provider_status() -> Dict[str, Any]:
        resend_key = os.environ.get("RESEND_API_KEY", "").strip()
        smtp_host = os.environ.get("SMTP_HOST", "").strip()
        smtp_user = os.environ.get("SMTP_USER", "").strip()
        smtp_pass = os.environ.get("SMTP_PASS", "").strip()
        allow_unauth = os.environ.get("SMTP_ALLOW_UNAUTH", "").strip().lower() in ("1", "true")
        if resend_key:
            return {"configured": True, "provider": "resend", "sender": os.environ.get("SMTP_FROM", "Verified <briefs@verified.local>")}
        if smtp_host and ((smtp_user and smtp_pass) or allow_unauth):
            return {"configured": True, "provider": "smtp", "sender": os.environ.get("SMTP_FROM", smtp_user or "briefs@verified.local")}
        return {"configured": False, "provider": "dry_run", "sender": "Not configured (add RESEND_API_KEY or SMTP_* credentials to .env)"}

    @staticmethod
    def build_email_html(
        subject: str,
        report: Dict[str, Any],
        bullet_lines: List[str],
        alerts: Optional[List[str]] = None,
        custom_note: Optional[str] = None,
    ) -> str:
        esc = html.escape
        conf = report.get("confidence_pct", 0)
        status_label = "Autonomous Verified" if report.get("is_autonomous") else "Review Required"
        badge_bg = "#ECFDF5" if report.get("is_autonomous") else "#FEF3C7"
        badge_fg = "#065F46" if report.get("is_autonomous") else "#92400E"

        kpi_rows = "".join(
            f"<tr>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #E2E8F0;font-weight:600;color:#0F172A;'>{esc(str(k.get('name', '')))}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #E2E8F0;text-align:right;font-weight:700;color:#0F172A;'>{esc(str(k.get('value', '')))}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #E2E8F0;text-align:right;color:#0F766E;'>{esc(str(k.get('delta', '')))}</td>"
            f"</tr>"
            for k in (report.get("kpi_highlights") or [])[:5]
        )
        changes_html = "".join(f"<li style='margin-bottom:4px;'>{esc(c)}</li>" for c in bullet_lines[:6])
        alerts_html = (
            f"<div style='margin:12px 0;padding:10px 12px;border-radius:8px;background:#FEF3C7;color:#92400E;font-size:12px;'>"
            f"<strong>Alerts:</strong> {esc(' | '.join(alerts or []))}</div>"
            if alerts
            else ""
        )
        note_html = (
            f"<div style='margin:12px 0;padding:10px 12px;border-radius:8px;background:#F0FDFA;color:#115E59;font-size:13px;'>"
            f"<strong>Note:</strong> {esc(custom_note)}</div>"
            if custom_note
            else ""
        )

        return (
            "<!doctype html><html><body style='margin:0;padding:24px;background:#F8FAFC;font-family:-apple-system,Segoe UI,sans-serif;color:#1E293B;'>"
            "<div style='max-width:640px;margin:0 auto;background:#FFFFFF;border:1px solid #E2E8F0;border-radius:14px;padding:24px;'>"
            "<div style='display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #E2E8F0;padding-bottom:12px;'>"
            f"<div style='font-size:16px;font-weight:700;color:#0F172A;'>{esc(subject)}</div>"
            f"<span style='padding:4px 10px;border-radius:999px;background:{badge_bg};color:{badge_fg};font-size:11px;font-weight:700;'>{conf}% {esc(status_label)}</span>"
            "</div>"
            f"<p style='font-size:14px;line-height:1.55;margin:14px 0;'>{esc(str(report.get('executive_summary', '')))}</p>"
            f"{note_html}{alerts_html}"
            + (
                f"<table style='width:100%;border-collapse:collapse;margin:12px 0;font-size:13px;'>"
                f"<thead><tr style='background:#F8FAFC;color:#475569;font-size:11px;text-transform:uppercase;'>"
                f"<th style='padding:6px 8px;text-align:left;'>Metric</th>"
                f"<th style='padding:6px 8px;text-align:right;'>Value</th>"
                f"<th style='padding:6px 8px;text-align:right;'>Change</th></tr></thead>"
                f"<tbody>{kpi_rows}</tbody></table>"
                if kpi_rows
                else ""
            )
            + (f"<ul style='padding-left:18px;font-size:13px;color:#334155;'>{changes_html}</ul>" if changes_html else "")
            + "<p style='margin-top:18px;padding-top:12px;border-top:1px solid #E2E8F0;font-size:11px;color:#64748B;'>"
            "Sent automatically by Verified Autonomous AI Data Analyst (50/50 · 100% golden eval). Report attached."
            "</p></div></body></html>"
        )

    @staticmethod
    def _build_snapshot(session: AnalysisSession) -> Dict[str, Any]:
        hero_kpis = (session.report or {}).get("kpi_highlights") or []
        kpis_map: Dict[str, Dict[str, Any]] = {}
        for k in session.kpis[:8]:
            name = getattr(k, "display_name", None) or getattr(k, "name", "")
            kpis_map[name] = {
                "value": float(getattr(k, "current_value", 0.0) or 0.0),
                "formatted": str(getattr(k, "formatted_value", "")),
                "delta": str(getattr(k, "delta_display", "")),
            }
        # Fallback to report highlights if KPIs don't populate current_value directly
        if not kpis_map and hero_kpis:
            for item in hero_kpis[:8]:
                kpis_map[item.get("name", "KPI")] = {
                    "value": item.get("value"),
                    "formatted": str(item.get("value", "")),
                    "delta": str(item.get("delta", "")),
                }
        return {
            "timestamp": time.time(),
            "domain": session.domain,
            "confidence_pct": round(session.confidence_score * 100),
            "is_autonomous": bool(session.confidence_score >= 0.85 and not [c for c in session.review_cards if not c.resolved]),
            "total_rows": sum(len(df) for df in session.working_tables.values()),
            "anomaly_count": len(session.anomalies or []),
            "kpis": kpis_map,
        }

    @staticmethod
    def compute_what_changed(
        previous_snapshot: Optional[Dict[str, Any]],
        current_snapshot: Dict[str, Any],
        alert_threshold_pct: Optional[float],
        mute_alerts: bool,
    ) -> Dict[str, Any]:
        changes: List[str] = []
        alerts: List[str] = []
        prev_kpis = (previous_snapshot or {}).get("kpis") or {}
        curr_kpis = current_snapshot.get("kpis") or {}

        for name, curr in curr_kpis.items():
            curr_val = curr.get("value")
            prev = prev_kpis.get(name)
            if prev and isinstance(curr_val, (int, float)) and isinstance(prev.get("value"), (int, float)):
                prev_val = prev["value"]
                if prev_val != 0:
                    pct = ((curr_val - prev_val) / abs(prev_val)) * 100.0
                    direction = "+" if pct >= 0 else ""
                    changes.append(f"{name}: {curr.get('formatted')} ({direction}{pct:.1f}% vs prior run)")
                    if not mute_alerts and alert_threshold_pct is not None and abs(pct) >= alert_threshold_pct:
                        alerts.append(f"Threshold alert: {name} moved {direction}{pct:.1f}% (limit {alert_threshold_pct}%)")
                    continue
            changes.append(f"{name}: {curr.get('formatted')} ({curr.get('delta') or 'baseline'})")

        anom_count = int(current_snapshot.get("anomaly_count", 0))
        if not mute_alerts and anom_count > 0:
            alerts.append(f"Anomaly notice: {anom_count} MAD/Z-score spike(s)/drop(s) detected.")

        return {
            "changes": changes[:6],
            "alerts": alerts,
            "confidence_pct": current_snapshot.get("confidence_pct", 0),
        }

    async def _rehydrate_session(self, session_id: str) -> AnalysisSession:
        cached = self.store.load_workspace_session(session_id)
        if not cached:
            raise ValueError(f"Workspace '{session_id}' not found in persistent store.")
        meta = cached.get("metadata", {})
        session = AnalysisSession(
            raw_tables=cached["raw_tables"],
            working_tables=cached["working_tables"],
            profiles={},
            domain=cached.get("domain", "GENERAL_ANALYTICS"),
            domain_confidence=0.5,
            kpis=[],
            joins=[],
            confidence_score=0.5,
            review_cards=[],
            ingest_metadata=meta.get("ingest_metadata", {}),
            session_id=session_id,
            schema_memory=self.schema_memory,
            objective=meta.get("objective"),
            autonomy_mode=meta.get("autonomy_mode", "autonomous_supervised"),
            owner_user_id=cached.get("owner_user_id"),
        )
        session.resolved_reviews = dict(meta.get("resolved_reviews", {}))
        session.column_overrides = dict(meta.get("column_overrides", {}))
        session.custom_kpis = list(meta.get("custom_kpis", []))
        Orchestrator.recompute_session(session)
        return session

    async def _deliver_slack(self, webhook_url: str, title: str, diff: Dict[str, Any]) -> str:
        safe_url = validate_slack_webhook_url(webhook_url)
        lines = [f"*Verified {title}* (Integrity: {diff['confidence_pct']}%)"]
        if diff["alerts"]:
            lines.append("*Alerts:* " + " | ".join(diff["alerts"]))
        for line in diff["changes"]:
            lines.append(f"• {line}")
        payload = {"text": "\n".join(lines)}

        if os.environ.get("SYNTRA_DISABLE_OUTBOUND_WEBHOOKS", "").lower() in ("1", "true"):
            return "dry_run_recorded"

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(safe_url, json=payload)
            if resp.status_code >= 400:
                raise RuntimeError(f"Slack webhook returned HTTP {resp.status_code}")
        return "delivered"

    async def _deliver_email(
        self,
        recipient: Union[str, List[str]],
        subject: str,
        body_text: str,
        body_html: Optional[str] = None,
        attachments: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        recipients = [recipient] if isinstance(recipient, str) else [r.strip() for r in recipient if r and "@" in r]
        if not recipients:
            raise ValueError("At least one valid recipient email address is required.")

        resend_key = os.environ.get("RESEND_API_KEY", "").strip()
        if resend_key:
            from_addr = os.environ.get("SMTP_FROM", "Verified Analyst <briefs@verified.local>")
            payload: Dict[str, Any] = {
                "from": from_addr,
                "to": recipients,
                "subject": subject,
                "text": body_text,
            }
            if body_html:
                payload["html"] = body_html
            if attachments:
                payload["attachments"] = [
                    {
                        "filename": att["filename"],
                        "content": base64.b64encode(att["content"]).decode("ascii"),
                    }
                    for att in attachments
                ]
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    "https://api.resend.com/emails",
                    headers={"Authorization": f"Bearer {resend_key}"},
                    json=payload,
                )
                if resp.status_code >= 400:
                    raise RuntimeError(f"Resend delivery failed ({resp.status_code}): {resp.text[:200]}")
                msg_id = None
                try:
                    msg_id = resp.json().get("id")
                except Exception:
                    pass
            return {"status": "delivered_resend", "provider": "resend", "provider_message_id": msg_id}

        smtp_host = os.environ.get("SMTP_HOST", "").strip()
        smtp_user = os.environ.get("SMTP_USER", "").strip()
        smtp_pass = os.environ.get("SMTP_PASS", "").strip()
        allow_unauth = os.environ.get("SMTP_ALLOW_UNAUTH", "").strip().lower() in ("1", "true")
        if smtp_host and ((smtp_user and smtp_pass) or allow_unauth):
            smtp_port = int(os.environ.get("SMTP_PORT", "587"))
            from_addr = os.environ.get("SMTP_FROM", smtp_user or "briefs@verified.local")
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = from_addr
            msg["To"] = ", ".join(recipients)
            msg.set_content(body_text)
            if body_html:
                msg.add_alternative(body_html, subtype="html")
            for att in attachments or []:
                maintype, subtype = att.get("mime_type", "application/octet-stream").split("/", 1)
                msg.add_attachment(
                    att["content"],
                    maintype=maintype,
                    subtype=subtype,
                    filename=att["filename"],
                )
            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                server.starttls()
                if smtp_user and smtp_pass:
                    server.login(smtp_user, smtp_pass)
                server.send_message(msg)
            return {"status": "delivered_smtp", "provider": "smtp", "provider_message_id": msg.get("Message-ID")}

        return {"status": "dry_run_recorded", "provider": "dry_run", "provider_message_id": None}

    async def send_report_email(
        self,
        session: AnalysisSession,
        recipients: List[str],
        attachment_format: str = "pdf",
        report_override: Optional[Dict[str, Any]] = None,
        pdf_bytes: Optional[bytes] = None,
        custom_title: Optional[str] = None,
        custom_note: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Builds PDF (and optional Excel) report attachments, emails recipients, and records delivery logs."""
        clean_recipients = [r.strip() for r in recipients if r and "@" in r]
        if not clean_recipients:
            raise ValueError("Please provide at least one valid recipient email address.")

        if not session.report and report_override is None:
            Orchestrator.populate_syntra_deliverables(session)
        report = dict(report_override or session.report or {})

        if pdf_bytes is None:
            spec = VisualGrammarEngine.build_dashboard_spec(session)
            fallback_charts = render_headless_charts_from_specs(spec.charts, limit=4)
            pdf_bytes = ReportGenerator.to_pdf_bytes(
                report=report,
                chart_images=fallback_charts,
                custom_title=custom_title,
                custom_note=custom_note,
            )

        sid_short = session.session_id[:8]
        attachments: List[Dict[str, Any]] = [
            {
                "filename": f"verified-report-{sid_short}.pdf",
                "mime_type": "application/pdf",
                "content": pdf_bytes,
            }
        ]
        fmt = attachment_format if attachment_format in ("pdf", "pdf+xlsx") else "pdf"
        if fmt == "pdf+xlsx":
            xlsx_bytes = ReportGenerator.to_excel_bytes(
                working_tables=session.working_tables,
                report=report,
                eda_summary=session.eda_summary,
                ledger_entries=session.execution_ledger.to_list(),
            )
            attachments.append(
                {
                    "filename": f"verified-workbook-{sid_short}.xlsx",
                    "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    "content": xlsx_bytes,
                }
            )

        title_part = custom_title or report.get("title") or session.domain.replace("_", " ").title()
        subject = f"Verified Report — {title_part}"
        bullets = [
            f"{k.get('name')}: {k.get('value')} ({k.get('delta')})"
            for k in (report.get("kpi_highlights") or [])[:4]
        ]
        body_text = "\n".join(
            [
                subject,
                f"Integrity: {report.get('confidence_pct', 0)}% | Scope: {ReportGenerator._format_scope_line(report)}",
                "",
                str(report.get("executive_summary") or ""),
                *(["", f"Note: {custom_note}"] if custom_note else []),
                "",
                *[f"- {b}" for b in bullets],
            ]
        )
        body_html = self.build_email_html(subject, report, bullets, custom_note=custom_note)

        error_detail: Optional[str] = None
        try:
            delivery_res = await self._deliver_email(
                recipient=clean_recipients,
                subject=subject,
                body_text=body_text,
                body_html=body_html,
                attachments=attachments,
            )
            status = delivery_res["status"]
            msg_id = delivery_res.get("provider_message_id")
            provider = delivery_res.get("provider", "dry_run")
        except Exception as exc:
            status = "failed"
            msg_id = None
            provider = self.get_email_provider_status()["provider"]
            error_detail = str(exc)

        logs: List[Dict[str, Any]] = []
        for rcpt in clean_recipients:
            logs.append(
                self.store.record_delivery_log(
                    session_id=session.session_id,
                    channel="email",
                    recipient=rcpt,
                    attachment_formats=fmt,
                    status=status,
                    provider_message_id=msg_id,
                    error_detail=error_detail,
                    preview_subject=subject,
                )
            )

        if error_detail:
            raise RuntimeError(error_detail)

        return {
            "session_id": session.session_id,
            "status": status,
            "provider": provider,
            "recipients": clean_recipients,
            "attachment_format": fmt,
            "attachment_count": len(attachments),
            "subject": subject,
            "deliveries": logs,
        }

    async def run_schedule(
        self,
        schedule_id: str,
        session_override: Optional[AnalysisSession] = None,
    ) -> Dict[str, Any]:
        sched = self.store.get_schedule(schedule_id)
        if not sched:
            raise ValueError(f"Schedule '{schedule_id}' not found.")

        session = session_override or await self._rehydrate_session(sched["session_id"])
        source_refresh_warning: Optional[str] = None
        if sched.get("source_url"):
            try:
                from ingestion.source_resolver import SourceResolver
                tabs, _meta = await SourceResolver.resolve_url(sched["source_url"])
                if tabs:
                    from core.spatial_extractor import SpatialExtractor
                    refreshed: Dict[str, Any] = {}
                    for tab_name, grid in tabs.items():
                        for island in SpatialExtractor.parse_raw_sheet_grid(grid, tab_name=tab_name):
                            refreshed[island.name] = island.df
                    if refreshed:
                        session.working_tables = refreshed
                        Orchestrator.recompute_session(session)
                        Orchestrator.apply_learned_contracts(session, auto_apply=True)
            except Exception as exc:
                source_refresh_warning = f"Source refresh skipped: {exc}"

        if not session.report:
            Orchestrator.populate_syntra_deliverables(session)
        curr_snap = self._build_snapshot(session)
        diff = self.compute_what_changed(
            previous_snapshot=sched.get("last_snapshot"),
            current_snapshot=curr_snap,
            alert_threshold_pct=sched.get("alert_threshold_pct"),
            mute_alerts=bool(sched.get("mute_alerts")),
        )

        subject = f"Verified {sched['cadence'].title()} Brief — {session.domain.replace('_', ' ').title()}"
        body_lines = [
            f"Verified Autonomous Data Analyst ({sched['cadence']} brief)",
            f"Integrity Confidence: {diff['confidence_pct']}% | Rows: {curr_snap['total_rows']:,}",
            "",
            "What Changed:",
            *[f"- {c}" for c in diff["changes"]],
        ]
        if diff["alerts"]:
            body_lines.extend(["", "Alerts:", *[f"! {a}" for a in diff["alerts"]]])
        if source_refresh_warning:
            body_lines.extend(["", source_refresh_warning])
        body_text = "\n".join(body_lines)

        channel = sched["delivery_channel"]
        if channel == "slack":
            if not sched.get("slack_webhook_url"):
                raise ValueError("Slack delivery selected without a webhook URL.")
            delivery_status = await self._deliver_slack(sched["slack_webhook_url"], subject, diff)
        else:
            if not sched.get("recipient_email"):
                raise ValueError("Email delivery selected without a recipient email.")
            spec = VisualGrammarEngine.build_dashboard_spec(session)
            headless_charts = render_headless_charts_from_specs(spec.charts, limit=4)
            pdf_bytes = ReportGenerator.to_pdf_bytes(
                report=session.report or {},
                chart_images=headless_charts,
            )
            body_html = self.build_email_html(
                subject=subject,
                report=session.report or {"executive_summary": body_text, "confidence_pct": diff["confidence_pct"]},
                bullet_lines=diff["changes"],
                alerts=diff["alerts"],
            )
            res = await self._deliver_email(
                recipient=sched["recipient_email"],
                subject=subject,
                body_text=body_text,
                body_html=body_html,
                attachments=[
                    {
                        "filename": f"verified-brief-{session.session_id[:8]}.pdf",
                        "mime_type": "application/pdf",
                        "content": pdf_bytes,
                    }
                ],
            )
            delivery_status = res["status"]
            self.store.record_delivery_log(
                session_id=session.session_id,
                channel="email_schedule",
                recipient=sched["recipient_email"],
                attachment_formats="pdf",
                status=delivery_status,
                provider_message_id=res.get("provider_message_id"),
                preview_subject=subject,
            )

        self.store.update_schedule_run(schedule_id, curr_snap)
        return {
            "schedule_id": schedule_id,
            "channel": channel,
            "delivery_status": delivery_status,
            "subject": subject,
            "diff": diff,
            "preview_text": body_text,
            "source_refresh_warning": source_refresh_warning,
        }

    async def dispatch_due_schedules(self) -> int:
        now = time.time()
        ran = 0
        for sched in self.store.list_all_schedules():
            interval = _CADENCE_SECONDS.get(sched.get("cadence", "weekly"), 7 * 86400)
            last_run = sched.get("last_run_at") or 0
            if last_run == 0 or (now - last_run) >= interval:
                try:
                    await self.run_schedule(sched["id"])
                    ran += 1
                except Exception:
                    pass
        return ran
