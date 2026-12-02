# Creator Finishing Tools — v0.24.0

## Scope
Two optional final effects are added to Batch Creator and Quick Export. They are applied to the rendered composition and do not modify the source file.

## Mirror
- Option: `mirror` boolean, default `false`.
- Applied to the completed video composition after gameplay layout and Webcam Lift overlay.
- The complete composition is flipped horizontally, so the moved webcam is mirrored together with gameplay.
- Burned-in subtitles are applied after the mirror and remain readable.

## Gray Tint
- Option: `gray_tint`, finite number from 0 to 10, default 0.
- FFmpeg uses a neutral `0x808080` drawbox overlay with alpha `gray_tint / 100`.
- This is a subtle gray veil, not blur, color grading or detail smoothing.
- Values 1–3% are intended for very subtle finishing; 0% leaves the image unchanged.

## Filter order
1. Source decode and selected layout (contain/crop/blur/smart crop).
2. Optional webcam crop, scale and overlay; optional mask at original position.
3. Optional `hflip` for the whole composition.
4. Optional neutral gray overlay.
5. Burn-in subtitles, if enabled.
6. Encode and validate MP4.

This order intentionally keeps captions legible and prevents the webcam from being flipped independently from gameplay.

## Entry points
- Batch Creator UI: `batchMirrorVideo`, `batchGrayTint`.
- Quick Export UI: `quickExportMirror`, `quickExportGrayTint`.
- Both payloads are validated in `validate_creator_options` and passed through segment/shorts jobs.
- Export audit metadata records `mirror` and `gray_tint`.
- Batch preview renders the same composition effects before export.

## Validation
- Mirror accepts only a boolean.
- Gray Tint accepts only finite values 0–10.
- Default values are false/0.
- FFmpeg integration verifies output 720×1280, duration and audio with Webcam Lift, mirror, 2% gray overlay and burned subtitle.

## Non-goals
- No automatic game-event recognition.
- No face or HUD detection added in this iteration.
- No source file modification.
- No blur effect is implied by Gray Tint.
