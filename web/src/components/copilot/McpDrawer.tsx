import { useState } from "react";
import {
  AlertCircle,
  ChevronDown,
  ChevronRight,
  Loader2,
  RefreshCw,
  Server,
  Shield,
  Wrench,
  X,
} from "lucide-react";
import type { McpServerInfo, McpToolInfo, RiskLevel } from "../../lib/types";

interface McpDrawerProps {
  open: boolean;
  onClose: () => void;
  servers: McpServerInfo[];
  toolsByServer: Record<string, McpToolInfo[]>;
  loading: boolean;
  reloading: boolean;
  busyKey: string | null;
  loadingToolsFor: string | null;
  error: string | null;
  onLoadTools: (serverName: string) => void;
  onToggleServer: (serverName: string, enabled: boolean) => void;
  onToggleTool: (serverName: string, toolName: string, enabled: boolean) => void;
  onReload: () => void;
}

function StatusPill({ status }: { status: McpServerInfo["status"] }) {
  const map: Record<McpServerInfo["status"], { dot: string; text: string; bg: string }> = {
    running: { dot: "bg-emerald-500", text: "text-emerald-700", bg: "bg-emerald-50 border-emerald-200/80" },
    starting: { dot: "bg-amber-500 animate-pulse", text: "text-amber-700", bg: "bg-amber-50 border-amber-200/80" },
    stopped: { dot: "bg-slate-400", text: "text-slate-600", bg: "bg-slate-100 border-slate-200" },
    error: { dot: "bg-rose-500", text: "text-rose-700", bg: "bg-rose-50 border-rose-200/80" },
  };
  const s = map[status] ?? map.stopped;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10px] font-medium capitalize ${s.bg} ${s.text}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${s.dot}`} />
      {status}
    </span>
  );
}

function RiskTag({ risk }: { risk: RiskLevel }) {
  const cls =
    risk === "high"
      ? "bg-rose-50 text-rose-700 border-rose-200"
      : risk === "medium"
        ? "bg-amber-50 text-amber-700 border-amber-200"
        : "bg-slate-100 text-slate-600 border-slate-200";
  return (
    <span className={`inline-flex items-center gap-0.5 rounded-md border px-1.5 py-0.5 text-[9px] font-semibold uppercase ${cls}`}>
      {risk === "high" && <Shield className="h-2.5 w-2.5" strokeWidth={2} />}
      {risk}
    </span>
  );
}

function ToggleSwitch({
  checked,
  disabled,
  label,
  onChange,
}: {
  checked: boolean;
  disabled?: boolean;
  label: string;
  onChange: (next: boolean) => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-6 w-10 shrink-0 items-center rounded-full transition-colors disabled:opacity-50 ${
        checked ? "bg-blue-600" : "bg-slate-300"
      }`}
    >
      <span
        className={`inline-block h-4 w-4 transform rounded-full bg-white shadow-sm transition-transform ${
          checked ? "translate-x-5" : "translate-x-1"
        }`}
      />
    </button>
  );
}

export function McpDrawer({
  open,
  onClose,
  servers,
  toolsByServer,
  loading,
  reloading,
  busyKey,
  loadingToolsFor,
  error,
  onLoadTools,
  onToggleServer,
  onToggleTool,
  onReload,
}: McpDrawerProps) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  if (!open) return null;

  const toggleExpand = (name: string) => {
    const next = !expanded[name];
    setExpanded((prev) => ({ ...prev, [name]: next }));
    if (next) {
      onLoadTools(name);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center bg-slate-900/35 backdrop-blur-xs">
      <div className="safe-pb glass-panel flex max-h-[82dvh] w-full max-w-lg flex-col rounded-t-3xl border-t border-slate-200/80 shadow-xl">
        {/* Handle bar */}
        <div className="flex justify-center pt-2.5">
          <span className="h-1 w-10 rounded-full bg-slate-300" />
        </div>

        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-200/70 px-4 py-3">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
              <Server className="h-4 w-4" strokeWidth={1.75} />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-slate-900">MCP Servers</h2>
              <p className="text-[11px] text-slate-500">
                {servers.filter((s) => s.status === "running").length} of {servers.length} running
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={reloading}
              onClick={onReload}
              className="flex h-9 items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 transition active:scale-95 hover:bg-slate-50 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${reloading ? "animate-spin" : ""}`} strokeWidth={1.75} />
              <span>Reload</span>
            </button>
            <button
              type="button"
              aria-label="Close MCP manager"
              onClick={onClose}
              className="flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 transition active:scale-95 hover:bg-slate-50"
            >
              <X className="h-4 w-4" strokeWidth={1.75} />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-4 py-3">
          {error && (
            <div className="mb-3 flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
              <span>{error}</span>
            </div>
          )}

          {loading && servers.length === 0 ? (
            <div className="flex items-center justify-center gap-2 py-10 text-xs text-slate-500">
              <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
              <span>Loading MCP servers...</span>
            </div>
          ) : servers.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-200 bg-white/60 px-4 py-8 text-center">
              <Server className="mx-auto mb-2 h-6 w-6 text-slate-400" strokeWidth={1.6} />
              <p className="text-xs font-medium text-slate-700">No MCP servers configured</p>
              <p className="mt-1 text-[11px] text-slate-500">
                Add servers in agent/mcp_config.json then tap Reload.
              </p>
            </div>
          ) : (
            <div className="space-y-2.5">
              {servers.map((server) => {
                const isExpanded = Boolean(expanded[server.name]);
                const tools = toolsByServer[server.name] ?? [];
                const isServerBusy = busyKey === `server:${server.name}`;

                return (
                  <div
                    key={server.name}
                    className="overflow-hidden rounded-2xl border border-slate-200/80 bg-white/90 shadow-xs"
                  >
                    <div className="flex items-center justify-between gap-2 px-3.5 py-3">
                      <button
                        type="button"
                        onClick={() => toggleExpand(server.name)}
                        className="flex min-w-0 flex-1 items-center gap-2 text-left"
                      >
                        {isExpanded ? (
                          <ChevronDown className="h-4 w-4 shrink-0 text-slate-400" strokeWidth={1.75} />
                        ) : (
                          <ChevronRight className="h-4 w-4 shrink-0 text-slate-400" strokeWidth={1.75} />
                        )}
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            <span className="truncate text-xs font-semibold text-slate-900">
                              {server.name}
                            </span>
                            <StatusPill status={server.status} />
                          </div>
                          <p className="mt-0.5 text-[11px] text-slate-500">
                            {server.transport.toUpperCase()} • {server.tool_count} tool
                            {server.tool_count === 1 ? "" : "s"}
                          </p>
                        </div>
                      </button>

                      <ToggleSwitch
                        checked={server.enabled}
                        disabled={isServerBusy}
                        label={`Toggle server ${server.name}`}
                        onChange={(next) => onToggleServer(server.name, next)}
                      />
                    </div>

                    {server.error && (
                      <div className="border-t border-rose-100 bg-rose-50/70 px-3.5 py-2 text-[11px] text-rose-700">
                        {server.error}
                      </div>
                    )}

                    {isExpanded && (
                      <div className="border-t border-slate-100 bg-slate-50/70 px-3.5 py-2.5">
                        {loadingToolsFor === server.name ? (
                          <div className="flex items-center gap-2 py-2 text-xs text-slate-500">
                            <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-600" />
                            <span>Loading tools...</span>
                          </div>
                        ) : tools.length === 0 ? (
                          <p className="py-1 text-[11px] text-slate-500">
                            No tools available for this server.
                          </p>
                        ) : (
                          <div className="space-y-2">
                            {tools.map((tool) => {
                              const toolBusy = busyKey === `tool:${server.name}:${tool.name}`;
                              return (
                                <div
                                  key={tool.full_name}
                                  className="flex items-start justify-between gap-3 rounded-xl border border-slate-200/70 bg-white px-3 py-2"
                                >
                                  <div className="min-w-0 flex-1">
                                    <div className="flex flex-wrap items-center gap-1.5">
                                      <Wrench className="h-3 w-3 shrink-0 text-slate-400" strokeWidth={1.75} />
                                      <span className="truncate font-mono text-[11px] font-medium text-slate-900">
                                        {tool.name}
                                      </span>
                                      <RiskTag risk={tool.risk} />
                                    </div>
                                    {tool.description && (
                                      <p className="mt-0.5 line-clamp-2 text-[11px] text-slate-500">
                                        {tool.description}
                                      </p>
                                    )}
                                  </div>
                                  <ToggleSwitch
                                    checked={tool.enabled}
                                    disabled={toolBusy || !server.enabled}
                                    label={`Toggle tool ${tool.name}`}
                                    onChange={(next) => onToggleTool(server.name, tool.name, next)}
                                  />
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
