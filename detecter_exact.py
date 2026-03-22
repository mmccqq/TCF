


"""
TCF Question Duplicate Checker
- Parses entries (paragraph + date line) from a .txt file
- Detects duplicates at earlier dates (file is sorted descending)
- Outputs an Excel file with duplicate info in extra columns
"""

import re
import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import PatternFill, Font, Alignment

INPUT_FILE  = "./TCF/questions.txt"
OUTPUT_FILE = "./TCF/duplicates_report.xlsx"

# ── 1. Parse ──────────────────────────────────────────────────────────────────
DATE_PATTERN = re.compile(
    r"Year:\s*(\d{4})\s*\|\s*Month:\s*(\w+)\s*\|\s*Set:\s*(\d+)\s*\|\s*Subject:\s*(\d+)"
)

def parse_entries(filepath: str) -> list[dict]:
    """Return a list of {paragraph, year, month, set_, subject, raw_date}."""
    entries = []
    with open(filepath, encoding="utf-8") as f:
        lines = [l.rstrip() for l in f if l.strip()]   # drop blank lines

    i = 0
    while i < len(lines):
        para = lines[i]
        i += 1
        # Next non-blank line should be the date line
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
        # If no date line follows, store paragraph alone (shouldn't happen)
        entries.append({
            "paragraph": para,
            "year": None, "month": None,
            "set_": None, "subject": None,
            "raw_date": "",
        })
    return entries

# ── 2. Normalise text for comparison ─────────────────────────────────────────
def normalise(text: str) -> str:
    """Lowercase + collapse whitespace for fuzzy-ish exact matching."""
    return re.sub(r"\s+", " ", text.strip().lower())

# ── 3. Find duplicates (earlier = lower in list because file is DESC) ─────────
def find_duplicates(entries: list[dict]) -> list[dict]:
    """
    For each entry, search entries AFTER it in the list (= earlier dates)
    and collect (year, month) of matching paragraphs.
    """
    norms = [normalise(e["paragraph"]) for e in entries]

    for idx, entry in enumerate(entries):
        dupes = []
        for j in range(idx + 1, len(entries)):          # earlier dates
            if norms[j] == norms[idx]:
                dupes.append(f"{entries[j]['year']} {entries[j]['month']}")
        entry["duplicates"] = dupes                      # e.g. ["2024 Feb", "2023 Nov"]
    return entries

# ── 4. Build flat rows for Excel ──────────────────────────────────────────────
def build_rows(entries: list[dict]) -> tuple[list, int]:
    """
    Each entry occupies TWO rows in Excel:
      row 1 → paragraph text + duplicate columns
      row 2 → raw date line  (no duplicate columns)
    Returns (rows, max_dupe_cols).
    """
    max_dupes = max((len(e["duplicates"]) for e in entries if e.get("duplicates")), default=0)
    rows = []
    for e in entries:
        dupes = e.get("duplicates", [])
        para_row  = [e["paragraph"]]  + dupes + [""] * (max_dupes - len(dupes))
        date_row  = [e["raw_date"]]   + [""]  * max_dupes
        rows.append(("para", para_row))
        rows.append(("date", date_row))
    return rows, max_dupes

# ── 5. Write Excel with light formatting ─────────────────────────────────────
MONTH_ORDER = {m: i for i, m in enumerate(
    ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]
)}

def write_excel(rows: list, max_dupes: int, filepath: str):
    # Build header
    headers = ["Original Text"] + [f"Duplicate {i+1}" for i in range(max_dupes)]
    data = [r for _, r in rows]

    df = pd.DataFrame(data, columns=headers)
    df.to_excel(filepath, index=False)

    # ── Cosmetic pass with openpyxl ──
    wb = load_workbook(filepath)
    ws = wb.active

    HEADER_FILL  = PatternFill("solid", fgColor="2F5496")
    PARA_FILL    = PatternFill("solid", fgColor="DCE6F1")
    DATE_FILL    = PatternFill("solid", fgColor="F2F2F2")
    DUPE_FILL    = PatternFill("solid", fgColor="FFF2CC")
    HEADER_FONT  = Font(bold=True, color="FFFFFF")

    for col_cells in ws.iter_cols(min_row=1, max_row=1):
        for cell in col_cells:
            cell.fill   = HEADER_FILL
            cell.font   = HEADER_FONT
            cell.alignment = Alignment(horizontal="center")

    for i, (row_type, _) in enumerate(rows, start=2):   # +2 because row 1 = header
        fill = PARA_FILL if row_type == "para" else DATE_FILL
        for cell in ws[i]:
            cell.fill      = fill
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        # Highlight duplicate cells
        if row_type == "para":
            for col_idx in range(2, max_dupes + 2):      # cols B onward
                cell = ws.cell(row=i, column=col_idx)
                if cell.value:
                    cell.fill = DUPE_FILL
                    cell.font = Font(bold=True, color="7B3F00")

    # Column widths
    ws.column_dimensions["A"].width = 80
    for col_idx in range(2, max_dupes + 2):
        ws.column_dimensions[
            ws.cell(row=1, column=col_idx).column_letter
        ].width = 14

    wb.save(filepath)
    print(f"✅  Saved → {filepath}")

# ── 6. Main ───────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    entries = parse_entries(INPUT_FILE)
    entries = find_duplicates(entries)
    rows, max_dupes = build_rows(entries)
    write_excel(rows, max_dupes, OUTPUT_FILE)

    # Quick summary
    total   = len(entries)
    flagged = sum(1 for e in entries if e.get("duplicates"))
    print(f"📄  {total} entries parsed | 🔁  {flagged} with earlier duplicates")