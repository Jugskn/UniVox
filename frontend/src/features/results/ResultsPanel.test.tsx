import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { released, withheld } from "@/test/fixtures";
import { ResultsBody } from "./ResultsPanel";
import type { LiveResultsState } from "./useLiveResults";

const base: LiveResultsState = {
  phase: "ready",
  doc: null,
  unavailableReason: null,
  error: null,
  connection: "open",
  verifiedAt: new Date(),
  generation: 0,
};
const show = (state: Partial<LiveResultsState>, audience?: string) =>
  render(
    <ResultsBody
      state={{ ...base, ...state }}
      tone="light"
      audience={audience}
      onRetryLive={vi.fn()}
      onRefresh={vi.fn()}
    />,
  );

describe("ResultsBody", () => {
  it("renders released figures with a table alternative and a multi-choice note where relevant", () => {
    show({ doc: released(7) });
    expect(screen.getByTestId("respondent-count")).toHaveTextContent("7");
    expect(screen.getAllByText("57.1%").length).toBeGreaterThan(0);
    expect(screen.getByText("Mean")).toBeInTheDocument();
    expect(screen.getAllByText("View as table").length).toBe(2);
    // a question below the threshold is withheld on its own
    expect(screen.getByTestId("question-withheld")).toHaveTextContent("fewer than 5");
    expect(screen.getByText("Live updates on")).toBeInTheDocument();
  });

  it("shows no figures at all anywhere in the DOM when the survey is withheld", () => {
    const { container } = show({ doc: withheld() });
    expect(screen.getByTestId("results-withheld")).toHaveTextContent("at least 5 people");
    expect(screen.queryByTestId("results-released")).toBeNull();
    const html = container.innerHTML;
    for (const leaked of ["57.1", "42.9", "respondent-count", "aria-valuenow"])
      expect(html).not.toContain(leaked);
    expect(container.textContent).not.toMatch(/\b0 respondents\b/);
  });

  it("explains why results are unavailable using the API reason", () => {
    show({ phase: "unavailable", unavailableReason: "after_closing" });
    expect(screen.getByTestId("results-unavailable")).toHaveTextContent("released when the survey closes");
  });

  it("names the audience when results are audience-restricted", () => {
    show({ phase: "unavailable", unavailableReason: "audience_restricted" }, "ELIGIBLE_MEMBERS");
    expect(screen.getByTestId("results-unavailable")).toHaveTextContent("Eligible members");
  });

  it("states clearly when live updates are unavailable", () => {
    show({ doc: null, phase: "error", error: new Error("x"), connection: "failed" });
    expect(screen.getByText(/Live updates unavailable/)).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Figures are hidden");
    expect(screen.getByRole("button", { name: "Reconnect" })).toBeInTheDocument();
  });
});
