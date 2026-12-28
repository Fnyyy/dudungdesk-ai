import { useState } from "react";
import { AlertCircle, ArrowRight, Eye, EyeOff, Loader2, Lock, Server, ShieldCheck } from "lucide-react";
import { agentBase, ApiError, login, setAgentBase, type AuthState } from "../lib/api";

export default function LoginScreen({
  onLogin,
  notice,
}: {
  onLogin: (a: AuthState) => void;
  notice?: string;
}) {
  const [pin, setPin] = useState("");
  const [showPin, setShowPin] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showServer, setShowServer] = useState(false);
  const [server, setServer] = useState(agentBase());

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pin || busy) return;
    setBusy(true);
    setError(null);
    setAgentBase(server);
    try {
      onLogin(await login(pin, navigator.userAgent.includes("Mobile") ? "Ponsel" : "Browser"));
    } catch (err) {
      if (err instanceof ApiError && err.code === "rate_limited") {
        setError(`Terlalu banyak percobaan. Coba lagi dalam ${err.retryAfter ?? 60} detik.`);
      } else {
        setError(err instanceof Error ? err.message : "Gagal masuk.");
      }
      setPin("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="h-app safe-pt safe-pb flex flex-col items-center justify-center px-6"
      style={{
        background:
          "radial-gradient(circle at 18% 12%, rgba(219, 234, 254, 0.85), transparent 42%), radial-gradient(circle at 85% 18%, rgba(224, 231, 255, 0.65), transparent 40%), linear-gradient(180deg, #f8fafc 0%, #f1f5f9 100%)",
      }}
    >
      <div className="w-full max-w-sm">
        <div className="mb-7 flex flex-col items-center text-center">
          <div className="mb-4 overflow-hidden rounded-[22px] border border-white/90 bg-white shadow-md ring-1 ring-slate-200/70">
            <img
              src="/icons/logo-128.png"
              alt="DudungDesk AI Logo"
              className="h-16 w-16 object-cover"
            />
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">DudungDesk AI</h1>
          <p className="mt-1 text-xs text-slate-500">
            Mobile Remote Workstation &amp; Local MCP Copilot
          </p>
        </div>

        <form
          onSubmit={submit}
          className="glass-panel rounded-3xl border border-slate-200/80 p-6 shadow-sm"
        >
          {notice && (
            <div className="mb-4 flex items-start gap-2 rounded-2xl border border-amber-200/80 bg-amber-50/90 px-3 py-2 text-xs text-amber-800">
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" strokeWidth={1.75} />
              <span>{notice}</span>
            </div>
          )}

          <label
            htmlFor="pin"
            className="mb-2 block text-[11px] font-semibold uppercase tracking-wider text-slate-500"
          >
            Host PIN / Password
          </label>
          <div className="relative">
            <Lock
              size={15}
              className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400"
            />
            <input
              id="pin"
              type={showPin ? "text" : "password"}
              autoFocus
              autoComplete="current-password"
              value={pin}
              onChange={(e) => setPin(e.target.value)}
              placeholder="Masukkan PIN laptop Anda"
              className="w-full rounded-2xl border border-slate-200/90 bg-white py-3 pl-10 pr-11 text-[16px] text-slate-900 placeholder:text-slate-400 outline-none transition focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10 sm:text-sm"
            />
            <button
              type="button"
              onClick={() => setShowPin((v) => !v)}
              aria-label={showPin ? "Sembunyikan PIN" : "Tampilkan PIN"}
              className="absolute right-2 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-xl text-slate-400 hover:bg-slate-100 hover:text-slate-700"
            >
              {showPin ? <EyeOff size={15} /> : <Eye size={15} />}
            </button>
          </div>

          {error && (
            <div
              role="alert"
              className="mt-3 flex items-start gap-2 rounded-2xl border border-rose-200/80 bg-rose-50 px-3 py-2 text-xs text-rose-700"
            >
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" strokeWidth={1.75} />
              <span>{error}</span>
            </div>
          )}

          <button
            type="submit"
            disabled={!pin || busy}
            className="mt-5 flex w-full items-center justify-center gap-2 rounded-2xl bg-blue-600 py-3 text-sm font-semibold text-white shadow-xs transition active:scale-[0.99] hover:bg-blue-700 disabled:bg-slate-200 disabled:text-slate-400"
          >
            {busy ? (
              <Loader2 size={16} className="animate-spin" />
            ) : (
              <>
                <span>Masuk ke Laptop</span>
                <ArrowRight size={15} />
              </>
            )}
          </button>

          <div className="mt-4 flex items-center justify-between text-[11px] text-slate-400">
            <span className="inline-flex items-center gap-1">
              <ShieldCheck size={13} className="text-emerald-500" />
              <span>Private Tailnet Auth</span>
            </span>
            <button
              type="button"
              onClick={() => setShowServer((v) => !v)}
              className="inline-flex items-center gap-1 text-slate-500 hover:text-slate-800"
            >
              <Server size={12} /> Agent URL
            </button>
          </div>

          {showServer && (
            <div className="mt-3 border-t border-slate-100 pt-3">
              <input
                value={server}
                onChange={(e) => setServer(e.target.value)}
                placeholder="Kosong = host sama, atau https://pc.ts.net"
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs outline-none focus:border-blue-500"
              />
              <p className="mt-1 text-[10px] text-slate-400">
                Isi hanya bila ingin menghubungkan ke alamat PC yang berbeda.
              </p>
            </div>
          )}
        </form>
      </div>
    </div>
  );
}
