# Twitch AI Clipper

Local-first Windows application for automatic Twitch VOD and livestream highlight discovery, long-form compilation and short-form clip export.

## Current runnable release

- **v0.19.0 Candidate Refinement & Creator Studio**
- Artifact: `Twitch_AI_Clipper_v0.19.0_Candidate_Refinement.zip`
- Package: 103 files; 339,784 bytes.
- SHA-256: `8c25da7191a62dd6b4a15c8a30a9808fd4c9fa65d02f81d05c9897bc39b4feae`
- **157/157 automated tests passed** in twelve isolated groups.
- Python compile, JavaScript syntax, HTML/CSS parsing and ZIP integrity passed.
- Interactive Chromium UI smoke was blocked by the execution environment's browser policy; Windows UI verification remains required.

The ZIP is the full runnable source snapshot delivered for v0.19.0. This GitHub repository tracks architecture, release and QA documentation; application source files are packaged in the ZIP and are not mirrored individually here. See `docs/artifacts/v0.19-release.md`.

## v0.19 Candidate Refinement

- Radar finds candidate moments in a full Twitch VOD or a selected absolute time range without Whisper.
- Select 1–20 candidates and run **Candidate Refinement** instead of re-running ASR over the entire VOD.
- Bounded faster-whisper windows include 8 seconds before and 12 seconds after each candidate; nearby windows are merged to avoid duplicate audio decoding.
- Each candidate is limited to 180 seconds; total merged ASR windows are limited to 40 minutes per job.
- A short low-quality Twitch preview section is downloaded for each selected candidate and three real frames are extracted.
- Candidate Browser displays transcript, speech density and frame strips. Original Radar score and candidate ID are preserved; ASR does not silently inflate the score.
- Quick Export downloads only selected HQ sections and creates a separate MP4 per candidate.

**Accuracy boundary:** Radar is acoustic-only. Candidate Refinement adds ASR and still-frame evidence, not game-state understanding. It does not recognize killfeed, score, aces, clutches or comebacks. Real Twitch HLS seek and eight-hour Windows throughput remain unverified.

## v0.18 Quick Scan baseline

- Scan the full VOD or an absolute `HH:MM:SS` time range.
- Radar performs bounded streaming audio analysis without Whisper.
- Deep Scan adds faster-whisper speech recognition to the selected range.
- Partial range rescans preserve candidates and editorial decisions outside the scanned interval.
- Candidate Browser provides timestamps, signal breakdown, real Twitch VOD preview, top-10 non-overlapping selection and editable cut boundaries.
- Quick Export downloads only selected HQ ranges and renders separate MP4s, default 9:16.
- Creator Studio uses a guided four-step workflow, session progress, a 10-clip mission counter and a VOD-scaled candidate map.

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

## Development principles

- Preserve the existing VOD workflow and checkpoints.
- Keep capture opt-in and limited to the exact tab selected by the user.
- Do not record the full six-hour source by default.
- ASR and LLM work must not starve capture.
- Distinguish detector confidence from editorial usefulness.
- Never claim real-world performance until tested on a real Windows machine and Twitch source.
- Work on feature branches; do not develop directly on main.

See `docs/architecture/live-scout.md`, `docs/architecture/live-signal-fusion.md`, `docs/architecture/media-fingerprint-sync.md`, `docs/architecture/quick-scan.md`, `docs/architecture/candidate-refinement.md`, `docs/v0.19-implementation-summary.md`, `docs/v0.19-qa.md` and `docs/artifacts/v0.19-release.md`.
