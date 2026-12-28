import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  decideApproval,
  deleteConversation,
  getAiProviders,
  getConversation,
  getConversations,
  getPendingApprovals,
} from "../lib/api";
import { ManagedSocket } from "../lib/socket";
import type {
  AiProviderId,
  AiProviderInfo,
  ChatMessage,
  ConversationSummary,
  FatalKind,
  PendingApprovalItem,
  RiskLevel,
  SocketStatus,
  ToolActivity,
  ToolResultBlock,
} from "../lib/types";

function extractToolText(blocks: ToolResultBlock[] | undefined): string {
  if (!Array.isArray(blocks) || blocks.length === 0) return "";
  return blocks
    .map((b) => (b.type === "text" ? b.text ?? "" : b.type === "image" ? "[Image output]" : ""))
    .filter(Boolean)
    .join("\n");
}

function makeLocalId(prefix: string): string {
  return `${prefix}_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

export function useCopilotChat(onFatal: (kind: FatalKind) => void) {
  const socketRef = useRef<ManagedSocket | null>(null);
  const activeAssistantIdRef = useRef<string | null>(null);
  const lastUserMsgIdRef = useRef<string | null>(null);
  const onFatalRef = useRef(onFatal);
  onFatalRef.current = onFatal;
  const eventHandlerRef = useRef<(raw: Record<string, unknown>) => void>(() => {});

  const [status, setStatus] = useState<SocketStatus>("idle");
  const [providers, setProviders] = useState<AiProviderInfo[]>([]);
  const [selectedProvider, setSelectedProvider] = useState<AiProviderId>("gemini");
  const [selectedModel, setSelectedModel] = useState<string | null>(null);

  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [chatError, setChatError] = useState<string | null>(null);

  const [pendingApprovals, setPendingApprovals] = useState<PendingApprovalItem[]>([]);
  const [decidingId, setDecidingId] = useState<string | null>(null);

  const refreshConversations = useCallback(async () => {
    try {
      const res = await getConversations(30);
      setConversations(res.items ?? []);
    } catch {
      // Non-fatal
    }
  }, []);

  const syncPendingApprovals = useCallback(async () => {
    try {
      const res = await getPendingApprovals();
      const items = res.items ?? [];
      setPendingApprovals(items);
    } catch {
      // Non-fatal
    }
  }, []);

  const loadProviders = useCallback(async () => {
    try {
      const res = await getAiProviders();
      setProviders(res.providers ?? []);
      const defaultProv =
        res.providers.find((p) => p.id === res.default && p.configured) ??
        res.providers.find((p) => p.configured) ??
        res.providers[0];
      if (defaultProv) {
        setSelectedProvider(defaultProv.id);
        setSelectedModel(defaultProv.default_model);
      }
    } catch {
      // Fallback defaults if backend providers endpoint not yet reachable
      setProviders([
        {
          id: "gemini",
          configured: true,
          default_model: "gemini-helium",
          models: ["gemini-helium"],
        },
        {
          id: "anthropic",
          configured: false,
          default_model: "claude-sonnet-5-5",
          models: ["claude-sonnet-5-5"],
        },
      ]);
    }
  }, []);

  const handleServerEvent = useCallback(
    (raw: Record<string, unknown>) => {
      const type = String(raw.type ?? "");

      if (type === "ping") {
        if (typeof raw.t === "number") {
          socketRef.current?.sendJson({ type: "pong", t: raw.t });
        } else {
          socketRef.current?.sendJson({ type: "pong" });
        }
        return;
      }

      if (type === "pong") return;

      if (type === "run_started") {
        const runId = String(raw.run_id ?? "");
        const convId = raw.conversation_id ? String(raw.conversation_id) : null;
        const provider = (raw.provider as AiProviderId | undefined) ?? selectedProvider;
        const model = raw.model ? String(raw.model) : undefined;

        setActiveRunId(runId || null);
        if (convId) setConversationId(convId);
        setChatError(null);

        const assistantId = makeLocalId("ast");
        activeAssistantIdRef.current = assistantId;
        setMessages((prev) => [
          ...prev,
          {
            id: assistantId,
            role: "assistant",
            text: "",
            tools: [],
            provider,
            model,
            streaming: true,
            createdAt: new Date().toISOString(),
          },
        ]);
        return;
      }

      if (type === "screen_attached") {
        const b64 = typeof raw.thumbnail_b64 === "string" ? raw.thumbnail_b64 : null;
        const userId = lastUserMsgIdRef.current;
        if (b64 && userId) {
          const dataUrl = b64.startsWith("data:") ? b64 : `data:image/jpeg;base64,${b64}`;
          setMessages((prev) =>
            prev.map((m) => (m.id === userId ? { ...m, thumbnailDataUrl: dataUrl } : m)),
          );
        }
        return;
      }

      if (type === "text_delta") {
        const delta = typeof raw.text === "string" ? raw.text : "";
        if (!delta) return;
        const targetId = activeAssistantIdRef.current;
        if (!targetId) return;
        setMessages((prev) =>
          prev.map((m) => (m.id === targetId ? { ...m, text: m.text + delta } : m)),
        );
        return;
      }

      if (type === "tool_call") {
        const targetId = activeAssistantIdRef.current;
        if (!targetId) return;
        const toolEntry: ToolActivity = {
          call_id: String(raw.call_id ?? makeLocalId("call")),
          tool: String(raw.tool ?? "unknown_tool"),
          server: String(raw.server ?? "mcp"),
          arguments:
            raw.arguments && typeof raw.arguments === "object"
              ? (raw.arguments as Record<string, unknown>)
              : {},
          risk: (raw.risk as RiskLevel) ?? "low",
          status: raw.needs_approval ? "waiting_approval" : "running",
        };
        setMessages((prev) =>
          prev.map((m) =>
            m.id === targetId ? { ...m, tools: [...(m.tools ?? []), toolEntry] } : m,
          ),
        );
        return;
      }

      if (type === "tool_approval_required") {
        const item: PendingApprovalItem = {
          request_id: String(raw.request_id ?? ""),
          run_id: String(raw.run_id ?? ""),
          call_id: raw.call_id ? String(raw.call_id) : undefined,
          tool: String(raw.tool ?? ""),
          server: raw.server ? String(raw.server) : undefined,
          arguments:
            raw.arguments && typeof raw.arguments === "object"
              ? (raw.arguments as Record<string, unknown>)
              : {},
          risk: (raw.risk as RiskLevel) ?? "high",
          reason: raw.reason ? String(raw.reason) : undefined,
          expires_at: String(raw.expires_at ?? new Date(Date.now() + 60000).toISOString()),
          timeout_s: typeof raw.timeout_s === "number" ? raw.timeout_s : 60,
        };
        if (!item.request_id) return;
        setPendingApprovals((prev) =>
          prev.some((p) => p.request_id === item.request_id) ? prev : [...prev, item],
        );
        return;
      }

      if (type === "tool_approval_resolved") {
        const requestId = String(raw.request_id ?? "");
        const callId = String(raw.call_id ?? "");
        const decision = String(raw.decision ?? "");
        setPendingApprovals((prev) => prev.filter((p) => p.request_id !== requestId));

        const targetId = activeAssistantIdRef.current;
        if (targetId && callId) {
          setMessages((prev) =>
            prev.map((m) =>
              m.id !== targetId
                ? m
                : {
                    ...m,
                    tools: (m.tools ?? []).map((t) =>
                      t.call_id === callId
                        ? {
                            ...t,
                            status: decision === "approved" ? "running" : "denied",
                            error: decision === "approved" ? undefined : decision,
                          }
                        : t,
                    ),
                  },
            ),
          );
        }
        return;
      }

      if (type === "tool_result") {
        const targetId = activeAssistantIdRef.current;
        const callId = String(raw.call_id ?? "");
        if (!targetId || !callId) return;
        const ok = Boolean(raw.ok);
        const errorStr = typeof raw.error === "string" ? raw.error : undefined;
        const outputText = extractToolText(raw.content as ToolResultBlock[] | undefined);
        const durationMs = typeof raw.duration_ms === "number" ? raw.duration_ms : undefined;

        setMessages((prev) =>
          prev.map((m) =>
            m.id !== targetId
              ? m
              : {
                  ...m,
                  tools: (m.tools ?? []).map((t) =>
                    t.call_id === callId
                      ? {
                          ...t,
                          status: ok
                            ? "completed"
                            : errorStr === "denied" || errorStr === "approval_timeout"
                              ? "denied"
                              : "error",
                          outputText,
                          error: errorStr,
                          durationMs,
                        }
                      : t,
                  ),
                },
          ),
        );
        return;
      }

      if (type === "run_completed") {
        const targetId = activeAssistantIdRef.current;
        if (targetId) {
          setMessages((prev) =>
            prev.map((m) => (m.id === targetId ? { ...m, streaming: false } : m)),
          );
        }
        activeAssistantIdRef.current = null;
        setActiveRunId(null);
        void refreshConversations();
        return;
      }

      if (type === "error") {
        const msg = String(raw.message ?? "Terjadi kesalahan pada AI Copilot.");
        setChatError(msg);
        const targetId = activeAssistantIdRef.current;
        if (targetId) {
          setMessages((prev) =>
            prev.map((m) => (m.id === targetId ? { ...m, streaming: false, error: msg } : m)),
          );
        }
        activeAssistantIdRef.current = null;
        setActiveRunId(null);
      }
    },
    [refreshConversations, selectedProvider],
  );

  eventHandlerRef.current = handleServerEvent;

  // Connect persistent WS /ws/chat ONCE while authenticated (no reconnect on provider switch!)
  useEffect(() => {
    void loadProviders();
    void refreshConversations();

    const sock = new ManagedSocket("/ws/chat", {
      onStatus: (nextStatus) => {
        setStatus(nextStatus);
        if (nextStatus === "reconnecting" || nextStatus === "closed") {
          const targetId = activeAssistantIdRef.current;
          if (targetId) {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === targetId
                  ? {
                      ...m,
                      streaming: false,
                      text: m.text || "(Koneksi terputus saat menunggu balasan — silakan kirim ulang.)",
                    }
                  : m,
              ),
            );
            activeAssistantIdRef.current = null;
          }
          setActiveRunId(null);
        }
      },
      onOpen: () => {
        void syncPendingApprovals();
      },
      onText: (raw) => eventHandlerRef.current(raw),
      onFatal: (k) => onFatalRef.current(k),
    });
    socketRef.current = sock;
    sock.start();

    return () => {
      sock.stop();
      socketRef.current = null;
    };
  }, [loadProviders, refreshConversations, syncPendingApprovals]);

  const selectProvider = useCallback(
    (id: AiProviderId) => {
      const info = providers.find((p) => p.id === id);
      if (info && !info.configured) return;
      setSelectedProvider(id);
      if (info) setSelectedModel(info.default_model);
    },
    [providers],
  );

  const sendMessage = useCallback(
    (text: string, attachScreen: boolean, localPreviewUrl?: string | null) => {
      const trimmed = text.trim();
      if (!trimmed || activeRunId) return false;
      if (status !== "open") {
        setChatError("Koneksi chat belum tersambung. Tunggu sebentar...");
        return false;
      }

      setChatError(null);
      const userId = makeLocalId("usr");
      lastUserMsgIdRef.current = userId;
      setMessages((prev) => [
        ...prev,
        {
          id: userId,
          role: "user",
          text: trimmed,
          thumbnailDataUrl: attachScreen ? localPreviewUrl ?? undefined : undefined,
          createdAt: new Date().toISOString(),
        },
      ]);

      const ok = socketRef.current?.sendJson({
        type: "chat",
        conversation_id: conversationId,
        message: trimmed,
        attach_screen: attachScreen,
        provider: selectedProvider,
        model: selectedModel,
      });

      if (!ok) {
        setChatError("Gagal mengirim pesan melalui WebSocket.");
        return false;
      }
      return true;
    },
    [activeRunId, conversationId, selectedModel, selectedProvider, status],
  );

  const cancelRun = useCallback(() => {
    if (!activeRunId) return;
    socketRef.current?.sendJson({ type: "cancel", run_id: activeRunId });
  }, [activeRunId]);

  const resolveApproval = useCallback(
    async (requestId: string, decision: "approve" | "deny") => {
      setDecidingId(requestId);
      try {
        const sentViaWs =
          status === "open" &&
          Boolean(
            socketRef.current?.sendJson({
              type: "approval",
              request_id: requestId,
              decision,
            }),
          );
        if (!sentViaWs) {
          await decideApproval(requestId, decision);
        }
        setPendingApprovals((prev) => prev.filter((p) => p.request_id !== requestId));
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          setPendingApprovals((prev) => prev.filter((p) => p.request_id !== requestId));
        } else {
          setChatError(err instanceof Error ? err.message : "Gagal mengirim keputusan approval.");
        }
      } finally {
        setDecidingId(null);
      }
    },
    [status],
  );

  const selectConversation = useCallback(async (id: string) => {
    setLoadingHistory(true);
    setChatError(null);
    try {
      const detail = await getConversation(id);
      setConversationId(detail.id);
      const mapped: ChatMessage[] = [];
      for (const m of detail.messages) {
        if (m.role === "tool") continue;
        const textParts = m.content
          .filter((b) => b.type === "text" && b.text)
          .map((b) => b.text ?? "")
          .join("\n");
        const imgBlock = m.content.find((b) => b.thumbnail_b64 || b.data_b64);
        const rawB64 = imgBlock?.thumbnail_b64 ?? imgBlock?.data_b64;
        const thumbnailDataUrl = rawB64
          ? rawB64.startsWith("data:")
            ? rawB64
            : `data:${imgBlock?.mime ?? "image/jpeg"};base64,${rawB64}`
          : undefined;
        mapped.push({
          id: m.id,
          role: m.role,
          text: textParts,
          thumbnailDataUrl,
          createdAt: m.created_at,
        });
      }
      setMessages(mapped);
    } catch (err) {
      setChatError(err instanceof Error ? err.message : "Gagal memuat riwayat percakapan.");
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  const startNewConversation = useCallback(() => {
    if (activeRunId) {
      socketRef.current?.sendJson({ type: "cancel", run_id: activeRunId });
    }
    setConversationId(null);
    setMessages([]);
    setActiveRunId(null);
    setChatError(null);
    activeAssistantIdRef.current = null;
  }, [activeRunId]);

  const removeConversation = useCallback(
    async (id: string) => {
      try {
        await deleteConversation(id);
        setConversations((prev) => prev.filter((c) => c.id !== id));
        if (conversationId === id) {
          startNewConversation();
        }
      } catch (err) {
        setChatError(err instanceof Error ? err.message : "Gagal menghapus percakapan.");
      }
    },
    [conversationId, startNewConversation],
  );

  return {
    status,
    providers,
    selectedProvider,
    selectedModel,
    selectProvider,
    setSelectedModel,
    conversationId,
    conversations,
    loadingHistory,
    messages,
    activeRunId,
    chatError,
    clearError: () => setChatError(null),
    pendingApprovals,
    decidingId,
    sendMessage,
    cancelRun,
    resolveApproval,
    refreshConversations,
    selectConversation,
    startNewConversation,
    removeConversation,
  };
}
