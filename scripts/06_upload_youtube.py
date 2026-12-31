"""Upload rendered Hindi thriller episode MP4 + custom thumbnail + auto SEO description/chapters/smart hashtags/tags + soft SRT captions to YouTube."""
import argparse
import json
import os
import re
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from youtube_extras import add_video_to_playlist, build_chapters_text, ensure_playlist

FALLBACK_TAGS = [
    "manhwa hindi", "manhwa explained in hindi", "hindi thriller story",
    "webtoon hindi", "mafia manhwa hindi", "revenge manhwa hindi",
    "audio story hindi", "korean manhwa hindi", "hindi story",
    "dark thriller hindi", "manhwa recap hindi", "storytelling hindi",
    "billionaire story hindi", "betrayal story hindi", "manhwa kahani",
    "hindi kahaniya", "ceo revenge hindi",
    "new manhwa 2026", "manhwa", "webtoon", "hindi", "thriller", "revenge",
]

CORE_HASHTAGS = ["#ManhwaHindi", "#HindiThriller"]
GENERIC_TAG_WORDS = {"manhwa", "hindi", "webtoon", "thriller", "story", "stories", "recap", "explained", "in", "audio", "new", "2026", "2025", "dark"}


def _yt_tag_len(tags: list[str]) -> int:
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1)


def pack_tags(tags: list[str], max_chars: int = 485) -> list[str]:
    out, seen = [], set()
    for raw in [*(tags or []), *FALLBACK_TAGS]:
        t = re.sub(r"[<>]", "", str(raw)).strip()
        # Keep Roman/English/Hinglish tags only (skip Devanagari / non-ASCII script tags)
        if not t or not t.isascii() or t.lower() in seen or len(t) > 30:
            continue
        if _yt_tag_len(out + [t]) > max_chars:
            continue
        out.append(t)
        seen.add(t.lower())
    return out


def _tag_to_hashtag(tag: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", tag)
    if not words:
        return ""
    if all(w.lower() in GENERIC_TAG_WORDS for w in words):
        return ""
    words = [w for w in words if w.lower() not in ("in", "the", "of", "and", "to", "a")]
    if not words or len(words) > 3:
        return ""
    slug = "".join(w.capitalize() if len(w) > 2 else w.upper() for w in words)
    return f"#{slug}" if len(slug) <= 24 else ""


def build_smart_hashtags(raw_tags: list[str], existing_hashtags: list[str]) -> list[str]:
    """Mix 3 story-specific hashtags + 2 core anchor hashtags (5 total max, zero spam)."""
    story_tags, seen = [], set()
    core_low = {c.lower() for c in CORE_HASHTAGS}

    for h in existing_hashtags:
        hl = h.lower()
        if hl not in core_low and hl not in seen:
            story_tags.append(h)
            seen.add(hl)
        if len(story_tags) >= 3:
            break

    if len(story_tags) < 3:
        for t in raw_tags:
            ht = _tag_to_hashtag(t)
            if ht and ht.lower() not in core_low and ht.lower() not in seen:
                story_tags.append(ht)
                seen.add(ht.lower())
            if len(story_tags) >= 3:
                break

    final = []
    seen_f = set()
    for h in [*story_tags, *CORE_HASHTAGS, "#WebtoonHindi", "#RevengeStory"]:
        hl = h.lower()
        if hl not in seen_f:
            final.append(h)
            seen_f.add(hl)
        if len(final) >= 5:
            break
    return final


def build_rich_description(
    base_desc: str,
    channel_name: str,
    playlist_name: str,
    raw_tags: list[str],
    episode_json: str,
    timeline_json: str,
) -> str:
    raw = (base_desc or "").strip()
    existing_tags = re.findall(r"#[A-Za-z0-9_]+", raw)
    body = re.sub(r"(?:\s*#[A-Za-z0-9_]+)+\s*$", "", raw).strip()

    parts = [body] if body else []

    if episode_json and Path(episode_json).exists():
        chapters = build_chapters_text(
            Path(episode_json),
            Path(timeline_json) if timeline_json else None,
        )
        if chapters and "00:00" not in body:
            parts.append(chapters)

    cta_lines = [
        f"Subscribe to {channel_name} for daily standalone full-color Hindi manhwa thrillers — complete stories, zero cliffhanger waits.",
    ]
    if playlist_name:
        cta_lines.append(f"Binge more in playlist: {playlist_name}")
    cta_lines.append("Turn on CC for Hinglish subtitles. Like & comment which twist hit hardest!")
    parts.append("\n".join(cta_lines))

    parts.append("Note: Original fictional audio-visual story created for entertainment.")
    parts.append(" ".join(build_smart_hashtags(raw_tags, existing_tags)))

    return "\n\n".join(parts)[:5000]


def load_service(token_path: Path):
    info = json.loads(token_path.read_text(encoding="utf-8"))
    creds = Credentials.from_authorized_user_info(info, scopes=info.get("scopes"))
    if not creds.valid and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--token", required=True)
    parser.add_argument("--video", required=True)
    parser.add_argument("--thumbnail", default="")
    parser.add_argument("--title", required=True)
    parser.add_argument("--description", required=True)
    parser.add_argument("--tags", default="")
    parser.add_argument("--privacy", default="public", choices=["public", "unlisted", "private"])
    parser.add_argument("--episode-json", default="")
    parser.add_argument("--timeline-json", default="")
    parser.add_argument("--playlist", default="")
    parser.add_argument("--channel-name", default="")
    parser.add_argument("--captions", default="")
    args = parser.parse_args()

    yt = load_service(Path(args.token))
    channel_name = (args.channel_name or os.environ.get("CHANNEL_NAME") or "SHADOW PANEL").strip()
    raw_tag_list = [t.strip() for t in args.tags.split(",") if t.strip()]
    tags = pack_tags(raw_tag_list)
    full_desc = build_rich_description(
        args.description,
        channel_name=channel_name,
        playlist_name=args.playlist,
        raw_tags=raw_tag_list,
        episode_json=args.episode_json,
        timeline_json=args.timeline_json,
    )

    body = {
        "snippet": {
            "title": args.title[:100],
            "description": full_desc,
            "tags": tags,
            "categoryId": "24",
            "defaultLanguage": "hi",
            "defaultAudioLanguage": "hi",
        },
        "status": {
            "privacyStatus": args.privacy,
            "selfDeclaredMadeForKids": False,
            "embeddable": True,
            "publicStatsViewable": True,
        },
    }

    print(f"[YT] Uploading with {len(tags)} tags ({_yt_tag_len(tags)}/485 chars) & structured description ({len(full_desc)} chars)...", flush=True)
    media = MediaFileUpload(args.video, chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        status, resp = req.next_chunk()
        if status:
            print(f"  Upload progress: {int(status.progress() * 100)}%", flush=True)
    video_id = resp["id"]
    print(f"[YT] Uploaded! https://youtu.be/{video_id}", flush=True)

    thumb_p = Path(args.thumbnail) if args.thumbnail else None
    if thumb_p and thumb_p.exists():
        yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(thumb_p))).execute()
        print(f"[YT] Thumbnail set from {thumb_p.name}", flush=True)

    if args.playlist:
        try:
            pid = ensure_playlist(yt, args.playlist, description=f"Standalone full-color Hindi manhwa thrillers by {channel_name}.")
            if pid:
                add_video_to_playlist(yt, pid, video_id)
                print(f"[YT] Added to playlist: {args.playlist}", flush=True)
        except Exception as e:
            print(f"[YT] Playlist skipped: {e}", flush=True)

    cap_p = Path(args.captions) if args.captions else None
    if cap_p and cap_p.exists():
        try:
            yt.captions().insert(
                part="snippet",
                body={
                    "snippet": {
                        "videoId": video_id,
                        "language": "hi",
                        "name": "Hinglish (CC)",
                        "isDraft": False,
                    }
                },
                media_body=MediaFileUpload(str(cap_p), mimetype="application/octet-stream", resumable=False),
            ).execute()
            print(f"[YT] Uploaded soft CC captions: {cap_p.name}", flush=True)
        except Exception as e:
            print(f"[YT] Captions skipped: {e}", flush=True)


if __name__ == "__main__":
    main()
