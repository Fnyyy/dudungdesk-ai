import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import {
  AlertCircle,
  ArrowUp,
  Bot,
  Camera,
  Check,
  CheckCheck,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Copy,
  History,
  Loader2,
  Plus,
  Server,
  ShieldAlert,
  Sparkles,
  Square,
  Wrench,
  X,
  XCircle,
} from "lucide-react";
import { fetchScreenThumbnailDataUrl } from "../../lib/api";
import type {
  AiProviderId,
  AiProviderInfo,
  ChatMessage,
  ConversationSummary,
  McpServerInfo,
  McpToolInfo,
  SocketStatus,
  ToolActivity,
} from "../../lib/types";
import { McpDrawer } from "./McpDrawer";
import { HistoryDrawer } from "./HistoryDrawer";

interface CopilotViewProps {
  status: SocketStatus;
  providers: AiProviderInfo[];
  selectedProvider: AiProviderId;
  selectedModel: string | null;
  onSelectProvider: (id: AiProviderId) => void;
  onSelectModel: (model: string) => void;
  conversationId: string | null;
  conversations: ConversationSummary[];
  loadingHistory: boolean;
  messages: ChatMessage[];
  activeRunId: string | null;
  chatError: string | null;
  onClearError: () => void;
  onSendMessage: (text: string, attachScreen: boolean, previewUrl?: string | null) => boolean;
  onCancelRun: () => void;
  onSelectConversation: (id: string) => void;
  onNewConversation: () => void;
  onDeleteConversation: (id: string) => void;
  mcpServers: McpServerInfo[];
  mcpToolsByServer: Record<string, McpToolInfo[]>;
  mcpLoading: boolean;
  mcpReloading: boolean;
  mcpBusyKey: string | null;
  mcpLoadingToolsFor: string | null;
  mcpError: string | null;
  onLoadMcpTools: (serverName: string) => void;
  onToggleMcpServer: (serverName: string, enabled: boolean) => void;
  onToggleMcpTool: (serverName: string, toolName: string, enabled: boolean) => void;
  onReloadMcp: () => void;
}

const QUICK_PROMPTS: Array<{ label: string; prompt: string; attachScreen?: boolean }> = [
  {
    label: "Lihat layar & bantu kerja saya",
    prompt: "Lihat layar laptop saya sekarang, jelaskan apa yang sedang terbuka, dan bantu langkah selanjutnya.",
    attachScreen: true,
  },
  {
    label: "Cek proyek & git status",
    prompt: "Cek status git dan daftar file terbaru di folder kerja saya.",
  },
  {
    label: "Cek aplikasi berat yang bikin lag",
    prompt: "Periksa proses dengan pemakaian CPU dan RAM tertinggi di Windows saya saat ini.",
  },
  {
    label: "Rapikan file Downloads",
    prompt: "Lihat isi folder Downloads saya dan kelompokkan file mana yang perlu dirapikan.",
  },
];

function formatBubbleTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function ToolCard({ tool }: { tool: ToolActivity }) {
  const [open, setOpen] = useState(false);

  const statusIcon =
    tool.status === "running" ? (
      <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-600" strokeWidth={2} />
    ) : tool.status === "waiting_approval" ? (
      <Clock className="h-3.5 w-3.5 text-amber-600" strokeWidth={2} />
    ) : tool.status === "completed" ? (
      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" strokeWidth={2} />
    ) : tool.status === "denied" ? (
      <ShieldAlert className="h-3.5 w-3.5 text-rose-600" strokeWidth={2} />
    ) : (
      <XCircle className="h-3.5 w-3.5 text-rose-600" strokeWidth={2} />
    );

  return (
    <div className="overflow-hidden rounded-xl border border-slate-200/80 bg-slate-50/90 text-xs">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between gap-2 px-2.5 py-2 text-left"
      >
        <div className="flex min-w-0 items-center gap-1.5">
          {statusIcon}
          <Wrench className="h-3 w-3 shrink-0 text-slate-400" strokeWidth={1.75} />
          <span className="truncate font-mono text-[11px] font-medium text-slate-800">
            {tool.tool}
          </span>
        </div>
        <div className="flex shrink-0 items-center gap-1.5 text-[10px] text-slate-400">
          {tool.durationMs !== undefined && <span className="font-mono">{tool.durationMs}ms</span>}
          {open ? (
            <ChevronDown className="h-3.5 w-3.5" strokeWidth={1.75} />
          ) : (
            <ChevronRight className="h-3.5 w-3.5" strokeWidth={1.75} />
          )}
        </div>
      </button>

      {open && (
        <div className="space-y-2 border-t border-slate-200/70 bg-white px-2.5 py-2">
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              Arguments
            </p>
            <pre className="mt-1 max-h-32 overflow-auto rounded-lg bg-slate-900 p-2 font-mono text-[10px] text-slate-100">
              {JSON.stringify(tool.arguments, null, 2)}
            </pre>
          </div>
          {tool.outputText && (
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Output
              </p>
              <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-100 p-2 font-mono text-[10px] text-slate-800">
                {tool.outputText}
              </pre>
            </div>
          )}
          {tool.error && (
            <p className="rounded-lg bg-rose-50 px-2 py-1 text-[11px] text-rose-700">
              {tool.error}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function InlineRichText({ text }: { text: string }) {
  // Parse **bold** and `inline code` cleanly
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return (
    <>
      {tokens.map((tok, i) => {
        if (tok.startsWith("**") && tok.endsWith("**") && tok.length > 4) {
          return (
            <strong key={i} className="font-semibold text-slate-900">
              {tok.slice(2, -2)}
            </strong>
          );
        }
        if (tok.startsWith("`") && tok.endsWith("`") && tok.length > 2) {
          return (
            <code
              key={i}
              className="rounded-md bg-slate-100 px-1.5 py-0.5 font-mono text-[12px] text-slate-800"
            >
              {tok.slice(1, -1)}
            </code>
          );
        }
        return <span key={i}>{tok}</span>;
      })}
    </>
  );
}

function CodeBlock({ code, lang }: { code: string; lang: string }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    void navigator.clipboard?.writeText(code).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    });
  };

  return (
    <div className="my-1.5 overflow-hidden rounded-xl border border-slate-800 bg-slate-900">
      <div className="flex items-center justify-between border-b border-slate-800 px-3 py-1.5 text-[10px] text-slate-400">
        <span className="font-mono uppercase">{lang || "code"}</span>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-slate-300 transition hover:bg-slate-800 hover:text-white"
        >
          {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
          <span>{copied ? "Copied" : "Copy"}</span>
        </button>
      </div>
      <pre className="overflow-x-auto p-3 font-mono text-[11px] leading-relaxed text-slate-100">
        {code}
      </pre>
    </div>
  );
}

function FormattedText({ text }: { text: string }) {
  if (!text) return null;
  const parts = text.split(/(```[\s\S]*?```)/g);
  return (
    <div className="space-y-1.5 text-[13.5px] leading-relaxed text-slate-800">
      {parts.map((part, idx) => {
        if (part.startsWith("```") && part.endsWith("```")) {
          const raw = part.slice(3, -3);
          const firstNewline = raw.indexOf("\n");
          const lang = firstNewline >= 0 ? raw.slice(0, firstNewline).trim() : "";
          const code = firstNewline >= 0 ? raw.slice(firstNewline + 1) : raw;
          return <CodeBlock key={idx} code={code} lang={lang} />;
        }
        return (
          <p key={idx} className="whitespace-pre-wrap break-words">
            <InlineRichText text={part} />
          </p>
        );
      })}
    </div>
  );
}

function TypingDots() {
  return (
    <div className="flex items-center gap-1 py-1">
      <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400 [animation-delay:-0.24s]" />
      <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400 [animation-delay:-0.12s]" />
      <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-400" />
    </div>
  );
}

export function CopilotView(props: CopilotViewProps) {
  const [input, setInput] = useState("");
  const [attachScreen, setAttachScreen] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [mcpOpen, setMcpOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [copiedMsgId, setCopiedMsgId] = useState<string | null>(null);

  const endRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [props.messages]);

  // Auto-grow textarea up to 4 lines like WhatsApp / ChatGPT mobile
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 108)}px`;
  }, [input]);

  const handleToggleAttach = async () => {
    const next = !attachScreen;
    setAttachScreen(next);
    if (next) {
      setLoadingPreview(true);
      const url = await fetchScreenThumbnailDataUrl(1);
      setPreviewUrl(url);
      setLoadingPreview(false);
    } else {
      setPreviewUrl(null);
    }
  };

  const submitPrompt = (text: string, withScreen: boolean, thumb?: string | null) => {
    if (!text.trim() || props.activeRunId) return;
    const ok = props.onSendMessage(text, withScreen, thumb);
    if (ok) {
      setInput("");
      if (attachScreen) {
        setAttachScreen(false);
        setPreviewUrl(null);
      }
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    submitPrompt(input, attachScreen, previewUrl);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submitPrompt(input, attachScreen, previewUrl);
    }
  };

  const handleCopyMessage = (msgId: string, text: string) => {
    void navigator.clipboard?.writeText(text).then(() => {
      setCopiedMsgId(msgId);
      window.setTimeout(() => setCopiedMsgId(null), 1500);
    });
  };

  const activeProviderObj = props.providers.find((p) => p.id === props.selectedProvider);
  const runningMcpCount = props.mcpServers.filter((s) => s.status === "running").length;

  return (
    <div
      className="flex min-h-0 flex-1 flex-col"
      style={{
        backgroundColor: "#f3f6fa",
        backgroundImage:
          "radial-gradient(rgba(148, 163, 184, 0.18) 1px, transparent 1px)",
        backgroundSize: "18px 18px",
      }}
    >
      {/* Top Chat Bar (WhatsApp / ChatGPT compact glass header) */}
      <header className="glass-panel shrink-0 border-b border-slate-200/80 px-3 py-2">
        <div className="mx-auto flex max-w-2xl items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <div className="relative flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-blue-600 text-white shadow-xs">
              <Bot className="h-4 w-4" strokeWidth={2} />
              <span
                className={`absolute bottom-0 right-0 h-2.5 w-2.5 rounded-full ring-2 ring-white ${
                  props.status === "open"
                    ? "bg-emerald-500"
                    : props.status === "reconnecting" || props.status === "connecting"
                      ? "bg-amber-500"
                      : "bg-slate-400"
                }`}
              />
            </div>

            <div className="min-w-0">
              <div className="flex items-center gap-1.5">
                <div className="inline-flex rounded-full border border-slate-200/90 bg-slate-100/90 p-0.5">
                  {(["gemini", "anthropic"] as AiProviderId[]).map((pid) => {
                    const info = props.providers.find((p) => p.id === pid);
                    const configured = info ? info.configured : pid === "gemini";
                    const active = props.selectedProvider === pid;
                    const label = pid === "gemini" ? "Gemini" : "Claude";
                    return (
                      <button
                        key={pid}
                        type="button"
                        disabled={!configured}
                        title={configured ? label : `${label} API key not configured`}
                        onClick={() => props.onSelectProvider(pid)}
                        className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold transition ${
                          active
                            ? "bg-white text-slate-900 shadow-xs"
                            : configured
                              ? "text-slate-500 hover:text-slate-800"
                              : "cursor-not-allowed text-slate-300"
                        }`}
                      >
                        {label}
                      </button>
                    );
                  })}
                </div>
              </div>
              <div className="mt-0.5 flex items-center gap-1">
                {props.activeRunId ? (
                  <p className="truncate text-[10px] font-medium text-blue-600">Typing...</p>
                ) : activeProviderObj && activeProviderObj.models.length > 1 ? (
                  <select
                    aria-label="Pilih model AI"
                    value={props.selectedModel ?? activeProviderObj.default_model}
                    onChange={(e) => props.onSelectModel(e.target.value)}
                    className="max-w-[145px] truncate bg-transparent text-[10px] font-medium text-slate-500 focus:text-blue-600 focus:outline-none"
                  >
                    {activeProviderObj.models.map((m) => (
                      <option key={m} value={m}>
                        {m}
                      </option>
                    ))}
                  </select>
                ) : (
                  <p className="truncate text-[10px] text-slate-500">
                    {props.status === "open"
                      ? props.selectedModel ?? activeProviderObj?.default_model ?? "Online"
                      : props.status === "reconnecting"
                        ? "Reconnecting..."
                        : "Connecting..."}
                  </p>
                )}
              </div>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-1">
            <button
              type="button"
              aria-label="Chat history"
              onClick={() => setHistoryOpen(true)}
              className="flex h-8 w-8 items-center justify-center rounded-full border border-slate-200/80 bg-white/90 text-slate-600 transition active:scale-95 hover:bg-slate-50"
            >
              <History className="h-4 w-4" strokeWidth={1.75} />
            </button>

            <button
              type="button"
              onClick={() => setMcpOpen(true)}
              className="flex h-8 items-center gap-1 rounded-full border border-slate-200/80 bg-white/90 px-2.5 text-[11px] font-medium text-slate-700 transition active:scale-95 hover:bg-slate-50"
            >
              <Server className="h-3.5 w-3.5 text-blue-600" strokeWidth={1.75} />
              <span>MCP</span>
              <span className="rounded-full bg-blue-50 px-1.5 font-mono text-[10px] font-semibold text-blue-600">
                {runningMcpCount}
              </span>
            </button>

            <button
              type="button"
              aria-label="New chat"
              onClick={props.onNewConversation}
              className="flex h-8 w-8 items-center justify-center rounded-full border border-slate-200/80 bg-white/90 text-slate-600 transition active:scale-95 hover:bg-slate-50"
            >
              <Plus className="h-4 w-4" strokeWidth={1.75} />
            </button>
          </div>
        </div>
      </header>

      {/* Error banner */}
      {props.chatError && (
        <div className="mx-auto mt-2 w-full max-w-2xl px-3">
          <div className="flex items-start justify-between gap-2 rounded-2xl border border-rose-200 bg-rose-50/95 px-3 py-2 text-xs text-rose-700 shadow-xs">
            <div className="flex items-start gap-2">
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" strokeWidth={1.75} />
              <span>{props.chatError}</span>
            </div>
            <button
              type="button"
              aria-label="Dismiss error"
              onClick={props.onClearError}
              className="text-rose-500 hover:text-rose-700"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.75} />
            </button>
          </div>
        </div>
      )}

      {/* Chat Room Stream (WhatsApp × ChatGPT Bubbles) */}
      <div className="flex-1 overflow-y-auto px-3 py-3">
        {props.loadingHistory ? (
          <div className="flex h-full items-center justify-center gap-2 text-xs text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
            <span>Loading chat...</span>
          </div>
        ) : props.messages.length === 0 ? (
          <div className="mx-auto flex h-full max-w-md flex-col items-center justify-center px-3 text-center">
            <div className="glass-panel mb-3 flex h-14 w-14 items-center justify-center rounded-full border border-white text-blue-600 shadow-sm">
              <Sparkles className="h-6 w-6" strokeWidth={1.75} />
            </div>
            <h2 className="text-base font-semibold text-slate-900">Ada yang bisa dibantu?</h2>
            <p className="mt-1 text-xs leading-relaxed text-slate-500">
              Kirim perintah seperti chat biasa untuk mengendalikan Windows atau menjalankan tool MCP lokal Anda.
            </p>

            {/* ChatGPT-style quick suggestion chips */}
            <div className="mt-5 flex w-full flex-col gap-2">
              {QUICK_PROMPTS.map((item) => (
                <button
                  key={item.label}
                  type="button"
                  disabled={props.status !== "open"}
                  onClick={() => {
                    if (item.attachScreen) {
                      void fetchScreenThumbnailDataUrl(1).then((thumb) => {
                        submitPrompt(item.prompt, true, thumb);
                      });
                    } else {
                      submitPrompt(item.prompt, false);
                    }
                  }}
                  className="glass-panel flex items-center justify-between rounded-2xl border border-slate-200/80 px-3.5 py-2.5 text-left text-xs font-medium text-slate-700 shadow-xs transition active:scale-[0.99] hover:border-blue-200 hover:bg-white disabled:opacity-50"
                >
                  <span>{item.label}</span>
                  {item.attachScreen ? (
                    <Camera className="h-3.5 w-3.5 shrink-0 text-blue-600" strokeWidth={1.75} />
                  ) : (
                    <ArrowUp className="h-3.5 w-3.5 shrink-0 rotate-45 text-slate-400" strokeWidth={1.75} />
                  )}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="mx-auto flex max-w-2xl flex-col gap-2.5">
            {/* Day pill */}
            <div className="my-1 flex justify-center">
              <span className="rounded-full border border-slate-200/70 bg-white/80 px-3 py-0.5 text-[10px] font-medium text-slate-500 shadow-xs backdrop-blur-sm">
                Today
              </span>
            </div>

            {props.messages.map((msg) => {
              const isUser = msg.role === "user";
              const timeStr = formatBubbleTime(msg.createdAt);

              if (isUser) {
                return (
                  <div key={msg.id} className="flex justify-end pl-10">
                    <div className="max-w-full rounded-2xl rounded-br-sm bg-blue-600 px-3.5 py-2 text-white shadow-sm">
                      {msg.thumbnailDataUrl && (
                        <div className="mb-2 overflow-hidden rounded-xl border border-white/25 bg-slate-900/20">
                          <img
                            src={msg.thumbnailDataUrl}
                            alt="Attached laptop screen"
                            className="max-h-36 w-full object-cover"
                          />
                        </div>
                      )}
                      <p className="whitespace-pre-wrap break-words text-[13.5px] leading-relaxed">
                        {msg.text}
                      </p>
                      <div className="mt-1 flex items-center justify-end gap-1 text-[10px] text-blue-100/90">
                        <span>{timeStr}</span>
                        <CheckCheck className="h-3 w-3" strokeWidth={2} />
                      </div>
                    </div>
                  </div>
                );
              }

              return (
                <div key={msg.id} className="flex items-end gap-2 pr-8">
                  <div className="mb-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-slate-200/80 bg-white text-blue-600 shadow-xs">
                    <Sparkles className="h-3.5 w-3.5" strokeWidth={1.75} />
                  </div>

                  <div className="min-w-0 max-w-full flex-1">
                    <div className="rounded-2xl rounded-bl-sm border border-slate-200/80 bg-white/95 px-3.5 py-2.5 shadow-xs">
                      {msg.tools && msg.tools.length > 0 && (
                        <div className="mb-2 space-y-1.5">
                          {msg.tools.map((t) => (
                            <ToolCard key={t.call_id} tool={t} />
                          ))}
                        </div>
                      )}

                      {msg.text ? (
                        <FormattedText text={msg.text} />
                      ) : msg.streaming ? (
                        <TypingDots />
                      ) : null}

                      {msg.streaming && msg.text && (
                        <span className="mt-1 inline-block h-3 w-1.5 animate-pulse rounded-xs bg-blue-500 align-middle" />
                      )}

                      {/* Footer inside assistant bubble: model, copy, timestamp */}
                      <div className="mt-1.5 flex items-center justify-between gap-2 text-[10px] text-slate-400">
                        <span className="truncate">
                          {msg.provider === "anthropic" ? "Claude" : "Gemini"}
                          {msg.model ? ` • ${msg.model}` : ""}
                        </span>
                        <div className="flex shrink-0 items-center gap-2">
                          {msg.text && !msg.streaming && (
                            <button
                              type="button"
                              aria-label="Copy reply"
                              onClick={() => handleCopyMessage(msg.id, msg.text)}
                              className="inline-flex items-center gap-0.5 text-slate-400 transition hover:text-slate-700"
                            >
                              {copiedMsgId === msg.id ? (
                                <Check className="h-3 w-3 text-emerald-500" strokeWidth={2} />
                              ) : (
                                <Copy className="h-3 w-3" strokeWidth={1.75} />
                              )}
                            </button>
                          )}
                          <span>{timeStr}</span>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
            <div ref={endRef} />
          </div>
        )}
      </div>

      {/* WhatsApp × ChatGPT Floating Pill Composer */}
      <div className="shrink-0 px-2.5 pb-2 pt-1">
        <form onSubmit={handleSubmit} className="mx-auto max-w-2xl">
          {attachScreen && (
            <div className="glass-panel mb-1.5 flex items-center justify-between gap-2 rounded-2xl border border-blue-200/80 px-3 py-1.5 shadow-xs">
              <div className="flex items-center gap-2">
                {loadingPreview ? (
                  <div className="flex h-9 w-14 items-center justify-center rounded-lg bg-slate-200/70">
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-600" />
                  </div>
                ) : previewUrl ? (
                  <img
                    src={previewUrl}
                    alt="Current screen preview"
                    className="h-9 w-14 rounded-lg border border-slate-200 object-cover"
                  />
                ) : (
                  <div className="flex h-9 w-14 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
                    <Camera className="h-4 w-4" strokeWidth={1.75} />
                  </div>
                )}
                <div>
                  <p className="text-[11px] font-semibold text-slate-900">Layar terlampir</p>
                  <p className="text-[10px] text-slate-500">
                    Screenshot terbaru dikirim bersama pesan
                  </p>
                </div>
              </div>
              <button
                type="button"
                aria-label="Remove attached screen"
                onClick={() => {
                  setAttachScreen(false);
                  setPreviewUrl(null);
                }}
                className="flex h-7 w-7 items-center justify-center rounded-full text-slate-500 hover:bg-slate-100"
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.75} />
              </button>
            </div>
          )}

          <div className="glass-panel flex items-end gap-1.5 rounded-[26px] border border-slate-200/90 p-1.5 shadow-sm">
            <button
              type="button"
              aria-label="Attach current screen"
              title="Attach current screen"
              onClick={() => void handleToggleAttach()}
              className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full transition active:scale-95 ${
                attachScreen
                  ? "bg-blue-600 text-white"
                  : "text-slate-500 hover:bg-slate-100 hover:text-blue-600"
              }`}
            >
              <Camera className="h-4 w-4" strokeWidth={1.75} />
            </button>

            <textarea
              ref={textareaRef}
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ketik pesan ke DudungDesk..."
              className="max-h-[108px] min-h-[36px] min-w-0 flex-1 resize-none bg-transparent py-2 text-[16px] leading-snug text-slate-900 placeholder:text-slate-400 focus:outline-none sm:text-sm"
            />

            {props.activeRunId ? (
              <button
                type="button"
                aria-label="Stop response"
                onClick={props.onCancelRun}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-rose-600 text-white shadow-xs transition active:scale-95 hover:bg-rose-700"
              >
                <Square className="h-3.5 w-3.5 fill-current" strokeWidth={2} />
              </button>
            ) : (
              <button
                type="submit"
                aria-label="Send message"
                disabled={!input.trim() || props.status !== "open"}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-blue-600 text-white shadow-xs transition active:scale-95 hover:bg-blue-700 disabled:bg-slate-200 disabled:text-slate-400"
              >
                <ArrowUp className="h-4 w-4" strokeWidth={2.25} />
              </button>
            )}
          </div>
        </form>
      </div>

      {/* Drawers */}
      <McpDrawer
        open={mcpOpen}
        onClose={() => setMcpOpen(false)}
        servers={props.mcpServers}
        toolsByServer={props.mcpToolsByServer}
        loading={props.mcpLoading}
        reloading={props.mcpReloading}
        busyKey={props.mcpBusyKey}
        loadingToolsFor={props.mcpLoadingToolsFor}
        error={props.mcpError}
        onLoadTools={props.onLoadMcpTools}
        onToggleServer={props.onToggleMcpServer}
        onToggleTool={props.onToggleMcpTool}
        onReload={props.onReloadMcp}
      />

      <HistoryDrawer
        open={historyOpen}
        onClose={() => setHistoryOpen(false)}
        conversations={props.conversations}
        activeId={props.conversationId}
        onSelect={props.onSelectConversation}
        onNewChat={props.onNewConversation}
        onDelete={props.onDeleteConversation}
      />
    </div>
  );
}
