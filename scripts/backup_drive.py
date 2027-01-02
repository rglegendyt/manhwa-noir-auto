"""Upload rendered episode MP4s/thumbnails/captions/upload pack/metadata to Google Drive (<root-folder>/<label>)."""
import argparse
import json
import os
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

MIME_MAP = {
    ".mp4": "video/mp4",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".json": "application/json",
    ".srt": "text/plain",
    ".txt": "text/plain",
}


def load_drive(raw_token: str):
    info = json.loads(raw_token)
    creds = Credentials.from_authorized_user_info(info, scopes=info.get("scopes"))
    if not creds.valid and creds.refresh_token:
        creds.refresh(Request())
    return build("drive", "v3", credentials=creds)


def ensure_folder(drive, name: str, parent_id: str | None = None) -> str:
    safe_name = name.replace("\\", "\\\\").replace("'", "\\'")
    q = f"mimeType='application/vnd.google-apps.folder' and name='{safe_name}' and trashed=false"
    if parent_id:
        q += f" and '{parent_id}' in parents"
    resp = drive.files().list(q=q, fields="files(id,name)", pageSize=10).execute()
    files = resp.get("files", [])
    if files:
        return files[0]["id"]
    meta = {"name": name, "mimeType": "application/vnd.google-apps.folder"}
    if parent_id:
        meta["parents"] = [parent_id]
    return drive.files().create(body=meta, fields="id").execute()["id"]


def collect_files(episode: str = "") -> list[Path]:
    base = f"episodes/{episode}" if episode else "episodes/*"
    found = []
    for pat in (
        f"{base}/output/final_*.mp4",
        f"{base}/output/thumb_*.jpg",
        f"{base}/output/upload_pack.txt",
        f"{base}/audio/captions.srt",
        f"{base}/episode.json",
    ):
        found.extend(sorted(Path(".").glob(pat)))
    return [f for f in found if f.exists() and f.stat().st_size > 0]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True)
    parser.add_argument("--episode", default="")
    parser.add_argument("--root-folder", default="")
    parser.add_argument("--require-token", action="store_true")
    parser.add_argument("--require-video", action="store_true")
    parser.add_argument("--summary-file", default="")
    args = parser.parse_args()

    raw_tok = os.environ.get("GDRIVE_TOKEN", "").strip()
    if not raw_tok:
        if args.require_token:
            raise SystemExit("[DRIVE] GDRIVE_TOKEN secret is required for Google Drive upload mode.")
        print("[DRIVE] GDRIVE_TOKEN not set — skipping backup.", flush=True)
        return

    files = collect_files(args.episode.strip())
    has_video = any(fp.suffix.lower() == ".mp4" for fp in files)
    if not files:
        if args.require_video:
            raise SystemExit("[DRIVE] No rendered artifacts found to upload.")
        print("[DRIVE] No rendered artifacts found to back up.", flush=True)
        return
    if args.require_video and not has_video:
        raise SystemExit("[DRIVE] No rendered MP4 found to upload.")

    root_folder = (
        args.root_folder.strip()
        or os.environ.get("GDRIVE_FOLDER", "").strip()
        or "YouTube-Backups"
    )
    drive = load_drive(raw_tok)
    root_id = ensure_folder(drive, root_folder)
    run_id = ensure_folder(drive, args.label, parent_id=root_id)

    uploaded_names = []
    for fp in files:
        mime = MIME_MAP.get(fp.suffix.lower(), "application/octet-stream")
        remote_name = (
            f"{fp.parent.parent.name if fp.parent.name in ('output', 'audio') else fp.parent.name}_{fp.name}"
        )
        media = MediaFileUpload(str(fp), mimetype=mime, chunksize=8 * 1024 * 1024, resumable=True)
        req = drive.files().create(
            body={"name": remote_name, "parents": [run_id]},
            media_body=media,
            fields="id,name",
        )
        resp = None
        while resp is None:
            _, resp = req.next_chunk()
        uploaded_names.append(remote_name)
        print(f"[DRIVE] Uploaded {remote_name} ({fp.stat().st_size // 1024} KB)", flush=True)

    folder_url = f"https://drive.google.com/drive/folders/{run_id}"
    print(f"[DRIVE] Folder URL: {folder_url}", flush=True)

    if args.summary_file:
        summary_p = Path(args.summary_file)
        summary_p.parent.mkdir(parents=True, exist_ok=True)
        with summary_p.open("a", encoding="utf-8") as sf:
            sf.write(f"- **Google Drive:** {folder_url}\n")
            sf.write(f"- **Uploaded Files:** {len(uploaded_names)} ({', '.join(uploaded_names)})\n")


if __name__ == "__main__":
    main()
