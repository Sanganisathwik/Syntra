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
    <section className="relative overflow-hidden rounded-[1.75rem] border border-[#d9d6d0] bg-white/85 p-6 backdrop-blur-md shadow-[0_1px_2px_rgb(60_50_40/0.04),0_18px_42px_-20px_rgb(90_78_62/0.25),inset_0_1px_0_rgb(255_255_255/0.95)] md:p-8">
      {/* Subtle warm radial & isometric grid echo matching hero */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(ellipse 55% 65% at 88% 12%, rgb(79 70 229 / 0.08) 0%, transparent 70%), radial-gradient(ellipse 45% 50% at 10% 90%, rgb(233 230 223 / 0.65) 0%, transparent 70%)",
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

      <div className="relative z-10 flex flex-col gap-6">
        {/* Top bar */}
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#d9d6d0]/70 pb-5">
          <div className="flex items-center gap-3.5">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl border border-[#4f46e5]/25 bg-[#4f46e5]/10 text-[#4f46e5] shadow-[0_1px_2px_rgb(60_50_40/0.05)]">
              <Sparkles className="h-5 w-5" strokeWidth={1.8} />
            </div>
            <div>
              <div className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.18em] text-[#74716c]">
                <span className="h-1.5 w-1.5 rounded-full bg-[#4f46e5]" aria-hidden />
                Omni-Source Launcher
              </div>
              <h2 className="mt-0.5 text-xl font-semibold tracking-[-0.025em] text-[#171717]">
                SYNTRA
              </h2>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {domain && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[#d9d6d0] bg-[#f8f7f3] px-3 py-1 text-[11px] font-medium text-[#171717]">
                <Database className="h-3 w-3 text-[#4f46e5]" />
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
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[#d9d6d0] bg-white px-3 py-1 text-[11px] font-medium text-[#74716c] tabular-nums">
                {tableCount} Table(s) • {totalRows.toLocaleString()} Rows
              </span>
            )}
          </div>
        </div>

        {/* Business Objective Input (SYNTRA Goal-Driven Analysis) */}
        <div className="rounded-2xl border border-[#d9d6d0] bg-[#f8f7f3]/70 p-3.5">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <label
              htmlFor="syntra-objective"
              className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#74716c]"
            >
              Business Objective (Optional)
            </label>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#4f46e5]/25 bg-[#4f46e5]/10 px-2.5 py-0.5 text-[10.5px] font-semibold text-[#3730a3]">
              Autonomous + Supervised Approvals
            </span>
          </div>
          <input
            id="syntra-objective"
            type="text"
            value={objective}
            onChange={(e) => onObjectiveChange(e.target.value)}
            placeholder="e.g. Analyze my sales data, identify why revenue changed, and recommend actions..."
            className="w-full rounded-xl border border-[#d9d6d0] bg-white px-3.5 py-2 text-sm text-[#171717] placeholder:text-[#74716c]/75 focus:border-[#4f46e5] focus:outline-none"
          />
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1.5">
              {OBJECTIVE_PRESETS.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => onObjectiveChange(preset)}
                  className="cursor-pointer rounded-full border border-[#d9d6d0] bg-white/85 px-2.5 py-1 text-[11px] font-medium text-[#74716c] transition-colors hover:border-[#4f46e5]/50 hover:text-[#171717]"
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
                  "inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-semibold transition-colors",
                  previewMode
                    ? "border-[#4f46e5] bg-[#4f46e5]/10 text-[#4338ca]"
                    : "border-[#d9d6d0] bg-white text-[#74716c] hover:text-[#171717]"
                )}
              >
                <Eye className="h-3 w-3" />
                {previewMode ? "Preview Tables First: ON" : "Preview Tables First"}
              </button>
            )}
          </div>
        </div>

        {/* Input controls */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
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
              "lg:col-span-5 flex cursor-pointer items-center gap-4 rounded-2xl border border-dashed p-4 transition-all duration-200 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4f46e5]",
              isDragging
                ? "border-[#4f46e5] bg-[#4f46e5]/8 shadow-[0_10px_28px_-16px_rgb(79_70_229/0.45)]"
                : "border-[#d9d6d0] bg-[#f8f7f3]/75 hover:border-[#4f46e5]/60 hover:bg-white"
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
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-[#d9d6d0] bg-white text-[#4f46e5] shadow-[0_1px_2px_rgb(60_50_40/0.05)]">
              <UploadCloud className="h-5 w-5" strokeWidth={1.7} />
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm font-semibold tracking-[-0.01em] text-[#171717]">
                  Upload Excel or CSV Datasets
                </span>
                <span className="rounded-full border border-[#d9d6d0] bg-white px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-[#74716c]">
                  CSV · XLSX · TSV
                </span>
              </div>
              <div className="mt-0.5 truncate text-xs text-[#74716c]">
                {selectedLabel
                  ? `Queued: ${selectedLabel}`
                  : "Auto-delimiter .csv / .tsv & multi-tab .xlsx via FastExcel"}
              </div>
            </div>
          </div>

          {/* Google Sheets / Direct URL bar */}
          <form
            onSubmit={handleUrlSubmit}
            className="lg:col-span-4 flex items-center gap-2 rounded-2xl border border-[#d9d6d0] bg-white p-2 shadow-[0_1px_2px_rgb(60_50_40/0.04)] transition-colors focus-within:border-[#4f46e5]"
          >
            <Link2 className="ml-2.5 h-4 w-4 shrink-0 text-[#74716c]" />
            <input
              type="text"
              inputMode="url"
              value={url}
              onChange={(e) => {
                setUrl(e.target.value);
                if (inputNotice) setInputNotice(null);
              }}
              placeholder="Paste Google Sheets link or .csv / .xlsx URL..."
              className="w-full min-w-0 bg-transparent text-sm text-[#171717] placeholder:text-[#74716c]/75 focus:outline-none"
            />
            <button
              type="submit"
              disabled={!url.trim() || isStreaming}
              className="inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-full bg-[#171717] px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-[#4f46e5] disabled:cursor-not-allowed disabled:opacity-45"
            >
              Analyze
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </form>

          {/* Sample Switcher (3 zero-upload workbooks incl. 5-Trap Audit) */}
          <div className="lg:col-span-3 flex flex-wrap items-center gap-2">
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
              className="flex-1 cursor-pointer rounded-full border border-[#d9d6d0] bg-white/80 px-3 py-2.5 text-[11px] font-medium text-[#171717] shadow-[0_1px_2px_rgb(60_50_40/0.04)] transition-all hover:border-[#171717]/35 hover:bg-white disabled:cursor-not-allowed disabled:opacity-50"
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
              className="flex-1 cursor-pointer rounded-full bg-[#4f46e5] px-3 py-2.5 text-[11px] font-medium text-white shadow-[0_10px_22px_-12px_rgb(79_70_229/0.7)] transition-all hover:bg-[#4338ca] disabled:cursor-not-allowed disabled:opacity-50"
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
              className="w-full cursor-pointer rounded-full border border-amber-500/40 bg-amber-50/90 px-3 py-2 text-[11px] font-semibold text-amber-950 transition-all hover:bg-amber-100 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Enterprise Trap Audit (5 Bugs)
            </button>
          </div>
        </div>

        {isPreviewLoading && (
          <div className="flex items-center gap-2 rounded-2xl border border-[#d9d6d0] bg-[#f8f7f3] px-4 py-3 text-xs font-medium text-[#74716c]">
            <Loader2 className="h-4 w-4 animate-spin text-[#4f46e5]" />
            Inspecting detected sheets, header rows, encoding, and date formats...
          </div>
        )}

        {previewData && (
          <div className="rounded-2xl border border-[#4f46e5]/30 bg-white p-4 shadow-[0_8px_24px_-16px_rgb(79_70_229/0.25)]">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#d9d6d0]/70 pb-3">
              <div>
                <h3 className="text-sm font-semibold text-[#171717]">
                  Import Preview · {previewData.tables.length} Detected Table(s) across {previewData.tabs.length} Tab(s)
                </h3>
                <p className="text-xs text-[#74716c]">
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
                  className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-[#d9d6d0] bg-white px-3 py-1.5 text-xs font-medium text-[#74716c] hover:text-[#171717]"
                >
                  <X className="h-3.5 w-3.5" />
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={confirmPendingRun}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-[#4f46e5] px-4 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-[#4338ca]"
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
                <div key={tbl.table_name} className="rounded-xl border border-[#d9d6d0]/80 bg-[#f8f7f3]/65 p-3">
                  <div className="flex items-center justify-between text-xs font-semibold text-[#171717]">
                    <span>{tbl.table_name}</span>
                    <span className="font-mono text-[11px] font-normal text-[#74716c]">
                      {tbl.row_count} rows · {tbl.column_count} cols · hdr row {tbl.header_row_index + 1}
                    </span>
                  </div>
                  <div className="mt-1.5 flex flex-wrap gap-1">
                    {tbl.columns.slice(0, 10).map((col) => (
                      <span
                        key={col}
                        className="rounded-md border border-[#d9d6d0] bg-white px-1.5 py-0.5 text-[10px] font-medium text-[#171717]"
                      >
                        {col}
                      </span>
                    ))}
                    {tbl.columns.length > 10 && (
                      <span className="text-[10px] text-[#74716c]">+{tbl.columns.length - 10} more</span>
                    )}
                  </div>
                  {tbl.sample_rows[0] && (
                    <div className="mt-2 truncate font-mono text-[10px] text-[#74716c]">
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

        {/* Live SSE Pipeline Stage Pills */}
        {stage !== "idle" && (
          <div className="flex flex-wrap items-center gap-2 pt-1">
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
                      ? "border-[#4f46e5]/40 bg-[#4f46e5]/10 text-[#171717] shadow-[0_6px_18px_-12px_rgb(79_70_229/0.5)]"
                      : "border-[#d9d6d0] bg-[#f8f7f3] text-[#74716c]"
                  )}
                >
                  <span className="text-[10px] font-semibold tabular-nums text-[#74716c]">
                    {String(idx + 1).padStart(2, "0")}
                  </span>
                  {isDone ? (
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                  ) : isActive ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-[#4f46e5]" />
                  ) : (
                    <span className="h-1.5 w-1.5 rounded-full bg-[#d9d6d0]" />
                  )}
                  {step.label}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
