"use client";

import { useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { Menu, User, X } from "lucide-react";
import { UserButton } from "@clerk/nextjs";
import { useQueryClient } from "@tanstack/react-query";
import { ConnectionSelector } from "./ConnectionSelector";
import { useOptionalAuth } from "@/hooks/useOptionalAuth";
import { useChatStore } from "@/stores/chatStore";
import { useConnectionStore } from "@/stores/connectionStore";
import { WorkspaceBrand, WorkspaceNavigation } from "./Sidebar";

const hasClerk =
  typeof process !== "undefined" && !!process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY;

function UserAvatar() {
  if (!hasClerk) {
    return (
      <div className="flex h-7 w-7 items-center justify-center rounded-[4px] border border-border bg-panel-secondary">
        <User className="h-3.5 w-3.5 text-muted-fg" />
      </div>
    );
  }
  return <UserButton afterSignOutUrl="/" />;
}

const PAGE_META: Record<string, { label: string; section: string }> = {
  "/ask": { label: "Ask", section: "Workspace" },
  "/planner": { label: "Order planner", section: "Operations" },
  "/dashboard": { label: "SQL and document analyst", section: "Expert tools" },
  "/system-health": { label: "System Health", section: "Tools" },
  "/observations": { label: "Daily metric workspace", section: "Metric assurance" },
  "/investigations": { label: "Investigations", section: "Investigate" },
  "/history": { label: "Projects & history", section: "Investigate" },
  "/connections": { label: "Connections", section: "Data" },
  "/sources": { label: "Data sources", section: "Data" },
  "/schema": { label: "Schema", section: "Data" },
  "/datasets": { label: "Datasets", section: "Data" },
  "/replay": { label: "Replay Lab", section: "Metric assurance" },
  "/dataset-diff": { label: "Dataset diff", section: "Reliability" },
  "/sql-regression": { label: "SQL regression", section: "Reliability" },
  "/join-audit": { label: "Join audit", section: "Reliability" },
  "/contracts": { label: "Metric contracts", section: "Reliability" },
  "/shadow-runs": { label: "Shadow runs", section: "Reliability" },
  "/decision-receipts": { label: "Decision receipts", section: "Advanced tools" },
  "/incidents": { label: "Incidents", section: "Monitoring" },
  "/lineage": { label: "Lineage", section: "Monitoring" },
  "/simulation": { label: "Simulation", section: "Advanced tools" },
  "/specialists": { label: "Specialists", section: "Advanced tools" },
  "/evaluation": { label: "Evaluation", section: "Advanced tools" },
};

export function Header() {
  const pathname = usePathname();
  const { isLoaded, userId } = useOptionalAuth();
  const ownerId = isLoaded ? userId ?? null : null;
  const queryClient = useQueryClient();
  const previousOwner = useRef<string | null>(null);
  useEffect(() => {
    const old = previousOwner.current;
    previousOwner.current = ownerId;
    if (old && old !== ownerId) {
      for (const prefix of ["chat-projects", "sessions", "session-resume", "connections"]) {
        queryClient.removeQueries({ queryKey: [prefix, old] });
      }
    }
    if (old !== ownerId || useChatStore.getState().sessionOwnerId !== ownerId) {
      useConnectionStore.getState().setConnections([]);
      useConnectionStore.getState().setActiveConnection(null);
      useChatStore.getState().syncOwner(ownerId);
    }
  }, [ownerId, queryClient]);
  const [mobileOpen, setMobileOpen] = useState(false);
  const menuRef = useRef<HTMLButtonElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!mobileOpen) return;
    const trigger = menuRef.current;
    closeRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.preventDefault(); setMobileOpen(false); return; }
      if (event.key !== "Tab") return;
      const controls = Array.from(drawerRef.current?.querySelectorAll<HTMLElement>("button:not([disabled]), a[href], summary") ?? [])
        .filter((element) => element.getClientRects().length > 0);
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    };
    const wide = window.matchMedia("(min-width: 1024px)");
    const onResize = () => { if (wide.matches) setMobileOpen(false); };
    wide.addEventListener("change", onResize);
    window.addEventListener("keydown", onKey);
    return () => { wide.removeEventListener("change", onResize); window.removeEventListener("keydown", onKey); if (!wide.matches) trigger?.focus(); };
  }, [mobileOpen]);

  const meta =
    PAGE_META[pathname] ??
    (pathname.startsWith("/investigations/")
      ? { label: "Investigation detail", section: "Investigate" }
      : { label: "MetricTrace", section: "Workspace" });

  return (
    <>
      <header className="mt-header no-print z-20 shrink-0 px-4 py-2.5 md:px-6">
        <div className="flex items-center justify-between gap-3">
          {/* Left: mobile menu toggle + breadcrumb + title */}
          <div className="flex min-w-0 items-center gap-2 sm:gap-3">
            <button
              type="button"
              ref={menuRef}
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              aria-expanded={mobileOpen}
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[4px] border border-border bg-panel text-fg-secondary transition hover:border-border-strong hover:text-fg lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex min-w-0 items-baseline gap-2">
              <span className="mt-scope hidden sm:inline">{meta.section}</span>
              <span className="hidden text-[12px] text-border-strong sm:inline">/</span>
              <h2 className="truncate text-[15px] font-semibold leading-tight text-fg">
                {pathname === "/dashboard" ? <><span className="sm:hidden">Chat</span><span className="hidden sm:inline">{meta.label}</span></> : meta.label}
              </h2>
            </div>
          </div>

          {/* Right: connection context + user menu */}
          <div className="flex min-w-0 shrink items-center gap-2">
            {pathname !== "/planner" && pathname !== "/ask" && <ConnectionSelector />}
            <div className="flex h-8 w-8 items-center justify-center rounded-[4px] border border-border bg-panel">
              <UserAvatar />
            </div>
          </div>
        </div>
      </header>

      {/* Mobile / tablet navigation drawer */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-50 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Navigation menu"
        >
          <div
            className="fixed inset-0 bg-black/70"
            onClick={() => setMobileOpen(false)}
          />
          <div ref={drawerRef} className="relative z-10 flex h-full w-72 max-w-[85vw] flex-col border-r border-border bg-bg-nav shadow-overlay">
            <div className="flex items-center justify-between border-b border-border px-4 py-3.5">
              <WorkspaceBrand />
              <button
                type="button"
                ref={closeRef}
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="flex h-7 w-7 items-center justify-center rounded-[4px] border border-border bg-panel text-muted-fg hover:text-fg"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <WorkspaceNavigation onNavigate={() => setMobileOpen(false)} />
          </div>
        </div>
      )}
    </>
  );
}
