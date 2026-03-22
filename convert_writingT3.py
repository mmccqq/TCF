import re
import openpyxl
from openpyxl.styles import Alignment, PatternFill, Font
from openpyxl.utils import get_column_letter

# ── paste your raw markdown text here, or read from file ──────────────────────
with open("tcf_results.md", "r", encoding="utf-8") as f:
    raw = f.read()

# ── parse each Set block ───────────────────────────────────────────────────────
set_pattern = re.compile(
    r"### Set (\d+):.*?\nURL:\s*(https://tcfprep\.com/writing/(\d+)_(\d+)_(\d+)_\d+)"
    r".*?```\n(.*?)```",
    re.DOTALL
)

def extract_docs(block):
    """Split a code block into Document 1 and Document 2 texts."""
    # split on Document 2 marker
    parts = re.split(r"Document\s*2\s*:", block, maxsplit=1)
    if len(parts) == 2:
        doc1_raw = re.sub(r"^Document\s*1\s*:", "", parts[0], flags=re.IGNORECASE).strip()
        doc2_raw = parts[1].strip()
    else:
        doc1_raw = block.strip()
        doc2_raw = ""

    # clean up extra whitespace / newlines inside each doc
    def clean(t):
        t = re.sub(r"\s*\n\s*", " ", t)   # collapse wrapped lines
        t = re.sub(r" {2,}", " ", t)       # collapse multiple spaces
        t = t.strip().rstrip("⏱").strip()
        return t

    return clean(doc1_raw), clean(doc2_raw)

MONTH_MAP = {
    "1":"Jan","2":"Feb","3":"Mar","4":"Apr","5":"May","6":"Jun",
    "7":"Jul","8":"Aug","9":"Sep","10":"Oct","11":"Nov","12":"Dec"
}

records = []
for m in set_pattern.finditer(raw):
    set_num   = m.group(1)
    url       = m.group(2)
    year      = m.group(3)
    month_num = m.group(4)
    subject   = m.group(5)
    block     = m.group(6)
    month     = MONTH_MAP.get(month_num, month_num)
    doc1, doc2 = extract_docs(block)
    records.append({
        "year": year, "month": month, "set": set_num,
        "subject": subject, "url": url,
        "doc1": doc1, "doc2": doc2
    })

# ── build Excel ────────────────────────────────────────────────────────────────
wb = openpyxl.Workbook()
ws = wb.active
ws.title = "TCF Writing Task 3"

# column widths
ws.column_dimensions["A"].width = 30
ws.column_dimensions["B"].width = 100

# styles
meta_fill  = PatternFill("solid", fgColor="D9EAD3")   # light green for meta row
doc_fill   = PatternFill("solid", fgColor="FFFFFF")
meta_font  = Font(bold=True, size=10)
doc_font   = Font(size=10)
wrap_align = Alignment(wrap_text=True, vertical="top")

def add_row(ws, label, value, fill, font, row_height=None):
    r = ws.max_row + 1
    ws.cell(r, 1, label).fill = fill
    ws.cell(r, 1).font = font
    ws.cell(r, 1).alignment = wrap_align
    c = ws.cell(r, 2, value)
    c.fill = fill
    c.font = font
    c.alignment = wrap_align
    if row_height:
        ws.row_dimensions[r].height = row_height
    return r

for rec in records:
    # ── content row ──
    combined = f"Document 1:\r\n{rec['doc1']}\r\nDocument 2:\r\n{rec['doc2']}"
    add_row(ws, "Content", combined, doc_fill, doc_font, row_height=80)

    # ── metadata row ──
    meta = (f"Year: {rec['year']}  |  Month: {rec['month']}  |  "
            f"Set: {rec['set']}  |  Subject: {rec['subject']}")
    add_row(ws, "Metadata", meta, meta_fill, meta_font, row_height=30)

wb.save("tcf_writing_task3.xlsx")
print(f"✅ Done — {len(records)} sets written to tcf_writing_task3.xlsx")