"""Trigger private Kaggle T4 x2 kernel (full-color SDXL manhwa art + single/dual-masked IP-Adapter refs + Indic Parler-TTS Hindi voice), poll, and extract bundle."""
import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import time
import zipfile
from pathlib import Path


def run(cmd: list[str]) -> str:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        detail = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
        raise RuntimeError(f"Command failed: {' '.join(cmd)}\n{detail}")
    return res.stdout.strip()


def clean_tags(text: str) -> str:
    s = re.sub(r"[\[\]{}]", " ", str(text or ""))
    s = re.sub(r"\s*,\s*,+", ", ", s)
    return re.sub(r"\s+", " ", s).strip(" ,.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", required=True)
    parser.add_argument("--timeout-min", type=int, default=180)
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    ep_dir = root / "episodes" / args.episode
    img_dir = ep_dir / "images"
    refs_dir = img_dir / "refs"
    audio_dir = ep_dir / "audio"
    img_dir.mkdir(parents=True, exist_ok=True)
    refs_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)

    kg_local = root / "secrets" / "kaggle.json"
    if kg_local.exists() and not os.environ.get("KAGGLE_USERNAME"):
        creds = json.loads(kg_local.read_text(encoding="utf-8"))
        os.environ["KAGGLE_USERNAME"] = creds["username"]
        os.environ["KAGGLE_KEY"] = creds["key"]

    username = os.environ.get("KAGGLE_USERNAME", "").strip()
    key = os.environ.get("KAGGLE_KEY", "").strip()
    if not username or not key:
        raise SystemExit("Missing KAGGLE_USERNAME / KAGGLE_KEY.")
    if key.startswith("KGAT_"):
        os.environ["KAGGLE_API_TOKEN"] = key
        os.environ.pop("KAGGLE_KEY", None)

    kernel_slug = f"{username}/manhwa-noir-t4x2-generator"
    nb = json.loads((root / "kaggle_t4x2_generate.ipynb").read_text(encoding="utf-8"))

    ep_data = json.loads((ep_dir / "episode.json").read_text(encoding="utf-8"))
    base_seed = int(
        ep_data.get("base_seed")
        or int(hashlib.sha256(args.episode.encode("utf-8")).hexdigest()[:8], 16) % 2147480000
    )

    if isinstance(ep_data.get("characters"), dict):
        ep_data["characters"] = {k: clean_tags(v) for k, v in ep_data["characters"].items()}
    ep_data["thumbnail_prompt"] = clean_tags(ep_data.get("thumbnail_prompt", ""))
    ep_data["thumbnail_prompt_b"] = clean_tags(ep_data.get("thumbnail_prompt_b", ""))
    for sc in ep_data.get("scenes", []):
        sc["image_prompt"] = clean_tags(sc.get("image_prompt", ""))
        sc.setdefault("seed", base_seed + int(sc.get("id", 0)) * 31)

    ep_data["sdxl_model"] = (
        os.environ.get("SDXL_MODEL", "John6666/mam-max-manhwa-v1-sdxl").strip()
        or "John6666/mam-max-manhwa-v1-sdxl"
    )
    raw_lora = os.environ.get("SDXL_LORA", "").strip()
    ep_data["sdxl_lora"] = "" if (not raw_lora or raw_lora.lower() == "none") else raw_lora
    ep_data["sdxl_lora_weight"] = os.environ.get("SDXL_LORA_WEIGHT", "").strip()
    ep_data["sdxl_lora_scale"] = float(os.environ.get("SDXL_LORA_SCALE", "0.70").strip() or "0.70")
    ep_data["sdxl_lora_trigger"] = os.environ.get("SDXL_LORA_TRIGGER", "").strip()
    ip_scale = float(os.environ.get("IP_ADAPTER_SCALE", "0.50").strip() or "0.50")
    ep_data["ip_adapter_scale"] = ip_scale
    raw_dual = os.environ.get("DUAL_IP_ADAPTER_SCALE", "").strip()
    ep_data["dual_ip_adapter_scale"] = float(raw_dual) if raw_dual else max(0.32, round(ip_scale * 0.84, 2))
    ep_data["tts_model"] = os.environ.get("PARLER_MODEL", "naklitechie/indic-parler-tts").strip() or "naklitechie/indic-parler-tts"
    ep_data["tts_speaker"] = os.environ.get("TTS_SPEAKER", "Rohit").strip() or "Rohit"

    ep_b64 = base64.b64encode(json.dumps(ep_data, ensure_ascii=False).encode("utf-8")).decode("ascii")
    inject_lines = [
        "import base64\n",
        "from pathlib import Path\n",
        f"Path('/kaggle/working/episode.json').write_bytes(base64.b64decode('{ep_b64}'))\n",
        "print('Embedded episode.json ready!')\n",
    ]

    nb["cells"].insert(0, {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": inject_lines,
    })

    stage_k = ep_dir / "output" / "_kg_kernel"
    stage_k.mkdir(parents=True, exist_ok=True)
    (stage_k / "kaggle_t4x2_generate.ipynb").write_text(json.dumps(nb, indent=2), encoding="utf-8")
    (stage_k / "kernel-metadata.json").write_text(json.dumps({
        "id": kernel_slug,
        "title": "Manhwa Noir T4x2 Generator",
        "code_file": "kaggle_t4x2_generate.ipynb",
        "language": "python",
        "kernel_type": "notebook",
        "is_private": True,
        "enable_gpu": True,
        "enable_internet": True,
        "dataset_sources": [],
        "competition_sources": [],
        "kernel_sources": [],
    }, indent=2), encoding="utf-8")

    lora_label = ep_data["sdxl_lora"] or "none"
    print(
        f"[KG] Pushing kernel {kernel_slug} (model={ep_data['sdxl_model']}, lora={lora_label}, "
        f"ip_scale={ep_data['ip_adapter_scale']}, dual_ip_scale={ep_data['dual_ip_adapter_scale']}, "
        f"tts={ep_data['tts_model']}, speaker={ep_data['tts_speaker']})...",
        flush=True,
    )

    push_out = ""
    for attempt in range(1, 4):
        try:
            push_out = run(["kaggle", "kernels", "push", "-p", str(stage_k)])
            break
        except Exception as pe:
            if attempt == 3:
                raise
            print(f"[KG] Push attempt {attempt}/3 failed ({pe}) — retrying in 45s...", flush=True)
            time.sleep(45)

    print(f"[KG] {push_out}", flush=True)
    m_slug = re.search(r"kaggle\.com/code/([^/\s]+/[^/\s]+)", push_out)
    if m_slug:
        pushed_slug = m_slug.group(1).rstrip(".,)")
        if pushed_slug != kernel_slug:
            print(f"[KG] Using pushed kernel slug: {pushed_slug}", flush=True)
            kernel_slug = pushed_slug

    deadline = time.time() + args.timeout_min * 60
    while time.time() < deadline:
        status_out = run(["kaggle", "kernels", "status", kernel_slug])
        print(f"[KG] {status_out}", flush=True)
        low = status_out.lower()
        if "complete" in low:
            break
        if "error" in low or "cancel" in low:
            err_dir = ep_dir / "output" / "_kg_err"
            err_dir.mkdir(parents=True, exist_ok=True)
            try:
                run(["kaggle", "kernels", "output", kernel_slug, "-p", str(err_dir)])
                for lf in err_dir.glob("*.log"):
                    print(f"[KG LOG {lf.name}]\n" + "\n".join(lf.read_text(errors="replace").splitlines()[-60:]), flush=True)
            except Exception:
                pass
            raise RuntimeError(f"Kaggle kernel failed: {status_out}")
        time.sleep(30)
    else:
        raise TimeoutError(f"Kaggle kernel timed out after {args.timeout_min} min")

    out_dl = ep_dir / "output" / "_kg_out"
    out_dl.mkdir(parents=True, exist_ok=True)
    run(["kaggle", "kernels", "output", kernel_slug, "-p", str(out_dl)])

    zips = sorted(out_dl.glob("*.zip"))
    if not zips:
        raise RuntimeError(f"No zip archive found in {out_dl}")

    n_img = 0
    n_ref = 0
    n_aud = 0
    has_thumb = False
    has_thumb_b = False
    with zipfile.ZipFile(zips[0], "r") as zf:
        for member in zf.namelist():
            name = Path(member).name
            if name.startswith("ref_") and name.endswith(".png"):
                (refs_dir / name).write_bytes(zf.read(member))
                n_ref += 1
            elif name.startswith("shot_") and name.endswith(".png"):
                (img_dir / name).write_bytes(zf.read(member))
                n_img += 1
            elif name == "thumbnail_bg.png":
                (img_dir / name).write_bytes(zf.read(member))
                has_thumb = True
            elif name == "thumbnail_bg_b.png":
                (img_dir / name).write_bytes(zf.read(member))
                has_thumb_b = True
            elif name.startswith("scene_") and name.lower().endswith((".wav", ".flac", ".mp3")):
                (audio_dir / name).write_bytes(zf.read(member))
                n_aud += 1

    if n_img == 0:
        raise RuntimeError(f"No shot_*.png extracted into {img_dir}")
    print(f"[KG] Extracted {n_img} images (refs={n_ref}, thumb_a={has_thumb}, thumb_b={has_thumb_b}) and {n_aud} Indic Parler-TTS clips!", flush=True)


if __name__ == "__main__":
    main()
