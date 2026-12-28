import { useCallback, useEffect, useState } from "react";
import { Loader2, Minimize2, WifiOff } from "lucide-react";
import LoginScreen from "./components/LoginScreen";
import ScreenViewer from "./components/ScreenViewer";
import ShortcutBar from "./components/ShortcutBar";
import TopBar from "./components/TopBar";
import { BottomNav } from "./components/BottomNav";
import { CopilotView } from "./components/copilot/CopilotView";
import { HitlApprovalModal } from "./components/copilot/HitlApprovalModal";
import { SystemView } from "./components/system/SystemView";
import { KillSwitchLockedView } from "./components/KillSwitchLockedView";
import { useControl } from "./hooks/useControl";
import { useScreenStream } from "./hooks/useScreenStream";
import { useCopilotChat } from "./hooks/useCopilotChat";
import { useMcpManager } from "./hooks/useMcpManager";
import { useSystemDashboard } from "./hooks/useSystemDashboard";
import {
  getHealth,
  loadAuth,
  logout,
  onAuthLost,
  onKillSwitchLocked,
  saveAuth,
  type AuthState,
} from "./lib/api";
import type { ControlMode, FatalKind, TabId } from "./lib/types";

const MODE_KEY = "dudung.mode";
const SENS_KEY = "dudung.sens";
const SPLIT_KEY = "dudung.splitPad";

function useOnlineStatus(): boolean {
  const [online, setOnline] = useState<boolean>(() =>
    typeof navigator !== "undefined" ? navigator.onLine : true,
  );

  useEffect(() => {
    const up = () => setOnline(true);
    const down = () => setOnline(false);
    window.addEventListener("online", up);
    window.addEventListener("offline", down);
    return () => {
      window.removeEventListener("online", up);
      window.removeEventListener("offline", down);
    };
  }, []);

  return online;
}

function RemoteWorkspace({
  focusMode,
  onToggleFocus,
  onFatal,
  onLogout,
}: {
  focusMode: boolean;
  onToggleFocus: (v: boolean) => void;
  onFatal: (k: FatalKind) => void;
  onLogout: () => void;
}) {
  const [mode, setModeState] = useState<ControlMode>(() =>
    localStorage.getItem(MODE_KEY) === "direct" ? "direct" : "trackpad",
  );
  const [sensitivity, setSensState] = useState<number>(() => {
    const n = Number(localStorage.getItem(SENS_KEY));
    return Number.isFinite(n) && n >= 1 && n <= 3.5 ? n : 2.1;
  });
  const [splitTrackpad, setSplitState] = useState<boolean>(
    () => localStorage.getItem(SPLIT_KEY) === "1",
  );

  const setMode = (m: ControlMode) => {
    localStorage.setItem(MODE_KEY, m);
    setModeState(m);
  };
  const setSensitivity = (v: number) => {
    localStorage.setItem(SENS_KEY, String(v));
    setSensState(v);
  };
  const setSplitTrackpad = (v: boolean) => {
    localStorage.setItem(SPLIT_KEY, v ? "1" : "0");
    setSplitState(v);
  };

  const stream = useScreenStream(onFatal);
  const control = useControl(onFatal);

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-slate-50">
      {!focusMode && (
        <TopBar
          status={stream.status}
          controlStatus={control.status}
          quality={stream.quality}
          onQuality={stream.setQuality}
          mode={mode}
          onMode={setMode}
          monitors={stream.monitors}
          monitor={stream.monitor}
          onMonitor={stream.setMonitor}
          stats={stream.stats}
          sensitivity={sensitivity}
          onSensitivity={setSensitivity}
          splitTrackpad={splitTrackpad}
          onSplitTrackpad={setSplitTrackpad}
          onEnterFocus={() => onToggleFocus(true)}
          onLogout={onLogout}
        />
      )}
      <main className={`relative flex min-h-0 flex-1 items-center justify-center ${focusMode ? "p-1" : "p-2"}`}>
        <ScreenViewer
          canvasRef={stream.canvasRef}
          control={control}
          mode={mode}
          sensitivity={sensitivity}
          splitTrackpad={!focusMode && splitTrackpad}
        />
        {focusMode && (
          <button
            type="button"
            aria-label="Keluar dari mode fokus"
            onClick={() => onToggleFocus(false)}
            className="glass-panel absolute right-3 top-3 z-20 flex items-center gap-1.5 rounded-full border border-white/70 px-3 py-1.5 text-xs font-semibold text-slate-800 shadow-md transition active:scale-95"
          >
            <Minimize2 size={13} />
            <span>Exit Focus</span>
          </button>
        )}
        {!stream.hasFrame && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <div className="flex items-center gap-2 rounded-lg bg-white/90 px-3 py-2 text-sm text-slate-600 shadow-sm">
              <Loader2 size={16} className="animate-spin" /> Menunggu tangkapan layar
            </div>
          </div>
        )}
        {control.lastError && (
          <div className="pointer-events-none absolute bottom-3 left-1/2 -translate-x-1/2 rounded-lg bg-slate-900/90 px-3 py-1.5 text-xs text-white">
            {control.lastError}
          </div>
        )}
      </main>
      <ShortcutBar control={control} showClicks={mode === "trackpad"} />
    </div>
  );
}

function AuthenticatedShell({
  online,
  onFatal,
  onLogout,
}: {
  online: boolean;
  onFatal: (k: FatalKind) => void;
  onLogout: () => void;
}) {
  const [tab, setTab] = useState<TabId>("remote");
  const [focusMode, setFocusMode] = useState(false);
  const copilot = useCopilotChat(onFatal);
  const mcp = useMcpManager();
  const system = useSystemDashboard(tab === "system", () => onFatal("killed"));

  return (
    <div className="h-app safe-pt landscape:safe-pr flex flex-col overflow-hidden bg-slate-50 landscape:flex-row">
      {!(tab === "remote" && focusMode) && (
        <BottomNav
          activeTab={tab}
          onSelect={(next) => {
            setFocusMode(false);
            setTab(next);
          }}
          pendingApprovalCount={copilot.pendingApprovals.length}
          copilotRunning={Boolean(copilot.activeRunId)}
        />
      )}

      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
        {!online && (
          <div className="flex shrink-0 items-center justify-center gap-1.5 bg-amber-500 px-3 py-1 text-xs font-medium text-white">
            <WifiOff className="h-3.5 w-3.5" strokeWidth={2} />
            <span>No internet connection — waiting to reconnect</span>
          </div>
        )}

        {tab === "remote" && (
          <RemoteWorkspace
            focusMode={focusMode}
            onToggleFocus={setFocusMode}
            onFatal={onFatal}
            onLogout={onLogout}
          />
        )}

        {tab === "copilot" && (
          <CopilotView
            status={copilot.status}
            providers={copilot.providers}
            selectedProvider={copilot.selectedProvider}
            selectedModel={copilot.selectedModel}
            onSelectProvider={copilot.selectProvider}
            onSelectModel={copilot.setSelectedModel}
            conversationId={copilot.conversationId}
            conversations={copilot.conversations}
            loadingHistory={copilot.loadingHistory}
            messages={copilot.messages}
            activeRunId={copilot.activeRunId}
            chatError={copilot.chatError}
            onClearError={copilot.clearError}
            onSendMessage={copilot.sendMessage}
            onCancelRun={copilot.cancelRun}
            onSelectConversation={copilot.selectConversation}
            onNewConversation={copilot.startNewConversation}
            onDeleteConversation={copilot.removeConversation}
            mcpServers={mcp.servers}
            mcpToolsByServer={mcp.toolsByServer}
            mcpLoading={mcp.loading}
            mcpReloading={mcp.reloading}
            mcpBusyKey={mcp.busyKey}
            mcpLoadingToolsFor={mcp.loadingToolsFor}
            mcpError={mcp.error}
            onLoadMcpTools={mcp.loadTools}
            onToggleMcpServer={mcp.setServerEnabled}
            onToggleMcpTool={mcp.setToolEnabled}
            onReloadMcp={mcp.reloadAll}
          />
        )}

        {tab === "system" && (
          <SystemView
            stats={system.stats}
            processes={system.processes}
            volume={system.volume}
            loading={system.loading}
            error={system.error}
            actionNotice={system.actionNotice}
            locking={system.locking}
            killing={system.killing}
            onVolumeChange={system.updateVolumeLevel}
            onToggleMute={() => void system.toggleMute()}
            onLockScreen={system.lockScreen}
            onKillSwitch={system.activateKillSwitch}
            onRefresh={system.refreshNow}
            onLogout={onLogout}
          />
        )}
      </div>

      {/* Global HITL Approval Modal (visible on any active tab) */}
      <HitlApprovalModal
        approvals={copilot.pendingApprovals}
        decidingId={copilot.decidingId}
        onDecide={copilot.resolveApproval}
      />
    </div>
  );
}

export default function App() {
  const online = useOnlineStatus();
  const [auth, setAuth] = useState<AuthState | null>(() => loadAuth());
  const [notice, setNotice] = useState<string | undefined>();
  const [killed, setKilled] = useState(false);

  const drop = useCallback((msg?: string) => {
    saveAuth(null);
    setAuth(null);
    setNotice(msg);
  }, []);

  const enterKilledState = useCallback(() => {
    saveAuth(null);
    setAuth(null);
    setKilled(true);
  }, []);

  useEffect(() => {
    onAuthLost(() => drop("Sesi berakhir. Silakan masuk lagi."));
    onKillSwitchLocked(() => enterKilledState());
    return () => {
      onAuthLost(null);
      onKillSwitchLocked(null);
    };
  }, [drop, enterKilledState]);

  // Check initial health to detect if host is already in kill-switch locked state
  useEffect(() => {
    void getHealth()
      .then((h) => {
        if (h.locked) setKilled(true);
      })
      .catch(() => {
        // Ignore if unreachable at boot
      });
  }, []);

  useEffect(() => {
    if (!auth) return;
    const t = window.setTimeout(
      () => drop("Sesi berakhir. Silakan masuk lagi."),
      Math.max(0, auth.expiresAt - Date.now()),
    );
    return () => window.clearTimeout(t);
  }, [auth, drop]);

  const onFatal = useCallback(
    (k: FatalKind) => {
      if (k === "killed") {
        enterKilledState();
      } else if (k === "replaced") {
        drop("Sesi dibuka di perangkat atau tab lain.");
      } else {
        drop("Sesi berakhir. Silakan masuk lagi.");
      }
    },
    [drop, enterKilledState],
  );

  if (killed) {
    return (
      <KillSwitchLockedView
        hasFreshAuth={Boolean(auth)}
        onAuthUpdated={(fresh) => setAuth(fresh)}
        onUnlocked={() => {
          setKilled(false);
          setNotice(undefined);
        }}
      />
    );
  }

  if (!auth) {
    return (
      <LoginScreen
        notice={notice}
        onLogin={(a) => {
          setNotice(undefined);
          setAuth(a);
          void getHealth()
            .then((h) => {
              if (h.locked) setKilled(true);
            })
            .catch(() => {});
        }}
      />
    );
  }

  return (
    <AuthenticatedShell
      online={online}
      onFatal={onFatal}
      onLogout={() => {
        void logout();
        setAuth(null);
        setNotice(undefined);
      }}
    />
  );
}
