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

## v0.13–v0.17 — Live Scout and synchronization
- User-selected source capture with lightweight audio/chat/frame signals.
- Managed Playwright Chromium profile and selected-tab capture.
- Live-to-VOD recovery and bounded multi-anchor media fingerprint synchronization.
- No Whisper/LLM during live capture; full-stream recording is not required.

## v0.18 — Quick Scan & Creator Studio
- Full VOD or absolute range scan; Radar without Whisper, Deep Scan with faster-whisper.
- Partial rescan merge, candidate browser, real Twitch preview, top-10 non-overlapping selection and Quick Export.
- 150/150 automated tests in eleven isolated groups.

## v0.19 — Candidate Refinement
- Deep Scan only selected candidates, with bounded context and merged windows.
- Preserve candidate IDs and original Radar score.
- Three actual still frames per selected candidate.
- Transcript, speech density and frame strips in Candidate Browser.
- 157/157 automated tests in twelve isolated groups.

## v0.20 — Batch Creator Studio
- Segment Cutter splits local videos or Twitch VOD by duration or equal count, supports time range and overlap.
- Each segment becomes a separate MP4 with segments.json and technical report.
- 9:16 Center + Blur, Contain and Crop layouts.
- Manual Webcam Lift with crop selection, four corner positions and optional blur mask at original position.
- Local faster-whisper subtitles as SRT sidecar or burn-in.
- Dedicated Batch Creator UI with live local preview and part-count summary.
- 168/168 automated tests in thirteen isolated groups.

## v0.21 — Smart Reframing & Subtitle Studio
- Optional local OpenCV Haar face scan, default 2-second sample interval, max 1,800 samples.
- Smoothed face-follow keyframes and a suggested stable webcam crop; user confirmation is mandatory.
- Smart Crop FFmpeg filter with interpolated face coordinates and segment-relative timebase.
- Subtitle Studio edits SRT cue text/timing, saves sidecars and burns corrected captions into a separate MP4.
- Persistent exact-range ASR cache, max 5,000 entries, cleared when source is deleted.
- 182/182 automated tests in fourteen isolated groups.

## v0.22 — Live Scout Operator Console (implemented in runnable archive)
- Telemetry freshness health: armed / waiting / healthy / delayed / lost, last-packet age and visible early warning.
- Managed Chromium control panel refreshes every 3 seconds and when it becomes visible; exposes audio/chat/fingerprint status.
- Manual markers with optional note and configurable 0–120-second pre/post context; defaults 25/30 seconds.
- M shortcut on the main Live Scout page, ignored inside input controls.
- Manual markers are high-priority VOD Recovery candidates independent of automatic score; requested post-roll is retained and clamped to VOD duration.
- Existing no-full-stream-recording policy and no-live-ASR policy are preserved.
- **187/187 automated tests passed** in fourteen isolated groups.

Runnable artifact: `Twitch_AI_Clipper_v0.22.0_Live_Scout_Operator_Console.zip`. Checksum and QA details are in `docs/artifacts/v0.22-release.md`.

Not verified on real Twitch/Windows:
- Interactive Chromium UI smoke.
- Multi-hour real Twitch tabCapture and audio output.
- Eight-hour VOD throughput and HLS seek precision.
- Drift/offset accuracy on a real archived broadcast.

## v0.23 — Creator Presets & Subtitle Workflow (planned)
- Saved export presets per creator/source: aspect, layout, webcam geometry, subtitle style and position.
- Apply one preset to many selected segments without repeating setup.
- Subtitle cue splitting/merging and keyboard shortcuts; better timing nudging.
- Extend ASR cache to candidate refinement and safe reuse across overlapping ranges.
- Better local preview of safe areas and subtitle line breaks.

## v0.24 — Faster Production Pipeline (planned)
- Separate low-cost proxy generation from final HQ render.
- Bounded parallel export workers with CPU/RAM limits; no parallel Whisper model copies by default.
- Reuse one ASR pass for adjacent batch segments where it is cheaper than per-segment decode.
- Export resume and retry failed segments without redoing completed ones.
- Progress report with download, ASR, layout, encode and QA timings.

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
