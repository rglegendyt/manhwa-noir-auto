"""Gemini Vision QC for thumbnail_bg.png & thumbnail_bg_b.png: reject B&W/split-panel/garbled frames and pick the best scene frame instead."""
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


_BLOCKER_RE = re.compile(
    r"\b(garbled|gibberish|text\s*artifact|watermark|deformed|distorted|mutated|"
    r"extra\s+limb|extra\s+finger|back\s+of\s+head|facing\s+away|simplified\s+face|"
    r"simplified\s+facial|blob|melted|split[\s-]?screen|collage|multi[\s-]?panel|"
    r"panel\s*grid|cropped|blurry|blank|grayscale|monochrome|black[\s-]and[\s-]white|"
    r"neon\s+text|speech\s+bubble|misspelled|cyan\s+text)\b",
    re.I,
)


def _has_blocker(res: dict) -> list[str]:
    found = []
    blob = " | ".join([str(x) for x in (res.get("issues") or [])] + [str(res.get("reason") or "")])
    for m in _BLOCKER_RE.finditer(blob):
        tok = m.group(0).lower()
        if tok not in found:
            found.append(tok)
    return found


def qc_one(
    target: Path,
    candidates: list[Path],
    keys: list[str],
    models: list[str],
    http_opts: types.HttpOptions,
    scores_cache: dict[Path, dict],
) -> Path | None:
    from image_qa import check_image_quality, pick_best_clean_image

    det = check_image_quality(target)
    print(f"[THUMB-QA] {target.name} -> ok={det['ok']} score={det['score']:.1f}/10 issues={det['issues']}", flush=True)

    res = inspect_image(target, keys, models, http_opts) if keys else None
    if res is None:
        if det["ok"]:
            print(f"[THUMB-QC] Vision unavailable — deterministic QA passed for {target.name}.", flush=True)
            return target
        alt_p, alt_r = pick_best_clean_image(candidates, exclude={target})
        if alt_p and alt_r and (alt_r["ok"] or alt_r["score"] > det["score"]):
            backup = target.with_name(f"{target.stem}_orig{target.suffix}")
            shutil.copy2(target, backup)
            shutil.copy2(alt_p, target)
            print(f"[THUMB-QA] Replaced {target.name} -> {alt_p.name} (det score {det['score']:.1f} -> {alt_r['score']:.1f}).", flush=True)
            return alt_p
        return target

    blockers = _has_blocker(res)
    passed = bool(res["pass"]) and res["score"] >= 8.0 and not blockers and det["ok"]
    print(
        f"[THUMB-QC] {target.name} -> pass={res['pass']} score={res['score']:.1f}/10 "
        f"blockers={blockers} det_ok={det['ok']} issues={res['issues']} ({res['reason']})",
        flush=True,
    )
    if passed:
        return target

    def _eff(v_res: dict, d_ok: bool) -> float:
        blk_pen = 4.5 if _has_blocker(v_res) else 0.0
        det_pen = 3.0 if not d_ok else 0.0
        return v_res["score"] + (1.5 if v_res["pass"] else 0.0) - blk_pen - det_pen

    best_path, best_eff = target, _eff(res, det["ok"])
    for cand in candidates:
        cr = scores_cache.get(cand)
        cdet = check_image_quality(cand)
        if cr is None:
            cr = inspect_image(cand, keys, models, http_opts)
            if cr is not None:
                scores_cache[cand] = cr
                cblk = _has_blocker(cr)
                print(
                    f"[THUMB-QC] candidate {cand.name} -> pass={cr['pass']} score={cr['score']:.1f}/10 "
                    f"blockers={cblk} det_ok={cdet['ok']} ({cr['reason']})",
                    flush=True,
                )
        if cr is None:
            continue
        eff = _eff(cr, cdet["ok"])
        if eff > best_eff:
            best_eff = eff
            best_path = cand

    if best_path != target:
        backup = target.with_name(f"{target.stem}_orig{target.suffix}")
        shutil.copy2(target, backup)
        shutil.copy2(best_path, target)
        print(f"[THUMB-QC] Replaced {target.name} with {best_path.name} (original backed up as {backup.name}).", flush=True)
    return best_path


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
    thumb_a = ep_dir / "images" / "thumbnail_bg.png"
    thumb_b = ep_dir / "images" / "thumbnail_bg_b.png"
    candidates = pick_candidates(ep_dir, limit=8)
    scores_cache: dict[Path, dict] = {}

    if thumb_a.exists():
        used_a = qc_one(thumb_a, candidates, keys, models, http_opts, scores_cache)
    else:
        print("[THUMB-QC] thumbnail_bg.png missing — nothing to inspect.", flush=True)
        used_a = None

    if thumb_b.exists():
        alt_cands = [c for c in candidates if c != used_a] or candidates
        qc_one(thumb_b, alt_cands, keys, models, http_opts, scores_cache)


if __name__ == "__main__":
    main()
