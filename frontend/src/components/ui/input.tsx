import { cn } from "@/lib/utils";

type Props = React.InputHTMLAttributes<HTMLInputElement>;

export function Input({ className, ...props }: Props) {
  return (
    <input
      className={cn(
        "h-11 w-full rounded-2xl border border-white/10 bg-[rgba(8,14,26,0.9)] px-4 text-[15px] text-fg " +
        "placeholder:text-muted-fg/60 " +
        "shadow-[inset_0_1px_0_rgba(255,255,255,0.04),inset_0_2px_8px_rgba(0,0,0,0.2)] " +
        "outline-none transition-all duration-200 " +
        "focus:border-accent/50 focus:bg-[rgba(10,16,30,0.95)] " +
        "focus:shadow-[inset_0_1px_0_rgba(255,255,255,0.05),0_0_0_1px_rgba(252,185,60,0.3),0_0_20px_rgba(252,185,60,0.1)]",
        className
      )}
      {...props}
    />
  );
}
