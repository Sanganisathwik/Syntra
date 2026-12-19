/**
 * Zero-Server-Trust Client-Side CSV/TSV Profiler (Phase 4).
 * Computes schema contracts, weighted KPIs, and multi-dimensional breakdowns
 * 100% locally in the browser without uploading raw rows to the server.
 */

import type { ChartSpec, ColumnProfileSpec, DashboardSpec, HeroKPI } from "@/lib/types";

function splitCsvLine(line: string, delimiter: string): string[] {
  const out: string[] = [];
  let curr = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        curr += '"';
        i += 1;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (ch === delimiter && !inQuotes) {
      out.push(curr.trim());
      curr = "";
    } else {
      curr += ch;
    }
  }
  out.push(curr.trim());
  return out;
}

function detectDelimiter(headerLine: string): string {
  const candidates = [",", "\t", ";", "|"];
  let best = ",";
  let bestCount = 0;
  for (const d of candidates) {
    const c = headerLine.split(d).length - 1;
    if (c > bestCount) {
      bestCount = c;
      best = d;
    }
  }
  return best;
}

function parseNumeric(val: string): number | null {
  const cleaned = val.replace(/[$,€£₹\s,]/g, "").replace(/%$/, "");
  if (!cleaned) return null;
  const n = Number(cleaned);
  return Number.isFinite(n) ? n : null;
}

export function buildLocalPrivacyDashboardSpec(
  csvText: string,
  tableName = "Local_Dataset"
): DashboardSpec {
  const lines = csvText.split(/\r?\n/).filter((l) => l.trim().length > 0);
  if (lines.length < 2) {
    throw new Error("CSV must contain a header row and at least one data row.");
  }

  const delimiter = detectDelimiter(lines[0]);
  const headers = splitCsvLine(lines[0], delimiter);
  const rows: Record<string, string>[] = [];

  for (let i = 1; i < lines.length; i += 1) {
    const cells = splitCsvLine(lines[i], delimiter);
    const rec: Record<string, string> = {};
    headers.forEach((h, idx) => {
      rec[h] = cells[idx] ?? "";
    });
    rows.push(rec);
  }

  const profiles: ColumnProfileSpec[] = [];
  const additiveCols: string[] = [];
  const intensiveCols: string[] = [];
  const dimCols: string[] = [];
  let dateCol: string | null = null;
  let pkCol: string | null = null;

  for (const col of headers) {
    const colLow = col.toLowerCase();
    const values = rows.map((r) => r[col]).filter((v) => v !== "" && v !== undefined);
    const uniqueCount = new Set(values).size;
    const uniquenessRatio = rows.length > 0 ? uniqueCount / rows.length : 0;
    const nullRatio = rows.length > 0 ? (rows.length - values.length) / rows.length : 0;

    if (/^(year|yr|quarter|qtr|month|time|hour)$/i.test(col.trim())) {
      dimCols.push(col);
      profiles.push({
        name: col,
        role: "DIMENSION",
        dtype: "category",
        uniqueness_ratio: Number(uniquenessRatio.toFixed(4)),
        null_ratio: Number(nullRatio.toFixed(4)),
        allowed_aggregations: ["COUNT", "COUNT_DISTINCT"],
      });
      continue;
    }

    if (/(date|timestamp|created_at|updated_at)/i.test(col) && !dateCol) {
      dateCol = col;
      profiles.push({
        name: col,
        role: "TIMESTAMP",
        dtype: "datetime",
        uniqueness_ratio: Number(uniquenessRatio.toFixed(4)),
        null_ratio: Number(nullRatio.toFixed(4)),
        allowed_aggregations: ["MIN", "MAX"],
      });
      continue;
    }

    if (/^(id|.*[\s_-]id|invoice[\s_-]?(no|id)?)$/i.test(col.trim()) && uniquenessRatio >= 0.9) {
      pkCol = pkCol || col;
      profiles.push({
        name: col,
        role: "PRIMARY_KEY",
        dtype: "string",
        uniqueness_ratio: Number(uniquenessRatio.toFixed(4)),
        null_ratio: Number(nullRatio.toFixed(4)),
        allowed_aggregations: ["COUNT_DISTINCT"],
      });
      continue;
    }

    const nums = values.map(parseNumeric).filter((n): n is number => n !== null);
    if (values.length > 0 && nums.length / values.length >= 0.8) {
      const isTaxAmount = /\b(tax|vat|gst|fee)\b/i.test(col) && !/\b(rate|pct|percent|percentage)\b/i.test(col);
      const isIntensive =
        !isTaxAmount &&
        /(rate|pct|percent|percentage|ratio|margin|unit[\s_-]?price|rating|discount)/i.test(colLow);
      if (isIntensive) {
        intensiveCols.push(col);
        profiles.push({
          name: col,
          role: "INTENSIVE_METRIC",
          dtype: "float64",
          uniqueness_ratio: Number(uniquenessRatio.toFixed(4)),
          null_ratio: Number(nullRatio.toFixed(4)),
          allowed_aggregations: ["WEIGHTED_AVG", "MEAN"],
        });
      } else {
        additiveCols.push(col);
        profiles.push({
          name: col,
          role: "ADDITIVE_METRIC",
          dtype: "float64",
          uniqueness_ratio: Number(uniquenessRatio.toFixed(4)),
          null_ratio: Number(nullRatio.toFixed(4)),
          allowed_aggregations: ["SUM", "MEAN", "MIN", "MAX"],
        });
      }
    } else {
      dimCols.push(col);
      profiles.push({
        name: col,
        role: "DIMENSION",
        dtype: "category",
        uniqueness_ratio: Number(uniquenessRatio.toFixed(4)),
        null_ratio: Number(nullRatio.toFixed(4)),
        allowed_aggregations: ["COUNT", "COUNT_DISTINCT"],
      });
    }
  }

  // Prioritize North Star additive column
  const sortedAdditive = [...additiveCols].sort((a, b) => {
    const score = (c: string) =>
      /\b(revenue|sales|total|gmv)\b/i.test(c) ? 3 : /\b(income|profit|cogs)\b/i.test(c) ? 2 : 1;
    return score(b) - score(a);
  });
  const northStar = sortedAdditive[0] || intensiveCols[0] || headers[0];
  const heroKpis: HeroKPI[] = [];

  for (const col of sortedAdditive) {
    const total = rows.reduce((acc, r) => acc + (parseNumeric(r[col]) ?? 0), 0);
    const isCurrency = /(revenue|sales|total|cogs|income|tax|price|amount|profit)/i.test(col);
    heroKpis.push({
      kpi_name: col,
      display_name: col,
      table_name: tableName,
      value_raw: Number(total.toFixed(2)),
      value_formatted: isCurrency
        ? `$${Math.round(total).toLocaleString()}`
        : Math.round(total).toLocaleString(),
      prev_formatted: "N/A",
      pct_change: null,
      delta_display: "Local Browser Compute",
      window_label: "",
      trend_dir: "NEUTRAL",
      role: col === northStar ? "NORTH_STAR" : "VOLUME",
      metric_type: "ADDITIVE",
      contract_badge: "SUM",
      format_type: isCurrency ? "CURRENCY" : "NUMBER",
      sparkline: [],
    });
  }

  for (const col of intensiveCols) {
    let sumWeighted = 0;
    let sumWeights = 0;
    for (const r of rows) {
      const val = parseNumeric(r[col]);
      const wt = northStar && northStar !== col ? parseNumeric(r[northStar]) ?? 1 : 1;
      if (val !== null) {
        sumWeighted += val * wt;
        sumWeights += wt;
      }
    }
    const wAvg = sumWeights > 0 ? sumWeighted / sumWeights : 0;
    const isPct = /(pct|percent|percentage|margin|rate)/i.test(col);
    const isCurrency = /(price|cac|ltv)/i.test(col);
    heroKpis.push({
      kpi_name: col,
      display_name: col,
      table_name: tableName,
      value_raw: Number(wAvg.toFixed(4)),
      value_formatted: isPct
        ? `${(Math.abs(wAvg) <= 1 ? wAvg * 100 : wAvg).toFixed(1)}%`
        : isCurrency
        ? `$${wAvg.toFixed(2)}`
        : wAvg.toFixed(2),
      prev_formatted: "N/A",
      pct_change: null,
      delta_display: "Local Browser Compute",
      window_label: "",
      trend_dir: "NEUTRAL",
      role: "EFFICIENCY",
      metric_type: "INTENSIVE",
      contract_badge: "WEIGHTED AVG",
      format_type: isPct ? "PERCENTAGE" : isCurrency ? "CURRENCY" : "NUMBER",
      sparkline: [],
    });
  }

  const charts: ChartSpec[] = [];
  const dimensionValues: Record<string, string[]> = {};
  for (const dim of dimCols.slice(0, 8)) {
    const groups = new Map<string, number>();
    for (const r of rows) {
      const key = r[dim] || "Unknown";
      const val = parseNumeric(r[northStar]) ?? 0;
      groups.set(key, (groups.get(key) ?? 0) + val);
    }
    const entries = Array.from(groups.entries()).sort((a, b) => b[1] - a[1]);
    dimensionValues[dim] = entries.map((e) => e[0]).slice(0, 25);
    if (entries.length >= 2 && entries.length <= 20) {
      charts.push({
        chart_id: `local_${dim}`,
        chart_type: "pareto_bar",
        title: `${northStar} by ${dim}`,
        subtitle: "Computed 100% locally in browser (zero raw rows sent)",
        x_label: dim,
        y_label: northStar,
        categories: entries.slice(0, 10).map((e) => e[0]),
        series: [
          {
            name: northStar,
            type: "bar",
            data: entries.slice(0, 10).map((e) => Number(e[1].toFixed(2))),
          },
        ],
        anomalies: [],
        dimension_col: dim,
        metric_col: northStar,
        format_type: heroKpis[0]?.format_type || "NUMBER",
      });
    }
  }

  return {
    session_id: `local_${Date.now().toString(36)}`,
    domain: "LOCAL_PRIVACY_MODE",
    domain_confidence: 1.0,
    confidence_score: 0.95,
    is_autonomous: true,
    total_rows: rows.length,
    table_row_counts: { [tableName]: rows.length },
    hero_kpis: heroKpis.slice(0, 12),
    charts,
    hitl_cards: [],
    join_topology: [],
    table_schemas: { [tableName]: profiles },
    dimension_values: dimensionValues,
    preview_rows: { [tableName]: rows.slice(0, 50) },
  };
}
