"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { useAnalysisStream } from "@/hooks/useAnalysisStream";
import { OmniSourceLauncher } from "@/components/OmniSourceLauncher";
import { CoreHero } from "@/components/ui/syntra-hero";
import { AccountModal } from "@/components/AccountModal";

export default function LandingPage() {
  const router = useRouter();
  const [objective, setObjective] = useState("");
  const [accountOpen, setAccountOpen] = useState(false);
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
    benchmark,
    authUser,
    workspaces,
    registerUser,
    loginUser,
    logoutUser,
    deleteWorkspace,
    deleteAccount,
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
        benchmark={spec?.benchmark_summary ?? benchmark}
        authUser={authUser}
        onOpenAuth={() => setAccountOpen(true)}
        onPrimaryAction={scrollToWorkspace}
        onSecondaryAction={() => {
          scrollToWorkspace();
          void launchAndNavigate({ sample: "pasted_orders" });
        }}
      />

      <section
        id="workspace"
        className="flex min-h-[100dvh] w-full flex-col overflow-x-clip border-t border-[#e2e8f0] bg-[#f8fafc] py-6 text-[#0f172a] sm:py-8 lg:py-10"
      >
        <div className="flex w-full flex-1 flex-col gap-4 px-5 sm:px-8 lg:px-14">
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

      <AccountModal
        open={accountOpen}
        onClose={() => setAccountOpen(false)}
        authUser={authUser}
        workspaces={workspaces}
        onRegister={registerUser}
        onLogin={loginUser}
        onLogout={logoutUser}
        onOpenWorkspace={(id) => router.push(`/results/${id}`)}
        onDeleteWorkspace={deleteWorkspace}
        onDeleteAccount={deleteAccount}
      />
    </>
  );
}
