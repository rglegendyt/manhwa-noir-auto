"""Automatically A/B test YouTube video titles AND thumbnails, waiting for real views before rotating or locking the winner."""
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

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


def update_video_thumbnail(yt, video_id: str, thumb_path: str | None) -> bool:
    if not thumb_path:
        return False
    p = Path(thumb_path)
    if not p.exists():
        print(f"[AB-OPT] Thumbnail file missing ({thumb_path}) — skipping thumb swap.", flush=True)
        return False
    try:
        yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(p))).execute()
        print(f"[AB-OPT] {video_id} thumbnail updated -> {p.name}", flush=True)
        return True
    except Exception as e:
        print(f"[AB-OPT] {video_id} thumbnail swap failed ({e}) — continuing.", flush=True)
        return False


def cleanup_thumbs(test_entry: dict) -> None:
    seen = set()
    for v in test_entry.get("variants") or []:
        tp = v.get("thumb")
        if tp and tp not in seen:
            seen.add(tp)
            try:
                Path(tp).unlink(missing_ok=True)
            except Exception:
                pass


def evaluate_tests(
    yt,
    tests: list[dict],
    default_hours: float = 48.0,
    default_min_views: int = 30,
    default_max_hours: float = 168.0,
    now: datetime | None = None,
) -> tuple[list[dict], list[str], bool]:
    now = now or datetime.now(timezone.utc)
    now_iso = now.isoformat()
    log_lines: list[str] = []
    changed = False

    active = [t for t in tests if t.get("status") == "testing"]
    if not active:
        return tests, log_lines, changed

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
            print(f"[AB-OPT] {vid} missing from YouTube API — marking skipped.", flush=True)
            t["status"] = "missing"
            cleanup_thumbs(t)
            changed = True
            continue

        cur_views = views_map[vid]
        idx = int(t.get("current_idx", 0))
        variants = t.get("variants") or []
        if idx >= len(variants):
            continue

        min_hours = float(t.get("min_hours") or default_hours)
        min_views = int(t.get("min_views") if t.get("min_views") is not None else default_min_views)
        max_hours = float(t.get("max_hours") or default_max_hours)

        cur_v = variants[idx]
        start_dt = datetime.fromisoformat(cur_v["start_at"].replace("Z", "+00:00"))
        elapsed_h = max(0.01, (now - start_dt).total_seconds() / 3600.0)
        gained = max(0, cur_views - int(cur_v.get("start_views") or 0))
        vph = round(gained / elapsed_h, 4)

        thumb_lbl = Path(cur_v["thumb"]).name if cur_v.get("thumb") else "no-thumb-swap"
        has_enough_data = elapsed_h >= min_hours and gained >= min_views
        hit_cap = elapsed_h >= max_hours

        print(
            f"[AB-OPT] {vid} var #{idx + 1}/{len(variants)} ({thumb_lbl}): "
            f"{elapsed_h:.1f}h (min {min_hours:.0f}h / cap {max_hours:.0f}h) | "
            f"+{gained}/{min_views} views ({vph:.2f}/h) | '{cur_v['title']}'",
            flush=True,
        )
        if not has_enough_data and not hit_cap:
            continue

        # Lock current variant's measured performance
        cur_v["views_gained"] = gained
        cur_v["hours"] = round(elapsed_h, 2)
        cur_v["vph"] = vph
        cur_v["sample_ok"] = bool(gained >= min_views)
        changed = True

        # Rotate to next variant, or evaluate winner when all variants have run
        if idx + 1 < len(variants):
            nxt_idx = idx + 1
            nxt_v = variants[nxt_idx]
            if nxt_v["title"] != cur_v["title"]:
                update_video_title(yt, vid, nxt_v["title"])
            thumb_swapped = False
            if nxt_v.get("thumb") and nxt_v.get("thumb") != cur_v.get("thumb"):
                thumb_swapped = update_video_thumbnail(yt, vid, nxt_v.get("thumb"))
            nxt_v["start_at"] = now_iso
            nxt_v["start_views"] = cur_views
            t["current_idx"] = nxt_idx
            gate_note = "real views reached" if has_enough_data else f"max {max_hours:.0f}h cap hit"
            t_note = f" + thumb `{Path(nxt_v['thumb']).name}`" if thumb_swapped else ""
            msg = (
                f"- **{vid}** switched to Variant {nxt_idx + 1}/{len(variants)}: "
                f"`{nxt_v['title']}`{t_note} (prev +{gained} views in {elapsed_h:.1f}h, {gate_note})"
            )
            log_lines.append(msg)
            print(f"[AB-OPT] {msg}", flush=True)
        else:
            qualified = [v for v in variants if v.get("sample_ok")]
            if len(qualified) >= 2:
                winner = max(
                    qualified,
                    key=lambda v: (
                        float(v.get("vph") or 0.0),
                        int(v.get("views_gained") or 0),
                        score_title(v.get("title", "")),
                    ),
                )
                status = "done"
                reason = "real_views"
            elif len(qualified) == 1:
                winner = qualified[0]
                status = "done"
                reason = "single_qualified_variant"
            else:
                winner = max(
                    variants,
                    key=lambda v: (
                        int(v.get("views_gained") or 0),
                        float(v.get("vph") or 0.0),
                        score_title(v.get("title", "")),
                    ),
                )
                status = "inconclusive"
                reason = "inconclusive_low_views"

            if winner["title"] != cur_v["title"]:
                update_video_title(yt, vid, winner["title"])
            if winner.get("thumb") and winner.get("thumb") != cur_v.get("thumb"):
                update_video_thumbnail(yt, vid, winner.get("thumb"))

            t["status"] = status
            t["winner_title"] = winner["title"]
            t["winner_thumb"] = winner.get("thumb")
            t["winner_reason"] = reason
            t["finished_at"] = now_iso
            cleanup_thumbs(t)

            board = " | ".join(
                f"V{i + 1}: +{v.get('views_gained', 0)} views ({v.get('vph', 0):.2f}/h)"
                for i, v in enumerate(variants)
            )
            tag = "WINNER locked" if status == "done" else "INCONCLUSIVE (low views — fallback kept)"
            wt_note = f" + thumb `{Path(winner['thumb']).name}`" if winner.get("thumb") else ""
            msg = f"- **{vid}** {tag}: `{winner['title']}`{wt_note} ({board})"
            log_lines.append(msg)
            print(f"[AB-OPT] {msg}", flush=True)

    return tests[-30:], log_lines, changed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--token", required=True)
    parser.add_argument("--tests-file", default="title_tests.json")
    parser.add_argument("--hours", type=float, default=float(os.environ.get("TITLE_TEST_HOURS", "48")))
    parser.add_argument("--min-views", type=int, default=int(os.environ.get("TITLE_TEST_MIN_VIEWS", "30")))
    parser.add_argument("--max-hours", type=float, default=float(os.environ.get("TITLE_TEST_MAX_HOURS", "168")))
    parser.add_argument("--summary-file", default="")
    args = parser.parse_args()

    tests_path = Path(args.tests_file)
    if not tests_path.exists():
        print("[AB-OPT] No title_tests.json found — nothing to check.", flush=True)
        return

    tests = json.loads(tests_path.read_text(encoding="utf-8"))
    if not any(t.get("status") == "testing" for t in tests):
        print("[AB-OPT] No active A/B tests.", flush=True)
        return

    yt = load_service(Path(args.token))
    updated, log_lines, changed = evaluate_tests(
        yt,
        tests,
        default_hours=args.hours,
        default_min_views=args.min_views,
        default_max_hours=args.max_hours,
    )

    if changed:
        tests_path.write_text(json.dumps(updated, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.summary_file and log_lines:
        Path(args.summary_file).write_text("\n".join(log_lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
