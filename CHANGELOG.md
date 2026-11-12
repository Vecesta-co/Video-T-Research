# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Planned

- Cloud speech providers and speaker diarization.
- Cross-video collections and broader export formats.
- Optional visual embedding search.

## [0.1.0] - 2026-11-12

### Added

- Local upload and public-URL ingest with streaming staging, resumable uploads,
  yt-dlp argument-list downloads, ffprobe metadata, 16 kHz mono audio chunks,
  scene detection, dHash frame deduplication, and profile-aware frame budgets.
- faster-whisper transcription with word timestamps, overlap merging, language
  detection, VAD, and a hallucination guard.
- Sentence-safe 20–60 second Moments with transcript, frames, and validated
  vision JSON (description, on-screen text, content type, entities, numbers).
- Provider protocols for speech, vision, reasoning, and embeddings, with Ollama,
  OpenAI-compatible (OpenAI, NVIDIA, DeepSeek, LM Studio, llama.cpp, vLLM,
  custom), native Gemini, faster-whisper, and deterministic fake adapters.
- Hierarchical map-reduce synthesis with embedding-based chapters, validated
  quotes and claims, charts, glossary, timeline, FAQ, and a Markmap mind map.
- SQLite catalog with FTS5, optional sqlite-vec acceleration with NumPy fallback,
  entities, co-occurrence edges, workspace chat memory, SSE events, and a
  content-hash stage cache.
- Hybrid QA with reciprocal-rank fusion, streamed answers, `[mm:ss]` citations,
  source frames, and citation validation against real Moments.
- FastAPI server with resumable uploads, job control, SSE progress, range video,
  frame serving, search, ask/chat, settings, provider tests, hardware, and
  workspace history. Binds to loopback and enforces a strict CSP and CORS policy.
- React workspace with Home, Processing, Workspace, Library, and Settings screens;
  dark/light themes, keyboard navigation, bundled fonts, Recharts, and Markmap.
- CLI commands for `doctor`, `models pull`, `ingest`, `run`, `ask`, `list`, `show`,
  `cancel`, and `serve`.
- Hardware profiles, `doctor` diagnostics with exact Ollama pull commands, OS
  keyring storage with an owner-only fallback, offline guard, URL SSRF checks,
  and secret redaction.
- Deterministic 42-second sample fixture, Playwright full-flow smoke tests for
  desktop and mobile Chromium, and a `make build` target that bundles the SPA into
  the Python wheel/sdist.
- Provider documentation, current architecture and plan documents, and refreshed
  README, environment example, and maintainer notes.

### Notes

- Ollama and ffmpeg are optional at install time and detected by `doctor`.
- The default data directory is `./data`; media never leaves the machine unless a
  cloud provider is explicitly configured with offline mode disabled.
