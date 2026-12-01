# Live Scout — technical architecture

## Purpose

Live Scout observes a user-selected Twitch browser tab or application window while a stream is live. It builds a timestamped event timeline without downloading or recording the entire stream. After the broadcast, the application uses the event timeline to retrieve only promising source ranges from the archived VOD, then reuses the existing VOD editorial pipeline and Fast Assembly.

The feature is a second input mode, not a replacement for VOD mode.

## Capture contract

- Capture begins only after an explicit user action and native browser/OS permission.
- The capture target is exactly one selected tab or one selected application window.
- No full-desktop capture by default.
- No hidden capture and no automatic startup.
- Browser tab capture and application-window capture are separate adapters behind a common interface.
- Capture health must be visible: active, paused, source closed, audio unavailable, video unavailable, permission revoked.

### Candidate implementation paths

**Implemented in v0.13:** the local UI uses the browser's built-in `getDisplayMedia()` picker for either a browser tab or a separate window. The application rejects `displaySurface=monitor` when the browser exposes that setting. If the browser does not expose the selected surface type, the session is marked `unknown`; this limitation is shown in the UI. A native Windows Graphics Capture adapter is not implemented yet.

Do not capture the full desktop to approximate a window capture.

## MVP decision: no Whisper or LLM during the live broadcast

The first Live Scout MVP must not run Whisper or an LLM continuously during the stream. It should use inexpensive signal processing to detect candidate windows:

- rolling audio loudness and transient changes;
- lightweight voice activity detection (VAD) to estimate speech presence and uninterrupted speech duration;
- chat message-rate bursts and unique participants;
- low-rate visual change/motion sampling.

This is an intentional product decision, not a temporary fallback. The objective during the live broadcast is event discovery, not full transcription or understanding every sentence. Whisper and semantic analysis run later, on selected candidate ranges downloaded from the archived VOD.

A long, calm monologue must remain a candidate even without a loudness spike. A loud game sound without speech/chat corroboration must not automatically become a highlight. Chat and audio signals increase confidence when they coincide, but the fusion logic must not require every signal to be present.

## Signals

### Chat

**Implemented in v0.13:** OCR of a user-selected chat rectangle in the captured tab/window is the primary chat input. The browser sends a small JPEG crop to the local Python server about every two seconds; RapidOCR runs locally when the optional OCR package is installed. OCR lines are normalized and deduplicated in memory for a short interval, so a line remaining on screen is not counted on every sample. The database stores counts and event evidence, not the recognized chat text.

Direct Twitch chat via EventSub/IRC is not implemented. It may be added later as an optional adapter, but requires the appropriate Twitch authorization.

### Audio

**Implemented in v0.13 without ASR:** browser `AudioWorklet` computes short-window RMS, peak and zero-crossing rate locally. A Web Audio `AnalyserNode` estimates the proportion of energy in a broad speech-frequency band. The client sends only these scalar measurements once per second; raw audio is not recorded or uploaded to the local server.

A lightweight heuristic estimates voice-like activity from level, zero-crossing rate and spectral ratio. It is **not a real VAD model** and does not identify words. Long runs of voice-like activity are retained as low-priority monologue candidates. Relative loudness is compared against a rolling per-stream baseline to avoid fixed microphone-gain assumptions.

No Whisper or LLM runs during the live broadcast. A Silero/WebRTC VAD adapter and more robust laughter detection remain future options, not current functionality.

### Video

**Implemented in v0.13:** the browser samples the captured video locally at approximately one frame per second, scales it to 320×180 and calculates a simple frame-difference score. The full video frames are not sent to the server. The only image sent to the local server is the optional user-selected chat ROI for OCR.

This detects visual change, not the meaning of a game event. There is no vision-language model or game-specific event detector in the current Live Scout MVP.

## Event fusion

Every signal emits timestamped evidence records. A candidate is created from a time window with configurable pre-roll/post-roll.

Candidate evidence may include:
- chat message rate, unique chatters and burst strength;
- audio activity, speech/laughter/cheering indicators and transcript fragments;
- visual activity and scene changes;
- content profile (universal, gaming, conversational, podcast/reaction);
- semantic review status and explanation.

The fusion layer must not require all signals to fire. A strong conversational segment may be interesting from transcript and context alone; a game highlight may combine chat, audio and visual signals. Signal weights are profile-tunable and calibrated from real examples.

## Timebase and source recovery

Store both monotonic capture time and wall-clock time, plus media timestamps from the captured stream. Never assume that wall-clock time is an exact Twitch VOD offset.

When the VOD becomes available:
1. Resolve the VOD metadata and its start time.
2. Establish an initial time mapping.
3. Validate/refine it using multiple audio/video anchors or transcript/fingerprint matching.
4. Detect discontinuities, missing intervals and drift.
5. Expand and merge overlapping candidate ranges.
6. Download only selected ranges in source quality, then perform exact local trims and assembly.

The existing `TimebaseLedger` validates logical PCM continuity; it does not prove absolute alignment to an external Twitch HLS timeline. A separate live-to-VOD alignment component is required.

## Storage and recording policy

Default behavior must not save a full six-hour recording.

**Implemented in v0.13:** SQLite stores session metadata, five-second aggregate signal buckets and candidate event records. No full-stream recording, rolling PCM ring buffer or candidate video clips are saved. The browser sends scalar signal measurements and temporary chat-region JPEG crops for local OCR; OCR text itself is not persisted.

A bounded candidate ring buffer and audio fingerprints are future work. Until then, if no archived VOD is available, the current MVP cannot reconstruct a high-quality clip from its event metadata alone.

## Resource scheduler

**Implemented in v0.13:** no ASR or LLM runs during live capture. Audio metering and low-rate video sampling run in the browser; OCR is invoked only when a chat ROI is selected and a frame is submitted. The server persists signal aggregates and candidate events. A session is marked interrupted after 90 seconds without telemetry or when the application restarts.

A unified ASR/LLM resource scheduler and durable semantic-review queue belong to the separate Progressive Semantic Review milestone.

## UI

A Live Scout workspace should show:
- selected capture source and active permission state;
- separate audio/video/chat health indicators;
- optional chat-region selection for OCR;
- selected content profile;
- live event timeline;
- candidate cards with timestamp, evidence and confidence;
- post-stream VOD URL field and alignment status;
- estimated amount of source footage to download.

## v0.13 MVP acceptance status

1. User can select a browser tab or separate window through `getDisplayMedia()` — implemented; browser picker behavior still needs Windows validation.
2. Whole-monitor selection is rejected when `displaySurface=monitor` is exposed — implemented; unknown surface types are reported rather than silently assumed.
3. No full-source recording — implemented.
4. Chat OCR ROI selection and repeated-line deduplication — implemented; OCR accuracy needs a real chat overlay test.
5. Audio, visual and chat metrics use a shared elapsed capture clock — implemented.
6. Candidate timeline is visible during the stream — implemented.
7. Events and aggregate metrics persist in SQLite — implemented.
8. Live-to-VOD alignment and selective download — not implemented yet.
9. Local candidate ring-buffer fallback — not implemented yet.
10. Existing VOD pipeline regression — passed in grouped automated tests.

## Known technical caveats

- `getDisplayMedia()` requires an explicit user gesture and browser permission. Audio availability depends on the selected surface and browser; tab audio is the preferred source. Separate-window audio may be unavailable.
- Background capture while the user switches applications and minimized-window behavior have not yet been verified on the target Windows/Chrome setup.
- OCR only sees messages visible in the selected region and can miss faded, obscured or rapidly scrolling messages. OCR is optional and installed through `install_live_windows.bat`.
- The current speech-like detector is heuristic, not a trained VAD; loud game sounds can resemble speech-like activity.
- The current VOD URL field only saves the URL. Live-to-VOD alignment and selective HQ downloading are planned for v0.14.
