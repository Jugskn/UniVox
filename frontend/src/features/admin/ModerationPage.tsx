/**
 * Public text moderation (D-037): administrators only. Raw text is shown only while an
 * item is pending, with the screener's findings highlighted. Approval publishes an edited,
 * de-identified copy and needs explicit confirmation; direct identifiers block approval
 * on the server. No respondent or submission data is ever shown.
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldAlert } from "lucide-react";
import { useState } from "react";

import { adminApi } from "@/api/endpoints";
import { ApiError, errorMessage } from "@/api/errors";
import type { ModerationFinding, ModerationItem, RejectionReason } from "@/api/types";
import { useAuth } from "@/auth/AuthProvider";
import { PageHeader } from "@/components/layout/DashboardShell";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Alert, EmptyState, ErrorState, PageLoader } from "@/components/ui/Feedback";
import { Checkbox, Field, Input, Select, Textarea } from "@/components/ui/Form";
import { formatDate } from "@/lib/format";
import { FilterSelect, Pager, Toolbar, humanize } from "./shared";

const REJECT_REASONS: RejectionReason[] = [
  "CONTAINS_IDENTIFIERS",
  "CANNOT_DEIDENTIFY",
  "HARMFUL",
  "OFF_TOPIC",
  "OTHER",
];

/** The raw text with screener findings marked (as text, never HTML). */
export function HighlightedText({ text, findings }: { text: string; findings: ModerationFinding[] }) {
  const spans = findings
    .filter((f) => typeof f.start === "number" && typeof f.end === "number" && f.end! > f.start!)
    .sort((a, b) => a.start! - b.start!);
  const parts: React.ReactNode[] = [];
  let pos = 0;
  spans.forEach((f, i) => {
    const start = Math.max(f.start!, pos);
    if (start >= f.end!) return;
    if (start > pos) parts.push(text.slice(pos, start));
    parts.push(
      <mark key={i} className="rounded bg-amber-200 px-0.5 text-ink-900" title={humanize(f.code)}>
        {text.slice(start, f.end!)}
        <span className="sr-only"> (flagged: {humanize(f.code)})</span>
      </mark>,
    );
    pos = f.end!;
  });
  if (pos < text.length) parts.push(text.slice(pos));
  return <p className="whitespace-pre-wrap break-words">{parts}</p>;
}

function ReviewDialog({ item, onClose }: { item: ModerationItem; onClose: () => void }) {
  const queryClient = useQueryClient();
  const findings = (item.findings ?? []) as ModerationFinding[];
  const [publicText, setPublicText] = useState(item.text ?? "");
  const [confirmed, setConfirmed] = useState(false);
  const [acknowledge, setAcknowledge] = useState(false);
  const [note, setNote] = useState("");
  const [mode, setMode] = useState<"approve" | "reject">("approve");
  const [reason, setReason] = useState<RejectionReason>("CONTAINS_IDENTIFIERS");
  const done = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-moderation"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-count"] });
    onClose();
  };
  const approve = useMutation({
    mutationFn: () =>
      adminApi.approveText(item.id, {
        public_text: publicText.trim(),
        confirm_deidentified: confirmed,
        acknowledge_findings: acknowledge,
        note: note.trim() || undefined,
      }),
    onSuccess: done,
  });
  const reject = useMutation({
    mutationFn: () => adminApi.rejectText(item.id, reason, note.trim() || undefined),
    onSuccess: done,
  });
  const busy = approve.isPending || reject.isPending;
  const err = approve.error ?? reject.error;
  const errText =
    err instanceof ApiError && err.code === "identifier_remains"
      ? "The public version still contains a direct identifier (email, phone, ID number, link or handle). Remove it, or reject the item."
      : err instanceof ApiError && err.code === "findings_not_acknowledged"
        ? "Review the flagged details and tick the acknowledgement before approving."
        : err
          ? errorMessage(err)
          : null;

  return (
    <Dialog
      open
      onClose={onClose}
      busy={busy}
      size="lg"
      title="Review written answer"
      description={`${item.survey_title} — ${item.question_prompt}`}
      footer={
        mode === "approve" ? (
          <>
            <Button variant="secondary" onClick={() => setMode("reject")}>
              Reject instead
            </Button>
            <Button
              loading={approve.isPending}
              disabled={!confirmed || !publicText.trim()}
              onClick={() => approve.mutate()}
            >
              Approve public copy
            </Button>
          </>
        ) : (
          <>
            <Button variant="secondary" onClick={() => setMode("approve")}>
              Back to approve
            </Button>
            <Button variant="danger" loading={reject.isPending} onClick={() => reject.mutate()}>
              Reject
            </Button>
          </>
        )
      }
    >
      <div className="space-y-4 text-sm">
        <Alert tone="warning" title="Handle with care">
          This is a respondent's raw text. Do not copy it elsewhere. Publish only a copy you have checked for
          names, contact details and identifying context. De-identification is never guaranteed.
        </Alert>
        <div>
          <p className="mb-1 font-medium">Original (flagged parts highlighted)</p>
          <div className="rounded-xl border border-mist-200 bg-mist-50 p-3">
            <HighlightedText text={item.text ?? ""} findings={findings} />
          </div>
          {findings.length > 0 && (
            <p className="mt-2 flex flex-wrap gap-1.5">
              {findings.map((f, i) => (
                <Badge key={i} tone={f.severity === "high" || f.severity === "direct" ? "red" : "amber"}>
                  {humanize(f.code)}
                </Badge>
              ))}
            </p>
          )}
        </div>
        {mode === "approve" ? (
          <>
            <Field label="Public version" required hint="Edit out anything that could identify someone.">
              {({ id, describedBy }) => (
                <Textarea
                  id={id}
                  rows={4}
                  value={publicText}
                  onChange={(e) => setPublicText(e.target.value)}
                  aria-describedby={describedBy}
                />
              )}
            </Field>
            <Checkbox
              label="I confirm the public version is de-identified"
              checked={confirmed}
              onChange={(e) => setConfirmed(e.target.checked)}
            />
            {findings.length > 0 && (
              <Checkbox
                label="I reviewed the flagged details (names, self-identification, context)"
                checked={acknowledge}
                onChange={(e) => setAcknowledge(e.target.checked)}
              />
            )}
          </>
        ) : (
          <Field label="Rejection reason" required>
            {({ id }) => (
              <Select id={id} value={reason} onChange={(e) => setReason(e.target.value as RejectionReason)}>
                {REJECT_REASONS.map((r) => (
                  <option key={r} value={r}>
                    {humanize(r.toLowerCase())}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}
        <Field label="Note (optional)" hint="Kept only in the audit log, never with the text.">
          {({ id, describedBy }) => (
            <Input
              id={id}
              value={note}
              maxLength={500}
              onChange={(e) => setNote(e.target.value)}
              aria-describedby={describedBy}
            />
          )}
        </Field>
        {errText && (
          <Alert tone="error" live>
            {errText}
          </Alert>
        )}
      </div>
    </Dialog>
  );
}

export function ModerationPage() {
  const { viewerKey } = useAuth();
  const [status, setStatus] = useState("PENDING");
  const [page, setPage] = useState(1);
  const [reviewing, setReviewing] = useState<ModerationItem | null>(null);
  const query = useQuery({
    queryKey: ["admin-moderation", viewerKey, status, page],
    queryFn: () => adminApi.moderation({ status, page, page_size: 20 }),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title="Text moderation"
        subtitle="Written answers proposed for public display. Only administrators decide; creators never moderate (D-037)."
      />
      <Toolbar>
        <FilterSelect
          label="Status"
          value={status}
          onChange={(v) => {
            setStatus(v);
            setPage(1);
          }}
          options={["PENDING", "APPROVED", "REJECTED", "WITHDRAWN", "EXPIRED"].map((s) => ({
            value: s,
            label: humanize(s.toLowerCase()),
          }))}
        />
      </Toolbar>
      {query.isPending && <PageLoader />}
      {query.isError && <ErrorState error={query.error} onRetry={() => query.refetch()} />}
      {query.data && query.data.results.length === 0 && (
        <EmptyState icon={<ShieldAlert className="size-8" />} title="Nothing to review" />
      )}
      {query.data && query.data.results.length > 0 && (
        <ul className="space-y-3">
          {query.data.results.map((item) => (
            <li key={item.id} className="panel flex flex-wrap items-start justify-between gap-3 p-4">
              <div className="min-w-0 flex-1 text-sm">
                <p className="font-medium">{item.survey_title}</p>
                <p className="text-xs text-ink-500">
                  {item.question_prompt} · received {formatDate(item.created_on)}
                </p>
                {item.status === "PENDING" && item.text && (
                  <p className="mt-2 line-clamp-2 text-ink-700">{item.text}</p>
                )}
                {item.status === "APPROVED" && (
                  <p className="mt-2 text-ink-700">Public: {item.public_text}</p>
                )}
                {item.status === "REJECTED" && (
                  <p className="mt-2 text-ink-500">
                    Rejected: {humanize(String(item.rejection_reason).toLowerCase())}
                  </p>
                )}
                {Array.isArray(item.flags) && item.flags.length > 0 && (
                  <p className="mt-2 flex flex-wrap gap-1">
                    {(item.flags as string[]).map((f) => (
                      <Badge key={f} tone="amber">
                        {humanize(f)}
                      </Badge>
                    ))}
                  </p>
                )}
              </div>
              {item.status === "PENDING" && (
                <Button size="sm" onClick={() => setReviewing(item)}>
                  Review
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {query.data && <Pager page={page} count={query.data.count} pageSize={20} onPage={setPage} />}
      {reviewing && <ReviewDialog item={reviewing} onClose={() => setReviewing(null)} />}
    </>
  );
}
