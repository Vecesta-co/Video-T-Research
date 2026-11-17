# Privacy

Video-T-Research is a local application. It has no hosted service, no account
system, and no telemetry. This page states exactly what stays on your machine and
what can leave it if you opt into a cloud provider.

## The short version

- Media, audio, frames, transcripts, indexes, chats, reports, and exports are
  written under your configured data directory.
- The default configuration is offline: non-loopback HTTP is blocked before a
  request is sent.
- Cloud models are opt-in per slot. When enabled, they receive only the content
  needed for that slot.
- There is no analytics, crash reporting, update check, or usage ping.
- API keys are stored in the OS keyring when available and are never written to
  job artifacts or logs.

## What is stored locally

```text
<data_dir>/
  catalog.db                 job state, events, FTS5 index, embeddings, chat
  uploads/                   staged uploads and the staged source copy
  models/faster-whisper/     speech model cache
  jobs/<job_id>/
    source.*                 source media
    metadata.json            ffprobe metadata
    audio/                   extracted 16 kHz mono audio chunks
    frames/                  sampled JPEG frames
    transcript.json          merged transcript with word timings
    script.json              validated VideoScript and Moments
    report.json              validated ResearchDoc
  runs/                      question-answer history and workspace memory
```

The web app, fonts, and assets are bundled in the Python package. Opening the UI
does not fetch anything from a CDN.

Exports (Markdown, HTML, JSON, Obsidian, SRT, VTT, optional PDF) are written only
where you ask them to be written. HTML exports embed thumbnails and reference a
relative video path; they make no network requests.

## What can leave the machine

Only two features can send data off the machine, and both are explicit:

1. **URL ingestion.** `vtr run https://…` asks yt-dlp to download a public URL.
   The URL and normal HTTP metadata go to that host, as with any downloader.
   Private, loopback, link-local, and special-use addresses are rejected unless
   you allow-list them. Browser cookies are **off by default**; if you enable the
   opt-in selector, yt-dlp reads the chosen browser profile locally and sends
   only the cookies that host would already receive. The app never logs, copies,
   or stores cookie contents. The setting is a browser selector such as `firefox`
   or `chrome:Default`, not a cookie file.
2. **Cloud model slots.** If you set a cloud provider and disable offline mode,
   that provider receives the content required for its slot:
   - speech: audio chunks,
   - vision: sampled frames plus the Moment transcript excerpt,
   - reasoning: chapter/report prompts containing transcript and vision text,
   - embedding: Moment text.

   Requests go only to the base URL of the provider you selected. No other
   provider or analytics endpoint is contacted.

The local default (`faster-whisper` + Ollama on `127.0.0.1`) keeps everything on
the machine. `VTR_OFFLINE=true` is the default and makes any non-loopback request
fail with an explicit error instead of silently succeeding.

## Offline mode

`VTR_OFFLINE=true` installs a transport guard on every provider HTTP client and
on URL ingestion. It blocks non-loopback destinations even when a provider is
misconfigured. Loopback (`127.0.0.1`, `localhost`, `::1`) remains available for
Ollama and local OpenAI-compatible servers.

`vtr doctor` uses the same guard, so diagnostics do not leak a request when you
are offline. `VTR_FAKE_PROVIDERS=1` replaces every slot with deterministic fakes
and never touches the network.

## API keys

- Lookup order: environment variable, OS keyring, owner-only fallback file
  (`keys.json`). POSIX gets mode `0600`; Windows gets an explicit owner-only ACL
  through `icacls` rather than inherited profile permissions.
- Keys are registered for redaction and replaced with `[redacted]` before a log
  record is formatted. Provider error bodies are redacted before they reach the
  UI or CLI.
- Keys are not written to `catalog.db`, job artifacts, reports, or exports.
- yt-dlp runs with API-key and `VTR_*` environment variables removed.
- Deleting a key in Settings removes it from the keyring/fallback file.

## Logs

Logs go to stderr/stdout of the local process. They contain job IDs, stage names,
model names, timings, and error messages, never prompts, transcripts, frames, or
keys. If you run under Docker, logs stay in the container runtime you configured.

## Local API

The FastAPI server binds to `127.0.0.1` by default. It has no authentication
because it is a loopback-only API, so it also:

- allows CORS only from loopback origins,
- rejects requests whose `Origin` is not a loopback origin,
- disables the interactive Swagger/ReDoc pages and the OpenAPI endpoint,
- serves the UI with a strict Content-Security-Policy.

Binding the server to a non-loopback address exposes an unauthenticated API.
Only do that behind your own authenticated reverse proxy, and understand that the
privacy guarantees above still apply to the pipeline, not to your proxy.

## Deleting data

- Delete a job in the Library to remove its row and artifacts.
- Delete the data directory to remove everything, including the catalog, cached
  audio/frames, model cache, and chat history.
- Ollama models are managed with `ollama rm`; they live outside this app's data
  directory.
- Exports are ordinary files; delete them wherever you wrote them.

## Network summary

| Feature | Default | Destination |
| --- | --- | --- |
| Pipeline models | local | Ollama on loopback |
| Speech model download | first use | Hugging Face (faster-whisper cache) |
| URL ingest | opt-in per run | the URL's host (via yt-dlp) |
| Cloud providers | off | selected provider base URL |
| Telemetry / updates | never | none |
| Web UI assets | bundled | none |

The speech model download is the one implicit first-use fetch in the default
stack. Pre-seed `data/models/faster-whisper/` or use an already cached model to
avoid it; after that the pipeline is fully offline.
