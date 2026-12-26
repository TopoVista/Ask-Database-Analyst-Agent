"use client";

import { useEffect, useState } from "react";
import { Check, ExternalLink, Loader2, Plug, Unplug, X } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import {
  connectPlugin,
  disconnectPlugin,
  listPlugins,
  startGoogleOAuth,
  type PluginInfo,
} from "@/lib/api";
import { useChatStore } from "@/stores/chatStore";
import { cn } from "@/lib/utils";
import { isDriveChatEnabled } from "@/lib/driveChat";
import { ConnectorLogo } from "./ConnectorLogo";
import { CONNECTOR_LOGOS } from "./connectorLogos";

export function PluginPicker({ disabled }: { disabled?: boolean }) {
  const [open, setOpen] = useState(false);
  const [tokenPluginId, setTokenPluginId] = useState<string | null>(null);
  const [tokenInput, setTokenInput] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { getToken, isLoaded, userId } = useAuth();
  const queryClient = useQueryClient();
  const { enabledPlugins, togglePlugin, setEnabledPlugins, driveChatOwnerId, setDriveChatEnabled } = useChatStore();
  const driveActive = isDriveChatEnabled(enabledPlugins, driveChatOwnerId, isLoaded ? userId ?? null : null);

  useEffect(() => {
    const openPicker = () => setOpen(true);
    window.addEventListener("metrictrace:open-plugins", openPicker);
    return () => window.removeEventListener("metrictrace:open-plugins", openPicker);
  }, []);

  const {
    data: plugins = [],
    isLoading,
    isError: isPluginLoadError,
    error: pluginLoadError,
    refetch: refetchPlugins,
  } = useQuery({
    queryKey: ["plugins", userId],
    queryFn: async () => listPlugins(await getToken()),
    enabled: isLoaded && open,
    retry: false,
  });
  const isAuthenticationError =
    pluginLoadError instanceof Error &&
    /not authenticated|authentication required|unauthenticated/i.test(pluginLoadError.message);
  const requiresSignIn = isAuthenticationError;

  // Handle OAuth callback query params (?plugin_connected=gmail or ?plugin_error=...)
  useEffect(() => {
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    const connectedId = url.searchParams.get("plugin_connected");
    const oauthErr = url.searchParams.get("plugin_error");
    if (connectedId) {
      if (connectedId === "gdrive") {
        // Connection is not chat consent. Require the explicit owner-bound Enable button.
        setDriveChatEnabled(null, false);
        setOpen(true);
      } else if (!enabledPlugins.includes(connectedId)) {
        setEnabledPlugins([...enabledPlugins, connectedId]);
      }
      queryClient.invalidateQueries({ queryKey: ["plugins"] });
      url.searchParams.delete("plugin_connected");
      window.history.replaceState({}, "", url.toString());
    }
    if (oauthErr) {
      setErrorMsg(`Google connection failed: ${oauthErr}`);
      setOpen(true);
      url.searchParams.delete("plugin_error");
      window.history.replaceState({}, "", url.toString());
    }
  }, [enabledPlugins, queryClient, setEnabledPlugins, setDriveChatEnabled]);

  const handleGoogleConnect = async (pluginId: string) => {
    setBusyId(pluginId);
    setErrorMsg(null);
    try {
      const { auth_url } = await startGoogleOAuth(pluginId, await getToken());
      window.location.href = auth_url;
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not start Google OAuth.");
      setBusyId(null);
    }
  };

  const handleTokenConnect = async (plugin: PluginInfo) => {
    if (!tokenInput.trim()) return;
    setBusyId(plugin.id);
    setErrorMsg(null);
    try {
      const updated = await connectPlugin(
        plugin.id,
        {
          token: tokenInput.trim(),
          auth_type: tokenInput.trim().startsWith("https://hooks.slack.com/") ? "webhook" : "token",
        },
        await getToken(),
      );
      await queryClient.invalidateQueries({ queryKey: ["plugins"] });
      if (updated.connected && !enabledPlugins.includes(plugin.id)) {
        togglePlugin(plugin.id);
      }
      setTokenInput("");
      setTokenPluginId(null);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to connect plugin.");
    } finally {
      setBusyId(null);
    }
  };

  const handleDisconnect = async (pluginId: string) => {
    setBusyId(pluginId);
    setErrorMsg(null);
    try {
      await disconnectPlugin(pluginId, await getToken());
      if (pluginId === "gdrive") {
        setDriveChatEnabled(null, false);
      } else if (enabledPlugins.includes(pluginId)) {
        togglePlugin(pluginId);
      }
      await queryClient.invalidateQueries({ queryKey: ["plugins"] });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to disconnect plugin.");
    } finally {
      setBusyId(null);
    }
  };

  const activeCount = enabledPlugins.filter((id) => id !== "gdrive").length + Number(driveActive);

  return (
    <>
      <button
        type="button"
        disabled={disabled}
        onClick={() => setOpen(true)}
        title="Connect & enable chat plugins (Gmail, Calendar, Sheets, Drive, Slack, Notion)"
        className={cn(
          "inline-flex items-center gap-1.5 rounded-[4px] border px-2 py-1 text-[12px] font-medium transition-colors",
          activeCount > 0
            ? "border-accent/50 bg-accent/12 text-accent hover:border-accent"
            : "border-border bg-panel-secondary text-fg-secondary hover:border-border-strong hover:text-fg",
          disabled && "cursor-not-allowed opacity-50",
        )}
      >
        <Plug className="h-3.5 w-3.5" strokeWidth={1.6} />
        <span>Plugins</span>
        {activeCount > 0 && (
          <span className="rounded-[3px] bg-accent px-1.5 py-0.2 text-[10.5px] font-semibold text-accent-fg">
            {activeCount}
          </span>
        )}
      </button>

      {open && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Chat plugins and connectors"
        >
          <div className="flex max-h-[85vh] w-full max-w-2xl flex-col rounded-[6px] border border-border-strong bg-panel shadow-overlay">
            {/* Header */}
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5">
              <div>
                <h3 className="text-[14px] font-semibold text-fg">Chat Plugins &amp; Connectors</h3>
                <p className="mt-0.5 text-[12px] text-muted-fg">
                  Connect external tools and toggle which sources MetricTrace can query in chat.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close plugins modal"
                className="flex h-7 w-7 items-center justify-center rounded-[4px] border border-border bg-panel-secondary text-muted-fg hover:text-fg"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Body */}
            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-5">
              {errorMsg && (
                <div className="rounded-[4px] border border-danger/40 bg-danger/10 px-3 py-2 text-[12px] text-danger">
                  {errorMsg}
                </div>
              )}

              {isLoading ? (
                <div className="flex items-center justify-center py-10 text-[13px] text-muted-fg">
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Loading plugins...
                </div>
              ) : requiresSignIn ? (
                <div className="rounded-[6px] border border-warning/40 bg-warning/10 px-4 py-3 text-[12px] text-fg-secondary" role="status">
                  <p className="font-medium text-fg">Sign in to manage connectors</p>
                  <p className="mt-1">
                    The connector service is available, but your session is not authenticated. Sign in again, then reopen this panel.
                  </p>
                </div>
              ) : isPluginLoadError ? (
                <div className="flex flex-col items-start gap-3 rounded-[6px] border border-warning/40 bg-warning/10 px-4 py-3 text-[12px] text-fg-secondary" role="alert">
                  <p className="font-medium text-fg">Connectors are unavailable</p>
                  <p>
                    The configured backend does not currently expose the connector API. Deploy the matching backend revision, then try again.
                  </p>
                  <button
                    type="button"
                    onClick={() => void refetchPlugins()}
                    className="rounded-[4px] border border-border bg-panel px-2.5 py-1 text-[12px] font-medium text-fg-secondary hover:border-border-strong hover:text-fg"
                  >
                    Retry
                  </button>
                </div>
              ) : plugins.length === 0 ? (
                <div className="rounded-[6px] border border-border bg-bg-nav px-4 py-6 text-center text-[12px] text-muted-fg" role="status">
                  No connectors are configured for this workspace.
                </div>
              ) : (
                <div className="divide-y divide-border rounded-[6px] border border-border bg-bg-nav">
                  {plugins.map((plugin) => {
                    const logo = CONNECTOR_LOGOS[plugin.id];
                    const isEnabled = plugin.id === "gdrive" ? driveActive : enabledPlugins.includes(plugin.id);
                    const isBusy = busyId === plugin.id;
                    const isTokenEditing = tokenPluginId === plugin.id;

                    return (
                      <div key={plugin.id} className="p-4 space-y-2.5">
                        <div className="flex items-start justify-between gap-3">
                          <div className="flex items-start gap-3 min-w-0">
                            <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-[4px] border border-border bg-panel">
                              <ConnectorLogo logo={logo} />
                            </div>
                            <div className="min-w-0">
                              <div className="flex items-center gap-2">
                                <span className="text-[13.5px] font-medium text-fg">{plugin.name}</span>
                                <span className="rounded-[3px] border border-border bg-panel px-1.5 py-0.5 text-[10px] text-muted-fg">
                                  {plugin.category}
                                </span>
                                {plugin.connected && (
                                  <span className="inline-flex items-center gap-1 rounded-[3px] bg-success/10 px-1.5 py-0.5 text-[10.5px] font-medium text-success">
                                    <Check className="h-2.5 w-2.5" />
                                    {plugin.account_label ?? "Connected"}
                                  </span>
                                )}
                              </div>
                              <p className="mt-0.5 text-[12px] text-fg-secondary">{plugin.description}</p>
                            </div>
                          </div>

                          {/* Actions */}
                          <div className="flex shrink-0 items-center gap-2">
                            {plugin.connected ? (
                              <>
                                <button
                                  type="button"
                                  disabled={plugin.id === "gdrive" && (!isLoaded || !userId)}
                                  aria-pressed={isEnabled}
                                  onClick={() => plugin.id === "gdrive" ? setDriveChatEnabled(userId ?? null, !driveActive) : togglePlugin(plugin.id)}
                                  className={cn(
                                    "rounded-[4px] border px-2.5 py-1 text-[12px] font-medium transition-colors",
                                    isEnabled
                                      ? "border-accent bg-accent text-accent-fg"
                                      : "border-border bg-panel text-fg-secondary hover:border-border-strong hover:text-fg",
                                  )}
                                >
                                  {isEnabled ? "Active in chat" : "Enable"}
                                </button>
                                <button
                                  type="button"
                                  disabled={isBusy}
                                  onClick={() => handleDisconnect(plugin.id)}
                                  title="Disconnect"
                                  className="flex h-7 w-7 items-center justify-center rounded-[4px] border border-border bg-panel text-muted-fg hover:border-danger/50 hover:text-danger"
                                >
                                  {isBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Unplug className="h-3.5 w-3.5" />}
                                </button>
                              </>
                            ) : plugin.auth_type === "oauth2" ? (
                              <button
                                type="button"
                                disabled={isBusy || !plugin.oauth_configured}
                                onClick={() => handleGoogleConnect(plugin.id)}
                                className={cn(
                                  "inline-flex items-center gap-1.5 rounded-[4px] border px-2.5 py-1 text-[12px] font-medium transition-colors",
                                  plugin.oauth_configured
                                    ? "border-accent/60 bg-accent/12 text-accent hover:bg-accent/20"
                                    : "cursor-not-allowed border-border bg-panel text-muted-fg opacity-60",
                                )}
                              >
                                {isBusy ? (
                                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                ) : (
                                  <ExternalLink className="h-3.5 w-3.5" />
                                )}
                                Connect Google
                              </button>
                            ) : (
                              <button
                                type="button"
                                onClick={() => {
                                  setTokenPluginId(isTokenEditing ? null : plugin.id);
                                  setTokenInput("");
                                  setErrorMsg(null);
                                }}
                                className="rounded-[4px] border border-border bg-panel px-2.5 py-1 text-[12px] font-medium text-fg-secondary hover:border-border-strong hover:text-fg"
                              >
                                {isTokenEditing ? "Cancel" : "Connect"}
                              </button>
                            )}
                          </div>
                        </div>

                        {!plugin.connected && plugin.auth_type === "oauth2" && !plugin.oauth_configured && (
                          <p className="pl-11 text-[11.5px] text-warning">
                            Google connection is not enabled for this MetricTrace instance. Ask a workspace administrator to configure Google OAuth; it cannot be enabled from this browser.
                          </p>
                        )}

                        {isTokenEditing && (
                          <div className="pl-11 flex items-center gap-2 pt-1">
                            <input
                              type="password"
                              value={tokenInput}
                              onChange={(e) => setTokenInput(e.target.value)}
                              placeholder={plugin.token_label}
                              className="flex-1 rounded-[4px] border border-border bg-panel px-2.5 py-1.5 text-[12px] text-fg placeholder:text-muted-fg focus:border-accent focus:outline-none"
                            />
                            <button
                              type="button"
                              disabled={isBusy || !tokenInput.trim()}
                              onClick={() => handleTokenConnect(plugin)}
                              className="inline-flex items-center gap-1.5 rounded-[4px] border border-accent bg-accent px-3 py-1.5 text-[12px] font-medium text-accent-fg disabled:opacity-50"
                            >
                              {isBusy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                              Save &amp; Verify
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Footer */}
            <div className="flex items-center justify-between border-t border-border px-5 py-3">
              <span className="text-[11.5px] text-muted-fg">
                Credentials are encrypted at rest using Fernet encryption.
              </span>
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="rounded-[4px] border border-border bg-panel-secondary px-3 py-1 text-[12px] font-medium text-fg hover:border-border-strong"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
