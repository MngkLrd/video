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

1. **Browser tab**: first MVP path can use the browser's built-in `getDisplayMedia()` picker from the local UI. A packaged Chrome/Edge extension using `tabCapture` remains a more robust optional adapter if background-tab capture or browser lifecycle behavior requires it.
2. **Application window**: use Windows Graphics Capture / system picker, or the browser's display-capture picker for the initial prototype. A native Windows adapter can be added if the browser-mediated route is unreliable.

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

Preferred sources, in order:

1. Twitch chat stream via EventSub (preferred Twitch integration) or IRC compatibility adapter, with user authorization where required.
2. OCR of a user-selected chat region inside the captured tab/window when direct chat access is unavailable or the comments are rendered by a third-party overlay.

OCR must detect new messages rather than count the same visible lines every frame. Keep a short deduplication cache and compute message-rate bursts over rolling windows. Distinguish unique-message bursts from spam/repeated emotes where the source allows it.

### Audio

The first live pass uses signal processing, not ASR:

- Rolling RMS / loudness and peak level over short windows.
- Relative loudness change against an adaptive per-stream baseline; avoid fixed absolute thresholds because microphones and stream mixes vary.
- Voice Activity Detection (VAD) to estimate speech probability, speech ratio and longest uninterrupted speech run. VAD is not transcription and does not need to identify words.
- Speech density over rolling 15, 30 and 60 second windows.
- Optional lightweight laughter / non-speech vocalization detector only if it can run without delaying capture.
- Preserve a bounded rolling PCM buffer around candidate windows for recovery/alignment.

Do not equate every loud transient with streamer excitement: game effects, music and alerts can create peaks. Prefer voice-aware features and corroboration from chat or visual activity. A long speech run can be a candidate without a volume spike.

Whisper / ASR is deferred until after the live stream, and only selected VOD ranges are transcribed in detail.

- Capture the selected source's audio when available.
- Compute inexpensive rolling features first: RMS/loudness, speech activity, spectral change and short-term dynamics.
- Preserve a bounded rolling PCM buffer.
- Trigger detailed ASR / semantic review only for candidate windows or in bounded background batches.
- A loudness spike is evidence, not a highlight verdict. Calm, meaningful monologues must remain discoverable.

### Video

- Sample low-resolution frames at a low rate (initial target 1 frame/second).
- Compute inexpensive motion and scene-change features.
- Increase sampling briefly around candidate events.
- Use OCR or local vision review only on selected candidate windows, not on every frame.
- Generic visual activity must not be presented as proof of a game event or an interesting moment.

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

Persist:
- event metadata and timestamps;
- rolling audio/visual features;
- short-lived bounded ring buffers;
- candidate pre-roll/post-roll clips only when triggered, if a local fallback is enabled;
- optional audio fingerprints for VOD alignment.

The ring buffer is a fallback if the VOD is unavailable, not a replacement for the archived source. If the broadcaster disables VOD storage and no candidate buffer was retained, high-quality source recovery may be impossible.

## Resource scheduler

- Capture and lightweight signal extraction have priority.
- ASR has priority over optional semantic and vision workloads.
- All queues are bounded and observable.
- Semantic review is throttled or paused when ASR falls behind or memory/CPU pressure rises.
- Results are persisted idempotently; restarting must not repeat completed work.
- Model failure must not stop capture or lose the event timeline.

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

## Acceptance criteria for MVP

1. User can select exactly one tab or one application window.
2. Capture continues while the user works in another window/tab, subject to OS/browser capture limitations; minimized-window behavior must be tested and documented.
3. The application does not record the full source by default.
4. Chat bursts are deduplicated and timestamped.
5. Audio activity and low-rate video activity are timestamped against one shared clock.
6. A candidate timeline is visible before the stream ends.
7. Candidate events survive application restart.
8. The post-stream workflow can align events to a VOD and download only selected source ranges.
9. If the VOD is unavailable, the UI clearly reports whether a local candidate buffer is sufficient for a lower-quality fallback.
10. The existing VOD mode and export path continue to pass regression tests.

## Known technical caveats

- Browser tab capture requires explicit user interaction/permission. The Chrome `tabCapture` API returns a tab media stream; captured tab audio may need to be routed back to the speakers to preserve playback.
- Windows Graphics Capture supports selecting an application window/display through system UI. It is Windows-specific.
- Twitch EventSub is the preferred integration for chat; IRC remains a compatibility route. Direct chat integration requires an authenticated user/app flow.
- OCR only sees messages visible in the selected region and can miss faded, obscured or rapidly scrolling messages.
- Selective VOD range downloading is supported by yt-dlp through `--download-sections`, but exact Twitch HLS boundaries and timestamp mapping must be validated on real VODs.
