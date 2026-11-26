import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Carousel, nearestSlide, slideDistance } from "./Carousel";

const items = [
  { id: "a", title: "Alpha" },
  { id: "b", title: "Bravo" },
  { id: "c", title: "Charlie" },
];

const renderedActive = vi.fn();
function Harness() {
  const [index, setIndex] = useState(0);
  return (
    <Carousel
      items={items}
      label="Open surveys"
      index={index}
      onIndexChange={setIndex}
      getKey={(i) => i.id}
      getTitle={(i) => i.title}
      renderActive={(i) => {
        renderedActive();
        return <a href={`#${i.id}`}>Active {i.title}</a>;
      }}
      renderSide={(i) => <span>Side {i.title}</span>}
      renderPeek={(i) => <span>Peek {i.title}</span>}
    />
  );
}

function stubMedia(mobile: boolean, reduce = false) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("max-width") ? mobile : query.includes("reduce") ? reduce : false,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
}

/** jsdom has no layout: a 390 px viewport, 346 px cards, 8 px gaps, 22 px edge padding. */
function stubLayout() {
  const proto = HTMLElement.prototype;
  Object.defineProperty(proto, "clientWidth", { configurable: true, get: () => 390 });
  Object.defineProperty(proto, "offsetWidth", { configurable: true, get: () => 346 });
  Object.defineProperty(proto, "offsetLeft", {
    configurable: true,
    get() {
      const el = this as HTMLElement;
      const i = el.parentElement ? [...el.parentElement.children].indexOf(el) : 0;
      return 22 + i * (346 + 8);
    },
  });
}

describe("Carousel on phones", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
    for (const k of ["clientWidth", "offsetWidth", "offsetLeft"]) {
      delete (HTMLElement.prototype as unknown as Record<string, unknown>)[k];
    }
  });

  function setup(reduce = false) {
    stubMedia(true, reduce);
    stubLayout();
    const scrollTo = vi.fn();
    Element.prototype.scrollTo = scrollTo as never;
    render(<Harness />);
    return { scrollTo, track: screen.getByTestId("swipe-track") };
  }

  it("renders every survey in a swipe track: the current one live, neighbours as request-free peeks", () => {
    setup();
    expect(screen.getAllByRole("group")).toHaveLength(3);
    expect(screen.getByText("Active Alpha")).toBeInTheDocument();
    expect(screen.getByText("Peek Bravo")).toBeInTheDocument();
    expect(screen.queryByText("Active Bravo")).not.toBeInTheDocument();
    expect(screen.getByText("Swipe left or right to explore surveys")).toBeInTheDocument();
  });

  it("has no visible arrow buttons (only visually hidden screen-reader ones)", () => {
    setup();
    for (const name of ["Previous survey", "Next survey"]) {
      expect(screen.getByRole("button", { name })).toHaveClass("sr-only");
    }
    expect(document.querySelector("svg")).toBeNull();
  });

  it("snaps one card at a time, leaves vertical scrolling alone and shows a ~14px peek", () => {
    const { track } = setup();
    expect(track).toHaveClass("snap-x", "snap-mandatory", "overflow-x-auto", "overscroll-x-contain");
    expect(track.children[0]).toHaveClass("snap-always", "snap-center");
    expect(track.className).not.toMatch(/touch-(none|pan-x)/);
    expect(track.style.paddingInline).toContain("var(--slide)");
    // card = viewport - 44 px; edge padding 22 px - gap 8 px = 14 px of each neighbour.
    expect(track.style.getPropertyValue("--slide")).toBe("min(calc(100vw - 44px), 26rem)");
    expect(track.className).toContain("gap-2");
  });

  it("moves to the card the scroll settles on: left swipe = next, right swipe = previous", () => {
    vi.useFakeTimers();
    const { track } = setup();
    const settleAt = (scrollLeft: number) => {
      Object.defineProperty(track, "scrollLeft", { configurable: true, value: scrollLeft, writable: true });
      fireEvent.scroll(track);
      act(() => void vi.advanceTimersByTime(100));
    };
    settleAt(354); // card 2 centred: 22 + 354 + 173 = 549 = 354 + 195
    expect(screen.getByText("Active Bravo")).toBeInTheDocument();
    expect(screen.getByText("Survey 2 of 3: Bravo")).toBeInTheDocument();
    settleAt(0);
    expect(screen.getByText("Active Alpha")).toBeInTheDocument();
  });

  it("ignores short drags and does not change card mid-gesture", () => {
    vi.useFakeTimers();
    const { track } = setup();
    Object.defineProperty(track, "scrollLeft", { configurable: true, value: 100, writable: true });
    fireEvent.scroll(track);
    act(() => void vi.advanceTimersByTime(30)); // still moving
    expect(screen.getByText("Active Alpha")).toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(100)); // settled 100 px along: still nearest to card 1
    expect(screen.getByText("Active Alpha")).toBeInTheDocument();
  });

  it("pagination dots scroll the card into view: smoothly one card away, instantly further", async () => {
    const { scrollTo } = setup();
    await userEvent.click(screen.getByRole("button", { name: /Go to survey 2: Bravo/ }));
    expect(screen.getByText("Active Bravo")).toBeInTheDocument();
    expect(scrollTo).toHaveBeenLastCalledWith(expect.objectContaining({ behavior: "smooth" }));
    await userEvent.click(screen.getByRole("button", { name: /Go to survey 1: Alpha/ }));
    await userEvent.click(screen.getByRole("button", { name: /Go to survey 3: Charlie/ }));
    expect(screen.getByText("Active Charlie")).toBeInTheDocument();
    expect(scrollTo).toHaveBeenLastCalledWith(expect.objectContaining({ behavior: "auto" }));
  });

  it("a pause part-way through a dot-initiated scroll neither hijacks nor strands it", async () => {
    vi.useFakeTimers();
    const { track, scrollTo } = setup();
    fireEvent.click(screen.getByRole("button", { name: /Go to survey 3: Charlie/ }));
    expect(track.style.scrollSnapType).toBe(""); // snap behaviour is never toggled
    const settleAt = (scrollLeft: number) => {
      Object.defineProperty(track, "scrollLeft", { configurable: true, value: scrollLeft, writable: true });
      fireEvent.scroll(track);
      act(() => void vi.advanceTimersByTime(100));
    };
    settleAt(354); // came to rest on card 2, short of the target: not a decision, scroll resumes
    expect(screen.getByText("Active Charlie")).toBeInTheDocument();
    expect(scrollTo).toHaveBeenCalledTimes(2);
    settleAt(708); // arrived
    expect(screen.getByText("Active Charlie")).toBeInTheDocument();
    // A later touch gesture decides again.
    fireEvent.touchStart(track);
    settleAt(0);
    expect(screen.getByText("Active Alpha")).toBeInTheDocument();
  });

  it("scrolls instantly under prefers-reduced-motion", async () => {
    const { scrollTo } = setup(true);
    await userEvent.click(screen.getByRole("button", { name: /Go to survey 2: Bravo/ }));
    expect(scrollTo).toHaveBeenLastCalledWith(expect.objectContaining({ behavior: "auto" }));
  });

  const nextFrame = () => act(() => new Promise<void>((r) => requestAnimationFrame(() => r())));

  it("scales and fades each card continuously by its distance from the centre", async () => {
    const { track } = setup();
    const [first, second] = [...track.children] as HTMLElement[];
    expect(first!.style.transform).toBe(""); // centred card: no transform at rest
    expect(second!.style.transform).toBe("scale(0.95)");
    expect(second!.style.transformOrigin).toBe("left center"); // keeps the 14 px peek
    expect(second!.style.opacity).toBe("0.8");

    track.scrollLeft = 177; // half-way through a drag: both cards in between
    fireEvent.scroll(track);
    await nextFrame();
    expect(first!.style.transform).toBe("scale(0.975)");
    expect(second!.style.transform).toBe("scale(0.975)");
    expect(first!.style.transformOrigin).toBe("right center");
  });

  it("does not re-render the cards while the finger moves", async () => {
    const { track } = setup();
    const before = renderedActive.mock.calls.length;
    for (const left of [20, 60, 120, 170]) {
      track.scrollLeft = left;
      fireEvent.scroll(track);
      await nextFrame();
    }
    expect(renderedActive.mock.calls.length).toBe(before);
  });

  it("turns the scale and fade off under prefers-reduced-motion", () => {
    const { track } = setup(true);
    for (const el of track.children) expect((el as HTMLElement).style.transform).toBe("");
  });

  it("tapping a card's link does not move the carousel", async () => {
    setup();
    await userEvent.click(screen.getByRole("link", { name: "Active Alpha" }));
    expect(screen.getByText("Active Alpha")).toBeInTheDocument();
    expect(screen.getByText("Peek Bravo")).toBeInTheDocument();
  });

  it("keeps keyboard and screen-reader alternatives", async () => {
    setup();
    await userEvent.click(screen.getByRole("button", { name: "Next survey" }));
    expect(screen.getByText("Active Bravo")).toBeInTheDocument();
    screen.getByRole("link", { name: "Active Bravo" }).focus();
    await userEvent.keyboard("{ArrowLeft}");
    expect(screen.getByText("Active Alpha")).toBeInTheDocument();
  });
});

describe("Carousel at desktop widths", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("keeps the arrows and the tilted neighbours, with no swipe track", () => {
    stubMedia(false);
    render(<Harness />);
    expect(screen.getByRole("button", { name: "Previous survey" })).not.toHaveClass("sr-only");
    expect(screen.getByRole("button", { name: "Next survey" })).not.toHaveClass("sr-only");
    expect(screen.getByText("Side Bravo")).toBeInTheDocument();
    expect(screen.queryByTestId("swipe-track")).not.toBeInTheDocument();
    expect(screen.queryByText("Swipe left or right to explore surveys")).not.toBeInTheDocument();
  });
});

describe("nearestSlide", () => {
  it("measures distance from the centre in slides, capped at one", () => {
    expect(slideDistance(195, 354, 195)).toBe(0);
    expect(slideDistance(372, 354, 195)).toBe(0.5);
    expect(slideDistance(2000, 354, 195)).toBe(1);
  });

  it("picks the slide whose centre is nearest, flipping at the halfway point", () => {
    const centers = [195, 549, 903];
    expect(nearestSlide(centers, 195)).toBe(0);
    expect(nearestSlide(centers, 371)).toBe(0);
    expect(nearestSlide(centers, 373)).toBe(1);
    expect(nearestSlide(centers, 5000)).toBe(2);
    expect(nearestSlide([], 10)).toBe(0);
  });
});
