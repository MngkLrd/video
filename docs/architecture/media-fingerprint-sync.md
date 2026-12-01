# Media Fingerprint Synchronization — proposed technical architecture

**Status: design only.** This document describes the intended v0.17 implementation. It does not confirm that the code, database migration, API endpoint or UI has shipped.

## Capture-side descriptor

The planned MV3 offscreen document samples the selected Twitch tab audio through Web Audio. At 2 Hz it emits a 16-dimensional normalized log-spectral vector and RMS quality. The bands are logarithmically distributed from approximately 90 to 7600 Hz. Vectors are mean-centered and L2-normalized to reduce microphone gain differences.

Only the compact descriptor and quality value should be sent to the loopback application API. Raw PCM/audio must never be persisted. The API must accept the fingerprint endpoint only from the authorized extension origin with the per-install token. SQLite is intended to store one descriptor per half-second tick in `live_audio_fingerprints`.

## VOD-side descriptor

The job should resolve the archived VOD audio stream to the least-expensive available HLS representation. It should decode only a bounded time window around each expected anchor into mono 16 kHz PCM using FFmpeg. The same 16-band log-spectral descriptor is calculated over 0.5-second ticks.

The initial wall-clock/manual mapping is used only to center the search window. The user can choose ±60, ±120, ±180 or ±300 seconds.

## Anchor selection

Select up to three 18-second live windows at separated positions. Windows require:
- continuous half-second timestamps;
- sufficient non-silent audio coverage;
- spectral variation, to avoid steady music/tone/noise becoming a misleading anchor.

A single anchor can refine a constant offset but cannot estimate drift. Multiple anchors support drift estimation.

## Match

For each candidate lag, the matcher computes:
- cosine similarity between corresponding normalized spectral vectors;
- similarity between normalized spectral changes across adjacent ticks;
- valid-audio coverage.

The intended combined score uses 72% spectral similarity and 28% spectral-change similarity. A non-maximum-suppressed second-best peak supplies an ambiguity margin. A low-motion sequence is rejected because repeated music/noise can otherwise create false confidence.

## Time map

Matched anchors provide pairs `(live_seconds, vod_seconds)`. A robust fit:
- rejects implausible pairwise slopes;
- estimates a median slope/intercept;
- removes residual outliers;
- stores accepted anchors and residual-derived uncertainty.

Recovery uses piecewise interpolation between anchors and local-slope extrapolation outside them. If a single anchor is accepted, only a constant offset is used. If no reliable match is found, the previous wall-clock/manual alignment remains unchanged.

## Job lifecycle

`live_fingerprint_align` is intended to be a normal background job with progress, cancellation and error reporting. Each VOD audio range must be bounded and decoded in memory; no complete VOD MP4 should be downloaded. The FFmpeg reader must use a bounded queue and a cancellable child process.

## Accuracy boundary

The search grid is 0.5 seconds. This is not a guarantee of 0.5-second source accuracy. Twitch HLS seek behavior, segment boundaries, player buffering and audio transcode differences must be validated on real VODs. This is a timestamp refinement stage, not a proof of frame-accurate synchronization.
