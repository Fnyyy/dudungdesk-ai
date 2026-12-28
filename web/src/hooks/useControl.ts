import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ManagedSocket } from "../lib/socket";
import type { Button, ControlEvent, FatalKind, SocketStatus } from "../lib/types";

export interface Control {
  status: SocketStatus;
  screen: { width: number; height: number } | null;
  lastError: string | null;
  send: (e: ControlEvent) => void;
  move: (dx: number, dy: number) => void;
  abs: (x: number, y: number) => void;
  scroll: (dy: number) => void;
  click: (b?: Button, count?: number) => void;
  tap: (x: number, y: number, b?: Button, count?: number) => void;
  down: (b?: Button) => void;
  up: (b?: Button) => void;
  key: (k: string) => void;
  hotkey: (keys: string[]) => void;
  text: (t: string) => void;
}

const MOVE_MS = 16; // relative motion (server coalesces to <=120 Hz)
const SLOW_MS = 34; // abs / scroll are rate-limited to 60 msg/s: stay at ~30

export function useControl(onFatal: (k: FatalKind) => void): Control {
  const sockRef = useRef<ManagedSocket | null>(null);
  const acc = useRef({ dx: 0, dy: 0, sy: 0, abs: null as null | { x: number; y: number } });
  const fatalRef = useRef(onFatal);
  fatalRef.current = onFatal;
  const [status, setStatus] = useState<SocketStatus>("idle");
  const [screen, setScreen] = useState<{ width: number; height: number } | null>(null);
  const [lastError, setLastError] = useState<string | null>(null);

  useEffect(() => {
    const sock = new ManagedSocket("/ws/control", {
      onStatus: setStatus,
      onFatal: (k) => fatalRef.current(k),
      onText: (m) => {
        if (m.type === "hello") setScreen(m.screen as { width: number; height: number });
        else if (m.type === "ping") sock.sendJson({ type: "pong", t: m.t });
        else if (m.type === "error") setLastError(`${m.code}: ${m.message}`);
      },
    });
    sockRef.current = sock;
    sock.start();

    const fast = window.setInterval(() => {
      const a = acc.current;
      if (a.dx || a.dy) {
        if (sock.sendJson({ type: "mouse_move", dx: a.dx, dy: a.dy })) a.dx = a.dy = 0;
      }
    }, MOVE_MS);
    const slow = window.setInterval(() => {
      const a = acc.current;
      if (a.sy && sock.sendJson({ type: "scroll", dy: a.sy })) a.sy = 0;
      if (a.abs && sock.sendJson({ type: "mouse_abs", x: a.abs.x, y: a.abs.y })) a.abs = null;
    }, SLOW_MS);

    return () => {
      window.clearInterval(fast);
      window.clearInterval(slow);
      sock.stop();
      sockRef.current = null;
    };
  }, []);

  // push pending motion/scroll/abs first so click/key ordering matches what the user did
  const flush = useCallback(() => {
    const s = sockRef.current;
    const a = acc.current;
    if (!s) return;
    if (a.dx || a.dy) {
      if (s.sendJson({ type: "mouse_move", dx: a.dx, dy: a.dy })) a.dx = a.dy = 0;
    }
    if (a.abs && s.sendJson({ type: "mouse_abs", x: a.abs.x, y: a.abs.y })) a.abs = null;
    if (a.sy && s.sendJson({ type: "scroll", dy: a.sy })) a.sy = 0;
  }, []);

  const send = useCallback(
    (e: ControlEvent) => {
      flush();
      sockRef.current?.sendJson(e);
    },
    [flush],
  );

  return useMemo<Control>(
    () => ({
      status,
      screen,
      lastError,
      send,
      move: (dx, dy) => {
        acc.current.dx += dx;
        acc.current.dy += dy;
      },
      abs: (x, y) => {
        acc.current.abs = { x, y };
      },
      scroll: (dy) => {
        acc.current.sy += dy;
      },
      click: (button = "left", count = 1) => send({ type: "mouse_click", button, count }),
      tap: (x, y, button = "left", count = 1) => send({ type: "mouse_tap", x, y, button, count }),
      down: (button = "left") => send({ type: "mouse_down", button }),
      up: (button = "left") => send({ type: "mouse_up", button }),
      key: (key) => send({ type: "key", key }),
      hotkey: (keys) => send({ type: "hotkey", keys }),
      text: (text) => send({ type: "text", text }),
    }),
    [status, screen, lastError, send],
  );
}

