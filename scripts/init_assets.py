"""Generate minimalist transparent noir logo watermark and ultra-subtle low-end ambient tension drone."""
import os
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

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


def make_logo(out_path: Path, text: str = "DP") -> None:
    """Create a subtle, semi-transparent noir bottom-right watermark badge (180x180)."""
    size = 180
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = 14
    draw.ellipse(
        [(pad, pad), (size - pad, size - pad)],
        fill=(12, 14, 18, 175),
        outline=(218, 175, 86, 210),
        width=5,
    )
    inner = 26
    draw.ellipse(
        [(inner, inner), (size - inner, size - inner)],
        outline=(218, 175, 86, 95),
        width=2,
    )
    initials = "".join(w[0] for w in text.split()[:2]).upper() or "DP"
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
    """Ultra-subtle low-end noir room-tone drone so dry vocals remain 100% intelligible."""
    n = int(SAMPLE_RATE * seconds)
    t = np.linspace(0, seconds, n, endpoint=False)
    drone = (
        0.50 * np.sin(2 * np.pi * 46.25 * t)
        + 0.30 * np.sin(2 * np.pi * 69.30 * t)
        + 0.12 * np.sin(2 * np.pi * 92.50 * t)
    )
    swell = 0.65 + 0.35 * np.sin(2 * np.pi * (1.0 / 12.0) * t)
    sig = drone * swell * 0.45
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


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    channel_name = os.environ.get("CHANNEL_NAME", "DARK PANEL").strip() or "DARK PANEL"
    logo_path = root / "assets" / "logo.png"
    amb_path = root / "assets" / "ambient_tension.wav"
    if not logo_path.exists():
        make_logo(logo_path, channel_name)
        print(f"[ASSETS] Created {logo_path}")
    if not amb_path.exists():
        make_ambient_tension(amb_path)
        print(f"[ASSETS] Created {amb_path}")


if __name__ == "__main__":
    main()
