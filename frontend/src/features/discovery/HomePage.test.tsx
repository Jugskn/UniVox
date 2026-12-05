import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { survey as fixture } from "@/test/fixtures";
import { mockFetch, renderApp } from "@/test/utils";
import { HomePage } from "./HomePage";

const survey = (id: string, title: string) => fixture({ id, title });

function setup(initial: ReturnType<typeof survey>[]) {
  const list = { current: initial };
  const queries: URLSearchParams[] = [];
  mockFetch({
    "GET /api/v1/auth/me": { status: 401, body: { error: { code: "not_authenticated" } } },
    "GET /api/v1/surveys/": ({ url }) => {
      queries.push(url.searchParams);
      return { body: { count: list.current.length, next: null, previous: null, results: list.current } };
    },
    "GET /api/v1/surveys/*": { status: 403, body: { error: { code: "results_unavailable" } } },
  });
  const { client } = renderApp(<HomePage />);
  const refresh = () => act(() => client.refetchQueries({ queryKey: ["surveys", "carousel"] }));
  return { list, queries, refresh };
}

const currentTitle = () => screen.getByRole("group").querySelector("h2")?.textContent;

describe("HomePage carousel order", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("asks for the newest publication first and centres it on arrival", async () => {
    const { queries } = setup([survey("n", "Newest"), survey("o", "Older")]);
    await waitFor(() => expect(currentTitle()).toBe("Newest"));
    expect(queries[0]!.get("ordering")).toBe("-published_at");
    expect(queries[0]!.getAll("status")).toEqual(["ACTIVE", "SCHEDULED"]);
  });

  it("stays on the survey being browsed when a newer one is published", async () => {
    const { list, refresh } = setup([survey("a", "Alpha"), survey("b", "Bravo")]);
    await waitFor(() => expect(currentTitle()).toBe("Alpha"));
    list.current = [survey("z", "Brand new"), ...list.current];
    await refresh();
    expect(await screen.findByRole("button", { name: /Brand new/ })).toBeInTheDocument();
    expect(currentTitle()).toBe("Alpha");

    await userEvent.click(screen.getByRole("button", { name: "Next survey" }));
    expect(currentTitle()).toBe("Bravo");
    // The current survey disappears: the one now in its place takes over.
    list.current = list.current.filter((s) => s.id !== "b");
    await refresh();
    await waitFor(() => expect(currentTitle()).toBe("Alpha"));
  });
});
