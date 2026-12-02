# Windows Launcher & Managed Runtime — v0.24.0

## Install layout
- Install root: `%LOCALAPPDATA%\\Programs\\Twitch AI Clipper`.
- Workspace: `%USERPROFILE%\\Videos\\Twitch AI Clipper`.
- App releases: `installRoot\\versions\\<semver>\\app`.
- Private Python runtime: `installRoot\\runtime\\python`.
- Each app version owns `app\\.venv`.
- Active version is selected by atomic replacement of `current.json` only after extraction, runtime and base dependencies are ready.

## Self-extracting EXE
The native x64 PE embeds Launcher UI/bootstrap/updater scripts, the app ZIP and SHA-256 sidecar. On launch it writes these into `installRoot\\bootstrap`, copies itself there and starts Windows PowerShell 5.1 with execution-policy bypass. The user can run the EXE alone; the full Installer ZIP adds instructions and separate artifacts.

## Workspace
`Projects`, `Sources\\Imports`, `Sources\\Downloads`, `Clips`, `Segments`, `Subtitles`, `Presets`, `Cache`, `Logs`, `Backups`, `Data`.

The app's existing `Data\\imports` and `Data\\downloads` paths are connected to visible Sources subfolders by NTFS junctions. If junction creation is unavailable, the launcher falls back to normal Data subfolders. `settings.json` points output_dir to Clips.

## Bootstrap
1. Self-extract embedded assets into the per-user bootstrap folder.
2. Create workspace folders and Start Menu shortcut.
3. Verify App ZIP SHA-256 and safe-extract with canonical path checks.
4. Validate that the server source version matches the requested version.
5. Download official Python 3.13.17 x64 installer and verify its published SHA-256.
6. Install a private runtime, create a version-specific venv and install base requirements.
7. Install FFmpeg through winget if missing and winget is available.
8. Re-apply optional Whisper, Managed Chromium, OCR and OpenCV components.
9. Snapshot SQLite before an update and switch current.json only after the new environment is ready.

## Updater
- Reads stable GitHub Releases for `MngkLrd/video`; ignores drafts and prereleases.
- Required assets: `Twitch_AI_Clipper_App_vX.Y.Z.zip` and `.sha256`.
- Optional self-updating launcher assets: `Twitch_AI_Clipper_Launcher_vX.Y.Z.zip` and `.sha256`.
- The launcher update bundle uses `bootstrap/Launcher.exe`, `bootstrap/Launcher.ps1`, `bootstrap/bootstrap.ps1`, and `bootstrap/update.ps1` paths so it replaces the active bootstrap files.
- Verifies SHA before extraction; checks archive paths; stages new app versions.
- Retains current plus two previous versions.
- Rollback restores a matching pre-upgrade SQLite snapshot when available and preserves the current database as a rollback-safety copy.
- Updates are blocked while the local server process is running.

## Performance benchmark
Measures three local FFmpeg audio-decode samples and one short vertical H.264 render. Reports speed_x and extrapolated time for 2h/8h. It does not measure Twitch HLS/network throughput, full Radar scoring, Whisper/Deep Scan or OCR.

## Security and limitations
- Launcher.exe is unsigned; SmartScreen may warn.
- Updater trusts stable GitHub Release assets from this repository and verifies the published SHA sidecar.
- Windows runtime installation, winget behavior, Playwright and actual UI need target-PC validation.
- Stable GitHub Release assets are not yet published, so automatic update discovery is not live yet.
