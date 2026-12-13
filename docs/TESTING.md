# Testing

This page records how the suite is run, what it covers, and the defects the
process found. Commands were run on Windows 10 with Python 3.11.9 unless stated
otherwise.

## Layout

| Path | Purpose |
| --- | --- |
| `tests/unit/` | Pure and near-pure tests: models, ingest, audio planning, Moments, transcription merging, synthesis, QA, store, export, providers, doctor, yt-dlp helpers. |
| `tests/integration/` | API and full-pipeline tests with fake providers and a temporary data directory. |
| `tests/golden/` | Golden Markdown and JSON report output. |
| `tests/unit/test_properties.py` | Seeded deterministic property checks for time alignment and chunk merging. |
| `tests/unit/test_hypothesis_properties.py` | Hypothesis search for evidence invariants (citations, chapter bounds, Moment bounds). |
| `web/e2e/smoke.spec.ts` | Playwright browser flow. |
| `web/e2e/quality.spec.ts` | Network isolation, axe WCAG AA, responsive/themed screenshots, edge states, keyboard flow, and 2,000-Moment performance. |
| `scripts/soak.py` | Two-hour synthetic memory soak (opt-in). |
| `eval/` | Quality metrics; see `docs/QUALITY.md`. |

## Standard run

```bash
uv run pytest -q
```

Latest current-working-tree result (Phase 4L, existing PDF-enabled environment,
direct project interpreter):

```text
350 passed, 0 failed, 0 skipped in 29.36s

This result was produced on 2026-12-12 by
`.venv\Scripts\python.exe -m pytest -q`. Earlier 346/349 counts are
historical and do not describe this current working tree. Browser acceptance
remains unverified: the Phase 4C–4K attempts did not complete successfully,
and Phase 4L did not run browser tests. Workspace navigation and deferred
MindMap behavior have implementation and Playwright assertions, but no
successful current-tree browser run.
```

A bare `uv sync --all-groups` skips the optional PDF test (`345 passed, 1 skipped`);
CI installs the `pdf` extra so the test always runs there.

Lint, format, and types:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

Phase 4L mypy passed for 53 source files using
`.venv\Scripts\python.exe -m mypy src/video_t_research`; the `mypy.exe`
launcher failed to canonicalize its script path. Phase 4L whole-repository
Ruff checks were obstructed by the temporary `artifacts/phase4i/tcp_owner.py`
diagnostic file; they are not a fresh clean Ruff result. CI and release
workflows have not been verified end-to-end on GitHub.

## Random-order runs

`pytest-randomly` is a development dependency and runs automatically. Five
consecutive runs on 2026-11-19 with explicit seeds:

| Run | Seed | Result |
| ---: | ---: | --- |
| 1 | 111 | 345 passed, 1 skipped |
| 2 | 222 | 345 passed, 1 skipped |
| 3 | 333 | 345 passed, 1 skipped |
| 4 | 444 | 345 passed, 1 skipped |
| 5 | 555 | 345 passed, 1 skipped |

Five earlier unseeded runs were also green. Earlier work with seeds
`3972882343` and `2956595819` failed six URL tests; the cause was order-dependent
and is fixed (see below).

To reproduce a run:

```bash
uv run pytest -p randomly --randomly-seed=3972882343
```

## Defects found by this work

### 1. yt-dlp import depended on `subprocess.Popen` (fixed)

`ytdlp_version()` imported `yt_dlp.version`, which imports `yt_dlp.utils` and
executes `class Popen(subprocess.Popen)` at module load. Tests that replace
`subprocess.Popen` with a function made that import raise
`TypeError: function() argument 'code' must be code, not str`. The failure
appeared only when a URL test ran after a Popen-patching test.

Fix: read the version with `importlib.metadata.version("yt-dlp")`, which never
imports yt-dlp code. Regression test:
`tests/unit/test_ytdlp_helpers.py::test_version_lookup_does_not_import_yt_dlp`.

### 2. Moment timestamps rounded past the video end (fixed)

Hypothesis found `build_moments(..., duration=1.59375)` producing `t_end=1.594`.
Rounding to three decimals pushed a Moment 0.00025 s beyond the source.

Fix: clamp after rounding in `pipeline/moments.py`. Regression tests:
`tests/unit/test_moments.py::test_rounding_never_pushes_a_moment_past_the_video_end`
and the Hypothesis invariant
`test_moments_never_exceed_the_source_duration`.

### 3. Paraphrased quotes could ship as evidence (fixed)

`validate_report` checked only that a quote's Moment existed. A paraphrase with
a valid ID passed. It now requires the quote to appear word-for-word in the
Moment transcript. Regression tests live in
`tests/unit/test_synthesis_validation.py` and the Hypothesis property
`test_validated_quotes_are_always_verbatim`.

## Coverage

Targeted gate used by CI:

```bash
uv run pytest \
  --cov=video_t_research.pipeline \
  --cov=video_t_research.providers \
  --cov=video_t_research.store \
  --cov=video_t_research.export \
  --cov=video_t_research.synthesis \
  --cov=video_t_research.qa \
  --cov-report=term --cov-fail-under=80
```

Latest result: **84%** across those packages. Lowest modules are
`pipeline/moments.py` (72%), `synthesis.py` (73%), `pipeline/probe.py` (73%),
and `pipeline/scenes.py` (64%); the rest are above 80%.

## Failure injection

`tests/unit/test_failure_injection.py` covers:

- provider timeout becomes a readable `ProviderUnavailable`;
- malformed provider JSON becomes a domain error, not a crash;
- STT timeout fails the job with the provider message;
- disk-full during a stage fails the job and keeps the source;
- unreachable Ollama degrades to vision-skip plus an extractive report;
- a killed stage keeps completed artifacts and resumes without repeating them.

## Edge inputs

- **10 GB sparse streaming upload**:
  `tests/unit/test_upload.py::test_ten_gigabyte_sparse_upload_finalizes_without_reading_the_file`
  creates a 10 GB logical file, verifies the upload session reports the full
  size, and verifies finalization delegates to the streaming hasher instead of
  reading the file into memory.
- **Resume after kill**: see failure-injection test above.
- **Silent video**: `test_silent_video_gets_visual_only_moments`.
- **Zero/negative durations**: `test_zero_duration_has_no_moments` and the
  audio planning properties.
- **Long titles / RTL / empty states**: covered in the browser by
  `web/e2e/quality.spec.ts`; see [UX.md](UX.md).

## Soak

The full two-hour soak is opt-in:

```bash
uv run python scripts/soak.py
```

A 60-second confidence run on 2026-11-14:

```text
soak: 3033 iterations over 60.0s, retained growth 0.01 MB (limit 24.00 MB) -> PASS
```

The full two-hour real-model soak and the three-hour media soak have not run.
The browser side has a separate 2,000-Moment, three-hour UI test in
`web/e2e/quality.spec.ts`; see [UX.md](UX.md).

## Mutation testing

`mutmut` is configured in `pyproject.toml` for
`pipeline/moments.py` and `synthesis.py`, with the Moment, citation, and
Hypothesis tests selected.

```bash
uv run mutmut run --max-children 2
uv run mutmut results --all true
```

**Local status: run in Docker.** mutmut 3.8.1 still refuses to run on native
Windows, so the run used `python:3.11-slim` under Docker with the full package
copied (mutating only `moments.py` and `synthesis.py`).

| Status | Mutants |
| --- | ---: |
| Killed | 352 |
| Survived | 186 |
| No covering test in the selected suite | 1,575 |
| Total generated | 2,113 |

Of the 538 mutants the selected tests actually exercise, 65.4% were killed
(0.99 mutations/second). The 1,575 "no tests" mutants are concentrated in
`synthesis.py` helpers such as `_assemble`, `_chapter_content`, and
`_extractive_chapter`; the selected Moment, validator, and Hypothesis tests do
not reach them. Expanding the selection is tracked in [ROADMAP.md](ROADMAP.md).
The CI job still has not run on GitHub.

## CI matrix

`.github/workflows/ci.yml` runs the Python suite on Ubuntu, macOS, and Windows
for Python 3.11 and 3.12, plus lint/type/coverage on one Linux job, a web build,
the synthetic quality gate, and the mutation job. It has not run on GitHub from
this machine; CI status is therefore unverified. See
`docs/RELEASE_READINESS.md`.
