import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Upload } from "lucide-react";
import { useState } from "react";

import { adminApi } from "@/api/endpoints";
import { ApiError, errorMessage } from "@/api/errors";
import type { AdminUser, College, ImportResult, MembershipRecord } from "@/api/types";
import { useAuth } from "@/auth/AuthProvider";
import { PageHeader } from "@/components/layout/DashboardShell";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Dialog } from "@/components/ui/Dialog";
import { Alert, EmptyState, ErrorState, PageLoader } from "@/components/ui/Feedback";
import { Checkbox, Field, Input, Select } from "@/components/ui/Form";
import { formatDate } from "@/lib/format";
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

function ImportDialog({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const run = useMutation({
    mutationFn: (dryRun: boolean) => adminApi.importMemberships(file!, dryRun),
    onSuccess: (r) => {
      setResult(r);
      if (!r.dry_run) void queryClient.invalidateQueries({ queryKey: ["admin-memberships"] });
    },
  });
  return (
    <Dialog
      open
      onClose={onClose}
      busy={run.isPending}
      title="Import membership records (CSV)"
      description="Columns: institutional_email, full_name, member_type, college_code; optional institutional_id, year_level, status. Upsert by email. Check with a dry run first."
      size="lg"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Close
          </Button>
          <Button
            variant="secondary"
            disabled={!file}
            loading={run.isPending && run.variables === true}
            onClick={() => run.mutate(true)}
          >
            Dry run
          </Button>
          <Button
            disabled={!file || !result?.dry_run || result.rejected > 0}
            loading={run.isPending && run.variables === false}
            onClick={() => run.mutate(false)}
          >
            Apply import
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <input
          type="file"
          accept=".csv,text/csv"
          aria-label="CSV file"
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            setResult(null);
          }}
          className="block text-sm"
        />
        {run.isError && (
          <Alert tone="error" live>
            {errorMessage(run.error)}
          </Alert>
        )}
        {result && (
          <div className="space-y-2 text-sm" role="status">
            <p className="font-medium">
              {result.dry_run ? "Dry run (nothing saved)" : "Import applied"}: {result.total_rows} rows
            </p>
            <p>
              Created {result.created} · Updated {result.updated} · Unchanged {result.unchanged} · Rejected{" "}
              {result.rejected}
            </p>
            {result.errors.length > 0 && (
              <ul className="max-h-48 list-disc overflow-y-auto pl-5 text-red-800">
                {(result.errors as { row?: number; institutional_email?: string; errors?: unknown }[]).map(
                  (e, i) => (
                    <li key={i}>
                      Row {e.row}: {e.institutional_email} — {JSON.stringify(e.errors)}
                    </li>
                  ),
                )}
              </ul>
            )}
            {result.dry_run && result.rejected > 0 && (
              <p className="text-amber-800">Fix rejected rows before applying, or they will be skipped.</p>
            )}
          </div>
        )}
      </div>
    </Dialog>
  );
}

export function MembershipsPage() {
  const { viewerKey } = useAuth();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [memberType, setMemberType] = useState("");
  const [status, setStatus] = useState("");
  const [college, setCollege] = useState("");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<MembershipRecord | "new" | null>(null);
  const [importing, setImporting] = useState(false);
  const [deleting, setDeleting] = useState<MembershipRecord | null>(null);
  const colleges = useQuery({
    queryKey: ["admin-colleges", viewerKey, "all"],
    queryFn: () => adminApi.colleges({ page_size: 100 }),
  });
  const query = useQuery({
    queryKey: ["admin-memberships", viewerKey, search, memberType, status, college, page],
    queryFn: () =>
      adminApi.memberships({ search, member_type: memberType, status, college, page, page_size: 20 }),
    placeholderData: keepPreviousData,
  });
  const del = useMutation({
    mutationFn: (id: string) => adminApi.deleteMembership(id),
    onSuccess: () => {
      setDeleting(null);
      void queryClient.invalidateQueries({ queryKey: ["admin-memberships"] });
    },
  });
  const collegeList = colleges.data?.results ?? [];
  return (
    <>
      <PageHeader
        title="Membership records"
        subtitle="The authoritative source for eligibility: member type, college and year level."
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
      </Toolbar>
      {query.isPending && <PageLoader />}
      {query.isError && <ErrorState error={query.error} onRetry={() => query.refetch()} />}
      {query.data && query.data.results.length === 0 && <EmptyState title="No records" />}
      {query.data && query.data.results.length > 0 && (
        <Table caption="Membership records" head={["Name", "Email", "Type", "College", "Year", "Status", ""]}>
          {query.data.results.map((m) => (
            <tr key={m.id} className={rowClass}>
              <th scope="row" className={`${cellClass} font-medium`}>
                {m.full_name}
              </th>
              <td className={`${cellClass} text-xs`}>
                {m.institutional_email}
                {m.linked_account ? (
                  <Badge tone="green" className="ml-2">
                    linked
                  </Badge>
                ) : null}
              </td>
              <td className={cellClass}>{m.member_type.toLowerCase()}</td>
              <td className={cellClass}>{String(m.college)}</td>
              <td className={cellClass}>{m.year_level ?? "—"}</td>
              <td className={cellClass}>
                <Badge tone={m.status === "ACTIVE" ? "green" : "gray"}>
                  {(m.status ?? "").toLowerCase()}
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
        className="panel mb-4 flex flex-wrap items-end gap-3 p-4"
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
              className="w-32"
            />
          )}
        </Field>
        <Field label="Name" error={fe.name} className="min-w-60 flex-1">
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
