/**
 * Landing page: a single focused survey carousel, nothing else to scroll (CLAUDE.md visual
 * contract). Open and upcoming surveys in the API's approved default order (chronological
 * by start, oldest first); the API decides what each viewer may discover.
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
  const [index, setIndex] = useState(0);
  const query = useQuery({
    queryKey: ["surveys", "carousel", viewerKey],
    queryFn: ({ signal }) => surveysApi.list({ status: ["ACTIVE", "SCHEDULED"], page_size: 20 }, { signal }),
  });
  const items = query.data?.results ?? [];
  const safeIndex = items.length ? Math.min(index, items.length - 1) : 0;
  const firstName = (me?.display_name || "").split(/\s+/)[0];

  return (
    <div className="mx-auto flex max-w-6xl flex-col px-4 pt-6 pb-10 sm:px-6 sm:pt-10">
      <div className="mb-6 text-center sm:mb-8">
        {me ? (
          <>
            <div className="flex items-center justify-center gap-[0.3em] font-display text-2xl font-semibold sm:text-3xl">
              <h1>Hi{firstName ? `, ${firstName}` : ""}!</h1>
              <WavingHand />
            </div>
            <p className="mt-1 text-sm text-white/75">Explore and participate in campus surveys.</p>
          </>
        ) : (
          <>
            <h1 className="font-display text-2xl font-semibold sm:text-3xl">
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
          index={safeIndex}
          onIndexChange={setIndex}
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
