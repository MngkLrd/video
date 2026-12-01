# Twitch AI Clipper

Local-first Windows application for automatic Twitch VOD and livestream highlight discovery, long-form compilation and short-form clip export.

## Current packaged release

- **v0.16 Live Intelligence**
- Artifact: `Twitch_AI_Clipper_v0.16_Live_Intelligence.zip`
- SHA-256: `f0fd725bf3bfbedd4c6df4344d932512da7860192c7372b23383da27287971c0`
- 88 files in the release archive.
- 129 automated tests passed in six isolated groups.
- Python compile, JavaScript syntax, extension manifest and ZIP integrity checks passed.

The runnable v0.16 application is delivered as a ZIP artifact. This repository branch tracks the architecture, release record and QA documentation; the complete application source tree is not yet imported as individual repository files. Do not treat this documentation branch as a source checkout.

## Product direction

Two input modes share one editorial pipeline:

1. **VOD mode** — analyze an existing Twitch VOD, build a Duration-First compilation and export selected ranges.
2. **Live Scout mode** — monitor one user-selected Twitch tab in a dedicated Playwright Chromium profile. Detect candidate moments cheaply from chat, audio and sampled video; after the stream, align candidates to the archived VOD and selectively download source ranges.

The product is intended for gaming, conversational streams, podcasts, reactions, reviews and other formats. Genre profiles tune signal weights, but the workflow remains universal.

## Current Live Scout behavior

- Playwright launches a persistent Chromium profile with the bundled Manifest V3 extension.
- `chrome.tabCapture` + Offscreen Document capture one explicitly selected Twitch tab while the user switches to other tabs/windows.
- During the live broadcast, no Whisper or LLM is required.
- Audio uses RMS/peak, speech-band energy, zero-crossing rate and a heuristic speech-confidence score with server-side hysteresis.
- Chat is read from a user-selected OCR region; message deduplication, approximate usernames and repetition penalties reduce obvious over-counting.
- Video uses low-rate local frame-difference sampling.
- Candidate scores expose their chat, speech, loudness, visual and cross-signal components.
- Live event timeline and signal metrics refresh every four seconds while the Live Scout page is open.
- Latest signal state is persisted in SQLite.

## Development principles

- Preserve the existing VOD workflow and checkpoints.
- Keep capture opt-in and limited to the exact tab selected by the user.
- Do not record the full six-hour source by default.
- ASR and LLM work must not starve capture.
- Distinguish detector confidence from editorial usefulness.
- Never claim real-world performance until tested on a real Windows machine and Twitch source.
- Work on feature branches; do not develop directly on `main`.

## Roadmap

- **v0.11** — Progressive Discovery.
- **v0.12** — Progressive Semantic Review architecture and durable event model.
- **v0.13** — Live Scout audio/chat/video discovery MVP.
- **v0.14** — Live-to-VOD recovery and selective range download.
- **v0.15** — Playwright-managed Chromium and background tab capture.
- **v0.16** — adaptive signal fusion, explainable candidate scoring and live-updating event timeline.

Next: **v0.17 Media Fingerprint Synchronization** — replace the approximate wall-clock offset with multiple media anchors, drift detection and a confidence-rated live-to-VOD mapping.

See `docs/architecture/live-scout.md`, `docs/architecture/live-signal-fusion.md`, `docs/v0.16-implementation-summary.md` and `docs/v0.16-qa.md`.
