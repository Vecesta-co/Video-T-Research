# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Two-hour synthetic soak test with deterministic fake providers.

The harness runs the expensive pure-Python parts of the pipeline in a loop:
chunk merging, fake speech/vision/embedding calls, and report synthesis. It
records traced Python memory after a warm-up and fails when the retained heap
grows beyond a small allowance, which catches caches or lists that never shrink.

Usage::

    uv run python scripts/soak.py                 # the full 2-hour run
    uv run python scripts/soak.py --seconds 60    # quick confidence run
    uv run python scripts/soak.py --json          # machine-readable result
"""

from __future__ import annotations

import argparse
import gc
import json
import sys
import time
import tracemalloc
from dataclasses import asdict, dataclass
from pathlib import Path

from video_t_research.models import (
    Moment,
    MomentVision,
    Transcription,
    TranscriptSegment,
    VideoScript,
    WordTiming,
)
from video_t_research.pipeline.audio import AudioChunk
from video_t_research.pipeline.transcribe import ChunkResult, merge_chunk_transcriptions
from video_t_research.providers.base import ImageInput
from video_t_research.providers.fake import (
    FakeEmbeddingProvider,
    FakeLLMProvider,
    FakeSTTProvider,
    FakeVisionProvider,
)
from video_t_research.synthesis import synthesize_report


@dataclass(frozen=True)
class SoakResult:
    """Outcome of one soak run."""

    seconds: float
    iterations: int
    baseline_bytes: int
    final_bytes: int
    peak_bytes: int
    growth_mb: float
    max_growth_mb: float
    passed: bool


def _transcription() -> Transcription:
    segments = [
        TranscriptSegment(
            start=index * 10.0,
            end=index * 10.0 + 9.5,
            text=f"Revenue grew 42 percent in segment {index} of the Northwind project.",
            words=[
                WordTiming(text="Revenue", start=index * 10.0, end=index * 10.0 + 0.4),
                WordTiming(text="grew", start=index * 10.0 + 0.5, end=index * 10.0 + 0.9),
            ],
            no_speech_prob=0.01,
        )
        for index in range(12)
    ]
    return Transcription(segments=segments, language="en", language_probability=0.99)


def _script(transcription: Transcription) -> VideoScript:
    moments = [
        Moment(
            moment_id=f"m_{index + 1:06d}",
            t_start=index * 10.0,
            t_end=index * 10.0 + 10.0,
            transcript=transcription.segments[index % len(transcription.segments)].text,
            frames=[],
            vision=MomentVision(
                description="A results slide with a revenue chart.",
                on_screen_text="QUARTERLY RESULTS 42% GROWTH",
                content_type="chart",
                entities=["Northwind", "Revenue"],
                numbers=["42%"],
            ),
        )
        for index in range(12)
    ]
    return VideoScript(
        source_name="soak.mp4",
        duration=120.0,
        language="en",
        moments=moments,
    )


def _cycle() -> None:
    """One full synthetic pass. Providers are recreated so no test double grows."""
    stt = FakeSTTProvider()
    vision = FakeVisionProvider()
    llm = FakeLLMProvider()
    embeddings = FakeEmbeddingProvider()

    first = stt.transcribe(Path("chunk_1.wav"))
    second = stt.transcribe(Path("chunk_2.wav"))
    merged = merge_chunk_transcriptions(
        [
            ChunkResult(
                chunk=AudioChunk(index=0, start=0.0, end=30.0, path="chunk_1.wav"),
                transcription=first,
            ),
            ChunkResult(
                chunk=AudioChunk(index=1, start=28.0, end=60.0, path="chunk_2.wav"),
                transcription=second,
            ),
        ]
    )
    vision.describe([ImageInput(data=b"soak-frame", name="frame.jpg")], "Describe the frame")
    embeddings.embed(["Revenue grew 42 percent on the Northwind project."])
    llm.complete(
        [{"role": "user", "content": "Summarise the evidence."}],
        json_schema={"type": "object", "properties": {"summary": {"type": "string"}}},
    )
    synthesize_report(_script(merged), llm=llm, embeddings=embeddings)


def run_soak(
    seconds: float = 7200.0,
    *,
    max_growth_mb: float = 24.0,
    warmup_iterations: int = 25,
    progress_every: int = 500,
) -> SoakResult:
    """Run the synthetic workload and assert that retained memory stays flat."""
    if seconds <= 0:
        raise ValueError("seconds must be positive")
    tracemalloc.start()
    try:
        for _ in range(max(1, warmup_iterations)):
            _cycle()
        gc.collect()
        baseline = tracemalloc.get_traced_memory()[0]
        started = time.monotonic()
        iterations = 0
        while time.monotonic() - started < seconds:
            _cycle()
            iterations += 1
            if progress_every and iterations % progress_every == 0:
                elapsed = time.monotonic() - started
                print(
                    f"soak: {iterations} iterations in {elapsed:.0f}s "
                    f"({iterations / max(elapsed, 1e-9):.1f}/s)",
                    flush=True,
                )
        gc.collect()
        final, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    growth_mb = (final - baseline) / (1024 * 1024)
    return SoakResult(
        seconds=round(time.monotonic() - started, 3),
        iterations=iterations,
        baseline_bytes=baseline,
        final_bytes=final,
        peak_bytes=peak,
        growth_mb=round(growth_mb, 3),
        max_growth_mb=max_growth_mb,
        passed=growth_mb <= max_growth_mb,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=7200.0, help="soak duration")
    parser.add_argument(
        "--max-growth-mb", type=float, default=24.0, help="allowed retained-heap growth"
    )
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)

    result = run_soak(args.seconds, max_growth_mb=args.max_growth_mb)
    if args.json:
        print(json.dumps(asdict(result), indent=2))
    else:
        print(
            f"soak: {result.iterations} iterations over {result.seconds:.1f}s, "
            f"retained growth {result.growth_mb:.2f} MB "
            f"(limit {result.max_growth_mb:.2f} MB) -> "
            f"{'PASS' if result.passed else 'FAIL'}"
        )
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
