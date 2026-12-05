/**
 * Profile and membership. Only the display name is editable; membership, roles and
 * organizations are administrator-managed and shown read-only. Also: the member's own
 * accreditation requests (D-007) and account withdrawal (D-012).
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, Building2, GraduationCap, ShieldCheck, Trash2, UserRound } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";

import { authApi, orgApi } from "@/api/endpoints";
import { ApiError, errorMessage, isApiError } from "@/api/errors";
import type { AccreditationRequest } from "@/api/types";
import { useAuth } from "@/auth/AuthProvider";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Alert, ErrorState, Spinner } from "@/components/ui/Feedback";
import { Field, Input, Textarea } from "@/components/ui/Form";
import { formatDate } from "@/lib/format";

const ROLE_LABEL: Record<string, string> = {
  PARTICIPANT: "Participant",
  SURVEY_CREATOR: "Survey creator",
  ADMINISTRATOR: "Administrator",
};

export function AccountPage() {
  const { me, isParticipant, setMe } = useAuth();
  const [name, setName] = useState(me?.display_name ?? "");
  const [saved, setSaved] = useState(false);
  const save = useMutation({
    mutationFn: (value: string) => authApi.updateMe(value),
    onSuccess: (profile) => {
      setMe(profile);
      setSaved(true);
    },
  });
  if (!me) return null;
  const m = me.membership;

  return (
    <div className="surface-light mx-auto max-w-6xl px-2 py-3 sm:px-6 sm:py-8">
      <div className="grid grid-cols-1 gap-3 rounded-2xl bg-mist-50 p-2.5 text-ink-900 sm:gap-4 sm:rounded-3xl sm:p-6 lg:grid-cols-2 lg:items-start">
        <header className="px-1 pt-1 lg:col-span-2">
          <h1 className="font-display text-xl font-semibold sm:text-2xl">Profile and membership</h1>
          <p className="text-sm wrap-anywhere text-ink-500">{me.email}</p>
        </header>

        <section className="panel space-y-3 p-3.5 sm:p-5" aria-labelledby="profile-h">
          <h2 id="profile-h" className="flex items-center gap-2 font-semibold">
            <UserRound aria-hidden className="size-5 text-leaf-700" /> Profile
          </h2>
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              setSaved(false);
              save.mutate(name.trim());
            }}
          >
            <Field
              label="Display name"
              hint="Shown on your profile only; never attached to your answers."
              className="min-w-0 flex-1 basis-60"
              error={save.error instanceof ApiError ? save.error.fieldErrors.display_name : undefined}
            >
              {({ id, describedBy, invalid }) => (
                <Input
                  id={id}
                  value={name}
                  maxLength={150}
                  onChange={(e) => setName(e.target.value)}
                  aria-describedby={describedBy}
                  invalid={invalid}
                />
              )}
            </Field>
            <Button type="submit" loading={save.isPending}>
              Save
            </Button>
          </form>
          {saved && (
            <p role="status" className="text-sm text-emerald-700">
              Saved.
            </p>
          )}
          {save.isError && !(save.error instanceof ApiError && save.error.code === "validation_error") && (
            <Alert tone="error" live>
              {errorMessage(save.error)}
            </Alert>
          )}
          <dl className="grid gap-3 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-ink-500">Roles</dt>
              <dd className="mt-1 flex flex-wrap gap-1.5">
                {me.roles.length ? (
                  me.roles.map((r) => (
                    <Badge key={r} tone="green">
                      {ROLE_LABEL[r] ?? r}
                    </Badge>
                  ))
                ) : (
                  <span>Verified account</span>
                )}
              </dd>
            </div>
            <div>
              <dt className="text-ink-500">Member since</dt>
              <dd>{formatDate(me.date_joined)}</dd>
            </div>
          </dl>
        </section>

        <section className="panel space-y-3 p-3.5 sm:p-5" aria-labelledby="membership-h">
          <h2 id="membership-h" className="flex items-center gap-2 font-semibold">
            <GraduationCap aria-hidden className="size-5 text-leaf-700" /> University membership
          </h2>
          {m ? (
            <dl className="grid grid-cols-2 gap-3 text-sm wrap-break-word">
              <div>
                <dt className="text-ink-500">Type</dt>
                <dd>
                  {m.member_type === "STUDENT"
                    ? "Student"
                    : m.member_type === "FACULTY"
                      ? "Faculty"
                      : m.member_type}
                </dd>
              </div>
              <div>
                <dt className="text-ink-500">College</dt>
                <dd>
                  {m.college_name} ({m.college_code})
                </dd>
              </div>
              <div>
                <dt className="text-ink-500">Year level</dt>
                <dd>{m.year_level ?? "—"}</dd>
              </div>
              <div>
                <dt className="text-ink-500">Status</dt>
                <dd>{m.status === "ACTIVE" ? "Active" : m.status}</dd>
              </div>
            </dl>
          ) : (
            <Alert tone="warning">
              No active membership record is linked to your email, so you cannot answer surveys yet.
            </Alert>
          )}
          <p className="text-xs text-ink-500">
            Membership details come from records the UniVox administrators manage. They decide which surveys
            you can answer and cannot be changed here.
          </p>
        </section>

        {me.creator_organizations.length > 0 && (
          <section className="panel space-y-3 p-3.5 sm:p-5" aria-labelledby="orgs-h">
            <h2 id="orgs-h" className="flex items-center gap-2 font-semibold">
              <Building2 aria-hidden className="size-5 text-leaf-700" /> Organizations you represent
            </h2>
            <ul className="space-y-2 text-sm">
              {me.creator_organizations.map((o) => (
                <li key={o.id} className="flex items-center gap-2">
                  <BadgeCheck aria-hidden className="size-4 text-leaf-700" /> {o.name}{" "}
                  <span className="text-ink-500">· creator since {formatDate(o.since)}</span>
                </li>
              ))}
            </ul>
          </section>
        )}

        {isParticipant && <AccreditationRequests />}
        <WithdrawAccount />
      </div>
    </div>
  );
}

const REQUEST_TONE = { PENDING: "amber", APPROVED: "green", REJECTED: "red", WITHDRAWN: "gray" } as const;
const REQUEST_LABEL: Record<string, string> = {
  PENDING: "Pending review",
  APPROVED: "Approved",
  REJECTED: "Rejected",
  WITHDRAWN: "Withdrawn",
};

/**
 * D-050: an account may hold one pending or approved request at a time (the API enforces it;
 * this only mirrors it). Rejected and withdrawn requests stay listed and do not block.
 */
export function AccreditationRequests() {
  const { viewerKey } = useAuth();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState<AccreditationRequest | null>(null);
  const list = useQuery({
    queryKey: ["my-accreditation-requests", viewerKey],
    queryFn: () => orgApi.myRequests({ page_size: 50 }),
  });
  const withdraw = useMutation({
    mutationFn: (id: string) => orgApi.withdrawRequest(id),
    onSuccess: () => setConfirming(null),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["my-accreditation-requests"] }),
  });
  const requests = list.data?.results ?? [];
  const blocking = requests.find((r) => r.status === "PENDING" || r.status === "APPROVED");
  const history = requests.filter((r) => r !== blocking);

  return (
    <section className="panel space-y-3 p-3.5 sm:p-5" aria-labelledby="accr-h">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="accr-h" className="flex items-center gap-2 font-semibold">
          <ShieldCheck aria-hidden className="size-5 text-leaf-700" /> Organization accreditation requests
        </h2>
        {list.isSuccess && !blocking && (
          <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
            {requests.length ? "Submit a new request" : "Request accreditation"}
          </Button>
        )}
      </div>
      <p className="text-xs text-ink-500">
        Request accreditation for a university organization with its official reference number. An
        administrator checks it before approving; creator access is assigned separately. You can have one
        pending or approved request at a time.
      </p>
      {list.isPending && <Spinner label="Loading your requests" />}
      {list.isError && <ErrorState error={list.error} onRetry={() => list.refetch()} />}
      {list.isSuccess && requests.length === 0 && (
        <p className="text-sm text-ink-500">You have not made any requests.</p>
      )}

      {blocking && (
        <div
          className="rounded-xl border border-mist-200 bg-mist-50 p-4 text-sm"
          aria-labelledby="accr-current-h"
          role="group"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p id="accr-current-h" className="text-xs font-semibold tracking-wide text-ink-500 uppercase">
                Current request
              </p>
              <p className="mt-1 font-medium">
                {blocking.proposed_name}{" "}
                {blocking.proposed_acronym && (
                  <span className="text-ink-500">({blocking.proposed_acronym})</span>
                )}
              </p>
              <p className="text-xs text-ink-500">
                Ref. {blocking.reference_number} · submitted {formatDate(blocking.submitted_at)}
                {blocking.reviewed_at && ` · reviewed ${formatDate(blocking.reviewed_at)}`}
              </p>
            </div>
            <Badge tone={REQUEST_TONE[blocking.status as keyof typeof REQUEST_TONE] ?? "gray"}>
              {REQUEST_LABEL[blocking.status] ?? blocking.status}
            </Badge>
          </div>
          {blocking.status === "PENDING" ? (
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
              <p className="text-ink-700">
                An administrator will review it. You can't submit another request while this one is pending.
              </p>
              <Button size="sm" variant="ghost" onClick={() => setConfirming(blocking)}>
                Withdraw request
              </Button>
            </div>
          ) : (
            <p className="mt-3 text-ink-700">
              {blocking.decision_reason && <>Reviewer note: {blocking.decision_reason}. </>}
              This account already has an approved accreditation request, so another request is not permitted.
              Contact an administrator if your organization's situation has changed.
            </p>
          )}
        </div>
      )}

      {history.length > 0 && (
        <div>
          <h3 className="text-xs font-semibold tracking-wide text-ink-500 uppercase">
            {blocking ? "Earlier requests" : "Previous requests"}
          </h3>
          <ul className="divide-y divide-mist-200 text-sm">
            {history.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                <div>
                  <p className="font-medium">
                    {r.proposed_name}{" "}
                    {r.proposed_acronym && <span className="text-ink-500">({r.proposed_acronym})</span>}
                  </p>
                  <p className="text-xs text-ink-500">
                    Ref. {r.reference_number} · submitted {formatDate(r.submitted_at)}
                    {r.status === "WITHDRAWN" &&
                      r.withdrawn_at &&
                      ` · withdrawn ${formatDate(r.withdrawn_at)}`}
                    {r.status === "REJECTED" && r.reviewed_at && ` · reviewed ${formatDate(r.reviewed_at)}`}
                    {r.decision_reason && ` · ${r.decision_reason}`}
                  </p>
                </div>
                <Badge tone={REQUEST_TONE[r.status as keyof typeof REQUEST_TONE] ?? "gray"}>
                  {REQUEST_LABEL[r.status] ?? r.status}
                </Badge>
              </li>
            ))}
          </ul>
        </div>
      )}

      <Dialog
        open={confirming !== null}
        onClose={() => {
          setConfirming(null);
          withdraw.reset();
        }}
        busy={withdraw.isPending}
        size="sm"
        title="Withdraw this accreditation request?"
        description={
          confirming
            ? `${confirming.proposed_name} (ref. ${confirming.reference_number}) will no longer be reviewed. It stays in your history, and you can submit a new request afterwards.`
            : undefined
        }
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => {
                setConfirming(null);
                withdraw.reset();
              }}
            >
              Keep request
            </Button>
            <Button
              variant="danger"
              loading={withdraw.isPending}
              onClick={() => confirming && withdraw.mutate(confirming.id)}
            >
              Withdraw request
            </Button>
          </>
        }
      >
        {withdraw.isError ? (
          <Alert tone="error" live>
            {errorMessage(withdraw.error)}
          </Alert>
        ) : (
          <p className="text-sm text-ink-700">Your organizations and any creator access are not affected.</p>
        )}
      </Dialog>
      <NewRequestDialog open={open} onClose={() => setOpen(false)} />
    </section>
  );
}

function NewRequestDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [values, setValues] = useState({
    proposed_name: "",
    proposed_acronym: "",
    description: "",
    reference_number: "",
  });
  const create = useMutation({
    mutationFn: () => orgApi.createRequest(values),
    onError: (error) => {
      // Another tab or device already holds a blocking request: show it.
      if (isApiError(error, "accreditation_request_exists")) {
        void queryClient.invalidateQueries({ queryKey: ["my-accreditation-requests"] });
      }
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["my-accreditation-requests"] });
      setValues({ proposed_name: "", proposed_acronym: "", description: "", reference_number: "" });
      onClose();
    },
  });
  const fe = create.error instanceof ApiError ? create.error.fieldErrors : {};
  const set = (k: keyof typeof values) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setValues((v) => ({ ...v, [k]: e.target.value }));
  return (
    <Dialog
      open={open}
      onClose={onClose}
      busy={create.isPending}
      title="Request organization accreditation"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            onClick={() => create.mutate()}
            loading={create.isPending}
            disabled={!values.proposed_name.trim() || !values.reference_number.trim()}
          >
            Submit request
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {create.isError && !Object.keys(fe).length && (
          <Alert tone="error" live>
            {errorMessage(create.error)}
          </Alert>
        )}
        <Field label="Organization name" required error={fe.proposed_name}>
          {({ id, describedBy, invalid }) => (
            <Input
              id={id}
              value={values.proposed_name}
              onChange={set("proposed_name")}
              aria-describedby={describedBy}
              invalid={invalid}
              maxLength={200}
            />
          )}
        </Field>
        <Field label="Acronym" error={fe.proposed_acronym}>
          {({ id, describedBy, invalid }) => (
            <Input
              id={id}
              value={values.proposed_acronym}
              onChange={set("proposed_acronym")}
              aria-describedby={describedBy}
              invalid={invalid}
              maxLength={30}
            />
          )}
        </Field>
        <Field
          label="Accreditation reference number"
          required
          hint="The reference number issued by the university office."
          error={fe.reference_number}
        >
          {({ id, describedBy, invalid }) => (
            <Input
              id={id}
              value={values.reference_number}
              onChange={set("reference_number")}
              aria-describedby={describedBy}
              invalid={invalid}
              maxLength={100}
            />
          )}
        </Field>
        <Field label="Description" error={fe.description}>
          {({ id, describedBy, invalid }) => (
            <Textarea
              id={id}
              rows={3}
              value={values.description}
              onChange={set("description")}
              aria-describedby={describedBy}
              invalid={invalid}
            />
          )}
        </Field>
      </div>
    </Dialog>
  );
}

function WithdrawAccount() {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [word, setWord] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await authApi.withdrawAccount(password);
      setPassword("");
      await logout();
      navigate("/", { replace: true, state: { flash: "account-withdrawn" } });
    } catch (e) {
      setError(
        e instanceof ApiError && e.code === "validation_error"
          ? "Your password was not accepted."
          : errorMessage(e),
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel space-y-3 border-red-200 p-3.5 sm:p-5" aria-labelledby="withdraw-h">
      <h2 id="withdraw-h" className="flex items-center gap-2 font-semibold text-red-800">
        <Trash2 aria-hidden className="size-5" /> Withdraw account
      </h2>
      <p className="text-sm text-ink-700">
        Withdrawing removes your email, name, password and sessions. Answers to open surveys are withdrawn;
        closed surveys keep their frozen results without any link to you. You still cannot answer the same
        surveys again.
      </p>
      <Button variant="danger" size="sm" onClick={() => setOpen(true)}>
        Withdraw my account…
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        busy={busy}
        title="Withdraw your account permanently?"
        description="This cannot be undone."
        footer={
          <>
            <Button variant="secondary" onClick={() => setOpen(false)} disabled={busy}>
              Cancel
            </Button>
            <Button
              variant="danger"
              onClick={confirm}
              loading={busy}
              disabled={word !== "WITHDRAW" || !password}
            >
              Withdraw account
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          {error && (
            <Alert tone="error" live>
              {error}
            </Alert>
          )}
          <Field label="Password" required>
            {({ id, describedBy }) => (
              <Input
                id={id}
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                aria-describedby={describedBy}
              />
            )}
          </Field>
          <Field
            label={
              <>
                Type <span className="font-mono font-bold">WITHDRAW</span> to confirm
              </>
            }
            required
          >
            {({ id, describedBy }) => (
              <Input
                id={id}
                value={word}
                onChange={(e) => setWord(e.target.value)}
                aria-describedby={describedBy}
                autoComplete="off"
                spellCheck={false}
              />
            )}
          </Field>
        </div>
      </Dialog>
    </section>
  );
}
