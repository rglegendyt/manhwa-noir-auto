# Manhwa Noir Auto (Hindi-Only)

Fully automated, **100% free** Hindi dark-thriller Korean manhwa video pipeline built for Kaggle `T4 x2` + GitHub Actions + FFmpeg:

- **Format:** Standalone first-person Hinglish thrillers organized into 6–8 cohesive chapters (no `Part 2/3/4`, no date stamps)
- **Voice:** Solo deep male Hindi narrator via open-weight **`kenpath/svara-tts-v1`** + **`hubertsiuzdak/snac_24khz`** on Kaggle `T4 x2` (optional zero-shot cloning via `assets/voice_ref.wav` + `assets/voice_ref.txt`), mastered to `-14 LUFS` with a subtle midnight rain + low-end tension bed (`0.018`). Clean dry `edge-tts` fallback only if a WAV is missing.
- **Art & Character Consistency:** Full-color `1344×768` Korean manhwa via **`John6666/mam-max-manhwa-v1-sdxl`** (native `Illustrious-XL` manhwa checkpoint, no mismatched LoRA), **Phase 0 character reference portraits (`ref_*.png`)** fed into **IP-Adapter Plus SDXL ViT-H** (`scale=0.50`) on single-character shots so faces, hair, and outfits stay consistent across the entire episode, Danbooru-tag visual prompts with explicit colors, strict anti-B&W / anti-sketch negative prompts, automatic color/detail re-roll guard (up to 3 attempts), and a fresh `thumbnail_bg.png` per episode.
- **Cinematic Edit:** Faster anti-jitter `2688×1536` → `1920×1080` (`30fps`) 4-mode Ken Burns (zoom-in, zoom-out, pan L→R, pan R→L; stronger zoom on `tension`/`shout` beats), vibrant color grade (`contrast=1.07, saturation=1.15`), **`0.9s` cross-dissolves inside chapters + `1.1s` `fadeblack` across chapter breaks**, **subtle animated falling rain streak overlay** (`ENABLE_ATMOSPHERE=false` to disable), opening fade-in & ending fade-to-black, **zero burned-in captions**, optional bottom-right logo watermark (`ENABLE_WATERMARK=false` to disable), and soft `.srt` captions.
- **Thumbnails:** Full-color confrontation scene + unobstructed corner brush labels + slanted `HINDI` badge (no eye-blocking arrows).
- **Upload Target:** Defaults to **Google Drive only** (`Manhwa-Noir-Episodes/<episode>-run-<num>`) with MP4, thumbnail, `.srt`, `episode.json`, and ready-to-paste `upload_pack.txt`. YouTube auto-upload remains built in and ready to re-enable via repo variable `ENABLE_YOUTUBE_UPLOAD=true` (or manual `upload_to_youtube: true`).

## GitHub Actions Secrets
- `GEMINI_API_KEY` (required), `GEMINI_API_KEY_BACKUP` (optional)
- `KAGGLE_USERNAME` & `KAGGLE_KEY` (required)
- `GDRIVE_TOKEN` (required in Drive-only mode; failure backups in YouTube mode)
- `YT_TOKEN_HI` (required only when YouTube upload is enabled)
- `DISCORD_WEBHOOK_URL` (optional notifications)

## Useful Repo Variables
- `ENABLE_YOUTUBE_UPLOAD` (`false` default / `true` to upload to YouTube)
- `GDRIVE_FOLDER` (default: `Manhwa-Noir-Episodes`)
- `CHANNEL_NAME` (default: `DARK PANEL`), `PLAYLIST_NAME`
- `ENABLE_WATERMARK` (`true`/`false`), `ENABLE_ATMOSPHERE` (`true`/`false`)
- `SDXL_MODEL`, `SDXL_LORA`, `SDXL_LORA_WEIGHT`, `SDXL_LORA_SCALE`, `SDXL_LORA_TRIGGER`, `IP_ADAPTER_SCALE`, `SVARA_MODEL`, `GEMINI_SCRIPT_MODELS`
