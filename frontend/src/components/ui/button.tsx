import { cn } from "@/lib/utils";

type Props = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "default" | "secondary" | "ghost" | "outline" | "danger" | "blue";
  size?: "xs" | "sm" | "md" | "lg";
};

export function Button({ className, variant = "default", size = "md", disabled, ...props }: Props) {
  const base =
    "inline-flex items-center justify-center gap-2 rounded-2xl border text-[13px] font-medium " +
    "transition-all duration-200 " +
    "hover:-translate-y-0.5 active:translate-y-px active:scale-[0.98] " +
    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50 focus-visible:ring-offset-2 focus-visible:ring-offset-bg " +
    "disabled:pointer-events-none disabled:opacity-40 disabled:saturate-50";

  const variants: Record<string, string> = {
    default:
      "border-accent/50 bg-accent text-accent-fg shadow-glow-accent " +
      "hover:border-accent hover:brightness-110 hover:shadow-[0_0_0_1px_rgba(252,185,60,0.4),0_12px_40px_rgba(252,185,60,0.3)]",
    secondary:
      "border-white/10 bg-[rgba(20,28,48,0.9)] text-fg " +
      "shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_2px_8px_rgba(0,0,0,0.3)] " +
      "hover:border-white/18 hover:bg-[rgba(26,36,60,0.96)] hover:shadow-[inset_0_1px_0_rgba(255,255,255,0.08),0_4px_16px_rgba(0,0,0,0.4)]",
    ghost:
      "border-transparent bg-transparent text-fg/80 hover:bg-white/6 hover:border-white/8 hover:text-fg",
    outline:
      "border-white/14 bg-transparent text-fg/90 hover:border-white/22 hover:bg-white/5 hover:text-fg",
    danger:
      "border-danger/40 bg-danger/10 text-danger hover:bg-danger/20 hover:border-danger/60 " +
      "shadow-[0_0_20px_rgba(248,113,113,0.1)]",
    blue:
      "border-blue/40 bg-blue/10 text-blue hover:bg-blue/20 hover:border-blue/60 " +
      "shadow-[0_0_20px_rgba(96,165,250,0.12)] hover:shadow-glow-blue",
  };

  const sizes: Record<string, string> = {
    xs: "h-7 px-2.5 text-[11px] rounded-xl",
    sm: "h-9 px-3.5",
    md: "h-11 px-4",
    lg: "h-12 px-5 text-sm",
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
