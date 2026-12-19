"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Database, Home, Loader2, RotateCcw, Sparkles } from "lucide-react";
import { useAnalysisStream } from "@/hooks/useAnalysisStream";
import {
  isSessionExpiredError,
  parseSliceQueryParams,
  serializeSliceQueryParams,
} from "@/lib/dashboard-helpers";
import { GlassyDashboard } from "@/components/ui/glassy-dashboard";

function ResultsWorkspace() {
  const params = useParams<{ sessionId: string }>();
  const sessionId = params?.sessionId ?? "";

  const {
    stage,
    error,
    schemaInfo,
    partialKpis,
    partialHitl,
    confidenceScore,
    spec,
    isMutating,
    loadSession,
    resolveHitlCard,
    previewRepair,
    undoRepair,
    sliceDashboard,
    conversationTurns,
    loadConversation,
    sendFeedback,
    askAnalyst,
    getReportUrl,
    overrideSchema,
    reviewAiProposal,
    refreshAiProposals,
  } = useAnalysisStream();

  const [activeFilters, setActiveFilters] = useState<Record<string, string[]>>({});
  const [dateSlice, setDateSlice] = useState<{ start_date?: string; end_date?: string }>({});

  const syncUrlSlice = useCallback(
    (nextFilters: Record<string, string[]>, nextRange: { start_date?: string; end_date?: string }) => {
      if (typeof window === "undefined") return;
      const qs = serializeSliceQueryParams(nextFilters, nextRange);
      const hash = window.location.hash || "";
      const nextUrl = `${window.location.pathname}${qs ? `?${qs}` : ""}${hash}`;
      window.history.replaceState(null, "", nextUrl);
    },
    []
  );

  useEffect(() => {
    if (!sessionId) return;
    const init = async () => {
      await loadSession(sessionId);
      void loadConversation(sessionId);
      if (typeof window !== "undefined" && window.location.search) {
        const parsed = parseSliceQueryParams(window.location.search);
        const hasFilters = Object.keys(parsed.filters).length > 0;
        const hasDates = Boolean(parsed.dateRange.start_date || parsed.dateRange.end_date);
        if (hasFilters || hasDates) {
          setActiveFilters(parsed.filters);
          setDateSlice(parsed.dateRange);
          await sliceDashboard({ ...parsed.dateRange, filters: parsed.filters });
        }
      }
    };
    void init();
  }, [sessionId, loadSession, loadConversation, sliceDashboard]);

  const handleResetAllFilters = useCallback(async () => {
    setActiveFilters({});
    setDateSlice({});
    syncUrlSlice({}, {});
    await sliceDashboard({ filters: {} });
  }, [sliceDashboard, syncUrlSlice]);

  const displayedKpis = spec?.hero_kpis || partialKpis;
  const displayedHitl = spec?.hitl_cards || partialHitl;
  const displayedJoins = spec?.join_topology || schemaInfo?.join_topology || [];
  const activeFilterChips = Object.entries(activeFilters).flatMap(([col, vals]) =>
    vals.map((val) => ({ col, val }))
  );

  return (
    <div className="min-h-screen bg-[#f8f7f3] text-[#171717]">
      <header className="sticky top-0 z-40 border-b border-[#d9d6d0]/80 bg-[#f8f7f3]/88 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3.5 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="inline-flex items-center gap-2 rounded-full border border-[#d9d6d0] bg-white px-3.5 py-1.5 text-xs font-semibold text-[#171717] shadow-[0_1px_2px_rgb(60_50_40/0.04)] transition-colors hover:border-[#4f46e5] hover:text-[#4f46e5]"
            >
              <Home className="h-3.5 w-3.5 text-[#4f46e5]" />
              Home
            </Link>
            <div className="hidden items-center gap-2 text-sm font-semibold tracking-tight sm:flex">
              <Sparkles className="h-4 w-4 text-[#4f46e5]" />
              <span>
                SYNTRA
              </span>
              <span className="text-[#d9d6d0]">/</span>
              <span className="text-xs font-medium text-[#74716c]">Analytics Results</span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {spec?.domain && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[#d9d6d0] bg-white px-3 py-1 text-[11px] font-medium text-[#171717]">
                <Database className="h-3 w-3 text-[#4f46e5]" />
                {spec.domain.replace(/_/g, " ")}
              </span>
            )}
            {spec && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[#d9d6d0] bg-white px-3 py-1 text-[11px] font-medium text-[#74716c] tabular-nums">
                {Object.keys(spec.table_row_counts).length} Table(s) ·{" "}
                {spec.total_rows.toLocaleString()} Rows
              </span>
            )}
            {activeFilterChips.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  void handleResetAllFilters();
                }}
                className="cursor-pointer rounded-full border border-[#4f46e5]/40 bg-[#4f46e5]/10 px-3 py-1 text-[11px] font-semibold text-[#3730a3] transition-colors hover:bg-[#4f46e5]/20"
              >
                {activeFilterChips.map((c) => `${c.col}: ${c.val}`).join(" · ")} ×
              </button>
            )}
          </div>
        </div>
      </header>

      {error && !spec && (
        <div className="mx-auto max-w-3xl px-4 py-16">
          <div className="rounded-3xl border border-[#d9d6d0] bg-white p-8 text-center shadow-[0_14px_34px_-18px_rgb(90_78_62/0.25)]">
            <h1 className="text-lg font-semibold text-[#171717]">
              {isSessionExpiredError(error)
                ? "Session Cache Expired (1-Hour TTL)"
                : "Analysis Session Unavailable"}
            </h1>
            <p className="mt-2 text-sm text-[#74716c]">{error}</p>
            <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
              <button
                type="button"
                onClick={() => {
                  void loadSession(sessionId);
                }}
                className="inline-flex cursor-pointer items-center gap-2 rounded-full border border-[#d9d6d0] bg-white px-4 py-2.5 text-sm font-medium text-[#171717] hover:border-[#4f46e5]"
              >
                <RotateCcw className="h-4 w-4" />
                Retry Load
              </button>
              <Link
                href="/"
                className="inline-flex items-center gap-2 rounded-full bg-[#4f46e5] px-5 py-2.5 text-sm font-medium text-white shadow-[0_10px_22px_-12px_rgb(79_70_229/0.7)] hover:bg-[#4338ca]"
              >
                <ArrowLeft className="h-4 w-4" />
                Back to Dataset Uploader
              </Link>
            </div>
          </div>
        </div>
      )}

      {!spec && !error && (
        <div className="mx-auto flex max-w-7xl items-center justify-center gap-3 px-4 py-24 text-sm font-medium text-[#74716c]">
          <Loader2 className="h-5 w-5 animate-spin text-[#4f46e5]" />
          Loading verified analytics workspace for session {sessionId}...
        </div>
      )}

      {spec && (
        <GlassyDashboard
          workspaceName="SYNTRA"
          panelFrost={14}
          initialTheme="light"
          stage={stage}
          spec={spec}
          partialKpis={displayedKpis}
          partialHitl={displayedHitl}
          schemaDomain={schemaInfo?.domain}
          schemaJoins={displayedJoins}
          confidenceScore={confidenceScore}
          isMutating={isMutating}
          activeFilters={activeFilters}
          dateRange={dateSlice}
          persistedTurns={conversationTurns}
          onSendFeedback={sendFeedback}
          onResolveHitl={resolveHitlCard}
          onPreviewRepair={previewRepair}
          onUndoRepair={undoRepair}
          onOverrideSchema={overrideSchema}
          onReviewAiProposal={reviewAiProposal}
          onRefreshAiProposals={refreshAiProposals}
          getReportUrl={getReportUrl}
          onSliceDashboard={async (filters) => {
            const nextFilters: Record<string, string[]> = {};
            for (const [k, v] of Object.entries(filters)) {
              if (v) nextFilters[k] = [v];
            }
            setActiveFilters(nextFilters);
            syncUrlSlice(nextFilters, dateSlice);
            await sliceDashboard({
              ...dateSlice,
              filters: nextFilters,
            });
          }}
          onPeriodSlice={async (startDate, endDate) => {
            const nextRange = { start_date: startDate, end_date: endDate };
            setDateSlice(nextRange);
            syncUrlSlice(activeFilters, nextRange);
            await sliceDashboard({
              ...nextRange,
              filters: activeFilters,
            });
          }}
          onResetAllFilters={handleResetAllFilters}
          onAskAnalyst={askAnalyst}
        />
      )}
    </div>
  );
}

export default function ResultsPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center gap-3 bg-[#f8f7f3] text-sm font-medium text-[#74716c]">
          <Loader2 className="h-5 w-5 animate-spin text-[#4f46e5]" />
          Preparing analytics workspace...
        </div>
      }
    >
      <ResultsWorkspace />
    </Suspense>
  );
}
