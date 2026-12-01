# v0.11 baseline record

## Artifact

- File: `Twitch_AI_Clipper_v0.11_Progressive_Discovery.zip`
- SHA-256: `defd3ebe7eafef8450a540258ffb82ea47734c40c69f6b9bcc0ce7830690d23d`
- ZIP size: 187,988 bytes
- File count: 57
- Uncompressed file payload reported by ZIP: 559,101 bytes

## Verified from source and release notes

- The fast VOD path reads Twitch HLS audio through FFmpeg and sends bounded PCM blocks to faster-whisper.
- A preliminary heuristic snapshot is saved after each completed ASR block.
- The UI can request the preliminary discovery snapshot while the job is still running.
- The checkpoint stores transcript segments, scene candidates and the provisional plan.
- Global `correlate_takes`, final ranking, optional Ollama review and export occur after the full scan.
- v0.11 does not monitor a live broadcast and does not capture a browser tab or application window.

## Existing reusable components

- `clipper/fast_scan.py`: HLS audio stream and bounded PCM pipeline.
- `clipper/progressive.py`: provisional Duration-First snapshot.
- `clipper/jobs.py`: remote VOD scan orchestration, checkpointing, final semantic review and HQ range downloads.
- `clipper/analysis.py`: faster-whisper and Ollama text reranking.
- `clipper/vision.py`: low-rate frame sampling and optional local Ollama still-image review.
- `clipper/timing.py`: logical audio continuity ledger and sampled join decode checks.
- `clipper/storage.py`: SQLite repository; currently has no dedicated live-event/semantic-queue tables.
- `web/app.js` and `web/index.html`: local UI.

## QA status from packaged QA report

- 98 tests passed when run in groups.
- One monolithic full-suite run exceeded the test environment's wait limit on a heavy remote-export integration; the relevant grouped test completed successfully.
- Not verified: real six-hour Twitch VOD on Windows, real faster-whisper throughput on the target PC, concurrent Ollama/ASR load, and real VOD timestamp accuracy.

## Source import status

This commit records the baseline metadata and SHA-256 only. The 57-file application source snapshot still needs to be imported into the repository before code changes are committed here. Do not describe this repository as containing the v0.11 application source until that import is complete.
