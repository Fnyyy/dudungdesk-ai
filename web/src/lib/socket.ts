import { agentBase, getTicket, ApiError } from "./api";
import type { FatalKind, SocketStatus } from "./types";

export interface SocketHandlers {
  onStatus?: (s: SocketStatus) => void;
  onOpen?: () => void;
  onText?: (msg: Record<string, unknown>) => void;
  onBinary?: (buf: ArrayBuffer) => void;
  onFatal?: (kind: FatalKind) => void;
}

export function wsUrl(path: string, ticket: string): string {
  const base = agentBase() || window.location.origin;
  const u = new URL(path, base);
  u.protocol = u.protocol === "https:" ? "wss:" : "ws:";
  u.searchParams.set("ticket", ticket);
  return u.toString();
}

/**
 * WebSocket with one-time ticket auth, exponential-backoff reconnect (contract 0.2),
 * and instant mobile recovery on iOS/Android visibilitychange + network online events.
 */
export class ManagedSocket {
  private ws: WebSocket | null = null;
  private gen = 0;
  private timer: number | undefined;
  private attempt = 0;
  private active = false;
  status: SocketStatus = "idle";

  constructor(
    private path: string,
    private h: SocketHandlers,
  ) {}

  start(): void {
    this.stop();
    this.active = true;
    document.addEventListener("visibilitychange", this.handleWake);
    window.addEventListener("online", this.handleWake);
    const gen = ++this.gen;
    void this.connect(gen);
  }

  stop(): void {
    this.active = false;
    this.gen++;
    window.clearTimeout(this.timer);
    document.removeEventListener("visibilitychange", this.handleWake);
    window.removeEventListener("online", this.handleWake);
    const ws = this.ws;
    this.ws = null;
    if (ws) {
      ws.onopen = ws.onmessage = ws.onclose = ws.onerror = null;
      ws.close(1000);
    }
    this.setStatus("closed");
  }

  sendJson(obj: unknown): boolean {
    if (this.ws?.readyState !== WebSocket.OPEN) return false;
    this.ws.send(JSON.stringify(obj));
    return true;
  }

  private handleWake = (): void => {
    if (!this.active) return;
    if (document.visibilityState === "visible" && navigator.onLine) {
      if (!this.ws || this.ws.readyState === WebSocket.CLOSED || this.ws.readyState === WebSocket.CLOSING) {
        window.clearTimeout(this.timer);
        this.attempt = 0;
        const gen = ++this.gen;
        void this.connect(gen);
      }
    }
  };

  private setStatus(s: SocketStatus): void {
    this.status = s;
    this.h.onStatus?.(s);
  }

  private scheduleReconnect(gen: number): void {
    if (!this.active) return;
    const delay = Math.min(8000, 500 * 2 ** this.attempt++);
    this.setStatus("reconnecting");
    this.timer = window.setTimeout(() => gen === this.gen && void this.connect(gen), delay);
  }

  private async connect(gen: number): Promise<void> {
    if (!this.active || gen !== this.gen) return;
    if (this.attempt === 0) this.setStatus("connecting");
    let ticket: string;
    try {
      ticket = await getTicket();
    } catch (e) {
      if (gen !== this.gen || !this.active) return;
      if (e instanceof ApiError && (e.status === 401 || e.code === "kill_switch_active")) {
        this.active = false;
        this.gen++;
        this.setStatus("closed");
        this.h.onFatal?.(e.code === "kill_switch_active" ? "killed" : "auth");
        return;
      }
      this.scheduleReconnect(gen);
      return;
    }
    if (gen !== this.gen || !this.active) return;
    const ws = new WebSocket(wsUrl(this.path, ticket));
    ws.binaryType = "arraybuffer";
    this.ws = ws;
    ws.onopen = () => {
      if (gen !== this.gen) {
        ws.close(1000);
        return;
      }
      this.attempt = 0;
      this.setStatus("open");
      this.h.onOpen?.();
    };
    ws.onmessage = (ev) => {
      if (typeof ev.data === "string") {
        try {
          this.h.onText?.(JSON.parse(ev.data));
        } catch {
          /* ignore malformed */
        }
      } else this.h.onBinary?.(ev.data as ArrayBuffer);
    };
    ws.onclose = (ev) => {
      if (gen !== this.gen || !this.active) return;
      this.ws = null;
      const fatal: Record<number, FatalKind> = { 4001: "killed", 4401: "auth", 4408: "auth", 4009: "replaced" };
      const kind = fatal[ev.code];
      if (kind) {
        this.active = false;
        this.gen++;
        this.setStatus("closed");
        this.h.onFatal?.(kind);
      } else {
        this.scheduleReconnect(gen);
      }
    };
  }
}
