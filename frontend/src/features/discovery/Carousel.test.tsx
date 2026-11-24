import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";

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
});
