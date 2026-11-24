import {
  forwardRef,
  useId,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";

import { cn } from "@/lib/format";

const control =
  "block w-full rounded-xl border bg-white px-3.5 py-2.5 text-sm text-ink-900 placeholder:text-ink-500 shadow-sm transition-colors focus:border-leaf-600 focus:outline-none focus:ring-2 focus:ring-leaf-500/40 disabled:bg-mist-100";
const darkControl =
  "block w-full rounded-xl border border-white/20 bg-white/10 px-3.5 py-2.5 text-sm text-white placeholder:text-white/50 focus:border-leaf-400 focus:outline-none focus:ring-2 focus:ring-leaf-400/40";

interface FieldProps {
  label: ReactNode;
  hint?: ReactNode;
  error?: string | string[] | undefined;
  required?: boolean;
  dark?: boolean;
  children: (ids: { id: string; describedBy: string | undefined; invalid: boolean }) => ReactNode;
  className?: string;
}

/** Label + control + hint + error, wired together for screen readers. */
export function Field({ label, hint, error, required, dark, children, className }: FieldProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const messages = Array.isArray(error) ? error : error ? [error] : [];
  const describedBy =
    [hint ? hintId : null, messages.length ? errorId : null].filter(Boolean).join(" ") || undefined;
  return (
    <div className={cn("space-y-1.5", className)}>
      <label htmlFor={id} className={cn("block text-sm font-medium", dark ? "text-white" : "text-ink-900")}>
        {label}
        {required && (
          <span className={dark ? "text-leaf-300" : "text-red-700"}>
            {" "}
            *<span className="sr-only"> (required)</span>
          </span>
        )}
      </label>
      {children({ id, describedBy, invalid: messages.length > 0 })}
      {hint && (
        <p id={hintId} className={cn("text-xs", dark ? "text-white/70" : "text-ink-500")}>
          {hint}
        </p>
      )}
      {messages.length > 0 && (
        <div id={errorId} className={cn("text-xs font-medium", dark ? "text-red-200" : "text-red-700")}>
          {messages.map((m) => (
            <p key={m}>
              <span aria-hidden>⚠ </span>
              {m}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}

type InputProps = InputHTMLAttributes<HTMLInputElement> & { invalid?: boolean; dark?: boolean };
export const Input = forwardRef<HTMLInputElement, InputProps>(function Input(
  { invalid, dark, className, ...rest },
  ref,
) {
  return (
    <input
      ref={ref}
      aria-invalid={invalid || undefined}
      className={cn(
        dark ? darkControl : control,
        invalid ? "border-red-500" : !dark && "border-mist-200",
        className,
      )}
      {...rest}
    />
  );
});

type TextareaProps = TextareaHTMLAttributes<HTMLTextAreaElement> & { invalid?: boolean; dark?: boolean };
export const Textarea = forwardRef<HTMLTextAreaElement, TextareaProps>(function Textarea(
  { invalid, dark, className, ...rest },
  ref,
) {
  return (
    <textarea
      ref={ref}
      aria-invalid={invalid || undefined}
      className={cn(
        dark ? darkControl : control,
        invalid ? "border-red-500" : !dark && "border-mist-200",
        className,
      )}
      {...rest}
    />
  );
});

type SelectProps = SelectHTMLAttributes<HTMLSelectElement> & { invalid?: boolean };
export const Select = forwardRef<HTMLSelectElement, SelectProps>(function Select(
  { invalid, className, ...rest },
  ref,
) {
  return (
    <select
      ref={ref}
      aria-invalid={invalid || undefined}
      className={cn(control, invalid ? "border-red-500" : "border-mist-200", "pr-8", className)}
      {...rest}
    />
  );
});

export function Checkbox({
  label,
  hint,
  className,
  ...rest
}: InputHTMLAttributes<HTMLInputElement> & { label: ReactNode; hint?: ReactNode }) {
  const id = useId();
  return (
    <div className={cn("flex items-start gap-3", className)}>
      <input
        id={id}
        type="checkbox"
        className="mt-0.5 size-4.5 shrink-0 accent-leaf-700"
        aria-describedby={hint ? `${id}-hint` : undefined}
        {...rest}
      />
      <div>
        <label htmlFor={id} className="text-sm font-medium text-ink-900">
          {label}
        </label>
        {hint && (
          <p id={`${id}-hint`} className="text-xs text-ink-500">
            {hint}
          </p>
        )}
      </div>
    </div>
  );
}
