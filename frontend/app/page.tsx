"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { useAnalysisStream } from "@/hooks/useAnalysisStream";
import { OmniSourceLauncher } from "@/components/OmniSourceLauncher";
import { CoreHero } from "@/components/ui/syntra-hero";

export default function LandingPage() {
  const router = useRouter();
  const [objective, setObjective] = useState("");
  const [lastOpts, setLastOpts] = useState<{
    files?: File[];
    url?: string;
    sample?: string;
  } | null>(null);
  const {
    stage,
    error,
    ingestionInfo,
    schemaInfo,
    confidenceScore,
    spec,
    startAnalysis,
    previewIngestion,
  } = useAnalysisStream();

  const launchAndNavigate = async (opts: {
    files?: File[];
    url?: string;
    sample?: string;
  }) => {
    setLastOpts(opts);
    const newSessionId = await startAnalysis({
      ...opts,
      objective,
      autonomyMode: "autonomous_supervised",
    });
    if (newSessionId) {
      router.push(`/results/${newSessionId}`);
    }
  };

  const scrollToWorkspace = () => {
    document.getElementById("workspace")?.scrollIntoView({ behavior: "smooth" });
  };

  return (
    <>
      <CoreHero
        confidenceScore={spec?.confidence_score ?? confidenceScore}
        onPrimaryAction={scrollToWorkspace}
        onSecondaryAction={() => {
          scrollToWorkspace();
          void launchAndNavigate({ sample: "pasted_orders" });
        }}
      />

      <section
        id="workspace"
        className="border-t border-[#d9d6d0]/70 bg-[#f8f7f3] py-12 pb-20 text-[#171717]"
      >
        <div className="mx-auto max-w-7xl space-y-4 px-4 sm:px-6 lg:px-8">
          <OmniSourceLauncher
            stage={stage}
            domain={spec?.domain || schemaInfo?.domain}
            confidenceScore={spec?.confidence_score ?? confidenceScore}
            totalRows={spec?.total_rows ?? ingestionInfo?.total_rows}
            tableCount={
              spec
                ? Object.keys(spec.table_row_counts).length
                : ingestionInfo
                ? Object.keys(ingestionInfo.tables).length
                : undefined
            }
            objective={objective}
            onObjectiveChange={setObjective}
            onLaunchFiles={(files) => {
              void launchAndNavigate({ files });
            }}
            onLaunchUrl={(url) => {
              void launchAndNavigate({ url });
            }}
            onLaunchSample={(sample) => {
              void launchAndNavigate({ sample });
            }}
            onPreviewSource={previewIngestion}
          />

          {error && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-red-300/80 bg-red-50/90 px-4 py-3 text-sm text-red-800 shadow-[0_1px_2px_rgb(60_50_40/0.04)]">
              <span>{error}</span>
              {lastOpts && (
                <button
                  type="button"
                  onClick={() => void launchAndNavigate(lastOpts)}
                  className="cursor-pointer rounded-full border border-red-400/60 bg-white px-3.5 py-1 text-xs font-semibold text-red-900 hover:bg-red-100"
                >
                  Retry Stream
                </button>
              )}
            </div>
          )}
        </div>
      </section>
    </>
  );
}
