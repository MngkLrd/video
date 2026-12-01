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
- v0.16.2 added the managed Chromium control panel and extension UI fixes.

## v0.17 — Media Fingerprint Synchronization (implemented in runnable archive)
- Extension computes a 16-band normalized log-spectral descriptor twice per second from selected Twitch-tab audio.
- Only compact vectors and RMS quality are stored in SQLite; no raw audio or full-stream recording is persisted.
- Selects up to three separated 18-second live windows as synchronization anchors.
- Decodes bounded VOD audio windows around the coarse timestamp/manual estimate with FFmpeg.
- Combines spectral similarity and spectral-change similarity; rejects ambiguous and low-variation matches.
- Estimates offset and drift from multiple anchors, rejects outliers and maps recovery ranges piecewise.
- Exposes background-job progress/cancellation and a ±60/120/180/300-second search radius.
- Preserves the existing wall-clock/manual alignment if fingerprint matching fails.
- **144/144 automated tests passed** in ten isolated groups.

Runnable artifact: `Twitch_AI_Clipper_v0.17.0_Media_Fingerprint_Sync.zip`. Package checksum and QA details are in `docs/artifacts/v0.17-release.md`.

## v0.18 — Quick Scan & Creator Studio (implemented in runnable archive)
- Quick Scan supports a full Twitch VOD or an absolute start/end range.
- Radar performs bounded streaming audio analysis without Whisper; Deep Scan adds faster-whisper transcription for the selected range.
- Partial rescans merge into the existing candidate ledger, replacing the scanned interval while preserving candidates and decisions outside it.
- Candidate Browser exposes timecodes, duration, signal breakdown, transcript/reason and a real Twitch VOD preview at the candidate time.
- Top-10 selection avoids heavily overlapping moments; users can select individual candidates and edit cut boundaries.
- Quick Export downloads only selected HQ ranges and renders separate MP4s, default 9:16, with technical verification and an audit record.
- Creator Studio adds a guided four-step workflow, reduced primary navigation, visual Radar/Deep modes, a VOD-scaled candidate timeline and a 10-clip mission counter.
- **150/150 automated tests passed** in eleven isolated groups.

Runnable artifact: `Twitch_AI_Clipper_v0.18.0_Quick_Scan_Creator_Studio.zip`. Package checksum and QA details are in `docs/artifacts/v0.18-release.md`.

## v0.19 — Candidate Refinement & Creator Studio (implemented in runnable archive)
- New `candidate_refine` background job and `POST /api/jobs/refine-candidates` endpoint accept 1–20 candidate IDs belonging to the selected VOD.
- Bounded ASR windows use 8 seconds of pre-context and 12 seconds of post-context; nearby windows merge to avoid duplicate decoding.
- A candidate is limited to 180 seconds; one job is limited to 40 minutes of merged ASR windows.
- Candidate transcripts, word counts and speech density are persisted without changing candidate ID or original Radar score.
- Each selected candidate downloads only a short low-quality preview section and extracts three real JPEG frames; frame cache is local and removed with its source.
- Creator Studio adds the **Check selected** action, progress reporting and frame strips in Candidate Browser.
- **157/157 automated tests passed** in twelve isolated groups.

Runnable artifact: `Twitch_AI_Clipper_v0.19.0_Candidate_Refinement.zip`. Package checksum and QA details are in `docs/artifacts/v0.19-release.md`.

Not verified on real Twitch/Windows:
- Twitch HLS seek boundaries and exact downloaded clip start/end.
- Radar/Deep throughput on an eight-hour VOD on the target Windows PC.
- Real faster-whisper inference on selected windows on the target PC.
- Twitch preview section availability and accuracy for each selected candidate.
- CS2 killfeed/score/ace/clutch/comeback recognition.
- Interactive browser smoke; this environment blocked Chromium local/file navigation.

## v0.20 — Editorial Quality & Game Event Signals (planned)
- Compare candidate diversity and story completeness, not just acoustic score.
- Add optional frame sampling over a candidate's full context window.
- Investigate CS2-specific OCR/CV signals as an independent evidence layer.
- Add subtitle generation and safe-area-aware vertical layouts after the candidate selection/refinement pipeline is stable.

## Quality gates
- No claim of live capture reliability until tested with a real Twitch stream and Windows machine.
- No claim of selective-download savings until byte counts are measured against a full VOD download.
- No claim of exact sync until selected sections are checked against known event anchors.
- Optimize candidate recall first, then reduce false positives without losing calm monologues.
- Run the VOD regression suite after every feature milestone.
