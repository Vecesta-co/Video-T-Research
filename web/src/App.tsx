// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Root application: boot the local context and render the hash-routed screen. */

import { lazy, Suspense } from "react";

import { AppProvider } from "./app-context";
import { AppShell } from "./components/AppShell";
import { Button, Card, Spinner } from "./components/ui";
import { navigate, useRoute } from "./lib/router";
import { HomeScreen } from "./screens/Home";
import { LibraryScreen } from "./screens/Library";
import { ProcessingScreen } from "./screens/Processing";
import { SettingsScreen } from "./screens/Settings";

const WorkspaceScreen = lazy(() =>
  import("./screens/Workspace").then(({ WorkspaceScreen }) => ({ default: WorkspaceScreen })),
);

function NotFound({ path }: { path: string }) {
  return (
    <div className="mx-auto max-w-xl py-20">
      <Card className="p-8 text-center">
        <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-accent">404</p>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight text-text">Page not found</h1>
        <p className="mt-2 break-all text-sm leading-6 text-muted">
          Nothing lives at <code className="font-mono text-text">{path || "#/"}</code>.
        </p>
        <div className="mt-6 flex justify-center gap-2">
          <Button variant="primary" onClick={() => navigate("/")}>
            Go home
          </Button>
          <Button variant="secondary" onClick={() => navigate("/library")}>
            Open library
          </Button>
        </div>
      </Card>
    </div>
  );
}

function RoutedScreen() {
  const route = useRoute();

  switch (route.name) {
    case "home":
      return <HomeScreen />;
    case "library":
      return <LibraryScreen />;
    case "settings":
      return <SettingsScreen />;
    case "processing":
      return <ProcessingScreen jobId={route.jobId} />;
    case "workspace":
      return <WorkspaceScreen jobId={route.jobId} />;
    case "not-found":
      return <NotFound path={route.path} />;
  }
}

export default function App() {
  return (
    <AppProvider>
      <AppShell>
        <Suspense
          fallback={
            <div
              className="flex items-center justify-center gap-3 py-16 text-sm text-muted"
              aria-busy="true"
            >
              <Spinner />
              <span>Loading research workspace…</span>
            </div>
          }
        >
          <RoutedScreen />
        </Suspense>
      </AppShell>
    </AppProvider>
  );
}
