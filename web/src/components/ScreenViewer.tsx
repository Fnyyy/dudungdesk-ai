import { useCallback, useEffect, useRef, useState } from "react";
import { Maximize2, MousePointer2, ZoomIn, ZoomOut } from "lucide-react";
import type { Control } from "../hooks/useControl";
import type { ControlMode } from "../lib/types";

interface Props {
  canvasRef: React.RefObject<HTMLCanvasElement>;
  control: Control;
  mode: ControlMode;
  sensitivity?: number;
  splitTrackpad?: boolean;
}

interface Ptr {
  x: number;
  y: number;
}

interface ZoomState {
  scale: number;
  tx: number;
  ty: number;
}

interface TapRipple {
  id: number;
  xPct: number;
  yPct: number;
  right: boolean;
}

const MIN_SCALE = 1;
const MAX_SCALE = 4;
const TAP_MS = 280;
const TAP_SLOP = 10;
const DOUBLE_TAP_MS = 320;
const LONG_PRESS_MS = 450;
const SCROLL_PX_PER_NOTCH = 28;

/** Dedicated glass touchpad below the screen so fingers never block small Windows UI. */
function SplitTouchpad({ control, sensitivity }: { control: Control; sensitivity: number }) {
  const padRef = useRef<HTMLDivElement>(null);
  const ctl = useRef(control);
  ctl.current = control;
  const sensRef = useRef(sensitivity);
  sensRef.current = sensitivity;

  useEffect(() => {
    const el = padRef.current;
    if (!el) return;

    const ptrs = new Map<number, Ptr>();
    let startT = 0;
    let startPos: Ptr = { x: 0, y: 0 };
    let moved = false;
    let maxPtrs = 0;
    let lastTapEnd = 0;
    let lastTapPos: Ptr = { x: 0, y: 0 };
    let dragging = false;
    let lastMid: Ptr | null = null;

    const mid = (): Ptr => {
      const v = [...ptrs.values()];
      return {
        x: v.reduce((s, p) => s + p.x, 0) / v.length,
        y: v.reduce((s, p) => s + p.y, 0) / v.length,
      };
    };

    const down = (e: PointerEvent) => {
      el.setPointerCapture(e.pointerId);
      ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
      maxPtrs = Math.max(maxPtrs, ptrs.size);
      if (ptrs.size === 1) {
        startT = performance.now();
        startPos = { x: e.clientX, y: e.clientY };
        moved = false;
        maxPtrs = 1;
        if (
          startT - lastTapEnd < DOUBLE_TAP_MS &&
          Math.hypot(startPos.x - lastTapPos.x, startPos.y - lastTapPos.y) < 40
        ) {
          dragging = true;
          ctl.current.down("left");
        }
      } else {
        lastMid = mid();
        moved = false;
      }
    };

    const move = (e: PointerEvent) => {
      const prev = ptrs.get(e.pointerId);
      if (!prev) return;
      const cur = { x: e.clientX, y: e.clientY };
      ptrs.set(e.pointerId, cur);
      if (Math.hypot(cur.x - startPos.x, cur.y - startPos.y) > TAP_SLOP) moved = true;

      if (ptrs.size >= 2) {
        const m = mid();
        if (lastMid && Math.abs(m.y - lastMid.y) > 0) {
          moved = true;
          ctl.current.scroll((m.y - lastMid.y) / SCROLL_PX_PER_NOTCH);
        }
        lastMid = m;
        return;
      }
      ctl.current.move((cur.x - prev.x) * sensRef.current, (cur.y - prev.y) * sensRef.current);
    };

    const up = (e: PointerEvent) => {
      const last = ptrs.get(e.pointerId);
      if (!last) return;
      ptrs.delete(e.pointerId);
      if (ptrs.size > 0) {
        lastMid = mid();
        return;
      }
      lastMid = null;
      const dur = performance.now() - startT;
      if (dragging) {
        dragging = false;
        ctl.current.up("left");
        lastTapEnd = 0;
        return;
      }
      if (!moved && dur < (maxPtrs >= 2 ? 350 : TAP_MS)) {
        if (maxPtrs >= 2) {
          ctl.current.click("right");
        } else {
          ctl.current.click("left");
          lastTapEnd = performance.now();
          lastTapPos = { x: last.x, y: last.y };
        }
      }
      maxPtrs = 0;
    };

    const cancel = (e: PointerEvent) => {
      ptrs.delete(e.pointerId);
      if (dragging) {
        dragging = false;
        ctl.current.up("left");
      }
    };

    el.addEventListener("pointerdown", down);
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", cancel);
    return () => {
      el.removeEventListener("pointerdown", down);
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", up);
      el.removeEventListener("pointercancel", cancel);
    };
  }, []);

  return (
    <div
      ref={padRef}
      className="glass-panel mt-2 flex h-36 w-full shrink-0 select-none flex-col items-center justify-center rounded-2xl border border-slate-200/90 text-slate-400 shadow-xs"
      style={{ touchAction: "none", WebkitUserSelect: "none", WebkitTouchCallout: "none" }}
    >
      <MousePointer2 className="h-4 w-4 text-slate-400" strokeWidth={1.75} />
      <p className="mt-1 text-[11px] font-medium text-slate-500">Precision Trackpad</p>
      <p className="text-[10px] text-slate-400">1-jari geser/tap • 2-jari klik kanan/scroll</p>
    </div>
  );
}

export default function ScreenViewer({
  canvasRef,
  control,
  mode,
  sensitivity = 2.1,
  splitTrackpad = false,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const ctl = useRef(control);
  ctl.current = control;
  const modeRef = useRef(mode);
  modeRef.current = mode;
  const sensRef = useRef(sensitivity);
  sensRef.current = sensitivity;

  const [zoom, setZoom] = useState<ZoomState>({ scale: 1, tx: 0, ty: 0 });
  const zoomRef = useRef<ZoomState>(zoom);
  zoomRef.current = zoom;

  const [ripple, setRipple] = useState<TapRipple | null>(null);
  const rippleIdRef = useRef(0);

  const clampZoom = useCallback((scale: number, tx: number, ty: number): ZoomState => {
    const s = Math.max(MIN_SCALE, Math.min(MAX_SCALE, scale));
    if (s <= 1.02) return { scale: 1, tx: 0, ty: 0 };
    const box = containerRef.current;
    if (!box) return { scale: s, tx, ty };
    const maxX = ((s - 1) * box.clientWidth) / 2;
    const maxY = ((s - 1) * box.clientHeight) / 2;
    return {
      scale: s,
      tx: Math.max(-maxX, Math.min(maxX, tx)),
      ty: Math.max(-maxY, Math.min(maxY, ty)),
    };
  }, []);

  const stepZoom = useCallback(
    (delta: number) => {
      setZoom((prev) => clampZoom(prev.scale + delta, prev.tx, prev.ty));
    },
    [clampZoom],
  );

  const resetZoom = useCallback(() => {
    setZoom({ scale: 1, tx: 0, ty: 0 });
  }, []);

  useEffect(() => {
    const container = containerRef.current;
    const canvas = canvasRef.current;
    if (!container || !canvas) return;

    const ptrs = new Map<number, Ptr>();
    let startT = 0;
    let startPos: Ptr = { x: 0, y: 0 };
    let moved = false;
    let maxPtrs = 0;
    let lastTapEnd = 0;
    let lastTapPos: Ptr = { x: 0, y: 0 };
    let dragging = false;
    let longTimer: number | undefined;
    let longFired = false;

    let pinchStartDist = 0;
    let pinchStartScale = 1;
    let lastMid: Ptr | null = null;
    let didPinch = false;

    const norm = (p: Ptr) => {
      const r = canvas.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) return { x: 0.5, y: 0.5 };
      return {
        x: Math.min(1, Math.max(0, (p.x - r.left) / r.width)),
        y: Math.min(1, Math.max(0, (p.y - r.top) / r.height)),
      };
    };

    const getTwo = (): [Ptr, Ptr] | null => {
      const v = [...ptrs.values()];
      return v.length >= 2 ? [v[0], v[1]] : null;
    };

    const getMidAndDist = () => {
      const pair = getTwo();
      if (!pair) return null;
      const [a, b] = pair;
      return {
        mid: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 },
        dist: Math.hypot(b.x - a.x, b.y - a.y),
      };
    };

    const showRipple = (x: number, y: number, right: boolean) => {
      rippleIdRef.current += 1;
      const id = rippleIdRef.current;
      setRipple({ id, xPct: x * 100, yPct: y * 100, right });
      window.setTimeout(() => {
        setRipple((cur) => (cur?.id === id ? null : cur));
      }, 420);
    };

    const clearLong = () => window.clearTimeout(longTimer);

    const down = (e: PointerEvent) => {
      if ((e.target as HTMLElement | null)?.closest("[data-zoom-ui]")) return;
      container.setPointerCapture(e.pointerId);
      ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
      maxPtrs = Math.max(maxPtrs, ptrs.size);

      if (ptrs.size === 1) {
        startT = performance.now();
        startPos = { x: e.clientX, y: e.clientY };
        moved = false;
        longFired = false;
        didPinch = false;
        maxPtrs = 1;

        if (
          modeRef.current === "trackpad" &&
          startT - lastTapEnd < DOUBLE_TAP_MS &&
          Math.hypot(startPos.x - lastTapPos.x, startPos.y - lastTapPos.y) < 40
        ) {
          dragging = true;
          ctl.current.down("left");
        }

        if (modeRef.current === "direct") {
          clearLong();
          longTimer = window.setTimeout(() => {
            if (!moved && ptrs.size === 1) {
              longFired = true;
              const n = norm(startPos);
              ctl.current.tap(n.x, n.y, "right");
              showRipple(n.x, n.y, true);
            }
          }, LONG_PRESS_MS);
        }
      } else if (ptrs.size === 2) {
        clearLong();
        if (dragging) {
          dragging = false;
          ctl.current.up("left");
        }
        const md = getMidAndDist();
        if (md) {
          pinchStartDist = Math.max(10, md.dist);
          pinchStartScale = zoomRef.current.scale;
          lastMid = md.mid;
        }
        didPinch = false;
      }
    };

    const move = (e: PointerEvent) => {
      const prev = ptrs.get(e.pointerId);
      if (!prev) return;
      const cur = { x: e.clientX, y: e.clientY };
      ptrs.set(e.pointerId, cur);

      if (Math.hypot(cur.x - startPos.x, cur.y - startPos.y) > TAP_SLOP) {
        moved = true;
        clearLong();
      }

      if (ptrs.size >= 2) {
        const md = getMidAndDist();
        if (!md || !lastMid) return;

        const distDelta = Math.abs(md.dist - pinchStartDist);
        const dy = md.mid.y - lastMid.y;
        const dx = md.mid.x - lastMid.x;

        if (didPinch || distDelta > 14 || zoomRef.current.scale > 1.05) {
          didPinch = true;
          moved = true;
          const nextScale = pinchStartScale * (md.dist / Math.max(10, pinchStartDist));
          const z = zoomRef.current;
          setZoom(clampZoom(nextScale, z.tx + dx, z.ty + dy));
        } else if (Math.abs(dy) > 2) {
          moved = true;
          ctl.current.scroll(dy / SCROLL_PX_PER_NOTCH);
        }
        lastMid = md.mid;
        return;
      }

      if (modeRef.current === "trackpad") {
        ctl.current.move((cur.x - prev.x) * sensRef.current, (cur.y - prev.y) * sensRef.current);
      } else if (moved && !longFired) {
        if (zoomRef.current.scale > 1.05) {
          const z = zoomRef.current;
          setZoom(clampZoom(z.scale, z.tx + (cur.x - prev.x), z.ty + (cur.y - prev.y)));
        } else {
          const n = norm(cur);
          ctl.current.abs(n.x, n.y);
        }
      }
    };

    const up = (e: PointerEvent) => {
      const last = ptrs.get(e.pointerId);
      if (!last) return;
      ptrs.delete(e.pointerId);
      clearLong();

      if (ptrs.size > 0) {
        const md = getMidAndDist();
        lastMid = md ? md.mid : null;
        return;
      }
      lastMid = null;

      const dur = performance.now() - startT;
      if (dragging) {
        dragging = false;
        ctl.current.up("left");
        lastTapEnd = 0;
        return;
      }

      if (!moved && !longFired && !didPinch && dur < (maxPtrs >= 2 ? 350 : TAP_MS)) {
        const n = norm(last);
        if (maxPtrs >= 2) {
          if (modeRef.current === "trackpad") ctl.current.click("right");
          else {
            ctl.current.tap(n.x, n.y, "right");
            showRipple(n.x, n.y, true);
          }
        } else if (modeRef.current === "trackpad") {
          ctl.current.click("left");
          lastTapEnd = performance.now();
          lastTapPos = { x: last.x, y: last.y };
        } else {
          ctl.current.tap(n.x, n.y, "left");
          showRipple(n.x, n.y, false);
        }
      }
      maxPtrs = 0;
      didPinch = false;
    };

    const cancel = (e: PointerEvent) => {
      ptrs.delete(e.pointerId);
      clearLong();
      if (dragging) {
        dragging = false;
        ctl.current.up("left");
      }
    };

    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      if (e.ctrlKey) {
        stepZoom(-e.deltaY * 0.005);
      } else {
        ctl.current.scroll(-e.deltaY / 100);
      }
    };

    const ctx = (e: Event) => e.preventDefault();

    container.addEventListener("pointerdown", down);
    container.addEventListener("pointermove", move);
    container.addEventListener("pointerup", up);
    container.addEventListener("pointercancel", cancel);
    container.addEventListener("wheel", wheel, { passive: false });
    container.addEventListener("contextmenu", ctx);
    return () => {
      clearLong();
      container.removeEventListener("pointerdown", down);
      container.removeEventListener("pointermove", move);
      container.removeEventListener("pointerup", up);
      container.removeEventListener("pointercancel", cancel);
      container.removeEventListener("wheel", wheel);
      container.removeEventListener("contextmenu", ctx);
    };
  }, [canvasRef, clampZoom, stepZoom]);

  const isZoomed = zoom.scale > 1.02;

  return (
    <div className="flex h-full w-full flex-col">
      <div
        ref={containerRef}
        className="relative flex min-h-0 w-full flex-1 select-none items-center justify-center overflow-hidden rounded-2xl border border-slate-200/80 bg-slate-900 shadow-xs"
        style={{
          touchAction: "none",
          WebkitUserSelect: "none",
          WebkitTouchCallout: "none",
        }}
      >
        <div
          className="flex h-full w-full items-center justify-center"
          style={{
            transform: `translate3d(${zoom.tx}px, ${zoom.ty}px, 0) scale(${zoom.scale})`,
            transformOrigin: "center center",
            willChange: "transform",
          }}
        >
          <div className="relative inline-flex max-h-full max-w-full items-center justify-center">
            <canvas
              ref={canvasRef}
              width={16}
              height={9}
              className="block max-h-full max-w-full object-contain"
              style={{ cursor: mode === "trackpad" ? "none" : "crosshair" }}
            />
            {ripple && (
              <span
                key={ripple.id}
                style={{ left: `${ripple.xPct}%`, top: `${ripple.yPct}%` }}
                className={`pointer-events-none absolute h-7 w-7 -translate-x-1/2 -translate-y-1/2 animate-ping rounded-full border-2 ${
                  ripple.right
                    ? "border-amber-400 bg-amber-400/25"
                    : "border-blue-400 bg-blue-400/25"
                }`}
              />
            )}
          </div>
        </div>

        {/* Floating glass zoom pill */}
        <div
          data-zoom-ui="true"
          className="glass-panel absolute bottom-2.5 right-2.5 flex items-center gap-1 rounded-full border border-white/70 p-1 shadow-md"
        >
          <button
            type="button"
            aria-label="Zoom out"
            disabled={!isZoomed}
            onClick={() => stepZoom(-0.5)}
            className="flex h-7 w-7 items-center justify-center rounded-full text-slate-700 transition active:scale-90 hover:bg-slate-100 disabled:opacity-35"
          >
            <ZoomOut className="h-3.5 w-3.5" strokeWidth={2} />
          </button>

          <button
            type="button"
            aria-label="Reset zoom"
            onClick={resetZoom}
            className="min-w-[40px] rounded-full px-1.5 py-0.5 font-mono text-[11px] font-semibold text-slate-800 transition hover:bg-slate-100"
          >
            {zoom.scale.toFixed(1)}x
          </button>

          <button
            type="button"
            aria-label="Zoom in"
            disabled={zoom.scale >= MAX_SCALE - 0.05}
            onClick={() => stepZoom(0.5)}
            className="flex h-7 w-7 items-center justify-center rounded-full text-slate-700 transition active:scale-90 hover:bg-slate-100 disabled:opacity-35"
          >
            <ZoomIn className="h-3.5 w-3.5" strokeWidth={2} />
          </button>

          {isZoomed && (
            <button
              type="button"
              aria-label="Fit screen"
              onClick={resetZoom}
              className="flex h-7 w-7 items-center justify-center rounded-full bg-blue-600 text-white transition active:scale-90"
            >
              <Maximize2 className="h-3 w-3" strokeWidth={2} />
            </button>
          )}
        </div>

        <div className="pointer-events-none absolute left-2.5 top-2.5 rounded-full bg-slate-900/60 px-2.5 py-0.5 text-[10px] font-medium text-white/90 backdrop-blur-md">
          {mode === "direct"
            ? isZoomed
              ? "Geser untuk pan • Tap untuk klik"
              : "Tap untuk klik • Cubit untuk zoom"
            : "Trackpad • Cubit untuk zoom"}
        </div>
      </div>

      {mode === "trackpad" && splitTrackpad && (
        <SplitTouchpad control={control} sensitivity={sensitivity} />
      )}
    </div>
  );
}
