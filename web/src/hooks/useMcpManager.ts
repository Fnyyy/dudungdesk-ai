import { useCallback, useEffect, useState } from "react";
import {
  getMcpServers,
  getMcpServerTools,
  reloadMcp,
  toggleMcpServer,
  toggleMcpTool,
} from "../lib/api";
import type { McpServerInfo, McpToolInfo } from "../lib/types";

export function useMcpManager() {
  const [servers, setServers] = useState<McpServerInfo[]>([]);
  const [toolsByServer, setToolsByServer] = useState<Record<string, McpToolInfo[]>>({});
  const [loading, setLoading] = useState(false);
  const [reloading, setReloading] = useState(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [loadingToolsFor, setLoadingToolsFor] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refreshServers = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await getMcpServers();
      setServers(res.servers ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal memuat daftar server MCP.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshServers();
  }, [refreshServers]);

  const loadTools = useCallback(async (serverName: string, force = false) => {
    if (!force && toolsByServer[serverName]) return;
    setLoadingToolsFor(serverName);
    setError(null);
    try {
      const res = await getMcpServerTools(serverName);
      setToolsByServer((prev) => ({ ...prev, [serverName]: res.tools ?? [] }));
    } catch (err) {
      setError(err instanceof Error ? err.message : `Gagal memuat tool dari ${serverName}.`);
    } finally {
      setLoadingToolsFor(null);
    }
  }, [toolsByServer]);

  const setServerEnabled = useCallback(async (name: string, enabled: boolean) => {
    setBusyKey(`server:${name}`);
    setError(null);
    try {
      const updated = await toggleMcpServer(name, enabled);
      setServers((prev) => prev.map((s) => (s.name === name ? { ...s, ...updated } : s)));
      if (enabled) {
        const res = await getMcpServerTools(name).catch(() => null);
        if (res) {
          setToolsByServer((prev) => ({ ...prev, [name]: res.tools ?? [] }));
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : `Gagal mengubah status server ${name}.`);
    } finally {
      setBusyKey(null);
    }
  }, []);

  const setToolEnabled = useCallback(
    async (serverName: string, toolName: string, enabled: boolean) => {
      setBusyKey(`tool:${serverName}:${toolName}`);
      setError(null);
      try {
        await toggleMcpTool(serverName, toolName, enabled);
        setToolsByServer((prev) => ({
          ...prev,
          [serverName]: (prev[serverName] ?? []).map((t) =>
            t.name === toolName ? { ...t, enabled } : t,
          ),
        }));
      } catch (err) {
        setError(err instanceof Error ? err.message : `Gagal mengubah status tool ${toolName}.`);
      } finally {
        setBusyKey(null);
      }
    },
    [],
  );

  const reloadAll = useCallback(async () => {
    setReloading(true);
    setError(null);
    try {
      const res = await reloadMcp();
      setServers(res.servers ?? []);
      setToolsByServer({});
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal memuat ulang konfigurasi MCP.");
    } finally {
      setReloading(false);
    }
  }, []);

  return {
    servers,
    toolsByServer,
    loading,
    reloading,
    busyKey,
    loadingToolsFor,
    error,
    refreshServers,
    loadTools,
    setServerEnabled,
    setToolEnabled,
    reloadAll,
  };
}
