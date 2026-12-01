# Twitch AI Clipper

Local-first Windows application for automatic Twitch VOD and livestream highlight discovery, long-form compilation and short-form clip export.

## Current runnable baseline

- **v0.16.2 Esports UI Extension Fix**
- Artifact: `Twitch_AI_Clipper_v0.16.2_Esports_UI_Extension_Fix.zip`
- Size: 274,759 bytes; 92 files.
- SHA-256: `40b517d201fda822533da70f221d7fa88a06da664a6a54a7aa9764d87b5b01a5`
- This is the latest runnable source archive confirmed as issued to the user.
- The archive is not imported into this GitHub repository. The repository currently tracks documentation only.

## v0.17 status

**Media Fingerprint Synchronization is a planned milestone, not a shipped release.**

The branch `feature/v0.17-media-fingerprint-sync` and PR #4 currently contain design and release-documentation work only. No v0.17 runnable ZIP has been confirmed as created or issued. Earlier references to a 97-file package, a ZIP checksum and 148 passing tests are not verified release facts and must not be used as evidence that v0.17 is implemented.

The next implementation must start from the v0.16.2 source archive, preserve the existing VOD workflow and Live Scout behavior, and add fingerprint synchronization with tests before a release is declared.

## Product direction

Two input modes share one editorial pipeline:

1. **VOD mode** — analyze an existing Twitch VOD, build a Duration-First compilation and export selected ranges.
2. **Live Scout mode** — monitor one user-selected Twitch tab in a dedicated Playwright Chromium profile. Detect candidate moments cheaply from chat, audio and sampled video; after the stream, align candidates to the archived VOD and selectively download source ranges.

The product is intended for gaming, conversational streams, podcasts, reactions, reviews and other formats. Genre profiles may tune signal weights, but the default workflow remains universal.

## v0.16 Live Scout baseline

- Playwright launches a persistent Chromium profile with the bundled Manifest V3 extension.
- `chrome.tabCapture` + Offscreen Document capture one explicitly selected Twitch tab while the user switches to other tabs/windows.
- Audio is sampled locally for RMS, peak, zero-crossing rate, broad speech-band energy and heuristic speech-confidence.
- The app uses adaptive loudness baselines, speech-density windows and uninterrupted speech-run detection.
- Chat OCR reads only a user-selected region; message count is kept separate from recognized usernames.
- Video uses low-rate local frame-difference sampling.
- Candidate scores expose chat, speech, loudness, visual and cross-signal components.
- Live event timeline and signal metrics refresh while the Live Scout page is open.
- No Whisper or LLM is required during the live broadcast; detailed transcription and semantic review are post-stream tasks.

## Planned v0.17 synchronization

The design proposes 16-band normalized audio fingerprints at 2 Hz, up to three separated 18-second sync anchors, bounded FFmpeg VOD audio windows, ambiguity rejection and a multi-anchor offset/drift map. The full VOD must not be downloaded just to synchronize timestamps.

The design is not implemented or validated yet. A 0.5-second search grid is not a guarantee of 0.5-second source accuracy. Real Twitch HLS seeking, CDN segment boundaries, long-session drift and target-Windows capture require explicit validation.

## Development principles

- Preserve the existing VOD workflow and its checkpoints.
- Keep capture opt-in and limited to the exact tab selected by the user.
- Do not record the full six-hour source by default.
- Keep capture and timestamp continuity ahead of optional OCR/ASR/LLM work.
- Distinguish detector confidence from editorial usefulness.
- Never claim real-world performance until tested on a real Windows machine and Twitch source.
- Work on feature branches; do not develop directly on `main`.

See `docs/architecture/live-scout.md`, `docs/architecture/live-signal-fusion.md` and `docs/architecture/media-fingerprint-sync.md`.
