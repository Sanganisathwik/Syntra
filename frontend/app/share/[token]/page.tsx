"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { EyeOff, Home, Loader2, ReceiptText, ShieldAlert, ShieldCheck, X } from "lucide-react";
import type { DashboardSpec, MathProvenance } from "@/lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

interface SharedDashboardPayload extends DashboardSpec {
  raw_rows_hidden?: boolean;
  share_meta?: {
    read_only: boolean;
    allow_raw_rows: boolean;
    created_at?: number;
    expires_at?: number | null;
  };
}

export default function SharedReportPage() {
  const params = useParams<{ token: string }>();
  const token = params?.token ?? "";
  const [data, setData] = useState<SharedDashboardPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [activeReceipt, setActiveReceipt] = useState<{
    title: string;
    value: string;
    badge: string;
    prov?: MathProvenance | null;
  } | null>(null);

  useEffect(() => {
    if (!token) return;
    fetch(`${API_BASE}/api/v1/share/${encodeURIComponent(token)}`)
      .then(async (res) => {
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          throw new Error(body.detail || `Share link unavailable (${res.status})`);
        }
        return (await res.json()) as SharedDashboardPayload;
      })
      .then((spec) => setData(spec))
      .catch((err: unknown) =>
        setError(err instanceof Error ? err.message : "Unable to load shared report")
      );
  }, [token]);

  if (error) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#f8fafc] p-6 text-[#0f172a]">
        <div className="max-w-md rounded-3xl border border-[#e2e8f0] bg-white p-8 text-center shadow-lg">
          <ShieldAlert className="mx-auto h-10 w-10 text-amber-600" />
          <h1 className="mt-3 text-lg font-bold">Shared Brief Unavailable</h1>
          <p className="mt-2 text-sm text-[#475569]">{error}</p>
          <Link
            href="/"
            className="mt-5 inline-flex items-center gap-2 rounded-full bg-[#0f766e] px-5 py-2 text-xs font-semibold text-white"
          >
            <Home className="h-3.5 w-3.5" />
            Open Verified Home
          </Link>
        </div>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="flex min-h-screen items-center justify-center gap-2.5 bg-[#f8fafc] text-sm font-medium text-[#475569]">
        <Loader2 className="h-4.5 w-4.5 animate-spin text-[#0f766e]" />
        Loading verified executive brief...
      </div>
    );
  }

  const report = data.report;
  const findings = report?.findings || data.investigation?.findings || [];
  const recs = report?.recommendations || data.investigation?.recommendations || [];
  const bench = data.benchmark_summary;

  return (
    <div className="min-h-screen bg-[#f8fafc] text-[#0f172a]">
      <header className="border-b border-[#e2e8f0] bg-white/95 backdrop-blur-xs">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="h-5 w-5 text-[#0f766e]" />
            <span className="text-base font-bold tracking-tight">Verified</span>
            <span className="rounded-full border border-[#e2e8f0] bg-[#f8fafc] px-2.5 py-0.5 text-[11px] font-semibold text-[#475569]">
              Read-Only Executive Brief
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {data.raw_rows_hidden && (
              <span className="inline-flex items-center gap-1 rounded-full border border-[#e2e8f0] bg-[#f8fafc] px-3 py-1 text-[11px] font-semibold text-[#475569]">
                <EyeOff className="h-3 w-3" />
                Raw rows hidden by owner
              </span>
            )}
            {bench && (
              <span className="inline-flex items-center gap-1 rounded-full border border-[#0f766e]/25 bg-[#0f766e]/10 px-3 py-1 text-[11px] font-bold text-[#0f766e]">
                Eval {bench.passed_cases}/{bench.total_cases} ({bench.accuracy_pct}%)
              </span>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-5 px-6 py-8">
        <section className="rounded-3xl border border-[#e2e8f0] bg-white p-6 shadow-xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[#0f766e]">
            {data.domain.replace(/_/g, " ")} · {data.total_rows.toLocaleString()} rows ·{" "}
            {Math.round(data.confidence_score * 100)}% trust
          </div>
          <h1 className="mt-1.5 text-2xl font-bold tracking-tight">
            {report?.title || "Verified Executive Brief"}
          </h1>
          <p className="mt-3 text-sm leading-relaxed text-[#1e293b]">
            {report?.executive_summary}
          </p>
        </section>

        {data.hero_kpis.length > 0 && (
          <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {data.hero_kpis.slice(0, 4).map((kpi) => (
              <article
                key={kpi.kpi_name}
                className="rounded-2xl border border-[#e2e8f0] bg-white p-4 shadow-xs"
              >
                <div className="flex items-center justify-between text-[11px] font-bold uppercase text-[#475569]">
                  <span>{kpi.display_name}</span>
                  <span>{kpi.contract_badge}</span>
                </div>
                <div className="mt-2 text-2xl font-extrabold tabular-nums">
                  {kpi.value_formatted}
                </div>
                <div className="mt-3 flex items-center justify-between border-t border-[#e2e8f0] pt-2 text-[11px]">
                  <span className="font-semibold text-[#0f766e]">{kpi.delta_display}</span>
                  <button
                    type="button"
                    onClick={() =>
                      setActiveReceipt({
                        title: kpi.display_name,
                        value: kpi.value_formatted,
                        badge: `${kpi.contract_badge} · ${kpi.table_name}`,
                        prov: kpi.math_provenance,
                      })
                    }
                    className="cursor-pointer rounded-full border border-[#e2e8f0] bg-[#f8fafc] px-2 py-0.5 text-[10px] font-bold hover:border-[#0f766e]"
                  >
                    Receipt
                  </button>
                </div>
              </article>
            ))}
          </section>
        )}

        <section className="rounded-3xl border border-[#e2e8f0] bg-white p-6 shadow-xs">
          <h2 className="text-base font-bold">Likely Drivers &amp; Verified Findings</h2>
          <div className="mt-3 divide-y divide-[#e2e8f0]">
            {findings.map((f, idx) => (
              <div key={f.finding_id} className={idx === 0 ? "pb-3" : "py-3"}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <strong className="text-sm">{idx + 1}. {f.title}</strong>
                  {f.receipt && (
                    <button
                      type="button"
                      onClick={() =>
                        setActiveReceipt({
                          title: f.title,
                          value: f.is_significant ? "Verified" : "Qualified",
                          badge: f.category,
                          prov: f.receipt,
                        })
                      }
                      className="cursor-pointer rounded-full border border-[#e2e8f0] bg-[#f8fafc] px-2.5 py-0.5 text-[10.5px] font-bold hover:border-[#0f766e]"
                    >
                      Receipt
                    </button>
                  )}
                </div>
                <p className="mt-1 text-xs leading-relaxed text-[#475569]">
                  {f.plain_summary || f.evidence}
                </p>
              </div>
            ))}
          </div>
          {recs.length > 0 && (
            <div className="mt-4 border-t border-[#e2e8f0] pt-4">
              <h3 className="text-xs font-bold uppercase tracking-wider text-[#475569]">
                Recommended Decisions
              </h3>
              <ul className="mt-2 space-y-2 text-xs">
                {recs.map((r, i) => (
                  <li key={i}>
                    <b>[{r.priority}] {r.title}</b> — {r.rationale}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      </main>

      {activeReceipt && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#0f172a]/50 p-4">
          <div className="w-full max-w-lg rounded-3xl border border-[#e2e8f0] bg-white p-6 shadow-2xl">
            <div className="flex items-start justify-between gap-3 border-b border-[#e2e8f0] pb-3">
              <div>
                <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase text-[#0f766e]">
                  <ReceiptText className="h-3.5 w-3.5" />
                  Number Receipt {activeReceipt.prov?.receipt_id || ""}
                </div>
                <h3 className="mt-1 text-base font-bold">{activeReceipt.title}</h3>
              </div>
              <button
                type="button"
                onClick={() => setActiveReceipt(null)}
                className="cursor-pointer rounded-full border border-[#e2e8f0] p-1.5"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="mt-4 space-y-2 text-xs">
              <div><b>Value:</b> {activeReceipt.value} ({activeReceipt.badge})</div>
              {activeReceipt.prov && (
                <>
                  <div><b>Formula:</b> <code>{activeReceipt.prov.formula}</code></div>
                  <div><b>Rows Used:</b> {activeReceipt.prov.rows_used.toLocaleString()}</div>
                  <div><b>Date Window:</b> {activeReceipt.prov.date_window}</div>
                  {activeReceipt.prov.sql_preview && (
                    <pre className="overflow-x-auto rounded-lg bg-[#0f172a] p-2.5 text-[11px] text-emerald-300">
                      <code>{activeReceipt.prov.sql_preview}</code>
                    </pre>
                  )}
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
