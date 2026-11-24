import { execFileSync } from "node:child_process";
import { resolve } from "node:path";

/**
 * The only Compose project these tests may ever reset: "univox-e2e" by default, or another
 * "univox-e2e-*" project (E2E_PROJECT) with its own ports and media folder, so a second suite
 * run never touches the first one's data. Never the development stack.
 */
export const E2E_PROJECT = process.env.E2E_PROJECT ?? "univox-e2e";
export const E2E_PASSWORD = "E2e-Demo-Passw0rd!";
const ROOT = resolve(import.meta.dirname, "..", "..");

export function compose(...args: string[]): string {
  if (!/^univox-e2e(-[a-z0-9]+)?$/.test(E2E_PROJECT)) throw new Error("Refusing to touch a non-e2e project.");
  return execFileSync(
    "docker",
    ["compose", "-p", E2E_PROJECT, "-f", "docker-compose.yml", "-f", "docker-compose.e2e.yml", ...args],
    {
      cwd: ROOT,
      encoding: "utf-8",
      env: { ...process.env, MSYS_NO_PATHCONV: "1" },
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
}

export default async function globalSetup() {
  if (process.env.E2E_SKIP_RESET === "1") return;
  compose("down", "-v", "--remove-orphans");
  compose("up", "-d", "--wait");
  compose(
    "exec",
    "-T",
    "api",
    "python",
    "manage.py",
    "seed_demo_data",
    "--with-accounts",
    "--password",
    E2E_PASSWORD,
  );
}
