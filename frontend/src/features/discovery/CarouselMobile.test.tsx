import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Carousel, slideOffset } from "./Carousel";

const items = [
  { id: "a", title: "Alpha" },
  { id: "b", title: "Bravo" },
  { id: "c", title: "Charlie" },
];

const renderedActive = vi.fn();
function Harness({ data = items }: { data?: typeof items }) {
  const [index, setIndex] = useState(0);
  return (
    <Carousel
      items={data}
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

/** jsdom has no layout: 346 px cards. */
function stubLayout() {
  Object.defineProperty(HTMLElement.prototype, "offsetWidth", { configurable: true, get: () => 346 });
}

describe("Carousel on phones", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
    delete (HTMLElement.prototype as unknown as Record<string, unknown>).offsetWidth;
  });

  /** Reduced motion places cards immediately, which keeps position assertions synchronous. */
  function setup({ reduce = true, count = 3 } = {}) {
    stubMedia(true, reduce);
    stubLayout();
    render(<Harness data={items.slice(0, count)} />);
    return screen.getByTestId("swipe-track");
  }

  const slides = (track: HTMLElement) => [...track.children] as HTMLElement[];
  const xs = (track: HTMLElement) =>
    slides(track).map((el) => Number(/translate3d\((-?[\d.]+)px/.exec(el.style.transform)?.[1] ?? 0));
  const current = () => screen.getByRole("link").textContent;

  function swipe(track: HTMLElement, dx: number, dy = 0, up = true) {
    const at = { pointerType: "touch", pointerId: 1 };
    fireEvent.pointerDown(track, { ...at, clientX: 300, clientY: 100 });
    fireEvent.pointerMove(track, { ...at, clientX: 300 + dx / 2, clientY: 100 + dy / 2 });
    fireEvent.pointerMove(track, { ...at, clientX: 300 + dx, clientY: 100 + dy });
    if (up) fireEvent.pointerUp(track, { ...at, clientX: 300 + dx, clientY: 100 + dy });
  }

  it("centres the current card with one neighbour either side, the last one on the left", () => {
    const track = setup();
    expect(xs(track)).toEqual([0, 354, -354]);
    expect(screen.getByText("Active Alpha")).toBeInTheDocument();
    expect(screen.getByText("Peek Bravo")).toBeInTheDocument();
    expect(slides(track)).toHaveLength(3); // no cloned slides
    expect(slides(track).map((el) => el.hasAttribute("inert"))).toEqual([false, true, true]);
  });

  it("leaves vertical scrolling and zoom to the browser and clips its own overflow", () => {
    const track = setup();
    expect(track).toHaveClass("touch-pan-y", "touch-pinch-zoom", "overflow-clip");
  });

  it("shows arrows and dots, which wrap around in both directions", async () => {
    setup();
    for (const name of ["Previous survey", "Next survey"]) {
      expect(screen.getByRole("button", { name })).not.toHaveClass("sr-only");
    }
    await userEvent.click(screen.getByRole("button", { name: "Previous survey" }));
    expect(current()).toBe("Active Charlie");
    await userEvent.click(screen.getByRole("button", { name: "Next survey" }));
    expect(current()).toBe("Active Alpha");
    await userEvent.click(screen.getByRole("button", { name: /Go to survey 3: Charlie/ }));
    expect(screen.getByText("Survey 3 of 3: Charlie")).toBeInTheDocument();
  });

  it("swipes continuously: left from the last card reaches the first, right the other way", () => {
    const track = setup();
    for (const expected of ["Bravo", "Charlie", "Alpha"]) {
      swipe(track, -120);
      expect(current()).toBe(`Active ${expected}`);
    }
    swipe(track, 120);
    expect(current()).toBe("Active Charlie");
    expect(xs(track)).toEqual([354, -354, 0]);
  });

  it("follows the finger without changing the card until release", () => {
    const track = setup();
    renderedActive.mockClear();
    swipe(track, -177, 0, false);
    expect(xs(track)).toEqual([-177, 177, 531]); // the third card is off screen
    expect(renderedActive).not.toHaveBeenCalled(); // no React render while dragging
  });

  it("keeps a touch drag alive when the touched child loses its implicit capture", () => {
    const track = setup();
    swipe(track, -120, 0, false);
    fireEvent.lostPointerCapture(screen.getByRole("link"), { pointerId: 1 });
    fireEvent.pointerUp(track, { pointerType: "touch", pointerId: 1, clientX: 180, clientY: 100 });
    expect(current()).toBe("Active Bravo");
  });

  it("ignores short drags and mostly vertical gestures", () => {
    vi.useFakeTimers({ toFake: ["Date", "performance"] });
    const track = setup();
    fireEvent.pointerDown(track, { pointerType: "touch", pointerId: 1, clientX: 300, clientY: 100 });
    fireEvent.pointerMove(track, { pointerType: "touch", pointerId: 1, clientX: 296, clientY: 160 });
    fireEvent.pointerUp(track, { pointerType: "touch", pointerId: 1, clientX: 150, clientY: 220 });
    expect(current()).toBe("Active Alpha");
    expect(xs(track)).toEqual([0, 354, -354]);
  });

  it("a drag that starts on the card's link never opens it; a tap does", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(0);
    const track = setup();
    const link = screen.getByRole("link");
    const opened = vi.fn((e: Event) => e.preventDefault());
    link.addEventListener("click", opened);
    const at = { pointerType: "touch", pointerId: 1 };
    fireEvent.pointerDown(link, { ...at, clientX: 300, clientY: 100 });
    vi.setSystemTime(400); // slow and short: not a flick
    fireEvent.pointerMove(link, { ...at, clientX: 285, clientY: 100 });
    vi.setSystemTime(800);
    fireEvent.pointerMove(link, { ...at, clientX: 270, clientY: 100 });
    fireEvent.pointerUp(link, { ...at, clientX: 270, clientY: 100 });
    fireEvent.click(link);
    expect(opened).not.toHaveBeenCalled();
    fireEvent.click(link);
    expect(opened).toHaveBeenCalledTimes(1);
    expect(xs(track)).toEqual([0, 354, -354]);
  });

  it("handles two surveys: the other card enters from whichever side the finger pulls", () => {
    const track = setup({ count: 2 });
    expect(xs(track)).toEqual([0, 354]);
    swipe(track, 100, 0, false);
    expect(xs(track)).toEqual([100, -254]);
    fireEvent.pointerUp(track, { pointerType: "touch", pointerId: 1, clientX: 400, clientY: 100 });
    expect(current()).toBe("Active Bravo");
    expect(xs(track)).toEqual([354, 0]); // the card just left stays on the side it went to
  });

  it("shows a single survey without controls, and does not move it", () => {
    const track = setup({ count: 1 });
    swipe(track, -200);
    expect(current()).toBe("Active Alpha");
    expect(xs(track)).toEqual([0]);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByText("Swipe left or right to explore surveys")).not.toBeInTheDocument();
  });

  it("glides to rest when motion is allowed, and neighbours are smaller and fainter", async () => {
    const track = setup({ reduce: false });
    const second = slides(track)[1]!;
    expect(second.style.transform).toBe("translate3d(354px, 0px, 0px) scale(0.95)");
    expect(second.style.opacity).toBe("0.8");
    await userEvent.click(screen.getByRole("button", { name: "Next survey" }));
    await waitFor(() => expect(xs(track)).toEqual([-354, 0, 354]));
    expect(second.style.transform).toBe("");
  });

  it("keeps keyboard focus in the carousel across arrow keys", async () => {
    const track = setup();
    screen.getByRole("link", { name: "Active Alpha" }).focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(current()).toBe("Active Bravo");
    expect(slides(track)[1]).toHaveFocus();
    await userEvent.keyboard("{ArrowLeft}");
    expect(current()).toBe("Active Alpha");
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

describe("slideOffset", () => {
  const row = (index: number, shift: number, n: number, side: 1 | -1 = 1) =>
    Array.from({ length: n }, (_, i) => slideOffset(i, index, shift, n, side));

  it("measures circular distance from the current card", () => {
    expect(row(0, 0, 3)).toEqual([0, 1, -1]);
    expect(row(4, 0, 5)).toEqual([1, 2, -2, -1, 0]);
    expect(row(0, 0.5, 3)).toEqual([-0.5, 0.5, 1.5]);
  });

  it("handles one and two cards", () => {
    expect(row(0, 0, 1)).toEqual([0]);
    expect(row(0, 0, 2)).toEqual([0, 1]);
    expect(row(0, -0.25, 2, -1)).toEqual([0.25, -0.75]);
  });
});
