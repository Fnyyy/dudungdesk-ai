import type {
  AiProvidersResponse,
  ConversationDetail,
  ConversationSummary,
  KillSwitchResponse,
  McpServerInfo,
  McpToolInfo,
  PendingApprovalItem,
  ProcessItem,
  Quality,
  SystemStats,
  VolumeState,
} from "./types";

export interface AuthState {
  token: string;
  expiresAt: number; // epoch ms
}

const KEY = "dudung.auth";
const URL_KEY = "dudung.agentUrl";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public retryAfter?: number,
  ) {
    super(message);
  }
}

/** Agent base URL. Empty = same origin (Vite proxy in dev, agent static hosting in prod). */
export function agentBase(): string {
  const stored = localStorage.getItem(URL_KEY)?.trim();
  const base = stored || (import.meta.env.VITE_AGENT_URL as string | undefined) || "";
  return base.replace(/\/+$/, "");
}
export function setAgentBase(url: string): void {
  if (url.trim()) localStorage.setItem(URL_KEY, url.trim());
  else localStorage.removeItem(URL_KEY);
}

export function loadAuth(): AuthState | null {
  try {
    const a = JSON.parse(localStorage.getItem(KEY) || "null") as AuthState | null;
    return a && a.expiresAt > Date.now() + 5000 ? a : null;
  } catch {
    return null;
  }
}
export function saveAuth(a: AuthState | null): void {
  if (a) localStorage.setItem(KEY, JSON.stringify(a));
  else localStorage.removeItem(KEY);
}

let authLost: (() => void) | null = null;
export function onAuthLost(fn: (() => void) | null): void {
  authLost = fn;
}

let killSwitchLockedCb: (() => void) | null = null;
export function onKillSwitchLocked(fn: (() => void) | null): void {
  killSwitchLockedCb = fn;
}

async function request<T>(path: string, init: RequestInit = {}, auth = true): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  if (auth) {
    const a = loadAuth();
    if (a) headers.set("Authorization", `Bearer ${a.token}`);
  }
  let res: Response;
  try {
    res = await fetch(agentBase() + path, { ...init, headers });
  } catch {
    throw new ApiError(0, "network", "Tidak dapat menghubungi agent. Periksa alamat dan jaringan.");
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const e = body?.error;
    const err = new ApiError(
      res.status,
      e?.code ?? "error",
      e?.message ?? `HTTP ${res.status}`,
      Number(res.headers.get("Retry-After")) || e?.details?.retry_after,
    );
    if (auth && res.status === 401) authLost?.();
    if (auth && res.status === 403 && e?.code === "kill_switch_active") killSwitchLockedCb?.();
    throw err;
  }
  return body as T;
}

export async function login(pin: string, deviceName?: string): Promise<AuthState> {
  const r = await request<{ access_token: string; expires_in: number }>(
    "/api/auth/login",
    { method: "POST", body: JSON.stringify({ pin, device_name: deviceName }) },
    false,
  );
  const a = { token: r.access_token, expiresAt: Date.now() + r.expires_in * 1000 };
  saveAuth(a);
  return a;
}

export async function logout(): Promise<void> {
  try {
    await request<void>("/api/auth/logout", { method: "POST" });
  } catch {
    /* token may already be dead */
  }
  saveAuth(null);
}

export async function getTicket(): Promise<string> {
  return (await request<{ ticket: string }>("/api/auth/ws-ticket", { method: "POST" })).ticket;
}

export async function getHealth(): Promise<{ locked: boolean; version: string }> {
  return request("/api/health", {}, false);
}

const Q_KEY = "dudung.quality";
export const loadQuality = (): Quality => {
  const q = localStorage.getItem(Q_KEY);
  return q === "low" || q === "high" ? q : "medium";
};
export const saveQuality = (q: Quality): void => localStorage.setItem(Q_KEY, q);

// --- Phase 2 REST endpoints (API_CONTRACT v1.0.1 §3.4, §5, §6, §7) ---

export function getAiProviders(): Promise<AiProvidersResponse> {
  return request<AiProvidersResponse>("/api/ai/providers");
}

export function getConversations(
  limit = 30,
): Promise<{ items: ConversationSummary[]; next_cursor: string | null }> {
  return request(`/api/chat/conversations?limit=${limit}`);
}

export function getConversation(id: string): Promise<ConversationDetail> {
  return request(`/api/chat/conversations/${encodeURIComponent(id)}`);
}

export function deleteConversation(id: string): Promise<void> {
  return request(`/api/chat/conversations/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function getMcpServers(): Promise<{ servers: McpServerInfo[] }> {
  return request("/api/mcp/servers");
}

export function toggleMcpServer(name: string, enabled: boolean): Promise<McpServerInfo> {
  return request(`/api/mcp/servers/${encodeURIComponent(name)}/toggle`, {
    method: "POST",
    body: JSON.stringify({ enabled }),
  });
}

export function getMcpServerTools(
  name: string,
): Promise<{ server: string; tools: McpToolInfo[] }> {
  return request(`/api/mcp/servers/${encodeURIComponent(name)}/tools`);
}

export function toggleMcpTool(
  serverName: string,
  toolName: string,
  enabled: boolean,
): Promise<{ server: string; tool: string; enabled: boolean }> {
  return request(
    `/api/mcp/servers/${encodeURIComponent(serverName)}/tools/${encodeURIComponent(toolName)}/toggle`,
    { method: "POST", body: JSON.stringify({ enabled }) },
  );
}

export function reloadMcp(): Promise<{ servers: McpServerInfo[] }> {
  return request("/api/mcp/reload", { method: "POST" });
}

export function getPendingApprovals(): Promise<{ items: PendingApprovalItem[] }> {
  return request("/api/approvals/pending");
}

export function decideApproval(
  requestId: string,
  decision: "approve" | "deny",
): Promise<{ request_id: string; decision: string }> {
  return request(`/api/approvals/${encodeURIComponent(requestId)}`, {
    method: "POST",
    body: JSON.stringify({ decision }),
  });
}

export async function fetchScreenThumbnailDataUrl(monitor = 1): Promise<string | null> {
  const a = loadAuth();
  const headers = new Headers();
  if (a) headers.set("Authorization", `Bearer ${a.token}`);
  try {
    const res = await fetch(
      `${agentBase()}/api/screen/snapshot?monitor=${monitor}&format=jpeg&quality=60&scale=0.35`,
      { headers },
    );
    if (!res.ok) return null;
    const blob = await res.blob();
    return await new Promise<string | null>((resolve) => {
      const reader = new FileReader();
      reader.onloadend = () => resolve(typeof reader.result === "string" ? reader.result : null);
      reader.onerror = () => resolve(null);
      reader.readAsDataURL(blob);
    });
  } catch {
    return null;
  }
}

// --- Phase 3 REST endpoints (API_CONTRACT v1.0.1 §8-§9) ---

export function getSystemStats(): Promise<SystemStats> {
  return request<SystemStats>("/api/system/stats");
}

export function getSystemProcesses(limit = 15): Promise<{ items: ProcessItem[] }> {
  return request(`/api/system/processes?limit=${limit}`);
}

export function getVolume(): Promise<VolumeState> {
  return request<VolumeState>("/api/system/volume");
}

export function setVolume(payload: {
  level?: number;
  delta?: number;
  muted?: boolean;
}): Promise<VolumeState> {
  return request<VolumeState>("/api/system/volume", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function lockWorkstation(): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>("/api/system/lock", { method: "POST" });
}

export function triggerKillSwitch(
  reason = "Triggered from mobile PWA",
  lockScreen = false,
): Promise<KillSwitchResponse> {
  return request<KillSwitchResponse>("/api/kill-switch", {
    method: "POST",
    body: JSON.stringify({ reason, lock_screen: lockScreen }),
  });
}

export function unlockKillSwitch(pin: string): Promise<{ ok: boolean; locked: boolean }> {
  return request<{ ok: boolean; locked: boolean }>("/api/kill-switch/unlock", {
    method: "POST",
    body: JSON.stringify({ pin }),
  });
}
