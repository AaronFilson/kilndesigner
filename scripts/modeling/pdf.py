"""Read PDFs cheaply: cache each page's text once, then Grep the cache; render only crops.

uv.exe run --with pymupdf python scripts/modeling/pdf.py text <pdf>
    Writes scratch/pdf-cache/<stem>/pNNN.txt (the PDF's own text layer) and says how many
    pages have none (scans). Afterwards search with Grep in scratch/pdf-cache/<stem>.
uv.exe run --with pymupdf python scripts/modeling/pdf.py page <pdf> <page> [dpi] [x0,y0,x1,y1]
    Renders one page (1-based) to scratch/pdf-cache/<stem>/pNNN[-crop]-<dpi>dpi.png. The crop is in
    fractions of the page (0,0 top left), e.g. 0,0.5,1,1 for the bottom half: a tight crop at
    200 dpi reads better and costs less than a whole page.
uv.exe run --with pymupdf python scripts/modeling/pdf.py tables <pdf> <first[-last]>
    Writes each ruled table's rows, cells joined by " | ", to pNNN-tables.txt: a data sheet's
    columns stay columns. Check a few cells against a rendered crop before using the numbers.
uv.exe run --with pymupdf --with rapidocr-onnxruntime python scripts/modeling/pdf.py ocr <pdf>
        [first-last]
    OCRs pages that have no text layer into the same pNNN.txt files, eight pages at a time.
"""

from __future__ import annotations

import importlib
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def pymupdf() -> Any:
    """PyMuPDF, which is not in the lock file: run with `--with pymupdf`."""
    return importlib.import_module("pymupdf")


def crop_name(number: int, dpi: int, crop: str | None) -> str:
    """A rendered page's file: the page, the crop if any, and the resolution, so a
    coarse render never overwrites a fine one."""
    part = f"-{crop.replace(',', '_')}" if crop else ""
    return f"p{number:03}{part}-{dpi}dpi.png"


def cache(pdf: Path) -> Path:
    out = ROOT / "scratch" / "pdf-cache" / pdf.stem
    out.mkdir(parents=True, exist_ok=True)
    return out


def text(pdf: Path) -> None:
    fitz, out = pymupdf(), cache(pdf)
    empty = 0
    with fitz.open(pdf) as doc:
        for i, page in enumerate(doc, start=1):
            words = page.get_text()
            target = out / f"p{i:03}.txt"
            if len(words.strip()) < 20:
                empty += 1
                continue  # a scan: left for `ocr`
            target.write_text(words, encoding="utf-8")
        print(f"{pdf.name}: {doc.page_count} pages, {empty} with no text layer -> {out}")


def page(pdf: Path, number: int, dpi: int, crop: str | None) -> None:
    fitz, out = pymupdf(), cache(pdf)
    name = crop_name(number, dpi, crop)
    with fitz.open(pdf) as doc:
        sheet = doc[number - 1]
        clip = None
        if crop:
            x0, y0, x1, y1 = (float(v) for v in crop.split(","))
            r = sheet.rect
            clip = fitz.Rect(
                r.x0 + x0 * r.width, r.y0 + y0 * r.height, r.x0 + x1 * r.width, r.y0 + y1 * r.height
            )
        pix = sheet.get_pixmap(dpi=dpi, clip=clip)
        pix.save(out / name)
        print(f"wrote {out / name} ({pix.width}x{pix.height})")


def ocr_pages(job: tuple[str, list[int]]) -> int:
    pdf, numbers = Path(job[0]), job[1]
    fitz, out = pymupdf(), cache(pdf)
    engine: Any = importlib.import_module("rapidocr_onnxruntime").RapidOCR()
    with fitz.open(pdf) as doc:
        for n in numbers:
            pix = doc[n - 1].get_pixmap(dpi=200)
            result, _ = engine(pix.tobytes("png"))
            lines = [f"{box[0][0]:.0f},{box[0][1]:.0f}\t{words}" for box, words, _ in result or []]
            (out / f"p{n:03}.txt").write_text("\n".join(lines), encoding="utf-8")
    return len(numbers)


def done_already(target: Path) -> bool:
    return target.exists() and target.stat().st_size > 20


def ocr(pdf: Path, span: str | None) -> None:
    fitz, out = pymupdf(), cache(pdf)
    with fitz.open(pdf) as doc:
        first, last = (int(v) for v in span.split("-")) if span else (1, doc.page_count)
        todo = [
            n
            for n in range(first, last + 1)
            if len(doc[n - 1].get_text().strip()) < 20 and not done_already(out / f"p{n:03}.txt")
        ]
    chunks = [todo[i::4] for i in range(4) if todo[i::4]]
    with ProcessPoolExecutor(4) as pool:
        done = sum(pool.map(ocr_pages, [(str(pdf), c) for c in chunks]))
    print(f"OCR'd {done} pages -> {out} (each line: x,y of the text's corner, then the text)")


def tables(pdf: Path, span: str) -> None:
    """Each ruled table on the pages, one row a line, cells joined by ' | ' -> pNNN-tables.txt."""
    fitz, out = pymupdf(), cache(pdf)
    first, _, last = span.partition("-")
    with fitz.open(pdf) as doc:
        for n in range(int(first), int(last or first) + 1):
            lines: list[str] = []
            for k, table in enumerate(doc[n - 1].find_tables().tables, start=1):
                lines.append(f"## table {k}")
                for row in table.extract():
                    cells = [" ".join((c or "").split()) for c in row]
                    if any(cells):
                        lines.append(" | ".join(cells))
            target = out / f"p{n:03}-tables.txt"
            target.write_text("\n".join(lines), encoding="utf-8")
            print(f"p{n}: {len(lines)} lines -> {target}")


def main() -> int:
    command, pdf = sys.argv[1], Path(sys.argv[2])
    rest = sys.argv[3:]
    if command == "text":
        text(pdf)
    elif command == "tables":
        tables(pdf, rest[0])
    elif command == "page":
        page(
            pdf,
            int(rest[0]),
            int(rest[1]) if len(rest) > 1 else 150,
            rest[2] if len(rest) > 2 else None,
        )
    elif command == "ocr":
        ocr(pdf, rest[0] if rest else None)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
