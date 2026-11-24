import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SurveyCover, coverVariant } from "./SurveyCover";

describe("SurveyCover", () => {
  it("picks a stable branded fallback variant from the survey id", () => {
    expect(coverVariant("abc")).toBe(coverVariant("abc"));
    const variants = new Set(["a", "b", "c", "d", "e", "f", "g"].map(coverVariant));
    expect(variants.size).toBeGreaterThan(1);
    for (const v of variants) expect([0, 1, 2]).toContain(v);
  });

  it("renders the branded fallback when there is no cover", () => {
    render(<SurveyCover seed="s-1" cover={null} />);
    const fallback = screen.getByTestId("cover-fallback");
    expect(fallback).toHaveClass("gradient-cover", `gradient-cover-${coverVariant("s-1")}`);
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("shows the uploaded image, and falls back if it fails to load", () => {
    const cover = {
      url: "/api/v1/surveys/s-1/cover/",
      alt_text: "Quad at dusk",
      content_type: "image/png",
      width: 1280,
      height: 720,
      token: "t",
    };
    render(<SurveyCover seed="s-1" cover={cover as never} />);
    const img = screen.getByRole("img", { name: "Quad at dusk" });
    expect(img).toHaveAttribute("src", expect.stringContaining("/api/v1/surveys/s-1/cover/"));
    expect(screen.queryByTestId("cover-fallback")).not.toBeInTheDocument();
    fireEvent.error(img);
    expect(screen.getByTestId("cover-fallback")).toBeInTheDocument();
  });
});
