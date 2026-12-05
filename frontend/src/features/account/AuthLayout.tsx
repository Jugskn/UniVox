import type { ReactNode } from "react";

/** Centred glass form card shared by sign-in, registration and password recovery. */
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
    <div className="mx-auto flex w-full max-w-md flex-col justify-center px-3 py-4 sm:px-0 sm:py-8 lg:min-h-[calc(100dvh-9rem)]">
      <section className="glass-strong rounded-2xl p-5 sm:p-7" aria-labelledby="auth-title">
        <h1 id="auth-title" className="font-display text-2xl font-semibold">
          {title}
        </h1>
        {subtitle && <p className="mt-1 text-sm text-white/75">{subtitle}</p>}
        <div className="mt-5">{children}</div>
      </section>
    </div>
  );
}
