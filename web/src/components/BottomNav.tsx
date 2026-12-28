import { Monitor, SlidersHorizontal, Sparkles } from "lucide-react";
import type { TabId } from "../lib/types";

interface BottomNavProps {
  activeTab: TabId;
  onSelect: (tab: TabId) => void;
  pendingApprovalCount: number;
  copilotRunning: boolean;
}

const ITEMS: Array<{ id: TabId; label: string; Icon: typeof Monitor }> = [
  { id: "remote", label: "Remote", Icon: Monitor },
  { id: "copilot", label: "Copilot", Icon: Sparkles },
  { id: "system", label: "System", Icon: SlidersHorizontal },
];

/**
 * Adaptive mobile navigation:
 * - Portrait: thumb-zone Bottom Navigation Bar
 * - Landscape: compact Left Side Rail (64px) so the remote Windows screen gets full vertical height
 */
export function BottomNav({
  activeTab,
  onSelect,
  pendingApprovalCount,
  copilotRunning,
}: BottomNavProps) {
  return (
    <nav
      aria-label="Main navigation"
      className="safe-pb landscape:safe-pl glass-panel order-last shrink-0 border-t border-slate-200/80 px-3 pt-1.5 landscape:order-first landscape:flex landscape:w-[68px] landscape:flex-col landscape:items-center landscape:justify-between landscape:border-r landscape:border-t-0 landscape:px-1.5 landscape:py-3"
    >
      {/* Mini brand mark shown only in Landscape side rail */}
      <div className="hidden overflow-hidden rounded-xl border border-slate-200/80 bg-white shadow-xs landscape:block">
        <img src="/icons/logo-128.png" alt="DudungDesk" className="h-9 w-9 object-cover" />
      </div>

      <div className="mx-auto grid max-w-md grid-cols-3 gap-1.5 pb-1.5 landscape:flex landscape:w-full landscape:flex-col landscape:gap-2 landscape:pb-0">
        {ITEMS.map(({ id, label, Icon }) => {
          const active = activeTab === id;
          return (
            <button
              key={id}
              type="button"
              onClick={() => onSelect(id)}
              className={`relative flex flex-col items-center justify-center gap-0.5 rounded-2xl py-1.5 text-[11px] font-medium transition active:scale-95 landscape:w-full landscape:py-2 landscape:text-[10px] ${
                active
                  ? "bg-blue-50/95 text-blue-600 shadow-xs"
                  : "text-slate-500 hover:bg-slate-100/70 hover:text-slate-800"
              }`}
            >
              <div className="relative">
                <Icon className="h-5 w-5" strokeWidth={active ? 2 : 1.75} />
                {id === "copilot" && pendingApprovalCount > 0 && (
                  <span className="absolute -right-2 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-rose-600 px-1 text-[9px] font-bold text-white ring-2 ring-white">
                    {pendingApprovalCount}
                  </span>
                )}
                {id === "copilot" && pendingApprovalCount === 0 && copilotRunning && (
                  <span className="absolute -right-1 -top-0.5 h-2 w-2 animate-pulse rounded-full bg-blue-600 ring-2 ring-white" />
                )}
              </div>
              <span>{label}</span>
            </button>
          );
        })}
      </div>

      <div className="hidden h-4 landscape:block" />
    </nav>
  );
}
