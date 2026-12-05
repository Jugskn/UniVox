import { useState, type ReactNode } from "react";

import { errorMessage } from "@/api/errors";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Alert } from "@/components/ui/Feedback";
import { Field, Textarea } from "@/components/ui/Form";
import { cn } from "@/lib/format";

/** Confirmation that requires a written reason (every audited admin decision). */
export function ReasonDialog({
  open,
  onClose,
  title,
  description,
  confirmLabel,
  danger,
  onConfirm,
  children,
  reasonLabel = "Reason",
  reasonHint = "Recorded in the audit log.",
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  onConfirm: (reason: string) => Promise<unknown>;
  children?: ReactNode;
  reasonLabel?: string;
  reasonHint?: string;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const close = () => {
    if (busy) return;
    setReason("");
    setError(null);
    onClose();
  };
  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await onConfirm(reason.trim());
      setReason("");
      onClose();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog
      open={open}
      onClose={close}
      busy={busy}
      title={title}
      description={description}
      footer={
        <>
          <Button variant="secondary" onClick={close} disabled={busy}>
            Cancel
          </Button>
          <Button
            variant={danger ? "danger" : "primary"}
            loading={busy}
            disabled={!reason.trim()}
            onClick={confirm}
          >
            {confirmLabel}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {children}
        <Field label={reasonLabel} hint={reasonHint} required>
          {({ id, describedBy }) => (
            <Textarea
              id={id}
              rows={3}
              maxLength={500}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              aria-describedby={describedBy}
            />
          )}
        </Field>
        {error && (
          <Alert tone="error" live>
            {error}
          </Alert>
        )}
      </div>
    </Dialog>
  );
}

export function Pager({
  page,
  count,
  pageSize,
  onPage,
}: {
  page: number;
  count: number;
  pageSize: number;
  onPage: (p: number) => void;
}) {
  const pages = Math.max(1, Math.ceil(count / pageSize));
  if (pages <= 1) return null;
  return (
    <nav aria-label="Pagination" className="mt-4 flex items-center justify-end gap-3 text-sm">
      <button
        type="button"
        className="min-h-10 rounded-full px-3 py-1 hover:bg-mist-100 disabled:opacity-40"
        disabled={page <= 1}
        onClick={() => onPage(page - 1)}
      >
        Previous
      </button>
      <span>
        Page {page} of {pages}
      </span>
      <button
        type="button"
        className="min-h-10 rounded-full px-3 py-1 hover:bg-mist-100 disabled:opacity-40"
        disabled={page >= pages}
        onClick={() => onPage(page + 1)}
      >
        Next
      </button>
    </nav>
  );
}

export function Toolbar({ children }: { children: ReactNode }) {
  // Phones: the first control takes a full line and the filters sit two to a line.
  return (
    <div className="mb-3 grid grid-cols-2 items-end gap-2 *:min-w-0 max-sm:[&_select]:w-full max-sm:[&>:first-child]:col-span-2 sm:mb-4 sm:flex sm:flex-wrap sm:gap-3">
      {children}
    </div>
  );
}

export function SearchBox({
  value,
  onChange,
  label,
}: {
  value: string;
  onChange: (v: string) => void;
  label: string;
}) {
  return (
    <div>
      <label className="sr-only" htmlFor={`search-${label}`}>
        {label}
      </label>
      <input
        id={`search-${label}`}
        type="search"
        placeholder={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="min-h-10 w-full rounded-xl border border-mist-200 bg-white px-3 text-sm sm:w-64"
      />
    </div>
  );
}

export function FilterSelect({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <div>
      <label className="sr-only" htmlFor={`filter-${label}`}>
        {label}
      </label>
      <select
        id={`filter-${label}`}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="min-h-10 rounded-xl border border-mist-200 bg-white px-3 text-sm"
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </div>
  );
}

/** Responsive table: a real table when its box is at least 56rem wide, stacked rows otherwise. */
export function Table({
  caption,
  head,
  children,
  className,
}: {
  caption: string;
  head: string[];
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("panel @container overflow-hidden", className)}>
      <table
        className="stack-table w-full text-left text-sm wrap-break-word"
        style={Object.fromEntries(head.map((h, i) => [`--c${i + 1}`, h ? JSON.stringify(`${h}: `) : '""']))}
      >
        <caption className="sr-only">{caption}</caption>
        <thead className="hidden bg-mist-50 text-xs text-ink-500 @4xl:table-header-group">
          <tr>
            {head.map((h, i) => (
              <th key={i} scope="col" className="px-4 py-3 font-medium">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-mist-200">{children}</tbody>
      </table>
    </div>
  );
}

export const rowClass =
  "flex flex-row flex-wrap items-center gap-x-4 gap-y-1 px-3 py-2.5 @4xl:table-row @4xl:p-0";
export const cellClass = "@4xl:px-4 @4xl:py-3 align-top";

export function humanize(code: string): string {
  return code.replace(/[._]/g, " ").replace(/\b\w/, (c) => c.toUpperCase());
}
