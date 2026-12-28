"""Reusable example PDFs containing fictional data only."""

from pathlib import Path
import sys

import pymupdf as fitz

INK = (.105, .16, .15)
MUTED = (.30, .36, .34)
LINE = (.78, .83, .81)
MINT = (.89, .94, .91)


def sample(title="Bank statement", name="Avery Linden", pages=1):
    with fitz.open() as doc:
        for n in range(pages):
            page = doc.new_page(width=612, height=792)
            page.draw_rect((0, 0, 612, 9), color=None, fill=(.08, .32, .26))
            page.draw_circle((68, 64), 18, color=None, fill=(.08, .32, .26))
            page.insert_text((59, 70), "C", fontsize=18, fontname="hebo", color=(1, 1, 1))
            page.insert_text((96, 69), "CYPRESS CREDIT UNION", fontsize=12, fontname="hebo", color=INK)
            page.insert_text((449, 69), "FICTIONAL SAMPLE", fontsize=8, fontname="hebo", color=MUTED)
            page.draw_line((50, 92), (562, 92), color=LINE)
            page.insert_text((50, 138), title, fontsize=25, fontname="hebo", color=INK)
            page.insert_text((50, 158), "Statement period   January 1 – 31, 2026", fontsize=10, color=MUTED)

            page.draw_rect((50, 183, 562, 310), color=LINE, fill=(.98, .99, .985), width=.7)
            fields = [
                ("Account holder name:", name),
                ("Mailing address:", "842 Fictional Grove Avenue"),
                ("Account number:", "000782519436"),
                ("Email:", "avery.linden@example.invalid"),
            ]
            for index, (label, value) in enumerate(fields):
                y = 209 + 24 * index
                page.insert_text((66, y), label, fontsize=10, color=MUTED)
                # One string lets extractors reconstruct visually associated label/value columns.
                page.insert_text((198, y), value, fontsize=10, color=INK)

            page.insert_text((50, 346), "Account summary", fontsize=15, fontname="hebo", color=INK)
            page.draw_rect((50, 360, 562, 389), color=None, fill=MINT)
            for x, value in [(62, "Description"), (320, "Posting date"), (453, "Amount")]:
                page.insert_text((x, 379), value, fontsize=9, fontname="hebo", color=INK)
            for i, (label, date, value) in enumerate([
                ("Beginning balance", "01/01/2026", "$12,450.00"),
                ("Electronic deposit", "01/08/2026", "$2,350.00"),
                ("Transfer", "01/16/2026", "-$850.75"),
                ("Interest paid", "01/31/2026", "$15.25"),
                ("Ending balance", "01/31/2026", "$13,964.50"),
            ]):
                y = 410 + 26 * i
                for x, content in [(62, label), (320, date), (453, value)]:
                    page.insert_text((x, y), content, fontsize=10, color=INK)
                page.draw_line((50, y + 10), (562, y + 10), width=.55, color=LINE)
            page.draw_line((50, 730), (562, 730), width=.7, color=LINE)
            page.insert_text((50, 752), "Fictional data generated for Hushkoi.", fontsize=8, color=MUTED)
            page.insert_text((507, 752), f"Page {n + 1} of {pages}", fontsize=8, color=MUTED)
        return doc.tobytes(deflate=True)


SAMPLES = (("Cypress statement.pdf", "Bank statement", "Avery Linden", 2),
           ("Interest statement.pdf", "1099-INT", "Morgan Vale", 1),
           ("Joint statement.pdf", "Joint account statement", "Avery Linden", 1))


def main():
    destination = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("samples")
    destination.mkdir(exist_ok=True, parents=True)
    for filename, title, name, count in SAMPLES:
        (destination / filename).write_bytes(sample(title, name, count))
    print(f"Wrote {len(SAMPLES)} fictional PDFs to {destination}")


if __name__ == "__main__":
    main()
