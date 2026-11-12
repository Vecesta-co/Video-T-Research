// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Report charts. Every series comes from the server-derived report.chart_data. */

import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { formatTime } from "../lib/format";
import type { ChartData } from "../types";
import { Card } from "./ui";
import type { ReactNode } from "react";

const accent = "rgb(var(--accent))";
const line = "rgb(var(--line))";
const muted = "rgb(var(--muted))";
const surface = "rgb(var(--surface))";
const text = "rgb(var(--text))";

const tooltipStyle = {
  backgroundColor: surface,
  border: `1px solid ${line}`,
  borderRadius: "0.75rem",
  color: text,
  fontSize: "12px",
  boxShadow: "0 18px 45px -20px rgba(0,0,0,0.5)",
};

function numberValue(value: unknown): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function ChartCard({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <Card className="p-4">
      <h3 className="text-sm font-semibold text-text">{title}</h3>
      <p className="mt-0.5 text-[11px] leading-4 text-muted">{description}</p>
      <div className="mt-3 h-52 w-full">{children}</div>
    </Card>
  );
}

function EmptyChart() {
  return (
    <div className="flex h-full items-center justify-center rounded-lg border border-dashed border-line text-xs text-muted">
      Not enough data yet
    </div>
  );
}

export function ReportCharts({ data }: { data: ChartData }) {
  const salience = data.salience_by_time ?? [];
  const chapters = data.chapter_durations ?? [];
  const entities = data.entity_frequency ?? [];
  const content = data.content_type_mix ?? [];

  if (!salience.length && !chapters.length && !entities.length && !content.length) {
    return null;
  }

  const pieColors = [1, 0.78, 0.58, 0.4, 0.26, 0.16];

  return (
    <section aria-labelledby="charts-heading">
      <div className="flex items-end justify-between gap-3">
        <div>
          <h2 id="charts-heading" className="text-lg font-semibold text-text">
            Signal at a glance
          </h2>
          <p className="mt-1 text-xs text-muted">
            Derived deterministically from Moments — no invented numbers.
          </p>
        </div>
      </div>
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <ChartCard title="Salience over time" description="Moment importance across the timeline.">
          {salience.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={salience} margin={{ top: 6, right: 6, left: -24, bottom: 0 }}>
                <defs>
                  <linearGradient id="salienceFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={accent} stopOpacity={0.35} />
                    <stop offset="100%" stopColor={accent} stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke={line} strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="t"
                  type="number"
                  domain={[0, "dataMax"]}
                  tickFormatter={(value: number) => formatTime(value)}
                  tick={{ fill: muted, fontSize: 10 }}
                  stroke={line}
                />
                <YAxis
                  domain={[0, 1]}
                  tick={{ fill: muted, fontSize: 10 }}
                  stroke={line}
                  width={40}
                />
                <Tooltip
                  contentStyle={tooltipStyle}
                  labelFormatter={(label) => formatTime(numberValue(label))}
                  formatter={(value) => [numberValue(value).toFixed(2), "salience"]}
                />
                <Area
                  type="monotone"
                  dataKey="score"
                  stroke={accent}
                  strokeWidth={2}
                  fill="url(#salienceFill)"
                />
              </AreaChart>
            </ResponsiveContainer>
          ) : (
            <EmptyChart />
          )}
        </ChartCard>

        <ChartCard title="Chapter lengths" description="Minutes spent in each research chapter.">
          {chapters.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={chapters.map((chapter) => ({
                  ...chapter,
                  minutes: Math.round((chapter.seconds / 60) * 10) / 10,
                }))}
                layout="vertical"
                margin={{ top: 4, right: 12, left: 4, bottom: 0 }}
              >
                <CartesianGrid stroke={line} strokeDasharray="3 3" horizontal={false} />
                <XAxis type="number" tick={{ fill: muted, fontSize: 10 }} stroke={line} />
                <YAxis
                  type="category"
                  dataKey="chapter"
                  width={92}
                  tick={{ fill: muted, fontSize: 10 }}
                  stroke={line}
                />
                <Tooltip
                  contentStyle={tooltipStyle}
                  formatter={(value) => [`${numberValue(value)} min`, "length"]}
                />
                <Bar dataKey="minutes" fill={accent} radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyChart />
          )}
        </ChartCard>

        <ChartCard title="Entity frequency" description="Named entities mentioned across Moments.">
          {entities.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={entities} margin={{ top: 6, right: 6, left: -24, bottom: 0 }}>
                <CartesianGrid stroke={line} strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" tick={{ fill: muted, fontSize: 10 }} stroke={line} />
                <YAxis allowDecimals={false} tick={{ fill: muted, fontSize: 10 }} stroke={line} width={40} />
                <Tooltip
                  contentStyle={tooltipStyle}
                  formatter={(value) => [numberValue(value), "mentions"]}
                />
                <Bar dataKey="count" fill={accent} radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <EmptyChart />
          )}
        </ChartCard>

        <ChartCard title="Content mix" description="Visual content types detected by vision.">
          {content.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Tooltip contentStyle={tooltipStyle} />
                <Legend
                  wrapperStyle={{ fontSize: "11px", color: muted }}
                  formatter={(value: string) => <span style={{ color: muted }}>{value}</span>}
                />
                <Pie
                  data={content}
                  dataKey="count"
                  nameKey="content_type"
                  innerRadius="45%"
                  outerRadius="72%"
                  paddingAngle={2}
                  stroke={surface}
                >
                  {content.map((entry, index) => (
                    <Cell
                      key={entry.content_type}
                      fill={accent}
                      fillOpacity={pieColors[index % pieColors.length]}
                    />
                  ))}
                </Pie>
              </PieChart>
            </ResponsiveContainer>
          ) : (
            <EmptyChart />
          )}
        </ChartCard>
      </div>
    </section>
  );
}
