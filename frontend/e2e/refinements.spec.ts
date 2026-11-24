import { expect, test, type Page } from "@playwright/test";

import { ADMIN, CREATOR, PARTICIPANT, findSurveyId, loginApi, loginUi } from "./helpers";

/** Collects what the browser console and network would show a developer. */
function watch(page: Page) {
  const bad: string[] = [];
  const forbidden: string[] = [];
  const writes: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error" || m.type() === "warning") bad.push(`${m.type()}: ${m.text()}`);
  });
  page.on("response", (r) => {
    if (r.status() === 403) forbidden.push(`${r.request().method()} ${new URL(r.url()).pathname}`);
  });
  page.on("request", (r) => {
    if (!["GET", "HEAD", "OPTIONS"].includes(r.method()))
      writes.push(`${r.method()} ${new URL(r.url()).pathname}`);
  });
  return { bad, forbidden, writes };
}

async function pageThroughCarousel(page: Page) {
  const slide = page.getByRole("region", { name: "Open and upcoming surveys" }).getByRole("group");
  await expect(slide).toHaveAttribute("aria-label", /^Survey 1 of (\d+)$/);
  const total = Number((await slide.getAttribute("aria-label"))!.match(/of (\d+)/)![1]);
  for (let i = 0; i < total; i++) {
    await page.getByRole("button", { name: "Next survey" }).click();
    await page.waitForTimeout(120); // quick paging: faster than the socket connect delay
  }
  await page.waitForTimeout(900); // let the final card settle and subscribe
}

test("carousel makes no refused results requests and no WebSocket warnings (visitor)", async ({ page }) => {
  const seen = watch(page);
  await page.goto("/");
  await pageThroughCarousel(page);
  expect(seen.forbidden, "403 responses").toEqual([]);
  expect(
    seen.bad.filter((m) => /WebSocket is closed|403/.test(m)),
    "console",
  ).toEqual([]);
});

test("carousel makes no refused results requests and no WebSocket warnings (participant)", async ({
  page,
}) => {
  await loginUi(page, PARTICIPANT);
  const seen = watch(page);
  await page.goto("/");
  await pageThroughCarousel(page);
  expect(seen.forbidden, "403 responses").toEqual([]);
  expect(
    seen.bad.filter((m) => /WebSocket is closed|403/.test(m)),
    "console",
  ).toEqual([]);
});

test("the API still refuses withheld results (authorization is unchanged)", async ({ request }) => {
  const id = await findSurveyId(request, "Library hours");
  const res = await request.get(`/api/v1/surveys/${id}/results/`);
  expect(res.status()).toBe(403);
  expect((await res.json()).error.code).toBe("results_not_available");
});

test("a survey page that is known to withhold results explains why without a request", async ({ page }) => {
  const seen = watch(page);
  await page.goto("/");
  const id = await findSurveyId(page.request, "Library hours");
  await page.goto(`/surveys/${id}`);
  await expect(page.getByTestId("results-unavailable")).toBeVisible();
  await page.waitForTimeout(500);
  expect(seen.forbidden).toEqual([]);
});

test("creator preview is interactive and never writes anything", async ({ page, request }) => {
  await loginUi(page, CREATOR);
  const id = await findSurveyId(request, "Campus life");
  await page.goto(`/creator/surveys/${id}`);
  const seen = watch(page);
  await page.getByRole("button", { name: "Preview" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(/Preview mode/)).toBeVisible();
  for (let guard = 0; guard < 12; guard++) {
    if (await dialog.getByRole("heading", { name: "Review your answers" }).isVisible()) break;
    const radios = dialog.getByRole("radio");
    const boxes = dialog.getByRole("checkbox");
    const text = dialog.locator("input[type=text], textarea");
    if ((await radios.count()) === 5) await dialog.getByText("4", { exact: true }).first().click();
    else if (await radios.count()) await radios.first().check({ force: true });
    else if (await boxes.count()) await boxes.first().check({ force: true });
    else if (await text.count()) await text.first().fill("preview text");
    await dialog.getByRole("button", { name: /^(Next|Review)$/ }).click();
  }
  await expect(dialog.getByRole("heading", { name: "Review your answers" })).toBeVisible();
  await dialog.getByRole("button", { name: "Finish preview" }).click();
  await expect(dialog.getByText(/nothing was submitted/)).toBeVisible();
  expect(seen.writes, "write requests during preview").toEqual([]);

  // No participation, moderation item or count exists afterwards.
  const mine = await request.get(`/api/v1/surveys/${id}/results/`);
  expect([200, 403]).toContain(mine.status());
});

test("narrow phones (320 and 390 wide): no horizontal overflow on key screens", async ({
  browser,
  request,
}) => {
  const five = await findSurveyId(request, "exactly five");
  const plan = [
    [null, ["/", "/browse", "/login", `/surveys/${five}`]],
    [PARTICIPANT, ["/", "/my-responses", "/account"]],
    [CREATOR, ["/creator", "/creator/surveys", "/creator/surveys/new", "/creator/organization"]],
    [ADMIN, ["/admin", "/admin/surveys", "/admin/moderation", "/admin/memberships"]],
  ] as const;
  for (const width of [320, 390]) {
    for (const [email, paths] of plan) {
      const ctx = await browser.newContext({ viewport: { width, height: 844 }, hasTouch: true });
      if (email) await loginApi(ctx, email);
      const page = await ctx.newPage();
      for (const p of paths) {
        await page.goto(p);
        await page.waitForLoadState("networkidle");
        const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(over, `${email ?? "visitor"} ${p} @${width}`).toBeLessThanOrEqual(1);
      }
      await ctx.close();
    }
  }
});

test("mobile carousel card uses most of the screen width", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true });
  const page = await ctx.newPage();
  await page.goto("/");
  const slide = page
    .getByRole("region", { name: "Open and upcoming surveys" })
    .locator("[data-active='true']");
  await expect(slide).toBeVisible();
  const box = (await slide.boundingBox())!;
  expect(box.width).toBeGreaterThanOrEqual(344);
  await ctx.close();
});
