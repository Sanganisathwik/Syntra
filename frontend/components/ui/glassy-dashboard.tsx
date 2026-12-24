"use client";

import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type MouseEvent,
  type ReactNode,
} from "react";
import Link from "next/link";
import {
  ArrowDownRight,
  ArrowDownToLine,
  ArrowRight,
  ArrowUpRight,
  BarChart3,
  Bell,
  BookOpen,
  Box,
  BriefcaseBusiness,
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleDollarSign,
  Clock3,
  Coffee,
  Database,
  Download,
  Ellipsis,
  Eye,
  FileText,
  Filter,
  GitMerge,
  Home,
  Info,
  Landmark,
  Layers,
  LayoutDashboard,
  ListChecks,
  Loader2,
  Mail,
  MessageSquareCode,
  Moon,
  Palette,
  ReceiptText,
  RotateCcw,
  Search,
  Send,
  Share2,
  ShieldAlert,
  ShieldCheck,
  ShoppingBag,
  SlidersHorizontal,
  Sparkles,
  Sun,
  Target,
  ThumbsDown,
  ThumbsUp,
  TrendingUp,
  TriangleAlert,
  Truck,
  UserCheck,
  Users,
  X,
  Zap,
} from "lucide-react";
import { useGSAP } from "@gsap/react";
import { gsap } from "gsap";
import "@fontsource-variable/manrope";
import type {
  AIProposalDecisionPayload,
  AnalystAskResponse,
  AnalystRoleId,
  AskContextPayload,
  AuthUser,
  BenchmarkSummary,
  ChartSpec,
  DashboardSpec,
  HeroKPI,
  HITLCardSpec,
  JoinEdgeSpec,
  MathProvenance,
  PrimitiveValue,
  RepairPreview,
  SchemaOverridePayload,
  StreamStage,
} from "@/lib/types";
import { EChartsCanvas, SingleEChart, captureDashboardCharts } from "@/components/EChartsCanvas";
import { VirtualizedInspector } from "@/components/VirtualizedInspector";
import { AIChatCard } from "@/components/ui/ai-chat-card";
import { ReportActionsPanels } from "@/components/ReportActionsPanels";
import {
  computeGoalPacing,
  formatKpiTooltipText,
  formatRepairDiffBanner,
  sanitizeCsvCell,
  shiftIsoDate,
  shouldShowTechnicalDetails,
} from "@/lib/dashboard-helpers";
import {
  BRAND_PALETTES,
  type BrandCustomizationOverride,
  type BrandPersona,
  type BrandThemeId,
  type CrestIconId,
  deriveDatasetBrandPersona,
  extractTopSpotlightItems,
  pickExecutiveCharts,
} from "@/lib/brand-themes";

gsap.registerPlugin(useGSAP);

export interface ReceiptModalTarget {
  title: string;
  valueFormatted: string;
  badge: string;
  provenance?: MathProvenance | null;
}

export interface GlassyDashboardProps {
  backgroundImage?: string;
  workspaceName?: string;
  panelFrost?: number;
  initialTheme?: "light" | "dark";
  stage?: StreamStage;
  spec?: DashboardSpec | null;
  benchmark?: BenchmarkSummary | null;
  authUser?: AuthUser | null;
  onOpenAccount?: () => void;
  partialKpis?: HeroKPI[];
  partialHitl?: HITLCardSpec[];
  schemaDomain?: string;
  schemaJoins?: JoinEdgeSpec[];
  confidenceScore?: number;
  isMutating?: boolean;
  activeFilters?: Record<string, string[]>;
  dateRange?: { start_date?: string; end_date?: string };
  persistedTurns?: AnalystAskResponse[];
  onSendFeedback?: (turnId: string, rating: "up" | "down") => Promise<void>;
  onResolveHitl?: (cardId: string, choiceId: string) => Promise<void>;
  onResolveSafeFormatting?: () => Promise<void>;
  onRepairAll?: (policy?: "all_recommended" | "safe_only") => Promise<void>;
  onPreviewRepair?: (cardId: string, choiceId: string) => Promise<RepairPreview | null>;
  onUndoRepair?: () => Promise<void>;
  onOverrideSchema?: (payload: SchemaOverridePayload) => Promise<DashboardSpec | null>;
  onReviewAiProposal?: (payload: AIProposalDecisionPayload) => Promise<DashboardSpec | null>;
  onRefreshAiProposals?: () => Promise<DashboardSpec | null>;
  getReportUrl?: (
    format?: "markdown" | "xlsx" | "json" | "pdf",
    filters?: Record<string, string[]>,
    dateRange?: { start_date?: string; end_date?: string }
  ) => string;
  onSliceDashboard?: (filters: Record<string, string>) => Promise<void>;
  onPeriodSlice?: (startDate?: string, endDate?: string) => Promise<void>;
  onResetAllFilters?: () => Promise<void>;
  onAskAnalyst?: (
    question: string,
    role?: AnalystRoleId,
    history?: { question: string; duckdb_sql?: string }[],
    context?: AskContextPayload
  ) => Promise<AnalystAskResponse | null>;
}

const dashboardStyles = `
.gd-app {
  --gd-ink: #0f172a;
  --gd-muted: #475569;
  --gd-line: #e2e8f0;
  --gd-grid: #e2e8f0;
  --gd-rim: #e2e8f0;
  --gd-edge-light: rgb(255 255 255 / 0%);
  --gd-edge-shade: rgb(15 23 42 / 0%);
  --gd-gloss: rgb(255 255 255 / 0%);
  --gd-frame: #ffffff;
  --gd-rail: #ffffff;
  --gd-card: #ffffff;
  --gd-card-light: rgb(255 255 255 / 0%);
  --gd-raised: #f8fafc;
  --gd-inner: #f1f5f9;
  --gd-surface: #ffffff;
  --gd-track: #e2e8f0;
  --gd-primary: #0f172a;
  --gd-primary-ink: #ffffff;
  --gd-pick: #0f172a;
  --gd-pick-ink: #ffffff;
  --gd-coral: #0f766e;
  --gd-teal: #0f766e;
  --gd-ochre: #b45309;
  --gd-graph-ink: #334155;
  --gd-focus: #0f766e;
  --gd-dark-shadow: 15 23 42;
  inline-size: 100%;
  min-inline-size: 0;
  position: relative;
  isolation: isolate;
  overflow-x: clip;
  background: #f8fafc;
  color: var(--gd-ink);
  color-scheme: light;
  font-family: "Manrope Variable", ui-sans-serif, system-ui, -apple-system, sans-serif;
  font-size: 13px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}
.gd-app[data-theme="dark"] {
  --gd-ink: #f8fafc;
  --gd-muted: #94a3b8;
  --gd-line: #27272a;
  --gd-grid: #27272a;
  --gd-rim: #27272a;
  --gd-edge-light: rgb(255 255 255 / 0%);
  --gd-edge-shade: rgb(0 0 0 / 0%);
  --gd-gloss: rgb(255 255 255 / 0%);
  --gd-frame: #09090b;
  --gd-rail: #111113;
  --gd-card: #111113;
  --gd-card-light: rgb(255 255 255 / 0%);
  --gd-raised: #18181b;
  --gd-inner: #18181b;
  --gd-surface: #111113;
  --gd-track: #27272a;
  --gd-primary: #14b8a6;
  --gd-primary-ink: #042f2e;
  --gd-pick: #14b8a6;
  --gd-pick-ink: #042f2e;
  --gd-coral: #2dd4bf;
  --gd-teal: #14b8a6;
  --gd-ochre: #f59e0b;
  --gd-graph-ink: #cbd5e1;
  --gd-focus: #14b8a6;
  --gd-dark-shadow: 0 0 0;
  background: #09090b;
  color-scheme: dark;
}

@layer base {
  .gd-app *, .gd-app *::before, .gd-app *::after { box-sizing: border-box; }
  .gd-app :where(button, input, select) { color: inherit; font: inherit; }
  .gd-app a { color: inherit; text-decoration: none; }
  .gd-app :where(h1, h2, h3, p, figure) { margin: 0; }
}
.gd-app :where(button, a, input, select):focus-visible { outline: 2px solid var(--gd-focus); outline-offset: 3px; }
.gd-app button { cursor: pointer; }
.gd-app svg { flex: none; }
.gd-sr { position: absolute; inline-size: 1px; block-size: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }

.gd-bg-photo {
  position: absolute;
  z-index: -2;
  inset: 0;
  background-size: cover;
  background-position: center 55%;
  opacity: 0;
  pointer-events: none;
}
.gd-app[data-theme="dark"] .gd-bg-photo {
  opacity: 0;
}
.gd-surround {
  inline-size: min(calc(100% - 76px), 1360px);
  margin-inline: auto;
  padding-block: 24px 48px;
}
.gd-top, .gd-dock {
  border: 1px solid var(--gd-rim);
  background: var(--gd-rail);
  box-shadow: 0 1px 3px rgb(var(--gd-dark-shadow) / 6%);
}
.gd-top {
  display: grid;
  grid-template-columns: minmax(170px, 1fr) minmax(200px, 340px) auto;
  align-items: center;
  gap: 10px;
  min-block-size: 54px;
  border-radius: 999px;
  padding: 6px 10px 6px 14px;
}
.gd-brand { display: flex; align-items: center; gap: 10px; min-inline-size: 0; overflow: hidden; padding-inline-start: 2px; }
.gd-logo {
  flex: none;
  inline-size: 34px; block-size: 34px; display: grid; place-items: center;
  border-radius: 50%; background: var(--gd-primary); color: var(--gd-primary-ink);
  box-shadow: 0 2px 8px rgb(var(--gd-dark-shadow) / 14%);
}
.gd-brand strong { display: block; font-size: 12px; letter-spacing: .1em; line-height: 1.15; font-weight: 800; }
.gd-brand small { display: block; margin-block-start: 2px; font-size: 10.5px; color: var(--gd-muted); }
.gd-ask {
  position: relative;
  display: flex;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
  inline-size: 100%;
  min-block-size: 38px;
  max-inline-size: 100%;
  overflow: hidden;
  border: 1px solid var(--gd-line);
  border-radius: 999px;
  background: var(--gd-inner);
  padding: 4px 12px 4px 10px;
  text-align: start;
  transition: background-color 180ms ease, border-color 180ms ease;
}
.gd-ask:hover, .gd-icon-button:hover, .gd-home-button:hover { background: var(--gd-raised); border-color: var(--gd-coral); }
.gd-orb {
  flex: none;
  inline-size: 8px;
  block-size: 8px;
  border-radius: 50%;
  background: var(--gd-coral);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--gd-coral) 16%, transparent);
}
.gd-prompt {
  min-inline-size: 0;
  overflow: hidden; white-space: nowrap; text-overflow: ellipsis;
  font-size: 11.5px; font-weight: 600; color: var(--gd-ink);
}
.gd-ask-search { flex: none; margin-inline-start: auto; width: 14px; height: 14px; color: var(--gd-muted); }
.gd-top-actions { display: flex; justify-content: flex-end; align-items: center; gap: 6px; flex-wrap: nowrap; }
.gd-icon-button {
  position: relative; min-inline-size: 36px; min-block-size: 36px; flex: none; display: inline-grid; place-items: center;
  border-radius: 999px; border: 1px solid var(--gd-line); padding: 0; background: var(--gd-inner);
  transition: background-color 180ms ease, border-color 180ms ease;
}
.gd-icon-button svg { width: 15px; height: 15px; stroke-width: 1.9; }
.gd-home-button {
  display: inline-flex; align-items: center; gap: 6px; flex: none;
  min-block-size: 36px; padding: 0 12px;
  border-radius: 999px; border: 1px solid var(--gd-line);
  background: var(--gd-inner); font-size: 11.5px; font-weight: 700;
  white-space: nowrap;
  transition: background-color 180ms ease, border-color 180ms ease;
}
.gd-home-button svg { width: 14px; height: 14px; stroke-width: 1.9; color: var(--gd-coral); }
.gd-notices { background: var(--gd-raised); }
.gd-notices i {
  position: absolute; block-size: 7px; inline-size: 7px; inset: 8px 8px auto auto; border-radius: 50%;
  background: var(--gd-coral); box-shadow: 0 0 0 2px var(--gd-surface);
}

.gd-stage-wrap { position: relative; margin-block: 14px 0; min-inline-size: 0; max-inline-size: 100%; }
.gd-stage {
  min-inline-size: 0;
  max-inline-size: 100%;
  color: var(--gd-ink);
  border: 1px solid var(--gd-rim);
  border-radius: 24px;
  background: var(--gd-frame);
  box-shadow: 0 1px 4px rgb(var(--gd-dark-shadow) / 5%);
}
.gd-stage-scroll {
  min-block-size: 560px;
  min-inline-size: 0;
  max-inline-size: 100%;
  border-radius: inherit;
  padding: clamp(20px, 2.2vw, 34px) clamp(22px, 3vw, 44px) 46px;
}
.gd-view-head {
  display: flex; align-items: flex-end; justify-content: space-between; gap: 12px 22px;
  margin-block-end: 20px;
}
.gd-view-head h1 {
  font-size: clamp(26px, 2.8vw, 40px);
  font-weight: 780;
  line-height: 1.05;
  letter-spacing: -.045em;
}
.gd-view-head p { color: var(--gd-muted); font-size: 13px; margin-block-start: 6px; }
.gd-view-actions { display: flex; align-items: center; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.gd-period {
  display: inline-flex; align-items: center; padding: 3px; border-radius: 999px;
  border: 1px solid var(--gd-line); background: var(--gd-inner);
}
.gd-period button {
  min-block-size: 34px; min-inline-size: 56px; border: 0; border-radius: 999px; background: transparent;
  padding: 0 12px; font-size: 11px; font-weight: 700; white-space: nowrap;
}
.gd-period button[aria-pressed="true"] { background: var(--gd-primary); color: var(--gd-primary-ink); }
.gd-period button[aria-pressed="false"]:not(:disabled):hover { background: var(--gd-raised); }

.gd-primary, .gd-secondary {
  display: inline-flex; justify-content: center; align-items: center; gap: 7px;
  min-block-size: 38px; padding: 7px 14px;
  font-size: 11.5px; font-weight: 700; line-height: 1.2; border-radius: 999px;
  border: 1px solid transparent;
  transition: transform 150ms ease, filter 150ms ease, background-color 150ms ease;
}
.gd-primary { background: var(--gd-primary); color: var(--gd-primary-ink); }
.gd-secondary { background: var(--gd-raised); border-color: var(--gd-line); color: var(--gd-ink); }
.gd-primary:hover { filter: brightness(1.08); }
.gd-secondary:hover { border-color: var(--gd-coral); }
.gd-primary svg, .gd-secondary svg { width: 14px; height: 14px; }
.gd-export { white-space: nowrap; }
.gd-content { min-inline-size: 0; max-inline-size: 100%; }
.gd-analytics, .gd-command-grid, .gd-command-side, .gd-summary, .gd-metric-grid, .gd-analytics-grid { display: grid; gap: 13px; min-inline-size: 0; }
.gd-analytics, .gd-command-side { grid-template-columns: minmax(0, 1fr); }
.gd-command-grid { grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr) minmax(0, 1.05fr); align-items: stretch; }
.gd-command-side { grid-column: 1; align-content: start; }
.gd-command-grid > .gd-activity { grid-column: 2 / -1; }
.gd-summary { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; padding: 7px; }
.gd-analytics-grid { grid-template-columns: minmax(0, 1.7fr) minmax(0, 1fr); }
.gd-metric-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }

.gd-panel, .gd-metric, .gd-summary {
  min-inline-size: 0;
  border: 1px solid var(--gd-rim);
  border-radius: 16px;
  background: var(--gd-card);
  box-shadow: 0 1px 2px rgb(var(--gd-dark-shadow) / 4%);
}
.gd-summary { border-radius: 22px; background: var(--gd-inner); }
.gd-summary .gd-metric { border-radius: 16px; }
.gd-panel { padding: 16px 18px; }
.gd-panel-head {
  display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start;
  gap: 7px 12px; margin-block-end: 12px;
}
.gd-panel-head h2 { font-size: 14px; font-weight: 800; letter-spacing: -.02em; }
.gd-panel-head p { font-size: 11px; color: var(--gd-muted); margin-block-start: 3px; }
.gd-metric { display: flex; flex-direction: column; justify-content: space-between; min-block-size: 116px; padding: 12px 13px; }
.gd-metric[data-tone="teal"] {
  border-color: color-mix(in srgb, var(--gd-primary) 30%, var(--gd-rim));
}
.gd-metric-head { display: flex; justify-content: space-between; align-items: center; gap: 4px; min-inline-size: 0; font-size: 11px; font-weight: 700; }
.gd-metric-icon, .gd-list-icon {
  display: grid; place-items: center; flex: none; color: inherit;
  inline-size: 28px; block-size: 28px; border-radius: 10px;
  background: var(--gd-inner); box-shadow: inset 0 1px 0 var(--gd-gloss);
}
.gd-metric-icon svg, .gd-list-icon svg { width: 14px; height: 14px; }
.gd-metric[data-tone="teal"] .gd-metric-icon {
  background: color-mix(in srgb, var(--gd-primary) 13%, var(--gd-inner));
  color: var(--gd-primary);
}
.gd-metric-value { display: block; font-size: clamp(20px, 2.2vw, 31px); line-height: 1.08; margin-block: 4px 6px; letter-spacing: -.045em; font-weight: 800; }
.gd-summary .gd-metric-value { font-size: clamp(18px, 1.8vw, 27px); }
.gd-metric-caption, .gd-balance-change { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; color: var(--gd-muted); font-size: 10px; font-weight: 600; }
.gd-delta {
  display: inline-flex; align-items: center; gap: 2px; color: var(--gd-teal); font-weight: 800;
  border-radius: 6px; padding: 2px 5px;
  background: color-mix(in srgb, var(--gd-teal) 12%, transparent);
}
.gd-delta[data-attention="true"] { color: var(--gd-coral); background: color-mix(in srgb, var(--gd-coral) 12%, transparent); }
.gd-delta svg { width: 11px; height: 11px; stroke-width: 2.4; }

.gd-balance .gd-panel-head { align-items: center; margin-block-end: 8px; }
.gd-unit { border-radius: 999px; border: 1px solid var(--gd-line); padding: 3px 8px; background: var(--gd-raised); font-size: 10px; font-weight: 700; }
.gd-balance-number { font-size: clamp(28px, 3.3vw, 48px); font-weight: 820; letter-spacing: -.06em; line-height: 1.03; }
.gd-balance-change { margin-block-start: 7px; }
.gd-balance-actions { display: grid; grid-template-columns: 1fr 1fr; gap: 7px; margin-block: 14px 13px; }
.gd-streams { display: flex; border-radius: 14px; border: 1px solid var(--gd-line); background: var(--gd-inner); padding: 9px 3px; }
.gd-streams div { flex: 1; min-inline-size: 0; padding: 0 8px; }
.gd-streams div + div { border-inline-start: 1px solid var(--gd-line); }
.gd-streams span, .gd-streams strong { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.gd-streams span { font-size: 9.5px; color: var(--gd-muted); }
.gd-streams strong { font-size: 11px; font-weight: 800; margin-block-start: 3px; }
.gd-capacity .gd-panel-head, .gd-approvals .gd-panel-head { margin-block-end: 10px; }
.gd-capacity-track, .gd-mix-track { display: block; height: 7px; border-radius: 999px; overflow: hidden; background: var(--gd-track); }
.gd-capacity-track .gd-fill { display: block; block-size: 100%; border-radius: inherit; background: var(--gd-teal); transform-origin: left center; }
.gd-capacity-label { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 4px; color: var(--gd-muted); font-size: 10.5px; margin-top: 8px; }
.gd-capacity-label strong { color: var(--gd-ink); }
.gd-approval-content { display: flex; align-items: center; gap: 10px; min-inline-size: 0; }
.gd-approval-content .gd-list-icon { inline-size: 38px; block-size: 38px; color: var(--gd-coral); background: color-mix(in srgb, var(--gd-coral) 13%, var(--gd-inner)); }
.gd-approval-content div { flex: 1; min-inline-size: 0; }
.gd-approval-content strong, .gd-approval-content small { display: block; }
.gd-approval-content strong { font-size: 12px; font-weight: 800; }
.gd-approval-content small { margin-top: 3px; font-size: 10.5px; color: var(--gd-muted); }

.gd-table-tools { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; max-inline-size: 100%; }
.gd-search, .gd-filter {
  display: inline-flex; align-items: center; gap: 6px; border: 1px solid var(--gd-line); border-radius: 10px;
  background: var(--gd-inner); min-block-size: 34px; padding: 0 9px;
}
.gd-search svg, .gd-filter svg { width: 13px; height: 13px; color: var(--gd-muted); }
.gd-search input { width: 112px; flex: 1; min-inline-size: 0; border: 0; background: transparent; min-block-size: 32px; }
.gd-search input::placeholder { color: var(--gd-muted); opacity: 1; }
.gd-search input, .gd-filter select { font-size: 11px; }
.gd-filter select { border: 0; background: transparent; padding: 5px 0; min-inline-size: 0; }
.gd-filter select option { color: var(--gd-ink); background: var(--gd-surface); }
.gd-search:focus-within, .gd-filter:focus-within { outline: 2px solid var(--gd-focus); }
.gd-app .gd-search input:focus-visible, .gd-app .gd-filter select:focus-visible { outline: none; }
.gd-table-scroll { max-inline-size: 100%; overflow: auto; scrollbar-width: thin; }
.gd-table-scroll table { inline-size: 100%; border-spacing: 0; text-align: start; }
.gd-table-scroll th, .gd-table-scroll td { padding: 9px 10px; text-align: start; }
.gd-table-scroll th { background: var(--gd-inner); font-size: 10px; color: var(--gd-muted); font-weight: 800; }
.gd-table-scroll th:first-child { border-radius: 8px 0 0 8px; }
.gd-table-scroll th:last-child { border-radius: 0 8px 8px 0; }
.gd-table-scroll td { white-space: nowrap; font-size: 11px; }
.gd-table-scroll td:first-child { font-weight: 700; }
.gd-table-scroll tr + tr td { border-top: 1px solid var(--gd-line); }
.gd-status {
  --gd-status-color: var(--gd-graph-ink);
  display: inline-flex; align-items: center; gap: 5px;
  padding: 4px 8px; border-radius: 999px; font-size: 10px; font-weight: 700;
  background: color-mix(in srgb, var(--gd-status-color) 12%, var(--gd-inner));
  color: var(--gd-status-color); white-space: nowrap;
}
.gd-status[data-state="teal"] { --gd-status-color: var(--gd-teal); }
.gd-status[data-state="coral"] { --gd-status-color: var(--gd-coral); }
.gd-status i { inline-size: 5px; block-size: 5px; border-radius: 50%; background: currentColor; }
.gd-empty { padding: 12px 3px; color: var(--gd-muted); font-size: 12px; }

.gd-app [data-tone="ink"] { --gd-series: var(--gd-graph-ink); }
.gd-app [data-tone="coral"] { --gd-series: var(--gd-coral); }
.gd-app [data-tone="teal"] { --gd-series: var(--gd-teal); }
.gd-app [data-tone="ochre"] { --gd-series: var(--gd-ochre); }
.gd-legend { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; color: var(--gd-muted); }
.gd-legend span, .gd-device-list button span:first-child { display: inline-flex; align-items: center; gap: 5px; font-size: 10px; font-weight: 700; }
.gd-legend i, .gd-device-list button span:first-child i { inline-size: 7px; block-size: 7px; border-radius: 50%; background: var(--gd-series); }
.gd-stack-meta { display: flex; justify-content: space-between; align-items: center; min-height: 20px; gap: 6px; }
.gd-chart-readout { font-size: 10.5px; font-weight: 800; white-space: nowrap; }
.gd-stack-plot { display: grid; grid-template-columns: repeat(var(--gd-series-count), minmax(0, 1fr)); gap: 5px; block-size: 184px; margin-top: 6px; }
.gd-command-chart .gd-stack-plot { block-size: 145px; }
.gd-stack-column { display: flex; flex-direction: column; align-items: center; min-inline-size: 0; border: 0; border-radius: 8px; background: transparent; padding: 3px 0 0; }
.gd-stack-column:is(:focus-visible, :hover, [aria-pressed="true"]) { background: var(--gd-inner); }
.gd-stack-track { display: flex; justify-content: center; align-items: end; flex: 1; inline-size: 100%; border-bottom: 1px solid var(--gd-line); }
.gd-stack-bar {
  display: flex; flex-direction: column; transform-origin: center bottom;
  inline-size: min(65%, 42px); min-inline-size: 7px; border-radius: 6px 6px 3px 3px; overflow: hidden;
}
.gd-stack-bar i { display: block; flex-basis: 0; background: var(--gd-series); min-block-size: 2px; }
.gd-stack-bar i:first-child { background: repeating-linear-gradient(138deg, var(--gd-series) 0 4px, color-mix(in srgb, var(--gd-series) 72%, white) 4px 6px); }
.gd-stack-label { font-size: 9.5px; color: var(--gd-muted); margin-top: 7px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 100%; }
.gd-revenue-main { display: grid; grid-template-columns: 44px minmax(0, 1fr); }
.gd-chart-y { display: flex; flex-direction: column; justify-content: space-between; font-size: 10px; color: var(--gd-muted); }
.gd-line-plot { position: relative; min-inline-size: 0; block-size: 204px; }
.gd-line-plot svg { display: block; width: 100%; height: 100%; overflow: visible; }
.gd-grid-line { stroke: var(--gd-grid); stroke-dasharray: 3 4; vector-effect: non-scaling-stroke; }
.gd-chart-path { fill: none; stroke: var(--gd-series); stroke-width: 2.5; stroke-linecap: round; vector-effect: non-scaling-stroke; }
.gd-line-cursor { stroke: var(--gd-muted); stroke-dasharray: 2 4; vector-effect: non-scaling-stroke; }
.gd-chart-zones { position: absolute; inset: 0; display: flex; align-items: stretch; }
.gd-chart-zones button { flex: 1; min-inline-size: 0; border: 0; background: transparent; padding: 0; border-radius: 2px; }
.gd-line-tooltip {
  pointer-events: none; position: absolute; top: 6px; left: clamp(72px, var(--gd-tooltip-x), calc(100% - 72px)); translate: -50% 0;
  display: grid; gap: 2px; min-inline-size: 138px; padding: 8px 10px; background: var(--gd-surface);
  border: 1px solid var(--gd-line); border-radius: 10px; font-size: 10.5px; box-shadow: 0 6px 16px rgb(var(--gd-dark-shadow) / 14%);
}
.gd-line-tooltip span { display: flex; justify-content: space-between; gap: 10px; }
.gd-chart-axis { display: flex; justify-content: space-between; margin: 9px 0 0 44px; font-size: 9.5px; color: var(--gd-muted); }
.gd-device { display: grid; gap: 8px; justify-items: stretch; }
.gd-device-ring { position: relative; inline-size: min(100%, 152px); aspect-ratio: 1; justify-self: center; }
.gd-device-ring svg { display: block; inline-size: 100%; block-size: 100%; }
.gd-device-segment { stroke: var(--gd-series); transition: opacity .2s ease; }
.gd-device-segment[data-muted="true"] { opacity: .28; }
.gd-device-total { position: absolute; inset: 0; display: flex; flex-direction: column; justify-content: center; align-items: center; pointer-events: none; text-align: center; padding: 12px; }
.gd-device-total strong { font-size: 19px; line-height: 1.08; letter-spacing: -.04em; font-weight: 820; }
.gd-device-total > span { font-size: 9.5px; margin-top: 4px; color: var(--gd-muted); max-width: 90%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.gd-device-list { display: grid; gap: 2px; }
.gd-device-list button {
  display: grid; grid-template-columns: 76px minmax(0, 1fr) 38px; gap: 7px; align-items: center;
  min-block-size: 32px; text-align: start; background: transparent; border: 0; border-radius: 8px; padding: 3px 6px;
}
.gd-device-list button:is(:hover, [aria-pressed="true"]) { background: var(--gd-inner); }
.gd-device-list button span:first-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.gd-device-list button strong { text-align: end; font-weight: 800; font-size: 11px; }
.gd-mix-track { height: 4px; }
.gd-mix-track .gd-fill { display: block; block-size: 100%; border-radius: inherit; background: var(--gd-series); transform-origin: left center; }

.gd-lanes { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
.gd-lanes[data-filtered="true"] { grid-template-columns: minmax(0, 1fr); }
.gd-lane { min-inline-size: 0; border: 1px solid var(--gd-line); background: var(--gd-inner); padding: 8px; border-radius: 16px; }
.gd-lane header { display: flex; align-items: center; gap: 6px; padding: 3px 4px 8px; }
.gd-lane header i { display: inline-grid; place-items: center; border-radius: 8px; width: 24px; height: 24px; color: var(--gd-series); background: color-mix(in srgb, var(--gd-series) 14%, transparent); }
.gd-lane header svg { width: 13px; height: 13px; }
.gd-lane header h3 { min-inline-size: 0; font-size: 11px; font-weight: 800; }
.gd-lane header span { margin-inline-start: auto; color: var(--gd-muted); font-size: 10px; }
.gd-work-item {
  display: grid; grid-template-columns: minmax(0, 1fr); gap: 5px; width: 100%; min-inline-size: 0; text-align: start; border-radius: 12px; padding: 10px;
  border: 1px solid var(--gd-rim); background: var(--gd-card);
  box-shadow: inset 0 1px 0 var(--gd-gloss);
}
.gd-work-item + .gd-work-item { margin-top: 7px; }
.gd-work-item:hover { background: var(--gd-raised); border-color: var(--gd-coral); }
.gd-work-titlerow, .gd-work-meta { display: flex; align-items: flex-start; justify-content: space-between; gap: 6px; min-inline-size: 0; }
.gd-work-titlerow strong { font-size: 11.5px; font-weight: 800; overflow-wrap: anywhere; }
.gd-work-titlerow svg { width: 14px; height: 14px; flex: none; }
.gd-work-detail { font-size: 10.5px; line-height: 1.42; color: var(--gd-muted); overflow-wrap: anywhere; }
.gd-work-meta { font-size: 9.5px; font-weight: 700; margin-top: 2px; color: var(--gd-muted); }

.gd-dock {
  position: absolute; z-index: 3;
  display: flex; align-items: center; gap: 3px; padding: 4px; border-radius: 999px;
}
.gd-dock-side { flex-direction: column; left: -24px; top: clamp(56px, 14vh, 130px); }
.gd-dock-bottom { left: 50%; bottom: -22px; translate: -50% 0; }
.gd-dock a {
  z-index: 1; position: relative; display: flex; gap: 6px; justify-content: center; align-items: center;
  min-inline-size: 42px; min-block-size: 42px; padding: 0 14px; border-radius: 999px;
  font-size: 11px; font-weight: 750; white-space: nowrap;
}
.gd-dock-side a { padding: 0; }
.gd-dock a svg { width: 16px; height: 16px; stroke-width: 1.9; }
.gd-dock a[aria-current="page"] { color: var(--gd-pick-ink); }
.gd-dock a:not([aria-current="page"]):hover { background: var(--gd-inner); }
.gd-dock-indicator {
  position: absolute; inset: 0 auto auto 0; pointer-events: none; visibility: hidden;
  border-radius: 999px; background: var(--gd-pick); box-shadow: inset 0 1px 0 white, 0 2px 8px rgb(var(--gd-dark-shadow) / 15%);
}
.gd-dock-indicator[data-ready="true"] { visibility: visible; transition: transform .36s cubic-bezier(.24, .89, .26, 1), width .36s cubic-bezier(.24, .89, .26, 1), height .36s cubic-bezier(.24, .89, .26, 1); }
.gd-dock-side .gd-dock-text, .gd-dock-short { display: none; }
.gd-dock-tip {
  display: none; position: absolute; left: calc(100% + 8px); z-index: 10; pointer-events: none;
  color: var(--gd-ink); background: var(--gd-surface); padding: 6px 10px; border: 1px solid var(--gd-rim);
  border-radius: 8px; box-shadow: 0 4px 12px rgb(var(--gd-dark-shadow) / 14%); white-space: nowrap;
}
.gd-dock-side a:is(:hover, :focus-visible) .gd-dock-tip { display: inline; }
.gd-footer { padding: 34px 4px 2px; display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.gd-footer > * {
  border-radius: 999px; border: 1px solid var(--gd-line); padding: 5px 11px; color: var(--gd-muted); font-size: 10.5px; font-weight: 700;
  background: var(--gd-raised); min-block-size: 26px; display: inline-flex; align-items: center; gap: 5px;
}

.gd-dialog {
  max-inline-size: min(calc(100% - 26px), 620px); inline-size: 100%;
  border-radius: 24px; border: 1px solid var(--gd-rim); color: var(--gd-ink); padding: 0;
  background: var(--gd-surface); box-shadow: 0 24px 80px rgb(var(--gd-dark-shadow) / 36%);
  margin: auto;
}
.gd-dialog::backdrop { background: rgb(23 23 23 / 46%); backdrop-filter: blur(6px); }
.gd-dialog-inner { padding: 20px; }
.gd-dialog-inner > header { display: flex; gap: 10px; align-items: center; justify-content: space-between; margin-bottom: 14px; }
.gd-dialog-inner h2 { font-size: 20px; font-weight: 800; letter-spacing: -.03em; }
.gd-command-input { inline-size: 100%; padding-inline: 11px; margin-bottom: 10px; min-block-size: 44px; }
.gd-command-input input { min-block-size: 42px; font-size: 13.5px; }
.gd-quick-list { display: grid; gap: 6px; }
.gd-quick-list button {
  display: flex; align-items: center; gap: 10px; width: 100%; padding: 10px;
  text-align: start; border: 1px solid var(--gd-line); border-radius: 12px; background: var(--gd-inner);
}
.gd-quick-list button:hover { background: var(--gd-raised); border-color: var(--gd-coral); }
.gd-quick-list button svg { width: 16px; height: 16px; color: var(--gd-coral); }
.gd-quick-list button div { flex: 1; }
.gd-quick-list strong, .gd-quick-list small { display: block; }
.gd-quick-list small { color: var(--gd-muted); margin-top: 2px; font-size: 11px; }
.gd-work-dialog-description { margin: 12px 0; line-height: 1.5; color: var(--gd-muted); }
.gd-work-facts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 7px; margin-bottom: 14px; }
.gd-work-facts div { border: 1px solid var(--gd-line); border-radius: 10px; padding: 9px; background: var(--gd-inner); }
.gd-work-facts dt { font-size: 10.5px; color: var(--gd-muted); }
.gd-work-facts dd { margin: 4px 0 0; font-weight: 780; font-size: 12px; }

.gd-brief-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}
.gd-brief-item {
  border: 1px solid var(--gd-line);
  border-radius: 16px;
  background: var(--gd-inner);
  padding: 11px 13px;
}
.gd-brief-item span { font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .12em; color: var(--gd-muted); }
.gd-brief-item strong { display: block; margin-top: 4px; font-size: 12.5px; font-weight: 780; color: var(--gd-ink); }
.gd-brief-item small { display: block; margin-top: 2px; font-size: 11px; color: var(--gd-muted); }

@media (max-width: 1060px) {
  .gd-surround { inline-size: calc(100% - 64px); }
  .gd-stage-scroll { padding-inline: 24px; }
  .gd-command-grid { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
  .gd-command-grid > .gd-command-chart { grid-column: 1; }
  .gd-command-side { grid-column: 2; }
  .gd-command-grid > .gd-activity { grid-column: 1 / -1; }
  .gd-lanes { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 1080px) {
  .gd-top { grid-template-columns: minmax(0, 1fr) auto; padding: 8px 10px; gap: 8px 10px; border-radius: 22px; }
  .gd-ask { grid-area: 2 / 1 / 3 / -1; min-block-size: 38px; }
  .gd-top-actions { grid-area: 1 / 2; }
}
@media (max-width: 760px) {
  .gd-surround { padding-top: 12px; padding-bottom: 84px; inline-size: calc(100% - 20px); }
  .gd-top { grid-template-columns: minmax(0, 1fr) auto; padding: 8px 10px; gap: 8px 10px; border-radius: 22px; }
  .gd-ask { grid-area: 2 / 1 / 3 / -1; min-block-size: 41px; }
  .gd-top-actions { grid-area: 1 / 2; }
  .gd-stage { border-radius: 24px; }
  .gd-stage-scroll { padding: 16px 14px 20px; }
  .gd-view-head { align-items: flex-start; flex-direction: column; gap: 10px; margin-bottom: 14px; }
  .gd-command-grid, .gd-analytics-grid, .gd-brief-strip { grid-template-columns: minmax(0, 1fr); }
  .gd-command-side, .gd-command-grid > .gd-activity { grid-column: 1; }
  .gd-metric-grid, .gd-lanes { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .gd-dock-side { display: none; }
  .gd-dock-bottom { position: sticky; bottom: 10px; left: auto; translate: none; margin: 14px auto 0; justify-content: space-between; max-width: 440px; }
  .gd-dock-bottom a { flex: 1; flex-direction: column; gap: 2px; padding: 4px 6px; min-block-size: 46px; line-height: 1.2; font-size: 9.5px; }
  .gd-dock-bottom .gd-dock-text { display: none; }
  .gd-dock-bottom .gd-dock-short { display: inline; }
}
@media (max-width: 480px) {
  .gd-metric-grid, .gd-lanes { grid-template-columns: 1fr; }
}
@media (prefers-reduced-motion: reduce) {
  .gd-app *, .gd-app *::before, .gd-app *::after { animation-duration: .01ms !important; transition-duration: .01ms !important; }
}
`;

const periods = ["All", "7 days", "30 days", "90 days"] as const;
type Period = (typeof periods)[number];

type GovernanceLane = "Needs review" | "Verified" | "Join Graph" | "Schema Contracts";
const governanceLanes: GovernanceLane[] = [
  "Needs review",
  "Verified",
  "Join Graph",
  "Schema Contracts",
];

type GovernanceCard = {
  id: string;
  name: string;
  description: string;
  system: string;
  owner: string;
  status: GovernanceLane;
  badge: string;
  hitlCard?: HITLCardSpec;
};

const numberFmt = new Intl.NumberFormat("en-US");
const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
}).format;
const usdCompact = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  maximumFractionDigits: 1,
}).format;

type ChartTone = "coral" | "ink" | "teal" | "ochre";
type CountFormat = "number" | "usd" | "compact" | "percent" | "raw";

function formatNumberByType(value: number, fmt: CountFormat, rawLabel?: string): string {
  if (fmt === "raw" && rawLabel) return rawLabel;
  if (fmt === "usd") return usd(value);
  if (fmt === "compact") return usdCompact(value);
  if (fmt === "percent") return `${value.toFixed(1)}%`;
  return numberFmt.format(Math.round(value));
}

function Counter({
  value,
  format = "number",
  rawLabel,
}: {
  value: number;
  format?: CountFormat;
  rawLabel?: string;
}) {
  const text = formatNumberByType(value, format, rawLabel);
  if (format === "raw" && rawLabel) {
    return <span>{rawLabel}</span>;
  }
  return (
    <>
      <span data-gd-count={value} data-format={format} aria-hidden="true">
        {text}
      </span>
      <span className="gd-sr">{text}</span>
    </>
  );
}

function Legend({ entries }: { entries: { label: string; tone: ChartTone }[] }) {
  return (
    <div className="gd-legend">
      {entries.map(({ label, tone }) => (
        <span key={label}>
          <i data-tone={tone} aria-hidden="true" />
          {label}
        </span>
      ))}
    </div>
  );
}

type Stack = { label: string; lower: number; upper: number };

function StackChart({
  items,
  labels,
  tones,
  format,
  title,
}: {
  items: Stack[];
  labels: [string, string];
  tones: [ChartTone, ChartTone];
  format: (value: number) => string;
  title: string;
}) {
  const [active, setActive] = useState<number | null>(null);
  const max = Math.max(1, ...items.map((item) => Math.abs(item.lower) + Math.abs(item.upper))) * 1.12;
  const selected = active === null ? undefined : items[active];

  return (
    <figure className="gd-stack" aria-label={title}>
      <div className="gd-stack-meta">
        <Legend entries={labels.map((label, index) => ({ label, tone: tones[index] }))} />
        {selected && (
          <span className="gd-chart-readout">
            {selected.label} · {format(selected.lower + selected.upper)}
          </span>
        )}
      </div>
      <div
        className="gd-stack-plot"
        style={{ "--gd-series-count": Math.max(1, items.length) } as CSSProperties}
        onMouseLeave={() => setActive(null)}
      >
        {items.map((item, index) => {
          const lowerMag = Math.max(0.01, Math.abs(item.lower));
          const upperMag = Math.max(0.01, Math.abs(item.upper));
          const totalMag = Math.abs(item.lower) + Math.abs(item.upper);
          return (
            <button
              type="button"
              className="gd-stack-column"
              key={`${item.label}-${index}`}
              aria-label={`${item.label}: ${format(item.lower)} ${labels[0]}, ${format(item.upper)} ${labels[1]}`}
              aria-pressed={active === index}
              onFocus={() => setActive(index)}
              onBlur={() => setActive(null)}
              onMouseEnter={() => setActive(index)}
              onClick={() => setActive(index)}
            >
              <span className="gd-stack-track" aria-hidden="true">
                <span
                  className="gd-stack-bar"
                  style={{ height: `${Math.max(8, (totalMag / max) * 100)}%` }}
                >
                  <i data-tone={tones[1]} style={{ flexGrow: upperMag }} />
                  <i data-tone={tones[0]} style={{ flexGrow: lowerMag }} />
                </span>
              </span>
              <span className="gd-stack-label" aria-hidden="true">
                {item.label}
              </span>
            </button>
          );
        })}
      </div>
    </figure>
  );
}

const ringTones: ChartTone[] = ["coral", "teal", "ink", "ochre"];

function formatRingValue(value: number, formatType?: string): string {
  const fmt = (formatType || "").toUpperCase();
  if (fmt === "CURRENCY") return usdCompact(value);
  if (fmt === "PERCENTAGE") return `${value.toFixed(1)}%`;
  return numberFmt.format(Math.round(value));
}

function MixRingChart({
  segments,
  totalLabel,
  totalValue,
  formatType,
  selectedLabel,
  onSliceSelect,
}: {
  segments: { label: string; pct: number; value: number }[];
  totalLabel: string;
  totalValue: number;
  formatType?: string;
  selectedLabel?: string;
  onSliceSelect?: (label: string | null) => void;
}) {
  const maskId = `gd-ring-${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const selectedIdx = selectedLabel
    ? segments.findIndex((s) => s.label === selectedLabel)
    : -1;
  const active = selectedIdx >= 0 ? selectedIdx : null;

  const handleToggle = (idx: number) => {
    const next = active === idx ? null : idx;
    if (onSliceSelect) {
      onSliceSelect(next === null ? null : segments[next].label);
    }
  };

  return (
    <div className="gd-device" aria-label="Segment composition breakdown">
      <div className="gd-device-ring">
        <svg viewBox="0 0 124 124" aria-hidden="true">
          <defs>
            <mask id={maskId}>
              <circle
                className="gd-donut-draw"
                cx="62"
                cy="62"
                r="47"
                fill="none"
                stroke="white"
                strokeWidth="15"
                pathLength="100"
                strokeDasharray="100 0"
                transform="rotate(-90 62 62)"
              />
            </mask>
          </defs>
          <circle cx="62" cy="62" r="47" fill="none" stroke="var(--gd-track)" strokeWidth="14" />
          <g mask={`url(#${maskId})`} transform="rotate(-90 62 62)">
            {segments.map((seg, index) => (
              <circle
                key={seg.label}
                cx="62"
                cy="62"
                r="47"
                pathLength="100"
                fill="none"
                strokeWidth="14"
                data-tone={ringTones[index % ringTones.length]}
                className="gd-device-segment"
                data-muted={active !== null && index !== active}
                strokeDasharray={`${Math.max(0, seg.pct - 1.1)} 100`}
                strokeDashoffset={-segments
                  .slice(0, index)
                  .reduce((sum, item) => sum + item.pct, 0)}
              />
            ))}
          </g>
        </svg>
        <div className="gd-device-total">
          <strong>
            {active === null ? (
              <Counter
                value={totalValue}
                format={
                  (formatType || "").toUpperCase() === "CURRENCY"
                    ? "compact"
                    : (formatType || "").toUpperCase() === "PERCENTAGE"
                    ? "percent"
                    : "number"
                }
              />
            ) : (
              formatRingValue(segments[active].value, formatType)
            )}
          </strong>
          <span>{active === null ? totalLabel : segments[active].label}</span>
        </div>
      </div>
      <div className="gd-device-list">
        {segments.map((seg, index) => (
          <button
            type="button"
            key={seg.label}
            aria-pressed={active === index}
            aria-label={`${seg.label}, ${seg.pct.toFixed(0)}%`}
            onClick={() => handleToggle(index)}
          >
            <span>
              <i data-tone={ringTones[index % ringTones.length]} aria-hidden="true" />
              {seg.label}
            </span>
            <span className="gd-mix-track" aria-hidden="true">
              <i
                className="gd-fill"
                data-tone={ringTones[index % ringTones.length]}
                style={{ width: `${seg.pct}%` }}
              />
            </span>
            <strong>{seg.pct.toFixed(0)}%</strong>
          </button>
        ))}
      </div>
    </div>
  );
}

function Panel({
  title,
  subtitle,
  action,
  className = "",
  children,
}: {
  title: string;
  subtitle?: string;
  action?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section className={`gd-panel ${className}`} data-gd-enter>
      <header className="gd-panel-head">
        <div>
          <h2>{title}</h2>
          {subtitle && <p>{subtitle}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}

type View = "command" | "trends" | "metrics" | "report";
type DrawerKind = "repairs" | "schema" | null;

type MetricProps = {
  title: string;
  icon: ReactNode;
  value: number;
  format?: CountFormat;
  rawLabel?: string;
  change?: string;
  detail?: string;
  tone?: "teal" | "coral";
  tooltip?: string;
  onShowMath?: () => void;
};

function Metric({ title, icon, value, format, rawLabel, change, detail, tone, tooltip, onShowMath }: MetricProps) {
  return (
    <article className="gd-metric group/kpi relative" data-tone={tone} data-gd-enter title={tooltip}>
      <div className="gd-metric-head">
        <span className="flex items-center gap-1.5">
          {title}
          {tooltip && (
            <span
              tabIndex={0}
              aria-label={tooltip}
              className="inline-flex cursor-help items-center text-[var(--gd-muted)] opacity-75 hover:opacity-100"
            >
              <Info className="h-3.5 w-3.5" aria-hidden="true" />
            </span>
          )}
        </span>
        <span className="gd-metric-icon" aria-hidden="true">
          {icon}
        </span>
      </div>
      <strong className="gd-metric-value">
        <Counter value={value} format={format} rawLabel={rawLabel} />
      </strong>
      <div className="gd-metric-caption">
        {change && (
          <span className="gd-delta" data-attention={tone === "coral"}>
            {change.startsWith("−") || change.startsWith("-") ? (
              <ArrowDownRight aria-hidden="true" />
            ) : (
              <ArrowUpRight aria-hidden="true" />
            )}
            {change}
          </span>
        )}
        <span>{detail ?? "verified period"}</span>
        {onShowMath && (
          <button
            type="button"
            onClick={onShowMath}
            className="ml-auto cursor-pointer rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2 py-0.5 text-[10px] font-bold text-[var(--gd-ink)] transition-colors hover:border-[var(--gd-primary)]"
            title="Inspect Receipt ID, formula, DuckDB SQL, rows, and filters"
          >
            Receipt
          </button>
        )}
      </div>
    </article>
  );
}

function StatusPill({ status }: { status: string }) {
  const color =
    status === "Complete" || status === "Verified" || status === "Safe" || status === "Favorable"
      ? "teal"
      : status === "Needs review" || status === "Spike" || status === "Risk" || status === "Adverse"
      ? "coral"
      : "ink";
  return (
    <span className="gd-status" data-state={color}>
      <i aria-hidden="true" />
      {status}
    </span>
  );
}

interface IntelligenceFeedRow {
  id: string;
  event: string;
  source: string;
  status: string;
  metric: string;
}

function IntelligenceFeedTable({ rows }: { rows: IntelligenceFeedRow[] }) {
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("All signals");
  const statuses = ["All signals", ...Array.from(new Set(rows.map((r) => r.status)))];
  const visible = rows.filter(
    (item) =>
      [item.event, item.source, item.status, item.metric]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()) &&
      (status === "All signals" || item.status === status)
  );

  return (
    <Panel
      title="Intelligence & Integrity Signals"
      subtitle="Live Kitagawa drivers, Z-score anomalies, and join diagnostics"
      className="gd-activity"
      action={
        <div className="gd-table-tools">
          <label className="gd-search">
            <Search aria-hidden="true" />
            <input
              type="search"
              placeholder="Filter signals"
              aria-label="Filter signals"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <label className="gd-filter">
            <Filter aria-hidden="true" />
            <select
              aria-label="Filter signal type"
              value={status}
              onChange={(event) => setStatus(event.target.value)}
            >
              {statuses.map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
          </label>
        </div>
      }
    >
      <div className="gd-table-scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">Signal / Driver</th>
              <th scope="col">Table / Dimension</th>
              <th scope="col">State</th>
              <th scope="col">Impact</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((item) => (
              <tr key={item.id}>
                <td>{item.event}</td>
                <td>{item.source}</td>
                <td>
                  <StatusPill status={item.status} />
                </td>
                <td>{item.metric}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {visible.length === 0 && (
        <p className="gd-empty" role="status">
          No matching analytical signals.
        </p>
      )}
    </Panel>
  );
}

function inferCountFormat(kpi: HeroKPI): CountFormat {
  if (kpi.value_formatted) return "raw";
  const fmt = kpi.format_type.toLowerCase();
  if (fmt === "currency") return "usd";
  if (fmt === "percent" || fmt === "percentage") return "percent";
  return "raw";
}

const DOMAIN_DISPLAY_MAP: Record<string, string> = {
  ECOMMERCE_RETAIL: "E-Commerce & Retail",
  INDUSTRIAL_MANUFACTURING: "Industrial & Manufacturing",
  B2B_SAAS: "B2B SaaS & Revenue",
  OPERATIONS_LOGISTICS: "Operations & Logistics",
  FINANCE_TREASURY: "Finance & Treasury",
  HEALTHCARE_OPS: "Healthcare Operations",
  MARKETING_GROWTH: "Marketing & Growth",
  GENERAL_ENTERPRISE: "General Enterprise",
};

function formatDomainLabel(domain?: string): string {
  if (!domain) return "Autonomous BI";
  const key = domain.trim().toUpperCase();
  if (DOMAIN_DISPLAY_MAP[key]) return DOMAIN_DISPLAY_MAP[key];
  return domain
    .toLowerCase()
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

function GoalTrackerWidget({
  kpiName,
  currentTotal,
  dailyAvgRate,
  recentDailyRate,
}: {
  kpiName: string;
  currentTotal: number;
  dailyAvgRate: number;
  recentDailyRate: number;
}) {
  const suggestedDefault = Math.max(
    1000,
    Math.ceil((currentTotal * 1.35) / 1000) * 1000
  );
  const [targetInput, setTargetInput] = useState<string>(String(suggestedDefault));
  const [daysInput, setDaysInput] = useState<string>("30");

  const targetVal = Number(targetInput) || suggestedDefault;
  const daysVal = Math.max(1, Number(daysInput) || 30);
  const pace = computeGoalPacing(
    currentTotal,
    dailyAvgRate,
    recentDailyRate,
    targetVal,
    daysVal
  );

  return (
    <div className="rounded-2xl border border-[var(--gd-line)] bg-[var(--gd-card)] p-4 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="text-[10px] font-bold uppercase tracking-wider text-[var(--gd-primary)]">
            Custom Target Pacing · {kpiName}
          </span>
          <div className="mt-0.5 text-[11px] text-[var(--gd-muted)]">
            Current: <b className="text-[var(--gd-ink)]">{numberFmt.format(Math.round(currentTotal))}</b> · Recent flow:{" "}
            <b className="text-[var(--gd-ink)]">{numberFmt.format(Math.round(recentDailyRate || dailyAvgRate))}/day</b>
          </div>
        </div>
        <span
          className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider ${
            pace.onTrack
              ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
              : "border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-300"
          }`}
        >
          {pace.onTrack ? "On Track" : "Off Track"}
        </span>
      </div>

      <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-4">
        <label className="flex flex-col gap-1">
          <span className="text-[10px] font-semibold text-[var(--gd-muted)]">Target Goal</span>
          <input
            type="number"
            min={1}
            value={targetInput}
            onChange={(e) => setTargetInput(e.target.value)}
            aria-label="Target goal value"
            className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-1.5 text-xs font-semibold tabular-nums text-[var(--gd-ink)]"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-[10px] font-semibold text-[var(--gd-muted)]">Deadline (days)</span>
          <input
            type="number"
            min={1}
            max={3650}
            value={daysInput}
            onChange={(e) => setDaysInput(e.target.value)}
            aria-label="Deadline in days"
            className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-1.5 text-xs font-semibold tabular-nums text-[var(--gd-ink)]"
          />
        </label>
        <div className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-1.5">
          <span className="block text-[10px] font-semibold text-[var(--gd-muted)]">Required Daily Rate</span>
          <strong className="tabular-nums text-[var(--gd-ink)]">
            {numberFmt.format(Math.round(pace.requiredDailyRate))}/day
          </strong>
        </div>
        <div className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-1.5">
          <span className="block text-[10px] font-semibold text-[var(--gd-muted)]">Projected in {daysVal}d</span>
          <strong className="tabular-nums text-[var(--gd-ink)]">
            {numberFmt.format(Math.round(pace.projectedTotal))}
            {pace.estimatedDaysAtCurrentFlow !== null && pace.gap > 0
              ? ` (~${pace.estimatedDaysAtCurrentFlow}d ETA)`
              : ""}
          </strong>
        </div>
      </div>
    </div>
  );
}

function CrestIcon({ kind, className = "h-5 w-5" }: { kind: CrestIconId; className?: string }) {
  if (kind === "coffee") return <Coffee className={className} aria-hidden="true" />;
  if (kind === "shopping") return <ShoppingBag className={className} aria-hidden="true" />;
  if (kind === "layers") return <Layers className={className} aria-hidden="true" />;
  if (kind === "truck") return <Truck className={className} aria-hidden="true" />;
  if (kind === "finance") return <Landmark className={className} aria-hidden="true" />;
  return <Sparkles className={className} aria-hidden="true" />;
}

function CommandView({
  spec,
  kpis,
  hitlCards,
  joins,
  confidence,
  feedRows,
  theme = "light",
  brandPersona,
  brandOverride,
  onUpdateBrandOverride,
  activeFilters = {},
  onSlice,
  open,
  onOpenDrawer,
  onAskKpi,
  onShowMath,
  onShowReceipt,
  isMutating = false,
  executiveMode = true,
  onReviewAiProposal,
  onRefreshAiProposals,
}: {
  spec?: DashboardSpec | null;
  kpis: HeroKPI[];
  hitlCards: HITLCardSpec[];
  joins: JoinEdgeSpec[];
  confidence?: number;
  feedRows: IntelligenceFeedRow[];
  theme?: "light" | "dark";
  brandPersona: BrandPersona;
  brandOverride?: BrandCustomizationOverride;
  onUpdateBrandOverride?: (next: BrandCustomizationOverride) => void;
  activeFilters?: Record<string, string[]>;
  onSlice?: (filters: Record<string, string>) => Promise<void>;
  open: (view: View) => void;
  onOpenDrawer?: (drawer: DrawerKind) => void;
  onAskKpi?: (kpi: HeroKPI) => void;
  onShowMath?: (kpi: HeroKPI) => void;
  onShowReceipt?: (target: ReceiptModalTarget) => void;
  isMutating?: boolean;
  executiveMode?: boolean;
  onReviewAiProposal?: (payload: AIProposalDecisionPayload) => Promise<DashboardSpec | null>;
  onRefreshAiProposals?: () => Promise<DashboardSpec | null>;
}) {
  const showTech = shouldShowTechnicalDetails(executiveMode);
  const [showCustomize, setShowCustomize] = useState(false);
  const [showInsightsDrawer, setShowInsightsDrawer] = useState(false);
  const [draftTitle, setDraftTitle] = useState(brandOverride?.title || "");
  const [draftTagline, setDraftTagline] = useState(brandOverride?.tagline || "");

  const aiProposals = spec?.ai_proposals;
  const pendingKpiProposals = (aiProposals?.kpi_proposals || []).filter((p) => p.status === "pending");
  const pendingTitles =
    aiProposals?.titles_status === "pending" &&
    (Object.keys(aiProposals?.chart_title_proposals || {}).length > 0 || Boolean(aiProposals?.brand_title));
  const approvedTitles = aiProposals?.titles_status === "approved";

  const topFourKpis = kpis.slice(0, 4);
  const unresolvedCount = hitlCards.filter((c) => !c.resolved).length;
  const verifiedPct = Math.round((spec?.confidence_score ?? confidence ?? 0) * 100);
  const topFindings = (spec?.investigation?.findings || spec?.report?.findings || []).slice(0, 3);
  const pacing = spec?.report?.trend_pacing;

  const flatFilters = useMemo(() => {
    const out: Record<string, string> = {};
    for (const [k, vals] of Object.entries(activeFilters || {})) {
      if (vals && vals.length > 0) out[k] = vals[0];
    }
    return out;
  }, [activeFilters]);

  const inlineDimensions = useMemo(
    () => Object.entries(spec?.dimension_values || {}).slice(0, 2),
    [spec?.dimension_values]
  );

  const { trendChart, leaderBarChart, shareDonutChart, secondaryBarChart } = useMemo(
    () => pickExecutiveCharts(spec?.charts || []),
    [spec?.charts]
  );

  const spotlightItems = useMemo(() => extractTopSpotlightItems(spec), [spec]);
  const row2CardCount = 1 + (leaderBarChart ? 1 : 0) + (shareDonutChart ? 1 : 0);
  const row2ColSpan =
    row2CardCount === 1 ? "lg:col-span-12" : row2CardCount === 2 ? "lg:col-span-6" : "lg:col-span-4";
  const hasDrivers =
    Boolean(spec?.kitagawa_drivers && spec.kitagawa_drivers.top_drivers.length > 0) ||
    Boolean(secondaryBarChart);
  const hasSpotlight = spotlightItems.length > 0;

  const accentHex = brandPersona.palette.accentHex;
  const mutedHex = brandPersona.palette.mutedHex;
  const medallionBg =
    theme === "dark" ? brandPersona.palette.medallionBgDark : brandPersona.palette.medallionBgLight;

  const handleToggleSlice = async (dimCol?: string | null, val?: string) => {
    if (!onSlice || !dimCol || !val) return;
    const next = { ...flatFilters };
    if (next[dimCol] === val) delete next[dimCol];
    else next[dimCol] = val;
    await onSlice(next);
  };

  return (
    <div className="space-y-4">
      {/* Row 0: Branded Editorial Masthead + Inline Top Slicers */}
      <section className="rounded-[22px] border border-[var(--gd-rim)] bg-[var(--gd-raised)] p-4 shadow-[0_6px_22px_rgb(var(--gd-dark-shadow)/7%)]">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex min-w-0 items-center gap-3.5">
            <div
              className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl shadow-sm"
              style={{ backgroundColor: accentHex, color: "#ffffff" }}
            >
              <CrestIcon kind={brandPersona.crestIcon} className="h-6 w-6" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="truncate text-lg font-extrabold tracking-tight text-[var(--gd-ink)] sm:text-xl">
                  {brandPersona.title}
                </h2>
                <span
                  className="rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider"
                  style={{ backgroundColor: medallionBg, color: accentHex }}
                >
                  {verifiedPct}% {unresolvedCount > 0 ? "Review Open" : "Verified"}
                </span>
              </div>
              <p className="mt-0.5 truncate text-xs italic text-[var(--gd-muted)]">
                {brandPersona.tagline}
              </p>
            </div>
          </div>

          {/* Inline Slicers + Personalize Controls */}
          <div className="flex flex-wrap items-center gap-2.5">
            {onSlice &&
              inlineDimensions.map(([dimCol, vals]) => (
                <label
                  key={dimCol}
                  className="flex items-center gap-2 rounded-xl border border-[var(--gd-line)] bg-[var(--gd-inner)] px-3 py-1.5 text-xs"
                >
                  <span className="text-[10.5px] font-bold uppercase tracking-wider text-[var(--gd-muted)]">
                    {dimCol.replace(/_/g, " ")}
                  </span>
                  <select
                    aria-label={`Slice dashboard by ${dimCol}`}
                    value={flatFilters[dimCol] || ""}
                    onChange={(e) => {
                      const next = { ...flatFilters };
                      if (e.target.value) next[dimCol] = e.target.value;
                      else delete next[dimCol];
                      void onSlice(next);
                    }}
                    className="max-w-[130px] truncate bg-transparent font-bold text-[var(--gd-ink)] focus:outline-none"
                  >
                    <option value="">All ({vals.length})</option>
                    {vals.map((v) => (
                      <option key={v} value={v}>
                        {v}
                      </option>
                    ))}
                  </select>
                </label>
              ))}

            <button
              type="button"
              onClick={() => setShowInsightsDrawer((v) => !v)}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-[var(--gd-line)] bg-[var(--gd-inner)] px-3 py-2 text-[11px] font-bold text-[var(--gd-ink)] transition-colors hover:border-[var(--gd-primary)]"
            >
              <Zap className="h-3.5 w-3.5" style={{ color: accentHex }} />
              {topFindings.length > 0 ? `${topFindings.length} Insights & Goal` : "Goal Pace"}
            </button>

            {onUpdateBrandOverride && (
              <button
                type="button"
                onClick={() => {
                  setDraftTitle(brandOverride?.title || brandPersona.title);
                  setDraftTagline(brandOverride?.tagline || brandPersona.tagline);
                  setShowCustomize((v) => !v);
                }}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-[var(--gd-line)] bg-[var(--gd-inner)] px-3 py-2 text-[11px] font-bold text-[var(--gd-ink)] transition-colors hover:border-[var(--gd-primary)]"
                title="Customize dashboard brand title, tagline, and theme palette"
              >
                <Palette className="h-3.5 w-3.5" style={{ color: accentHex }} />
                Personalize
              </button>
            )}
          </div>
        </div>

        {/* Inline Personalize Drawer */}
        {showCustomize && onUpdateBrandOverride && (
          <div className="mt-3.5 grid grid-cols-1 gap-3 border-t border-[var(--gd-line)] pt-3.5 text-xs md:grid-cols-12">
            <label className="flex flex-col gap-1 md:col-span-4">
              <span className="text-[10px] font-bold uppercase tracking-wider text-[var(--gd-muted)]">
                Dashboard Brand Title
              </span>
              <input
                type="text"
                value={draftTitle}
                onChange={(e) => setDraftTitle(e.target.value)}
                placeholder={brandPersona.title}
                className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-1.5 text-xs font-semibold text-[var(--gd-ink)]"
              />
            </label>
            <label className="flex flex-col gap-1 md:col-span-4">
              <span className="text-[10px] font-bold uppercase tracking-wider text-[var(--gd-muted)]">
                Subtitle Tagline
              </span>
              <input
                type="text"
                value={draftTagline}
                onChange={(e) => setDraftTagline(e.target.value)}
                placeholder={brandPersona.tagline}
                className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-1.5 text-xs text-[var(--gd-ink)]"
              />
            </label>
            <div className="flex flex-wrap items-end justify-between gap-2 md:col-span-4">
              <div className="flex items-center gap-1.5">
                {(Object.keys(BRAND_PALETTES) as BrandThemeId[]).map((tid) => {
                  const pal = BRAND_PALETTES[tid];
                  const activePal = brandPersona.palette.id === tid;
                  return (
                    <button
                      key={tid}
                      type="button"
                      title={pal.name}
                      aria-label={`Select ${pal.name} theme`}
                      onClick={() =>
                        onUpdateBrandOverride({
                          ...brandOverride,
                          title: draftTitle,
                          tagline: draftTagline,
                          themeId: tid,
                        })
                      }
                      className={`h-7 w-7 cursor-pointer rounded-full border-2 transition-transform ${
                        activePal ? "scale-110 border-[var(--gd-ink)]" : "border-transparent opacity-80 hover:opacity-100"
                      }`}
                      style={{ backgroundColor: pal.accentHex }}
                    />
                  );
                })}
              </div>
              <div className="flex items-center gap-1.5">
                {onRefreshAiProposals && (
                  <button
                    type="button"
                    disabled={isMutating}
                    onClick={() => void onRefreshAiProposals()}
                    className="gd-secondary !min-h-8 !px-2.5 text-[11px]"
                    title="Ask Gemini to propose domain KPIs and business-friendly chart titles"
                  >
                    <Sparkles className="h-3 w-3" />
                    AI Ideas
                  </button>
                )}
                {approvedTitles && onReviewAiProposal && (
                  <button
                    type="button"
                    disabled={isMutating}
                    onClick={() => void onReviewAiProposal({ proposal_type: "chart_titles", approve: false })}
                    className="gd-secondary !min-h-8 !px-2.5 text-[11px]"
                  >
                    Raw Titles
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => {
                    onUpdateBrandOverride({});
                    setShowCustomize(false);
                  }}
                  className="gd-secondary !min-h-8 !px-2.5 text-[11px]"
                >
                  Auto
                </button>
                <button
                  type="button"
                  onClick={() => {
                    onUpdateBrandOverride({
                      ...brandOverride,
                      title: draftTitle.trim() || undefined,
                      tagline: draftTagline.trim() || undefined,
                    });
                    setShowCustomize(false);
                  }}
                  className="gd-primary !min-h-8 !px-3 text-[11px]"
                >
                  Apply
                </button>
              </div>
            </div>
          </div>
        )}
      </section>

      {/* Supervised Gemini Analytics Proposals (KPI & Business Chart Titles) */}
      {(pendingKpiProposals.length > 0 || pendingTitles) && onReviewAiProposal && (
        <section className="rounded-[22px] border border-[var(--gd-rim)] bg-[var(--gd-raised)] p-4 shadow-[0_6px_20px_rgb(var(--gd-dark-shadow)/6%)]">
          <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span
                className="flex h-7 w-7 items-center justify-center rounded-full"
                style={{ backgroundColor: medallionBg, color: accentHex }}
              >
                <Sparkles className="h-3.5 w-3.5" />
              </span>
              <div>
                <h3 className="text-xs font-extrabold uppercase tracking-wider text-[var(--gd-ink)]">
                  Gemini Analytics Proposals · Supervised Approval
                </h3>
                <p className="text-[11px] text-[var(--gd-muted)]">
                  Schema-grounded suggestions awaiting your approval — nothing mutates KPIs without permission.
                </p>
              </div>
            </div>
          </div>

          <div className="space-y-2.5">
            {pendingKpiProposals.map((p) => (
              <div
                key={p.proposal_id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--gd-line)] bg-[var(--gd-inner)] px-3.5 py-2.5 text-xs"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <strong className="text-[var(--gd-ink)]">{p.display_name}</strong>
                    <code className="rounded bg-[var(--gd-surface)] px-1.5 py-0.5 text-[10.5px] font-semibold text-[var(--gd-ink)]">
                      {p.formula_expr}
                    </code>
                    <span className="text-[10px] font-bold uppercase text-[var(--gd-muted)]">
                      {p.format_type}
                    </span>
                  </div>
                  <p className="mt-0.5 text-[11px] text-[var(--gd-muted)]">{p.rationale}</p>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <button
                    type="button"
                    disabled={isMutating}
                    onClick={() =>
                      void onReviewAiProposal({
                        proposal_type: "kpi",
                        proposal_id: p.proposal_id,
                        approve: false,
                      })
                    }
                    className="gd-secondary !min-h-8 !px-3 text-[11px]"
                  >
                    Skip
                  </button>
                  <button
                    type="button"
                    disabled={isMutating}
                    onClick={() =>
                      void onReviewAiProposal({
                        proposal_type: "kpi",
                        proposal_id: p.proposal_id,
                        approve: true,
                      })
                    }
                    className="gd-primary !min-h-8 !px-3 text-[11px]"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Approve &amp; Compute
                  </button>
                </div>
              </div>
            ))}

            {pendingTitles && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--gd-line)] bg-[var(--gd-inner)] px-3.5 py-2.5 text-xs">
                <div className="min-w-0 flex-1">
                  <strong className="text-[var(--gd-ink)]">
                    Business-Friendly Chart Titles &amp; Dataset Headline
                  </strong>
                  <div className="mt-1 flex flex-wrap gap-1.5 text-[11px] text-[var(--gd-muted)]">
                    {aiProposals?.brand_title && (
                      <span className="rounded-md bg-[var(--gd-surface)] px-2 py-0.5">
                        Brand: <b>{aiProposals.brand_title}</b>
                      </span>
                    )}
                    {Object.values(aiProposals?.chart_title_proposals || {})
                      .slice(0, 3)
                      .map((ct, i) => (
                        <span key={i} className="rounded-md bg-[var(--gd-surface)] px-2 py-0.5">
                          {ct.original_title ? `${ct.original_title} → ` : ""}
                          <b>{ct.title}</b>
                        </span>
                      ))}
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <button
                    type="button"
                    disabled={isMutating}
                    onClick={() =>
                      void onReviewAiProposal({ proposal_type: "chart_titles", approve: false })
                    }
                    className="gd-secondary !min-h-8 !px-3 text-[11px]"
                  >
                    Keep Raw
                  </button>
                  <button
                    type="button"
                    disabled={isMutating}
                    onClick={() =>
                      void onReviewAiProposal({ proposal_type: "chart_titles", approve: true })
                    }
                    className="gd-primary !min-h-8 !px-3 text-[11px]"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Apply Business Labels
                  </button>
                </div>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Optional Expandable 3 Insights & Custom Target Goal Drawer */}
      {showInsightsDrawer && (topFindings.length > 0 || pacing) && (
        <div className="space-y-3 rounded-[22px] border border-[var(--gd-rim)] bg-[var(--gd-card)] p-4">
          {topFindings.length > 0 && (
            <div>
              <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-xs font-extrabold uppercase tracking-wider" style={{ color: accentHex }}>
                  3 Things to Know First
                </h3>
                <button
                  type="button"
                  onClick={() => open("report")}
                  className="cursor-pointer text-[11px] font-bold hover:underline"
                  style={{ color: accentHex }}
                >
                  Open Executive Brief →
                </button>
              </div>
              <div className="grid grid-cols-1 gap-2.5 md:grid-cols-3">
                {topFindings.map((f, idx) => (
                  <div
                    key={f.finding_id}
                    className="flex flex-col justify-between rounded-xl border border-[var(--gd-line)] bg-[var(--gd-inner)] p-3 text-xs"
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold text-[var(--gd-ink)]">
                          {idx + 1}. {f.title}
                        </span>
                        {f.n_samples && (
                          <span className="shrink-0 rounded-full border border-[var(--gd-line)] bg-[var(--gd-card)] px-1.5 py-0.5 text-[10px] font-semibold tabular-nums text-[var(--gd-muted)]">
                            n={f.n_samples}
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-[11.5px] leading-relaxed text-[var(--gd-muted)]">
                        {f.plain_summary || f.evidence}
                      </p>
                    </div>
                    {f.next_action && (
                      <div className="mt-2 border-t border-[var(--gd-line)] pt-1.5 text-[10.5px] font-semibold" style={{ color: accentHex }}>
                        Next: {f.next_action}
                      </div>
                    )}
                    {onShowReceipt && f.receipt && (
                      <div className="mt-2 flex items-center justify-between gap-2 border-t border-[var(--gd-line)] pt-1.5 text-[10px]">
                        <span className="font-mono text-[var(--gd-muted)]">{f.receipt.receipt_id || "RCP"}</span>
                        <button
                          type="button"
                          onClick={() =>
                            onShowReceipt({
                              title: f.title,
                              valueFormatted: f.is_significant ? "Verified Driver" : "Qualified Finding",
                              badge: f.category,
                              provenance: f.receipt,
                            })
                          }
                          className="cursor-pointer rounded-full border border-[var(--gd-line)] bg-[var(--gd-card)] px-2 py-0.5 font-bold text-[var(--gd-ink)] hover:border-[var(--gd-primary)]"
                        >
                          Receipt
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
          {pacing && (
            <GoalTrackerWidget
              kpiName={pacing.kpi_name}
              currentTotal={pacing.current_total}
              dailyAvgRate={pacing.daily_avg_rate}
              recentDailyRate={pacing.recent_daily_rate}
            />
          )}
        </div>
      )}

      {/* Row 1: Responsive Equal KPI Medallion Cards (1-4 columns matching actual KPI count) */}
      <div
        className={
          topFourKpis.length <= 1
            ? "grid grid-cols-1 gap-3.5"
            : topFourKpis.length === 2
            ? "grid grid-cols-1 gap-3.5 sm:grid-cols-2"
            : topFourKpis.length === 3
            ? "grid grid-cols-1 gap-3.5 sm:grid-cols-2 xl:grid-cols-3"
            : "grid grid-cols-1 gap-3.5 sm:grid-cols-2 xl:grid-cols-4"
        }
      >
        {topFourKpis.length > 0 ? (
          topFourKpis.map((kpi, idx) => {
            const KpiIcon =
              idx === 0 ? (
                <CrestIcon kind={brandPersona.crestIcon} className="h-5 w-5" />
              ) : idx === 1 ? (
                <TrendingUp className="h-5 w-5" />
              ) : idx === 2 ? (
                <Zap className="h-5 w-5" />
              ) : (
                <CircleDollarSign className="h-5 w-5" />
              );
              const kpiTooltip = formatKpiTooltipText(kpi);
              return (
              <article
                key={kpi.kpi_name}
                data-gd-enter
                title={kpiTooltip}
                className="group/kpi relative flex flex-col justify-between rounded-[20px] border border-[var(--gd-rim)] bg-[var(--gd-raised)] p-4 shadow-[0_4px_16px_rgb(var(--gd-dark-shadow)/5%)] transition-transform hover:-translate-y-0.5"
              >
                <div className="flex items-center gap-3.5">
                  <div
                    className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full"
                    style={{ backgroundColor: medallionBg, color: accentHex }}
                  >
                    {KpiIcon}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-[var(--gd-muted)]">
                      <span className="truncate">{kpi.display_name}</span>
                      <span
                        tabIndex={0}
                        aria-label={kpiTooltip}
                        className="inline-flex shrink-0 cursor-help items-center opacity-70 transition-opacity hover:opacity-100 focus:opacity-100"
                      >
                        <Info className="h-3.5 w-3.5" aria-hidden="true" />
                      </span>
                    </div>
                    <div className="mt-0.5 truncate text-2xl font-extrabold tracking-tight tabular-nums text-[var(--gd-ink)]">
                      <Counter
                        value={kpi.value_raw}
                        format={inferCountFormat(kpi)}
                        rawLabel={kpi.value_formatted}
                      />
                    </div>
                  </div>
                </div>
                <div
                  role="tooltip"
                  className="pointer-events-none absolute right-3 bottom-[calc(100%-6px)] left-3 z-20 hidden rounded-xl border border-[var(--gd-rim)] bg-[var(--gd-surface)] px-3 py-2 text-[11px] font-medium leading-snug text-[var(--gd-ink)] shadow-lg backdrop-blur-md group-hover/kpi:block group-focus-within/kpi:block"
                >
                  {kpiTooltip}
                </div>
                <div className="mt-3 flex items-center justify-between gap-2 border-t border-[var(--gd-line)] pt-2 text-[11px]">
                  <span className="truncate text-[var(--gd-muted)]">
                    <b
                      className={
                        kpi.trend_dir === "DOWN" ? "text-rose-600 dark:text-rose-400" : ""
                      }
                      style={kpi.trend_dir !== "DOWN" ? { color: accentHex } : undefined}
                    >
                      {kpi.delta_display}
                    </b>{" "}
                    {kpi.prev_formatted && kpi.prev_formatted !== "N/A"
                      ? `vs ${kpi.prev_formatted}`
                      : `· ${kpi.contract_badge}`}
                  </span>
                  <div className="flex shrink-0 items-center gap-1">
                    {onAskKpi && (
                      <button
                        type="button"
                        onClick={() => onAskKpi(kpi)}
                        className="cursor-pointer rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2 py-0.5 text-[10px] font-bold text-[var(--gd-ink)] hover:border-[var(--gd-primary)]"
                      >
                        Ask
                      </button>
                    )}
                    {onShowMath && (
                      <button
                        type="button"
                        onClick={() => onShowMath(kpi)}
                        className="cursor-pointer rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2 py-0.5 text-[10px] font-bold text-[var(--gd-ink)] hover:border-[var(--gd-primary)]"
                        title="Inspect Verified Receipt ID, formula, SQL, rows, and filters"
                      >
                        Receipt
                      </button>
                    )}
                  </div>
                </div>
              </article>
            );
          })
        ) : (
          <div className="sm:col-span-2 xl:col-span-4 rounded-[20px] border border-[var(--gd-rim)] bg-[var(--gd-card)] p-5 text-xs text-[var(--gd-muted)]">
            Upload or run a workbook to compute verified headline KPIs.
          </div>
        )}
      </div>

      {/* Row 2: Adaptive 1/2/3-Column Visual Grid (Trajectory/Overview + Ranked Bars + Mix Donut) */}
      <div className="grid grid-cols-1 gap-3.5 lg:grid-cols-12">
        {/* Card 1: Trajectory / Summary */}
        <section className={`rounded-[22px] border border-[var(--gd-rim)] bg-[var(--gd-raised)] p-4 shadow-[0_6px_20px_rgb(var(--gd-dark-shadow)/6%)] ${row2ColSpan}`}>
          <div className="mb-2 flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="truncate text-sm font-extrabold text-[var(--gd-ink)]">
                {trendChart ? trendChart.title : "Performance Trajectory"}
              </h3>
              <p className="truncate text-[11px] text-[var(--gd-muted)]">
                {trendChart ? trendChart.subtitle : "Dataset footprint & active window"}
              </p>
            </div>
            <button
              type="button"
              onClick={() => open("trends")}
              className="shrink-0 cursor-pointer text-[11px] font-bold hover:underline"
              style={{ color: accentHex }}
            >
              Trends →
            </button>
          </div>
          {trendChart ? (
            <SingleEChart
              chart={trendChart}
              theme={theme}
              paletteSeries={brandPersona.palette.paletteSeries}
              accentHex={accentHex}
              mutedHex={mutedHex}
              height={235}
            />
          ) : (
            <div className="flex h-[235px] flex-col justify-between rounded-2xl bg-[var(--gd-inner)] p-4 text-xs">
              <div>
                <span className="text-[10px] font-bold uppercase tracking-wider text-[var(--gd-muted)]">
                  Verified Snapshot
                </span>
                <div className="mt-1 text-lg font-extrabold text-[var(--gd-ink)]">
                  {kpis[0]?.value_formatted || "—"}
                </div>
                <p className="mt-1 text-[11px] text-[var(--gd-muted)]">
                  No temporal date column found for time-series forecasting; categorical distributions and driver rankings remain active.
                </p>
              </div>
              <div className="space-y-1.5 border-t border-[var(--gd-line)] pt-2.5">
                {Object.entries(spec?.table_row_counts || {}).slice(0, 3).map(([tbl, cnt]) => (
                  <div key={tbl} className="flex items-center justify-between text-[11px]">
                    <span className="font-semibold text-[var(--gd-muted)]">{tbl}</span>
                    <strong className="tabular-nums text-[var(--gd-ink)]">{numberFmt.format(cnt)} rows</strong>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Card 2: Ranked Leader Bar (#1 Accent, #2..N Muted) */}
        {leaderBarChart && (
        <section className={`rounded-[22px] border border-[var(--gd-rim)] bg-[var(--gd-raised)] p-4 shadow-[0_6px_20px_rgb(var(--gd-dark-shadow)/6%)] ${row2ColSpan}`}>
          <div className="mb-2 flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="truncate text-sm font-extrabold text-[var(--gd-ink)]">
                {leaderBarChart.title}
              </h3>
              <p className="truncate text-[11px] text-[var(--gd-muted)]">
                #1 highlighted · Click a bar to filter
              </p>
            </div>
            <button
              type="button"
              onClick={() => open("metrics")}
              className="shrink-0 cursor-pointer text-[11px] font-bold hover:underline"
              style={{ color: accentHex }}
            >
              All Charts →
            </button>
          </div>
          <SingleEChart
            chart={leaderBarChart}
            theme={theme}
            paletteSeries={brandPersona.palette.paletteSeries}
            accentHex={accentHex}
            mutedHex={mutedHex}
            height={235}
            onSelectCategory={(cat, dim) => void handleToggleSlice(dim, cat)}
          />
        </section>
        )}

        {/* Card 3: Distribution Share Ring */}
        {shareDonutChart && (
        <section className={`rounded-[22px] border border-[var(--gd-rim)] bg-[var(--gd-raised)] p-4 shadow-[0_6px_20px_rgb(var(--gd-dark-shadow)/6%)] ${row2ColSpan}`}>
          <div className="mb-2 flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="truncate text-sm font-extrabold text-[var(--gd-ink)]">
                {shareDonutChart.title}
              </h3>
              <p className="truncate text-[11px] text-[var(--gd-muted)]">
                Hover or click segment to slice
              </p>
            </div>
            <button
              type="button"
              onClick={() => onOpenDrawer?.("repairs")}
              className="shrink-0 cursor-pointer text-[11px] font-bold hover:underline"
              style={{ color: accentHex }}
            >
              {verifiedPct}% Trust
            </button>
          </div>
          <SingleEChart
            chart={shareDonutChart}
            theme={theme}
            paletteSeries={brandPersona.palette.paletteSeries}
            accentHex={accentHex}
            mutedHex={mutedHex}
            height={235}
            onSelectCategory={(cat, dim) => void handleToggleSlice(dim, cat)}
          />
        </section>
        )}
      </div>

      {/* Row 3: Adaptive Ranked Drivers + Top 5 Visual Spotlight */}
      {(hasDrivers || hasSpotlight) && (
      <div className="grid grid-cols-1 gap-3.5 lg:grid-cols-12">
        {/* Left: Signed Kitagawa Drivers or Ranked Horizontal Chart */}
        {hasDrivers && (
        <section className={`rounded-[22px] border border-[var(--gd-rim)] bg-[var(--gd-raised)] p-4 shadow-[0_6px_20px_rgb(var(--gd-dark-shadow)/6%)] ${hasSpotlight ? "lg:col-span-5" : "lg:col-span-12"}`}>
          <div className="mb-2.5 flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="truncate text-sm font-extrabold text-[var(--gd-ink)]">
                {showTech && spec?.kitagawa_drivers
                  ? `Driver Contribution (${spec.kitagawa_drivers.dimension})`
                  : secondaryBarChart
                  ? secondaryBarChart.title
                  : spec?.kitagawa_drivers
                  ? `Top Segments (${spec.kitagawa_drivers.dimension})`
                  : "Ranked Performance Drivers"}
              </h3>
              <p className="truncate text-[11px] text-[var(--gd-muted)]">
                {showTech && spec?.kitagawa_drivers
                  ? `Likely driver: ${spec.kitagawa_drivers.primary_driver}`
                  : secondaryBarChart?.subtitle ||
                    (spec?.kitagawa_drivers
                      ? "Business driver summary · switch to Technical Mode for Rate/Mix math"
                      : "Horizontal segment comparison")}
              </p>
            </div>
            {onShowReceipt && spec?.kitagawa_drivers?.receipt && (
              <button
                type="button"
                onClick={() => {
                  const kd = spec.kitagawa_drivers!;
                  onShowReceipt({
                    title: `Kitagawa Decomposition (${kd.dimension})`,
                    valueFormatted: `${kd.total_variance >= 0 ? "+" : ""}${kd.total_variance.toFixed(2)} net Δ`,
                    badge: `${kd.numerator} / ${kd.denominator}`,
                    provenance: kd.receipt,
                  });
                }}
                className="shrink-0 cursor-pointer rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-0.5 text-[10px] font-bold text-[var(--gd-ink)] hover:border-[var(--gd-primary)]"
              >
                Receipt
              </button>
            )}
          </div>

          {showTech && spec?.kitagawa_drivers && spec.kitagawa_drivers.top_drivers.length > 0 ? (
            (() => {
              const kd = spec.kitagawa_drivers;
              const maxAbs = Math.max(
                1e-6,
                ...kd.top_drivers.flatMap((d) => [Math.abs(d.rate_effect), Math.abs(d.mix_effect)])
              );
              const fmtSigned = (v: number) => `${v >= 0 ? "+" : ""}${v.toFixed(2)}`;
              return (
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-[11px] text-[var(--gd-muted)]">
                    <span>Rate vs. Mix (zero-centered)</span>
                    <span className="font-semibold tabular-nums">
                      Net Δ: <b>{fmtSigned(kd.total_variance)}</b>
                    </span>
                  </div>
                  <div className="space-y-2">
                    {kd.top_drivers.slice(0, 5).map((d) => {
                      const net = d.rate_effect + d.mix_effect;
                      const rateWidth = Math.min(100, (Math.abs(d.rate_effect) / maxAbs) * 100);
                      const mixWidth = Math.min(100, (Math.abs(d.mix_effect) / maxAbs) * 100);
                      return (
                        <div
                          key={d.segment}
                          className="rounded-xl border border-[var(--gd-line)] bg-[var(--gd-inner)] px-3 py-2 text-xs"
                        >
                          <div className="mb-1 flex items-center justify-between gap-2">
                            <span className="truncate font-bold text-[var(--gd-ink)]">{d.segment}</span>
                            <strong
                              className="shrink-0 tabular-nums"
                              style={{ color: net >= 0 ? accentHex : "#d97706" }}
                            >
                              {fmtSigned(net)}
                            </strong>
                          </div>
                          <div className="grid grid-cols-[44px_1fr_56px] items-center gap-2 text-[10px]">
                            <span className="font-semibold text-[var(--gd-muted)]">Rate</span>
                            <div className="relative h-1.5 overflow-hidden rounded-full bg-[var(--gd-track)]">
                              <span className="absolute top-0 bottom-0 left-1/2 w-px bg-[var(--gd-muted)]/40" aria-hidden />
                              <span
                                className="absolute top-0 bottom-0 rounded-full"
                                style={{
                                  width: `${rateWidth / 2}%`,
                                  left: d.rate_effect >= 0 ? "50%" : `${50 - rateWidth / 2}%`,
                                  background: d.rate_effect >= 0 ? accentHex : mutedHex,
                                }}
                              />
                            </div>
                            <span className="text-right font-semibold tabular-nums">{fmtSigned(d.rate_effect)}</span>
                          </div>
                          <div className="mt-1 grid grid-cols-[44px_1fr_56px] items-center gap-2 text-[10px]">
                            <span className="font-semibold text-[var(--gd-muted)]">Mix</span>
                            <div className="relative h-1.5 overflow-hidden rounded-full bg-[var(--gd-track)]">
                              <span className="absolute top-0 bottom-0 left-1/2 w-px bg-[var(--gd-muted)]/40" aria-hidden />
                              <span
                                className="absolute top-0 bottom-0 rounded-full"
                                style={{
                                  width: `${mixWidth / 2}%`,
                                  left: d.mix_effect >= 0 ? "50%" : `${50 - mixWidth / 2}%`,
                                  background: d.mix_effect >= 0 ? accentHex : "#d97706",
                                }}
                              />
                            </div>
                            <span className="text-right font-semibold tabular-nums">{fmtSigned(d.mix_effect)}</span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })()
          ) : secondaryBarChart ? (
            <SingleEChart
              chart={secondaryBarChart}
              theme={theme}
              paletteSeries={brandPersona.palette.paletteSeries}
              accentHex={accentHex}
              mutedHex={mutedHex}
              height={235}
              onSelectCategory={(cat, dim) => void handleToggleSlice(dim, cat)}
            />
          ) : spec?.kitagawa_drivers && spec.kitagawa_drivers.top_drivers.length > 0 ? (
            <div className="space-y-2 pt-1">
              {spec.kitagawa_drivers.top_drivers.slice(0, 5).map((d) => {
                const net = d.rate_effect + d.mix_effect;
                return (
                  <div
                    key={d.segment}
                    className="flex items-center justify-between rounded-xl border border-[var(--gd-line)] bg-[var(--gd-inner)] px-3 py-2 text-xs"
                  >
                    <span className="truncate font-bold text-[var(--gd-ink)]">{d.segment}</span>
                    <span
                      className="shrink-0 font-bold tabular-nums"
                      style={{ color: net >= 0 ? accentHex : "#d97706" }}
                    >
                      {net >= 0 ? "Positive shift" : "Negative shift"} ({net >= 0 ? "+" : ""}{net.toFixed(1)})
                    </span>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="gd-empty flex h-[220px] items-center justify-center">
              No driver breakdown available for this slice.
            </p>
          )}
        </section>
        )}

        {/* Right: Top 5 Visual Spotlight Showcase */}
        {hasSpotlight && (
        <section className={`flex flex-col justify-between rounded-[22px] border border-[var(--gd-rim)] bg-[var(--gd-raised)] p-4 shadow-[0_6px_20px_rgb(var(--gd-dark-shadow)/6%)] ${hasDrivers ? "lg:col-span-7" : "lg:col-span-12"}`}>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-extrabold text-[var(--gd-ink)]">
                {brandPersona.spotlightHeading}
              </h3>
              <p className="text-[11px] text-[var(--gd-muted)]">
                Ranked top performers from verified records · Click any card to slice the dashboard
              </p>
            </div>
            {Object.keys(flatFilters).length > 0 && onSlice && (
              <button
                type="button"
                onClick={() => void onSlice({})}
                className="cursor-pointer rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-1 text-[10.5px] font-bold text-[var(--gd-ink)]"
              >
                Reset Slice
              </button>
            )}
          </div>

          <div className="grid flex-1 grid-cols-2 gap-2.5 sm:grid-cols-5">
            {spotlightItems.map((item) => {
                const isSelected = Boolean(
                  item.dimensionCol && flatFilters[item.dimensionCol] === item.label
                );
                const rankColor =
                  brandPersona.palette.paletteSeries[
                    (item.rank - 1) % brandPersona.palette.paletteSeries.length
                  ];
                return (
                  <button
                    key={`${item.rank}-${item.label}`}
                    type="button"
                    onClick={() => void handleToggleSlice(item.dimensionCol, item.label)}
                    className={`group flex cursor-pointer flex-col items-center justify-between rounded-2xl border p-3 text-center transition-all hover:-translate-y-0.5 ${
                      isSelected
                        ? "border-2 bg-[var(--gd-inner)] shadow-sm"
                        : "border-[var(--gd-line)] bg-[var(--gd-inner)]/70 hover:bg-[var(--gd-inner)]"
                    }`}
                    style={isSelected ? { borderColor: accentHex } : undefined}
                    title={`${item.label}: ${item.valueFormatted} (${item.sharePct}% share)`}
                  >
                    <span
                      className="inline-flex h-5 items-center rounded-full px-2 text-[9.5px] font-extrabold text-white"
                      style={{ backgroundColor: rankColor }}
                    >
                      #{item.rank}
                    </span>

                    <div
                      className="my-2.5 flex h-12 w-12 items-center justify-center rounded-2xl transition-transform group-hover:scale-105"
                      style={{ backgroundColor: medallionBg, color: rankColor }}
                    >
                      <CrestIcon kind={brandPersona.crestIcon} className="h-6 w-6" />
                    </div>

                    <div className="w-full space-y-0.5">
                      <div className="truncate text-[11.5px] font-bold text-[var(--gd-ink)]">
                        {item.label}
                      </div>
                      <div className="text-sm font-extrabold tabular-nums text-[var(--gd-ink)]">
                        {item.valueFormatted}
                      </div>
                      <div className="text-[10px] font-semibold text-[var(--gd-muted)]">
                        {item.sharePct}% share
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
        </section>
        )}
      </div>
      )}

      {/* Collapsible Integrity Signals & Geo Footprint (kept cleanly below the fold) */}
      <details className="rounded-[20px] border border-[var(--gd-line)] bg-[var(--gd-card)] p-4 text-xs">
        <summary className="flex cursor-pointer select-none items-center justify-between font-bold text-[var(--gd-ink)]">
          <span>
            Detailed Signals, Table Footprint &amp; Integrity Status ({feedRows.length} signal(s) · {joins.length} join(s))
          </span>
          <span className="text-[11px] font-semibold" style={{ color: accentHex }}>
            Expand details ▾
          </span>
        </summary>
        <div className="mt-3 space-y-4">
          <IntelligenceFeedTable rows={feedRows} />
        </div>
      </details>
    </div>
  );
}

function TrendsView({
  period,
  spec,
  theme,
  brandPersona,
  activeFilters = {},
  download,
  onSlice,
  onShowReceipt,
}: {
  period: Period;
  spec?: DashboardSpec | null;
  theme: "light" | "dark";
  brandPersona?: BrandPersona;
  activeFilters?: Record<string, string[]>;
  download: () => void;
  onSlice?: (filters: Record<string, string>) => Promise<void>;
  onShowReceipt?: (target: ReceiptModalTarget) => void;
}) {
  const traj = spec?.charts?.find((c) => c.chart_type === "trajectory_forecast");
  const donut = spec?.charts?.find((c) => c.chart_type === "donut");
  const kitagawa = spec?.kitagawa_drivers;
  const hero = spec?.hero_kpis?.[0];
  const labels = traj?.categories ?? [];

  const flatFilters = useMemo(() => {
    const flat: Record<string, string> = {};
    for (const [col, vals] of Object.entries(activeFilters)) {
      if (vals && vals.length > 0) flat[col] = vals[0];
    }
    return flat;
  }, [activeFilters]);

  const mergeSlice = async (dimCol: string, value: string | null) => {
    if (!onSlice) return;
    const next = { ...flatFilters };
    if (!value) {
      delete next[dimCol];
    } else {
      next[dimCol] = value;
    }
    await onSlice(next);
  };

  const ringSegments = useMemo(() => {
    const raw = (donut?.series[0]?.data || [])
      .map((item) =>
        typeof item === "object" && item && "name" in item
          ? { label: item.name, value: Number(item.value) || 0 }
          : null
      )
      .filter((x): x is { label: string; value: number } => x !== null);

    if (raw.length === 0) return [];
    const grouped =
      raw.length <= 4
        ? raw
        : [
            ...raw.slice(0, 3),
            {
              label: "Other",
              value: raw.slice(3).reduce((acc, item) => acc + item.value, 0),
            },
          ];
    const sum = Math.max(1, grouped.reduce((a, b) => a + b.value, 0));
    return grouped.map((r) => ({ ...r, pct: (r.value / sum) * 100 }));
  }, [donut]);

  const totalMixVal = ringSegments.reduce((a, b) => a + b.value, 0);
  const donutDim = donut?.dimension_col || "segment";

  return (
    <div className="gd-analytics">
      {kitagawa ? (
        <div className="space-y-2.5">
          <div className="gd-metric-grid">
            <Metric
              title="Overall Rate Before"
              icon={<CircleDollarSign />}
              value={kitagawa.overall_rate_before}
              format="number"
              detail={
                typeof kitagawa.sample_size_t0 === "number"
                  ? `${kitagawa.numerator} / ${kitagawa.denominator} (n=${kitagawa.sample_size_t0})`
                  : `${kitagawa.numerator} / ${kitagawa.denominator}`
              }
              tone="teal"
            />
            <Metric
              title="Overall Rate After"
              icon={<TrendingUp />}
              value={kitagawa.overall_rate_after}
              format="number"
              detail={
                typeof kitagawa.sample_size_t1 === "number"
                  ? `Latest period (n=${kitagawa.sample_size_t1})`
                  : "Latest half-period"
              }
            />
            <Metric
              title="Rate Effect"
              icon={<Box />}
              value={kitagawa.total_rate_effect}
              format="number"
              detail="Within-segment shift"
            />
            <Metric
              title="Mix Effect"
              icon={<Sparkles />}
              value={kitagawa.total_mix_effect}
              format="number"
              detail={
                typeof kitagawa.p_value === "number"
                  ? `${kitagawa.primary_driver} · p=${kitagawa.p_value.toFixed(3)}`
                  : `Primary: ${kitagawa.primary_driver}`
              }
            />
          </div>
          {kitagawa.power_warning && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/35 bg-amber-50/85 px-3.5 py-2 text-xs font-medium text-amber-900 dark:bg-amber-950/35 dark:text-amber-200">
              <span>Statistical Power Note: {kitagawa.power_warning}</span>
              {onShowReceipt && kitagawa.receipt && (
                <button
                  type="button"
                  onClick={() =>
                    onShowReceipt({
                      title: `Kitagawa Decomposition (${kitagawa.dimension})`,
                      valueFormatted: `${kitagawa.total_variance >= 0 ? "+" : ""}${kitagawa.total_variance.toFixed(2)} net Δ`,
                      badge: `${kitagawa.numerator} / ${kitagawa.denominator}`,
                      provenance: kitagawa.receipt,
                    })
                  }
                  className="cursor-pointer rounded-full border border-amber-500/40 bg-white px-2.5 py-0.5 text-[10px] font-bold text-amber-950 hover:border-[var(--gd-primary)]"
                >
                  Receipt
                </button>
              )}
            </div>
          )}
        </div>
      ) : hero ? (
        <div
          className="gd-metric-grid"
          style={
            (spec?.hero_kpis || []).length > 0 && (spec?.hero_kpis || []).length < 4
              ? { gridTemplateColumns: `repeat(${spec?.hero_kpis?.length}, minmax(0, 1fr))` }
              : undefined
          }
        >
          {(spec?.hero_kpis || []).slice(0, 4).map((kpi, idx) => (
            <Metric
              key={kpi.kpi_name}
              title={kpi.display_name}
              icon={idx === 0 ? <CircleDollarSign /> : <TrendingUp />}
              value={kpi.value_raw}
              format={inferCountFormat(kpi)}
              rawLabel={kpi.value_formatted}
              change={kpi.delta_display}
              detail={kpi.contract_badge}
              tone={idx === 0 ? "teal" : undefined}
            />
          ))}
        </div>
      ) : null}

      <div className="gd-analytics-grid">
        <div className="min-w-0">
          {traj ? (
            <EChartsCanvas
              charts={[traj]}
              theme={theme}
              paletteSeries={brandPersona?.palette.paletteSeries}
              accentHex={brandPersona?.palette.accentHex}
              mutedHex={brandPersona?.palette.mutedHex}
              onSelectCategory={
                onSlice
                  ? (cat, dimCol) => {
                      if (dimCol) {
                        void mergeSlice(dimCol, flatFilters[dimCol] === cat ? null : cat);
                      }
                    }
                  : undefined
              }
            />
          ) : (
            <Panel
              title="Trajectory & Forecast Envelope"
              subtitle="Requires a valid timestamp column with >= 2 periods"
            >
              <p className="gd-empty">No time-series sequence found in this dataset.</p>
            </Panel>
          )}
        </div>

        <Panel
          title={donut ? donut.title : "Composition Mix"}
          subtitle={donut ? donut.subtitle : "Requires a categorical dimension"}
        >
          {ringSegments.length > 0 ? (
            <MixRingChart
              segments={ringSegments}
              totalLabel="Total Mix"
              totalValue={totalMixVal}
              formatType={donut?.format_type ?? undefined}
              selectedLabel={flatFilters[donutDim]}
              onSliceSelect={(label) => {
                if (donut && label !== "Other") {
                  void mergeSlice(donutDim, label);
                }
              }}
            />
          ) : (
            <p className="gd-empty">No categorical mix available for this slice.</p>
          )}
        </Panel>
      </div>

      <Panel title="Export Verified Time-Series & Drivers" className="gd-statement">
        <div className="gd-approval-content">
          <span className="gd-list-icon">
            <Clock3 aria-hidden="true" />
          </span>
          <div>
            <strong>{traj ? traj.title : "No Time-Series Export Available"}</strong>
            <small>
              {labels.length > 0 ? `${period} · ${labels[0]} to ${labels.at(-1)}` : "Awaiting temporal data"}
            </small>
          </div>
          <button
            type="button"
            disabled={!traj}
            className="gd-icon-button disabled:cursor-not-allowed disabled:opacity-40"
            aria-label="Download verified CSV"
            onClick={download}
          >
            <Download aria-hidden="true" />
          </button>
        </div>
      </Panel>
    </div>
  );
}

function MetricsView({
  spec,
  kpis,
  theme,
  brandPersona,
  executiveMode = true,
  activeFilters = {},
  onSlice,
  onAskChart,
  onShowMath,
}: {
  spec?: DashboardSpec | null;
  kpis: HeroKPI[];
  theme: "light" | "dark";
  brandPersona?: BrandPersona;
  executiveMode?: boolean;
  activeFilters?: Record<string, string[]>;
  onSlice?: (filters: Record<string, string>) => Promise<void>;
  onAskChart?: (chart: ChartSpec) => void;
  onShowMath?: (kpi: HeroKPI) => void;
}) {
  const showTech = shouldShowTechnicalDetails(executiveMode);
  const anomalyCount =
    spec?.charts?.reduce((sum, c) => sum + (c.anomalies?.length || 0), 0) ?? 0;
  const dimensionEntries = Object.entries(spec?.dimension_values || {});

  const selectedSlices = useMemo(() => {
    const flat: Record<string, string> = {};
    for (const [col, vals] of Object.entries(activeFilters)) {
      if (vals && vals.length > 0) flat[col] = vals[0];
    }
    return flat;
  }, [activeFilters]);

  const handleSlicerChange = async (dimCol: string, value: string) => {
    const next = { ...selectedSlices };
    if (!value) {
      delete next[dimCol];
    } else {
      next[dimCol] = value;
    }
    if (onSlice) {
      await onSlice(next);
    }
  };

  return (
    <div className="gd-analytics">
      <div className="gd-brief-strip" data-gd-enter>
        <div className="gd-brief-item">
          <span>Domain Profile</span>
          <strong>{formatDomainLabel(spec?.domain)}</strong>
          <small>
            {spec
              ? `${Math.round(spec.domain_confidence * 100)}% classifier confidence`
              : "Awaiting live workbook stream"}
          </small>
        </div>
        <div className="gd-brief-item">
          <span>Root-Cause Signal</span>
          <strong>
            {spec?.kitagawa_drivers
              ? `${spec.kitagawa_drivers.primary_driver} (${spec.kitagawa_drivers.dimension})`
              : "Deterministic Contract Audit"}
          </strong>
          <small>
            {showTech && spec?.kitagawa_drivers
              ? spec.kitagawa_drivers.power_warning
                ? spec.kitagawa_drivers.power_warning
                : `Rate ${spec.kitagawa_drivers.total_rate_effect >= 0 ? "+" : ""}${spec.kitagawa_drivers.total_rate_effect.toFixed(2)} vs Mix ${spec.kitagawa_drivers.total_mix_effect >= 0 ? "+" : ""}${spec.kitagawa_drivers.total_mix_effect.toFixed(2)}${typeof spec.kitagawa_drivers.p_value === "number" ? ` · p=${spec.kitagawa_drivers.p_value.toFixed(3)}` : ""}`
              : spec?.kitagawa_drivers
              ? "Executive Summary active · switch to Technical Mode for Rate/Mix & p-values"
              : "Additive sums & weighted rates enforced"}
          </small>
        </div>
        <div className="gd-brief-item">
          <span>Tracked Fields &amp; Invariants</span>
          <strong>
            {kpis.length} KPIs · {dimensionEntries.length} Dimensions
          </strong>
          <small>
            {spec
              ? showTech
                ? `${spec.total_rows.toLocaleString()} rows · ${Object.values(spec.discovered_equations || {}).flat().length} equation(s) · ${anomalyCount} spike(s)`
                : `${spec.total_rows.toLocaleString()} verified rows · ${anomalyCount} notable movement(s)`
              : "Awaiting live dataset"}
          </small>
        </div>
      </div>

      {showTech && Object.values(spec?.discovered_equations || {}).flat().length > 0 && (
        <Panel
          title="Discovered Algebraic Invariants"
          subtitle="Language-agnostic equations verified across numeric columns"
        >
          <div className="flex flex-wrap gap-2">
            {Object.entries(spec?.discovered_equations || {}).flatMap(([tbl, eqs]) =>
              eqs.map((eq) => (
                <span
                  key={`${tbl}-${eq.formula}`}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-inner,rgba(248,247,243,0.85))] px-3 py-1 text-xs font-semibold"
                >
                  <span>{eq.formula}</span>
                  <span className="text-[var(--gd-teal,#0b6e56)]">
                    {Math.round(eq.match_rate * 100)}% match
                  </span>
                </span>
              ))
            )}
          </div>
        </Panel>
      )}

      {dimensionEntries.length > 0 && onSlice && (
        <Panel
          title="Power BI Dimension Slicers"
          subtitle="Filter every KPI scorecard and visual across any discovered attribute"
          action={
            Object.keys(selectedSlices).length > 0 ? (
              <button
                type="button"
                className="gd-secondary"
                onClick={async () => {
                  await onSlice({});
                }}
              >
                Clear All Slicers
              </button>
            ) : undefined
          }
        >
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
            {dimensionEntries.map(([dimCol, values]) => (
              <label key={dimCol} className="flex flex-col gap-1 text-[11px] font-semibold">
                <span className="text-[var(--gd-muted,#67625c)]">
                  {dimCol}
                  {values.length >= 25 ? " (top 25)" : ""}
                </span>
                <select
                  aria-label={`Filter by ${dimCol}`}
                  value={selectedSlices[dimCol] || ""}
                  onChange={(e) => handleSlicerChange(dimCol, e.target.value)}
                  className="rounded-xl border border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-inner,rgba(248,247,243,0.85))] px-2.5 py-1.5 text-xs font-semibold text-[var(--gd-ink,#171717)]"
                >
                  <option value="">All ({values.length})</option>
                  {values.map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </div>
        </Panel>
      )}

      <div
        className="gd-metric-grid"
        style={
          kpis.length > 0 && kpis.length < 4
            ? { gridTemplateColumns: `repeat(${kpis.length}, minmax(0, 1fr))` }
            : undefined
        }
      >
        {(kpis.length > 0 ? kpis.slice(0, 12) : []).map((kpi, idx) => (
          <Metric
            key={kpi.kpi_name}
            title={kpi.display_name}
            icon={idx === 0 ? <CircleDollarSign /> : <Eye />}
            value={kpi.value_raw}
            format={inferCountFormat(kpi)}
            rawLabel={kpi.value_formatted}
            change={kpi.delta_display}
            detail={
              kpi.prev_formatted && kpi.prev_formatted !== "N/A"
                ? `vs ${kpi.prev_formatted}`
                : kpi.contract_badge
            }
            tone={idx === 0 ? "teal" : kpi.trend_dir === "DOWN" ? "coral" : undefined}
            tooltip={formatKpiTooltipText(kpi)}
            onShowMath={onShowMath ? () => onShowMath(kpi) : undefined}
          />
        ))}
      </div>

      {spec && spec.charts.length > 0 ? (
        <div data-gd-enter>
          <EChartsCanvas
            charts={spec.charts}
            theme={theme}
            paletteSeries={brandPersona?.palette.paletteSeries}
            accentHex={brandPersona?.palette.accentHex}
            mutedHex={brandPersona?.palette.mutedHex}
            onAskChart={onAskChart}
            onSelectCategory={
              onSlice
                ? (cat, dimCol) => {
                    if (dimCol) {
                      handleSlicerChange(dimCol, selectedSlices[dimCol] === cat ? "" : cat);
                    }
                  }
                : undefined
            }
          />
        </div>
      ) : (
        <Panel
          title="Interactive ECharts Canvas"
          subtitle="Upload an .xlsx/.csv file or click Orders (28 Rows) above to stream live charts"
        >
          <p className="gd-empty">
            Once connected to the FastAPI backend (`http://localhost:8000`), donut, comparative bar,
            Pareto, and Holt-Winters forecast charts render here automatically.
          </p>
        </Panel>
      )}
    </div>
  );
}

const laneStyle: Record<
  GovernanceLane,
  { icon: ReactNode; tone: "teal" | "coral" | "ochre" | "ink" }
> = {
  "Needs review": { icon: <ShieldAlert />, tone: "coral" },
  Verified: { icon: <CheckCircle2 />, tone: "teal" },
  "Join Graph": { icon: <GitMerge />, tone: "ochre" },
  "Schema Contracts": { icon: <Database />, tone: "ink" },
};

function OperationsView({
  spec,
  cards,
  joins,
  inspectCard,
}: {
  spec?: DashboardSpec | null;
  cards: GovernanceCard[];
  joins: JoinEdgeSpec[];
  inspectCard: (card: GovernanceCard) => void;
}) {
  const [filter, setFilter] = useState<GovernanceLane | "All lanes">("All lanes");
  const lanes = filter === "All lanes" ? governanceLanes : [filter];
  const unresolvedCount = cards.filter((c) => c.status === "Needs review").length;
  const flaggedRowsCount = cards
    .filter((c) => c.status === "Needs review")
    .reduce((sum, c) => sum + (c.hitlCard?.flagged_row_ids?.length || 0), 0);
  const tableCount = Object.keys(spec?.table_row_counts || {}).length;

  return (
    <div className="gd-analytics">
      <div className="gd-metric-grid">
        <Metric
          title="Profiled Rows"
          icon={<Database />}
          value={spec?.total_rows ?? 0}
          detail={`${tableCount} table(s)`}
          tone="teal"
        />
        <Metric
          title="Needs Review"
          icon={<TriangleAlert />}
          value={unresolvedCount}
          detail={
            flaggedRowsCount > 0
              ? `${flaggedRowsCount}+ flagged row(s)`
              : "HITL repair actions"
          }
          tone={unresolvedCount > 0 ? "coral" : undefined}
        />
        <Metric
          title="Join Edges"
          icon={<GitMerge />}
          value={joins.length}
          detail={`${joins.filter((j) => j.is_safe).length} fan-out safe`}
        />
        <Metric
          title="Autonomous Mode"
          icon={<ShieldCheck />}
          value={Math.round((spec?.confidence_score ?? 0.9) * 100)}
          format="percent"
          detail={spec?.is_autonomous ? "Verified autonomous" : "Review suggested"}
        />
      </div>

      <Panel
        title="Integrity, Join Graph & HITL Governance Board"
        subtitle="Inspect anomaly repairs, verify join cardinalities, and audit schema contracts"
        className="gd-board"
        action={
          <label className="gd-filter">
            <Filter aria-hidden="true" />
            <select
              aria-label="Filter governance lanes"
              value={filter}
              onChange={(event) =>
                setFilter(event.target.value as GovernanceLane | "All lanes")
              }
            >
              {["All lanes", ...governanceLanes].map((lane) => (
                <option key={lane}>{lane}</option>
              ))}
            </select>
          </label>
        }
      >
        <div className="gd-lanes" data-filtered={filter !== "All lanes"}>
          {lanes.map((lane) => {
            const items = cards.filter((c) => c.status === lane);
            return (
              <section className="gd-lane" key={lane} aria-label={lane}>
                <header>
                  <i data-tone={laneStyle[lane].tone} aria-hidden="true">
                    {laneStyle[lane].icon}
                  </i>
                  <h3>{lane}</h3>
                  <span>{items.length}</span>
                </header>
                {items.map((item) => (
                  <button
                    className="gd-work-item"
                    type="button"
                    onClick={() => inspectCard(item)}
                    key={item.id}
                  >
                    <span className="gd-work-titlerow">
                      <strong>{item.name}</strong>
                      <Ellipsis aria-hidden="true" />
                    </span>
                    <span className="gd-work-detail">{item.description}</span>
                    <span className="gd-work-meta">
                      <span>{item.system}</span>
                      <span>{item.badge}</span>
                    </span>
                  </button>
                ))}
                {items.length === 0 && <p className="gd-empty">All clear.</p>}
              </section>
            );
          })}
        </div>
      </Panel>

      {spec && (
        <div data-gd-enter className="min-w-0 max-w-full">
          <VirtualizedInspector
            sessionId={spec.session_id}
            previewRows={spec.preview_rows}
            tableSchemas={spec.table_schemas}
            tableRowCounts={spec.table_row_counts}
          />
        </div>
      )}
    </div>
  );
}

function formatInlineBold(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-bold text-[var(--gd-ink)]">
          {part.slice(2, -2)}
        </strong>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

function AdvisorMessageBody({
  turn,
  onSendFeedback,
}: {
  turn: AnalystAskResponse;
  onSendFeedback?: (turnId: string, rating: "up" | "down") => Promise<void>;
}) {
  const paragraphs = (turn.narrative || "").split(/\n{2,}/).filter(Boolean);
  const confState = turn.confidence_state || (turn.duckdb_sql ? "Verified" : "Qualified");
  const badgeTone =
    confState === "Verified"
      ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
      : confState === "Qualified"
      ? "border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-300"
      : "border-rose-500/35 bg-rose-500/10 text-rose-700 dark:text-rose-300";
  const ev = turn.evidence;
  const activeFilterCount = Object.values(ev?.filters || {}).flat().length;

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider ${badgeTone}`}>
            {confState}
          </span>
          {turn.answer_source === "offline_fallback" && (
            <span
              className="inline-flex items-center gap-1 rounded-full border border-slate-400/40 bg-slate-500/10 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-slate-600 dark:text-slate-300"
              title="Generated by Syntra's deterministic offline SQL planner without an external LLM call"
            >
              Offline Fallback
            </span>
          )}
        </div>
        {turn.turn_id && onSendFeedback && (
          <div className="flex items-center gap-1">
            <button
              type="button"
              aria-label="Helpful answer"
              onClick={() => void onSendFeedback(turn.turn_id!, "up")}
              className={`cursor-pointer rounded-full p-1 transition-colors ${
                turn.feedback?.rating === "up"
                  ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                  : "text-[var(--gd-muted)] hover:bg-[var(--gd-card)] hover:text-[var(--gd-ink)]"
              }`}
            >
              <ThumbsUp className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              aria-label="Needs improvement"
              onClick={() => void onSendFeedback(turn.turn_id!, "down")}
              className={`cursor-pointer rounded-full p-1 transition-colors ${
                turn.feedback?.rating === "down"
                  ? "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                  : "text-[var(--gd-muted)] hover:bg-[var(--gd-card)] hover:text-[var(--gd-ink)]"
              }`}
            >
              <ThumbsDown className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
      </div>

      <div className="space-y-2 text-[13px] leading-relaxed text-[var(--gd-ink)]">
        {paragraphs.map((para, idx) => (
          <p key={idx} className="whitespace-pre-line">
            {formatInlineBold(para)}
          </p>
        ))}
      </div>

      {(turn.duckdb_sql || ev) && (
        <div className="space-y-1.5 pt-1">
          {ev && (
            <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-semibold text-[var(--gd-muted)]">
              <span className="inline-flex items-center gap-1 rounded-full border border-[var(--gd-line)] bg-[var(--gd-card)] px-2 py-0.5 text-[var(--gd-ink)]">
                <Database className="h-3 w-3 opacity-70" />
                Query {ev.query_id}
              </span>
              {ev.cited_tables && ev.cited_tables.length > 0 && (
                <span className="rounded-full border border-[var(--gd-line)] bg-[var(--gd-card)] px-2 py-0.5">
                  Table: {ev.cited_tables.join(", ")}
                </span>
              )}
              <span className="rounded-full border border-[var(--gd-line)] bg-[var(--gd-card)] px-2 py-0.5">
                {ev.row_count} row(s)
              </span>
              {ev.source_columns.length > 0 && (
                <span className="rounded-full border border-[var(--gd-line)] bg-[var(--gd-card)] px-2 py-0.5">
                  Cols: {ev.source_columns.slice(0, 3).join(", ")}
                  {ev.source_columns.length > 3 ? ` +${ev.source_columns.length - 3}` : ""}
                </span>
              )}
            </div>
          )}
          <details className="text-[11px] text-[var(--gd-muted)]">
            <summary className="cursor-pointer select-none font-semibold hover:text-[var(--gd-ink)]">
              Evidence &amp; Row Citations ({turn.rows?.length ?? ev?.row_count ?? 0} row(s){activeFilterCount > 0 ? ` · ${activeFilterCount} filter(s)` : ""})
            </summary>
            <div className="mt-2 space-y-1.5 rounded-xl border border-[var(--gd-line)] bg-[var(--gd-card)] p-2.5">
              {ev && (
                <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px]">
                  <span><b>Query:</b> {ev.query_id}</span>
                  <span><b>Validation:</b> {ev.validation_status}</span>
                  <span><b>Period:</b> {ev.period}</span>
                  {ev.cited_tables && ev.cited_tables.length > 0 && (
                    <span><b>Tables:</b> {ev.cited_tables.join(", ")}</span>
                  )}
                  {ev.source_columns.length > 0 && (
                    <span><b>Columns:</b> {ev.source_columns.join(", ")}</span>
                  )}
                  {ev.selected_chart_title && (
                    <span><b>Chart:</b> {ev.selected_chart_title}</span>
                  )}
                  {ev.selected_kpi_name && (
                    <span><b>KPI:</b> {ev.selected_kpi_name}</span>
                  )}
                </div>
              )}
              {ev?.cited_rows_preview && ev.cited_rows_preview.length > 0 && (
                <div className="space-y-1 rounded-lg border border-[var(--gd-line)] bg-[var(--gd-inner)] p-2 text-[10.5px]">
                  <div className="font-bold uppercase tracking-wider text-[var(--gd-muted)]">
                    Cited Result Rows
                  </div>
                  {ev.cited_rows_preview.map((rowLine, idx) => (
                    <div key={idx} className="truncate font-mono text-[var(--gd-ink)]" title={rowLine}>
                      {rowLine}
                    </div>
                  ))}
                </div>
              )}
              {ev?.limitations && ev.limitations.length > 0 && (
                <div className="text-[11px] text-amber-700 dark:text-amber-300">
                  <b>Caveats:</b> {ev.limitations.join(" ")}
                </div>
              )}
              {turn.duckdb_sql && (
                <pre className="overflow-x-auto rounded-lg bg-black/85 p-2.5 text-[11px] text-emerald-300">
                  <code>{turn.duckdb_sql}</code>
                </pre>
              )}
            </div>
          </details>
        </div>
      )}
    </div>
  );
}

function PipelineJourneyStrip({
  spec,
  hitlCards,
  joins,
  currentView,
  onNavigate,
  onOpenDrawer,
}: {
  spec: DashboardSpec;
  hitlCards: HITLCardSpec[];
  joins: JoinEdgeSpec[];
  currentView: View;
  onNavigate: (view: View) => void;
  onOpenDrawer: (drawer: DrawerKind) => void;
}) {
  const tableCount = Object.keys(spec.table_row_counts || {}).length || 1;
  const unresolvedCount = hitlCards.filter((c) => !c.resolved).length;
  const findingsCount = spec.investigation?.findings?.length ?? 0;
  const testsCount = spec.investigation?.hypothesis_tests?.length ?? 0;
  const stages: {
    num: string;
    title: string;
    detail: string;
    target: View | DrawerKind;
    kind: "view" | "drawer";
    status: "done" | "warn";
  }[] = [
    {
      num: "01",
      title: "Raw Ingestion",
      detail: `${tableCount} table(s) · ${spec.total_rows.toLocaleString()} rows`,
      target: "schema",
      kind: "drawer",
      status: "done",
    },
    {
      num: "02",
      title: "Clean & Join",
      detail:
        unresolvedCount > 0
          ? `${joins.length} join(s) · ${unresolvedCount} HITL flag`
          : `${joins.length} join(s) · Quality verified`,
      target: "repairs",
      kind: "drawer",
      status: unresolvedCount > 0 ? "warn" : "done",
    },
    {
      num: "03",
      title: "EDA & Stats",
      detail: `${spec.hero_kpis.length} KPIs · ${findingsCount} finding(s) · ${testsCount} test(s)`,
      target: "trends",
      kind: "view",
      status: "done",
    },
    {
      num: "04",
      title: "Dashboard & Advisor",
      detail: "Interactive Brief & Report AI Ready",
      target: "report",
      kind: "view",
      status: "done",
    },
  ];

  return (
    <nav
      aria-label="Data transformation stages"
      className="mb-4 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4"
    >
      {stages.map((st, idx) => {
        const isCurrent =
          (st.kind === "view" && st.target === currentView);
        return (
          <button
            key={st.num}
            type="button"
            onClick={() => {
              if (st.kind === "drawer") {
                onOpenDrawer(st.target as DrawerKind);
              } else {
                onNavigate(st.target as View);
              }
            }}
            className={`group flex cursor-pointer items-center justify-between gap-2 rounded-2xl border px-3.5 py-2.5 text-left transition-all ${
              isCurrent
                ? "border-[var(--gd-primary)]/45 bg-[var(--gd-card)] shadow-sm"
                : "border-[var(--gd-line)] bg-[var(--gd-inner)] hover:border-[var(--gd-primary)]/35 hover:bg-[var(--gd-card)]"
            }`}
          >
            <div className="min-w-0">
              <div className="flex items-center gap-1.5 text-[10px] font-extrabold uppercase tracking-wider text-[var(--gd-muted)]">
                <span>Step {st.num}</span>
                {st.status === "warn" ? (
                  <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
                ) : (
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                )}
                <span className="truncate text-[var(--gd-ink)]">{st.title}</span>
              </div>
              <div className="mt-0.5 truncate text-[11px] font-medium text-[var(--gd-muted)]">
                {st.detail}
              </div>
            </div>
            {idx < stages.length - 1 ? (
              <ArrowRight className="h-3.5 w-3.5 shrink-0 text-[var(--gd-muted)] transition-transform group-hover:translate-x-0.5" />
            ) : (
              <Sparkles className="h-3.5 w-3.5 shrink-0 text-[var(--gd-primary)]" />
            )}
          </button>
        );
      })}
    </nav>
  );
}

function ReportAdvisorPanel({
  spec,
  turns,
  activeContext,
  prefilledQuestion,
  onClearPrefill,
  onClearFocus,
  onSendFeedback,
  onAddTurn,
  onAskAnalyst,
  compact = false,
  onClose,
}: {
  spec?: DashboardSpec | null;
  turns: AnalystAskResponse[];
  activeContext?: AskContextPayload;
  prefilledQuestion?: string | null;
  onClearPrefill?: () => void;
  onClearFocus?: () => void;
  onSendFeedback?: (turnId: string, rating: "up" | "down") => Promise<void>;
  onAddTurn: (turn: AnalystAskResponse) => void;
  onAskAnalyst?: (
    q: string,
    role?: AnalystRoleId,
    history?: { question: string; duckdb_sql?: string }[],
    context?: AskContextPayload
  ) => Promise<AnalystAskResponse | null>;
  compact?: boolean;
  onClose?: () => void;
}) {
  const [question, setQuestion] = useState("");
  const [role, setRole] = useState<AnalystRoleId>("executive_advisor");
  const [asking, setAsking] = useState(false);
  const [askPhaseIdx, setAskPhaseIdx] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const chatEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!asking) {
      setAskPhaseIdx(0);
      return;
    }
    const timer = setInterval(() => {
      setAskPhaseIdx((prev) => (prev + 1) % 3);
    }, 1150);
    return () => clearInterval(timer);
  }, [asking]);

  const askPhases = [
    "Drafting DuckDB SQL…",
    "Executing in Sandbox…",
    "Verifying 5 Integrity Layers…",
  ];

  useEffect(() => {
    if (prefilledQuestion) {
      setQuestion(prefilledQuestion);
      onClearPrefill?.();
    }
  }, [prefilledQuestion, onClearPrefill]);

  const primaryKpi = spec?.hero_kpis?.[0];
  const unresolvedCount = (spec?.hitl_cards || []).filter((c) => !c.resolved).length;
  const confPct = Math.round((spec?.confidence_score ?? 0) * 100);
  const topRec = spec?.investigation?.recommendations?.[0];

  const emptyPromptNode = useMemo(() => {
    if (!spec) {
      return <span>Ask me about metrics, trends, or what to do next.</span>;
    }
    if (compact) {
      return (
        <div className="space-y-1.5">
          {primaryKpi && (
            <span className="inline-block rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-0.5 text-[10.5px] font-bold text-[var(--gd-ink)]">
              {primaryKpi.display_name}: {primaryKpi.value_formatted} · {confPct}% trust
            </span>
          )}
          <p className="text-[11px] text-[var(--gd-muted)]">
            Tap a quick pill below or ask your own question.
          </p>
        </div>
      );
    }
    return (
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center justify-center gap-1.5">
          {primaryKpi && (
            <span className="rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-0.5 text-[11px] font-semibold text-[var(--gd-ink)]">
              {primaryKpi.display_name}: {primaryKpi.value_formatted}
            </span>
          )}
          <span
            className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
              unresolvedCount > 0
                ? "border-amber-500/35 bg-amber-500/10 text-amber-700"
                : "border-emerald-500/35 bg-emerald-500/10 text-emerald-700"
            }`}
          >
            {unresolvedCount > 0
              ? `${confPct}% conf · ${unresolvedCount} flag(s) open`
              : `${confPct}% verified`}
          </span>
        </div>
        <p className="text-[11.5px] leading-relaxed text-[var(--gd-muted)]">
          Ask about target timelines, weakest segments, highest-sold products, or top priorities.
        </p>
        {topRec && (
          <div className="rounded-xl border border-[var(--gd-line)] bg-[var(--gd-inner)] px-3 py-1.5 text-[11px] text-[var(--gd-ink)]">
            <span className="font-bold text-[var(--gd-primary)]">{topRec.priority} Focus:</span>{" "}
            {topRec.title}
          </div>
        )}
      </div>
    );
  }, [spec, compact, primaryKpi, unresolvedCount, confPct, topRec]);

  const starterPrompts = useMemo(() => {
    const latestFollowups = turns[turns.length - 1]?.suggested_followups;
    if (latestFollowups && latestFollowups.length > 0) return latestFollowups.slice(0, compact ? 3 : 4);
    if (compact) {
      const mini = ["30s takeaway", "Weakest segment?", "Fix first?"];
      if (unresolvedCount > 0) mini[2] = "Trust score?";
      return mini;
    }
    const prompts = [
      "Give me the high-level executive takeaway",
      "What is the wisest decision I should make first?",
      primaryKpi
        ? `Why is ${primaryKpi.display_name} moving across segments?`
        : "What is driving the biggest differences?",
    ];
    if (unresolvedCount > 0) {
      prompts.push("Can I trust these numbers right now?");
    }
    return prompts;
  }, [turns, compact, primaryKpi, unresolvedCount]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [turns.length, asking]);

  const sendQuestion = async (rawText: string) => {
    const clean = rawText.trim();
    if (!clean || !onAskAnalyst || !spec || asking) return;
    setAsking(true);
    setErr(null);
    setQuestion("");
    try {
      const history = turns.map((t) => ({ question: t.question, duckdb_sql: t.duckdb_sql }));
      const res = await onAskAnalyst(clean, role, history, activeContext);
      if (res) {
        onAddTurn(res);
      }
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Advisor could not answer right now.");
      setQuestion(clean);
    } finally {
      setAsking(false);
    }
  };

  const activeFilterEntries = Object.entries(activeContext?.active_filters || {}).filter(
    ([, vals]) => vals && vals.length > 0
  );
  const hasDateScope = Boolean(activeContext?.start_date || activeContext?.end_date);
  const hasFocus = Boolean(activeContext?.selected_chart || activeContext?.selected_kpi);

  const activeContextBanner =
    activeFilterEntries.length > 0 || hasDateScope || hasFocus ? (
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--gd-primary)]/30 bg-[var(--gd-primary)]/8 px-3 py-1.5 text-[11px]">
        <div className="flex flex-wrap items-center gap-1.5 text-[var(--gd-ink)]">
          <strong className="text-[var(--gd-primary)]">Context:</strong>
          {activeFilterEntries.map(([col, vals]) => (
            <span key={col} className="rounded-full bg-[var(--gd-card)] px-2 py-0.5 font-semibold">
              {col}: {vals.join(", ")}
            </span>
          ))}
          {hasDateScope && (
            <span className="rounded-full bg-[var(--gd-card)] px-2 py-0.5 font-semibold">
              {activeContext?.start_date || "..."} → {activeContext?.end_date || "..."}
            </span>
          )}
          {activeContext?.selected_chart && (
            <span className="rounded-full bg-[var(--gd-card)] px-2 py-0.5 font-semibold">
              Chart: {activeContext.selected_chart.title}
            </span>
          )}
          {activeContext?.selected_kpi && (
            <span className="rounded-full bg-[var(--gd-card)] px-2 py-0.5 font-semibold">
              KPI: {activeContext.selected_kpi.display_name || activeContext.selected_kpi.name}
            </span>
          )}
        </div>
        {hasFocus && onClearFocus && (
          <button
            type="button"
            onClick={onClearFocus}
            className="cursor-pointer font-semibold text-[var(--gd-muted)] hover:text-[var(--gd-ink)]"
          >
            Clear ×
          </button>
        )}
      </div>
    ) : undefined;

  const threadContent = (
    <div className="space-y-2.5">
      <div className={`${compact ? "max-h-[245px]" : "max-h-[420px]"} space-y-2.5 overflow-y-auto pr-1`}>
        {turns.map((turn, idx) => (
          <div key={`${turn.question}-${idx}`} className="space-y-2">
            <div className="flex justify-end">
              <div className="max-w-[85%] rounded-2xl rounded-tr-sm bg-[var(--gd-primary)] px-3 py-1.5 text-xs font-semibold text-[var(--gd-primary-ink)] shadow-sm">
                {turn.question}
              </div>
            </div>
            <div className="flex gap-2">
              <div className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[var(--gd-primary)]/15 text-[var(--gd-primary)]">
                <Sparkles className="h-3 w-3" />
              </div>
              <div className="min-w-0 max-w-[90%] rounded-2xl rounded-tl-sm border border-[var(--gd-line)] bg-[var(--gd-inner)] px-3 py-2">
                <AdvisorMessageBody turn={turn} onSendFeedback={onSendFeedback} />
              </div>
            </div>
          </div>
        ))}
        {asking && (
          <div className="inline-flex items-center gap-2 rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-3 py-1.5 text-[11px] font-medium text-[var(--gd-muted)]">
            <Loader2 className="h-3 w-3 animate-spin text-[var(--gd-primary)]" />
            {askPhases[askPhaseIdx]}
          </div>
        )}
        <div ref={chatEndRef} />
      </div>
      {err && (
        <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-600 dark:text-red-300">
          {err}
        </div>
      )}
    </div>
  );

  const quickChipsNode = (
    <div className="space-y-1.5">
      {err && turns.length === 0 && (
        <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-600 dark:text-red-300">
          {err}
        </div>
      )}
      <div className="flex flex-wrap gap-1.5">
        {starterPrompts.map((p) => (
          <button
            key={p}
            type="button"
            disabled={!spec || asking || !onAskAnalyst}
            onClick={() => void sendQuestion(p)}
            className="cursor-pointer rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-1 text-[11px] font-semibold text-[var(--gd-ink)] transition-colors hover:border-[var(--gd-primary)]/50 hover:bg-[var(--gd-card)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {p}
          </button>
        ))}
      </div>
    </div>
  );

  const animatedPrompts = useMemo(
    () => [
      "If I go with the same flow, how many days to hit 10 million?",
      "Which is my weakest market right now?",
      "What is my highest sold product?",
      primaryKpi
        ? `Why is ${primaryKpi.display_name} shifting across segments?`
        : "Give me the 30-second executive takeaway",
    ],
    [primaryKpi]
  );

  return (
    <AIChatCard
      compact={compact}
      title={compact ? "SYNTRA Copilot" : "Talk to SYNTRA Report Advisor"}
      subtitle={
        compact
          ? undefined
          : "Gemini + DuckDB verified executive advisor grounded in your live data"
      }
      greeting={compact ? "Hi! Ready to explore ✨" : spec ? `${formatDomainLabel(spec.domain)} · ${spec.total_rows.toLocaleString()} Records` : "SYNTRA AI Analyst"}
      prompt={emptyPromptNode}
      prompts={animatedPrompts}
      placeholder={compact ? "Ask a quick question…" : "Ask anything (e.g. 'How many days to hit 10M?' or 'Weakest market?')..."}
      icon={<Sparkles className="h-4 w-4 text-[var(--gd-primary)]" />}
      hasMessages={turns.length > 0 || asking}
      messagesContent={threadContent}
      topBanner={activeContextBanner}
      quickChips={quickChipsNode}
      disabled={!spec || !onAskAnalyst}
      isLoading={asking}
      externalDraft={question}
      onExternalDraftConsumed={() => setQuestion("")}
      onSend={(msg) => void sendQuestion(msg)}
      onReset={() => {
        setErr(null);
        onClearFocus?.();
      }}
      headerRight={
        <div className="flex items-center gap-1">
          <select
            aria-label="Advisor persona"
            value={role}
            onChange={(e) => setRole(e.target.value as AnalystRoleId)}
            className="max-w-[105px] truncate rounded-full border border-[var(--gd-line)] bg-[var(--gd-surface)] px-2 py-0.5 text-[10.5px] font-semibold text-[var(--gd-ink)]"
          >
            <option value="executive_advisor">{compact ? "Advisor" : "Executive Advisor"}</option>
            <option value="loader_one">{compact ? "Analyst" : "Revenue Analyst"}</option>
            <option value="loader_two">{compact ? "BI Guide" : "BI Instructor"}</option>
          </select>
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              aria-label="Minimize AI chatbot"
              className="flex h-7 w-7 items-center justify-center rounded-full border border-[var(--gd-line)] bg-[var(--gd-surface)] text-[var(--gd-muted)] hover:text-[var(--gd-ink)]"
              title="Minimize AI Chat"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
        </div>
      }
      className={compact ? "max-h-[470px]" : undefined}
    />
  );
}

function ReportView({
  spec,
  turns,
  activeContext,
  activeFilters = {},
  dateRange,
  prefilledQuestion,
  onClearPrefill,
  onClearFocus,
  onSendFeedback,
  onAddTurn,
  onAskAnalyst,
  getReportUrl,
  onShowMath,
  onShowReceipt,
}: {
  spec?: DashboardSpec | null;
  turns: AnalystAskResponse[];
  activeContext?: AskContextPayload;
  activeFilters?: Record<string, string[]>;
  dateRange?: { start_date?: string; end_date?: string };
  prefilledQuestion?: string | null;
  onClearPrefill?: () => void;
  onClearFocus?: () => void;
  onSendFeedback?: (turnId: string, rating: "up" | "down") => Promise<void>;
  onAddTurn: (turn: AnalystAskResponse) => void;
  onAskAnalyst?: (
    q: string,
    role?: AnalystRoleId,
    history?: { question: string; duckdb_sql?: string }[],
    context?: AskContextPayload
  ) => Promise<AnalystAskResponse | null>;
  getReportUrl?: (
    format?: "markdown" | "xlsx" | "json" | "pdf",
    filters?: Record<string, string[]>,
    dateRange?: { start_date?: string; end_date?: string }
  ) => string;
  onShowMath?: (kpi: HeroKPI) => void;
  onShowReceipt?: (target: ReceiptModalTarget) => void;
}) {
  const [plainLanguage, setPlainLanguage] = useState(true);
  const [actionPanel, setActionPanel] = useState<"share" | "schedule" | "email" | null>(null);
  const [shareMenuOpen, setShareMenuOpen] = useState(false);
  const [showGoalDrawer, setShowGoalDrawer] = useState(false);
  const [showAllKpis, setShowAllKpis] = useState(false);
  const [showAllFindings, setShowAllFindings] = useState(false);
  const [copilotOpen, setCopilotOpen] = useState<boolean>(Boolean(prefilledQuestion));
  const [isPublishingPdf, setIsPublishingPdf] = useState(false);
  const [publishNotice, setPublishNotice] = useState<string | null>(null);
  const shareMenuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (prefilledQuestion) setCopilotOpen(true);
  }, [prefilledQuestion]);

  useEffect(() => {
    if (!shareMenuOpen) return;
    const onOutside = (e: globalThis.MouseEvent) => {
      if (shareMenuRef.current && !shareMenuRef.current.contains(e.target as Node)) {
        setShareMenuOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShareMenuOpen(false);
    };
    document.addEventListener("mousedown", onOutside);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onOutside);
      document.removeEventListener("keydown", onKey);
    };
  }, [shareMenuOpen]);

  const report = spec?.report;
  const inv = spec?.investigation;
  const findings = report?.findings || inv?.findings || [];
  const recs = report?.recommendations || inv?.recommendations || [];
  const tests = inv?.hypothesis_tests || [];
  const reg = inv?.regression;
  const kpiRows = report?.kpi_highlights || [];
  const pacing = report?.trend_pacing;
  const extremes = report?.segment_extremes;
  const primaryDim = extremes?.by_dimension?.[0];
  const hero = spec?.hero_kpis?.[0];
  const secondaryHero = spec?.hero_kpis?.[1];
  const isCurrencyHero = hero?.format_type === "CURRENCY" || Boolean(hero?.value_formatted?.startsWith("$"));
  const fmtRate = (v: number) => `${isCurrencyHero ? "$" : ""}${Math.round(v).toLocaleString()}/d`;
  const sourceTables = Array.from(new Set(kpiRows.map((k) => k.table).filter(Boolean)));
  const hasKpiDeltas = kpiRows.some(
    (k) =>
      (k.delta && !["Baseline", "N/A", "—"].includes(k.delta)) ||
      (k.comparison && !["N/A", "—"].includes(k.comparison))
  );
  const visibleKpiRows = showAllKpis ? kpiRows : kpiRows.slice(0, 5);
  const visibleFindings = showAllFindings ? findings : findings.slice(0, 3);
  const confPct = report?.confidence_pct ?? Math.round((spec?.confidence_score ?? 0) * 100);
  const openChecksCount = (spec?.hitl_cards || []).filter((c) => !c.resolved).length;
  const isVerifiedClean =
    Boolean(report?.is_autonomous ?? spec?.is_autonomous) &&
    openChecksCount === 0 &&
    confPct >= 85;
  const isGemini = Boolean(report?.synthesized_by && report.synthesized_by !== "deterministic-engine");
  const filterLabels = Object.entries(activeFilters || {})
    .filter(([, vals]) => vals.length > 0)
    .map(([col, vals]) => `${col}=${vals.join(",")}`);

  const handlePublishVisualPdf = async () => {
    if (!spec?.session_id) return;
    setIsPublishingPdf(true);
    setPublishNotice(null);
    const apiBase = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
    try {
      const chartImages = captureDashboardCharts();
      const res = await fetch(`${apiBase}/api/v1/session/${spec.session_id}/report/publish`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          filters: activeFilters || {},
          start_date: dateRange?.start_date,
          end_date: dateRange?.end_date,
          custom_title: report?.title || "Verified Executive Report",
          chart_images: chartImages,
        }),
      });
      if (!res.ok) throw new Error(`Publish failed (${res.status})`);
      const data = await res.json();
      const pdfLink = document.createElement("a");
      pdfLink.href = `${apiBase}${data.pdf_url}`;
      pdfLink.download = `verified-report-${spec.session_id.slice(0, 8)}.pdf`;
      pdfLink.click();

      if (data.email_delivery?.recipients?.length) {
        setPublishNotice(
          `Visual PDF (${data.charts_count} chart(s)) exported & emailed (${data.email_delivery.status}) to ${data.email_delivery.recipients.join(", ")}.`
        );
      } else {
        setPublishNotice(`Visual PDF (${data.charts_count} chart(s)) exported cleanly.`);
      }
    } catch (err: unknown) {
      setPublishNotice(err instanceof Error ? err.message : "Failed to publish visual PDF.");
    } finally {
      setIsPublishingPdf(false);
    }
  };

  return (
    <div className={copilotOpen ? "space-y-5" : "mx-auto max-w-5xl space-y-5"}>
      {/* 1. Calm Editorial Masthead + Streamlined Action Bar */}
      <section className="gd-panel !p-6">
        <div className="flex flex-col gap-4 border-b border-[var(--gd-line)] pb-5 md:flex-row md:items-start md:justify-between">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2 text-[11px] font-semibold text-[var(--gd-muted)]">
              <span className="uppercase tracking-wider text-[var(--gd-primary)]">
                {formatDomainLabel(spec?.domain || report?.domain)}
              </span>
              <span>·</span>
              <span className="tabular-nums">{spec ? `${spec.total_rows.toLocaleString()} records` : "Session brief"}</span>
              <span>·</span>
              <span
                className={`inline-flex items-center rounded-full px-2 py-0.5 text-[10.5px] font-bold ${
                  isVerifiedClean
                    ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                    : "bg-amber-500/10 text-amber-800 dark:text-amber-300"
                }`}
              >
                {confPct}% {isVerifiedClean ? "Verified" : "Draft — Review Required"}
              </span>
              {isGemini && (
                <>
                  <span>·</span>
                  <span className="font-semibold text-[var(--gd-muted)]">Gemini Brief</span>
                </>
              )}
            </div>
            <h2 className="mt-2 text-xl font-bold tracking-tight text-[var(--gd-ink)] sm:text-2xl">
              {report?.title || "Executive Analytical Briefing"}
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-[var(--gd-muted)]">
              {spec?.objective || report?.objective || "Comprehensive autonomous analysis"}
              {(filterLabels.length > 0 || dateRange?.start_date || dateRange?.end_date) && (
                <span className="ml-2 font-semibold text-[var(--gd-primary)]">
                  · Filtered:{" "}
                  {[
                    filterLabels.join(", "),
                    dateRange?.start_date || dateRange?.end_date
                      ? `${dateRange?.start_date || "start"} to ${dateRange?.end_date || "end"}`
                      : "",
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              )}
            </p>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <div
              role="group"
              aria-label="Report detail level"
              className="inline-flex rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] p-0.5 text-[11px] font-semibold"
            >
              <button
                type="button"
                onClick={() => setPlainLanguage(true)}
                className={`cursor-pointer rounded-full px-2.5 py-1 transition ${
                  plainLanguage
                    ? "bg-[var(--gd-card)] text-[var(--gd-ink)] shadow-xs"
                    : "text-[var(--gd-muted)] hover:text-[var(--gd-ink)]"
                }`}
              >
                Brief
              </button>
              <button
                type="button"
                onClick={() => setPlainLanguage(false)}
                className={`cursor-pointer rounded-full px-2.5 py-1 transition ${
                  !plainLanguage
                    ? "bg-[var(--gd-card)] text-[var(--gd-ink)] shadow-xs"
                    : "text-[var(--gd-muted)] hover:text-[var(--gd-ink)]"
                }`}
              >
                Technical
              </button>
            </div>

            {pacing && (
              <button
                type="button"
                onClick={() => setShowGoalDrawer((g) => !g)}
                className={showGoalDrawer ? "gd-primary" : "gd-secondary"}
                title="Open custom target & pacing calculator"
              >
                <Target aria-hidden="true" />
                Set Target
              </button>
            )}

            <button
              type="button"
              onClick={() => setCopilotOpen((o) => !o)}
              className={copilotOpen ? "gd-primary" : "gd-secondary"}
              title="Ask follow-up questions alongside this report"
            >
              <MessageSquareCode aria-hidden="true" />
              {copilotOpen ? "Hide Copilot" : "Ask Copilot"}
            </button>

            {getReportUrl && spec && (
              <>
                <div ref={shareMenuRef} className="relative">
                  <button
                    type="button"
                    onClick={() => setShareMenuOpen((o) => !o)}
                    aria-expanded={shareMenuOpen}
                    className="gd-secondary"
                  >
                    <Share2 aria-hidden="true" />
                    Share &amp; Export
                    <ChevronDown aria-hidden="true" className="h-3.5 w-3.5 opacity-70" />
                  </button>
                  {shareMenuOpen && (
                    <div className="absolute right-0 z-30 mt-2 w-52 rounded-xl border border-[var(--gd-line)] bg-[var(--gd-card)] p-1.5 text-xs shadow-lg">
                      <button
                        type="button"
                        onClick={() => {
                          setActionPanel((p) => (p === "email" ? null : "email"));
                          setShareMenuOpen(false);
                        }}
                        className="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2.5 py-2 text-left font-medium text-[var(--gd-ink)] hover:bg-[var(--gd-inner)]"
                      >
                        <Mail className="h-3.5 w-3.5 text-[var(--gd-muted)]" aria-hidden="true" />
                        Email Report
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setActionPanel((p) => (p === "schedule" ? null : "schedule"));
                          setShareMenuOpen(false);
                        }}
                        className="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2.5 py-2 text-left font-medium text-[var(--gd-ink)] hover:bg-[var(--gd-inner)]"
                      >
                        <CalendarClock className="h-3.5 w-3.5 text-[var(--gd-muted)]" aria-hidden="true" />
                        Schedule Brief
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setActionPanel((p) => (p === "share" ? null : "share"));
                          setShareMenuOpen(false);
                        }}
                        className="flex w-full cursor-pointer items-center gap-2 rounded-lg px-2.5 py-2 text-left font-medium text-[var(--gd-ink)] hover:bg-[var(--gd-inner)]"
                      >
                        <Share2 className="h-3.5 w-3.5 text-[var(--gd-muted)]" aria-hidden="true" />
                        Create Share Link
                      </button>
                      <div className="my-1 border-t border-[var(--gd-line)]" />
                      <a
                        href={getReportUrl("xlsx", activeFilters, dateRange)}
                        download
                        onClick={() => setShareMenuOpen(false)}
                        className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 font-medium text-[var(--gd-ink)] hover:bg-[var(--gd-inner)]"
                      >
                        <ArrowDownToLine className="h-3.5 w-3.5 text-[var(--gd-muted)]" aria-hidden="true" />
                        Excel Workbook (.xlsx)
                      </a>
                      <a
                        href={getReportUrl("markdown", activeFilters, dateRange)}
                        download
                        onClick={() => setShareMenuOpen(false)}
                        className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 font-medium text-[var(--gd-ink)] hover:bg-[var(--gd-inner)]"
                      >
                        <Download className="h-3.5 w-3.5 text-[var(--gd-muted)]" aria-hidden="true" />
                        Markdown (.md)
                      </a>
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  disabled={isPublishingPdf}
                  onClick={() => void handlePublishVisualPdf()}
                  className="gd-primary"
                  title="Generate Visual PDF with embedded dashboard charts"
                >
                  <FileText aria-hidden="true" />
                  {isPublishingPdf ? "Building PDF..." : "Export PDF"}
                </button>
              </>
            )}
          </div>
        </div>

        {publishNotice && (
          <div className="mt-3 rounded-xl border border-[#0f766e]/25 bg-[#0f766e]/10 px-3.5 py-2 text-xs font-semibold text-[#0f766e]">
            {publishNotice}
          </div>
        )}

        <div className="mt-4 space-y-3">
          <p className="text-[15px] font-medium leading-relaxed text-[var(--gd-ink)]">
            {report?.executive_summary || "Executive narrative is synthesized directly from verified DuckDB queries and statistical tests."}
          </p>
          {!plainLanguage && report?.trend_outlook && (
            <p className="text-xs leading-relaxed text-[var(--gd-muted)]">
              {report.trend_outlook}
            </p>
          )}
          {report?.precision_highlights && report.precision_highlights.length > 0 && (
            <ul className="space-y-1.5 pt-1 text-xs leading-relaxed text-[var(--gd-muted)]">
              {report.precision_highlights.slice(0, 3).map((hl, idx) => (
                <li key={idx} className="flex items-start gap-2">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--gd-primary)]" aria-hidden="true" />
                  <span className="text-[var(--gd-ink)]">{hl}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>

      {/* Dismissible Delivery / Share / Schedule Drawer */}
      {spec?.session_id && actionPanel && (
        <div className="gd-panel !p-4">
          <div className="mb-2 flex items-center justify-between border-b border-[var(--gd-line)] pb-2">
            <span className="text-xs font-bold uppercase tracking-wider text-[var(--gd-muted)]">
              {actionPanel === "email"
                ? "Email Executive Report"
                : actionPanel === "schedule"
                ? "Automated Schedule"
                : "Share Read-Only Link"}
            </span>
            <button
              type="button"
              onClick={() => setActionPanel(null)}
              className="flex h-6 w-6 cursor-pointer items-center justify-center rounded-full border border-[var(--gd-line)] text-[var(--gd-muted)] hover:text-[var(--gd-ink)]"
              aria-label="Close panel"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
          <ReportActionsPanels
            sessionId={spec.session_id}
            activeFilters={activeFilters}
            dateRange={dateRange}
            reportTitle={report?.title || undefined}
            openPanel={actionPanel}
          />
        </div>
      )}

      {/* Optional Custom Target Calculator Drawer */}
      {pacing && showGoalDrawer && (
        <GoalTrackerWidget
          kpiName={pacing.kpi_name}
          currentTotal={pacing.current_total}
          dailyAvgRate={pacing.daily_avg_rate}
          recentDailyRate={pacing.recent_daily_rate}
        />
      )}

      {/* 2. Clean 4-Metric Headline Strip */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="gd-metric">
          <div className="gd-metric-top">
            <span>{hero?.display_name || "Headline KPI"}</span>
            <span className="gd-unit">{hero?.contract_badge || "KPI"}</span>
          </div>
          <div className="gd-metric-val tabular-nums">{hero?.value_formatted || "—"}</div>
          <div className="gd-metric-sub">
            <span className="gd-delta" data-attention={hero?.trend_dir === "DOWN"}>
              {hero?.delta_display || "Baseline"}
            </span>
          </div>
        </div>

        <div className="gd-metric">
          <div className="gd-metric-top">
            <span>{pacing ? "Daily Run-Rate" : secondaryHero?.display_name || "Secondary KPI"}</span>
            <span className="gd-unit">{pacing ? `${pacing.active_span_days}d window` : secondaryHero?.contract_badge || "METRIC"}</span>
          </div>
          <div className="gd-metric-val tabular-nums">
            {pacing ? fmtRate(pacing.daily_avg_rate) : secondaryHero?.value_formatted || "—"}
          </div>
          <div className="gd-metric-sub">
            {pacing ? (
              <span>
                Recent 7d: <b>{fmtRate(pacing.recent_daily_rate)}</b> ({pacing.velocity_pct >= 0 ? "+" : ""}
                {pacing.velocity_pct}%)
              </span>
            ) : (
              <span>{secondaryHero?.delta_display || "Verified snapshot"}</span>
            )}
          </div>
        </div>

        <div className="gd-metric">
          <div className="gd-metric-top">
            <span>{primaryDim ? `${primaryDim.dimension} Leader` : "Dataset Footprint"}</span>
            <span className="gd-unit">{primaryDim ? "Top vs Weakest" : "Scope"}</span>
          </div>
          <div className="gd-metric-val truncate">
            {primaryDim ? primaryDim.strongest.segment : `${Object.keys(spec?.table_row_counts || {}).length} table(s)`}
          </div>
          <div className="gd-metric-sub truncate">
            {primaryDim
              ? `${primaryDim.strongest.share_pct}% share · Lowest: ${primaryDim.weakest.segment} (${primaryDim.weakest.share_pct}%)`
              : `${spec?.total_rows.toLocaleString() || 0} rows analyzed`}
          </div>
        </div>

        <div className="gd-metric">
          <div className="gd-metric-top">
            <span>{extremes?.highest_sold_item ? "Top Volume Item" : "Integrity Gate"}</span>
            <span className="gd-unit">{extremes?.highest_sold_item?.dimension || "Verification"}</span>
          </div>
          <div className="gd-metric-val truncate">
            {extremes?.highest_sold_item ? extremes.highest_sold_item.item : `${confPct}%`}
          </div>
          <div className="gd-metric-sub">
            {extremes?.highest_sold_item
              ? `${Math.round(extremes.highest_sold_item.volume).toLocaleString()} ${extremes.highest_sold_item.volume_col.replace(/_/g, " ")}`
              : isVerifiedClean
              ? "All audit contracts passed"
              : `${openChecksCount} check(s) require review`}
          </div>
        </div>
      </div>

      {/* 3. Decisions-First Body (Centered Document, or 8/4 Split when Copilot opened) */}
      <div className={copilotOpen ? "grid grid-cols-1 items-start gap-5 lg:grid-cols-12" : "space-y-5"}>
        <div className={copilotOpen ? "space-y-5 lg:col-span-8" : "space-y-5"}>
          {/* Recommended Decisions First */}
          {recs.length > 0 && (
            <Panel
              title="Recommended Decisions"
              subtitle="Prioritized actions grounded in data checks and measured drivers"
            >
              <div className="divide-y divide-[var(--gd-line)]">
                {recs.map((r, idx) => {
                  const p = String(r.priority || "P1").toUpperCase();
                  const badgeTone =
                    p === "P0"
                      ? "bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/30"
                      : p === "P1"
                      ? "bg-[var(--gd-inner)] text-[var(--gd-ink)] border-[var(--gd-line)]"
                      : "bg-[var(--gd-inner)] text-[var(--gd-muted)] border-[var(--gd-line)]";
                  const pLabel = p === "P0" ? "CRITICAL · P0" : p === "P1" ? "HIGH · P1" : p;
                  return (
                    <div key={`${r.priority}-${idx}`} className={idx === 0 ? "flex gap-3 pb-3.5 text-xs" : "flex gap-3 py-3.5 text-xs"}>
                      <span className={`mt-0.5 h-fit shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-bold ${badgeTone}`}>
                        {pLabel}
                      </span>
                      <div className="min-w-0 space-y-1">
                        <div className="font-bold text-[var(--gd-ink)]">{r.title}</div>
                        <p className="leading-relaxed text-[var(--gd-muted)]">{r.rationale}</p>
                        <div className="text-[11px] text-[var(--gd-muted)]">
                          <span className="font-semibold text-[var(--gd-ink)]">Impact:</span> {r.expected_impact}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </Panel>
          )}

          {/* Key Findings (Top 3 by default; progressive disclosure for full evidence & stats) */}
          {findings.length > 0 && (
            <Panel
              title="Key Analytical Findings"
              subtitle={`Showing ${visibleFindings.length} of ${findings.length} evidence-backed finding(s)`}
              action={
                findings.length > 3 || tests.length > 0 || Boolean(reg) ? (
                  <button
                    type="button"
                    onClick={() => setShowAllFindings((s) => !s)}
                    className="cursor-pointer rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-3 py-1 text-[11px] font-semibold text-[var(--gd-ink)] hover:border-[var(--gd-primary)]"
                  >
                    {showAllFindings ? "Show summary only" : `View all evidence (${findings.length})`}
                  </button>
                ) : undefined
              }
            >
              <div className="divide-y divide-[var(--gd-line)]">
                {visibleFindings.map((f, idx) => (
                  <div key={f.finding_id} className={idx === 0 ? "pb-3.5" : "py-3.5"}>
                    <div className="flex flex-wrap items-start justify-between gap-2 text-xs">
                      <strong className="text-[var(--gd-ink)]">
                        {idx + 1}. {f.title}
                      </strong>
                      <div className="flex items-center gap-1.5">
                        {f.n_samples && (
                          <span className="rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2 py-0.5 text-[10px] font-semibold tabular-nums text-[var(--gd-muted)]">
                            n={f.n_samples.toLocaleString()}
                          </span>
                        )}
                        <StatusPill status={f.is_significant ? "Verified" : "Needs review"} />
                        {onShowReceipt && f.receipt && (
                          <button
                            type="button"
                            onClick={() =>
                              onShowReceipt({
                                title: f.title,
                                valueFormatted: f.is_significant ? "Verified Finding" : "Qualified Finding",
                                badge: f.category,
                                provenance: f.receipt,
                              })
                            }
                            className="cursor-pointer rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2 py-0.5 text-[10px] font-bold text-[var(--gd-ink)] hover:border-[var(--gd-primary)]"
                          >
                            Receipt
                          </button>
                        )}
                      </div>
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-[var(--gd-muted)]">
                      {plainLanguage ? f.plain_summary || f.evidence : f.evidence}
                    </p>
                  </div>
                ))}
              </div>

              {(showAllFindings || !plainLanguage) && (tests.length > 0 || reg) && (
                <div className="mt-4 space-y-4 border-t border-[var(--gd-line)] pt-4 text-xs">
                  <div className="text-[10.5px] font-bold uppercase tracking-wider text-[var(--gd-muted)]">
                    Statistical Verification ({tests.length} hypothesis test(s){reg ? ` · OLS R²=${reg.r_squared.toFixed(2)}` : ""})
                  </div>
                  {tests.length > 0 && (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead>
                          <tr className="border-b border-[var(--gd-line)] text-[10px] font-bold uppercase tracking-wider text-[var(--gd-muted)]">
                            <th className="py-1.5 pr-3">Comparison</th>
                            <th className="py-1.5 pr-3">Test</th>
                            <th className="py-1.5 pr-3 text-right">Effect</th>
                            <th className="py-1.5 pr-3 text-right">p-value</th>
                            <th className="py-1.5 text-right">Status</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[var(--gd-line)]">
                          {tests.map((t) => (
                            <tr key={`${t.group_col}-${t.value_col}`}>
                              <td className="py-2 pr-3 font-semibold text-[var(--gd-ink)]">
                                {t.value_col} × {t.group_col}
                              </td>
                              <td className="py-2 pr-3 text-[var(--gd-muted)]">{t.test_name}</td>
                              <td className="py-2 pr-3 text-right tabular-nums text-[var(--gd-muted)]">
                                {t.effect_label}={t.effect_size.toFixed(2)}
                              </td>
                              <td className="py-2 pr-3 text-right tabular-nums text-[var(--gd-ink)]">
                                {t.p_value.toFixed(4)}
                              </td>
                              <td className="py-2 text-right">
                                <StatusPill status={t.is_significant ? "Verified" : "Pending"} />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  {reg && (
                    <div className="border-t border-[var(--gd-line)] pt-3">
                      <div className="mb-2 flex items-center justify-between text-xs">
                        <strong className="text-[var(--gd-ink)]">Likely Drivers (OLS Regression) → {reg.target_col}</strong>
                        <span className="font-semibold tabular-nums text-[var(--gd-muted)]">
                          R² = {reg.r_squared.toFixed(2)} (n={reg.n_obs})
                        </span>
                      </div>
                      <div className="space-y-2">
                        {reg.drivers.slice(0, 5).map((d) => {
                          const pct = Math.min(100, Math.round(Math.abs(d.standardized_beta) * 100));
                          return (
                            <div key={d.feature} className="space-y-1 text-[11px]">
                              <div className="flex items-center justify-between">
                                <span className="font-semibold text-[var(--gd-ink)]">{d.feature}</span>
                                <span className="tabular-nums text-[var(--gd-muted)]">
                                  β={d.standardized_beta >= 0 ? "+" : ""}
                                  {d.standardized_beta.toFixed(2)} · r={d.pearson_r >= 0 ? "+" : ""}
                                  {d.pearson_r.toFixed(2)}
                                </span>
                              </div>
                              <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--gd-inner)]">
                                <div
                                  className="h-full rounded-full bg-[var(--gd-primary)]"
                                  style={{ width: `${Math.max(6, pct)}%` }}
                                />
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </Panel>
          )}

          {/* Clean KPI Scorecard Table (Source once in subtitle, empty Change/Baseline auto-hidden) */}
          {kpiRows.length > 0 && (
            <Panel
              title="KPI Scorecard"
              subtitle={`Verified metric contracts${sourceTables.length ? ` · Source: ${sourceTables.join(", ")}` : ""}`}
              action={
                kpiRows.length > 5 ? (
                  <button
                    type="button"
                    onClick={() => setShowAllKpis((s) => !s)}
                    className="cursor-pointer rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-3 py-1 text-[11px] font-semibold text-[var(--gd-ink)] hover:border-[var(--gd-primary)]"
                  >
                    {showAllKpis ? "Show top 5" : `Show all ${kpiRows.length}`}
                  </button>
                ) : undefined
              }
            >
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-[var(--gd-line)] text-[10px] font-bold uppercase tracking-wider text-[var(--gd-muted)]">
                      <th className="py-2 pr-3">Metric</th>
                      <th className="py-2 pr-3">Rule</th>
                      <th className="py-2 pr-3 text-right">Current</th>
                      {hasKpiDeltas && <th className="py-2 pr-3 text-right">Change</th>}
                      {hasKpiDeltas && <th className="py-2 pr-3 text-right">Baseline</th>}
                      {onShowMath && <th className="py-2 text-right">Proof</th>}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--gd-line)]">
                    {visibleKpiRows.map((k) => {
                      const matchedKpi = spec?.hero_kpis?.find(
                        (h) => h.display_name === k.name || h.kpi_name === k.name
                      );
                      return (
                        <tr key={`${k.table}-${k.name}`} className="hover:bg-[var(--gd-inner)]/60">
                          <td className="py-2.5 pr-3 font-semibold text-[var(--gd-ink)]">{k.name}</td>
                          <td className="py-2.5 pr-3">
                            <span className="whitespace-nowrap rounded-md bg-[var(--gd-inner)] px-1.5 py-0.5 text-[10px] font-bold text-[var(--gd-muted)]">
                              {k.contract}
                            </span>
                          </td>
                          <td className="py-2.5 pr-3 text-right font-bold tabular-nums text-[var(--gd-ink)]">
                            {k.value}
                          </td>
                          {hasKpiDeltas && (
                            <td className="py-2.5 pr-3 text-right tabular-nums text-[var(--gd-muted)]">
                              {k.delta}
                            </td>
                          )}
                          {hasKpiDeltas && (
                            <td className="py-2.5 pr-3 text-right tabular-nums text-[var(--gd-muted)]">
                              {k.comparison}
                            </td>
                          )}
                          {onShowMath && (
                            <td className="py-2.5 text-right">
                              {matchedKpi ? (
                                <button
                                  type="button"
                                  onClick={() => onShowMath(matchedKpi)}
                                  className="cursor-pointer rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-0.5 text-[10px] font-bold text-[var(--gd-ink)] hover:border-[var(--gd-primary)]"
                                >
                                  Receipt
                                </button>
                              ) : (
                                <span className="text-[10px] text-[var(--gd-muted)]">—</span>
                              )}
                            </td>
                          )}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </Panel>
          )}
        </div>

        {/* On-Demand Sticky Interactive Copilot Rail */}
        {copilotOpen && (
          <aside className="border-t border-dashed border-[#0f766e]/25 pt-4 lg:sticky lg:top-6 lg:col-span-4 lg:border-l lg:border-t-0 lg:pl-4 lg:pt-0">
            <div className="mb-2 flex items-center justify-between px-1 text-[10px] font-extrabold uppercase tracking-wider text-[#0f766e] dark:text-[#14b8a6]">
              <span>Interactive AI Copilot</span>
              <button
                type="button"
                onClick={() => setCopilotOpen(false)}
                className="cursor-pointer font-semibold text-[var(--gd-muted)] hover:text-[var(--gd-ink)]"
              >
                Close ×
              </button>
            </div>
            <ReportAdvisorPanel
              spec={spec}
              turns={turns}
              activeContext={activeContext}
              prefilledQuestion={prefilledQuestion}
              onClearPrefill={onClearPrefill}
              onClearFocus={onClearFocus}
              onSendFeedback={onSendFeedback}
              onAddTurn={onAddTurn}
              onAskAnalyst={onAskAnalyst}
              compact
            />
          </aside>
        )}
      </div>
    </div>
  );
}

function WorkbenchView({
  spec,
  isMutating,
  onUndoRepair,
  onOverrideSchema,
}: {
  spec?: DashboardSpec | null;
  isMutating?: boolean;
  onUndoRepair?: () => Promise<void>;
  onOverrideSchema?: (payload: SchemaOverridePayload) => Promise<DashboardSpec | null>;
}) {
  const planSteps = spec?.plan?.steps || [];
  const eda = spec?.eda_summary;
  const ledger = spec?.ledger || [];
  const grains = eda?.table_grains || [];
  const distributions = eda?.numeric_distributions || [];
  const correlations = eda?.correlations || [];
  const dict = eda?.data_dictionary || [];
  const versionCount = spec?.version_count || 0;

  const schemaEntries = useMemo(
    () =>
      Object.entries(spec?.table_schemas || {}).flatMap(([tableName, cols]) =>
        cols.map((c) => ({ tableName, ...c }))
      ),
    [spec?.table_schemas]
  );

  const [roleDrafts, setRoleDrafts] = useState<Record<string, string>>({});
  const [aggDrafts, setAggDrafts] = useState<Record<string, string>>({});
  const [overrideStatus, setOverrideStatus] = useState<string | null>(null);
  const [customKpiName, setCustomKpiName] = useState("");
  const [customKpiNum, setCustomKpiNum] = useState("");
  const [customKpiOp, setCustomKpiOp] = useState<"/" | "-" | "+" | "*">("/");
  const [customKpiDenom, setCustomKpiDenom] = useState("");
  const [customKpiFormat, setCustomKpiFormat] = useState<"NUMBER" | "CURRENCY" | "PERCENTAGE">("NUMBER");

  const numericCols = useMemo(
    () =>
      schemaEntries.filter(
        (c) => c.role.includes("METRIC") || /int|float|double|number/i.test(c.dtype)
      ),
    [schemaEntries]
  );

  const handleSaveColumnOverride = async (tableName: string, colName: string, defaultRole: string, defaultAgg: string) => {
    if (!onOverrideSchema) return;
    const key = `${tableName}.${colName}`;
    const role = roleDrafts[key] || defaultRole;
    const aggregation = aggDrafts[key] || defaultAgg;
    setOverrideStatus(`Saving override for ${colName}...`);
    const res = await onOverrideSchema({
      table_name: tableName,
      column_name: colName,
      role,
      aggregation,
    });
    setOverrideStatus(res ? `Recomputed KPIs with ${colName} = ${role} (${aggregation}).` : "Failed to save schema override.");
  };

  const handleCreateCustomKpi = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!onOverrideSchema || !customKpiName.trim() || !customKpiNum) return;
    const firstMatch = schemaEntries.find((c) => `${c.tableName}.${c.name}` === customKpiNum);
    if (!firstMatch) return;
    const secondMatch = schemaEntries.find((c) => `${c.tableName}.${c.name}` === customKpiDenom);
    const slug = customKpiName
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_|_$/g, "");
    const expr = secondMatch
      ? `SUM(${firstMatch.name}) ${customKpiOp} SUM(${secondMatch.name})`
      : `SUM(${firstMatch.name})`;
    const sourceCols = secondMatch ? [firstMatch.name, secondMatch.name] : [firstMatch.name];
    setOverrideStatus(`Creating custom KPI "${customKpiName.trim()}"...`);
    const res = await onOverrideSchema({
      table_name: firstMatch.tableName,
      column_name: firstMatch.name,
      custom_kpi: {
        name: `custom_${slug || "kpi"}`,
        display_name: customKpiName.trim(),
        table_name: firstMatch.tableName,
        formula_expr: expr,
        source_columns: sourceCols,
        format_type: customKpiFormat,
      },
    });
    if (res) {
      setCustomKpiName("");
      setOverrideStatus(`Added KPI "${customKpiName.trim()}" and recomputed dashboard.`);
    }
  };

  return (
    <div className="gd-analytics">
      <Panel
        title="Autonomous Execution Plan & Autonomy Tiers"
        subtitle={
          spec?.plan?.objective
            ? `Objective: ${spec.plan.objective} (${spec.plan.autonomy_label || "Supervised"})`
            : "Multi-stage analytical execution graph"
        }
        action={
          <div className="flex flex-wrap items-center gap-2">
            {spec?.session_id && (
              <>
                <a
                  href={`${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"}/api/v1/session/${spec.session_id}/contracts/export?format=dbt`}
                  download
                  className="gd-secondary"
                >
                  <Download aria-hidden="true" />
                  dbt schema.yml
                </a>
                <a
                  href={`${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"}/api/v1/session/${spec.session_id}/contracts/export?format=semantic`}
                  download
                  className="gd-secondary"
                >
                  <Download aria-hidden="true" />
                  Semantic YAML
                </a>
              </>
            )}
            {onUndoRepair && versionCount > 0 && (
              <button
                type="button"
                disabled={isMutating}
                onClick={() => void onUndoRepair()}
                className="gd-secondary"
              >
                <RotateCcw aria-hidden="true" />
                Undo Last Repair ({versionCount})
              </button>
            )}
          </div>
        }
      >
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {planSteps.map((step) => (
            <div
              key={step.step_id}
              className="rounded-xl border border-[var(--gd-line)] bg-[var(--gd-inner)] p-3 text-xs"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10px] font-extrabold uppercase tracking-wider text-[var(--gd-coral)]">
                  {step.autonomy_level}
                </span>
                <StatusPill
                  status={
                    step.status === "completed"
                      ? "Complete"
                      : step.status === "awaiting_approval"
                      ? "Needs review"
                      : "Pending"
                  }
                />
              </div>
              <strong className="mt-1.5 block text-[var(--gd-ink)]">{step.title}</strong>
              <p className="mt-1 text-[11px] text-[var(--gd-muted)]">{step.rationale}</p>
            </div>
          ))}
        </div>
      </Panel>

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <Panel
          title="Dataset Grain & EDA Observations"
          subtitle="Entity granularity, skewness, IQR outliers & correlations"
        >
          <div className="space-y-2 text-xs">
            {grains.map((g) => (
              <div
                key={g.table_name}
                className="rounded-xl border border-[var(--gd-line)] bg-[var(--gd-inner)] px-3 py-2"
              >
                <strong>{g.table_name}:</strong> {g.grain_description}
                {g.duplicate_rows > 0 && (
                  <span className="ml-2 text-amber-600 font-semibold">
                    ({g.duplicate_rows} duplicates)
                  </span>
                )}
              </div>
            ))}
            {(eda?.observations || []).map((obs, idx) => (
              <div key={idx} className="text-[11.5px] text-[var(--gd-muted)]">
                • {obs}
              </div>
            ))}
            {correlations.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {correlations.slice(0, 6).map((c) => (
                  <span
                    key={`${c.col_x}-${c.col_y}`}
                    className="rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-0.5 text-[11px] font-semibold"
                  >
                    {c.col_x} ↔ {c.col_y}: r={c.pearson_r >= 0 ? "+" : ""}
                    {c.pearson_r.toFixed(2)}
                  </span>
                ))}
              </div>
            )}
          </div>
        </Panel>

        <Panel
          title="Analyst Execution Ledger (Provenance)"
          subtitle={`${ledger.length} deterministic step(s) recorded`}
        >
          <div className="max-h-72 space-y-2 overflow-auto pr-1 text-xs">
            {ledger.map((e) => (
              <div
                key={e.seq}
                className="rounded-xl border border-[var(--gd-line)] bg-[var(--gd-inner)] px-3 py-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <strong>
                    #{e.seq} · {e.action}
                  </strong>
                  <span className="text-[10.5px] font-semibold text-[var(--gd-muted)]">
                    {e.engine}
                  </span>
                </div>
                <p className="mt-0.5 text-[11px] text-[var(--gd-muted)]">{e.summary}</p>
                {e.sql_or_formula && (
                  <pre className="mt-1.5 overflow-x-auto rounded-lg bg-black/85 p-2 text-[10.5px] text-emerald-300">
                    <code>{e.sql_or_formula}</code>
                  </pre>
                )}
              </div>
            ))}
          </div>
        </Panel>
      </div>

      {distributions.length > 0 && (
        <Panel
          title="Numeric Distributions & Outlier Profile"
          subtitle="Quartiles, skewness, and IQR outlier counts"
        >
          <div className="gd-table-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">Column</th>
                  <th scope="col">Count</th>
                  <th scope="col">Min</th>
                  <th scope="col">Median</th>
                  <th scope="col">Mean</th>
                  <th scope="col">Max</th>
                  <th scope="col">Skew</th>
                  <th scope="col">IQR Outliers</th>
                </tr>
              </thead>
              <tbody>
                {distributions.map((d) => (
                  <tr key={`${d.table_name}-${d.column_name}`}>
                    <td>
                      <strong>{d.column_name}</strong>
                    </td>
                    <td>{d.count.toLocaleString()}</td>
                    <td>{d.min.toLocaleString()}</td>
                    <td>{d.median.toLocaleString()}</td>
                    <td>{d.mean.toLocaleString()}</td>
                    <td>{d.max.toLocaleString()}</td>
                    <td>{d.skewness.toFixed(2)}</td>
                    <td>{d.iqr_outliers}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      {schemaEntries.length > 0 && (
        <Panel
          title="Column Role & KPI Formula Editor"
          subtitle="Override auto-detected semantic roles, aggregations (SUM/MEAN/LAST), or add custom KPIs — saved to Schema Memory"
        >
          {overrideStatus && (
            <div className="mb-3 rounded-xl border border-[#0f766e]/30 bg-[#0f766e]/8 px-3 py-2 text-xs font-semibold text-[#115e59] dark:text-[#5eead4]">
              {overrideStatus}
            </div>
          )}

          {onOverrideSchema && numericCols.length > 0 && (
            <form
              onSubmit={(e) => void handleCreateCustomKpi(e)}
              className="mb-4 grid grid-cols-1 gap-2 rounded-xl border border-[var(--gd-line)] bg-[var(--gd-inner)] p-3 text-xs sm:grid-cols-6"
            >
              <input
                type="text"
                value={customKpiName}
                onChange={(e) => setCustomKpiName(e.target.value)}
                placeholder="Custom KPI name (e.g. Net Margin)"
                aria-label="Custom KPI display name"
                className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-surface)] px-2.5 py-1.5 text-xs sm:col-span-2"
              />
              <select
                aria-label="Primary column"
                value={customKpiNum}
                onChange={(e) => setCustomKpiNum(e.target.value)}
                className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-surface)] px-2 py-1.5 text-xs"
              >
                <option value="">Select column A...</option>
                {numericCols.map((c) => (
                  <option key={`${c.tableName}.${c.name}`} value={`${c.tableName}.${c.name}`}>
                    {c.tableName}.{c.name}
                  </option>
                ))}
              </select>
              <div className="flex gap-1">
                <select
                  aria-label="Formula operator"
                  value={customKpiOp}
                  onChange={(e) => setCustomKpiOp(e.target.value as "/" | "-" | "+" | "*")}
                  className="w-14 rounded-lg border border-[var(--gd-line)] bg-[var(--gd-surface)] px-1.5 py-1.5 text-center font-mono text-xs"
                >
                  <option value="/">/</option>
                  <option value="-">-</option>
                  <option value="+">+</option>
                  <option value="*">*</option>
                </select>
                <select
                  aria-label="Secondary column"
                  value={customKpiDenom}
                  onChange={(e) => setCustomKpiDenom(e.target.value)}
                  className="min-w-0 flex-1 rounded-lg border border-[var(--gd-line)] bg-[var(--gd-surface)] px-2 py-1.5 text-xs"
                >
                  <option value="">(Single column)</option>
                  {numericCols.map((c) => (
                    <option key={`${c.tableName}.${c.name}`} value={`${c.tableName}.${c.name}`}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>
              <select
                aria-label="KPI format type"
                value={customKpiFormat}
                onChange={(e) => setCustomKpiFormat(e.target.value as "NUMBER" | "CURRENCY" | "PERCENTAGE")}
                className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-surface)] px-2 py-1.5 text-xs"
              >
                <option value="NUMBER">Number</option>
                <option value="CURRENCY">Currency ($)</option>
                <option value="PERCENTAGE">Percent (%)</option>
              </select>
              <button
                type="submit"
                disabled={isMutating || !customKpiName.trim() || !customKpiNum}
                className="gd-primary justify-center disabled:opacity-45"
              >
                + Add KPI
              </button>
            </form>
          )}

          <div className="gd-table-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">Table / Column</th>
                  <th scope="col">Confidence</th>
                  <th scope="col">Semantic Role</th>
                  <th scope="col">Aggregation</th>
                  <th scope="col">Action</th>
                </tr>
              </thead>
              <tbody>
                {schemaEntries.slice(0, 35).map((col) => {
                  const key = `${col.tableName}.${col.name}`;
                  const currentRole = roleDrafts[key] || col.role;
                  const currentAgg = aggDrafts[key] || col.allowed_aggregations[0] || "COUNT_DISTINCT";
                  const confPct = Math.round((col.confidence ?? 0.9) * 100);
                  return (
                    <tr key={key}>
                      <td>
                        <strong>{col.name}</strong>
                        <div className="text-[10px] text-[var(--gd-muted)]">
                          {col.tableName} · {col.dtype}
                        </div>
                      </td>
                      <td>
                        <span
                          className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ${
                            confPct < 75
                              ? "bg-amber-500/15 text-amber-800 dark:text-amber-300"
                              : "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300"
                          }`}
                          title={col.confidence_reason || undefined}
                        >
                          {confPct}%
                        </span>
                      </td>
                      <td>
                        <select
                          aria-label={`Role for ${col.name}`}
                          value={currentRole}
                          onChange={(e) =>
                            setRoleDrafts((prev) => ({ ...prev, [key]: e.target.value }))
                          }
                          className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2 py-1 text-[11px] font-semibold"
                        >
                          <option value="ADDITIVE_METRIC">ADDITIVE_METRIC</option>
                          <option value="INTENSIVE_METRIC">INTENSIVE_METRIC</option>
                          <option value="STOCK_METRIC">STOCK_METRIC</option>
                          <option value="DIMENSION">DIMENSION</option>
                          <option value="TEMPORAL">TEMPORAL</option>
                          <option value="IDENTIFIER">IDENTIFIER</option>
                        </select>
                      </td>
                      <td>
                        <select
                          aria-label={`Aggregation for ${col.name}`}
                          value={currentAgg}
                          onChange={(e) =>
                            setAggDrafts((prev) => ({ ...prev, [key]: e.target.value }))
                          }
                          className="rounded-lg border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2 py-1 text-[11px] font-semibold"
                        >
                          <option value="SUM">SUM</option>
                          <option value="MEAN">MEAN</option>
                          <option value="LAST">LAST</option>
                          <option value="MEDIAN">MEDIAN</option>
                          <option value="COUNT_DISTINCT">COUNT_DISTINCT</option>
                          <option value="GROUP_BY">GROUP_BY</option>
                        </select>
                      </td>
                      <td>
                        {onOverrideSchema && (
                          <button
                            type="button"
                            disabled={isMutating}
                            onClick={() =>
                              void handleSaveColumnOverride(
                                col.tableName,
                                col.name,
                                col.role,
                                col.allowed_aggregations[0] || "COUNT_DISTINCT"
                              )
                            }
                            className="cursor-pointer rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-1 text-[11px] font-bold hover:border-[var(--gd-primary)]"
                          >
                            Apply
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      {dict.length > 0 && (
        <Panel
          title="Automated Data Dictionary"
          subtitle={`${dict.length} profiled field(s) across ${grains.length} table(s)`}
        >
          <div className="gd-table-scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">Table</th>
                  <th scope="col">Column</th>
                  <th scope="col">Semantic Role</th>
                  <th scope="col">Null %</th>
                  <th scope="col">Uniqueness</th>
                  <th scope="col">Allowed Aggregations</th>
                </tr>
              </thead>
              <tbody>
                {dict.slice(0, 30).map((item) => (
                  <tr key={`${item.table_name}-${item.column_name}`}>
                    <td>{item.table_name}</td>
                    <td>
                      <strong>{item.column_name}</strong>
                    </td>
                    <td>{item.role}</td>
                    <td>{item.null_pct}%</td>
                    <td>{item.uniqueness_pct}%</td>
                    <td>{item.allowed_aggregations.join(", ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </div>
  );
}

function useReducedMotionPreference() {
  const [reduced, setReduced] = useState(() =>
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  return reduced;
}

const views = [
  {
    id: "command",
    label: "Command Center",
    short: "Overview",
    icon: LayoutDashboard,
    description: "Verified KPIs, Kitagawa drivers, and integrity confidence.",
    prompt: "Ask Verified: What drove our latest variance?",
  },
  {
    id: "trends",
    label: "Trends & Drivers",
    short: "Trends",
    icon: TrendingUp,
    description: "Time-series trajectory, forecasts, and segment mix.",
    prompt: "Ask Verified: Show forecast vs actuals and mix shift.",
  },
  {
    id: "metrics",
    label: "Visual Analytics",
    short: "Visuals",
    icon: BarChart3,
    description: "Interactive ECharts deck, Pareto bars, and anomaly spikes.",
    prompt: "Ask Verified: Which segment had Z-score spikes?",
  },
  {
    id: "report",
    label: "Executive Report",
    short: "Report",
    icon: FileText,
    description: "Grounded findings, statistical evidence, and recommendations.",
    prompt: "Ask Verified: Summarize executive findings & next actions.",
  },
] as const;

const routeOrder: View[] = views.map((v) => v.id);

function routeFromHash(): View {
  if (typeof window === "undefined") return "command";
  const id = window.location.hash.slice(1);
  return routeOrder.find((v) => v === id) ?? "command";
}

function saveCsv(filename: string, rows: PrimitiveValue[][]) {
  const csv = rows
    .map((row) => row.map((cell) => sanitizeCsvCell(cell)).join(","))
    .join("\r\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

function Dock({
  active,
  side = false,
  select,
}: {
  active: View;
  side?: boolean;
  select: (view: View) => void;
}) {
  const nav = useRef<HTMLElement>(null);
  const marker = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const container = nav.current;
    const indicator = marker.current;
    if (!container || !indicator) return;
    const adjust = () => {
      const current = container.querySelector<HTMLElement>('[aria-current="page"]');
      if (!current) return;
      indicator.style.width = `${current.offsetWidth}px`;
      indicator.style.height = `${current.offsetHeight}px`;
      indicator.style.transform = `translate(${current.offsetLeft}px, ${current.offsetTop}px)`;
      indicator.dataset.ready = "true";
    };
    const observer = new ResizeObserver(adjust);
    observer.observe(container);
    container.querySelectorAll("a").forEach((link) => observer.observe(link));
    adjust();
    return () => observer.disconnect();
  }, [active]);

  const onSelect = (event: MouseEvent<HTMLAnchorElement>, id: View) => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    select(id);
  };

  return (
    <nav
      ref={nav}
      className={side ? "gd-dock gd-dock-side" : "gd-dock gd-dock-bottom"}
      aria-label={side ? "Analytics shortcuts" : "Analytics views"}
    >
      <span ref={marker} className="gd-dock-indicator" aria-hidden="true" />
      {views.map(({ id, label, short, icon: Icon }) => (
        <a
          href={`#${id}`}
          key={id}
          aria-label={label}
          aria-current={active === id ? "page" : undefined}
          onClick={(event) => onSelect(event, id)}
        >
          <Icon aria-hidden="true" />
          <span className="gd-dock-text" aria-hidden="true">
            {label}
          </span>
          <span className="gd-dock-short" aria-hidden="true">
            {short}
          </span>
          {side && (
            <span className="gd-dock-tip" aria-hidden="true">
              {label}
            </span>
          )}
        </a>
      ))}
    </nav>
  );
}

function Dialog({
  title,
  children,
  close,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const label = useId();
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    dialog?.querySelector("input")?.focus();
  }, []);
  return (
    <dialog
      className="gd-dialog"
      ref={ref}
      aria-labelledby={label}
      onClose={close}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.preventDefault();
          ref.current?.close();
        }
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) event.currentTarget.close();
      }}
    >
      <section className="gd-dialog-inner">
        <header>
          <h2 id={label}>{title}</h2>
          <button
            type="button"
            className="gd-icon-button"
            aria-label="Close dialog"
            onClick={() => ref.current?.close()}
          >
            <X aria-hidden="true" />
          </button>
        </header>
        {children}
      </section>
    </dialog>
  );
}

function CommandAnalystDialog({
  workspaceName,
  hasLiveSpec,
  turns,
  activeContext,
  onSendFeedback,
  onAddTurn,
  select,
  onAskAnalyst,
  close,
}: {
  workspaceName: string;
  hasLiveSpec: boolean;
  turns: AnalystAskResponse[];
  activeContext?: AskContextPayload;
  onSendFeedback?: (turnId: string, rating: "up" | "down") => Promise<void>;
  onAddTurn: (turn: AnalystAskResponse) => void;
  select: (view: View) => void;
  onAskAnalyst?: (
    q: string,
    role?: AnalystRoleId,
    history?: { question: string; duckdb_sql?: string }[],
    context?: AskContextPayload
  ) => Promise<AnalystAskResponse | null>;
  close: () => void;
}) {
  const [query, setQuery] = useState("");
  const [role, setRole] = useState<AnalystRoleId>("executive_advisor");
  const [asking, setAsking] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const terms = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
  const viewMatches = views.filter((view) =>
    terms.every((t) => `${view.label} ${view.description}`.toLowerCase().includes(t))
  );

  const submitQuestion = async () => {
    if (!query.trim() || !onAskAnalyst || !hasLiveSpec) return;
    setAsking(true);
    setErr(null);
    try {
      const history = turns.map((t) => ({ question: t.question, duckdb_sql: t.duckdb_sql }));
      const res = await onAskAnalyst(query.trim(), role, history, activeContext);
      if (res) {
        onAddTurn(res);
        setQuery("");
      }
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Analyst query failed");
    } finally {
      setAsking(false);
    }
  };

  return (
    <Dialog title={`${workspaceName} AI Command & Analyst`} close={close}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold opacity-80">
          <MessageSquareCode className="h-4 w-4 text-[#0f766e]" />
          DuckDB SQL + Code Sandbox
        </span>
        <select
          value={role}
          onChange={(e) => setRole(e.target.value as AnalystRoleId)}
          className="rounded-lg border border-black/15 bg-black/5 px-2.5 py-1 text-xs font-semibold dark:border-white/15 dark:bg-white/10"
        >
          <option value="executive_advisor">Executive Advisor · Human Decision Partner</option>
          <option value="loader_one">Loader One · Senior Revenue Analyst</option>
          <option value="loader_two">Loader Two · Power BI + Tableau Trainer</option>
        </select>
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          submitQuestion();
        }}
        className="flex gap-2 mb-3"
      >
        <label className="gd-search gd-command-input !mb-0 flex-1">
          <Search aria-hidden="true" />
          <input
            type="search"
            aria-label="Ask AI Analyst or search views"
            placeholder="Ask a data question (e.g. total revenue by region) or filter views..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <button
          type="submit"
          disabled={!hasLiveSpec || asking || !query.trim()}
          className="gd-primary shrink-0"
        >
          {asking ? <Loader2 className="animate-spin" /> : <Send />}
          Ask
        </button>
      </form>

      {err && (
        <div className="mb-3 rounded-xl border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-600 dark:text-red-300">
          {err}
        </div>
      )}

      {turns.length > 0 && (
        <div className="mb-4 max-h-64 space-y-2.5 overflow-auto pr-1">
          {turns.map((turn, idx) => (
            <div
              key={`${turn.question}-${idx}`}
              className="space-y-2 rounded-xl border border-black/10 bg-black/5 p-3 text-xs dark:border-white/10 dark:bg-white/5"
            >
              <div className="font-bold text-[#0f766e] dark:text-[#14b8a6]">You: {turn.question}</div>
              <AdvisorMessageBody turn={turn} onSendFeedback={onSendFeedback} />
            </div>
          ))}
        </div>
      )}

      <div className="gd-quick-list">
        {viewMatches.map(({ label, id, description, icon: Icon }) => (
          <button
            key={id}
            type="button"
            onClick={() => {
              close();
              select(id);
            }}
          >
            <Icon aria-hidden="true" />
            <div>
              <strong>{label}</strong>
              <small>{description}</small>
            </div>
            <ChevronRight aria-hidden="true" />
          </button>
        ))}
      </div>
    </Dialog>
  );
}

type Modal =
  | "search"
  | "notifications"
  | { cardId: string }
  | { mathKpi: HeroKPI }
  | { receipt: ReceiptModalTarget }
  | null;

export function GlassyDashboard({
  backgroundImage,
  workspaceName = "Verified",
  panelFrost = 14,
  initialTheme = "light",
  spec,
  benchmark = null,
  authUser = null,
  onOpenAccount,
  partialKpis = [],
  partialHitl = [],
  schemaJoins = [],
  confidenceScore,
  isMutating = false,
  activeFilters = {},
  dateRange,
  persistedTurns,
  onSendFeedback,
  onResolveHitl,
  onResolveSafeFormatting,
  onRepairAll,
  onPreviewRepair,
  onUndoRepair,
  onOverrideSchema,
  onReviewAiProposal,
  onRefreshAiProposals,
  getReportUrl,
  onSliceDashboard,
  onPeriodSlice,
  onResetAllFilters,
  onAskAnalyst,
}: GlassyDashboardProps) {
  const [view, setView] = useState<View>(routeFromHash);
  const [active, setActive] = useState<View>(view);
  const [period, setPeriod] = useState<Period>("All");
  const [theme, setTheme] = useState<"light" | "dark">(initialTheme);

  const handlePeriodSelect = async (nextPeriod: Period) => {
    setPeriod(nextPeriod);
    if (!onPeriodSlice || !spec?.date_max) return;
    if (nextPeriod === "All") {
      await onPeriodSlice(undefined, undefined);
      return;
    }
    const lookbackDays = nextPeriod === "7 days" ? 6 : nextPeriod === "30 days" ? 29 : 89;
    const startDate = shiftIsoDate(spec.date_max, -lookbackDays);
    await onPeriodSlice(startDate, spec.date_max);
  };
  const [modal, setModal] = useState<Modal>(null);
  const [drawer, setDrawer] = useState<DrawerKind>(null);
  const [autoCleanDismissed, setAutoCleanDismissed] = useState(false);
  const [readNotices, setReadNotices] = useState(false);

  useEffect(() => {
    if (!drawer) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawer(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawer]);
  const [hitlChoice, setHitlChoice] = useState<string>("");
  const [repairPreview, setRepairPreview] = useState<RepairPreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [localTurns, setLocalTurns] = useState<AnalystAskResponse[]>([]);
  const [focusedChart, setFocusedChart] = useState<AskContextPayload["selected_chart"]>(null);
  const [focusedKpi, setFocusedKpi] = useState<AskContextPayload["selected_kpi"]>(null);
  const [prefilledAdvisorQ, setPrefilledAdvisorQ] = useState<string | null>(null);
  const [showDashboardChat, setShowDashboardChat] = useState(false);
  const [executiveMode, setExecutiveMode] = useState(true);
  const [dismissedDiffTs, setDismissedDiffTs] = useState<string | null>(null);
  const [toastMsg, setToastMsg] = useState<string | null>(null);

  const showToast = useCallback((msg: string) => {
    setToastMsg(msg);
    setTimeout(() => {
      setToastMsg((prev) => (prev === msg ? null : prev));
    }, 2600);
  }, []);

  const repairDiffBanner = useMemo(() => {
    const diff = spec?.last_repair_diff;
    if (!diff || diff.timestamp === dismissedDiffTs) return null;
    return formatRepairDiffBanner(diff);
  }, [spec?.last_repair_diff, dismissedDiffTs]);

  const effectiveTurns = persistedTurns !== undefined ? persistedTurns : localTurns;
  const handleAddTurn = useCallback(
    (turn: AnalystAskResponse) => {
      if (persistedTurns === undefined) {
        setLocalTurns((prev) => [...prev, turn]);
      }
    },
    [persistedTurns]
  );

  const liveAskContext: AskContextPayload = useMemo(
    () => ({
      active_filters: activeFilters,
      start_date: dateRange?.start_date,
      end_date: dateRange?.end_date,
      selected_chart: focusedChart,
      selected_kpi: focusedKpi,
    }),
    [activeFilters, dateRange?.start_date, dateRange?.end_date, focusedChart, focusedKpi]
  );

  const askAboutChart = (chart: ChartSpec) => {
    setFocusedKpi(null);
    setFocusedChart({
      chart_id: chart.chart_id,
      title: chart.title,
      chart_type: chart.chart_type,
      x_axis: chart.x_label,
      y_axis: chart.y_label,
    });
    setPrefilledAdvisorQ(`Explain what stands out in the "${chart.title}" chart and what action I should take.`);
    setShowDashboardChat(true);
  };

  const askAboutKpi = (kpi: HeroKPI) => {
    setFocusedChart(null);
    setFocusedKpi({
      name: kpi.kpi_name,
      display_name: kpi.display_name,
      table_name: kpi.table_name,
      value_formatted: kpi.value_formatted,
    });
    setPrefilledAdvisorQ(`Why is ${kpi.display_name} at ${kpi.value_formatted} (${kpi.delta_display}), and what drives it?`);
    setShowDashboardChat(true);
  };

  const root = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const pending = useRef<View>(view);
  const exit = useRef<gsap.core.Tween | null>(null);
  const reduced = useReducedMotionPreference();

  const displayedKpis = spec?.hero_kpis?.length ? spec.hero_kpis : partialKpis;
  const displayedHitl = spec?.hitl_cards?.length ? spec.hitl_cards : partialHitl;
  const displayedJoins = spec?.join_topology?.length ? spec.join_topology : schemaJoins;

  const governanceCards: GovernanceCard[] = useMemo(() => {
    const cards: GovernanceCard[] = [];
    for (const c of displayedHitl) {
      cards.push({
        id: c.card_id,
        name: c.title,
        description: c.description,
        system: c.target_table || c.category,
        owner: c.repair_action || "Analyst Review",
        status: c.resolved ? "Verified" : "Needs review",
        badge: c.resolved
          ? `Chosen: ${c.selected_choice || c.default_choice}`
          : `${Math.round(c.confidence * 100)}% conf`,
        hitlCard: c,
      });
    }
    for (const j of displayedJoins) {
      cards.push({
        id: `join-${j.from_table}-${j.to_table}`,
        name: `${j.from_table}.${j.from_col} → ${j.to_table}.${j.to_col}`,
        description: `${j.cardinality} ${j.join_type} join (${Math.round(j.match_rate * 100)}% match, fan-out risk ${j.fan_out_risk.toFixed(2)}x)`,
        system: "RelationalGraph",
        owner: j.is_safe ? "Pre-aggregated safe" : "Fan-out guarded",
        status: "Join Graph",
        badge: j.is_safe ? "Safe" : "Guarded",
      });
    }
    for (const [tbl, cols] of Object.entries(spec?.table_schemas || {})) {
      const addCount = cols.filter((col) => col.role === "ADDITIVE_METRIC").length;
      const rateCount = cols.filter((col) => col.role === "INTENSIVE_METRIC").length;
      cards.push({
        id: `schema-${tbl}`,
        name: tbl,
        description: `${cols.length} profiled columns: ${addCount} additive metrics, ${rateCount} intensive rates`,
        system: "TypeFingerprinter",
        owner: "DuckDB Table",
        status: "Schema Contracts",
        badge: `${spec?.table_row_counts?.[tbl] ?? 0} rows`,
      });
    }
    return cards;
  }, [displayedHitl, displayedJoins, spec]);

  const feedRows: IntelligenceFeedRow[] = useMemo(() => {
    const rows: IntelligenceFeedRow[] = [];
    if (spec?.kitagawa_drivers) {
      for (const d of spec.kitagawa_drivers.top_drivers.slice(0, 4)) {
        const net = d.rate_effect + d.mix_effect;
        const isMixDominant = Math.abs(d.mix_effect) > Math.abs(d.rate_effect);
        rows.push({
          id: `kit-${d.segment}`,
          event: `Kitagawa Driver: ${d.segment}`,
          source: spec.kitagawa_drivers.dimension,
          status: isMixDominant ? "Mix Shift" : net >= 0 ? "Favorable" : "Adverse",
          metric: `Rate ${d.rate_effect >= 0 ? "+" : ""}${d.rate_effect.toFixed(2)} · Mix ${d.mix_effect >= 0 ? "+" : ""}${d.mix_effect.toFixed(2)}`,
        });
      }
    }
    for (const c of spec?.charts || []) {
      for (const a of c.anomalies || []) {
        rows.push({
          id: `anom-${c.chart_id}-${a.x}`,
          event: `${a.direction} Anomaly on ${c.title}`,
          source: String(a.x),
          status: "Spike",
          metric: `Z=${a.z_score.toFixed(2)}`,
        });
      }
    }
    for (const j of displayedJoins) {
      rows.push({
        id: `edge-${j.from_table}-${j.to_table}`,
        event: `Join ${j.from_table} → ${j.to_table}`,
        source: `${j.from_col} = ${j.to_col}`,
        status: j.is_safe ? "Safe" : "Risk",
        metric: `${Math.round(j.match_rate * 100)}% match`,
      });
    }
    if (rows.length === 0) {
      rows.push(
        {
          id: "sample-1",
          event: "Additive Metric Contracts Active",
          source: "core/type_fingerprinter",
          status: "Complete",
          metric: "SUM & Weighted Ratios",
        },
        {
          id: "sample-2",
          event: "Fan-Out Join Pre-Aggregation Guard",
          source: "core/relational_graph",
          status: "Safe",
          metric: "1:N safe",
        }
      );
    }
    return rows;
  }, [spec, displayedJoins]);

  const changeView = useCallback(
    (next: View) => {
      if (pending.current === next) return;
      pending.current = next;
      setActive(next);
      exit.current?.kill();
      if (reduced || !content.current) {
        setView(next);
        return;
      }
      exit.current = gsap.to(content.current, {
        opacity: 0,
        filter: "blur(6px)",
        duration: 0.14,
        ease: "power1.in",
        onComplete: () => setView(next),
      });
    },
    [reduced]
  );

  function selectView(next: View) {
    if (typeof window !== "undefined" && window.location.hash !== `#${next}`) {
      history.pushState(null, "", `${window.location.search}#${next}`);
    }
    changeView(next);
  }

  useEffect(() => {
    const restore = () => changeView(routeFromHash());
    window.addEventListener("popstate", restore);
    window.addEventListener("hashchange", restore);
    return () => {
      window.removeEventListener("popstate", restore);
      window.removeEventListener("hashchange", restore);
    };
  }, [changeView]);

  useGSAP(
    () => {
      const layer = content.current;
      if (!layer) return;
      const counts = layer.querySelectorAll<HTMLElement>("[data-gd-count]");
      gsap.set(layer, { clearProps: "opacity,filter" });
      if (reduced) {
        counts.forEach((el) => {
          const fmt = (el.dataset.format as CountFormat) || "number";
          el.textContent = formatNumberByType(Number(el.dataset.gdCount), fmt);
        });
        return;
      }
      const tl = gsap.timeline({ defaults: { ease: "power3.out" } });
      tl.fromTo(
        layer,
        { opacity: 0.55, filter: "blur(5px)" },
        { opacity: 1, filter: "blur(0px)", clearProps: "opacity,filter", duration: 0.3 },
        0
      );
      tl.from(
        "[data-gd-enter]",
        { y: 16, opacity: 0, stagger: 0.04, duration: 0.45, clearProps: "transform,opacity" },
        0.03
      );
      const bars = layer.querySelectorAll(".gd-stack-bar");
      const line = layer.querySelector(".gd-line-reveal");
      const ring = layer.querySelector(".gd-donut-draw");
      const meters = layer.querySelectorAll(".gd-fill");
      if (bars.length) {
        tl.from(bars, { scaleY: 0, stagger: 0.03, duration: 0.42, clearProps: "transform" }, 0.14);
      }
      if (line) {
        tl.fromTo(
          line,
          { clipPath: "inset(0 100% 0 0)" },
          { clipPath: "inset(0 0% 0 0)", duration: 0.7, clearProps: "clipPath" },
          0.12
        );
      }
      if (ring) {
        tl.fromTo(
          ring,
          { attr: { "stroke-dasharray": "0 100" } },
          { attr: { "stroke-dasharray": "100 0" }, duration: 0.7 },
          0.14
        );
      }
      if (meters.length) {
        tl.from(meters, { scaleX: 0, duration: 0.5, stagger: 0.04, clearProps: "transform" }, 0.16);
      }
      counts.forEach((el, index) => {
        const value = Number(el.dataset.gdCount);
        const fmt = (el.dataset.format as CountFormat) || "number";
        if (Number.isNaN(value)) return;
        const counter = { value: 0 };
        tl.to(
          counter,
          {
            value,
            duration: 0.65,
            onUpdate: () => {
              el.textContent = formatNumberByType(counter.value, fmt);
            },
          },
          0.08 + index * 0.02
        );
      });
    },
    { scope: content, dependencies: [view, period, reduced, spec?.session_id], revertOnUpdate: true }
  );

  const current = views.find((item) => item.id === view) ?? views[0];
  const unresolvedCount = displayedHitl.filter((c) => !c.resolved).length;
  const activeGovCard =
    typeof modal === "object" && modal && "cardId" in modal
      ? governanceCards.find((c) => c.id === modal.cardId)
      : undefined;
  const activeMathKpi =
    typeof modal === "object" && modal && "mathKpi" in modal
      ? modal.mathKpi
      : undefined;

  const activeReceipt: ReceiptModalTarget | null =
    typeof modal === "object" && modal && "receipt" in modal
      ? modal.receipt
      : activeMathKpi
      ? {
          title: activeMathKpi.display_name,
          valueFormatted: activeMathKpi.value_formatted,
          badge: `${activeMathKpi.contract_badge} · ${activeMathKpi.table_name}`,
          provenance: activeMathKpi.math_provenance,
        }
      : null;

  const openKpiReceipt = (kpi: HeroKPI) =>
    setModal({
      receipt: {
        title: kpi.display_name,
        valueFormatted: kpi.value_formatted,
        badge: `${kpi.contract_badge} · ${kpi.table_name}`,
        provenance: kpi.math_provenance,
      },
    });

  const downloadTrendsCsv = () => {
    const traj = spec?.charts?.find((c) => c.chart_type === "trajectory_forecast");
    if (!traj) return;
    saveCsv("syntra-trajectory.csv", [
      ["Category", ...traj.series.map((s) => s.name)],
      ...traj.categories.map((cat, idx) => [
        cat,
        ...traj.series.map((s) => {
          const v = s.data[idx];
          return typeof v === "number" ? v : "";
        }),
      ]),
    ]);
    showToast("Exported syntra-trajectory.csv");
  };

  const downloadGovernanceCsv = () => {
    saveCsv("syntra-governance.csv", [
      ["ID", "Check / Edge", "System", "Owner", "Status", "Badge"],
      ...governanceCards.map((c) => [c.id, c.name, c.system, c.owner, c.status, c.badge]),
    ]);
    showToast("Exported syntra-governance.csv");
  };

  const downloadKpisCsv = () => {
    saveCsv("syntra-kpis.csv", [
      ["KPI", "Table", "Contract", "Role", "Value", "Delta", "Comparison"],
      ...displayedKpis.map((k) => [
        k.display_name,
        k.table_name,
        k.contract_badge,
        k.role,
        k.value_formatted,
        k.delta_display,
        k.prev_formatted,
      ]),
    ]);
    showToast("Exported syntra-kpis.csv");
  };

  const [brandOverride, setBrandOverride] = useState<BrandCustomizationOverride>({});

  useEffect(() => {
    if (!spec?.session_id || typeof window === "undefined") return;
    try {
      const saved = window.localStorage.getItem(`syntra_brand_${spec.session_id}`);
      if (saved) {
        setBrandOverride(JSON.parse(saved) as BrandCustomizationOverride);
      } else {
        setBrandOverride({});
      }
    } catch {
      setBrandOverride({});
    }
  }, [spec?.session_id]);

  const handleUpdateBrandOverride = useCallback(
    (next: BrandCustomizationOverride) => {
      setBrandOverride(next);
      if (!spec?.session_id || typeof window === "undefined") return;
      try {
        window.localStorage.setItem(`syntra_brand_${spec.session_id}`, JSON.stringify(next));
      } catch {
        // Ignore storage errors
      }
    },
    [spec?.session_id]
  );

  const brandPersona = useMemo(
    () => deriveDatasetBrandPersona(spec, brandOverride),
    [spec, brandOverride]
  );

  const appStyle = useMemo(
    () =>
      ({
        "--gd-panel-frost": `${Math.max(0, Math.min(36, panelFrost))}px`,
        ...(theme === "light" && brandOverride?.themeId
          ? {
              "--gd-primary": brandPersona.palette.accentHex,
              "--gd-coral": brandPersona.palette.accentHex,
              "--gd-teal": brandPersona.palette.accentHex,
              "--gd-focus": brandPersona.palette.accentHex,
            }
          : {}),
      }) as CSSProperties,
    [panelFrost, theme, brandPersona, brandOverride?.themeId]
  );

  return (
    <div className="gd-app" data-theme={theme} ref={root} style={appStyle}>
      <style>{dashboardStyles}</style>
      {backgroundImage && (
        <div
          className="gd-bg-photo"
          style={{ backgroundImage: `url(${backgroundImage})` }}
          aria-hidden="true"
        />
      )}

      <div className="gd-surround">
        <header className="gd-top">
          <div className="gd-brand">
            <span
              className="gd-logo"
              aria-hidden="true"
              style={{
                background: brandOverride?.themeId ? brandPersona.palette.accentHex : "var(--gd-coral)",
                color: "#ffffff",
              }}
            >
              <CrestIcon kind={brandPersona.crestIcon} className="h-4 w-4" />
            </span>
            <div className="min-w-0">
              <strong className="truncate">{spec ? brandPersona.title : workspaceName}</strong>
              <small className="truncate">{spec ? brandPersona.tagline : "Autonomous BI Deck"}</small>
            </div>
          </div>

          <button
            type="button"
            className="gd-ask"
            aria-label={`Ask ${workspaceName} AI or search views`}
            onClick={() => setModal("search")}
          >
            <span className="gd-orb" aria-hidden="true" />
            <span className="gd-prompt" key={view}>
              {current.prompt}
            </span>
            <Search aria-hidden="true" className="gd-ask-search" />
          </button>

          <div className="gd-top-actions">
            {spec && (
              <>
                <button
                  type="button"
                  onClick={() => setDrawer((d) => (d === "repairs" ? null : "repairs"))}
                  className={`inline-flex h-9 shrink-0 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-full border px-3 text-xs font-bold transition ${
                    unresolvedCount > 0
                      ? "border-amber-500/40 bg-amber-500/12 text-amber-800 hover:bg-amber-500/20 dark:text-amber-300"
                      : "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 hover:bg-emerald-500/15 dark:text-emerald-300"
                  }`}
                  title={
                    unresolvedCount > 0
                      ? `${unresolvedCount} open data check(s) require review`
                      : "Inspect data quality, table joins & repairs"
                  }
                >
                  {unresolvedCount > 0 ? (
                    <TriangleAlert className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  ) : (
                    <ShieldCheck className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  )}
                  <span>{unresolvedCount > 0 ? `Repairs (${unresolvedCount})` : "Data Clean"}</span>
                </button>

                <button
                  type="button"
                  onClick={() => setDrawer((d) => (d === "schema" ? null : "schema"))}
                  className="gd-icon-button"
                  aria-label="Open Schema Editor & Engine Diagnostics"
                  title="Schema Editor, Custom KPIs & Execution Ledger"
                >
                  <SlidersHorizontal aria-hidden="true" />
                </button>
              </>
            )}
            {onOpenAccount && (
              <button
                type="button"
                onClick={onOpenAccount}
                className="gd-home-button"
                aria-label="Open account and workspaces"
                title="Account & Saved Workspaces"
              >
                <UserCheck aria-hidden="true" />
                <span className="max-w-[84px] truncate">{authUser ? authUser.display_name : "Account"}</span>
              </button>
            )}
            <Link
              href="/"
              className="gd-home-button"
              aria-label="Go to Home page"
              title="Back to Home"
            >
              <Home aria-hidden="true" />
              <span className="hidden sm:inline">Home</span>
            </Link>
            <button
              title={theme === "light" ? "Switch to dark glass theme" : "Switch to light paper theme"}
              type="button"
              className="gd-icon-button"
              aria-label={theme === "light" ? "Switch to dark theme" : "Switch to light theme"}
              onClick={() => setTheme((t) => (t === "light" ? "dark" : "light"))}
            >
              {theme === "light" ? <Moon aria-hidden="true" /> : <Sun aria-hidden="true" />}
            </button>
          </div>
        </header>

        <div className="gd-stage-wrap">
          <Dock active={active} side select={selectView} />
          <main className="gd-stage">
            <div className="gd-stage-scroll">
              <header className="gd-view-head">
                <div>
                  <h1>{current.label}</h1>
                  <p>{current.description}</p>
                </div>
                <div className="gd-view-actions">
                  {(spec?.date_max ? (
                      <div className="gd-period" role="group" aria-label="Reporting window">
                        {periods.map((item) => {
                          const disabled = item !== "All" && isMutating;
                          return (
                            <button
                              type="button"
                              key={item}
                              disabled={disabled}
                              aria-pressed={item === period}
                              onClick={() => handlePeriodSelect(item)}
                              className="disabled:cursor-not-allowed disabled:opacity-45"
                            >
                              {item}
                            </button>
                          );
                        })}
                      </div>
                    ) : (
                      <div
                        className="gd-period"
                        role="group"
                        aria-label="Reporting window"
                        title="7 days, 30 days, and 90 days filters require a date/timestamp column in your dataset"
                      >
                        <button type="button" aria-pressed="true">
                          All
                        </button>
                        <span className="px-3 text-[11px] font-semibold text-[var(--gd-muted)]">
                          No date column
                        </span>
                      </div>
                    )
                  )}
                  {(view === "command" || view === "metrics") && spec && (
                    <div
                      className="gd-period"
                      role="group"
                      aria-label="Detail mode"
                      title="Executive Summary hides statistical equations and Kitagawa Rate/Mix decompositions"
                    >
                      <button
                        type="button"
                        aria-pressed={executiveMode}
                        onClick={() => setExecutiveMode(true)}
                      >
                        Executive
                      </button>
                      <button
                        type="button"
                        aria-pressed={!executiveMode}
                        onClick={() => setExecutiveMode(false)}
                      >
                        Technical
                      </button>
                    </div>
                  )}
                  {view !== "report" && spec && (
                    <button
                      type="button"
                      className={showDashboardChat ? "gd-primary" : "gd-secondary"}
                      onClick={() => setShowDashboardChat((v) => !v)}
                    >
                      <Sparkles aria-hidden="true" />
                      {showDashboardChat ? "Hide AI Chat" : "AI Chat"}
                    </button>
                  )}
                  <button
                    type="button"
                    className="gd-primary gd-export"
                    onClick={view === "trends" ? downloadTrendsCsv : downloadKpisCsv}
                  >
                    <ArrowDownToLine aria-hidden="true" />
                    Export CSV
                  </button>
                </div>
              </header>

              {spec?.ingest_warnings && spec.ingest_warnings.length > 0 && (
                <div className="mb-3 rounded-xl border border-amber-200 border-l-4 border-l-amber-500 bg-white px-4 py-2.5 text-xs text-slate-800 shadow-[0_1px_2px_rgba(15,23,42,0.04)] dark:border-amber-800/60 dark:border-l-amber-500 dark:bg-zinc-900 dark:text-amber-100">
                  <strong className="font-semibold text-amber-800 dark:text-amber-300">Ingestion Quality Notice:</strong> {spec.ingest_warnings.join(" · ")}
                </div>
              )}

              {spec?.learned_contracts_applied && spec.learned_contracts_applied.length > 0 && (
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-teal-200 border-l-4 border-l-teal-600 bg-white px-4 py-2 text-xs text-slate-800 shadow-[0_1px_2px_rgba(15,23,42,0.04)] dark:border-teal-800/60 dark:border-l-teal-500 dark:bg-zinc-900 dark:text-teal-100">
                  <span>
                    <strong className="font-semibold text-teal-800 dark:text-teal-300">SchemaMemory Transparency:</strong> {spec.learned_contracts_applied.length} saved contract rule(s) auto-applied from prior approvals.
                  </span>
                  <button
                    type="button"
                    onClick={() => setDrawer("schema")}
                    className="cursor-pointer rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-[11px] font-semibold text-slate-700 hover:border-teal-600 hover:text-teal-800 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-200"
                  >
                    Inspect Rules →
                  </button>
                </div>
              )}

              {spec?.auto_cleaned_checks && spec.auto_cleaned_checks.length > 0 && !autoCleanDismissed && (
                <div
                  role="status"
                  className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-200 border-l-4 border-l-emerald-600 bg-white px-4 py-2 text-xs text-slate-800 shadow-[0_1px_2px_rgba(15,23,42,0.04)] dark:border-emerald-800/60 dark:border-l-emerald-500 dark:bg-zinc-900 dark:text-emerald-100"
                >
                  <div className="flex items-center gap-2">
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
                    <span>
                      <strong className="font-semibold text-emerald-800 dark:text-emerald-300">
                        Auto-cleaned {spec.auto_cleaned_checks.length} safe formatting issue(s)
                      </strong>{" "}
                      ({spec.auto_cleaned_checks.slice(0, 2).join("; ")}
                      {spec.auto_cleaned_checks.length > 2 ? ` +${spec.auto_cleaned_checks.length - 2} more` : ""})
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setDrawer("repairs")}
                      className="cursor-pointer rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-[11px] font-semibold text-slate-700 hover:border-teal-600 hover:text-teal-800 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-200"
                    >
                      Inspect
                    </button>
                    {onUndoRepair && (
                      <button
                        type="button"
                        disabled={isMutating}
                        onClick={() => void onUndoRepair()}
                        className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-emerald-600/35 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-bold text-emerald-800 hover:bg-emerald-100 disabled:opacity-50 dark:bg-emerald-950/60 dark:text-emerald-200"
                      >
                        <RotateCcw className="h-3 w-3" />
                        Undo
                      </button>
                    )}
                    <button
                      type="button"
                      aria-label="Dismiss auto-clean notification"
                      onClick={() => setAutoCleanDismissed(true)}
                      className="inline-flex h-5 w-5 cursor-pointer items-center justify-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                </div>
              )}

              {spec && spec.total_rows === 0 && (
                <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-rose-500/35 bg-rose-50/90 px-4 py-3 text-xs text-rose-950 dark:bg-rose-950/40 dark:text-rose-100">
                  <div>
                    <strong>Zero-Row Filter Slice:</strong> Intersecting slicers or the selected reporting window matched 0 records.
                  </div>
                  <button
                    type="button"
                    disabled={isMutating}
                    onClick={async () => {
                      setPeriod("All");
                      if (onResetAllFilters) {
                        await onResetAllFilters();
                      } else {
                        if (onPeriodSlice) await onPeriodSlice(undefined, undefined);
                        if (onSliceDashboard) await onSliceDashboard({});
                      }
                    }}
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-rose-600/35 bg-white px-3 py-1 text-[11px] font-bold text-rose-900 hover:bg-rose-100 disabled:opacity-50"
                  >
                    <RotateCcw className="h-3 w-3" />
                    Reset Filters &amp; Dates
                  </button>
                </div>
              )}

              {(unresolvedCount > 0 || (spec && !spec.is_autonomous)) && (
                <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-200 border-l-4 border-l-amber-500 bg-white px-4 py-2.5 text-xs text-slate-800 shadow-[0_1px_2px_rgba(15,23,42,0.04)] dark:border-amber-800/60 dark:border-l-amber-500 dark:bg-zinc-900 dark:text-amber-100">
                  <div className="flex items-center gap-2.5">
                    <TriangleAlert className="h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" />
                    <span>
                      <strong className="font-semibold text-amber-800 dark:text-amber-300">Unreconciled Data Notice:</strong>{" "}
                      {unresolvedCount > 0
                        ? `${unresolvedCount} open data-quality check(s) (${displayedHitl.find((c) => !c.resolved)?.title ?? "Review required"}). Totals reflect raw records until repaired.`
                        : `Confidence is ${Math.round((spec?.confidence_score ?? confidenceScore ?? 0) * 100)}% (below autonomous 85% gate).`}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {onRepairAll && unresolvedCount > 0 && (
                      <button
                        type="button"
                        disabled={isMutating}
                        onClick={() => void onRepairAll("all_recommended")}
                        className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-teal-700 px-3 py-1 text-[11px] font-bold text-white transition hover:bg-teal-800 disabled:opacity-50"
                      >
                        {isMutating ? <Loader2 className="h-3 w-3 animate-spin" /> : <Sparkles className="h-3 w-3" />}
                        Repair All ({unresolvedCount})
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setDrawer("repairs")}
                      className="cursor-pointer rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-[11px] font-semibold text-slate-800 transition-colors hover:border-teal-600 hover:text-teal-800 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-100"
                    >
                      Review &amp; Repair →
                    </button>
                  </div>
                </div>
              )}

              {repairDiffBanner && (
                <div
                  role="status"
                  className={`mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-4 py-3 text-xs ${
                    repairDiffBanner.isReverted
                      ? "border-slate-500/35 bg-slate-50/90 text-slate-900 dark:bg-slate-900/50 dark:text-slate-100"
                      : "border-emerald-500/35 bg-emerald-50/90 text-emerald-950 dark:bg-emerald-950/40 dark:text-emerald-100"
                  }`}
                >
                  <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2.5">
                    <CheckCircle2
                      className={`h-4 w-4 shrink-0 ${
                        repairDiffBanner.isReverted
                          ? "text-slate-600 dark:text-slate-300"
                          : "text-emerald-600 dark:text-emerald-400"
                      }`}
                    />
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <strong>
                          {repairDiffBanner.isReverted ? "Repair Reverted:" : "Repair Applied:"}{" "}
                          {repairDiffBanner.title}
                        </strong>
                        <span className="rounded-full bg-white/80 px-2 py-0.5 text-[10.5px] font-bold dark:bg-black/30">
                          {repairDiffBanner.confidenceText}
                        </span>
                        <span className="rounded-full bg-white/70 px-2 py-0.5 text-[10.5px] font-semibold dark:bg-black/20">
                          {repairDiffBanner.rowsText}
                        </span>
                      </div>
                      {repairDiffBanner.kpiItems.length > 0 && (
                        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                          {repairDiffBanner.kpiItems.map((item) => (
                            <span
                              key={item.name}
                              className="inline-flex items-center gap-1 rounded-md border border-current/15 bg-white/65 px-2 py-0.5 font-semibold dark:bg-black/25"
                            >
                              <span>{item.name}:</span>
                              <span className="opacity-75">{item.beforeText}</span>
                              <span>→</span>
                              <strong>{item.afterText}</strong>
                              <span
                                className={
                                  item.positive
                                    ? "text-emerald-700 dark:text-emerald-300"
                                    : "text-rose-700 dark:text-rose-300"
                                }
                              >
                                ({item.deltaText})
                              </span>
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    {!repairDiffBanner.isReverted && onUndoRepair && (
                      <button
                        type="button"
                        disabled={isMutating}
                        onClick={() => void onUndoRepair()}
                        className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-emerald-600/35 bg-white/90 px-3 py-1 text-[11px] font-bold text-emerald-900 transition-colors hover:bg-white disabled:opacity-50 dark:bg-emerald-900/50 dark:text-emerald-100"
                      >
                        <RotateCcw className="h-3 w-3" />
                        Undo Repair
                      </button>
                    )}
                    <button
                      type="button"
                      aria-label="Dismiss repair summary"
                      onClick={() =>
                        setDismissedDiffTs(spec?.last_repair_diff?.timestamp ?? null)
                      }
                      className="inline-flex h-6 w-6 cursor-pointer items-center justify-center rounded-full text-current/70 hover:bg-black/10 hover:text-current"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              )}

              {spec && (
                <PipelineJourneyStrip
                  spec={spec}
                  hitlCards={displayedHitl}
                  joins={displayedJoins}
                  currentView={view}
                  onNavigate={selectView}
                  onOpenDrawer={setDrawer}
                />
              )}

              <div>
                <div className="gd-content" ref={content} key={view} data-view={view}>
                {view === "command" && (
                  <CommandView
                    spec={spec}
                    kpis={displayedKpis}
                    hitlCards={displayedHitl}
                    joins={displayedJoins}
                    confidence={confidenceScore}
                    feedRows={feedRows}
                    theme={theme}
                    brandPersona={brandPersona}
                    brandOverride={brandOverride}
                    onUpdateBrandOverride={handleUpdateBrandOverride}
                    activeFilters={activeFilters}
                    onSlice={onSliceDashboard}
                    open={selectView}
                    onOpenDrawer={setDrawer}
                    onAskKpi={askAboutKpi}
                    onShowMath={openKpiReceipt}
                    onShowReceipt={(r) => setModal({ receipt: r })}
                    isMutating={isMutating}
                    executiveMode={executiveMode}
                    onReviewAiProposal={onReviewAiProposal}
                    onRefreshAiProposals={onRefreshAiProposals}
                  />
                )}
                {view === "trends" && (
                  <TrendsView
                    period={period}
                    spec={spec}
                    theme={theme}
                    brandPersona={brandPersona}
                    activeFilters={activeFilters}
                    download={downloadTrendsCsv}
                    onSlice={onSliceDashboard}
                    onShowReceipt={(r) => setModal({ receipt: r })}
                  />
                )}
                {view === "metrics" && (
                  <MetricsView
                    spec={spec}
                    kpis={displayedKpis}
                    theme={theme}
                    brandPersona={brandPersona}
                    executiveMode={executiveMode}
                    activeFilters={activeFilters}
                    onSlice={onSliceDashboard}
                    onAskChart={askAboutChart}
                    onShowMath={openKpiReceipt}
                  />
                )}
                {view === "report" && (
                  <ReportView
                    spec={spec}
                    turns={effectiveTurns}
                    activeContext={liveAskContext}
                    activeFilters={activeFilters}
                    dateRange={dateRange}
                    prefilledQuestion={prefilledAdvisorQ}
                    onClearPrefill={() => setPrefilledAdvisorQ(null)}
                    onClearFocus={() => {
                      setFocusedChart(null);
                      setFocusedKpi(null);
                    }}
                    onSendFeedback={onSendFeedback}
                    onAddTurn={handleAddTurn}
                    onAskAnalyst={onAskAnalyst}
                    getReportUrl={getReportUrl}
                    onShowMath={openKpiReceipt}
                    onShowReceipt={(r) => setModal({ receipt: r })}
                  />
                )}
                </div>
              </div>
            </div>
          </main>
          <Dock active={active} select={selectView} />
        </div>

        {spec && showDashboardChat && view !== "report" && (
          <aside
            aria-label="Dashboard AI Analyst Chat"
            className="fixed bottom-5 right-5 z-50 w-[335px] max-w-[calc(100vw-24px)]"
          >
            <ReportAdvisorPanel
              spec={spec}
              turns={effectiveTurns}
              activeContext={liveAskContext}
              prefilledQuestion={prefilledAdvisorQ}
              onClearPrefill={() => setPrefilledAdvisorQ(null)}
              onClearFocus={() => {
                setFocusedChart(null);
                setFocusedKpi(null);
              }}
              onSendFeedback={onSendFeedback}
              onAddTurn={handleAddTurn}
              onAskAnalyst={onAskAnalyst}
              compact
              onClose={() => setShowDashboardChat(false)}
            />
          </aside>
        )}

        {spec && !showDashboardChat && view !== "report" && (
          <button
            type="button"
            onClick={() => setShowDashboardChat(true)}
            style={{ backgroundColor: "#0f766e", color: "#ffffff" }}
            className="gd-primary fixed bottom-5 right-5 z-40 inline-flex cursor-pointer items-center gap-2 rounded-full px-4 py-2.5 text-xs font-extrabold shadow-[0_12px_28px_-6px_rgba(15,118,110,0.45)] transition-transform hover:scale-105 active:scale-95"
          >
            <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-200" />
            <Sparkles className="h-3.5 w-3.5" />
            <span>Ask Verified</span>
            {effectiveTurns.length > 0 && (
              <span className="rounded-full bg-white/25 px-1.5 py-0.5 text-[10px]">
                {effectiveTurns.length}
              </span>
            )}
          </button>
        )}

        <footer className="gd-footer">
          <span>
            Verified · Autonomous AI Data Analyst · DuckDB + Polars Verified
          </span>
          <span>
            {spec
              ? `Session ${spec.session_id.slice(0, 8)} · ${spec.total_rows.toLocaleString()} rows`
              : "Upload or run a sample workbook above for live telemetry"}
          </span>
        </footer>
      </div>

      {modal === "search" && (
        <CommandAnalystDialog
          workspaceName={workspaceName}
          hasLiveSpec={Boolean(spec)}
          turns={effectiveTurns}
          activeContext={liveAskContext}
          onSendFeedback={onSendFeedback}
          onAddTurn={handleAddTurn}
          select={selectView}
          onAskAnalyst={onAskAnalyst}
          close={() => setModal(null)}
        />
      )}

      {modal === "notifications" && (
        <Dialog title="Integrity & HITL Alerts" close={() => setModal(null)}>
          <div className="gd-quick-list">
            {displayedHitl
              .filter((c) => !c.resolved)
              .map((card) => (
                <button
                  key={card.card_id}
                  type="button"
                  onClick={() => {
                    setDrawer("repairs");
                    setHitlChoice(card.default_choice);
                    setModal({ cardId: card.card_id });
                  }}
                >
                  <TriangleAlert aria-hidden="true" />
                  <div>
                    <strong>{card.title}</strong>
                    <small>{card.description}</small>
                  </div>
                  <ArrowRight aria-hidden="true" />
                </button>
              ))}
            {unresolvedCount === 0 && (
              <p className="gd-empty">All mathematical invariants &amp; row checks verified.</p>
            )}
          </div>
        </Dialog>
      )}

      {activeGovCard && (
        <Dialog key={activeGovCard.id} title={activeGovCard.name} close={() => setModal(null)}>
          <StatusPill status={activeGovCard.status} />
          <p className="gd-work-dialog-description">{activeGovCard.description}</p>
          <dl className="gd-work-facts">
            <div>
              <dt>Module / Table</dt>
              <dd>{activeGovCard.system}</dd>
            </div>
            <div>
              <dt>Action</dt>
              <dd>{activeGovCard.owner}</dd>
            </div>
            <div>
              <dt>Telemetry</dt>
              <dd>{activeGovCard.badge}</dd>
            </div>
          </dl>

          {activeGovCard.hitlCard && !activeGovCard.hitlCard.resolved && onResolveHitl && (
            <div className="space-y-3">
              <div className="grid gap-2">
                {activeGovCard.hitlCard.options.map((opt) => (
                  <label
                    key={opt.id}
                    className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-black/15 p-3 text-xs dark:border-white/15"
                  >
                    <input
                      type="radio"
                      name="hitl-choice"
                      checked={(hitlChoice || activeGovCard.hitlCard?.default_choice) === opt.id}
                      onChange={() => {
                        setHitlChoice(opt.id);
                        setRepairPreview(null);
                      }}
                      className="mt-0.5"
                    />
                    <div>
                      <div className="font-bold">{opt.label}</div>
                      <div className="opacity-75">{opt.description}</div>
                    </div>
                  </label>
                ))}
              </div>

              {repairPreview && (
                <div className="rounded-xl border border-[#0f766e]/30 bg-[#0f766e]/8 p-3 text-xs">
                  <div className="font-bold text-[#0f766e] dark:text-[#14b8a6]">
                    Supervised Repair Diff Preview ({repairPreview.target_table})
                  </div>
                  <div className="mt-1.5 grid grid-cols-3 gap-2 tabular-nums">
                    <div>
                      Rows: <b>{repairPreview.rows_before}</b> → <b>{repairPreview.rows_after}</b> (
                      {repairPreview.row_delta >= 0 ? "+" : ""}
                      {repairPreview.row_delta})
                    </div>
                    <div>
                      Nulls: <b>{repairPreview.nulls_before}</b> → <b>{repairPreview.nulls_after}</b>
                    </div>
                    {repairPreview.kpi_name && (
                      <div>
                        {repairPreview.kpi_name}: <b>{repairPreview.kpi_before}</b> →{" "}
                        <b>{repairPreview.kpi_after}</b>
                      </div>
                    )}
                  </div>
                </div>
              )}

              <div className="flex flex-wrap gap-2">
                {onPreviewRepair && (
                  <button
                    type="button"
                    disabled={previewLoading || isMutating}
                    className="gd-secondary"
                    onClick={async () => {
                      setPreviewLoading(true);
                      try {
                        const chosen = hitlChoice || activeGovCard.hitlCard!.default_choice;
                        const prev = await onPreviewRepair(activeGovCard.hitlCard!.card_id, chosen);
                        setRepairPreview(prev);
                      } finally {
                        setPreviewLoading(false);
                      }
                    }}
                  >
                    {previewLoading ? <Loader2 className="animate-spin" /> : <Eye />}
                    Preview Impact
                  </button>
                )}
                <button
                  type="button"
                  disabled={isMutating}
                  className="gd-primary"
                  onClick={async () => {
                    const chosen = hitlChoice || activeGovCard.hitlCard!.default_choice;
                    await onResolveHitl(activeGovCard.hitlCard!.card_id, chosen);
                    setRepairPreview(null);
                    setModal(null);
                  }}
                >
                  {isMutating ? <Loader2 className="animate-spin" /> : <CheckCircle2 />}
                  Apply &amp; Recompute KPIs
                </button>
              </div>
            </div>
          )}
        </Dialog>
      )}

      {activeReceipt && (
        <Dialog
          title={`Verified Receipt · ${activeReceipt.title}`}
          close={() => setModal(null)}
        >
          <div className="space-y-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--gd-line)] bg-[var(--gd-inner)] p-3">
              <div>
                <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-[var(--gd-muted)]">
                  <ReceiptText className="h-3.5 w-3.5 text-[#0f766e]" aria-hidden="true" />
                  Verified Output
                  {activeReceipt.provenance?.receipt_id && (
                    <span className="rounded bg-[var(--gd-card)] px-1.5 py-0.5 font-mono text-[9.5px] text-[var(--gd-ink)]">
                      {activeReceipt.provenance.receipt_id}
                    </span>
                  )}
                </div>
                <strong className="mt-0.5 block text-lg font-extrabold tabular-nums text-[var(--gd-ink)]">
                  {activeReceipt.valueFormatted}
                </strong>
              </div>
              <span className="rounded-full border border-[var(--gd-line)] bg-[var(--gd-card)] px-2.5 py-0.5 text-[10.5px] font-bold text-[var(--gd-ink)]">
                {activeReceipt.badge}
                {activeReceipt.provenance?.confidence_state
                  ? ` · ${activeReceipt.provenance.confidence_state}`
                  : ""}
              </span>
            </div>

            {activeReceipt.provenance ? (
              <dl className="gd-work-facts">
                <div>
                  <dt>Formula</dt>
                  <dd className="font-mono text-[11px]">{activeReceipt.provenance.formula}</dd>
                </div>
                <div>
                  <dt>Rows Evaluated</dt>
                  <dd className="tabular-nums">
                    {activeReceipt.provenance.rows_used.toLocaleString()} row(s)
                  </dd>
                </div>
                <div>
                  <dt>Date Window</dt>
                  <dd>{activeReceipt.provenance.date_window}</dd>
                </div>
                <div>
                  <dt>Source Columns</dt>
                  <dd>{activeReceipt.provenance.source_columns.join(", ") || "—"}</dd>
                </div>
                <div>
                  <dt>Active Filters</dt>
                  <dd>
                    {Object.keys(activeReceipt.provenance.active_filters || {}).length > 0
                      ? Object.entries(activeReceipt.provenance.active_filters)
                          .map(([k, vals]) => `${k}=${vals.join(",")}`)
                          .join("; ")
                      : "All records (no filter slice)"}
                  </dd>
                </div>
                <div>
                  <dt>Applied Repairs</dt>
                  <dd>
                    {activeReceipt.provenance.applied_repairs.length > 0
                      ? activeReceipt.provenance.applied_repairs.join("; ")
                      : "None applied yet"}
                  </dd>
                </div>
              </dl>
            ) : (
              <p className="text-[var(--gd-muted)]">
                Deterministic audit badge: <b>{activeReceipt.badge}</b>
              </p>
            )}

            {activeReceipt.provenance?.sql_preview && (
              <div>
                <div className="mb-1 flex items-center justify-between gap-2">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-[var(--gd-muted)]">
                    Reproducible DuckDB Query / Method
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      const sql = activeReceipt.provenance?.sql_preview;
                      if (sql && typeof navigator !== "undefined" && navigator.clipboard) {
                        void navigator.clipboard.writeText(sql);
                        showToast("Receipt SQL copied to clipboard");
                      }
                    }}
                    className="cursor-pointer rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] px-2.5 py-0.5 text-[10px] font-bold text-[var(--gd-ink)] hover:border-[var(--gd-primary)]"
                  >
                    Copy SQL
                  </button>
                </div>
                <pre className="overflow-x-auto rounded-lg bg-black/85 p-2.5 text-[11px] text-emerald-300">
                  <code>{activeReceipt.provenance.sql_preview}</code>
                </pre>
              </div>
            )}
          </div>
        </Dialog>
      )}

      {drawer && (
        <div
          className="fixed inset-0 z-40 flex justify-end bg-black/35 backdrop-blur-[2px]"
          onClick={() => setDrawer(null)}
        >
          <aside
            aria-label={drawer === "repairs" ? "Integrity & Repairs Drawer" : "Schema & Engine Drawer"}
            onClick={(e) => e.stopPropagation()}
            className="flex h-full w-full max-w-4xl flex-col overflow-hidden border-l border-[var(--gd-line)] bg-[var(--gd-frame)] shadow-2xl"
          >
            <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--gd-line)] bg-[var(--gd-card)] px-5 py-4">
              <div className="min-w-0">
                <h2 className="text-base font-bold text-[var(--gd-ink)]">
                  {drawer === "repairs" ? "Data Quality, Joins & Supervised Repairs" : "Schema Editor, Custom KPIs & Engine Diagnostics"}
                </h2>
                <p className="text-xs text-[var(--gd-muted)]">
                  {drawer === "repairs"
                    ? "Preview impact and resolve critical data blockers without leaving your dashboard"
                    : "Edit column semantic roles, define custom KPI formulas, and export data contracts"}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {drawer === "repairs" && onRepairAll && unresolvedCount > 0 && (
                  <button
                    type="button"
                    disabled={isMutating}
                    onClick={() => void onRepairAll("all_recommended")}
                    className="gd-primary"
                  >
                    {isMutating ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Sparkles aria-hidden="true" />}
                    Repair All ({unresolvedCount})
                  </button>
                )}
                {drawer === "repairs" && onResolveSafeFormatting && displayedHitl.some(
                  (c) =>
                    !c.resolved &&
                    ["normalize_casing", "normalize_booleans", "clean_sentinels"].includes(c.repair_action || "")
                ) && (
                  <button
                    type="button"
                    disabled={isMutating}
                    onClick={() => void onResolveSafeFormatting()}
                    className="gd-secondary"
                  >
                    <Sparkles aria-hidden="true" />
                    Safe Formatting Only
                  </button>
                )}
                {drawer === "repairs" && onUndoRepair && (spec?.version_count ?? 0) > 0 && (
                  <button
                    type="button"
                    disabled={isMutating}
                    onClick={() => void onUndoRepair()}
                    className="gd-secondary"
                  >
                    <RotateCcw aria-hidden="true" />
                    Undo Last
                  </button>
                )}
                {drawer === "repairs" && (
                  <button
                    type="button"
                    onClick={downloadGovernanceCsv}
                    className="gd-secondary"
                  >
                    <ArrowDownToLine aria-hidden="true" />
                    Export Log
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setDrawer(null)}
                  className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-full border border-[var(--gd-line)] bg-[var(--gd-inner)] text-[var(--gd-ink)] hover:border-[var(--gd-primary)]"
                  aria-label="Close drawer"
                >
                  <X className="h-4 w-4" aria-hidden="true" />
                </button>
              </div>
            </header>
            <div className="flex-1 overflow-y-auto p-5">
              {drawer === "repairs" ? (
                <OperationsView
                  spec={spec}
                  cards={governanceCards}
                  joins={displayedJoins}
                  inspectCard={(card) => {
                    setHitlChoice(card.hitlCard?.default_choice || "");
                    setRepairPreview(null);
                    setModal({ cardId: card.id });
                  }}
                />
              ) : (
                <WorkbenchView
                  spec={spec}
                  isMutating={isMutating}
                  onUndoRepair={onUndoRepair}
                  onOverrideSchema={onOverrideSchema}
                />
              )}
            </div>
          </aside>
        </div>
      )}

      {toastMsg && (
        <div
          role="status"
          aria-live="polite"
          className="fixed bottom-5 left-1/2 z-50 -translate-x-1/2 rounded-full border border-[var(--gd-rim)] bg-[#171717] px-4 py-2 text-xs font-semibold text-white shadow-xl"
        >
          {toastMsg}
        </div>
      )}
    </div>
  );
}

export default GlassyDashboard;
