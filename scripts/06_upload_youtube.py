"""Upload rendered Hindi noir episode MP4 + custom thumbnail + soft SRT captions to YouTube."""
import argparse
import json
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
    "manhwa noir", "dark thriller hindi", "manhwa recap hindi",
    "storytelling hindi", "new manhwa 2026", "manhwa", "webtoon", "hindi", "thriller", "revenge",
]


def _yt_tag_len(tags: list[str]) -> int:
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1)


def pack_tags(tags: list[str], max_chars: int = 485) -> list[str]:
    out, seen = [], set()
    for raw in [*(tags or []), *FALLBACK_TAGS]:
        t = re.sub(r"[<>]", "", str(raw)).strip()
        if not t or t.lower() in seen or len(t) > 30:
            continue
        if _yt_tag_len(out + [t]) > max_chars:
            continue
        out.append(t)
        seen.add(t.lower())
    return out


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
    parser.add_argument("--captions", default="")
    args = parser.parse_args()

    yt = load_service(Path(args.token))
    tags = pack_tags([t.strip() for t in args.tags.split(",") if t.strip()])
    full_desc = args.description.strip()

    if args.episode_json and Path(args.episode_json).exists():
        chapters = build_chapters_text(
            Path(args.episode_json),
            Path(args.timeline_json) if args.timeline_json else None,
        )
        if chapters and "00:00" not in full_desc:
            full_desc = f"{full_desc}\n\n{chapters}"

    body = {
        "snippet": {
            "title": args.title[:100],
            "description": full_desc[:5000],
            "tags": tags,
            "categoryId": "24",
            "defaultLanguage": "hi",
            "defaultAudioLanguage": "hi",
        },
        "status": {"privacyStatus": args.privacy, "selfDeclaredMadeForKids": False},
    }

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
            pid = ensure_playlist(yt, args.playlist, description=f"Standalone Hindi noir manhwa thrillers: {args.playlist}")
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
