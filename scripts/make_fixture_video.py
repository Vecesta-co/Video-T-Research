# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Generate a deterministic synthetic video for tests and manual demos.

The clip has three visually distinct scenes, a constant tone so the audio stage
has real speech-like media to extract, and a duration long enough to exercise
Moment construction and frame sampling. ffmpeg is discovered with the same
helper the pipeline uses, so the script also works when ffmpeg is not on PATH.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from video_t_research.utils.ffmpeg import discover_tools

SCENES = (
    "testsrc2=size=640x360:rate=30:duration=14",
    "smptebars=size=640x360:rate=30:duration=14",
    "rgbtestsrc=size=640x360:rate=30:duration=14",
)
AUDIO_SECONDS = 42


def build_command(ffmpeg: str, destination: Path) -> list[str]:
    """Return the ffmpeg argument list for the fixture."""
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
    for scene in SCENES:
        command.extend(["-f", "lavfi", "-i", scene])
    command.extend(
        [
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=220:sample_rate=44100:duration={AUDIO_SECONDS}",
            "-filter_complex",
            "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
            "-map",
            "[v]",
            "-map",
            "3:a",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
            "-shortest",
            str(destination),
        ]
    )
    return command


def main(argv: list[str] | None = None) -> int:
    """Generate the fixture video."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output",
        nargs="?",
        type=Path,
        default=Path("samples") / "sample.mp4",
        help="destination MP4 (default: samples/sample.mp4)",
    )
    args = parser.parse_args(argv)
    tools = discover_tools()
    if not tools.ffmpeg:
        print(
            "ffmpeg was not found. Install it first (see `Video-T-Research doctor`).",
            file=sys.stderr,
        )
        return 2
    destination = args.output.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(  # noqa: S603 - argument list, no shell
        build_command(tools.ffmpeg, destination),
        check=False,
    )
    if result.returncode != 0:
        print(f"ffmpeg failed with exit code {result.returncode}.", file=sys.stderr)
        return result.returncode
    print(f"Wrote {destination} ({destination.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
