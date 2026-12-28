import { useCallback, useEffect, useRef, useState } from "react";
import { loadQuality, saveQuality } from "../lib/api";
import { mimeOf, parseFrame } from "../lib/frame";
import { ManagedSocket } from "../lib/socket";
import type { FatalKind, MonitorInfo, Quality, ScreenHello, SocketStatus } from "../lib/types";

export interface StreamStats {
  fps: number;
  kbps: number;
  width: number;
  height: number;
}

export function useScreenStream(onFatal: (k: FatalKind) => void) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const sockRef = useRef<ManagedSocket | null>(null);
  const [status, setStatus] = useState<SocketStatus>("idle");
  const [quality, setQualityState] = useState<Quality>(loadQuality);
  const [monitors, setMonitors] = useState<MonitorInfo[]>([]);
  const [monitor, setMonitorState] = useState(1);
  const [hasFrame, setHasFrame] = useState(false);
  const [stats, setStats] = useState<StreamStats>({ fps: 0, kbps: 0, width: 0, height: 0 });
  const qualityRef = useRef(quality);
  const fatalRef = useRef(onFatal);
  fatalRef.current = onFatal;

  useEffect(() => {
    let frames = 0;
    let bytes = 0;
    let dims = { width: 0, height: 0 };
    let decoding = false;
    let pending: ArrayBuffer | null = null;
    let alive = true;

    const draw = async (buf: ArrayBuffer): Promise<void> => {
      const f = parseFrame(buf);
      if (!f) return;
      decoding = true;
      try {
        const bmp = await createImageBitmap(new Blob([f.payload as BlobPart], { type: mimeOf(f.format) }));
        const c = canvasRef.current;
        if (c && alive) {
          if (c.width !== f.width || c.height !== f.height) {
            c.width = f.width;
            c.height = f.height;
          }
          c.getContext("2d")?.drawImage(bmp, 0, 0);
          setHasFrame(true);
          frames++;
          bytes += buf.byteLength;
          dims = { width: f.width, height: f.height };
        }
        bmp.close();
      } catch {
        /* undecodable frame: skip */
      }
      sockRef.current?.sendJson({ type: "ack", seq: f.seq }); // ack even on skip so the server keeps sending
      decoding = false;
      if (pending) {
        const next = pending;
        pending = null;
        void draw(next);
      }
    };

    const sock = new ManagedSocket("/ws/screen", {
      onStatus: setStatus,
      onFatal: (k) => fatalRef.current(k),
      onOpen: () => {
        sock.sendJson({ type: "config", quality: qualityRef.current });
      },
      onText: (m) => {
        if (m.type === "hello") {
          const h = m as unknown as ScreenHello;
          setMonitors(h.monitors);
          setMonitorState(h.active_monitor);
        } else if (m.type === "ping") sock.sendJson({ type: "pong", t: m.t });
        else if (m.type === "config_applied" && typeof m.monitor === "number") setMonitorState(m.monitor);
      },
      onBinary: (buf) => {
        if (decoding) pending = buf; // keep only the newest while decoding
        else void draw(buf);
      },
    });
    sockRef.current = sock;
    sock.start();

    const t = window.setInterval(() => {
      setStats({ fps: frames, kbps: Math.round((bytes * 8) / 1000), ...dims });
      frames = 0;
      bytes = 0;
    }, 1000);

    const onVis = () => sock.sendJson({ type: document.hidden ? "pause" : "resume" });
    document.addEventListener("visibilitychange", onVis);

    return () => {
      alive = false;
      window.clearInterval(t);
      document.removeEventListener("visibilitychange", onVis);
      sock.stop();
      sockRef.current = null;
    };
  }, []);

  const setQuality = useCallback((q: Quality) => {
    qualityRef.current = q;
    setQualityState(q);
    saveQuality(q);
    sockRef.current?.sendJson({ type: "config", quality: q });
  }, []);

  const setMonitor = useCallback((m: number) => {
    setMonitorState(m);
    sockRef.current?.sendJson({ type: "config", monitor: m });
  }, []);

  return { canvasRef, status, quality, setQuality, monitors, monitor, setMonitor, hasFrame, stats };
}
