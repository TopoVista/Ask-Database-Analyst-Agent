"use client";

import { useEffect } from "react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { useQuery } from "@tanstack/react-query";
import { listConnections } from "@/lib/api";
import { useChatStore } from "@/stores/chatStore";
import { useConnectionStore } from "@/stores/connectionStore";
import { cn } from "@/lib/utils";

export function ConnectionSelector() {
  const { getToken, isLoaded, userId } = useAuth();
  const { activeConnectionId, setActiveConnection } = useChatStore();
  const { connections, setConnections, setActiveConnection: setMirrorConnection } = useConnectionStore();

  const { data } = useQuery({
    queryKey: ["connections"],
    queryFn: async () => listConnections(await getToken()),
    enabled: isLoaded && Boolean(userId),
    retry: false,
  });

  useEffect(() => {
    if (data) {
      setConnections(data);
      const stillExists = activeConnectionId ? data.some((connection) => connection.id === activeConnectionId) : false;
      if ((!activeConnectionId || !stillExists) && data[0]) {
        setActiveConnection(data[0].id);
        setMirrorConnection(data[0].id);
      } else if (!data.length) {
        setActiveConnection(null);
        setMirrorConnection(null);
      }
    }
  }, [data, activeConnectionId, setActiveConnection, setConnections, setMirrorConnection]);

  if (!connections.length) {
    return (
      <div className="rounded-[6px] border border-border bg-panel px-3.5 py-2 text-xs text-muted-fg">
        No connections
      </div>
    );
  }

  return (
    <select
      aria-label="Active connection"
      value={activeConnectionId ?? ""}
      onChange={(event) => {
        setActiveConnection(event.target.value);
        setMirrorConnection(event.target.value);
      }}
      className={cn(
        "h-9 w-28 min-w-0 sm:w-52 rounded-[6px] border border-border bg-panel px-3 text-sm text-fg outline-none focus:border-accent/60 focus:ring-1 focus:ring-accent/30 transition"
      )}
    >
      {connections.map((connection) => (
        <option key={connection.id} value={connection.id}>
          {connection.name}
        </option>
      ))}
    </select>
  );
}
