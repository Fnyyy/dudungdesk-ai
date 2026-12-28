import { useState } from "react";
import {
  Activity,
  AlertCircle,
  ArrowDown,
  ArrowUp,
  Battery,
  BatteryCharging,
  CheckCircle2,
  Cpu,
  HardDrive,
  Loader2,
  Lock,
  LogOut,
  MemoryStick,
  Monitor,
  Plug,
  RefreshCw,
  Volume2,
  VolumeX,
  Wifi,
} from "lucide-react";
import type { ProcessItem, SystemStats, VolumeState } from "../../lib/types";
import { SlideToKillSwitch } from "./SlideToKillSwitch";

interface SystemViewProps {
  stats: SystemStats | null;
  processes: ProcessItem[];
  volume: VolumeState | null;
  loading: boolean;
  error: string | null;
  actionNotice: string | null;
  locking: boolean;
  killing: boolean;
  onVolumeChange: (level: number) => void;
  onToggleMute: () => void;
  onLockScreen: () => Promise<void>;
  onKillSwitch: (lockWindows: boolean) => Promise<void>;
  onRefresh: () => void;
  onLogout: () => void;
}

function formatGb(mb: number): string {
  return (mb / 1024).toFixed(1);
}

function formatKbps(kbps: number): string {
  if (kbps >= 1024) return `${(kbps / 1024).toFixed(1)} MB/s`;
  return `${Math.round(kbps)} KB/s`;
}

function MeterBar({ percent, tone = "blue" }: { percent: number; tone?: "blue" | "emerald" | "amber" | "rose" }) {
  const clamped = Math.max(0, Math.min(100, percent));
  const color =
    tone === "rose" || clamped >= 90
      ? "bg-rose-500"
      : tone === "amber" || clamped >= 75
        ? "bg-amber-500"
        : tone === "emerald"
          ? "bg-emerald-500"
          : "bg-blue-600";
  return (
    <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
      <div className={`h-full rounded-full transition-all duration-300 ${color}`} style={{ width: `${clamped}%` }} />
    </div>
  );
}

export function SystemView({
  stats,
  processes,
  volume,
  loading,
  error,
  actionNotice,
  locking,
  killing,
  onVolumeChange,
  onToggleMute,
  onLockScreen,
  onKillSwitch,
  onRefresh,
  onLogout,
}: SystemViewProps) {
  const [confirmLock, setConfirmLock] = useState(false);

  const volumePercent = Math.round((volume?.level ?? 0) * 100);
  const primaryIface = stats?.network.interfaces?.[0];

  const handleLockClick = async () => {
    if (!confirmLock) {
      setConfirmLock(true);
      window.setTimeout(() => setConfirmLock(false), 4000);
      return;
    }
    setConfirmLock(false);
    await onLockScreen();
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-slate-50/70">
      {/* Header */}
      <header className="glass-panel mx-2.5 mt-2 flex shrink-0 items-center justify-between gap-2 rounded-2xl border border-slate-200/80 px-3 py-2 shadow-xs">
        <div className="flex min-w-0 items-center gap-2">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <Monitor className="h-4 w-4" strokeWidth={1.75} />
          </div>
          <div className="min-w-0">
            <h1 className="truncate text-xs font-semibold text-slate-900">
              {stats?.hostname ?? "System Monitor"}
            </h1>
            <p className="text-[10px] text-slate-500">
              {primaryIface ? `${primaryIface.name} • ${primaryIface.ipv4}` : "Windows Host"}
            </p>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          <button
            type="button"
            aria-label="Refresh telemetry"
            onClick={onRefresh}
            className="flex h-8 w-8 items-center justify-center rounded-xl border border-slate-200/80 bg-white text-slate-600 transition active:scale-95 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} strokeWidth={1.75} />
          </button>
          <button
            type="button"
            aria-label="Sign out"
            onClick={onLogout}
            className="flex h-8 w-8 items-center justify-center rounded-xl border border-slate-200/80 bg-white text-slate-600 transition active:scale-95 hover:bg-rose-50 hover:text-rose-600"
          >
            <LogOut className="h-3.5 w-3.5" strokeWidth={1.75} />
          </button>
        </div>
      </header>

      {/* Scrollable dashboard body */}
      <div className="flex-1 space-y-3 overflow-y-auto px-3 py-3">
        {error && (
          <div className="flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
            <span>{error}</span>
          </div>
        )}

        {actionNotice && (
          <div className="flex items-center gap-2 rounded-2xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs text-emerald-700">
            <CheckCircle2 className="h-4 w-4 shrink-0" strokeWidth={1.75} />
            <span>{actionNotice}</span>
          </div>
        )}

        {/* Telemetry Cards: 2x2 in portrait, 4-across in landscape */}
        <div className="grid grid-cols-2 gap-2.5 landscape:grid-cols-4 sm:grid-cols-4">
          {/* CPU */}
          <div className="glass-panel rounded-2xl border border-slate-200/80 p-3.5 shadow-xs">
            <div className="flex items-center justify-between text-slate-500">
              <span className="text-[11px] font-medium">CPU</span>
              <Cpu className="h-4 w-4 text-blue-600" strokeWidth={1.75} />
            </div>
            <p className="mt-1.5 font-mono text-xl font-semibold text-slate-900">
              {stats ? `${Math.round(stats.cpu.percent)}%` : "--"}
            </p>
            <p className="text-[10px] text-slate-500">
              {stats ? `${stats.cpu.cores} cores • ${Math.round(stats.cpu.freq_mhz)} MHz` : "Loading..."}
            </p>
            <MeterBar percent={stats?.cpu.percent ?? 0} />
          </div>

          {/* RAM */}
          <div className="glass-panel rounded-2xl border border-slate-200/80 p-3.5 shadow-xs">
            <div className="flex items-center justify-between text-slate-500">
              <span className="text-[11px] font-medium">Memory</span>
              <MemoryStick className="h-4 w-4 text-blue-600" strokeWidth={1.75} />
            </div>
            <p className="mt-1.5 font-mono text-xl font-semibold text-slate-900">
              {stats ? `${Math.round(stats.memory.percent)}%` : "--"}
            </p>
            <p className="text-[10px] text-slate-500">
              {stats
                ? `${formatGb(stats.memory.used_mb)} / ${formatGb(stats.memory.total_mb)} GB`
                : "Loading..."}
            </p>
            <MeterBar percent={stats?.memory.percent ?? 0} />
          </div>

          {/* Battery */}
          <div className="glass-panel rounded-2xl border border-slate-200/80 p-3.5 shadow-xs">
            <div className="flex items-center justify-between text-slate-500">
              <span className="text-[11px] font-medium">Power</span>
              {stats?.battery.present ? (
                stats.battery.plugged ? (
                  <BatteryCharging className="h-4 w-4 text-emerald-600" strokeWidth={1.75} />
                ) : (
                  <Battery className="h-4 w-4 text-slate-600" strokeWidth={1.75} />
                )
              ) : (
                <Plug className="h-4 w-4 text-emerald-600" strokeWidth={1.75} />
              )}
            </div>
            <p className="mt-1.5 font-mono text-xl font-semibold text-slate-900">
              {!stats
                ? "--"
                : stats.battery.present && stats.battery.percent !== null
                  ? `${Math.round(stats.battery.percent)}%`
                  : "AC"}
            </p>
            <p className="text-[10px] text-slate-500">
              {!stats
                ? "Loading..."
                : !stats.battery.present
                  ? "Desktop / AC Power"
                  : stats.battery.plugged
                    ? "Charging / Plugged in"
                    : stats.battery.secs_left
                      ? `${Math.round(stats.battery.secs_left / 60)}m remaining`
                      : "On battery"}
            </p>
            <MeterBar
              percent={stats?.battery.present ? (stats.battery.percent ?? 0) : 100}
              tone={
                !stats?.battery.present || stats.battery.plugged
                  ? "emerald"
                  : (stats.battery.percent ?? 100) <= 20
                    ? "rose"
                    : "blue"
              }
            />
          </div>

          {/* Network */}
          <div className="glass-panel rounded-2xl border border-slate-200/80 p-3.5 shadow-xs">
            <div className="flex items-center justify-between text-slate-500">
              <span className="text-[11px] font-medium">Network</span>
              <Wifi className="h-4 w-4 text-emerald-600" strokeWidth={1.75} />
            </div>
            <div className="mt-2 space-y-1 font-mono text-xs text-slate-900">
              <div className="flex items-center gap-1">
                <ArrowDown className="h-3.5 w-3.5 text-emerald-600" strokeWidth={2} />
                <span>{stats ? formatKbps(stats.network.down_kbps) : "--"}</span>
              </div>
              <div className="flex items-center gap-1">
                <ArrowUp className="h-3.5 w-3.5 text-blue-600" strokeWidth={2} />
                <span>{stats ? formatKbps(stats.network.up_kbps) : "--"}</span>
              </div>
            </div>
            <p className="mt-1.5 truncate text-[10px] text-slate-500">
              {primaryIface ? primaryIface.name : "No active interface"}
            </p>
          </div>
        </div>

        {/* Disk Usage */}
        {stats && stats.disk.length > 0 && (
          <section className="glass-panel rounded-2xl border border-slate-200/80 p-3.5 shadow-xs">
            <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-slate-900">
              <HardDrive className="h-4 w-4 text-slate-500" strokeWidth={1.75} />
              <span>Storage</span>
            </div>
            <div className="space-y-2.5">
              {stats.disk.map((d) => (
                <div key={d.mount}>
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-mono font-medium text-slate-800">{d.mount}</span>
                    <span className="font-mono text-slate-500">
                      {Math.round(d.used_gb)} / {Math.round(d.total_gb)} GB ({Math.round(d.percent)}%)
                    </span>
                  </div>
                  <MeterBar percent={d.percent} />
                </div>
              ))}
            </div>
          </section>
        )}

        {/* Quick Controls: Volume + Lock Screen */}
        <section className="glass-panel rounded-3xl border border-slate-200/80 p-4 shadow-xs">
          <h3 className="text-xs font-semibold text-slate-900">Quick Actions</h3>

          {/* Volume slider */}
          <div className="mt-3 flex items-center gap-3">
            <button
              type="button"
              aria-label={volume?.muted ? "Unmute audio" : "Mute audio"}
              onClick={onToggleMute}
              className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border transition active:scale-95 ${
                volume?.muted
                  ? "border-rose-200 bg-rose-50 text-rose-600"
                  : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              {volume?.muted ? (
                <VolumeX className="h-4 w-4" strokeWidth={1.75} />
              ) : (
                <Volume2 className="h-4 w-4" strokeWidth={1.75} />
              )}
            </button>

            <div className="flex-1">
              <div className="mb-1 flex items-center justify-between text-[11px]">
                <span className="font-medium text-slate-600">Master Volume</span>
                <span className="font-mono font-semibold text-slate-900">
                  {volume ? (volume.muted ? "Muted" : `${volumePercent}%`) : "--"}
                </span>
              </div>
              <input
                type="range"
                min={0}
                max={100}
                step={1}
                aria-label="Master volume"
                value={volumePercent}
                onChange={(e) => onVolumeChange(Number(e.target.value) / 100)}
                className="h-2 w-full cursor-pointer appearance-none rounded-lg bg-slate-200 accent-blue-600"
              />
            </div>
          </div>

          {/* Lock Screen button with 2-step tap confirmation */}
          <button
            type="button"
            disabled={locking}
            onClick={() => void handleLockClick()}
            className={`mt-4 flex w-full items-center justify-center gap-2 rounded-2xl border py-3 text-xs font-semibold transition active:scale-[0.99] disabled:opacity-50 ${
              confirmLock
                ? "border-amber-300 bg-amber-50 text-amber-900"
                : "border-slate-200 bg-white text-slate-800 hover:bg-slate-50"
            }`}
          >
            {locking ? (
              <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} />
            ) : (
              <Lock className="h-4 w-4" strokeWidth={1.75} />
            )}
            <span>
              {locking
                ? "Locking workstation..."
                : confirmLock
                  ? "Tap again to confirm Lock Windows"
                  : "Lock Windows Screen"}
            </span>
          </button>
        </section>

        {/* Emergency Kill-Switch */}
        <SlideToKillSwitch busy={killing} onTrigger={onKillSwitch} />

        {/* Top Processes */}
        <section className="glass-panel rounded-3xl border border-slate-200/80 p-4 shadow-xs">
          <div className="mb-2.5 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-blue-600" strokeWidth={1.75} />
              <h3 className="text-xs font-semibold text-slate-900">Top Processes</h3>
            </div>
            <span className="font-mono text-[10px] text-slate-400">
              {processes.length} active
            </span>
          </div>

          {processes.length === 0 ? (
            <p className="py-3 text-center text-xs text-slate-400">
              {loading ? "Loading processes..." : "No process data available."}
            </p>
          ) : (
            <div className="divide-y divide-slate-100">
              {processes.map((proc) => (
                <div
                  key={proc.pid}
                  className="flex items-center justify-between gap-2 py-2 text-xs"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium text-slate-800">{proc.name}</p>
                    <p className="font-mono text-[10px] text-slate-400">PID {proc.pid}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-3 font-mono text-[11px]">
                    <span className="text-slate-600">{proc.cpu_percent.toFixed(1)}%</span>
                    <span className="w-16 text-right text-slate-500">
                      {Math.round(proc.memory_mb)} MB
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
