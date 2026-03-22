"""
TCF Vocab Pipeline
==================
1. Parse tcf_notes.xlsx  → extract expressions + document text
2. Load tcf_vocab.csv    → existing cache
3. Remove expressions already in cache
4. Call Gemini API       → get one example sentence per new expression
5. Append new rows       → tcf_vocab.csv
6. Rebuild               → tcf_vocab.apkg  (via genanki)

Dependencies:
    pip install openpyxl pandas requests genanki
"""

import os
import re
import json
import hashlib
import pandas as pd
import genanki
from google import genai
from google.genai import types
from pathlib import Path

# ── Config ────────────────────────────────────────────────────────────────────
XLSX_PATH   = Path("tcf_WritingT3_vocab.xlsx")
CSV_PATH    = Path("tcf_WritingT3_vocab.csv")
APKG_PATH   = Path("tcf_WritingT3_vocab.apkg")
GEMINI_MODEL = "gemini-3-flash-preview"

# Stable IDs derived from deck/model name so re-runs never duplicate in Anki
def _stable_id(name: str) -> int:
    return int(hashlib.md5(name.encode()).hexdigest()[:8], 16)

DECK_NAME  = "TCF Vocabulary"
DECK_ID    = _stable_id(DECK_NAME)
MODEL_NAME = "TCF Basic"
MODEL_ID   = _stable_id(MODEL_NAME)

# ── 1. Parse tcf_notes.xlsx ───────────────────────────────────────────────────
PAIR_RE = re.compile(r"(.+?)\s*=\s*(.+)")   # fr_expr = en_expr

def parse_xlsx(path: Path) -> tuple[list[str], list[tuple[str, str]]]:
    """
    Returns:
        documents : list of raw text strings from column A
        pairs     : list of (fr_expression, en_expression) from cols B & C
    """
    wb = pd.read_excel(path, header=None, dtype=str).fillna("")
    documents: list[str] = []
    pairs: list[tuple[str, str]] = []

    for _, row in wb.iterrows():
        col_a = str(row.iloc[0]).strip()
        if col_a:
            documents.append(col_a)

        for col_idx in (1, 2):          # columns B and C
            cell = str(row.iloc[col_idx]).strip() if len(row) > col_idx else ""
            cell = cell.split("\n")
            for line in cell:
                m = PAIR_RE.match(line)
                if m:
                    fr = m.group(1).strip()
                    en = m.group(2).strip()
                    if fr:
                        pairs.append((fr, en))

    return documents, pairs

# ── 2. Load CSV cache ─────────────────────────────────────────────────────────
CSV_COLS = ["fr_expression", "en_expression", "example_sentence"]

def load_cache(path: Path) -> pd.DataFrame:
    if path.exists():
        df = pd.read_csv(path, dtype=str).fillna("")
        # ensure all expected columns exist
        for c in CSV_COLS:
            if c not in df.columns:
                df[c] = ""
        return df[CSV_COLS]
    return pd.DataFrame(columns=CSV_COLS)

# ── 3. Deduplicate ────────────────────────────────────────────────────────────
def filter_new(
    pairs: list[tuple[str, str]],
    cache: pd.DataFrame,
) -> list[tuple[str, str]]:
    cached = set(cache["fr_expression"].str.strip().str.lower())
    seen: set[str] = set()
    new_pairs: list[tuple[str, str]] = []
    for fr, en in pairs:
        key = fr.strip().lower()
        if key not in cached and key not in seen:
            new_pairs.append((fr, en))
            seen.add(key)
    return new_pairs

# ── 4. Gemini API — batch call ────────────────────────────────────────────────
GEMINI_PROMPT_TMPL = """\
You are a French language assistant. Below is a French text followed by a list of expressions.
For each expression, find ONE sentence in the text that contains it (exact or inflected form).
Return ONLY a valid JSON object — no markdown, no explanation — with this shape:
{{
  "<expression>": "<sentence>",
  ...
}}
If no sentence is found for an expression, use an empty string "" as the value.

--- TEXT ---
{text}

--- EXPRESSIONS ---
{expressions}
"""

def call_gemini(documents: list[str], expressions: list[str]) -> dict[str, str]:
    """Returns {fr_expression: example_sentence}."""
    text_block = "\n\n".join(documents)
    expr_block = "\n".join(expressions)
    prompt = GEMINI_PROMPT_TMPL.format(text=text_block, expressions=expr_block)

    client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))

    contents = [
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=prompt)],
        )
    ]
    config = types.GenerateContentConfig(
        thinking_config=types.ThinkingConfig(thinking_level="HIGH"),
        # No GoogleSearch tool — corpus is already in the prompt
    )

    # Collect streamed chunks into one string, then parse JSON
    raw_text = ""
    for chunk in client.models.generate_content_stream(
        model=GEMINI_MODEL,
        contents=contents,
        config=config,
    ):
        if chunk.text:
            raw_text += chunk.text

    # Strip accidental markdown fences before parsing
    clean = re.sub(r"```(?:json)?", "", raw_text).strip()
    return json.loads(clean)

# ── 5 & 6. Append to CSV + rebuild .apkg ─────────────────────────────────────
# ── TTS helper ────────────────────────────────────────────────────────────────
# Uses Anki's native built-in TTS (macOS system voices — no internet needed).
# Voices tried in order: Thomas (fr-FR) → Amelie (fr-CA) → any fr_FR fallback.
FR_VOICES = "Apple_Thomas,Apple_Amelie"

def tts_tag(field: str, speed: float = 0.9) -> str:
    """Wrap a field name in Anki's native TTS tag (Anki 2.1.50+)."""
    return (
        f"[anki:tts lang=fr_FR voices={FR_VOICES} "
        f"speed={speed}]{{{{field}}}}[/anki:tts]"
    ).replace("{field}", f"{{{{{field}}}}}")

ANKI_MODEL = genanki.Model(
    MODEL_ID,
    MODEL_NAME,
    fields=[
        {"name": "French"},      # plain expression text
        {"name": "English"},
        {"name": "Sentence"},    # plain sentence text
    ],
    templates=[
        {
            "name": "TCF Card",
            # TTS auto-plays the expression on the front
            "qfmt": (
                f"<div class='fr'>{{{{French}}}}</div>"
                f"{tts_tag('French')}"
            ),
            # TTS auto-plays the sentence on the back
            "afmt": (
                "{{FrontSide}}<hr>"
                "<div class='en'>{{English}}</div>"
                f"<div class='ex'>{{{{Sentence}}}}</div>"
                f"{tts_tag('Sentence', speed=0.85)}"
            ),
        }
    ],
    css="""
        .card {
        font-family: Arial, sans-serif;
        font-size: 20px;
        text-align: center;
        padding: 20px;
        }
        .ex {
        font-size: 16px;
        margin-top: 14px;
        color: var(--color-fg-subtle, #666);
        text-align: left;
        max-width: 500px;
        margin-left: auto;
        margin-right: auto;
        }   

        .light .card {
            color: #222;
            background-color: #ffffff;
        }

        .light .fr {
            color: #2c6fad;
        }

        .light .en {
            color: #222;
        }

        .light .ex {
            color: #666;
        }

        .nightMode .card {
            color: #ddd;
            background-color: #1e1e1e;
        }

        .nightMode .fr {
            color: #6fb3ff;
        }

        .nightMode .en {
            color: #e6e6e6;
        }

        .nightMode .ex {
            color: #aaa;
        }
    """,
    # css="""
    #     .card { font-family: Arial, sans-serif; font-size: 20px;
    #             text-align: center; padding: 20px;
    #             color: var(--color-fg, #222);
    #             background-color: var(--color-canvas, #fff); }
    #     .fr   { font-size: 26px; font-weight: bold;
    #             color: var(--color-blue, #2c6fad); }
    #     .en   { font-size: 22px; color: var(--color-fg, #222);
    #             margin-top: 10px; }
    #     .ex   { font-size: 16px; font-style: italic; margin-top: 14px;
    #             color: var(--color-fg-subtle, #666); }
    # """,
)

def build_apkg(df: pd.DataFrame, path: Path) -> None:
    deck = genanki.Deck(DECK_ID, DECK_NAME)
    for _, row in df.iterrows():
        note = genanki.Note(
            model=ANKI_MODEL,
            fields=[
                row["fr_expression"],
                row["en_expression"],
                row["example_sentence"],
            ],
        )
        deck.add_note(note)
    genanki.Package(deck).write_to_file(str(path))
    print(f"  ✓ Wrote {len(df)} cards → {path}")

# ── Main ──────────────────────────────────────────────────────────────────────
def main() -> None:
    # 1. Parse xlsx
    print("Parsing xlsx …")
    documents, pairs = parse_xlsx(XLSX_PATH)
    print(f"  {len(documents)} document blocks, {len(pairs)} expression pairs")

    # 2. Load cache
    print("Loading CSV cache …")
    cache = load_cache(CSV_PATH)
    print(f"  {len(cache)} cached expressions")

    # 3. Filter duplicates
    new_pairs = filter_new(pairs, cache)
    print(f"  {len(new_pairs)} new expressions after deduplication")

    # 4. Call Gemini (only if there is something new)
    new_rows: list[dict] = []
    if new_pairs:
        print("Calling Gemini API …")
        fr_exprs = [fr for fr, _ in new_pairs]
        sentences = call_gemini(documents, fr_exprs)
        for fr, en in new_pairs:
            sentence = sentences.get(fr, "")
            new_rows.append({
                "fr_expression":    fr,
                "en_expression":    en,
                "example_sentence": sentence,
            })
        print(f"  Received {sum(bool(r['example_sentence']) for r in new_rows)}"
              f"/{len(new_rows)} sentences from Gemini")

    # 5. Append to CSV
    if new_rows:
        new_df = pd.DataFrame(new_rows, columns=CSV_COLS)
        updated = pd.concat([cache, new_df], ignore_index=True)
        updated.to_csv(CSV_PATH, index=False, encoding="utf-8-sig")
        print(f"  ✓ CSV updated → {CSV_PATH}  ({len(updated)} total rows)")
    else:
        updated = cache
        print("  No new rows — CSV unchanged.")

    # 6. Rebuild .apkg
    print("Building Anki deck …")
    build_apkg(updated, APKG_PATH)

if __name__ == "__main__":
    main()
    