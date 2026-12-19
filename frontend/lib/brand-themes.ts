import type { ChartSpec, DashboardSpec, PrimitiveValue } from "./types";

export type BrandThemeId =
  | "emerald_botanical"
  | "executive_indigo"
  | "ocean_teal"
  | "warm_espresso"
  | "royal_slate";

export type CrestIconId =
  | "coffee"
  | "shopping"
  | "layers"
  | "truck"
  | "finance"
  | "sparkles";

export interface BrandPalette {
  id: BrandThemeId;
  name: string;
  accentHex: string;
  mutedHex: string;
  paletteSeries: string[];
  medallionBgLight: string;
  medallionBgDark: string;
  bgTintLight: string;
  bgTintDark: string;
}

export interface BrandPersona {
  title: string;
  tagline: string;
  badge: string;
  spotlightHeading: string;
  crestIcon: CrestIconId;
  palette: BrandPalette;
}

export interface BrandCustomizationOverride {
  title?: string;
  tagline?: string;
  themeId?: BrandThemeId;
}

export interface SpotlightItem {
  rank: number;
  label: string;
  valueFormatted: string;
  valueRaw: number;
  sharePct: number;
  dimensionCol?: string | null;
  metricLabel: string;
}

export const BRAND_PALETTES: Record<BrandThemeId, BrandPalette> = {
  emerald_botanical: {
    id: "emerald_botanical",
    name: "Botanical Emerald",
    accentHex: "#006241",
    mutedHex: "#7aa896",
    paletteSeries: ["#006241", "#2b8265", "#5fa38b", "#8ec0ae", "#bfd9cf"],
    medallionBgLight: "rgba(0, 98, 65, 0.11)",
    medallionBgDark: "rgba(52, 211, 153, 0.16)",
    bgTintLight: "rgba(0, 98, 65, 0.08)",
    bgTintDark: "rgba(16, 185, 129, 0.13)",
  },
  executive_indigo: {
    id: "executive_indigo",
    name: "Executive Indigo",
    accentHex: "#4338ca",
    mutedHex: "#8c92e8",
    paletteSeries: ["#4338ca", "#6366f1", "#818cf8", "#a5b4fc", "#c7d2fe"],
    medallionBgLight: "rgba(67, 56, 202, 0.10)",
    medallionBgDark: "rgba(129, 140, 248, 0.16)",
    bgTintLight: "rgba(79, 70, 229, 0.09)",
    bgTintDark: "rgba(99, 102, 241, 0.14)",
  },
  ocean_teal: {
    id: "ocean_teal",
    name: "Ocean Teal",
    accentHex: "#0f766e",
    mutedHex: "#69b0a9",
    paletteSeries: ["#0f766e", "#149188", "#45aca3", "#7ec8c1", "#b5e0dc"],
    medallionBgLight: "rgba(15, 118, 110, 0.11)",
    medallionBgDark: "rgba(45, 212, 191, 0.15)",
    bgTintLight: "rgba(15, 118, 110, 0.08)",
    bgTintDark: "rgba(20, 184, 166, 0.13)",
  },
  warm_espresso: {
    id: "warm_espresso",
    name: "Warm Espresso",
    accentHex: "#7c2d12",
    mutedHex: "#c28e67",
    paletteSeries: ["#7c2d12", "#9a441e", "#b96d44", "#cf9978", "#e5c5b0"],
    medallionBgLight: "rgba(124, 45, 18, 0.10)",
    medallionBgDark: "rgba(251, 146, 60, 0.16)",
    bgTintLight: "rgba(146, 64, 14, 0.08)",
    bgTintDark: "rgba(217, 119, 6, 0.12)",
  },
  royal_slate: {
    id: "royal_slate",
    name: "Royal Cobalt",
    accentHex: "#1d4ed8",
    mutedHex: "#7ba4ee",
    paletteSeries: ["#1d4ed8", "#3b82f6", "#60a5fa", "#93c5fd", "#bfdbfe"],
    medallionBgLight: "rgba(29, 78, 216, 0.10)",
    medallionBgDark: "rgba(96, 165, 250, 0.16)",
    bgTintLight: "rgba(29, 78, 216, 0.08)",
    bgTintDark: "rgba(59, 130, 246, 0.13)",
  },
};

function cleanTableLabel(raw: string): string {
  return raw
    .replace(/[_-]+/g, " ")
    .replace(/\bdirty\b/gi, "")
    .replace(/\bcsv\b|\bxlsx\b/gi, "")
    .trim()
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function deriveDatasetBrandPersona(
  spec?: DashboardSpec | null,
  custom?: BrandCustomizationOverride | null
): BrandPersona {
  const tableNames = Object.keys(spec?.table_row_counts || {});
  const primaryTableRaw = spec?.hero_kpis?.[0]?.table_name || tableNames[0] || "Workspace";
  const primaryTable = cleanTableLabel(primaryTableRaw) || "Workspace";

  const colNames = Object.values(spec?.table_schemas || {})
    .flat()
    .map((c) => c.name.toLowerCase());
  const dimText = Object.entries(spec?.dimension_values || {})
    .flatMap(([k, vals]) => [k, ...vals.slice(0, 10)])
    .join(" ")
    .toLowerCase();
  const corpus = [
    primaryTableRaw.toLowerCase(),
    ...tableNames.map((t) => t.toLowerCase()),
    ...colNames,
    dimText,
    (spec?.objective || "").toLowerCase(),
  ]
    .join(" ")
    .replace(/[_-]+/g, " ");

  const domain = (spec?.domain || "").toUpperCase();
  const kpiNames = (spec?.hero_kpis || []).slice(0, 3).map((k) => k.display_name);
  const kpiPhrase = kpiNames.length > 0 ? kpiNames.join(", ") : "Core Metrics";

  let autoTitle = `${primaryTable} Intelligence`;
  let autoTagline = `Tracking ${kpiPhrase} across ${spec?.total_rows?.toLocaleString() || "verified"} records.`;
  let autoBadge = domain.replace(/_/g, " ") || "AUTONOMOUS BI";
  let spotlightHeading = "Top 5 Performing Segments";
  let crestIcon: CrestIconId = "sparkles";
  let defaultTheme: BrandThemeId = "emerald_botanical";

  if (
    /\b(starbucks|coffee|espresso|beverage|caffeine|calories|sugar|latte|frappuccino|menu|cafe|tea|drink)\b/.test(
      corpus
    )
  ) {
    const isStarbucks = corpus.includes("starbucks");
    autoTitle = isStarbucks
      ? "STARBUCKS · Menu & Nutrition"
      : `${primaryTable} · Beverage Intelligence`;
    autoTagline = "Brewing Insights. Tracking Category & Mix Drivers.";
    autoBadge = "FOOD & BEVERAGE";
    spotlightHeading = `Top 5 Spotlight · ${kpiNames[0] || "Category Leaders"}`;
    crestIcon = "coffee";
    defaultTheme = "emerald_botanical";
  } else if (
    domain.includes("LOGISTICS") ||
    /\b(carrier|shipment|freight|delivery|distance_km|warehouse|fleet)\b/.test(corpus)
  ) {
    autoTitle = `${primaryTable} · Fleet Command`;
    autoTagline = "Unit Economics. Carrier Reliability. Route Flow.";
    autoBadge = "OPERATIONS & LOGISTICS";
    spotlightHeading = `Top 5 Carriers & Lanes · ${kpiNames[0] || "Cost"}`;
    crestIcon = "truck";
    defaultTheme = "ocean_teal";
  } else if (
    domain.includes("SAAS") ||
    /\b(mrr|arr|subscription|deal_amount|pipeline|churn|account_id)\b/.test(corpus)
  ) {
    autoTitle = `${primaryTable} · Revenue Command`;
    autoTagline = "Pipeline Velocity. Recurring Margin. Verified Drivers.";
    autoBadge = "B2B SAAS";
    spotlightHeading = `Top 5 Pipeline Segments · ${kpiNames[0] || "MRR"}`;
    crestIcon = "layers";
    defaultTheme = "executive_indigo";
  } else if (
    domain.includes("FINANCE") ||
    /\b(ledger|expense|gl_|balance|budget|ebitda|cashflow|invoice)\b/.test(corpus)
  ) {
    autoTitle = `${primaryTable} · Financial Pulse`;
    autoTagline = "Reconciling Margin, Spend Discipline & Cash Flow.";
    autoBadge = "FINANCE";
    spotlightHeading = `Top 5 Accounts · ${kpiNames[0] || "Value"}`;
    crestIcon = "finance";
    defaultTheme = "warm_espresso";
  } else if (
    domain.includes("ECOMMERCE") ||
    domain.includes("RETAIL") ||
    /\b(order|sku|product|category|sales|gross_revenue|region)\b/.test(corpus)
  ) {
    autoTitle = `${primaryTable} · Executive Pulse`;
    autoTagline = `Tracking ${kpiPhrase} & Regional Performance.`;
    autoBadge = "COMMERCE & RETAIL";
    spotlightHeading = `Top 5 Highest Performers · ${kpiNames[0] || "Volume"}`;
    crestIcon = "shopping";
    defaultTheme = "emerald_botanical";
  } else {
    defaultTheme = "royal_slate";
  }

  const chosenThemeId =
    custom?.themeId && BRAND_PALETTES[custom.themeId] ? custom.themeId : defaultTheme;

  const aiProps = spec?.ai_proposals;
  const approvedAiTitle =
    aiProps?.titles_status === "approved" && aiProps.brand_title ? aiProps.brand_title : undefined;
  const approvedAiTagline =
    aiProps?.titles_status === "approved" && aiProps.brand_tagline
      ? aiProps.brand_tagline
      : undefined;

  return {
    title: custom?.title?.trim() || approvedAiTitle || autoTitle,
    tagline: custom?.tagline?.trim() || approvedAiTagline || autoTagline,
    badge: autoBadge,
    spotlightHeading,
    crestIcon,
    palette: BRAND_PALETTES[chosenThemeId],
  };
}

function extractNumeric(val: PrimitiveValue | { name: string; value: number | [number, number] } | null): number {
  if (typeof val === "number") return val;
  if (val && typeof val === "object" && "value" in val) {
    return Array.isArray(val.value) ? Number(val.value[1] ?? 0) : Number(val.value ?? 0);
  }
  return 0;
}

function formatSpotlightValue(val: number, formatType?: string | null): string {
  if (formatType === "CURRENCY") {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: "USD",
      maximumFractionDigits: Math.abs(val) < 100 ? 2 : 0,
    }).format(val);
  }
  if (formatType === "PERCENTAGE") {
    return `${val.toFixed(1)}%`;
  }
  if (Math.abs(val) >= 1000) {
    return new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 }).format(val);
  }
  return Number.isInteger(val) ? String(val) : val.toFixed(2);
}

export function extractTopSpotlightItems(spec?: DashboardSpec | null): SpotlightItem[] {
  if (!spec?.charts?.length) return [];
  const candidates = spec.charts.filter(
    (c) =>
      (c.chart_type === "pareto_bar" ||
        c.chart_type === "comparative_bar" ||
        c.chart_type === "donut") &&
      c.categories.length >= 2 &&
      c.series.length > 0
  );
  if (candidates.length === 0) return [];

  // Prefer horizontal pareto / product / category chart with >= 3 items
  const preferred =
    candidates.find(
      (c) =>
        c.categories.length >= 3 &&
        /(product|category|item|beverage|sku|carrier|rep|account|country|channel)/i.test(
          `${c.dimension_col || ""} ${c.title}`
        )
    ) ||
    candidates.find((c) => c.categories.length >= 3) ||
    candidates[0];

  const dataArr = preferred.series[0]?.data || [];
  const pairs = preferred.categories
    .map((label, idx) => ({
      label,
      val: extractNumeric(dataArr[idx] ?? null),
    }))
    .filter((p) => p.label && p.label !== "Other");

  pairs.sort((a, b) => b.val - a.val);
  const totalSum = pairs.reduce((acc, p) => acc + Math.max(0, p.val), 0) || 1;

  return pairs.slice(0, 5).map((p, idx) => ({
    rank: idx + 1,
    label: p.label,
    valueRaw: p.val,
    valueFormatted: formatSpotlightValue(p.val, preferred.format_type),
    sharePct: Math.round((Math.max(0, p.val) / totalSum) * 1000) / 10,
    dimensionCol: preferred.dimension_col,
    metricLabel: preferred.series[0]?.name || preferred.y_label || "Value",
  }));
}

export function pickExecutiveCharts(charts: ChartSpec[]): {
  trendChart?: ChartSpec;
  leaderBarChart?: ChartSpec;
  shareDonutChart?: ChartSpec;
  secondaryBarChart?: ChartSpec;
} {
  const trendChart = charts.find((c) => c.chart_type === "trajectory_forecast");
  const bars = charts.filter(
    (c) =>
      c.chart_type === "comparative_bar" ||
      c.chart_type === "pareto_bar" ||
      c.chart_type === "geo_hierarchy" ||
      c.chart_type === "hourly_bar"
  );
  const donuts = charts.filter((c) => c.chart_type === "donut");

  const leaderBarChart = bars[0];
  const shareDonutChart = donuts[0] || bars[1];
  const secondaryBarChart =
    bars.find((b) => b.chart_id !== leaderBarChart?.chart_id && b.chart_id !== shareDonutChart?.chart_id) ||
    charts.find(
      (c) =>
        c.chart_id !== trendChart?.chart_id &&
        c.chart_id !== leaderBarChart?.chart_id &&
        c.chart_id !== shareDonutChart?.chart_id
    );

  return {
    trendChart,
    leaderBarChart,
    shareDonutChart,
    secondaryBarChart,
  };
}
