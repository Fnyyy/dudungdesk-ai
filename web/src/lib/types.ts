// Mirrors docs/API_CONTRACT.md v1.0.1
export type Quality = "low" | "medium" | "high";
export type ImageFormat = "jpeg" | "webp";

export interface MonitorInfo {
  index: number;
  left: number;
  top: number;
  width: number;
  height: number;
  primary: boolean;
}

export interface ScreenHello {
  type: "hello";
  monitors: MonitorInfo[];
  active_monitor: number;
  quality: Quality;
  fps: number;
  format: ImageFormat;
  scale: number;
}

export interface ScreenConfigMsg {
  quality?: Quality;
  fps?: number;
  format?: ImageFormat;
  scale?: number;
  monitor?: number;
}

export type Button = "left" | "right" | "middle";

export type ControlEvent =
  | { type: "mouse_move"; dx: number; dy: number }
  | { type: "mouse_abs"; x: number; y: number; monitor?: number }
  | { type: "mouse_tap"; x: number; y: number; button?: Button; count?: number }
  | { type: "mouse_click"; button?: Button; count?: number }
  | { type: "mouse_down"; button?: Button }
  | { type: "mouse_up"; button?: Button }
  | { type: "scroll"; dx?: number; dy: number }
  | { type: "key"; key: string; action?: "press" | "down" | "up" }
  | { type: "hotkey"; keys: string[] }
  | { type: "text"; text: string };

export type ControlMode = "trackpad" | "direct";
export type SocketStatus = "idle" | "connecting" | "open" | "reconnecting" | "closed";
export type FatalKind = "auth" | "killed" | "replaced";
export type TabId = "remote" | "copilot" | "system";

// --- Phase 2: AI Copilot, MCP Bridge & HITL (API_CONTRACT v1.0.1 §5-§7) ---
export type AiProviderId = "gemini" | "anthropic";
export type RiskLevel = "low" | "medium" | "high";

export interface AiProviderInfo {
  id: AiProviderId;
  configured: boolean;
  default_model: string;
  models: string[];
}

export interface AiProvidersResponse {
  default: AiProviderId;
  providers: AiProviderInfo[];
}

export interface McpServerInfo {
  name: string;
  enabled: boolean;
  status: "running" | "stopped" | "starting" | "error";
  transport: "stdio" | "http";
  pid: number | null;
  tool_count: number;
  error: string | null;
  started_at: string | null;
}

export interface McpToolInfo {
  name: string;
  full_name: string;
  description: string;
  enabled: boolean;
  risk: RiskLevel;
  input_schema: Record<string, unknown>;
}

export interface PendingApprovalItem {
  request_id: string;
  run_id: string;
  call_id?: string;
  tool: string;
  server?: string;
  arguments: Record<string, unknown>;
  risk: RiskLevel;
  reason?: string;
  expires_at: string;
  timeout_s?: number;
}

export interface ToolResultBlock {
  type: "text" | "image";
  text?: string;
  truncated?: boolean;
  mime?: string;
  data_b64?: string;
}

export interface ToolActivity {
  call_id: string;
  tool: string;
  server: string;
  arguments: Record<string, unknown>;
  risk: RiskLevel;
  status: "running" | "waiting_approval" | "completed" | "denied" | "error";
  outputText?: string;
  error?: string;
  durationMs?: number;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  thumbnailDataUrl?: string;
  tools?: ToolActivity[];
  provider?: AiProviderId;
  model?: string;
  streaming?: boolean;
  error?: string;
  createdAt: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  updated_at: string;
  message_count: number;
}

export interface ConversationHistoryBlock {
  type: string;
  text?: string;
  mime?: string;
  data_b64?: string;
  thumbnail_b64?: string;
}

export interface ConversationDetail {
  id: string;
  title: string;
  messages: Array<{
    id: string;
    role: "user" | "assistant" | "tool";
    content: ConversationHistoryBlock[];
    created_at: string;
  }>;
}

// --- Phase 3: System Dashboard & Kill-Switch (API_CONTRACT v1.0.1 §8-§9) ---
export interface SystemDiskInfo {
  mount: string;
  total_gb: number;
  used_gb: number;
  percent: number;
}

export interface SystemStats {
  at: string;
  hostname: string;
  cpu: {
    percent: number;
    cores: number;
    freq_mhz: number;
  };
  memory: {
    total_mb: number;
    used_mb: number;
    percent: number;
  };
  disk: SystemDiskInfo[];
  battery: {
    present: boolean;
    percent: number | null;
    plugged: boolean | null;
    secs_left: number | null;
  };
  network: {
    sent_bytes: number;
    recv_bytes: number;
    up_kbps: number;
    down_kbps: number;
    interfaces: Array<{ name: string; ipv4: string }>;
  };
}

export interface VolumeState {
  level: number; // 0.0..1.0
  muted: boolean;
}

export interface ProcessItem {
  pid: number;
  name: string;
  cpu_percent: number;
  memory_mb: number;
}

export interface KillSwitchResponse {
  ok: boolean;
  closed_ws: number;
  mcp_processes_killed: number;
  pending_approvals_denied: number;
  locked: boolean;
}
