"""Measure a kiln off a photograph that has no dimensions, with a brick as the ruler.

  uv run python scripts/modeling/photo.py grid <image> <out.png> x0 y0 x1 y1 [step] [zoom]
      Crop the image and rule it with a grid labelled in the image's own pixels, for reading
      joints and edges by eye. Keep a crop under about 700 px a side and zoom 2 or more.

  uv run python scripts/modeling/photo.py measure <readings.yaml>
      Work the readings: each ruler's scale and whether its bricks are equal, each count's
      pitch, each span's size, and what an upright pitch can and can't be.

The readings file (docs/modeling/<kiln>-readings.yaml) holds only what was read off the image:

  image: <path, for the record>
  rulers:    # marks along a row of equal things of known size, in pixel order
    - {name: sill, axis: x, unit: 9.125, marks: [1195, 1451, 1723, 2002, 2287]}
  counts:    # so many equal things between two marks
    - {name: jamb courses, axis: y, a: 1802, b: 2970, count: 14}
  spans:     # a length to size with a ruler
    - {name: opening, a: 1245, b: 2290, ruler: sill}
  upright:   # a pitch measured upright, against a ruler measured level
    - {name: course, count: jamb courses, ruler: right jamb, candidates: [2.5625, 2.625, 3.0]}

Why "upright": a face seen from one side has its level lengths shortened by the cosine of the
angle and its upright lengths not. So a level ruler gives an upper bound on an upright size,
and each candidate size implies a viewing angle, or is impossible.
"""

from __future__ import annotations

import itertools
import math
import sys
from pathlib import Path
from typing import Any

import yaml


def grid(args: list[str]) -> int:
    from PIL import Image, ImageDraw, ImageFont

    src, out = args[0], args[1]
    x0, y0, x1, y1 = (int(v) for v in args[2:6])
    step = int(args[6]) if len(args) > 6 else 50
    zoom = float(args[7]) if len(args) > 7 else 2.0
    image = Image.open(src).convert("RGB").crop((x0, y0, x1, y1))
    size = (int(image.width * zoom), int(image.height * zoom))
    image = image.resize(size, Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=13)
    for x in range(x0 - x0 % step + step, x1, step):
        px = (x - x0) * zoom
        draw.line([(px, 0), (px, image.height)], fill=(0, 200, 255), width=1)
        draw.text((px + 2, 2), str(x), fill=(0, 90, 255), font=font)
    for y in range(y0 - y0 % step + step, y1, step):
        py = (y - y0) * zoom
        draw.line([(0, py), (image.width, py)], fill=(0, 200, 255), width=1)
        draw.text((2, py + 1), str(y), fill=(0, 90, 255), font=font)
    image.save(out)
    print(f"wrote {out} {image.size}")
    return 0


def cross_ratios(marks: list[float]) -> list[float]:
    """For each four marks in a row, (AC·BD)/(BC·AD): 4/3 when they are evenly spaced, however
    the row is seen in perspective."""
    out: list[float] = []
    for i in range(len(marks) - 3):
        a, b, c, d = marks[i : i + 4]
        out.append((c - a) * (d - b) / ((c - b) * (d - a)))
    return out


def measure(path: Path) -> int:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    scales: dict[str, float] = {}
    pitches: dict[str, float] = {}
    print("RULERS (px per inch)")
    for r in data.get("rulers", []):
        marks = [float(m) for m in r["marks"]]
        gaps = [b - a for a, b in itertools.pairwise(marks)]
        scale = (marks[-1] - marks[0]) / (len(gaps) * r["unit"])
        scales[r["name"]] = scale
        line = f"  {r['name']:24} {scale:6.2f}  gaps " + " ".join(f"{g:.0f}" for g in gaps)
        if len(gaps) > 1:
            line += f"  (grows {gaps[-1] / gaps[0] - 1:+.0%} along the row)"
        print(line)
        for i, ratio in enumerate(cross_ratios(marks)):
            verdict = "equal" if abs(ratio - 4 / 3) < 0.012 else "NOT equal, or a mark is off"
            print(f"      marks {i + 1}-{i + 4}: cross-ratio {ratio:.3f} against 1.333: {verdict}")
    if data.get("counts"):
        print("COUNTS (px each)")
    for c in data.get("counts", []):
        px = abs(c["b"] - c["a"])
        pitches[c["name"]] = px / c["count"]
        print(f"  {c['name']:24} {px / c['count']:6.1f}  ({c['count']} in {px:.0f} px)")
    if data.get("spans"):
        print("SPANS (inches, by the named ruler; level spans only)")
    for s in data.get("spans", []):
        px = abs(s["b"] - s["a"])
        print(f"  {s['name']:32} {px:6.0f} px  {px / scales[s['ruler']]:6.2f} in  ({s['ruler']})")
    if data.get("upright"):
        print("UPRIGHT (a level ruler bounds an upright size from above)")
    for u in data.get("upright", []):
        px = pitches[u["count"]] if "count" in u else float(u["px"])
        bound = px / scales[u["ruler"]]
        print(f"  {u['name']:24} {px:6.1f} px: at most {bound:.2f} in by '{u['ruler']}'")
        for size in u.get("candidates", []):
            if size > bound:
                print(f"      {size:6.3f} in: impossible")
            else:
                angle = math.degrees(math.acos(size / bound))
                print(f"      {size:6.3f} in: face seen {angle:4.1f} deg off square")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    if len(sys.argv) > 2 and sys.argv[1] == "grid":
        return grid(sys.argv[2:])
    if len(sys.argv) == 3 and sys.argv[1] == "measure":
        return measure(Path(sys.argv[2]))
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
