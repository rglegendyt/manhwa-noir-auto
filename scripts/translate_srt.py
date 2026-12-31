"""Translate Hinglish captions.srt into natural English captions_en.srt while preserving exact millisecond timestamps."""
import argparse
import json
import os
import re
from pathlib import Path

from google import genai
from google.genai import types

BATCH_SIZE = 25


def parse_srt(text: str) -> list[dict]:
    blocks = []
    for raw in re.split(r"\r?\n\r?\n+", text.strip()):
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if len(lines) < 3 or "-->" not in lines[1]:
            continue
        blocks.append({
            "id": lines[0],
            "ts": lines[1],
            "text": " ".join(lines[2:]),
        })
    return blocks


def translate_batch(batch: list[dict], keys: list[str], models: list[str], http_opts: types.HttpOptions) -> dict[str, str]:
    payload = [{"id": b["id"], "text": b["text"]} for b in batch]
    prompt = (
        "Translate these Hindi/Hinglish dark-thriller narration subtitle lines into natural, punchy, cinematic English. "
        "Keep the exact same `id` for every item. Return STRICT JSON only as a list of objects: "
        '[{"id": "1", "en": "..."}].\n\n'
        + json.dumps(payload, ensure_ascii=False)
    )
    for model_name in models:
        for api_key in keys:
            try:
                client = genai.Client(api_key=api_key, http_options=http_opts)
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.25,
                    ),
                )
                raw = re.sub(r"^```json\s*|\s*```$", "", (resp.text or "").strip(), flags=re.I).strip()
                arr = json.loads(raw)
                if isinstance(arr, list):
                    return {str(item["id"]): str(item.get("en", "")).strip() for item in arr if "id" in item}
            except Exception as e:
                print(f"[SRT-EN] {model_name} err: {e}", flush=True)
    return {}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", required=True)
    args = parser.parse_args()

    keys = [
        k for k in [
            os.environ.get("GEMINI_API_KEY", "").strip(),
            os.environ.get("GEMINI_API_KEY_BACKUP", "").strip(),
        ]
        if k
    ]
    if not keys:
        print("[SRT-EN] No GEMINI_API_KEY — skipping English CC.", flush=True)
        return

    ep_dir = Path(__file__).resolve().parent.parent / "episodes" / args.episode
    src = ep_dir / "audio" / "captions.srt"
    dst = ep_dir / "audio" / "captions_en.srt"
    if not src.exists():
        print("[SRT-EN] captions.srt missing — skipping English CC.", flush=True)
        return

    blocks = parse_srt(src.read_text(encoding="utf-8"))
    if not blocks:
        return

    models = ["gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
    try:
        http_opts = types.HttpOptions(
            api_version="v1beta",
            timeout=60_000,
            retry_options=types.HttpRetryOptions(attempts=1),
        )
    except Exception:
        http_opts = types.HttpOptions(api_version="v1beta", timeout=60_000)

    translated: dict[str, str] = {}
    for start in range(0, len(blocks), BATCH_SIZE):
        batch = blocks[start : start + BATCH_SIZE]
        part = translate_batch(batch, keys, models, http_opts)
        if not part:
            print(f"[SRT-EN] Batch {start + 1}-{start + len(batch)} failed — skipping English CC cleanly.", flush=True)
            return
        translated.update(part)

    out_blocks = []
    ok_count = 0
    for b in blocks:
        en_txt = translated.get(b["id"], "").strip()
        if en_txt:
            ok_count += 1
        out_blocks.append(f"{b['id']}\n{b['ts']}\n{en_txt or b['text']}\n")

    dst.write_text("\n".join(out_blocks), encoding="utf-8")
    print(f"[SRT-EN] Wrote {dst.name} ({ok_count}/{len(blocks)} lines translated, exact timestamps preserved).", flush=True)


if __name__ == "__main__":
    main()
