import { History, MessageSquare, Plus, Trash2, X } from "lucide-react";
import type { ConversationSummary } from "../../lib/types";

interface HistoryDrawerProps {
  open: boolean;
  onClose: () => void;
  conversations: ConversationSummary[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onNewChat: () => void;
  onDelete: (id: string) => void;
}

function formatRelativeTime(iso: string): string {
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return "";
  const diffMin = Math.max(0, Math.round((Date.now() - ts) / 60000));
  if (diffMin < 1) return "Just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  return new Date(ts).toLocaleDateString();
}

export function HistoryDrawer({
  open,
  onClose,
  conversations,
  activeId,
  onSelect,
  onNewChat,
  onDelete,
}: HistoryDrawerProps) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center bg-slate-900/35 backdrop-blur-xs">
      <div className="safe-pb glass-panel flex max-h-[75dvh] w-full max-w-lg flex-col rounded-t-3xl border-t border-slate-200/80 shadow-xl">
        <div className="flex justify-center pt-2.5">
          <span className="h-1 w-10 rounded-full bg-slate-300" />
        </div>

        <div className="flex items-center justify-between border-b border-slate-200/70 px-4 py-3">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-slate-100 text-slate-700">
              <History className="h-4 w-4" strokeWidth={1.75} />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Conversations</h2>
              <p className="text-[11px] text-slate-500">{conversations.length} saved</p>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => {
                onNewChat();
                onClose();
              }}
              className="flex h-9 items-center gap-1 rounded-xl bg-slate-900 px-3 text-xs font-medium text-white transition active:scale-95 hover:bg-slate-800"
            >
              <Plus className="h-3.5 w-3.5" strokeWidth={2} />
              <span>New</span>
            </button>
            <button
              type="button"
              aria-label="Close history"
              onClick={onClose}
              className="flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 transition active:scale-95 hover:bg-slate-50"
            >
              <X className="h-4 w-4" strokeWidth={1.75} />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-4 py-3">
          {conversations.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-200 bg-white/60 px-4 py-8 text-center">
              <MessageSquare className="mx-auto mb-2 h-6 w-6 text-slate-400" strokeWidth={1.6} />
              <p className="text-xs font-medium text-slate-700">No chat history yet</p>
              <p className="mt-1 text-[11px] text-slate-500">
                Start a conversation with Gemini or Claude to control your PC.
              </p>
            </div>
          ) : (
            <div className="space-y-2">
              {conversations.map((conv) => {
                const isActive = conv.id === activeId;
                return (
                  <div
                    key={conv.id}
                    className={`flex items-center justify-between gap-2 rounded-2xl border px-3.5 py-2.5 transition ${
                      isActive
                        ? "border-blue-200 bg-blue-50/70"
                        : "border-slate-200/80 bg-white/90 hover:bg-slate-50"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => {
                        onSelect(conv.id);
                        onClose();
                      }}
                      className="min-w-0 flex-1 text-left"
                    >
                      <p className="truncate text-xs font-semibold text-slate-900">
                        {conv.title || "Untitled conversation"}
                      </p>
                      <p className="mt-0.5 text-[11px] text-slate-500">
                        {conv.message_count} messages • {formatRelativeTime(conv.updated_at)}
                      </p>
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete ${conv.title}`}
                      onClick={() => onDelete(conv.id)}
                      className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl text-slate-400 transition hover:bg-rose-50 hover:text-rose-600"
                    >
                      <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                    </button>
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
