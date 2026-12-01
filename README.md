# Twitch AI Clipper

Local-first Windows application for automatic Twitch VOD and livestream highlight discovery, long-form compilation and short-form clip export.

## Current runnable release

- **v0.20.0 Batch Creator Studio**
- Artifact: Twitch_AI_Clipper_v0.20.0_Batch_Creator_Studio.zip
- Package: 113 files; 370,190 bytes.
- SHA-256: 79f51440730f4989593457f71d892d0c6b80f475a00658b16cd151ef5b5bae6a
- **168/168 automated tests passed** in thirteen isolated groups.
- Python compile, JavaScript syntax, HTML/CSS parsing and real FFmpeg layout/webcam/subtitle render passed.
- Interactive Chromium UI smoke was blocked by the execution environment (ERR_BLOCKED_BY_ADMINISTRATOR); manual Windows verification remains required.

The ZIP is the full runnable source snapshot delivered for v0.20.0. This GitHub branch tracks architecture, release and QA documentation; application source files are packaged in the ZIP and are not mirrored individually in this repository. See docs/artifacts/v0.20-release.md.

## v0.20 Batch Creator Studio

This iteration prioritizes mass production and short turnaround over CS2 event recognition.

- **Segment Cutter:** split a local video or Twitch VOD by fixed duration or equal part count; optional time range and shared overlap.
- **Batch output:** one MP4 per segment, plus segments.json and per-file technical reports.
- **9:16 layouts:** Center + Blur preserves the full 16:9 frame in the center and fills the remaining canvas with a blurred background; Contain and Crop are also available.
- **Webcam Lift:** manually select a webcam rectangle on the local source preview, mask the original position with blur and place the webcam as a separate layer in one of four corners.
- **Local subtitles:** faster-whisper generates an SRT sidecar or burns captions into MP4 using FFmpeg/libass. No ASR runs when subtitles are disabled.
- **Quick Export:** selected Shorts also support Blur/Contain/Crop and optional local subtitles.
- **Creator Studio UI:** separate Batch Creator page with visual split/layout cards, source preview, vertical composition preview and preflight part-count summary.

## Accuracy and scope boundaries

- Webcam relocation is manual and uses one static rectangle per export. It does not reconstruct the background hidden behind the embedded webcam; the original area is blurred.
- Automatic face/object tracking and dynamic Smart Reframing are not included yet.
- Radar remains acoustic-only; Candidate Refinement adds ASR and still frames, not CS2 game-state understanding.
- No killfeed, score, ace, clutch or comeback recognition in this release.
- Remote Twitch cuts depend on HLS seek/keyframe behavior. A local file is preferable for exact equal boundaries and webcam selection.
- Real Windows throughput, faster-whisper runtime and real Twitch VOD seek precision still need a user-side smoke test.

## Product direction

Two input modes share one editorial pipeline:

1. **VOD mode** — analyze an existing Twitch VOD, build a Duration-First compilation and export selected ranges.
2. **Live Scout mode** — monitor one user-selected Twitch tab in a dedicated Playwright Chromium profile. Detect candidate moments cheaply from chat, audio and sampled video; after the stream, align candidates to the archived VOD and selectively download source ranges.

The product is intended for gaming, conversational streams, podcasts, reactions, reviews and other formats. Genre profiles tune signal weights, but the workflow remains universal.

## v0.18 Quick Scan baseline

- Scan the full VOD or an absolute HH:MM:SS time range.
- Radar performs bounded streaming audio analysis without Whisper.
- Deep Scan adds faster-whisper speech recognition to the selected range.
- Partial range rescans preserve candidates and editorial decisions outside the scanned interval.
- Candidate Browser provides timestamps, signal breakdown, real Twitch VOD preview, top-10 non-overlapping selection and editable cut boundaries.
- Quick Export downloads only selected HQ ranges and renders separate MP4s, default 9:16.
- Creator Studio uses a guided four-step workflow, session progress, a 10-clip mission counter and a VOD-scaled candidate map.

## v0.19 Candidate Refinement baseline

- Candidate-focused Deep Scan checks only 1–20 selected candidates with bounded pre/post context.
- Nearby ASR windows merge; one candidate is capped at 180 seconds and merged ASR windows at 40 minutes per job.
- Candidate transcripts and speech density are stored without changing Radar score or candidate ID.
- Three actual frames are extracted from a short low-resolution preview section.
- Candidate Browser shows transcripts and frame strips.

## v0.17 Media Fingerprint Synchronization

- Extension computes a 16-band normalized log-spectral descriptor twice per second from selected Twitch-tab audio.
- Only compact vectors and RMS quality are stored in SQLite; raw audio is never persisted.
- Up to three separated 18-second live windows become sync anchors.
- FFmpeg decodes bounded audio windows around the coarse timestamp/manual estimate.
- Multi-anchor matching estimates offset and drift; recovery ranges use anchor interpolation/extrapolation.
- Background job supports progress, cancellation and retry/resume.

## Development principles

- Preserve the existing VOD workflow and checkpoints.
- Keep capture opt-in and limited to the exact tab selected by the user.
- Do not record the full source by default.
- ASR and LLM work must not starve capture.
- Distinguish detector confidence from editorial usefulness.
- Never claim real-world performance until tested on a real Windows machine and Twitch source.
- Work on feature branches; do not develop directly on main.

See docs/architecture/live-scout.md, docs/architecture/live-signal-fusion.md, docs/architecture/media-fingerprint-sync.md, docs/architecture/quick-scan.md, docs/architecture/candidate-refinement.md, docs/architecture/batch-creator.md, docs/v0.20-implementation-summary.md, docs/v0.20-qa.md and docs/artifacts/v0.20-release.md.
