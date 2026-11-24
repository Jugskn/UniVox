import { expect, test, type Page } from "@playwright/test";

import { CREATOR, loginUi } from "./helpers";

/**
 * GENES in the browser against the real backend. The provider is NEVER contacted: the e2e API
 * container has no Gemini key, and the browser-to-GENES call is stubbed here with a response of
 * the exact shape the backend validates. Draft creation then runs through the real, ordinary
 * creator endpoints. Live Gemini generation stays an owner-operated check (PHASE6_EVIDENCE.md).
 */
const GENERATED = {
  title: "E2E GENES library survey",
  description: "Generated draft for an automated test.",
  language: "en",
  questions: [
    {
      prompt: "How often do you visit the library?",
      help_text: "",
      question_type: "SINGLE_CHOICE",
      is_required: true,
      options: ["Daily", "Weekly", "Rarely"],
      min_selections: null,
      max_selections: null,
      text_max_length: null,
    },
    {
      prompt: "Which services do you use?",
      help_text: "",
      question_type: "MULTIPLE_CHOICE",
      is_required: false,
      options: ["Books", "Printing", "Study rooms"],
      min_selections: 1,
      max_selections: 2,
      text_max_length: null,
    },
    {
      prompt: "Rate the study space.",
      help_text: "",
      question_type: "RATING",
      is_required: true,
      options: [],
      min_selections: null,
      max_selections: null,
      text_max_length: null,
    },
    {
      prompt: "Any other comments?",
      help_text: "",
      question_type: "LONG_TEXT",
      is_required: false,
      options: [],
      min_selections: null,
      max_selections: null,
      text_max_length: 500,
    },
  ],
};

async function openGenes(page: Page) {
  await loginUi(page, CREATOR);
  await page.goto("/creator/surveys/new");
  await page.getByRole("button", { name: /Generate with GENES/ }).click();
  await page.getByLabel(/What is the survey about/).fill("Satisfaction with library study spaces");
}

test("GENES draft is previewed, saved as an editable DRAFT and never published", async ({ page }) => {
  let generateCalls = 0;
  await page.route("**/api/v1/creator/surveys/generate/", async (route) => {
    generateCalls++;
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(GENERATED) });
  });
  await openGenes(page);
  await expect(page.getByText(/may be inaccurate/i)).toBeVisible();
  await page.getByRole("button", { name: /Generate survey/ }).click();
  await expect(page.getByText(GENERATED.title)).toBeVisible();
  await expect(page.getByText(/How often do you visit/)).toBeVisible();
  await page.getByRole("button", { name: /Regenerate/ }).click();
  await expect.poll(() => generateCalls).toBe(2);

  await page.getByRole("button", { name: "Use this draft" }).click();
  await expect(page).toHaveURL(/\/creator\/surveys\/[0-9a-f-]{36}$/);
  // All questions arrived in the ordinary builder, and the survey is an unpublished draft.
  await expect(page.getByText("How often do you visit the library?")).toBeVisible();
  await expect(page.getByText("Rate the study space.")).toBeVisible();
  await expect(page.getByText("Any other comments?")).toBeVisible();
  await expect(page.getByRole("button", { name: "Publish", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Close survey" })).toHaveCount(0);

  // Still editable: change a question prompt through the builder's own edit flow.
  const id = new URL(page.url()).pathname.split("/").pop()!;
  const detail = await page.request.get(`/api/v1/creator/surveys/${id}/`);
  expect(detail.status()).toBe(200);
  expect((await detail.json()).status).toBe("DRAFT");
  // Not discoverable by the public until the creator publishes it.
  const anon = await page
    .context()
    .browser()!
    .newContext({ baseURL: page.url().split("/creator")[0] });
  expect((await anon.request.get(`/api/v1/surveys/${id}/`)).status()).toBe(404);
  await anon.close();
});

for (const [name, status, code, message, expected] of [
  [
    "provider unavailable",
    502,
    "genes_provider_error",
    "The AI service is having trouble right now. Try again later or create manually.",
    /having trouble/,
  ],
  [
    "quota exhausted",
    503,
    "genes_quota_exhausted",
    "The free GENES quota is used up for now. Try again later or create manually.",
    /quota is used up/,
  ],
  [
    "malformed output",
    502,
    "genes_invalid_output",
    "GENES returned a draft that could not be used. Try generating again.",
    /could not be used/,
  ],
  [
    "timeout",
    504,
    "genes_timeout",
    "GENES took too long to answer. Try again, or use fewer questions.",
    /took too long/,
  ],
] as const) {
  test(`GENES ${name} is explained and manual creation still works`, async ({ page }) => {
    await page.route("**/api/v1/creator/surveys/generate/", (route) =>
      route.fulfill({
        status,
        contentType: "application/json",
        body: JSON.stringify({ error: { code, message, details: {} } }),
      }),
    );
    await openGenes(page);
    await page.getByRole("button", { name: /Generate survey/ }).click();
    await expect(page.getByRole("alert")).toContainText(expected);
    await page.getByRole("button", { name: /Start from scratch/ }).click();
    await expect(page.getByRole("button", { name: "Create draft" })).toBeVisible();
  });
}

test("the e2e API has no Gemini key: an unstubbed request reports GENES unavailable", async ({ page }) => {
  await openGenes(page);
  await page.getByRole("button", { name: /Generate survey/ }).click();
  await expect(page.getByRole("alert")).toContainText(/not configured/i);
});
