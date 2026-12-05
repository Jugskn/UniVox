/**
 * Accessible modal dialog on the native <dialog> element: focus moves inside, Tab stays
 * inside, Escape closes, and focus returns to the opener when it closes.
 */
import { X } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";

import { cn } from "@/lib/format";

interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  size?: "sm" | "md" | "lg";
  /** Prevents closing with Escape or the backdrop while a request runs. */
  busy?: boolean;
}

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  size = "md",
  busy,
}: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const opener = useRef<Element | null>(null);
  const titleId = useId();
  const descId = useId();

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) {
      opener.current = document.activeElement;
      if (typeof el.showModal === "function") el.showModal();
      else el.setAttribute("open", "");
    } else if (!open && el.open) {
      if (typeof el.close === "function") el.close();
      else el.removeAttribute("open");
      if (opener.current instanceof HTMLElement) opener.current.focus();
    }
  }, [open]);

  return (
    // Backdrop click is a mouse convenience; Escape (onCancel) and the close button cover keyboards.
    // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-noninteractive-element-interactions
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      aria-describedby={description ? descId : undefined}
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current && !busy) onClose();
      }}
      className={cn(
        "surface-light m-auto max-h-[calc(100dvh-1rem)] w-[calc(100%-1rem)] rounded-2xl sm:w-[calc(100%-2rem)] bg-white p-0 text-ink-900 shadow-2xl backdrop:bg-forest-950/70 backdrop:backdrop-blur-sm",
        size === "sm" && "max-w-md",
        size === "md" && "max-w-xl",
        size === "lg" && "max-w-3xl",
      )}
    >
      {open && (
        <div className="flex max-h-[calc(100dvh-1rem)] flex-col wrap-break-word sm:max-h-[85dvh] [@media(max-height:30rem)]:block [@media(max-height:30rem)]:overflow-y-auto">
          <div className="flex items-start justify-between gap-3 border-b border-mist-200 px-4 py-3 sm:gap-4 sm:px-6 sm:py-4">
            <div className="min-w-0">
              <h2 id={titleId} className="font-display text-lg font-semibold">
                {title}
              </h2>
              {description && (
                <div id={descId} className="mt-1 text-sm text-ink-500">
                  {description}
                </div>
              )}
            </div>
            <button
              type="button"
              onClick={onClose}
              disabled={busy}
              className="shrink-0 rounded-full p-2.5 text-ink-500 hover:bg-mist-100"
              aria-label="Close dialog"
            >
              <X aria-hidden className="size-5" />
            </button>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4 sm:px-6 sm:py-5">
            {children}
          </div>
          {footer && (
            <div className="flex flex-wrap justify-end gap-2 border-t border-mist-200 px-4 py-3 max-sm:*:grow sm:gap-3 sm:px-6 sm:py-4">
              {footer}
            </div>
          )}
        </div>
      )}
    </dialog>
  );
}
