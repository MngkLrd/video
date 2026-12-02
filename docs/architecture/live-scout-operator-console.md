# Live Scout Operator Console architecture — v0.22.0

## Telemetry health
- The existing one-second metrics heartbeat is the source of truth for capture health. Audio fingerprints are tracked separately and do not mask a missing metrics heartbeat.
- `LiveScoutManager.ingest` records a monotonic heartbeat and a UTC timestamp for each accepted metrics packet. No new database migration is needed; the UTC timestamp reuses `live_signal_state.updated_at`.
- `metrics_summary` returns `telemetry_health`, `telemetry_age_seconds`, `last_telemetry_at` and `fingerprint_age_seconds`.
- Health states: `armed` before capture starts; `waiting` until the first metric; `healthy` up to 5 seconds; `delayed` over 5 and up to 15 seconds; `lost` after 15 seconds. The existing server-side interrupted-session timeout remains 90 seconds after capture starts.
- The main Live Scout page polls session state every four seconds. The extension control panel polls every three seconds and refreshes when it becomes visible again.
- A stale telemetry state is displayed explicitly. It is not presented as a healthy active capture merely because the session row still says `capturing`.

## Manual markers
- `POST /api/live-scout/marker` creates a `manual_marker` event only for an active session with recent telemetry.
- The event timestamp uses the last received elapsed time plus the server-monotonic age of that packet; requests are rejected when the latest packet is older than 10 seconds.
- Optional note is normalized and limited to 120 characters. Pre-roll and post-roll each accept 0–120 seconds. Defaults are 25 seconds before and 30 seconds after.
- The event is assigned score 100 and candidate status so it is included by the existing VOD Recovery threshold. It is stored as a separate event and does not overwrite or merge with an automatic candidate.
- Recovery preserves the requested post-roll for manual markers even if the user stops observing shortly after the click; the mapped end is still clamped to the archived VOD duration.
- The main UI exposes a button and `M` keyboard shortcut. The shortcut is ignored while focus is in an input, textarea, select or contenteditable element. Marking is disabled while telemetry is delayed/lost.

## Data and privacy boundary
- A marker stores timestamp bounds and optional text. It does not record audio/video or change the Live Scout no-full-recording policy.
- The selected Twitch VOD remains the source of actual pixels/audio during recovery. Without an archived VOD, a marker cannot recreate media.
- No Whisper, LLM or game-event recognition is added to the live capture path.
