# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Golden-file and offline-safety tests for every export format."""

from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path

import pytest

from video_t_research.errors import ConfigurationError
from video_t_research.export import FORMATS, export_research
from video_t_research.models import (
    ActionItem,
    Chapter,
    Claim,
    FAQItem,
    GlossaryTerm,
    Moment,
    MomentVision,
    NumberStat,
    OpenQuestion,
    Quote,
    ResearchDoc,
    ResearchEntity,
    TimelineEntry,
    VideoScript,
)

GOLDEN = Path(__file__).resolve().parents[1] / "golden"


def build_fixture(job_dir: Path) -> tuple[ResearchDoc, VideoScript, Path]:
    frames = job_dir / "frames"
    frames.mkdir(parents=True)
    for name in ("m_000001_0.jpg", "m_000002_0.jpg", "m_000003_0.jpg"):
        (frames / name).write_bytes(b"\xff\xd8\xff\xe0" + name.encode("ascii") + b"\xff\xd9")
    (job_dir / "source.mp4").write_bytes(b"not-a-real-video")
    moments = [
        Moment(
            moment_id="m_000001",
            t_start=0.0,
            t_end=24.5,
            transcript="Welcome to the quarterly briefing.",
            frames=["frames/m_000001_0.jpg"],
            vision=MomentVision(
                description="A title slide",
                on_screen_text="Quarterly briefing",
                content_type="slide",
                entities=["Northwind"],
            ),
        ),
        Moment(
            moment_id="m_000002",
            t_start=24.5,
            t_end=61.25,
            transcript="Revenue grew 42 percent across the Northwind project.",
            frames=["frames/m_000002_0.jpg"],
            vision=MomentVision(
                description="A revenue chart",
                content_type="chart",
                entities=["Northwind"],
                numbers=["42"],
            ),
        ),
        Moment(
            moment_id="m_000003",
            t_start=61.25,
            t_end=120.0,
            transcript="Three risks remain in the supply chain.",
            frames=["frames/m_000003_0.jpg"],
        ),
    ]
    script = VideoScript(
        job_id="job-fixture",
        source_name="briefing.mp4",
        duration=120.0,
        language="en",
        moments=moments,
    )
    report = ResearchDoc(
        job_id="job-fixture",
        title="Quarterly Briefing",
        tldr="Revenue grew while three supply-chain risks remain.",
        executive_summary="The briefing covers growth and the risks that need attention.",
        chapters=[
            Chapter(
                title="Growth",
                t_start=0.0,
                t_end=61.25,
                summary="Revenue reached a new high.",
                key_points=["Revenue grew 42 percent."],
                quotes=[Quote(text="Revenue grew 42 percent.", moment_id="m_000002")],
                frames=["frames/m_000002_0.jpg"],
            ),
            Chapter(
                title="Risks",
                t_start=61.25,
                t_end=120.0,
                summary="Three risks remain.",
                key_points=["Supply chain risk is unresolved."],
                quotes=[Quote(text="Three risks remain.", moment_id="m_000003")],
            ),
        ],
        key_takeaways=["Growth is strong.", "Risk work continues."],
        claims=[
            Claim(text="Revenue grew 42 percent.", moment_ids=["m_000002"], confidence=0.9),
        ],
        entities=[
            ResearchEntity(
                name="Northwind",
                type="project",
                description="The project discussed in the briefing.",
                moment_ids=["m_000001", "m_000002"],
            )
        ],
        glossary=[GlossaryTerm(term="Moment", definition="A citable slice of evidence.")],
        timeline=[
            TimelineEntry(
                label="Revenue update",
                t_start=24.5,
                t_end=61.25,
                description="The growth number is presented.",
            )
        ],
        numbers_and_stats=[
            NumberStat(label="Revenue growth", value="42", unit="%", moment_id="m_000002")
        ],
        action_items=[ActionItem(text="Review the supply-chain plan.", moment_ids=["m_000003"])],
        open_questions=[OpenQuestion(text="Who owns the third risk?", moment_ids=["m_000003"])],
        faq=[
            FAQItem(
                question="How fast did revenue grow?",
                answer="It grew 42 percent.",
                moment_ids=["m_000002"],
            )
        ],
        mind_map="# Quarterly Briefing\n## Growth\n- Revenue\n## Risks\n- Supply chain",
    )
    return report, script, job_dir / "source.mp4"


@pytest.fixture
def fixture(tmp_path: Path) -> tuple[ResearchDoc, VideoScript, Path]:
    return build_fixture(tmp_path / "job")


def test_markdown_golden(fixture: tuple[ResearchDoc, VideoScript, Path], tmp_path: Path) -> None:
    report, script, video = fixture
    result = export_research(
        report, script, "markdown", tmp_path / "out", job_dir=video.parent, video_path=video
    )
    assert result.primary.name == "report.md"
    actual = result.primary.read_text(encoding="utf-8")
    golden = GOLDEN / "report.md"
    if os.environ.get("VTR_UPDATE_GOLDEN") or not golden.exists():
        GOLDEN.mkdir(parents=True, exist_ok=True)
        golden.write_text(actual, encoding="utf-8")
    assert actual == golden.read_text(encoding="utf-8")
    assert (tmp_path / "out" / "images" / "chapter-001_0.jpg").is_file()


def test_json_golden(fixture: tuple[ResearchDoc, VideoScript, Path], tmp_path: Path) -> None:
    report, script, _video = fixture
    result = export_research(report, script, "json", tmp_path / "out")
    actual = result.primary.read_text(encoding="utf-8")
    golden = GOLDEN / "report.json"
    if os.environ.get("VTR_UPDATE_GOLDEN") or not golden.exists():
        GOLDEN.mkdir(parents=True, exist_ok=True)
        golden.write_text(actual, encoding="utf-8")
    assert json.loads(actual) == json.loads(golden.read_text(encoding="utf-8"))
    payload = json.loads(actual)
    assert payload["report"]["job_id"] == "job-fixture"
    assert len(payload["script"]["moments"]) == 3


def test_html_is_offline_and_every_timestamp_is_valid(
    fixture: tuple[ResearchDoc, VideoScript, Path], tmp_path: Path
) -> None:
    report, script, video = fixture
    result = export_research(
        report, script, "html", tmp_path / "out", job_dir=video.parent, video_path=video
    )
    document = result.primary.read_text(encoding="utf-8")
    assert "http://" not in document
    assert "https://" not in document
    assert "data:image/jpeg;base64," in document
    assert 'id="player"' in document
    assert "window.vtrSeek" in document
    assert 'src="../job/source.mp4"' in document
    stamps = [float(value) for value in re.findall(r'data-seek="([0-9.]+)"', document)]
    assert stamps
    assert all(0.0 <= value <= script.duration for value in stamps)
    assert 24.5 in stamps
    assert 61.25 in stamps
    embedded = re.search(r'data:image/jpeg;base64,([^"]+)', document)
    assert embedded is not None
    assert base64.b64decode(embedded.group(1)).startswith(b"\xff\xd8")


def test_html_escapes_untrusted_report_text(
    fixture: tuple[ResearchDoc, VideoScript, Path], tmp_path: Path
) -> None:
    report, script, video = fixture
    report.title = "<script>alert('x')</script>"
    report.tldr = "</script><img src=x onerror=alert(1)>"
    document = export_research(
        report, script, "html", tmp_path / "out", job_dir=video.parent, video_path=video
    ).primary.read_text(encoding="utf-8")
    assert "<script>alert" not in document
    assert "&lt;script&gt;" in document
    assert "<img src=x" not in document


def test_obsidian_notes_are_path_safe(
    fixture: tuple[ResearchDoc, VideoScript, Path], tmp_path: Path
) -> None:
    report, script, _video = fixture
    report.chapters[0].title = "../../Escape"
    report.entities[0].name = "..\\..\\Northwind"
    out = tmp_path / "vault"
    result = export_research(report, script, "obsidian", out, job_dir=tmp_path / "job")
    assert result.files
    assert (out / "index.md").is_file()
    chapter_files = list((out / "Chapters").glob("*.md"))
    assert chapter_files
    assert all(path.resolve().parent == (out / "Chapters").resolve() for path in chapter_files)
    index = (out / "index.md").read_text(encoding="utf-8")
    assert "[[Chapters/" in index
    assert "[[Entities/" in index


def test_obsidian_entity_wikilinks(
    fixture: tuple[ResearchDoc, VideoScript, Path], tmp_path: Path
) -> None:
    report, script, _video = fixture
    out = tmp_path / "vault"
    export_research(report, script, "obsidian", out, job_dir=tmp_path / "job")
    growth = (out / "Chapters" / "growth.md").read_text(encoding="utf-8")
    assert "[[Entities/Northwind|Northwind]]" in growth
    assert (out / "Entities" / "northwind.md").is_file()


def test_srt_and_vtt_cues(fixture: tuple[ResearchDoc, VideoScript, Path], tmp_path: Path) -> None:
    report, script, _video = fixture
    srt = export_research(report, script, "srt", tmp_path / "srt").primary.read_text(
        encoding="utf-8"
    )
    vtt = export_research(report, script, "vtt", tmp_path / "vtt").primary.read_text(
        encoding="utf-8"
    )
    assert "00:00:00,000 --> 00:00:24,500" in srt
    assert "Revenue grew 42 percent across the Northwind project." in srt
    assert vtt.startswith("WEBVTT")
    assert "00:00:24.500 --> 00:01:01.250" in vtt


def test_every_format_is_declared(
    fixture: tuple[ResearchDoc, VideoScript, Path], tmp_path: Path
) -> None:
    report, script, video = fixture
    for fmt in FORMATS:
        if fmt == "pdf":
            continue
        result = export_research(
            report,
            script,
            fmt,
            tmp_path / fmt,
            job_dir=video.parent,
            video_path=video,
        )
        assert result.files
        assert all(path.is_file() for path in result.files)


def test_pdf_optional_extra(fixture: tuple[ResearchDoc, VideoScript, Path], tmp_path: Path) -> None:
    report, script, _video = fixture
    pytest.importorskip("fpdf")
    result = export_research(report, script, "pdf", tmp_path / "pdf")
    assert result.primary.suffix == ".pdf"
    assert result.primary.read_bytes().startswith(b"%PDF")


def test_unknown_format_is_rejected(
    fixture: tuple[ResearchDoc, VideoScript, Path], tmp_path: Path
) -> None:
    report, script, _video = fixture
    with pytest.raises(ConfigurationError):
        export_research(report, script, "docx", tmp_path / "out")


def test_evidence_outside_job_is_not_exported(
    fixture: tuple[ResearchDoc, VideoScript, Path], tmp_path: Path
) -> None:
    report, script, video = fixture
    (tmp_path / "secret.jpg").write_bytes(b"secret")
    report.chapters[0].frames = ["../secret.jpg"]
    result = export_research(
        report, script, "markdown", tmp_path / "out", job_dir=video.parent, video_path=video
    )
    assert not list((tmp_path / "out" / "images").glob("*secret*"))
    assert "secret" not in result.primary.read_text(encoding="utf-8")


def test_absolute_frame_paths_are_rejected_without_a_job_root(tmp_path: Path) -> None:
    from video_t_research.export import _resolve_evidence_path

    secret = tmp_path / "outside.jpg"
    secret.write_bytes(b"\xff\xd8\xff\xe0not-really-jpeg")
    assert _resolve_evidence_path(str(secret), None) is None
    assert _resolve_evidence_path(str(secret), tmp_path.resolve()) == secret.resolve()
