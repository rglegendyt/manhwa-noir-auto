"""Generate high-contrast full-color manhwa thumbnails (1280x720) with pure Pillow — zero Playwright/Chromium needed."""
import argparse
import json
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

FONT_URLS = {
    "PermanentMarker-Regular.ttf": (
        "https://raw.githubusercontent.com/google/fonts/main/apache/permanentmarker/PermanentMarker-Regular.ttf"
    ),
    "Anton-Regular.ttf": (
        "https://raw.githubusercontent.com/google/fonts/main/ofl/anton/Anton-Regular.ttf"
    ),
}
SYSTEM_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/impact.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/system/fonts/Roboto-Bold.ttf",
)


def _ensure_font_file(filename: str) -> Path | None:
    cache_dir = Path.home() / ".cache" / "manhwa-fonts"
    dest = cache_dir / filename
    if dest.exists() and dest.stat().st_size > 10_000:
        return dest
    url = FONT_URLS.get(filename)
    if not url:
        return None
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "ShadowPanelThumb/1.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read()
        if len(raw) > 10_000:
            dest.write_bytes(raw)
            return dest
    except Exception:
        pass
    return None


def load_display_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fname in ("PermanentMarker-Regular.ttf", "Anton-Regular.ttf"):
        fp = _ensure_font_file(fname)
        if fp is not None:
            try:
                return ImageFont.truetype(str(fp), size)
            except Exception:
                pass
    for c in SYSTEM_FONT_CANDIDATES:
        if Path(c).exists():
            try:
                return ImageFont.truetype(c, size)
            except Exception:
                pass
    return ImageFont.load_default()


def apply_radial_vignette(im: Image.Image, strength: float = 0.46) -> Image.Image:
    w, h = im.size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx - w * 0.5) / (w * 0.5)
    ny = (yy - h * 0.48) / (h * 0.52)
    dist = np.sqrt(nx * nx + ny * ny)
    mask = np.clip((dist - 0.58) / 0.85, 0.0, 1.0)
    alpha = (1.0 - (mask * mask) * strength)[:, :, None]
    arr = np.asarray(im, dtype=np.float32) * alpha
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")


def _make_text_plate(
    lines: list[tuple[str, tuple[int, int, int, int]]],
    font_size: int,
    bg_rgba: tuple[int, int, int, int],
    border_rgba: tuple[int, int, int, int],
    angle: float,
    skew_x: float = 0.0,
    pad_x: int = 22,
    pad_y: int = 12,
    radius: int = 12,
    stroke_w: int = 5,
    border_w: int = 3,
    line_gap: int = 4,
    glow_rgba: tuple[int, int, int, int] | None = None,
) -> Image.Image:
    font = load_display_font(font_size)
    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dummy)

    boxes = []
    max_w = 0
    total_h = 0
    for txt, _col in lines:
        bb = dd.textbbox((0, 0), txt, font=font, stroke_width=stroke_w)
        lw, lh = bb[2] - bb[0], bb[3] - bb[1]
        boxes.append((bb, lw, lh))
        max_w = max(max_w, lw)
        total_h += lh
    total_h += line_gap * max(0, len(lines) - 1)

    pw = max_w + pad_x * 2
    ph = total_h + pad_y * 2
    margin = 26
    cw, ch = pw + margin * 2, ph + margin * 2

    plate = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))

    # Drop shadow
    sh = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    sd.rounded_rectangle(
        [(margin, margin + 8), (margin + pw, margin + ph + 8)],
        radius=radius,
        fill=(0, 0, 0, 175),
    )
    sh = sh.filter(ImageFilter.GaussianBlur(radius=9))
    plate = Image.alpha_composite(plate, sh)

    # Box fill & crisp border
    bd = ImageDraw.Draw(plate)
    bd.rounded_rectangle(
        [(margin, margin), (margin + pw, margin + ph)],
        radius=radius,
        fill=bg_rgba,
        outline=border_rgba,
        width=border_w,
    )

    # Optional subtle text glow layer
    if glow_rgba is not None:
        gl = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        gd = ImageDraw.Draw(gl)
        cy = margin + pad_y
        for (txt, _col), (bb, lw, lh) in zip(lines, boxes):
            tx = margin + (pw - lw) // 2 - bb[0]
            ty = cy - bb[1]
            gd.text((tx, ty), txt, font=font, fill=glow_rgba, stroke_width=stroke_w + 2, stroke_fill=glow_rgba)
            cy += lh + line_gap
        gl = gl.filter(ImageFilter.GaussianBlur(radius=6))
        plate = Image.alpha_composite(plate, gl)

    # Main outlined display text
    td = ImageDraw.Draw(plate)
    cy = margin + pad_y
    for (txt, col), (bb, lw, lh) in zip(lines, boxes):
        tx = margin + (pw - lw) // 2 - bb[0]
        ty = cy - bb[1]
        td.text((tx, ty), txt, font=font, fill=col, stroke_width=stroke_w, stroke_fill=(10, 10, 12, 255))
        cy += lh + line_gap

    if abs(skew_x) > 1e-4:
        extra = int(abs(skew_x) * plate.height)
        new_w = plate.width + extra
        shift = -extra if skew_x > 0 else 0
        plate = plate.transform(
            (new_w, plate.height),
            Image.Transform.AFFINE,
            (1, skew_x, shift, 0, 1, 0),
            resample=Image.Resampling.BICUBIC,
        )

    if abs(angle) > 0.1:
        plate = plate.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
    return plate


def _split_words(lbl: str, limit: int = 2) -> list[str]:
    words = [w for w in str(lbl or "").strip().upper().split() if w]
    return words[:limit] or [""]


def render_thumbnail(
    img_path: Path,
    left_lbl: str,
    right_lbl: str,
    accent_lbl: str,
    out_path: Path,
    variant: str = "a",
) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    is_b = variant.strip().lower() == "b"

    raw = Image.open(img_path).convert("RGB")
    centering = (0.50, 0.25) if not is_b else (0.50, 0.20)
    im = ImageOps.fit(raw, (1280, 720), method=Image.Resampling.LANCZOS, centering=centering)
    im = ImageEnhance.Contrast(im).enhance(1.16 if is_b else 1.12)
    im = ImageEnhance.Color(im).enhance(1.26 if is_b else 1.22)
    im = ImageEnhance.Brightness(im).enhance(1.03 if is_b else 1.02)
    im = apply_radial_vignette(im, strength=0.48)
    canvas = im.convert("RGBA")

    # Top-left punch badge (Variant A: white + red, Variant B: gold + cyan contrast)
    l_words = _split_words(left_lbl, 2)
    if not is_b:
        l_lines = [(w, (255, 255, 255, 255) if i == 0 else (255, 52, 66, 255)) for i, w in enumerate(l_words)]
        l_border = (255, 255, 255, 60)
        l_glow = (255, 48, 64, 120)
    else:
        l_lines = [(w, (255, 224, 92, 255) if i == 0 else (255, 255, 255, 255)) for i, w in enumerate(l_words)]
        l_border = (255, 212, 71, 145)
        l_glow = (255, 200, 60, 120)
    left_plate = _make_text_plate(
        l_lines, font_size=50, bg_rgba=(8, 10, 14, 212), border_rgba=l_border,
        angle=3.0, pad_x=18, pad_y=9, glow_rgba=l_glow,
    )
    canvas.alpha_composite(left_plate, (10, 4))

    # Bottom-right payoff badge
    r_words = _split_words(right_lbl, 2)
    if not is_b:
        r_lines = [(w, (255, 214, 72, 255)) for w in r_words]
        r_border = (255, 212, 71, 120)
        r_glow = (255, 200, 50, 105)
    else:
        r_lines = [(w, (255, 68, 82, 255) if i == 0 else (255, 255, 255, 255)) for i, w in enumerate(r_words)]
        r_border = (255, 68, 82, 160)
        r_glow = (255, 48, 64, 125)
    right_plate = _make_text_plate(
        r_lines, font_size=48, bg_rgba=(8, 10, 14, 215), border_rgba=r_border,
        angle=2.0, pad_x=18, pad_y=9, glow_rgba=r_glow,
    )
    canvas.alpha_composite(right_plate, (1280 - right_plate.width - 8, 720 - right_plate.height - 4))

    # Optional top-right accent tag
    if accent_lbl.strip():
        a_words = _split_words(accent_lbl, 2)
        a_lines = [(w, (255, 255, 255, 255)) for w in a_words]
        acc_bg = (212, 24, 38, 240) if not is_b else (12, 124, 168, 240)
        acc_plate = _make_text_plate(
            a_lines, font_size=30, bg_rgba=acc_bg, border_rgba=(16, 10, 14, 255),
            angle=-2.5, pad_x=16, pad_y=8, radius=8, stroke_w=4, border_w=3,
        )
        canvas.alpha_composite(acc_plate, (1280 - acc_plate.width - 10, 6))

    # Bottom-left slanted crimson HINDI ribbon
    hindi_plate = _make_text_plate(
        [("HINDI", (255, 255, 255, 255))],
        font_size=42,
        bg_rgba=(222, 26, 38, 245),
        border_rgba=(14, 7, 8, 255),
        angle=2.5,
        skew_x=0.14,
        pad_x=20,
        pad_y=7,
        radius=8,
        stroke_w=4,
        border_w=3,
    )
    canvas.alpha_composite(hindi_plate, (8, 720 - hindi_plate.height - 2))

    canvas.convert("RGB").save(out_path, "JPEG", quality=93, optimize=True)
    print(f"[THUMB] Rendered variant={variant.upper()} via pure Pillow -> {out_path}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--variant", default="a", choices=["a", "b"])
    parser.add_argument("--bg", default="")
    parser.add_argument("--left", default="")
    parser.add_argument("--right", default="")
    parser.add_argument("--accent", default="")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    ep_dir = root / "episodes" / args.episode
    data = json.loads((ep_dir / "episode.json").read_text(encoding="utf-8"))

    if args.variant == "b":
        labels = data.get("thumbnail_labels_b") or data.get("thumbnail_labels") or {}
        default_left, default_right, default_accent = "WHO LIED?", "REAL CLUE", "ONE MISTAKE"
    else:
        labels = data.get("thumbnail_labels") or {}
        default_left, default_right, default_accent = "NO ESCAPE", "THE TRAP", "COLD TWIST"

    left_lbl = (args.left or str(labels.get("left") or default_left)).strip()
    right_lbl = (args.right or str(labels.get("right") or default_right)).strip()
    accent_lbl = (args.accent or str(labels.get("accent") or default_accent)).strip()

    if args.bg:
        bg = Path(args.bg)
    elif args.variant == "b" and (ep_dir / "images" / "thumbnail_bg_b.png").exists():
        bg = ep_dir / "images" / "thumbnail_bg_b.png"
    else:
        bg = ep_dir / "images" / "thumbnail_bg.png"

    if not bg.exists():
        shots = sorted((ep_dir / "images").glob("shot_*.png"))
        bg = shots[-1 if args.variant == "b" and len(shots) > 1 else 0] if shots else bg
    if not bg.exists():
        raise FileNotFoundError(f"No thumbnail background found in {ep_dir / 'images'}")

    render_thumbnail(bg, left_lbl, right_lbl, accent_lbl, Path(args.out), variant=args.variant)


if __name__ == "__main__":
    main()
