# Security Policy

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.x (scaffold) | Yes |
| < 0.1 | No |

Video-T-Research is pre-alpha. Security fixes target the latest `main` and the
most recent release.

## Reporting a vulnerability

**Do not open a public issue.**

Report privately through
[GitHub Security Advisories](https://github.com/vanshdhawan/Video-T-Research/security/advisories/new)
or email **security@vecesta.co**. Include:

- a description of the issue and its impact;
- the affected version or commit;
- reproduction steps or a proof of concept;
- any suggested mitigation.

You can expect an acknowledgement within 72 hours and a status update within
seven days. Please allow time for a fix before public disclosure. Credit will be
given in the release notes unless you prefer to remain anonymous.

## Scope

In scope:

- secret leakage through logs, run artifacts, exports, or the web UI;
- path traversal, unsafe archive/media handling, or arbitrary file writes;
- remote code execution or dependency confusion;
- cross-site scripting or CSRF in the local web UI;
- accidental non-loopback exposure of the API;
- telemetry or outbound calls that occur without the user's configuration.

Out of scope:

- vulnerabilities in ffmpeg, model weights, or provider APIs that are not
  reachable through this project's code;
- denial of service from intentionally huge local files on a machine controlled
  by the attacker;
- social engineering.

## Security design commitments

1. **No telemetry.** The project does not collect or transmit usage data.
2. **Loopback by default.** The API binds to `127.0.0.1` unless the user
   explicitly overrides it; non-loopback binding is warned about.
3. **Secrets stay in the environment.** Provider keys are read from environment
   variables, redacted from logs, and never written to `data/`, `runs/`, or
   exports.
4. **Local-first network behavior.** Outbound calls happen only when a hosted
   provider is configured and selected for an explicit operation.
5. **Untrusted input.** Imported media and metadata are treated as untrusted.
   Fetched content is never executed, and output paths are constrained to the
   configured data and run directories.

## Dependency and model supply chain

- Python dependencies are locked in `uv.lock`; web dependencies in
  `web/package-lock.json`.
- Model weights are not distributed with the project. Users download them from
  the upstream source; the expected model and checksum will be documented when
  a default is chosen.
- Any future vendored code must be recorded in `docs/CREDITS.md` with its
  license and provenance.
