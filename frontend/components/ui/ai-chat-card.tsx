"use client";

import * as React from "react";
import { motion, useInView } from "motion/react";
import { ArrowUp, Loader2, MessageCircleDashed, Plus, RefreshCw } from "lucide-react";

import { cn } from "@/lib/utils";
import { useTypewriter } from "@/components/ui/ai-chat-card-utils/use-typewriter";

export interface AIChatCardProps {
  title?: string;
  subtitle?: string;
  greeting?: string;
  prompt?: React.ReactNode;
  /** Prompts the composer types out on a loop. */
  prompts?: string[];
  /** Turn the prompt-typing animation off. */
  autoType?: boolean;
  placeholder?: string;
  icon?: React.ReactNode;
  onSend?: (message: string) => void;
  onReset?: () => void;
  onAttach?: () => void;
  className?: string;
  /** Live conversation integration slots for SYNTRA dashboard & report views. */
  hasMessages?: boolean;
  messagesContent?: React.ReactNode;
  headerRight?: React.ReactNode;
  topBanner?: React.ReactNode;
  quickChips?: React.ReactNode;
  disabled?: boolean;
  isLoading?: boolean;
  externalDraft?: string | null;
  onExternalDraftConsumed?: () => void;
  /** Highlights the chatbot visually apart from static dashboard cards. */
  accented?: boolean;
  statusBadge?: string;
  compact?: boolean;
}

const DEFAULT_PROMPTS = [
  "If I continue with the same flow, how many days will it take to hit 10 million?",
  "Which is my weakest market right now?",
  "What is my highest sold product?",
  "Give me the 30-second executive takeaway",
];

export function AIChatCard({
  title = "New Chat",
  subtitle = "How can I help you today?",
  greeting = "Morning, Analyst!",
  prompt = "Ask anything about trends, targets, weakest segments, or next steps",
  prompts = DEFAULT_PROMPTS,
  autoType = true,
  placeholder = "Ask anything…",
  icon,
  onSend,
  onReset,
  onAttach,
  className,
  hasMessages = false,
  messagesContent,
  headerRight,
  topBanner,
  quickChips,
  disabled = false,
  isLoading = false,
  externalDraft,
  onExternalDraftConsumed,
  accented = true,
  statusBadge = "Live AI",
  compact = false,
}: AIChatCardProps) {
  const rootRef = React.useRef<HTMLDivElement>(null);
  const textareaRef = React.useRef<HTMLTextAreaElement>(null);
  const inView = useInView(rootRef, { margin: "-10% 0px" });

  const [userActive, setUserActive] = React.useState(false);
  const [userMessage, setUserMessage] = React.useState("");
  const [spins, setSpins] = React.useState(0);

  React.useEffect(() => {
    if (externalDraft) {
      setUserActive(true);
      setUserMessage(externalDraft);
      onExternalDraftConsumed?.();
      requestAnimationFrame(() => textareaRef.current?.focus());
    }
  }, [externalDraft, onExternalDraftConsumed]);

  const { text: typedMessage, phase } = useTypewriter(prompts, {
    typeMs: 42,
    deleteMs: 14,
    holdMs: 3000,
    gapMs: 700,
    enabled: autoType && inView && !userActive && !hasMessages,
  });

  const message = userActive || !autoType || hasMessages ? userMessage : typedMessage;

  const takeOver = () => {
    if (userActive || !autoType) return;
    setUserMessage(typedMessage);
    setUserActive(true);
    requestAnimationFrame(() => textareaRef.current?.focus());
  };

  const handleSend = () => {
    const trimmed = message.trim();
    if (!trimmed || disabled || isLoading) return;
    onSend?.(trimmed);
    setUserActive(true);
    setUserMessage("");
  };

  return (
    <div
      ref={rootRef}
      className={cn(
        "flex w-full flex-col overflow-hidden backdrop-blur-xl transition-shadow",
        compact ? "rounded-[22px]" : "rounded-[24px]",
        accented
          ? "border border-[color-mix(in_srgb,var(--gd-primary,#4f46e5)_32%,transparent)] bg-[var(--gd-surface,#ffffff)] shadow-[0_18px_44px_-14px_rgba(15,23,42,0.34)]"
          : "border border-[var(--gd-rim,rgba(23,23,23,0.1))] bg-[var(--gd-surface,#ffffff)] shadow-[0_8px_24px_rgba(15,23,42,0.12)]",
        className
      )}
    >
      {accented && (
        <div
          aria-hidden="true"
          className="h-1 w-full"
          style={{
            background: "linear-gradient(90deg, var(--gd-primary, #4f46e5), var(--gd-teal, #0b6e56))",
          }}
        />
      )}
      {/* Header */}
      <div
        className={cn(
          "flex items-center justify-between gap-2 border-b border-[var(--gd-line,rgba(23,23,23,0.1))] bg-[var(--gd-inner,rgba(248,247,243,0.75))]",
          compact ? "px-3.5 py-2.5" : "px-5 pb-3.5 pt-4"
        )}
      >
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <h3 className={cn("truncate font-extrabold text-[var(--gd-ink,#171717)]", compact ? "text-[13px]" : "text-[15px]")}>
              {title}
            </h3>
            {accented && statusBadge && (
              <span
                className="inline-flex shrink-0 items-center gap-1 rounded-full px-1.5 py-0.5 text-[9px] font-extrabold uppercase tracking-wider text-[var(--gd-primary-ink,#ffffff)]"
                style={{ backgroundColor: "var(--gd-primary, #4f46e5)" }}
              >
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-300" />
                {statusBadge}
              </span>
            )}
          </div>
          {!compact && subtitle && (
            <p className="mt-0.5 text-xs leading-4 text-[var(--gd-muted,#737373)]">
              {subtitle}
            </p>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {headerRight}
          <motion.button
            type="button"
            onClick={() => {
              setSpins((count) => count + 1);
              setUserActive(false);
              setUserMessage("");
              onReset?.();
            }}
            whileTap={{ scale: 0.9 }}
            aria-label="Reset conversation"
            title="Reset composer & focus"
            className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-surface,#ffffff)] text-[var(--gd-muted,#737373)] transition-colors hover:text-[var(--gd-ink,#171717)]"
          >
            <motion.span
              animate={{ rotate: spins * 360 }}
              transition={{ type: "spring", bounce: 0.2, duration: 0.7 }}
              className="flex"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </motion.span>
          </motion.button>
        </div>
      </div>

      {topBanner && <div className={compact ? "px-3 pt-2" : "px-4 pt-3"}>{topBanner}</div>}

      {/* Conversation Body OR Cute Compact Empty State */}
      {hasMessages ? (
        <div className={cn("flex-1", compact ? "px-3 py-2" : "px-4 py-3")}>{messagesContent}</div>
      ) : (
        <div
          className={cn(
            "flex flex-1 flex-col items-center justify-center text-center",
            compact ? "px-4 py-3.5" : "px-5 py-5"
          )}
        >
          <motion.div
            animate={{ y: [0, -3, 0] }}
            transition={{ duration: 2.6, repeat: Infinity, ease: "easeInOut" }}
            className={cn(
              "flex items-center justify-center rounded-2xl border border-[var(--gd-line,rgba(23,23,23,0.1))] bg-[var(--gd-inner,rgba(0,0,0,0.04))]",
              compact ? "h-9 w-9" : "h-10 w-10"
            )}
          >
            {icon ?? <MessageCircleDashed className="h-4 w-4 text-[var(--gd-ink,#171717)]" />}
          </motion.div>
          <motion.p
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35 }}
            className={cn(
              "font-bold text-[var(--gd-ink,#171717)]",
              compact ? "mt-2 text-[13px]" : "mt-3 text-[15px]"
            )}
          >
            {greeting}
          </motion.p>
          <motion.div
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.4, delay: 0.08 }}
            className={cn(
              "w-full text-[var(--gd-muted,#737373)]",
              compact ? "mt-1 max-w-[270px] text-[11px] leading-snug" : "mt-2 max-w-[320px] text-xs leading-relaxed"
            )}
          >
            {prompt}
          </motion.div>
        </div>
      )}

      {quickChips && <div className={compact ? "px-3 pb-2" : "px-4 pb-2"}>{quickChips}</div>}

      {/* Composer */}
      <div className={compact ? "px-3 pb-3 pt-0.5" : "px-4 pb-4 pt-1"}>
        <div
          className={cn(
            "border border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-inner,rgba(0,0,0,0.04))] transition-colors focus-within:border-[var(--gd-primary,#4f46e5)]",
            compact ? "flex items-center gap-2 rounded-full px-3 py-1.5" : "rounded-[18px] p-3"
          )}
        >
          {compact ? (
            <>
              <input
                type="text"
                value={userActive || !autoType || hasMessages ? userMessage : typedMessage}
                disabled={disabled || isLoading}
                onFocus={takeOver}
                onChange={(event) => {
                  setUserActive(true);
                  setUserMessage(event.target.value);
                }}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    handleSend();
                  }
                }}
                placeholder={placeholder}
                className="min-w-0 flex-1 bg-transparent text-xs text-[var(--gd-ink,#171717)] outline-none placeholder:text-[var(--gd-muted,#737373)]"
              />
              <motion.button
                type="button"
                disabled={disabled || isLoading || !message.trim()}
                onClick={handleSend}
                whileHover={{ scale: 1.08 }}
                whileTap={{ scale: 0.9 }}
                aria-label="Send message"
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[var(--gd-primary,#171717)] text-[var(--gd-primary-ink,#ffffff)] disabled:cursor-not-allowed disabled:opacity-45"
              >
                {isLoading ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <ArrowUp className="h-3.5 w-3.5" />
                )}
              </motion.button>
            </>
          ) : (
            <>
              {userActive || !autoType || hasMessages ? (
                <textarea
                  ref={textareaRef}
                  value={userMessage}
                  disabled={disabled || isLoading}
                  onChange={(event) => setUserMessage(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey) {
                      event.preventDefault();
                      handleSend();
                    }
                  }}
                  placeholder={placeholder}
                  rows={2}
                  className="w-full resize-none bg-transparent text-xs leading-5 text-[var(--gd-ink,#171717)] outline-none placeholder:text-[var(--gd-muted,#737373)]"
                />
              ) : (
                <div
                  onClick={takeOver}
                  className="min-h-10 w-full cursor-text text-left text-xs leading-5 text-[var(--gd-ink,#171717)]"
                >
                  {message}
                  <motion.span
                    aria-hidden
                    className="ml-px inline-block h-3.5 w-px bg-[var(--gd-ink,#171717)] align-middle"
                    animate={{ opacity: [1, 1, 0, 0] }}
                    transition={{
                      duration: 1,
                      repeat: Infinity,
                      times: [0, 0.5, 0.5, 1],
                    }}
                  />
                  {!message ? (
                    <span className="text-[var(--gd-muted,#737373)]">{placeholder}</span>
                  ) : null}
                </div>
              )}
              <div className="mt-2 flex items-center justify-between">
                <motion.button
                  type="button"
                  onClick={() => {
                    takeOver();
                    onAttach?.();
                  }}
                  whileHover={{ rotate: 90 }}
                  whileTap={{ scale: 0.88 }}
                  transition={{ type: "spring", bounce: 0.4, duration: 0.4 }}
                  aria-label="Focus or attach question context"
                  title="Type or attach context"
                  className="flex h-[30px] w-[30px] items-center justify-center rounded-[18px] border border-[var(--gd-line,rgba(23,23,23,0.12))] bg-[var(--gd-surface,#ffffff)] text-[var(--gd-ink,#171717)]"
                >
                  <Plus className="h-4 w-4" />
                </motion.button>
                <motion.button
                  type="button"
                  disabled={disabled || isLoading || !message.trim()}
                  onClick={handleSend}
                  whileHover={{
                    scale: 1.08,
                    transition: { type: "spring", bounce: 0.5, duration: 0.4 },
                  }}
                  whileTap={{
                    scale: 0.88,
                    transition: { type: "spring", bounce: 0.5, duration: 0.4 },
                  }}
                  animate={
                    phase === "holding" && !userActive && !hasMessages
                      ? { scale: [1, 1.14, 1] }
                      : { scale: 1 }
                  }
                  transition={{
                    duration: 0.5,
                    ease: "easeInOut",
                    times: [0, 0.35, 1],
                  }}
                  aria-label="Send message"
                  className="group flex h-[30px] w-[30px] items-center justify-center rounded-[18px] bg-[var(--gd-primary,#171717)] text-[var(--gd-primary-ink,#ffffff)] disabled:cursor-not-allowed disabled:opacity-45"
                >
                  {isLoading ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <ArrowUp className="h-4 w-4 transition-transform duration-200 group-hover:-translate-y-px" />
                  )}
                </motion.button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default AIChatCard;
