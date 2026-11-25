/**
 * Shared three-step OTP flow for registration and password recovery:
 * 1. email → OTP sent (the server answers the same way whether or not it sent one),
 * 2. 6-digit code → single-use ticket,
 * 3. password (+ display name for registration) with the ticket.
 * Codes and tickets live only in component memory.
 */
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router";

import { ApiError, errorMessage } from "@/api/errors";
import { Button } from "@/components/ui/Button";
import { Alert } from "@/components/ui/Feedback";
import { Field, Input } from "@/components/ui/Form";

export const RESEND_COOLDOWN_SECONDS = 60;
const INSTITUTIONAL = /^[^\s@]+@cmu\.edu\.ph$/i;

interface Props {
  requestOtp: (email: string) => Promise<unknown>;
  verifyOtp: (email: string, code: string) => Promise<{ ticket: string; expires_in_seconds: number }>;
  complete: (ticket: string, password: string, displayName: string) => Promise<unknown>;
  withDisplayName: boolean;
  sentNotice: ReactNode;
  completeLabel: string;
  done: ReactNode;
}

function useCountdown(): [number, (seconds: number) => void] {
  const [left, setLeft] = useState(0);
  useEffect(() => {
    if (left <= 0) return;
    const t = setTimeout(() => setLeft((n) => n - 1), 1000);
    return () => clearTimeout(t);
  }, [left]);
  return [left, setLeft];
}

export function OtpFlow({
  requestOtp,
  verifyOtp,
  complete,
  withDisplayName,
  sentNotice,
  completeLabel,
  done,
}: Props) {
  const [step, setStep] = useState<"email" | "code" | "password" | "done">("email");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [ticket, setTicket] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string[]>>({});
  const [cooldown, setCooldown] = useCountdown();

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    setFieldErrors({});
    try {
      await fn();
    } catch (e) {
      if (e instanceof ApiError && e.code === "validation_error") setFieldErrors(e.fieldErrors);
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const sendCode = (e?: FormEvent) => {
    e?.preventDefault();
    const normalized = email.trim().toLowerCase();
    if (!INSTITUTIONAL.test(normalized)) {
      setFieldErrors({ email: ["Use your university email address ending in @cmu.edu.ph."] });
      return;
    }
    void run(async () => {
      await requestOtp(normalized);
      setEmail(normalized);
      setCooldown(RESEND_COOLDOWN_SECONDS);
      setStep("code");
    });
  };

  const checkCode = (e: FormEvent) => {
    e.preventDefault();
    if (!/^\d{6}$/.test(code)) {
      setFieldErrors({ code: ["Enter the 6-digit code from the email."] });
      return;
    }
    void run(async () => {
      const result = await verifyOtp(email, code);
      setTicket(result.ticket);
      setCode("");
      setStep("password");
    });
  };

  const finish = (e: FormEvent) => {
    e.preventDefault();
    if (password.length < 10) {
      setFieldErrors({ password: ["Use at least 10 characters."] });
      return;
    }
    if (password !== confirm) {
      setFieldErrors({ confirm: ["The passwords do not match."] });
      return;
    }
    void run(async () => {
      await complete(ticket, password, displayName.trim());
      setTicket("");
      setPassword("");
      setConfirm("");
      setStep("done");
    });
  };

  if (step === "done") return <>{done}</>;

  return (
    <div className="space-y-4">
      {error && (
        <Alert dark tone="error" live>
          {error}
        </Alert>
      )}
      {step === "email" && (
        <form onSubmit={sendCode} noValidate className="space-y-4">
          <Field
            dark
            label="University email"
            hint="Only @cmu.edu.ph addresses can register."
            error={fieldErrors.email}
            required
          >
            {({ id, describedBy, invalid }) => (
              <Input
                dark
                id={id}
                type="email"
                autoComplete="email"
                inputMode="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                aria-describedby={describedBy}
                invalid={invalid}
              />
            )}
          </Field>
          <Button type="submit" size="lg" className="w-full" loading={busy}>
            Send verification code
          </Button>
        </form>
      )}
      {step === "code" && (
        <form onSubmit={checkCode} noValidate className="space-y-4">
          <Alert dark tone="info">
            {sentNotice} <span className="font-semibold">{email}</span>. The code expires in 10 minutes.
          </Alert>
          <p className="text-sm text-white/80">
            Didn&apos;t receive your verification code? Please check your spam or junk folder.
          </p>
          <Field dark label="6-digit code" error={fieldErrors.code} required>
            {({ id, describedBy, invalid }) => (
              <Input
                dark
                id={id}
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                aria-describedby={describedBy}
                invalid={invalid}
                className="text-center font-mono text-xl tracking-[0.5em]"
              />
            )}
          </Field>
          <Button type="submit" size="lg" className="w-full" loading={busy}>
            Verify code
          </Button>
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
            <button
              type="button"
              className="text-leaf-300 underline disabled:text-white/50 disabled:no-underline"
              disabled={cooldown > 0 || busy}
              onClick={() => sendCode()}
            >
              {cooldown > 0 ? `Resend code in ${cooldown}s` : "Resend code"}
            </button>
            <button type="button" className="text-white/70 underline" onClick={() => setStep("email")}>
              Use a different email
            </button>
          </div>
        </form>
      )}
      {step === "password" && (
        <form onSubmit={finish} noValidate className="space-y-4">
          {withDisplayName && (
            <Field
              dark
              label="Display name"
              hint="Optional. Shown on your profile, never on your answers."
              error={fieldErrors.display_name}
            >
              {({ id, describedBy, invalid }) => (
                <Input
                  dark
                  id={id}
                  autoComplete="nickname"
                  maxLength={150}
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  aria-describedby={describedBy}
                  invalid={invalid}
                />
              )}
            </Field>
          )}
          <Field
            dark
            label="New password"
            hint="At least 10 characters; avoid common or personal words."
            error={fieldErrors.password}
            required
          >
            {({ id, describedBy, invalid }) => (
              <Input
                dark
                id={id}
                type="password"
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                aria-describedby={describedBy}
                invalid={invalid}
              />
            )}
          </Field>
          <Field dark label="Confirm password" error={fieldErrors.confirm} required>
            {({ id, describedBy, invalid }) => (
              <Input
                dark
                id={id}
                type="password"
                autoComplete="new-password"
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                aria-describedby={describedBy}
                invalid={invalid}
              />
            )}
          </Field>
          {fieldErrors.ticket && (
            <Alert dark tone="warning">
              Your verification expired.{" "}
              <button type="button" className="underline" onClick={() => setStep("email")}>
                Start again
              </button>
              .
            </Alert>
          )}
          <Button type="submit" size="lg" className="w-full" loading={busy}>
            {completeLabel}
          </Button>
        </form>
      )}
      <p className="text-center text-sm text-white/70">
        Already have an account?{" "}
        <Link to="/login" className="text-leaf-300 underline">
          Sign in
        </Link>
      </p>
    </div>
  );
}
