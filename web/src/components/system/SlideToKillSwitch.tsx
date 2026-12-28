import { useRef, useState, type PointerEvent } from "react";
import { ChevronsRight, Loader2, Lock, ShieldAlert } from "lucide-react";

interface SlideToKillSwitchProps {
  busy: boolean;
  onTrigger: (lockScreen: boolean) => Promise<void>;
}

const HANDLE_SIZE = 44;

export function SlideToKillSwitch({ busy, onTrigger }: SlideToKillSwitchProps) {
  const trackRef = useRef<HTMLDivElement>(null);
  const [lockScreen, setLockScreen] = useState(false);
  const [dragX, setDragX] = useState(0);
  const [dragging, setDragging] = useState(false);
  const startXRef = useRef(0);
  const maxXRef = useRef(0);

  const handlePointerDown = (e: PointerEvent<HTMLButtonElement>) => {
    if (busy) return;
    const track = trackRef.current;
    if (!track) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    maxXRef.current = Math.max(1, track.clientWidth - HANDLE_SIZE - 8);
    startXRef.current = e.clientX - dragX;
    setDragging(true);
  };

  const handlePointerMove = (e: PointerEvent<HTMLButtonElement>) => {
    if (!dragging || busy) return;
    const next = Math.max(0, Math.min(maxXRef.current, e.clientX - startXRef.current));
    setDragX(next);
  };

  const finishDrag = () => {
    if (!dragging) return;
    setDragging(false);
    const ratio = dragX / Math.max(1, maxXRef.current);
    if (ratio >= 0.84) {
      setDragX(maxXRef.current);
      void onTrigger(lockScreen).finally(() => setDragX(0));
    } else {
      setDragX(0);
    }
  };

  const progress = maxXRef.current > 0 ? Math.min(1, dragX / maxXRef.current) : 0;

  return (
    <section className="glass-panel rounded-3xl border border-rose-200/80 p-4 shadow-xs">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-2xl bg-rose-50 text-rose-600 ring-1 ring-rose-200/70">
            <ShieldAlert className="h-4 w-4" strokeWidth={1.75} />
          </div>
          <div>
            <h3 className="text-xs font-semibold text-slate-900">Emergency Kill-Switch</h3>
            <p className="text-[11px] text-slate-500">
              Cuts all WebSockets, kills MCP processes, revokes JWTs.
            </p>
          </div>
        </div>
      </div>

      {/* Optional lock_screen toggle */}
      <label className="mt-3 flex cursor-pointer items-center justify-between rounded-2xl border border-slate-200/70 bg-white/80 px-3 py-2">
        <span className="flex items-center gap-2 text-xs text-slate-700">
          <Lock className="h-3.5 w-3.5 text-slate-400" strokeWidth={1.75} />
          <span>Also lock Windows screen</span>
        </span>
        <input
          type="checkbox"
          checked={lockScreen}
          disabled={busy}
          onChange={(e) => setLockScreen(e.target.checked)}
          className="h-4 w-4 rounded border-slate-300 accent-rose-600"
        />
      </label>

      {/* Slide-to-confirm track */}
      <div
        ref={trackRef}
        className="relative mt-3 flex h-[52px] w-full select-none items-center overflow-hidden rounded-2xl border border-rose-200 bg-rose-50/90 p-1"
        style={{ touchAction: "none" }}
      >
        <div
          className="pointer-events-none absolute inset-y-0 left-0 bg-rose-500/15 transition-all"
          style={{ width: `${Math.round(progress * 100)}%` }}
        />

        <span
          className="pointer-events-none w-full text-center text-xs font-semibold tracking-wide text-rose-700 transition-opacity"
          style={{ opacity: busy ? 0.8 : Math.max(0.15, 1 - progress * 1.4) }}
        >
          {busy ? "Terminating all sessions..." : "Slide to activate Kill-Switch"}
        </span>

        <button
          type="button"
          aria-label="Slide to activate emergency kill-switch"
          disabled={busy}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={finishDrag}
          onPointerCancel={finishDrag}
          style={{
            transform: `translate3d(${dragX}px, 0, 0)`,
            transition: dragging ? "none" : "transform 200ms cubic-bezier(0.2, 0.8, 0.2, 1)",
          }}
          className="absolute left-1 top-1 flex h-11 w-11 items-center justify-center rounded-xl bg-rose-600 text-white shadow-sm active:bg-rose-700 disabled:opacity-60"
        >
          {busy ? (
            <Loader2 className="h-4 w-4 animate-spin" strokeWidth={2} />
          ) : (
            <ChevronsRight className="h-5 w-5" strokeWidth={2} />
          )}
        </button>
      </div>
    </section>
  );
}
