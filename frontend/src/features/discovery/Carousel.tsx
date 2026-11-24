/**
 * The UniVox survey carousel: one main survey per slide. Desktop shows the neighbours tilted
 * at the sides (reference image); phones show one card with arrows and swipe. Keyboard:
 * Left/Right arrows while focus is inside, Home/End for first/last. Changes are announced
 * politely. Motion is reduced automatically under prefers-reduced-motion (global CSS).
 */
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";

import { cn } from "@/lib/format";

interface CarouselProps<T> {
  items: T[];
  label: string;
  getKey: (item: T) => string;
  getTitle: (item: T) => string;
  renderActive: (item: T) => ReactNode;
  renderSide: (item: T) => ReactNode;
  index: number;
  onIndexChange: (index: number) => void;
}

export function Carousel<T>({
  items,
  label,
  getKey,
  getTitle,
  renderActive,
  renderSide,
  index,
  onIndexChange,
}: CarouselProps<T>) {
  const count = items.length;
  const swipe = useRef<{ x: number; y: number; id: number } | null>(null);
  const [announce, setAnnounce] = useState("");

  const go = (next: number) => {
    if (!count) return;
    const wrapped = ((next % count) + count) % count;
    onIndexChange(wrapped);
    const item = items[wrapped];
    if (item) setAnnounce(`Survey ${wrapped + 1} of ${count}: ${getTitle(item)}`);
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

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.pointerType === "mouse") return;
    swipe.current = { x: e.clientX, y: e.clientY, id: e.pointerId };
  };
  const onPointerUp = (e: PointerEvent<HTMLDivElement>) => {
    const start = swipe.current;
    swipe.current = null;
    if (!start || start.id !== e.pointerId) return;
    const dx = e.clientX - start.x;
    const dy = e.clientY - start.y;
    if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) go(index + (dx < 0 ? 1 : -1));
  };

  const prev = count > 1 ? items[(index - 1 + count) % count] : undefined;
  const next = count > 2 ? items[(index + 1) % count] : count === 2 ? items[(index + 1) % count] : undefined;
  const current = items[index];
  const arrow =
    "flex size-10 shrink-0 items-center md:size-11 justify-center rounded-full border border-white/40 bg-forest-950/60 text-white backdrop-blur transition hover:border-leaf-300 hover:bg-forest-800 disabled:opacity-40";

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
      <div
        className="relative flex touch-pan-y items-center justify-center gap-3 md:gap-6"
        onPointerDown={onPointerDown}
        onPointerUp={onPointerUp}
        onPointerCancel={() => (swipe.current = null)}
      >
        <button
          type="button"
          className={cn(arrow, "absolute top-[5.5rem] left-1.5 z-20 sm:top-[6.5rem] md:static")}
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
          className={cn(arrow, "absolute top-[5.5rem] right-1.5 z-20 sm:top-[6.5rem] md:static")}
          onClick={() => go(index + 1)}
          disabled={count < 2}
          aria-label="Next survey"
        >
          <ChevronRight aria-hidden className="size-5" />
        </button>
      </div>

      {count > 1 && (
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
                  "block rounded-full transition-all",
                  i === index ? "size-2.5 bg-leaf-400" : "size-2 bg-white/45 group-hover:bg-white/80",
                )}
              />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
