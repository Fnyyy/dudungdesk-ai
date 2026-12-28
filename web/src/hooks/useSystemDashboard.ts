import { useCallback, useEffect, useRef, useState } from "react";
import {
  getSystemProcesses,
  getSystemStats,
  getVolume,
  lockWorkstation,
  setVolume,
  triggerKillSwitch,
} from "../lib/api";
import type { ProcessItem, SystemStats, VolumeState } from "../lib/types";

export function useSystemDashboard(active: boolean, onKilled: () => void) {
  const [stats, setStats] = useState<SystemStats | null>(null);
  const [processes, setProcesses] = useState<ProcessItem[]>([]);
  const [volume, setVolumeState] = useState<VolumeState | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [locking, setLocking] = useState(false);
  const [killing, setKilling] = useState(false);

  const volumeDebounceRef = useRef<number | null>(null);
  const noticeTimerRef = useRef<number | null>(null);

  const flashNotice = useCallback((msg: string) => {
    setActionNotice(msg);
    if (noticeTimerRef.current !== null) window.clearTimeout(noticeTimerRef.current);
    noticeTimerRef.current = window.setTimeout(() => setActionNotice(null), 3200);
  }, []);

  const fetchStatsAndVolume = useCallback(async (withVolume = false) => {
    try {
      const [s, v] = await Promise.all([
        getSystemStats(),
        withVolume ? getVolume().catch(() => null) : Promise.resolve(null),
      ]);
      setStats(s);
      if (v) setVolumeState(v);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal memuat metrik sistem.");
    }
  }, []);

  const fetchProcesses = useCallback(async () => {
    try {
      const res = await getSystemProcesses(15);
      setProcesses(res.items ?? []);
    } catch {
      // Non-fatal
    }
  }, []);

  // Poll only when tab is active AND page is visible
  useEffect(() => {
    if (!active) return;

    let statsTimer: number | null = null;
    let procTimer: number | null = null;

    const startPolling = () => {
      if (document.visibilityState !== "visible") return;
      setLoading((prev) => (stats === null ? true : prev));
      void Promise.all([fetchStatsAndVolume(true), fetchProcesses()]).finally(() => {
        setLoading(false);
      });

      if (statsTimer === null) {
        statsTimer = window.setInterval(() => {
          if (document.visibilityState === "visible") {
            void fetchStatsAndVolume(false);
          }
        }, 3000);
      }

      if (procTimer === null) {
        procTimer = window.setInterval(() => {
          if (document.visibilityState === "visible") {
            void fetchProcesses();
          }
        }, 6000);
      }
    };

    const stopPolling = () => {
      if (statsTimer !== null) {
        window.clearInterval(statsTimer);
        statsTimer = null;
      }
      if (procTimer !== null) {
        window.clearInterval(procTimer);
        procTimer = null;
      }
    };

    const handleVisibility = () => {
      if (document.visibilityState === "visible") {
        startPolling();
      } else {
        stopPolling();
      }
    };

    startPolling();
    document.addEventListener("visibilitychange", handleVisibility);

    return () => {
      stopPolling();
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [active, fetchProcesses, fetchStatsAndVolume]);

  useEffect(() => {
    return () => {
      if (volumeDebounceRef.current !== null) window.clearTimeout(volumeDebounceRef.current);
      if (noticeTimerRef.current !== null) window.clearTimeout(noticeTimerRef.current);
    };
  }, []);

  const updateVolumeLevel = useCallback((nextLevel: number) => {
    const clamped = Math.max(0, Math.min(1, Number(nextLevel.toFixed(2))));
    setVolumeState((prev) => ({ level: clamped, muted: prev?.muted ?? false }));

    if (volumeDebounceRef.current !== null) {
      window.clearTimeout(volumeDebounceRef.current);
    }
    volumeDebounceRef.current = window.setTimeout(() => {
      void setVolume({ level: clamped })
        .then((res) => setVolumeState(res))
        .catch((err) => {
          setError(err instanceof Error ? err.message : "Gagal mengatur volume.");
        });
    }, 140);
  }, []);

  const toggleMute = useCallback(async () => {
    const nextMuted = !(volume?.muted ?? false);
    setVolumeState((prev) => ({ level: prev?.level ?? 0.5, muted: nextMuted }));
    try {
      const res = await setVolume({ muted: nextMuted });
      setVolumeState(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal mengubah status mute.");
    }
  }, [volume]);

  const lockScreen = useCallback(async () => {
    setLocking(true);
    setError(null);
    try {
      await lockWorkstation();
      flashNotice("Windows workstation locked.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal mengunci layar Windows.");
    } finally {
      setLocking(false);
    }
  }, [flashNotice]);

  const activateKillSwitch = useCallback(
    async (lockWindows: boolean) => {
      setKilling(true);
      setError(null);
      try {
        await triggerKillSwitch("Emergency kill-switch triggered from mobile PWA", lockWindows);
        onKilled();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Gagal mengaktifkan Kill-Switch.");
      } finally {
        setKilling(false);
      }
    },
    [onKilled],
  );

  return {
    stats,
    processes,
    volume,
    loading,
    error,
    actionNotice,
    locking,
    killing,
    updateVolumeLevel,
    toggleMute,
    lockScreen,
    activateKillSwitch,
    refreshNow: () => {
      void fetchStatsAndVolume(true);
      void fetchProcesses();
    },
  };
}
