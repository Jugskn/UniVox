import { expect, test, type Page } from "@playwright/test";

import { ADMIN, CREATOR, PARTICIPANT, findSurveyId, loginApi } from "./helpers";

async function noHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
}

/**
 * A real touch drag through Chrome's input pipeline (touchstart, many touchmoves, touchend),
 * so the browser's own touch-action handling, pointer events and click suppression are what is
 * tested. dx < 0 drags the finger left (next card); dy < 0 drags up (page scrolls down).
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

/** Waits until the cards and the page have stopped moving. */
async function trackIdle(page: Page) {
  let last = "";
  await expect
    .poll(
      async () => {
        const now = await page.evaluate(() => {
          const cards = document.querySelectorAll<HTMLElement>("[data-testid=swipe-track] > *");
          return `${Array.from(cards)
            .map((c) => c.style.transform)
            .join("|")}/${window.scrollY}`;
        });
        const still = now === last;
        last = now;
        return still;
      },
      { intervals: [200] },
    )
    .toBe(true);
}

const REGION = "Open and upcoming surveys";
const slides = (page: Page) => page.locator("[data-testid=swipe-track] > *");
const activeSlide = (page: Page) =>
  page.getByRole("region", { name: REGION }).locator("[data-active='true']");

async function expectCentred(page: Page, width: number) {
  await trackIdle(page);
  const box = (await activeSlide(page).boundingBox())!;
  expect(Math.abs(box.x + box.width / 2 - width / 2)).toBeLessThanOrEqual(2);
}

for (const width of [320, 360, 390, 430]) {
  test(`mobile carousel @${width}: newest first, centred, circular swipe, vertical scroll`, async ({
    browser,
    request,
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

    // The public list does not expose publication times; the backend tests cover the ordering.
    const listed = await (
      await request.get("/api/v1/surveys/?status=ACTIVE&status=SCHEDULED&ordering=-published_at&page_size=20")
    ).json();
    const newest = listed.results[0];

    await page.goto("/");
    await expect(activeSlide(page)).toHaveAttribute("aria-label", /^Survey 1 of (\d+)$/);
    const total = await slides(page).count();
    await expect(activeSlide(page).locator("h2")).toHaveText(newest.title);
    await noHorizontalOverflow(page);

    // Centred card, viewport minus 44 px, with ~14 px of each neighbour (circular).
    await expectCentred(page, width);
    expect(Math.round((await activeSlide(page).boundingBox())!.width)).toBe(width - 44);
    const next = (await slides(page).nth(1).boundingBox())!;
    const previous = (await slides(page)
      .nth(total - 1)
      .boundingBox())!;
    for (const peek of [width - next.x, previous.x + previous.width]) {
      expect(peek).toBeGreaterThanOrEqual(12);
      expect(peek).toBeLessThanOrEqual(16);
    }
    for (const name of ["Previous survey", "Next survey"]) {
      await expect(page.getByRole("button", { name })).toBeVisible();
    }
    await expect(page.getByText("Swipe left or right to explore surveys")).toBeVisible();

    // Only the current card talks to the results API.
    const href = await activeSlide(page).locator("a").first().getAttribute("href");
    await page.waitForTimeout(1200);
    for (const url of results) expect(url).toContain(href!.split("/").pop()!);

    // Right from the first card wraps to the last; left brings the first back.
    await touchScroll(page, 200, 0);
    await expect(activeSlide(page)).toHaveAttribute("aria-label", `Survey ${total} of ${total}`);
    await expectCentred(page, width);
    await touchScroll(page, -200, 0);
    await expect(activeSlide(page)).toHaveAttribute("aria-label", `Survey 1 of ${total}`);
    await touchScroll(page, -200, 0);
    await expect(activeSlide(page)).toHaveAttribute("aria-label", `Survey 2 of ${total}`);
    await expectCentred(page, width);
    await expect(page).toHaveURL(/\/$/); // swiping never opened a card
    await noHorizontalOverflow(page);

    // Chrome's emulated touch sometimes gives no click for the first tap after a horizontal drag
    // (reproduced on a bare page without UniVox code), so spend one tap on plain text first.
    await page.getByText("Swipe left or right to explore surveys").tap();

    // Arrows wrap too, and the dots jump anywhere.
    await page.getByRole("button", { name: "Previous survey" }).tap();
    await page.getByRole("button", { name: "Previous survey" }).tap();
    await expect(activeSlide(page)).toHaveAttribute("aria-label", `Survey ${total} of ${total}`);
    await page.getByRole("button", { name: /Go to survey 4:/ }).tap();
    await expect(activeSlide(page)).toHaveAttribute("aria-label", `Survey 4 of ${total}`);
    await expectCentred(page, width);
    await page.getByRole("button", { name: /Go to survey 1:/ }).tap();

    // Tapping the visible edge of a neighbour brings it to the centre.
    await trackIdle(page);
    const card = (await activeSlide(page).boundingBox())!;
    await page.touchscreen.tap(width - 6, card.y + 60);
    await expect(activeSlide(page)).toHaveAttribute("aria-label", `Survey 2 of ${total}`);
    await expect(page).toHaveURL(/\/$/);

    // Vertical scrolling still works over a card and does not change the card.
    await page.getByRole("button", { name: /Go to survey 1:/ }).tap();
    await trackIdle(page);
    await touchScroll(page, 0, -300, { x: width / 2, y: 500 });
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
    await expect(activeSlide(page)).toHaveAttribute("aria-label", `Survey 1 of ${total}`);
    await page.evaluate(() => window.scrollTo(0, 0));

    // All the way round: no refused requests, no WebSocket warnings, still centred.
    for (let i = 0; i < total; i++) {
      await touchScroll(page, -200, 0);
      await trackIdle(page);
    }
    await expect(activeSlide(page)).toHaveAttribute("aria-label", `Survey 1 of ${total}`);
    await page.waitForTimeout(1200);
    expect(forbidden).toEqual([]);
    expect(warnings).toEqual([]);

    // Rotation keeps the same card centred.
    await touchScroll(page, -200, 0);
    await page.setViewportSize({ width: 740, height: width });
    await expect(activeSlide(page)).toHaveAttribute("aria-label", `Survey 2 of ${total}`);
    await expectCentred(page, 740);
    await noHorizontalOverflow(page);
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

test("mobile layouts have no horizontal overflow and no zoom-on-focus fields", async ({
  browser,
  request,
}) => {
  test.setTimeout(180_000);
  const five = await findSurveyId(request, "exactly five");
  for (const [email, paths] of [
    [null, ["/", "/browse", "/login", "/register", `/surveys/${five}`, "/about"]],
    [PARTICIPANT, ["/", "/my-responses", "/account", `/surveys/${five}`]],
    [
      CREATOR,
      ["/creator", "/creator/surveys", "/creator/surveys/new", "/creator/results", "/creator/organization"],
    ],
    [
      ADMIN,
      [
        "/admin",
        "/admin/surveys",
        "/admin/organizations",
        "/admin/moderation",
        "/admin/memberships",
        "/admin/logs",
      ],
    ],
  ] as const) {
    const ctx = await browser.newContext({
      viewport: { width: 390, height: 844 },
      isMobile: true,
      hasTouch: true,
    });
    if (email) await loginApi(ctx, email);
    const page = await ctx.newPage();
    for (const width of [320, 390]) {
      await page.setViewportSize({ width, height: 700 });
      for (const path of paths) {
        await page.goto(path);
        await page.waitForLoadState("networkidle");
        await noHorizontalOverflow(page);
        const zooming = await page
          .locator("input:not([type=checkbox], [type=radio], [type=file]), select, textarea")
          .evaluateAll((els) => els.filter((e) => parseFloat(getComputedStyle(e).fontSize) < 16).length);
        expect(zooming, `${path} @${width}`).toBe(0);
      }
    }
    await ctx.close();
  }
});

test("phone dialogs fit the screen and the navigation drawer closes", async ({ browser }) => {
  const ctx = await browser.newContext({
    viewport: { width: 320, height: 568 },
    isMobile: true,
    hasTouch: true,
  });
  await loginApi(ctx, ADMIN);
  const page = await ctx.newPage();
  await page.goto("/admin/memberships");

  const opener = page.getByRole("button", { name: "Open navigation" });
  await opener.tap();
  await page.getByRole("button", { name: "Close menu" }).tap();
  await expect(page.getByRole("button", { name: "Close menu" })).toHaveCount(0);
  await opener.tap();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Close menu" })).toHaveCount(0);
  await expect(opener).toBeFocused();

  await page.getByRole("button", { name: /Add record/ }).tap();
  const dialog = page.getByRole("dialog");
  for (const size of [
    { width: 320, height: 568 },
    { width: 568, height: 320 },
  ]) {
    await page.setViewportSize(size);
    const box = (await dialog.boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.y).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(size.width);
    expect(box.y + box.height).toBeLessThanOrEqual(size.height);
    for (const name of ["Save", "Close dialog"]) {
      const button = dialog.getByRole("button", { name, exact: true });
      await button.scrollIntoViewIfNeeded();
      await expect(button).toBeInViewport({ ratio: 1 });
    }
  }
  await ctx.close();
});
