// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Markmap mind map rendered from the report's markdown. */

import { Transformer } from "markmap-lib";
import { Markmap } from "markmap-view";
import { useEffect, useRef, useState } from "react";

import { useApp } from "../app-context";
import { Card } from "./ui";

export function MindMap({ markdown }: { markdown: string }) {
  const { theme } = useApp();
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!markdown.trim() || !svgRef.current) {
      return;
    }
    let map: Markmap | null = null;
    setError(null);
    const timer = window.setTimeout(() => {
      try {
        const transformer = new Transformer();
        const { root } = transformer.transform(markdown);
        const styles = getComputedStyle(document.documentElement);
        const accent = `rgb(${styles
          .getPropertyValue("--accent")
          .trim()
          .split(/\s+/)
          .join(", ")})`;
        if (!svgRef.current) {
          return;
        }
        map = Markmap.create(
          svgRef.current,
          {
            autoFit: true,
            duration: 220,
            initialExpandLevel: 3,
            maxWidth: 280,
            spacingHorizontal: 90,
            spacingVertical: 14,
            paddingX: 14,
            color: () => accent,
            lineWidth: () => 1.8,
          },
          root,
        );
        void map.fit();
      } catch (renderError) {
        setError(renderError instanceof Error ? renderError.message : "Could not draw the mind map.");
      }
    }, 30);
    return () => {
      window.clearTimeout(timer);
      map?.destroy();
    };
  }, [markdown, theme]);

  if (error) {
    return (
      <Card className="p-6">
        <p className="text-sm text-danger">Could not draw the mind map: {error}</p>
        <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap rounded-lg bg-background p-3 font-mono text-[11px] leading-5 text-muted">
          {markdown}
        </pre>
      </Card>
    );
  }

  return (
    <Card className="relative overflow-hidden">
      <div className="pointer-events-none absolute left-4 top-4 z-10">
        <p className="text-xs font-semibold uppercase tracking-wider text-muted">Mind map</p>
        <p className="mt-0.5 text-[10px] text-muted/80">Scroll to zoom · drag to pan</p>
      </div>
      <div className="h-[560px] w-full">
        <svg
          ref={svgRef}
          className="h-full w-full"
          role="img"
          aria-label="Mind map of the research report"
        />
      </div>
    </Card>
  );
}
