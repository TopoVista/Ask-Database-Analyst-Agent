import { cn } from "@/lib/utils";

type Props = React.InputHTMLAttributes<HTMLInputElement>;

export function Input({ className, ...props }: Props) {
  return (
    <input
      className={cn(
        "h-9 w-full rounded-[6px] border border-border bg-panel-secondary px-3 text-[13.5px] text-fg " +
          "placeholder:text-muted-fg outline-none transition-colors duration-150 " +
          "focus:border-accent focus:ring-1 focus:ring-accent/40",
        className,
      )}
      {...props}
    />
  );
}
