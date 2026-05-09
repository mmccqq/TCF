



"""
TCF Question Duplicate Checker
- Parses entries (paragraph + date line) from a .txt file
- Cleans paragraphs: strips trailing whitespace, ensures ending period
- Detects near-duplicates at earlier dates using TF-IDF cosine similarity
- Outputs an Excel file with:
    Col A: Original Text
    Col B: Own Date (year & month of this paragraph)
    Col C: Gap to First Duplicate (months)
    Col D+: Duplicate 1, Duplicate 2, ...

pip install pandas openpyxl scikit-learn
"""
import base64
import re
import numpy as np
import pandas as pd
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from openpyxl import load_workbook
from openpyxl.styles import PatternFill, Font, Alignment

INPUT_FILE  = "./questions.txt"
OUTPUT_FILE = "./duplicates_report_similar.xlsx"
SIMILARITY_THRESHOLD = 0.90   # 0.0 – 1.0
SHEET_NAME_BASE64 = input("Enter BASE64 sheet name in lark: ")

DATE_PATTERN = re.compile(
    r"Year:\s*(\d{4})\s*\|\s*Month:\s*(\w+)\s*\|\s*Set:\s*(\d+)\s*\|\s*Subject:\s*(\d+)"
)

MONTH_STR_TO_NUM = {m: i for i, m in enumerate(
    ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"], 1
)}


# ── 1. Clean ──────────────────────────────────────────────────────────────────
def clean_paragraph(text: str) -> str:
    """Strip trailing whitespace; ensure the paragraph ends with a period."""
    text = text.rstrip()
    if text and not text[-1] in ".!?":
        text += "."
    return text


# ── 2. Parse ──────────────────────────────────────────────────────────────────
def parse_entries(filepath: str) -> list[dict]:
    """Return a list of {paragraph, year, month, set_, subject, raw_date}."""
    entries = []
    with open(filepath, encoding="utf-8") as f:
        lines = [l.rstrip() for l in f if l.strip()]

    i = 0
    while i < len(lines):
        para = clean_paragraph(lines[i])
        i += 1
        if i < len(lines):
            date_line = lines[i]
            m = DATE_PATTERN.search(date_line)
            if m:
                entries.append({
                    "paragraph": para,
                    "year":      int(m.group(1)),
                    "month":     m.group(2),
                    "set_":      int(m.group(3)),
                    "subject":   int(m.group(4)),
                    "raw_date":  date_line,
                })
                i += 1
                continue
        # No date line found — store paragraph alone
        entries.append({
            "paragraph": para,
            "year": None, "month": None,
            "set_": None, "subject": None,
            "raw_date": "",
        })
    return entries


def parse_entries_Writing3(filepath: str) -> list[dict]:
    """
    Each entry in the file has this fixed structure:
        Line 1: Document 1:
        Line 2: <doc1 text>
        Line 3: Document 2:
        Line 4: <doc2 text>
        Line 5: Year: YYYY  |  Month: Mon  |  Set: N  |  Subject: N
        (blank line between entries)

    The 4 content lines are merged into one string for comparison.
    """
    entries = []

    with open(filepath, encoding="utf-8") as f:
        # keep non-empty lines only, strip trailing whitespace
        lines = [l.rstrip() for l in f if l.strip()]

    i = 0
    while i < len(lines):
        # ── collect up to 4 content lines ──────────────────────────────────
        content_lines = []
        while i < len(lines) and not DATE_PATTERN.search(lines[i]):
            content_lines.append(lines[i].strip())  # strip each line individually
            i += 1
            if len(content_lines) == 4:
                break

        # ── merge into one paragraph ────────────────────────────────────────
        # Remove "Document 1:" / "Document 2:" labels, join with a space
        cleaned = []
        for line in content_lines:
            line = re.sub(r"^Document\s*[12]\s*:\s*", "", line).strip()
            if line:
                cleaned.append(line)
        para = clean_paragraph(" ".join(cleaned))

        # ── expect the next line to be the date ─────────────────────────────
        if i < len(lines):
            date_line = lines[i]
            m = DATE_PATTERN.search(date_line)
            if m:
                entries.append({
                    "paragraph": para,
                    "year":      int(m.group(1)),
                    "month":     m.group(2),
                    "set_":      int(m.group(3)),
                    "subject":   int(m.group(4)),
                    "raw_date":  date_line.strip(),
                })
                i += 1
                continue

        # ── no date line found — store paragraph alone ───────────────────────
        entries.append({
            "paragraph": para,
            "year": None, "month": None,
            "set_": None, "subject": None,
            "raw_date": "",
        })

    return entries


# ── 3. Normalise text for vectorisation ───────────────────────────────────────
def normalise(text: str) -> str:
    """Lowercase, remove punctuation, collapse whitespace."""
    text = text.strip().lower()
    text = re.sub(r"[^\w\s]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text


# ── 4. Find near-duplicates (TF-IDF cosine similarity) ───────────────────────
def find_duplicates(entries: list[dict]) -> list[dict]:
    """
    For each entry, find all EARLIER entries (further down the descending-
    sorted list) whose paragraph similarity >= SIMILARITY_THRESHOLD.
    Results stored as "YYYY Mon (xx%)" strings in entry["duplicates"].
    """
    paragraphs = [normalise(e["paragraph"]) for e in entries]

    vectoriser = TfidfVectorizer(
        analyzer="char_wb",   # character n-grams — robust for French
        ngram_range=(2, 4),
        min_df=1,
        sublinear_tf=True,
    )
    tfidf_matrix = vectoriser.fit_transform(paragraphs)
    sim_matrix   = cosine_similarity(tfidf_matrix)   # shape: (n, n)

    for idx, entry in enumerate(entries):
        dupes = []
        for j in range(idx + 1, len(entries)):        # j > idx → earlier date
            score = sim_matrix[idx, j]
            if score >= SIMILARITY_THRESHOLD:
                y = entries[j]["year"]
                mo = entries[j]["month"]
                #dupes.append(f"{y} {mo} ({score:.0%})")
                dupes.append(f"{y} {mo} ({score:.0%}) {int(j) + 2}") # + 2 to match the lines in the final excel output
        entry["duplicates"] = dupes

    return entries


# ── 5. Date arithmetic ────────────────────────────────────────────────────────
def months_between(y1: int, m1: str, y2: int, m2: str) -> int:
    """(y1,m1) minus (y2,m2) in whole months. Positive = y1 is more recent."""
    return (y1 - y2) * 12 + (MONTH_STR_TO_NUM[m1] - MONTH_STR_TO_NUM[m2])


# ── 6. Build flat rows for Excel ──────────────────────────────────────────────
def build_rows(entries: list[dict]) -> tuple[list, int]:
    """
    Each entry → TWO Excel rows:
      row 1 (para): Original Text | Own Date | Gap to First Duplicate | Dupe 1 | Dupe 2 …
      row 2 (date): raw date line | (empty)  | (empty)                | …
    """
    
    
    URL = 'https://nnzjnhozjn.sg.larksuite.com/wiki/P8wwwlI7HiBKd8kQW2pl9bNcgDb?sheet={}&range={}'
    max_dupes = max((len(e["duplicates"]) for e in entries if e.get("duplicates")), default=0)
    rows = []
    dupes_row = set()
    for e in entries:
        dupes    = e.get("duplicates", [])
        own_date = f"{e['year']} {e['month']}" if e.get("year") else ""

        # Gap to first duplicate
        gap = ""
        if dupes and e.get("year") and e.get("month"):
            parts = dupes[0].split()              # ["2025", "Feb", "(94%)"]
            if len(parts) >= 2:
                try:
                    diff = months_between(e["year"], e["month"],
                                          int(parts[0]), parts[1])
                    gap  = f"{diff} month{'s' if diff != 1 else ''}"
                except (ValueError, KeyError):
                    gap = ""
            
            # hyperlink
            for i in range(len(dupes)):
                parts = dupes[i].split()   
                dupes_row.add(int(parts[3]))
                cell = base64.b64encode(f"A{parts[3]}".encode("utf-8")).decode("utf-8").rstrip("=")
                dupes[i] = f"=HYPERLINK(\"{URL.format(SHEET_NAME_BASE64, cell)}\", \"{dupes[i]}\")"
        para_row = [e["paragraph"], own_date, gap] + dupes + [""] * (max_dupes - len(dupes))
        #date_row = [e["raw_date"],  "",       ""]  + [""]  * max_dupes

        rows.append(["para", para_row])
        #rows.append(("date", date_row))
    
    # mark duplicate rows
    for i in dupes_row:
        rows[i - 2][0] = 'dup'
        
    return rows, max_dupes


# ── 7. Write Excel ────────────────────────────────────────────────────────────
def write_excel(rows: list, max_dupes: int, filepath: str):
    headers = (
        ["Original Text", "Own Date", "Gap to First Duplicate"]
        + [f"Duplicate {i+1}" for i in range(max_dupes)]
    )
    data = [r for _, r in rows]
    df   = pd.DataFrame(data, columns=headers)
    df.to_excel(filepath, index=False)

    # ── Formatting ──
    wb = load_workbook(filepath)
    ws = wb.active

    HEADER_FILL = PatternFill("solid", fgColor="2F5496")
    PARA_FILL   = PatternFill("solid", fgColor="DCE6F1")
    DATE_FILL   = PatternFill("solid", fgColor="F2F2F2")
    DUPE_FILL   = PatternFill("solid", fgColor="FFF2CC") # yellow for duplicate details column
    GAP_FILL    = PatternFill("solid", fgColor="E2EFDA")   # light green for gap column
    DUPE_ROW = PatternFill("solid", fgColor="FCE4D6")  # light red for duplicate rows
    HEADER_FONT = Font(bold=True, color="FFFFFF")

    # Header row
    for cell in ws[1]:
        cell.fill      = HEADER_FILL
        cell.font      = HEADER_FONT
        cell.alignment = Alignment(horizontal="center")

    # Data rows
    for i, (row_type, _) in enumerate(rows, start=2):
        fill = DUPE_ROW if row_type == "dup" else DATE_FILL
        for cell in ws[i]:
            cell.fill      = fill
            cell.alignment = Alignment(wrap_text=True, vertical="top")

        if row_type == "para":
            # Own Date (col B) — subtle bold
            ws.cell(row=i, column=2).font = Font(bold=True)

            # Gap (col C) — green highlight if non-empty
            gap_cell = ws.cell(row=i, column=3)
            if gap_cell.value:
                gap_cell.fill = GAP_FILL
                gap_cell.font = Font(bold=True, color="375623")

            # Duplicate cols (col D onward) — amber highlight
            for col_idx in range(4, max_dupes + 4):
                cell = ws.cell(row=i, column=col_idx)
                if cell.value:
                    cell.fill = DUPE_FILL
                    cell.font = Font(bold=True, color="7B3F00")

    # Column widths
    ws.column_dimensions["A"].width = 80
    ws.column_dimensions["B"].width = 12   # Own Date
    ws.column_dimensions["C"].width = 22   # Gap
    for col_idx in range(4, max_dupes + 4):
        ws.column_dimensions[
            ws.cell(row=1, column=col_idx).column_letter
        ].width = 18

    wb.save(filepath)
    print(f"✅  Saved → {filepath}")


# ── 8. Main ───────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    # entries = parse_entries(INPUT_FILE)
    entries = parse_entries_Writing3(INPUT_FILE)

    entries = find_duplicates(entries)
    rows, max_dupes = build_rows(entries)
    write_excel(rows, max_dupes, OUTPUT_FILE)

    total   = len(entries)
    flagged = sum(1 for e in entries if e.get("duplicates"))
    print(f"📄  {total} entries parsed | 🔁  {flagged} with earlier duplicates")