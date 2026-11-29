import { cn } from "@/lib/utils";

type BadgeVariant = "default" | "accent" | "blue" | "green" | "danger" | "purple" | "outline";

interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeVariant;
  dot?: boolean;
}

const variantStyles: Record<BadgeVariant, string> = {
  default:   "border-white/12 bg-white/6 text-fg/88",
  accent:    "border-accent/30 bg-accent/12 text-accent",
  blue:      "border-blue/30 bg-blue/12 text-blue",
  green:     "border-success/30 bg-success/12 text-success",
  danger:    "border-danger/30 bg-danger/12 text-danger",
  purple:    "border-purple/30 bg-purple/12 text-purple",
  outline:   "border-white/20 bg-transparent text-fg/70",
};

export function Badge({ className, variant = "default", dot, children, ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 " +
        "text-[10px] font-medium uppercase tracking-[0.22em]",
        variantStyles[variant],
        className
      )}
      {...props}
    >
      {dot && (
        <span className={cn(
          "h-1.5 w-1.5 rounded-full",
          variant === "accent" ? "bg-accent animate-pulse-glow" :
          variant === "blue"   ? "bg-blue animate-pulse-glow" :
          variant === "green"  ? "bg-success animate-pulse-glow" :
          variant === "danger" ? "bg-danger" :
          "bg-fg/40"
        )} />
      )}
      {children}
    </span>
  );
}
