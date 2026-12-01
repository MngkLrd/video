# Product roadmap

## v0.11 — Progressive Discovery (packaged baseline)

- Stream audio from a Twitch VOD without downloading the full MP4.
- Whisper processes bounded audio blocks.
- Preliminary heuristic candidates and a draft Duration-First plan appear while scanning.
- Global take correlation, optional Ollama review and final assembly remain post-scan.
- The packaged QA report records 98 tests passed in groups; real six-hour Twitch/Windows performance remains unverified.

## v0.12 — Progressive Semantic Review

Goal: remove the post-scan semantic-review bottleneck without starving ASR.

- Candidate/event store with stable IDs and idempotent updates.
- Incremental candidate creation and context-window maturation.
- Bounded asynchronous Ollama review queue.
- Resource scheduler: capture/ASR priority, LLM throttling, memory/queue limits.
- KEEP / DROP / UNCERTAIN editorial decisions with provenance.
- Cache LLM decisions by content hash + model/prompt version.
- Persistent queue and recovery after process restart.
- Rolling Duration-First plan updates from reviewed candidates.
- Preserve global reconciliation at end of VOD.

## v0.13 — Live Scout MVP

Goal: discover moments while a Twitch broadcast is still live.

- User-selected single browser tab or application window.
- Audio activity and speech monitoring.
- Chat burst detection via Twitch EventSub/IRC where authorized; OCR fallback for a selected visible chat region.
- Low-rate video sampling and scene/motion changes.
- Shared capture timebase and event timeline.
- Content profiles: Universal, Gaming, Conversational, Podcast/Reaction.
- Bounded ring buffer for candidate pre-roll/post-roll only; no full-stream recording by default.
- Candidate timeline visible before stream end.

## v0.14 — Live-to-VOD Recovery (implemented, real Twitch QA pending)

- Attach the archived Twitch VOD to a stopped Live Scout session and register/reuse its source-library entry.
- Estimate capture-to-VOD offset from the Twitch VOD timestamp and configurable player delay.
- Allow a manual offset when the metadata estimate is unavailable or inaccurate.
- Merge, rank and budget candidate ranges; split ranges longer than the downloader's per-section limit.
- Download only selected ranges with yt-dlp `--download-sections`; do not fetch the full VOD.
- Concatenate the sections with FFmpeg, verify join decoding and register the result as a new local source.
- Wire all Live Scout capture, chat-region, VOD-attach, alignment and recovery controls in the UI.
- Fix OCR chat deduplication and unique-user estimation; lower the minimum loudness spike floor for low-gain microphones.
- **115 automated regression tests passed in four isolated groups.**

Not yet complete:
- Frame-accurate media-anchor/fingerprint matching and drift correction.
- Candidate audio/video ring-buffer fallback if the VOD is unavailable.
- Real Twitch metadata, section-download and seek-accuracy test on target Windows/Chrome.

## Quality gates

- No claim of live capture reliability until tested with a real Twitch stream and a real Windows machine.
- No claim of selective-download savings until byte counts are measured against a full VOD download.
- No claim of exact sync until the selected sections are checked against known event anchors.
- Run the old VOD regression suite after each feature milestone.

## v0.15 — Managed Tab Capture (implemented in packaged application; real Windows smoke test pending)

- Launch a dedicated persistent Playwright Chromium profile with the bundled MV3 Live Scout extension.
- Capture exactly one explicitly selected Twitch tab using chrome.tabCapture + Offscreen Document.
- Keep capture active while the user switches to other tabs/windows; stop if the captured tab is closed or navigated away from Twitch.
- Route captured tab audio back to the user's speakers through AudioContext.
- Sample audio features at 100 ms and aggregate each second; sample video locally at low rate.
- Select a chat OCR region directly on the captured Twitch tab.
- Protect extension-to-local-app API calls with a per-install token and fixed extension origin.
- Preserve the getDisplayMedia flow as a fallback.
- Pending sessions remain armed for up to 30 minutes while the user signs into Twitch.
- **119 automated regression tests passed in isolated groups.**

Not yet verified:
- Real Playwright Chromium extension loading and tabCapture on target Windows.
- Audio passthrough, chat OCR and continued capture during tab/window switching.
- Minimized-window and Windows sleep behavior.
