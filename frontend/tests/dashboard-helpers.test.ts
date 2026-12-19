import test from "node:test";
import assert from "node:assert/strict";
import {
  buildReportExportUrl,
  computeGoalPacing,
  formatKpiTooltipText,
  formatMathProvenanceSummary,
  formatRepairDiffBanner,
  isSessionExpiredError,
  parseSliceQueryParams,
  sanitizeCsvCell,
  selectFindingCopy,
  serializeSliceQueryParams,
  shiftIsoDate,
  shouldShowTechnicalDetails,
} from "../lib/dashboard-helpers";
import {
  deriveDatasetBrandPersona,
  extractTopSpotlightItems,
  pickExecutiveCharts,
} from "../lib/brand-themes";
import type { DashboardSpec } from "../lib/types";

test("computeGoalPacing detects on-track and off-track user targets", () => {
  const onTrack = computeGoalPacing(600000, 10000, 15000, 900000, 30);
  assert.equal(onTrack.onTrack, true);
  assert.equal(onTrack.gap, 300000);
  assert.equal(onTrack.requiredDailyRate, 10000);
  assert.equal(onTrack.estimatedDaysAtCurrentFlow, 20);

  const offTrack = computeGoalPacing(200000, 5000, 4000, 1000000, 30);
  assert.equal(offTrack.onTrack, false);
  assert.equal(offTrack.estimatedDaysAtCurrentFlow, 200);
});

test("shiftIsoDate shifts calendar days deterministically across month bounds", () => {
  assert.equal(shiftIsoDate("2026-03-01", -1), "2026-02-28");
  assert.equal(shiftIsoDate("2026-10-10", -6), "2026-10-04");
});

test("buildReportExportUrl preserves active filters and date ranges", () => {
  const url = buildReportExportUrl(
    "http://localhost:8000",
    "sess_abc",
    "xlsx",
    { Region: ["North America"] },
    { start_date: "2026-09-01", end_date: "2026-10-10" }
  );
  assert.ok(url.includes("format=xlsx"));
  assert.ok(url.includes("filters_json="));
  assert.ok(url.includes("North+America"));
  assert.ok(url.includes("start_date=2026-09-01"));
  assert.ok(url.includes("end_date=2026-10-10"));
});

test("formatMathProvenanceSummary and selectFindingCopy format Release 1 metadata", () => {
  const summary = formatMathProvenanceSummary({
    formula: "SUM(Gross_Revenue_USD)",
    sql_preview: 'SELECT SUM("Gross_Revenue_USD") FROM "Orders"',
    rows_used: 28,
    date_window: "2026-08-02 to 2026-10-10",
    source_columns: ["Gross_Revenue_USD"],
    applied_repairs: ["Filled 1 null cost"],
    active_filters: { Region: ["EMEA"] },
  });
  assert.ok(summary.includes("SUM(Gross_Revenue_USD)"));
  assert.ok(summary.includes("28 row(s)"));
  assert.ok(summary.includes("1 filter(s)"));

  const plain = selectFindingCopy(
    { evidence: "Kruskal-Wallis H=14.2, p=0.002, Eta^2=0.41", plain_summary: "Revenue differs clearly across regions." },
    true
  );
  assert.equal(plain, "Revenue differs clearly across regions.");
  const tech = selectFindingCopy(
    { evidence: "Kruskal-Wallis H=14.2, p=0.002, Eta^2=0.41", plain_summary: "Revenue differs clearly across regions." },
    false
  );
  assert.ok(tech.includes("Eta^2"));
});

test("deriveDatasetBrandPersona tailors beverage, SaaS, and custom overrides", () => {
  const starbucksSpec: DashboardSpec = {
    session_id: "s1",
    domain: "ECOMMERCE_RETAIL",
    domain_confidence: 0.9,
    confidence_score: 0.95,
    is_autonomous: true,
    total_rows: 242,
    table_row_counts: { starbucks_menu: 242 },
    hero_kpis: [],
    charts: [
      {
        chart_id: "c_bar",
        chart_type: "pareto_bar",
        title: "Caffeine by Category",
        subtitle: "",
        x_label: "Category",
        y_label: "Caffeine",
        categories: ["Coffee", "Espresso", "Frappuccino", "Tea", "Refresher"],
        series: [{ name: "Caffeine", type: "bar", data: [294, 122, 102, 70, 45] }],
        anomalies: [],
        dimension_col: "Beverage_category",
      },
      {
        chart_id: "c_donut",
        chart_type: "donut",
        title: "Share",
        subtitle: "",
        x_label: "Category",
        y_label: "Count",
        categories: ["Coffee", "Tea"],
        series: [{ name: "Count", type: "pie", data: [90, 50] }],
        anomalies: [],
      },
    ],
    hitl_cards: [],
    join_topology: [],
    table_schemas: {
      starbucks_menu: [
        { name: "Beverage_category", role: "DIMENSION", dtype: "str", uniqueness_ratio: 0.1, null_ratio: 0, allowed_aggregations: [] },
        { name: "Caffeine_mg", role: "ADDITIVE_METRIC", dtype: "float", uniqueness_ratio: 0.5, null_ratio: 0, allowed_aggregations: ["MEAN"] },
      ],
    },
    preview_rows: {},
  };

  const beveragePersona = deriveDatasetBrandPersona(starbucksSpec);
  assert.equal(beveragePersona.crestIcon, "coffee");
  assert.equal(beveragePersona.palette.id, "emerald_botanical");
  assert.ok(beveragePersona.title.includes("STARBUCKS"));

  const spotlight = extractTopSpotlightItems(starbucksSpec);
  assert.equal(spotlight.length, 5);
  assert.equal(spotlight[0].rank, 1);
  assert.equal(spotlight[0].label, "Coffee");

  const picked = pickExecutiveCharts(starbucksSpec.charts);
  assert.equal(picked.leaderBarChart?.chart_id, "c_bar");
  assert.equal(picked.shareDonutChart?.chart_id, "c_donut");

  const customPersona = deriveDatasetBrandPersona(starbucksSpec, {
    title: "My Custom Board",
    themeId: "warm_espresso",
  });
  assert.equal(customPersona.title, "My Custom Board");
  assert.equal(customPersona.palette.id, "warm_espresso");
});

test("formatKpiTooltipText, shouldShowTechnicalDetails, and formatRepairDiffBanner behave accurately", () => {
  assert.equal(shouldShowTechnicalDetails(true), false);
  assert.equal(shouldShowTechnicalDetails(false), true);

  const tooltip = formatKpiTooltipText({
    display_name: "Gross Revenue USD",
    contract_badge: "ADDITIVE",
    math_provenance: {
      formula: "SUM(Gross_Revenue_USD)",
      sql_preview: 'SELECT SUM("Gross_Revenue_USD") FROM "Orders"',
      rows_used: 32,
      date_window: "2026-08-02 to 2026-10-10",
      source_columns: ["Gross_Revenue_USD"],
      applied_repairs: ["Repaired ORD-1028 revenue"],
      active_filters: {},
    },
  });
  assert.ok(tooltip.includes("Formula: SUM(Gross_Revenue_USD)"));
  assert.ok(tooltip.includes("Rows: 32"));
  assert.ok(tooltip.includes("Repairs: 1"));

  const formatted = formatRepairDiffBanner({
    action_type: "applied",
    card_id: "card_1",
    card_title: "Formula Violation on ORD-1028",
    action_label: "Auto-recompute via Units * Price * (1 - Discount)",
    timestamp: "2026-12-18T10:00:00Z",
    confidence_before_pct: 70,
    confidence_after_pct: 95,
    confidence_delta_pct: 25,
    rows_before: 32,
    rows_after: 32,
    row_delta: 0,
    nulls_before: 2,
    nulls_after: 0,
    kpi_diffs: [
      {
        name: "Gross Revenue USD",
        format_type: "currency",
        before: 690197,
        after: 711077,
        delta: 20880,
        delta_pct: 3.03,
      },
    ],
  });
  assert.ok(formatted);
  assert.equal(formatted.confidenceText, "Confidence 70% → 95% (+25%)");
  assert.equal(formatted.kpiItems[0]?.beforeText, "$690,197");
  assert.equal(formatted.kpiItems[0]?.afterText, "$711,077");
  assert.ok(formatted.kpiItems[0]?.deltaText.includes("+$20,880"));
});

test("sanitizeCsvCell, isSessionExpiredError, and URL slice query helpers handle edge cases", () => {
  assert.equal(sanitizeCsvCell("=CMD()"), `"'=CMD()"`);
  assert.equal(sanitizeCsvCell("+1+1"), `"'+1+1"`);
  assert.equal(sanitizeCsvCell("@SUM(A1)"), `"'@SUM(A1)"`);
  assert.equal(sanitizeCsvCell(-42.5), `"-42.5"`);
  assert.equal(sanitizeCsvCell('Say "Hi"'), `"Say ""Hi"""`);

  assert.equal(isSessionExpiredError("Session 'abc' not found (404)"), true);
  assert.equal(isSessionExpiredError("Network unreachable"), false);

  const qs = serializeSliceQueryParams({ Region: ["EMEA"] }, { start_date: "2025-05-01", end_date: "2025-05-08" });
  const parsed = parseSliceQueryParams(`?${qs}`);
  assert.deepEqual(parsed.filters, { Region: ["EMEA"] });
  assert.equal(parsed.dateRange.start_date, "2025-05-01");
  assert.equal(parsed.dateRange.end_date, "2025-05-08");
});
