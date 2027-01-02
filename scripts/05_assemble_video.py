"""Assemble 1080p30 MP4: dynamic anti-jitter Ken Burns, chapter-aware transitions (fade / fadeblack), subtle animated rain atmosphere, vibrant color grade, optional logo watermark (off by default), ZERO burned-in captions."""
import argparse
import json
import os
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
    motion_mode: int,
    intense: bool,
) -> None:
    """Render one smooth, jitter-free Ken Burns clip (zoom-in, zoom-out, pan-L->R, pan-R->L, drift-up)."""
    frames = max(int(round(dur * fps)), fps)
    up_w, up_h = 2688, 1536
    delta = 0.16 if intense else 0.11
    mode = motion_mode % 5
    if mode == 0:
        z_expr = f"min(1.0+{delta:.2f}*on/{frames},{1.0 + delta:.2f})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif mode == 1:
        z_expr = f"max({1.0 + delta:.2f}-{delta:.2f}*on/{frames},1.0)"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    elif mode == 2:
        z_expr = f"{1.12 if not intense else 1.15:.2f}"
        x_expr = f"(iw-iw/zoom)*on/{frames}"
        y_expr = "ih/2-(ih/zoom/2)"
    elif mode == 3:
        z_expr = f"{1.12 if not intense else 1.15:.2f}"
        x_expr = f"(iw-iw/zoom)*(1-on/{frames})"
        y_expr = "ih/2-(ih/zoom/2)"
    else:
        z_expr = f"min(1.04+{delta:.2f}*on/{frames},{1.04 + delta:.2f})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = f"(ih-ih/zoom)*(1-on/{frames})"

    vf = (
        f"scale={up_w}:{up_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={up_w}:{up_h},unsharp=5:5:0.35:3:3:0.0,"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={frames}:s={width}x{height}:fps={fps},"
        f"setsar=1,eq=contrast=1.06:saturation=1.12:brightness=0.00,vignette=angle=PI/5.2,"
        f"fps={fps},format=yuv420p"
    )
    cmd = [
        "ffmpeg", "-y",
        "-i", str(img_path),
        "-vf", vf,
        "-frames:v", str(frames),
        "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "17",
        "-r", str(fps), "-pix_fmt", "yuv420p",
        str(out_mp4),
    ]
    run_cmd(cmd, label=out_mp4.stem)


def xfade_group(
    items: list[dict],
    fade_dur: float,
    out_mp4: Path,
    fps: int,
) -> None:
    """Chain clips with cross-dissolve inside chapters and fadeblack across chapter changes."""
    if len(items) == 1:
        run_cmd(["ffmpeg", "-y", "-i", str(items[0]["path"]), "-c", "copy", str(out_mp4)], label=f"copy_{out_mp4.stem}")
        return
    inputs = []
    fc_parts = []
    for i, it in enumerate(items):
        inputs += ["-i", str(it["path"])]
        fc_parts.append(f"[{i}:v]settb=AVTB,fps={fps},format=yuv420p[v{i}]")
    prev = "[v0]"
    cum_offset = 0.0
    for i in range(1, len(items)):
        cum_offset += items[i - 1]["span"]
        nxt = f"[v{i}]"
        lbl = "[vout]" if i == len(items) - 1 else f"[vx{i}]"
        ch_changed = items[i - 1]["last_ch"] != items[i]["first_ch"]
        trans = "fadeblack" if ch_changed else "fade"
        fc_parts.append(
            f"{prev}{nxt}xfade=transition={trans}:duration={fade_dur:.3f}:offset={cum_offset:.3f}{lbl}"
        )
        prev = lbl
    cmd = [
        "ffmpeg", "-y", *inputs,
        "-filter_complex", ";".join(fc_parts),
        "-map", "[vout]",
        "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "17",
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

    meta_by_id = {int(sc["id"]): sc for sc in data.get("scenes", [])}

    raw_spans = [float(x["span"]) for x in tl_scenes]
    safe_fade = 0.0 if n == 1 else round(min(fade_dur, max(0.25, min(raw_spans) * 0.35)) * fps) / fps
    fade_frames = int(round(safe_fade * fps))
    span_frames = [max(fade_frames + 1, int(round(s * fps))) for s in raw_spans]
    spans = [sf / float(fps) for sf in span_frames]
    total_video_dur = sum(spans)

    jobs = []
    cur_items: list[dict] = []
    for idx, item in enumerate(tl_scenes):
        sid = int(item["id"])
        sc_meta = meta_by_id.get(sid, {})
        ch_name = str(sc_meta.get("chapter") or "").strip().lower()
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
        cur_items.append({
            "path": clip_mp4,
            "span": spans[idx],
            "first_ch": ch_name,
            "last_ch": ch_name,
        })
        intense = str(sc_meta.get("delivery", "calm")).lower() in ("tension", "shout")
        jobs.append((img_path, clip_mp4, clip_dur, width, height, fps, idx, intense))

    workers = max(2, min(4, os.cpu_count() or 2))
    print(f"[ASM] Rendering {n} dynamic Ken Burns clips (workers={workers}, fade={safe_fade}s, 2688x1536 -> {width}x{height})...", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(render_clip, *j) for j in jobs]
        done = 0
        for f in as_completed(futs):
            f.result()
            done += 1
            if done == 1 or done % 10 == 0 or done == n:
                print(f"[ASM] Clips done: {done}/{n}", flush=True)

    pass_idx = 0
    while len(cur_items) > 1:
        next_items = []
        for g_idx, start_i in enumerate(range(0, len(cur_items), CHUNK_SIZE)):
            batch = cur_items[start_i : start_i + CHUNK_SIZE]
            g_mp4 = tmp_dir / f"xf_p{pass_idx}_g{g_idx:02d}.mp4"
            xfade_group(batch, safe_fade, g_mp4, fps)
            next_items.append({
                "path": g_mp4,
                "span": sum(b["span"] for b in batch),
                "first_ch": batch[0]["first_ch"],
                "last_ch": batch[-1]["last_ch"],
            })
        cur_items = next_items
        print(f"[ASM] Crossfade pass {pass_idx}: merged into {len(cur_items)} chunk(s).", flush=True)
        pass_idx += 1

    merged_video = cur_items[0]["path"]
    logo_path = root / "assets" / "logo.png"
    rain_path = root / "assets" / "rain_overlay.mp4"
    # Watermark disabled by default so YouTube Studio's clickable watermark can be used without overlap
    wm_on = logo_path.exists() and os.environ.get("ENABLE_WATERMARK", "false").strip().lower() in ("1", "true", "yes", "on")
    atm_on = rain_path.exists() and os.environ.get("ENABLE_ATMOSPHERE", "true").strip().lower() not in ("0", "false", "no", "off")
    final_mp4 = out_dir / f"final_{episode_dir.name}.mp4"

    fade_out_st = max(0.0, total_video_dur - 1.8)
    inputs = ["-i", str(merged_video)]
    cur_v = "0:v"
    fc_parts = []
    idx_in = 1

    if atm_on:
        inputs += ["-stream_loop", "-1", "-i", str(rain_path)]
        fc_parts.append(f"[{idx_in}:v]scale={width}:{height},fps={fps},format=yuv420p[atm]")
        fc_parts.append(f"[{cur_v}][atm]blend=all_mode=screen:all_opacity=0.12:shortest=1[vatm]")
        cur_v = "vatm"
        idx_in += 1

    fc_parts.append(f"[{cur_v}]fade=t=in:st=0:d=1.2,fade=t=out:st={fade_out_st:.2f}:d=1.8[vfaded]")
    cur_v = "vfaded"

    if wm_on:
        inputs += ["-i", str(logo_path)]
        fc_parts.append(f"[{idx_in}:v]scale=110:-1,format=rgba,colorchannelmixer=aa=0.82[wm]")
        fc_parts.append(f"[{cur_v}][wm]overlay=W-w-30:H-h-30[vfinal]")
        cur_v = "vfinal"
        idx_in += 1

    audio_idx = idx_in
    inputs += ["-i", str(master_wav)]
    fc_parts.append(
        f"[{audio_idx}:a]afade=t=in:st=0:d=0.35,afade=t=out:st={fade_out_st:.2f}:d=1.8[afaded]"
    )

    cmd = [
        "ffmpeg", "-y", "-fflags", "+genpts",
        *inputs,
        "-filter_complex", ";".join(fc_parts),
        "-map", f"[{cur_v}]", "-map", "[afaded]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart",
        "-shortest",
        str(final_mp4),
    ]

    print(f"[ASM] Final encode (rain_fx={atm_on}, watermark={wm_on}) & muxing mastered narration...", flush=True)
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
