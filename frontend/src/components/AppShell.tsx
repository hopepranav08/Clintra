import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router";
import { useAuth } from "../features/auth/AuthProvider";
import { api } from "../lib/api";
import type { Usage } from "../lib/types";
import { Logo } from "./Logo";
import { Button, Icon, type IconName } from "./pixel";
import { ThemeToggle } from "./ThemeToggle";

const NAV: { to: string; label: string; icon: IconName; admin?: boolean }[] = [
  { to: "/app", label: "Chat", icon: "book" },
  { to: "/molecules", label: "Molecules", icon: "cube" },
  { to: "/library", label: "Library", icon: "search" },
  { to: "/workspaces", label: "Workspaces", icon: "users" },
  { to: "/admin", label: "Admin", icon: "chart", admin: true },
];

export function useUsage() {
  return useQuery({
    queryKey: ["usage"],
    queryFn: () => api<Usage>("/api/me/usage"),
    refetchInterval: 60_000,
  });
}

/** Daily AI quota shown as arcade coins. */
export function CoinMeter({ compact }: { compact?: boolean }) {
  const { data } = useUsage();
  if (!data) return null;
  if (data.limit === null) {
    return (
      <span className="px-badge sun" title="Admins have no per-user limit">
        <Icon name="bolt" size={10} /> Admin
      </span>
    );
  }
  const left = Math.max(0, data.limit - data.used);
  return (
    <span
      className={clsx("px-badge", left === 0 ? "red" : "sun")}
      title={`${left} of ${data.limit} AI requests left today. Resets ${new Date(data.resets_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}.`}
    >
      <span aria-hidden>●</span>
      {compact ? left : `${left} coins`}
      <span className="sr-only"> AI requests left today</span>
    </span>
  );
}

function ProfileMenu() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node))
        setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  if (!user) return null;
  return (
    <div className="relative" ref={ref}>
      <Button size="sm" icon="user" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <span className="hidden max-w-28 truncate sm:inline">{user.username}</span>
      </Button>
      {open && (
        <div role="menu" className="px-panel absolute right-0 top-11 z-40 w-52 p-1">
          <Link role="menuitem" to="/settings" className="px-btn ghost w-full justify-start" onClick={() => setOpen(false)}>
            <Icon name="cog" /> Settings
          </Link>
          <button
            role="menuitem"
            type="button"
            className="px-btn ghost w-full justify-start"
            onClick={async () => {
              setOpen(false);
              await logout();
              navigate("/", { replace: true });
            }}
          >
            <Icon name="logout" /> Log out
          </button>
        </div>
      )}
    </div>
  );
}

export function AppShell() {
  const { user } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const items = NAV.filter((n) => !n.admin || user?.role === "admin");

  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-30 border-b-[3px] border-line bg-bg">
        <div className="flex h-16 items-center gap-3 px-3 sm:px-5">
          <Button
            size="sm"
            variant="ghost"
            icon="menu"
            className="md:hidden"
            aria-label="Menu"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((o) => !o)}
          />
          <Link to="/app" className="no-underline" aria-label="Clintra">
            <span className="hidden sm:inline">
              <Logo />
            </span>
            <span className="sm:hidden">
              <Logo compact />
            </span>
          </Link>
          <nav aria-label="Main" className="ml-4 hidden gap-1 md:flex">
            {items.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                end={n.to === "/app" ? false : undefined}
                className={({ isActive }) => clsx("px-btn sm", isActive ? "solid" : "ghost")}
              >
                <Icon name={n.icon} size={12} />
                {n.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <CoinMeter />
            <ThemeToggle />
            <ProfileMenu />
          </div>
        </div>
        {menuOpen && (
          <nav aria-label="Main" className="grid gap-1 border-t-[3px] border-line p-2 md:hidden">
            {items.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                className={({ isActive }) => clsx("px-btn w-full justify-start", isActive ? "solid" : "ghost")}
                onClick={() => setMenuOpen(false)}
              >
                <Icon name={n.icon} />
                {n.label}
              </NavLink>
            ))}
          </nav>
        )}
      </header>
      <main id="main" className="flex min-h-0 flex-1 flex-col">
        <Outlet />
      </main>
    </div>
  );
}
