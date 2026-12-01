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
- Live Scout UI refreshes its event timeline while open.
- v0.16.2 is the latest confirmed runnable archive; its extension UI/panel fix is included in that package.

## v0.17 — Media Fingerprint Synchronization (planned; not shipped)

Goal: improve Live-to-VOD time alignment without downloading the full VOD or recording raw audio.

Planned implementation:
- Extension computes a 16-band normalized log-spectral descriptor twice per second from the selected tab audio.
- Store only compact vectors and an audio-quality value; do not persist raw audio or full-stream recordings.
- Select up to three separated 18-second live windows as synchronization anchors.
- Decode bounded VOD audio windows around the coarse timestamp/manual estimate with FFmpeg.
- Combine spectral similarity and spectral-change similarity; reject ambiguous and low-variation matches.
- Estimate offset and drift from multiple anchors, reject outliers and map recovery ranges piecewise.
- Expose background-job progress/cancellation and a ±60/120/180/300-second search radius.
- Preserve the existing wall-clock/manual alignment if fingerprint matching fails.

Status:
- Architecture and acceptance criteria are documented.
- Runnable implementation has not been confirmed.
- No v0.17 test run or release artifact has been verified.
- Real Twitch HLS seeking and target-Windows capture remain future validation gates.

## Quality gates
- No claim of live capture reliability until tested with a real Twitch stream and Windows machine.
- No claim of selective-download savings until byte counts are measured against a full VOD download.
- No claim of exact sync until selected sections are checked against known event anchors.
- Optimize candidate recall first, then reduce false positives without losing calm monologues.
- Run the VOD regression suite after every feature milestone.
