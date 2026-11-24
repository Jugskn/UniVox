import { BarChart3, Lock, ShieldCheck, Users } from "lucide-react";
import { useLocation } from "react-router";

import { Logo } from "@/components/brand/Logo";
import { ButtonLink } from "@/components/ui/Button";

export function AboutPage() {
  const features = [
    {
      icon: <BarChart3 className="size-6" />,
      title: "Create surveys",
      text: "Representatives of accredited organizations publish surveys with single choice, multiple choice, rating and written questions.",
    },
    {
      icon: <Users className="size-6" />,
      title: "Participate securely",
      text: "Verified university members answer once per survey. Eligibility comes from administrator-managed membership records.",
    },
    {
      icon: <ShieldCheck className="size-6" />,
      title: "See live results",
      text: "Results follow each survey's release rules and are withheld until at least five people respond.",
    },
    {
      icon: <Lock className="size-6" />,
      title: "Privacy by design",
      text: "Answers are kept apart from accounts. Organizers and administrators see combined results only, never who answered what.",
    },
  ];
  return (
    <div className="mx-auto max-w-4xl px-4 py-10 sm:px-6">
      <Logo size="lg" />
      <p className="mt-3 font-display text-xl text-white/90 italic">Your Campus. Your Voice.</p>
      <p className="mt-6 max-w-2xl leading-relaxed text-white/85">
        UniVox is a campus survey and polling platform that lets accredited organizations create surveys,
        gather responses, and share transparent results in real time.
      </p>
      <ul className="mt-8 grid gap-4 sm:grid-cols-2">
        {features.map((f) => (
          <li key={f.title} className="glass rounded-2xl p-5">
            <span aria-hidden className="text-leaf-400">
              {f.icon}
            </span>
            <h2 className="mt-3 font-display text-lg font-semibold">{f.title}</h2>
            <p className="mt-1 text-sm text-white/80">{f.text}</p>
          </li>
        ))}
      </ul>
      <div className="glass mt-8 rounded-2xl p-5 text-sm text-white/80">
        <h2 className="font-display text-base font-semibold text-white">How to read results</h2>
        <p className="mt-2">
          UniVox surveys are voluntary, so results describe the people who chose to answer, not the whole
          university. They are not representative samples. Election-related questions are preference polls,
          not official voting or election results. The five-respondent minimum protects small groups but does
          not guarantee anonymity.
        </p>
      </div>
    </div>
  );
}

export function NotFoundPage() {
  return (
    <div className="mx-auto max-w-xl px-4 py-20 text-center">
      <p className="font-display text-5xl font-bold text-leaf-400">404</p>
      <h1 className="mt-2 font-display text-2xl font-semibold">Page not found</h1>
      <p className="mt-2 text-white/75">The page you are looking for does not exist.</p>
      <ButtonLink to="/" className="mt-6">
        Go to surveys
      </ButtonLink>
    </div>
  );
}

export function ForbiddenPage() {
  const need = (useLocation().state as { need?: string } | null)?.need;
  return (
    <div className="mx-auto max-w-xl px-4 py-20 text-center">
      <p className="font-display text-5xl font-bold text-leaf-400">403</p>
      <h1 className="mt-2 font-display text-2xl font-semibold">You don't have access to this page</h1>
      <p className="mt-2 text-white/75">
        {need === "admin"
          ? "This area is for UniVox administrators."
          : need === "creator"
            ? "This area is for representatives assigned to an accredited organization. Creator access is assigned by an administrator."
            : "Your account does not have the role this page needs."}
      </p>
      <ButtonLink to="/" className="mt-6">
        Go to surveys
      </ButtonLink>
    </div>
  );
}
