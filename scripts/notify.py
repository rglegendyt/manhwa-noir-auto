"""Send rich Discord webhook notifications for workflow status updates."""
import argparse
import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


def send_discord_embed(webhook_url: str, title: str, status: str, description: str) -> None:
    st_low = status.lower()
    if st_low == "started":
        color, icon = 0x3498DB, "🚀"
    elif st_low == "success":
        color, icon = 0x2ECC71, "✅"
    else:
        color, icon = 0xE74C3C, "❌"
    embed = {
        "title": f"{icon} {title}",
        "description": description[:4000] or f"Status: **{status.upper()}**",
        "color": color,
        "footer": {"text": f"Status: {status.upper()}"},
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    payload = json.dumps({"embeds": [embed]}).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": "ManhwaNoirNotifier/1.0"},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        print(f"[NOTIFY] Discord embed sent (HTTP {r.status})", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--title", default="Manhwa Noir Update")
    parser.add_argument("--status", default="success")
    parser.add_argument("--message", default="")
    parser.add_argument("--links-file", default="")
    args = parser.parse_args()

    body = []
    if args.message:
        body.append(args.message)
    if args.links_file and Path(args.links_file).exists():
        extra = Path(args.links_file).read_text(encoding="utf-8").strip()
        if extra:
            body.append(extra)
    desc = "\n".join(body).strip()

    dc_hook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not dc_hook:
        print("[NOTIFY] DISCORD_WEBHOOK_URL not set — skipping.", flush=True)
        return
    try:
        send_discord_embed(dc_hook, args.title, args.status, desc)
    except Exception as e:
        print(f"[NOTIFY] Discord failed: {e}", flush=True)


if __name__ == "__main__":
    main()
