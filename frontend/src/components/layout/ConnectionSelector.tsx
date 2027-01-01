"use client";

import { useEffect, useLayoutEffect, useRef } from "react";
import { LockKeyhole } from "lucide-react";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { useQuery } from "@tanstack/react-query";
import { WorkspaceReadError } from "@/lib/workspaceRead.mjs";
import { workspaceReadMessage } from "@/lib/workspaceReadMessage.mjs";
import { listConnections } from "@/lib/api";
import { ownerBoundRead, verifiedConnectionKey } from "@/lib/ownerBoundToken.mjs";
import { useChatStore } from "@/stores/chatStore";
import { useConnectionStore } from "@/stores/connectionStore";
import { cn } from "@/lib/utils";

export function ConnectionSelector() {
  const auth = useAuth();
  const ownerId = auth.isLoaded ? auth.userId ?? null : null;
  const authSessionId = auth.isLoaded ? auth.sessionId ?? null : null;
  return <OwnerConnectionSelector key={JSON.stringify([ownerId, authSessionId, auth.isLoaded])} ownerId={ownerId} authSessionId={authSessionId} isLoaded={auth.isLoaded} getToken={auth.getToken}/>;
}

function OwnerConnectionSelector({ ownerId, authSessionId, isLoaded, getToken }: { ownerId: string | null; authSessionId: string | null; isLoaded: boolean; getToken: () => Promise<string | null | undefined> }) {
  const mounted = useRef(false);
  useLayoutEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const { activeConnectionId, pinnedConnectionId, sessionOwnerId, setActiveConnection } = useChatStore();
  const { setConnections, setActiveConnection: setMirrorConnection } = useConnectionStore();

  const read = useQuery({
    queryKey: verifiedConnectionKey(ownerId, authSessionId),
    queryFn: ({signal}) => ownerBoundRead(ownerId, () => mounted.current && useChatStore.getState().sessionOwnerId === ownerId, getToken, listConnections, signal, authSessionId),
    enabled: Boolean(ownerId && sessionOwnerId === ownerId),
    retry: false,
  });

  const data = read.isSuccess && !read.isFetching ? read.data : undefined;

  useEffect(() => {
    if (!ownerId || sessionOwnerId !== ownerId || !data) return;
    setConnections(data);
    if (pinnedConnectionId) {
      if (!data.some((c) => c.id === pinnedConnectionId && c.is_active)) setActiveConnection(null);
      setMirrorConnection(useChatStore.getState().activeConnectionId);
      return; // Never auto-select another database for an existing chat.
    }
    const active = data.filter((c) => c.is_active);
    const stillExists = activeConnectionId ? active.some((c) => c.id === activeConnectionId) : false;
    if (!stillExists) {
      const selected = active[0]?.id ?? null;
      setActiveConnection(selected);
      setMirrorConnection(selected);
    } else setMirrorConnection(activeConnectionId);
  }, [data, ownerId, sessionOwnerId, activeConnectionId, pinnedConnectionId, setActiveConnection, setConnections, setMirrorConnection]);

  if (isLoaded && !ownerId) return <span className="text-xs text-muted-fg">Private workspace</span>;
  if (!ownerId || sessionOwnerId !== ownerId) return <span className="text-xs text-muted-fg">Checking session.</span>;
  if (read.isError && !read.isFetching) return <button className="text-xs text-muted-fg underline underline-offset-2" title={workspaceReadMessage(read.error,"Sources")} aria-label={workspaceReadMessage(read.error,"Sources") + " Retry sources"} onClick={()=>void read.refetch()}>{read.error instanceof WorkspaceReadError&&read.error.status===401?"Session rejected":read.error instanceof WorkspaceReadError&&read.error.status===403?"Source access denied":"Sources unknown"} - Retry</button>;
  if (!data) return <span role="status" className="text-xs text-muted-fg">Connecting to sources.</span>;

  if (pinnedConnectionId) {
    const pinned = data.find((c) => c.id === pinnedConnectionId);
    const available = Boolean(pinned?.is_active && activeConnectionId === pinnedConnectionId);
    return (
      <div className="flex min-w-0 max-w-[8rem] items-center gap-1 rounded-md border border-border px-2 py-2 text-xs sm:max-w-[15rem]" title="Database is fixed for a resumed chat. Start a new investigation to change it.">
        <LockKeyhole className="h-3.5 w-3.5 shrink-0 text-muted-fg" aria-hidden="true" />
        <span className="truncate" aria-label={available ? "Pinned database" : "Pinned database unavailable"}>{available ? pinned?.name : "Source unavailable"}</span>
      </div>
    );
  }

  const connections = data.filter((c) => c.is_active);
  if (!connections.length) return <span className="text-xs text-muted-fg">No active database</span>;

  return (
    <select
      aria-label="Active database connection"
      value={activeConnectionId ?? ""}
      onChange={(event) => {
        const selected = event.target.value;
        if (!connections.some((c) => c.id === selected)) return;
        setActiveConnection(selected);
        setMirrorConnection(useChatStore.getState().activeConnectionId);
      }}
      className={cn(
        "h-9 min-w-0 w-[7rem] sm:w-[13rem] rounded-[6px] border border-border bg-panel px-3 text-sm text-fg outline-none focus:border-accent/60 focus:ring-1 focus:ring-accent/30 transition"
      )}
    >
      {connections.map((connection) => <option key={connection.id} value={connection.id}>{connection.name}</option>)}
    </select>
  );
}
