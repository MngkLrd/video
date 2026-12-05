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

## v0.14 — Live-to-VOD Recovery and Fast Assembly

- Match live capture time to archived VOD time using metadata plus multiple media anchors.
- Detect timestamp drift/discontinuities.
- Merge overlapping candidate ranges.
- Download only required high-quality VOD sections.
- Exact local trims and assembly using the existing Director / Fast Assembly.
- Fallback to locally retained candidate windows if the VOD is unavailable, with explicit quality/source limitations.

## Quality gates

- No claim of live capture reliability until tested with a real Twitch stream and a real Windows machine.
- No claim of selective-download savings until byte counts are measured against a full VOD download.
- No claim of exact sync until the selected sections are checked against known event anchors.
- Run the old VOD regression suite after each feature milestone.
