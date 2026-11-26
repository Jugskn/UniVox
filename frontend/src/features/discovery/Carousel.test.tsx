import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Carousel } from "./Carousel";

const items = [
  { id: "a", title: "Alpha" },
  { id: "b", title: "Bravo" },
  { id: "c", title: "Charlie" },
];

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
      renderActive={(i) => <a href={`#${i.id}`}>Active {i.title}</a>}
      renderSide={(i) => <span>Side {i.title}</span>}
    />
  );
}

const active = () => screen.getByRole("group").textContent;

describe("Carousel", () => {
  it("shows one main slide and moves with buttons, wrapping around", async () => {
    render(<Harness />);
    expect(screen.getByRole("region", { name: "Open surveys" })).toHaveAttribute(
      "aria-roledescription",
      "carousel",
    );
    expect(active()).toBe("Active Alpha");
    await userEvent.click(screen.getByRole("button", { name: "Next survey" }));
    expect(active()).toBe("Active Bravo");
    await userEvent.click(screen.getByRole("button", { name: "Previous survey" }));
    await userEvent.click(screen.getByRole("button", { name: "Previous survey" }));
    expect(active()).toBe("Active Charlie");
    expect(screen.getByText("Survey 3 of 3: Charlie")).toBeInTheDocument(); // polite announcement
  });

  it("supports arrow keys, Home and End while focus is inside", async () => {
    render(<Harness />);
    screen.getByRole("link", { name: "Active Alpha" }).focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(active()).toBe("Active Bravo");
    await userEvent.keyboard("{End}");
    expect(active()).toBe("Active Charlie");
    await userEvent.keyboard("{Home}");
    expect(active()).toBe("Active Alpha");
  });

  it("has labelled dots marking the current slide", async () => {
    render(<Harness />);
    const dot = screen.getByRole("button", { name: "Go to survey 2: Bravo" });
    await userEvent.click(dot);
    expect(dot).toHaveAttribute("aria-current", "true");
    expect(active()).toBe("Active Bravo");
  });

  it("changes slide on a horizontal touch swipe", () => {
    render(<Harness />);
    const track = screen.getByRole("group").parentElement!;
    fireEvent.pointerDown(track, { pointerType: "touch", pointerId: 1, clientX: 300, clientY: 100 });
    fireEvent.pointerUp(track, { pointerType: "touch", pointerId: 1, clientX: 150, clientY: 110 });
    expect(active()).toBe("Active Bravo");
  });

  describe("dragging (mouse, finger or pen)", () => {
    afterEach(() => vi.unstubAllGlobals());
    const row = () => screen.getByRole("button", { name: "Next survey" }).parentElement!;
    const stage = () => screen.getByRole("group");

    it("the card follows the pointer, then moves on once dragged far enough", () => {
      render(<Harness />);
      fireEvent.pointerDown(row(), {
        pointerType: "mouse",
        button: 0,
        pointerId: 1,
        clientX: 300,
        clientY: 100,
      });
      fireEvent.pointerMove(row(), { pointerType: "mouse", pointerId: 1, clientX: 285, clientY: 101 });
      fireEvent.pointerMove(row(), { pointerType: "mouse", pointerId: 1, clientX: 200, clientY: 102 });
      expect(stage().style.transform).toBe("translate3d(-100px, 0px, 0px)");
      expect(active()).toBe("Active Alpha"); // not before the gesture ends
      fireEvent.pointerUp(row(), { pointerType: "mouse", pointerId: 1, clientX: 200, clientY: 102 });
      expect(active()).toBe("Active Bravo");
      expect(stage().style.transform).toBe("");
      expect(stage()).toHaveClass("carousel-enter-next");
    });

    it("a short, slow drag springs back without changing the survey", () => {
      vi.useFakeTimers({ toFake: ["Date"] });
      render(<Harness />);
      vi.setSystemTime(0);
      fireEvent.pointerDown(row(), {
        pointerType: "mouse",
        button: 0,
        pointerId: 1,
        clientX: 300,
        clientY: 100,
      });
      vi.setSystemTime(400);
      fireEvent.pointerMove(row(), { pointerType: "mouse", pointerId: 1, clientX: 285, clientY: 100 });
      vi.setSystemTime(800);
      fireEvent.pointerMove(row(), { pointerType: "mouse", pointerId: 1, clientX: 270, clientY: 100 });
      fireEvent.pointerUp(row(), { pointerType: "mouse", pointerId: 1, clientX: 270, clientY: 100 });
      vi.useRealTimers();
      expect(active()).toBe("Active Alpha");
      expect(stage().style.transform).toBe("");
      expect(stage().style.transition).toContain("transform");
    });

    it("a quick flick moves on even when short", () => {
      vi.useFakeTimers({ toFake: ["Date"] });
      render(<Harness />);
      vi.setSystemTime(0);
      fireEvent.pointerDown(row(), { pointerType: "touch", pointerId: 1, clientX: 300, clientY: 100 });
      vi.setSystemTime(20);
      fireEvent.pointerMove(row(), { pointerType: "touch", pointerId: 1, clientX: 285, clientY: 100 });
      vi.setSystemTime(40);
      fireEvent.pointerMove(row(), { pointerType: "touch", pointerId: 1, clientX: 335, clientY: 100 });
      fireEvent.pointerUp(row(), { pointerType: "touch", pointerId: 1, clientX: 335, clientY: 100 });
      vi.useRealTimers();
      expect(active()).toBe("Active Charlie"); // flicked right: previous, wrapping
      expect(stage()).toHaveClass("carousel-enter-prev");
    });

    it("a drag never opens the card, while a still press does", () => {
      render(<Harness />);
      const link = screen.getByRole("link", { name: "Active Alpha" });
      const opened = vi.fn((e: Event) => e.preventDefault());
      link.addEventListener("click", opened);
      fireEvent.pointerDown(link, {
        pointerType: "mouse",
        button: 0,
        pointerId: 1,
        clientX: 300,
        clientY: 100,
      });
      fireEvent.pointerMove(link, { pointerType: "mouse", pointerId: 1, clientX: 280, clientY: 100 });
      fireEvent.pointerUp(link, { pointerType: "mouse", pointerId: 1, clientX: 280, clientY: 100 });
      fireEvent.click(link);
      expect(opened).not.toHaveBeenCalled();

      fireEvent.pointerDown(link, {
        pointerType: "mouse",
        button: 0,
        pointerId: 2,
        clientX: 300,
        clientY: 100,
      });
      fireEvent.pointerUp(link, { pointerType: "mouse", pointerId: 2, clientX: 302, clientY: 101 });
      fireEvent.click(link);
      expect(opened).toHaveBeenCalledTimes(1);
      expect(active()).toBe("Active Alpha");
    });

    it("leaves a mostly vertical gesture to the page", () => {
      render(<Harness />);
      fireEvent.pointerDown(row(), { pointerType: "touch", pointerId: 1, clientX: 300, clientY: 100 });
      fireEvent.pointerMove(row(), { pointerType: "touch", pointerId: 1, clientX: 296, clientY: 140 });
      fireEvent.pointerMove(row(), { pointerType: "touch", pointerId: 1, clientX: 200, clientY: 160 });
      fireEvent.pointerUp(row(), { pointerType: "touch", pointerId: 1, clientX: 200, clientY: 160 });
      expect(active()).toBe("Active Alpha");
      expect(stage().style.transform).toBe("");
    });

    it("springs back instantly under prefers-reduced-motion", () => {
      vi.stubGlobal("matchMedia", (query: string) => ({
        matches: query.includes("reduce"),
        addEventListener: () => {},
        removeEventListener: () => {},
      }));
      render(<Harness />);
      fireEvent.pointerDown(row(), {
        pointerType: "mouse",
        button: 0,
        pointerId: 1,
        clientX: 300,
        clientY: 100,
      });
      fireEvent.pointerMove(row(), { pointerType: "mouse", pointerId: 1, clientX: 270, clientY: 100 });
      fireEvent.pointerUp(row(), { pointerType: "mouse", pointerId: 1, clientX: 270, clientY: 100 });
      expect(stage().style.transition).toBe("none");
    });
  });
});
