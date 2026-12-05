import { BarChart3, ShieldCheck, Users } from "lucide-react";
import type { ReactNode } from "react";

import { Logo } from "@/components/brand/Logo";

/** Two-column sign-in frame: brand panel (reference, left column) and a glass form card. */
export function AuthLayout({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="mx-auto grid max-w-6xl items-center gap-10 px-3 py-4 sm:px-6 sm:py-8 lg:min-h-[calc(100dvh-8rem)] lg:grid-cols-2 lg:py-12">
      <section className="hidden lg:block" aria-label="About UniVox">
        <Logo size="xl" />
        <p className="mt-4 font-display text-2xl text-white/95 italic">Your Campus. Your Voice.</p>
        <div aria-hidden className="mt-6 h-0.5 w-16 rounded bg-leaf-500" />
        <p className="mt-6 max-w-md text-lg leading-relaxed text-white/85">
          A campus survey and polling platform that lets accredited organizations create surveys, gather
          responses, and share transparent results in real time.
        </p>
        <ul className="mt-10 flex gap-8 text-center text-sm text-white/90">
          {[
            { icon: <BarChart3 className="size-7" />, label: "Create Surveys" },
            { icon: <Users className="size-7" />, label: "Participate Securely" },
            { icon: <ShieldCheck className="size-7" />, label: "See Live Results" },
          ].map((f) => (
            <li key={f.label} className="flex w-24 flex-col items-center gap-2">
              <span
                aria-hidden
                className="flex size-16 items-center justify-center rounded-full bg-white/10 ring-1 ring-white/15"
              >
                {f.icon}
              </span>
              {f.label}
            </li>
          ))}
        </ul>
      </section>
      <section
        className="glass-strong mx-auto w-full max-w-md rounded-2xl p-4 sm:rounded-3xl sm:p-8"
        aria-labelledby="auth-title"
      >
        <h1 id="auth-title" className="font-display text-2xl font-semibold">
          {title}
        </h1>
        {subtitle && <p className="mt-1 text-sm text-white/75">{subtitle}</p>}
        <div className="mt-4 sm:mt-6">{children}</div>
      </section>
    </div>
  );
}
