// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Report tab: thesis, chapters, evidence links, and deterministic charts. */

import { frameUrl } from "../lib/api";
import { formatTime, percent } from "../lib/format";
import type { ResearchDoc, VideoScript } from "../types";
import { Icon } from "./Icons";
import { ReportCharts } from "./Charts";
import { Badge, Card, TimestampButton } from "./ui";

function momentTime(momentMap: Map<string, number>, momentId: string): number | null {
  const value = momentMap.get(momentId);
  return value === undefined ? null : value;
}

function MomentRef({
  momentId,
  momentMap,
  onMoment,
}: {
  momentId: string;
  momentMap: Map<string, number>;
  onMoment: (momentId: string) => void;
}) {
  const time = momentTime(momentMap, momentId);
  if (time === null) {
    return <Badge tone="neutral">{momentId}</Badge>;
  }
  return (
    <button
      type="button"
      onClick={() => onMoment(momentId)}
      className="inline-flex items-center gap-1 rounded-md border border-line bg-surface-raised px-1.5 py-0.5 font-mono text-[11px] text-accent transition hover:border-accent/50 hover:bg-accent-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      aria-label={`Jump to ${formatTime(time)} (${momentId})`}
    >
      <Icon name="play" className="h-2.5 w-2.5" />
      {formatTime(time)}
    </button>
  );
}

export function ReportView({
  report,
  script,
  jobId,
  onSeek,
  onMoment,
}: {
  report: ResearchDoc;
  script: VideoScript;
  jobId: string;
  onSeek: (seconds: number) => void;
  onMoment: (momentId: string) => void;
}) {
  const momentMap = new Map(script.moments.map((moment) => [moment.moment_id, moment.t_start]));
  const chartData = report.chart_data;

  return (
    <div className="space-y-6">
      <Card className="relative overflow-hidden border-accent/25 p-5 sm:p-6">
        <div
          className="pointer-events-none absolute -right-16 -top-20 h-56 w-56 rounded-full bg-accent/10 blur-3xl"
          aria-hidden="true"
        />
        <div className="relative">
          <div className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.2em] text-accent">
            <Icon name="sparkles" className="h-4 w-4" />
            <h2 className="text-[11px] font-semibold uppercase tracking-[0.2em]">Thesis</h2>
          </div>
          <p className="mt-3 text-lg font-medium leading-8 text-text sm:text-xl">{report.tldr}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Badge tone="neutral">{report.chapters.length} chapters</Badge>
            <Badge tone="neutral">{report.claims.length} claims</Badge>
            <Badge tone="neutral">{report.numbers_and_stats.length} data points</Badge>
            <Badge tone="accent">Evidence-linked</Badge>
          </div>
        </div>
      </Card>

      <Card className="p-5 sm:p-6">
        <h2 className="text-lg font-semibold text-text">Executive summary</h2>
        <p className="mt-3 whitespace-pre-line text-sm leading-7 text-text/90">
          {report.executive_summary}
        </p>
        {report.key_takeaways.length ? (
          <div className="mt-6 border-t border-line pt-5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">
              Key takeaways
            </h3>
            <ul className="mt-3 grid gap-2 sm:grid-cols-2">
              {report.key_takeaways.map((takeaway) => (
                <li key={takeaway} className="flex items-start gap-2 text-sm leading-6 text-text/90">
                  <Icon name="check" className="mt-1 h-4 w-4 shrink-0 text-accent" />
                  <span>{takeaway}</span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </Card>

      <ReportCharts data={chartData} />

      {report.chapters.length ? (
        <section aria-labelledby="chapters-heading">
          <div className="flex items-end justify-between gap-3">
            <div>
              <h2 id="chapters-heading" className="text-lg font-semibold text-text">
                Chapters
              </h2>
              <p className="mt-1 text-xs text-muted">
                Topic shifts found in the embedding space, with source moments.
              </p>
            </div>
          </div>
          <div className="mt-4 space-y-4">
            {report.chapters.map((chapter, index) => (
              <Card key={`${chapter.title}-${index}`} className="p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="flex min-w-0 items-start gap-3">
                    <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-line bg-surface-raised font-mono text-xs font-semibold text-accent">
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <div className="min-w-0">
                      <h3 className="text-base font-semibold text-text">{chapter.title}</h3>
                      <p className="mt-1 text-xs text-muted">
                        {formatTime(chapter.t_start)} – {formatTime(chapter.t_end)}
                      </p>
                    </div>
                  </div>
                  <TimestampButton
                    seconds={chapter.t_start}
                    onSeek={onSeek}
                    label={`Play ${chapter.title} at ${formatTime(chapter.t_start)}`}
                  />
                </div>
                <p className="mt-4 text-sm leading-7 text-text/90">{chapter.summary}</p>

                {chapter.key_points.length ? (
                  <ul className="mt-3 space-y-1.5">
                    {chapter.key_points.map((point) => (
                      <li key={point} className="flex items-start gap-2 text-sm leading-6 text-muted">
                        <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-accent" aria-hidden="true" />
                        <span>{point}</span>
                      </li>
                    ))}
                  </ul>
                ) : null}

                {chapter.quotes.length ? (
                  <div className="mt-4 space-y-2">
                    {chapter.quotes.map((quote) => (
                      <blockquote
                        key={`${quote.moment_id}-${quote.text.slice(0, 12)}`}
                        className="rounded-r-lg border-l-2 border-accent/60 bg-surface-raised/60 py-2 pl-3 pr-2"
                      >
                        <p className="text-sm italic leading-6 text-text/90">“{quote.text}”</p>
                        <div className="mt-1.5">
                          <MomentRef
                            momentId={quote.moment_id}
                            momentMap={momentMap}
                            onMoment={onMoment}
                          />
                        </div>
                      </blockquote>
                    ))}
                  </div>
                ) : null}

                {chapter.frames.length ? (
                  <div className="mt-4 flex gap-2 overflow-x-auto pb-1">
                    {chapter.frames.slice(0, 4).map((frame) => (
                      <button
                        key={frame}
                        type="button"
                        onClick={() => onSeek(chapter.t_start)}
                        className="group shrink-0 overflow-hidden rounded-lg border border-line focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                        aria-label={`Show evidence frame for ${chapter.title}`}
                      >
                        <img
                          src={frameUrl(jobId, frame)}
                          alt={`Evidence frame from ${chapter.title}`}
                          loading="lazy"
                          className="h-16 w-28 object-cover transition group-hover:scale-[1.03]"
                        />
                      </button>
                    ))}
                  </div>
                ) : null}
              </Card>
            ))}
          </div>
        </section>
      ) : null}

      {report.claims.length ? (
        <Card className="p-5 sm:p-6">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-text">Claims & confidence</h2>
              <p className="mt-1 text-xs text-muted">
                Every claim points to at least one Moment; low-confidence claims are marked.
              </p>
            </div>
            <Icon name="shield" className="h-5 w-5 text-accent" />
          </div>
          <ul className="mt-4 divide-y divide-line">
            {report.claims.map((claim) => (
              <li key={claim.text} className="py-3 first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <p className="max-w-2xl text-sm leading-6 text-text/90">{claim.text}</p>
                  <Badge tone={claim.confidence >= 0.7 ? "accent" : "warning"}>
                    {percent(claim.confidence)} confidence
                  </Badge>
                </div>
                <div className="mt-2 flex flex-wrap items-center gap-1.5">
                  {claim.moment_ids.map((momentId) => (
                    <MomentRef
                      key={momentId}
                      momentId={momentId}
                      momentMap={momentMap}
                      onMoment={onMoment}
                    />
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-2">
        {report.numbers_and_stats.length ? (
          <Card className="p-5 sm:p-6">
            <h2 className="text-base font-semibold text-text">Numbers & stats</h2>
            <dl className="mt-4 grid grid-cols-2 gap-3">
              {report.numbers_and_stats.map((number, index) => (
                <div
                  key={`${number.label}-${index}`}
                  className="rounded-xl border border-line bg-surface-raised/50 p-3"
                >
                  <dt className="text-[11px] leading-4 text-muted">{number.label}</dt>
                  <dd className="mt-1 font-mono text-lg font-semibold text-text">
                    {number.value}
                    {number.unit ? <span className="ml-0.5 text-xs text-muted">{number.unit}</span> : null}
                    {number.moment_id ? (
                      <span className="mt-2 block">
                        <MomentRef
                          momentId={number.moment_id}
                          momentMap={momentMap}
                          onMoment={onMoment}
                        />
                      </span>
                    ) : null}
                  </dd>
                </div>
              ))}
            </dl>
          </Card>
        ) : null}

        {report.timeline.length ? (
          <Card className="p-5 sm:p-6">
            <h2 className="text-base font-semibold text-text">Timeline</h2>
            <ol className="mt-4 space-y-3">
              {report.timeline.map((entry, index) => (
                <li key={`${entry.label}-${index}`} className="flex gap-3">
                  <div className="flex flex-col items-center">
                    <span className="mt-1 h-2 w-2 rounded-full bg-accent" aria-hidden="true" />
                    {index < report.timeline.length - 1 ? (
                      <span className="mt-1 w-px flex-1 bg-line" aria-hidden="true" />
                    ) : null}
                  </div>
                  <div className="min-w-0 pb-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-medium text-text">{entry.label}</p>
                      <TimestampButton seconds={entry.t_start} onSeek={onSeek} />
                    </div>
                    {entry.description ? (
                      <p className="mt-1 text-xs leading-5 text-muted">{entry.description}</p>
                    ) : null}
                  </div>
                </li>
              ))}
            </ol>
          </Card>
        ) : null}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {report.action_items.length ? (
          <Card className="p-5 sm:p-6">
            <h2 className="text-base font-semibold text-text">Action items</h2>
            <ul className="mt-4 space-y-3">
              {report.action_items.map((item, index) => (
                <li key={`${item.text}-${index}`} className="flex items-start gap-2.5">
                  <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded border border-accent/30 bg-accent-soft text-[10px] font-semibold text-accent">
                    {index + 1}
                  </span>
                  <div>
                    <p className="text-sm leading-6 text-text/90">{item.text}</p>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {item.moment_ids.map((momentId) => (
                        <MomentRef
                          key={momentId}
                          momentId={momentId}
                          momentMap={momentMap}
                          onMoment={onMoment}
                        />
                      ))}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          </Card>
        ) : null}

        {report.open_questions.length ? (
          <Card className="p-5 sm:p-6">
            <h2 className="text-base font-semibold text-text">Open questions</h2>
            <ul className="mt-4 space-y-3">
              {report.open_questions.map((item, index) => (
                <li key={`${item.text}-${index}`} className="flex items-start gap-2.5">
                  <Icon name="help" className="mt-0.5 h-4 w-4 shrink-0 text-muted" />
                  <div>
                    <p className="text-sm leading-6 text-text/90">{item.text}</p>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {item.moment_ids.map((momentId) => (
                        <MomentRef
                          key={momentId}
                          momentId={momentId}
                          momentMap={momentMap}
                          onMoment={onMoment}
                        />
                      ))}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          </Card>
        ) : null}
      </div>

      {report.faq.length ? (
        <Card className="p-5 sm:p-6">
          <h2 className="text-base font-semibold text-text">Questions the video answers</h2>
          <div className="mt-3 divide-y divide-line">
            {report.faq.map((item, index) => (
              <details key={`${item.question}-${index}`} className="group py-3" open={index === 0}>
                <summary className="flex cursor-pointer list-none items-center justify-between gap-3 text-sm font-medium text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
                  {item.question}
                  <Icon
                    name="chevron-down"
                    className="h-4 w-4 shrink-0 text-muted transition group-open:rotate-180"
                  />
                </summary>
                <p className="mt-2 text-sm leading-6 text-muted">{item.answer}</p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {item.moment_ids.map((momentId) => (
                    <MomentRef
                      key={momentId}
                      momentId={momentId}
                      momentMap={momentMap}
                      onMoment={onMoment}
                    />
                  ))}
                </div>
              </details>
            ))}
          </div>
        </Card>
      ) : null}

      {report.glossary.length || report.entities.length ? (
        <Card className="p-5 sm:p-6">
          {report.glossary.length ? (
            <>
              <h2 className="text-base font-semibold text-text">Glossary</h2>
              <dl className="mt-4 grid gap-3 sm:grid-cols-2">
                {report.glossary.map((term) => (
                  <div key={term.term} className="rounded-xl border border-line bg-surface-raised/50 p-3">
                    <dt className="text-sm font-medium text-text">{term.term}</dt>
                    <dd className="mt-1 text-xs leading-5 text-muted">{term.definition}</dd>
                  </div>
                ))}
              </dl>
            </>
          ) : null}
          {report.entities.length ? (
            <div className={report.glossary.length ? "mt-6 border-t border-line pt-5" : ""}>
              <h2 className="text-base font-semibold text-text">Named entities</h2>
              <div className="mt-3 flex flex-wrap gap-2">
                {report.entities.map((entity) => (
                  <button
                    key={entity.name}
                    type="button"
                    onClick={() => {
                      const first = entity.moment_ids[0];
                      if (first) {
                        onMoment(first);
                      }
                    }}
                    disabled={!entity.moment_ids.length}
                    className="rounded-full border border-line bg-surface-raised px-3 py-1 text-xs text-text transition hover:border-accent/50 hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:cursor-default disabled:hover:border-line disabled:hover:text-text"
                  >
                    {entity.name}
                    <span className="ml-1.5 font-mono text-[10px] text-muted">
                      {entity.moment_ids.length}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          ) : null}
        </Card>
      ) : null}
    </div>
  );
}
