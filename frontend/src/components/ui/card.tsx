import { cn } from "@/lib/utils";

export function Card({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-2xl border border-white/8 bg-[rgba(14,19,36,0.92)] shadow-card backdrop-blur-xl",
        className
      )}
      {...props}
    />
  );
}

export function CardHeader({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("p-6 pb-0", className)} {...props} />;
}

export function CardTitle({ className, ...props }: React.HTMLAttributes<HTMLHeadingElement>) {
  return <h3 className={cn("text-lg font-semibold leading-tight text-fg", className)} {...props} />;
}

export function CardDescription({ className, ...props }: React.HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn("mt-1.5 text-sm leading-6 text-muted-fg", className)} {...props} />;
}

export function CardContent({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("p-6", className)} {...props} />;
}

/** Glowing accent-bordered card — use for primary CTAs and hero panels */
export function GlowCard({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-2xl border border-accent/20 bg-[rgba(14,19,36,0.94)] shadow-glow-accent backdrop-blur-xl",
        className
      )}
      {...props}
    />
  );
}

/** Blue data card — use for SQL/chart panels */
export function DataCard({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-2xl border border-blue/14 bg-[rgba(10,16,30,0.94)] shadow-glow-blue backdrop-blur-xl",
        className
      )}
      {...props}
    />
  );
}

/** Stat metric card with top gradient bar */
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
  const bar: Record<string, string> = {
    accent: "from-accent/60 via-accent/30 to-transparent",
    blue: "from-blue/60 via-blue/30 to-transparent",
    green: "from-success/60 via-success/30 to-transparent",
    purple: "from-purple/60 via-purple/30 to-transparent",
  };
  const val: Record<string, string> = {
    accent: "metric-value-accent",
    blue: "metric-value-blue",
    green: "text-success",
    purple: "text-purple",
  };
  const badge: Record<string, string> = {
    accent: "bg-accent/10 border-accent/20 text-accent",
    blue: "bg-blue/10 border-blue/20 text-blue",
    green: "bg-success/10 border-success/20 text-success",
    purple: "bg-purple/10 border-purple/20 text-purple",
  };

  return (
    <div
      className={cn(
        "relative overflow-hidden rounded-2xl border border-white/8 bg-[rgba(14,19,36,0.92)] shadow-card backdrop-blur-xl",
        className
      )}
    >
      {/* Top gradient bar */}
      <div className={cn("h-0.5 w-full bg-gradient-to-r", bar[color])} />
      <div className="p-5">
        <p className="text-[10px] uppercase tracking-[0.26em] text-muted-fg">{label}</p>
        <p className={cn("mt-3 text-4xl font-semibold tracking-tight", val[color])}>
          {typeof value === "number" ? value.toLocaleString() : value}
        </p>
        {(change || changeLabel) && (
          <div className="mt-3 flex items-center gap-2">
            {change && (
              <span className={cn("rounded-full border px-2 py-0.5 text-[10px] font-medium", badge[color])}>
                {change}
              </span>
            )}
            {changeLabel && <span className="text-xs text-muted-fg">{changeLabel}</span>}
          </div>
        )}
      </div>
    </div>
  );
}
