# Twitch AI Clipper

Local-first Windows application for automatic Twitch VOD and livestream highlight discovery, long-form compilation and short-form clip export.

## Current packaged release

- **v0.17.0 Media Fingerprint Synchronization**
- Artifact: `Twitch_AI_Clipper_v0.17.0_Media_Fingerprint_Sync.zip` (299,383 bytes; 97 files)
- SHA-256: `3d983c9382821f8fa2680aae2e9bd227aff12762e4d06d924d14e64d7e4b1bdd`
- The package contains the full runnable application snapshot; its source tree is not yet imported into this documentation repository.
- **148 automated tests passed** in nine isolated groups.
- Python compile, JavaScript syntax, extension manifest, HTML/CSS checks and ZIP integrity passed.

The runnable v0.17.0 application is delivered as a ZIP artifact. This repository branch tracks the architecture, release record and QA documentation; the complete application source tree is not yet imported as individual repository files. Do not treat this documentation branch as a source checkout.

## Product direction

Two input modes share one editorial pipeline:

1. **VOD mode** — analyze an existing Twitch VOD, build a Duration-First compilation and export selected ranges.
2. **Live Scout mode** — monitor one user-selected Twitch tab in a dedicated Playwright Chromium profile. Detect candidate moments cheaply from chat, audio and sampled video; after the stream, align candidates to the archived VOD and selectively download source ranges.

The product is intended for gaming, conversational streams, podcasts, reactions, reviews and other formats. Genre profiles tune signal weights, but the workflow remains universal.

## Current Live Scout behavior

- Playwright launches a persistent Chromium profile with the bundled Manifest V3 extension.
- `chrome.tabCapture` + Offscreen Document capture one explicitly selected Twitch tab while the user switches to other tabs/windows.
- During the live broadcast, no Whisper or LLM is required.
- Audio uses RMS/peak, speech-band energy, zero-crossing rate, heuristic speech-confidence and 16-band spectral fingerprints.
- Fingerprints are sent twice per second as normalized vectors; raw audio is not recorded.
- Chat is read from a user-selected OCR region; message deduplication, approximate usernames and repetition penalties reduce obvious over-counting.
- Video uses low-rate local frame-difference sampling.
- Candidate scores expose their chat, speech, loudness, visual and cross-signal components.
- Live event timeline and signal metrics refresh every four seconds while the Live Scout page is open.
- Latest signal state and audio fingerprints are persisted in SQLite.

## v0.17 synchronization

After the stream, the application chooses up to three separated 18-second windows from the live fingerprints. It searches for those windows in bounded VOD audio ranges around the initial timestamp/manual estimate. It does not download the full VOD for synchronization. Multiple matches produce a time map that can account for measured drift; a single match only refines a constant offset.

The search grid is 0.5 seconds, not a guarantee of 0.5-second source accuracy. Twitch HLS seeking and segment boundaries still require real-VOD validation. Sessions captured before v0.17 do not contain fingerprints and cannot use this refinement retroactively.

## Development principles

- Preserve the existing VOD workflow and checkpoints.
- Keep capture opt-in and limited to the exact tab selected by the user.
- Do not record the full six-hour source by default.
- ASR and LLM work must not starve capture.
- Distinguish detector confidence from editorial usefulness.
- Never claim real-world performance until tested on a real Windows machine and Twitch source.
- Work on feature branches; do not develop directly on main.

See `docs/architecture/live-scout.md`, `docs/architecture/live-signal-fusion.md`, `docs/v0.17-implementation-summary.md` and `docs/v0.17-qa.md`.
