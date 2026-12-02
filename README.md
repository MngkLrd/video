# Twitch AI Clipper

Local-first Windows application for automatic Twitch VOD and livestream highlight discovery, long-form compilation and short-form clip export.

## Current runnable release

- **v0.23.0 Windows Launcher & Managed Runtime**
- Installer: `Twitch_AI_Clipper_v0.23.0_Installer.zip` — 1,268,549 bytes.
- Standalone: `Launcher.exe` — 475,136 bytes, self-extracting Windows x64 GUI bootstrap.
- App source: `Twitch_AI_Clipper_App_v0.23.0.zip` — 403,742 bytes.
- Launcher update bundle: `Twitch_AI_Clipper_Launcher_v0.23.0.zip` — 436,662 bytes.
- SHA-256 Installer: `07bcdb8cdaf1c49d4e4707666da7ade7d1343d42b30d759a243708b3d64c7932`
- SHA-256 Launcher.exe: `b0ea454a5dfe5f73f9c79d6d7a88e19907826fa7837d010ab623840904f2b473`
- **193/193 automated tests passed** in fifteen isolated groups.
- Python compileall, JavaScript syntax, HTML/CSS parsing, extension manifest validation and local FFmpeg benchmark smoke passed.

The self-extracting EXE embeds the v0.23 app ZIP, SHA sidecar and PowerShell setup scripts. It can be run standalone. The full Installer ZIP additionally includes instructions, source and separate archives.

This repository tracks architecture, release and QA documentation; the complete runnable application source is delivered in the App ZIP and is not mirrored file-by-file in this docs branch.

## v0.23 Windows Launcher & Managed Runtime

- Private Python 3.13.17 x64 runtime and per-version virtual environments.
- App install root: `%LOCALAPPDATA%\\Programs\\Twitch AI Clipper`.
- Workspace: `%USERPROFILE%\\Videos\\Twitch AI Clipper`.
- Base dependency install and optional Whisper, Managed Chromium, OCR and OpenCV components.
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

See `docs/roadmap.md`, `docs/architecture/windows-launcher.md`, `docs/v0.23-implementation-summary.md`, `docs/v0.23-qa.md` and `docs/artifacts/v0.23-release.md`.
