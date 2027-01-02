# NoirFrame Manhwa — Manhwa Noir Auto (Hindi-Only)

Fully automated, **100% free** Hindi dark-thriller Korean manhwa YouTube pipeline built for Kaggle `T4 x2` + GitHub Actions + FFmpeg:

- **Format & Variety:** Standalone first-person Hinglish thrillers organized into 6 cohesive chapters (no `Part 2/3/4`, no date stamps). Rotates across **12 distinct thriller families** (locked-room mystery, heist double-cross, missing person, courtroom conspiracy, survival trap, undercover courier, blackmail, hospital cover-up, memory frame-up, art forgery, underground race, and secret owner) with a **5-episode family cooldown** plus post-generation trope detection so stories stop repeating the same *"secret owner / debt"* twist.
- **Voice:** Solo warm Hindi storytelling narrator (**`Rohit`**) via **`Indic Parler-TTS`** on Kaggle `T4 x2` (no reference clip required; pure Devanagari `tts_text` for smooth pronunciation while YouTube CC stays Hinglish), single-stage warm mastering to `-15 LUFS` with gentle late-night rain ambience (`0.010`). Soft `edge-tts` fallback only if a clip is missing.
- **Art & Dual-Character Consistency:** Full-color `1344×768` Korean manhwa via **`John6666/mam-max-manhwa-v1-sdxl`** (native `Illustrious-XL` manhwa checkpoint, no mismatched LoRA), **Phase 0 character reference portraits (`ref_*.png`)** fed into **IP-Adapter Plus SDXL ViT-H**:
  - Single-character shots: standard portrait lock (`IP_ADAPTER_SCALE`, default `0.50`).
  - Two-character confrontation shots & `thumbnail_bg.png`: **left/right regional masked IP-Adapter** (`IPAdapterMaskProcessor`, `DUAL_IP_ADAPTER_SCALE`, default `0.42`) with soft center feathering so *both* faces stay distinct and never blend (gracefully falls back to tag-lock if unsupported by the installed `diffusers` build).
  - Automatic color/detail re-roll guard (up to 3 attempts), plus fresh `thumbnail_bg.png` (Concept A) and `thumbnail_bg_b.png` (Concept B) per episode.
- **Cinematic Edit:** Anti-jitter `2688×1536` → `1920×1080` (`30fps`) 4-mode Ken Burns (zoom-in, zoom-out, pan L→R, pan R→L; stronger zoom on `tension`/`shout` beats), vibrant color grade (`contrast=1.06, saturation=1.12`), **`0.9s` cross-dissolves inside chapters + `fadeblack` across chapter breaks**, **subtle animated falling rain streak overlay** (`ENABLE_ATMOSPHERE=false` to disable), opening fade-in & ending fade-to-black, **zero burned-in captions**, optional bottom-right logo watermark (`ENABLE_WATERMARK=false` to disable), and soft Hinglish + English `.srt` upload for YouTube CC.
- **Thumbnails (Zero Playwright):** Pure **Pillow** 1280×720 thumbnails with auto-cached Google Fonts (`Permanent Marker` / `Anton`), rotated brush-label badges, radial vignette, and slanted `HINDI` ribbon — no Chromium download required. Produces **Variant A & Variant B** per episode, both QC'd by Gemini Vision.
- **Upload & View-Gated A/B Testing:** Always uploads directly to YouTube via `YT_TOKEN_HI` (with Google Drive backup kept only on failure). Supports an optional `privacy` dispatch input (`public` / `unlisted` / `private`) for safe test runs; scheduled daily cron always publishes `public`. Automatically A/B tests **both titles and thumbnails** across variants, waiting for **`TITLE_TEST_HOURS` (default `48h`) AND `TITLE_TEST_MIN_VIEWS` (default `30` new views)** before judging/rotating (capped at `TITLE_TEST_MAX_HOURS`, default `168h`, marking low-traffic videos `inconclusive` instead of guessing from 0–1 views).
- **Unverified Channel Notes:** While the channel is unverified, YouTube caps video length at **15 minutes** (episodes target ~10–13.5 min) and rejects API custom thumbnails with `403` (safely caught and skipped by `06_upload_youtube.py` and `optimize_titles.py` until phone verification is completed). Keep `ENABLE_WATERMARK=false` so YouTube Studio's clickable branding watermark doesn't overlap.

## GitHub Actions Secrets
- `GEMINI_API_KEY` (required), `GEMINI_API_KEY_BACKUP` (optional)
- `KAGGLE_USERNAME` & `KAGGLE_KEY` (required)
- `YT_TOKEN_HI` (required for YouTube auto-upload)
- `GDRIVE_TOKEN` (optional failure backup)
- `DISCORD_WEBHOOK_URL` (optional notifications)

## Useful Repo Variables
- `CHANNEL_NAME` (default: `NoirFrame Manhwa`), `PLAYLIST_NAME` (default: `NoirFrame Manhwa - Hindi Manhwa Thrillers`)
- `ENABLE_WATERMARK` (`true`/`false`), `ENABLE_ATMOSPHERE` (`true`/`false`)
- `SDXL_MODEL`, `SDXL_LORA`, `SDXL_LORA_WEIGHT`, `SDXL_LORA_SCALE`, `SDXL_LORA_TRIGGER`
- `IP_ADAPTER_SCALE` (default: `0.50`), `DUAL_IP_ADAPTER_SCALE` (default: `0.42`)
- `PARLER_MODEL`, `TTS_SPEAKER`, `GEMINI_SCRIPT_MODELS`
- `TITLE_TEST_HOURS` (default: `48`), `TITLE_TEST_MIN_VIEWS` (default: `30`), `TITLE_TEST_MAX_HOURS` (default: `168`)
