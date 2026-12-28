import { useEffect, useState } from "react";
import { Check, Clock, ShieldAlert, Terminal, X } from "lucide-react";
import type { PendingApprovalItem } from "../../lib/types";

interface HitlApprovalModalProps {
  approvals: PendingApprovalItem[];
  decidingId: string | null;
  onDecide: (requestId: string, decision: "approve" | "deny") => void;
}

function RiskBadge({ risk }: { risk: PendingApprovalItem["risk"] }) {
  const styles =
    risk === "high"
      ? "border-rose-200 bg-rose-50 text-rose-700"
      : risk === "medium"
        ? "border-amber-200 bg-amber-50 text-amber-700"
        : "border-emerald-200 bg-emerald-50 text-emerald-700";
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${styles}`}>
      {risk} risk
    </span>
  );
}

export function HitlApprovalModal({ approvals, decidingId, onDecide }: HitlApprovalModalProps) {
  const current = approvals[0] ?? null;
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    if (!current) return;
    setNowMs(Date.now());
    const id = window.setInterval(() => setNowMs(Date.now()), 250);
    return () => window.clearInterval(id);
  }, [current?.request_id]);

  if (!current) return null;

  const expiresMs = Date.parse(current.expires_at);
  const totalMs = (current.timeout_s ?? 60) * 1000;
  const remainingMs = Number.isNaN(expiresMs) ? totalMs : Math.max(0, expiresMs - nowMs);
  const remainingSec = Math.ceil(remainingMs / 1000);
  const pct = Math.max(0, Math.min(100, (remainingMs / Math.max(1000, totalMs)) * 100));
  const isBusy = decidingId === current.request_id;
  const isExpired = remainingSec <= 0;

  let formattedArgs = "{}";
  try {
    formattedArgs = JSON.stringify(current.arguments ?? {}, null, 2);
  } catch {
    formattedArgs = String(current.arguments);
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="hitl-modal-title"
      className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/40 p-3 backdrop-blur-sm sm:items-center"
    >
      <div className="safe-pb glass-panel w-full max-w-md overflow-hidden rounded-3xl border border-rose-200/80 shadow-xl">
        {/* Countdown progress strip */}
        <div className="h-1 w-full bg-slate-100">
          <div
            className="h-full bg-rose-500 transition-[width] duration-200"
            style={{ width: `${pct}%` }}
          />
        </div>

        <div className="p-5">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-rose-50 text-rose-600 ring-1 ring-rose-200/80">
                <ShieldAlert className="h-5 w-5" strokeWidth={1.75} />
              </div>
              <div>
                <h2 id="hitl-modal-title" className="text-sm font-semibold text-slate-900">
                  Approval Required
                </h2>
                <p className="text-[11px] text-slate-500">
                  {approvals.length > 1
                    ? `1 of ${approvals.length} pending requests`
                    : "High-risk MCP action paused"}
                </p>
              </div>
            </div>
            <RiskBadge risk={current.risk} />
          </div>

          {/* Tool & Server identity */}
          <div className="mt-4 rounded-2xl border border-slate-200/80 bg-white/90 p-3">
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-900">
              <Terminal className="h-3.5 w-3.5 shrink-0 text-slate-500" strokeWidth={1.75} />
              <span className="truncate font-mono">{current.tool}</span>
            </div>
            {current.server && (
              <p className="mt-0.5 text-[11px] text-slate-500">Server: {current.server}</p>
            )}
            {current.reason && (
              <p className="mt-2 rounded-xl bg-amber-50/80 px-2.5 py-1.5 text-xs text-amber-900">
                {current.reason}
              </p>
            )}
          </div>

          {/* Full arguments */}
          <div className="mt-3">
            <p className="mb-1.5 text-[11px] font-medium uppercase tracking-wider text-slate-500">
              Arguments
            </p>
            <pre className="max-h-44 overflow-auto rounded-2xl border border-slate-200/80 bg-slate-900 p-3 font-mono text-[11px] leading-relaxed text-slate-100">
              {formattedArgs}
            </pre>
          </div>

          {/* Countdown */}
          <div className="mt-3 flex items-center justify-between text-xs text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <Clock className="h-3.5 w-3.5 text-slate-400" strokeWidth={1.75} />
              <span>Auto-deny countdown</span>
            </span>
            <span className={`font-mono font-semibold ${remainingSec <= 10 ? "text-rose-600" : "text-slate-700"}`}>
              {isExpired ? "Expired" : `${remainingSec}s`}
            </span>
          </div>

          {/* Action Buttons */}
          <div className="mt-4 grid grid-cols-2 gap-2.5">
            <button
              type="button"
              disabled={isBusy}
              onClick={() => onDecide(current.request_id, "deny")}
              className="flex items-center justify-center gap-1.5 rounded-2xl border border-rose-200 bg-rose-50 py-3 text-sm font-semibold text-rose-700 transition active:scale-[0.98] hover:bg-rose-100 disabled:opacity-50"
            >
              <X className="h-4 w-4" strokeWidth={2} />
              <span>Reject</span>
            </button>
            <button
              type="button"
              disabled={isBusy || isExpired}
              onClick={() => onDecide(current.request_id, "approve")}
              className="flex items-center justify-center gap-1.5 rounded-2xl bg-slate-900 py-3 text-sm font-semibold text-white shadow-sm transition active:scale-[0.98] hover:bg-slate-800 disabled:opacity-50"
            >
              <Check className="h-4 w-4" strokeWidth={2} />
              <span>{isBusy ? "Sending..." : "Approve"}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
