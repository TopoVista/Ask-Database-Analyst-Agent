"use client";

import { TrendingUp } from "lucide-react";

export function InsightCard({ title, summary }: { title: string; summary: string }) {
  return (
    <div className="rounded-[6px] border border-border bg-panel">
      <div className="border-b border-border px-5 py-3.5">
        <div className="flex items-center gap-2">
          <TrendingUp className="h-3.5 w-3.5 text-accent" strokeWidth={1.6} />
          <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-fg">
            Reasoning pipeline output
          </p>
        </div>
      </div>
      <div className="p-5">
        <h3 className="mb-2 text-[14px] font-semibold text-fg">{title}</h3>
        <p className="text-[13px] leading-6 text-fg-secondary">{summary}</p>
      </div>
    </div>
  );
}
