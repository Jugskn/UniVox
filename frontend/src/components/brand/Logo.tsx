import { cn } from "@/lib/format";

/** The UniVox mark from the design reference: a speech bubble holding a bar chart. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 48 48" aria-hidden className={cn("shrink-0", className)} fill="none">
      <path
        d="M10 6h28a6 6 0 0 1 6 6v18a6 6 0 0 1-6 6H21l-9 8v-8h-2a6 6 0 0 1-6-6V12a6 6 0 0 1 6-6z"
        stroke="currentColor"
        strokeWidth="3.6"
        strokeLinejoin="round"
      />
      <path d="M16 28v-6M24 28V15M32 28v-9" stroke="currentColor" strokeWidth="4" strokeLinecap="round" />
    </svg>
  );
}

/** Wordmark: white "Uni", green "Vox", as in the reference. */
export function Logo({
  size = "md",
  tone = "dark",
  className,
}: {
  size?: "sm" | "md" | "lg" | "xl";
  tone?: "dark" | "light";
  className?: string;
}) {
  const text = { sm: "text-lg", md: "text-xl", lg: "text-3xl", xl: "text-5xl sm:text-6xl" }[size];
  const mark = { sm: "size-6", md: "size-8", lg: "size-11", xl: "size-16 sm:size-20" }[size];
  return (
    <span
      className={cn("inline-flex items-center gap-2 font-display font-bold tracking-tight", text, className)}
    >
      <LogoMark className={cn(mark, "text-leaf-500")} />
      <span>
        <span className={tone === "dark" ? "text-white" : "text-ink-900"}>Uni</span>
        <span className="text-leaf-500">Vox</span>
      </span>
    </span>
  );
}
