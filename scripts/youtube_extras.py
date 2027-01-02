"""Shared YouTube metadata helpers: auto chapters, CTR title scoring, and playlist helpers."""
import json
import re
from pathlib import Path

POWER_WORDS = {
    "mafia", "boss", "billionaire", "secret", "funeral", "framed", "rain", "mistook",
    "owns", "owner", "exposed", "live", "revenge", "betrayed", "sister", "school",
    "audit", "system", "heiress", "father", "stole", "yuan", "crore", "rupees",
    "underworld", "contract", "council", "chairman", "silent", "fired", "poor",
    "rich", "bullies", "suspended", "married", "divorced", "second", "life",
    "trap", "locked", "missing", "vanished", "heist", "vault", "evidence", "killer",
    "murder", "witness", "guilty", "truth", "dead", "body", "blackmail", "forgery",
    "fake", "real", "confession", "midnight", "police", "court", "alibi", "cctv",
    "disappeared", "identity", "impostor", "escape", "ambush", "clue", "poison",
    "phone", "recording", "diary", "bunker", "island", "train", "night",
}


def fmt_timestamp(sec: float) -> str:
    total = max(0, int(sec))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def build_chapters_text(episode_json_path: Path, timeline_json_path: Path | None = None, max_chapters: int = 8) -> str:
    if not episode_json_path.exists():
        return ""
    data = json.loads(episode_json_path.read_text(encoding="utf-8"))
    scenes = data.get("scenes", [])
    if not scenes:
        return ""

    starts: dict[int, float] = {}
    total_dur = 0.0
    if timeline_json_path and timeline_json_path.exists():
        tl = json.loads(timeline_json_path.read_text(encoding="utf-8"))
        total_dur = float(tl.get("total_duration", 0.0))
        for item in tl.get("scenes", []):
            starts[int(item["id"])] = float(item["start"])

    chapters: list[tuple[float, str]] = []
    cursor = 0.0
    last_ts = -999.0
    last_label = ""
    for idx, sc in enumerate(scenes):
        sid = int(sc["id"])
        st = starts.get(sid, cursor)
        dur = float(sc.get("duration", 10.0))
        label = (sc.get("chapter") or "").strip()
        if idx == 0:
            first_label = label or "The Opening"
            chapters.append((0.0, first_label))
            last_ts = 0.0
            last_label = first_label.lower()
        elif label and label.lower() != last_label and (st - last_ts >= 35.0):
            chapters.append((st, label))
            last_ts = st
            last_label = label.lower()
        cursor = st + dur

    final_dur = total_dur or cursor
    if len(chapters) < 3 and final_dur >= 90.0:
        chapters = [
            (0.0, "The Setup"),
            (final_dur * 0.35, "The Twist"),
            (final_dur * 0.72, "The Payoff"),
        ]
    chapters = chapters[:max_chapters]
    return "\n".join(["Chapters:"] + [f"{fmt_timestamp(ts)} {lbl}" for ts, lbl in chapters])


def score_title(title: str) -> float:
    t = title.strip()
    if not t:
        return -999.0
    low = t.lower()
    words = re.findall(r"[a-zA-Z0-9]+", low)
    score = 0.0
    n = len(t)
    if 52 <= n <= 94:
        score += 3.0
    elif n <= 100:
        score += 1.5
    else:
        score -= 2.0
    if re.search(r"\d", t):
        score += 2.0
    if "(hindi)" in low:
        score += 1.5
    if any(ch in t for ch in ("!", "…", "...")):
        score += 1.0
    hits = sum(1 for w in set(words) if w in POWER_WORDS)
    score += min(4.5, hits * 1.1)
    return round(score, 2)


def pick_best_variant(candidates: list[str], fallback: str) -> tuple[str, list[dict]]:
    cleaned, seen = [], set()
    for c in [*(candidates or []), fallback]:
        s = str(c or "").strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            cleaned.append(s)
    if not cleaned:
        return fallback, []
    ranked = sorted(
        [{"text": t, "score": score_title(t)} for t in cleaned],
        key=lambda x: x["score"],
        reverse=True,
    )
    return ranked[0]["text"], ranked


def ensure_playlist(yt, title: str, description: str = "") -> str | None:
    if not title:
        return None
    resp = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute()
    for item in resp.get("items", []):
        if item.get("snippet", {}).get("title", "").strip().lower() == title.strip().lower():
            return item["id"]
    created = yt.playlists().insert(
        part="snippet,status",
        body={
            "snippet": {"title": title[:150], "description": description[:5000]},
            "status": {"privacyStatus": "public"},
        },
    ).execute()
    return created.get("id")


def add_video_to_playlist(yt, playlist_id: str, video_id: str) -> None:
    try:
        existing = yt.playlistItems().list(
            part="contentDetails", playlistId=playlist_id, videoId=video_id, maxResults=1
        ).execute()
    except Exception:
        existing = {}
    if existing.get("items"):
        return
    try:
        yt.playlistItems().insert(
            part="snippet",
            body={
                "snippet": {
                    "playlistId": playlist_id,
                    "resourceId": {"kind": "youtube#video", "videoId": video_id},
                }
            },
        ).execute()
    except Exception as e:
        if "409" in str(e) or "already exists" in str(e).lower():
            return
        raise
