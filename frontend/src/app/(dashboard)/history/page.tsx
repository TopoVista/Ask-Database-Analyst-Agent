"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowRight, Clock3, Database, FolderPlus, History, Plus } from "lucide-react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useOptionalAuth as useAuth } from "@/hooks/useOptionalAuth";
import { createChatProject, createProjectSession, listChatProjects, listConnections, listSessions, resumeQuerySession } from "@/lib/api";
import { ownedHistory, resumeScopeMatches } from "@/lib/sessionResume";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { formatDate } from "@/lib/utils";
import { useChatStore } from "@/stores/chatStore";

export default function HistoryPage() {
  const { getToken, isLoaded, userId } = useAuth();
  if (!isLoaded) return <p className="p-6 text-sm text-muted-fg">Loading your saved chats…</p>;
  if (!userId) return <p className="p-6 text-sm text-muted-fg">Sign in to view your saved chats.</p>;
  return <HistoryWorkspace key={userId} ownerId={userId} getToken={() => getToken()} />;
}

function HistoryWorkspace({ ownerId, getToken }: { ownerId: string; getToken: () => Promise<string | null> }) {
  const router = useRouter();
  const mounted = useRef(false);
  const pendingProject = useRef<{ key: string; id: string } | null>(null);
  const pendingChat = useRef<{ projectId: string; id: string } | null>(null);
  const [projectId, setProjectId] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [connectionId, setConnectionId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    mounted.current = true;
    useChatStore.getState().syncOwner(ownerId);
    return () => { mounted.current = false; };
  }, [ownerId]);
  const stillOwned = () => mounted.current && useChatStore.getState().sessionOwnerId === ownerId;

  const projects = useQuery({
    queryKey: ["chat-projects", ownerId],
    queryFn: async () => listChatProjects(await getToken()),
    retry: false,
  });
  const connections = useQuery({
    queryKey: ["connections", ownerId],
    queryFn: async () => listConnections(await getToken()),
    retry: false,
  });
  const sessions = useQuery({
    queryKey: ["sessions", ownerId, projectId ?? "all"],
    queryFn: async () => listSessions(await getToken(), projectId),
    retry: false,
  });
  const currentProject = projects.data?.find((p) => p.id === projectId);
  const currentSession = sessions.data?.find((s) => s.id === selected);
  const details = useInfiniteQuery({
    queryKey: ["session-resume", ownerId, selected],
    queryFn: async ({ pageParam }) => resumeQuerySession(selected!, pageParam, await getToken()),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.has_more ? page.next_before ?? undefined : undefined,
    enabled: Boolean(currentSession),
    retry: false,
  });

  useEffect(() => {
    if (!selected && sessions.data?.length) setSelected(sessions.data[0].id);
  }, [sessions.data, selected]);

  const latestPage = details.data?.pages[0];
  const pagesValid = currentSession && details.data?.pages.every((page) => resumeScopeMatches(currentSession, page.session));
  const history = pagesValid && currentSession
    ? ownedHistory(currentSession, [...details.data!.pages].reverse().flatMap((page) => page.history))
    : [];
  const connectionLabel = (id: string) => connections.data?.find((c) => c.id === id)?.name ?? "Source unavailable";
  const activeSources = connections.data?.filter((c) => c.is_active) ?? [];

  const chooseProject = (id: string | null) => {
    setProjectId(id); setSelected(null); setError("");
  };

  const addProject = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy || !name.trim() || !activeSources.some((c) => c.id === connectionId)) return;
    const key = JSON.stringify([name.trim(), connectionId]);
    if (!globalThis.crypto?.randomUUID) { setError("A secure browser is required to create a project."); return; }
    if (pendingProject.current?.key !== key) pendingProject.current = { key, id: crypto.randomUUID() };
    setBusy(true); setError("");
    try {
      const project = await createChatProject({ id: pendingProject.current.id, name: name.trim(), connection_id: connectionId }, await getToken());
      if (!stillOwned() || project.connection_id !== connectionId) return;
      pendingProject.current = null;
      setName(""); setConnectionId(""); setShowCreate(false);
      await projects.refetch();
      if (stillOwned()) chooseProject(project.id);
    } catch {
      if (stillOwned()) setError("Project could not be saved. Retry with the same fields.");
    } finally {
      if (stillOwned()) setBusy(false);
    }
  };

  const openNewChat = async () => {
    if (!currentProject || busy) return;
    const project = currentProject;
    if (!globalThis.crypto?.randomUUID) { setError("A secure browser is required to create a chat."); return; }
    if (pendingChat.current?.projectId !== project.id) pendingChat.current = { projectId: project.id, id: crypto.randomUUID() };
    setBusy(true); setError("");
    try {
      const token = await getToken();
      const session = await createProjectSession(project.id, { id: pendingChat.current.id, title: "New chat" }, token);
      if (!stillOwned() || session.project_id !== project.id || session.connection_id !== project.connection_id) return;
      const page = await resumeQuerySession(session.id, null, token);
      if (!stillOwned() || !resumeScopeMatches(session, page.session) || !page.can_continue) {
        if (stillOwned()) setError("The session exists, but its source is unavailable.");
        return;
      }
      pendingChat.current = null;
      if (useChatStore.getState().resumeSession(ownerId, session, page.history, true)) router.push("/dashboard");
    } catch {
      if (stillOwned()) setError("Unable to create or open the chat. You can retry.");
    } finally {
      if (stillOwned()) { setBusy(false); void sessions.refetch(); }
    }
  };

  const resume = () => {
    if (!stillOwned() || !currentSession || !latestPage || !pagesValid || !latestPage.can_continue) return;
    if (useChatStore.getState().resumeSession(ownerId, latestPage.session, history, true)) router.push("/dashboard");
  };

  return (
    <div className="mx-auto max-w-[1400px] space-y-6 px-4 py-6 md:px-6 lg:px-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-3xl">
          <p className="text-xs font-medium uppercase tracking-wider text-muted-fg">Private workspace · Saved database chats</p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight text-fg">Projects & history</h1>
          <p className="mt-2 text-sm leading-6 text-fg-secondary">Group saved conversations by one connected database, revisit previous questions, and continue without changing their source. Connector and document-only chats are not yet saved here.</p>
        </div>
        <Button type="button" onClick={() => setShowCreate((v) => !v)} disabled={busy} aria-expanded={showCreate}><FolderPlus className="mr-2 h-4 w-4" /> New project</Button>
      </div>

      {showCreate && <Card><CardHeader><CardTitle>Create private project</CardTitle><CardDescription>Choose one active database. This binding stays fixed for the project&apos;s chats.</CardDescription></CardHeader>
        <CardContent><form onSubmit={addProject} className="grid gap-3 md:grid-cols-[1fr,1fr,auto] md:items-end">
          <label className="grid gap-1.5 text-sm text-fg-secondary">Project name
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} required disabled={busy} placeholder="e.g. Revenue review" className="h-10 rounded-md border border-border bg-panel px-3 text-fg" />
          </label>
          <div className="grid gap-1.5 text-sm text-fg-secondary">
            <label htmlFor="project-database">Database</label>
            <select id="project-database" value={connectionId} onChange={(e) => setConnectionId(e.target.value)} required disabled={busy} className="h-10 min-w-0 rounded-md border border-border bg-panel px-3 text-fg">
              <option value="">Select an active database</option>{activeSources.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </div>
          <Button type="submit" disabled={busy || !name.trim() || !connectionId}>Save project</Button>
          {!activeSources.length && <p className="text-xs text-muted-fg md:col-span-3">Add an active database connection first.</p>}
        </form></CardContent></Card>}
      {error && <p role="alert" className="rounded-md border border-border p-3 text-sm text-red-400">{error}</p>}

      <div className="grid min-w-0 gap-5 xl:grid-cols-[minmax(230px,0.7fr),minmax(270px,0.9fr),minmax(0,1.7fr)]">
        <Card>
          <CardHeader><CardTitle>Projects</CardTitle><CardDescription>Private, single database</CardDescription></CardHeader>
          <CardContent className="space-y-2">
            <button disabled={busy} type="button" onClick={() => chooseProject(null)} aria-pressed={projectId === null} className={navClass(projectId === null)}><History className="h-4 w-4 shrink-0" /><span>All saved chats</span></button>
            {projects.isLoading && <p className="text-sm text-muted-fg">Loading…</p>}
            {projects.error && <p className="text-sm text-red-400">Unable to load projects.</p>}
            {projects.data?.map((project) => <button disabled={busy} type="button" key={project.id} onClick={() => chooseProject(project.id)} aria-pressed={projectId === project.id} className={navClass(projectId === project.id)}>
              <Database className="h-4 w-4 shrink-0" /><span className="min-w-0"><span className="block truncate font-medium">{project.name}</span><span className="block truncate text-xs text-muted-fg">{connectionLabel(project.connection_id)}</span></span>
            </button>)}
            {!projects.isLoading && !projects.data?.length && !projects.error && <p className="px-2 py-3 text-sm text-muted-fg">No projects yet.</p>}
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle>{currentProject?.name ?? "Saved chats"}</CardTitle><CardDescription>{currentProject ? connectionLabel(currentProject.connection_id) : "Across all your collections"}</CardDescription></CardHeader>
          <CardContent className="space-y-2">
            {currentProject && <Button variant="secondary" className="w-full" disabled={busy} onClick={openNewChat}><Plus className="mr-2 h-4 w-4" /> New chat in project</Button>}
            {sessions.isLoading && <p className="text-sm text-muted-fg">Loading chats…</p>}
            {sessions.error && <p className="text-sm text-red-400">Unable to load saved chats.</p>}
            {sessions.data?.map((session) => <button disabled={busy} key={session.id} type="button" onClick={() => setSelected(session.id)} aria-pressed={selected === session.id} className={navClass(selected === session.id)}>
              <Clock3 className="h-4 w-4 shrink-0" /><span className="min-w-0 flex-1"><span className="block truncate font-medium">{session.title ?? "Untitled chat"}</span><span className="block truncate text-xs text-muted-fg">{session.query_count ?? 0} queries · {formatDate(session.created_at)}</span></span>
            </button>)}
            {!sessions.isLoading && !sessions.data?.length && !sessions.error && <p className="px-2 py-4 text-sm text-muted-fg">No saved chats in this view.</p>}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0"><CardTitle>{currentSession?.title ?? "Saved transcript"}</CardTitle><CardDescription>{currentSession ? connectionLabel(currentSession.connection_id) : "Select a chat to review its saved questions."}</CardDescription></div>
              <Button onClick={resume} disabled={busy || !pagesValid || !latestPage?.can_continue}>Continue chat <ArrowRight className="ml-2 h-4 w-4" /></Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            {currentSession && details.isLoading && <p className="text-sm text-muted-fg">Loading saved transcript…</p>}
            {details.error && <p className="text-sm text-red-400">Unable to load transcript.</p>}
            {latestPage && !pagesValid && <p role="alert" className="text-sm text-red-400">Saved chat source could not be verified.</p>}
            {pagesValid && latestPage && !latestPage.can_continue && <p className="text-sm text-muted-fg">This database is unavailable. You can still read your saved transcript.</p>}
            {details.hasNextPage && pagesValid && <Button variant="secondary" size="sm" disabled={details.isFetchingNextPage} onClick={() => void details.fetchNextPage()}>{details.isFetchingNextPage ? "Loading…" : "Load older messages"}</Button>}
            {history.map((row) => <article key={row.id} className="min-w-0 border-b border-border pb-5 last:border-none">
              <p className="text-xs text-muted-fg">{formatDate(row.created_at)}</p>
              <p className="mt-2 break-words text-sm font-medium text-fg">{row.user_question}</p>
              <p className="mt-3 whitespace-pre-wrap break-words text-sm leading-7 text-fg-secondary">{row.error ? "This saved query failed." : row.final_insight ?? "No completed response was saved."}</p>
            </article>)}
            {latestPage && pagesValid && !history.length && <p className="text-sm text-muted-fg">This chat has no saved turns yet.</p>}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function navClass(active: boolean) {
  return "flex w-full min-w-0 items-center gap-3 rounded-md border px-3 py-3 text-left text-sm transition hover:bg-panel-secondary " + (active ? "border-accent/50 bg-panel-secondary text-fg" : "border-transparent text-fg-secondary");
}
