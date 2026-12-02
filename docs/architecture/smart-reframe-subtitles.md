# Smart Reframing & Subtitle Studio architecture — v0.21.0

## Smart Reframing
- Optional dependency: `opencv-python-headless>=4.10,<5`.
- Only local files are accepted; remote VOD must first be downloaded/imported.
- `POST /api/jobs/smart-reframe` accepts source ID, start/end seconds and sample interval (1–10 seconds).
- Default sample interval is 2 seconds; total samples are capped at 1,800.
- Haar Cascade face detection samples frames, tracks a face by proximity and smooths the normalized face center.
- A stable-location cluster produces a suggested webcam rectangle; the UI requires explicit user confirmation.
- The scan job persists JSON under `user_data/smart_reframe/<job_id>.json`; GET validates the result path is within that directory.
- Smart Crop converts keyframes into FFmpeg crop x/y expressions with piecewise interpolation and per-segment absolute-to-local time offset.
- Keyframe count is capped at 180. No external model download, cloud inference or face identity recognition is used.
- Smart Crop and Webcam Lift are mutually exclusive; gameplay should use Center + Blur plus Webcam Lift.

## Subtitle Studio
- Export ID ownership is resolved through the local exports table.
- GET `/api/exports/<id>/subtitles` locates same-stem SRT or legacy manifest SRT.
- POST to the same route validates cue count, text length, finite boundaries and export duration, then atomically writes a same-stem SRT.
- POST `/api/jobs/subtitle-render` queues a background job tied to the source export.
- The job burns SRT using FFmpeg/libass into a new MP4, verifies duration/resolution/audio and decodes sample points, then registers a new export.
- Original MP4 is never overwritten; the SRT is copied beside the new rendered export.

## ASR cache
- SQLite `asr_cache` keyed by SHA-256 of source identity + exact absolute start/end + Whisper model + language.
- Local source identity: resolved path, file size and mtime_ns.
- Remote source identity: source ID and original VOD URL.
- Batch Creator and Quick Export query cache before ASR; local batch extraction of temporary WAV is lazy and skipped on cache hit.
- Maximum 5,000 recent entries; source deletion removes its cache records.
- Exact-range cache only; overlap reuse and candidate-refinement cache are future work.

## Accuracy boundary
Haar Cascade is a lightweight face detector, not semantic CV. It may miss small/profile faces or detect false positives. Smart Crop does not understand game HUD or CS2 events. Human review of suggested webcam regions and final composition remains required.
