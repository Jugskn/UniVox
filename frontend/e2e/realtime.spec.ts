/**
 * Phase 4 mandatory real-time scenarios (prompt §10), against the real Django Channels +
 * Redis backend. Includes the release-at-five notification not observed in Phase 3.
 */
import { expect, test, type WebSocketRoute } from "@playwright/test";

import { CREATOR, PARTICIPANT, answerQuestionnaire, findSurveyId, loginApi } from "./helpers";

test.describe.configure({ mode: "serial" });

test("results release at five, are suppressed after a withdrawal, and survive reconnection", async ({
  browser,
  request,
}) => {
  const surveyId = await findSurveyId(request, "below the privacy");

  // --- The viewer: a visitor watching the results page, socket routed so we can cut it.
  const viewerCtx = await browser.newContext();
  const viewer = await viewerCtx.newPage();
  const frames: string[] = [];
  let socket: WebSocketRoute | null = null;
  let connections = 0;
  await viewer.routeWebSocket(/\/ws\/v1\/surveys\//, (ws) => {
    connections++;
    socket = ws;
    const server = ws.connectToServer();
    server.onMessage((m) => {
      frames.push(String(m));
      ws.send(m);
    });
  });
  let resultsFetches = 0;
  viewer.on("request", (r) => {
    if (r.url().includes(`/surveys/${surveyId}/results/`)) resultsFetches++;
  });
  await viewer.goto(`/surveys/${surveyId}`);
  await expect(viewer.locator("[data-connection=open]")).toBeVisible();

  // 1. Three fictional respondents: withheld, no figures.
  await expect(viewer.getByTestId("results-withheld")).toBeVisible();
  await expect(viewer.getByTestId("results-released")).toHaveCount(0);

  // The participant answers (4th respondent): still withheld.
  const pCtx = await browser.newContext();
  await loginApi(pCtx, PARTICIPANT);
  const p = await pCtx.newPage();
  await p.goto(`/surveys/${surveyId}/answer`);
  await answerQuestionnaire(p);
  await p.getByRole("button", { name: "Submit answers" }).click();
  await expect(p.getByText("Thank you — your answers were submitted")).toBeVisible();
  await expect(viewer.getByTestId("results-withheld")).toBeVisible();
  await expect(viewer.getByTestId("respondent-count")).toHaveCount(0);

  // 2-4. The creator answers (5th respondent). The connected viewer gets the release
  // notification and shows the results WITHOUT a reload.
  const cCtx = await browser.newContext();
  await loginApi(cCtx, CREATOR);
  const c = await cCtx.newPage();
  await c.goto(`/surveys/${surveyId}/answer`);
  await answerQuestionnaire(c);
  await c.getByRole("button", { name: "Submit answers" }).click();
  await expect(c.getByText("Thank you — your answers were submitted")).toBeVisible();

  await expect(viewer.getByTestId("results-released")).toBeVisible();
  await expect(viewer.getByTestId("respondent-count")).toHaveText("5");
  const release = frames
    .map((f) => JSON.parse(f))
    .find((m) => m.type === "results.changed" && m.suppressed === false);
  expect(release, "release-specific results.changed (suppressed: false) received").toBeTruthy();
  expect(JSON.stringify(release)).not.toMatch(/count|answer|email/i); // data-free notice

  // 5-7. The participant withdraws: the viewer receives suppressed: true and the figures go.
  await p.goto(`/surveys/${surveyId}`);
  await p.getByRole("button", { name: "Withdraw my response" }).click();
  await p.getByLabel(/to confirm/).fill("WITHDRAW");
  await p.getByRole("button", { name: "Withdraw permanently" }).click();
  await expect(p.getByText("Your response was withdrawn")).toBeVisible();

  await expect(viewer.getByTestId("results-withheld")).toBeVisible();
  await expect(viewer.getByTestId("results-released")).toHaveCount(0);
  await expect(viewer.getByTestId("respondent-count")).toHaveCount(0);
  expect(
    frames.map((f) => JSON.parse(f)).some((m) => m.type === "results.changed" && m.suppressed === true),
  ).toBe(true);
  const html = await viewer.content();
  expect(html).not.toContain('data-testid="question-result"');

  // The withdrawn participant cannot answer again.
  await p.goto(`/surveys/${surveyId}`);
  await expect(p.getByTestId("participation-panel")).toHaveAttribute("data-state", "withdrawn");

  // 8-9. Controlled interruption: the client reconnects with backoff and resynchronizes.
  const before = resultsFetches;
  await socket!.close({ code: 1012, reason: "test interruption" });
  await expect(viewer.locator("[data-connection=reconnecting]")).toBeVisible();
  await expect(viewer.locator("[data-connection=open]")).toBeVisible({ timeout: 20_000 });
  expect(connections).toBeGreaterThanOrEqual(2);
  await expect.poll(() => resultsFetches).toBeGreaterThan(before);
  await expect(viewer.getByTestId("results-withheld")).toBeVisible();

  // 10a. In-app navigation closes the subscription (the routed socket sees the close).
  let navClosed = false;
  socket!.onClose(() => (navClosed = true));
  await viewer.getByRole("link", { name: "About" }).first().click();
  await expect(viewer).toHaveURL("/about");
  await expect(viewer.locator("[data-connection]")).toHaveCount(0);
  await expect.poll(() => navClosed).toBe(true);

  await Promise.all([viewerCtx.close(), pCtx.close(), cCtx.close()]);
});

test("logout closes the live subscription and clears protected figures", async ({ browser, request }) => {
  const surveyId = await findSurveyId(request, "results for the organization only");
  const ctx = await browser.newContext();
  await loginApi(ctx, CREATOR);
  const page = await ctx.newPage();
  const sockets: { closed: boolean }[] = [];
  page.on("websocket", (ws) => {
    if (!ws.url().includes("/ws/v1/")) return;
    const s = { closed: false };
    sockets.push(s);
    ws.on("close", () => (s.closed = true));
  });
  await page.goto(`/creator/surveys/${surveyId}/results`);
  await expect(page.locator("[data-connection=open]")).toBeVisible();
  await expect(page.getByTestId("results-released")).toBeVisible();

  await page.getByRole("button", { name: /Account menu/ }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL("/");
  await expect.poll(() => sockets.every((s) => s.closed)).toBe(true);
  await expect(page.getByTestId("results-released")).toHaveCount(0);
  // The same results are now refused to the visitor (CREATORS_AND_ADMINS audience).
  await page.goto(`/surveys/${surveyId}`);
  await expect(page.getByTestId("results-unavailable")).toBeVisible();
  await ctx.close();
});
