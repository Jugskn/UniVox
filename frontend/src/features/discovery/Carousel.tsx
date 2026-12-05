/**
 * The UniVox survey carousel: one main survey per slide.
 *
 * Desktop (md and up): the neighbours tilted at the sides (reference image) with arrow
 * buttons. The main card can also be dragged with a mouse, finger or pen: it follows the
 * pointer, and a long enough drag or a quick flick moves on (otherwise it springs back).
 * A drag never counts as a click on the card; a still press does. The new card slides in
 * from the side it came from.
 *
 * Phones (below md): a continuous, circular swipe carousel with one card centred and the edge
 * of each neighbour showing. Every survey is one element, placed by its circular distance
 * from the current one (no cloned slides, so no duplicate requests or subscriptions), and the
 * same pointer drag as on desktop moves them. `touch-action: pan-y pinch-zoom` leaves vertical
 * scrolling and zooming to the browser. A drag never opens a card; tapping a neighbour brings
 * it to the centre. Arrows, dots and Left/Right/Home/End are the alternatives to swiping.
 * Positions are written straight to the DOM in animation frames (no React render per frame);
 * motion between cards is instant, and the scale and fade off, under prefers-reduced-motion.
 */
import { ChevronLeft, ChevronRight } from "lucide-react";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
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

/** Mobile: the gap between cards, and how much smaller / fainter a neighbour is. */
const GAP_PX = 8;
const PEEK_SCALE = 0.05;
const PEEK_FADE = 0.2;
const SLIDE_MS = 280;
/** Drag: movement before a press becomes a drag, and what counts as "move on". */
const DRAG_START_PX = 8;
const DRAG_COMMIT_PX = 60;
const FLICK_PX_PER_MS = 0.45;

/**
 * Where slide ``i`` sits, in slides from the centre, when slide ``index`` is current and the
 * view has moved ``shift`` slides towards the next one. Circular: the last card is the
 * first card's left neighbour. With two surveys the single other card is on ``side``.
 */
export function slideOffset(
  i: number,
  index: number,
  shift: number,
  count: number,
  side: 1 | -1 = 1,
): number {
  if (count < 2) return 0;
  if (count === 2) return (i === index ? 0 : side) - shift;
  const wrapped = (((i - index - shift) % count) + count) % count;
  return wrapped > count / 2 ? wrapped - count : wrapped;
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
  /** Phone view state, outside React: how far the cards are between two surveys. */
  const view = useRef({ index, shift: 0, side: 1 as 1 | -1, dragFrom: 0 });
  /** The step of a change made here (arrows, dots, keys, swipe), for its animation. */
  const pendingStep = useRef(0);
  const refocus = useRef(false);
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
    if (wrapped === index) return;
    enterFrom.current = next > index ? "next" : "prev";
    pendingStep.current = next - index;
    // The card holding focus is about to become a neighbour: keep the keyboard in the carousel.
    refocus.current = Boolean(track.current?.contains(document.activeElement));
    onIndexChange(wrapped);
    announceFor(wrapped);
  };

  // Phones: place, scale and fade every card for the current view state.
  const paint = useCallback(() => {
    const el = track.current;
    if (!el) return;
    const { index: at, shift, side } = view.current;
    const slides = [...el.children] as HTMLElement[];
    slides.forEach((slide, i) => {
      const offset = slideOffset(i, at, shift, slides.length, side);
      const d = reduceMotion ? 0 : Math.min(1, Math.abs(offset));
      const x = offset * (slide.offsetWidth + GAP_PX);
      const scale = d < 0.001 ? "" : ` scale(${(1 - PEEK_SCALE * d).toFixed(4)})`;
      // No transform at rest: it would make the card a containing block for its contents.
      slide.style.transform = Math.abs(offset) < 0.001 ? "" : `translate3d(${x.toFixed(1)}px, 0, 0)${scale}`;
      slide.style.transformOrigin = offset > 0 ? "left center" : "right center"; // keeps the peek
      slide.style.opacity = d < 0.001 ? "" : (1 - PEEK_FADE * d).toFixed(3);
      slide.style.visibility = Math.abs(offset) > 1.5 ? "hidden" : "";
    });
  }, [reduceMotion]);

  const stopSlide = useCallback(() => {
    if (frame.current) cancelAnimationFrame(frame.current);
    frame.current = 0;
  }, []);

  /** Phones: glide from the current shift back to rest on the current card. */
  const settle = useCallback(() => {
    stopSlide();
    const from = view.current.shift;
    if (!from || reduceMotion || typeof requestAnimationFrame === "undefined") {
      view.current.shift = 0;
      paint();
      return;
    }
    paint();
    let started = 0;
    const tick = (now: number) => {
      started ||= now;
      const t = Math.min(1, (now - started) / SLIDE_MS);
      view.current.shift = t === 1 ? 0 : from * (1 - t) ** 3; // ease-out
      paint();
      frame.current = t === 1 ? 0 : requestAnimationFrame(tick);
    };
    frame.current = requestAnimationFrame(tick);
  }, [paint, reduceMotion, stopSlide]);

  useEffect(() => stopSlide, [stopSlide]);

  // Phones: a new current card slides in from where it was; any other change (a refresh that
  // reorders the list, a resize, a jump across several cards) is placed without motion.
  useLayoutEffect(() => {
    const step = pendingStep.current;
    pendingStep.current = 0;
    const v = view.current;
    if (!mobile) {
      v.index = index;
      v.shift = 0;
      return;
    }
    if (v.index !== index && Math.abs(step) === 1) {
      v.shift = Math.max(-1, Math.min(1, v.shift - step));
      v.side = step > 0 ? -1 : 1;
    } else if (v.index !== index) {
      v.shift = 0;
      v.side = 1;
    }
    v.index = index;
    if (!drag.current) settle();
    if (refocus.current) {
      refocus.current = false;
      (track.current?.children[index] as HTMLElement | undefined)?.focus({ preventScroll: true });
    }
  }, [index, mobile, count, settle]);

  // Cards change size with the viewport, orientation, fonts and live results.
  useEffect(() => {
    const el = track.current;
    if (!mobile || !el || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => paint());
    observer.observe(el);
    return () => observer.disconnect();
  }, [mobile, count, paint]);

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

  // The main card (desktop) or the whole row (phones) follows the pointer, written to the DOM.
  const place = (dx: number, animate: boolean) => {
    const el = stage.current;
    if (!el) return;
    el.style.transition =
      animate && !reduceMotion ? "transform 260ms ease-out, opacity 260ms ease-out" : "none";
    el.style.transform = dx ? `translate3d(${dx}px, 0, 0)` : "";
    el.style.opacity = dx ? String(1 - Math.min(Math.abs(dx) / 600, 0.35)) : "";
  };
  const follow = (dx: number) => {
    if (!mobile) return place(dx, false);
    const card = track.current?.children[index] as HTMLElement | undefined;
    const width = (card?.offsetWidth || 320) + GAP_PX;
    const v = view.current;
    v.shift = Math.max(-1, Math.min(1, v.dragFrom - dx / width));
    if (v.shift) v.side = v.shift > 0 ? 1 : -1;
    paint();
  };
  const springBack = () => (mobile ? settle() : place(0, true));
  const endDrag = (row?: HTMLElement) => {
    drag.current = null;
    if (row) row.style.userSelect = "";
  };
  /** A press that turned out not to be a drag may have interrupted a glide: finish it. */
  const release = (row: HTMLElement) => {
    endDrag(row);
    if (mobile && view.current.shift) settle();
  };
  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    if (drag.current) return; // a second finger is ignored
    if ((e.target as HTMLElement).closest("input, textarea, select")) return;
    stopSlide();
    view.current.dragFrom = view.current.shift;
    suppressClick.current = false;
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
      if (Math.abs(dy) > DRAG_START_PX && Math.abs(dy) > Math.abs(dx)) return release(e.currentTarget);
      if (Math.abs(dx) < DRAG_START_PX || Math.abs(dx) < Math.abs(dy) * 1.2) return;
      d.dragging = true;
      e.currentTarget.setPointerCapture?.(e.pointerId);
      e.currentTarget.style.userSelect = "none";
    }
    const dt = e.timeStamp - d.lastT;
    if (dt > 0) d.velocity = 0.8 * ((e.clientX - d.lastX) / dt) + 0.2 * d.velocity;
    d.lastX = e.clientX;
    d.lastT = e.timeStamp;
    follow(dx);
  };
  const onPointerUp = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (d.dragging) {
      endDrag(e.currentTarget);
      // The click that follows a drag must not open the card.
      suppressClick.current = true;
      setTimeout(() => (suppressClick.current = false), 0);
      const flick = Math.abs(d.velocity) > FLICK_PX_PER_MS && Math.abs(dx) > 20;
      if (Math.abs(dx) > DRAG_COMMIT_PX || flick) {
        if (!mobile) place(0, false);
        go(index + (dx < 0 ? 1 : -1));
      } else {
        springBack();
      }
      return;
    }
    release(e.currentTarget);
    // A quick swipe that produced no move events (some touch screens).
    if (e.pointerType !== "mouse" && Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) {
      suppressClick.current = true;
      setTimeout(() => (suppressClick.current = false), 0);
      go(index + (dx < 0 ? 1 : -1));
    }
  };
  const onPointerCancel = (e: PointerEvent<HTMLDivElement>) => {
    if (!drag.current || drag.current.id !== e.pointerId) return;
    const { dragging } = drag.current;
    endDrag(e.currentTarget);
    if (dragging || mobile) springBack();
  };
  // Taking capture makes the touched child lose its implicit capture, and that bubbles here:
  // only the row losing its own capture ends the gesture.
  const onLostPointerCapture = (e: PointerEvent<HTMLDivElement>) => {
    if (e.target === e.currentTarget) onPointerCancel(e);
  };
  const onClickCapture = (e: MouseEvent<HTMLDivElement>) => {
    if (!suppressClick.current) return;
    suppressClick.current = false;
    e.preventDefault();
    e.stopPropagation();
  };
  /** Phones: neighbours are inert, so a tap on one arrives at the row itself. */
  const onTrackClick = (e: MouseEvent<HTMLDivElement>) => {
    if (e.target !== e.currentTarget || count < 2) return;
    const box = e.currentTarget.getBoundingClientRect();
    const card = e.currentTarget.children[index] as HTMLElement;
    const fromCentre = e.clientX - (box.left + box.width / 2);
    if (Math.abs(fromCentre) > card.offsetWidth / 2) go(index + Math.sign(fromCentre));
  };
  const gestures = {
    onPointerDown,
    onPointerMove,
    onPointerUp,
    onPointerCancel,
    onLostPointerCapture,
    onClickCapture,
    onDragStart: (e: { preventDefault: () => void }) => e.preventDefault(),
  };

  const prev = count > 1 ? items[(index - 1 + count) % count] : undefined;
  const next = count > 2 ? items[(index + 1) % count] : count === 2 ? items[(index + 1) % count] : undefined;
  const current = items[index];
  const arrow =
    "flex size-11 shrink-0 items-center justify-center rounded-full border border-white/40 bg-forest-950/60 text-white backdrop-blur transition hover:border-leaf-300 hover:bg-forest-800 disabled:opacity-40";

  const arrowButton = (step: 1 | -1) => (
    <button
      type="button"
      className={arrow}
      onClick={() => go(index + step)}
      disabled={count < 2}
      aria-label={step < 0 ? "Previous survey" : "Next survey"}
    >
      {step < 0 ? (
        <ChevronLeft aria-hidden className="size-5" />
      ) : (
        <ChevronRight aria-hidden className="size-5" />
      )}
    </button>
  );

  // Phones keep every dot on one line: the strip scrolls so the current one stays in view.
  const strip = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = strip.current;
    const dot = el?.querySelector<HTMLElement>("[aria-current='true']");
    if (mobile && el && dot) el.scrollLeft = dot.offsetLeft - (el.clientWidth - dot.offsetWidth) / 2;
  }, [index, mobile, count]);

  const dots = count > 1 && (
    <div
      ref={strip}
      className="scrollbar-none relative min-w-0 overflow-x-auto py-1 max-md:mask-x-from-[calc(100%-1.25rem)]"
    >
      <div
        className={cn("flex justify-center gap-1", mobile ? "mx-auto w-max px-5" : "flex-wrap px-1")}
        aria-label="Choose a survey"
      >
        {items.map((item, i) => (
          <button
            key={getKey(item)}
            type="button"
            onClick={() => go(i)}
            aria-label={`Go to survey ${i + 1}: ${getTitle(item)}`}
            aria-current={i === index ? "true" : undefined}
            className="group flex size-6 shrink-0 items-center justify-center rounded-full"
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
          {/* Pointer gestures only; arrows, dots and keys are the accessible controls. */}
          {/* eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions */}
          <div
            ref={track}
            data-testid="swipe-track"
            {...gestures}
            onClick={onTrackClick}
            className="relative -mx-4 grid touch-pan-y touch-pinch-zoom grid-cols-1 overflow-clip py-1.5 sm:-mx-6"
          >
            {items.map((item, i) => (
              <div
                key={getKey(item)}
                role="group"
                aria-roledescription="slide"
                aria-label={`Survey ${i + 1} of ${count}`}
                aria-current={i === index ? "true" : undefined}
                data-active={i === index ? "true" : undefined}
                inert={i !== index}
                tabIndex={-1}
                className="col-start-1 row-start-1 w-[min(calc(100%-44px),26rem)] min-w-0 self-start justify-self-center rounded-[1.4rem] outline-none"
              >
                {i === index || !renderPeek ? renderActive(item) : renderPeek(item)}
              </div>
            ))}
          </div>
          {count > 1 && (
            <>
              <div className="mt-1.5 flex items-center justify-between gap-2">
                {arrowButton(-1)}
                {dots}
                {arrowButton(1)}
              </div>
              <p className="mt-1 text-center text-xs text-white/70">
                <span aria-hidden>
                  {index + 1} of {count} ·{" "}
                </span>
                <span>Swipe left or right to explore surveys</span>
              </p>
            </>
          )}
        </>
      ) : (
        <>
          <div className="relative flex touch-pan-y items-center justify-center gap-3 md:gap-6" {...gestures}>
            {arrowButton(-1)}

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
                className="w-full max-w-[32rem] min-w-0 lg:max-w-[25rem] 2xl:max-w-[30rem]"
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

            {arrowButton(1)}
          </div>
          {dots && <div className="mt-6">{dots}</div>}
        </>
      )}
    </div>
  );
}
