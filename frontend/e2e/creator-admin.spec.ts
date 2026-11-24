import { expect, test } from "@playwright/test";

import { ADMIN, CREATOR, PARTICIPANT, findSurveyId, loginApi, loginUi } from "./helpers";

test.describe.configure({ mode: "serial" });

test("creator drafts, builds, publishes and closes a survey", async ({ page, request }) => {
  await loginUi(page, CREATOR);
  await expect(page).toHaveURL("/creator");
  await expect(page.getByRole("heading", { name: "Surveyor Dashboard" })).toBeVisible();

  await page.getByRole("link", { name: "Create Survey" }).first().click();
  await page.getByLabel(/^Title/).fill("E2E shuttle poll");
  await page.getByLabel(/^Description/).fill("Synthetic end-to-end test survey.");
  await page.getByRole("button", { name: "Create draft" }).click();
  await expect(page.getByText("Draft created.")).toBeVisible();

  // Readiness blocks publication until a question exists.
  await expect(page.getByText("Fix these before publishing")).toBeVisible();
  await page.getByRole("button", { name: "Add question" }).click();
  await page.getByRole("textbox", { name: /^Question */ }).fill("Would you ride a Saturday shuttle?");
  await page.getByLabel("Option 1", { exact: true }).fill("Yes");
  await page.getByLabel("Option 2", { exact: true }).fill("No");
  await page.getByRole("button", { name: "Add question" }).last().click();
  await expect(page.getByText("Would you ride a Saturday shuttle?")).toBeVisible();

  // Settings: live results for everyone, revisions allowed.
  await page.getByRole("tab", { name: "Settings and audience" }).click();
  await page.getByRole("radio", { name: /Live results/ }).check();
  await page.getByRole("radio", { name: /^Everyone$/ }).check();
  await page.getByLabel(/Allow respondents to revise/).check();
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("Settings saved.")).toBeVisible();

  await page.getByRole("button", { name: "Publish", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Publish now" }).click();
  await expect(page.getByRole("button", { name: "Close survey" })).toBeVisible();
  await page.getByRole("tab", { name: /Questions/ }).click();
  await expect(page.getByText(/Questions are locked/)).toBeVisible();

  // It is discoverable now.
  const id = new URL(page.url()).pathname.split("/").pop()!;
  const pub = await request.get(`/api/v1/surveys/${id}/`);
  expect(pub.status()).toBe(200);
  expect((await pub.json()).status).toBe("ACTIVE");

  // Results page (oversight) is withheld below five.
  await page.getByRole("link", { name: "Results" }).click();
  await expect(page.getByTestId("results-withheld")).toBeVisible();
  await page.getByRole("link", { name: "Back to survey", exact: true }).click();

  await page.getByRole("button", { name: "Close survey" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Close survey" }).click();
  await expect(page.getByRole("button", { name: "Close survey" })).toHaveCount(0);
});

test("accreditation request by a member, reviewed by an administrator", async ({ browser }) => {
  const memberCtx = await browser.newContext();
  await loginApi(memberCtx, PARTICIPANT);
  const member = await memberCtx.newPage();
  await member.goto("/account");
  await member.getByRole("button", { name: "Request accreditation" }).click();
  const dialog = member.getByRole("dialog");
  await dialog.getByLabel(/^Organization name/).fill("E2E Robotics Guild");
  await dialog.getByLabel(/^Acronym/).fill("ERG");
  await dialog.getByLabel(/^Accreditation reference number/).fill("ACC-E2E-001");
  await dialog.getByRole("button", { name: "Submit request" }).click();
  const request = member.getByRole("listitem").filter({ hasText: "Ref. ACC-E2E-001" });
  await expect(request).toContainText("E2E Robotics Guild");
  await expect(request.getByText("pending", { exact: true })).toBeVisible();

  const adminCtx = await browser.newContext();
  const admin = await adminCtx.newPage();
  await loginUi(admin, ADMIN);
  await expect(admin).toHaveURL("/admin");
  await admin.getByRole("link", { name: /Accreditations/ }).click();
  await admin.getByRole("button", { name: "Approve E2E Robotics Guild" }).click();
  await admin
    .getByRole("dialog")
    .getByLabel(/^Reason/)
    .fill("Reference verified (E2E).");
  await admin.getByRole("dialog").getByRole("button", { name: "Approve" }).click();
  await expect(admin.getByRole("button", { name: "Approve E2E Robotics Guild" })).toHaveCount(0); // left the pending list

  await member.reload();
  await expect(
    member
      .getByRole("listitem")
      .filter({ hasText: "Ref. ACC-E2E-001" })
      .getByText("approved", { exact: true }),
  ).toBeVisible();

  // Assign the requesting member as creator of the new organization.
  await admin.getByRole("link", { name: "Organizations" }).click();
  await admin.getByRole("link", { name: "E2E Robotics Guild" }).click();
  await admin.getByRole("button", { name: "Assign creator" }).click();
  const assign = admin.getByRole("dialog");
  await assign.getByLabel("Find account by email").fill("demo.participant");
  await assign.getByRole("button", { name: /demo\.participant@cmu\.edu\.ph/ }).click();
  await assign.getByLabel(/^Reason/).fill("Organization representative (E2E).");
  await assign.getByRole("button", { name: /^Assign demo\.participant/ }).click();
  await expect(admin.getByRole("row", { name: /demo\.participant@cmu\.edu\.ph/ })).toContainText("Active");

  // The member now holds creator access (privileges refetched on navigation).
  await member.goto("/creator");
  await expect(member.getByRole("heading", { name: "Surveyor Dashboard" })).toBeVisible();

  // Revocation (D-032) ends the assignment; the former creator is locked out.
  await admin.getByRole("button", { name: "Revoke accreditation" }).click();
  await admin
    .getByRole("dialog")
    .getByLabel(/^Reason/)
    .fill("E2E revocation.");
  await admin.getByRole("dialog").getByRole("button", { name: "Revoke accreditation" }).click();
  await expect(admin.getByText("Accreditation revoked", { exact: true })).toBeVisible();
  await member.goto("/creator");
  await expect(member.getByRole("heading", { name: /don't have access/ })).toBeVisible();
  await Promise.all([memberCtx.close(), adminCtx.close()]);
});

test("administrator moderates public text and removes a survey", async ({ page, request }) => {
  await loginUi(page, ADMIN);
  await page.getByRole("link", { name: /Moderation/ }).click();
  await page.getByRole("button", { name: "Review" }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Handle with care")).toBeVisible();
  await dialog.getByLabel(/^Public version/).fill("The canteen queues are too long.");
  await dialog.getByLabel(/public version is de-identified/).check();
  const ack = dialog.getByLabel(/reviewed the flagged details/);
  if (await ack.count()) await ack.check();
  await dialog.getByRole("button", { name: "Approve public copy" }).click();
  await expect(dialog).toHaveCount(0);

  const target = await findSurveyId(request, "no responses yet");
  await page.goto(`/admin/surveys/${target}`);
  await expect(page.getByText("Participation (privacy-banded)")).toBeVisible();
  await page.getByRole("button", { name: "Remove survey" }).click();
  await page
    .getByRole("dialog")
    .getByLabel(/^Reason category/)
    .selectOption("SPAM");
  await page.getByRole("dialog").getByLabel(/^Note/).fill("E2E removal.");
  await page.getByRole("dialog").getByRole("button", { name: "Remove survey" }).click();
  await expect(
    page
      .getByRole("alert")
      .or(page.getByText("Removed", { exact: true }))
      .first(),
  ).toBeVisible();
  expect((await request.get(`/api/v1/surveys/${target}/`)).status()).toBe(404);

  await page.getByRole("link", { name: "Reports & Logs" }).click();
  await page.getByRole("tab", { name: "Removals" }).click();
  await expect(page.getByRole("rowheader", { name: /no responses yet/ })).toBeVisible();
  await page.getByRole("tab", { name: "Audit log" }).click();
  await expect(page.getByText("survey.removed").first()).toBeVisible();
});
