"use client";

import { ExternalLink, PlugZap } from "lucide-react";
import type { PluginRecommendation } from "@/hooks/useStreamingQuery";
import { ConnectorLogo } from "./ConnectorLogo";
import { CONNECTOR_LOGOS } from "./connectorLogos";

interface PluginRecommendationPanelProps {
  recommendations: PluginRecommendation[];
  onOpenPlugins: () => void;
}

export function PluginRecommendationPanel({
  recommendations,
  onOpenPlugins,
}: PluginRecommendationPanelProps) {
  if (!recommendations.length) return null;

  return (
    <section aria-labelledby="plugin-recommendations-title" className="rounded-[6px] border border-border bg-panel">
      <div className="flex items-start gap-3 border-b border-border px-4 py-3">
        <PlugZap className="mt-0.5 h-4 w-4 shrink-0 text-info" aria-hidden="true" />
        <div>
          <h2 id="plugin-recommendations-title" className="text-sm font-semibold text-fg">Optional evidence sources</h2>
          <p className="mt-0.5 text-xs leading-5 text-muted-fg">
            These connectors may corroborate this investigation. Nothing is connected, enabled, or queried until you choose it.
          </p>
        </div>
      </div>
      <ul className="divide-y divide-border" role="list">
        {recommendations.map((recommendation) => (
          <li key={recommendation.plugin_id} className="flex flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex min-w-0 items-start gap-3">
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-[5px] border border-border bg-panel-secondary">
                <ConnectorLogo logo={CONNECTOR_LOGOS[recommendation.plugin_id]} />
              </span>
              <div className="min-w-0">
                <p className="text-sm font-medium text-fg">{recommendation.title}</p>
                <p className="mt-0.5 text-xs leading-5 text-fg-secondary">{recommendation.reason}</p>
                <p className="mt-1 text-[11px] text-muted-fg">
                  {recommendation.status === "available_to_enable" ? "Connected, but currently off for chat" : "Connection required before chat can use this source"}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={onOpenPlugins}
              className="inline-flex shrink-0 self-start rounded-[4px] border border-border bg-panel-secondary px-2.5 py-1.5 text-xs font-medium text-fg transition-colors hover:border-border-strong hover:bg-panel sm:self-auto"
            >
              {recommendation.status === "available_to_enable" ? "Enable source" : "Connect source"}
              <ExternalLink className="ml-1.5 h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
