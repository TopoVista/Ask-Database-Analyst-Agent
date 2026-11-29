"use client";

import { Badge } from "@/components/ui/badge";

export function AnomalyBadge({ severity }: { severity: string }) {
  const variant =
    severity === "high"   ? "danger"  :
    severity === "medium" ? "accent"  :
    "green";
  return <Badge variant={variant} dot>{severity}</Badge>;
}

