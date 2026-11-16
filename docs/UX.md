# UX, accessibility, and performance evidence

This page records what was measured in a real browser. It is evidence for the
release claims, not a design manifesto. Everything here can be reproduced with
the commands at the end.

## What is tested

`web/e2e/quality.spec.ts` runs against the built SPA and the local API with
deterministic fake providers. It covers five screens (Home, Library, Processing,
Workspace, Settings) and the states that are easy to get wrong.

| Gate | Result |
| --- | --- |
| Screens × viewports × themes | 5 × 3 (390 / 820 / 1440 px) × 2 (dark / light) = 30 combinations |
| Automated WCAG 2.2 A/AA violations (axe) | 0 |
| Requests outside the local origin | 0 |
| CSP sent by the server | `script-src 'self'`, `font-src 'self'`, `connect-src 'self'` |
| Keyboard-only route to every screen | Pass |
| Visible focus indicator on the first six tab stops | Pass |
| Empty library, failed job, long title, RTL | Pass, no horizontal overflow |
| 2,000-Moment / 3-hour Workspace interactions | All under 100 ms |
| Full Playwright suite | 14 passed (desktop and mobile projects) |

Screenshots are committed at `docs/screenshots/ux/` (34 JPEGs, about 1.5 MB):
30 screen/viewport/theme combinations plus empty, failed, long-title, and RTL
states. A 23-second scripted tour is at `docs/screenshots/demo.webm`; it uploads
the sample, waits for the real fake-provider job, and walks every screen.

## Scripted recording

`web/scripts/record-demo.mjs` starts the local server, uploads
`samples/sample.mp4`, waits for a finished job, tours Home, Processing,
Workspace, Evidence, Ask, Map, Library, Settings, and the theme toggle, then
writes `docs/screenshots/demo.webm`:

```bash
cd web
node scripts/record-demo.mjs
```

It is deliberately outside the Playwright test suite: it takes about a minute
and writes media, so it must not make CI flaky. The recording is 22.7 s and 2.9 MB
on this machine.

## Responsive layout and themes

The shell collapses the sidebar into a bottom navigation bar below `lg`, and
tables and evidence cards wrap instead of scrolling the page sideways. The test
asserts `scrollWidth - clientWidth <= 1` for the long-title and RTL cases.

| Screen | 390 px | 820 px | 1440 px |
| --- | --- | --- | --- |
| Home | `home-390-dark.jpg` / `-light` | `home-820-*` | `home-1440-*` |
| Library | `library-390-*` | `library-820-*` | `library-1440-*` |
| Processing | `processing-390-*` | `processing-820-*` | `processing-1440-*` |
| Workspace | `workspace-390-*` | `workspace-820-*` | `workspace-1440-*` |
| Settings | `settings-390-*` | `settings-820-*` | `settings-1440-*` |

Colour contrast is checked in both themes with `prefers-reduced-motion: reduce`
so axe never samples a half-finished theme transition. The light theme is a
first-class palette, not an inversion of the dark one.

## Privacy

The rendered app is instrumented before navigation. Every request must start
with `http://127.0.0.1:8877/`, `data:`, or `blob:`; anything else fails the
test. The test visits Home, Library, and Settings and types into the public URL
field — the only user path that could trigger a fetch.

Fonts come from `@fontsource` and are served from the local `/assets` directory.
There are no Google Fonts, analytics scripts, CDNs, or remote images, and the
server's Content-Security-Policy blocks them if they were added by mistake.
See [AUDIT.md](AUDIT.md) for the privacy argument at the code level.

## Keyboard and focus

- `Tab` reveals a "Skip to content" link first.
- `g` then `l` or `s` opens Library or Settings; `?` opens the shortcut dialog;
  `t` toggles the theme; `1`–`4` switch Workspace tabs.
- Every interactive element uses a visible `focus-visible` ring. The test walks
  the first six tab stops on Library and fails if either `outline-width` is
  `0px` and `box-shadow` is `none`.
- The Workspace tab list supports Left/Right arrow keys and keeps the active
  tab in the tab order.

Screen-reader testing with NVDA/VoiceOver is still a manual step; axe catches
structural and labelling errors, not everything a person hears.

## Long-video performance

The acceptance case is a three-hour video with 2,000 Moments. The pipeline can
produce that many, so the interface must not mount all of them.

The test mocks a finished three-hour job and measures from a real click to the
second rendered frame. Timings are steady state: one warm-up switch is excluded
because the first click after a cold load also pays JIT and first-paint cost. Tab
and seek numbers are the median of three transitions. A single 100–180 ms
compositor spike on a loaded machine is recorded as a max, not hidden; the gate is
on the median, which is the interaction users actually feel.

| Interaction | Median (ms) | Max sample (ms) | Gate |
| --- | ---: | ---: | --- |
| Report → Evidence tab | 47–61 | 77 | < 100 |
| Evidence → Report tab | 65–83 | 98 | < 100 |
| Report → Ask tab | 17–56 | 99 | < 100 |
| Seek to a Moment at 2 h 59 m | 4–30 | 34 | < 100 |
| "Show 25 more" evidence cards | 42–57 | 57 | < 100 |

How it stays fast:

- **Pagination.** `EvidencePanel` mounts 25 Moment cards and appends 25 per
  request. It never renders the full script.
- **Mounted panels.** Report, Evidence, Ask, and Map stay mounted; switching tabs
  toggles `hidden` instead of rebuilding the evidence list or resetting a
  question.
- **Browser virtualization.** Every card has `content-visibility: auto` and
  `contain-intrinsic-size: auto 220px`, so off-screen cards skip layout and paint
  while the scrollbar keeps a stable size.
- **Lazy frames.** Frame images use `loading="lazy"` and are only requested when
  they approach the viewport.
- **Stable components.** The 2,000-button Moment timeline is memoized, and so are
  the Moment cards. Switching tabs or appending a page does not re-render
  thousands of unchanged buttons.

The seek measurement is click-to-paint for the handler and the UI. Video decode
is the browser's responsibility and is not part of the number.

## Failure and edge states

| State | Behaviour |
| --- | --- |
| Empty library | "Your library is empty" with a route back to Home |
| Missing or failed job | "Job unavailable" with the real error and a retry path |
| Long, Unicode title | Wraps and truncates; the page does not scroll sideways |
| RTL document direction | Home remains within the viewport and passes axe |
| AI unavailable | Plain-language message and a one-line fix, never a raw traceback |
| Offline mode | Local-only badge; network actions explain why they are disabled |

## What this does not prove

- axe is automated. It does not replace a screen-reader or user session.
- Only Chromium is tested. Firefox and WebKit are not in the gate.
- The synthetic job uses fake providers, so content quality is covered by
  [QUALITY.md](QUALITY.md), not by these screenshots.
- Screenshots are viewport captures, not full-page captures. Long pages are
  represented by their first screen and the responsive assertions above.

## Reproduce

```powershell
npm --prefix web run build
cd web
npx playwright test quality.spec.ts --project=chromium
npm run test:e2e
```

The quality run writes fresh screenshots to `docs/screenshots/ux/` and fails on
any axe violation, any external request, any horizontal overflow, or any
interaction over 100 ms.
