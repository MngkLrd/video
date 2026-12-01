# Shared Event Model

VOD analysis and Live Scout must write to the same event/candidate model. This avoids creating a separate editorial pipeline for live capture.

## Event record

Required fields:

- `id`: stable deterministic ID.
- `session_id`: VOD analysis or Live Scout session.
- `source_kind`: `vod` or `live_capture`.
- `source_adapter`: `twitch_hls`, `browser_tab`, `application_window`, `twitch_chat`, `chat_ocr`, `audio_capture`, `video_sampler`, `manual`.
- `timebase_id`: identifies the clock domain.
- `media_start`, `media_end`: source-relative media timestamps when known.
- `monotonic_start`, `monotonic_end`: local monotonic timestamps for live capture.
- `wallclock_start`, `wallclock_end`: UTC timestamps for cross-session recovery.
- `event_type`: speech, monologue, chat_burst, audio_peak, laughter, applause, scene_change, visual_activity, semantic_topic, manual_marker, composite_candidate.
- `signals`: normalized numeric measurements with explicit units/windows.
- `evidence`: transcript excerpt, OCR text, chat counters, audio feature summary, visual frame references.
- `confidence`: detector confidence, not editorial quality.
- `editorial_score`: separate score for usefulness in the target compilation.
- `review_status`: detected, pending_context, queued, reviewed_keep, reviewed_drop, uncertain, failed.
- `model_provenance`: detector/model/prompt versions where applicable.
- `content_hash`: idempotency key for cache and duplicate suppression.

## Separation of concepts

- A signal is not an event.
- An event is not automatically a clip.
- Detector confidence is not editorial quality.
- A high chat rate is evidence of audience activity, not proof that the underlying moment is interesting.
- A loud sound is evidence of an audio change, not proof of excitement.
- Semantic review must be able to keep a calm monologue even when chat and loudness remain low.

## Candidate maturation

Candidates can be provisional while context is incomplete.

1. Signals create timestamped evidence.
2. Nearby evidence is grouped into an event window.
3. Speech context is extended before and after the event.
4. Semantic review returns KEEP / DROP / UNCERTAIN.
5. The Director uses reviewed candidates and can retain unreviewed candidates for a separate manual queue.
6. Final global reconciliation may merge or split provisional windows.

## Timebase rules

- Every timestamp must declare its clock domain.
- Never add a wall-clock timestamp directly to a media offset without an explicit mapping.
- Live-to-VOD mapping is versioned and may contain multiple anchors and discontinuities.
- VOD alignment confidence is separate from editorial confidence.
- If alignment is uncertain, do not silently download or cut the wrong section; surface the uncertainty.

## Persistence and idempotency

- Store event records and semantic decisions in SQLite.
- Use stable IDs and unique constraints to prevent duplicate events after retries.
- Cache semantic decisions by content hash + model ID + prompt version.
- Checkpoint queue state and last committed media/capture timestamp.
- A process restart must resume without redoing completed model calls.
