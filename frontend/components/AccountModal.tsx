"use client";

import React, { useEffect, useState } from "react";
import { ArrowRight, Database, LogOut, ShieldAlert, Trash2, UserCheck, X } from "lucide-react";
import type { AuthUser, WorkspaceSummary } from "@/lib/types";

interface AccountModalProps {
  open: boolean;
  onClose: () => void;
  authUser: AuthUser | null;
  workspaces: WorkspaceSummary[];
  currentSessionId?: string | null;
  onRegister: (email: string, password: string, displayName: string) => Promise<AuthUser>;
  onLogin: (email: string, password: string) => Promise<AuthUser>;
  onLogout: () => Promise<void>;
  onOpenWorkspace: (sessionId: string) => void;
  onDeleteWorkspace: (sessionId: string) => Promise<boolean>;
  onDeleteAccount: () => Promise<boolean>;
}

export function AccountModal({
  open,
  onClose,
  authUser,
  workspaces,
  currentSessionId,
  onRegister,
  onLogin,
  onLogout,
  onOpenWorkspace,
  onDeleteWorkspace,
  onDeleteAccount,
}: AccountModalProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmDeleteAccount, setConfirmDeleteAccount] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "login") {
        await onLogin(email, password);
      } else {
        await onRegister(email, password, displayName);
      }
      setPassword("");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#0f172a]/55 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label="Verified Account and Workspaces"
    >
      <div className="w-full max-w-lg rounded-3xl border border-[#e2e8f0] bg-white p-6 text-[#0f172a] shadow-2xl">
        <div className="flex items-start justify-between gap-3 border-b border-[#e2e8f0] pb-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#0f766e]/10 text-[#0f766e]">
              <UserCheck className="h-4.5 w-4.5" />
            </div>
            <div>
              <h2 className="text-base font-bold tracking-tight text-[#0f172a]">
                {authUser ? authUser.display_name : "Verified Account"}
              </h2>
              <p className="text-xs text-[#475569]">
                {authUser
                  ? `${authUser.email} · Durable workspace ownership`
                  : "Sign in or register to save durable workspaces and manage data deletion"}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close account modal"
            className="flex h-8 w-8 cursor-pointer items-center justify-center rounded-full border border-[#e2e8f0] text-[#475569] hover:text-[#0f172a]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {error && (
          <div className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800">
            {error}
          </div>
        )}

        {!authUser ? (
          <form onSubmit={handleSubmit} className="mt-4 space-y-3.5">
            <div className="flex gap-2 rounded-xl bg-[#f1f5f9] p-1 text-xs font-semibold">
              <button
                type="button"
                onClick={() => {
                  setMode("login");
                  setError(null);
                }}
                className={`flex-1 cursor-pointer rounded-lg py-1.5 transition-colors ${
                  mode === "login" ? "bg-white text-[#0f172a] shadow-xs" : "text-[#475569]"
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode("register");
                  setError(null);
                }}
                className={`flex-1 cursor-pointer rounded-lg py-1.5 transition-colors ${
                  mode === "register" ? "bg-white text-[#0f172a] shadow-xs" : "text-[#475569]"
                }`}
              >
                Create Account
              </button>
            </div>

            {mode === "register" && (
              <div>
                <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-[#475569]">
                  Name
                </label>
                <input
                  type="text"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="Alex Rivera"
                  className="w-full rounded-xl border border-[#e2e8f0] px-3 py-2 text-sm focus:border-[#0f766e] focus:outline-none"
                />
              </div>
            )}

            <div>
              <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-[#475569]">
                Email
              </label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="analyst@company.com"
                className="w-full rounded-xl border border-[#e2e8f0] px-3 py-2 text-sm focus:border-[#0f766e] focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-[#475569]">
                Password
              </label>
              <input
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Minimum 8 characters"
                className="w-full rounded-xl border border-[#e2e8f0] px-3 py-2 text-sm focus:border-[#0f766e] focus:outline-none"
              />
            </div>

            <button
              type="submit"
              disabled={busy}
              className="w-full cursor-pointer rounded-xl bg-[#0f766e] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#115e59] disabled:opacity-60"
            >
              {busy ? "Working..." : mode === "login" ? "Sign In" : "Create Verified Account"}
            </button>
          </form>
        ) : (
          <div className="mt-4 space-y-4">
            <div>
              <div className="mb-2 flex items-center justify-between">
                <h3 className="text-xs font-bold uppercase tracking-wider text-[#475569]">
                  Saved Workspaces ({workspaces.length})
                </h3>
                <button
                  type="button"
                  onClick={() => void onLogout()}
                  className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-[#e2e8f0] px-2.5 py-1 text-[11px] font-semibold text-[#475569] hover:text-[#0f172a]"
                >
                  <LogOut className="h-3 w-3" />
                  Sign Out
                </button>
              </div>

              {workspaces.length === 0 ? (
                <div className="rounded-xl border border-dashed border-[#e2e8f0] p-4 text-center text-xs text-[#475569]">
                  No saved workspaces yet. Analyze a sheet while signed in to save it here.
                </div>
              ) : (
                <div className="max-h-56 space-y-2 overflow-y-auto pr-1">
                  {workspaces.map((ws) => {
                    const isCurrent = ws.session_id === currentSessionId;
                    return (
                      <div
                        key={ws.session_id}
                        className="flex items-center justify-between gap-2 rounded-xl border border-[#e2e8f0] bg-[#f8fafc] px-3 py-2 text-xs"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 font-semibold text-[#0f172a]">
                            <Database className="h-3.5 w-3.5 shrink-0 text-[#0f766e]" />
                            <span className="truncate">{ws.title}</span>
                            {isCurrent && (
                              <span className="rounded-full bg-[#0f766e]/10 px-1.5 py-0.5 text-[10px] font-bold text-[#0f766e]">
                                Open
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 text-[11px] text-[#475569] tabular-nums">
                            {ws.domain.replace(/_/g, " ")} · {ws.total_rows.toLocaleString()} rows ·{" "}
                            {Math.round(ws.confidence_score * 100)}% trust
                          </div>
                        </div>
                        <div className="flex shrink-0 items-center gap-1.5">
                          {!isCurrent && (
                            <button
                              type="button"
                              onClick={() => {
                                onClose();
                                onOpenWorkspace(ws.session_id);
                              }}
                              className="inline-flex cursor-pointer items-center gap-1 rounded-full bg-[#0f172a] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#0f766e]"
                            >
                              Open
                              <ArrowRight className="h-3 w-3" />
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={async () => {
                              setBusy(true);
                              setError(null);
                              try {
                                await onDeleteWorkspace(ws.session_id);
                              } catch (err: unknown) {
                                setError(err instanceof Error ? err.message : "Delete failed");
                              } finally {
                                setBusy(false);
                              }
                            }}
                            title="Permanently delete workspace Parquet & SQLite data"
                            className="inline-flex cursor-pointer items-center justify-center rounded-full border border-rose-200 bg-white p-1.5 text-rose-700 hover:bg-rose-50"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2 font-semibold text-rose-900">
                  <ShieldAlert className="h-4 w-4 text-rose-600" />
                  Hard Delete Account & All Data
                </div>
                {!confirmDeleteAccount ? (
                  <button
                    type="button"
                    onClick={() => setConfirmDeleteAccount(true)}
                    className="cursor-pointer rounded-full border border-rose-300 bg-white px-3 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                  >
                    Delete Account
                  </button>
                ) : (
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={async () => {
                        setBusy(true);
                        try {
                          await onDeleteAccount();
                          setConfirmDeleteAccount(false);
                          onClose();
                        } catch (err: unknown) {
                          setError(err instanceof Error ? err.message : "Failed to delete account");
                        } finally {
                          setBusy(false);
                        }
                      }}
                      className="cursor-pointer rounded-full bg-rose-600 px-3 py-1 text-[11px] font-bold text-white hover:bg-rose-700"
                    >
                      Confirm Permanent Delete
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteAccount(false)}
                      className="cursor-pointer rounded-full border border-[#e2e8f0] bg-white px-2.5 py-1 text-[11px] text-[#475569]"
                    >
                      Cancel
                    </button>
                  </div>
                )}
              </div>
              <p className="mt-1 text-[11px] text-rose-800/85">
                Permanently deletes your user record, all owned Parquet files, conversation turns, and schema contracts.
              </p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
