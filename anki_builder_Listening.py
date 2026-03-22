#!/usr/bin/env python3
"""
TCF Vocab Pipeline — questions.txt edition
==========================================
1. Parse questions.txt  → (fr_expression, en_expression, example_sentence)
2. Load tcf_vocab.csv   → existing cache
3. Deduplicate          → skip expressions already in cache
4. Append new rows      → tcf_vocab.csv
5. Rebuild              → tcf_vocab.apkg  (same deck ID as anki_builder.py)

TTS: front word + back sentence both auto-play via Anki native TTS (fr_FR).

Dependencies:
    pip install pandas genanki
"""

import re
import hashlib
import pandas as pd
import genanki
from pathlib import Path

# ── Config ────────────────────────────────────────────────────────────────────
BASE      = Path(__file__).parent
FILENAME  = "tcf_Listening_vocab"
TXT_PATH  = BASE / "questions.txt"
CSV_PATH  = BASE / f"{FILENAME}.csv"
APKG_PATH = BASE / f"{FILENAME}.apkg"

# Stable IDs — must match anki_builder.py so Anki treats them as the same deck
def _stable_id(name: str) -> int:
    return int(hashlib.md5(name.encode()).hexdigest()[:8], 16)

DECK_NAME  = FILENAME
DECK_ID    = _stable_id(DECK_NAME)
MODEL_NAME = "TCF Basic"
MODEL_ID   = _stable_id(MODEL_NAME)

# ── Parse questions.txt ───────────────────────────────────────────────────────
# Format: "fr_expr = en_definition, [A-D]. example sentence"
LINE_RE    = re.compile(r"^(.+?)\s*=\s*(.+)$")
EXAMPLE_RE = re.compile(r"^(.+?)[,\.]\s+[A-D]\.\s+(.+)$")

def parse_txt(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        m = LINE_RE.match(line)
        if not m:
            continue
        fr  = m.group(1).strip()
        rest = m.group(2).strip()
        ex_m = EXAMPLE_RE.match(rest)
        if ex_m:
            en      = ex_m.group(1).strip().rstrip(",.")
            example = ex_m.group(2).strip()
        else:
            en      = rest
            example = ""
        rows.append({"fr_expression": fr, "en_expression": en, "example_sentence": example})
    return rows

# ── CSV cache ─────────────────────────────────────────────────────────────────
CSV_COLS = ["fr_expression", "en_expression", "example_sentence"]

def load_cache(path: Path) -> pd.DataFrame:
    if path.exists():
        df = pd.read_csv(path, dtype=str).fillna("")
        for c in CSV_COLS:
            if c not in df.columns:
                df[c] = ""
        return df[CSV_COLS]
    return pd.DataFrame(columns=CSV_COLS)

# ── Deduplicate ───────────────────────────────────────────────────────────────
def filter_new(rows: list[dict], cache: pd.DataFrame) -> list[dict]:
    cached = set(cache["fr_expression"].str.strip().str.lower())
    seen: set[str] = set()
    new_rows = []
    for row in rows:
        key = row["fr_expression"].strip().lower()
        if key not in cached and key not in seen:
            new_rows.append(row)
            seen.add(key)
    return new_rows

# ── TTS + Anki model ──────────────────────────────────────────────────────────
FR_VOICES = "Apple_Thomas,Apple_Amelie"

def tts_tag(field: str, speed: float = 0.9) -> str:
    """Wrap a field name in Anki's native TTS tag (Anki 2.1.50+)."""
    return (
        f"[anki:tts lang=fr_FR voices={FR_VOICES} "
        f"speed={speed}]{{{{{field}}}}}[/anki:tts]"
    )

ANKI_MODEL = genanki.Model(
    MODEL_ID,
    MODEL_NAME,
    fields=[
        {"name": "French"},
        {"name": "English"},
        {"name": "Sentence"},
    ],
    templates=[
        {
            "name": "TCF Card",
            "qfmt": (
                "<div class='fr'>{{French}}</div>"
                + tts_tag("French")
            ),
            "afmt": (
                "{{FrontSide}}<hr>"
                "<div class='en'>{{English}}</div>"
                "<div class='ex'>{{Sentence}}</div>"
                + tts_tag("Sentence", speed=0.85)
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

        .light .card  { color: #222; background-color: #ffffff; }
        .light .fr    { color: #2c6fad; }
        .light .en    { color: #222; }
        .light .ex    { color: #666; }

        .nightMode .card { color: #ddd; background-color: #1e1e1e; }
        .nightMode .fr   { color: #6fb3ff; }
        .nightMode .en   { color: #e6e6e6; }
        .nightMode .ex   { color: #aaa; }
    """,
)

# ── Build .apkg ───────────────────────────────────────────────────────────────
def build_apkg(df: pd.DataFrame, path: Path) -> None:
    deck = genanki.Deck(DECK_ID, DECK_NAME)
    for _, row in df.iterrows():
        note = genanki.Note(
            model=ANKI_MODEL,
            fields=[row["fr_expression"], row["en_expression"], row["example_sentence"]],
        )
        deck.add_note(note)
    genanki.Package(deck).write_to_file(str(path))
    print(f"  ✓ Wrote {len(df)} cards → {path}")

# ── Main ──────────────────────────────────────────────────────────────────────
def main() -> None:
    # 1. Parse txt
    print(f"Parsing {TXT_PATH.name} …")
    parsed = parse_txt(TXT_PATH)
    print(f"  {len(parsed)} expressions found")

    # 2. Load cache
    print(f"Loading CSV cache ({CSV_PATH.name}) …")
    cache = load_cache(CSV_PATH)
    print(f"  {len(cache)} cached expressions")

    # 3. Deduplicate
    new_rows = filter_new(parsed, cache)
    print(f"  {len(new_rows)} new  |  {len(parsed) - len(new_rows)} duplicates skipped")

    # 4+5. Append to CSV
    if new_rows:
        new_df  = pd.DataFrame(new_rows, columns=CSV_COLS)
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
