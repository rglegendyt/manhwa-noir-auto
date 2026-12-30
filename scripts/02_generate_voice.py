"""Master solo Hindi noir narration (svara-tts-v1 WAVs from Kaggle, clean dry edge-tts fallback), stitch timeline & soft SRT."""
import argparse
import asyncio
import json
import random
import subprocess
import wave
from pathlib import Path

import edge_tts

# Exact post-processing profile for deep clean noir narration
MASTER_AF = "highpass=f=80,acompressor=threshold=-18dB:ratio=3,loudnorm=I=-14:TP=-1.5:LRA=11"
TRIM_AF = (
    "silenceremove=start_periods=1:start_silence=0.05:start_threshold=-45dB,"
    "areverse,silenceremove=start_periods=1:start_silence=0.08:start_threshold=-45dB,areverse"
)
SAMPLE_RATE = 44100


def run_ffmpeg(cmd: list[str], label: str) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed ({label}):\n{res.stderr[-1000:]}")


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def fallback_edge_tts(text: str, out_mp3: Path) -> None:
    """Clean, un-pitch-shifted dry Hindi male fallback only if a Kaggle svara-tts-v1 WAV is missing."""
    async def _go() -> None:
        for attempt in range(1, 5):
            voice = "hi-IN-MadhurNeural" if attempt <= 3 else "en-IN-PrabhatNeural"
            try:
                comm = edge_tts.Communicate(text, voice=voice, rate="+0%", pitch="+0Hz")
                await comm.save(str(out_mp3))
                if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                    return
            except Exception as e:
                out_mp3.unlink(missing_ok=True)
                await asyncio.sleep(min(10.0, 2.0 * attempt) + random.uniform(0.2, 0.8))
                print(f"  [VO] edge-tts fallback retry {attempt}/4 ({e})", flush=True)
        raise RuntimeError("Fallback edge-tts failed.")
    asyncio.run(_go())


def normalize_scene_wav(src: Path, dst: Path, delivery: str) -> None:
    """Convert raw scene audio to 44.1kHz mono PCM, trim dead air, subtle layered shout ONLY on peak shout."""
    if delivery == "shout":
        # Subtle deep double-layer (+0dB dry + -12dB pitched down 2.5 semitones) for climax shout
        fc = (
            f"[0:a]{TRIM_AF},aresample={SAMPLE_RATE},asplit=2[a1][a2];"
            f"[a2]asetrate={int(SAMPLE_RATE * 0.865)},aresample={SAMPLE_RATE},atempo={1.0 / 0.865:.4f},volume=0.28[alow];"
            f"[a1][alow]amix=inputs=2:duration=first:normalize=0,volume=1.0,"
            f"highpass=f=75,acompressor=threshold=-18dB:ratio=3[out]"
        )
        run_ffmpeg(
            ["ffmpeg", "-y", "-i", str(src), "-filter_complex", fc, "-map", "[out]", "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(dst)],
            label=f"norm_shout_{src.stem}",
        )
    else:
        af = f"{TRIM_AF},aresample={SAMPLE_RATE},highpass=f=80,acompressor=threshold=-18dB:ratio=3"
        run_ffmpeg(
            ["ffmpeg", "-y", "-i", str(src), "-af", af, "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(dst)],
            label=f"norm_{src.stem}",
        )


def make_silence_wav(path: Path, seconds: float) -> None:
    n = max(1, int(round(seconds * SAMPLE_RATE)))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"\x00\x00" * n)


def fmt_srt_time(sec: float) -> str:
    ms_total = max(0, int(round(sec * 1000)))
    h, rem = divmod(ms_total, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(scenes: list[dict], starts: list[float], out_path: Path) -> None:
    blocks = []
    for idx, (sc, st) in enumerate(zip(scenes, starts), start=1):
        en = st + float(sc["spoken_duration"])
        blocks.append(f"{idx}\n{fmt_srt_time(st)} --> {fmt_srt_time(en)}\n{sc['narration'].strip()}\n")
    out_path.write_text("\n".join(blocks), encoding="utf-8")


def run(episode_dir: Path, force: bool = False) -> None:
    root = episode_dir.parent.parent
    ep_json = episode_dir / "episode.json"
    data = json.loads(ep_json.read_text(encoding="utf-8"))
    audio_dir = episode_dir / "audio"
    clean_dir = audio_dir / "_clean"
    audio_dir.mkdir(parents=True, exist_ok=True)
    clean_dir.mkdir(parents=True, exist_ok=True)

    edge_fallbacks = 0
    clean_parts: list[Path] = []
    scene_starts: list[float] = []
    scene_spans: list[float] = []
    cursor = 0.0

    for sc in data["scenes"]:
        sid = int(sc["id"])
        raw_wav = audio_dir / f"scene_{sid:02d}.wav"
        raw_mp3 = audio_dir / f"scene_{sid:02d}.mp3"
        norm_wav = clean_dir / f"scene_{sid:02d}.wav"
        src = raw_wav if (raw_wav.exists() and raw_wav.stat().st_size > 1200) else None

        if src is None:
            if not force and raw_mp3.exists() and raw_mp3.stat().st_size > 1000:
                src = raw_mp3
            else:
                print(f"[VO] Missing Kaggle svara-tts-v1 WAV for scene {sid:02d} — using dry edge-tts fallback.", flush=True)
                fallback_edge_tts(sc["narration"], raw_mp3)
                src = raw_mp3
                edge_fallbacks += 1

        if force or not norm_wav.exists():
            normalize_scene_wav(src, norm_wav, str(sc.get("delivery", "calm")))

        spoken_dur = wav_duration(norm_wav)
        pause_s = min(1.0, max(0.18, float(sc.get("pause_after_s", 0.28))))
        sil_wav = clean_dir / f"sil_{sid:02d}.wav"
        make_silence_wav(sil_wav, pause_s)

        scene_starts.append(round(cursor, 3))
        span = spoken_dur + pause_s
        scene_spans.append(round(span, 3))
        sc["audio_file"] = src.name
        sc["spoken_duration"] = round(spoken_dur, 3)
        sc["duration"] = round(span, 3)

        clean_parts.append(norm_wav)
        clean_parts.append(sil_wav)
        cursor += span

    # Concatenate into one seamless narration track, then master to -14 LUFS with optional ultra-subtle drone
    concat_txt = clean_dir / "voice_concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in clean_parts) + "\n", encoding="utf-8")
    raw_master = clean_dir / "voice_raw.wav"
    run_ffmpeg(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(raw_master)], label="voice_concat")

    amb_vol = min(0.03, max(0.0, float(data.get("ambient_volume", 0.015))))
    amb_path = root / "assets" / "ambient_tension.wav"
    master_wav = audio_dir / "master_audio.wav"
    if amb_vol > 0.0 and amb_path.exists():
        fc = (
            f"[0:a]{MASTER_AF}[av];"
            f"[1:a]aresample={SAMPLE_RATE},volume={amb_vol:.4f}[ab];"
            f"[av][ab]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[aout]"
        )
        run_ffmpeg(
            ["ffmpeg", "-y", "-i", str(raw_master), "-stream_loop", "-1", "-i", str(amb_path), "-filter_complex", fc, "-map", "[aout]", "-ac", "2", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(master_wav)],
            label="master_mix",
        )
    else:
        run_ffmpeg(
            ["ffmpeg", "-y", "-i", str(raw_master), "-af", MASTER_AF, "-ac", "2", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(master_wav)],
            label="master_dry",
        )

    total_dur = round(wav_duration(master_wav), 3)
    timeline = {
        "total_duration": total_dur,
        "ambient_volume": amb_vol,
        "edge_fallbacks": edge_fallbacks,
        "scenes": [
            {
                "id": int(sc["id"]),
                "start": st,
                "span": sp,
                "spoken_duration": sc["spoken_duration"],
            }
            for sc, st, sp in zip(data["scenes"], scene_starts, scene_spans)
        ],
    }
    (audio_dir / "timeline.json").write_text(json.dumps(timeline, indent=2), encoding="utf-8")
    write_srt(data["scenes"], scene_starts, audio_dir / "captions.srt")
    ep_json.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"[VO] Master ready: {master_wav.name} | {total_dur:.1f}s ({total_dur/60:.2f} min) | ambient={amb_vol} | edge_fallbacks={edge_fallbacks}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    run(Path(__file__).resolve().parent.parent / "episodes" / args.episode, force=args.force)


if __name__ == "__main__":
    main()
