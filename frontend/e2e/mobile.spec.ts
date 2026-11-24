import { expect, test, type Page } from "@playwright/test";

import { ADMIN, CREATOR, PARTICIPANT, findSurveyId, loginApi } from "./helpers";

async function noHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
}

/**
 * A real touch drag through Chrome's input pipeline (touchstart, many touchmoves, touchend),
 * so the browser's own scrolling, scroll snap and click suppression are what is tested.
 * dx < 0 drags the finger left (next card); dy < 0 drags up (page scrolls down).
 */
async function touchScroll(page: Page, dx: number, dy: number, at?: { x: number; y: number }) {
  const cdp = await page.context().newCDPSession(page);
  const size = page.viewportSize()!;
  const x0 = at?.x ?? (dx < 0 ? size.width * 0.8 : size.width * 0.2);
  const y0 = at?.y ?? 360;
  const steps = 10;
  const send = (type: string, x?: number, y?: number) =>
    cdp.send("Input.dispatchTouchEvent", {
      type,
      touchPoints: x === undefined ? [] : [{ x, y }],
    } as never);
  await send("touchStart", x0, y0);
  for (let i = 1; i <= steps; i++) {
    await send("touchMove", x0 + (dx * i) / steps, y0 + (dy * i) / steps);
    await page.waitForTimeout(16);
  }
  await send("touchEnd");
  await cdp.detach();
}

/** Waits until the swipe track and the page have stopped moving (smooth scrolls finished). */
async function trackIdle(page: Page) {
  let last = "";
  await expect
    .poll(
      async () => {
        const now = await page.evaluate(
          () =>
            `${document.querySelector<HTMLElement>("[data-testid=swipe-track]")!.scrollLeft}/${window.scrollY}`,
        );
        const still = now === last;
        last = now;
        return still;
      },
      { intervals: [200] },
    )
    .toBe(true);
}

const activeSlide = (page: Page) =>
  page.getByRole("region", { name: "Open and upcoming surveys" }).locator("[data-active='true']");

for (const width of [320, 390]) {
  test(`mobile carousel @${width}: swipe, peek, snap, no arrows, dots, vertical scroll`, async ({
    browser,
  }) => {
    const ctx = await browser.newContext({
      viewport: { width, height: 740 },
      hasTouch: true,
      isMobile: true,
    });
    const page = await ctx.newPage();
    const results: string[] = [];
    const forbidden: string[] = [];
    const warnings: string[] = [];
    page.on(
      "request",
      (r) => /\/surveys\/[^/]+\/results\/$/.test(new URL(r.url()).pathname) && results.push(r.url()),
    );
    page.on("response", (r) => r.status() === 403 && forbidden.push(r.url()));
    page.on("console", (m) => /WebSocket is closed/.test(m.text()) && warnings.push(m.text()));

    await page.goto("/");
    const region = page.getByRole("region", { name: "Open and upcoming surveys" });
    await expect(activeSlide(page)).toHaveAttribute("aria-label", /^Survey 1 of (\d+)$/);
    await noHorizontalOverflow(page);

    // Card width is viewport minus 44 px; ~14 px of the next card peeks in.
    const first = (await activeSlide(page).boundingBox())!;
    expect(Math.round(first.width)).toBe(width - 44);
    const second = (await region.getByRole("group").nth(1).boundingBox())!;
    const peek = width - second.x;
    expect(peek).toBeGreaterThanOrEqual(12);
    expect(peek).toBeLessThanOrEqual(16);

    // No arrow buttons on screen (the screen-reader ones are visually hidden).
    for (const name of ["Previous survey", "Next survey"]) {
      const box = await page.getByRole("button", { name }).boundingBox();
      expect(box === null || (box.width <= 1 && box.height <= 1)).toBe(true);
    }
    await expect(page.getByText("Swipe left or right to explore surveys")).toBeVisible();

    // Only the current card talks to the results API.
    const href = await activeSlide(page).getByRole("link").first().getAttribute("href");
    const currentId = href!.split("/").pop()!;
    await page.waitForTimeout(1200);
    for (const url of results) expect(url).toContain(currentId);

    // Swipe left = next, right = previous; snaps to exactly one card.
    await touchScroll(page, -200, 0);
    await expect(activeSlide(page)).toHaveAttribute("aria-label", /^Survey 2 of/);
    // Neither neighbour (1 behind, 3 ahead) is ever requested while card 2 is current.
    const thirdHref = await region.getByRole("group").nth(2).getByRole("link").first().getAttribute("href");
    await page.waitForTimeout(1000);
    expect(results.filter((u) => u.includes(thirdHref!.split("/").pop()!))).toEqual([]);
    await touchScroll(page, 200, 0);
    await expect(activeSlide(page)).toHaveAttribute("aria-label", /^Survey 1 of/);
    await expect(page).toHaveURL(/\/$/); // swiping never opened a card
    // The first card is the boundary: swiping right again stays put.
    await touchScroll(page, 200, 0);
    await expect(activeSlide(page)).toHaveAttribute("aria-label", /^Survey 1 of/);
    await noHorizontalOverflow(page);

    // Pagination dots.
    await page.getByRole("button", { name: /Go to survey 4:/ }).click();
    await trackIdle(page);
    await expect(activeSlide(page)).toHaveAttribute("aria-label", /^Survey 4 of/);
    await page.getByRole("button", { name: /Go to survey 1:/ }).click();
    await trackIdle(page);
    await expect(activeSlide(page)).toHaveAttribute("aria-label", /^Survey 1 of/);

    // Vertical scrolling still works over a card and does not change the card.
    await touchScroll(page, 0, -300, { x: width / 2, y: 500 });
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
    await expect(activeSlide(page)).toHaveAttribute("aria-label", /^Survey 1 of/);
    await page.evaluate(() => window.scrollTo(0, 0));

    // Quick swiping through several cards: no refused requests, no WebSocket warnings.
    for (let i = 0; i < 4; i++) await touchScroll(page, -200, 0);
    await page.waitForTimeout(1200);
    expect(forbidden).toEqual([]);
    expect(warnings).toEqual([]);

    // The jump to card 1 left it centred.
    await page.getByRole("button", { name: /Go to survey 1:/ }).click();
    await trackIdle(page);
    const landed = (await activeSlide(page).boundingBox())!;
    expect(Math.abs(landed.x + landed.width / 2 - width / 2)).toBeLessThanOrEqual(2);
    await ctx.close();
  });
}

test("a tap on a card's button opens the survey; a swipe that starts on it does not", async ({ browser }) => {
  const open = async () => {
    const ctx = await browser.newContext({
      viewport: { width: 390, height: 740 },
      hasTouch: true,
      isMobile: true,
    });
    const page = await ctx.newPage();
    await page.goto("/");
    await expect(activeSlide(page)).toHaveAttribute("aria-label", /^Survey 1 of/);
    await page.waitForTimeout(1500); // live results may still resize the card
    const cta = activeSlide(page).getByRole("link", { name: /^View/ }).first();
    return { ctx, page, cta, box: (await cta.boundingBox())! };
  };

  // Swiping with the finger starting right on the button must not open the survey.
  const swiped = await open();
  const c = { x: swiped.box.x + swiped.box.width / 2, y: swiped.box.y + swiped.box.height / 2 };
  await touchScroll(swiped.page, -200, 0, c);
  await expect(activeSlide(swiped.page)).toHaveAttribute("aria-label", /^Survey 2 of/);
  await swiped.page.waitForTimeout(500);
  await expect(swiped.page).toHaveURL(/\/$/);
  await swiped.ctx.close();

  // A plain tap opens it.
  const tapped = await open();
  await tapped.cta.tap();
  await expect(tapped.page).toHaveURL(/\/surveys\//);
  await tapped.ctx.close();
});

test("desktop-width carousel is unchanged: arrows and neighbours", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  await page.goto("/");
  const region = page.getByRole("region", { name: "Open and upcoming surveys" });
  await expect(region.getByRole("button", { name: "Next survey" })).toBeVisible();
  await expect(region.getByRole("button", { name: "Previous survey" })).toBeVisible();
  await expect(region.getByRole("group")).toHaveCount(1);
  await expect(page.getByText("Swipe left or right to explore surveys")).toHaveCount(0);
  await region.getByRole("button", { name: "Next survey" }).click();
  await expect(region.getByRole("group")).toHaveAttribute("aria-label", /^Survey 2 of/);
  await ctx.close();
});

test("mobile layouts have no horizontal overflow", async ({ browser, request }) => {
  const five = await findSurveyId(request, "exactly five");
  for (const [email, paths] of [
    [null, ["/", "/browse", "/login", "/register", `/surveys/${five}`, "/about"]],
    [PARTICIPANT, ["/", "/my-responses", "/account", `/surveys/${five}`]],
    [
      CREATOR,
      ["/creator", "/creator/surveys", "/creator/surveys/new", "/creator/results", "/creator/organization"],
    ],
    [ADMIN, ["/admin", "/admin/surveys", "/admin/moderation", "/admin/memberships", "/admin/logs"]],
  ] as const) {
    const ctx = await browser.newContext({
      viewport: { width: 390, height: 844 },
      isMobile: true,
      hasTouch: true,
    });
    if (email) await loginApi(ctx, email);
    const page = await ctx.newPage();
    for (const path of paths) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      await noHorizontalOverflow(page);
    }
    await ctx.close();
  }
});
