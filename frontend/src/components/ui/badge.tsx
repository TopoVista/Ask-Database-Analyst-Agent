import { cn } from "@/lib/utils";

type BadgeVariant = "default" | "accent" | "blue" | "green" | "danger" | "purple" | "outline";

interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeVariant;
  dot?: boolean;
}

const variantStyles: Record<BadgeVariant, string> = {
  default: "border-border bg-panel-secondary text-fg-secondary",
  accent: "border-accent/40 bg-accent/10 text-accent",
  blue: "border-blue/40 bg-blue/10 text-blue",
  green: "border-success/40 bg-success/10 text-success",
  danger: "border-danger/40 bg-danger/10 text-danger",
  purple: "border-border-strong bg-panel-secondary text-fg-secondary",
  outline: "border-border-strong bg-transparent text-fg-secondary",
};

export function Badge({ className, variant = "default", dot, children, ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-[4px] border px-2 py-0.5 text-[11px] font-medium leading-4",
        variantStyles[variant],
        className,
      )}
      {...props}
    >
      {dot && (
        <span
          className={cn(
            "h-1.5 w-1.5 rounded-full",
            variant === "accent"
              ? "bg-accent"
              : variant === "blue"
                ? "bg-blue"
                : variant === "green"
                  ? "bg-success"
                  : variant === "danger"
                    ? "bg-danger"
                    : "bg-fg-muted",
          )}
        />
      )}
      {children}
    </span>
  );
}
