"""One-command runner: init assets -> master voice/timeline -> assemble 1080p30 crossfaded MP4."""
import argparse
import subprocess
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", required=True)
    parser.add_argument("--force-vo", action="store_true")
    parser.add_argument("--fade", type=float, default=0.9)
    args = parser.parse_args()

    scripts = Path(__file__).resolve().parent
    py = sys.executable

    subprocess.run([py, str(scripts / "init_assets.py")], check=True)

    vo_cmd = [py, str(scripts / "02_generate_voice.py"), "--episode", args.episode]
    if args.force_vo:
        vo_cmd.append("--force")
    subprocess.run(vo_cmd, check=True)

    subprocess.run(
        [py, str(scripts / "05_assemble_video.py"), "--episode", args.episode, "--fade", str(args.fade)],
        check=True,
    )


if __name__ == "__main__":
    main()
