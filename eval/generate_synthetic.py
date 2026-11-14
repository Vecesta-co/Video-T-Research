# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Generate a small synthetic talk for CI and smoke runs.

The video is four 30-second slides (two minutes total) with spoken narration
when ffmpeg's ``flite`` filter is available. No Python TTS dependency is needed.
If ``flite`` is missing, the slides are rendered with silent audio so the
pipeline still has a valid media file.

Output (git-ignored): ``eval/videos/synthetic-talk.mp4`` and the committed
ground truth ``eval/ground_truth/synthetic-talk.json``.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VIDEO_DIR = ROOT / "eval" / "videos"
GROUND_TRUTH_DIR = ROOT / "eval" / "ground_truth"

SLIDE_SECONDS = 30

SLIDES: list[dict[str, str]] = [
    {
        "title": "Quarterly results",
        "body": "Northwind revenue grew 42 percent",
        "narration": (
            "Welcome to the quarterly research briefing. Revenue grew 42 percent across "
            "the Northwind project. This slide shows the headline growth number and the "
            "three regions that contributed most of it. Europe led the quarter, followed "
            "by North America and Japan."
        ),
    },
    {
        "title": "Supply-chain risks",
        "body": "Component delay - logistics cost - supplier concentration",
        "narration": (
            "The team identified three risks in the supply chain. The first risk is "
            "component delay. The second risk is rising logistics cost. The third risk is "
            "concentration among a small number of suppliers. Each risk has an owner and "
            "a mitigation plan for the next quarter."
        ),
    },
    {
        "title": "Recommendation",
        "body": "Diversify suppliers",
        "narration": (
            "The final recommendation is to diversify suppliers. We propose qualifying "
            "two additional vendors in each critical category. That reduces dependence on "
            "any single source and gives the team more room to negotiate on cost and "
            "delivery time."
        ),
    },
    {
        "title": "Next steps",
        "body": "Board review next week",
        "narration": (
            "We will review these findings with the board next week. The board will see "
            "the growth numbers, the risk register, and the supplier plan. After that "
            "review we will publish the final targets and begin the vendor qualification "
            "work. Thank you for watching."
        ),
    },
]

ON_SCREEN_TEXT = [
    "Quarterly results",
    "Northwind revenue grew 42 percent",
    "Supply-chain risks",
    "Component delay",
    "Recommendation",
    "Diversify suppliers",
    "Next steps",
    "Board review next week",
]

ENTITIES = ["Northwind", "Revenue", "Supply chain", "Board"]


def find_font() -> Path | None:
    """Return a usable TrueType font for drawtext, if one exists."""
    candidates = [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    ]
    return next((path for path in candidates if path.is_file()), None)


def _escape_filter_path(path: Path) -> str:
    return path.as_posix().replace(":", r"\:")


def _ffmpeg() -> str:
    executable = shutil.which("ffmpeg")
    if not executable:
        raise SystemExit("ffmpeg is required to generate the synthetic talk.")
    return executable


def _has_flite(ffmpeg: str) -> bool:
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-filters"],
        capture_output=True,
        text=True,
        check=False,
    )
    return "flite" in result.stdout


def _render_slide(
    ffmpeg: str,
    work_dir: Path,
    index: int,
    slide: dict[str, str],
    *,
    font: Path | None,
    flite: bool,
) -> Path:
    title_file = work_dir / f"title{index}.txt"
    body_file = work_dir / f"body{index}.txt"
    narration_file = work_dir / f"narration{index}.txt"
    title_file.write_text(slide["title"], encoding="utf-8")
    body_file.write_text(slide["body"], encoding="utf-8")
    narration_file.write_text(slide["narration"], encoding="utf-8")

    output = work_dir / f"slide{index}.mp4"
    command = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x0b1020:s=1280x720:d={SLIDE_SECONDS}:r=30",
    ]
    if flite:
        command += ["-f", "lavfi", "-i", f"flite=textfile={narration_file.name}"]
    else:
        command += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]

    filters: list[str] = []
    if font is not None:
        font_option = f"fontfile='{_escape_filter_path(font)}'"
        filters.append(
            f"drawtext={font_option}:textfile={title_file.name}:fontcolor=white:"
            "fontsize=56:x=(w-text_w)/2:y=(h-text_h)/2-80"
        )
        filters.append(
            f"drawtext={font_option}:textfile={body_file.name}:fontcolor=0x9fb4ff:"
            "fontsize=30:x=(w-text_w)/2:y=(h-text_h)/2+20"
        )
    command += [
        "-vf",
        ",".join(filters) if filters else "null",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-af",
        "apad",
        "-t",
        str(SLIDE_SECONDS),
        "-movflags",
        "+faststart",
        str(output),
    ]
    result = subprocess.run(command, cwd=work_dir, capture_output=True, text=True, check=False)
    if result.returncode != 0 and flite:
        # Some ffmpeg builds list flite but cannot initialise a voice.
        return _render_slide(ffmpeg, work_dir, index, slide, font=font, flite=False)
    if result.returncode != 0:
        raise SystemExit(f"ffmpeg failed for slide {index}:\n{result.stderr[-2000:]}")
    return output


def ground_truth() -> dict[str, object]:
    """Return deterministic ground truth for the generated talk."""
    return {
        "name": "synthetic-talk",
        "chapters": [
            {
                "title": slide["title"],
                "t_start": index * SLIDE_SECONDS,
                "t_end": (index + 1) * SLIDE_SECONDS,
            }
            for index, slide in enumerate(SLIDES)
        ],
        "on_screen_text": ON_SCREEN_TEXT,
        "entities": ENTITIES,
        "notes": "Generated by eval/generate_synthetic.py; fake providers cannot read slides.",
    }


def generate(output: Path | None = None, *, force: bool = False) -> Path:
    """Render the synthetic talk and write its ground-truth JSON."""
    destination = output or (VIDEO_DIR / "synthetic-talk.mp4")
    destination.parent.mkdir(parents=True, exist_ok=True)
    GROUND_TRUTH_DIR.mkdir(parents=True, exist_ok=True)
    if destination.is_file() and not force:
        print(f"Synthetic talk already exists: {destination}")
        return destination

    ffmpeg = _ffmpeg()
    font = find_font()
    flite = _has_flite(ffmpeg)
    print(
        f"Rendering {len(SLIDES)} slides ({len(SLIDES) * SLIDE_SECONDS}s) "
        f"with {'flite narration' if flite else 'silent audio'}"
        f"{'' if font else ' and no font'}"
    )
    with tempfile.TemporaryDirectory(prefix="vtr-eval-") as temp:
        work_dir = Path(temp)
        clips = [
            _render_slide(ffmpeg, work_dir, index, slide, font=font, flite=flite)
            for index, slide in enumerate(SLIDES)
        ]
        concat_file = work_dir / "concat.txt"
        concat_file.write_text("".join(f"file '{clip.name}'\n" for clip in clips), encoding="utf-8")
        command = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            concat_file.name,
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(destination),
        ]
        result = subprocess.run(command, cwd=work_dir, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise SystemExit(f"ffmpeg concat failed:\n{result.stderr[-2000:]}")

    truth_path = GROUND_TRUTH_DIR / "synthetic-talk.json"
    truth_path.write_text(json.dumps(ground_truth(), indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {destination} ({destination.stat().st_size / 1024:.0f} KiB)")
    print(f"Wrote {truth_path}")
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    generate(args.output, force=args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
