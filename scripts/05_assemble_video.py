"""Assemble 1080p30 MP4: anti-jitter 2688x1536 Ken Burns, chunked 0.9s xfade cross-dissolves, bottom-right logo watermark, ZERO burned-in captions."""
import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PIL import Image, ImageDraw

CHUNK_SIZE = 8


def run_cmd(cmd: list[str], label: str) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed ({label}):\n{res.stderr[-1500:]}")


def make_placeholder(out_path: Path, width: int, height: int) -> None:
    img = Image.new("RGB", (width, height), (12, 16, 24))
    draw = ImageDraw.Draw(img)
    draw.rectangle([(48, 48), (width - 48, height - 48)], outline=(60, 74, 96), width=3)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")


def render_clip(
    img_path: Path,
    out_mp4: Path,
    dur: float,
    width: int,
    height: int,
    fps: int,
    zoom_in: bool,
) -> None:
    """Render one smooth, jitter-free Ken Burns clip (upscale to 2688x1536 before zoompan)."""
    frames = max(int(round(dur * fps)), fps)
    up_w, up_h = 2688, 1536
    if zoom_in:
        z_expr = f"min(1.0+0.14*on/{frames},1.14)"
    else:
        z_expr = f"max(1.14-0.14*on/{frames},1.0)"
    vf = (
        f"scale={up_w}:{up_h}:force_original_aspect_ratio=increase,"
        f"crop={up_w}:{up_h},"
        f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps},"
        f"setsar=1,eq=contrast=1.06:saturation=1.05:brightness=-0.02,"
        f"fps={fps},format=yuv420p"
    )
    cmd = [
        "ffmpeg", "-y",
        "-i", str(img_path),
        "-vf", vf,
        "-frames:v", str(frames),
        "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-r", str(fps), "-pix_fmt", "yuv420p",
        str(out_mp4),
    ]
    run_cmd(cmd, label=out_mp4.stem)


def xfade_group(clips: list[Path], spans: list[float], fade_dur: float, out_mp4: Path, fps: int) -> None:
    """Chain a small group of clips with exact fade cross-dissolves (low RAM, exact sync)."""
    if len(clips) == 1:
        run_cmd(["ffmpeg", "-y", "-i", str(clips[0]), "-c", "copy", str(out_mp4)], label=f"copy_{out_mp4.stem}")
        return
    inputs = []
    fc_parts = []
    for i, cp in enumerate(clips):
        inputs += ["-i", str(cp)]
        fc_parts.append(f"[{i}:v]settb=AVTB,fps={fps},format=yuv420p[v{i}]")
    prev = "[v0]"
    cum_offset = 0.0
    for i in range(1, len(clips)):
        cum_offset += spans[i - 1]
        nxt = f"[v{i}]"
        lbl = "[vout]" if i == len(clips) - 1 else f"[vx{i}]"
        fc_parts.append(
            f"{prev}{nxt}xfade=transition=fade:duration={fade_dur:.3f}:offset={cum_offset:.3f}{lbl}"
        )
        prev = lbl
    cmd = [
        "ffmpeg", "-y", *inputs,
        "-filter_complex", ";".join(fc_parts),
        "-map", "[vout]",
        "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-r", str(fps), "-pix_fmt", "yuv420p",
        str(out_mp4),
    ]
    run_cmd(cmd, label=out_mp4.stem)


def assemble(episode_dir: Path, fade_dur: float = 0.9) -> Path:
    root = episode_dir.parent.parent
    data = json.loads((episode_dir / "episode.json").read_text(encoding="utf-8"))
    width = int(data.get("width", 1920))
    height = int(data.get("height", 1080))
    fps = int(data.get("fps", 30))

    images_dir = episode_dir / "images"
    audio_dir = episode_dir / "audio"
    out_dir = episode_dir / "output"
    tmp_dir = out_dir / "_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    master_wav = audio_dir / "master_audio.wav"
    tl_path = audio_dir / "timeline.json"
    if not master_wav.exists() or not tl_path.exists():
        raise FileNotFoundError("Missing master_audio.wav or timeline.json — run 02_generate_voice.py first.")

    timeline = json.loads(tl_path.read_text(encoding="utf-8"))
    tl_scenes = timeline["scenes"]
    n = len(tl_scenes)
    if n == 0:
        raise RuntimeError("Timeline has 0 scenes.")

    # Guard fade duration against any unexpectedly short beat & snap everything to exact frame boundaries (zero drift!)
    raw_spans = [float(x["span"]) for x in tl_scenes]
    safe_fade = 0.0 if n == 1 else round(min(fade_dur, max(0.25, min(raw_spans) * 0.35)) * fps) / fps
    fade_frames = int(round(safe_fade * fps))
    span_frames = [max(fade_frames + 1, int(round(s * fps))) for s in raw_spans]
    spans = [sf / float(fps) for sf in span_frames]

    # Render each clip padded by +safe_fade (except final clip) so every crossfade lands on exact beat
    jobs = []
    clips: list[Path] = []
    for idx, item in enumerate(tl_scenes):
        sid = int(item["id"])
        img_path = images_dir / f"shot_{sid:02d}.png"
        if not img_path.exists():
            jpg_alt = images_dir / f"shot_{sid:02d}.jpg"
            if jpg_alt.exists():
                img_path = jpg_alt
            else:
                img_path = tmp_dir / f"placeholder_{sid:02d}.png"
                make_placeholder(img_path, width, height)
        clip_dur = (span_frames[idx] + (fade_frames if idx < n - 1 else 0)) / float(fps)
        clip_mp4 = tmp_dir / f"clip_{sid:02d}.mp4"
        clips.append(clip_mp4)
        jobs.append((img_path, clip_mp4, clip_dur, width, height, fps, (idx % 2 == 0)))

    print(f"[ASM] Rendering {n} anti-jitter Ken Burns clips (fade={safe_fade}s, zoom 2688x1536 -> {width}x{height})...", flush=True)
    with ThreadPoolExecutor(max_workers=2) as ex:
        futs = [ex.submit(render_clip, *j) for j in jobs]
        done = 0
        for f in as_completed(futs):
            f.result()
            done += 1
            if done == 1 or done % 10 == 0 or done == n:
                print(f"[ASM] Clips done: {done}/{n}", flush=True)

    # Hierarchical chunked xfade so 80+ scenes never blow up FFmpeg RAM
    cur_clips = clips
    cur_spans = spans
    pass_idx = 0
    while len(cur_clips) > 1:
        next_clips, next_spans = [], []
        for g_idx, start_i in enumerate(range(0, len(cur_clips), CHUNK_SIZE)):
            batch_c = cur_clips[start_i : start_i + CHUNK_SIZE]
            batch_s = cur_spans[start_i : start_i + CHUNK_SIZE]
            g_mp4 = tmp_dir / f"xf_p{pass_idx}_g{g_idx:02d}.mp4"
            xfade_group(batch_c, batch_s, safe_fade, g_mp4, fps)
            next_clips.append(g_mp4)
            next_spans.append(sum(batch_s))
        cur_clips, cur_spans = next_clips, next_spans
        print(f"[ASM] Crossfade pass {pass_idx}: merged into {len(cur_clips)} chunk(s).", flush=True)
        pass_idx += 1

    merged_video = cur_clips[0]
    logo_path = root / "assets" / "logo.png"
    final_mp4 = out_dir / f"final_{episode_dir.name}.mp4"

    # Zero burned-in captions! Only subtle bottom-right PNG logo watermark + mastered dry audio
    if logo_path.exists():
        fc = (
            f"[1:v]scale=110:-1,format=rgba,colorchannelmixer=aa=0.82[wm];"
            f"[0:v][wm]overlay=W-w-30:H-h-30[vfinal]"
        )
        cmd = [
            "ffmpeg", "-y",
            "-i", str(merged_video),
            "-i", str(logo_path),
            "-i", str(master_wav),
            "-filter_complex", fc,
            "-map", "[vfinal]", "-map", "2:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-movflags", "+faststart",
            "-shortest",
            str(final_mp4),
        ]
    else:
        cmd = [
            "ffmpeg", "-y",
            "-i", str(merged_video),
            "-i", str(master_wav),
            "-map", "0:v", "-map", "1:a",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-movflags", "+faststart",
            "-shortest",
            str(final_mp4),
        ]

    print("[ASM] Applying bottom-right logo watermark & muxing mastered narration...", flush=True)
    run_cmd(cmd, label="final_mux")
    print(f"[ASM] Done! {final_mp4} ({final_mp4.stat().st_size // (1024 * 1024)} MB)", flush=True)
    return final_mp4


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", required=True)
    parser.add_argument("--fade", type=float, default=0.9)
    args = parser.parse_args()
    assemble(Path(__file__).resolve().parent.parent / "episodes" / args.episode, fade_dur=args.fade)


if __name__ == "__main__":
    main()
