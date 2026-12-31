import { cn } from "@/lib/utils";

export function Textarea({ className, ...props }: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      className={cn(
        "min-h-24 w-full resize-none rounded-[6px] border border-border bg-panel-secondary px-3 py-2.5 text-[13.5px] text-fg outline-none transition-colors duration-150 focus:border-accent focus:ring-1 focus:ring-accent/40",
        className,
      )}
      {...props}
    />
  );
}
