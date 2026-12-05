/**
 * Creator and administrator frame (reference, bottom row): dark green sidebar, light work
 * surface, compact header. On small screens the sidebar becomes a drawer.
 */
import { ArrowLeft, Menu, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router";

import { Logo } from "@/components/brand/Logo";
import { cn } from "@/lib/format";
import { SkipLink } from "./PublicShell";
import { UserMenu } from "./UserMenu";

export interface NavItem {
  to: string;
  label: string;
  icon: ReactNode;
  end?: boolean;
  badge?: number;
}

export function DashboardShell({ nav, title }: { nav: NavItem[]; title: string }) {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const [lastPath, setLastPath] = useState(location.pathname);
  if (lastPath !== location.pathname) {
    setLastPath(location.pathname);
    setOpen(false);
  }
  const opener = useRef<HTMLButtonElement>(null);
  const closer = useRef<HTMLButtonElement>(null);

  // The drawer behaves as a modal: focus moves in, Escape closes it, the page behind neither
  // scrolls nor takes focus, and focus returns to the menu button.
  useEffect(() => {
    if (!open) return;
    const button = opener.current;
    closer.current?.focus();
    const onKey = (e: globalThis.KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", onKey);
    document.documentElement.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.documentElement.style.overflow = "";
      button?.focus();
    };
  }, [open]);

  const sidebar = (
    <div className="flex h-full flex-col bg-forest-900 text-white">
      <div className="flex h-16 shrink-0 items-center px-5">
        <Link to="/" aria-label="UniVox home" className="rounded-lg">
          <Logo size="sm" />
        </Link>
      </div>
      <nav aria-label={title} className="min-h-0 flex-1 space-y-1 overflow-y-auto px-3 py-2">
        {nav.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            onClick={() => setOpen(false)}
            className={({ isActive }) =>
              cn(
                "flex min-h-11 items-center gap-3 rounded-xl px-3 text-sm font-medium transition-colors lg:min-h-10",
                isActive ? "bg-leaf-700 text-white" : "text-white/80 hover:bg-white/10 hover:text-white",
              )
            }
          >
            <span aria-hidden className="[&>svg]:size-4.5">
              {item.icon}
            </span>
            <span className="flex-1">{item.label}</span>
            {item.badge ? (
              <span className="rounded-full bg-red-600 px-1.5 text-xs font-semibold text-white">
                {item.badge}
                <span className="sr-only"> pending</span>
              </span>
            ) : null}
          </NavLink>
        ))}
      </nav>
      <div className="px-3 pb-5">
        <Link
          to="/"
          className="flex min-h-10 items-center gap-3 rounded-xl px-3 text-sm text-white/70 hover:bg-white/10 hover:text-white"
        >
          <ArrowLeft aria-hidden className="size-4" /> Back to surveys
        </Link>
      </div>
    </div>
  );

  return (
    <div className="surface-light flex min-h-dvh bg-mist-50 text-ink-900">
      <SkipLink />
      <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 lg:block">{sidebar}</aside>
      {open && (
        <div className="fixed inset-0 z-50 lg:hidden" role="presentation">
          <button
            type="button"
            className="absolute inset-0 bg-forest-950/60"
            aria-label="Close navigation"
            onClick={() => setOpen(false)}
          />
          <aside id="dashboard-drawer" className="absolute inset-y-0 left-0 w-72 max-w-[85%] shadow-2xl">
            {sidebar}
            <button
              ref={closer}
              type="button"
              className="absolute top-2.5 right-3 rounded-lg p-2.5 text-white hover:bg-white/10"
              aria-label="Close menu"
              onClick={() => setOpen(false)}
            >
              <X aria-hidden className="size-5" />
            </button>
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col" inert={open}>
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-mist-200 bg-forest-900 px-3 text-white sm:h-16 sm:px-6 lg:bg-white lg:text-ink-900">
          <div className="flex items-center gap-2">
            <button
              ref={opener}
              type="button"
              className="rounded-lg p-2.5 lg:hidden"
              aria-expanded={open}
              aria-controls="dashboard-drawer"
              onClick={() => setOpen(true)}
            >
              <Menu aria-hidden className="size-6" />
              <span className="sr-only">Open navigation</span>
            </button>
            <span className="lg:hidden">
              <Logo size="sm" />
            </span>
            <span className="hidden text-sm font-medium text-ink-500 lg:inline">{title}</span>
          </div>
          <div className="flex items-center gap-3">
            <UserMenu tone="light" />
          </div>
        </header>
        <main
          id="main"
          tabIndex={-1}
          className="flex-1 px-3 pt-4 pb-[max(1rem,env(safe-area-inset-bottom))] outline-none sm:px-6 sm:py-6 lg:px-8"
        >
          <div className="mx-auto max-w-[96rem]">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
  aside,
}: {
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
  aside?: ReactNode;
}) {
  return (
    <div className="mb-4 flex flex-wrap items-start justify-between gap-x-4 gap-y-3 sm:mb-5">
      <div className="min-w-0">
        <h1 className="font-display text-xl font-semibold wrap-anywhere text-ink-900 sm:text-2xl">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-ink-500">{subtitle}</p>}
      </div>
      <div className="flex max-w-full flex-wrap items-center gap-3">
        {aside}
        {actions}
      </div>
    </div>
  );
}

export function MetricCard({
  icon,
  value,
  label,
  tone = "green",
}: {
  icon: ReactNode;
  value: ReactNode;
  label: string;
  tone?: "green" | "violet" | "amber" | "blue";
}) {
  const toneClass = {
    green: "bg-emerald-50 text-emerald-700",
    violet: "bg-violet-50 text-violet-700",
    amber: "bg-amber-50 text-amber-700",
    blue: "bg-sky-50 text-sky-700",
  }[tone];
  return (
    <div className="panel flex items-center gap-2.5 p-2.5 sm:gap-4 sm:p-4">
      <span
        className={cn(
          "flex size-8 shrink-0 items-center justify-center rounded-lg sm:size-11 sm:rounded-xl [&>svg]:size-4.5 sm:[&>svg]:size-5.5",
          toneClass,
        )}
        aria-hidden
      >
        {icon}
      </span>
      <div className="min-w-0">
        <p className="font-display text-xl leading-tight font-semibold text-ink-900 sm:text-2xl">{value}</p>
        <p className="text-xs leading-snug text-ink-500">{label}</p>
      </div>
    </div>
  );
}
