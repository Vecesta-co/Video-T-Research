# Repository metadata and launch commands

This file is the exact text and settings for a GitHub repository. Nothing here
has been pushed. Replace `OWNER` with the GitHub user or organisation that will
own the repository.

## Identity

| Field | Value |
| --- | --- |
| Repository name | `Video-T-Research` |
| Package name | `video-t-research` |
| Default branch | `main` |
| Version / tag | `0.1.0` / `v0.1.0` |
| Licence | Apache-2.0 |
| Copyright | 2026 Vansh Dhawan (Vecesta.co) |
| Homepage | `https://vecesta.co` |
| Author | Vansh Dhawan |
| Social image | `docs/screenshots/social-preview.png` (1280 × 640 PNG, 273 KB) |

## Description

GitHub truncates the About description at roughly 350 characters. Use:

> Local-first, evidence-first research for video. Transcribe talks, interviews,
> and screen recordings, read what is on screen, build timestamped Moments, and
> get a cited report where every claim and quote points back to the exact moment.
> No telemetry. Cloud models optional.

One-line variant for package indexes and release notes:

> Turn any video into a searchable, cited research report — locally.

## Topics

GitHub allows 20. These are ordered by relevance:

```text
video-research
video-summarization
transcription
whisper
ollama
local-first
privacy
citations
evidence
lecture-notes
interview-analysis
fastapi
react
typescript
python
yt-dlp
ffmpeg
sqlite
rag
offline-first
```

## Name availability

Checked on 2026-11-14 using registry HTTP responses, not a search page:

| Registry | Name | Result |
| --- | --- | --- |
| PyPI | `video-t-research` | `404` (free) |
| npm | `video-t-research` | `404` (free) |
| GitHub | `OWNER/Video-T-Research` | Depends on the owner; check after login |

If the GitHub name is taken, use one of these fallbacks in order and update the
README clone URL, `CITATION.cff`, `pyproject.toml`, and workflows:

1. `video-t-research`
2. `videotresearch`
3. `vtr-research`
4. `video-research-local`

PyPI and npm names are independent of the GitHub repository name. If PyPI
`video-t-research` is claimed before publishing, use `video-t-research-local` and
update the install command in the README; do not publish under a name the project
does not control.

## Create and push (do not run until ready)

```bash
# 1. Authenticate once.
gh auth login

# 2. Create the repository from the local checkout and set the remote.
gh repo create OWNER/Video-T-Research --public --source . --remote origin \
  --description "Local-first, evidence-first research for video. Cited reports, timestamped Moments, no telemetry."

# 3. Push the branch and the annotated tag.
git push -u origin main
git push origin v0.1.0
```

If the repository already exists:

```bash
git remote add origin https://github.com/OWNER/Video-T-Research.git
git push -u origin main
git push origin v0.1.0
```

## Repository settings

```bash
gh repo edit OWNER/Video-T-Research \
  --description "Local-first, evidence-first research for video. Cited reports, timestamped Moments, no telemetry." \
  --homepage "https://vecesta.co" \
  --add-topic video-research \
  --add-topic video-summarization \
  --add-topic transcription \
  --add-topic whisper \
  --add-topic ollama \
  --add-topic local-first \
  --add-topic privacy \
  --add-topic citations \
  --add-topic evidence \
  --add-topic lecture-notes \
  --add-topic interview-analysis \
  --add-topic fastapi \
  --add-topic react \
  --add-topic typescript \
  --add-topic python \
  --add-topic yt-dlp \
  --add-topic ffmpeg \
  --add-topic sqlite \
  --add-topic rag \
  --add-topic offline-first
```

Then in the web UI:

1. **Settings → General → Social preview**: upload
   `docs/screenshots/social-preview.png` (1280 × 640).
2. **Settings → General → Features**: Issues on; Discussions optional; Wiki off;
   Projects optional.
3. **Settings → Branches**: protect `main`; require all CI jobs, one review,
   and no force pushes.
4. **Settings → Code security**: enable Dependabot alerts and security updates,
   secret scanning, push protection, and CodeQL default setup. The update
   configuration is committed in `.github/dependabot.yml`; CodeQL needs no
   extra workflow.
5. **Settings → Actions → General**: allow GitHub Actions; give the release
   workflow read/write token permission only if publishing a release from CI.
6. **Settings → Pages**: off. This is a Python app, not a static site.

The social preview cannot be set with `gh`; it is a web-UI upload.

## First release

The tag workflow runs the test suite, builds the wheel and sdist, attaches them to
the GitHub release, publishes a `linux/amd64` image to
`ghcr.io/OWNER/video-t-research` (lowercased by the workflow) with BuildKit SBOM
and max-mode provenance plus a GitHub attestation, and smoke-tests the published
image's `/api/health` before the job passes. If it is configured for PyPI, add a
trusted publisher for
`OWNER/Video-T-Research`, workflow `.github/workflows/release.yml`, environment
`pypi`. The image job needs `packages: write`; the repository token has it by
default, but an organisation policy can block it.

```bash
# Push the branch and the annotated tag. The tag push triggers the workflow.
git push -u origin main
git push origin v0.1.0
```

The workflow creates the release from `docs/RELEASE_NOTES_v0.1.0.md` with the
artifacts it built. Do not run `gh release create` afterwards; the release already
exists. Use `gh release upload v0.1.0 dist/* --clobber` only if you need to replace
an artifact with a local rebuild.

Verify after the workflow:

```bash
gh run list --workflow release.yml
gh release view v0.1.0
docker pull ghcr.io/OWNER/video-t-research:0.1.0   # image names must be lowercase
docker buildx imagetools inspect ghcr.io/OWNER/video-t-research:0.1.0
```

## What the first visitor sees

The README hero is `docs/screenshots/hero.png`. The first lines should stay:

> **Local-first, evidence-first research for video.**
>
> Video-T-Research turns lectures, interviews, screen recordings, and talks into a
> searchable evidence base… Media, transcripts, frames, indexes, reports, and
> exports stay on your machine.

Do not add a benchmark, accuracy, or speed number unless it has a row in
[BENCHMARKS.md](BENCHMARKS.md) or [QUALITY.md](QUALITY.md).

## Files that must move together on a rename

- `README.md` clone URL and badges
- `pyproject.toml` `name`, project URLs, and package metadata
- `CITATION.cff` repository URL
- `.github/workflows/*.yml` image and package names
- `docker-compose.yml` image name
- `docs/REPO_META.md` (this file)
- `docs/RELEASE_READINESS.md` command examples

## Launch checklist

- [ ] CI green on Ubuntu, macOS, and Windows for Python 3.11 and 3.12
- [ ] Docker image builds and completes a job
- [ ] Real Ollama benchmark rows added to `docs/BENCHMARKS.md`
- [ ] Three real evaluation videos scored in `docs/QUALITY.md`
- [ ] Actions pinned to commit SHAs
- [ ] Social preview uploaded
- [ ] Private vulnerability reporting enabled
- [ ] Tag `v0.1.0` pushed and release notes published
- [ ] PyPI trusted publisher configured (only if publishing)
