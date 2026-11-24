import { expect, test } from "@playwright/test";

import { PARTICIPANT, answerQuestionnaire, findSurveyId, latestOtp, loginApi, loginUi } from "./helpers";

test.describe.configure({ mode: "serial" });

test("visitors browse the carousel and search without signing in", async ({ page }) => {
  await page.goto("/");
  const carousel = page.getByRole("region", { name: "Open and upcoming surveys" });
  await expect(carousel).toBeVisible();
  const slide = carousel.getByRole("group");
  await expect(slide).toHaveAttribute("aria-label", /^Survey 1 of \d+$/);
  await page.getByRole("button", { name: "Next survey" }).click();
  await expect(slide).toHaveAttribute("aria-label", /^Survey 2 of/);
  await page.keyboard.press("ArrowLeft"); // focus stays on the arrow inside the carousel
  await expect(slide).toHaveAttribute("aria-label", /^Survey 1 of/);

  await page.getByRole("link", { name: "Browse" }).first().click();
  await page.getByRole("searchbox", { name: "Search surveys" }).fill("frozen snapshot");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByText("1 survey found")).toBeVisible();
  await page.getByRole("link", { name: /closed with a frozen snapshot/ }).click();
  await expect(page.getByRole("link", { name: "Sign in to answer" })).toBeVisible();
});

test("participant login, eligibility states, submission, duplicate prevention and revision", async ({
  page,
  request,
}) => {
  await loginUi(page, PARTICIPANT);
  await expect(page.getByRole("heading", { name: /Hi, Demo!/ })).toBeVisible();

  // Ineligible (college rule from the membership record) — no answer button.
  const capstone = await findSurveyId(request, "capstone");
  await page.goto(`/surveys/${capstone}`);
  await expect(page.getByTestId("participation-panel")).toHaveAttribute("data-state", "ineligible");
  await expect(page.getByRole("link", { name: "Answer survey" })).toHaveCount(0);

  // Answer a survey that allows revisions.
  const revisable = await findSurveyId(request, "revisions and");
  await page.goto(`/surveys/${revisable}`);
  await page.getByRole("link", { name: "Answer survey" }).click();
  await answerQuestionnaire(page);
  await page.getByRole("button", { name: "Submit answers" }).click();
  await expect(page.getByText("Thank you — your answers were submitted")).toBeVisible();
  await expect(page.getByTestId("participation-panel")).toHaveAttribute("data-state", "submitted");

  // Duplicate prevention: going back to the questionnaire and submitting is refused (409).
  await page.goto(`/surveys/${revisable}/answer`);
  await answerQuestionnaire(page);
  await page.getByRole("button", { name: "Submit answers" }).click();
  await expect(page.getByText(/already answered this survey/)).toBeVisible();

  // Revision: prefilled, replaced, still one respondent.
  await page.goto(`/surveys/${revisable}`);
  await page.getByRole("link", { name: "Review and revise answers" }).click();
  await answerQuestionnaire(page, "1");
  await page.getByRole("button", { name: "Save revision" }).click();
  await expect(page.getByText("Your revision was saved")).toBeVisible();
  await expect(page.getByText(/revised 1 time/)).toBeVisible();

  await page.getByRole("link", { name: "My Responses" }).first().click();
  await expect(page.getByRole("link", { name: /revisions and a withdrawal/ })).toBeVisible();
});

test("results timing and audience are enforced for visitors", async ({ page, request }) => {
  const afterClosing = await findSurveyId(request, "Intramurals");
  await page.goto(`/surveys/${afterClosing}`);
  await expect(page.getByTestId("results-unavailable")).toBeVisible(); // ELIGIBLE_MEMBERS audience
  const orgOnly = await findSurveyId(request, "organization only");
  await page.goto(`/surveys/${orgOnly}`);
  await expect(page.getByTestId("results-unavailable")).toContainText(/restricted audience|shared with/);
  const afterParticipation = await findSurveyId(request, "results after participation");
  await page.goto(`/surveys/${afterParticipation}`);
  await expect(page.getByTestId("results-unavailable")).toContainText("after they submit");
});

test("registration with OTP for an unregistered membership record, then sign in", async ({
  page,
  browser,
}) => {
  // Find an unlinked synthetic membership record as the administrator.
  const adminCtx = await browser.newContext();
  await loginApi(adminCtx, "demo.admin@cmu.edu.ph");
  const res = await adminCtx.request.get("/api/v1/admin/memberships/", {
    params: { linked: "false", status: "ACTIVE", page_size: 1 },
  });
  const email: string = (await res.json()).results[0].institutional_email;
  await adminCtx.close();

  await page.goto("/register");
  await page.getByLabel("University email").fill("someone@gmail.com");
  await page.getByRole("button", { name: "Send verification code" }).click();
  await expect(page.getByText(/ending in @cmu.edu.ph/)).toBeVisible();

  await page.getByLabel("University email").fill(email);
  await page.getByRole("button", { name: "Send verification code" }).click();
  await expect(page.getByRole("button", { name: /Resend code in \d+s/ })).toBeDisabled();
  await expect
    .poll(() => {
      try {
        return latestOtp(email);
      } catch {
        return "";
      }
    })
    .toMatch(/^\d{6}$/);
  await page.getByLabel("6-digit code").fill(latestOtp(email));
  await page.getByRole("button", { name: "Verify code" }).click();
  await page.getByLabel(/^Display name/).fill("New Member");
  await page.getByLabel(/^New password/).fill("A-long-e2e-passw0rd");
  await page.getByLabel(/^Confirm password/).fill("A-long-e2e-passw0rd");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText("Your account is ready")).toBeVisible();
  await expect(page.getByText(/membership record is linked/)).toBeVisible();
  await page.getByRole("link", { name: "Sign in" }).click();
  await loginUi(page, email, "A-long-e2e-passw0rd");
  await expect(page.getByRole("heading", { name: /Hi, New!/ })).toBeVisible();
});

test("participants cannot reach creator or admin areas, in the UI or the API", async ({ page, context }) => {
  await loginApi(context, PARTICIPANT);
  await page.goto("/admin");
  await expect(page.getByRole("heading", { name: /don't have access/ })).toBeVisible();
  await page.goto("/creator");
  await expect(page.getByRole("heading", { name: /don't have access/ })).toBeVisible();
  expect((await context.request.get("/api/v1/admin/surveys/")).status()).toBe(403);
  expect((await context.request.get("/api/v1/creator/surveys/")).status()).toBe(403);
});
