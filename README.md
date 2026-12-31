# Manhwa Noir Auto (Hindi-Only)

Fully automated, **100% free** Hindi dark-thriller Korean manhwa YouTube pipeline built for Kaggle `T4 x2` + GitHub Actions + FFmpeg:

- **Format:** Standalone first-person Hinglish thrillers (no `Part 2/3/4`, no date stamps)
- **Voice:** Solo deep male Hindi narrator via open-weight **`kenpath/svara-tts-v1`** + **`hubertsiuzdak/snac_24khz`** on Kaggle `T4 x2` (optional zero-shot cloning if you add `assets/voice_ref.wav` + `assets/voice_ref.txt`), mastered with `highpass=f=80,acompressor=threshold=-18dB:ratio=3,loudnorm=I=-14:TP=-1.5:LRA=11` and subtle ambient tension (`0.015`). Clean dry `edge-tts` safety fallback only if a Kaggle WAV is missing. **No paid TTS APIs.**
- **Art:** Full-color `1344×768` Korean thriller manhwa stills via **`John6666/mam-max-manhwa-v1-sdxl`** (native `Illustrious-XL` manhwa checkpoint, no mismatched LoRA), Danbooru-tag visual prompts with explicit color lighting (amber/gold chandeliers, cobalt/cyan night neon, crimson accents), strict anti-B&W / anti-sketch negative prompts, automatic color/detail re-roll guard (up to 3 attempts per shot), and a fresh `thumbnail_bg.png` per episode. Override via GitHub vars `SDXL_MODEL`, `SDXL_LORA`, `SDXL_LORA_WEIGHT`, `SDXL_LORA_SCALE`, `SDXL_LORA_TRIGGER`.
- **Edit:** Faster anti-jitter `2688×1536` → `1920×1080` (`30fps`) dynamic Ken Burns (zoom-in, zoom-out, pan L→R, pan R→L; stronger zoom on `tension`/`shout` beats), vibrant color grade (`contrast=1.07, saturation=1.15`), chunked **`0.9s` `xfade` cross-dissolves**, **zero burned-in captions/HUD/badges**, optional bottom-right PNG logo watermark (`assets/logo.png`, disable with `ENABLE_WATERMARK=false`), and soft `.srt` captions.
- **Thumbnails:** High-contrast full-color conflict scene + unobstructed corner brush labels + slanted `HINDI` badge (no eye-blocking arrows).
- **Upload Target:** Defaults to **Google Drive only** (`Manhwa-Noir-Episodes/<episode>-run-<num>`) including video, thumbnail, `.srt`, `episode.json`, and a ready-to-paste `upload_pack.txt`. YouTube auto-upload remains built in and ready to re-enable anytime with repo variable `ENABLE_YOUTUBE_UPLOAD=true` (or the `upload_to_youtube` manual dispatch input).

## Quickstart (Local)
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/init_assets.py
python scripts/01_generate_script.py --episode ep_test
python scripts/run_kaggle_batch.py --episode ep_test
python scripts/run_episode.py --episode ep_test
```

## GitHub Actions Secrets
Add under **Settings -> Secrets and variables -> Actions**:
- `GEMINI_API_KEY` (required)
- `GEMINI_API_KEY_BACKUP` (optional backup key)
- `KAGGLE_USERNAME` & `KAGGLE_KEY` (required for free `T4 x2` images + `svara-tts-v1` voice)
- `GDRIVE_TOKEN` (required in default Google Drive-only mode; also used for failure backups when YouTube mode is enabled)
- `YT_TOKEN_HI` (required only when `ENABLE_YOUTUBE_UPLOAD=true` or manual `upload_to_youtube=true`)
- `DISCORD_WEBHOOK_URL` (optional run notifications)

## Switch Between Google Drive & YouTube
- **Current default (Google Drive only):** Leave repo variable `ENABLE_YOUTUBE_UPLOAD` unset (or set to `false`). Customize destination folder via `GDRIVE_FOLDER` (default: `Manhwa-Noir-Episodes`).
- **Re-enable YouTube upload:** Set repo variable `ENABLE_YOUTUBE_UPLOAD` to `true` (or select `upload_to_youtube: true` when manually triggering the workflow).

## Customize Channel Branding
- Set repo variable or env `CHANNEL_NAME` (default: `DARK PANEL`) and `PLAYLIST_NAME` (default: `Dark Panel HI — Manhwa Thrillers`).
- Set `ENABLE_WATERMARK=false` to hide the bottom-right logo, or replace `assets/logo.png` with your own transparent PNG watermark.
- Optional voice cloning: drop a clean 5–12s deep Hindi baritone sample at `assets/voice_ref.wav` (plus its exact transcript at `assets/voice_ref.txt`) and Kaggle `svara-tts-v1` will automatically clone it via its built-in zero-shot prompt path.
