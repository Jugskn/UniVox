import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";

import { expect, type APIRequestContext, type BrowserContext, type Page } from "@playwright/test";

import { E2E_PASSWORD } from "./global-setup";

export const PARTICIPANT = "demo.participant@cmu.edu.ph";
export const CREATOR = "demo.creator@cmu.edu.ph";
export const ADMIN = "demo.admin@cmu.edu.ph";
export const PASSWORD = E2E_PASSWORD;
const ORIGIN = `http://localhost:${process.env.UNIVOX_E2E_FRONTEND_PORT ?? "5174"}`;
const API = `${ORIGIN}/api/v1`;

/** Signs in through the UI (exercises the real login form, CSRF and session cookie). */
export async function loginUi(page: Page, email: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("University email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
}

/** Signs a browser context in over the API (faster setup for secondary actors). */
export async function loginApi(context: BrowserContext, email: string, password = PASSWORD) {
  const req = context.request;
  await req.get(`${API}/auth/csrf`);
  const token = (await context.cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
  const res = await req.post(`${API}/auth/login`, {
    data: { email, password },
    headers: { "X-CSRFToken": token, Origin: ORIGIN },
  });
  expect(res.status()).toBe(200);
}

export async function findSurveyId(request: APIRequestContext, search: string): Promise<string> {
  const res = await request.get(`${API}/surveys/`, { params: { search } });
  const body = await res.json();
  const id = body.results?.[0]?.id;
  if (!id) throw new Error(`No discoverable survey matches "${search}"`);
  return id as string;
}

/**
 * Answers the open questionnaire generically: first option of choice questions, 4 stars,
 * "Hopeful" for required text; optional text is left blank. Ends on the review step.
 */
export async function answerQuestionnaire(page: Page, rating = "4") {
  await expect(page.getByRole("progressbar")).toBeVisible();
  for (let guard = 0; guard < 60; guard++) {
    if (await page.getByRole("heading", { name: "Review your answers" }).isVisible()) return;
    const fieldset = page.locator("fieldset").first();
    const legend = (await fieldset.locator("legend").innerText()).toLowerCase();
    const required = legend.includes("required");
    const radios = fieldset.getByRole("radio");
    const checkboxes = fieldset.getByRole("checkbox");
    const text = fieldset.locator("input[type=text], textarea");
    if ((await radios.count()) === 5 && (await fieldset.getByRole("radiogroup").count())) {
      await fieldset.getByText(rating, { exact: true }).click();
    } else if (await radios.count()) {
      if (!(await radios.first().isChecked())) await radios.first().check({ force: true });
    } else if (await checkboxes.count()) {
      if (!(await checkboxes.first().isChecked())) await checkboxes.first().check({ force: true });
    } else if ((await text.count()) && required) {
      await text.first().fill("Hopeful");
    }
    await page.getByRole("button", { name: /^(Next|Review)$/ }).click();
  }
  throw new Error("Questionnaire did not reach the review step");
}

/** Latest mocked OTP for `email` from the e2e mail folder (file-based email backend). */
export function latestOtp(email: string): string {
  const dir = resolve(
    import.meta.dirname,
    "..",
    "..",
    "docker-data",
    `${process.env.UNIVOX_E2E_DATA ?? "e2e"}-mail`,
  );
  const files = readdirSync(dir)
    .map((f) => join(dir, f))
    .sort((a, b) => statSync(b).mtimeMs - statSync(a).mtimeMs);
  for (const file of files) {
    const text = readFileSync(file, "utf-8");
    if (!text.toLowerCase().includes(email.toLowerCase())) continue;
    const match = text.match(/\b(\d{6})\b/);
    if (match) return match[1]!;
  }
  throw new Error(`No OTP email found for ${email}`);
}
