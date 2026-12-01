#!/usr/bin/env python3
"""One-off Twitch VOD to vertical Shorts using Whisper, audio ranking and FFmpeg."""
import argparse, csv, json, math, os, re, subprocess, textwrap, wave
from pathlib import Path
import numpy as np

CUES = set("бля блядь ебать ахуеть охуеть пиздец жесть капец нихуя давай есть забрал убил победа клатч камбэк разнес разнёс вынес сейв изи красиво what wow holy shit fuck damn insane crazy clutch ace win won lets go".split())

def run(cmd, capture=False):
    print("$", " ".join(map(str, cmd)), flush=True)
    return subprocess.run(cmd, check=True, text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None)

def one(folder, pattern):
    files = sorted(Path(folder).glob(pattern))
    if not files:
        raise RuntimeError(f"Missing {pattern} in {folder}")
    return files[0]

def stamp(t, srt=False):
    ms = max(0, round(float(t) * 1000))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, milli = divmod(rem, 1000)
    return f"{h:02}:{m:02}:{s:02},{milli:03}" if srt else f"{h:02}:{m:02}:{s:02}"

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--out", default="out")
    p.add_argument("--work", default="work")
    p.add_argument("--clips", type=int, default=8)
    p.add_argument("--seconds", type=int, default=42)
    p.add_argument("--model", default="small")
    a = p.parse_args()
    out, work = Path(a.out), Path(a.work)
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)

    meta = json.loads(run(["yt-dlp", "--no-warnings", "--no-playlist", "--retries", "10",
        "--dump-single-json", "--skip-download", a.url], True).stdout)
    duration = float(meta.get("duration") or 0)
    title = meta.get("title") or "Twitch VOD"
    if duration < 60:
        raise RuntimeError(f"VOD duration missing or too short: {duration}")
    print(f"VOD: {title} | {stamp(duration)}", flush=True)

    run(["yt-dlp", "--no-warnings", "--no-playlist", "--retries", "10",
        "--fragment-retries", "10", "-f", "bestaudio/best",
        "-o", str(work / "audio.%(ext)s"), a.url])
    source = one(work, "audio.*")
    wavfile = work / "analysis.wav"
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
        "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wavfile)])

    rms = []
    with wave.open(str(wavfile), "rb") as w:
        rate = w.getframerate()
        duration = min(duration, w.getnframes() / rate)
        while True:
            raw = w.readframes(int(rate * .25))
            if not raw:
                break
            x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
            if x.size:
                rms.append(float(np.sqrt(np.mean(x*x) + 1e-12)))
    rms = np.asarray(rms, dtype=np.float32)
    if not rms.size:
        raise RuntimeError("No audio data in VOD")

    from faster_whisper import WhisperModel
    threads = max(1, min(4, os.cpu_count() or 2))
    print(f"Transcribing with faster-whisper {a.model}, CPU int8", flush=True)
    model = WhisperModel(a.model, device="cpu", compute_type="int8",
                         cpu_threads=threads, num_workers=1)
    it, info = model.transcribe(str(wavfile), beam_size=3, vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 450, "speech_pad_ms": 180},
        condition_on_previous_text=False)
    segs = [(float(s.start), float(s.end), (s.text or "").strip())
            for s in it if (s.text or "").strip() and s.end > s.start]
    print(f"ASR segments: {len(segs)}; language={getattr(info, 'language', 'unknown')}", flush=True)
    if not segs:
        raise RuntimeError("Speech not detected in VOD")

    db = 20 * np.log10(np.maximum(rms, 1e-5))
    baseline = float(np.median(db))
    dynamic = max(3.0, float(np.percentile(db, 95)) - baseline)
    candidates = []
    for start in np.arange(0, max(.01, duration-a.seconds)+.01, 5.0):
        end = min(duration, float(start)+a.seconds)
        local = db[int(start/.25):max(int(start/.25)+1, int(math.ceil(end/.25)))]
        speech = words = cues = punctuation = 0
        texts = []
        for s0, s1, text in segs:
            overlap = max(0.0, min(end, s1)-max(float(start), s0))
            if overlap:
                speech += overlap
                texts.append(text)
                ws = re.findall(r"[\w'-]+", text.lower())
                words += len(ws)
                cues += sum(w.strip("'-") in CUES for w in ws)
                punctuation += text.count("!") + text.count("?")
        if speech < 7 or words < 8 or not local.size:
            continue
        ratio = min(1.0, speech/(end-float(start)))
        p90, p98, median = (float(np.percentile(local, q)) for q in (90, 98, 50))
        energy = float(np.clip((p90-baseline+5)/22, 0, 1))
        peak = float(np.clip((p98-median)/dynamic, 0, 1))
        density = float(np.clip(ratio/.62, 0, 1))
        rate = float(np.clip((words/(end-float(start)))/2.8, 0, 1))
        excitement = float(np.clip((cues*.7+punctuation*.25)/4, 0, 1))
        score = .34*density + .23*energy + .13*peak + .20*excitement + .10*rate
        candidates.append((score, float(start), end, ratio, words, cues, " ".join(texts)))
    candidates.sort(reverse=True)
    selected = []
    for c in candidates:
        if all(abs(c[1]-x[1]) >= a.seconds*.85 for x in selected):
            selected.append(c)
        if len(selected) >= a.clips:
            break
    selected.sort(key=lambda x: x[1])
    if not selected:
        raise RuntimeError("No speech-heavy highlight windows found")

    manifest = {"title": title, "source_url": a.url,
        "language": getattr(info, "language", "unknown"),
        "selection": "speech density + relative loudness + transcript reaction cues", "clips": []}
    for i, c in enumerate(selected, 1):
        score, start, end, ratio, words, cues, transcript = c
        name = f"short_{i:02}_{stamp(start).replace(':', '-')}"
        raw_template = work / f"{name}_raw.%(ext)s"
        section = f"*{start:.3f}-{end:.3f}"
        print(f"Rendering {i}/{len(selected)}: {stamp(start)}-{stamp(end)} score={score:.3f}", flush=True)
        run(["yt-dlp", "--no-warnings", "--no-playlist", "--retries", "10",
            "--fragment-retries", "10", "--force-overwrites", "--download-sections", section,
            "--force-keyframes-at-cuts", "-f", "best", "--merge-output-format", "mp4",
            "-o", str(raw_template), a.url])
        raw = one(work, name + "_raw.*")
        srt = work / f"{name}.srt"
        rows = []
        for s0, s1, text in segs:
            lo, hi = max(start, s0), min(end, s1)
            if hi <= lo:
                continue
            wrapped = textwrap.wrap(re.sub(r"\s+", " ", text).strip(), width=34,
                                    break_long_words=False) or [text]
            if len(wrapped) > 2:
                wrapped = [wrapped[0], " ".join(wrapped[1:])]
            rows.append(f"{len(rows)+1}\n{stamp(lo-start, True)} --> {stamp(hi-start, True)}\n" +
                        "\n".join(wrapped))
        srt.write_text("\n\n".join(rows) + "\n", encoding="utf-8")
        sub = str(srt.resolve()).replace("\\", "\\\\").replace(":", r"\:").replace("'", r"\'")
        filt = ("[0:v]split=2[bg][fg];[bg]scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,boxblur=32:12,eq=brightness=-0.10:saturation=0.82[bgv];"
            "[fg]scale=1080:-2:flags=lanczos[fgv];[bgv][fgv]overlay=(W-w)/2:(H-h)/2:shortest=1[base];"
            f"[base]subtitles=filename='{sub}':force_style='FontName=DejaVu Sans,FontSize=44,Bold=1,"
            "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=3,Shadow=1,"
            "Alignment=2,MarginV=320'[v]")
        dest = out / f"{name}.mp4"
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw),
            "-filter_complex", filt, "-map", "[v]", "-map", "0:a?", "-c:v", "libx264",
            "-preset", "veryfast", "-crf", "20", "-r", "30", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-movflags", "+faststart", "-shortest", str(dest)])
        manifest["clips"].append({"file": dest.name, "start_time": stamp(start),
            "end_time": stamp(end), "score": round(score, 4), "speech_ratio": round(ratio, 4),
            "word_count": words, "reaction_cues": cues, "transcript": transcript})

    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    with (out / "clips.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["file", "start_time", "end_time", "score", "speech_ratio", "word_count", "transcript"])
        writer.writeheader()
        for row in manifest["clips"]:
            writer.writerow({k: row.get(k, "") for k in writer.fieldnames})
    print(f"Created {len(selected)} Shorts in {out}", flush=True)

if __name__ == "__main__":
    main()
