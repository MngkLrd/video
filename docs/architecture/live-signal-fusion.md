# Live Scout — low-cost signal fusion (MVP)

## Product decision

Do not run Whisper or an LLM continuously during a live stream.

The live task is to discover candidate moments cheaply, not to understand every word. Whisper and semantic review run after the stream, only on selected VOD ranges.

## Signal extraction

All signals use one monotonic capture clock and emit timestamped measurements.

### 1. Audio

**v0.13 implementation:** a browser AudioWorklet emits RMS, peak and zero-crossing measurements at roughly 100 ms intervals. Web Audio AnalyserNode supplies a broad speech-band energy ratio. The client aggregates these and sends scalar measurements to the local server about once per second.

A heuristic estimates voice-like activity and uninterrupted speech runs. It is not a trained VAD and does not transcribe words. Silero/WebRTC VAD may be benchmarked later, but is not part of this release.

Do not treat loudness spikes as proof of excitement. Game effects, music, alerts and microphone gain changes can all cause peaks. Voice-aware features and corroborating chat activity should raise confidence.

### 2. Chat

**v0.13 implementation:** OCR of a user-selected chat region is the primary chat input. The browser sends a small JPEG crop to the local server about every two seconds; RapidOCR runs locally when installed. Direct Twitch chat via IRC/EventSub is a future optional adapter requiring Twitch authorization.

Measurements per rolling 5 s, 15 s and 30 s window:

- new messages per second;
- unique chatters;
- ratio of unique chatters to total messages;
- emote/repetition/spam ratio;
- burst strength relative to the stream's adaptive baseline.

For OCR, deduplicate a message across frames using normalized text + region + short time window. A message visible in five consecutive sampled frames counts once, not five times.

### 3. Video

**v0.13 implementation:** sample a low-resolution frame locally at approximately 1 fps and calculate a frame-difference score. The full frame is not uploaded or persisted. Only the user-selected chat ROI is sent to the local server for OCR. Game-event understanding and vision-language models are not implemented.

## Candidate rules

Use score fusion, not a hard AND gate. Signals are evidence with independent confidence and quality metadata.

High-priority candidate patterns:

1. **Chat burst + speech activity** — strong evidence of an audience response to something being said.
2. **Chat burst + loudness/voice change** — possible reaction or surprising event.
3. **Long uninterrupted speech + moderate chat activity** — likely a useful monologue or discussion, even without loudness spikes.
4. **Strong voice/loudness change + visual change** — possible event even when chat is quiet.
5. **Long speech alone** — create a lower-priority context candidate, not an automatic drop.
6. **Chat burst alone** — create a provisional candidate and wait for surrounding audio/video context.
7. **Loudness peak alone** — weak evidence only; do not promote automatically.

A calm, informative monologue must not be discarded just because the chat is quiet. Conversely, high chat activity can be spam or routine emote activity and must be normalized against its baseline.

## Adaptive baselines

Every stream has different microphone gain, chat size and audience behavior. Avoid universal fixed thresholds.

Maintain robust rolling baselines:
- audio loudness median and percentile bands;
- speech ratio and longest speech-run distribution;
- chat messages/sec and unique-chatters/sec;
- visual activity baseline.

Use warm-up observations before strong decisions. When a stream changes scene or audio mix, allow the baseline to adapt gradually rather than immediately treating the change as a permanent spike.

## Candidate windowing

When a trigger occurs:
- include configurable pre-roll (initially 20–30 seconds);
- keep extending while the event remains active;
- add post-roll (initially 30–60 seconds);
- merge overlapping candidate windows;
- preserve separate evidence peaks within a merged window.

These are initial defaults for testing, not fixed editorial limits.

## Cheap live mode vs detailed post-stream mode

### During stream — implemented in v0.13
- user-selected tab/window capture through `getDisplayMedia()`;
- optional chat-region OCR;
- RMS, peak, zero-crossing and heuristic voice-like activity;
- low-rate local video sampling and frame-difference score;
- event fusion and SQLite timeline persistence.

No full transcription, no Whisper, no LLM, and no full-stream recording. A candidate ring buffer is not implemented yet.

### After stream — planned next milestone
- resolve archived VOD;
- align live timestamps to VOD timestamps using multiple anchors;
- merge candidate windows and add editorial handles;
- selectively download high-quality ranges;
- run Whisper only on selected ranges;
- use Ollama for contextual review where needed;
- run Duration-First Director and Fast Assembly.

In v0.13 the user can save the VOD URL to the session, but automatic alignment and selective download are not yet connected.

This is where word-level context and semantic understanding are worth the cost.

## Resource priorities

1. Capture and timestamp continuity.
2. Chat ingestion and cheap feature extraction.
3. Lightweight voice-like activity and candidate event fusion.
4. Low-rate visual sampling.
5. Optional post-stream ASR / semantic review.

Queues must be bounded. If the machine falls behind, reduce visual sampling and pause optional work before compromising capture or timestamp integrity.

## Initial candidate score (configurable)

Do not hard-code final weights until the benchmark set exists. A starting score can be a weighted combination of normalized signals:

- chat burst strength;
- unique chatter burst;
- VAD speech ratio;
- longest speech run;
- relative loudness change;
- visual scene/motion change;
- cross-signal coincidence.

Apply penalties for obvious spam/repetition and isolated loud transients without voice/chat evidence.

Keep detector confidence separate from editorial usefulness. A candidate may have high detection confidence but still be ordinary content; post-stream ASR/semantic review can decide that.

## Acceptance tests

1. A calm 90-second monologue is retained as a low/medium-priority candidate even with quiet chat.
2. A 10-second chat burst coinciding with speech raises candidate priority.
3. A loud game explosion without speech or chat does not become a high-priority candidate.
4. Chat OCR does not count the same visible message repeatedly.
5. A fast chat burst with emote spam is down-weighted.
6. A streamer's microphone gain change does not permanently trigger high loudness.
7. Candidate windows include pre-roll and post-roll and overlapping windows merge.
8. Audio, chat and video events share a monotonic timebase.
9. Live capture continues when optional vision or post-stream analysis is paused.
10. No Whisper/LLM process is required while the live stream is being monitored.

## Calibration dataset

Before claiming accuracy, collect a small set of real streams across:
- gaming;
- conversational/react;
- podcast/interview.

For each, manually mark a modest number of moments and obvious non-events. Measure candidate recall, false candidates per hour, event onset error, and post-stream minutes requiring human review. Optimize for recall first, then reduce false positives without losing calm monologues.
