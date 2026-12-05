import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Plus, Upload, UserCheck, Users, UserX } from "lucide-react";
import { useState } from "react";

import { adminApi } from "@/api/endpoints";
import { ApiError, errorMessage } from "@/api/errors";
import type { AdminUser, College, ImportResult, MembershipRecord } from "@/api/types";
import { useAuth } from "@/auth/AuthProvider";
import { MetricCard, PageHeader } from "@/components/layout/DashboardShell";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Alert, EmptyState, ErrorState, PageLoader } from "@/components/ui/Feedback";
import { Checkbox, Field, Input, Select } from "@/components/ui/Form";
import { formatDate, formatDateTime } from "@/lib/format";
import { FilterSelect, Pager, ReasonDialog, SearchBox, Table, Toolbar, cellClass, rowClass } from "./shared";

// --- Membership records -------------------------------------------------------------------

type MemberForm = {
  institutional_email: string;
  institutional_id: string;
  full_name: string;
  member_type: string;
  college: string;
  year_level: string;
  status: string;
};
const emptyMember: MemberForm = {
  institutional_email: "",
  institutional_id: "",
  full_name: "",
  member_type: "STUDENT",
  college: "",
  year_level: "1",
  status: "ACTIVE",
};

function MembershipDialog({
  record,
  colleges,
  onClose,
}: {
  record: MembershipRecord | "new";
  colleges: College[];
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const isNew = record === "new";
  const [f, setF] = useState<MemberForm>(() =>
    isNew
      ? { ...emptyMember, college: colleges[0]?.code ?? "" }
      : {
          institutional_email: record.institutional_email,
          institutional_id: record.institutional_id ?? "",
          full_name: record.full_name,
          member_type: record.member_type,
          college: String(record.college ?? ""),
          year_level: record.year_level != null ? String(record.year_level) : "",
          status: record.status ?? "ACTIVE",
        },
  );
  const save = useMutation({
    mutationFn: () => {
      const body = {
        ...(isNew ? { institutional_email: f.institutional_email.trim() } : {}),
        institutional_id: f.institutional_id.trim() || null,
        full_name: f.full_name.trim(),
        member_type: f.member_type,
        college: f.college,
        year_level: f.member_type === "STUDENT" ? Number(f.year_level) : null,
        status: f.status,
      } as unknown as Partial<MembershipRecord>;
      return isNew ? adminApi.createMembership(body) : adminApi.updateMembership(record.id, body);
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["admin-memberships"] });
      onClose();
    },
  });
  const fe = save.error instanceof ApiError ? save.error.fieldErrors : {};
  const set = (k: keyof MemberForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setF((p) => ({ ...p, [k]: e.target.value }));
  return (
    <Dialog
      open
      onClose={onClose}
      busy={save.isPending}
      title={isNew ? "Add membership record" : "Edit membership record"}
      description="Membership records decide eligibility. Use fictional data in development."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={save.isPending} onClick={() => save.mutate()}>
            Save
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        {save.isError && !Object.keys(fe).length && (
          <Alert tone="error" className="sm:col-span-2" live>
            {errorMessage(save.error)}
          </Alert>
        )}
        <Field
          label="Institutional email"
          required
          error={fe.institutional_email}
          hint={isNew ? undefined : "Cannot change."}
          className="sm:col-span-2"
        >
          {({ id, describedBy, invalid }) => (
            <Input
              id={id}
              type="email"
              disabled={!isNew}
              value={f.institutional_email}
              onChange={set("institutional_email")}
              aria-describedby={describedBy}
              invalid={invalid}
            />
          )}
        </Field>
        <Field label="Full name" required error={fe.full_name}>
          {({ id, describedBy, invalid }) => (
            <Input
              id={id}
              value={f.full_name}
              onChange={set("full_name")}
              aria-describedby={describedBy}
              invalid={invalid}
            />
          )}
        </Field>
        <Field label="University ID" error={fe.institutional_id}>
          {({ id, describedBy, invalid }) => (
            <Input
              id={id}
              value={f.institutional_id}
              onChange={set("institutional_id")}
              aria-describedby={describedBy}
              invalid={invalid}
            />
          )}
        </Field>
        <Field label="Member type" error={fe.member_type}>
          {({ id }) => (
            <Select id={id} value={f.member_type} onChange={set("member_type")}>
              <option value="STUDENT">Student</option>
              <option value="FACULTY">Faculty</option>
            </Select>
          )}
        </Field>
        <Field label="College" required error={fe.college}>
          {({ id, invalid }) => (
            <Select id={id} value={f.college} onChange={set("college")} invalid={invalid}>
              {colleges.map((c) => (
                <option key={c.id} value={c.code}>
                  {c.code} — {c.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {f.member_type === "STUDENT" && (
          <Field label="Year level" error={fe.year_level}>
            {({ id }) => (
              <Select id={id} value={f.year_level} onChange={set("year_level")}>
                {[1, 2, 3, 4, 5, 6].map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}
        <Field label="Status" error={fe.status}>
          {({ id }) => (
            <Select id={id} value={f.status} onChange={set("status")}>
              <option value="ACTIVE">Active</option>
              <option value="INACTIVE">Inactive</option>
            </Select>
          )}
        </Field>
      </div>
    </Dialog>
  );
}

const OUTCOME: Record<string, { label: string; tone: "green" | "blue" | "red" | "amber" | "gray" }> = {
  NEW: { label: "new", tone: "green" },
  UPDATE: { label: "update", tone: "blue" },
  INVALID: { label: "invalid", tone: "red" },
  CONFLICT: { label: "conflict", tone: "amber" },
};

const FIELD_LABEL: Record<string, string> = {
  institutional_id: "university ID",
  full_name: "name",
  member_type: "member type",
  college: "college",
  year_level: "year level",
  status: "status",
  institutional_email: "email",
  row: "row",
};

function rowDetail(r: ImportResult["rows"][number]): string {
  if (r.changes) {
    return Object.entries(r.changes)
      .map(([f, c]) => `${FIELD_LABEL[f] ?? f}: ${String(c.from ?? "—")} → ${String(c.to ?? "—")}`)
      .join("; ");
  }
  if (r.errors) {
    return Object.entries(r.errors)
      .map(([f, msgs]) => `${FIELD_LABEL[f] ?? f}: ${msgs.join(" ")}`)
      .join("; ");
  }
  return "";
}

async function downloadTemplate() {
  const text = await adminApi.membershipTemplate();
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = "univox-membership-template.csv";
  a.click();
  URL.revokeObjectURL(url);
}

/**
 * D-051: choose a file → preview (nothing saved) → confirm → summary. Confirmation re-sends
 * the same file with the preview's SHA-256; the server re-validates everything. Rows that
 * differ from stored records are applied only when "Also apply updates" is ticked.
 */
export function ImportDialog({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportResult | null>(null);
  const [summary, setSummary] = useState<ImportResult | null>(null);
  const [applyUpdates, setApplyUpdates] = useState(false);
  const template = useMutation({ mutationFn: downloadTemplate });
  const run = useMutation({
    mutationFn: (confirm: boolean) =>
      adminApi.importMemberships(file!, {
        dryRun: !confirm,
        applyUpdates: confirm && applyUpdates,
        expectedSha256: confirm ? preview?.sha256 : undefined,
      }),
    onSuccess: (r) => {
      if (r.dry_run) {
        setPreview(r);
        return;
      }
      setSummary(r);
      void queryClient.invalidateQueries({ queryKey: ["admin-memberships"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-membership-stats"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-membership-imports"] });
    },
  });
  const result = summary ?? preview;
  const skipped = preview ? preview.rejected + preview.conflicts : 0;
  const willWrite = preview ? preview.created + (applyUpdates ? preview.skipped_updates : 0) : 0;

  return (
    <Dialog
      open
      onClose={onClose}
      busy={run.isPending}
      title="Import membership records (CSV)"
      size="lg"
      footer={
        summary ? (
          <Button onClick={onClose}>Done</Button>
        ) : (
          <>
            <Button variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button
              variant="secondary"
              disabled={!file}
              loading={run.isPending && run.variables === false}
              onClick={() => run.mutate(false)}
            >
              Preview
            </Button>
            <Button
              disabled={!preview || willWrite === 0}
              loading={run.isPending && run.variables === true}
              onClick={() => run.mutate(true)}
            >
              Confirm import
            </Button>
          </>
        )
      }
    >
      <div className="space-y-4 text-sm">
        <div className="space-y-2 text-ink-700">
          <p>
            Columns: <code>institutional_email</code>, <code>full_name</code>, <code>member_type</code>{" "}
            (STUDENT or FACULTY), <code>college_code</code>; optional <code>institutional_id</code>,{" "}
            <code>year_level</code> (students 1–6, empty for faculty) and <code>status</code> (ACTIVE or
            INACTIVE). Save as UTF-8 CSV.
          </p>
          <p>
            Imports only add: new members are created and identical rows skipped. Nobody missing from the file
            is changed or deactivated, so a college&apos;s supplemental roster can be imported on its own.
            Rows that differ from a stored record are shown for review and applied only if you choose to.
            Members are recognised automatically once they verify their institutional email.
          </p>
          <Button
            size="sm"
            variant="ghost"
            loading={template.isPending}
            onClick={() => template.mutate()}
            icon={<Download aria-hidden className="size-4" />}
          >
            Download CSV template
          </Button>
          {template.isError && (
            <Alert tone="error" live>
              {errorMessage(template.error)}
            </Alert>
          )}
        </div>
        {!summary && (
          <input
            type="file"
            accept=".csv,text/csv"
            aria-label="CSV file"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setPreview(null);
              setApplyUpdates(false);
              run.reset();
            }}
            className="block text-sm"
          />
        )}
        {run.isError && (
          <Alert tone="error" live>
            {errorMessage(run.error)}
          </Alert>
        )}
        {result && (
          <div className="space-y-3" role="status">
            <p className="font-medium">
              {summary
                ? `Import complete: ${summary.total_rows} rows processed`
                : `Preview (nothing saved yet): ${result.total_rows} rows`}
            </p>
            <dl className="grid grid-cols-3 gap-2">
              {[
                ["New", result.created],
                [
                  summary ? "Updated" : "Differ from records",
                  summary ? summary.updated : result.skipped_updates,
                ],
                ["Unchanged", result.unchanged],
                ["Invalid", result.rejected],
                ["Conflicts", result.conflicts],
                ...(summary ? ([["Updates not applied", summary.skipped_updates]] as const) : []),
              ].map(([label, value]) => (
                <div key={label} className="rounded-lg border border-mist-200 px-2 py-1.5 sm:px-3 sm:py-2">
                  <dt className="text-xs text-ink-500">{label}</dt>
                  <dd className="text-lg font-semibold">{value}</dd>
                </div>
              ))}
            </dl>
            {result.rows.length > 0 && (
              <div className="max-h-64 overflow-auto rounded-lg border border-mist-200">
                <table className="w-full min-w-[28rem] text-left text-xs">
                  <caption className="sr-only">Row results</caption>
                  <thead className="sticky top-0 bg-mist-50">
                    <tr>
                      <th scope="col" className="px-2 py-1.5">
                        Row
                      </th>
                      <th scope="col" className="px-2 py-1.5">
                        Email
                      </th>
                      <th scope="col" className="px-2 py-1.5">
                        Result
                      </th>
                      <th scope="col" className="px-2 py-1.5">
                        Details
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-mist-200">
                    {result.rows.map((r) => (
                      <tr key={r.row}>
                        <td className="px-2 py-1.5 tabular-nums">{r.row}</td>
                        <td className="px-2 py-1.5 break-all">{r.institutional_email}</td>
                        <td className="px-2 py-1.5">
                          <Badge tone={OUTCOME[r.outcome]?.tone ?? "gray"}>
                            {OUTCOME[r.outcome]?.label ?? r.outcome}
                          </Badge>
                        </td>
                        <td className="px-2 py-1.5">{rowDetail(r)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {result.rows_truncated && (
              <p className="text-xs text-ink-500">Only the first {result.rows.length} rows are listed.</p>
            )}
            {preview && !summary && (
              <>
                {preview.skipped_updates > 0 && (
                  <Checkbox
                    label={`Also apply the ${preview.skipped_updates} proposed update${preview.skipped_updates === 1 ? "" : "s"} shown above`}
                    hint="Leave unticked to add new members only. Changed university IDs are never applied here; edit those records by hand."
                    checked={applyUpdates}
                    onChange={(e) => setApplyUpdates(e.target.checked)}
                  />
                )}
                {skipped > 0 && (
                  <Alert tone="warning">
                    {skipped} invalid or conflicting row{skipped === 1 ? "" : "s"} will be skipped. Fix them
                    in the file and import it again later; already imported rows are not duplicated.
                  </Alert>
                )}
                {willWrite === 0 && (
                  <p className="text-ink-500">Nothing to import: every valid row is already on record.</p>
                )}
              </>
            )}
          </div>
        )}
      </div>
    </Dialog>
  );
}

const REGISTRATION: Record<string, { label: string; tone: "green" | "amber" | "gray" | "red" }> = {
  REGISTERED: { label: "registered", tone: "green" },
  PENDING_VERIFICATION: { label: "awaiting email verification", tone: "amber" },
  ACCOUNT_INACTIVE: { label: "account inactive", tone: "red" },
  NOT_REGISTERED: { label: "not registered", tone: "gray" },
};

function RosterStats() {
  const { viewerKey } = useAuth();
  const stats = useQuery({
    queryKey: ["admin-membership-stats", viewerKey],
    queryFn: () => adminApi.membershipStats(),
  });
  if (stats.isError) return <ErrorState error={stats.error} onRetry={() => stats.refetch()} />;
  const s = stats.data;
  const v = (n: number | undefined) => (n === undefined ? "…" : n.toLocaleString());
  return (
    <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4" aria-busy={stats.isPending}>
      <MetricCard icon={<Users />} value={v(s?.total)} label="Membership records" tone="green" />
      <MetricCard icon={<UserCheck />} value={v(s?.registered)} label="Registered (verified)" tone="blue" />
      <MetricCard
        icon={<UserX />}
        value={v(s && s.not_registered + s.pending_verification)}
        label="Not yet registered"
        tone="amber"
      />
      <MetricCard
        icon={<Users />}
        value={s ? `${s.active.toLocaleString()} / ${s.inactive.toLocaleString()}` : "…"}
        label="Active / inactive"
        tone="violet"
      />
    </div>
  );
}

function ImportHistory() {
  const { viewerKey } = useAuth();
  const history = useQuery({
    queryKey: ["admin-membership-imports", viewerKey],
    queryFn: () => adminApi.auditEvents({ action: "membership.import_applied", page_size: 5 }),
  });
  return (
    <section className="panel mt-6 p-4" aria-labelledby="import-history-h">
      <h2 id="import-history-h" className="font-semibold">
        Recent imports
      </h2>
      {history.isPending && <PageLoader label="Loading import history" />}
      {history.isError && <ErrorState error={history.error} onRetry={() => history.refetch()} />}
      {history.data && history.data.results.length === 0 && (
        <p className="mt-2 text-sm text-ink-500">No imports yet.</p>
      )}
      {history.data && history.data.results.length > 0 && (
        <ul className="mt-2 divide-y divide-mist-200 text-sm">
          {history.data.results.map((e) => {
            const p = (e.payload ?? {}) as Record<string, number | string | boolean | undefined>;
            return (
              <li key={e.id} className="flex flex-wrap justify-between gap-2 py-2">
                <span>
                  {formatDateTime(e.occurred_at)}
                  {p.outcome === "applied_with_skips" && " · some rows skipped"}
                </span>
                <span className="text-ink-700">
                  {p.created ?? 0} new · {p.updated ?? 0} updated · {p.unchanged ?? 0} unchanged ·{" "}
                  {Number(p.rejected ?? 0) + Number(p.conflicts ?? 0)} skipped
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

export function MembershipsPage() {
  const { viewerKey } = useAuth();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [memberType, setMemberType] = useState("");
  const [status, setStatus] = useState("");
  const [college, setCollege] = useState("");
  const [registration, setRegistration] = useState("");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<MembershipRecord | "new" | null>(null);
  const [importing, setImporting] = useState(false);
  const [deleting, setDeleting] = useState<MembershipRecord | null>(null);
  const colleges = useQuery({
    queryKey: ["admin-colleges", viewerKey, "all"],
    queryFn: () => adminApi.colleges({ page_size: 100 }),
  });
  const query = useQuery({
    queryKey: ["admin-memberships", viewerKey, search, memberType, status, college, registration, page],
    queryFn: () =>
      adminApi.memberships({
        search,
        member_type: memberType,
        status,
        college,
        registration,
        page,
        page_size: 20,
      }),
    placeholderData: keepPreviousData,
  });
  const del = useMutation({
    mutationFn: (id: string) => adminApi.deleteMembership(id),
    onSuccess: () => {
      setDeleting(null);
      void queryClient.invalidateQueries({ queryKey: ["admin-memberships"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-membership-stats"] });
    },
  });
  const collegeList = colleges.data?.results ?? [];
  return (
    <>
      <PageHeader
        title="Membership records"
        subtitle="The authoritative source for eligibility: member type, college and year level. Members are recognised automatically when they verify their institutional email."
        actions={
          <div className="flex gap-2">
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setImporting(true)}
              icon={<Upload aria-hidden className="size-4" />}
            >
              Import CSV
            </Button>
            <Button
              size="sm"
              onClick={() => setEditing("new")}
              icon={<Plus aria-hidden className="size-4" />}
            >
              Add record
            </Button>
          </div>
        }
      />
      <RosterStats />
      <Toolbar>
        <SearchBox
          label="Search email, name or ID"
          value={search}
          onChange={(v) => {
            setSearch(v);
            setPage(1);
          }}
        />
        <FilterSelect
          label="Member type"
          value={memberType}
          onChange={(v) => {
            setMemberType(v);
            setPage(1);
          }}
          options={[
            { value: "", label: "All types" },
            { value: "STUDENT", label: "Students" },
            { value: "FACULTY", label: "Faculty" },
          ]}
        />
        <FilterSelect
          label="College"
          value={college}
          onChange={(v) => {
            setCollege(v);
            setPage(1);
          }}
          options={[
            { value: "", label: "All colleges" },
            ...collegeList.map((c) => ({ value: c.code, label: c.code })),
          ]}
        />
        <FilterSelect
          label="Status"
          value={status}
          onChange={(v) => {
            setStatus(v);
            setPage(1);
          }}
          options={[
            { value: "", label: "Any status" },
            { value: "ACTIVE", label: "Active" },
            { value: "INACTIVE", label: "Inactive" },
          ]}
        />
        <FilterSelect
          label="Registration"
          value={registration}
          onChange={(v) => {
            setRegistration(v);
            setPage(1);
          }}
          options={[
            { value: "", label: "Any registration" },
            { value: "REGISTERED", label: "Registered" },
            { value: "NOT_REGISTERED", label: "Not registered" },
            { value: "PENDING_VERIFICATION", label: "Awaiting verification" },
            { value: "ACCOUNT_INACTIVE", label: "Account inactive" },
          ]}
        />
      </Toolbar>
      {query.isPending && <PageLoader />}
      {query.isError && <ErrorState error={query.error} onRetry={() => query.refetch()} />}
      {query.data && query.data.results.length === 0 && (
        <EmptyState title="No records">
          Import a roster CSV or add a record, or change the filters.
        </EmptyState>
      )}
      {query.data && query.data.results.length > 0 && (
        <Table
          caption="Membership records"
          head={["Name", "Email", "Type", "College", "Year", "Status", "Registration", ""]}
        >
          {query.data.results.map((m) => (
            <tr key={m.id} className={rowClass}>
              <th scope="row" className={`${cellClass} font-medium`}>
                {m.full_name}
              </th>
              <td className={`${cellClass} text-xs wrap-break-word`}>{m.institutional_email}</td>
              <td className={cellClass}>{m.member_type.toLowerCase()}</td>
              <td className={cellClass}>{String(m.college)}</td>
              <td className={cellClass}>{m.year_level ?? "—"}</td>
              <td className={cellClass}>
                <Badge tone={m.status === "ACTIVE" ? "green" : "gray"}>
                  {(m.status ?? "").toLowerCase()}
                </Badge>
              </td>
              <td className={cellClass}>
                <Badge tone={REGISTRATION[m.registration_status]?.tone ?? "gray"}>
                  {REGISTRATION[m.registration_status]?.label ?? m.registration_status}
                </Badge>
              </td>
              <td className={cellClass}>
                <div className="flex gap-1">
                  <Button size="sm" variant="ghost" onClick={() => setEditing(m)}>
                    Edit<span className="sr-only"> {m.full_name}</span>
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setDeleting(m)}>
                    Delete<span className="sr-only"> {m.full_name}</span>
                  </Button>
                </div>
              </td>
            </tr>
          ))}
        </Table>
      )}
      {query.data && <Pager page={page} count={query.data.count} pageSize={20} onPage={setPage} />}
      <ImportHistory />
      {editing && (
        <MembershipDialog record={editing} colleges={collegeList} onClose={() => setEditing(null)} />
      )}
      {importing && <ImportDialog onClose={() => setImporting(false)} />}
      <Dialog
        open={deleting !== null}
        onClose={() => setDeleting(null)}
        busy={del.isPending}
        title="Delete this membership record?"
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setDeleting(null)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={del.isPending}
              onClick={() => deleting && del.mutate(deleting.id)}
            >
              Delete
            </Button>
          </>
        }
      >
        <p className="text-sm">
          {deleting?.full_name} ({deleting?.institutional_email}) loses eligibility for surveys. Consider
          marking the record inactive instead.
        </p>
        {del.isError && (
          <Alert tone="error" className="mt-3" live>
            {errorMessage(del.error)}
          </Alert>
        )}
      </Dialog>
    </>
  );
}

// --- Colleges -----------------------------------------------------------------------------

export function CollegesPage() {
  const { viewerKey } = useAuth();
  const queryClient = useQueryClient();
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const list = useQuery({
    queryKey: ["admin-colleges", viewerKey, "page"],
    queryFn: () => adminApi.colleges({ page_size: 100, ordering: "code" }),
  });
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["admin-colleges"] });
  const create = useMutation({
    mutationFn: () => adminApi.createCollege({ code: code.trim(), name: name.trim() }),
    onSuccess: () => {
      setCode("");
      setName("");
      void invalidate();
    },
  });
  const toggle = useMutation({
    mutationFn: (c: College) => adminApi.updateCollege(c.id, { is_active: !c.is_active }),
    onSuccess: () => void invalidate(),
  });
  const del = useMutation({
    mutationFn: (c: College) => adminApi.deleteCollege(c.id),
    onSuccess: () => void invalidate(),
  });
  const fe = create.error instanceof ApiError ? create.error.fieldErrors : {};
  return (
    <>
      <PageHeader
        title="Colleges"
        subtitle="Reference list used by membership records and survey eligibility."
      />
      <form
        className="panel mb-4 grid grid-cols-[6.5rem_minmax(0,1fr)] items-end gap-3 p-3 *:last:col-span-2 sm:flex sm:flex-wrap sm:p-4"
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate();
        }}
      >
        <Field label="Code" error={fe.code}>
          {({ id, describedBy, invalid }) => (
            <Input
              id={id}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              maxLength={20}
              aria-describedby={describedBy}
              invalid={invalid}
              className="sm:w-32"
            />
          )}
        </Field>
        <Field label="Name" error={fe.name} className="min-w-0 sm:min-w-60 sm:flex-1">
          {({ id, describedBy, invalid }) => (
            <Input
              id={id}
              value={name}
              onChange={(e) => setName(e.target.value)}
              aria-describedby={describedBy}
              invalid={invalid}
            />
          )}
        </Field>
        <Button type="submit" loading={create.isPending} disabled={!code.trim() || !name.trim()}>
          Add college
        </Button>
      </form>
      {(create.isError && !Object.keys(fe).length) || toggle.isError || del.isError ? (
        <Alert tone="error" className="mb-3" live>
          {errorMessage(create.error ?? toggle.error ?? del.error)}
        </Alert>
      ) : null}
      {list.isPending && <PageLoader />}
      {list.isError && <ErrorState error={list.error} />}
      {list.data && (
        <Table caption="Colleges" head={["Code", "Name", "Status", ""]}>
          {list.data.results.map((c) => (
            <tr key={c.id} className={rowClass}>
              <th scope="row" className={`${cellClass} font-medium`}>
                {c.code}
              </th>
              <td className={cellClass}>{c.name}</td>
              <td className={cellClass}>
                <Badge tone={c.is_active ? "green" : "gray"}>{c.is_active ? "active" : "inactive"}</Badge>
              </td>
              <td className={cellClass}>
                <div className="flex gap-1">
                  <Button size="sm" variant="ghost" onClick={() => toggle.mutate(c)}>
                    {c.is_active ? "Deactivate" : "Activate"}
                    <span className="sr-only"> {c.code}</span>
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => del.mutate(c)}>
                    Delete<span className="sr-only"> {c.code}</span>
                  </Button>
                </div>
              </td>
            </tr>
          ))}
        </Table>
      )}
      <p className="mt-2 text-xs text-ink-500">
        A college still used by records or surveys cannot be deleted; deactivate it instead.
      </p>
    </>
  );
}

// --- Accounts -----------------------------------------------------------------------------

export function UsersPage() {
  const { viewerKey, me } = useAuth();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [adminsOnly, setAdminsOnly] = useState(false);
  const [page, setPage] = useState(1);
  const [action, setAction] = useState<{ kind: "grant" | "revoke"; user: AdminUser } | null>(null);
  const query = useQuery({
    queryKey: ["admin-users", viewerKey, search, adminsOnly, page],
    queryFn: () =>
      adminApi.users({ search, is_administrator: adminsOnly ? true : undefined, page, page_size: 20 }),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title="Users"
        subtitle="Registered accounts. Roles come from membership records, creator assignments and the administrator grant."
      />
      <Toolbar>
        <SearchBox
          label="Search email or name"
          value={search}
          onChange={(v) => {
            setSearch(v);
            setPage(1);
          }}
        />
        <Checkbox
          label="Administrators only"
          checked={adminsOnly}
          onChange={(e) => {
            setAdminsOnly(e.target.checked);
            setPage(1);
          }}
          className="pb-2"
        />
      </Toolbar>
      {query.isPending && <PageLoader />}
      {query.isError && <ErrorState error={query.error} onRetry={() => query.refetch()} />}
      {query.data && query.data.results.length === 0 && <EmptyState title="No accounts" />}
      {query.data && query.data.results.length > 0 && (
        <Table caption="Accounts" head={["Account", "Roles", "Joined", "State", ""]}>
          {query.data.results.map((u) => (
            <tr key={u.id} className={rowClass}>
              <th scope="row" className={`${cellClass} font-medium`}>
                {u.email || "(withdrawn account)"}
                <p className="text-xs font-normal text-ink-500">{u.display_name}</p>
              </th>
              <td className={cellClass}>
                <div className="flex flex-wrap gap-1">
                  {u.roles.map((r) => (
                    <Badge key={r} tone={r === "ADMINISTRATOR" ? "violet" : "green"}>
                      {r.toLowerCase().replace("_", " ")}
                    </Badge>
                  ))}
                </div>
              </td>
              <td className={`${cellClass} text-xs`}>{formatDate(u.date_joined)}</td>
              <td className={`${cellClass} text-xs`}>
                {u.withdrawn_at
                  ? "withdrawn"
                  : u.is_active
                    ? u.email_verified
                      ? "verified"
                      : "unverified"
                    : "inactive"}
              </td>
              <td className={cellClass}>
                {u.is_active && u.email_verified && u.id !== me?.id && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => setAction({ kind: u.is_administrator ? "revoke" : "grant", user: u })}
                  >
                    {u.is_administrator ? "Revoke admin" : "Make admin"}
                    <span className="sr-only"> for {u.email}</span>
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
      {query.data && <Pager page={page} count={query.data.count} pageSize={20} onPage={setPage} />}
      <ReasonDialog
        open={action !== null}
        onClose={() => setAction(null)}
        title={
          action?.kind === "grant"
            ? `Grant administrator role to ${action.user.email}?`
            : `Revoke administrator role from ${action?.user.email ?? ""}?`
        }
        description={
          action?.kind === "grant"
            ? "Administrators can manage memberships, organizations, surveys and moderation."
            : "The last administrator cannot be revoked."
        }
        confirmLabel={action?.kind === "grant" ? "Grant role" : "Revoke role"}
        danger={action?.kind === "revoke"}
        onConfirm={async (reason) => {
          if (!action) return;
          if (action.kind === "grant") await adminApi.grantAdmin(action.user.id, reason);
          else await adminApi.revokeAdmin(action.user.id, reason);
          await queryClient.invalidateQueries({ queryKey: ["admin-users"] });
        }}
      />
    </>
  );
}
