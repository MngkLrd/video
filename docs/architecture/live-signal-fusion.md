# Live Scout — low-cost signal fusion

## Product decision

Do not run Whisper or an LLM continuously during a live stream.

The live task is to discover candidate moments cheaply, not to understand every word. Whisper and semantic review run after the stream, only on selected VOD ranges.

## Signal extraction

All signals use one monotonic capture clock and emit timestamped measurements.

### 1. Audio

The browser AudioWorklet samples RMS, peak and zero-crossing rate at roughly 100 ms. Web Audio AnalyserNode estimates broad speech-band energy. The client aggregates measurements and sends scalar values once per second.

v0.16 adds a continuous heuristic `speech_confidence` derived from:
- speech-band energy ratio;
- zero-crossing rate in a broad voice-like range;
- current RMS relative to a rolling per-stream baseline.

This is not a trained VAD and does not transcribe words. It is an inexpensive voice-like activity heuristic. It can confuse music, game effects, voice chat and processed microphones.

The server applies hysteresis:
- confidence >= 0.58 starts a speech run;
- confidence <= 0.24 ends it;
- values between the thresholds preserve the previous state.

The server computes speech density over 15, 30 and 60 second windows, including observed-window coverage, plus longest uninterrupted speech run. This prevents a single startup sample from being treated as 100% speech density.

Loudness uses a rolling median and median absolute deviation (MAD). A spike is not accepted until at least eight previous samples exist. A loud transient without speech/chat/visual corroboration remains weak evidence.

### 2. Chat

OCR of a user-selected chat region is the primary chat input. The browser sends a small JPEG crop about every two seconds; RapidOCR runs locally when installed. Direct Twitch chat via IRC/EventSub remains a future optional adapter requiring Twitch authorization.

v0.16 separates:
- number of deduplicated OCR lines;
- number of recognizable usernames;
- username coverage;
- repeated-message ratio;
- message rate over the latest 5 and 15 seconds;
- burst strength relative to prior non-overlapping 15-second windows.

Different messages are not counted as different people. When OCR does not identify usernames, unique-user count is reported as zero/unknown. A sufficiently large burst of distinct lines can still become a provisional candidate, but it does not pretend to know the number of participants.

### 3. Video

Sample a low-resolution frame locally at approximately 1 fps and calculate a frame-difference score. Full frames are not uploaded or persisted. Only the selected chat ROI is sent to the local server for OCR. Game-event understanding and vision-language models are not implemented.

## v0.16 explainable score

The preliminary candidate score is the bounded sum of:

- chat component;
- speech component;
- loudness component;
- visual component;
- cross-signal coincidence;
- small profile adjustment (Universal, Gaming, Talk, Podcast).

The exact component values and evidence are stored with each candidate. Detector confidence is not editorial quality.

Behavioral safeguards:
- A calm long monologue can become a low-priority candidate without chat or loudness spikes.
- Chat burst plus speech receives a strong cross-signal bonus.
- Chat burst alone may create a provisional candidate.
- A single loud transient alone is not enough.
- Visual change alone is not enough.
- Repetition and poor username coverage reduce chat contribution.
- The initial audio baseline warm-up prevents a first-sample loudness false positive.

When an event is updated, the store preserves maximum observed signal values and a bounded history of score observations. The displayed score breakdown belongs to the event's best-scoring observation; it is not assembled from unrelated maxima.

## Candidate windowing

When a trigger occurs:
- include pre-roll (currently 25–30 seconds);
- add post-roll (currently 35 seconds);
- extend/merge overlapping candidate windows;
- preserve score observations and peak evidence.

These are initial defaults for testing, not fixed editorial limits.

## Live UI and persistence

- Browser extension sends coarse scalar measurements and optional chat-region image crops.
- SQLite stores five-second signal buckets, candidate events and the latest signal snapshot.
- Latest signal state remains available after stopping the session.
- While the Live Scout page is open, the UI refreshes the event list and metrics every four seconds.
- The UI displays speech density, chat rate, loudness relative to baseline and the number of active signal types.

## Cheap live mode vs detailed post-stream mode

### During stream
- selected-tab capture;
- audio metrics and speech-confidence heuristic;
- chat OCR on selected ROI;
- low-rate visual frame differences;
- explainable event scoring and persistent timeline.

No full transcription, Whisper, LLM or full-stream recording.

### After stream
- resolve archived VOD;
- align live timestamps to VOD timestamps;
- merge candidate windows and add editorial handles;
- selectively download high-quality ranges;
- run Whisper only on selected ranges;
- use Ollama for contextual review where needed;
- run Duration-First Director and Fast Assembly.

## Resource priorities

1. Capture and timestamp continuity.
2. Chat ingestion and cheap feature extraction.
3. Audio metering and speech-confidence calculation.
4. Low-rate visual sampling.
5. Optional post-stream ASR / semantic review.

No live ASR/LLM worker is required. If the machine falls behind, reduce optional visual/OCR work before compromising capture or timestamp integrity.

## Acceptance tests covered by v0.16

1. A calm monologue remains a candidate without loudness/chat.
2. Chat burst coinciding with speech raises priority.
3. A first loud sample does not create a false loudness-spike event.
4. A loud game transient without corroboration does not become a high-priority candidate.
5. OCR does not count the same visible message repeatedly.
6. Unique-user count is not fabricated from unique message text.
7. Repeated event updates preserve peak evidence and score observations.
8. Latest signal state survives session stop.
9. UI polls the timeline and exposes the current signal metrics.
10. No Whisper/LLM process is required during live monitoring.

## Calibration dataset

The weights and thresholds are initial heuristic values. Before claiming editorial accuracy, collect real streams across gaming, conversational/react and podcast/interview formats. Manually label interesting moments and obvious non-events. Measure candidate recall, false candidates per hour, event onset error, and post-stream minutes requiring human review. Optimize for recall first, then reduce false positives without losing calm monologues.
