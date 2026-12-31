"""Automatically rotate YouTube video titles every N hours, measure views/hour per variant, and lock in the winning title."""
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from youtube_extras import score_title


def load_service(token_path: Path):
    info = json.loads(token_path.read_text(encoding="utf-8"))
    creds = Credentials.from_authorized_user_info(info, scopes=info.get("scopes"))
    if not creds.valid and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def update_video_title(yt, video_id: str, new_title: str) -> None:
    resp = yt.videos().list(part="snippet", id=video_id).execute()
    items = resp.get("items") or []
    if not items:
        raise RuntimeError(f"Video {video_id} not found.")
    snippet = items[0]["snippet"]
    snippet["title"] = new_title[:100]
    yt.videos().update(part="snippet", body={"id": video_id, "snippet": snippet}).execute()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--token", required=True)
    parser.add_argument("--tests-file", default="title_tests.json")
    parser.add_argument("--hours", type=float, default=float(os.environ.get("TITLE_TEST_HOURS", "24")))
    parser.add_argument("--summary-file", default="")
    args = parser.parse_args()

    tests_path = Path(args.tests_file)
    if not tests_path.exists():
        print("[TITLE-OPT] No title_tests.json found — nothing to check.", flush=True)
        return

    tests = json.loads(tests_path.read_text(encoding="utf-8"))
    active = [t for t in tests if t.get("status") == "testing"]
    if not active:
        print("[TITLE-OPT] No active title tests.", flush=True)
        return

    yt = load_service(Path(args.token))
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    log_lines: list[str] = []
    changed = False

    # Batch-fetch live view counts
    vid_ids = [t["video_id"] for t in active]
    views_map: dict[str, int] = {}
    for start in range(0, len(vid_ids), 50):
        resp = yt.videos().list(part="statistics", id=",".join(vid_ids[start : start + 50])).execute()
        for item in resp.get("items") or []:
            views_map[item["id"]] = int(item.get("statistics", {}).get("viewCount", 0))

    for t in tests:
        if t.get("status") != "testing":
            continue
        vid = t["video_id"]
        if vid not in views_map:
            print(f"[TITLE-OPT] {vid} missing from YouTube API — marking skipped.", flush=True)
            t["status"] = "missing"
            changed = True
            continue

        cur_views = views_map[vid]
        idx = int(t.get("current_idx", 0))
        variants = t.get("variants") or []
        if idx >= len(variants):
            continue

        cur_v = variants[idx]
        start_dt = datetime.fromisoformat(cur_v["start_at"].replace("Z", "+00:00"))
        elapsed_h = max(0.01, (now - start_dt).total_seconds() / 3600.0)
        gained = max(0, cur_views - int(cur_v.get("start_views") or 0))
        vph = round(gained / elapsed_h, 4)

        print(f"[TITLE-OPT] {vid} var #{idx + 1}/{len(variants)}: {elapsed_h:.1f}h / {args.hours:.0f}h | +{gained} views ({vph:.2f}/h) | '{cur_v['title']}'", flush=True)
        if elapsed_h < args.hours:
            continue

        # Lock current variant's measured performance
        cur_v["views_gained"] = gained
        cur_v["hours"] = round(elapsed_h, 2)
        cur_v["vph"] = vph
        changed = True

        # Move to next untested variant, or pick winner if all tested
        if idx + 1 < len(variants):
            nxt_idx = idx + 1
            nxt_v = variants[nxt_idx]
            update_video_title(yt, vid, nxt_v["title"])
            nxt_v["start_at"] = now_iso
            nxt_v["start_views"] = cur_views
            t["current_idx"] = nxt_idx
            msg = f"- **{vid}** switched to Variant {nxt_idx + 1}/{len(variants)}: `{nxt_v['title']}` (prev got +{gained} views in {elapsed_h:.1f}h)"
            log_lines.append(msg)
            print(f"[TITLE-OPT] {msg}", flush=True)
        else:
            # Winner = highest views/hour, tie-break by total views gained then CTR title score
            winner = max(
                variants,
                key=lambda v: (
                    float(v.get("vph") or 0.0),
                    int(v.get("views_gained") or 0),
                    score_title(v.get("title", "")),
                ),
            )
            update_video_title(yt, vid, winner["title"])
            t["status"] = "done"
            t["winner_title"] = winner["title"]
            t["finished_at"] = now_iso
            board = " | ".join(
                f"V{i + 1}: +{v.get('views_gained', 0)} views ({v.get('vph', 0):.2f}/h)"
                for i, v in enumerate(variants)
            )
            msg = f"- **{vid}** WINNER locked: `{winner['title']}` ({board})"
            log_lines.append(msg)
            print(f"[TITLE-OPT] {msg}", flush=True)

    if changed:
        tests_path.write_text(json.dumps(tests[-30:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.summary_file and log_lines:
        Path(args.summary_file).write_text("\n".join(log_lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
