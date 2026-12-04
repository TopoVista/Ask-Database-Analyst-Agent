import { Plug } from "lucide-react";
import type { ConnectorLogoData } from "./connectorLogos";

export function ConnectorLogo({
  logo,
  className = "h-4 w-4",
}: {
  logo?: ConnectorLogoData;
  className?: string;
}) {
  if (!logo) return <Plug className={`${className} text-muted-fg`} strokeWidth={1.6} aria-hidden="true" />;

  return (
    <svg viewBox="0 0 24 24" className={className} fill={logo.color} aria-hidden="true" focusable="false">
      <path d={logo.path} />
    </svg>
  );
}
