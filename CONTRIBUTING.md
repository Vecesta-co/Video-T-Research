# Contributing to Video-T-Research

Thank you for considering a contribution. This project is local-first,
evidence-first, and deliberately small at the core. Please read
[docs/PLAN.md](docs/PLAN.md) before proposing a large change.

## Ground rules

1. **Never copy code from a reference repository.** The projects in
   [docs/CREDITS.md](docs/CREDITS.md) are inspiration for ideas only. If you
   believe a snippet must be reused, stop and open an issue first; any approved
   reuse needs a compatible license and explicit attribution.
2. **No telemetry, ever.** Do not add analytics, crash reporting, usage pings,
   remote logging, or silent update checks.
3. **Never log API keys or tokens.** Read secrets from the environment, use
   redacted representations, and keep them out of run artifacts.
4. **Run `make test` before every commit.** CI must stay green.
5. **Local-first by default.** A network call must be opt-in, attributable to a
   configured provider, and documented.

## Development setup

Prerequisites: Python 3.11+, [uv](https://docs.astral.sh/uv/), Node.js 20+, GNU
Make, and (from M1 onward) ffmpeg.

```bash
make setup
uv run Video-T-Research --version
make lint
make test
```

Install the hooks once per clone:

```bash
uv run pre-commit install
```

## Workflow

1. Open or find an issue. For a substantial change, agree on the approach
   before writing code.
2. Branch from `main`: `feat/short-name`, `fix/short-name`, or `docs/short-name`.
3. Make focused commits. Conventional Commit prefixes are preferred:
   `feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `build:`, `ci:`, `chore:`.
4. Add or update tests for behavior changes.
5. Run `make lint` and `make test`.
6. Open a pull request and fill in the template. Link the issue it closes.

## Code conventions

- Python 3.11+, `src/` layout, full type annotations.
- `ruff` for lint and formatting (100-column lines, double quotes).
- `mypy --strict` for `src/`. Do not add blanket `type: ignore` comments.
- Tests live in `tests/unit` or `tests/integration`; the default suite is
  offline and uses synthetic fixtures.
- Public modules and non-obvious functions need docstrings that explain intent,
  not restate the signature.
- Keep pipeline stages idempotent and artifact-based: explicit input paths,
  explicit output paths, versioned JSON.
- Web code is TypeScript strict; components stay small and accessible.

## Source file headers

Every source file starts with:

```text
SPDX-License-Identifier: Apache-2.0
Copyright 2026 Vansh Dhawan (Vecesta.co)
```

Use the comment syntax of the file type. Generated files, JSON, lockfiles, and
binary assets are exempt.

## Tests and fixtures

- Do not commit copyrighted video, audio, or transcripts.
- Use tiny generated fixtures (a second of color bars, a sine wave) or public
  domain samples with provenance recorded in the test.
- Mark tests that exercise multiple subsystems with `@pytest.mark.integration`.
- Provider tests use fake transports. Live API tests are opt-in and never run
  in CI.

## Documentation

Update the relevant document when behavior changes:

- `README.md` — user-facing setup and status.
- `docs/PLAN.md` — scope, architecture decisions, milestones.
- `docs/ARCHITECTURE.md` — component-level overview.
- `CHANGELOG.md` — notable changes under `Unreleased`.
- `docs/CREDITS.md` — inspirations and any approved third-party code.

## Commit checklist

- [ ] `make test` passes.
- [ ] `make lint` passes.
- [ ] SPDX and copyright headers are present.
- [ ] No secrets, media, weights, or runtime data are staged.
- [ ] No telemetry or unconditional outbound calls.
- [ ] No copied reference code.
- [ ] Docs and changelog updated when needed.

## License of contributions

By submitting a contribution, you agree that it is licensed under the
Apache License 2.0 and that you have the right to submit it. See
[LICENSE](LICENSE).
