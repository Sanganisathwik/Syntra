"use client";

import React, { useRef, useState } from "react";
import { UploadCloud, Link2, Sparkles, CheckCircle2, Loader2, Database, ArrowRight, Eye, AlertTriangle, X } from "lucide-react";
import type { IngestPreviewResponse, StreamStage } from "@/lib/types";
import { cn } from "@/lib/utils";

interface OmniSourceLauncherProps {
  stage: StreamStage;
  domain?: string;
  confidenceScore?: number;
  totalRows?: number;
  tableCount?: number;
  objective: string;
  onObjectiveChange: (val: string) => void;
  onLaunchFiles: (files: File[]) => void;
  onLaunchUrl: (url: string) => void;
  onLaunchSample: (sample: "pasted_orders" | "saas_demo" | "trap_demo") => void;
  onPreviewSource?: (opts: { files?: File[]; url?: string; sample?: string }) => Promise<IngestPreviewResponse>;
}

const OBJECTIVE_PRESETS = [
  "Analyze performance and identify why revenue or margin changed",
  "Audit unit cost inefficiencies and statistical segment drivers",
  "Run full EDA, hypothesis tests, forecast, and executive report",
];

const PIPELINE_STEPS: { key: StreamStage; label: string }[] = [
  { key: "stage_ingestion", label: "Spatial Ingestion" },
  { key: "stage_schema", label: "Schema & Joins" },
  { key: "stage_kpis", label: "KPIs & HITL" },
  { key: "stage_complete", label: "Forecasts & Drivers" },
];

export function OmniSourceLauncher({
  stage,
  domain,
  confidenceScore,
  totalRows,
  tableCount,
  objective,
  onObjectiveChange,
  onLaunchFiles,
  onLaunchUrl,
  onLaunchSample,
  onPreviewSource,
}: OmniSourceLauncherProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [url, setUrl] = useState("");
  const [isDragging, setIsDragging] = useState(false);
  const [selectedLabel, setSelectedLabel] = useState<string | null>(null);
  const [inputNotice, setInputNotice] = useState<string | null>(null);
  const [previewMode, setPreviewMode] = useState(false);
  const [isPreviewLoading, setIsPreviewLoading] = useState(false);
  const [previewData, setPreviewData] = useState<IngestPreviewResponse | null>(null);
  const [pendingSource, setPendingSource] = useState<{ files?: File[]; url?: string; sample?: "pasted_orders" | "saas_demo" | "trap_demo" } | null>(null);

  const stageOrder = ["idle", "stage_ingestion", "stage_schema", "stage_kpis", "stage_complete"];
  const currentIdx = stageOrder.indexOf(stage);
  const isStreaming =
    stage === "stage_ingestion" || stage === "stage_schema" || stage === "stage_kpis";

  const runPreview = async (source: { files?: File[]; url?: string; sample?: "pasted_orders" | "saas_demo" | "trap_demo" }) => {
    if (!onPreviewSource) return;
    setIsPreviewLoading(true);
    setInputNotice(null);
    try {
      const result = await onPreviewSource(source);
      setPreviewData(result);
      setPendingSource(source);
    } catch (err: unknown) {
      setInputNotice(err instanceof Error ? err.message : "Failed to inspect source tables.");
    } finally {
      setIsPreviewLoading(false);
    }
  };

  const confirmPendingRun = () => {
    if (!pendingSource) return;
    const src = pendingSource;
    setPreviewData(null);
    setPendingSource(null);
    if (src.files) onLaunchFiles(src.files);
    else if (src.url) onLaunchUrl(src.url);
    else if (src.sample) onLaunchSample(src.sample);
  };

  const queueFiles = (incoming: File[]) => {
    const supported = incoming.filter((file) =>
      /\.(csv|tsv|txt|xlsx|xls|xlsm|ods)$/i.test(file.name) ||
      file.type === "text/csv" ||
      file.type === "text/tab-separated-values"
    );
    if (supported.length === 0) {
      setInputNotice("Unsupported file type. Please upload .csv, .tsv, or .xlsx/.xls spreadsheets.");
      return;
    }
    setInputNotice(null);
    const label =
      supported.length === 1
        ? `${supported[0].name} (${Math.max(1, Math.round(supported[0].size / 1024))} KB)`
        : `${supported.length} files queued (${supported.map((f) => f.name).join(", ")})`;
    setSelectedLabel(label);
    if (previewMode && onPreviewSource) {
      void runPreview({ files: supported });
      return;
    }
    onLaunchFiles(supported);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    const files = Array.from(e.dataTransfer.files || []);
    if (files.length > 0) queueFiles(files);
  };

  const handleUrlSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const raw = url.trim();
    if (!raw) return;
    const normalized = /^https?:\/\//i.test(raw) ? raw : `https://${raw}`;
    try {
      new URL(normalized);
    } catch {
      setInputNotice("Enter a valid Google Sheets link or direct .csv / .xlsx file URL.");
      return;
    }
    setInputNotice(null);
    setSelectedLabel(null);
    if (previewMode && onPreviewSource) {
      void runPreview({ url: normalized });
      return;
    }
    onLaunchUrl(normalized);
  };

  return (
    <section className="relative flex flex-1 flex-col justify-between overflow-hidden rounded-2xl border border-[#e2e8f0] bg-white p-6 shadow-[0_1px_3px_rgb(15_23_42/0.05)] sm:p-8 lg:p-10">
      {/* Subtle warm radial & isometric grid echo matching hero */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(ellipse 60% 60% at 88% 12%, rgb(15 118 110 / 0.04) 0%, transparent 70%)",
        }}
      />
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 opacity-40"
        style={{
          backgroundImage:
            "linear-gradient(to right, rgb(217 214 208 / 0.35) 1px, transparent 1px), linear-gradient(to bottom, rgb(217 214 208 / 0.35) 1px, transparent 1px)",
          backgroundSize: "44px 44px",
          maskImage: "radial-gradient(ellipse 85% 75% at 80% 35%, #000 10%, transparent 100%)",
          WebkitMaskImage: "radial-gradient(ellipse 85% 75% at 80% 35%, #000 10%, transparent 100%)",
        }}
      />

      <div className="relative z-10 flex flex-1 flex-col justify-between gap-6">
        {/* Top bar */}
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#e2e8f0]/70 pb-5">
          <div className="flex items-center gap-3.5">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl border border-[#0f766e]/25 bg-[#0f766e]/10 text-[#0f766e] shadow-[0_1px_2px_rgb(60_50_40/0.05)]">
              <Sparkles className="h-5 w-5" strokeWidth={1.8} />
            </div>
            <div>
              <div className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-[#475569]">
                <span className="h-1.5 w-1.5 rounded-full bg-[#0f766e]" aria-hidden />
                Omni-Source Launcher
              </div>
              <h2 className="mt-0.5 text-xl font-semibold tracking-[-0.025em] text-[#0f172a]">
                Verified
              </h2>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {domain && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[#e2e8f0] bg-[#f8fafc] px-3 py-1 text-[11px] font-medium text-[#0f172a]">
                <Database className="h-3 w-3 text-[#0f766e]" />
                {domain.replace(/_/g, " ")}
              </span>
            )}
            {typeof confidenceScore === "number" && stage !== "idle" && stage !== "error" && (
              <span
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-semibold",
                  confidenceScore >= 0.85
                    ? "border-emerald-600/25 bg-emerald-50 text-emerald-800"
                    : "border-amber-500/35 bg-amber-50 text-amber-800"
                )}
              >
                <span
                  className={cn(
                    "h-1.5 w-1.5 rounded-full",
                    confidenceScore >= 0.85 ? "bg-emerald-600" : "bg-amber-500"
                  )}
                />
                Confidence {Math.round(confidenceScore * 100)}%
              </span>
            )}
            {typeof totalRows === "number" && totalRows > 0 && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[#e2e8f0] bg-white px-3 py-1 text-[11px] font-medium text-[#475569] tabular-nums">
                {tableCount} Table(s) • {totalRows.toLocaleString()} Rows
              </span>
            )}
          </div>
        </div>

        {/* Business Objective Input (SYNTRA Goal-Driven Analysis) */}
        <div className="rounded-2xl border border-[#e2e8f0] bg-[#f8fafc]/70 p-3.5">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <label
              htmlFor="syntra-objective"
              className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#475569]"
            >
              Business Objective (Optional)
            </label>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#0f766e]/25 bg-[#0f766e]/10 px-2.5 py-0.5 text-[10.5px] font-semibold text-[#0f172a]">
              Autonomous + Supervised Approvals
            </span>
          </div>
          <input
            id="syntra-objective"
            type="text"
            value={objective}
            onChange={(e) => onObjectiveChange(e.target.value)}
            placeholder="e.g. Analyze my sales data, identify why revenue changed, and recommend actions..."
            className="w-full rounded-xl border border-[#e2e8f0] bg-white px-3.5 py-2 text-sm text-[#0f172a] placeholder:text-[#475569]/75 focus:border-[#0f766e] focus:outline-none"
          />
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 flex-wrap gap-1.5">
              {OBJECTIVE_PRESETS.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => onObjectiveChange(preset)}
                  className="max-w-full cursor-pointer whitespace-normal rounded-full border border-[#e2e8f0] bg-white px-2.5 py-1 text-left text-[11px] font-medium text-[#475569] transition-colors hover:border-[#0f766e]/50 hover:text-[#0f172a]"
                >
                  {preset}
                </button>
              ))}
            </div>
            {onPreviewSource && (
              <button
                type="button"
                onClick={() => {
                  setPreviewMode((v) => !v);
                  if (previewMode) {
                    setPreviewData(null);
                    setPendingSource(null);
                  }
                }}
                className={cn(
                  "inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-semibold transition-colors",
                  previewMode
                    ? "border-[#0f766e] bg-[#0f766e]/10 text-[#115e59]"
                    : "border-[#e2e8f0] bg-white text-[#475569] hover:text-[#0f172a]"
                )}
              >
                <Eye className="h-3 w-3" />
                {previewMode ? "Preview Tables First: ON" : "Preview Tables First"}
              </button>
            )}
          </div>
        </div>

        {/* Input controls */}
        <div className="grid min-w-0 grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-12">
          {/* Drag-and-drop dropzone */}
          <div
            role="button"
            tabIndex={0}
            aria-label="Upload CSV, TSV, or Excel datasets"
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                fileInputRef.current?.click();
              }
            }}
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
            className={cn(
              "min-w-0 flex min-h-[120px] cursor-pointer items-center gap-4 rounded-2xl border border-dashed p-5 transition-all duration-200 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0f766e] md:col-span-1 xl:col-span-5",
              isDragging
                ? "border-[#0f766e] bg-[#0f766e]/8 shadow-[0_8px_22px_-14px_rgb(15_118_110/0.35)]"
                : "border-[#e2e8f0] bg-[#f8fafc] hover:border-[#0f766e]/60 hover:bg-white"
            )}
          >
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept=".csv,.tsv,.txt,.xlsx,.xls,.xlsm,.ods,text/csv,text/tab-separated-values,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              className="hidden"
              onChange={(e) => {
                const files = Array.from(e.target.files || []);
                e.target.value = "";
                if (files.length > 0) queueFiles(files);
              }}
            />
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-[#e2e8f0] bg-white text-[#0f766e] shadow-[0_1px_2px_rgb(60_50_40/0.05)]">
              <UploadCloud className="h-5 w-5" strokeWidth={1.7} />
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm font-semibold tracking-[-0.01em] text-[#0f172a]">
                  Upload Excel or CSV Datasets
                </span>
                <span className="rounded-full border border-[#e2e8f0] bg-white px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[#475569]">
                  CSV · XLSX · TSV
                </span>
              </div>
              <div className="mt-0.5 truncate text-xs text-[#475569]">
                {selectedLabel
                  ? `Queued: ${selectedLabel}`
                  : "Auto-delimiter .csv / .tsv & multi-tab .xlsx via FastExcel"}
              </div>
            </div>
          </div>

          {/* Google Sheets / Direct URL bar */}
          <form
            onSubmit={handleUrlSubmit}
            className="flex min-w-0 items-center gap-2 rounded-2xl border border-[#e2e8f0] bg-white p-2 shadow-[0_1px_2px_rgb(15_23_42/0.04)] transition-colors focus-within:border-[#0f766e] md:col-span-1 xl:col-span-4"
          >
            <Link2 className="ml-2.5 h-4 w-4 shrink-0 text-[#64748b]" />
            <input
              type="text"
              inputMode="url"
              value={url}
              onChange={(e) => {
                setUrl(e.target.value);
                if (inputNotice) setInputNotice(null);
              }}
              placeholder="Paste Google Sheets link or .csv / .xlsx URL..."
              className="w-full min-w-0 bg-transparent text-sm text-[#0f172a] placeholder:text-[#64748b]/80 focus:outline-none"
            />
            <button
              type="submit"
              disabled={!url.trim() || isStreaming}
              className="inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-full bg-[#0f172a] px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-[#0f766e] disabled:cursor-not-allowed disabled:opacity-45"
            >
              Analyze
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </form>

          {/* Sample Switcher (3 zero-upload workbooks incl. 5-Trap Audit) */}
          <div className="flex min-w-0 flex-wrap items-center gap-2 md:col-span-2 xl:col-span-3">
            <button
              type="button"
              disabled={isStreaming || isPreviewLoading}
              onClick={() => {
                setInputNotice(null);
                setSelectedLabel(null);
                if (previewMode && onPreviewSource) {
                  void runPreview({ sample: "pasted_orders" });
                } else {
                  onLaunchSample("pasted_orders");
                }
              }}
              className="flex-1 min-w-[96px] cursor-pointer rounded-full border border-[#e2e8f0] bg-white px-3 py-2.5 text-[11px] font-medium text-[#0f172a] shadow-[0_1px_2px_rgb(15_23_42/0.04)] transition-colors hover:border-[#0f766e]/50 hover:bg-[#f8fafc] disabled:cursor-not-allowed disabled:opacity-50"
            >
              Orders (28)
            </button>
            <button
              type="button"
              disabled={isStreaming || isPreviewLoading}
              onClick={() => {
                setInputNotice(null);
                setSelectedLabel(null);
                if (previewMode && onPreviewSource) {
                  void runPreview({ sample: "saas_demo" });
                } else {
                  onLaunchSample("saas_demo");
                }
              }}
              className="flex-1 min-w-[96px] cursor-pointer rounded-full bg-[#0f172a] px-3 py-2.5 text-[11px] font-medium text-white shadow-sm transition-colors hover:bg-[#0f766e] disabled:cursor-not-allowed disabled:opacity-50"
            >
              SaaS 3-Tab
            </button>
            <button
              type="button"
              title="Planted traps: 1:N fan-out join, accounting negative ($1,250.00), ambiguous DD/MM dates, uncached formula cell, and Grand Total row"
              disabled={isStreaming || isPreviewLoading}
              onClick={() => {
                setInputNotice(null);
                setSelectedLabel(null);
                if (previewMode && onPreviewSource) {
                  void runPreview({ sample: "trap_demo" });
                } else {
                  onLaunchSample("trap_demo");
                }
              }}
              className="w-full cursor-pointer rounded-full border border-[#e2e8f0] bg-[#f8fafc] px-3 py-2 text-[11px] font-semibold text-[#0f766e] transition-colors hover:border-[#0f766e]/50 hover:bg-white disabled:cursor-not-allowed disabled:opacity-50"
            >
              Enterprise Trap Audit (5 Bugs)
            </button>
          </div>
        </div>

        {isPreviewLoading && (
          <div className="flex items-center gap-2 rounded-2xl border border-[#e2e8f0] bg-[#f8fafc] px-4 py-3 text-xs font-medium text-[#475569]">
            <Loader2 className="h-4 w-4 animate-spin text-[#0f766e]" />
            Inspecting detected sheets, header rows, encoding, and date formats...
          </div>
        )}

        {previewData && (
          <div className="rounded-2xl border border-[#0f766e]/30 bg-white p-4 shadow-[0_8px_24px_-16px_rgb(15_118_110/0.25)]">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#e2e8f0]/70 pb-3">
              <div>
                <h3 className="text-sm font-semibold text-[#0f172a]">
                  Import Preview · {previewData.tables.length} Detected Table(s) across {previewData.tabs.length} Tab(s)
                </h3>
                <p className="text-xs text-[#475569]">
                  Verify headers, encoding, and date formats before Syntra runs the autonomous pipeline.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setPreviewData(null);
                    setPendingSource(null);
                  }}
                  className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-[#e2e8f0] bg-white px-3 py-1.5 text-xs font-medium text-[#475569] hover:text-[#0f172a]"
                >
                  <X className="h-3.5 w-3.5" />
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={confirmPendingRun}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-[#0f766e] px-4 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-[#115e59]"
                >
                  Confirm & Run Analysis
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            {previewData.warnings.length > 0 && (
              <div className="mt-3 space-y-1.5 rounded-xl border border-amber-400/40 bg-amber-50/90 p-3 text-xs text-amber-900">
                <div className="flex items-center gap-1.5 font-semibold">
                  <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
                  Pre-Flight Ingestion Warnings ({previewData.warnings.length})
                </div>
                <ul className="list-disc space-y-0.5 pl-4 text-[11px]">
                  {previewData.warnings.map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
              {previewData.tables.map((tbl) => (
                <div key={tbl.table_name} className="rounded-xl border border-[#e2e8f0]/80 bg-[#f8fafc]/65 p-3">
                  <div className="flex items-center justify-between text-xs font-semibold text-[#0f172a]">
                    <span>{tbl.table_name}</span>
                    <span className="font-mono text-[11px] font-normal text-[#475569]">
                      {tbl.row_count} rows · {tbl.column_count} cols · hdr row {tbl.header_row_index + 1}
                    </span>
                  </div>
                  <div className="mt-1.5 flex flex-wrap gap-1">
                    {tbl.columns.slice(0, 10).map((col) => (
                      <span
                        key={col}
                        className="rounded-md border border-[#e2e8f0] bg-white px-1.5 py-0.5 text-[10px] font-medium text-[#0f172a]"
                      >
                        {col}
                      </span>
                    ))}
                    {tbl.columns.length > 10 && (
                      <span className="text-[10px] text-[#475569]">+{tbl.columns.length - 10} more</span>
                    )}
                  </div>
                  {tbl.sample_rows[0] && (
                    <div className="mt-2 truncate font-mono text-[10px] text-[#475569]">
                      Sample row 1: {Object.entries(tbl.sample_rows[0]).slice(0, 4).map(([k, v]) => `${k}=${String(v ?? "null")}`).join(" · ")}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {inputNotice && (
          <div className="rounded-xl border border-amber-500/35 bg-amber-50 px-3.5 py-2 text-xs font-medium text-amber-800">
            {inputNotice}
          </div>
        )}

        {/* Pipeline Stage Bar (idle blueprint + live SSE progress) */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#e2e8f0] pt-5">
          <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#64748b]">
            {stage === "idle" ? "Autonomous Analysis Pipeline" : "Live Execution Pipeline"}
          </span>
          <div className="flex flex-wrap items-center gap-2">
            {PIPELINE_STEPS.map((step, idx) => {
              const stepIdx = stageOrder.indexOf(step.key);
              const isDone =
                stage === "stage_complete" || (currentIdx > stepIdx && stage !== "error");
              const isActive = stage === step.key && stage !== "stage_complete";

              return (
                <div
                  key={step.key}
                  className={cn(
                    "inline-flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-xs font-medium transition-all",
                    isDone
                      ? "border-emerald-600/25 bg-emerald-50 text-emerald-800"
                      : isActive
                      ? "border-[#0f766e]/40 bg-[#0f766e]/10 text-[#0f172a] shadow-[0_6px_18px_-12px_rgb(15_118_110/0.5)]"
                      : "border-[#e2e8f0] bg-[#f8fafc] text-[#475569]"
                  )}
                >
                  <span className="text-[10px] font-semibold tabular-nums text-[#475569]">
                    {String(idx + 1).padStart(2, "0")}
                  </span>
                  {isDone ? (
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                  ) : isActive ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-[#0f766e]" />
                  ) : (
                    <span className="h-1.5 w-1.5 rounded-full bg-[#cbd5e1]" />
                  )}
                  {step.label}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
