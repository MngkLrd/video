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
- Download only selected ranges with yt-dlp --download-sections.
- Concatenate sections with FFmpeg and register a new local source.
- Real Twitch metadata/section-download seek accuracy remains unverified.

## v0.15 — Managed Tab Capture
- Launch a dedicated persistent Playwright Chromium profile with the bundled MV3 extension.
- Capture one explicitly selected Twitch tab using chrome.tabCapture + Offscreen Document.
- Keep capture active while the user switches to other tabs/windows.
- Route captured tab audio back to speakers.
- Select a chat OCR region on the Twitch tab.
- Protect extension-to-local-app API calls with a per-install token and fixed extension origin.
- Real Windows tabCapture/audio smoke test remains pending.

## v0.16 — Live Intelligence
- Browser sends continuous heuristic speech_confidence rather than only a boolean speech flag.
- Server applies speech-state hysteresis and computes 15/30/60-second speech density plus uninterrupted speech duration.
- Adaptive loudness baseline uses recent median and MAD; startup warm-up suppresses false loudness spikes.
- Chat analysis distinguishes OCR message count from actual recognized usernames; repeated-message ratio and user coverage affect burst confidence.
- Candidate score is decomposed into chat, speech, loudness, visual, cross-signal and profile components.
- Calm long monologues remain candidates without chat or loudness spikes.
- Event evidence retains peaks and a short score observation history.
- Latest signal state is persisted in SQLite.
- Live Scout UI refreshes its event timeline every four seconds while open.

## v0.17 — Media Fingerprint Synchronization (implemented in packaged artifact)

- Extension computes a 16-band normalized log-spectral descriptor twice per second from the selected tab audio.
- Only compact vectors and an audio-level quality value are stored in SQLite; no raw audio or full-stream recording is persisted.
- After the stream, up to three separated 18-second live windows are selected as anchors.
- FFmpeg decodes only bounded audio windows around the coarse VOD estimate; the full VOD is not downloaded for synchronization.
- The matcher combines spectral cosine similarity and spectral-change similarity, applies an ambiguity margin and rejects low-variation audio such as a steady tone.
- A robust multi-anchor fit estimates offset and drift; outliers are discarded.
- Recovery ranges use anchor interpolation/extrapolation rather than a single constant offset.
- A background job exposes progress and cancellation; failed matching leaves the previous wall-clock/manual alignment intact.
- UI offers ±60/120/180/300-second search radii and shows anchor count, score, uncertainty and drift.
- **148 automated tests passed in nine isolated groups.**

Not verified:
- Real Twitch HLS seek accuracy, CDN segment boundaries and six-hour live-player drift.
- Actual background tab capture/audio on the target Windows/Chromium machine.
- Near-frame-accurate synchronization on real broadcasts.

## Quality gates
- No claim of live capture reliability until tested with a real Twitch stream and Windows machine.
- No claim of selective-download savings until byte counts are measured against a full VOD download.
- No claim of exact sync until selected sections are checked against known event anchors.
- Optimize candidate recall first, then reduce false positives without losing calm monologues.
- Run the VOD regression suite after every feature milestone.
