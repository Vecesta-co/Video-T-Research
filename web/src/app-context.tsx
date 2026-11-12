// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Application-level settings, hardware, theme, and toast state. */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { getHardware, getSettings } from "./lib/api";
import type { Hardware, SettingsPayload } from "./types";

export type ToastTone = "info" | "success" | "error";

interface ToastState {
  id: number;
  message: string;
  tone: ToastTone;
}

interface AppContextValue {
  settings: SettingsPayload | null;
  hardware: Hardware | null;
  bootError: string | null;
  refreshSettings: () => Promise<SettingsPayload>;
  refreshHardware: () => Promise<Hardware>;
  notify: (message: string, tone?: ToastTone) => void;
  theme: "dark" | "light";
  toggleTheme: () => void;
}

const AppContext = createContext<AppContextValue | null>(null);

function initialTheme(): "dark" | "light" {
  try {
    const stored = window.localStorage.getItem("vtr-theme");
    if (stored === "light" || stored === "dark") {
      return stored;
    }
  } catch {
    // Storage can be unavailable in private modes.
  }
  return "dark";
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<SettingsPayload | null>(null);
  const [hardware, setHardware] = useState<Hardware | null>(null);
  const [bootError, setBootError] = useState<string | null>(null);
  const [theme, setTheme] = useState<"dark" | "light">(initialTheme);
  const [toast, setToast] = useState<ToastState | null>(null);
  const timer = useRef<number | null>(null);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    document.documentElement.style.colorScheme = theme;
    try {
      window.localStorage.setItem("vtr-theme", theme);
    } catch {
      // Ignore storage failures.
    }
  }, [theme]);

  useEffect(() => {
    let active = true;
    void Promise.allSettled([getSettings(), getHardware()]).then(([settingsResult, hardwareResult]) => {
      if (!active) {
        return;
      }
      if (settingsResult.status === "fulfilled") {
        setSettings(settingsResult.value);
      }
      if (hardwareResult.status === "fulfilled") {
        setHardware(hardwareResult.value);
      }
      if (settingsResult.status === "rejected" && hardwareResult.status === "rejected") {
        const reason = settingsResult.reason;
        setBootError(reason instanceof Error ? reason.message : "The local server is unavailable.");
      }
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (timer.current !== null) {
      window.clearTimeout(timer.current);
    }
    if (toast) {
      timer.current = window.setTimeout(() => setToast(null), 5000);
    }
    return () => {
      if (timer.current !== null) {
        window.clearTimeout(timer.current);
      }
    };
  }, [toast]);

  const notify = useCallback((message: string, tone: ToastTone = "info") => {
    setToast({ id: Date.now(), message, tone });
  }, []);

  const refreshSettings = useCallback(async () => {
    const payload = await getSettings();
    setSettings(payload);
    return payload;
  }, []);

  const refreshHardware = useCallback(async () => {
    const payload = await getHardware();
    setHardware(payload);
    return payload;
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme((current) => (current === "dark" ? "light" : "dark"));
  }, []);

  const value = useMemo<AppContextValue>(
    () => ({
      settings,
      hardware,
      bootError,
      refreshSettings,
      refreshHardware,
      notify,
      theme,
      toggleTheme,
    }),
    [settings, hardware, bootError, refreshSettings, refreshHardware, notify, theme, toggleTheme],
  );

  return (
    <AppContext.Provider value={value}>
      {children}
      <div
        className="pointer-events-none fixed inset-x-0 bottom-20 z-[80] flex justify-center px-4 lg:bottom-6 lg:justify-end"
        aria-live="polite"
        aria-atomic="true"
      >
        {toast ? (
          <div
            key={toast.id}
            className={`toast pointer-events-auto flex max-w-md items-start gap-3 rounded-xl border px-4 py-3 text-sm shadow-2xl ${
              toast.tone === "error"
                ? "border-danger/40 bg-surface text-danger"
                : toast.tone === "success"
                  ? "border-accent/40 bg-surface text-text"
                  : "border-line bg-surface text-text"
            }`}
            role={toast.tone === "error" ? "alert" : "status"}
          >
            <span
              className={`mt-1 h-2 w-2 shrink-0 rounded-full ${
                toast.tone === "error"
                  ? "bg-danger"
                  : toast.tone === "success"
                    ? "bg-accent"
                    : "bg-muted"
              }`}
              aria-hidden="true"
            />
            <p className="min-w-0 flex-1 leading-5">{toast.message}</p>
            <button
              type="button"
              onClick={() => setToast(null)}
              className="rounded p-0.5 text-muted transition hover:text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              aria-label="Dismiss notification"
            >
              <span aria-hidden="true">×</span>
            </button>
          </div>
        ) : null}
      </div>
    </AppContext.Provider>
  );
}

export function useApp(): AppContextValue {
  const value = useContext(AppContext);
  if (!value) {
    throw new Error("useApp must be used inside AppProvider");
  }
  return value;
}
