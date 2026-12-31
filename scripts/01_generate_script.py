"""Generate standalone first-person Hinglish thriller episode.json via Gemini."""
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

# Avoid sci-fi / non-grounded tropes in titles
BANNED_TITLE_WORDS = re.compile(
    r"\b(orbital|satellite|alien|zombie|apocalypse|laser|spaceship|dragon|demon|elf)\b",
    re.I,
)

# Remove words that pull SDXL/Illustrious toward B&W manga or rough sketches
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


def load_past_titles(path: Path) -> list[str]:
    if not path.exists():
        return []
    try:
        arr = json.loads(path.read_text(encoding="utf-8"))
        return [str(x).strip() for x in arr if str(x).strip()][-30:]
    except Exception:
        return []


def clean_narration(text: str) -> str:
    s = str(text or "")
    s = re.sub(r"[*_`#\[\]{}]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def clean_visual_tags(text: str) -> str:
    s = str(text or "")
    s = re.sub(r"[\[\]{}]", " ", s)
    s = BANNED_VISUAL_TERMS.sub("", s)
    s = re.sub(r"\s*,\s*,+", ", ", s)
    s = re.sub(r"\s+", " ", s).strip(" ,.")
    return s


def build_prompt(episode_id: str, idea: str, past_titles: list[str]) -> str:
    avoid = "\n".join(f"- {t}" for t in past_titles[-12:]) or "- (none yet)"
    return f"""
You are a top Hindi dark-thriller audio-drama writer crafting an original standalone YouTube story inspired by high-retention FULL-COLOR Korean thriller manhwa / webtoons (mistaken identity, calm psychological bluffing, betrayal -> cold revenge, secret billionaire/underworld chairman).

Episode ID: {episode_id}
Concept: {idea}

Avoid repeating these recent titles/plots:
{avoid}

STRICT STORY & FORMAT RULES:
1. **100% standalone complete story** (NO "Part 1", NO "Part 2", NO cliffhanger sequel begging). Deliver a sharp, satisfying ending with a final chilling twist/payoff.
2. **First-person solo male narrator ("मैं")** telling the story in calm, cold, gripping **conversational Hinglish**: write Hindi grammar and spoken words in clean **Devanagari Hindi**, while keeping natural English nouns in standard English spelling (e.g., `underworld boss`, `Maybach`, `contract`, `funeral`, `forensic lab`, `boardroom`, `audit`, `chairman`). Indic TTS models pronounce Devanagari Hindi accurately while keeping English nouns sharp. Keep narration free of emojis, asterisks, or brackets.
3. **Scene pacing:** Generate **EXACTLY 72 to 80 scenes**. Each scene's `narration` MUST be **22 to 28 words** (~9-11 seconds spoken at a calm 140-155 WPM baritone pace). Target ~11-13 minutes total runtime!
4. **Dramatic pauses:** Set `pause_after_s` to `0.55` to `0.85` right before major plot twists, internal monologues, or chilling quotes; use `0.20` to `0.32` for normal flow.
5. **Solo narrator delivery (`delivery` field):** Allowed values ONLY:
   - `"calm"` (default — ~80% of scenes, cold composed baritone)
   - `"whisper"` (secret revelations, eerie inner monologue, tense close-ups)
   - `"tension"` (danger, bluffing under pressure, standoff)
   - `"shout"` (RARE — maximum 1 or 2 peak climax scenes in the entire episode!)
6. **Title rules:** English curiosity-gap title ending with `| (Hindi)` (<= 95 chars). **ZERO character names** in titles or thumbnail labels! Use universal roles (`He`, `Boss`, `Mafia`, `Driver`, `Fiancée`, `Chairman`, `Guards`, `Sister`, `Billionaire`). Include a concrete number/money/stakes + status reversal.
7. **Visual tag rules (CRITICAL — for SDXL / Illustrious-XL full-color Korean manhwa):**
   - Write every `image_prompt`, `thumbnail_prompt`, and `characters` entry as **concise, comma-separated Danbooru-style visual tags**, NOT prose sentences!
   - **Always start `image_prompt` with the subject count**: `1boy, solo`, `1girl, solo`, `2boys`, `1boy, 1girl`, `multiple boys`, or `no humans` (for object close-ups like rings, envelopes, cars, watches).
   - **NEVER put proper character names** (like `Vikas`, `Riya`, `Arjun`) inside `image_prompt` or `thumbnail_prompt`! Describe them visually instead (`older man in charcoal suit`, `young woman in red dress`, `young man in black turtleneck`).
   - **ALWAYS include rich explicit COLORS and LIGHTING** in every single `image_prompt`: warm golden amber chandelier, cobalt blue night sky, cyan neon reflections, crimson tie/accents, rich mahogany wood desk, emerald glass windows, warm natural skin tones, deep navy shadows!
   - **STRICTLY BANNED words inside `image_prompt`, `thumbnail_prompt`, and `characters`:** `noir`, `monochrome`, `greyscale`, `grayscale`, `black and white`, `slate gray`, `sketch`, `lineart`, `manga`, `screentone`, `text`, `caption`, `speech bubble`, `split screen`, `multiple panels`, `comic grid`.
   - Set `characters` array on each scene ONLY to keys (`"mc"`, `"rival"`, `"ally"`) actually visible in that shot (use `[]` for `no humans` close-ups or side characters like a sister/guards!).
8. **Thumbnail rules:** Describe ONE unified FULL-COLOR 16:9 Korean manhwa confrontation scene with 2 contrasting characters (e.g., left: older panicked sweating businessman in dark navy suit; right: calm handsome young black-haired man in black turtleneck smirking coldly across a glossy mahogany table), glowing warm amber chandelier + blue rainy skyline window behind them, flying papers, sharp eyes, rich colors. Also return 2 short uppercase callout labels (`left`, `right`, 1–2 words each) + optional `accent`.
9. **NO sci-fi / doomsday / fantasy slop:** Grounded urban thriller / corporate revenge / underworld bluff only!

Return STRICT valid JSON only (no markdown fences):
{{
  "episode_id": "{episode_id}",
  "story_title": "Short internal story name",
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
  "thumbnail_prompt": "2boys, luxury corporate boardroom, floor-to-ceiling glass window, rainy midnight city skyline, cyan and magenta neon lights, warm golden chandelier overhead, mahogany conference table, flying white papers, left side panicked sweating older businessman in dark navy suit and red tie leaning back shocked, right side calm handsome young man with messy black hair in black turtleneck and tailored long coat sitting with cold smirk, intense eye contact, full color, vibrant lighting, dramatic contrast",
  "description": "Short gripping Hinglish + English YouTube description with hook lines and hashtags (no spoilers)",
  "tags": ["manhwa hindi", "hindi story", "manhwa explained in hindi", "thriller story hindi", "webtoon hindi", "revenge manhwa"],
  "fps": 30,
  "width": 1920,
  "height": 1080,
  "ambient_volume": 0.015,
  "characters": {{
    "mc": "1boy, handsome East Asian man, mid-20s, sharp dark eyes, messy swept black hair, calm cold expression, pale warm skin, black turtleneck sweater, tailored long black wool coat",
    "rival": "older man, late-40s, slicked-back graying hair, sharp angular face, dark navy double-breasted suit, burgundy silk tie, arrogant tense expression",
    "ally": "1girl, composed young woman, mid-20s, sleek black hair tied low, gold hairpin, tailored camel trench coat over black dress, sharp calculating eyes"
  }},
  "scenes": [
    {{
      "id": 1,
      "chapter": "The Cold Summons",
      "delivery": "calm",
      "mood": "tension",
      "pause_after_s": 0.55,
      "characters": ["mc"],
      "narration": "सिर्फ पाँच सौ रुपये के लिए मैं एक बारिश से भीगी skyscraper के boardroom में पहुँचा था... लेकिन आज मेरी किस्मत बदल गई।",
      "image_prompt": "1boy, solo, wide shot, back view, standing in vast luxury glass boardroom, floor-to-ceiling windows, heavy rain droplets on glass, glowing blue and gold city skyline at night, polished mahogany floor reflecting amber ceiling lights, dramatic rim light, deep navy shadows, full color"
    }},
    {{
      "id": 2,
      "chapter": "The Cold Summons",
      "delivery": "calm",
      "mood": "tension",
      "pause_after_s": 0.45,
      "characters": [],
      "narration": "फर्श पर वह सस्ता सफेद envelope पड़ा था जिसमें मेरी आखिरी salary के पाँच सौ रुपये रखे थे।",
      "image_prompt": "no humans, close-up, worn brown leather shoes beside crumpled white paper envelope on glossy dark marble floor, warm golden lamp reflection, cold blue window light, rain outside, sharp focus, rich contrast, full color"
    }}
  ]
}}
""".strip()


def call_gemini(prompt: str) -> dict:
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
            timeout=120_000,
            retry_options=types.HttpRetryOptions(attempts=1),
        )
    except Exception:
        http_opts = types.HttpOptions(api_version="v1beta", timeout=120_000)

    last_err = None
    for rnd in range(1, 3):
        if rnd > 1:
            print("[SCRIPT] All models hit transient errors — waiting 10s before retry round 2...", flush=True)
            time.sleep(10)
        for model_name in models:
            for ki, api_key in enumerate(keys, 1):
                t0 = time.time()
                try:
                    client = genai.Client(api_key=api_key, http_options=http_opts)
                    print(f"[SCRIPT] Round {rnd}: calling {model_name} (v1beta, key #{ki}, timeout=120s)...", flush=True)
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            temperature=0.82,
                        ),
                    )
                    raw = (resp.text or "").strip()
                    raw = re.sub(r"^```json\s*|\s*```$", "", raw, flags=re.I).strip()
                    parsed = json.loads(raw)
                    print(f"[SCRIPT] Success from {model_name} (key #{ki}) in {time.time() - t0:.1f}s", flush=True)
                    return parsed
                except Exception as e:
                    last_err = e
                    print(f"[SCRIPT] {model_name} (key #{ki}) failed after {time.time() - t0:.1f}s: {e}", flush=True)
    raise RuntimeError(f"All Gemini keys/models failed. Last error: {last_err}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", required=True)
    parser.add_argument("--idea", default="")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    load_env(root / ".env")
    past_path = root / "past_titles.json"
    past_titles = load_past_titles(past_path)

    rng = random.SystemRandom()
    if args.idea.strip():
        idea = args.idea.strip()
    else:
        genre = rng.choice(GENRES)
        twist = rng.choice(TWISTS)
        setting = rng.choice(SETTINGS)
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        idea = (
            f"Original standalone dark thriller ({today}, seed {rng.randint(10000, 99999)}). "
            f"Archetype: {genre}. Setting: {setting}. Core hook: A calm, broke underdog protagonist ends up {twist}. "
            f"Build escalating tension, sharp psychological bluffing, cold internal monologue, and a killer finale twist."
        )

    data = call_gemini(build_prompt(args.episode, idea, past_titles))

    # Validate & normalize
    data["episode_id"] = args.episode
    data["fps"] = 30
    data["width"] = 1920
    data["height"] = 1080
    data["ambient_volume"] = min(0.03, max(0.0, float(data.get("ambient_volume", 0.015))))

    # Fresh unique episode base seed (never reuses thumbnails across episodes)
    salt = f"{args.episode}|{rng.randint(1, 999999)}|{data.get('story_title', '')}"
    base_seed = int(hashlib.sha256(salt.encode("utf-8")).hexdigest()[:8], 16) % 2147480000
    data["base_seed"] = base_seed

    # Clean character visual tags & thumbnail prompt
    if isinstance(data.get("characters"), dict):
        data["characters"] = {k: clean_visual_tags(v) for k, v in data["characters"].items()}
    data["thumbnail_prompt"] = clean_visual_tags(data.get("thumbnail_prompt", ""))

    raw_titles = [
        t for t in [*(data.get("title_variants") or []), data.get("episode_title", "")]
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
        data.get("episode_title", "Wrong Turn Made Him The Silent Boss | (Hindi)"),
    )
    data["episode_title"] = win_title
    data["ranked_titles"] = ranked

    scenes = data.get("scenes") or []
    if len(scenes) < 40:
        raise RuntimeError(f"Too few scenes returned ({len(scenes)}). Expected 72-80.")

    shouts = 0
    for idx, sc in enumerate(scenes, start=1):
        sc["id"] = idx
        sc["seed"] = base_seed + idx * 31
        sc["pause_after_s"] = round(min(1.0, max(0.18, float(sc.get("pause_after_s", 0.28)))), 2)
        deliv = str(sc.get("delivery", "calm")).strip().lower()
        if deliv not in ("calm", "whisper", "tension", "shout"):
            deliv = "calm"
        if deliv == "shout":
            shouts += 1
            if shouts > 2:
                deliv = "tension"
        sc["delivery"] = deliv
        sc["narration"] = clean_narration(sc.get("narration", ""))
        sc["image_prompt"] = clean_visual_tags(sc.get("image_prompt", ""))

    ep_dir = root / "episodes" / args.episode
    ep_dir.mkdir(parents=True, exist_ok=True)
    ep_json = ep_dir / "episode.json"
    ep_json.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    # Track title to prevent repeats
    if win_title not in past_titles:
        past_titles.append(win_title)
        past_path.write_text(json.dumps(past_titles[-30:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    total_words = sum(len(s["narration"].split()) for s in scenes)
    print(f"[SCRIPT] Saved {ep_json} | {len(scenes)} scenes | {total_words} words (~{total_words/148:.1f} min) | title={win_title}", flush=True)


if __name__ == "__main__":
    main()
