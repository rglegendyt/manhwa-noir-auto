"""Deterministic pre-upload visual QA gate (Pillow + NumPy; zero API quota).

Detects corrupt/tiny files, blank or blown-out frames, grayscale/sketch images,
extreme blur, and straight-line multi-panel comic splits / collages.
"""
from __future__ import annotations

from pathlib import Path
import numpy as np
from PIL import Image


def _detect_panel_splits(gray: np.ndarray) -> tuple[int, int]:
    """Return (vertical_splits, horizontal_splits) found inside interior [15%..85%]."""
    h, w = gray.shape
    gx = np.abs(np.diff(gray, axis=1))
    gy = np.abs(np.diff(gray, axis=0))

    def _count_peaks(line_scores: np.ndarray, flat_mask: np.ndarray, lo: int, hi: int) -> int:
        med = float(np.median(line_scores[lo:hi])) + 1e-3
        edge_hits = line_scores[lo:hi] > max(28.0, med * 3.8)
        hits = edge_hits | flat_mask[lo:hi]
        splits = 0
        in_band = False
        for flag in hits:
            if flag and not in_band:
                splits += 1
                in_band = True
            elif not flag:
                in_band = False
        return splits

    col_p28 = np.percentile(gx, 28, axis=0)
    col_mean_g = gray.mean(axis=0)
    col_std_g = gray.std(axis=0)
    v_flat = (col_std_g < 9.0) & ((col_mean_g > 238.0) | (col_mean_g < 14.0))
    v_splits = _count_peaks(col_p28, v_flat[:-1], int(w * 0.15), int(w * 0.85))

    row_p28 = np.percentile(gy, 28, axis=1)
    row_mean_g = gray.mean(axis=1)
    row_std_g = gray.std(axis=1)
    h_flat = (row_std_g < 9.0) & ((row_mean_g > 238.0) | (row_mean_g < 14.0))
    h_splits = _count_peaks(row_p28, h_flat[:-1], int(h * 0.15), int(h * 0.85))
    return v_splits, h_splits


def check_image_quality(path: Path | str, min_width: int = 480, min_bytes: int = 10_000) -> dict:
    """Inspect a generated image/thumbnail deterministically. Returns {ok, score, issues, stats}."""
    p = Path(path)
    if not p.exists():
        return {"ok": False, "score": 0.0, "issues": ["missing_file"], "stats": {}}
    sz = p.stat().st_size
    if sz < min_bytes:
        return {"ok": False, "score": 0.0, "issues": [f"tiny_file({sz}B)"], "stats": {"bytes": sz}}
    try:
        im = Image.open(p).convert("RGB")
    except Exception as e:
        return {"ok": False, "score": 0.0, "issues": [f"corrupt_image({e})"], "stats": {"bytes": sz}}

    ow, oh = im.size
    issues: list[str] = []
    if ow < min_width or oh < 270:
        issues.append(f"low_res({ow}x{oh})")

    small = im.resize((320, 180), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.float32)
    gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]

    mean_b = float(gray.mean())
    std_b = float(gray.std())
    if mean_b < 18.0:
        issues.append("too_dark")
    elif mean_b > 240.0:
        issues.append("blown_out_white")
    if std_b < 12.0:
        issues.append("blank_or_flat")

    hsv = np.asarray(small.convert("HSV"), dtype=np.float32)
    sat_mean = float(hsv[:, :, 1].mean())
    ch_delta = float(np.mean(np.abs(arr[:, :, 0] - arr[:, :, 1]) + np.abs(arr[:, :, 1] - arr[:, :, 2])))
    if sat_mean < 16.0 or ch_delta < 4.5:
        issues.append("grayscale_or_sketch")

    lap = (
        -4.0 * gray[1:-1, 1:-1]
        + gray[:-2, 1:-1] + gray[2:, 1:-1]
        + gray[1:-1, :-2] + gray[1:-1, 2:]
    )
    sharp = float(lap.var())
    if sharp < 28.0:
        issues.append("too_blurry")

    v_splits, h_splits = _detect_panel_splits(gray)
    if v_splits >= 2 or h_splits >= 2 or (v_splits >= 1 and h_splits >= 1):
        issues.append(f"panel_grid(v={v_splits},h={h_splits})")

    sharp_s = min(4.0, sharp / 220.0)
    sat_s = min(3.0, sat_mean / 42.0)
    dyn_s = min(3.0, std_b / 24.0)
    score = sharp_s + sat_s + dyn_s
    if "too_dark" in issues or "blown_out_white" in issues:
        score -= 3.0
    if "blank_or_flat" in issues or "grayscale_or_sketch" in issues:
        score -= 4.0
    if any(i.startswith("panel_grid") for i in issues):
        score -= 5.0
    score = round(max(0.0, min(10.0, score)), 2)

    return {
        "ok": len(issues) == 0,
        "score": score,
        "issues": issues,
        "stats": {
            "size": f"{ow}x{oh}",
            "bytes": sz,
            "brightness": round(mean_b, 1),
            "contrast": round(std_b, 1),
            "saturation": round(sat_mean, 1),
            "sharpness": round(sharp, 1),
            "v_splits": v_splits,
            "h_splits": h_splits,
        },
    }


def pick_best_clean_image(candidates: list[Path], exclude: set[Path] | None = None) -> tuple[Path | None, dict | None]:
    excl = exclude or set()
    best_p, best_r = None, None
    for c in candidates:
        if c in excl or not c.exists():
            continue
        res = check_image_quality(c)
        if best_r is None or (res["ok"] and not best_r["ok"]) or (res["ok"] == best_r["ok"] and res["score"] > best_r["score"]):
            best_p, best_r = c, res
    return best_p, best_r
