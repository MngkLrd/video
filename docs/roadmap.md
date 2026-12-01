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
- Playwright launches a persistent Chromium profile with the bundled MV3 extension.
- chrome.tabCapture + Offscreen Document capture one explicitly selected Twitch tab while the user switches to other tabs/windows.
- Capture is limited to Twitch and protected by a per-install token and fixed extension origin.
- Real Windows tabCapture/audio smoke test remains pending.

## v0.16 — Live Intelligence
- Speech confidence, adaptive loudness baseline, speech-density windows and uninterrupted speech duration.
- Chat activity, recognized usernames and repeated-message ratio.
- Candidate score exposes chat, speech, loudness, visual, cross-signal and profile components.
- Calm long monologues remain candidates without chat or loudness spikes.
- Event evidence and latest signal state are persisted.

## v0.17 — Media Fingerprint Synchronization
- 16-band normalized log-spectral descriptors at 2 Hz; no raw audio persistence.
- Up to three separated 18-second anchors.
- Bounded FFmpeg VOD audio-window decode.
- Spectral + spectral-change matching, ambiguity rejection and multi-anchor drift fitting.
- Progress, cancellation, retry/resume and piecewise live-to-VOD map.

## v0.18 — Quick Scan & Creator Studio
- Full VOD or absolute time-range scan.
- Radar without Whisper; Deep Scan with faster-whisper.
- Partial rescan merge preserves candidates and review decisions outside the scanned interval.
- Candidate Browser with real VOD preview, signal breakdown, top-10 non-overlapping selection and editable boundaries.
- Quick Export creates separate MP4s.

## v0.19 — Candidate Refinement
- Deep Scan only selected candidates, with bounded context and merged windows.
- Preserve candidate IDs and original Radar score.
- Three actual still frames per selected candidate.
- Transcript, speech density and frame strips in Candidate Browser.

## v0.20 — Batch Creator Studio (implemented in runnable archive)
- Segment Cutter splits local videos or Twitch VOD by duration or equal count, supports time range and overlap.
- Each segment becomes a separate MP4 with segments.json and technical report.
- 9:16 Center + Blur, Contain and Crop layouts.
- Manual Webcam Lift with crop selection, four corner positions and optional blur mask at original position.
- Local faster-whisper subtitles as SRT sidecar or burn-in.
- Quick Export gains Blur and subtitle options.
- Dedicated Batch Creator UI with live local preview, output canvas preview and part-count summary.
- **168/168 automated tests passed** in thirteen isolated groups.

Runnable artifact: Twitch_AI_Clipper_v0.20.0_Batch_Creator_Studio.zip. Package checksum and QA details are in docs/artifacts/v0.20-release.md.

Not verified on real Twitch/Windows:
- Interactive UI behavior (Chromium navigation was blocked in the build environment).
- Real faster-whisper runtime and transcription quality.
- Twitch HLS seek precision for remote segment boundaries.
- One-hour source throughput on the target Windows PC.

## v0.21 — Smart Reframing & Subtitle Studio (next priority)
- Automatic face/object tracking and dynamic webcam positioning.
- Keyframed webcam movement for long segments.
- Safe-area-aware reframing for vertical gameplay, preserving HUD and important image regions.
- Subtitle preview/editor, timing correction, positioning and style controls.
- ASR cache to avoid repeating Whisper on re-export.
- Apply saved composition/subtitle presets to multiple exports.

## v0.22 — Mass Export & Preset Library
- Saved channel/creator profiles.
- Batch queue across multiple sources.
- Re-export selected files without repeating ASR.
- Automatic naming/folder templates and disk-space preflight.

## P2/P3 — later
- Diversity Engine: select different moments instead of similar clips.
- CS2 killfeed/score/ace/clutch/comeback recognition.
- Semantic linking of several rounds into one story.

Game-event CV does not block the mass-production workflow and is deliberately not a P0/P1 dependency.

## Quality gates
- No claim of live capture reliability until tested with a real Twitch stream and Windows machine.
- No claim of selective-download savings until byte counts are measured against a full VOD download.
- No claim of exact remote clip boundaries until checked against known event anchors on real Twitch VODs.
- Optimize candidate recall first, then reduce false positives without losing calm monologues.
- Run the VOD regression suite after every feature milestone.
