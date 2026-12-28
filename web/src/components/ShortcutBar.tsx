import { useState } from "react";
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Camera,
  Check,
  Clipboard,
  ClipboardCopy,
  ClipboardPaste,
  CornerDownLeft,
  Delete,
  Keyboard,
  LayoutGrid,
  MousePointer2,
  PanelLeft,
  PanelRight,
  RefreshCw,
  Save,
  Search,
  Send,
  Undo2,
  X,
} from "lucide-react";
import type { Control } from "../hooks/useControl";

type Category = "work" | "window" | "nav";
type Item = { label: string; keys: string[]; icon?: React.ReactNode; title?: string };

const GROUPS: Record<Category, Item[]> = {
  work: [
    { label: "Save", keys: ["ctrl", "s"], icon: <Save size={13} />, title: "Ctrl+S" },
    { label: "Copy", keys: ["ctrl", "c"], icon: <ClipboardCopy size={13} />, title: "Ctrl+C" },
    { label: "Paste", keys: ["ctrl", "v"], icon: <ClipboardPaste size={13} />, title: "Ctrl+V" },
    { label: "Undo", keys: ["ctrl", "z"], icon: <Undo2 size={13} />, title: "Ctrl+Z" },
    { label: "Find", keys: ["ctrl", "f"], icon: <Search size={13} />, title: "Ctrl+F" },
    { label: "New Tab", keys: ["ctrl", "t"], title: "Ctrl+T" },
    { label: "Close", keys: ["ctrl", "w"], title: "Ctrl+W" },
    { label: "Reload", keys: ["f5"], icon: <RefreshCw size={13} />, title: "F5" },
    { label: "Enter", keys: ["enter"], icon: <CornerDownLeft size={13} /> },
    { label: "Esc", keys: ["esc"] },
    { label: "Bksp", keys: ["backspace"], icon: <Delete size={13} /> },
  ],
  window: [
    { label: "Alt+Tab", keys: ["alt", "tab"], title: "Switch window" },
    { label: "Task View", keys: ["win", "tab"], icon: <LayoutGrid size={13} />, title: "Win+Tab" },
    { label: "Desktop", keys: ["win", "d"], title: "Win+D" },
    { label: "Snap L", keys: ["win", "left"], icon: <PanelLeft size={13} />, title: "Win+Left" },
    { label: "Snap R", keys: ["win", "right"], icon: <PanelRight size={13} />, title: "Win+Right" },
    { label: "Snip", keys: ["win", "shift", "s"], icon: <Camera size={13} />, title: "Win+Shift+S" },
    { label: "Win", keys: ["win"], title: "Start Menu" },
  ],
  nav: [
    { label: "Up", keys: ["up"], icon: <ArrowUp size={13} /> },
    { label: "Down", keys: ["down"], icon: <ArrowDown size={13} /> },
    { label: "Left", keys: ["left"], icon: <ArrowLeft size={13} /> },
    { label: "Right", keys: ["right"], icon: <ArrowRight size={13} /> },
    { label: "PgUp", keys: ["pageup"] },
    { label: "PgDn", keys: ["pagedown"] },
    { label: "Home", keys: ["home"] },
    { label: "End", keys: ["end"] },
    { label: "Tab", keys: ["tab"] },
    { label: "Del", keys: ["delete"] },
  ],
};

export default function ShortcutBar({
  control,
  showClicks,
}: {
  control: Control;
  showClicks: boolean;
}) {
  const [typing, setTyping] = useState(false);
  const [value, setValue] = useState("");
  const [category, setCategory] = useState<Category>("work");
  const [pasteNotice, setPasteNotice] = useState<string | null>(null);

  const fire = (keys: string[]) => (keys.length === 1 ? control.key(keys[0]) : control.hotkey(keys));

  const sendText = (pressEnter = false) => {
    if (!value) return;
    control.text(value);
    if (pressEnter) {
      window.setTimeout(() => control.key("enter"), 60);
    }
    setValue("");
  };

  const pasteFromPhone = async () => {
    try {
      const clip = await navigator.clipboard?.readText();
      if (clip) {
        control.text(clip);
        setPasteNotice("Sent");
        window.setTimeout(() => setPasteNotice(null), 1500);
      } else {
        setTyping(true);
      }
    } catch {
      // iOS Safari may require manual paste into focused input
      setTyping(true);
    }
  };

  const nextCategory = () => {
    const order: Category[] = ["work", "window", "nav"];
    setCategory(order[(order.indexOf(category) + 1) % order.length]);
  };

  return (
    <div className="mx-2 mb-1.5 shrink-0">
      {typing && (
        <form
          className="glass-panel mb-1.5 flex items-center gap-1.5 rounded-2xl border border-slate-200/80 p-1.5 shadow-sm"
          onSubmit={(e) => {
            e.preventDefault();
            sendText(false);
          }}
        >
          <input
            autoFocus
            value={value}
            onChange={(e) => setValue(e.target.value)}
            placeholder="Ketik atau tempel teks ke laptop..."
            autoCapitalize="off"
            autoCorrect="off"
            className="min-w-0 flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-[16px] text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none sm:text-sm"
          />
          <button
            type="button"
            disabled={!value}
            title="Kirim + Enter"
            onClick={() => sendText(true)}
            className="flex h-9 items-center gap-1 rounded-xl border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 transition active:scale-95 disabled:opacity-40"
          >
            <CornerDownLeft size={14} />
          </button>
          <button
            type="submit"
            disabled={!value}
            aria-label="Kirim teks"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-blue-600 text-white shadow-xs transition active:scale-95 disabled:opacity-40"
          >
            <Send size={15} />
          </button>
        </form>
      )}

      <div className="glass-panel flex items-center gap-1.5 rounded-2xl border border-slate-200/80 px-2 py-1.5 shadow-xs">
        <button
          type="button"
          aria-label={typing ? "Tutup papan ketik" : "Papan ketik"}
          onClick={() => setTyping((v) => !v)}
          className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border transition active:scale-95 ${
            typing
              ? "border-blue-600 bg-blue-600 text-white"
              : "border-slate-200/80 bg-white text-slate-700 hover:text-blue-600"
          }`}
        >
          {typing ? <X size={15} /> : <Keyboard size={15} />}
        </button>

        {/* One-tap paste from phone clipboard */}
        <button
          type="button"
          title="Tempel clipboard HP ke laptop"
          onClick={() => void pasteFromPhone()}
          className="flex h-9 shrink-0 items-center gap-1 rounded-xl border border-slate-200/80 bg-white px-2 text-[11px] font-medium text-slate-700 transition active:scale-95 hover:text-blue-600"
        >
          {pasteNotice ? (
            <Check size={13} className="text-emerald-600" />
          ) : (
            <Clipboard size={13} />
          )}
          <span>{pasteNotice ?? "Clip"}</span>
        </button>

        {showClicks && (
          <div className="flex shrink-0 items-center gap-1">
            <button
              type="button"
              onClick={() => control.click("left")}
              className="flex h-9 items-center gap-1 rounded-xl border border-slate-200/80 bg-white px-2 text-[11px] font-medium text-slate-700 transition active:scale-95 active:bg-blue-50 active:text-blue-600"
            >
              <MousePointer2 size={13} />
              <span>L</span>
            </button>
            <button
              type="button"
              onClick={() => control.click("right")}
              className="flex h-9 items-center gap-1 rounded-xl border border-slate-200/80 bg-white px-2 text-[11px] font-medium text-slate-700 transition active:scale-95 active:bg-blue-50 active:text-blue-600"
            >
              <MousePointer2 size={13} className="-scale-x-100" />
              <span>R</span>
            </button>
          </div>
        )}

        {/* Cycle macro group: Work / Win / Nav */}
        <button
          type="button"
          onClick={nextCategory}
          title="Ganti kategori shortcut"
          className="h-9 shrink-0 rounded-xl bg-slate-900 px-2 text-[10px] font-semibold uppercase tracking-wide text-white transition active:scale-95"
        >
          {category}
        </button>

        <div className="no-scrollbar flex flex-1 gap-1.5 overflow-x-auto">
          {GROUPS[category].map((it) => (
            <button
              key={it.label}
              type="button"
              title={it.title ?? it.label}
              onClick={() => fire(it.keys)}
              className="flex h-9 shrink-0 items-center gap-1 rounded-xl border border-slate-200/80 bg-white px-2.5 text-[11px] font-medium text-slate-700 transition active:scale-95 active:bg-blue-50 active:text-blue-600"
            >
              {it.icon}
              <span>{it.label}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
