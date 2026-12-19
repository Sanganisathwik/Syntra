"use client";

import * as React from "react";

export type TypewriterPhase = "typing" | "holding" | "deleting" | "gap";

export interface UseTypewriterOptions {
  typeMs?: number;
  deleteMs?: number;
  holdMs?: number;
  gapMs?: number;
  enabled?: boolean;
}

export function useTypewriter(
  prompts: string[],
  options: UseTypewriterOptions = {}
): { text: string; phase: TypewriterPhase } {
  const {
    typeMs = 48,
    deleteMs = 14,
    holdMs = 3400,
    gapMs = 900,
    enabled = true,
  } = options;

  const [promptIdx, setPromptIdx] = React.useState(0);
  const [charIdx, setCharIdx] = React.useState(0);
  const [phase, setPhase] = React.useState<TypewriterPhase>("typing");

  const activeList = prompts.length > 0 ? prompts : [""];
  const currentPrompt = activeList[promptIdx % activeList.length] ?? "";

  React.useEffect(() => {
    if (!enabled) return;

    let timer: ReturnType<typeof setTimeout>;
    if (phase === "typing") {
      if (charIdx < currentPrompt.length) {
        timer = setTimeout(() => setCharIdx((c) => c + 1), typeMs);
      } else {
        timer = setTimeout(() => setPhase("holding"), holdMs);
      }
    } else if (phase === "holding") {
      timer = setTimeout(() => setPhase("deleting"), 250);
    } else if (phase === "deleting") {
      if (charIdx > 0) {
        timer = setTimeout(() => setCharIdx((c) => c - 1), deleteMs);
      } else {
        timer = setTimeout(() => {
          setPromptIdx((idx) => (idx + 1) % activeList.length);
          setPhase("gap");
        }, gapMs);
      }
    } else {
      timer = setTimeout(() => setPhase("typing"), 120);
    }

    return () => clearTimeout(timer);
  }, [enabled, phase, charIdx, currentPrompt, activeList.length, typeMs, deleteMs, holdMs, gapMs]);

  return {
    text: enabled ? currentPrompt.slice(0, charIdx) : "",
    phase,
  };
}
