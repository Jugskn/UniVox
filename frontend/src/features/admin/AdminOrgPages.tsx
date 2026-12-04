import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, UserPlus } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";

import { adminApi, asList } from "@/api/endpoints";
import type { AdminAccreditationRequest, AdminUser, Representative } from "@/api/types";
import { useAuth } from "@/auth/AuthProvider";
import { PageHeader } from "@/components/layout/DashboardShell";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Alert, EmptyState, ErrorState, PageLoader, Spinner } from "@/components/ui/Feedback";
import { formatDate, formatDateTime } from "@/lib/format";
import { FilterSelect, Pager, ReasonDialog, SearchBox, Table, Toolbar, cellClass, rowClass } from "./shared";

const REQ_TONE = { PENDING: "amber", APPROVED: "green", REJECTED: "red", WITHDRAWN: "gray" } as const;

export function AccreditationRequestsPage() {
  const { viewerKey, me } = useAuth();
  const queryClient = useQueryClient();
  const [status, setStatus] = useState("PENDING");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [action, setAction] = useState<{ kind: "approve" | "reject"; req: AdminAccreditationRequest } | null>(
    null,
  );
  const query = useQuery({
    queryKey: ["admin-accreditation", viewerKey, status, search, page],
    queryFn: () => adminApi.accreditationRequests({ status, search, page, page_size: 20 }),
    placeholderData: keepPreviousData,
  });
  const done = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-accreditation"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-count"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-orgs"] });
  };
  return (
    <>
      <PageHeader
        title="Accreditations"
        subtitle="Approve or reject organization accreditation requests. Approval does not grant creator access; assign creators on the organization page."
      />
      <Toolbar>
        <SearchBox
          label="Search name or reference"
          value={search}
          onChange={(v) => {
            setSearch(v);
            setPage(1);
          }}
        />
        <FilterSelect
          label="Status"
          value={status}
          onChange={(v) => {
            setStatus(v);
            setPage(1);
          }}
          options={[
            { value: "PENDING", label: "Pending" },
            { value: "APPROVED", label: "Approved" },
            { value: "REJECTED", label: "Rejected" },
            { value: "WITHDRAWN", label: "Withdrawn" },
            { value: "", label: "All" },
          ]}
        />
      </Toolbar>
      {query.isPending && <PageLoader />}
      {query.isError && <ErrorState error={query.error} onRetry={() => query.refetch()} />}
      {query.data && query.data.results.length === 0 && <EmptyState title="No requests" />}
      {query.data && query.data.results.length > 0 && (
        <Table
          caption="Accreditation requests"
          head={["Organization", "Reference", "Requested by", "Submitted", "Status", ""]}
        >
          {query.data.results.map((r) => (
            <tr key={r.id} className={rowClass}>
              <th scope="row" className={`${cellClass} font-medium`}>
                {r.proposed_name}{" "}
                {r.proposed_acronym && <span className="text-ink-500">({r.proposed_acronym})</span>}
                {r.description && <p className="text-xs font-normal text-ink-500">{r.description}</p>}
              </th>
              <td className={cellClass}>{r.reference_number}</td>
              <td className={`${cellClass} text-xs`}>{r.requested_by_email}</td>
              <td className={`${cellClass} text-xs text-ink-500`}>{formatDate(r.submitted_at)}</td>
              <td className={cellClass}>
                <Badge tone={REQ_TONE[r.status as keyof typeof REQ_TONE] ?? "gray"}>
                  {r.status === "WITHDRAWN" ? "withdrawn by requester" : r.status.toLowerCase()}
                </Badge>
                {r.status === "WITHDRAWN" && r.withdrawn_at && (
                  <p className="mt-1 text-xs text-ink-500">
                    Withdrawn {formatDate(r.withdrawn_at)}; no review needed.
                  </p>
                )}
                {r.decision_reason && <p className="mt-1 text-xs text-ink-500">{r.decision_reason}</p>}
              </td>
              <td className={cellClass}>
                {r.status === "PENDING" && (
                  <div className="flex gap-2">
                    {r.requested_by === me?.id ? (
                      <span className="text-xs text-ink-500">
                        Your own request: another administrator must review it.
                      </span>
                    ) : (
                      <>
                        <Button size="sm" onClick={() => setAction({ kind: "approve", req: r })}>
                          Approve<span className="sr-only"> {r.proposed_name}</span>
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => setAction({ kind: "reject", req: r })}
                        >
                          Reject<span className="sr-only"> {r.proposed_name}</span>
                        </Button>
                      </>
                    )}
                  </div>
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
          action?.kind === "approve"
            ? `Approve ${action.req.proposed_name}?`
            : `Reject ${action?.req.proposed_name ?? ""}?`
        }
        description={
          action?.kind === "approve"
            ? "The organization becomes accredited (or is re-accredited). Creator access is assigned separately."
            : "The requester sees the decision and your reason, not your identity."
        }
        confirmLabel={action?.kind === "approve" ? "Approve" : "Reject"}
        danger={action?.kind === "reject"}
        onConfirm={async (reason) => {
          if (!action) return;
          if (action.kind === "approve") await adminApi.approveRequest(action.req.id, reason);
          else await adminApi.rejectRequest(action.req.id, reason);
          done();
        }}
      />
    </>
  );
}

export function OrganizationsPage() {
  const { viewerKey } = useAuth();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const query = useQuery({
    queryKey: ["admin-orgs", viewerKey, search, status, page],
    queryFn: () => adminApi.organizations({ search, status, page, page_size: 20 }),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title="Organizations"
        subtitle="Organizations are created by approving accreditation requests."
      />
      <Toolbar>
        <SearchBox
          label="Search organizations"
          value={search}
          onChange={(v) => {
            setSearch(v);
            setPage(1);
          }}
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
            { value: "ACCREDITED", label: "Accredited" },
            { value: "REVOKED", label: "Revoked" },
          ]}
        />
      </Toolbar>
      {query.isPending && <PageLoader />}
      {query.isError && <ErrorState error={query.error} onRetry={() => query.refetch()} />}
      {query.data && query.data.results.length === 0 && <EmptyState title="No organizations" />}
      {query.data && query.data.results.length > 0 && (
        <Table
          caption="Organizations"
          head={["Organization", "Reference", "Accredited", "Creators", "Status"]}
        >
          {query.data.results.map((o) => (
            <tr key={o.id} className={rowClass}>
              <th scope="row" className={`${cellClass} font-medium`}>
                <Link to={`/admin/organizations/${o.id}`} className="hover:text-leaf-700 hover:underline">
                  {o.name}
                </Link>
                {o.acronym && <span className="text-ink-500"> ({o.acronym})</span>}
              </th>
              <td className={cellClass}>{o.accreditation_reference}</td>
              <td className={`${cellClass} text-xs text-ink-500`}>{formatDate(o.accredited_at)}</td>
              <td className={cellClass}>{o.active_creator_count}</td>
              <td className={cellClass}>
                <Badge tone={o.status === "ACCREDITED" ? "green" : "red"}>{o.status.toLowerCase()}</Badge>
              </td>
            </tr>
          ))}
        </Table>
      )}
      {query.data && <Pager page={page} count={query.data.count} pageSize={20} onPage={setPage} />}
    </>
  );
}

export function OrganizationDetailPage() {
  const { id = "" } = useParams();
  const { viewerKey, me } = useAuth();
  const queryClient = useQueryClient();
  const [revokeOpen, setRevokeOpen] = useState(false);
  const [assignOpen, setAssignOpen] = useState(false);
  const [ending, setEnding] = useState<Representative | null>(null);
  const [userSearch, setUserSearch] = useState("");
  const [picked, setPicked] = useState<AdminUser | null>(null);
  const org = useQuery({ queryKey: ["admin-org", viewerKey, id], queryFn: () => adminApi.organization(id) });
  const reps = useQuery({
    queryKey: ["admin-org-reps", viewerKey, id],
    queryFn: () => adminApi.orgRepresentatives(id),
  });
  const users = useQuery({
    queryKey: ["admin-users", viewerKey, "pick", userSearch],
    queryFn: () =>
      adminApi.users({ search: userSearch, is_active: true, email_verified: true, page_size: 8 }),
    enabled: assignOpen && userSearch.trim().length >= 2,
  });
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-org", viewerKey, id] });
    void queryClient.invalidateQueries({ queryKey: ["admin-org-reps", viewerKey, id] });
    void queryClient.invalidateQueries({ queryKey: ["admin-orgs"] });
  };
  if (org.isPending) return <PageLoader />;
  if (org.isError) return <ErrorState error={org.error} />;
  const o = org.data;
  const all = asList(reps.data);
  return (
    <>
      <Link
        to="/admin/organizations"
        className="mb-1 inline-flex min-h-10 items-center gap-1 text-sm text-ink-500 hover:text-ink-900"
      >
        <ArrowLeft aria-hidden className="size-4" /> Organizations
      </Link>
      <PageHeader
        title={o.name}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <Badge tone={o.status === "ACCREDITED" ? "green" : "red"}>{o.status.toLowerCase()}</Badge> Ref.{" "}
            {o.accreditation_reference} · accredited {formatDate(o.accredited_at)}
          </span>
        }
        actions={
          o.status === "ACCREDITED" && (
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                onClick={() => setAssignOpen(true)}
                icon={<UserPlus aria-hidden className="size-4" />}
              >
                Assign creator
              </Button>
              <Button size="sm" variant="danger" onClick={() => setRevokeOpen(true)}>
                Revoke accreditation
              </Button>
            </div>
          )
        }
      />
      {o.status === "REVOKED" && (
        <Alert tone="warning" className="mb-4" title="Accreditation revoked">
          {formatDateTime(o.revoked_at)} · {o.revoked_reason}
        </Alert>
      )}
      {o.description && <p className="mb-4 text-sm text-ink-700">{o.description}</p>}
      <h2 className="mb-2 font-display text-lg font-semibold">Creator assignments</h2>
      {reps.isPending && <Spinner />}
      {reps.isError && <ErrorState error={reps.error} />}
      {reps.data && all.length === 0 && <EmptyState title="No creators assigned" />}
      {all.length > 0 && (
        <Table caption="Creator assignments" head={["Account", "Role", "Since", "Ended", ""]}>
          {all.map((r) => (
            <tr key={r.id} className={rowClass}>
              <th scope="row" className={`${cellClass} font-medium`}>
                {r.user_email}
              </th>
              <td className={cellClass}>{r.role.toLowerCase()}</td>
              <td className={`${cellClass} text-xs`}>{formatDate(r.start_at)}</td>
              <td className={`${cellClass} text-xs`}>
                {r.end_at ? `${formatDate(r.end_at)} · ${r.end_reason}` : "Active"}
              </td>
              <td className={cellClass}>
                {r.is_active && (
                  <Button size="sm" variant="secondary" onClick={() => setEnding(r)}>
                    End<span className="sr-only"> assignment of {r.user_email}</span>
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}

      <ReasonDialog
        open={revokeOpen}
        onClose={() => setRevokeOpen(false)}
        title={`Revoke accreditation of ${o.name}?`}
        description="This takes effect immediately and in one step (D-032)."
        confirmLabel="Revoke accreditation"
        danger
        onConfirm={async (reason) => {
          await adminApi.revokeOrganization(o.id, reason);
          refresh();
        }}
      >
        <ul className="list-disc space-y-1 pl-5 text-sm text-ink-700">
          <li>Every active creator assignment ends (history is kept).</li>
          <li>
            Its active surveys close now; scheduled surveys return to draft and keep their schedule (D-034).
          </li>
          <li>Nothing is marked removed. Re-accreditation plus a new assignment allows publishing again.</li>
        </ul>
      </ReasonDialog>
      <ReasonDialog
        open={ending !== null}
        onClose={() => setEnding(null)}
        title={`End ${ending?.user_email ?? ""}'s creator access?`}
        description="They lose access to this organization's surveys and results immediately."
        confirmLabel="End assignment"
        danger
        onConfirm={async (reason) => {
          if (ending) await adminApi.endRepresentative(ending.id, reason);
          refresh();
        }}
      />
      <ReasonDialog
        open={assignOpen}
        onClose={() => {
          setAssignOpen(false);
          setPicked(null);
          setUserSearch("");
        }}
        title={`Assign a creator to ${o.name}`}
        description="The account must be verified and linked to an active membership record. You cannot assign yourself."
        confirmLabel={picked ? `Assign ${picked.email}` : "Pick an account first"}
        onConfirm={async (reason) => {
          if (!picked) throw new Error("Pick an account first.");
          await adminApi.assignCreator(o.id, picked.id, reason);
          setPicked(null);
          setUserSearch("");
          refresh();
        }}
      >
        <div className="space-y-2">
          <label htmlFor="pick-user" className="text-sm font-medium">
            Find account by email
          </label>
          <input
            id="pick-user"
            type="search"
            value={userSearch}
            onChange={(e) => setUserSearch(e.target.value)}
            className="block min-h-10 w-full rounded-xl border border-mist-200 px-3 text-sm"
            placeholder="name@cmu.edu.ph"
          />
          {users.isFetching && <Spinner />}
          {users.data && (
            <ul
              className="max-h-48 divide-y divide-mist-200 overflow-y-auto rounded-xl border border-mist-200"
              aria-label="Matching accounts"
            >
              {users.data.results.map((u) => (
                <li key={u.id}>
                  <button
                    type="button"
                    disabled={u.id === me?.id}
                    onClick={() => setPicked(u)}
                    aria-pressed={picked?.id === u.id}
                    className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-sm hover:bg-mist-50 disabled:opacity-50 aria-pressed:bg-emerald-50"
                  >
                    <span>{u.email}</span>
                    <span className="text-xs text-ink-500">{u.membership ? "member" : "no membership"}</span>
                  </button>
                </li>
              ))}
              {users.data.results.length === 0 && (
                <li className="px-3 py-2 text-sm text-ink-500">No matching verified accounts.</li>
              )}
            </ul>
          )}
        </div>
      </ReasonDialog>
    </>
  );
}
