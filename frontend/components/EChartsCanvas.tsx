"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { Download } from "lucide-react";
import type { AnomalyMarker, ChartSpec } from "@/lib/types";

const ReactECharts = dynamic(() => import("echarts-for-react"), { ssr: false });

export interface CapturedChartSnapshot {
  chart_id: string;
  title: string;
  subtitle: string;
  data_url: string;
}

interface EChartInstanceLike {
  getDataURL?: (opts?: { type?: "png" | "jpeg" | "svg"; pixelRatio?: number; backgroundColor?: string }) => string;
  isDisposed?: () => boolean;
}

const CHART_SNAPSHOT_REGISTRY = new Map<string, () => CapturedChartSnapshot | null>();

export function captureDashboardCharts(): CapturedChartSnapshot[] {
  const snapshots: CapturedChartSnapshot[] = [];
  CHART_SNAPSHOT_REGISTRY.forEach((getter) => {
    try {
      const item = getter();
      if (item && item.data_url && item.data_url.startsWith("data:image/png;base64,")) {
        snapshots.push(item);
      }
    } catch {
      // Ignore disposed chart instances during navigation
    }
  });
  return snapshots.slice(0, 6);
}

export function downloadChartSnapshotPng(chartId: string, title: string): boolean {
  const getter = CHART_SNAPSHOT_REGISTRY.get(chartId);
  if (!getter) return false;
  const snap = getter();
  if (!snap?.data_url) return false;
  const link = document.createElement("a");
  link.href = snap.data_url;
  const safeName = title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "") || "chart";
  link.download = `verified-${safeName}.png`;
  link.click();
  return true;
}

function formatCompactTick(val: number, formatType?: string | null): string {
  const prefix = formatType === "CURRENCY" ? "$" : "";
  const suffix = formatType === "PERCENTAGE" ? "%" : "";
  const abs = Math.abs(val);
  if (abs >= 1_000_000) return `${prefix}${(val / 1_000_000).toFixed(1)}M${suffix}`;
  if (abs >= 1_000) return `${prefix}${(val / 1_000).toFixed(1)}k${suffix}`;
  return `${prefix}${Number.isInteger(val) ? val : val.toFixed(1)}${suffix}`;
}

function buildEChartsOption(
  spec: ChartSpec,
  theme: "light" | "dark",
  customPalette?: { paletteSeries?: string[]; accentHex?: string; mutedHex?: string; compact?: boolean }
) {
  const isDark = theme === "dark";
  const defaultPalette = isDark
    ? ["#14b8a6", "#94a3b8", "#64748b", "#38bdf8", "#475569"]
    : ["#0f766e", "#334155", "#64748b", "#94a3b8", "#cbd5e1"];
  const palette =
    customPalette?.paletteSeries && customPalette.paletteSeries.length > 0 && !isDark
      ? customPalette.paletteSeries
      : isDark && customPalette?.accentHex
      ? [customPalette.accentHex, "#94a3b8", "#64748b", "#38bdf8", "#475569"]
      : defaultPalette;
  const accentBar = customPalette?.accentHex || palette[0];
  const mutedBar = customPalette?.mutedHex || palette[2] || "#7aa896";
  const compact = Boolean(customPalette?.compact);
  const ink = isDark ? "#f8f5ef" : "#171717";
  const muted = isDark ? "#b7afa6" : "#67625c";
  const gridLine = isDark ? "rgba(248, 245, 239, 0.09)" : "rgba(23, 23, 23, 0.08)";
  const axisLine = isDark ? "rgba(248, 245, 239, 0.18)" : "rgba(23, 23, 23, 0.14)";
  const donutBorder = isDark ? "#181e2c" : "#ffffff";

  const tooltip = {
    backgroundColor: isDark ? "#131926" : "#ffffff",
    borderColor: isDark ? "rgba(255,255,255,0.16)" : "rgba(23,23,23,0.12)",
    borderWidth: 1,
    textStyle: { color: ink, fontSize: 12 },
    extraCssText: isDark
      ? "border-radius: 12px; box-shadow: 0 12px 30px rgba(0,0,0,0.45);"
      : "border-radius: 12px; box-shadow: 0 10px 28px rgba(60,48,36,0.14);",
  };

  if (spec.chart_type === "donut") {
    const items = spec.series[0]?.data || [];
    return {
      backgroundColor: "transparent",
      tooltip: {
        ...tooltip,
        trigger: "item",
        valueFormatter: (v: number) =>
          spec.format_type === "CURRENCY"
            ? `$${Number(v).toLocaleString()}`
            : spec.format_type === "PERCENTAGE"
            ? `${Number(v).toFixed(1)}%`
            : Number(v).toLocaleString(),
      },
      legend: {
        bottom: 4,
        icon: "circle",
        itemWidth: 8,
        itemHeight: 8,
        itemGap: 14,
        textStyle: { color: muted, fontSize: 11, fontWeight: 600 },
      },
      title: spec.total_badge
        ? {
            text: spec.total_badge,
            subtext: "Total",
            left: "center",
            top: "37%",
            textStyle: { color: ink, fontSize: 17, fontWeight: 800 },
            subtextStyle: { color: muted, fontSize: 10, fontWeight: 600 },
          }
        : undefined,
      series: [
        {
          name: spec.title,
          type: "pie",
          radius: ["56%", "78%"],
          center: ["50%", "44%"],
          itemStyle: { borderRadius: 6, borderColor: donutBorder, borderWidth: 2.5 },
          label: { show: false },
          emphasis: {
            scale: true,
            scaleSize: 5,
          },
          color: palette,
          data: items,
        },
      ],
    };
  }

  if (spec.chart_type === "pareto_bar") {
    const cap = compact ? 7 : spec.categories.length;
    const cats = [...spec.categories.slice(0, cap)].reverse();
    return {
      backgroundColor: "transparent",
      tooltip: {
        ...tooltip,
        trigger: "axis",
        axisPointer: { type: "shadow" },
        valueFormatter: (v: number) =>
          spec.format_type === "CURRENCY"
            ? `$${Number(v).toLocaleString()}`
            : spec.format_type === "PERCENTAGE"
            ? `${Number(v).toFixed(1)}%`
            : Number(v).toLocaleString(),
      },
      grid: { left: compact ? 96 : 114, right: 48, top: 12, bottom: 26 },
      xAxis: {
        type: "value",
        splitLine: { lineStyle: { color: gridLine, type: "dashed" } },
        axisLabel: {
          color: muted,
          fontSize: 10,
          formatter: (val: number) => formatCompactTick(val, spec.format_type),
        },
      },
      yAxis: {
        type: "category",
        data: cats,
        axisLine: { lineStyle: { color: axisLine } },
        axisTick: { show: false },
        axisLabel: {
          color: ink,
          fontSize: 10.5,
          fontWeight: 600,
          width: compact ? 88 : 104,
          overflow: "truncate",
        },
      },
      series: spec.series.map((s, idx) => {
        const revData = [...s.data.slice(0, cap)].reverse();
        const maxVal = revData.reduce<number>((m, d) => {
          const n = typeof d === "number" ? d : 0;
          return n > m ? n : m;
        }, -Infinity);
        return {
          name: s.name,
          type: "bar",
          barMaxWidth: 22,
          label: {
            show: spec.series.length === 1 && revData.length <= 10,
            position: "right",
            color: muted,
            fontSize: 10,
            fontWeight: 700,
            formatter: (p: { value?: number }) => formatCompactTick(Number(p.value ?? 0), spec.format_type),
          },
          itemStyle: {
            borderRadius: [0, 6, 6, 0],
            color:
              spec.series.length === 1
                ? (params: { value?: number }) =>
                    Number(params.value ?? 0) === maxVal ? accentBar : mutedBar
                : palette[idx % palette.length],
          },
          data: revData,
        };
      }),
    };
  }

  if (spec.chart_type === "hourly_bar") {
    const revSeries = spec.series[0];
    const txSeries = spec.series[1];
    return {
      backgroundColor: "transparent",
      tooltip: {
        ...tooltip,
        trigger: "axis",
        axisPointer: { type: "shadow" },
        valueFormatter: (v: number) =>
          spec.format_type === "CURRENCY"
            ? `$${Number(v).toLocaleString()}`
            : spec.format_type === "PERCENTAGE"
            ? `${Number(v).toFixed(1)}%`
            : Number(v).toLocaleString(),
      },
      legend: {
        bottom: 4,
        icon: "circle",
        itemWidth: 8,
        itemHeight: 8,
        itemGap: 16,
        textStyle: { color: muted, fontSize: 11, fontWeight: 600 },
      },
      grid: { left: 54, right: 48, top: 22, bottom: 48 },
      xAxis: {
        type: "category",
        data: spec.categories,
        axisLine: { lineStyle: { color: axisLine } },
        axisTick: { show: false },
        axisLabel: { color: muted, fontSize: 10.5, fontWeight: 600 },
      },
      yAxis: [
        {
          type: "value",
          name: revSeries?.name || "Value",
          nameTextStyle: { color: muted, fontSize: 10 },
          splitLine: { lineStyle: { color: gridLine, type: "dashed" } },
          axisLabel: {
            color: muted,
            fontSize: 10.5,
            formatter: (val: number) => formatCompactTick(val, spec.format_type),
          },
        },
        {
          type: "value",
          name: txSeries?.name || "Tx",
          nameTextStyle: { color: muted, fontSize: 10 },
          splitLine: { show: false },
          axisLabel: { color: muted, fontSize: 10.5 },
        },
      ],
      series: [
        ...(revSeries
          ? [
              {
                name: revSeries.name,
                type: "bar",
                barMaxWidth: 26,
                itemStyle: { borderRadius: [6, 6, 0, 0], color: palette[0] },
                data: revSeries.data,
              },
            ]
          : []),
        ...(txSeries
          ? [
              {
                name: txSeries.name,
                type: "line",
                yAxisIndex: 1,
                smooth: 0.3,
                symbolSize: 6,
                lineStyle: { width: 2.5, color: palette[1] },
                itemStyle: { color: palette[1] },
                data: txSeries.data,
              },
            ]
          : []),
      ],
    };
  }

  if (spec.chart_type === "scatter") {
    const pts = (spec.series[0]?.data || []) as { name: string; value: [number, number] }[];
    const xs = pts.map((p) => p.value[0]);
    const ys = pts.map((p) => p.value[1]);
    const avgX = xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0;
    const avgY = ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : 0;

    return {
      backgroundColor: "transparent",
      tooltip: {
        ...tooltip,
        trigger: "item",
        formatter: (params: { name?: string; value?: [number, number] }) => {
          const v = params.value || [0, 0];
          const xFmt =
            spec.format_type === "CURRENCY"
              ? `$${Number(v[0]).toLocaleString()}`
              : Number(v[0]).toLocaleString();
          return `<b>${params.name}</b><br/>${spec.x_label}: ${xFmt}<br/>${spec.y_label}: ${v[1]}`;
        },
      },
      grid: { left: 58, right: 26, top: 24, bottom: 44 },
      xAxis: {
        type: "value",
        name: spec.x_label,
        nameLocation: "middle",
        nameGap: 26,
        nameTextStyle: { color: muted, fontSize: 10.5, fontWeight: 600 },
        splitLine: { lineStyle: { color: gridLine, type: "dashed" } },
        axisLabel: {
          color: muted,
          fontSize: 10.5,
          formatter: (val: number) => formatCompactTick(val, spec.format_type),
        },
      },
      yAxis: {
        type: "value",
        name: spec.y_label,
        scale: true,
        nameTextStyle: { color: muted, fontSize: 10.5, fontWeight: 600 },
        splitLine: { lineStyle: { color: gridLine, type: "dashed" } },
        axisLabel: { color: muted, fontSize: 10.5 },
      },
      series: [
        {
          name: spec.series[0]?.name || "Segments",
          type: "scatter",
          symbolSize: 16,
          itemStyle: { color: palette[0], shadowBlur: 8, shadowColor: "rgba(0,0,0,0.18)" },
          label: {
            show: true,
            position: "top",
            formatter: "{b}",
            color: ink,
            fontSize: 10,
            fontWeight: 600,
          },
          markLine: {
            silent: true,
            lineStyle: { type: "dashed", color: muted, opacity: 0.65 },
            label: { show: false },
            data: [{ xAxis: avgX }, { yAxis: avgY }],
          },
          data: pts,
        },
      ],
    };
  }

  if (spec.chart_type === "comparative_bar" || spec.chart_type === "geo_hierarchy") {
    const hasLongLabels = spec.categories.some((c) => c.length > 10) || spec.categories.length > 6;
    return {
      backgroundColor: "transparent",
      tooltip: {
        ...tooltip,
        trigger: "axis",
        axisPointer: { type: "shadow" },
        valueFormatter: (v: number) =>
          spec.format_type === "CURRENCY"
            ? `$${Number(v).toLocaleString()}`
            : spec.format_type === "PERCENTAGE"
            ? `${Number(v).toFixed(1)}%`
            : Number(v).toLocaleString(),
      },
      legend:
        spec.series.length > 1
          ? {
              bottom: 4,
              icon: "circle",
              itemWidth: 8,
              itemHeight: 8,
              itemGap: 16,
              textStyle: { color: muted, fontSize: 11, fontWeight: 600 },
            }
          : { show: false },
      grid: {
        left: compact ? 42 : 54,
        right: 12,
        top: 24,
        bottom: hasLongLabels ? (compact ? 48 : 62) : compact ? 28 : 48,
      },
      xAxis: {
        type: "category",
        data: spec.categories,
        axisLine: { lineStyle: { color: axisLine } },
        axisTick: { show: false },
        axisLabel: {
          color: muted,
          fontSize: 10,
          fontWeight: 600,
          rotate: hasLongLabels ? 24 : 0,
          interval: 0,
        },
      },
      yAxis: {
        type: "value",
        splitLine: { lineStyle: { color: gridLine, type: "dashed" } },
        axisLabel: {
          color: muted,
          fontSize: 10.5,
          formatter: (val: number) => formatCompactTick(val, spec.format_type),
        },
      },
      series: spec.series.map((s, idx) => {
        const maxVal = s.data.reduce<number>((m, d) => {
          const n = typeof d === "number" ? d : 0;
          return n > m ? n : m;
        }, -Infinity);
        return {
          name: s.name,
          type: "bar",
          barMaxWidth: compact ? 24 : 30,
          barGap: "24%",
          label: {
            show: spec.series.length === 1 && s.data.length <= 12,
            position: "top",
            color: muted,
            fontSize: 9.5,
            fontWeight: 700,
            formatter: (p: { value?: number }) => formatCompactTick(Number(p.value ?? 0), spec.format_type),
          },
          itemStyle: {
            borderRadius: [6, 6, 0, 0],
            color:
              spec.series.length === 1
                ? (params: { value?: number }) =>
                    Number(params.value ?? 0) === maxVal ? accentBar : mutedBar
                : palette[idx % palette.length],
          },
          data: s.data,
        };
      }),
    };
  }

  // trajectory_forecast
  const actual = spec.series.find((s) => s.name === "Actual Performance");
  const forecast = spec.series.find((s) => s.name.startsWith("Forecast"));
  const upper = spec.series.find((s) => s.type === "band_upper");
  const lower = spec.series.find((s) => s.type === "band_lower");

  const lowerVals = (lower?.data || []) as (number | null)[];
  const upperVals = (upper?.data || []) as (number | null)[];
  const bandSpan = upperVals.map((u, i) =>
    u !== null && lowerVals[i] !== null ? Math.max(0, u - (lowerVals[i] as number)) : null
  );

  // Show only top 3 most extreme anomalies as subtle dots (hoverable, zero text overlap)
  const topAnomalies = [...(spec.anomalies || [])]
    .sort((a, b) => Math.abs(b.z_score) - Math.abs(a.z_score))
    .slice(0, 3);
  const anomalyPoints = topAnomalies.map((a) => ({
    name: `${a.direction} (Z=${a.z_score})`,
    coord: [a.x, a.y],
    value: `${a.direction === "SPIKE" ? "+" : ""}${a.z_score.toFixed(1)}σ`,
    itemStyle: {
      color: a.direction === "SPIKE" ? palette[0] : "#d97706",
      borderColor: isDark ? "#0f172a" : "#ffffff",
      borderWidth: 1.5,
    },
  }));
  const isDenseSeries = spec.categories.length > 20;

  return {
    backgroundColor: "transparent",
    tooltip: { ...tooltip, trigger: "axis" },
    legend: {
      top: 0,
      right: 4,
      icon: "roundRect",
      itemWidth: 12,
      itemHeight: 3,
      itemGap: 14,
      data: ["Actual", "Forecast"],
      textStyle: { color: muted, fontSize: 10.5, fontWeight: 600 },
    },
    grid: { left: compact ? 42 : 50, right: 14, top: 28, bottom: 28 },
    xAxis: {
      type: "category",
      data: spec.categories,
      axisLine: { lineStyle: { color: axisLine } },
      axisTick: { show: false },
      axisLabel: {
        color: muted,
        fontSize: 10,
        hideOverlap: true,
        formatter: (val: string) => (isDenseSeries && val.length >= 7 ? val.slice(0, 7) : val),
      },
    },
    yAxis: {
      type: "value",
      splitLine: { lineStyle: { color: gridLine, type: "dashed" } },
      axisLabel: {
        color: muted,
        fontSize: 10.5,
        formatter: (val: number) => formatCompactTick(val, spec.format_type),
      },
    },
    series: [
      {
        name: "Lower 95%",
        type: "line",
        stack: "confidence",
        lineStyle: { opacity: 0 },
        symbol: "none",
        data: lowerVals,
        silent: true,
      },
      {
        name: "95% Confidence Band",
        type: "line",
        stack: "confidence",
        lineStyle: { opacity: 0 },
        areaStyle: {
          color: isDark ? "rgba(74, 222, 128, 0.12)" : "rgba(11, 110, 86, 0.11)",
        },
        symbol: "none",
        data: bandSpan,
        silent: true,
      },
      {
        name: "Actual",
        type: "line",
        smooth: 0.32,
        showSymbol: !isDenseSeries,
        symbolSize: 5,
        lineStyle: { width: 2.5, color: palette[0] },
        itemStyle: { color: palette[0] },
        areaStyle: {
          color: {
            type: "linear",
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: isDark ? "rgba(129,140,248,0.20)" : "rgba(79,70,229,0.14)" },
              { offset: 1, color: "rgba(79,70,229,0)" },
            ],
          },
        },
        data: actual?.data || [],
        markPoint:
          !compact && anomalyPoints.length > 0
            ? {
                data: anomalyPoints,
                symbol: "circle",
                symbolSize: 9,
                label: { show: false },
              }
            : undefined,
      },
      {
        name: "Forecast",
        type: "line",
        smooth: 0.32,
        showSymbol: false,
        symbolSize: 5,
        lineStyle: { width: 2.25, type: "dashed", color: palette[1] },
        itemStyle: { color: palette[1] },
        data: forecast?.data || [],
      },
    ],
  };
}

const cardSurfaceClass =
  "rounded-[22px] border border-[var(--gd-rim,rgba(23,23,23,0.1))] bg-[var(--gd-card,rgba(255,255,255,0.78))] p-5 backdrop-blur-md shadow-[inset_0_1px_1px_var(--gd-edge-light,rgba(255,255,255,0.88)),0_6px_20px_rgb(var(--gd-dark-shadow,60_48_36)/7%)]";

export function SingleEChart({
  chart,
  theme = "light",
  paletteSeries,
  accentHex,
  mutedHex,
  height = 240,
  compact = true,
  onSelectCategory,
}: {
  chart: ChartSpec;
  theme?: "light" | "dark";
  paletteSeries?: string[];
  accentHex?: string;
  mutedHex?: string;
  height?: number;
  compact?: boolean;
  onSelectCategory?: (category: string, dimensionCol?: string | null) => void;
}) {
  const option = useMemo(
    () =>
      buildEChartsOption(chart, theme, {
        paletteSeries,
        accentHex,
        mutedHex,
        compact,
      }),
    [chart, theme, paletteSeries, accentHex, mutedHex, compact]
  );

  const instanceRef = useRef<EChartInstanceLike | null>(null);
  useEffect(() => {
    CHART_SNAPSHOT_REGISTRY.set(chart.chart_id, () => {
      const inst = instanceRef.current;
      if (!inst || inst.isDisposed?.() || !inst.getDataURL) return null;
      const data_url = inst.getDataURL({ type: "png", pixelRatio: 2, backgroundColor: "#ffffff" });
      return { chart_id: chart.chart_id, title: chart.title, subtitle: chart.subtitle, data_url };
    });
    return () => {
      CHART_SNAPSHOT_REGISTRY.delete(chart.chart_id);
    };
  }, [chart.chart_id, chart.title, chart.subtitle]);

  return (
    <ReactECharts
      option={option}
      style={{ height }}
      notMerge
      onChartReady={(inst: EChartInstanceLike) => {
        instanceRef.current = inst;
      }}
      onEvents={
        onSelectCategory
          ? {
              click: (params: { name?: string }) => {
                if (!params?.name || params.name === "Other") return;
                onSelectCategory(params.name, chart.dimension_col);
              },
            }
          : undefined
      }
    />
  );
}

export function EChartsCanvas({
  charts,
  theme = "light",
  paletteSeries,
  accentHex,
  mutedHex,
  onSelectCategory,
  onAskChart,
}: {
  charts: ChartSpec[];
  theme?: "light" | "dark";
  paletteSeries?: string[];
  accentHex?: string;
  mutedHex?: string;
  onSelectCategory?: (category: string, dimensionCol?: string | null) => void;
  onAskChart?: (chart: ChartSpec) => void;
}) {
  const [selectedAnomaly, setSelectedAnomaly] = useState<AnomalyMarker | null>(null);
  const [drillPath, setDrillPath] = useState<string[]>([]);
  const chartRefs = useRef<Record<string, EChartInstanceLike | null>>({});

  useEffect(() => {
    charts.forEach((c) => {
      CHART_SNAPSHOT_REGISTRY.set(c.chart_id, () => {
        const inst = chartRefs.current[c.chart_id];
        if (!inst || inst.isDisposed?.() || !inst.getDataURL) return null;
        const data_url = inst.getDataURL({ type: "png", pixelRatio: 2, backgroundColor: "#ffffff" });
        return { chart_id: c.chart_id, title: c.title, subtitle: c.subtitle, data_url };
      });
    });
    return () => {
      charts.forEach((c) => {
        CHART_SNAPSHOT_REGISTRY.delete(c.chart_id);
      });
    };
  }, [charts]);

  const categoricalCharts = useMemo(
    () => charts.filter((c) => c.chart_type !== "trajectory_forecast"),
    [charts]
  );
  const traj = useMemo(() => charts.find((c) => c.chart_type === "trajectory_forecast"), [charts]);

  if (charts.length === 0) return null;

  const resolveGeoDrillSpec = (chart: ChartSpec): { activeChart: ChartSpec; activeLevelCol: string; canDrillDeeper: boolean } => {
    const levels = chart.hierarchy_levels || [];
    if (levels.length === 0) {
      return { activeChart: chart, activeLevelCol: chart.dimension_col || "", canDrillDeeper: false };
    }
    const levelIdx = Math.min(drillPath.length, levels.length - 1);
    const parentVal = levelIdx > 0 ? drillPath[levelIdx - 1] : null;
    const currentLevel = levels[levelIdx];
    const filteredItems = (
      parentVal
        ? currentLevel.items.filter((it) => it.parent === parentVal)
        : currentLevel.items
    ).slice(0, 12);

    const activeChart: ChartSpec = {
      ...chart,
      categories: filteredItems.map((it) => it.name),
      series: [
        {
          name: chart.series[0]?.name || chart.y_label || "Value",
          type: "bar",
          data: filteredItems.map((it) => it.value),
          color: chart.series[0]?.color,
        },
      ],
      x_label: currentLevel.level,
      dimension_col: currentLevel.level,
    };
    return {
      activeChart,
      activeLevelCol: currentLevel.level,
      canDrillDeeper: levelIdx < levels.length - 1,
    };
  };

  return (
    <div className="space-y-4">
      {categoricalCharts.length > 0 && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-12">
          {categoricalCharts.map((chart, idx) => {
            const isOddLast =
              categoricalCharts.length % 2 === 1 && idx === categoricalCharts.length - 1;
            const colSpanClass =
              categoricalCharts.length === 1 || isOddLast
                ? "md:col-span-12"
                : chart.chart_type === "donut" && idx === 0
                ? "md:col-span-5"
                : chart.chart_type === "comparative_bar" && idx === 1
                ? "md:col-span-7"
                : "md:col-span-6";

            const isGeo = chart.chart_type === "geo_hierarchy" && (chart.hierarchy_levels?.length || 0) > 0;
            const geoResolved = isGeo ? resolveGeoDrillSpec(chart) : null;
            const renderedChart = geoResolved ? geoResolved.activeChart : chart;

            return (
              <section key={chart.chart_id} className={`${cardSurfaceClass} ${colSpanClass}`}>
                <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-extrabold tracking-tight text-[var(--gd-ink,#171717)]">
                      {chart.title}
                    </h3>
                    <p className="mt-0.5 text-[11px] text-[var(--gd-muted,#67625c)]">
                      {isGeo
                        ? `Level: ${geoResolved?.activeLevelCol}${geoResolved?.canDrillDeeper ? " (click bar to drill down)" : " (leaf store level)"}`
                        : chart.subtitle}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {chart.total_badge && (
                      <span className="shrink-0 rounded-full border border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-inner,rgba(248,247,243,0.85))] px-2.5 py-1 text-[10.5px] font-bold text-[var(--gd-ink,#171717)] tabular-nums">
                        Total {chart.total_badge}
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => downloadChartSnapshotPng(chart.chart_id, chart.title)}
                      title="Download chart as 2x PNG image"
                      className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-inner,rgba(248,247,243,0.85))] px-2 py-1 text-[10.5px] font-semibold text-[var(--gd-ink,#171717)] hover:border-[#0f766e]"
                    >
                      <Download className="h-3 w-3" />
                      PNG
                    </button>
                    {onAskChart && (
                      <button
                        type="button"
                        onClick={() => onAskChart(renderedChart)}
                        className="cursor-pointer rounded-full border border-[#0f766e]/35 bg-[#0f766e]/10 px-2.5 py-1 text-[10.5px] font-bold text-[#0f766e] transition-colors hover:bg-[#0f766e]/20 dark:text-[#818cf8]"
                      >
                        Ask AI ↗
                      </button>
                    )}
                  </div>
                </div>

                {isGeo && (
                  <div className="mb-2 flex flex-wrap items-center gap-1.5 text-[11px] font-semibold">
                    <button
                      type="button"
                      onClick={() => setDrillPath([])}
                      className={`cursor-pointer rounded-full border px-2.5 py-0.5 ${
                        drillPath.length === 0
                          ? "border-transparent bg-[var(--gd-primary,#171717)] text-[var(--gd-primary-ink,#ffffff)]"
                          : "border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-inner,rgba(248,247,243,0.85))]"
                      }`}
                    >
                      All ({chart.hierarchy_levels?.[0]?.level})
                    </button>
                    {drillPath.map((crumb, cIdx) => (
                      <button
                        key={`${crumb}-${cIdx}`}
                        type="button"
                        onClick={() => setDrillPath(drillPath.slice(0, cIdx + 1))}
                        className={`cursor-pointer rounded-full border px-2.5 py-0.5 ${
                          cIdx === drillPath.length - 1
                            ? "border-transparent bg-[var(--gd-primary,#171717)] text-[var(--gd-primary-ink,#ffffff)]"
                            : "border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-inner,rgba(248,247,243,0.85))]"
                        }`}
                      >
                        {chart.hierarchy_levels?.[cIdx + 1]?.level}: {crumb}
                      </button>
                    ))}
                    {onSelectCategory && drillPath.length > 0 && (
                      <button
                        type="button"
                        onClick={() => {
                          const parentLevel = chart.hierarchy_levels?.[drillPath.length - 1]?.level;
                          const val = drillPath[drillPath.length - 1];
                          if (parentLevel && val) onSelectCategory(val, parentLevel);
                        }}
                        className="cursor-pointer rounded-full border border-[#0f766e]/40 bg-[#0f766e]/10 px-2.5 py-0.5 text-[#3730a3]"
                      >
                        Slice Dashboard to {drillPath[drillPath.length - 1]}
                      </button>
                    )}
                  </div>
                )}

                <ReactECharts
                  option={buildEChartsOption(renderedChart, theme, {
                    paletteSeries,
                    accentHex,
                    mutedHex,
                  })}
                  style={{ height: 290 }}
                  notMerge
                  onChartReady={(inst: EChartInstanceLike) => {
                    chartRefs.current[chart.chart_id] = inst;
                  }}
                  onEvents={{
                    click: (params: { name?: string }) => {
                      if (!params?.name || params.name === "Other") return;
                      if (isGeo && geoResolved?.canDrillDeeper) {
                        setDrillPath((prev) => [...prev, params.name!]);
                        return;
                      }
                      if (onSelectCategory) {
                        onSelectCategory(params.name, renderedChart.dimension_col);
                      }
                    },
                  }}
                />
              </section>
            );
          })}
        </div>
      )}

      {traj && (
        <section className={cardSurfaceClass}>
          <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="text-sm font-extrabold tracking-tight text-[var(--gd-ink,#171717)]">
                {traj.title}
              </h3>
              <p className="mt-0.5 text-[11px] text-[var(--gd-muted,#67625c)]">
                {traj.subtitle}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {traj.anomalies.map((a) => (
                <button
                  key={a.x}
                  type="button"
                  onClick={() => setSelectedAnomaly(a)}
                  className="cursor-pointer rounded-full border border-[color-mix(in_srgb,var(--gd-coral,#0f766e)_35%,transparent)] bg-[color-mix(in_srgb,var(--gd-coral,#0f766e)_12%,transparent)] px-2.5 py-1 text-[10.5px] font-bold text-[var(--gd-coral,#0f766e)] transition-opacity hover:opacity-80"
                >
                  {a.direction} {a.x} (Z={a.z_score})
                </button>
              ))}
              <button
                type="button"
                onClick={() => downloadChartSnapshotPng(traj.chart_id, traj.title)}
                title="Download trajectory chart as 2x PNG image"
                className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-inner,rgba(248,247,243,0.85))] px-2 py-1 text-[10.5px] font-semibold text-[var(--gd-ink,#171717)] hover:border-[#0f766e]"
              >
                <Download className="h-3 w-3" />
                PNG
              </button>
              {onAskChart && (
                <button
                  type="button"
                  onClick={() => onAskChart(traj)}
                  className="cursor-pointer rounded-full border border-[#0f766e]/35 bg-[#0f766e]/10 px-2.5 py-1 text-[10.5px] font-bold text-[#0f766e] transition-colors hover:bg-[#0f766e]/20 dark:text-[#818cf8]"
                >
                  Ask AI ↗
                </button>
              )}
            </div>
          </div>
          {selectedAnomaly && (
            <div className="mb-3 rounded-xl border border-[color-mix(in_srgb,var(--gd-coral,#0f766e)_30%,transparent)] bg-[var(--gd-inner,rgba(248,247,243,0.85))] px-3.5 py-2 text-xs text-[var(--gd-ink,#171717)]">
              Pinned Anomaly on <b>{selectedAnomaly.x}</b>: Value{" "}
              <b>{selectedAnomaly.y.toLocaleString()}</b> (Z-score {selectedAnomaly.z_score},{" "}
              {selectedAnomaly.direction}).
            </div>
          )}
          <ReactECharts
            option={buildEChartsOption(traj, theme, {
              paletteSeries,
              accentHex,
              mutedHex,
            })}
            style={{ height: 310 }}
            notMerge
            onChartReady={(inst: EChartInstanceLike) => {
              chartRefs.current[traj.chart_id] = inst;
            }}
          />
        </section>
      )}
    </div>
  );
}
