// Ad-hoc screenshot helper (not part of the test suite):
//   node e2e/screens.mjs <baseURL> <outDir> [email password] path...
import { chromium } from "@playwright/test";

const [, , base, out, maybeEmail, maybePw, ...rest] = process.argv;
const signedIn = maybeEmail?.includes("@");
const paths = signedIn ? rest : [maybeEmail, maybePw, ...rest].filter(Boolean);
const browser = await chromium.launch();
for (const vp of [
  { name: "desktop", width: 1440, height: 900 },
  { name: "mobile", width: 390, height: 844 },
]) {
  const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
  const page = await ctx.newPage();
  page.on("console", (m) => m.type() === "error" && console.log(`[console ${vp.name}]`, m.text()));
  if (signedIn) {
    await page.goto(`${base}/login`);
    await page.getByLabel("University email").fill(maybeEmail);
    await page.getByLabel("Password").fill(maybePw);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL((u) => !u.pathname.startsWith("/login"));
  }
  for (const p of paths) {
    await page.goto(`${base}${p}`);
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(600);
    const name = `${vp.name}${p.replace(/[^a-z0-9]+/gi, "_") || "_home"}.png`;
    await page.screenshot({ path: `${out}/${name}`, fullPage: true });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    console.log(name, overflow ? "HORIZONTAL OVERFLOW" : "ok");
  }
  await ctx.close();
}
await browser.close();
