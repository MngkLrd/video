# Twitch AI Clipper

Local-first Windows application for automatic Twitch VOD and livestream highlight discovery, long-form compilation and short-form clip export.

## Current runnable release

- **v0.18.0 Quick Scan & Creator Studio**
- Artifact: `Twitch_AI_Clipper_v0.18.0_Quick_Scan_Creator_Studio.zip`
- Package: 100 files; 321,045 bytes.
- SHA-256: `e7fdf0bea3ec54e461f529862a97bb0b317bdd5660b30065458dab7b1c2c44ce`
- **150/150 automated tests passed** in eleven isolated groups.
- Python compile, JavaScript syntax, HTML/CSS parsing, Chromium UI smoke with mocked API and ZIP integrity passed.

The ZIP is the full runnable source snapshot delivered for v0.18.0. This GitHub branch tracks architecture, release and QA documentation; the application source files are packaged in the ZIP and are not yet mirrored individually in this repository. See `docs/artifacts/v0.18-release.md`.

## v0.18 Quick Scan & Creator Studio

- Paste a Twitch VOD or select one from the media library.
- Scan the full VOD or an absolute `HH:MM:SS` time range.
- **Radar** performs a lightweight streaming audio scan without Whisper.
- **Deep Scan** adds faster-whisper speech recognition to the selected range.
- Candidate Browser shows timestamps, duration, signal breakdown and transcript/reason when available.
- The preview opens the real Twitch VOD at the candidate timestamp; it does not use fake screenshot thumbnails.
- Select individual candidates or the ten highest-ranked non-overlapping moments; adjust start/end boundaries.
- Quick Export downloads only selected HQ sections and creates a separate MP4 for each candidate (default 9:16).
- Partial range rescans replace candidates inside the scanned interval while preserving candidates and review decisions outside it.
- Creator Studio reduces primary navigation, introduces a guided four-step workflow, session progress, a 10-clip mission counter and a time-scaled candidate map.

**Accuracy boundary:** Radar is an acoustic pre-filter, not CS2 event recognition. Deep Scan recognizes speech but does not perform computer vision. Scores describe signal strength, not editorial quality. Real Twitch HLS seek accuracy and eight-hour Windows performance still require a real-stream test.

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

See `docs/architecture/live-scout.md`, `docs/architecture/live-signal-fusion.md`, `docs/architecture/media-fingerprint-sync.md`, `docs/architecture/quick-scan.md`, `docs/v0.18-implementation-summary.md`, `docs/v0.18-qa.md` and `docs/artifacts/v0.18-release.md`.
