"""Generate high-contrast noir manhwa thumbnails (1280x720) with brush-stroke labels, curved SVG arrows & HINDI tag."""
import argparse
import base64
import html
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont


def build_html(img_path: Path, left_lbl: str, right_lbl: str, accent_lbl: str = "") -> str:
    raw = img_path.read_bytes()
    ext = img_path.suffix.lower()
    mime = "image/jpeg" if ext in (".jpg", ".jpeg") else ("image/webp" if ext == ".webp" else "image/png")
    uri = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"

    l_words = html.escape(left_lbl.strip().upper()).split()
    l_html = "<br>".join(f"<span class='{'w-white' if i == 0 else 'w-red'}'>{w}</span>" for i, w in enumerate(l_words[:2]))

    r_words = html.escape(right_lbl.strip().upper()).split()
    r_html = "<br>".join(f"<span class='w-gold'>{w}</span>" for w in r_words[:2])

    acc_html = ""
    if accent_lbl.strip():
        a_words = html.escape(accent_lbl.strip().upper()).split()
        a_body = "<br>".join(a_words[:2])
        acc_html = f"<div class='label-accent'>{a_body}</div>"

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Permanent+Marker&family=Anton&display=swap">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{ width: 1280px; height: 720px; overflow: hidden; background: #07080b; }}
  .stage {{ position: relative; width: 1280px; height: 720px; overflow: hidden; }}
  .hero {{
    position: absolute; inset: 0; width: 100%; height: 100%;
    object-fit: cover; object-position: 50% 25%;
    filter: contrast(1.16) saturate(1.12) brightness(0.98);
  }}
  .vig {{
    position: absolute; inset: 0;
    background: radial-gradient(ellipse at 50% 48%, rgba(0,0,0,0) 44%, rgba(4,6,10,0.62) 100%);
  }}
  .label-left {{
    position: absolute; left: 265px; top: 34px;
    font-family: "Permanent Marker", "Anton", "DejaVu Sans", sans-serif;
    font-size: 62px; line-height: 0.94; text-align: center;
    transform: rotate(-5deg);
    padding: 10px 22px;
    background: rgba(10, 8, 10, 0.72);
    border-radius: 10px;
    box-shadow: 0 8px 24px rgba(0,0,0,0.75);
    -webkit-text-stroke: 3px #0a0a0c;
    paint-order: stroke fill;
  }}
  .w-white {{ color: #ffffff; }}
  .w-red {{ color: #ff2b3a; text-shadow: 0 0 18px rgba(255,43,58,0.55); }}
  .w-gold {{ color: #ffd447; text-shadow: 0 0 18px rgba(255,212,71,0.45); }}
  .label-right {{
    position: absolute; right: 175px; bottom: 52px;
    font-family: "Permanent Marker", "Anton", "DejaVu Sans", sans-serif;
    font-size: 56px; line-height: 0.94; text-align: center;
    transform: rotate(-3deg);
    padding: 8px 20px;
    background: rgba(10, 8, 10, 0.72);
    border-radius: 10px;
    box-shadow: 0 8px 24px rgba(0,0,0,0.75);
    -webkit-text-stroke: 3px #0a0a0c;
    paint-order: stroke fill;
  }}
  .label-accent {{
    position: absolute; right: 36px; top: 38px;
    font-family: "Permanent Marker", "Anton", "DejaVu Sans", sans-serif;
    font-size: 36px; line-height: 0.98; text-align: center;
    color: #ffffff;
    transform: rotate(-4deg);
    padding: 8px 18px;
    background: linear-gradient(135deg, #e01c26, #9e0b14);
    border: 3px solid #12080a;
    border-radius: 6px;
    box-shadow: 0 6px 18px rgba(0,0,0,0.8);
  }}
  .hindi-badge {{
    position: absolute; left: 26px; bottom: 24px;
    font-family: "Permanent Marker", "Anton", "DejaVu Sans", sans-serif;
    font-size: 56px; letter-spacing: 2px; color: #ffffff;
    padding: 4px 26px 8px 24px;
    background: linear-gradient(135deg, #e61e2b, #a80d18);
    transform: rotate(-3deg) skewX(-6deg);
    border: 4px solid #0e0708;
    border-radius: 6px;
    box-shadow: 0 8px 22px rgba(0,0,0,0.85);
    -webkit-text-stroke: 2px #0e0708;
    paint-order: stroke fill;
  }}
  .arrows {{ position: absolute; inset: 0; pointer-events: none; }}
</style>
</head>
<body>
<div class="stage">
  <img class="hero" src="{uri}" />
  <div class="vig"></div>
  <svg class="arrows" viewBox="0 0 1280 720" width="1280" height="720">
    <!-- Red curved arrow pointing down-left toward rival -->
    <path d="M 380 185 Q 375 245 315 270" fill="none" stroke="#110708" stroke-width="20" stroke-linecap="round"/>
    <path d="M 380 185 Q 375 245 315 270" fill="none" stroke="#ff2b3a" stroke-width="11" stroke-linecap="round"/>
    <polygon points="300,275 338,242 344,284" fill="#ff2b3a" stroke="#110708" stroke-width="4"/>
    <!-- Gold curved arrow pointing up toward protagonist -->
    <path d="M 940 530 Q 950 470 915 432" fill="none" stroke="#110708" stroke-width="18" stroke-linecap="round"/>
    <path d="M 940 530 Q 950 470 915 432" fill="none" stroke="#ffd447" stroke-width="10" stroke-linecap="round"/>
    <polygon points="902,418 942,428 914,458" fill="#ffd447" stroke="#110708" stroke-width="4"/>
  </svg>
  <div class="label-left">{l_html}</div>
  <div class="label-right">{r_html}</div>
  {acc_html}
  <div class="hindi-badge">HINDI</div>
</div>
</body>
</html>"""


def pillow_fallback(img_path: Path, left_lbl: str, right_lbl: str, out_path: Path) -> None:
    im = Image.open(img_path).convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS)
    im = ImageEnhance.Contrast(im).enhance(1.16)
    im = ImageEnhance.Color(im).enhance(1.12)
    draw = ImageDraw.Draw(im)
    f_big = None
    f_badge = None
    for c in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/system/fonts/Roboto-Bold.ttf"):
        if Path(c).exists():
            f_big = ImageFont.truetype(c, 58)
            f_badge = ImageFont.truetype(c, 50)
            break
    f_big = f_big or ImageFont.load_default()
    f_badge = f_badge or ImageFont.load_default()
    draw.text((270, 42), left_lbl.upper(), font=f_big, fill=(255, 48, 60), stroke_width=5, stroke_fill=(10, 10, 12))
    draw.text((760, 560), right_lbl.upper(), font=f_big, fill=(255, 212, 71), stroke_width=5, stroke_fill=(10, 10, 12))
    draw.rectangle([(24, 622), (242, 696)], fill=(214, 24, 34), outline=(15, 10, 12), width=4)
    draw.text((48, 632), "HINDI", font=f_badge, fill=(255, 255, 255), stroke_width=2, stroke_fill=(10, 10, 12))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path, "JPEG", quality=93, optimize=True)


def render_thumbnail(img_path: Path, left_lbl: str, right_lbl: str, accent_lbl: str, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from playwright.sync_api import sync_playwright
        page_html = build_html(img_path, left_lbl, right_lbl, accent_lbl)
        tmp_html = out_path.with_suffix(".tmp.html")
        tmp_html.write_text(page_html, encoding="utf-8")
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={"width": 1280, "height": 720})
                page.goto(tmp_html.resolve().as_uri(), wait_until="networkidle", timeout=20000)
                page.screenshot(path=str(out_path), type="jpeg", quality=93)
                browser.close()
            print(f"[THUMB] Rendered via Playwright -> {out_path}", flush=True)
            return
        finally:
            tmp_html.unlink(missing_ok=True)
    except Exception as e:
        print(f"[THUMB] Playwright unavailable ({e}); using Pillow fallback.", flush=True)
    pillow_fallback(img_path, left_lbl, right_lbl, out_path)
    print(f"[THUMB] Rendered via Pillow -> {out_path}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    ep_dir = root / "episodes" / args.episode
    data = json.loads((ep_dir / "episode.json").read_text(encoding="utf-8"))
    labels = data.get("thumbnail_labels") or {}
    left_lbl = str(labels.get("left") or "REAL BOSS")
    right_lbl = str(labels.get("right") or "FAKE HEIR")
    accent_lbl = str(labels.get("accent") or "")

    bg = ep_dir / "images" / "thumbnail_bg.png"
    if not bg.exists():
        shots = sorted((ep_dir / "images").glob("shot_*.png"))
        bg = shots[0] if shots else bg
    if not bg.exists():
        raise FileNotFoundError(f"No thumbnail_bg.png or shot_*.png found in {ep_dir / 'images'}")
    render_thumbnail(bg, left_lbl, right_lbl, accent_lbl, Path(args.out))


if __name__ == "__main__":
    main()
