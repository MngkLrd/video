# Twitch AI Clipper

Local-first Windows application for automatic Twitch VOD and livestream highlight discovery, long-form compilation and short-form clip export.

## Current baseline

- Last packaged baseline: **v0.11 Progressive Discovery**
- Source snapshot: `Twitch_AI_Clipper_v0.11_Progressive_Discovery.zip`
- Snapshot SHA-256: `defd3ebe7eafef8450a540258ffb82ea47734c40c69f6b9bcc0ce7830690d23d`
- Snapshot contains 57 files.
- v0.11 progressively exposes heuristic candidates and a draft Duration-First plan while the VOD audio is being scanned.
- Global speech correlation, optional Ollama semantic review and final assembly still happen after the full scan.

The packaged v0.11 source snapshot is the reference baseline for the next code import. Do not treat this repository bootstrap commit as the application source import.

## Product direction

Two input modes share one editorial pipeline:

1. **VOD mode** — analyze an existing Twitch VOD, build a Duration-First compilation and export selected ranges.
2. **Live Scout mode** — monitor a user-selected Twitch tab or application window while a stream is live; detect candidate moments from chat activity, audio and sampled video; later align candidates to the archived VOD and download only the required high-quality ranges.

The product is intended for gaming, conversational streams, podcasts, reactions, reviews and other formats. Genre profiles may tune signal weights, but the default workflow remains universal.

## Development principles

- Preserve the existing VOD workflow and its checkpoints.
- Keep capture opt-in and limited to the exact tab/window selected by the user.
- Do not record the full six-hour source by default.
- Keep ASR responsive; semantic and vision workloads must use bounded queues and a resource scheduler.
- Distinguish heuristic candidates from semantically reviewed candidates.
- Never claim real-world performance until tested on a real Windows machine and Twitch source.
- Work on feature branches; do not develop directly on `main`.

## Roadmap

- **v0.12** — progressive semantic review, persistent candidate/event store, bounded LLM scheduler.
- **v0.13** — Live Scout MVP: single-source capture, audio activity, chat burst detection, low-rate visual sampling and event timeline.
- **v0.14** — live-to-VOD timebase alignment, selective high-quality range download and automatic assembly.

See `docs/architecture/live-scout.md` and `docs/roadmap.md`.
