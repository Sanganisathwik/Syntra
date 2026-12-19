"use client";

import { useState, useCallback } from "react";
import { buildReportExportUrl } from "@/lib/dashboard-helpers";
import type {
  AIProposalDecisionPayload,
  AnalystAskResponse,
  AnalystRoleId,
  AskContextPayload,
  DashboardSpec,
  HeroKPI,
  HITLCardSpec,
  IngestPreviewResponse,
  JoinEdgeSpec,
  RepairPreview,
  SchemaOverridePayload,
  StreamStage,
} from "@/lib/types";

const DEFAULT_API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export function useAnalysisStream(apiBaseUrl: string = DEFAULT_API_BASE) {
  const [stage, setStage] = useState<StreamStage>("idle");
  const [error, setError] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [ingestionInfo, setIngestionInfo] = useState<{
    tabs: string[];
    total_rows: number;
    tables: Record<string, number>;
  } | null>(null);
  const [schemaInfo, setSchemaInfo] = useState<{
    domain: string;
    domain_confidence: number;
    join_topology: JoinEdgeSpec[];
  } | null>(null);
  const [partialKpis, setPartialKpis] = useState<HeroKPI[]>([]);
  const [partialHitl, setPartialHitl] = useState<HITLCardSpec[]>([]);
  const [confidenceScore, setConfidenceScore] = useState<number>(1.0);
  const [spec, setSpec] = useState<DashboardSpec | null>(null);
  const [isMutating, setIsMutating] = useState(false);

  const startAnalysis = useCallback(
    async (opts: {
      files?: File[];
      url?: string;
      sample?: string;
      objective?: string;
      autonomyMode?: string;
    }): Promise<string | null> => {
      setStage("stage_ingestion");
      setError(null);
      setSpec(null);
      setPartialKpis([]);
      setPartialHitl([]);
      setIngestionInfo(null);
      setSchemaInfo(null);
      let completedSessionId: string | null = null;

      try {
        const formData = new FormData();
        if (opts.files && opts.files.length > 0) {
          opts.files.forEach((f) => formData.append("files", f));
        } else if (opts.url) {
          formData.append("url", opts.url);
        } else if (opts.sample) {
          formData.append("sample", opts.sample);
        }
        if (opts.objective?.trim()) {
          formData.append("objective", opts.objective.trim());
        }
        if (opts.autonomyMode) {
          formData.append("autonomy_mode", opts.autonomyMode);
        }

        const response = await fetch(`${apiBaseUrl}/api/v1/analyze/stream`, {
          method: "POST",
          body: formData,
        });

        if (!response.ok || !response.body) {
          let detail = `Stream request failed (${response.status})`;
          try {
            const bodyText = await response.text();
            if (bodyText) {
              const parsed = JSON.parse(bodyText);
              if (parsed?.detail) detail = String(parsed.detail);
            }
          } catch {
            // Keep default HTTP message
          }
          throw new Error(detail);
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });

          const blocks = buffer.split(/\r?\n\r?\n/);
          buffer = blocks.pop() || "";

          for (const block of blocks) {
            if (!block.trim()) continue;
            let eventName = "message";
            const dataLines: string[] = [];

            for (const line of block.split(/\r?\n/)) {
              if (line.startsWith("event:")) {
                eventName = line.slice(6).trim();
              } else if (line.startsWith("data:")) {
                dataLines.push(line.slice(5).trim());
              }
            }

            if (dataLines.length === 0) continue;
            const payload = JSON.parse(dataLines.join("\n"));

            if (eventName === "stage_ingestion") {
              setStage("stage_ingestion");
              setSessionId(payload.session_id);
              setIngestionInfo(payload);
            } else if (eventName === "stage_schema") {
              setStage("stage_schema");
              setSchemaInfo(payload);
            } else if (eventName === "stage_kpis") {
              setStage("stage_kpis");
              setConfidenceScore(payload.confidence_score);
              setPartialKpis(payload.hero_kpis || []);
              setPartialHitl(payload.hitl_cards || []);
            } else if (eventName === "stage_complete") {
              completedSessionId = payload.session_id || null;
              setStage("stage_complete");
              setSpec(payload as DashboardSpec);
              setSessionId(payload.session_id);
              setConfidenceScore(payload.confidence_score);
              setPartialKpis(payload.hero_kpis || []);
              setPartialHitl(payload.hitl_cards || []);
              try {
                window.sessionStorage.setItem(
                  `nexus_spec_${payload.session_id}`,
                  JSON.stringify(payload)
                );
              } catch {
                // Ignore storage quota errors
              }
            } else if (eventName === "error") {
              setStage("error");
              setError(payload.detail || "Unknown streaming error");
            }
          }
        }
        if (!completedSessionId) {
          throw new Error(
            "Analysis stream ended unexpectedly before completion. Click Retry Stream to resume."
          );
        }
        return completedSessionId;
      } catch (err: unknown) {
        setStage("error");
        setError(err instanceof Error ? err.message : "Failed to stream analysis");
        return null;
      }
    },
    [apiBaseUrl]
  );

  const resolveHitlCard = useCallback(
    async (cardId: string, choiceId: string) => {
      const targetId = spec?.session_id || sessionId;
      if (!targetId) return;
      setIsMutating(true);
      try {
        const res = await fetch(
          `${apiBaseUrl}/api/v1/session/${targetId}/resolve`,
          {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ card_id: cardId, choice_id: choiceId }),
          }
        );
        if (!res.ok) throw new Error(`Resolve failed (${res.status})`);
        const updated: DashboardSpec = await res.json();
        setSpec(updated);
        setConfidenceScore(updated.confidence_score);
        setPartialKpis(updated.hero_kpis);
        setPartialHitl(updated.hitl_cards);
        try {
          window.sessionStorage.setItem(
            `nexus_spec_${updated.session_id}`,
            JSON.stringify(updated)
          );
        } catch {
          // Ignore storage quota errors
        }
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to apply HITL resolution");
      } finally {
        setIsMutating(false);
      }
    },
    [apiBaseUrl, sessionId, spec?.session_id]
  );

  const sliceDashboard = useCallback(
    async (params: {
      table_name?: string;
      start_date?: string;
      end_date?: string;
      filters?: Record<string, string[]>;
    }) => {
      const targetId = spec?.session_id || sessionId;
      if (!targetId) return;
      setIsMutating(true);
      try {
        const res = await fetch(
          `${apiBaseUrl}/api/v1/session/${targetId}/slice`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(params),
          }
        );
        if (!res.ok) throw new Error(`Slice failed (${res.status})`);
        const sliced: DashboardSpec = await res.json();
        setSpec(sliced);
        setPartialKpis(sliced.hero_kpis);
        try {
          window.sessionStorage.setItem(
            `nexus_spec_${sliced.session_id}`,
            JSON.stringify(sliced)
          );
        } catch {
          // Ignore storage quota errors
        }
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to slice dashboard");
      } finally {
        setIsMutating(false);
      }
    },
    [apiBaseUrl, sessionId, spec?.session_id]
  );

  const previewRepair = useCallback(
    async (cardId: string, choiceId: string): Promise<RepairPreview | null> => {
      const targetId = spec?.session_id || sessionId;
      if (!targetId) return null;
      const res = await fetch(`${apiBaseUrl}/api/v1/session/${targetId}/preview-repair`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ card_id: cardId, choice_id: choiceId }),
      });
      if (!res.ok) return null;
      return (await res.json()) as RepairPreview;
    },
    [apiBaseUrl, sessionId, spec?.session_id]
  );

  const undoRepair = useCallback(async () => {
    const targetId = spec?.session_id || sessionId;
    if (!targetId) return;
    setIsMutating(true);
    try {
      const res = await fetch(`${apiBaseUrl}/api/v1/session/${targetId}/undo`, {
        method: "POST",
      });
      if (!res.ok) throw new Error(`Undo failed (${res.status})`);
      const reverted: DashboardSpec = await res.json();
      setSpec(reverted);
      setConfidenceScore(reverted.confidence_score);
      setPartialKpis(reverted.hero_kpis);
      setPartialHitl(reverted.hitl_cards);
      try {
        window.sessionStorage.setItem(
          `nexus_spec_${reverted.session_id}`,
          JSON.stringify(reverted)
        );
      } catch {
        // Ignore storage quota errors
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to undo repair");
    } finally {
      setIsMutating(false);
    }
  }, [apiBaseUrl, sessionId, spec?.session_id]);

  const [conversationTurns, setConversationTurns] = useState<AnalystAskResponse[]>([]);

  const loadConversation = useCallback(
    async (targetSessionId: string): Promise<AnalystAskResponse[]> => {
      if (!targetSessionId) return [];
      try {
        const res = await fetch(`${apiBaseUrl}/api/v1/session/${targetSessionId}/conversation`);
        if (!res.ok) return [];
        const data = (await res.json()) as { turns?: AnalystAskResponse[] };
        const turns = data.turns || [];
        setConversationTurns(turns);
        return turns;
      } catch {
        return [];
      }
    },
    [apiBaseUrl]
  );

  const sendFeedback = useCallback(
    async (turnId: string, rating: "up" | "down") => {
      const targetId = spec?.session_id || sessionId;
      if (!targetId || !turnId) return;
      setConversationTurns((prev) =>
        prev.map((t) => (t.turn_id === turnId ? { ...t, feedback: { rating } } : t))
      );
      try {
        await fetch(`${apiBaseUrl}/api/v1/session/${targetId}/feedback`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ turn_id: turnId, rating }),
        });
      } catch {
        // Non-blocking feedback logging
      }
    },
    [apiBaseUrl, sessionId, spec?.session_id]
  );

  const askAnalyst = useCallback(
    async (
      question: string,
      role: AnalystRoleId = "executive_advisor",
      history: { question: string; duckdb_sql?: string }[] = [],
      context?: AskContextPayload
    ): Promise<AnalystAskResponse | null> => {
      const targetId = spec?.session_id || sessionId;
      if (!targetId) return null;
      const res = await fetch(`${apiBaseUrl}/api/v1/session/${targetId}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question,
          role,
          history,
          active_filters: context?.active_filters || {},
          start_date: context?.start_date,
          end_date: context?.end_date,
          selected_chart: context?.selected_chart || null,
          selected_kpi: context?.selected_kpi || null,
        }),
      });
      if (!res.ok) {
        const msg = await res.text();
        throw new Error(msg || `Ask failed (${res.status})`);
      }
      const turn = (await res.json()) as AnalystAskResponse;
      setConversationTurns((prev) => [...prev, turn]);
      return turn;
    },
    [apiBaseUrl, sessionId, spec?.session_id]
  );

  const getReportUrl = useCallback(
    (
      format: "markdown" | "xlsx" | "json" = "markdown",
      filters?: Record<string, string[]>,
      dateRange?: { start_date?: string; end_date?: string }
    ) => {
      const targetId = spec?.session_id || sessionId || "";
      return buildReportExportUrl(apiBaseUrl, targetId, format, filters, dateRange);
    },
    [apiBaseUrl, sessionId, spec?.session_id]
  );

  const previewIngestion = useCallback(
    async (opts: { files?: File[]; url?: string; sample?: string }): Promise<IngestPreviewResponse> => {
      const formData = new FormData();
      if (opts.files && opts.files.length > 0) {
        opts.files.forEach((f) => formData.append("files", f));
      }
      if (opts.url) formData.append("url", opts.url);
      if (opts.sample) formData.append("sample", opts.sample);

      const res = await fetch(`${apiBaseUrl}/api/v1/ingest/preview`, {
        method: "POST",
        body: formData,
      });
      if (!res.ok) {
        const msg = await res.text();
        throw new Error(msg || `Ingestion preview failed (${res.status})`);
      }
      return (await res.json()) as IngestPreviewResponse;
    },
    [apiBaseUrl]
  );

  const overrideSchema = useCallback(
    async (payload: SchemaOverridePayload): Promise<DashboardSpec | null> => {
      const targetId = spec?.session_id || sessionId;
      if (!targetId) return null;
      setIsMutating(true);
      setError(null);
      try {
        const res = await fetch(`${apiBaseUrl}/api/v1/session/${targetId}/override-schema`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        if (!res.ok) {
          const msg = await res.text();
          throw new Error(msg || `Schema override failed (${res.status})`);
        }
        const updated = (await res.json()) as DashboardSpec;
        setSpec(updated);
        setConfidenceScore(updated.confidence_score);
        setPartialKpis(updated.hero_kpis || []);
        setPartialHitl(updated.hitl_cards || []);
        try {
          window.sessionStorage.setItem(
            `nexus_spec_${updated.session_id}`,
            JSON.stringify(updated)
          );
        } catch {
          // Ignore storage quota errors
        }
        return updated;
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to update schema override");
      return null;
      } finally {
        setIsMutating(false);
      }
    },
    [apiBaseUrl, sessionId, spec?.session_id]
  );

  const reviewAiProposal = useCallback(
    async (payload: AIProposalDecisionPayload): Promise<DashboardSpec | null> => {
      const targetId = spec?.session_id || sessionId;
      if (!targetId) return null;
      setIsMutating(true);
      setError(null);
      try {
        const res = await fetch(`${apiBaseUrl}/api/v1/session/${targetId}/ai-proposals`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        if (!res.ok) {
          const msg = await res.text();
          throw new Error(msg || `AI proposal update failed (${res.status})`);
        }
        const updated = (await res.json()) as DashboardSpec;
        setSpec(updated);
        setConfidenceScore(updated.confidence_score);
        setPartialKpis(updated.hero_kpis || []);
        setPartialHitl(updated.hitl_cards || []);
        try {
          window.sessionStorage.setItem(
            `nexus_spec_${updated.session_id}`,
            JSON.stringify(updated)
          );
        } catch {
          // Ignore storage quota errors
        }
        return updated;
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to apply AI proposal");
        return null;
      } finally {
        setIsMutating(false);
      }
    },
    [apiBaseUrl, sessionId, spec?.session_id]
  );

  const refreshAiProposals = useCallback(async (): Promise<DashboardSpec | null> => {
    const targetId = spec?.session_id || sessionId;
    if (!targetId) return null;
    setIsMutating(true);
    setError(null);
    try {
      const res = await fetch(`${apiBaseUrl}/api/v1/session/${targetId}/ai-proposals/refresh`, {
        method: "POST",
      });
      if (!res.ok) {
        throw new Error(`Refresh proposals failed (${res.status})`);
      }
      const updated = (await res.json()) as DashboardSpec;
      setSpec(updated);
      try {
        window.sessionStorage.setItem(
          `nexus_spec_${updated.session_id}`,
          JSON.stringify(updated)
        );
      } catch {
        // Ignore storage quota errors
      }
      return updated;
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to fetch Gemini suggestions");
      return null;
    } finally {
      setIsMutating(false);
    }
  }, [apiBaseUrl, sessionId, spec?.session_id]);

  const loadSession = useCallback(
    async (targetSessionId: string) => {
      if (!targetSessionId) return;
      setSessionId(targetSessionId);
      setError(null);
      let hadCache = false;

      try {
        const cached = window.sessionStorage.getItem(`nexus_spec_${targetSessionId}`);
        if (cached) {
          const parsed = JSON.parse(cached) as DashboardSpec;
          setSpec(parsed);
          setConfidenceScore(parsed.confidence_score);
          setPartialKpis(parsed.hero_kpis || []);
          setPartialHitl(parsed.hitl_cards || []);
          setStage("stage_complete");
          hadCache = true;
        }
      } catch {
        // Ignore invalid cache
      }

      try {
        const res = await fetch(`${apiBaseUrl}/api/v1/session/${targetSessionId}`);
        if (!res.ok) {
          if (res.status === 404) {
            throw new Error(
              `Session '${targetSessionId}' expired or was not found (404). Sessions expire after 1 hour of inactivity — re-upload your file or run a sample workbook.`
            );
          }
          throw new Error(`Session '${targetSessionId}' unavailable (${res.status})`);
        }
        const liveSpec = (await res.json()) as DashboardSpec;
        setSpec(liveSpec);
        setConfidenceScore(liveSpec.confidence_score);
        setPartialKpis(liveSpec.hero_kpis || []);
        setPartialHitl(liveSpec.hitl_cards || []);
        setStage("stage_complete");
        try {
          window.sessionStorage.setItem(
            `nexus_spec_${liveSpec.session_id}`,
            JSON.stringify(liveSpec)
          );
        } catch {
          // Ignore storage quota errors
        }
      } catch (err: unknown) {
        if (!hadCache) {
          setError(err instanceof Error ? err.message : "Failed to load analysis session");
        }
      }
    },
    [apiBaseUrl]
  );

  return {
    stage,
    error,
    sessionId,
    ingestionInfo,
    schemaInfo,
    partialKpis,
    partialHitl,
    confidenceScore,
    spec,
    isMutating,
    startAnalysis,
    previewIngestion,
    overrideSchema,
    reviewAiProposal,
    refreshAiProposals,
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
  };
}
