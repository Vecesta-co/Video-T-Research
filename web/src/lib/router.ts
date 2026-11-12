// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Small hash router so the bundled SPA works from FastAPI without rewrites. */

import { useEffect, useState } from "react";

export type Route =
  | { name: "home" }
  | { name: "library" }
  | { name: "settings" }
  | { name: "processing"; jobId: string }
  | { name: "workspace"; jobId: string }
  | { name: "not-found"; path: string };

export function parseRoute(hash = window.location.hash): Route {
  const raw = hash.replace(/^#/, "");
  const path = raw.split("?")[0] || "/";
  const segments = path.split("/").filter(Boolean);
  if (segments.length === 0) {
    return { name: "home" };
  }
  const [first, second] = segments;
  if (first === "library") {
    return { name: "library" };
  }
  if (first === "settings") {
    return { name: "settings" };
  }
  if (first === "processing" && second) {
    return { name: "processing", jobId: decodeURIComponent(second) };
  }
  if (first === "workspace" && second) {
    return { name: "workspace", jobId: decodeURIComponent(second) };
  }
  return { name: "not-found", path };
}

export function navigate(path: string): void {
  const target = path.startsWith("#") ? path : `#${path.startsWith("/") ? path : `/${path}`}`;
  if (window.location.hash === target) {
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    return;
  }
  window.location.hash = target;
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseRoute());
  useEffect(() => {
    const onChange = () => setRoute(parseRoute());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}
