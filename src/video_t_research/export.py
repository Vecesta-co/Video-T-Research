# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Portable exports of a ResearchDoc and its Video-T-Research Script.

Every exporter takes the same two validated models. Markdown writes a report
plus an ``images/`` folder, HTML embeds thumbnails as data URIs and seeks a
relative video file, JSON preserves both models verbatim, Obsidian writes one
note per chapter with entity wikilinks, and SRT/VTT are rendered from Moment
timestamps. PDF is optional because it needs the ``pdf`` extra.

Export filenames are always sanitised and every evidence path is resolved under
the job directory before it is copied or embedded. Untrusted report text is
HTML-escaped and JSON is escaped for inline script contexts.
"""

from __future__ import annotations

import base64
import html
import json
import mimetypes
import os
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote as urlquote

from video_t_research.errors import ConfigurationError, StorageError
from video_t_research.models import (
    Chapter,
    Moment,
    ResearchDoc,
    VideoScript,
)
from video_t_research.utils.paths import (
    ensure_dir,
    safe_filename,
    write_json_atomic,
    write_text_atomic,
)
from video_t_research.utils.timecode import format_timestamp

ExportFormat = Literal["markdown", "html", "json", "obsidian", "srt", "vtt", "pdf"]

FORMATS: tuple[str, ...] = ("markdown", "html", "json", "obsidian", "srt", "vtt", "pdf")
CORE_FORMATS: tuple[str, ...] = ("markdown", "html", "json", "obsidian", "srt", "vtt")
MAX_EMBEDDED_FRAMES = 96
MAX_FRAME_BYTES = 2 * 1024 * 1024
_SLUG = re.compile(r"[^a-z0-9]+")
_WINDOWS_RESERVED = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{number}" for number in range(1, 10)),
    *(f"lpt{number}" for number in range(1, 10)),
}


@dataclass
class ExportResult:
    """Files written by one export operation."""

    format: str
    output_dir: Path
    files: list[Path] = field(default_factory=list)

    @property
    def primary(self) -> Path:
        """The file a user is most likely to open."""
        return self.files[0] if self.files else self.output_dir


def export_research(
    report: ResearchDoc,
    script: VideoScript,
    export_format: str,
    output_dir: Path,
    *,
    job_dir: Path | None = None,
    video_path: Path | None = None,
) -> ExportResult:
    """Export one report/script pair in the requested format."""
    normalised = export_format.strip().lower()
    if normalised not in FORMATS:
        raise ConfigurationError(
            f"Unknown export format {export_format!r}.",
            hint=f"Choose one of: {', '.join(FORMATS)}.",
        )
    root = ensure_dir(output_dir)
    resolved_job = job_dir.resolve() if job_dir is not None else None
    exporter = {
        "markdown": _export_markdown,
        "html": _export_html,
        "json": _export_json,
        "obsidian": _export_obsidian,
        "srt": _export_srt,
        "vtt": _export_vtt,
        "pdf": _export_pdf,
    }[normalised]
    files = exporter(
        report,
        script,
        root,
        job_dir=resolved_job,
        video_path=video_path,
    )
    return ExportResult(format=normalised, output_dir=root, files=files)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _chapter_moments(chapter: Chapter, script: VideoScript) -> list[Moment]:
    return [
        moment
        for moment in script.moments
        if moment.t_end > chapter.t_start and moment.t_start < chapter.t_end
    ]


def _chapter_frames(chapter: Chapter, script: VideoScript) -> list[str]:
    """Return chapter frames, falling back to frames of overlapping Moments."""
    frames = [path for path in chapter.frames if path]
    if frames:
        return list(dict.fromkeys(frames))
    return list(
        dict.fromkeys(
            path for moment in _chapter_moments(chapter, script) for path in moment.frames if path
        )
    )


def _resolve_evidence_path(raw: str, job_dir: Path | None) -> Path | None:
    """Resolve a frame reference inside the job directory, or reject it."""
    if is_remote_reference(raw):
        return None
    candidate = Path(raw)
    if not candidate.is_absolute():
        if job_dir is None:
            return None
        candidate = job_dir / candidate
    elif job_dir is None:
        # Without a job root there is no containment check, so an absolute path
        # could copy any file on the machine into an export.
        return None
    try:
        resolved = candidate.resolve()
    except OSError:
        return None
    if job_dir is not None:
        try:
            resolved.relative_to(job_dir)
        except ValueError:
            return None
    if not resolved.is_file():
        return None
    return resolved


def is_remote_reference(value: str) -> bool:
    """Return whether a frame reference is an absolute URL or data URI."""
    lowered = value.strip().lower()
    return lowered.startswith(("http://", "https://", "data:", "javascript:"))


def _copy_frame(
    raw: str,
    job_dir: Path | None,
    images_dir: Path,
    stem: str,
    index: int,
) -> str | None:
    source = _resolve_evidence_path(raw, job_dir)
    if source is None:
        return None
    suffix = source.suffix.lower() if source.suffix.lower() in {".jpg", ".jpeg", ".png"} else ".jpg"
    filename = safe_filename(f"{stem}_{index}{suffix}", fallback=f"frame_{index}.jpg")
    destination = images_dir / filename
    if not destination.exists():
        try:
            destination.write_bytes(source.read_bytes())
        except OSError as exc:
            raise StorageError(f"Could not copy evidence frame: {exc}") from exc
    return f"images/{urlquote(filename)}"


def _frame_data_uri(raw: str, job_dir: Path | None) -> str | None:
    source = _resolve_evidence_path(raw, job_dir)
    if source is None or source.stat().st_size > MAX_FRAME_BYTES:
        return None
    mime = mimetypes.guess_type(source.name)[0] or "image/jpeg"
    try:
        encoded = base64.b64encode(source.read_bytes()).decode("ascii")
    except OSError:
        return None
    return f"data:{mime};base64,{encoded}"


def _citation_links(moment_ids: Iterable[str], script: VideoScript) -> str:
    moments = script.moment_map()
    links: list[str] = []
    for moment_id in dict.fromkeys(moment_ids):
        moment = moments.get(moment_id)
        if moment is None:
            continue
        stamp = format_timestamp(moment.t_start)
        links.append(f"[{stamp}](#t={moment.t_start:.3f})")
    return " ".join(links)


def _slug(value: str, *, fallback: str = "untitled", max_length: int = 80) -> str:
    cleaned = _SLUG.sub("-", value.lower()).strip("-")
    if not cleaned:
        cleaned = fallback
    if cleaned.lower() in _WINDOWS_RESERVED:
        cleaned = f"{cleaned}-note"
    return cleaned[:max_length].rstrip("-") or fallback


def slugify(value: str, *, fallback: str = "untitled") -> str:
    """Public slug helper shared by the CLI and Obsidian exporter."""
    return _slug(value, fallback=fallback)


def _unique_name(base: str, used: set[str], suffix: str) -> str:
    candidate = base
    counter = 2
    while candidate.lower() in used:
        candidate = f"{base}-{counter}"
        counter += 1
    used.add(candidate.lower())
    return f"{candidate}{suffix}"


def _write(path: Path, text: str) -> Path:
    return write_text_atomic(path, text)


def _write_json(path: Path, payload: Any) -> Path:
    return write_json_atomic(path, payload)


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------


def _export_markdown(
    report: ResearchDoc,
    script: VideoScript,
    output_dir: Path,
    *,
    job_dir: Path | None,
    video_path: Path | None,
) -> list[Path]:
    images_dir = ensure_dir(output_dir / "images")
    sections: list[str] = [
        f"# {report.title}",
        "",
        f"> {report.tldr}",
        "",
        f"**Source:** {script.source_name or 'unknown'} · "
        f"**Duration:** {format_timestamp(script.duration)} · "
        f"**Evidence Moments:** {len(script.moments)}",
        "",
    ]
    if video_path is not None:
        relative_video = os.path.relpath(video_path, output_dir).replace(os.sep, "/")
        sections.append(f"[Open the source video]({urlquote(relative_video)})")
        sections.append("")

    sections.extend(["## Executive summary", "", report.executive_summary, ""])

    if report.key_takeaways:
        sections.extend(["## Key takeaways", ""])
        sections.extend(f"- {item}" for item in report.key_takeaways)
        sections.append("")

    for chapter_number, chapter in enumerate(report.chapters, start=1):
        sections.extend(
            [
                f"## {chapter_number}. {chapter.title}",
                "",
                f"*{format_timestamp(chapter.t_start)} - {format_timestamp(chapter.t_end)}*",
                "",
                chapter.summary,
                "",
            ]
        )
        image_lines: list[str] = []
        for index, raw in enumerate(_chapter_frames(chapter, script)[:3]):
            link = _copy_frame(raw, job_dir, images_dir, f"chapter-{chapter_number:03d}", index)
            if link is not None:
                image_lines.append(f"![{chapter.title} frame {index + 1}]({link})")
        if image_lines:
            sections.extend(image_lines)
            sections.append("")
        if chapter.key_points:
            sections.extend(["### Key points", ""])
            sections.extend(f"- {point}" for point in chapter.key_points)
            sections.append("")
        if chapter.quotes:
            sections.extend(["### Quotes", ""])
            for quote in chapter.quotes:
                links = _citation_links([quote.moment_id], script)
                sections.append(f"> {quote.text} {links}".rstrip())
                sections.append("")

    if report.claims:
        sections.extend(["## Claims and evidence", ""])
        for claim in report.claims:
            links = _citation_links(claim.moment_ids, script)
            sections.append(f"- {claim.text} {links}".rstrip())
        sections.append("")

    if report.numbers_and_stats:
        sections.extend(["## Numbers and statistics", ""])
        for number in report.numbers_and_stats:
            value = " ".join(part for part in [number.value, number.unit] if part)
            links = _citation_links([number.moment_id] if number.moment_id else [], script)
            sections.append(f"- **{number.label}:** {value} {links}".rstrip())
        sections.append("")

    if report.timeline:
        sections.extend(["## Timeline", ""])
        for entry in report.timeline:
            stamp = format_timestamp(entry.t_start)
            sections.append(
                f"- **{stamp}** {entry.label}"
                + (f" — {entry.description}" if entry.description else "")
            )
        sections.append("")

    if report.entities:
        sections.extend(["## Entities", ""])
        for entity in report.entities:
            links = _citation_links(entity.moment_ids, script)
            description = f" — {entity.description}" if entity.description else ""
            sections.append(f"- **{entity.name}** ({entity.type}){description} {links}".rstrip())
        sections.append("")

    if report.glossary:
        sections.extend(["## Glossary", ""])
        for term in report.glossary:
            sections.append(f"- **{term.term}:** {term.definition}")
        sections.append("")

    if report.action_items:
        sections.extend(["## Action items", ""])
        for action in report.action_items:
            links = _citation_links(action.moment_ids, script)
            sections.append(f"- [ ] {action.text} {links}".rstrip())
        sections.append("")

    if report.open_questions:
        sections.extend(["## Open questions", ""])
        for question in report.open_questions:
            links = _citation_links(question.moment_ids, script)
            sections.append(f"- {question.text} {links}".rstrip())
        sections.append("")

    if report.faq:
        sections.extend(["## FAQ", ""])
        for item in report.faq:
            links = _citation_links(item.moment_ids, script)
            sections.append(f"### {item.question}")
            sections.append("")
            sections.append(f"{item.answer} {links}".rstrip())
            sections.append("")

    if report.mind_map:
        sections.extend(["## Mind map", "", "```markmap", report.mind_map, "```", ""])

    sections.extend(
        [
            "---",
            "",
            "Exported by Video-T-Research. Every timestamp links to a validated Moment.",
            "",
        ]
    )
    path = _write(output_dir / "report.md", "\n".join(sections))
    return [path, *sorted(images_dir.glob("*"))]


# ---------------------------------------------------------------------------
# Self-contained HTML
# ---------------------------------------------------------------------------


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _html_seek_button(seconds: float, label: str, *, css: str = "stamp") -> str:
    return (
        f'<button type="button" class="{css}" data-seek="{seconds:.3f}" '
        f'title="Play from {format_timestamp(seconds)}">{_esc(label)}</button>'
    )


def _html_citations(moment_ids: Iterable[str], script: VideoScript) -> str:
    moments = script.moment_map()
    links = []
    for moment_id in dict.fromkeys(moment_ids):
        moment = moments.get(moment_id)
        if moment is None:
            continue
        links.append(_html_seek_button(moment.t_start, f"[{format_timestamp(moment.t_start)}]"))
    return " ".join(links)


def _safe_inline_json(payload: Any) -> str:
    """Serialise JSON so no report text can terminate the script element."""
    rendered = json.dumps(payload, ensure_ascii=True)
    return rendered.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _export_html(
    report: ResearchDoc,
    script: VideoScript,
    output_dir: Path,
    *,
    job_dir: Path | None,
    video_path: Path | None,
) -> list[Path]:
    if video_path is not None:
        video_src = os.path.relpath(video_path, output_dir).replace(os.sep, "/")
    else:
        video_src = "source.mp4"
    video_href = urlquote(video_src)
    embedded: list[str] = []
    seen_embedded: set[str] = set()
    for chapter in report.chapters:
        for raw in _chapter_frames(chapter, script)[:2]:
            if raw in seen_embedded or len(embedded) >= MAX_EMBEDDED_FRAMES:
                break
            uri = _frame_data_uri(raw, job_dir)
            if uri is not None:
                seen_embedded.add(raw)
                embedded.append(uri)

    chapter_html: list[str] = []
    for number, chapter in enumerate(report.chapters, start=1):
        image = ""
        frames = _chapter_frames(chapter, script)
        if frames:
            uri = _frame_data_uri(frames[0], job_dir)
            if uri is not None:
                image = (
                    f'<img class="thumb" src="{uri}" alt="{_esc(chapter.title)} evidence frame" '
                    f'data-seek="{chapter.t_start:.3f}" loading="lazy">'
                )
        points = "".join(f"<li>{_esc(point)}</li>" for point in chapter.key_points)
        quotes = "".join(
            f"<blockquote>{_esc(quote.text)} "
            f"{_html_citations([quote.moment_id], script)}</blockquote>"
            for quote in chapter.quotes
        )
        chapter_html.append(
            f"""<section class="card chapter" id="chapter-{number}">
  <header class="chapter-head">
    {image}
    <div>
      <h2>{_esc(chapter.title)}</h2>
      <p class="meta">{_html_seek_button(chapter.t_start, format_timestamp(chapter.t_start))}
      <span class="dash">&ndash;</span>
      {_html_seek_button(chapter.t_end, format_timestamp(chapter.t_end))}</p>
    </div>
  </header>
  <p>{_esc(chapter.summary)}</p>
  {"<ul>" + points + "</ul>" if points else ""}
  {quotes}
</section>"""
        )

    claim_items = "".join(
        f"<li>{_esc(claim.text)} {_html_citations(claim.moment_ids, script)}</li>"
        for claim in report.claims
    )
    numbers = "".join(
        "<li><strong>{}</strong> {} {}</li>".format(
            _esc(number.label),
            _esc(" ".join(part for part in [number.value, number.unit] if part)),
            _html_citations([number.moment_id] if number.moment_id else [], script),
        )
        for number in report.numbers_and_stats
    )
    entities = "".join(
        f"<li><strong>{_esc(entity.name)}</strong> <span class=meta>({_esc(entity.type)})</span> "
        f"{_esc(entity.description)} {_html_citations(entity.moment_ids, script)}</li>"
        for entity in report.entities
    )
    timeline = "".join(
        f"<li>{_html_seek_button(entry.t_start, format_timestamp(entry.t_start))} "
        f"<strong>{_esc(entry.label)}</strong> {_esc(entry.description)}</li>"
        for entry in report.timeline
    )
    actions = "".join(
        f"<li>{_esc(action.text)} {_html_citations(action.moment_ids, script)}</li>"
        for action in report.action_items
    )
    questions = "".join(
        f"<li>{_esc(question.text)} {_html_citations(question.moment_ids, script)}</li>"
        for question in report.open_questions
    )
    faq = "".join(
        f"<details><summary>{_esc(item.question)}</summary><p>{_esc(item.answer)} "
        f"{_html_citations(item.moment_ids, script)}</p></details>"
        for item in report.faq
    )
    glossary = "".join(
        f"<li><strong>{_esc(term.term)}</strong>: {_esc(term.definition)}</li>"
        for term in report.glossary
    )

    def section(title: str, body: str) -> str:
        return f'<section class="card"><h2>{_esc(title)}</h2>{body}</section>' if body else ""

    takeaways = "".join(f"<li>{_esc(item)}</li>" for item in report.key_takeaways)
    takeaways_html = f"<h3>Key takeaways</h3><ul>{takeaways}</ul>" if takeaways else ""
    inline_data = _safe_inline_json(
        {"report": report.model_dump(mode="json"), "script": script.model_dump(mode="json")}
    )
    video_fallback = (
        f"<p>Your browser cannot play this video. Open "
        f'<a href="{_esc(video_href)}">the source file</a>.</p>'
    )

    document = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>{_esc(report.title)} · Video-T-Research</title>
<style>
:root {{ color-scheme: dark light; --bg:#0d1117; --card:#161b22; --ink:#e6edf3;
  --muted:#9da7b3; --accent:#7ee787; --line:#30363d; }}
@media (prefers-color-scheme: light) {{ :root {{ --bg:#f6f8fa; --card:#fff; --ink:#1f2328;
  --muted:#59636e; --accent:#116329; --line:#d0d7de; }} }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:var(--ink); font:16px/1.6 system-ui, sans-serif; }}
main {{ max-width:1040px; margin:0 auto; padding:24px; }}
h1,h2,h3 {{ line-height:1.25; }}
h1 {{ font-size:clamp(1.7rem,4vw,2.6rem); margin:.2em 0; }}
a {{ color:var(--accent); }}
.card {{ background:var(--card); border:1px solid var(--line); border-radius:12px;
  padding:20px; margin:18px 0; }}
.meta {{ color:var(--muted); font-size:.9rem; }}
.hero {{ padding:28px; }}
.hero p {{ font-size:1.15rem; }}
video {{ width:100%; max-height:65vh; border-radius:10px; background:#000; }}
button.stamp {{ background:none; border:0; padding:0; color:var(--accent); cursor:pointer;
  font:inherit; text-decoration:underline; }}
button.thumb-btn {{ border:0; background:none; padding:0; }}
.thumb {{ width:100%; max-width:280px; aspect-ratio:16/9; object-fit:cover; border-radius:8px;
  border:1px solid var(--line); cursor:pointer; }}
.chapter-head {{ display:flex; gap:18px; align-items:flex-start; flex-wrap:wrap; }}
.chapter-head > div {{ flex:1 1 260px; }}
ul,ol {{ padding-left:1.3rem; }}
blockquote {{ border-left:3px solid var(--accent); margin:12px 0; padding:4px 14px;
  color:var(--muted); }}
details {{ border-top:1px solid var(--line); padding:8px 0; }}
summary {{ cursor:pointer; font-weight:600; }}
pre {{ overflow:auto; padding:14px; background:var(--bg); border-radius:8px; }}
.dash {{ color:var(--muted); }}
footer {{ color:var(--muted); font-size:.85rem; margin:32px 0; }}
@media print {{ body {{ background:#fff; color:#000; }} .card {{ break-inside:avoid; }}
  video {{ display:none; }} }}
</style>
</head>
<body data-duration="{script.duration:.3f}">
<main>
<header class="card hero">
  <p class="meta">Video-T-Research · {_esc(script.source_name or "Untitled video")} ·
  {_esc(format_timestamp(script.duration))} · {len(script.moments)} evidence Moments</p>
  <h1>{_esc(report.title)}</h1>
  <p>{_esc(report.tldr)}</p>
  <video id="player" controls preload="metadata" src="{_esc(video_href)}">
    {video_fallback}
  </video>
</header>
<section class="card"><h2>Executive summary</h2><p>{_esc(report.executive_summary)}</p>
{takeaways_html}
</section>
{"".join(chapter_html)}
{section("Claims and evidence", f"<ul>{claim_items}</ul>" if claim_items else "")}
{section("Numbers and statistics", f"<ul>{numbers}</ul>" if numbers else "")}
{section("Timeline", f"<ul>{timeline}</ul>" if timeline else "")}
{section("Entities", f"<ul>{entities}</ul>" if entities else "")}
{section("Glossary", f"<ul>{glossary}</ul>" if glossary else "")}
{section("Action items", f"<ul>{actions}</ul>" if actions else "")}
{section("Open questions", f"<ul>{questions}</ul>" if questions else "")}
{section("FAQ", faq)}
{section("Mind map", f"<pre>{_esc(report.mind_map)}</pre>" if report.mind_map else "")}
<footer>Generated locally by Video-T-Research. No network access is required to read this file.
Every timestamp is checked against the exported Script.</footer>
</main>
<script>
(function () {{
  "use strict";
  var player = document.getElementById("player");
  function seek(seconds) {{
    var value = Number(seconds);
    if (!Number.isFinite(value) || value < 0) return;
    if (player) {{
      try {{ player.currentTime = value; }} catch (error) {{ /* metadata not ready */ }}
      var playing = player.play();
      if (playing && typeof playing.catch === "function") playing.catch(function () {{}});
    }}
    document.querySelectorAll("[data-seek]").forEach(function (node) {{
      var active = Math.abs(Number(node.dataset.seek) - value) < 0.001;
      node.classList.toggle("active", active);
    }});
  }}
  window.vtrSeek = seek;
  document.querySelectorAll("[data-seek]").forEach(function (node) {{
    node.addEventListener("click", function (event) {{
      event.preventDefault();
      seek(node.dataset.seek);
    }});
  }});
  var params = new URLSearchParams(window.location.search);
  if (params.has("t")) seek(params.get("t"));
}})();
</script>
<script type="application/json" id="vtr-data">{inline_data}</script>
</body>
</html>
"""
    path = _write(output_dir / "report.html", document)
    return [path]


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------


def _export_json(
    report: ResearchDoc,
    script: VideoScript,
    output_dir: Path,
    *,
    job_dir: Path | None,
    video_path: Path | None,
) -> list[Path]:
    del job_dir, video_path
    payload = {
        "schema_version": 1,
        "generator": "Video-T-Research",
        "report": report.model_dump(mode="json"),
        "script": script.model_dump(mode="json"),
    }
    return [_write_json(output_dir / "report.json", payload)]


# ---------------------------------------------------------------------------
# Obsidian
# ---------------------------------------------------------------------------


def _frontmatter(values: dict[str, Any]) -> str:
    lines = ["---"]
    for key, value in values.items():
        if isinstance(value, list):
            rendered = ", ".join(json.dumps(str(item), ensure_ascii=False) for item in value)
            lines.append(f"{key}: [{rendered}]")
        else:
            lines.append(f"{key}: {json.dumps(str(value), ensure_ascii=False)}")
    lines.append("---")
    return "\n".join(lines)


def _wikilink(name: str) -> str:
    cleaned = name.replace("|", "-").replace("]", "").replace("[", "").strip()
    return f"[[Entities/{cleaned}|{cleaned}]]"


def _export_obsidian(
    report: ResearchDoc,
    script: VideoScript,
    output_dir: Path,
    *,
    job_dir: Path | None,
    video_path: Path | None,
) -> list[Path]:
    del job_dir, video_path
    chapters_dir = ensure_dir(output_dir / "Chapters")
    entities_dir = ensure_dir(output_dir / "Entities")
    used_chapters: set[str] = set()
    used_entities: set[str] = set()
    entity_notes: dict[str, str] = {}
    for entity in report.entities:
        filename = _unique_name(_slug(entity.name, fallback="entity"), used_entities, ".md")
        entity_notes[entity.name] = filename
        links = _obsidian_citations(entity.moment_ids, script)
        body = "\n".join(
            [
                _frontmatter(
                    {
                        "type": "entity",
                        "entity_type": entity.type,
                        "moments": entity.moment_ids,
                        "source": script.source_name,
                    }
                ),
                f"# {entity.name}",
                "",
                entity.description,
                "",
                "## Evidence",
                "",
                links or "_No validated evidence Moments._",
                "",
            ]
        )
        _write(entities_dir / filename, body)

    chapter_files: list[Path] = []
    for chapter in report.chapters:
        filename = _unique_name(_slug(chapter.title, fallback="chapter"), used_chapters, ".md")
        mentions = [
            _wikilink(entity.name)
            for entity in report.entities
            if any(
                entity.name.lower() in _searchable(moment).lower()
                for moment in _chapter_moments(chapter, script)
            )
        ]
        lines = [
            _frontmatter(
                {
                    "type": "chapter",
                    "source": script.source_name,
                    "start": chapter.t_start,
                    "end": chapter.t_end,
                    "entities": list(dict.fromkeys(mentions)),
                }
            ),
            f"# {chapter.title}",
            "",
            f"**{format_timestamp(chapter.t_start)} - {format_timestamp(chapter.t_end)}**",
            "",
            chapter.summary,
            "",
        ]
        if chapter.key_points:
            lines.extend(["## Key points", ""])
            lines.extend(f"- {point}" for point in chapter.key_points)
            lines.append("")
        if chapter.quotes:
            lines.extend(["## Quotes", ""])
            for quote in chapter.quotes:
                lines.append(
                    f"> {quote.text}\n>\n> {_obsidian_citations([quote.moment_id], script)}"
                )
                lines.append("")
        if mentions:
            entity_lines = [f"- {link}" for link in dict.fromkeys(mentions)]
            lines.extend(["## Entities", "", *entity_lines, ""])
        path = _write(chapters_dir / filename, "\n".join(lines))
        chapter_files.append(path)

    index_lines = [
        _frontmatter(
            {
                "type": "research-report",
                "source": script.source_name,
                "duration": script.duration,
                "moments": len(script.moments),
            }
        ),
        f"# {report.title}",
        "",
        f"> {report.tldr}",
        "",
        report.executive_summary,
        "",
        "## Chapters",
        "",
        *[
            f"- [[Chapters/{path.stem}|{chapter.title}]] — {format_timestamp(chapter.t_start)}"
            for chapter, path in zip(report.chapters, chapter_files, strict=True)
        ],
        "",
    ]
    if report.key_takeaways:
        index_lines.extend(["## Key takeaways", ""])
        index_lines.extend(f"- {item}" for item in report.key_takeaways)
        index_lines.append("")
    if entity_notes:
        index_lines.extend(["## Entities", ""])
        index_lines.extend(
            f"- [[Entities/{filename[:-3]}|{name}]]" for name, filename in entity_notes.items()
        )
        index_lines.append("")
    if report.mind_map:
        index_lines.extend(["## Mind map", "", "```markmap", report.mind_map, "```", ""])
    index = _write(output_dir / "index.md", "\n".join(index_lines))
    return [index, *chapter_files, *sorted(entities_dir.glob("*.md"))]


def _searchable(moment: Moment) -> str:
    return f"{moment.transcript} {moment.vision.description if moment.vision else ''}"


def _obsidian_citations(moment_ids: Iterable[str], script: VideoScript) -> str:
    snippets = []
    for moment_id in dict.fromkeys(moment_ids):
        moment = script.moment_map().get(moment_id)
        if moment is not None:
            snippets.append(
                f"[{format_timestamp(moment.t_start)}](#{moment.t_start:.3f}) — `{moment_id}`"
            )
    return " · ".join(snippets)


# ---------------------------------------------------------------------------
# Subtitles
# ---------------------------------------------------------------------------


def _subtitle_cues(script: VideoScript) -> list[tuple[float, float, str]]:
    cues: list[tuple[float, float, str]] = []
    for moment in script.moments:
        text = " ".join(moment.transcript.split())
        if not text:
            continue
        start = max(0.0, moment.t_start)
        end = max(start + 0.001, moment.t_end)
        cues.append((start, end, text))
    return cues


def _srt_time(seconds: float) -> str:
    total_ms = max(0, round(seconds * 1000))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def _vtt_time(seconds: float) -> str:
    return _srt_time(seconds).replace(",", ".")


def _export_srt(
    report: ResearchDoc,
    script: VideoScript,
    output_dir: Path,
    *,
    job_dir: Path | None,
    video_path: Path | None,
) -> list[Path]:
    del report, job_dir, video_path
    blocks = [
        f"{index}\n{_srt_time(start)} --> {_srt_time(end)}\n{text}\n"
        for index, (start, end, text) in enumerate(_subtitle_cues(script), start=1)
    ]
    return [_write(output_dir / "transcript.srt", "\n".join(blocks))]


def _export_vtt(
    report: ResearchDoc,
    script: VideoScript,
    output_dir: Path,
    *,
    job_dir: Path | None,
    video_path: Path | None,
) -> list[Path]:
    del report, job_dir, video_path
    blocks = ["WEBVTT\n"]
    for start, end, text in _subtitle_cues(script):
        blocks.append(f"{_vtt_time(start)} --> {_vtt_time(end)}\n{text}\n")
    return [_write(output_dir / "transcript.vtt", "\n".join(blocks))]


# ---------------------------------------------------------------------------
# PDF (optional extra)
# ---------------------------------------------------------------------------


def _pdf_text(value: str) -> str:
    """Keep core-font PDF exports from crashing on non-Latin characters."""
    return value.encode("latin-1", "replace").decode("latin-1")


def _export_pdf(
    report: ResearchDoc,
    script: VideoScript,
    output_dir: Path,
    *,
    job_dir: Path | None,
    video_path: Path | None,
) -> list[Path]:
    del job_dir, video_path
    try:
        from fpdf import FPDF
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise ConfigurationError(
            "PDF export needs the optional fpdf2 dependency.",
            hint="Install it with: uv sync --extra pdf  (or pip install 'video-t-research[pdf]')",
        ) from exc

    pdf = FPDF(format="A4", unit="mm")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_margins(18, 18, 18)
    pdf.add_page()

    def paragraph(height: float, text: str) -> None:
        # fpdf2 leaves the cursor at the right edge after multi_cell; reset it to
        # the left margin or the next zero-width cell has no room to render.
        pdf.multi_cell(0, height, _pdf_text(text), new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "B", 20)
    paragraph(9, report.title)
    pdf.set_font("Helvetica", "", 11)
    paragraph(6, report.tldr)
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 8, "Executive summary", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    paragraph(5, report.executive_summary)
    pdf.ln(2)

    for chapter in report.chapters:
        pdf.set_font("Helvetica", "B", 12)
        paragraph(
            7,
            f"{chapter.title} ({format_timestamp(chapter.t_start)} - "
            f"{format_timestamp(chapter.t_end)})",
        )
        pdf.set_font("Helvetica", "", 10)
        paragraph(5, chapter.summary)
        for point in chapter.key_points:
            paragraph(5, f"- {point}")
        for quoted in chapter.quotes:
            moment = script.find_moment(quoted.moment_id)
            stamp = format_timestamp(moment.t_start) if moment else "?"
            paragraph(5, f'"{quoted.text}" [{stamp}]')
        pdf.ln(2)

    if report.claims:
        pdf.set_font("Helvetica", "B", 13)
        pdf.cell(0, 8, "Claims and evidence", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 10)
        for claim in report.claims:
            stamps = " ".join(
                format_timestamp(moment.t_start)
                for moment_id in claim.moment_ids
                if (moment := script.find_moment(moment_id)) is not None
            )
            paragraph(5, f"- {claim.text} [{stamps}]")
    path = output_dir / "report.pdf"
    try:
        pdf.output(str(path))
    except OSError as exc:
        raise StorageError(f"Could not write PDF export: {exc}") from exc
    return [path]
