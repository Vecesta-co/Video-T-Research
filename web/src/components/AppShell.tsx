// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Responsive application shell: sidebar, mobile navigation, shortcuts, help. */

import { useEffect, useRef, useState, type ReactNode } from "react";

import { useApp } from "../app-context";
import { navigate, useRoute, type Route } from "../lib/router";
import { Icon, type IconName } from "./Icons";
import { Badge, Button, Dialog, cx } from "./ui";

const navigation: Array<{ label: string; path: string; icon: IconName; match: Route["name"][] }> = [
  { label: "Home", path: "/", icon: "home", match: ["home"] },
  { label: "Library", path: "/library", icon: "library", match: ["library"] },
  { label: "Settings", path: "/settings", icon: "settings", match: ["settings"] },
];

function NavLink({
  label,
  path,
  icon,
  active,
  onNavigate,
}: {
  label: string;
  path: string;
  icon: IconName;
  active: boolean;
  onNavigate?: () => void;
}) {
  return (
    <a
      href={`#${path}`}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      className={cx(
        "group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
        active
          ? "bg-accent-soft text-accent"
          : "text-muted hover:bg-surface-raised hover:text-text",
      )}
    >
      <Icon name={icon} className="h-[18px] w-[18px]" />
      <span>{label}</span>
      {active ? <span className="ml-auto h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" /> : null}
    </a>
  );
}

function Brand() {
  return (
    <a href="#/" className="flex items-center gap-3 rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
      <span className="grid h-10 w-10 place-items-center rounded-xl bg-accent font-mono text-[13px] font-bold text-accent-contrast shadow-lg shadow-accent/20">
        VTR
      </span>
      <span className="min-w-0">
        <span className="block truncate text-sm font-semibold tracking-tight text-text">
          Video-T-Research
        </span>
        <span className="block truncate text-[11px] text-muted">Vansh Dhawan · Vecesta.co</span>
      </span>
    </a>
  );
}

function ShortcutKey({ children }: { children: ReactNode }) {
  return (
    <kbd className="inline-flex min-w-[1.6rem] items-center justify-center rounded-md border border-line bg-surface-raised px-1.5 py-0.5 font-mono text-[11px] text-text">
      {children}
    </kbd>
  );
}

function isEditable(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  return (
    target.isContentEditable ||
    ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { settings, theme, toggleTheme } = useApp();
  const route = useRoute();
  const [helpOpen, setHelpOpen] = useState(false);
  const chord = useRef<{ key: string; timer: number | null }>({ key: "", timer: null });

  useEffect(() => {
    const clearChord = () => {
      chord.current.key = "";
      if (chord.current.timer !== null) {
        window.clearTimeout(chord.current.timer);
        chord.current.timer = null;
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) {
        return;
      }
      if (isEditable(event.target)) {
        return;
      }
      if (event.key === "?") {
        event.preventDefault();
        setHelpOpen((current) => !current);
        return;
      }
      if (event.key === "Escape") {
        setHelpOpen(false);
        clearChord();
        return;
      }
      if (chord.current.key === "g") {
        const destination =
          event.key === "h" ? "/" : event.key === "l" ? "/library" : event.key === "s" ? "/settings" : null;
        if (destination) {
          event.preventDefault();
          clearChord();
          navigate(destination);
          return;
        }
        clearChord();
      }
      if (event.key === "g") {
        chord.current.key = "g";
        chord.current.timer = window.setTimeout(clearChord, 1200);
        return;
      }
      if (event.key === "t") {
        event.preventDefault();
        toggleTheme();
        return;
      }
      if (event.key === "u") {
        event.preventDefault();
        navigate("/");
        window.setTimeout(() => window.dispatchEvent(new Event("vtr:focus-upload")), 100);
        return;
      }
      if (event.key === "/") {
        event.preventDefault();
        window.dispatchEvent(new Event("vtr:focus-search"));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      clearChord();
    };
  }, [toggleTheme]);

  const isActive = (name: Route["name"]) => route.name === name;

  return (
    <div className="app-background min-h-screen text-text">
      <a
        href="#main"
        className="sr-only z-[100] rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-accent-contrast focus:not-sr-only focus:fixed focus:left-4 focus:top-4"
      >
        Skip to content
      </a>

      <aside className="fixed inset-y-0 left-0 z-40 hidden w-64 flex-col border-r border-line bg-surface/70 px-4 py-6 backdrop-blur-xl lg:flex">
        <Brand />
        <nav className="mt-8 space-y-1" aria-label="Primary">
          {navigation.map((item) => (
            <NavLink
              key={item.path}
              label={item.label}
              path={item.path}
              icon={item.icon}
              active={isActive(item.match[0])}
            />
          ))}
        </nav>

        <div className="mt-6 rounded-xl border border-line bg-surface-raised/60 p-3">
          <div className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-wider text-muted">
            <Icon name="shield" className="h-3.5 w-3.5 text-accent" />
            Local by default
          </div>
          <p className="mt-2 text-xs leading-5 text-muted">
            Media, transcripts, and answers stay on this machine. No telemetry, ever.
          </p>
          <div className="mt-3 flex flex-wrap gap-1.5">
            <Badge tone={settings?.offline === false ? "warning" : "accent"}>
              {settings?.offline === false ? "Network allowed" : "Offline"}
            </Badge>
            <Badge tone="neutral">v0.1.0</Badge>
          </div>
        </div>

        <div className="mt-auto space-y-2 pt-6">
          <button
            type="button"
            onClick={() => setHelpOpen(true)}
            className="flex w-full items-center justify-between rounded-xl px-3 py-2 text-xs text-muted transition hover:bg-surface-raised hover:text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <span className="flex items-center gap-2">
              <Icon name="keyboard" className="h-4 w-4" />
              Keyboard shortcuts
            </span>
            <ShortcutKey>?</ShortcutKey>
          </button>
          <button
            type="button"
            onClick={toggleTheme}
            className="flex w-full items-center justify-between rounded-xl px-3 py-2 text-xs text-muted transition hover:bg-surface-raised hover:text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
          >
            <span className="flex items-center gap-2">
              <Icon name={theme === "dark" ? "sun" : "moon"} className="h-4 w-4" />
              {theme === "dark" ? "Light theme" : "Dark theme"}
            </span>
            <ShortcutKey>t</ShortcutKey>
          </button>
        </div>
      </aside>

      <div className="lg:pl-64">
        <header className="sticky top-0 z-30 flex items-center justify-between gap-3 border-b border-line bg-background/85 px-4 py-3 backdrop-blur-xl lg:hidden">
          <Brand />
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={toggleTheme}
              className="rounded-lg p-2 text-muted transition hover:bg-surface-raised hover:text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            >
              <Icon name={theme === "dark" ? "sun" : "moon"} className="h-5 w-5" />
            </button>
            <button
              type="button"
              onClick={() => setHelpOpen(true)}
              className="rounded-lg p-2 text-muted transition hover:bg-surface-raised hover:text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              aria-label="Keyboard shortcuts"
            >
              <Icon name="keyboard" className="h-5 w-5" />
            </button>
          </div>
        </header>

        <main id="main" className="mx-auto w-full max-w-[1440px] px-4 pb-28 pt-6 sm:px-6 lg:px-10 lg:pb-16 lg:pt-10">
          {children}
        </main>
      </div>

      <nav
        className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface/95 px-2 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl lg:hidden"
        aria-label="Mobile primary"
      >
        <div className="mx-auto grid max-w-md grid-cols-3">
          {navigation.map((item) => {
            const active = isActive(item.match[0]);
            return (
              <a
                key={item.path}
                href={`#${item.path}`}
                aria-current={active ? "page" : undefined}
                className={cx(
                  "flex flex-col items-center gap-1 py-2.5 text-[11px] font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent",
                  active ? "text-accent" : "text-muted hover:text-text",
                )}
              >
                <Icon name={item.icon} className="h-5 w-5" />
                {item.label}
              </a>
            );
          })}
        </div>
      </nav>

      <Dialog open={helpOpen} onClose={() => setHelpOpen(false)} title="Keyboard shortcuts">
        <dl className="divide-y divide-line">
          {[
            { keys: ["g", "h"], label: "Go home" },
            { keys: ["g", "l"], label: "Open library" },
            { keys: ["g", "s"], label: "Open settings" },
            { keys: ["u"], label: "Start a new upload" },
            { keys: ["/"], label: "Focus the search field" },
            { keys: ["t"], label: "Toggle dark / light theme" },
            { keys: ["?"], label: "Show this help" },
            { keys: ["Esc"], label: "Close dialogs" },
          ].map((shortcut) => (
            <div key={shortcut.label} className="flex items-center justify-between gap-4 py-2.5">
              <dt className="text-sm text-text">{shortcut.label}</dt>
              <dd className="flex gap-1">
                {shortcut.keys.map((key) => (
                  <ShortcutKey key={key}>{key}</ShortcutKey>
                ))}
              </dd>
            </div>
          ))}
        </dl>
        <p className="mt-4 text-xs leading-5 text-muted">
          Shortcuts pause while you type in a field. Everything works offline against the local
          server.
        </p>
        <div className="mt-5 flex justify-end">
          <Button variant="secondary" size="sm" onClick={() => setHelpOpen(false)}>
            Close
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
