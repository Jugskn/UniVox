/**
 * The UniVox survey carousel: one main survey per slide.
 *
 * Desktop (md and up): the neighbours tilted at the sides (reference image) with arrow
 * buttons. The main card can also be dragged with a mouse, finger or pen: it follows the
 * pointer, and a long enough drag or a quick flick moves on (otherwise it springs back).
 * A drag never counts as a click on the card; a still press does. The new card slides in
 * from the side it came from.
 *
 * Phones (below md): a native horizontal scroll-snap track. The finger drags the cards,
 * the browser snaps one card at a time (`snap-always`), ~14 px of each neighbour stays
 * visible as a swipe cue, vertical scrolling is untouched, and there are no arrow buttons.
 * The browser itself cancels the click that would follow a drag, so swiping never opens a
 * card; a tap on a card or its buttons does. Alternatives to swiping: the pagination dots,
 * Left/Right/Home/End while focus is inside, and visually hidden Previous/Next buttons for
 * screen readers. While the track scrolls, each card's scale and opacity follow its distance
 * from the centre (written straight to the DOM in an animation frame: no React render per
 * frame); the peeking edges keep their ~14 px because neighbours shrink toward the centre.
 * Motion is instant, and the interpolation off, under prefers-reduced-motion.
 */
import { ChevronLeft, ChevronRight } from "lucide-react";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type CSSProperties,
  type KeyboardEvent,
  type MouseEvent,
  type PointerEvent,
  type ReactNode,
} from "react";

import { cn } from "@/lib/format";

interface CarouselProps<T> {
  items: T[];
  label: string;
  getKey: (item: T) => string;
  getTitle: (item: T) => string;
  renderActive: (item: T) => ReactNode;
  renderSide: (item: T) => ReactNode;
  /** Phones only: a request-free rendering of the cards that are not the current one. */
  renderPeek?: (item: T) => ReactNode;
  index: number;
  onIndexChange: (index: number) => void;
}

const MOBILE_QUERY = "(max-width: 767px)";

function subscribeMedia(query: string) {
  return (notify: () => void) => {
    if (typeof window === "undefined" || !window.matchMedia) return () => {};
    const mql = window.matchMedia(query);
    mql.addEventListener?.("change", notify);
    return () => mql.removeEventListener?.("change", notify);
  };
}

function useMedia(query: string): boolean {
  const subscribe = useCallback((notify: () => void) => subscribeMedia(query)(notify), [query]);
  return useSyncExternalStore(
    subscribe,
    () => (typeof window !== "undefined" && window.matchMedia ? window.matchMedia(query).matches : false),
    () => false,
  );
}

/** The slide whose centre is closest to the viewport centre: where a snap will settle. */
export function nearestSlide(centers: number[], viewportCenter: number): number {
  let best = 0;
  let bestDistance = Infinity;
  centers.forEach((c, i) => {
    const d = Math.abs(c - viewportCenter);
    if (d < bestDistance) {
      best = i;
      bestDistance = d;
    }
  });
  return best;
}

/** Card width leaves ~14 px of each neighbour visible (22 px edge padding - 8 px gap). */
/** Mobile interpolation: a card one slide away from the centre is this much smaller / fainter. */
const PEEK_SCALE = 0.05;
const PEEK_FADE = 0.2;
/** Desktop drag: movement before a press becomes a drag, and what counts as "move on". */
const DRAG_START_PX = 8;
const DRAG_COMMIT_PX = 60;
const FLICK_PX_PER_MS = 0.45;

/** Distance (in slides, capped at 1) of a slide's centre from the viewport centre. */
export function slideDistance(slideCenter: number, slideWidth: number, viewportCenter: number): number {
  return Math.min(1, Math.abs(slideCenter - viewportCenter) / Math.max(1, slideWidth));
}

interface Drag {
  id: number;
  x: number;
  y: number;
  lastX: number;
  lastT: number;
  velocity: number;
  dragging: boolean;
}

const TRACK_VARS = {
  "--slide": "min(calc(100vw - 44px), 26rem)",
  paddingInline: "calc((100vw - var(--slide)) / 2)",
} as CSSProperties;

export function Carousel<T>({
  items,
  label,
  getKey,
  getTitle,
  renderActive,
  renderSide,
  renderPeek,
  index,
  onIndexChange,
}: CarouselProps<T>) {
  const count = items.length;
  const mobile = useMedia(MOBILE_QUERY);
  const reduceMotion = useMedia("(prefers-reduced-motion: reduce)");
  const drag = useRef<Drag | null>(null);
  const stage = useRef<HTMLDivElement>(null);
  const suppressClick = useRef(false);
  const enterFrom = useRef<"next" | "prev" | null>(null);
  const track = useRef<HTMLDivElement>(null);
  const frame = useRef(0);
  const settle = useRef<ReturnType<typeof setTimeout> | null>(null);
  /**
   * A programmatic scroll (dots, keys) in flight: a pause on the way is not a decision by
   * the user. Jumps over more than one card are instant, because Chrome stops a smooth
   * scroll at the first intermediate `snap-always` card; and `scroll-snap-type` is never
   * toggled, since restoring it makes Chrome re-snap to a stale target on the next layout.
   */
  const heading = useRef<{ index: number; left: number; retries: number } | null>(null);
  const endTravel = useCallback(() => {
    heading.current = null;
  }, []);
  const [announce, setAnnounce] = useState("");

  const announceFor = useCallback(
    (i: number) => {
      const item = items[i];
      if (item) setAnnounce(`Survey ${i + 1} of ${count}: ${getTitle(item)}`);
    },
    [items, count, getTitle],
  );

  const go = (next: number) => {
    if (!count) return;
    const wrapped = ((next % count) + count) % count;
    enterFrom.current = next > index ? "next" : next < index ? "prev" : null;
    onIndexChange(wrapped);
    announceFor(wrapped);
  };

  // Phones: scale and fade each card by its distance from the centre, once per frame.
  const paint = useCallback(() => {
    frame.current = 0;
    const el = track.current;
    if (!el) return;
    const center = el.scrollLeft + el.clientWidth / 2;
    for (const child of el.children) {
      const c = child as HTMLElement;
      const mid = c.offsetLeft + c.offsetWidth / 2;
      const d = reduceMotion ? 0 : slideDistance(mid, c.offsetWidth + 8, center);
      // No transform at rest: it would make the card a containing block for its contents.
      c.style.transform = d < 0.001 ? "" : `scale(${(1 - PEEK_SCALE * d).toFixed(4)})`;
      c.style.transformOrigin = mid > center ? "left center" : "right center";
      c.style.opacity = d < 0.001 ? "" : (1 - PEEK_FADE * d).toFixed(3);
    }
  }, [reduceMotion]);
  const schedulePaint = useCallback(() => {
    if (!frame.current && typeof requestAnimationFrame !== "undefined") {
      frame.current = requestAnimationFrame(paint);
    }
  }, [paint]);
  useLayoutEffect(() => {
    if (mobile) paint();
  }, [mobile, count, index, paint]);
  useEffect(() => () => void (frame.current && cancelAnimationFrame(frame.current)), []);

  // Desktop: the new card slides in from the side it came from. The element is kept (not
  // re-keyed) so keyboard focus inside the carousel survives; the animation is restarted.
  useLayoutEffect(() => {
    const el = stage.current;
    const from = enterFrom.current;
    enterFrom.current = null;
    if (mobile || !el || !from) return;
    el.classList.remove("carousel-enter-next", "carousel-enter-prev");
    void el.offsetWidth; // restart the animation
    el.classList.add(`carousel-enter-${from}`);
  }, [index, mobile]);

  // Phones: keep the scroll position on the current card (dots, keys, hidden buttons).
  useEffect(() => {
    const el = track.current;
    if (!mobile || !el) return;
    const slide = el.children[index] as HTMLElement | undefined;
    if (!slide) return;
    const left = slide.offsetLeft + slide.offsetWidth / 2 - el.clientWidth / 2;
    if (Math.abs(el.scrollLeft - left) > 2) {
      const cards = Math.abs(el.scrollLeft - left) / (slide.offsetWidth + 8);
      const behavior = reduceMotion || cards > 1.5 ? "auto" : "smooth";
      heading.current = { index, left, retries: 0 };
      el.scrollTo({ left, behavior });
    }
    // Only when the target card changes; the user's own scrolling must not be fought.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [index, mobile, count]);

  // A resize or rotation re-lays the cards out and the browser may re-snap to a stale card:
  // put the track back on the current one.
  const indexRef = useRef(index);
  useEffect(() => {
    indexRef.current = index;
  });
  useEffect(() => {
    const el = track.current;
    if (!mobile || !el || typeof ResizeObserver === "undefined") return;
    const recenter = () => {
      const slide = el.children[indexRef.current] as HTMLElement | undefined;
      if (!slide) return;
      const left = slide.offsetLeft + slide.offsetWidth / 2 - el.clientWidth / 2;
      if (Math.abs(el.scrollLeft - left) > 2) el.scrollTo({ left, behavior: "auto" });
    };
    const observer = new ResizeObserver(() =>
      requestAnimationFrame(() => {
        recenter();
        schedulePaint();
      }),
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [mobile, count, schedulePaint]);

  useEffect(() => () => void (settle.current && clearTimeout(settle.current)), []);

  // The current card changes only once the scrolling settles, never mid-drag.
  const onTrackScroll = () => {
    schedulePaint();
    if (settle.current) clearTimeout(settle.current);
    settle.current = setTimeout(() => {
      const el = track.current;
      if (!el) return;
      const centers = [...el.children].map(
        (c) => (c as HTMLElement).offsetLeft + (c as HTMLElement).offsetWidth / 2,
      );
      const next = nearestSlide(centers, el.scrollLeft + el.clientWidth / 2);
      const travel = heading.current;
      if (travel) {
        if (Math.abs(el.scrollLeft - travel.left) <= 2 || next === travel.index) return endTravel();
        if (travel.retries < 3) {
          travel.retries += 1; // came to rest short of the target: carry on
          el.scrollTo({ left: travel.left, behavior: reduceMotion ? "auto" : "smooth" });
          return;
        }
        endTravel(); // give up and follow where the view actually is
      }
      if (next !== index) {
        onIndexChange(next);
        announceFor(next);
      }
    }, 90);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const target = e.target as HTMLElement;
    if (target.closest("input, textarea, select, [contenteditable='true']")) return;
    if (e.key === "ArrowRight") {
      e.preventDefault();
      go(index + 1);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      go(index - 1);
    } else if (e.key === "Home") {
      e.preventDefault();
      go(0);
    } else if (e.key === "End") {
      e.preventDefault();
      go(count - 1);
    }
  };

  // Desktop / tablet: the main card follows the pointer (written to the DOM, no re-render).
  const place = (dx: number, animate: boolean) => {
    const el = stage.current;
    if (!el) return;
    el.style.transition =
      animate && !reduceMotion ? "transform 260ms ease-out, opacity 260ms ease-out" : "none";
    el.style.transform = dx ? `translate3d(${dx}px, 0, 0)` : "";
    el.style.opacity = dx ? String(1 - Math.min(Math.abs(dx) / 600, 0.35)) : "";
  };
  const endDrag = (row?: HTMLElement) => {
    drag.current = null;
    if (row) row.style.userSelect = "";
  };
  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    if (drag.current) return; // a second finger is ignored
    if ((e.target as HTMLElement).closest("input, textarea, select")) return;
    drag.current = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      lastX: e.clientX,
      lastT: e.timeStamp,
      velocity: 0,
      dragging: false,
    };
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d || d.id !== e.pointerId || count < 2) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.dragging) {
      // Mostly vertical: the page is being scrolled, not the carousel.
      if (Math.abs(dy) > DRAG_START_PX && Math.abs(dy) > Math.abs(dx)) return endDrag();
      if (Math.abs(dx) < DRAG_START_PX || Math.abs(dx) < Math.abs(dy) * 1.2) return;
      d.dragging = true;
      e.currentTarget.setPointerCapture?.(e.pointerId);
      e.currentTarget.style.userSelect = "none";
    }
    const dt = e.timeStamp - d.lastT;
    if (dt > 0) d.velocity = 0.8 * ((e.clientX - d.lastX) / dt) + 0.2 * d.velocity;
    d.lastX = e.clientX;
    d.lastT = e.timeStamp;
    place(dx, false);
  };
  const onPointerUp = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    endDrag(e.currentTarget);
    if (!d || d.id !== e.pointerId) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (d.dragging) {
      // The click that follows a drag must not open the card.
      suppressClick.current = true;
      setTimeout(() => (suppressClick.current = false), 0);
      const flick = Math.abs(d.velocity) > FLICK_PX_PER_MS && Math.abs(dx) > 20;
      if (Math.abs(dx) > DRAG_COMMIT_PX || flick) {
        place(0, false);
        go(index + (dx < 0 ? 1 : -1));
      } else {
        place(0, true); // spring back
      }
      return;
    }
    // A quick swipe that produced no move events (some touch screens).
    if (e.pointerType !== "mouse" && Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) {
      go(index + (dx < 0 ? 1 : -1));
    }
  };
  const onPointerCancel = (e: PointerEvent<HTMLDivElement>) => {
    if (!drag.current || drag.current.id !== e.pointerId) return;
    if (drag.current.dragging) place(0, true);
    endDrag(e.currentTarget);
  };
  const onClickCapture = (e: MouseEvent<HTMLDivElement>) => {
    if (!suppressClick.current) return;
    suppressClick.current = false;
    e.preventDefault();
    e.stopPropagation();
  };

  const prev = count > 1 ? items[(index - 1 + count) % count] : undefined;
  const next = count > 2 ? items[(index + 1) % count] : count === 2 ? items[(index + 1) % count] : undefined;
  const current = items[index];
  const arrow =
    "flex size-11 shrink-0 items-center justify-center rounded-full border border-white/40 bg-forest-950/60 text-white backdrop-blur transition hover:border-leaf-300 hover:bg-forest-800 disabled:opacity-40";

  const dots = count > 1 && (
    <div className="mt-6 flex flex-wrap justify-center gap-1" aria-label="Choose a survey">
      {items.map((item, i) => (
        <button
          key={getKey(item)}
          type="button"
          onClick={() => go(i)}
          aria-label={`Go to survey ${i + 1}: ${getTitle(item)}`}
          aria-current={i === index ? "true" : undefined}
          className="group flex size-6 items-center justify-center rounded-full"
        >
          <span
            aria-hidden
            className={cn(
              "block size-2.5 rounded-full transition-[transform,background-color] duration-300 ease-out",
              i === index ? "scale-100 bg-leaf-400" : "scale-80 bg-white/45 group-hover:bg-white/80",
            )}
          />
        </button>
      ))}
    </div>
  );

  return (
    // Arrow keys while focus is inside the carousel (APG carousel pattern); buttons remain the primary controls.
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions
    <div
      role="region"
      aria-roledescription="carousel"
      aria-label={label}
      onKeyDown={onKeyDown}
      className="relative"
    >
      <p className="sr-only" aria-live="polite" aria-atomic="true">
        {announce}
      </p>

      {mobile ? (
        <>
          {/* Screen-reader alternatives to swiping; visually hidden, so no arrows on screen. */}
          <button type="button" className="sr-only" onClick={() => go(index - 1)} disabled={count < 2}>
            Previous survey
          </button>
          <button type="button" className="sr-only" onClick={() => go(index + 1)} disabled={count < 2}>
            Next survey
          </button>
          <div
            ref={track}
            data-testid="swipe-track"
            onScroll={onTrackScroll}
            onTouchStart={endTravel}
            onWheel={endTravel}
            style={TRACK_VARS}
            className="scrollbar-none relative -mx-4 flex snap-x snap-mandatory items-start gap-2 overflow-x-auto overscroll-x-contain py-2 sm:-mx-6"
          >
            {items.map((item, i) => (
              <div
                key={getKey(item)}
                role="group"
                aria-roledescription="slide"
                aria-label={`Survey ${i + 1} of ${count}`}
                aria-current={i === index ? "true" : undefined}
                data-active={i === index ? "true" : undefined}
                className="w-[var(--slide)] shrink-0 snap-center snap-always"
              >
                {i === index || !renderPeek ? renderActive(item) : renderPeek(item)}
              </div>
            ))}
          </div>
          {dots}
          {count > 1 && (
            <p className="mt-1 text-center text-xs text-white/60">Swipe left or right to explore surveys</p>
          )}
        </>
      ) : (
        <>
          <div
            className="relative flex touch-pan-y items-center justify-center gap-3 md:gap-6"
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerCancel}
            onLostPointerCapture={onPointerCancel}
            onClickCapture={onClickCapture}
            onDragStart={(e) => e.preventDefault()}
          >
            <button
              type="button"
              className={cn(arrow, "md:static")}
              onClick={() => go(index - 1)}
              disabled={count < 2}
              aria-label="Previous survey"
            >
              <ChevronLeft aria-hidden className="size-5" />
            </button>

            {prev && count > 1 && (
              <button
                type="button"
                className="hidden w-56 shrink-0 cursor-pointer text-left transition-transform duration-300 [transform:perspective(1200px)_rotateY(18deg)_scale(0.9)] hover:[transform:perspective(1200px)_rotateY(12deg)_scale(0.92)] lg:block xl:w-64"
                onClick={() => go(index - 1)}
                tabIndex={-1}
                aria-hidden
              >
                {renderSide(prev)}
              </button>
            )}

            {current && (
              <div
                ref={stage}
                role="group"
                aria-roledescription="slide"
                aria-label={`Survey ${index + 1} of ${count}`}
                className="w-full max-w-[25rem] min-w-0"
              >
                {renderActive(current)}
              </div>
            )}

            {next && count > 1 && (
              <button
                type="button"
                className="hidden w-56 shrink-0 cursor-pointer text-left transition-transform duration-300 [transform:perspective(1200px)_rotateY(-18deg)_scale(0.9)] hover:[transform:perspective(1200px)_rotateY(-12deg)_scale(0.92)] lg:block xl:w-64"
                onClick={() => go(index + 1)}
                tabIndex={-1}
                aria-hidden
              >
                {renderSide(next)}
              </button>
            )}

            <button
              type="button"
              className={cn(arrow, "md:static")}
              onClick={() => go(index + 1)}
              disabled={count < 2}
              aria-label="Next survey"
            >
              <ChevronRight aria-hidden className="size-5" />
            </button>
          </div>
          {dots}
        </>
      )}
    </div>
  );
}
