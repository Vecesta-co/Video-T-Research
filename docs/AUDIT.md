# Security and privacy audit — v0.1.0

This is the adversarial audit of Video-T-Research 0.1.0. It records what was
tested, what was found, what was fixed, and what remains. It is deliberately
blunt: a clean tool report is not evidence that a claim is true.

- **Auditor:** internal, hostile pass against the local release.
- **Commit audited:** `760839d`, with the audit fixes through `4e09757`; the
  final `v0.1.0` tag points at the commit that contains this line.
- **Platform:** Windows 11, Python 3.13, Node 22, Chromium (Playwright).
- **Threat model:** a local user opens untrusted media, a public URL, or model
  output while the API is bound to loopback. The user's OS account is trusted.
  A hostile web page, a malicious media file, a compromised dependency, and a
  prompt-injection payload inside a transcript are all in scope.

## Verdict

No critical or high-severity issue remains open. Fourteen issues were fixed during
the release audit; all have regression tests. The remaining medium/low findings
are documented in [TODO.md](TODO.md), not hidden.

| Gate | Result | Evidence |
| --- | --- | --- |
| Python dependency CVEs | 0 known | `docs/audit/pip-audit.json` |
| npm dependency CVEs | 0 known | `docs/audit/trivy.json` |
| Repository secret scan (history) | 0 leaks | `docs/audit/gitleaks.json`, `.gitleaksignore` |
| Static security analysis | 0 high, 0 true-positive medium | `docs/audit/bandit.json`, `docs/audit/semgrep.json` |
| Misconfiguration scan | 0 findings | `docs/audit/trivy.json` |
| SBOM | Generated | `docs/audit/sbom.cdx.json` (CycloneDX) |
| Browser privacy | 0 external requests | `web/e2e/quality.spec.ts` |
| Offline enforcement | Blocks every non-loopback shape | `tests/unit/test_security.py:63` |
| Quote integrity | Verbatim-only, property-tested | `src/video_t_research/synthesis.py`, `tests/unit/test_hypothesis_properties.py:54` |

A re-scan on 2026-11-19 against the release-hardening tree repeated the Trivy
and gitleaks runs: `uv.lock`, `web/package-lock.json`, and `Dockerfile` each
reported 0 vulnerabilities, 0 secrets, and 0 misconfigurations, and gitleaks
found 0 leaks across 24 commits. Bandit still reports 0 high, 4 medium false
positives, and 14 low findings.

## Method and exact commands

```powershell
# Dependency CVEs (isolated audit venv, exported runtime requirements)
pip-audit -r "$env:TEMP\opencode\vtr-requirements.txt" --format json --output docs\audit\pip-audit.json

# Python + npm CVEs, secrets, Dockerfile misconfiguration
trivy fs --scanners vuln,secret,misconfig `
  --skip-dirs .venv --skip-dirs node_modules --skip-dirs .git --skip-dirs web/dist `
  --format json --output docs\audit\trivy.json .

# Static analysis
bandit -r src -f json -o docs\audit\bandit.json
semgrep --config p/python --config p/secrets --json --output docs\audit\semgrep.json src

# Git history secret scan
gitleaks detect --source . --report-format json --report-path docs\audit\gitleaks.json --redact

# SBOM
cyclonedx-py requirements "$env:TEMP\opencode\vtr-requirements.txt" `
  --output-format JSON --output-file docs\audit\sbom.cdx.json
```

Trivy must exclude `.venv`, `node_modules`, `.git`, and build output. A scan
that includes vendored packages reports their embedded test tokens and
extractor constants as "secrets"; that is noise, not a finding in this code.
The first scan did exactly that. The recorded result is the scoped scan.

## Fixed during this audit

| Severity | Finding | Fix | Regression test |
| --- | --- | --- | --- |
| Critical | `is_public_ip` accepted shared address space (`100.64.0.0/10`), benchmarking (`198.18.0.0/15`), and other special-use ranges. URL ingest could reach internal services through a public-looking hostname. `netguard.py:41` | Require `ipaddress.is_global` in addition to the private/loopback/link-local checks. `netguard.py:49` | `test_special_use_addresses_are_not_public`, `test_url_ingest_rejects_shared_address_space` |
| High | Any web page could drive the loopback API with cross-origin requests; CORS only controlled response headers, not request execution. `server/app.py` | Reject a request whose `Origin` is not loopback before routing. `server/app.py:54`, `server/app.py:120` | `test_cross_origin_requests_are_rejected`, `test_origin_allow_list` |
| High | FastAPI served Swagger UI from a CDN at `/api/docs`, contradicting the offline promise and adding a third-party script surface. `server/app.py:91` | Disable `docs_url`, `redoc_url`, and `openapi_url`. `server/app.py:91` | `test_interactive_docs_are_disabled` |
| High | Transcript text entered the vision prompt without delimiter escaping; a transcript containing `</transcript>` could close the untrusted block and impersonate instructions. `pipeline/vision.py:132` | Escape `<`/`>` and sanitise the label in `untrusted_block`; use it for the vision transcript. `utils/text.py:84` | `test_untrusted_block_cannot_be_closed_by_payload` |
| High | yt-dlp inherited the full environment, including cloud API keys and `VTR_*` secrets. `pipeline/url.py:51` | Scrub `*_API_KEY`, `*_TOKEN`, `*_SECRET`, `*_PASSWORD`, and `VTR_*` from the child environment. `pipeline/url.py:59`, `:62`, `:230` | `test_ytdlp_subprocess_does_not_receive_secrets` |
| High | Exports resolved absolute frame paths even without a job root, allowing any readable image on disk to be copied into an export. `export.py:139` | Reject absolute evidence paths when `job_dir is None`; containment-check every resolved path. `export.py:139-163` | `test_absolute_frame_paths_are_rejected_without_a_job_root` |
| Medium | Uploads had no upper bound; one resumable session could fill the disk. `pipeline/upload.py` | 32 GiB cap at create and append time. `pipeline/upload.py:33`, `:84`, `:139` | `test_upload_size_is_capped`, `test_ten_gigabyte_sparse_upload_finalizes_without_reading_the_file` |
| Low (new) | `katex@0.16.47` (transitive via `markmap-lib`) had a low-severity prototype-pollution XSS advisory, fixed in 0.18.2. | Pin `katex@^0.19.1` with an npm `overrides` entry; rebuild and re-scan. `web/package.json:26` | `npm run build`, Trivy npm scan (0 findings), Playwright smoke |
| Low (new) | A stale `src/video_t_research/webdist` copy shadowed a fresh `web/dist` build in a source checkout, so the browser could run old code during audits. `server/app.py:148` | Prefer the checkout build, then the packaged copy; extracted `pick_ui_directory`. `server/app.py:148-166` | `test_fresh_checkout_ui_beats_stale_package_copy` |
| Medium (new) | DNS rebinding window: the host was resolved for the SSRF check and again for the connection, so a hostile resolver could answer differently the second time. `netguard.py:154` | `PinnedHostTransport` rewrites the direct download to the approved IP, keeps `Host`, sets TLS `sni_hostname`, and tries the next checked address on a transport error. `netguard.py:154-207`, `pipeline/url.py:115` | `test_pinned_transport_connects_to_the_checked_address`, `test_pinned_transport_falls_back_to_the_next_checked_address`, `test_pinned_transport_leaves_loopback_and_allow_listed_hosts_alone` |
| Medium (new) | Direct media URLs had no size cap, so a public URL could stream until the disk filled. `pipeline/url.py:140` | `max_download_bytes` (default 8 GiB, `VTR_MAX_DOWNLOAD_BYTES`) enforced on the declared length and on streamed bytes, and passed to yt-dlp as `--max-filesize`. `settings.py:116`, `pipeline/url.py:140-175`, `:212` | `test_direct_download_rejects_declared_size_over_cap`, `test_direct_download_stops_a_stream_that_exceeds_the_cap`, `test_direct_download_cap_is_configurable_from_the_environment`, `test_ytdlp_command_enforces_the_download_cap` |
| Medium (new) | Abandoned resumable upload folders were never garbage-collected. `pipeline/upload.py:241` | Startup sweep and `vtr uploads prune --older-than-hours N [--json]`; only safe session-named folders are removed. `server/app.py:78`, `pipeline/upload.py:241-274`, `cli/main.py:184` | `test_prune_uploads_removes_only_stale_sessions`, `test_prune_uploads_ignores_unknown_entries_and_missing_root`, `test_uploads_prune_removes_stale_sessions`, `test_startup_prunes_abandoned_upload_sessions` |
| Medium (new) | The fallback key file was `0600` on POSIX but inherited the profile-directory ACL on Windows. `utils/paths.py:174` | `restrict_file_permissions` applies `icacls /inheritance:r /grant:r <user>:F` on Windows for the key file and the config file. `utils/paths.py:174-198`, `keys.py:135`, `settings.py:254` | `test_windows_fallback_file_gets_an_explicit_acl`, `test_posix_permissions_skip_the_windows_acl` |
| Medium (new) | GitHub Actions were pinned to major tags, not commit SHAs, so a moved tag could run arbitrary code with release credentials. `.github/workflows/*.yml` | Every `uses:` names a 40-character commit with a `# vX.Y.Z` comment; `pypa/gh-action-pypi-publish` is pinned to a branch SHA. | `test_every_action_is_pinned_to_a_full_commit_sha`, `test_release_tests_before_it_builds`, `test_release_publishes_an_attested_container` |

The two "new" rows came from this audit, not the earlier review. The stale UI
copy is a correctness and supply-chain issue: it can make a shipped fix appear
present in tests while the browser runs the old bundle.

## Privacy proof

### Offline mode

`OfflineGuardTransport` rejects every non-loopback host at the transport layer
before a connection is opened (`netguard.py:132-145`). `build_http_client` is the
only HTTP client used by providers, doctor checks, and URL metadata
(`netguard.py:210`). The test parameterises loopback names, private ranges,
shared space, link-local, multicast, and public hosts (`test_security.py:63`).

URL ingest additionally validates the scheme, rejects embedded credentials,
resolves the hostname, and rejects any non-global result unless the host is
explicitly allow-listed (`netguard.py:80`). Direct downloads then connect to
the checked address through `PinnedHostTransport` (`netguard.py:154-207`), which
also covers each redirect hop. yt-dlp resolves names inside its own process, so
it is covered by the offline guard and the size cap rather than by IP pinning.

### Browser

`web/e2e/quality.spec.ts:104` records every request the rendered app makes while
visiting Home, Library, and Settings and interacting with the URL field. It fails
if any request is not the local origin, `data:`, or `blob:`. It also asserts the
served CSP contains `connect-src 'self'`, `font-src 'self'`, and
`script-src 'self'`. The test passed with **zero external requests**.

Fonts are bundled with `@fontsource` and served from `/assets`; there are no
Google Fonts, CDNs, analytics, or remote images. The CSP is defined at
`server/app.py:37-51` and applied to every response at `:109-117`.

### Keys and logs

Keys are read from the environment, the OS keyring, then a `0600` fallback file
(`keys.py:65-83`). Fallback writes use `os.open(..., 0o600)` and `os.replace`
(`keys.py:124-136`). Retrieved keys are registered with the log redactor
(`keys.py:83`), and every log record passes through `SecretRedactingFilter`
(`logging.py:54-74`). yt-dlp gets a scrubbed environment (`url.py:62-69`) and
cookie selectors are redacted from errors (`url.py:255`). No cookie contents are
read, stored, or logged.

### URL rights

The UI states that URL ingest does not bypass logins, paywalls, DRM, or region
blocks and offers manual upload as the fallback (`web/src/screens/Home.tsx:427-431`).
Browser cookies are opt-in and off by default (`settings.py`,
`utils/ytdlp.py`).

## Supply chain

- **Python:** `pip-audit` reports no known vulnerabilities across the exported
  runtime set. The local package is skipped because it is not on PyPI.
- **npm:** Trivy reports no vulnerabilities after the KaTeX override. The lockfile
  is committed and `npm ci` is the documented install path.
- **SBOM:** CycloneDX JSON at `docs/audit/sbom.cdx.json`.
- **Licences:** Python packages are permissive (MIT/BSD/Apache/MPL/PSF); the full
  snapshot is [THIRD_PARTY.md](THIRD_PARTY.md). The 118 production npm packages
  are MIT/ISC/BSD/Apache-2.0/OFL/Unlicense/Python-2.0; no GPL/AGPL/SSPL/unknown
  licences. Machine-readable list: `docs/audit/npm-licenses.json`.
- **Git history:** `gitleaks` found one match — a deliberately fake
  `sk-test-…` value in `tests/unit/test_keys.py:28`. It is marked `# noqa: S105`,
  never used against a provider, and recorded as a false positive in
  `.gitleaksignore`. A second scan reports no leaks.
- **Docker:** Trivy reports no Dockerfile misconfigurations. The image runs as a
  non-root user (verified locally: UID 10001) and the compose file publishes the
  API on loopback only.
- **Actions:** every `uses:` in `.github/workflows/ci.yml` and
  `.github/workflows/release.yml` is pinned to a full 40-character commit SHA with
  a `# vX.Y.Z` comment; `pypa/gh-action-pypi-publish` is pinned to a branch SHA.
  `tests/unit/test_workflows.py` fails if a tag or branch reference returns.

## Honesty and claims

Every performance or quality number in the docs must point at
[BENCHMARKS.md](BENCHMARKS.md) or [QUALITY.md](QUALITY.md). The synthetic
evaluation uses deterministic fake providers; it proves citation and coverage
plumbing, not model quality. The docs say so. There are no "10× faster" or
"state of the art" claims.

The UI does not claim a stage completed until its artifact exists. Resume skips
stages whose artifacts are present. A failed folder run continues to the next
file and exits non-zero.

## Data integrity

- Source media is hashed with SHA-256 during ingest; the hash is shown in the UI
  and stored in the job row.
- Every Moment is clamped to the source duration after rounding
  (`pipeline/moments.py`), with a Hypothesis property test
  (`test_moments_never_exceed_the_source_duration`).
- Citations and quotes are validated against the transcript. A quote must appear
  word-for-word (case, punctuation, and whitespace insensitive) in the cited
  Moment; paraphrases and fabrications are dropped (`synthesis.py`). The
  property test asserts this for arbitrary Unicode text
  (`test_validated_quotes_are_always_verbatim`).
- Claims without surviving evidence are dropped
  (`test_claims_without_surviving_evidence_are_dropped`).
- Exports are written atomically and filenames are sanitised; evidence paths are
  contained under the job directory (`export.py:139-163`).
- A 10 GB sparse upload finalises using size and offset operations without
  reading the file into memory (`tests/unit/test_upload.py:107`).

## Remaining risk

Medium and low findings are tracked with file references in [TODO.md](TODO.md):
platform-dependent licence snapshots, loopback origins on any port, best-effort
log redaction, and the intentional inline CSS/JS in self-contained HTML exports.
The DNS-rebinding window, direct-download cap, upload cleanup, Windows ACL, and
unpinned Actions are fixed, each with a regression test.

None of these is a critical or high-severity issue under the documented threat
model. They are not release blockers for a local-first 0.1.0, but they are not
"done" either.

## Reproduction

```powershell
.venv\Scripts\python.exe -m pytest tests/unit/test_security.py tests/unit/test_hypothesis_properties.py -q
npm --prefix web run test:e2e
```

The browser test writes screenshots to `docs/screenshots/ux/` and fails on any
axe WCAG 2.2 AA violation, any external request, or any horizontal overflow in
the long-title and RTL states.
