"""Gemini Vision QC for thumbnail_bg.png: reject B&W/split-panel/garbled/deformed thumbnails and pick the best scene frame instead."""
import argparse
import io
import json
import os
import re
import shutil
from pathlib import Path

from google import genai
from google.genai import types
from PIL import Image

QC_PROMPT = """
You are a YouTube thumbnail quality inspector for a FULL-COLOR Korean manhwa dark-thriller channel.
Inspect this image strictly for thumbnail background suitability:
- Reject (pass=false) if it is mostly black-and-white/grayscale/sketch, a split-screen/multi-panel collage, contains garbled AI text/speech bubbles, or has badly deformed faces/eyes/extra limbs.
- Reject if it is an empty foggy scene or abstract swirl with no clear focal subject.
- Score 1 to 10 on visual punch, rich full color, clarity, and expressive character/scene drama.

Return STRICT JSON only:
{"pass": true, "score": 8, "issues": [], "reason": "short reason"}
""".strip()


def to_jpeg_bytes(img_path: Path, max_w: int = 1024) -> bytes:
    im = Image.open(img_path).convert("RGB")
    if im.width > max_w:
        nh = int(round(im.height * (max_w / float(im.width))))
        im = im.resize((max_w, nh), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=82)
    return buf.getvalue()


def inspect_image(img_path: Path, keys: list[str], models: list[str], http_opts: types.HttpOptions) -> dict | None:
    img_bytes = to_jpeg_bytes(img_path)
    part = types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg")
    for model_name in models:
        for api_key in keys:
            try:
                client = genai.Client(api_key=api_key, http_options=http_opts)
                resp = client.models.generate_content(
                    model=model_name,
                    contents=[QC_PROMPT, part],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.1,
                    ),
                )
                raw = re.sub(r"^```json\s*|\s*```$", "", (resp.text or "").strip(), flags=re.I).strip()
                data = json.loads(raw)
                return {
                    "pass": bool(data.get("pass", True)),
                    "score": float(data.get("score", 5)),
                    "issues": list(data.get("issues") or []),
                    "reason": str(data.get("reason") or ""),
                }
            except Exception as e:
                print(f"[THUMB-QC] {model_name} err on {img_path.name}: {e}", flush=True)
    return None


def pick_candidates(ep_dir: Path, limit: int = 4) -> list[Path]:
    img_dir = ep_dir / "images"
    shots = sorted(img_dir.glob("shot_*.png"))
    if not shots:
        return []
    ep_json = ep_dir / "episode.json"
    priority = []
    if ep_json.exists():
        try:
            data = json.loads(ep_json.read_text(encoding="utf-8"))
            for sc in data.get("scenes", []):
                sid = int(sc.get("id", 0))
                sp = img_dir / f"shot_{sid:02d}.png"
                if not sp.exists():
                    continue
                chars = sc.get("characters") or []
                deliv = str(sc.get("delivery", "")).lower()
                if len(chars) >= 2 or deliv in ("tension", "shout"):
                    priority.append(sp)
        except Exception:
            pass
    pool = priority if len(priority) >= limit else shots
    if len(pool) <= limit:
        return pool
    step = (len(pool) - 1) / float(limit - 1)
    chosen = []
    seen = set()
    for i in range(limit):
        p = pool[int(round(i * step))]
        if p not in seen:
            chosen.append(p)
            seen.add(p)
    return chosen


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", required=True)
    args = parser.parse_args()

    keys = [
        k for k in [
            os.environ.get("GEMINI_API_KEY", "").strip(),
            os.environ.get("GEMINI_API_KEY_BACKUP", "").strip(),
        ]
        if k
    ]
    if not keys:
        print("[THUMB-QC] No GEMINI_API_KEY — skipping QC.", flush=True)
        return

    models = ["gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
    try:
        http_opts = types.HttpOptions(
            api_version="v1beta",
            timeout=45_000,
            retry_options=types.HttpRetryOptions(attempts=1),
        )
    except Exception:
        http_opts = types.HttpOptions(api_version="v1beta", timeout=45_000)

    ep_dir = Path(__file__).resolve().parent.parent / "episodes" / args.episode
    thumb_bg = ep_dir / "images" / "thumbnail_bg.png"
    if not thumb_bg.exists():
        print("[THUMB-QC] thumbnail_bg.png missing — nothing to inspect.", flush=True)
        return

    res = inspect_image(thumb_bg, keys, models, http_opts)
    if res is None:
        print("[THUMB-QC] Gemini Vision unavailable — keeping original thumbnail_bg.png.", flush=True)
        return

    print(f"[THUMB-QC] thumbnail_bg.png -> pass={res['pass']} score={res['score']:.1f}/10 issues={res['issues']} ({res['reason']})", flush=True)
    if res["pass"] and res["score"] >= 6.0:
        return

    best_path, best_score = thumb_bg, res["score"]
    for cand in pick_candidates(ep_dir, limit=4):
        cr = inspect_image(cand, keys, models, http_opts)
        if cr is None:
            continue
        print(f"[THUMB-QC] candidate {cand.name} -> pass={cr['pass']} score={cr['score']:.1f}/10 ({cr['reason']})", flush=True)
        eff = cr["score"] + (1.5 if cr["pass"] else 0.0)
        if eff > best_score + (1.5 if best_path == thumb_bg and res["pass"] else 0.0):
            best_score = eff
            best_path = cand

    if best_path != thumb_bg:
        backup = ep_dir / "images" / "thumbnail_bg_orig.png"
        shutil.copy2(thumb_bg, backup)
        shutil.copy2(best_path, thumb_bg)
        print(f"[THUMB-QC] Replaced thumbnail_bg.png with better shot {best_path.name} (original backed up as thumbnail_bg_orig.png).", flush=True)
    else:
        print("[THUMB-QC] Kept original thumbnail_bg.png (no stronger candidate found).", flush=True)


if __name__ == "__main__":
    main()
