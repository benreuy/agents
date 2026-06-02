#!/usr/bin/env python3
"""Rebuild course_notes.pdf from notes.md.

Usage (from repo root):
    .venv/bin/python course_notes/build_notes_pdf.py

To add a lesson: append a new ## Lesson N section to course_notes/notes.md, then run this script.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from fpdf import FPDF

ROOT = Path(__file__).resolve().parent
NOTES_MD = ROOT / "notes.md"
OUTPUT_PDF = ROOT / "course_notes.pdf"

# Layout
PAGE_W = 210
MARGIN = 18
CONTENT_W = PAGE_W - 2 * MARGIN


class NotesPDF(FPDF):
    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(120, 120, 120)
        self.cell(0, 8, f"Page {self.page_no()}", align="C")


def _ascii_safe(text: str) -> str:
    replacements = {
        "\u2014": "-",  # em dash
        "\u2013": "-",  # en dash
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2192": "->",
        "\u2022": "*",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _strip_md_inline(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"`(.+?)`", r"\1", text)
    return _ascii_safe(text)


def _write_wrapped(pdf: NotesPDF, text: str, *, size: int = 10, bold: bool = False) -> None:
    style = "B" if bold else ""
    pdf.set_font("Helvetica", style, size)
    pdf.set_text_color(30, 30, 30)
    pdf.multi_cell(CONTENT_W, 5.5, text)
    pdf.ln(1)


def _write_code_block(pdf: NotesPDF, lines: list[str]) -> None:
    pdf.set_fill_color(245, 245, 245)
    pdf.set_draw_color(210, 210, 210)
    pdf.set_font("Courier", "", 8)
    pdf.set_text_color(20, 20, 20)
    block = _ascii_safe("\n".join(lines))
    # Approximate height
    line_h = 4.2
    n_lines = max(1, block.count("\n") + 1)
    h = n_lines * line_h + 4
    if pdf.get_y() + h > pdf.h - 20:
        pdf.add_page()
    x, y = pdf.get_x(), pdf.get_y()
    pdf.rect(x, y, CONTENT_W, h, style="DF")
    pdf.set_xy(x + 2, y + 2)
    pdf.multi_cell(CONTENT_W - 4, line_h, block)
    pdf.ln(3)


def _parse_table_rows(lines: list[str]) -> list[list[str]]:
    rows = []
    for line in lines:
        if not line.strip().startswith("|"):
            break
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and all(set(c) <= set("-: ") for c in cells):
            continue  # separator row |---|
        rows.append(cells)
    return rows


def build_pdf(md_path: Path, out_path: Path) -> None:
    if not md_path.exists():
        print(f"Missing {md_path}", file=sys.stderr)
        sys.exit(1)

    text = md_path.read_text(encoding="utf-8")
    pdf = NotesPDF()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    pdf.set_left_margin(MARGIN)
    pdf.set_right_margin(MARGIN)
    pdf.set_x(MARGIN)

    lines = text.splitlines()
    i = 0
    in_code = False
    code_buf: list[str] = []
    table_buf: list[str] = []

    def flush_table() -> None:
        nonlocal table_buf
        if not table_buf:
            return
        rows = _parse_table_rows(table_buf)
        table_buf = []
        if not rows:
            return
        col_count = max(len(r) for r in rows)
        col_w = CONTENT_W / col_count
        pdf.set_font("Helvetica", "", 9)
        for ri, row in enumerate(rows):
            if pdf.get_y() > pdf.h - 25:
                pdf.add_page()
            pdf.set_font("Helvetica", "B" if ri == 0 else "", 9)
            for ci in range(col_count):
                cell = row[ci] if ci < len(row) else ""
                pdf.cell(col_w, 6, _strip_md_inline(cell)[:80], border=1)
            pdf.ln(6)
        pdf.ln(2)

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            if in_code:
                _write_code_block(pdf, code_buf)
                code_buf = []
                in_code = False
            else:
                flush_table()
                in_code = True
            i += 1
            continue

        if in_code:
            code_buf.append(line.rstrip())
            i += 1
            continue

        if stripped.startswith("|"):
            table_buf.append(stripped)
            i += 1
            continue
        flush_table()

        if stripped == "---":
            pdf.ln(2)
            pdf.set_draw_color(200, 200, 200)
            pdf.line(MARGIN, pdf.get_y(), PAGE_W - MARGIN, pdf.get_y())
            pdf.ln(4)
            i += 1
            continue

        if stripped.startswith("# "):
            if pdf.page_no() > 1 or pdf.get_y() > 30:
                pass
            pdf.ln(2)
            _write_wrapped(pdf, _strip_md_inline(stripped[2:]), size=16, bold=True)
            pdf.ln(2)
            i += 1
            continue

        if stripped.startswith("## "):
            if pdf.get_y() > 40:
                pdf.add_page()
            _write_wrapped(pdf, _strip_md_inline(stripped[3:]), size=13, bold=True)
            pdf.ln(1)
            i += 1
            continue

        if stripped.startswith("### "):
            _write_wrapped(pdf, _strip_md_inline(stripped[4:]), size=11, bold=True)
            i += 1
            continue

        if stripped.startswith("- "):
            _write_wrapped(pdf, "  -  " + _strip_md_inline(stripped[2:]), size=10)
            i += 1
            continue

        if stripped.startswith("<!--"):
            while i < len(lines) and "-->" not in lines[i]:
                i += 1
            i += 1
            continue

        if not stripped:
            pdf.ln(2)
            i += 1
            continue

        _write_wrapped(pdf, _strip_md_inline(stripped), size=10)
        i += 1

    flush_table()
    if in_code and code_buf:
        _write_code_block(pdf, code_buf)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out_path))
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    build_pdf(NOTES_MD, OUTPUT_PDF)
