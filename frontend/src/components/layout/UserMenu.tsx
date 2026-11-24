import { LayoutDashboard, LogOut, ShieldCheck, User } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";

import { useAuth } from "@/auth/AuthProvider";
import { cn, initials } from "@/lib/format";

/** Account disclosure menu (button + list of links), keyboard and screen-reader friendly. */
export function UserMenu({ tone = "dark" }: { tone?: "dark" | "light" }) {
  const { me, isCreator, isAdmin, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const panelId = useId();
  const wrapper = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (wrapper.current && !wrapper.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        button.current?.focus();
      }
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (!me) return null;
  const name = me.display_name || me.email;

  async function signOut() {
    setBusy(true);
    await logout();
    setBusy(false);
    setOpen(false);
    navigate("/", { replace: true });
  }

  const item = "flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-ink-900 hover:bg-mist-100";
  return (
    <div className="relative" ref={wrapper}>
      <button
        ref={button}
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((v) => !v)}
        className={cn(
          "flex size-10 items-center justify-center rounded-full text-sm font-semibold ring-2 transition",
          tone === "dark"
            ? "bg-leaf-600/90 text-white ring-white/30 hover:ring-leaf-300"
            : "bg-forest-800 text-white ring-mist-200 hover:ring-leaf-500",
        )}
      >
        <span aria-hidden>{initials(me.display_name || me.email)}</span>
        <span className="sr-only">Account menu for {name}</span>
      </button>
      {open && (
        <div
          id={panelId}
          className="surface-light absolute right-0 z-50 mt-2 w-64 rounded-2xl border border-mist-200 bg-white p-2 text-ink-900 shadow-2xl"
        >
          <div className="border-b border-mist-200 px-3 pt-1 pb-2">
            <p className="truncate text-sm font-semibold">{name}</p>
            <p className="truncate text-xs text-ink-500">{me.email}</p>
          </div>
          <nav aria-label="Account" className="pt-1">
            <Link to="/account" className={item} onClick={() => setOpen(false)}>
              <User aria-hidden className="size-4" /> Profile and membership
            </Link>
            {isCreator && (
              <Link to="/creator" className={item} onClick={() => setOpen(false)}>
                <LayoutDashboard aria-hidden className="size-4" /> Surveyor dashboard
              </Link>
            )}
            {isAdmin && (
              <Link to="/admin" className={item} onClick={() => setOpen(false)}>
                <ShieldCheck aria-hidden className="size-4" /> Admin dashboard
              </Link>
            )}
            <button type="button" className={item} onClick={signOut} disabled={busy}>
              <LogOut aria-hidden className="size-4" /> {busy ? "Signing out…" : "Sign out"}
            </button>
          </nav>
        </div>
      )}
    </div>
  );
}
