/**
 * Landing page: a single focused survey carousel, nothing else to scroll (CLAUDE.md visual
 * contract). Open and upcoming surveys, most recently published first, so the newest one is
 * centred on arrival; the API decides what each viewer may discover. The visitor stays on
 * the same survey when the list is refreshed underneath them (D-055).
 */
import { useQuery } from "@tanstack/react-query";
import { Compass } from "lucide-react";
import { useState } from "react";

import { surveysApi } from "@/api/endpoints";
import { useAuth } from "@/auth/AuthProvider";
import { ButtonLink } from "@/components/ui/Button";
import { WavingHand } from "@/components/ui/WavingHand";
import { EmptyState, ErrorState, PageLoader } from "@/components/ui/Feedback";
import { Carousel } from "./Carousel";
import { ActiveSurveyCard, PeekSurveyCard, SideSurveyCard } from "./SurveyCards";

export function HomePage() {
  const { me, viewerKey } = useAuth();
  const query = useQuery({
    queryKey: ["surveys", "carousel", viewerKey],
    queryFn: ({ signal }) =>
      surveysApi.list(
        { status: ["ACTIVE", "SCHEDULED"], ordering: "-published_at", page_size: 20 },
        { signal },
      ),
  });
  const items = query.data?.results ?? [];
  // The current survey is remembered by id, not position: a newly published one is inserted
  // in front without moving the view. Its last position is the fallback if it disappears.
  const [current, setCurrent] = useState<{ id: string; index: number } | null>(null);
  const found = current ? items.findIndex((s) => s.id === current.id) : -1;
  const index = found >= 0 ? found : Math.max(0, Math.min(current?.index ?? 0, items.length - 1));
  const shown = items[index];
  // Pin only once the list is fresh, so a cached list does not decide what "newest" is.
  if (shown && !query.isFetching && (current?.id !== shown.id || current.index !== index)) {
    setCurrent({ id: shown.id, index });
  }
  const select = (next: number) => {
    const survey = items[next];
    if (survey) setCurrent({ id: survey.id, index: next });
  };
  const firstName = (me?.display_name || "").split(/\s+/)[0];

  return (
    <div className="mx-auto flex max-w-6xl flex-col px-4 2xl:max-w-7xl pt-4 pb-5 sm:px-6 sm:pt-8 sm:pb-10">
      <div className="mb-2 text-center sm:mb-7">
        {me ? (
          <>
            <div className="flex items-center justify-center gap-[0.3em] font-display text-xl font-semibold sm:text-3xl">
              <h1>Hi{firstName ? `, ${firstName}` : ""}!</h1>
              <WavingHand />
            </div>
            <p className="mt-1 text-sm text-white/75">Explore and participate in campus surveys.</p>
          </>
        ) : (
          <>
            <h1 className="font-display text-xl font-semibold sm:text-3xl">
              <span className="sr-only">UniVox — </span>Your Campus. Your Voice.
            </h1>
            <p className="mt-1 text-sm text-white/75">
              Browse campus surveys from accredited organizations. Sign in to take part.
            </p>
          </>
        )}
      </div>

      {query.isPending && <PageLoader label="Loading surveys" />}
      {query.isError && <ErrorState dark error={query.error} onRetry={() => query.refetch()} />}
      {query.isSuccess && items.length === 0 && (
        <EmptyState
          dark
          icon={<Compass className="size-8" aria-hidden />}
          title="No open surveys right now"
          action={
            <ButtonLink to="/browse" variant="glass">
              Browse past surveys
            </ButtonLink>
          }
        >
          New surveys from accredited organizations will appear here when they open.
        </EmptyState>
      )}
      {items.length > 0 && (
        <Carousel
          items={items}
          label="Open and upcoming surveys"
          index={index}
          onIndexChange={select}
          getKey={(s) => s.id}
          getTitle={(s) => s.title}
          renderActive={(s) => <ActiveSurveyCard survey={s} />}
          renderSide={(s) => <SideSurveyCard survey={s} />}
          renderPeek={(s) => <PeekSurveyCard survey={s} />}
        />
      )}
    </div>
  );
}
