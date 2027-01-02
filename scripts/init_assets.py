"""Generate transparent noir watermark badge, subtle rainy thriller ambient drone, and lightweight rain-streak overlay loop."""
import os
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SAMPLE_RATE = 44100


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for c in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/system/fonts/Roboto-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ):
        if Path(c).exists():
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


def make_logo(out_path: Path, text: str = "NF") -> None:
    """Create a subtle, semi-transparent bottom-right watermark badge (180x180)."""
    size = 180
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = 14
    draw.ellipse(
        [(pad, pad), (size - pad, size - pad)],
        fill=(12, 16, 24, 175),
        outline=(218, 175, 86, 210),
        width=5,
    )
    inner = 26
    draw.ellipse(
        [(inner, inner), (size - inner, size - inner)],
        outline=(218, 175, 86, 95),
        width=2,
    )
    initials = "".join(w[0] for w in text.split()[:2]).upper() or "NF"
    f = load_font(62)
    bb = draw.textbbox((0, 0), initials, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    draw.text(
        ((size - tw) // 2 - bb[0], (size - th) // 2 - bb[1]),
        initials,
        fill=(242, 214, 148, 225),
        font=f,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")


def make_ambient_tension(out_path: Path, seconds: float = 36.0) -> None:
    """Soft late-night rain ambience with a very gentle low-end warmth bed (no harsh hiss or loud drone)."""
    rng = np.random.default_rng(2026)
    n = int(SAMPLE_RATE * seconds)
    t = np.linspace(0, seconds, n, endpoint=False)
    drone = (
        0.55 * np.sin(2 * np.pi * 46.25 * t)
        + 0.25 * np.sin(2 * np.pi * 69.30 * t)
    )
    swell = 0.75 + 0.25 * np.sin(2 * np.pi * (1.0 / 12.0) * t)

    # Double-smoothed soft rain-on-glass bed (warm roll-off, zero harsh hiss)
    white = rng.normal(0.0, 1.0, n)
    kernel = np.ones(24) / 24.0
    rain = np.convolve(np.convolve(white, kernel, mode="same"), kernel, mode="same")
    rain = rain / (np.max(np.abs(rain)) + 1e-6)
    rain_swell = 0.76 + 0.24 * np.sin(2 * np.pi * (1.0 / 9.0) * t + 0.7)

    sig = (drone * swell * 0.16) + (rain * rain_swell * 0.34)
    fade_n = min(int(SAMPLE_RATE * 2.0), n // 4)
    w = np.ones(n)
    w[:fade_n] = np.linspace(0.0, 1.0, fade_n)
    w[-fade_n:] = np.linspace(1.0, 0.0, fade_n)
    pcm = (np.clip(sig * w, -1.0, 1.0) * 32767).astype(np.int16)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())


def make_rain_overlay(out_path: Path, width: int = 640, height: int = 360, fps: int = 15, seconds: int = 3) -> None:
    """Create a seamless 3s subtle diagonal rain-streak MP4 on black (for screen-blend live motion)."""
    if shutil.which("ffmpeg") is None:
        return
    rng = np.random.default_rng(77)
    n_frames = fps * seconds
    n_drops = 38
    xs = rng.uniform(0, width, n_drops)
    ys = rng.uniform(0, height, n_drops)
    lens = rng.uniform(18, 42, n_drops)
    alphas = rng.integers(110, 220, n_drops)
    speeds = rng.integers(1, 3, n_drops)  # integer wraps for seamless loop

    tmp_dir = out_path.parent / "_rain_frames"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        for fi in range(n_frames):
            prog = fi / float(n_frames)
            im = Image.new("RGB", (width, height), (0, 0, 0))
            draw = ImageDraw.Draw(im)
            for i in range(n_drops):
                dx = (xs[i] - prog * width * 0.22 * speeds[i]) % width
                dy = (ys[i] + prog * height * speeds[i]) % height
                ln = lens[i]
                al = int(alphas[i])
                c = (al, int(al * 1.04), min(255, int(al * 1.15)))
                draw.line([(dx, dy), (dx - ln * 0.22, dy + ln)], fill=c, width=1)
                if dy + ln > height:
                    draw.line([(dx, dy - height), (dx - ln * 0.22, dy - height + ln)], fill=c, width=1)
            im = im.filter(ImageFilter.GaussianBlur(radius=0.6))
            im.save(tmp_dir / f"f_{fi:03d}.png", "PNG")

        out_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-framerate", str(fps),
                "-i", str(tmp_dir / "f_%03d.png"),
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-pix_fmt", "yuv420p", "-an",
                str(out_path),
            ],
            check=True,
            capture_output=True,
        )
        print(f"[ASSETS] Created {out_path}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    channel_name = os.environ.get("CHANNEL_NAME", "NoirFrame Manhwa").strip() or "NoirFrame Manhwa"
    logo_path = root / "assets" / "logo.png"
    amb_path = root / "assets" / "ambient_tension.wav"
    rain_path = root / "assets" / "rain_overlay.mp4"
    if not logo_path.exists():
        make_logo(logo_path, channel_name)
        print(f"[ASSETS] Created {logo_path}")
    if not amb_path.exists():
        make_ambient_tension(amb_path)
        print(f"[ASSETS] Created {amb_path}")
    if not rain_path.exists():
        make_rain_overlay(rain_path)


if __name__ == "__main__":
    main()
