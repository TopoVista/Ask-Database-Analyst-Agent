import { cn } from "@/lib/utils";

type Props = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "default" | "secondary" | "ghost" | "outline" | "danger" | "blue";
  size?: "xs" | "sm" | "md" | "lg";
};

export function Button({ className, variant = "default", size = "md", disabled, ...props }: Props) {
  const base =
    "inline-flex items-center justify-center gap-2 rounded-[6px] border text-[13px] font-medium " +
    "transition-colors duration-150 " +
    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-bg " +
    "disabled:pointer-events-none disabled:opacity-45";

  const variants: Record<string, string> = {
    default:
      "border-accent bg-accent text-accent-fg hover:border-accent-strong hover:bg-accent-strong",
    secondary:
      "border-border bg-panel-secondary text-fg hover:border-border-strong hover:bg-[#262A2E]",
    ghost:
      "border-transparent bg-transparent text-fg-secondary hover:bg-panel-secondary hover:text-fg",
    outline:
      "border-border-strong bg-transparent text-fg hover:bg-panel-secondary",
    danger:
      "border-danger/45 bg-danger/10 text-danger hover:bg-danger/20 hover:border-danger/70",
    blue:
      "border-border-strong bg-panel-secondary text-fg hover:border-accent/50",
  };

  const sizes: Record<string, string> = {
    xs: "h-7 px-2.5 text-[12px] rounded-[4px]",
    sm: "h-8 px-3 text-[12.5px] rounded-[4px]",
    md: "h-9 px-3.5",
    lg: "h-10 px-4 text-[14px]",
  };

  return (
    <button
      type="button"
      disabled={disabled}
      className={cn(base, variants[variant], sizes[size], className)}
      {...props}
    />
  );
}
