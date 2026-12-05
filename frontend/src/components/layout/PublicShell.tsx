/**
 * Participant and visitor frame: dark-green glass over the campus backdrop (reference,
 * top row). Navigation: Home, Browse, About, and My Responses once signed in.
 */
import { LogIn, Menu, Search, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router";

import { useAuth } from "@/auth/AuthProvider";
import { Logo } from "@/components/brand/Logo";
import { cn } from "@/lib/format";
import { UserMenu } from "./UserMenu";

export function SkipLink() {
  return (
    <a
      href="#main"
      className="sr-only z-[100] rounded-full bg-leaf-500 px-4 py-2 font-semibold text-forest-950 focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
    >
      Skip to content
    </a>
  );
}

export function PublicShell() {
  const { me } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const location = useLocation();
  const [lastPath, setLastPath] = useState(location.pathname);
  if (lastPath !== location.pathname) {
    setLastPath(location.pathname);
    setMenuOpen(false);
  }
  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMenuOpen(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [menuOpen]);

  const links = [
    { to: "/", label: "Home", end: true },
    { to: "/browse", label: "Browse" },
    ...(me ? [{ to: "/my-responses", label: "My Responses" }] : []),
    { to: "/about", label: "About" },
  ];
  const linkClass = ({ isActive }: { isActive: boolean }) =>
    cn(
      "relative py-2 text-sm font-medium transition-colors",
      isActive
        ? "text-white after:absolute after:inset-x-0 after:-bottom-0.5 after:h-0.5 after:rounded-full after:bg-leaf-400"
        : "text-white/75 hover:text-white",
    );

  return (
    <div className="campus-backdrop flex min-h-dvh flex-col">
      <SkipLink />
      <header className="sticky top-0 z-40 border-b border-white/10 bg-forest-950/55 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between gap-3 px-3 sm:h-16 sm:gap-4 sm:px-6">
          <button
            type="button"
            className="rounded-lg p-2 text-white md:hidden"
            aria-expanded={menuOpen}
            aria-controls="mobile-nav"
            onClick={() => setMenuOpen((v) => !v)}
          >
            {menuOpen ? <X aria-hidden className="size-6" /> : <Menu aria-hidden className="size-6" />}
            <span className="sr-only">{menuOpen ? "Close menu" : "Open menu"}</span>
          </button>
          <Link to="/" aria-label="UniVox home" className="rounded-lg">
            <Logo size="md" />
          </Link>
          <nav aria-label="Main" className="hidden items-center gap-8 md:flex">
            {links.map((l) => (
              <NavLink key={l.to} to={l.to} end={l.end} className={linkClass}>
                {l.label}
              </NavLink>
            ))}
          </nav>
          <div className="flex items-center gap-2 sm:gap-3">
            <Link
              to="/browse"
              className="hidden rounded-full p-2 text-white/85 hover:bg-white/10 hover:text-white sm:inline-flex"
              aria-label="Search surveys"
            >
              <Search aria-hidden className="size-5" />
            </Link>
            {me ? (
              <UserMenu />
            ) : (
              <Link
                to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`}
                className="inline-flex min-h-10 items-center gap-2 rounded-full border border-leaf-400/70 bg-forest-900/50 px-4 text-sm font-semibold text-white hover:bg-leaf-500/20"
              >
                <LogIn aria-hidden className="size-4" /> Login
              </Link>
            )}
          </div>
        </div>
        {menuOpen && (
          <nav
            id="mobile-nav"
            aria-label="Main"
            className="max-h-[calc(100dvh-3.5rem)] overflow-y-auto border-t border-white/10 px-4 py-3 md:hidden"
          >
            <ul className="space-y-1">
              {links.map((l) => (
                <li key={l.to}>
                  <NavLink
                    to={l.to}
                    end={l.end}
                    onClick={() => setMenuOpen(false)}
                    className={({ isActive }) =>
                      cn(
                        "block rounded-xl px-3 py-3 text-base font-medium",
                        isActive ? "bg-leaf-500/20 text-white" : "text-white/80 hover:bg-white/10",
                      )
                    }
                  >
                    {l.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>
        )}
      </header>
      <main id="main" tabIndex={-1} className="flex-1 outline-none">
        <Outlet />
      </main>
      <footer className="border-t border-white/10 px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] text-center text-[0.6875rem] leading-relaxed text-white/60 sm:py-5 sm:text-xs">
        UniVox · Your Campus. Your Voice. · Voluntary surveys and polls; results are not official elections or
        representative samples.
      </footer>
    </div>
  );
}
