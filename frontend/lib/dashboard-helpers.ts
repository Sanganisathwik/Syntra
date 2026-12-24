import type { HeroKPI, LastRepairDiff, MathProvenance, RepairKpiDiff } from "./types";

export interface GoalPacingResult {
  gap: number;
  requiredDailyRate: number;
  projectedTotal: number;
  onTrack: boolean;
  estimatedDaysAtCurrentFlow: number | null;
}

export function computeGoalPacing(
  currentTotal: number,
  dailyAvgRate: number,
  recentDailyRate: number,
  targetAmount: number,
  deadlineDays: number
): GoalPacingResult {
  const safeDays = Math.max(1, Math.round(deadlineDays));
  const safeTarget = Math.max(0, targetAmount);
  const gap = Math.max(0, safeTarget - currentTotal);
  const requiredDailyRate = gap / safeDays;
  const activeRate = recentDailyRate > 0 ? recentDailyRate : dailyAvgRate;
  const projectedTotal = currentTotal + activeRate * safeDays;
  const onTrack = projectedTotal >= safeTarget;
  const estimatedDaysAtCurrentFlow =
    gap === 0 ? 0 : activeRate > 0 ? Math.ceil(gap / activeRate) : null;
  return {
    gap,
    requiredDailyRate,
    projectedTotal,
    onTrack,
    estimatedDaysAtCurrentFlow,
  };
}

export function shiftIsoDate(isoDate: string, deltaDays: number): string {
  const [y, m, d] = isoDate.split("-").map(Number);
  const dt = new Date(Date.UTC(y, (m || 1) - 1, d || 1));
  dt.setUTCDate(dt.getUTCDate() + deltaDays);
  return dt.toISOString().slice(0, 10);
}

export function buildReportExportUrl(
  apiBaseUrl: string,
  sessionId: string,
  format: "markdown" | "xlsx" | "json" | "pdf" = "markdown",
  filters?: Record<string, string[]>,
  dateRange?: { start_date?: string; end_date?: string }
): string {
  if (!sessionId) return "";
  const params = new URLSearchParams({ format });
  if (filters && Object.keys(filters).length > 0) {
    params.set("filters_json", JSON.stringify(filters));
  }
  if (dateRange?.start_date) {
    params.set("start_date", dateRange.start_date);
  }
  if (dateRange?.end_date) {
    params.set("end_date", dateRange.end_date);
  }
  return `${apiBaseUrl}/api/v1/session/${sessionId}/report?${params.toString()}`;
}

export function formatMathProvenanceSummary(prov?: MathProvenance | null): string {
  if (!prov) return "Verified deterministic metric";
  const filterCount = Object.values(prov.active_filters || {}).flat().length;
  const filterLabel = filterCount > 0 ? `${filterCount} filter(s)` : "all records";
  return `${prov.formula} across ${prov.rows_used} row(s) (${filterLabel}, ${prov.date_window})`;
}

export function selectFindingCopy(
  finding: { evidence: string; plain_summary?: string | null },
  plainLanguage: boolean
): string {
  return plainLanguage ? finding.plain_summary || finding.evidence : finding.evidence;
}

export function shouldShowTechnicalDetails(executiveMode: boolean): boolean {
  return !executiveMode;
}

export function formatKpiTooltipText(
  kpi: Pick<HeroKPI, "display_name" | "contract_badge" | "math_provenance">
): string {
  const prov = kpi.math_provenance;
  if (!prov) {
    return `${kpi.display_name} · ${kpi.contract_badge}`;
  }
  const parts = [
    `Formula: ${prov.formula}`,
    `Rows: ${prov.rows_used.toLocaleString()}`,
    `Window: ${prov.date_window}`,
  ];
  const filterCount = Object.values(prov.active_filters || {}).flat().length;
  if (filterCount > 0) parts.push(`${filterCount} active filter(s)`);
  if (prov.applied_repairs?.length) parts.push(`Repairs: ${prov.applied_repairs.length}`);
  return parts.join(" · ");
}

function formatDiffNumber(val: number, formatType: string): string {
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  if (formatType === "percent") return `${val.toFixed(1)}%`;
  const prefix = formatType === "currency" ? "$" : "";
  if (abs >= 1_000_000) return `${sign}${prefix}${(abs / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `${sign}${prefix}${Math.round(abs).toLocaleString("en-US")}`;
  return `${sign}${prefix}${Number.isInteger(abs) ? abs : abs.toFixed(1)}`;
}

export interface FormattedRepairKpiItem {
  name: string;
  beforeText: string;
  afterText: string;
  deltaText: string;
  positive: boolean;
}

export interface FormattedRepairDiffBanner {
  title: string;
  actionLabel: string;
  isReverted: boolean;
  confidenceText: string;
  rowsText: string;
  kpiItems: FormattedRepairKpiItem[];
}

export function formatRepairDiffBanner(
  diff?: LastRepairDiff | null
): FormattedRepairDiffBanner | null {
  if (!diff) return null;
  const confSign = diff.confidence_delta_pct >= 0 ? "+" : "";
  const rowDeltaStr =
    diff.row_delta === 0
      ? "rows unchanged"
      : `${diff.row_delta > 0 ? "+" : ""}${diff.row_delta.toLocaleString()} rows`;
  const kpiItems: FormattedRepairKpiItem[] = (diff.kpi_diffs || []).map((k: RepairKpiDiff) => {
    const deltaSign = k.delta >= 0 ? "+" : "";
    const pctPart =
      typeof k.delta_pct === "number"
        ? ` (${k.delta_pct >= 0 ? "+" : ""}${k.delta_pct.toFixed(1)}%)`
        : "";
    return {
      name: k.name,
      beforeText: formatDiffNumber(k.before, k.format_type),
      afterText: formatDiffNumber(k.after, k.format_type),
      deltaText: `${deltaSign}${formatDiffNumber(k.delta, k.format_type)}${pctPart}`,
      positive: k.delta >= 0,
    };
  });
  return {
    title: diff.card_title,
    actionLabel: diff.action_label,
    isReverted: diff.action_type === "reverted",
    confidenceText: `Confidence ${diff.confidence_before_pct}% → ${diff.confidence_after_pct}% (${confSign}${diff.confidence_delta_pct}%)`,
    rowsText: `${diff.rows_before.toLocaleString()} → ${diff.rows_after.toLocaleString()} (${rowDeltaStr})`,
    kpiItems,
  };
}

export function sanitizeCsvCell(value: unknown): string {
  if (value === null || value === undefined) return '""';
  let str = String(value);
  if (typeof value === "string" && /^[=+\-@\t\r]/.test(str)) {
    str = `'${str}`;
  }
  return `"${str.replace(/"/g, '""')}"`;
}

export function isSessionExpiredError(message?: string | null): boolean {
  if (!message) return false;
  return /\b(404|not found|expired|ttl)\b/i.test(message);
}

export function serializeSliceQueryParams(
  filters: Record<string, string[]>,
  dateRange?: { start_date?: string; end_date?: string }
): string {
  const params = new URLSearchParams();
  const cleanFilters: Record<string, string[]> = {};
  for (const [k, vals] of Object.entries(filters || {})) {
    if (vals && vals.length > 0) cleanFilters[k] = vals;
  }
  if (Object.keys(cleanFilters).length > 0) {
    params.set("filters", JSON.stringify(cleanFilters));
  }
  if (dateRange?.start_date) params.set("start", dateRange.start_date);
  if (dateRange?.end_date) params.set("end", dateRange.end_date);
  return params.toString();
}

export function parseSliceQueryParams(search: string): {
  filters: Record<string, string[]>;
  dateRange: { start_date?: string; end_date?: string };
} {
  const params = new URLSearchParams(search.startsWith("?") ? search.slice(1) : search);
  let filters: Record<string, string[]> = {};
  const rawFilters = params.get("filters");
  if (rawFilters) {
    try {
      const parsed = JSON.parse(rawFilters);
      if (parsed && typeof parsed === "object") filters = parsed;
    } catch {
      filters = {};
    }
  }
  const start_date = params.get("start") || undefined;
  const end_date = params.get("end") || undefined;
  return { filters, dateRange: { start_date, end_date } };
}
