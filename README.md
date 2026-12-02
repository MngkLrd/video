# Twitch AI Clipper

Local-first Windows application for automatic Twitch VOD and livestream highlight discovery, long-form compilation and short-form clip export.

## Current runnable release

- **v0.21.0 Smart Reframing & Subtitle Studio**
- Artifact: `Twitch_AI_Clipper_v0.21.0_Smart_Reframing_Subtitle_Studio.zip`
- Package: 121 files; 385,945 bytes.
- SHA-256: `060e070a6d12a0c95f6a4f655cca7f7de3e6b502b49c3af818e1183f2ee431c5`
- **182/182 automated tests passed** in fourteen isolated groups.
- Python compile, JavaScript syntax, HTML/CSS parsing, real FFmpeg Smart Crop render and subtitle burn-in passed.
- Interactive Chromium UI smoke was blocked by the execution environment; manual Windows verification remains required.

The ZIP is the full runnable source snapshot delivered for v0.21.0. This GitHub repository tracks architecture, release and QA documentation; application source files are packaged in the ZIP and are not mirrored individually here. See `docs/artifacts/v0.21-release.md`.

## v0.21 Smart Reframing & Subtitle Studio

This iteration continues the v0.20 mass-production workflow. CS2 game-event recognition is intentionally not a priority in this release.

- **Smart Reframing:** optional local OpenCV Haar face sampling on a local video. Default sampling interval is 2 seconds, capped at 1,800 samples. Produces smoothed face-follow keyframes and a suggested stable webcam rectangle.
- **Smart Crop:** FFmpeg crop expressions interpolate between face keyframes for vertical 9:16 / square exports. It is intended for talking-head content; it is not game-state or HUD recognition.
- **Webcam Lift assistance:** stable-face detection can suggest a webcam region, but the user must explicitly apply and review it. Manual rectangle selection remains available.
- **Subtitle Studio:** edit SRT text and cue boundaries, add/delete cues, save the sidecar, then burn corrected subtitles into a separate MP4 with style and top/bottom/center positioning.
- **Persistent ASR cache:** exact source interval + model + language cache, bounded to 5,000 recent entries. Re-exporting the same exact range avoids repeated Whisper; cache is cleared when a source is deleted.
- **v0.20 UX fixes:** Batch Creator is now in the main navigation and version labels are consistently 0.21.0.

## v0.20 Batch Creator baseline

- Split a local video or Twitch VOD by fixed duration or equal part count.
- Export one MP4 per segment with optional time range and overlap.
- 9:16 Center + Blur preserves the full 16:9 image; Contain and Crop are also available.
- Manual Webcam Lift selects a fixed rectangle, places it in one of four corners and optionally blurs its original position.
- Local faster-whisper subtitles as SRT sidecar or burn-in.
- Quick Export also supports layouts and subtitles.

## Accuracy and scope boundaries

- OpenCV Haar Cascade is lightweight and can miss small/profile faces or return false detections. Review all automatic suggestions.
- Smart Reframing requires a local video. Remote Twitch VOD must be downloaded/imported first.
- For gameplay, use Center + Blur plus Webcam Lift. Smart Crop is for face-led/talking-head content and may crop HUD/gameplay.
- A webcam mask blurs the original area; it cannot reconstruct pixels hidden behind the webcam.
- Subtitle Studio edits existing SRT without Whisper. Generating new captions still requires faster-whisper.
- ASR cache is exact-range only. Changed clip boundaries produce a new cache entry; HLS download and final MP4 encoding are not cached.
- Real Windows throughput, real Twitch HLS seek precision and face-detection quality on target streams still need user-side smoke testing.
- No killfeed, score, ace, clutch or comeback recognition is included.

## Product direction

Two input modes share one editorial pipeline:

1. **VOD mode** — analyze an existing Twitch VOD, build a Duration-First compilation and export selected ranges.
2. **Live Scout mode** — monitor one user-selected Twitch tab in a dedicated Playwright Chromium profile. Detect candidate moments cheaply from chat, audio and sampled video; after the stream, align candidates to the archived VOD and selectively download source ranges.

See `docs/roadmap.md`, `docs/architecture/quick-scan.md`, `docs/architecture/candidate-refinement.md`, `docs/architecture/batch-creator.md`, `docs/architecture/smart-reframe-subtitles.md`, `docs/v0.21-implementation-summary.md` and `docs/v0.21-qa.md`.
