"""Put crops of images side by side in one PNG: the source figure beside the sheet's view.

    uv.exe run python scripts/modeling/beside.py <out.png> <image>[@x0,y0,x1,y1] <image>[@crop] ...

Each crop is in fractions of its image (0,0 top left). Every panel is scaled to one height
(1100 px), so one Read shows the source and the model together: the ledger walk in one look.
A PDF page is rendered first with pdf.py; this takes PNGs.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

HEIGHT = 1100
GAP = 24


def panel(spec: str) -> Image.Image:
    name, _, crop = spec.partition("@")
    image = Image.open(name).convert("RGB")
    if crop:
        x0, y0, x1, y1 = (float(v) for v in crop.split(","))
        w, h = image.size
        image = image.crop((int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)))
    w, h = image.size
    return image.resize((max(1, round(w * HEIGHT / h)), HEIGHT), Image.Resampling.LANCZOS)


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    out = Path(sys.argv[1])
    panels = [panel(spec) for spec in sys.argv[2:]]
    width = sum(p.width for p in panels) + GAP * (len(panels) - 1)
    sheet = Image.new("RGB", (width, HEIGHT), "white")
    x = 0
    for p in panels:
        sheet.paste(p, (x, 0))
        x += p.width + GAP
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    print(f"wrote {out} ({width}x{HEIGHT})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
