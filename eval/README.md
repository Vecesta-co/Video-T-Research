# Evaluation

This folder measures research quality, not just whether the code runs.

## Quick start

```bash
uv run python eval/generate_synthetic.py
uv run python eval/run.py --case synthetic-talk --data-dir eval/.runs
```

The first command writes `eval/videos/synthetic-talk.mp4` (two minutes, four
slides, spoken narration when ffmpeg has `flite`). The second runs the pipeline
with deterministic fake providers and prints a metric table.

To use real providers:

```bash
uv run python eval/run.py --all --real --profile standard --judge
```

## Real videos

Add three files (they are git-ignored):

```text
eval/videos/slide-talk.mp4
eval/videos/coding-tutorial.mp4
eval/videos/conversation.mp4
```

Then fill in the matching `eval/ground_truth/*.json` files. Each file accepts:

```json
{
  "chapters": [{"title": "Opening", "t_start": 0, "t_end": 45}],
  "on_screen_text": ["Revenue grew 42 percent"],
  "entities": ["Northwind", "Revenue"]
}
```

Empty lists are allowed; the corresponding metric is reported as `-`.

## Metrics

| Metric | Meaning |
| --- | --- |
| Citation validity | Claims point to an existing Moment; quotes are verbatim in that Moment's transcript. |
| Chapter F1 | Predicted chapter boundaries within `--boundary-tolerance` seconds of ground truth. |
| On-screen capture | Share of expected on-screen strings found in vision output. |
| Entity precision | Share of report entities that match the expected list. |
| Hallucination flags | Names and numbers in report prose absent from transcript and vision text. |
| Coverage | Share of Moments referenced by claims, quotes, or entities. |
| Runtime / peak MB | Wall time and peak Python allocation for the run. |

The optional `--judge` pass asks the configured Reasoning slot for a 1-5 score.
It is a heuristic and is labelled that way in the output.

## CI

The `quality` job in `.github/workflows/ci.yml` generates the synthetic talk,
runs it with fake providers, and fails if citation validity is below 100%.
Fake providers cannot read slides or hear speech, so the other metrics are
plumbing checks there; use real videos and real models for quality work.
