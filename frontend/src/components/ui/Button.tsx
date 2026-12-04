import { Loader2 } from "lucide-react";
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Link, type LinkProps } from "react-router";

import { cn } from "@/lib/format";

type Variant = "primary" | "secondary" | "ghost" | "danger" | "glass" | "outline-light";
type Size = "sm" | "md" | "lg";

const base =
  "inline-flex items-center justify-center gap-2 rounded-full font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-55 select-none text-center sm:whitespace-nowrap";
const variants: Record<Variant, string> = {
  primary: "bg-leaf-700 text-white hover:bg-leaf-800 active:bg-leaf-800",
  secondary: "border border-mist-200 bg-white text-ink-900 hover:bg-mist-100",
  ghost: "text-ink-700 hover:bg-mist-100",
  danger: "bg-red-700 text-white hover:bg-red-800",
  glass: "border border-white/20 bg-white/10 text-white hover:bg-white/20",
  "outline-light": "border border-leaf-400/70 text-white hover:bg-leaf-500/15",
};
const sizes: Record<Size, string> = {
  sm: "min-h-10 px-3.5 py-1.5 text-sm sm:min-h-9",
  md: "min-h-11 px-5 py-2 text-sm",
  lg: "min-h-12 px-6 py-2 text-base",
};

export function buttonClass(variant: Variant = "primary", size: Size = "md", extra?: string) {
  return cn(base, variants[variant], sizes[size], extra);
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
  icon?: ReactNode;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "primary", size = "md", loading = false, icon, className, children, disabled, type, ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type ?? "button"}
      className={buttonClass(variant, size, className)}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading ? <Loader2 aria-hidden className="size-4 animate-spin" /> : icon}
      {children}
    </button>
  );
});

interface ButtonLinkProps extends LinkProps {
  variant?: Variant;
  size?: Size;
  icon?: ReactNode;
}

export function ButtonLink({
  variant = "primary",
  size = "md",
  icon,
  className,
  children,
  ...rest
}: ButtonLinkProps) {
  return (
    <Link
      className={buttonClass(variant, size, typeof className === "string" ? className : undefined)}
      {...rest}
    >
      {icon}
      {children}
    </Link>
  );
}
