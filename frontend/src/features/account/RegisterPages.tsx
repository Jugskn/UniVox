import { CheckCircle2 } from "lucide-react";
import { useState } from "react";

import { authApi } from "@/api/endpoints";
import type { Me } from "@/api/types";
import { ButtonLink } from "@/components/ui/Button";
import { AuthLayout } from "./AuthLayout";
import { OtpFlow } from "./OtpFlow";

export function RegisterPage() {
  // Completing registration does not sign in; the profile is only used for the message.
  const [created, setCreated] = useState<Me | null>(null);
  return (
    <AuthLayout title="Create an account" subtitle="Register using your university email.">
      <OtpFlow
        requestOtp={authApi.registerRequestOtp}
        verifyOtp={authApi.registerVerifyOtp}
        complete={async (ticket, password, name) => {
          setCreated(await authApi.registerComplete(ticket, password, name || undefined));
        }}
        withDisplayName
        emailHint="We'll send a 6-digit verification code to your @cmu.edu.ph address."
        footer={{ prompt: "Already registered?", link: "Sign in" }}
        sentNotice="If this address can register, we sent a 6-digit code to"
        completeLabel="Create account"
        done={
          <div className="space-y-4 text-center">
            <CheckCircle2 aria-hidden className="mx-auto size-12 text-leaf-400" />
            <p className="font-display text-xl font-semibold" role="status">
              Your account is ready
            </p>
            <p className="text-sm text-white/80">
              {created?.membership
                ? "Your university membership record is linked, so you can answer surveys you are eligible for."
                : "No active membership record is linked to this email yet. You can browse surveys; answering needs a membership record."}
            </p>
            <ButtonLink to="/login" className="w-full">
              Sign in
            </ButtonLink>
          </div>
        }
      />
    </AuthLayout>
  );
}

export function ForgotPasswordPage() {
  return (
    <AuthLayout title="Reset your password" subtitle="Recover your account using your university email.">
      <OtpFlow
        requestOtp={authApi.recoveryRequestOtp}
        verifyOtp={authApi.recoveryVerifyOtp}
        complete={(ticket, password) => authApi.recoveryComplete(ticket, password)}
        withDisplayName={false}
        emailHint="We'll send a 6-digit verification code to this address."
        footer={{ prompt: "Remembered your password?", link: "Sign in" }}
        sentNotice="If an account exists, we sent a 6-digit code to"
        completeLabel="Set new password"
        done={
          <div className="space-y-4 text-center">
            <CheckCircle2 aria-hidden className="mx-auto size-12 text-leaf-400" />
            <p className="font-display text-xl font-semibold" role="status">
              Password changed
            </p>
            <p className="text-sm text-white/80">All existing sessions of this account were signed out.</p>
            <ButtonLink to="/login" className="w-full">
              Sign in
            </ButtonLink>
          </div>
        }
      />
    </AuthLayout>
  );
}
