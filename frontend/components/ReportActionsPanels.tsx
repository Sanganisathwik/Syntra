"use client";

import React, { useEffect, useState } from "react";
import {
  CalendarClock,
  CheckCircle2,
  Copy,
  EyeOff,
  Link2,
  Mail,
  Play,
  Send,
  Share2,
  Trash2,
} from "lucide-react";
import { captureDashboardCharts } from "@/components/EChartsCanvas";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

interface ShareRow {
  token_hash: string;
  token?: string;
  allow_raw_rows: boolean;
  expires_at?: number | null;
  revoked_at?: number | null;
  created_at: number;
}

interface ScheduleRow {
  id: string;
  cadence: string;
  delivery_channel: string;
  recipient_email?: string | null;
  slack_webhook_url?: string | null;
  source_url?: string | null;
  alert_threshold_pct?: number | null;
  mute_alerts: boolean;
  last_run_at?: number | null;
}

interface DeliveryRow {
  id: string;
  channel: string;
  recipient: string;
  attachment_formats: string;
  status: string;
  preview_subject?: string | null;
  error_detail?: string | null;
  created_at: number;
}

interface EmailProviderStatus {
  configured: boolean;
  provider: string;
  sender?: string;
}

export function ReportActionsPanels({
  sessionId,
  activeFilters,
  dateRange,
  reportTitle,
  openPanel,
}: {
  sessionId: string;
  activeFilters?: Record<string, string[]>;
  dateRange?: { start_date?: string; end_date?: string };
  reportTitle?: string;
  openPanel: "share" | "schedule" | "email" | null;
}) {
  const [shares, setShares] = useState<ShareRow[]>([]);
  const [latestCreatedUrl, setLatestCreatedUrl] = useState<string | null>(null);
  const [allowRawRows, setAllowRawRows] = useState(false);
  const [expiresHours, setExpiresHours] = useState<number>(168);

  const [schedules, setSchedules] = useState<ScheduleRow[]>([]);
  const [cadence, setCadence] = useState<"daily" | "weekly" | "monthly">("weekly");
  const [channel, setChannel] = useState<"email" | "slack">("email");
  const [recipientEmail, setRecipientEmail] = useState("");
  const [slackWebhook, setSlackWebhook] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [thresholdPct, setThresholdPct] = useState("10");
  const [runPreview, setRunPreview] = useState<string | null>(null);

  // Instant Email & Auto-Send Automation state
  const [emailRecipientsText, setEmailRecipientsText] = useState("");
  const [attachmentFmt, setAttachmentFmt] = useState<"pdf" | "pdf+xlsx">("pdf");
  const [triggerOnExport, setTriggerOnExport] = useState(false);
  const [customNote, setCustomNote] = useState("");
  const [providerStatus, setProviderStatus] = useState<EmailProviderStatus | null>(null);
  const [deliveries, setDeliveries] = useState<DeliveryRow[]>([]);

  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!sessionId || !openPanel) return;
    if (openPanel === "share") {
      fetch(`${API_BASE}/api/v1/session/${sessionId}/shares`, { credentials: "include" })
        .then((r) => (r.ok ? r.json() : { shares: [] }))
        .then((d) => setShares(d.shares || []))
        .catch(() => {});
    } else if (openPanel === "schedule") {
      fetch(`${API_BASE}/api/v1/session/${sessionId}/schedules`, { credentials: "include" })
        .then((r) => (r.ok ? r.json() : { schedules: [] }))
        .then((d) => setSchedules(d.schedules || []))
        .catch(() => {});
    } else if (openPanel === "email") {
      fetch(`${API_BASE}/api/v1/session/${sessionId}/email-automation`, { credentials: "include" })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (d?.rule) {
            setEmailRecipientsText((d.rule.recipients || []).join(", "));
            setAttachmentFmt(d.rule.attachment_format === "pdf+xlsx" ? "pdf+xlsx" : "pdf");
            setTriggerOnExport(Boolean(d.rule.trigger_on_export));
          }
          if (d?.email_provider) setProviderStatus(d.email_provider);
        })
        .catch(() => {});

      fetch(`${API_BASE}/api/v1/session/${sessionId}/deliveries`, { credentials: "include" })
        .then((r) => (r.ok ? r.json() : { deliveries: [] }))
        .then((d) => setDeliveries(d.deliveries || []))
        .catch(() => {});
    }
  }, [sessionId, openPanel]);

  if (!openPanel) return null;

  const parseRecipients = (raw: string) =>
    raw
      .split(/[,;\s]+/)
      .map((s) => s.trim())
      .filter((s) => s.includes("@"));

  const createShare = async () => {
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE}/api/v1/session/${sessionId}/share`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          filters: activeFilters || {},
          start_date: dateRange?.start_date,
          end_date: dateRange?.end_date,
          allow_raw_rows: allowRawRows,
          expires_hours: expiresHours > 0 ? expiresHours : null,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Failed to create share link");
      }
      const created = await res.json();
      const origin = typeof window !== "undefined" ? window.location.origin : "";
      const fullUrl = `${origin}/share/${created.token}`;
      setLatestCreatedUrl(fullUrl);
      setShares((prev) => [created, ...prev]);
      setStatusMsg("Read-only share link created.");
    } catch (err: unknown) {
      setStatusMsg(err instanceof Error ? err.message : "Share creation failed");
    } finally {
      setBusy(false);
    }
  };

  const revokeShare = async (tokenHash: string) => {
    setBusy(true);
    try {
      const res = await fetch(`${API_BASE}/api/v1/share/${encodeURIComponent(tokenHash)}`, {
        method: "DELETE",
        credentials: "include",
      });
      if (res.ok) {
        setShares((prev) =>
          prev.map((s) => (s.token_hash === tokenHash ? { ...s, revoked_at: Date.now() / 1000 } : s))
        );
        setStatusMsg("Share link revoked.");
      }
    } finally {
      setBusy(false);
    }
  };

  const saveEmailAutomation = async () => {
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE}/api/v1/session/${sessionId}/email-automation`, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          recipients: parseRecipients(emailRecipientsText),
          attachment_format: attachmentFmt,
          trigger_on_export: triggerOnExport,
          enabled: true,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to save rule");
      setStatusMsg(
        triggerOnExport
          ? `Saved! Exporting a PDF will now automatically email ${data.rule.recipients.length} recipient(s).`
          : "Saved email automation defaults."
      );
    } catch (err: unknown) {
      setStatusMsg(err instanceof Error ? err.message : "Failed to save email rule");
    } finally {
      setBusy(false);
    }
  };

  const sendReportEmailNow = async (e: React.FormEvent) => {
    e.preventDefault();
    const recipients = parseRecipients(emailRecipientsText);
    if (recipients.length === 0) {
      setStatusMsg("Enter at least one valid email address.");
      return;
    }
    setBusy(true);
    setStatusMsg(null);
    try {
      const chartImages = captureDashboardCharts();
      const res = await fetch(`${API_BASE}/api/v1/session/${sessionId}/report/email`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          recipients,
          attachment_format: attachmentFmt,
          filters: activeFilters || {},
          start_date: dateRange?.start_date,
          end_date: dateRange?.end_date,
          custom_title: reportTitle,
          custom_note: customNote.trim() || undefined,
          chart_images: chartImages,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Email dispatch failed");
      if (data.deliveries) {
        setDeliveries((prev) => [...data.deliveries, ...prev].slice(0, 25));
      }
      setStatusMsg(
        data.status === "dry_run_recorded"
          ? `Dry-run recorded (${attachmentFmt.toUpperCase()} attached) for ${recipients.join(", ")} — add SMTP or RESEND_API_KEY in .env to send live emails.`
          : `Report (${attachmentFmt.toUpperCase()}) sent via ${data.provider} to ${recipients.join(", ")}.`
      );
    } catch (err: unknown) {
      setStatusMsg(err instanceof Error ? err.message : "Email dispatch failed");
    } finally {
      setBusy(false);
    }
  };

  const createSchedule = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setStatusMsg(null);
    setRunPreview(null);
    try {
      const res = await fetch(`${API_BASE}/api/v1/session/${sessionId}/schedules`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          cadence,
          delivery_channel: channel,
          recipient_email: channel === "email" ? recipientEmail : undefined,
          slack_webhook_url: channel === "slack" ? slackWebhook : undefined,
          source_url: sourceUrl.trim() || undefined,
          alert_threshold_pct: Number(thresholdPct) || 10,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Failed to save schedule");
      }
      const created = (await res.json()) as ScheduleRow;
      setSchedules((prev) => [created, ...prev]);
      setStatusMsg("Recurring brief schedule created.");
    } catch (err: unknown) {
      setStatusMsg(err instanceof Error ? err.message : "Schedule error");
    } finally {
      setBusy(false);
    }
  };

  const runScheduleNow = async (scheduleId: string) => {
    setBusy(true);
    setStatusMsg(null);
    try {
      const res = await fetch(`${API_BASE}/api/v1/session/${sessionId}/schedules/${scheduleId}/run-now`, {
        method: "POST",
        credentials: "include",
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Run failed");
      setRunPreview(data.preview_text || JSON.stringify(data.diff));
      setStatusMsg(`Brief run status: ${data.delivery_status}`);
    } catch (err: unknown) {
      setStatusMsg(err instanceof Error ? err.message : "Run failed");
    } finally {
      setBusy(false);
    }
  };

  const toggleMute = async (sched: ScheduleRow) => {
    const nextMute = !sched.mute_alerts;
    const res = await fetch(`${API_BASE}/api/v1/session/${sessionId}/schedules/${sched.id}/mute`, {
      method: "PATCH",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mute_alerts: nextMute }),
    });
    if (res.ok) {
      setSchedules((prev) =>
        prev.map((s) => (s.id === sched.id ? { ...s, mute_alerts: nextMute } : s))
      );
    }
  };

  const deleteSchedule = async (scheduleId: string) => {
    const res = await fetch(`${API_BASE}/api/v1/session/${sessionId}/schedules/${scheduleId}`, {
      method: "DELETE",
      credentials: "include",
    });
    if (res.ok) {
      setSchedules((prev) => prev.filter((s) => s.id !== scheduleId));
    }
  };

  return (
    <div className="mt-4 rounded-2xl border border-[var(--gd-line)] bg-[var(--gd-inner)] p-4 text-xs">
      {statusMsg && (
        <div className="mb-3 rounded-xl border border-[#0f766e]/25 bg-[#0f766e]/10 px-3 py-2 font-semibold text-[#0f766e]">
          {statusMsg}
        </div>
      )}

      {openPanel === "email" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-bold text-[var(--gd-ink)]">
              <Mail className="h-4 w-4 text-[#0f766e]" />
              Email Report &amp; Auto-Send on Export
            </div>
            {providerStatus && (
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10.5px] font-bold ${
                  providerStatus.configured
                    ? "bg-emerald-100 text-emerald-800"
                    : "bg-amber-100 text-amber-900"
                }`}
              >
                <CheckCircle2 className="h-3 w-3" />
                {providerStatus.configured
                  ? `Live ${providerStatus.provider.toUpperCase()} Ready`
                  : "Dry-Run Mode (Configure SMTP or RESEND_API_KEY in .env)"}
              </span>
            )}
          </div>

          <form onSubmit={sendReportEmailNow} className="space-y-2.5">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <input
                type="text"
                value={emailRecipientsText}
                onChange={(e) => setEmailRecipientsText(e.target.value)}
                placeholder="Recipients (comma-separated: exec@co.com, ops@co.com)"
                className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-card)] px-3 py-1.5 text-[var(--gd-ink)] sm:col-span-2"
              />
              <select
                value={attachmentFmt}
                onChange={(e) => setAttachmentFmt(e.target.value as "pdf" | "pdf+xlsx")}
                className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-card)] px-2.5 py-1.5 text-[var(--gd-ink)]"
              >
                <option value="pdf">Attach Visual PDF</option>
                <option value="pdf+xlsx">Attach Visual PDF + Excel</option>
              </select>
            </div>
            <input
              type="text"
              value={customNote}
              onChange={(e) => setCustomNote(e.target.value)}
              placeholder="Optional analyst note included in the email & PDF header..."
              className="w-full rounded-lg border border-[var(--gd-line)] bg-[var(--gd-card)] px-3 py-1.5 text-[var(--gd-ink)]"
            />
            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <label className="flex cursor-pointer items-center gap-2 font-medium text-[var(--gd-ink)]">
                <input
                  type="checkbox"
                  checked={triggerOnExport}
                  onChange={(e) => setTriggerOnExport(e.target.checked)}
                />
                Automatically email these recipients whenever I click <b>Visual PDF</b> export
              </label>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void saveEmailAutomation()}
                  className="gd-secondary"
                >
                  Save Auto-Send Rule
                </button>
                <button type="submit" disabled={busy} className="gd-primary">
                  <Send className="h-3.5 w-3.5" />
                  Send Report Now
                </button>
              </div>
            </div>
          </form>

          {deliveries.length > 0 && (
            <div className="space-y-1.5 border-t border-[var(--gd-line)] pt-2.5">
              <div className="text-[10.5px] font-bold uppercase tracking-wider text-[var(--gd-muted)]">
                Recent Delivery Log
              </div>
              {deliveries.slice(0, 6).map((d) => (
                <div
                  key={d.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--gd-line)] bg-[var(--gd-card)] px-2.5 py-1.5 text-[11px]"
                >
                  <span className="font-semibold text-[var(--gd-ink)]">
                    {d.recipient} · <span className="uppercase">{d.attachment_formats}</span>
                  </span>
                  <span className="rounded-full bg-[var(--gd-inner)] px-2 py-0.5 text-[10px] font-bold text-[#0f766e]">
                    {d.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {openPanel === "share" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-bold text-[var(--gd-ink)]">
              <Share2 className="h-4 w-4 text-[#0f766e]" />
              Read-Only Executive Share Link
            </div>
            <span className="inline-flex items-center gap-1 rounded-full bg-[var(--gd-card)] px-2 py-0.5 text-[10.5px] font-semibold text-[var(--gd-muted)]">
              <EyeOff className="h-3 w-3" />
              Raw rows hidden by default
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <label className="flex cursor-pointer items-center gap-1.5 text-[var(--gd-ink)]">
              <input
                type="checkbox"
                checked={allowRawRows}
                onChange={(e) => setAllowRawRows(e.target.checked)}
              />
              Include sample raw rows
            </label>
            <select
              value={expiresHours}
              onChange={(e) => setExpiresHours(Number(e.target.value))}
              className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-card)] px-2.5 py-1 text-[var(--gd-ink)]"
            >
              <option value={24}>Expires in 24 hours</option>
              <option value={168}>Expires in 7 days</option>
              <option value={720}>Expires in 30 days</option>
              <option value={0}>No automatic expiry</option>
            </select>
            <button
              type="button"
              disabled={busy}
              onClick={() => void createShare()}
              className="gd-primary"
            >
              <Link2 className="h-3.5 w-3.5" />
              Generate Share Link
            </button>
          </div>

          {latestCreatedUrl && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#0f766e]/30 bg-[var(--gd-card)] px-3 py-2">
              <code className="truncate font-mono text-[11px] text-[#0f766e]">{latestCreatedUrl}</code>
              <button
                type="button"
                onClick={() => {
                  void navigator.clipboard?.writeText(latestCreatedUrl);
                  setStatusMsg("Copied share URL to clipboard.");
                }}
                className="gd-secondary"
              >
                <Copy className="h-3 w-3" />
                Copy Link
              </button>
            </div>
          )}

          {shares.length > 0 && (
            <div className="space-y-1.5 pt-1">
              {shares.slice(0, 5).map((s) => (
                <div
                  key={s.token_hash}
                  className="flex items-center justify-between gap-2 rounded-lg border border-[var(--gd-line)] bg-[var(--gd-card)] px-2.5 py-1.5"
                >
                  <span className="font-mono text-[10.5px] text-[var(--gd-muted)]">
                    #{s.token_hash.slice(0, 12)} · {s.allow_raw_rows ? "Rows visible" : "Rows hidden"} ·{" "}
                    {s.revoked_at ? "Revoked" : "Active"}
                  </span>
                  {!s.revoked_at && (
                    <button
                      type="button"
                      onClick={() => void revokeShare(s.token_hash)}
                      className="cursor-pointer rounded-full border border-rose-300 px-2 py-0.5 text-[10px] font-bold text-rose-700 hover:bg-rose-50"
                    >
                      Revoke
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {openPanel === "schedule" && (
        <div className="space-y-3">
          <div className="flex items-center gap-2 font-bold text-[var(--gd-ink)]">
            <CalendarClock className="h-4 w-4 text-[#0f766e]" />
            Scheduled &ldquo;What Changed&rdquo; Briefs (PDF + Email / Slack)
          </div>

          <form onSubmit={createSchedule} className="grid grid-cols-1 gap-2 sm:grid-cols-4">
            <select
              value={cadence}
              onChange={(e) => setCadence(e.target.value as "daily" | "weekly" | "monthly")}
              className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-card)] px-2.5 py-1.5 text-[var(--gd-ink)]"
            >
              <option value="daily">Daily</option>
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
            </select>
            <select
              value={channel}
              onChange={(e) => setChannel(e.target.value as "email" | "slack")}
              className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-card)] px-2.5 py-1.5 text-[var(--gd-ink)]"
            >
              <option value="email">Email (with PDF)</option>
              <option value="slack">Slack Webhook</option>
            </select>
            {channel === "email" ? (
              <input
                type="email"
                required
                value={recipientEmail}
                onChange={(e) => setRecipientEmail(e.target.value)}
                placeholder="exec@company.com"
                className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-card)] px-2.5 py-1.5 text-[var(--gd-ink)] sm:col-span-2"
              />
            ) : (
              <input
                type="url"
                required
                value={slackWebhook}
                onChange={(e) => setSlackWebhook(e.target.value)}
                placeholder="https://hooks.slack.com/services/..."
                className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-card)] px-2.5 py-1.5 text-[var(--gd-ink)] sm:col-span-2"
              />
            )}
            <input
              type="url"
              value={sourceUrl}
              onChange={(e) => setSourceUrl(e.target.value)}
              placeholder="Optional Google Sheet / CSV refresh URL"
              className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-card)] px-2.5 py-1.5 text-[var(--gd-ink)] sm:col-span-2"
            />
            <input
              type="number"
              min={1}
              max={100}
              value={thresholdPct}
              onChange={(e) => setThresholdPct(e.target.value)}
              placeholder="Alert % threshold"
              className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-card)] px-2.5 py-1.5 text-[var(--gd-ink)]"
            />
            <button type="submit" disabled={busy} className="gd-primary">
              <Send className="h-3.5 w-3.5" />
              Save Schedule
            </button>
          </form>

          {schedules.length > 0 && (
            <div className="space-y-1.5">
              {schedules.map((s) => (
                <div
                  key={s.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--gd-line)] bg-[var(--gd-card)] px-3 py-2"
                >
                  <div className="flex items-center gap-2 text-[11px] font-semibold text-[var(--gd-ink)]">
                    <Mail className="h-3.5 w-3.5 text-[#0f766e]" />
                    <span className="uppercase">{s.cadence}</span>
                    <span>·</span>
                    <span>{s.delivery_channel === "slack" ? "Slack" : s.recipient_email}</span>
                    <span className="text-[var(--gd-muted)]">
                      (Alert ≥{s.alert_threshold_pct ?? 10}%{s.mute_alerts ? " · Muted" : ""})
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => void runScheduleNow(s.id)}
                      className="cursor-pointer rounded-full border border-[#0f766e]/35 bg-[#0f766e]/10 px-2.5 py-0.5 text-[10.5px] font-bold text-[#0f766e]"
                    >
                      <Play className="mr-1 inline h-2.5 w-2.5" />
                      Run Now
                    </button>
                    <button
                      type="button"
                      onClick={() => void toggleMute(s)}
                      className="cursor-pointer rounded-full border border-[var(--gd-line)] px-2 py-0.5 text-[10.5px] font-semibold text-[var(--gd-muted)]"
                    >
                      {s.mute_alerts ? "Unmute" : "Mute"}
                    </button>
                    <button
                      type="button"
                      onClick={() => void deleteSchedule(s.id)}
                      className="cursor-pointer rounded-full border border-rose-200 p-1 text-rose-700 hover:bg-rose-50"
                      title="Delete schedule"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {runPreview && (
            <pre className="overflow-x-auto rounded-xl bg-[#0f172a] p-3 text-[11px] leading-relaxed text-emerald-200">
              {runPreview}
            </pre>
          )}
        </div>
      )}
    </div>
  );
}
