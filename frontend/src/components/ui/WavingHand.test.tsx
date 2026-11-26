import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { WAVE_MS, WavingHand } from "./WavingHand";

const finish = () => act(() => vi.advanceTimersByTime(WAVE_MS));

const icon = () => screen.getByRole("button", { name: "Wave hello" }).querySelector("svg")!;

function reduceMotion(on: boolean) {
  vi.stubGlobal("matchMedia", (q: string) => ({
    matches: on && q.includes("reduce"),
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
}

describe("WavingHand", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("waves once on first appearance, then rests", () => {
    reduceMotion(false);
    render(<WavingHand />);
    expect(icon()).toHaveClass("greeting-wave");
    finish();
    expect(icon()).not.toHaveClass("greeting-wave");
  });

  it("does not replay on re-render", () => {
    reduceMotion(false);
    const { rerender } = render(<WavingHand />);
    finish();
    rerender(<WavingHand className="x" />);
    expect(icon()).not.toHaveClass("greeting-wave");
  });

  it("replays on mouse hover, tap and keyboard, never overlapping", async () => {
    reduceMotion(false);
    render(<WavingHand />);
    const button = screen.getByRole("button", { name: "Wave hello" });
    finish();

    fireEvent.pointerEnter(button, { pointerType: "touch" });
    expect(icon()).not.toHaveClass("greeting-wave"); // touch hover is not a request
    fireEvent.pointerEnter(button, { pointerType: "mouse" });
    expect(icon()).toHaveClass("greeting-wave");
    fireEvent.click(button); // mid-wave: ignored, the running wave continues
    finish();
    expect(icon()).not.toHaveClass("greeting-wave");

    fireEvent.click(button); // tap
    expect(icon()).toHaveClass("greeting-wave");
    finish();

    button.focus();
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).keyboard("{Enter}");
    expect(icon()).toHaveClass("greeting-wave");
  });

  it("stays still under prefers-reduced-motion", () => {
    reduceMotion(true);
    render(<WavingHand />);
    expect(icon()).not.toHaveClass("greeting-wave");
    fireEvent.click(screen.getByRole("button", { name: "Wave hello" }));
    expect(icon()).not.toHaveClass("greeting-wave");
  });
});
