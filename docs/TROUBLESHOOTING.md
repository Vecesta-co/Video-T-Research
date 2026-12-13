# Troubleshooting

Start with `vtr doctor`. It checks Python, ffmpeg/ffprobe, yt-dlp, the JavaScript
runtime, `yt-dlp-ejs`, browser-cookie mode, Ollama, hardware, and the active
profile, and prints a one-line fix for every warning. `vtr doctor --json` is the
same data for scripts.

If a message is not here, run the failing command with `--verbose` (where
available) and open an issue with the `doctor --json` output. Remove keys and
personal paths first.

## Install and startup

| Symptom | Fix |
| --- | --- |
| `vtr: command not found` | Run `uv sync --all-groups`, then `uv run vtr ...`; or activate `.venv` first. |
| `No module named video_t_research` | Run from the repository root, or `uv pip install -e .` in the active environment. |
| `uv sync` fails with hardlink/build errors on OneDrive or a network drive | Set `UV_LINK_MODE=copy` and retry. |
| Python version error | Install Python 3.11 or 3.12; 3.13 is not the tested default. |
| `vtr serve` says the port is in use | `vtr serve --port 8766`, or stop the process listening on 8765. |
| Browser shows an old UI after an update | Rebuild with `npm --prefix web run build`; a source checkout now prefers `web/dist` over a stale packaged copy. |
| Blank page with a CSP error in the console | Rebuild the UI and hard-refresh; the app must load scripts and fonts from its own origin. |

## Media tools

| Symptom | Fix (pick your platform) |
| --- | --- |
| `ffmpeg` or `ffprobe` not found | Windows: `winget install Gyan.FFmpeg`; macOS: `brew install ffmpeg`; Debian/Ubuntu: `sudo apt install ffmpeg`. |
| `ffprobe` works but audio extraction fails | Confirm `ffmpeg -version` runs in the same shell, then restart the server. |
| Unsupported or corrupt video | Re-encode to H.264/AAC MP4, or upload the audio track only. |
| Frame extraction is slow on a 2-hour video | Lower the profile (`--profile lite`) or reduce the frame budget in Settings. |
| A frame is missing from an export | Re-run `vtr export`; unreadable stills are skipped and reported as warnings, not fatal errors. |

## Speech and models

| Symptom | Fix |
| --- | --- |
| `faster-whisper` missing | `uv sync --extra stt`, then restart the server. |
| `No speech model` / empty transcript | Run `vtr models pull --profile lite` (or the profile you chose). |
| Ollama connection refused | Start it with `ollama serve`, or install it first (`winget install Ollama.Ollama`). |
| Model not found in Ollama | Copy the exact `ollama pull ...` line from `vtr doctor`. |
| Out of memory during vision | Use `--profile lite`; `lite` unloads models between stages. |
| A cloud slot returns 401/403 | Re-save the key in Settings, confirm the provider, and set `VTR_OFFLINE=false` for that slot. |
| Cloud request blocked by offline mode | This is intentional. Set `VTR_OFFLINE=false` only when you mean to send that slot's data off the machine. |
| Report has no quotes or claims | The validator drops paraphrases and unsupported claims. Check the transcript and the Reasoning model; this is the evidence guarantee working. |

## YouTube and other URLs

| Symptom | Fix |
| --- | --- |
| `No supported JavaScript runtime` | Install Deno (recommended): `winget install DenoLand.Deno`, `brew install deno`, or see deno.com; Node also works. |
| `yt-dlp-ejs` warning | It is a core dependency; run `uv sync`. If you use a wheel install, `uv pip install yt-dlp-ejs`. |
| `Sign in to confirm you're not a bot` | Opt in to browser cookies (`VTR_YT_DLP_COOKIES_FROM_BROWSER=firefox`) or download the file and upload it. |
| `403`, `410`, or extractor error | Update yt-dlp (`uv pip install -U yt-dlp`); if it still fails, download manually and upload. |
| Private, paywalled, DRM, or region-locked page | Not supported. Download a file you have the right to use and upload it. |
| A direct `.mp4` URL works but a page does not | Use the page URL with yt-dlp, or the direct media URL if the server allows it. |
| Cookies were enabled and now every request fails | Turn the selector off in Settings; the value is a browser name, not a cookie file. |
| `The download ... is above the ... byte download cap` | Raise `VTR_MAX_DOWNLOAD_BYTES` (default 8 GiB), or download the file yourself and upload it. |

Browser cookies are off by default. The app never logs, copies, or stores cookie
contents. You must have the right to process any video you submit.

## Uploads, storage, and jobs

| Symptom | Fix |
| --- | --- |
| `Upload is too large` | The per-upload cap is 32 GiB; split the source or transcode it smaller. |
| Disk full during ingest | Free space under `VTR_DATA_DIR`; the app checks free space before copying. |
| Job is stuck at a stage | Open Processing, read the last event, and use Resume; completed artifacts are reused. |
| Resume starts from the beginning | A required artifact is missing or corrupt. Check `data/jobs/<id>/` and the job log. |
| Job failed and the folder run stopped | Folder runs continue by design; check the exit code and the per-file summary. |
| Delete did not remove files | Close any player holding the file, then delete again; Windows can lock a video briefly. |
| Abandoned uploads are using disk | Run `vtr uploads prune --older-than-hours 24 --json`. The server also sweeps sessions untouched for 24 hours at startup. |

## Settings and secrets

| Symptom | Fix |
| --- | --- |
| A key saved in Settings disappears | The OS keyring may be unavailable; the app falls back to an owner-only file. Check `vtr doctor` for the path. |
| `keyring` error on Linux | Install a Secret Service provider (GNOME Keyring or KWallet), or use the environment variable for that provider. |
| Environment key is ignored | Precedence is default < config file < environment; check the exact variable name in the README. |
| Keys appear in a log | They should not. Redact the line, open a private security report, and rotate the key. |
| Windows warns about the key file | The fallback file inherits profile ACLs on Windows; this is a known limitation in [TODO.md](TODO.md). |

## Web UI

| Symptom | Fix |
| --- | --- |
| Nothing happens when a URL is submitted | Check the rights notice and that `VTR_OFFLINE` allows the destination; read the inline error for the plain-language reason. |
| Evidence tab is slow on a long video | It paginates 25 Moments and virtualizes off-screen cards; update the UI build if you are on an old bundle. |
| Theme resets on reload | Local storage is disabled in the browser; the app still works but cannot remember the choice. |
| Keyboard shortcut does nothing | Click the page first (focus must not be in a text field), then press `?` for the list. |
| Layout overflows on a narrow screen | Update the UI build; the responsive and long-title gates are in `docs/UX.md`. |

## Docker

| Symptom | Fix |
| --- | --- |
| `Docker Desktop is unable to start` on Windows | Install WSL 2 with `wsl --install`, reboot, then start Docker Desktop. Windows Pro can use the Hyper-V backend instead. |
| Container cannot reach host Ollama | Set `OLLAMA_HOST=http://host.docker.internal:11434` and `VTR_OFFLINE=false` inside the container. |
| Permission denied on `./data` or `./runs` | `sudo chown -R 10001:10001 data runs` on Linux. |
| GPU not used | Install the NVIDIA Container Toolkit and grant the service a GPU; the image is CPU-first. |
| Healthcheck fails | Check the container log; the API binds to `0.0.0.0` inside the container but compose publishes it on `127.0.0.1` only. |

## Tests and development

| Symptom | Fix |
| --- | --- |
| `pytest` fails only in random order | Run `pytest -p randomly --randomly-seed=<seed>` to reproduce; report the seed. |
| Playwright cannot find Chromium | `cd web && npx playwright install chromium`. |
| Playwright picks the wrong installation | Run it from `web/`, not the repository root. |
| PDF test skipped | `uv sync --extra pdf`. |
| Mutmut fails on Windows | Native Windows is unsupported; use WSL or the CI `mutation` job. |
| Coverage gate fails | Run `pytest --cov=video_t_research --cov-fail-under=80` and inspect the missing lines. |

## Getting help

- `vtr doctor --json` (redact paths and keys)
- the failing job's last 20 events from the Processing screen
- OS, Python, ffmpeg, yt-dlp, and Ollama versions
- the exact command and its output

Security reports go through the private route in [SECURITY.md](../SECURITY.md),
not a public issue.
