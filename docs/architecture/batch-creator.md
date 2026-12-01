# Batch Creator Studio architecture — v0.20.0

## Goal
Mass-produce separate segments from a known video range without running discovery, Radar, ASR or LLM unless the user explicitly enables subtitles. The workflow separates range generation, source acquisition, composition/rendering and optional transcription.

## Segment ranges
build_segment_ranges accepts:
- source duration;
- absolute start/end range;
- split_mode=duration|count;
- segment duration or segment count;
- optional shared overlap.

Count mode divides the selected interval into equal base ranges. Duration mode advances by a fixed duration and keeps a final partial segment. Overlap is shared symmetrically across neighboring cuts; the manifest stores both base and actual bounds. Local jobs allow up to 1200 parts; remote VOD jobs allow up to 120 parts per run.

## Source acquisition
- If source.local_path points to a file, FFmpeg reads it directly with absolute source timestamps.
- If the source is a Twitch VOD without a local file, yt-dlp downloads each requested HLS section independently. A complete VOD MP4 is not downloaded.
- Each remote section is probed. A materially short section fails the job rather than silently producing a truncated output.
- Webcam region selection is enabled only when the browser can preview a local source file.

## Composition pipeline
validate_creator_options validates aspect, layout, quality, subtitle options and normalized webcam crop bounds.

Layouts:
- contain: preserve all source pixels and pad the selected canvas.
- crop: scale to fill and center-crop.
- blur: scale/crop a blurred source copy to fill the canvas, then overlay the complete source frame centered.

Webcam Lift:
1. Split source into a clean base, optional mask-patch input and webcam crop input.
2. If enabled, blur the selected original webcam rectangle and overlay that patch onto the base.
3. Build the selected output layout.
4. Crop the original webcam rectangle from the separate input, scale it and overlay it at one of four canvas corners.
5. Add a thin light border.

The hidden background behind an embedded webcam is not reconstructed; the original region is only blurred.

## Local subtitles
- If subtitle mode is disabled, faster-whisper is not imported or called.
- Otherwise local source segments are decoded to mono 16 kHz WAV using bounded -ss/-t.
- Remote VOD segments are transcribed from the already-downloaded section.
- Existing clipper.analysis.transcribe reuses the cached CPU INT8 faster-whisper model.
- build_srt creates timestamped two-line cues.
- sidecar saves .srt next to MP4.
- burn applies FFmpeg subtitles/libass after layout and webcam overlay.
- The sidecar is retained for both modes.

## Background job
POST /api/jobs/segment-batch validates source, range, part limits and render options, then submits segment_batch.
The worker writes outputs under output_dir/batch_<job_id>, saves each segment in the export table, writes per-file report JSON and a final segments.json manifest. The first segment is the job preview target; every segment is independently listed in exports.

The job is cancellable through the existing background process manager. Partial files use .partial.mp4 and are removed in finally.

## Quick Export integration
quick_export accepts legacy framing=contain|crop and new layout=contain|crop|blur. Optional local subtitle modes are none, sidecar and burn. Existing candidate validation and 1–20 limit remain unchanged.

## UX
The Batch Creator page uses one source selector, two split-mode cards, three canvas presets, a source-video rectangle selector for webcam, a vertical live canvas preview and a part-count summary.

## Accuracy and performance boundary
- Equal ranges are mathematically even; remote HLS downloads may have seek/keyframe deviations and must be validated on a real Twitch VOD.
- Local cuts are re-encoded to guarantee requested composition and accurate boundaries. Fast uses a faster x264 preset; it is not stream-copy mode.
- Whisper runtime scales with selected audio duration and CPU model speed.
- Webcam masking is blur, not object removal/inpainting.
- Automatic face tracking or gameplay-aware dynamic reframing is not part of v0.20.
