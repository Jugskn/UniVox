/**
 * Survey discovery with the backend's real parameters: search, status (repeatable),
 * language, ordering and pagination. No demographic filters exist or are invented.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useId, useState } from "react";
import { useSearchParams } from "react-router";

import { surveysApi } from "@/api/endpoints";
import { useAuth } from "@/auth/AuthProvider";
import { Button } from "@/components/ui/Button";
import { EmptyState, ErrorState, PageLoader } from "@/components/ui/Feedback";
import { cn } from "@/lib/format";
import { SurveyTile } from "./SurveyCards";

const STATUSES = [
  { value: "ACTIVE", label: "Open" },
  { value: "SCHEDULED", label: "Upcoming" },
  { value: "CLOSED", label: "Closed" },
];
const ORDERINGS = [
  { value: "", label: "Start date" },
  { value: "-starts_at", label: "Newest start first" },
  { value: "ends_at", label: "Closing soonest" },
  { value: "title", label: "Title A–Z" },
];
const PAGE_SIZE = 12;

export function BrowsePage() {
  const { viewerKey } = useAuth();
  const [params, setParams] = useSearchParams();
  const search = params.get("search") ?? "";
  const statuses = params.getAll("status");
  const language = params.get("language") ?? "";
  const ordering = params.get("ordering") ?? "";
  const page = Math.max(1, Number(params.get("page") ?? 1) || 1);
  const [draft, setDraft] = useState(search);
  const [lastSearch, setLastSearch] = useState(search);
  if (lastSearch !== search) {
    setLastSearch(search);
    setDraft(search);
  }
  const ids = { search: useId(), lang: useId(), order: useId() };

  const query = useQuery({
    queryKey: ["surveys", "browse", viewerKey, search, statuses.join(","), language, ordering, page],
    queryFn: ({ signal }) =>
      surveysApi.list(
        { search, status: statuses, language, ordering, page, page_size: PAGE_SIZE },
        { signal },
      ),
    placeholderData: keepPreviousData,
  });

  function update(changes: Record<string, string | string[] | null>) {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      next.delete(k);
      if (Array.isArray(v)) v.forEach((x) => next.append(k, x));
      else if (v) next.set(k, v);
    }
    if (!("page" in changes)) next.delete("page");
    setParams(next, { replace: true });
  }

  const totalPages = query.data ? Math.max(1, Math.ceil(query.data.count / PAGE_SIZE)) : 1;
  const control =
    "min-h-11 rounded-xl border border-white/20 bg-forest-950/50 px-3 text-sm text-white focus:border-leaf-400 focus:outline-none";

  return (
    <div className="mx-auto max-w-6xl px-3 py-4 sm:px-6 sm:py-8">
      <h1 className="font-display text-xl font-semibold sm:text-2xl">Browse surveys</h1>
      <p className="mt-1 text-sm text-white/75">Search by title, description or organization.</p>

      <form
        className="glass mt-3 grid grid-cols-2 gap-2 rounded-2xl p-3 sm:mt-6 sm:gap-3 sm:p-4 md:grid-cols-[1fr_auto_auto]"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          update({ search: draft.trim() || null });
        }}
      >
        <div className="col-span-2 flex gap-2 md:col-span-1">
          <label htmlFor={ids.search} className="sr-only">
            Search surveys
          </label>
          <input
            id={ids.search}
            type="search"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Search surveys"
            className={cn(control, "w-full min-w-0 placeholder:text-white/50")}
            maxLength={200}
          />
          <Button type="submit" variant="primary" icon={<Search aria-hidden className="size-4" />}>
            Search
          </Button>
        </div>
        <div className="col-span-1 max-[22.5rem]:col-span-2 md:col-span-1">
          <label htmlFor={ids.lang} className="sr-only">
            Language
          </label>
          <select
            id={ids.lang}
            className={cn(control, "w-full")}
            value={language}
            onChange={(e) => update({ language: e.target.value || null })}
          >
            <option value="">Any language</option>
            <option value="en">English</option>
            <option value="fil">Filipino</option>
            <option value="ceb">Cebuano</option>
          </select>
        </div>
        <div className="col-span-1 max-[22.5rem]:col-span-2 md:col-span-1">
          <label htmlFor={ids.order} className="sr-only">
            Sort by
          </label>
          <select
            id={ids.order}
            className={cn(control, "w-full")}
            value={ordering}
            onChange={(e) => update({ ordering: e.target.value || null })}
          >
            {ORDERINGS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </div>
        <fieldset className="col-span-2 flex flex-wrap items-center gap-2 md:col-span-3">
          <legend className="sr-only">Status</legend>
          {STATUSES.map((s) => {
            const on = statuses.includes(s.value);
            return (
              <button
                key={s.value}
                type="button"
                aria-pressed={on}
                onClick={() =>
                  update({ status: on ? statuses.filter((x) => x !== s.value) : [...statuses, s.value] })
                }
                className={cn(
                  "min-h-9 rounded-full border px-3.5 text-sm",
                  on
                    ? "border-leaf-400 bg-leaf-500/25 text-white"
                    : "border-white/20 text-white/80 hover:bg-white/10",
                )}
              >
                {s.label}
              </button>
            );
          })}
          {(search || statuses.length > 0 || language || ordering) && (
            <button
              type="button"
              className="ml-auto text-sm text-leaf-300 underline"
              onClick={() => setParams(new URLSearchParams(), { replace: true })}
            >
              Clear filters
            </button>
          )}
        </fieldset>
      </form>

      <div className="mt-4 sm:mt-6" aria-live="polite" aria-busy={query.isFetching}>
        {query.isPending && <PageLoader label="Loading surveys" />}
        {query.isError && <ErrorState dark error={query.error} onRetry={() => query.refetch()} />}
        {query.data && (
          <>
            <p className="mb-3 text-sm text-white/70">
              {query.data.count} survey{query.data.count === 1 ? "" : "s"} found
            </p>
            {query.data.results.length === 0 ? (
              <EmptyState dark title="No surveys match">
                Try a different search or remove filters.
              </EmptyState>
            ) : (
              <ul className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 sm:gap-4 lg:grid-cols-3">
                {query.data.results.map((s) => (
                  <li key={s.id} className="flex">
                    <SurveyTile survey={s} />
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>

      {query.data && totalPages > 1 && (
        <nav aria-label="Pagination" className="mt-6 flex items-center justify-center gap-3 text-sm">
          <Button
            variant="glass"
            size="sm"
            disabled={page <= 1}
            onClick={() => update({ page: String(page - 1) })}
          >
            Previous
          </Button>
          <span>
            Page {page} of {totalPages}
          </span>
          <Button
            variant="glass"
            size="sm"
            disabled={page >= totalPages}
            onClick={() => update({ page: String(page + 1) })}
          >
            Next
          </Button>
        </nav>
      )}
    </div>
  );
}
