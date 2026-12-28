import { useState } from "react";
import {
  LogOut,
  Maximize2,
  Monitor,
  MousePointerClick,
  SlidersHorizontal,
  Touchpad,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import type { StreamStats } from "../hooks/useScreenStream";
import type { ControlMode, MonitorInfo, Quality, SocketStatus } from "../lib/types";

interface Props {
  status: SocketStatus;
  controlStatus: SocketStatus;
  quality: Quality;
  onQuality: (q: Quality) => void;
  mode: ControlMode;
  onMode: (m: ControlMode) => void;
  monitors: MonitorInfo[];
  monitor: number;
  onMonitor: (m: number) => void;
  stats: StreamStats;
  sensitivity: number;
  onSensitivity: (v: number) => void;
  splitTrackpad: boolean;
  onSplitTrackpad: (v: boolean) => void;
  onEnterFocus: () => void;
  onLogout: () => void;
}

const QUALITIES: Array<{ value: Quality; label: string }> = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Med" },
  { value: "high", label: "High" },
];

export default function TopBar(p: Props) {
  const [prefsOpen, setPrefsOpen] = useState(false);
  const ok = p.status === "open" && p.controlStatus === "open";

  return (
    <div className="relative mx-2 mt-1.5 shrink-0">
      <header className="glass-panel flex items-center justify-between gap-1.5 rounded-2xl border border-slate-200/80 px-2.5 py-1.5 shadow-xs">
        {/* Left: compact connection & FPS */}
        <div className="flex min-w-0 items-center gap-1.5" aria-live="polite">
          <span
            className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-xl ${
              ok ? "bg-emerald-50 text-emerald-600" : "bg-amber-50 text-amber-600"
            }`}
          >
            {ok ? <Wifi size={14} strokeWidth={2} /> : <WifiOff size={14} strokeWidth={2} />}
          </span>
          <div className="min-w-0 leading-tight">
            <p className="truncate text-[11px] font-semibold text-slate-900">
              {ok ? "Live" : p.status === "reconnecting" ? "Reconnecting" : "Connecting"}
            </p>
            <p className="font-mono text-[10px] text-slate-500">
              {ok && p.stats.fps > 0 ? `${p.stats.fps}fps` : "--"}
            </p>
          </div>
        </div>

        {/* Right: compact 1-row controls */}
        <div className="flex shrink-0 items-center gap-1.5">
          <div
            role="radiogroup"
            aria-label="Mode kontrol"
            className="inline-flex rounded-xl border border-slate-200/80 bg-slate-100/90 p-0.5"
          >
            <button
              type="button"
              role="radio"
              aria-checked={p.mode === "trackpad"}
              onClick={() => p.onMode("trackpad")}
              className={`flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium transition ${
                p.mode === "trackpad"
                  ? "bg-white text-blue-600 shadow-xs"
                  : "text-slate-500 hover:text-slate-800"
              }`}
            >
              <Touchpad size={13} />
              <span>Pad</span>
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={p.mode === "direct"}
              onClick={() => p.onMode("direct")}
              className={`flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium transition ${
                p.mode === "direct"
                  ? "bg-white text-blue-600 shadow-xs"
                  : "text-slate-500 hover:text-slate-800"
              }`}
            >
              <MousePointerClick size={13} />
              <span>Tap</span>
            </button>
          </div>

          <button
            type="button"
            aria-label="Focus mode"
            title="Mode Fokus (Layar Penuh)"
            onClick={p.onEnterFocus}
            className="flex h-8 w-8 items-center justify-center rounded-xl border border-slate-200/80 bg-white text-slate-600 transition active:scale-95 hover:text-blue-600"
          >
            <Maximize2 size={14} />
          </button>

          <button
            type="button"
            aria-label="Pengaturan remote"
            title="Pengaturan layar & trackpad"
            onClick={() => setPrefsOpen((v) => !v)}
            className={`flex h-8 w-8 items-center justify-center rounded-xl border transition active:scale-95 ${
              prefsOpen
                ? "border-blue-600 bg-blue-600 text-white"
                : "border-slate-200/80 bg-white text-slate-600 hover:text-blue-600"
            }`}
          >
            {prefsOpen ? <X size={14} /> : <SlidersHorizontal size={14} />}
          </button>
        </div>
      </header>

      {/* Quick Settings Glass Popover */}
      {prefsOpen && (
        <div className="glass-panel absolute right-0 top-12 z-30 w-64 space-y-3 rounded-2xl border border-slate-200/90 p-3.5 shadow-xl">
          <div>
            <p className="mb-1.5 text-[11px] font-semibold text-slate-700">Kualitas Stream</p>
            <div className="grid grid-cols-3 gap-1 rounded-xl bg-slate-100 p-0.5">
              {QUALITIES.map((q) => (
                <button
                  key={q.value}
                  type="button"
                  onClick={() => p.onQuality(q.value)}
                  className={`rounded-lg py-1 text-xs font-medium transition ${
                    p.quality === q.value
                      ? "bg-white text-blue-600 shadow-xs"
                      : "text-slate-500 hover:text-slate-800"
                  }`}
                >
                  {q.label}
                </button>
              ))}
            </div>
          </div>

          {p.monitors.length > 1 && (
            <div>
              <p className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold text-slate-700">
                <Monitor size={12} /> Monitor
              </p>
              <div className="flex flex-wrap gap-1">
                {p.monitors.map((m) => (
                  <button
                    key={m.index}
                    type="button"
                    onClick={() => p.onMonitor(m.index)}
                    className={`rounded-lg border px-2.5 py-1 text-xs font-medium ${
                      p.monitor === m.index
                        ? "border-blue-600 bg-blue-50 text-blue-700"
                        : "border-slate-200 bg-white text-slate-600"
                    }`}
                  >
                    Monitor {m.index}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div>
            <div className="mb-1 flex items-center justify-between text-[11px]">
              <span className="font-semibold text-slate-700">Sensitivitas Trackpad</span>
              <span className="font-mono text-slate-500">{p.sensitivity.toFixed(1)}x</span>
            </div>
            <input
              type="range"
              min={1.0}
              max={3.5}
              step={0.1}
              value={p.sensitivity}
              onChange={(e) => p.onSensitivity(Number(e.target.value))}
              className="h-1.5 w-full cursor-pointer appearance-none rounded-lg bg-slate-200 accent-blue-600"
            />
          </div>

          <label className="flex cursor-pointer items-center justify-between rounded-xl border border-slate-200/80 bg-white/80 px-2.5 py-2 text-xs text-slate-700">
            <span>Split Trackpad (di bawah layar)</span>
            <input
              type="checkbox"
              checked={p.splitTrackpad}
              onChange={(e) => p.onSplitTrackpad(e.target.checked)}
              className="h-4 w-4 accent-blue-600"
            />
          </label>

          <button
            type="button"
            onClick={p.onLogout}
            className="flex w-full items-center justify-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 py-2 text-xs font-semibold text-rose-700 transition hover:bg-rose-100"
          >
            <LogOut size={13} /> Keluar Sesi
          </button>
        </div>
      )}
    </div>
  );
}
