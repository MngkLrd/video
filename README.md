# Twitch AI Clipper

Local-first Windows application for automatic Twitch VOD and livestream highlight discovery, long-form compilation and short-form clip export.

## Current runnable release

- **v0.24.0 Creator Finishing Tools**
- Installer: `Twitch_AI_Clipper_v0.24.0_Installer.zip` — 1,266,871 bytes.
- Standalone: `Launcher.exe` — 477,184 bytes, self-extracting Windows x64 GUI bootstrap.
- App source: `Twitch_AI_Clipper_App_v0.24.0.zip` — 405,575 bytes.
- Launcher update bundle: `Twitch_AI_Clipper_Launcher_v0.24.0.zip` — 437,029 bytes.
- SHA-256 Installer: `98e8a95e2fbea4d3c29f597c372435f56cce6606f928c4ecfacc7c200aeef951`
- SHA-256 Launcher.exe: `07b67b430a7e7628e9aefbfc57f8ef036f82edb97364f0d6a5edc575697fa343`
- SHA-256 App ZIP: `c40ddade56f1d05c907ca8a9f51dd1ba736192aca09bf35cf294274b2415820a`
- SHA-256 Launcher bundle: `55459e4332746d3b92692619003c3c3e3d2a56f97cef31e821b062daec59147d`
- **195/195 automated tests passed** in fifteen isolated groups.
- Python compileall, JavaScript syntax, HTML/CSS parsing, extension manifest validation and real FFmpeg finishing render passed.

The self-extracting EXE embeds the v0.24 app ZIP, SHA sidecar and PowerShell setup scripts. It can be run standalone. The full Installer ZIP additionally includes instructions, source and separate archives.

This repository tracks architecture, release and QA documentation; the complete runnable application source is delivered in the App ZIP and is not mirrored file-by-file in this docs branch.

## v0.24 Creator Finishing Tools

- **Mirror:** horizontally flips the complete rendered composition, including relocated Webcam Lift.
- **Gray Tint:** neutral-gray overlay from 0–10%, default 0%; 1–3% is intended for very subtle finishing.
- Both effects are available in Batch Creator and Quick Export.
- Batch Creator preview reflects the finishing settings before export.
- Export audit metadata records the selected settings.
- Burn-in subtitles are applied after visual effects and remain readable.

## v0.23 Windows Launcher & Managed Runtime

- Private Python 3.13.17 x64 runtime and per-version virtual environments.
- Separate LocalAppData install root and Videos workspace.
- Base dependencies and optional Whisper, Managed Chromium, OCR and OpenCV components.
- GitHub Releases updater with SHA-256 sidecars, safe extraction, version staging, rollback and SQLite snapshots.
- Legacy `user_data` import, Start Menu shortcut, server launch/stop and workspace open.
- Local FFmpeg benchmark estimates audio decode and vertical H.264 render time for 2-hour and 8-hour videos.

## Existing production workflow

- **Live Scout:** selected Twitch tab observation, low-cost audio/chat/visual signals, manual event markers and post-stream VOD Recovery. No full-stream recording or live Whisper/LLM.
- **Radar / Deep Scan:** acoustic discovery and selective local faster-whisper analysis.
- **Segment Cutter:** fixed-duration or equal-count batch splitting, time range and overlap.
- **9:16 layouts:** Center + Blur, Contain and Crop.
- **Webcam Lift:** manual webcam crop, corner placement and optional blur mask at original position.
- **Smart Reframing:** local OpenCV face sampling and FFmpeg Smart Crop.
- **Subtitle Studio:** edit SRT text/timing and burn corrected subtitles into a separate MP4.
- **ASR cache:** exact-range/model/language reuse.

## Explicit validation boundaries

- Launcher.exe is unsigned; SmartScreen may show an unknown-publisher warning.
- PowerShell Windows Forms UI, Python installer, winget/FFmpeg and Playwright still require target Windows smoke validation.
- Auto-updater is wired, but future stable GitHub Release assets must be published with the documented App ZIP and SHA sidecar names.
- The FFmpeg benchmark is local-file only; it is not Twitch HLS, full Radar or Whisper throughput.
- Real 2-hour and 8-hour Twitch VOD throughput is not yet measured.

See `docs/roadmap.md`, `docs/architecture/windows-launcher.md`, `docs/architecture/creator-finishing-tools.md`, `docs/v0.24-implementation-summary.md`, `docs/v0.24-qa.md` and `docs/artifacts/v0.24-release.md`.
