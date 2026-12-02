# Twitch AI Clipper

Local-first Windows application for automatic Twitch VOD and livestream highlight discovery, long-form compilation and short-form clip export.

## Current runnable release

- **v0.22.0 Live Scout Operator Console**
- Artifact: `Twitch_AI_Clipper_v0.22.0_Live_Scout_Operator_Console.zip`
- Package: 128 files; 401,423 bytes.
- SHA-256: `47a748820ed62434d77ca99358311bd58c22ddd945cca226aeb000f7a8d1c7d6`
- **187/187 automated tests passed** in fourteen isolated groups.
- Python compileall, JavaScript syntax, HTML/CSS parsing and extension manifest validation passed.
- Interactive Chromium UI smoke and real Twitch/Windows capture remain manual validation items.

The ZIP is the full runnable source snapshot delivered for v0.22.0. This GitHub repository tracks architecture, release and QA documentation; application source files are packaged in the ZIP and are not mirrored individually here. See `docs/artifacts/v0.22-release.md`.

## v0.22 Live Scout Operator Console

- **Telemetry health:** armed / waiting / healthy / delayed / lost / stopped states, last-packet age and a visible warning when the heartbeat becomes stale.
- **Managed Chromium panel:** refreshes every 3 seconds and when it becomes visible; shows the selected Twitch tab, audio availability, chat-region selection and usable audio-fingerprint count.
- **Manual markers:** add a human-selected event with an optional note and 0–120 seconds of pre/post context (defaults 25/30 seconds).
- **M shortcut:** mark the current moment from the main Live Scout page, except when focus is inside a text/select/contenteditable control.
- **VOD Recovery:** manual markers are high-priority candidates independent of the automatic score. Their requested post-roll is retained and bounded by the archived VOD duration.
- No full-stream recording, live Whisper/LLM or CS2 game-event recognition was added.

## v0.21 Smart Reframing & Subtitle Studio

- Optional local OpenCV Haar face sampling on a local video. Default sampling interval is 2 seconds, capped at 1,800 samples.
- Smoothed face-follow keyframes and a suggested stable webcam rectangle; user confirmation is mandatory.
- Smart Crop FFmpeg filter with interpolated face coordinates and segment-relative timebase.
- Subtitle Studio edits SRT cue text/timing, saves sidecars and burns corrected captions into a separate MP4.
- Persistent exact-range ASR cache, max 5,000 entries, cleared when source is deleted.

## v0.20 Batch Creator baseline

- Split a local video or Twitch VOD by fixed duration or equal part count.
- Export one MP4 per segment with optional time range and overlap.
- 9:16 Center + Blur, Contain and Crop layouts.
- Manual Webcam Lift with crop selection, four corner positions and optional blur mask at original position.
- Local faster-whisper subtitles as SRT sidecar or burn-in.

## Accuracy and scope boundaries

- Live Scout health confirms telemetry freshness, not editorial quality of a candidate.
- Manual markers store timestamps and notes only; they do not record video. A saved Twitch VOD is required for later media recovery.
- The server still interrupts a session after 90 seconds without telemetry; the UI warns earlier.
- Real Twitch tabCapture, eight-hour VOD throughput, HLS seek precision and synchronization accuracy require validation on the target Windows PC.
- Haar Cascade remains a lightweight face detector and does not interpret CS2 HUD, killfeed or game events.
- ASR cache is exact-range only; changed clip boundaries produce new entries.

## Product direction

Two input modes share one editorial pipeline:

1. **VOD mode** — analyze an existing Twitch VOD, build a Duration-First compilation and export selected ranges.
2. **Live Scout mode** — monitor one user-selected Twitch tab in a dedicated Playwright Chromium profile. Detect candidate moments cheaply from chat, audio and sampled video; after the stream, align candidates to the archived VOD and selectively download source ranges.

See `docs/roadmap.md`, `docs/architecture/live-scout.md`, `docs/architecture/managed-tab-capture.md`, `docs/architecture/media-fingerprint-sync.md`, `docs/architecture/live-scout-operator-console.md`, `docs/v0.22-implementation-summary.md` and `docs/v0.22-qa.md`.
