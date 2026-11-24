import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { ADMIN, CREATOR, PARTICIPANT, loginUi } from "./helpers";

/**
 * Automated accessibility scan (axe-core, WCAG 2.0/2.1 A and AA rules) of the main screens of
 * every role. Automated rules catch only part of the problems; keyboard and screen-reader
 * checks remain manual (docs/PHASE6_EVIDENCE.md). Fails on serious or critical violations.
 */
async function scan(page: Page, label: string): Promise<string[]> {
  await page.waitForLoadState("networkidle");
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  return results.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map(
      (v) =>
        `${label}: ${v.id} (${v.impact}) ${v.nodes
          .slice(0, 3)
          .map(
            (n) => `${n.target.join(" ")} [${(n.any[0]?.message ?? n.failureSummary ?? "").slice(0, 160)}]`,
          )
          .join(" | ")}`,
    );
}

const PUBLIC = ["/", "/browse", "/about", "/login", "/register", "/forgot-password"];
const PARTICIPANT_PAGES = ["/my-responses", "/account"];
const CREATOR_PAGES = [
  "/creator",
  "/creator/surveys",
  "/creator/surveys/new",
  "/creator/results",
  "/creator/organization",
];
const ADMIN_PAGES = [
  "/admin",
  "/admin/surveys",
  "/admin/organizations",
  "/admin/accreditations",
  "/admin/moderation",
  "/admin/memberships",
  "/admin/users",
  "/admin/colleges",
  "/admin/logs",
];

for (const [role, email, pages] of [
  ["visitor", null, PUBLIC],
  ["participant", PARTICIPANT, PARTICIPANT_PAGES],
  ["creator", CREATOR, CREATOR_PAGES],
  ["administrator", ADMIN, ADMIN_PAGES],
] as const) {
  test(`accessibility scan: ${role} screens`, async ({ page }) => {
    if (email) await loginUi(page, email);
    const found: string[] = [];
    for (const path of pages) {
      await page.goto(path);
      found.push(...(await scan(page, `${role} ${path}`)));
    }
    expect(found, found.join(String.fromCharCode(10))).toEqual([]);
  });
}
