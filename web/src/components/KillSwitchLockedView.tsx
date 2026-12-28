import { useState, type FormEvent } from "react";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Unlock,
} from "lucide-react";
import { ApiError, login, reloadMcp, unlockKillSwitch, type AuthState } from "../lib/api";

interface KillSwitchLockedViewProps {
  hasFreshAuth: boolean;
  onAuthUpdated: (auth: AuthState) => void;
  onUnlocked: () => void;
}

/**
 * Dedicated Kill-Switch locked screen per API_CONTRACT v1.0.1 §9:
 * - Stops all WebSocket auto-reconnect while locked
 * - Step 1: Re-authenticate with PIN if session was revoked (POST /api/auth/login)
 * - Step 2: Explicit unlock confirmation (POST /api/kill-switch/unlock)
 * - Step 3: Offer one-tap MCP reload (POST /api/mcp/reload) before returning to workspace
 */
export function KillSwitchLockedView({
  hasFreshAuth,
  onAuthUpdated,
  onUnlocked,
}: KillSwitchLockedViewProps) {
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [reloadingMcp, setReloadingMcp] = useState(false);
  const [unlocked, setUnlocked] = useState(false);
  const [mcpReloaded, setMcpReloaded] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleUnlockSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = pin.trim();
    if (!trimmed || busy) return;

    setBusy(true);
    setError(null);
    try {
      // Ensure we hold a fresh post-kill-switch JWT before calling /api/kill-switch/unlock
      if (!hasFreshAuth) {
        const freshAuth = await login(trimmed, "Mobile PWA Unlock");
        onAuthUpdated(freshAuth);
      }
      await unlockKillSwitch(trimmed);
      setUnlocked(true);
      setPin("");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // Already unlocked on host
        setUnlocked(true);
      } else {
        setError(err instanceof Error ? err.message : "Gagal membuka kunci agent.");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleReloadMcp = async () => {
    setReloadingMcp(true);
    setError(null);
    try {
      await reloadMcp();
      setMcpReloaded(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal memuat ulang server MCP.");
    } finally {
      setReloadingMcp(false);
    }
  };

  return (
    <div className="h-app safe-pt safe-pb flex items-center justify-center bg-slate-50 px-5">
      <div className="glass-panel w-full max-w-sm rounded-3xl border border-rose-200/80 p-6 shadow-sm">
        {!unlocked ? (
          <>
            <div className="flex flex-col items-center text-center">
              <div className="mb-3 flex h-14 w-14 items-center justify-center rounded-2xl bg-rose-50 text-rose-600 ring-1 ring-rose-200/80">
                <ShieldAlert className="h-7 w-7" strokeWidth={1.75} />
              </div>
              <h1 className="text-base font-semibold text-slate-900">Host Agent Locked</h1>
              <p className="mt-1 text-xs leading-relaxed text-slate-500">
                Emergency Kill-Switch is active. All WebSockets and MCP processes were stopped. Enter your PIN to re-authenticate and unlock the agent.
              </p>
            </div>

            <form onSubmit={handleUnlockSubmit} className="mt-5 space-y-3">
              <div>
                <label
                  htmlFor="unlock-pin-input"
                  className="block text-[11px] font-medium uppercase tracking-wider text-slate-500"
                >
                  Confirm Host PIN
                </label>
                <input
                  id="unlock-pin-input"
                  type="password"
                  autoComplete="current-password"
                  disabled={busy}
                  value={pin}
                  onChange={(e) => setPin(e.target.value)}
                  placeholder="Enter PIN to unlock"
                  className="mt-1.5 w-full rounded-2xl border border-slate-200 bg-white px-3.5 py-3 text-[16px] text-slate-900 placeholder:text-slate-400 focus:border-rose-500 focus:outline-none sm:text-sm"
                />
              </div>

              {error && (
                <div className="flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
                  <span>{error}</span>
                </div>
              )}

              <button
                type="submit"
                disabled={!pin.trim() || busy}
                className="flex w-full items-center justify-center gap-2 rounded-2xl bg-slate-900 py-3 text-sm font-semibold text-white transition active:scale-[0.99] hover:bg-slate-800 disabled:bg-slate-300 disabled:text-slate-500"
              >
                {busy ? (
                  <Loader2 className="h-4 w-4 animate-spin" strokeWidth={2} />
                ) : (
                  <Unlock className="h-4 w-4" strokeWidth={1.75} />
                )}
                <span>{busy ? "Unlocking..." : "Unlock Agent"}</span>
              </button>
            </form>
          </>
        ) : (
          <div className="text-center">
            <div className="mx-auto mb-3 flex h-14 w-14 items-center justify-center rounded-2xl bg-emerald-50 text-emerald-600 ring-1 ring-emerald-200/80">
              <CheckCircle2 className="h-7 w-7" strokeWidth={1.75} />
            </div>
            <h1 className="text-base font-semibold text-slate-900">Agent Unlocked</h1>
            <p className="mt-1 text-xs leading-relaxed text-slate-500">
              Remote control is ready. MCP servers remain stopped after a kill-switch until you reload them.
            </p>

            {error && (
              <div className="mt-3 flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 px-3 py-2 text-left text-xs text-rose-700">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
                <span>{error}</span>
              </div>
            )}

            <div className="mt-5 space-y-2.5">
              <button
                type="button"
                disabled={reloadingMcp || mcpReloaded}
                onClick={() => void handleReloadMcp()}
                className={`flex w-full items-center justify-center gap-2 rounded-2xl border py-3 text-xs font-semibold transition active:scale-[0.99] ${
                  mcpReloaded
                    ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                    : "border-slate-200 bg-white text-slate-800 hover:bg-slate-50"
                }`}
              >
                {reloadingMcp ? (
                  <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />
                ) : mcpReloaded ? (
                  <CheckCircle2 className="h-4 w-4" strokeWidth={1.75} />
                ) : (
                  <RefreshCw className="h-4 w-4" strokeWidth={1.75} />
                )}
                <span>
                  {reloadingMcp
                    ? "Reloading MCP servers..."
                    : mcpReloaded
                      ? "MCP Servers Reloaded"
                      : "Reload MCP Servers"}
                </span>
              </button>

              <button
                type="button"
                onClick={onUnlocked}
                className="flex w-full items-center justify-center gap-2 rounded-2xl bg-blue-600 py-3 text-sm font-semibold text-white transition active:scale-[0.99] hover:bg-blue-700"
              >
                <span>Open DudungDesk</span>
                <ArrowRight className="h-4 w-4" strokeWidth={2} />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
