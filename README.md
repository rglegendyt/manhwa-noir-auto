# Manhwa Noir Auto (Hindi-Only)

Fully automated, **100% free** Hindi noir thriller manhwa YouTube pipeline built for Kaggle `T4 x2` + GitHub Actions + FFmpeg:

- **Format:** Standalone first-person Hinglish noir thrillers (no `Part 2/3/4`, no date stamps)
- **Voice:** Solo deep male Hindi narrator via open-weight **`kenpath/svara-tts-v1`** + **`hubertsiuzdak/snac_24khz`** on Kaggle `T4 x2` (optional zero-shot cloning if you add `assets/voice_ref.wav` + `assets/voice_ref.txt`), mastered with `highpass=f=80,acompressor=threshold=-18dB:ratio=3,loudnorm=I=-14:TP=-1.5:LRA=11` and dry ambient tension (`0.015`). Clean dry `edge-tts` safety fallback only if a Kaggle WAV is missing. **No paid TTS APIs.**
- **Art:** `1344×768` moody Korean thriller manhwa stills via **`OnomaAIResearch/Illustrious-xl-early-release-v0`** + **`Muapi/manhwa-artstyle-webtoon-lora`** (`manhwa-artstyle`, scale `0.75`), warm-amber indoor vs. cold rainy slate-blue palettes, baked-in rain/smoke/rim lighting, strict anti-panel negative prompts, and fresh `thumbnail_bg.png` per episode. Override via GitHub vars `SDXL_MODEL`, `SDXL_LORA` (set `none` to disable), `SDXL_LORA_WEIGHT`, `SDXL_LORA_SCALE`, `SDXL_LORA_TRIGGER`. (Merged alternative: `John6666/mam-max-manhwa-v1-sdxl` with `SDXL_LORA=none`.)
- **Edit:** Anti-jitter `2688×1536` → `1920×1080` (`30fps`) alternating slow zoom-in / zoom-out Ken Burns, chunked **`0.9s` `xfade` cross-dissolves** synced to exact narration beats, **zero burned-in captions/HUD/badges**, bottom-right PNG logo watermark (`assets/logo.png`), and soft `.srt` upload for YouTube CC.
- **Thumbnails:** High-contrast hero/conflict scene + grunge brush labels + curved arrows + slanted `HINDI` corner badge (zero `EP` dates or HUD boxes).
- **Upload Target:** Defaults to **Google Drive only** (`Manhwa-Noir-Episodes/<episode>-run-<num>`). YouTube auto-upload remains built in and ready to re-enable anytime with repo variable `ENABLE_YOUTUBE_UPLOAD=true` (or the `upload_to_youtube` manual dispatch input).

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
- Set repo variable or env `CHANNEL_NAME` (default: `DARK PANEL HI`) and `PLAYLIST_NAME` (default: `Dark Panel HI — Manhwa Thrillers`).
- Replace `assets/logo.png` with your own transparent PNG watermark anytime.
- Optional voice cloning: drop a clean 5–12s deep Hindi baritone sample at `assets/voice_ref.wav` (plus its exact transcript at `assets/voice_ref.txt`) and Kaggle `svara-tts-v1` will automatically clone it via its built-in zero-shot prompt path.
