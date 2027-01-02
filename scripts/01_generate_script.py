"""Generate standalone first-person Hinglish thriller episode.json via multi-step Gemini calls (Outline + 6 focused Chapters) with strict trope-family cooldown."""
import argparse
import hashlib
import json
import os
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from google import genai
from google.genai import types

from youtube_extras import pick_best_variant

# 12 distinct grounded dark-thriller families (only 1 is "secret_owner" so stories stay fresh!)
STORY_ARCHETYPES = [
    {
        "family": "locked_room_mystery",
        "genre": "Snowed-In Locked Room Murder Mystery",
        "twist": "realizing the victim's own wristwatch was tampered with to fake the time of death while everyone blames the caretaker",
        "setting": "isolated mountainside colonial guesthouse during a midnight thunderstorm with warm brass lamps and blue lightning windows",
    },
    {
        "family": "heist_double_cross",
        "genre": "High-Stakes Vault Heist Double-Cross",
        "twist": "discovering mid-escape that his own heist partner swapped the diamond case for an incriminating hard drive",
        "setting": "rain-slicked museum service corridor and underground vault lit by emerald security lasers, steel doors, and amber emergency lights",
    },
    {
        "family": "missing_person",
        "genre": "Vanished Witness Midnight Search",
        "twist": "finding his missing friend's untouched phone transmitting live from inside the exact police station handling the case",
        "setting": "empty neon-lit overnight railway station and rain-soaked overpass with sodium amber streetlights and cyan platform displays",
    },
    {
        "family": "courtroom_conspiracy",
        "genre": "Rigged Trial Evidence Swap Thriller",
        "twist": "uncovering a missing 14-second CCTV frame inside an old dashcam backup that flips the prosecution's star witness into the killer",
        "setting": "moody walnut-paneled courtroom corridor and late-night law archive office with warm desk lamps and deep cobalt rainy windows",
    },
    {
        "family": "survival_trap",
        "genre": "One-Night Psychological Trap House",
        "twist": "figuring out the anonymous host invited six strangers to pay back a buried hit-and-run secret from seven years ago",
        "setting": "abandoned coastal lighthouse villa at midnight with stormy teal ocean waves, flickering amber chandelier, and red stairwell lights",
    },
    {
        "family": "fake_identity_spy",
        "genre": "Undercover Courier Caught Between Two Handlers",
        "twist": "decoding the stamped customs receipt inside his jacket to realize both rival agencies are actually run by the same ghost broker",
        "setting": "foggy late-night shipping port container yard with crimson crane beacons, teal floodlights, and wet asphalt reflections",
    },
    {
        "family": "blackmail_thriller",
        "genre": "Anonymous Midnight Blackmail Escalation",
        "twist": "tracing the blackmailer's burner SIM ping straight back to the trusted neighbor sitting across his dining table",
        "setting": "cramped neon-glowing apartment rooftop and rain-streaked stairwell with warm tungsten hallway bulbs and indigo city haze",
    },
    {
        "family": "medical_coverup",
        "genre": "Night-Shift Hospital Cover-Up Thriller",
        "twist": "spotting a mismatched blood-group vial in the incinerator tray that proves the VIP patient never actually died that night",
        "setting": "quiet midnight hospital intensive care hallway with sterile cyan fluorescent glow, warm nurse-station desk lamp, and rainy skylight",
    },
    {
        "family": "memory_frameup",
        "genre": "Missing-Hours Alibi Frame-Up Mystery",
        "twist": "piecing together receipt timestamps and wet shoe prints to prove his own brother staged the entire crime to steal his passport",
        "setting": "all-night neon diner and foggy subway tunnel entrance with glowing magenta signage, warm booth lights, and slick wet pavement",
    },
    {
        "family": "art_forgery",
        "genre": "Stolen Painting Forgery Con Thriller",
        "twist": "using UV light on the restoration varnish to reveal the museum's prized antique was painted only three weeks ago inside their own basement",
        "setting": "candlelit heritage art restoration studio and private gallery vault with warm amber track spotlights and deep teal shadows",
    },
    {
        "family": "underground_race",
        "genre": "Sabotaged Midnight Street Race Thriller",
        "twist": "checking the shattered brake caliper in the junkyard to expose the team mentor who bet against his own driver to clear old gambling scars",
        "setting": "rain-soaked industrial garage and midnight highway pit lane with electric cyan neon reflections, crimson tail-lights, and warm halogen work lamps",
    },
    {
        "family": "secret_owner",
        "genre": "Undercover Heir Quiet Boardroom Reckoning",
        "twist": "letting the arrogant rival burn his own credibility on stage before signing the quiet acquisition document that shuts the division down",
        "setting": "glass skyscraper corporate boardroom overlooking midnight rainstorms, cyan neon skyline, and warm amber desk lamps",
    },
]

FAMILY_COOLDOWN = 5

BANNED_TITLE_WORDS = re.compile(
    r"\b(orbital|satellite|alien|zombie|apocalypse|laser|spaceship|dragon|demon|elf)\b",
    re.I,
)

# Regex rules used to detect trope drift (especially secret-owner / debt / mafia / ₹500 gig repeats)
FAMILY_DETECTORS: dict[str, re.Pattern[str]] = {
    "secret_owner": re.compile(
        r"\b(secret owner|true owner|bought the (?:entire )?(?:firm|company|empire|hotel|hospital|mafia)|"
        r"owning their|owns the (?:entire )?(?:firm|company|mafia|debt|empire)|boardroom debt|"
        r"entire debt|debt trap|billionaire|500 million|\$500m|₹500|500 rupees|"
        r"mafia council|hired as a waiter|left him for the boss|fired him|humiliated and fired|"
        r"quiet intern|broke intern|undercover ceo|secret boss|secret billionaire|chairman)\b",
        re.I,
    ),
    "heist_double_cross": re.compile(r"\b(heist|vault|diamond case)\b", re.I),
    "locked_room_mystery": re.compile(r"\b(locked room|snowed[- ]in|guesthouse)\b", re.I),
    "medical_coverup": re.compile(r"\b(hospital|icu|blood[- ]group|night[- ]shift doctor)\b", re.I),
    "art_forgery": re.compile(r"\b(forgery|painting|restoration|varnish|gallery)\b", re.I),
    "courtroom_conspiracy": re.compile(r"\b(courtroom|trial|prosecutor|dashcam)\b", re.I),
}

BANNED_VISUAL_TERMS = re.compile(
    r"\b(noir|monochrome|greyscale|grayscale|black and white|b&w|sketch|rough sketch|lineart|line art|ink drawing|pencil drawing|charcoal|screentone|manga|slate gray|slate grey|colorless|desaturated|sepia)\b",
    re.I,
)


def load_env(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        ln = raw.strip()
        if not ln or ln.startswith("#") or "=" not in ln:
            continue
        k, v = ln.split("=", 1)
        if k.strip() and v.strip() and k.strip() not in os.environ:
            os.environ[k.strip()] = v.strip().strip('"').strip("'")


def infer_family(title: str, genre: str = "", twist: str = "", setting: str = "") -> str:
    blob = " | ".join([title, genre, twist, setting])
    for fam, pat in FAMILY_DETECTORS.items():
        if pat.search(blob):
            return fam
    if re.search(r"\b(boardroom|gala|banquet|memorial hall|mafia|fiancee|fiancée)\b", blob, re.I):
        return "secret_owner"
    return ""


def load_past_history(path: Path) -> list[dict]:
    """Backward-compatible loader supporting strings and {title, family, genre, twist, setting} dicts."""
    if not path.exists():
        return []
    try:
        arr = json.loads(path.read_text(encoding="utf-8"))
        out = []
        for item in arr[-30:]:
            if isinstance(item, dict):
                t = str(item.get("title") or "").strip()
                if t:
                    g = str(item.get("genre") or "").strip()
                    tw = str(item.get("twist") or "").strip()
                    st = str(item.get("setting") or "").strip()
                    fam = str(item.get("family") or "").strip() or infer_family(t, g, tw, st)
                    out.append({
                        "title": t,
                        "family": fam,
                        "genre": g,
                        "twist": tw,
                        "setting": st,
                    })
            else:
                t = str(item or "").strip()
                if t:
                    out.append({
                        "title": t,
                        "family": infer_family(t),
                        "genre": "",
                        "twist": "",
                        "setting": "",
                    })
        return out
    except Exception:
        return []


def pick_fresh_archetype(rng: random.SystemRandom, history: list[dict]) -> dict:
    recent_families = {h.get("family") for h in history[-FAMILY_COOLDOWN:] if h.get("family")}
    recent_settings = {h.get("setting") for h in history[-4:] if h.get("setting")}
    fresh = [
        a for a in STORY_ARCHETYPES
        if a["family"] not in recent_families and a["setting"] not in recent_settings
    ]
    if not fresh:
        fresh = [a for a in STORY_ARCHETYPES if a["family"] not in recent_families]
    if not fresh:
        fresh = STORY_ARCHETYPES
    return rng.choice(fresh)


def detect_trope_collision(outline: dict, blocked_families: set[str]) -> str | None:
    """Return a clear error message if Gemini drifted into a cooled-down trope family."""
    fields = [
        str(outline.get("story_title") or ""),
        str(outline.get("episode_title") or ""),
        " ".join(str(x) for x in (outline.get("title_variants") or [])),
        str(outline.get("description") or ""),
    ]
    labels = outline.get("thumbnail_labels") or {}
    if isinstance(labels, dict):
        fields.extend(str(labels.get(k) or "") for k in ("left", "right", "accent"))
    blob = " | ".join(fields)
    for fam in blocked_families:
        pat = FAMILY_DETECTORS.get(fam)
        if pat:
            m = pat.search(blob)
            if m:
                return f"Detected cooled-down trope '{fam}' (matched '{m.group(0)}'). Choose a completely different plot!"
    return None


def clean_narration(text: str) -> str:
    s = str(text or "")
    s = re.sub(r"[*_`#\[\]{}]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def clean_visual_tags(text: str) -> str:
    s = str(text or "")
    s = re.sub(r"[\[\]{}]", " ", s)
    s = BANNED_VISUAL_TERMS.sub("", s)
    s = re.sub(r"\s*,\s*,+", ", ", s)
    return re.sub(r"\s+", " ", s).strip(" ,.")


def get_gemini_config() -> tuple[list[str], list[str], types.HttpOptions]:
    keys = [
        k for k in [
            os.environ.get("GEMINI_API_KEY", "").strip(),
            os.environ.get("GEMINI_API_KEY_BACKUP", "").strip(),
        ]
        if k
    ]
    if not keys:
        raise SystemExit("Missing GEMINI_API_KEY.")
    env_models = os.environ.get("GEMINI_SCRIPT_MODELS", "").strip()
    if env_models:
        models = [m.strip() for m in env_models.split(",") if m.strip()]
    else:
        models = [
            "gemini-3-flash-preview",
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemini-3.8-flash",
        ]
    try:
        http_opts = types.HttpOptions(
            api_version="v1beta",
            timeout=90_000,
            retry_options=types.HttpRetryOptions(attempts=1),
        )
    except Exception:
        http_opts = types.HttpOptions(api_version="v1beta", timeout=90_000)
    return keys, models, http_opts


def call_gemini(prompt: str, label: str, temperature: float = 0.80, validator=None) -> dict:
    keys, models, http_opts = get_gemini_config()
    last_err = None
    for rnd in range(1, 3):
        if rnd > 1:
            print(f"[SCRIPT] {label}: transient failure across models — waiting 10s before retry round 2...", flush=True)
            time.sleep(10)
        for model_name in models:
            for ki, api_key in enumerate(keys, 1):
                t0 = time.time()
                try:
                    client = genai.Client(api_key=api_key, http_options=http_opts)
                    print(f"[SCRIPT] {label} | round {rnd} | {model_name} (key #{ki})...", flush=True)
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            temperature=temperature,
                        ),
                    )
                    raw = (resp.text or "").strip()
                    raw = re.sub(r"^```json\s*|\s*```$", "", raw, flags=re.I).strip()
                    parsed = json.loads(raw)
                    if validator is not None:
                        validator(parsed)
                    print(f"[SCRIPT] {label} OK via {model_name} (key #{ki}) in {time.time() - t0:.1f}s", flush=True)
                    return parsed
                except Exception as e:
                    last_err = e
                    print(f"[SCRIPT] {label} {model_name} (key #{ki}) failed after {time.time() - t0:.1f}s: {e}", flush=True)
    raise RuntimeError(f"{label}: all Gemini keys/models failed. Last error: {last_err}")


def build_outline_prompt(
    episode_id: str,
    idea: str,
    past_titles: list[str],
    blocked_families: set[str],
    picked_setting: str,
    extra_warning: str = "",
) -> str:
    avoid = "\n".join(f"- {t}" for t in past_titles[-12:]) or "- (none yet)"
    blocked_line = ", ".join(sorted(blocked_families)) if blocked_families else "(none)"
    extra_bans = ""
    if "secret_owner" in blocked_families:
        extra_bans = (
            "\nCRITICAL ANTI-REPETITION BAN (MUST OBEY):\n"
            "- DO NOT use a 'secret owner', 'true owner', 'billionaire buyout', 'buying the firm/company', "
            "'boardroom debt', 'mafia council', '₹500 gig', 'waiter/intern humiliated', or 'fiancée left for boss' plot!\n"
            "- Stay strictly inside the assigned Concept & Setting below (no corporate buyouts, no gala ambushes).\n"
        )
    if extra_warning:
        extra_bans += f"\nCORRECTION FROM PREVIOUS ATTEMPT: {extra_warning}\n"

    return f"""
You are a top Hindi dark-thriller showrunner planning a **100% standalone 6-chapter Korean manhwa audio-drama** (~12 minutes, 72-78 total scenes).

Episode ID: {episode_id}
Concept: {idea}
Blocked recent story families (cooldown — DO NOT reuse): {blocked_line}

Avoid repeating these recent titles/plots:
{avoid}
{extra_bans}
PLANNING RULES:
1. Complete standalone story arc across **EXACTLY 6 chapters** (12 to 13 scenes each). Chapter 6 MUST deliver a sharp, satisfying twist and complete ending (NO Part 2 / cliffhanger).
2. Define **3 unmistakable color-coded characters** (`mc`, `rival`, `ally`) as concise comma-separated Danbooru visual tags (NO prose, NO character names, NO B&W/sketch words).
3. Give each chapter a locked `location_tags` and `lighting_tags` (vivid full-color lighting: amber/gold lamps, cobalt/cyan night rain, crimson accents, emerald/teal tones, deep navy shadows) so all shots inside that chapter look visually continuous like one real episode!
4. `episode_title`: English curiosity-gap hook ending in `| (Hindi)` (<= 95 chars, ZERO character names, concrete stakes/reversal).
5. `description`: 2-3 gripping Hinglish hook lines (no spoilers, no hashtags — uploader auto-adds Chapters, CTA, and story-specific Hashtags).
6. `tags`: 12-16 targeted YouTube SEO tags (each <= 30 chars, mix of story-specific thriller terms + Hindi manhwa terms).
7. **TWO distinct thumbnail concepts for A/B testing** (both unified FULL-COLOR 16:9 Korean manhwa confrontation scenes, ZERO text/bubbles inside art, left side character key first and right side character key second):
   - `thumbnail_prompt` + `thumbnail_labels` (Concept A: dramatic tension standoff between `thumbnail_chars[0]` on LEFT and `thumbnail_chars[1]` on RIGHT).
   - `thumbnail_prompt_b` + `thumbnail_labels_b` (Concept B: DIFFERENT angle/object/emotion — e.g. close-up clue revelation, shocked betrayal reaction, or chase framing using the same characters!).
   - `thumbnail_chars`: 2 character keys in exact `[left_key, right_key]` order (e.g. `["rival", "mc"]`).
8. NO sci-fi / fantasy slop (no aliens, zombies, lasers, monsters, orbital strikes).

Return STRICT valid JSON only (no markdown fences):
{{
  "episode_id": "{episode_id}",
  "story_title": "Short internal name matching the unique concept",
  "episode_title": "Curiosity hook English title with concrete stakes & twist | (Hindi)",
  "title_variants": [
    "Variant 1 <= 92 chars | (Hindi)",
    "Variant 2 <= 92 chars | (Hindi)",
    "Variant 3 <= 92 chars | (Hindi)"
  ],
  "thumbnail_chars": ["rival", "mc"],
  "thumbnail_labels": {{
    "left": "WRONG ALIBI",
    "right": "REAL CLUE",
    "accent": "MIDNIGHT TWIST"
  }},
  "thumbnail_labels_b": {{
    "left": "WHO LIED?",
    "right": "CAUGHT LIVE",
    "accent": "ONE MISTAKE"
  }},
  "thumbnail_prompt": "2people, {picked_setting or 'dramatic midnight thriller setting'}, left side panicked sweating rival leaning back in shock, right side calm young investigator holding crucial physical clue with cold smirk, full color, vibrant lighting, dramatic contrast",
  "thumbnail_prompt_b": "1boy, solo, extreme close-up dramatic angle, {picked_setting or 'dramatic midnight thriller setting'}, young protagonist wide-eyed in tense realization holding glowing evidence under amber lamp and cool cyan rain light, sharp shadows, full color",
  "description": "एक रात, एक ग़लती और एक ऐसा सच जिसे सबने छुपाने की कोशिश की...\\n\\nसुनिए यह standalone dark-thriller Korean manhwa story पूरी Hindi narration के साथ — बिना किसी Part 2 के इंतज़ार के!",
  "tags": ["manhwa hindi", "manhwa explained in hindi", "hindi thriller story", "mystery manhwa hindi", "webtoon hindi", "crime thriller hindi", "suspense story hindi", "korean manhwa hindi", "dark thriller hindi", "audio story hindi", "plot twist hindi", "detective story hindi", "hindi story", "manhwa recap hindi"],
  "characters": {{
    "mc": "1boy, sharp-eyed South Asian man, mid-20s, messy dark hair, calm intense expression, distinct signature jacket color, warm natural skin tone",
    "rival": "1boy, tense older man, late-40s, distinct hairstyle and glasses or scar, contrasting coat color, sharp suspicious eyes",
    "ally": "1girl, alert young woman, mid-20s, distinct hairstyle and hair accessory, contrasting trench coat or cardigan, observant expression"
  }},
  "chapters": [
    {{
      "chapter_num": 1,
      "title": "The First Clue",
      "scene_count": 13,
      "location_tags": "specific physical location matching the concept, key props, weather outside",
      "lighting_tags": "warm amber key light, cool cobalt blue ambient light, crisp colored rim highlights, deep navy shadows, full color",
      "beat_summary": "Hook the listener in Scene 1 with the core danger or mystery and introduce the key contradiction.",
      "ending_hook": "MC spots one impossible physical detail that proves someone is lying."
    }}
  ]
}}
""".strip()


def build_chapter_prompt(
    outline: dict,
    chapter: dict,
    chapter_idx: int,
    total_chapters: int,
    prev_tail: list[str],
    shouts_left: int,
) -> str:
    is_last = chapter_idx == total_chapters
    target_n = min(14, max(10, int(chapter.get("scene_count") or 12)))
    prev_ctx = "\n".join(f"- {ln}" for ln in prev_tail) if prev_tail else "- (Story opening — hook the viewer in Scene 1 immediately!)"
    ending_note = (
        "THIS IS THE FINAL CHAPTER: deliver the chilling climax twist and a sharp, satisfying standalone ending (zero Part 2 begging)."
        if is_last
        else f"End this chapter naturally leading into this hook: {chapter.get('ending_hook', '')}"
    )
    return f"""
You are writing **Chapter {chapter_idx} of {total_chapters}** for the Hindi dark-thriller Korean manhwa audio-drama "{outline.get('story_title', '')}".

Story Premise: {outline.get('episode_title', '')}
Characters (keep colors & outfits consistent; ONLY reference their keys in `characters` array):
{json.dumps(outline.get('characters', {}), ensure_ascii=False)}

Current Chapter:
- Title: {chapter.get('title', '')}
- Exact Scene Count: **{target_n} scenes**
- Locked Location Tags: {chapter.get('location_tags', '')}
- Locked Lighting/Color Tags: {chapter.get('lighting_tags', '')}
- Story Beat: {chapter.get('beat_summary', '')}
- {ending_note}

Previous narration lines (continue seamlessly without repeating):
{prev_ctx}

STRICT WRITING & VISUAL-SYNC RULES:
1. **First-person solo male narrator ("मैं")** in gripping, natural **conversational Hinglish**:
   - `narration`: clean **Devanagari Hindi** with natural English nouns in standard English spelling (`corridor`, `evidence`, `passport`, `CCTV`, `vault`, `alibi`) — used for YouTube Hinglish CC subtitles.
   - `tts_text`: the **exact same sentence** rewritten in **pure spoken Devanagari** for smooth TTS pronunciation (transliterate English words and write all numbers/currency in Hindi words — zero Latin letters, zero digits, zero symbols).
   - No emojis, asterisks, or brackets in either field.
2. **Tight beat pacing:** Each scene's `narration` (and `tts_text`) MUST be **20 to 26 words** (~8-10 seconds spoken). Write **EXACTLY {target_n} scenes**!
3. **1:1 Visual-to-Narration Sync (CRITICAL!):** Every scene's `image_prompt` MUST literally depict the **exact object, person, facial reaction, or action mentioned in THAT scene's `narration`!** Vary camera framing smoothly like a film storyboard: wide establishing -> medium shot -> over-the-shoulder -> close-up face -> object detail.
4. **Locked Location & Color Consistency:** Keep the chapter's location and color palette (`{chapter.get('location_tags', '')}` + `{chapter.get('lighting_tags', '')}`) in your visual tags so consecutive shots feel like ONE continuous movie scene!
5. **Visual Tag Rules & Dual-Character Face Locking (CRITICAL!):**
   - Concise comma-separated Danbooru-style tags (NOT prose sentences!).
   - ALWAYS start `image_prompt` with subject count: `1boy, solo`, `1girl, solo`, `2boys`, `1boy, 1girl`, `multiple boys`, or `no humans`.
   - **ZERO proper character names** in `image_prompt`!
   - **BANNED visual words:** `noir`, `monochrome`, `greyscale`, `grayscale`, `black and white`, `slate gray`, `sketch`, `lineart`, `manga`, `screentone`, `text`, `caption`, `speech bubble`, `split screen`, `comic grid`.
   - For **1-character shots**: set `"characters": ["mc"]` (or `["rival"]` / `["ally"]`).
   - For **2-character confrontation shots**: set `"characters": ["left_key", "right_key"]` AND explicitly write **`left side ..., right side ...`** in `image_prompt` in that **exact same order**! (Our Kaggle renderer uses left/right regional IP-Adapter face-locking so both faces stay unmistakable and never blend!)
   - Prefer clean separation between the two people (facing each other across a desk/doorway/table, medium two-shot) — never overlapping faces.
   - For object/environment close-ups: set `"characters": []` and start with `no humans`.
6. **Dramatic Rhythm (`pause_after_s` & `delivery`):**
   - `pause_after_s`: `0.25–0.38` normal flow, `0.55–0.85` right before reveals/twists/chilling quotes.
   - `delivery`: `"calm"` (default ~80%), `"whisper"`, `"tension"`, or `"shout"` (remaining budget for entire episode: **{shouts_left}** max!).

Return STRICT valid JSON only (no markdown fences):
{{
  "scenes": [
    {{
      "delivery": "calm",
      "mood": "tension",
      "pause_after_s": 0.45,
      "characters": ["mc"],
      "narration": "आधी रात के सन्नाटे में मैंने अपनी टॉर्च उस पुराने दरवाज़े पर डाली... और तभी मुझे नीचे फ़र्श पर एक अजीब निशान दिखा।",
      "tts_text": "आधी रात के सन्नाटे में मैंने अपनी टॉर्च उस पुराने दरवाज़े पर डाली... और तभी मुझे नीचे फ़र्श पर एक अजीब निशान दिखा।",
      "image_prompt": "1boy, solo, wide shot, back view, {chapter.get('location_tags', '')}, {chapter.get('lighting_tags', '')}, holding flashlight, tense posture"
    }}
  ]
}}
""".strip()


def validate_outline(d: dict) -> None:
    chs = d.get("chapters") or []
    if len(chs) < 5:
        raise ValueError(f"Outline returned only {len(chs)} chapters (expected 6).")
    if not isinstance(d.get("characters"), dict) or not d["characters"]:
        raise ValueError("Outline missing characters dict.")


def validate_chapter(d: dict, min_scenes: int = 8) -> None:
    scs = d.get("scenes") or []
    if len(scs) < min_scenes:
        raise ValueError(f"Chapter returned only {len(scs)} scenes (expected >= {min_scenes}).")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", required=True)
    parser.add_argument("--idea", default="")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    load_env(root / ".env")
    past_path = root / "past_titles.json"
    history = load_past_history(past_path)
    past_titles = [h["title"] for h in history]

    rng = random.SystemRandom()
    picked_family, picked_genre, picked_twist, picked_setting = "", "", "", ""
    blocked_families: set[str] = set()
    if args.idea.strip():
        idea = args.idea.strip()
        picked_family = infer_family(idea)
    else:
        blocked_families = {h.get("family") for h in history[-FAMILY_COOLDOWN:] if h.get("family")}
        arch = pick_fresh_archetype(rng, history)
        picked_family = arch["family"]
        picked_genre = arch["genre"]
        picked_twist = arch["twist"]
        picked_setting = arch["setting"]
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        print(
            f"[SCRIPT] Trope rotation -> family='{picked_family}' | genre='{picked_genre}' | "
            f"blocked={sorted(blocked_families)}",
            flush=True,
        )
        idea = (
            f"Original standalone dark thriller ({today}, seed {rng.randint(10000, 99999)}). "
            f"Story family: {picked_family}. Archetype: {picked_genre}. "
            f"Setting: {picked_setting}. Core twist hook: A calm underdog protagonist ends up {picked_twist}. "
            f"Build escalating suspense, grounded clues, sharp psychological tension, and a killer finale twist."
        )

    outline = None
    extra_warning = ""
    for attempt in range(2):
        candidate = call_gemini(
            build_outline_prompt(args.episode, idea, past_titles, blocked_families, picked_setting, extra_warning=extra_warning),
            label=f"OUTLINE{'' if attempt == 0 else '_RETRY'}",
            temperature=0.82 if attempt == 0 else 0.72,
            validator=validate_outline,
        )
        collision = detect_trope_collision(candidate, blocked_families) if not args.idea.strip() else None
        if not collision:
            outline = candidate
            break
        print(f"[SCRIPT] Trope cooldown triggered: {collision}", flush=True)
        extra_warning = collision
        outline = candidate  # fallback if retry also hits a false positive

    assert outline is not None
    chapters = outline["chapters"][:6]
    char_map = {k: clean_visual_tags(v) for k, v in outline["characters"].items()}

    all_scenes: list[dict] = []
    prev_tail: list[str] = []
    shouts_used = 0
    salt = f"{args.episode}|{rng.randint(1, 999999)}|{outline.get('story_title', '')}"
    base_seed = int(hashlib.sha256(salt.encode("utf-8")).hexdigest()[:8], 16) % 2147480000

    for ci, ch in enumerate(chapters, start=1):
        time.sleep(1.5)
        ch_title = str(ch.get("title") or f"Chapter {ci}").strip()
        ch_res = call_gemini(
            build_chapter_prompt(outline, ch, ci, len(chapters), prev_tail, max(0, 2 - shouts_used)),
            label=f"CH{ci}/{len(chapters)}",
            temperature=0.78,
            validator=validate_chapter,
        )
        raw_scs = ch_res.get("scenes") or []
        for sc in raw_scs:
            sid = len(all_scenes) + 1
            deliv = str(sc.get("delivery", "calm")).strip().lower()
            if deliv not in ("calm", "whisper", "tension", "shout"):
                deliv = "calm"
            if deliv == "shout":
                shouts_used += 1
                if shouts_used > 2:
                    deliv = "tension"
            narr = clean_narration(sc.get("narration", ""))
            if not narr:
                continue
            tts_text = clean_narration(sc.get("tts_text", "")) or narr
            img_p = clean_visual_tags(sc.get("image_prompt", ""))
            valid_chars = [c for c in (sc.get("characters") or []) if c in char_map]
            all_scenes.append({
                "id": sid,
                "chapter": ch_title,
                "delivery": deliv,
                "mood": str(sc.get("mood") or "tension").strip().lower(),
                "pause_after_s": round(min(1.0, max(0.18, float(sc.get("pause_after_s", 0.30)))), 2),
                "characters": valid_chars,
                "narration": narr,
                "tts_text": tts_text,
                "image_prompt": img_p,
                "seed": base_seed + sid * 31,
            })
        prev_tail = [s["narration"] for s in all_scenes[-2:]]

    if len(all_scenes) < 40:
        raise RuntimeError(f"Too few scenes assembled across chapters ({len(all_scenes)}).")

    raw_titles = [
        t for t in [*(outline.get("title_variants") or []), outline.get("episode_title", "")]
        if t and not BANNED_TITLE_WORDS.search(str(t))
    ]
    cleaned_titles = []
    for t in raw_titles:
        s = str(t).strip()
        if "(hindi)" not in s.lower():
            s = f"{s.rstrip(' |')} | (Hindi)"
        cleaned_titles.append(s[:100])
    win_title, ranked = pick_best_variant(
        cleaned_titles,
        outline.get("episode_title", "One Mistake Changed Everything Tonight | (Hindi)"),
    )

    raw_thumb_chars = [c for c in (outline.get("thumbnail_chars") or []) if c in char_map]
    if len(raw_thumb_chars) < 2:
        raw_thumb_chars = [k for k in ("rival", "mc") if k in char_map][:2]

    default_labels_a = {"left": "NO ESCAPE", "right": "THE TRAP", "accent": "COLD TWIST"}
    default_labels_b = {"left": "WHO LIED?", "right": "REAL CLUE", "accent": "ONE MISTAKE"}

    data = {
        "episode_id": args.episode,
        "story_title": str(outline.get("story_title") or "").strip(),
        "episode_title": win_title,
        "ranked_titles": ranked,
        "title_variants": outline.get("title_variants") or [],
        "family": picked_family,
        "genre": picked_genre,
        "twist": picked_twist,
        "setting": picked_setting,
        "thumbnail_chars": raw_thumb_chars,
        "thumbnail_labels": outline.get("thumbnail_labels") or default_labels_a,
        "thumbnail_labels_b": outline.get("thumbnail_labels_b") or default_labels_b,
        "thumbnail_prompt": clean_visual_tags(outline.get("thumbnail_prompt", "")),
        "thumbnail_prompt_b": clean_visual_tags(outline.get("thumbnail_prompt_b", "")),
        "description": str(outline.get("description") or "").strip(),
        "tags": outline.get("tags") or [],
        "fps": 30,
        "width": 1920,
        "height": 1080,
        "ambient_volume": 0.010,
        "base_seed": base_seed,
        "characters": char_map,
        "scenes": all_scenes,
    }

    ep_dir = root / "episodes" / args.episode
    ep_dir.mkdir(parents=True, exist_ok=True)
    ep_json = ep_dir / "episode.json"
    ep_json.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    # Save trope memory so back-to-back episodes rotate family, genre, twist, and setting
    if win_title not in past_titles:
        history.append({
            "title": win_title,
            "family": picked_family or infer_family(win_title, picked_genre, picked_twist, picked_setting),
            "genre": picked_genre,
            "twist": picked_twist,
            "setting": picked_setting,
        })
        past_path.write_text(json.dumps(history[-30:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    total_words = sum(len(s["narration"].split()) for s in all_scenes)
    print(f"[SCRIPT] Saved {ep_json} | family={picked_family} | {len(chapters)} chapters | {len(all_scenes)} scenes | {total_words} words (~{total_words/148:.1f} min) | title={win_title}", flush=True)


if __name__ == "__main__":
    main()
