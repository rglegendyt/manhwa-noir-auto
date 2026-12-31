"""Generate standalone first-person Hinglish thriller episode.json via multi-step Gemini calls (Outline + 6 focused Chapters) with trope rotation memory."""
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

GENRES = [
    "Mistaken Identity Underworld Boss Bluff",
    "Secret Owner Exposed Bullies Live",
    "Framed In The Rain Then Awakened Audit System",
    "Poor Driver Mistaken For Silent Mafia Chairman",
    "Betrayed By Fiancee And Boss Then Bought The Firm",
    "Contract Marriage To A Billionaire Heiress With A Dark Secret",
    "Underground Auction Bluff That Bankrupted A Syndicate",
    "Second Life Revenge Against Greedy Ex And Corrupt Family",
    "Quiet Intern Who Secretly Controls The Boardroom Debt",
    "Wrong Funeral Gig Turned Into Underworld Council Takeover",
]

TWISTS = [
    "taking a ₹500 cash gig at a VIP memorial hall and walking straight into a secret mafia council",
    "getting framed for a ₹400 crore corporate leak and thrown into the rain before exposing the real culprit live",
    "watching his fiancée steal his three years of work for a rich executive before calmly signing the buyout order",
    "arriving in an old wool coat and broken phone only for every suited guard to bow thinking he is the vanished chairman",
    "getting suspended and humiliated alongside his younger sister before revealing who owns the entire school trust",
    "entering a cold contract marriage only to discover his billionaire wife hid a 15-year secret about his father",
    "surviving a ruthless boardroom ambush with only bluffing, sharp observation, and one encrypted contract",
    "waking up in his second life on the exact rainy night he lost everything and choosing the loyal stranger instead",
]

SETTINGS = [
    "rain-soaked neon city streets outside a dark marble memorial hall with black Maybach cars and cyan/amber reflections",
    "rich mahogany wood-paneled luxury underworld council room lit by warm golden chandeliers and blue night windows",
    "glass skyscraper corporate boardroom overlooking midnight rainstorms, cyan neon skyline, and warm amber desk lamps",
    "luxury basement interrogation room with a warm golden hanging lamp, dark navy shadows, and crimson accents",
    "grand hotel banquet hall with glowing gold chandeliers contrasting against deep cobalt stormy windows outside",
    "rain-drenched luxury mansion driveway with warm amber gate lamps, blue neon rain, and suited guards holding black umbrellas",
]

BANNED_TITLE_WORDS = re.compile(
    r"\b(orbital|satellite|alien|zombie|apocalypse|laser|spaceship|dragon|demon|elf)\b",
    re.I,
)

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


def load_past_history(path: Path) -> list[dict]:
    """Backward-compatible loader supporting both plain title strings and {title, genre, twist, setting} dicts."""
    if not path.exists():
        return []
    try:
        arr = json.loads(path.read_text(encoding="utf-8"))
        out = []
        for item in arr[-30:]:
            if isinstance(item, dict):
                t = str(item.get("title") or "").strip()
                if t:
                    out.append({
                        "title": t,
                        "genre": str(item.get("genre") or "").strip(),
                        "twist": str(item.get("twist") or "").strip(),
                        "setting": str(item.get("setting") or "").strip(),
                    })
            else:
                t = str(item or "").strip()
                if t:
                    out.append({"title": t, "genre": "", "twist": "", "setting": ""})
        return out
    except Exception:
        return []


def pick_fresh(rng: random.SystemRandom, options: list[str], recent_used: list[str]) -> str:
    blocked = set(x for x in recent_used if x)
    fresh = [o for o in options if o not in blocked]
    return rng.choice(fresh if fresh else options)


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


def build_outline_prompt(episode_id: str, idea: str, past_titles: list[str]) -> str:
    avoid = "\n".join(f"- {t}" for t in past_titles[-12:]) or "- (none yet)"
    return f"""
You are a top Hindi dark-thriller showrunner planning a **100% standalone 6-chapter Korean manhwa audio-drama** (~12 minutes, 72-78 total scenes).

Episode ID: {episode_id}
Concept: {idea}

Avoid repeating these recent titles/plots:
{avoid}

PLANNING RULES:
1. Complete standalone story arc across **EXACTLY 6 chapters** (12 to 13 scenes each). Chapter 6 MUST deliver a sharp, satisfying twist and complete ending (NO Part 2 / cliffhanger).
2. Define **3 unmistakable color-coded characters** (`mc`, `rival`, `ally`) as concise comma-separated Danbooru visual tags (NO prose, NO character names, NO B&W/sketch words).
3. Give each chapter a locked `location_tags` and `lighting_tags` (vivid full-color lighting: amber/gold lamps, cobalt/cyan night rain, crimson accents, mahogany interiors, deep navy shadows) so all shots inside that chapter look visually continuous like one real episode!
4. `episode_title`: English curiosity-gap hook ending in `| (Hindi)` (<= 95 chars, ZERO character names, concrete stakes/reversal).
5. `description`: 2-3 gripping Hinglish hook lines (no spoilers, no hashtags — uploader auto-adds Chapters, CTA, and story-specific Hashtags).
6. `tags`: 12-16 targeted YouTube SEO tags (each <= 30 chars, mix of story tropes + Hindi manhwa terms).
7. `thumbnail_prompt`: ONE unified FULL-COLOR 16:9 Korean manhwa confrontation scene with 2 contrasting characters (left: panicked sweating older man in dark navy suit + red tie; right: calm handsome young black-haired man in black turtleneck smirking coldly across mahogany table), glowing amber chandelier + blue rainy skyline window, flying papers.
8. NO sci-fi / fantasy slop (no aliens, zombies, lasers, monsters, orbital strikes).

Return STRICT valid JSON only (no markdown fences):
{{
  "episode_id": "{episode_id}",
  "story_title": "Short internal name",
  "episode_title": "Curiosity hook English title with stakes & reversal | (Hindi)",
  "title_variants": [
    "Variant 1 <= 92 chars | (Hindi)",
    "Variant 2 <= 92 chars | (Hindi)",
    "Variant 3 <= 92 chars | (Hindi)"
  ],
  "thumbnail_labels": {{
    "left": "FAKE BOSS",
    "right": "TRUE OWNER",
    "accent": "COLD REVENGE"
  }},
  "thumbnail_prompt": "2boys, luxury corporate boardroom, floor-to-ceiling glass window, rainy midnight city skyline, cyan and crimson neon lights, warm golden chandelier, mahogany conference table, flying white papers, left side panicked sweating older businessman in dark navy suit and red tie, right side calm handsome young man with messy black hair in black turtleneck smirking coldly, full color, vibrant lighting, dramatic contrast",
  "description": "एक आम इंसान जिसे सबने कमज़ोर समझकर धोखा दिया... लेकिन उस बारिश वाली रात को एक चाल ने सब कुछ पलट दिया।\\n\\nसुनिए यह standalone dark-thriller Korean manhwa story पूरी Hindi narration के साथ — बिना किसी Part 2 के इंतज़ार के!",
  "tags": ["manhwa hindi", "manhwa explained in hindi", "hindi thriller story", "revenge manhwa hindi", "webtoon hindi", "billionaire story hindi", "betrayal story hindi", "korean manhwa hindi", "dark thriller hindi", "audio story hindi", "mafia manhwa hindi", "ceo revenge hindi", "hindi story", "manhwa recap hindi"],
  "characters": {{
    "mc": "1boy, handsome East Asian man, mid-20s, sharp dark eyes, messy swept black hair, calm cold expression, warm pale skin, black turtleneck sweater, tailored long black wool coat",
    "rival": "1boy, older man, late-40s, slicked-back graying hair, sharp angular face, dark navy double-breasted suit, crimson silk tie, gold wristwatch, arrogant expression",
    "ally": "1girl, composed young woman, mid-20s, sleek black hair tied low, gold hairpin, tailored camel trench coat over black dress, sharp calculating eyes"
  }},
  "chapters": [
    {{
      "chapter_num": 1,
      "title": "The Cold Summons",
      "scene_count": 13,
      "location_tags": "luxury glass skyscraper boardroom, floor-to-ceiling windows, mahogany conference table, leather chairs, rainy midnight city skyline",
      "lighting_tags": "warm golden amber chandelier, cool cobalt blue rain light, cyan city neon reflections, deep navy shadows, full color",
      "beat_summary": "MC arrives for a small gig or meeting, gets humiliated and framed by rival while staying eerily calm.",
      "ending_hook": "MC notices one crucial detail on the table that exposes rival's lie."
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
   - `narration`: clean **Devanagari Hindi** with natural English nouns in standard English spelling (`boardroom`, `audit`, `contract`, `Maybach`, `chairman`, `evidence`) — used for YouTube Hinglish CC subtitles.
   - `tts_text`: the **exact same sentence** rewritten in **pure spoken Devanagari** for smooth TTS pronunciation (transliterate English words like `बोर्डरूम`, `ऑडिट`, `कॉन्ट्रैक्ट`, `मेबैक`, `चेयरमैन`, `एविडेंस`, and write all numbers/currency in Hindi words like `पाँच सौ रुपये`, `चार सौ करोड़` — zero Latin letters, zero digits, zero symbols).
   - No emojis, asterisks, or brackets in either field.
2. **Tight beat pacing:** Each scene's `narration` (and `tts_text`) MUST be **20 to 26 words** (~8-10 seconds spoken). Write **EXACTLY {target_n} scenes**!
3. **1:1 Visual-to-Narration Sync (CRITICAL!):** Every scene's `image_prompt` MUST literally depict the **exact object, person, facial reaction, or action mentioned in THAT scene's `narration`!** Vary camera framing smoothly like a film storyboard: wide establishing -> medium shot -> over-the-shoulder -> close-up face -> object detail.
4. **Locked Location & Color Consistency:** Keep the chapter's location and color palette (`{chapter.get('location_tags', '')}` + `{chapter.get('lighting_tags', '')}`) in your visual tags so consecutive shots feel like ONE continuous movie scene!
5. **Visual Tag Rules (SDXL / Illustrious-XL full-color Korean manhwa):**
   - Concise comma-separated Danbooru-style tags (NOT prose sentences!).
   - ALWAYS start `image_prompt` with subject count: `1boy, solo`, `1girl, solo`, `2boys`, `1boy, 1girl`, `multiple boys`, or `no humans`.
   - **ZERO proper character names** in `image_prompt`!
   - **BANNED visual words:** `noir`, `monochrome`, `greyscale`, `grayscale`, `black and white`, `slate gray`, `sketch`, `lineart`, `manga`, `screentone`, `text`, `caption`, `speech bubble`, `split screen`, `comic grid`.
   - Set `"characters"` array to `["mc"]`, `["rival"]`, or `["ally"]` for single-character shots (triggers IP-Adapter portrait locking!), `["mc", "rival"]` only for occasional 2-person shots, or `[]` for `no humans` close-ups/extras.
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
      "narration": "सिर्फ पाँच सौ रुपये के लिए मैं बारिश से भीगी उस glass skyscraper के boardroom तक पहुँचा था... लेकिन आज मेरी किस्मत बदल गई।",
      "tts_text": "सिर्फ पाँच सौ रुपये के लिए मैं बारिश से भीगी उस ग्लास स्काईस्क्रेपर के बोर्डरूम तक पहुँचा था... लेकिन आज मेरी किस्मत बदल गई।",
      "image_prompt": "1boy, solo, wide shot, back view, {chapter.get('location_tags', '')}, {chapter.get('lighting_tags', '')}, standing quietly near glass window, rain droplets"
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
    picked_genre, picked_twist, picked_setting = "", "", ""
    if args.idea.strip():
        idea = args.idea.strip()
    else:
        picked_genre = pick_fresh(rng, GENRES, [h["genre"] for h in history[-5:]])
        picked_twist = pick_fresh(rng, TWISTS, [h["twist"] for h in history[-5:]])
        picked_setting = pick_fresh(rng, SETTINGS, [h["setting"] for h in history[-4:]])
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        print(f"[SCRIPT] Trope rotation -> genre='{picked_genre}' | setting='{picked_setting[:40]}...'", flush=True)
        idea = (
            f"Original standalone dark thriller ({today}, seed {rng.randint(10000, 99999)}). "
            f"Archetype: {picked_genre}. Setting: {picked_setting}. Core hook: A calm, broke underdog protagonist ends up {picked_twist}. "
            f"Build escalating tension, sharp psychological bluffing, cold internal monologue, and a killer finale twist."
        )

    outline = call_gemini(
        build_outline_prompt(args.episode, idea, past_titles),
        label="OUTLINE",
        temperature=0.82,
        validator=validate_outline,
    )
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
        outline.get("episode_title", "Wrong Turn Made Him The Silent Boss | (Hindi)"),
    )

    data = {
        "episode_id": args.episode,
        "story_title": str(outline.get("story_title") or "").strip(),
        "episode_title": win_title,
        "ranked_titles": ranked,
        "title_variants": outline.get("title_variants") or [],
        "genre": picked_genre,
        "twist": picked_twist,
        "setting": picked_setting,
        "thumbnail_labels": outline.get("thumbnail_labels") or {"left": "FAKE BOSS", "right": "TRUE OWNER", "accent": "COLD REVENGE"},
        "thumbnail_prompt": clean_visual_tags(outline.get("thumbnail_prompt", "")),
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

    # Save trope memory so back-to-back episodes rotate genre, twist, and setting
    if win_title not in past_titles:
        history.append({
            "title": win_title,
            "genre": picked_genre,
            "twist": picked_twist,
            "setting": picked_setting,
        })
        past_path.write_text(json.dumps(history[-30:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    total_words = sum(len(s["narration"].split()) for s in all_scenes)
    print(f"[SCRIPT] Saved {ep_json} | {len(chapters)} chapters | {len(all_scenes)} scenes | {total_words} words (~{total_words/148:.1f} min) | title={win_title}", flush=True)


if __name__ == "__main__":
    main()
