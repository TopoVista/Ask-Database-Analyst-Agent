import { cn } from "@/lib/utils";

export function Card({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-[6px] border border-border bg-panel",
        className,
      )}
      {...props}
    />
  );
}

export function CardHeader({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("px-5 py-4", className)} {...props} />;
}

export function CardTitle({ className, ...props }: React.HTMLAttributes<HTMLHeadingElement>) {
  return <h3 className={cn("text-[15px] font-semibold leading-snug text-fg", className)} {...props} />;
}

export function CardDescription({ className, ...props }: React.HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn("mt-1 text-[13px] leading-5 text-fg-secondary", className)} {...props} />;
}

export function CardContent({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("p-5", className)} {...props} />;
}

/** Primary emphasis surface — thin accent border, flat background */
export function GlowCard({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-[6px] border border-accent/40 bg-panel",
        className,
      )}
      {...props}
    />
  );
}

/** Analytical data panel — flat secondary surface */
export function DataCard({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-[6px] border border-border bg-panel-secondary",
        className,
      )}
      {...props}
    />
  );
}

/** Restrained tabular metric block */
export function MetricCard({
  label,
  value,
  change,
  changeLabel,
  color = "accent",
  className,
}: {
  label: string;
  value: string | number;
  change?: string;
  changeLabel?: string;
  color?: "accent" | "blue" | "green" | "purple";
  className?: string;
}) {
  const valColor: Record<string, string> = {
    accent: "text-fg",
    blue: "text-fg",
    green: "text-success",
    purple: "text-fg",
  };
  const badgeColor: Record<string, string> = {
    accent: "border-accent/40 bg-accent/10 text-accent",
    blue: "border-border-strong bg-panel-secondary text-fg-secondary",
    green: "border-success/40 bg-success/10 text-success",
    purple: "border-border-strong bg-panel-secondary text-fg-secondary",
  };

  return (
    <div className={cn("rounded-[6px] border border-border bg-panel p-4", className)}>
      <p className="text-[12px] font-medium text-muted-fg">{label}</p>
      <p className={cn("mt-2 text-2xl font-semibold tracking-tight tabular-num", valColor[color])}>
        {typeof value === "number" ? value.toLocaleString() : value}
      </p>
      {(change || changeLabel) && (
        <div className="mt-2.5 flex items-center gap-2">
          {change && (
            <span className={cn("rounded-[4px] border px-1.5 py-0.5 text-[11px] font-medium tabular-num", badgeColor[color])}>
              {change}
            </span>
          )}
          {changeLabel && <span className="text-[12px] text-muted-fg">{changeLabel}</span>}
        </div>
      )}
    </div>
  );
}
