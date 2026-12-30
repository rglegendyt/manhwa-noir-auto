"""Trigger private Kaggle T4 x2 kernel (SDXL 1344x768 noir art + svara-tts-v1 Hindi voice), poll, and extract bundle."""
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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", required=True)
    parser.add_argument("--timeout-min", type=int, default=180)
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    ep_dir = root / "episodes" / args.episode
    img_dir = ep_dir / "images"
    audio_dir = ep_dir / "audio"
    img_dir.mkdir(parents=True, exist_ok=True)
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
    char_sheet = ep_data.get("characters") or {}
    base_seed = int(ep_data.get("base_seed") or int(hashlib.sha256(args.episode.encode("utf-8")).hexdigest()[:8], 16) % 2147480000)

    for sc in ep_data.get("scenes", []):
        keys = sc.get("characters") or []
        locks = [f"{k}: {char_sheet[k]}" for k in keys if k in char_sheet]
        raw_p = str(sc.get("image_prompt", "")).strip()
        if locks and "[CHARACTER LOCK:" not in raw_p:
            sc["image_prompt"] = f"{raw_p}. [CHARACTER LOCK: {'; '.join(locks)}]"
        sc.setdefault("seed", base_seed + int(sc.get("id", 0)) * 31)

    ep_data["sdxl_model"] = (
        os.environ.get("SDXL_MODEL", "OnomaAIResearch/Illustrious-xl-early-release-v0").strip()
        or "OnomaAIResearch/Illustrious-xl-early-release-v0"
    )
    raw_lora = os.environ.get("SDXL_LORA", "").strip()
    if raw_lora.lower() == "none":
        ep_data["sdxl_lora"] = ""
    elif raw_lora:
        ep_data["sdxl_lora"] = raw_lora
    else:
        ep_data["sdxl_lora"] = "Muapi/manhwa-artstyle-webtoon-lora"
    ep_data["sdxl_lora_weight"] = os.environ.get("SDXL_LORA_WEIGHT", "").strip() or (
        "manhwa-artstyle-webtoon-lora.safetensors"
        if ep_data["sdxl_lora"] == "Muapi/manhwa-artstyle-webtoon-lora"
        else ""
    )
    ep_data["sdxl_lora_scale"] = float(os.environ.get("SDXL_LORA_SCALE", "0.75").strip() or "0.75")
    ep_data["sdxl_lora_trigger"] = os.environ.get("SDXL_LORA_TRIGGER", "").strip() or (
        "manhwa-artstyle"
        if ep_data["sdxl_lora"] == "Muapi/manhwa-artstyle-webtoon-lora"
        else ""
    )
    ep_data["tts_model"] = os.environ.get("SVARA_MODEL", "kenpath/svara-tts-v1").strip() or "kenpath/svara-tts-v1"

    ep_b64 = base64.b64encode(json.dumps(ep_data, ensure_ascii=False).encode("utf-8")).decode("ascii")
    inject_lines = [
        "import base64\n",
        "from pathlib import Path\n",
        f"Path('/kaggle/working/episode.json').write_bytes(base64.b64decode('{ep_b64}'))\n",
        "print('Embedded episode.json ready!')\n",
    ]

    # Optional zero-shot voice clone reference (if user drops assets/voice_ref.wav + optional voice_ref.txt)
    ref_wav = root / "assets" / "voice_ref.wav"
    ref_txt = root / "assets" / "voice_ref.txt"
    if ref_wav.exists() and ref_wav.stat().st_size < 4 * 1024 * 1024:
        ref_b64 = base64.b64encode(ref_wav.read_bytes()).decode("ascii")
        inject_lines.append(f"Path('/kaggle/working/voice_ref.wav').write_bytes(base64.b64decode('{ref_b64}'))\n")
        if ref_txt.exists():
            txt_b64 = base64.b64encode(ref_txt.read_bytes()).decode("ascii")
            inject_lines.append(f"Path('/kaggle/working/voice_ref.txt').write_bytes(base64.b64decode('{txt_b64}'))\n")
        inject_lines.append("print('Embedded voice_ref.wav for zero-shot baritone cloning!')\n")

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

    print(f"[KG] Pushing kernel {kernel_slug} (T4 x2: {ep_data['sdxl_model']} + {ep_data['tts_model']})...", flush=True)
    push_out = run(["kaggle", "kernels", "push", "-p", str(stage_k)])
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
                    print(f"[KG LOG {lf.name}]\n" + "\n".join(lf.read_text(errors="replace").splitlines()[-50:]), flush=True)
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
    n_aud = 0
    has_thumb = False
    with zipfile.ZipFile(zips[0], "r") as zf:
        for member in zf.namelist():
            name = Path(member).name
            if name.startswith("shot_") and name.endswith(".png"):
                (img_dir / name).write_bytes(zf.read(member))
                n_img += 1
            elif name == "thumbnail_bg.png":
                # Always overwrite so thumbnails are strictly unique per episode
                (img_dir / name).write_bytes(zf.read(member))
                has_thumb = True
            elif name.startswith("scene_") and name.endswith(".wav"):
                (audio_dir / name).write_bytes(zf.read(member))
                n_aud += 1

    if n_img == 0:
        raise RuntimeError(f"No shot_*.png extracted into {img_dir}")
    print(f"[KG] Extracted {n_img} images (thumb={has_thumb}) and {n_aud} svara-tts-v1 WAVs!", flush=True)


if __name__ == "__main__":
    main()
