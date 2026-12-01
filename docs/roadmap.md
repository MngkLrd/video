# Product roadmap

## v0.11 — Progressive Discovery

- Stream audio from a Twitch VOD without downloading the full MP4.
- Whisper processes bounded audio blocks.
- Preliminary heuristic candidates and a draft Duration-First plan appear while scanning.
- Global take correlation, optional Ollama review and final assembly remain post-scan.

## v0.12 — Progressive Semantic Review architecture

- Defined durable candidate/event model, context maturation and bounded semantic queue.
- Specified idempotent review cache and resource scheduler.
- Full progressive Ollama implementation remains a separate source-code milestone; do not treat architecture notes as proof it shipped.

## v0.13 — Live Scout MVP

- User-selected source capture.
- Lightweight audio and speech-like activity.
- OCR chat-region sampling and deduplication.
- Low-rate local video sampling.
- SQLite candidate timeline.
- No Whisper/LLM during live capture.

## v0.14 — Live-to-VOD Recovery

- Attach the archived Twitch VOD to a stopped Live Scout session.
- Estimate capture-to-VOD offset from Twitch VOD timestamp and configurable player delay.
- Allow a manual offset when metadata estimate is unavailable or inaccurate.
- Merge, rank and budget candidate ranges.
- Download only selected ranges with yt-dlp `--download-sections`.
- Concatenate sections with FFmpeg and register a new local source.
- Real Twitch metadata/section-download seek accuracy remains unverified.

## v0.15 — Managed Tab Capture

- Launch a dedicated persistent Playwright Chromium profile with the bundled MV3 extension.
- Capture one explicitly selected Twitch tab using `chrome.tabCapture` + Offscreen Document.
- Keep capture active while the user switches to other tabs/windows.
- Route captured tab audio back to speakers.
- Select a chat OCR region on the Twitch tab.
- Protect extension-to-local-app API calls with a per-install token and fixed extension origin.
- Real Windows tabCapture/audio smoke test remains pending.

## v0.16 — Live Intelligence (implemented in packaged artifact)

Goal: improve candidate quality using inexpensive, explainable signals and expose the timeline while the stream is running.

- Browser sends continuous heuristic `speech_confidence` rather than only a boolean speech flag.
- Server applies speech-state hysteresis and computes 15/30/60-second speech density plus uninterrupted speech duration.
- Adaptive loudness baseline uses recent median and MAD; startup warm-up suppresses false loudness spikes.
- Chat analysis distinguishes OCR message count from actual recognized usernames; repeated-message ratio and user coverage affect burst confidence.
- Candidate score is decomposed into chat, speech, loudness, visual, cross-signal and profile components.
- Calm long monologues remain candidates without chat or loudness spikes.
- A single loud transient or visual change remains weak evidence.
- Event evidence retains peaks and a short score observation history.
- Latest signal state is persisted in SQLite.
- Live Scout UI refreshes its event timeline every four seconds while open and exposes speech density, chat rate, loudness ratio and signal coincidence.
- **129 automated tests passed in six isolated groups.**

Not verified:
- Real-world candidate precision/recall on labeled Twitch streams.
- Real Windows/Chrome background capture, audio passthrough and OCR quality.
- The heuristic speech-confidence score is not a trained VAD or transcription model.

## v0.17 — Media Fingerprint Synchronization

Goal: replace approximate wall-clock alignment with a confidence-rated mapping between live capture time and the archived VOD.

- Generate compact audio fingerprints/landmarks from captured live audio and selected VOD sections.
- Match multiple anchors across the session.
- Estimate offset, drift and discontinuities; do not assume one constant offset if the stream or capture stalls.
- Store mapping segments with confidence and residual error.
- Refuse automatic range recovery when alignment confidence is too low; request a manual anchor/offset.
- Validate on real Twitch VODs using known event markers before claiming frame-accurate or near-frame-accurate sync.

## Quality gates

- No claim of live capture reliability until tested with a real Twitch stream and Windows machine.
- No claim of selective-download savings until byte counts are measured against a full VOD download.
- No claim of exact sync until selected sections are checked against known event anchors.
- Optimize candidate recall first, then reduce false positives without losing calm monologues.
- Run the VOD regression suite after every feature milestone.
