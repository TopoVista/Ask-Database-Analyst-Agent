"use client";

import { useState, useEffect, useRef } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Menu, User, X } from "lucide-react";
import { UserButton } from "@clerk/nextjs";
import { ConnectionSelector } from "./ConnectionSelector";
import { NAV_GROUPS, isNavActive } from "./Sidebar";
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

const PAGE_META = Object.fromEntries(NAV_GROUPS.flatMap((group) =>
  group.items.map((item) => [item.href, { label: item.label, section: group.label }])
)) as Record<string, { label: string; section: string }>;

export function Header() {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!mobileOpen) return;
    const menuButton = menuButtonRef.current;
    const drawer = drawerRef.current;
    const desktop = window.matchMedia("(min-width: 1024px)");
    const onViewport = (event: MediaQueryListEvent) => {
      if (event.matches) setMobileOpen(false);
    };
    if (desktop.matches) { setMobileOpen(false); return; }
    closeButtonRef.current?.focus();
    desktop.addEventListener("change", onViewport);
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setMobileOpen(false);
      }
      if (event.key === "Tab") {
        const visible = Array.from(drawer?.querySelectorAll<HTMLElement>("a[href], button, summary") ?? [])
          .filter((el) => el.getClientRects().length > 0);
        const first = visible[0], last = visible[visible.length - 1];
        if (!drawer?.contains(document.activeElement) && first && last) {
          event.preventDefault(); (event.shiftKey ? last : first).focus();
        } else if (event.shiftKey && document.activeElement === first && last) {
          event.preventDefault(); last.focus();
        } else if (!event.shiftKey && document.activeElement === last && first) {
          event.preventDefault(); first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      desktop.removeEventListener("change", onViewport);
      if (menuButton?.getClientRects().length) menuButton.focus();
      else if (desktop.matches) {
        const nav = document.querySelector('nav[aria-label="Primary navigation"]');
        const target = nav?.querySelector<HTMLElement>('a[aria-current="page"]') ?? nav?.querySelector<HTMLElement>('a[href]');
        if (target?.getClientRects().length) target.focus();
      }
    };
  }, [mobileOpen]);

  const meta =
    PAGE_META[pathname] ??
    (pathname.startsWith("/investigations/")
      ? { label: "Investigation detail", section: "Advanced · investigations" }
      : { label: "MetricTrace", section: "Workspace" });

  return (
    <>
      <header className="no-print z-20 shrink-0 border-b border-border bg-bg-nav px-4 py-2.5 md:px-6">
        <div className="flex items-center justify-between gap-3">
          {/* Left: mobile menu toggle + breadcrumb + title */}
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              ref={menuButtonRef}
              aria-expanded={mobileOpen}
              aria-controls={mobileOpen ? "mobile-navigation-dialog" : undefined}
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
          id="mobile-navigation-dialog"
          role="dialog"
          aria-modal="true"
          aria-label="Navigation menu"
        >
          <div
            className="fixed inset-0 bg-black/70"
            onClick={() => setMobileOpen(false)}
          />
          <div ref={drawerRef} className="relative z-10 flex h-full w-64 max-w-[85vw] flex-col border-r border-border bg-bg-nav shadow-overlay">
            <div className="flex items-center justify-between border-b border-border px-4 py-3.5">
              <div className="flex items-center gap-2.5">
                <span className="inline-block h-2.5 w-2.5 rounded-[2px] bg-accent" />
                <p className="text-[14px] font-semibold text-fg">MetricTrace</p>
              </div>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                ref={closeButtonRef}
                aria-label="Close navigation menu"
                className="flex h-7 w-7 items-center justify-center rounded-[4px] border border-border bg-panel text-muted-fg hover:text-fg"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <nav aria-label="Mobile navigation" className="min-h-0 flex-1 space-y-4 overflow-y-auto p-3">
              {NAV_GROUPS.map((group) => (
                <div key={group.id}>
                  {group.id !== "workflow" ? (
                    <details open={group.items.some((item) => isNavActive(pathname, item.href)) || undefined}>
                      <summary className="cursor-pointer px-2 py-2 text-sm font-medium text-muted-fg">{group.label}</summary>
                      <div className="space-y-0.5">
                        {group.items.map(({ href, label, icon: Icon }) => (
                          <Link key={href} href={href} onClick={() => setMobileOpen(false)}
                            aria-current={isNavActive(pathname, href) ? "page" : undefined}
                            className={cn("flex min-h-11 items-center gap-2.5 rounded px-2.5 py-1.5 text-sm",
                              isNavActive(pathname, href) ? "border-l-2 border-accent bg-panel-secondary font-medium text-fg" : "text-fg-secondary hover:bg-panel hover:text-fg")}>
                            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />{label}
                          </Link>
                        ))}
                      </div>
                    </details>
                  ) : <div className="space-y-0.5">
                    {group.items.map(({ href, label, icon: Icon }) => {
                      const active = isNavActive(pathname, href);
                      return (
                        <Link
                          key={href}
                          href={href}
                          aria-current={active ? "page" : undefined}
                          onClick={() => setMobileOpen(false)}
                          className={cn(
                            "flex min-h-11 items-center gap-2.5 rounded-[4px] px-2.5 py-1.5 text-[13px] transition-colors",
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
                  </div>}
                </div>
              ))}
            </nav>
          </div>
        </div>
      )}
    </>
  );
}
