"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Menu, User, X } from "lucide-react";
import { UserButton } from "@clerk/nextjs";
import { ConnectionSelector } from "./ConnectionSelector";
import { NAV_GROUPS } from "./Sidebar";
import { cn } from "@/lib/utils";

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
  "/dashboard": { label: "Chat", section: "Workspace" },
  "/investigations": { label: "Investigation runs", section: "History" },
  "/history": { label: "Query history", section: "History" },
  "/connections": { label: "Connections", section: "Data" },
  "/sources": { label: "Data sources", section: "Data" },
  "/schema": { label: "Schema", section: "Data" },
  "/datasets": { label: "Datasets", section: "Data" },
  "/replay": { label: "Replay Lab", section: "Reliability" },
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
  const [mobileOpen, setMobileOpen] = useState(false);

  const meta =
    PAGE_META[pathname] ??
    (pathname.startsWith("/investigations/")
      ? { label: "Investigation detail", section: "History" }
      : { label: "MetricTrace", section: "Workspace" });

  return (
    <>
      <header className="no-print z-20 shrink-0 border-b border-border bg-bg-nav px-4 py-2.5 md:px-6">
        <div className="flex items-center justify-between gap-3">
          {/* Left: mobile menu toggle + breadcrumb + title */}
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[4px] border border-border bg-panel text-fg-secondary transition hover:border-border-strong hover:text-fg lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex min-w-0 items-baseline gap-2">
              <span className="hidden text-[12px] text-muted-fg sm:inline">{meta.section}</span>
              <span className="hidden text-[12px] text-border-strong sm:inline">/</span>
              <h2 className="truncate text-[15px] font-semibold leading-tight text-fg">
                {meta.label}
              </h2>
            </div>
          </div>

          {/* Right: connection context + user menu */}
          <div className="flex shrink-0 items-center gap-2.5">
            <ConnectionSelector />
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
          <div className="relative z-10 flex h-full w-64 max-w-[85vw] flex-col border-r border-border bg-bg-nav shadow-overlay">
            <div className="flex items-center justify-between border-b border-border px-4 py-3.5">
              <div className="flex items-center gap-2.5">
                <span className="inline-block h-2.5 w-2.5 rounded-[2px] bg-accent" />
                <p className="text-[14px] font-semibold text-fg">MetricTrace</p>
              </div>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="flex h-7 w-7 items-center justify-center rounded-[4px] border border-border bg-panel text-muted-fg hover:text-fg"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <nav className="min-h-0 flex-1 space-y-4 overflow-y-auto p-3">
              {NAV_GROUPS.map((group) => (
                <div key={group.id}>
                  <p className="mb-1 px-2 text-[11px] font-medium text-muted-fg">
                    {group.label}
                  </p>
                  <div className="space-y-0.5">
                    {group.items.map(({ href, label, icon: Icon }) => {
                      const active = pathname === href;
                      return (
                        <Link
                          key={href}
                          href={href}
                          aria-current={active ? "page" : undefined}
                          onClick={() => setMobileOpen(false)}
                          className={cn(
                            "flex items-center gap-2.5 rounded-[4px] px-2.5 py-1.5 text-[13px] transition-colors",
                            active
                              ? "border-l-2 border-accent bg-panel-secondary font-medium text-fg"
                              : "text-fg-secondary hover:bg-panel hover:text-fg",
                          )}
                        >
                          <Icon className="h-3.5 w-3.5 shrink-0 text-muted-fg" strokeWidth={1.6} />
                          <span>{label}</span>
                        </Link>
                      );
                    })}
                  </div>
                </div>
              ))}
            </nav>
          </div>
        </div>
      )}
    </>
  );
}
