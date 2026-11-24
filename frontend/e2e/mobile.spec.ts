import { expect, test, type Page } from "@playwright/test";

import { ADMIN, CREATOR, PARTICIPANT, findSurveyId, loginApi } from "./helpers";

async function noHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
}

test("mobile carousel: one card, arrows, swipe and menu", async ({ page }) => {
  await page.goto("/");
  const slide = page.getByRole("region", { name: "Open and upcoming surveys" }).getByRole("group");
  await expect(slide).toHaveAttribute("aria-label", /^Survey 1 of/);
  await noHorizontalOverflow(page);
  const box = (await slide.boundingBox())!;
  const y = box.y + box.height / 2;
  await page.touchscreen.tap(box.x + box.width / 2, y); // focus the page
  await slide.dispatchEvent("pointerdown", {
    pointerType: "touch",
    pointerId: 7,
    clientX: box.x + box.width - 20,
    clientY: y,
    bubbles: true,
  });
  await slide.dispatchEvent("pointerup", {
    pointerType: "touch",
    pointerId: 7,
    clientX: box.x + 20,
    clientY: y,
    bubbles: true,
  });
  await expect(slide).toHaveAttribute("aria-label", /^Survey 2 of/);
  await page.getByRole("button", { name: "Next survey" }).click();
  await expect(slide).toHaveAttribute("aria-label", /^Survey 3 of/);
  await page.getByRole("button", { name: "Open menu" }).click();
  await expect(page.locator("#mobile-nav").getByRole("link", { name: "Browse" })).toBeVisible();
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
