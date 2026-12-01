# Twitch AI Clipper

Local-first Windows application for automatic Twitch VOD and livestream highlight discovery, long-form compilation and short-form clip export.

## Current runnable release

- **v0.17.0 Media Fingerprint Synchronization**
- Artifact: `Twitch_AI_Clipper_v0.17.0_Media_Fingerprint_Sync.zip`
- Package: 97 files; 297,249 bytes.
- SHA-256: `8e760fc780241b4baf7c5a66dbbdc75145f108ed6396027654c58115bca95298`
- **144/144 automated tests passed** in ten isolated groups.
- Python compile, JavaScript syntax, extension manifest, HTML/CSS checks and ZIP integrity passed.

The ZIP is the full runnable source snapshot delivered for v0.17.0. This GitHub branch tracks architecture, release and QA documentation; the application source files are packaged in the ZIP and are not yet mirrored individually in this repository. See `docs/artifacts/v0.17-release.md`.

## Product direction

Two input modes share one editorial pipeline:

1. **VOD mode** — analyze an existing Twitch VOD, build a Duration-First compilation and export selected ranges.
2. **Live Scout mode** — monitor one user-selected Twitch tab in a dedicated Playwright Chromium profile. Detect candidate moments cheaply from chat, audio and sampled video; after the stream, align candidates to the archived VOD and selectively download source ranges.

The product is intended for gaming, conversational streams, podcasts, reactions, reviews and other formats. Genre profiles tune signal weights, but the workflow remains universal.

## v0.16 Live Scout baseline

- Playwright launches a persistent Chromium profile with the bundled Manifest V3 extension.
- `chrome.tabCapture` + Offscreen Document capture one explicitly selected Twitch tab while the user switches to other tabs/windows.
- Audio is sampled locally for RMS, peak, zero-crossing rate, broad speech-band energy and heuristic speech-confidence.
- The app uses adaptive loudness baselines, speech-density windows and uninterrupted speech-run detection.
- Chat OCR reads only a user-selected region; message count is kept separate from recognized usernames.
- Video uses low-rate local frame-difference sampling.
- Candidate scores expose chat, speech, loudness, visual and cross-signal components.
- No Whisper or LLM is required during the live broadcast.

## v0.17 Media Fingerprint Synchronization

- Extension computes a 16-band normalized log-spectral descriptor twice per second from the selected tab audio.
- Only compact vectors and RMS quality are stored in SQLite; raw audio is never persisted.
- Up to three separated 18-second live windows become sync anchors.
- FFmpeg decodes bounded audio windows around the coarse timestamp/manual estimate; the full VOD is not downloaded for synchronization.
- The matcher combines spectral similarity and spectral-change similarity, rejects low-variation audio and ambiguous matches.
- A robust multi-anchor fit estimates offset and drift; recovery ranges use anchor interpolation/extrapolation.
- Background job supports progress, cancellation and retry/resume after interruption.
- UI offers ±60/120/180/300-second search radii and shows job status.
- Failed matching leaves the previous wall-clock/manual alignment unchanged.
- Sessions captured before v0.17 have no fingerprint data and cannot use this refinement retroactively.

## Validation boundary

The 0.5-second search grid is not a guarantee of 0.5-second source accuracy. Real Twitch HLS seek behavior, CDN segment boundaries, multi-hour player drift and background capture on the target Windows machine still require a real-stream smoke test.

## Development principles

- Preserve the existing VOD workflow and checkpoints.
- Keep capture opt-in and limited to the exact tab selected by the user.
- Do not record the full six-hour source by default.
- ASR and LLM work must not starve capture.
- Distinguish detector confidence from editorial usefulness.
- Never claim real-world performance until tested on a real Windows machine and Twitch source.
- Work on feature branches; do not develop directly on main.

See `docs/architecture/live-scout.md`, `docs/architecture/live-signal-fusion.md`, `docs/architecture/media-fingerprint-sync.md`, `docs/v0.17-implementation-summary.md` and `docs/v0.17-qa.md`.
