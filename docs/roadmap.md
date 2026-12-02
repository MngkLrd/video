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
- Segment Cutter splits local videos or Twitch VOD by fixed duration or equal count, supports time range and overlap.
- Each segment becomes a separate MP4 with manifest and technical report.
- 9:16 Center + Blur, Contain and Crop layouts.
- Manual Webcam Lift with crop selection, four corner positions and optional blur mask at original position.
- Local faster-whisper subtitles as SRT sidecar or burn-in.
- 168/168 automated tests in thirteen isolated groups.

## v0.21 — Smart Reframing & Subtitle Studio
- Optional local OpenCV Haar face scan and face-follow keyframes.
- Subtitle Studio edits SRT cue text/timing, saves sidecars and burns corrected captions into a separate MP4.
- Persistent exact-range ASR cache.
- 182/182 automated tests in fourteen isolated groups.

## v0.22 — Live Scout Operator Console
- Telemetry freshness health, last-packet age and visible early warning.
- Managed Chromium health panel.
- Manual markers with optional note and 0–120-second pre/post context.
- M shortcut and high-priority VOD Recovery markers.
- 187/187 automated tests in fourteen isolated groups.

## v0.23 — Windows Launcher & Managed Runtime (implemented in runnable archive)
- Self-extracting Windows x64 Launcher embeds the app ZIP and setup scripts.
- Private Python runtime, per-version venv, base dependencies and optional component manager.
- Separate app install root and user workspace.
- GitHub Releases updater with SHA-256, safe extraction, staged version install and rollback.
- SQLite snapshots before update and restore on rollback; legacy user_data import.
- Start Menu shortcut and local FFmpeg 2h/8h benchmark.
- **193/193 automated tests passed** in fifteen isolated groups.

Runnable artifacts and checksums are recorded in `docs/artifacts/v0.23-release.md`.

Not verified on target Windows:
- PowerShell UI and actual Launcher.exe execution.
- Python installer, winget FFmpeg and Playwright install.
- GitHub Release update/rollback cycle; release assets are not published yet.
- Real 2-hour and 8-hour Twitch VOD throughput.

## v0.24 — Creator Finishing Tools (next)
- Optional mirror of the full composition, including Webcam Lift.
- Neutral-gray finishing veil from 0–10%, default 0%.
- Batch Creator preview and Quick Export controls.
- Burn-in subtitles remain readable because they are applied after visual effects.

## P2/P3 — later
- Creator presets and batch apply.
- Faster production pipeline: bounded parallel exports, shared ASR, resume/retry.
- Diversity Engine: select different moments instead of similar clips.
- CS2 killfeed/score/ace/clutch/comeback recognition.

Game-event CV does not block the mass-production workflow and is deliberately not a P0/P1 dependency.

## Quality gates
- No claim of live capture reliability until tested with a real Twitch stream and Windows machine.
- No claim of selective-download savings until byte counts are measured against a full VOD download.
- No claim of exact remote clip boundaries until checked against known event anchors on real Twitch VODs.
- Optimize candidate recall first, then reduce false positives without losing calm monologues.
- Run the VOD regression suite after every feature milestone.
