# Quick Scan & Creator Studio architecture — v0.18.0

## Goal
Find promising moments in a long Twitch VOD without forcing the user to run full ASR over the entire recording and automatically assemble a complete montage. Discovery, human selection and export are separate steps.

## Input and timebase
- Source is an existing Twitch VOD record in the local media library.
- The UI supports whole-VOD mode or absolute `HH:MM:SS` start/end.
- Server validates `0 <= start < end <= duration`, with a minimum 3-second interval.
- The range is stored in the remote-auto checkpoint signature. Resume is permitted only for the same source, scan mode, backend and range.
- Candidate timestamps remain absolute VOD seconds, not range-relative seconds.

## Radar
- Uses `scan_mode=fast_audio`, `backend=audio`.
- Resolves a Twitch audio/HLS stream and decodes bounded PCM windows with FFmpeg.
- No Whisper, LLM or full MP4 VOD download.
- Candidate scoring is acoustic/heuristic. No video frames are analyzed in Radar.
- Progress is computed against the selected range; ETA uses measured `speed_x`.

## Deep Scan
- Uses the same bounded PCM pipeline with `backend=speech`.
- faster-whisper transcribes speech in the selected range.
- It is audio + ASR, not computer vision and not CS2 event recognition.
- Ollama review is disabled for this quick discovery flow.

## Partial rescan merge
- Full scans retain existing replacement behavior.
- Partial scans replace candidates and transcript segments that substantially overlap the scanned interval.
- Existing candidates outside the range are retained.
- Stable candidate IDs are matched by time overlap and transcript similarity where available, preserving review decisions for unchanged candidates.
- Monologue records are not overwritten by discovery-only Quick Scan.

## Candidate Browser
- Reads persisted highlights for the selected VOD.
- Candidate signal breakdown and transcript/reason are shown without claiming semantic certainty.
- The timeline maps candidate positions against full VOD duration.
- Preview opens the actual Twitch player at the absolute timestamp.
- Top-10 selection ranks by signal score and rejects heavily overlapping candidates.
- Start/end edits are validated before export.

## Quick Export
- `POST /api/jobs/quick-export` accepts 1–20 selected candidate IDs and optional edited absolute boundaries.
- Job validates candidate ownership, source duration, boundaries and previous rejection decisions.
- Each selected range is downloaded with yt-dlp in HQ; the entire VOD is not downloaded.
- FFmpeg renders one MP4 per candidate; default is 9:16 contain to preserve the full gameplay frame.
- FFprobe and sampled decode validate technical structure; a JSON audit record is written.
- Successful exports are saved individually and mark their candidate approved.

## UI principles
- Main navigation contains only the core production destinations.
- Technical tools are grouped under a collapsed secondary section.
- Four visible workflow steps: source, scan, select, export.
- Session mission counter and progress are motivational UI, not quality scores.
- Signal bars and the VOD timeline are based on candidate metadata; the preview uses the real Twitch VOD.
- The visual transfer from Esports Quant is limited to palette, shell, cards, typography, focus/hover and motion patterns.

## Accuracy boundary
Radar can miss quiet moments. Deep Scan improves speech context but still does not understand game state. Scores are heuristic. Real Twitch HLS seek boundaries, network behavior and long-VOD throughput must be measured on the target Windows machine.
