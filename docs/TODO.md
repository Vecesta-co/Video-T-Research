# TODO and release checklist

This file tracks the hostile audit of v0.1.0, the fixes that shipped with it, and
the work that remains. Severity is about impact in the documented threat model:
a local user running untrusted media, URLs, or model output, with the API bound
to loopback.

## Audit scope

Seven categories were reviewed against the source at the v0.1.0 release:

1. Filesystem and path traversal (uploads, exports, frames, artifacts, UI files).
2. Network and SSRF (offline guard, URL ingest, redirects, DNS, provider base URLs).
3. Injection (prompt injection, HTML/script injection, SQL, header injection).
4. Secrets and logging (key storage, redaction, subprocess environments).
5. Subprocess and command execution (yt-dlp, ffmpeg/ffprobe, shell usage).
6. Denial of service and resource exhaustion (uploads, downloads, frames, memory).
7. Supply chain and deployment (CI actions, Docker, dependency licences, release).

## Fixed in this release

| Severity | Finding | Fix | Regression test |
| --- | --- | --- | --- |
| Critical | `is_public_ip` accepted shared address space (`100.64.0.0/10`), benchmarking (`198.18.0.0/15`), and other special-use ranges, so URL ingest could reach internal services through a public-looking hostname. `netguard.py:41` | Require `ipaddress.is_global` in addition to the private/loopback/link-local checks. `netguard.py:41` | `test_special_use_addresses_are_not_public`, `test_url_ingest_rejects_shared_address_space` |
| High | Any web page could drive the loopback API with cross-origin `fetch`/forms; CORS only controlled response headers, not request execution. `server/app.py` | Reject requests whose `Origin` is not a loopback origin before routing. `server/app.py:54`, `server/app.py:120` | `test_cross_origin_requests_are_rejected`, `test_origin_allow_list` |
| High | FastAPI served Swagger UI from a CDN at `/api/docs`, which contradicts the offline/self-contained promise and adds a third-party script surface. `server/app.py:91` | Disable `docs_url`, `redoc_url`, and `openapi_url`. `server/app.py:91` | `test_interactive_docs_are_disabled` |
| High | Transcript text was inserted into the vision prompt without delimiter escaping, so a transcript containing `</transcript>` could close the untrusted block and impersonate instructions. `pipeline/vision.py:132`, `utils/text.py:84` | Escape `<`/`>` and sanitise the label inside `untrusted_block`; use it for the vision transcript. `utils/text.py:84`, `pipeline/vision.py:132` | `test_untrusted_block_cannot_be_closed_by_payload` |
| High | yt-dlp inherited the full environment, including cloud API keys and `VTR_*` secrets. `pipeline/url.py:51` | Build a scrubbed subprocess environment that drops `*_API_KEY`, `*_TOKEN`, `*_SECRET`, `*_PASSWORD`, and `VTR_*`. `pipeline/url.py:54`, `pipeline/url.py:210` | `test_ytdlp_subprocess_does_not_receive_secrets` |
| High | Exports resolved absolute frame paths even when no job root was supplied, allowing any readable image on disk to be copied into an export. `export.py:139` | Reject absolute evidence paths when `job_dir is None`. `export.py:148` | `test_absolute_frame_paths_are_rejected_without_a_job_root` |
| Medium | Uploads had no upper bound, so a local client could fill the disk with one resumable session. `pipeline/upload.py` | Enforce a 32 GiB per-upload cap at create and append time. `pipeline/upload.py:33`, `:84`, `:139` | `test_upload_size_is_capped` |
| Low | `katex@0.16.47`, pulled transitively through `markmap-lib`, carried CVE-2026-103923 (prototype-pollution XSS). | Pin `katex@^0.19.1` with an npm `overrides` entry; rebuild and re-scan. `web/package.json:26` | `npm run build`, Trivy npm scan, Playwright smoke |
| Low | A stale `src/video_t_research/webdist` copy shadowed a fresh `web/dist` build in a source checkout, so the browser could run old code during audits. `server/app.py:148` | Prefer the checkout build, then the packaged copy; extracted and tested `pick_ui_directory`. `server/app.py:148` | `test_fresh_checkout_ui_beats_stale_package_copy` |
| Medium | DNS rebinding window in URL ingest: the host was resolved for the SSRF check and again for the connection, so a hostile resolver could answer differently the second time. `netguard.py:152` | `PinnedHostTransport` rewrites direct downloads to the approved address, keeps the original `Host` header, sets TLS `sni_hostname`, and retries the next checked IP on a transport error. `netguard.py:152`, `pipeline/url.py:115` | `test_pinned_transport_connects_to_the_checked_address`, `test_pinned_transport_falls_back_to_the_next_checked_address`, `test_pinned_transport_leaves_loopback_and_allow_listed_hosts_alone` |
| Medium | Direct media URLs had no size cap, so a public URL could stream until the disk filled. `pipeline/url.py:140` | Added `AppSettings.max_download_bytes` (default 8 GiB, `VTR_MAX_DOWNLOAD_BYTES`), enforced on the declared `Content-Length` and on streamed bytes, and passed to yt-dlp as `--max-filesize`. `settings.py:116`, `pipeline/url.py:140`, `pipeline/url.py:212` | `test_direct_download_rejects_declared_size_over_cap`, `test_direct_download_stops_a_stream_that_exceeds_the_cap`, `test_direct_download_cap_is_configurable_from_the_environment`, `test_ytdlp_command_enforces_the_download_cap` |
| Medium | Abandoned resumable uploads were never garbage-collected. `pipeline/upload.py:241` | Startup sweep plus `vtr uploads prune --older-than-hours N [--json]`; only safe session-named folders are touched. `server/app.py:78`, `pipeline/upload.py:241`, `cli/main.py:184` | `test_prune_uploads_removes_only_stale_sessions`, `test_prune_uploads_ignores_unknown_entries_and_missing_root`, `test_uploads_prune_removes_stale_sessions`, `test_startup_prunes_abandoned_upload_sessions` |
| Medium | The fallback key file was `0600` on POSIX but inherited the profile-directory ACL on Windows. `utils/paths.py:174` | `restrict_file_permissions` applies `icacls /inheritance:r /grant:r <user>:F` on Windows and is called for the key file and the config file. `utils/paths.py:174`, `keys.py:135`, `settings.py:254` | `test_windows_fallback_file_gets_an_explicit_acl`, `test_posix_permissions_skip_the_windows_acl` |
| Medium | GitHub Actions were pinned to major tags, not commit SHAs. `.github/workflows/ci.yml`, `.github/workflows/release.yml` | Every `uses:` now names a 40-character commit with a `# vX.Y.Z` comment, including `pypa/gh-action-pypi-publish` on a branch SHA. | `test_every_action_is_pinned_to_a_full_commit_sha`, `test_release_tests_before_it_builds`, `test_release_publishes_an_attested_container` |

All fixes were made with a failing test first where practical. The full gate
(`pytest` with coverage, `ruff`, `ruff format --check`, `mypy`) passes locally on
Windows; cross-platform CI is the remaining confirmation.

## Remaining findings

### Medium

- **`scripts/licenses.py` output is platform-dependent.** The committed
  `docs/THIRD_PARTY.md` is a snapshot from one environment; optional extras and
  platform markers can differ. CI uploads the authoritative report per run.

### Low

- **Direct downloads and yt-dlp follow redirects differently.** Direct downloads
  re-validate each redirect target through `PinnedHostTransport`; yt-dlp handles
  its own redirects inside the child process and is covered by the offline guard
  only. Both paths remain subject to the download cap.
- **Download and upload caps are byte counts, not per-host quotas.** One run can
  still pull 8 GiB (`VTR_MAX_DOWNLOAD_BYTES`) or stage 32 GiB. Lower the cap on
  metered or small disks.
- **Loopback origins on any port are trusted.** A malicious local page served
  from `http://127.0.0.1:9999` can call the API. This requires local code
  execution, which is already outside the threat model, but a per-install token
  would close it.
- **Origin checks do not cover non-browser clients.** `curl` without an `Origin`
  header is allowed by design; the API remains loopback-only and unauthenticated.
- **HTML exports permit inline CSS/JS by design.** Report text is escaped and
  embedded JSON escapes `<`, `>`, and `&`, but the file is a local artifact with
  no CSP. Opening untrusted exported HTML is equivalent to opening any local HTML
  file.
- **`redact_text` is best-effort.** Registered keys and common token shapes are
  removed; a provider that echoes a novel secret format could still leak it into
  a log line. Keep provider error bodies out of logs where possible.
- **`VTR_HOST=0.0.0.0` in Docker exposes an unauthenticated API.** The compose
  file publishes it on `127.0.0.1` only. Documented in `docs/PRIVACY.md`; keep
  the mapping loopback unless a reverse proxy adds authentication.
- **No rate limiting on loopback API routes.** A local process can queue many
  jobs. Bounded stage workers limit CPU, but queue depth is unbounded.
- **Vision and reasoning prompts are size-bounded by characters, not tokens.**
  A pathological transcript can still consume context and waste a model call;
  the schema validation prevents corrupted output, not cost.

## Release checklist

- [x] All export formats implemented: Markdown + images, self-contained HTML,
      JSON, Obsidian vault, SRT, VTT, optional PDF.
- [x] CLI: `run <file|url|folder> --profile --out`, `serve`, `doctor`,
      `export <job> --format`, `ask <job> "question"`, `jobs list`,
      `uploads prune`.
- [x] Folder runs continue past failures and exit non-zero if any video fails.
- [x] Golden-file tests for Markdown and JSON; offline HTML link test.
- [x] Coverage gate of 80% on `pipeline`, `providers`, and `store`.
- [x] Property, fuzz, failure-injection, soak, and security tests.
- [x] CI matrix: Ubuntu/macOS/Windows × Python 3.11/3.12, lint, mypy, licence
      report.
- [x] `scripts/smoke_real.py` and the real-model checklist in the README.
- [x] README release rewrite, hardware table, provider summary, privacy promise,
      comparison, roadmap, credits, licence, author line.
- [x] `docs/MODELS.md`, `docs/PROVIDERS.md`, `docs/PRIVACY.md`,
      `docs/ARCHITECTURE.md`.
- [x] Dockerfile and compose with ffmpeg and GPU notes.
- [x] Version `0.1.0`, CHANGELOG, wheel/sdist workflow, optional trusted PyPI
      publishing, release notes draft.
- [x] Capture and commit hero/Playwright screenshots in `docs/screenshots/`.
- [x] Fresh clone following only the README quickstart reaches a finished
      report and all core exports from `sample.mp4`.
- [x] Validate `docker compose config`.
- [x] Check PyPI and npm name availability (`video-t-research` is free on both).
- [x] Tag `v0.1.0` locally.
- [ ] Confirm CI green on all six matrix jobs after the first push.
- [ ] Build and run the Docker image on a machine with a running Docker daemon
      (WSL 2 is missing here, so Docker Desktop reports it is unable to start).
- [ ] Run `scripts/smoke_real.py` on a machine with Ollama and the profile models.
- [ ] Push the repository and tag to GitHub, then publish the release.
- [ ] Announce with the honest limitations listed in the README comparison.
