# Candidate Refinement architecture — v0.19.0

## Purpose
Keep Radar cheap over a large VOD, then spend ASR and preview-download work only on moments explicitly selected by the user. Refinement is a separate job; it does not rerun full-VOD analysis or automatically export clips.

## API and ownership
- `POST /api/jobs/refine-candidates` accepts `source_id`, 1–20 `candidate_ids`, `whisper_model` and `language`.
- The source must be a Twitch VOD.
- Every candidate ID is validated against that source before a job is queued.
- Job code revalidates ownership and boundaries before processing.
- Candidate duration is capped at 180 seconds; the sum of merged ASR windows is capped at 2,400 seconds.

## ASR windows
- Each selected candidate receives an 8-second pre-context and 12-second post-context, clipped to VOD boundaries.
- Nearby windows are merged to avoid decoding overlapping audio twice.
- The existing bounded FFmpeg PCM pipeline and faster-whisper adapter are reused.
- HLS URL refresh preserves the bounded window timebase.
- ASR words retain absolute VOD timestamps and are deduplicated across adjacent PCM chunks.
- Candidate transcript, word count and speech-density ratio are stored in the existing highlight row.
- Original candidate ID and Radar score are never rewritten.

## Frame strips
- For each selected candidate, download only `[start-2, end+2]` using `worst[height<=360]/worst`.
- Extract three JPEG frames at 15%, 50% and 85% of the downloaded preview segment.
- Store them as `candidate_frames/<candidate_id>_<0..2>.jpg` under the application data directory.
- `GET /api/highlights/<id>/frames/<0..2>` verifies the candidate exists before serving cached JPEG bytes.
- Frame failure is non-fatal to ASR; the candidate is marked as refined and frame preview unavailable.
- Deleting a source removes its candidate frame cache.

## UI
- Candidate Browser exposes **Проверить выбранные** for 1–20 selected candidates.
- The action is disabled when faster-whisper is unavailable; Radar remains available.
- Progress is surfaced through the existing job polling.
- Cards display a three-frame strip, transcript and a speech-verified badge.
- Radar score remains unchanged and is displayed separately from speech density.

## Accuracy boundary
The frame strip is visual evidence for human review, not CV classification. Radar is acoustic-only; ASR recognizes speech but does not recognize CS2 game state. Real Twitch HLS section accuracy and eight-hour throughput need a Windows/Twitch smoke test.
