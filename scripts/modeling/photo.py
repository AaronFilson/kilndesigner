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

  uv run python scripts/modeling/photo.py check <readings.yaml> <design.yaml>
      Set the model against the photograph: each reading the file's `model:` list names, sized
      by its ruler, beside what the design's values make of it. Run it whenever the model's
      sizes change. A span the model was not built from is the one that tells: a model built
      outward from one reading (an opening, then a rule's clearance, then a table's wall) must
      still land on the photograph's own corner.

  model:     # what the design makes of a reading, in inches: arithmetic on section.key values
    - {reading: opening to the corner, is: "(chamber.width - opening.width) / 2 + chamber.wall"}

Why "upright": a face seen from one side has its level lengths shortened by the cosine of the
angle and its upright lengths not. So a level ruler gives an upper bound on an upright size,
and each candidate size implies a viewing angle, or is impossible.
"""

from __future__ import annotations

import ast
import itertools
import math
import operator
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

# A level span agrees with the model within an inch or 5 %, whichever is more: the Olsen 50's
# sill, four equal bricks, grows 11 % along its row with the camera off centre
SPAN_TOLERANCE = (1.0, 0.05)  # in, share
# An upright size may stand this far over what a level ruler allows: a ruler's own marks are
# read to a few pixels in a few hundred
UPRIGHT_TOLERANCE = 0.03
INCH = 0.0254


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


def scale_of(ruler: dict[str, Any]) -> float:
    """A ruler's pixels to the inch, over its whole row."""
    marks = [float(m) for m in ruler["marks"]]
    return (marks[-1] - marks[0]) / ((len(marks) - 1) * ruler["unit"])


def _parse_scalar_or_length(value: Any) -> float | None:
    from kilndesigner.units import parse_quantity, si

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        try:
            return si(parse_quantity(value, "[length]"), "m") / INCH
        except ValueError:
            return None
    return None


def design_values(path: Path) -> dict[str, Any]:
    """A design file's values by section.key (and lists): lengths in inches, numbers as-is.
    Values that are neither (a material's name, a temperature) are left out."""
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    out: dict[str, Any] = {}
    for section, part in data.items():
        if not isinstance(part, dict):
            continue
        for key, entry in part.items():
            if isinstance(entry, dict):
                parsed = _parse_scalar_or_length(entry.get("value"))
                if parsed is not None:
                    out[f"{section}.{key}"] = parsed
            elif isinstance(entry, list):
                seq: list[float] = []
                for item in entry:
                    if not isinstance(item, dict):
                        break
                    parsed = _parse_scalar_or_length(item.get("value"))
                    if parsed is None:
                        break
                    seq.append(parsed)
                else:
                    if seq:
                        out[f"{section}.{key}"] = seq
    return out


_OPERATORS: tuple[tuple[type[ast.operator], Callable[[float, float], float]], ...] = (
    (ast.Add, operator.add),
    (ast.Sub, operator.sub),
    (ast.Mult, operator.mul),
    (ast.Div, operator.truediv),
)


def worked(expression: str, values: dict[str, Any]) -> float:
    """Arithmetic on a design's values: numbers, section.key names, indexing, + - * /."""

    def of(node: ast.expr) -> float:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            name = f"{node.value.id}.{node.attr}"
            if name not in values:
                raise ValueError(f"{name} is not a length or a number in the design")
            val = values[name]
            if not isinstance(val, (int, float)):
                raise ValueError(f"{name} is a list; index it with [i]")
            return float(val)
        if (
            isinstance(node, ast.Subscript)
            and isinstance(node.value, ast.Attribute)
            and isinstance(node.value.value, ast.Name)
            and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, int)
            and not isinstance(node.slice.value, bool)
        ):
            name = f"{node.value.value.id}.{node.value.attr}"
            seq = values.get(name)
            if not isinstance(seq, list):
                raise ValueError(f"{name} is not a list of lengths or numbers")
            return float(seq[node.slice.value])
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -of(node.operand)
        if isinstance(node, ast.BinOp):
            for kind, apply in _OPERATORS:
                if isinstance(node.op, kind):
                    return apply(of(node.left), of(node.right))
        raise ValueError(f"{expression!r}: only numbers, section.key names and + - * / are read")

    return of(ast.parse(expression, mode="eval").body)


def check(readings: Path, design: Path) -> int:
    """Each reading the file sets against the model, and how many differ."""
    data: dict[str, Any] = yaml.safe_load(readings.read_text(encoding="utf-8"))
    values = design_values(design)
    scales = {r["name"]: scale_of(r) for r in data.get("rulers", [])}
    pitches = {c["name"]: abs(c["b"] - c["a"]) / c["count"] for c in data.get("counts", [])}
    spans = {s["name"]: s for s in data.get("spans", [])}
    uprights = {u["name"]: u for u in data.get("upright", [])}
    differ = 0
    print(f"{design.name} AGAINST THE PHOTOGRAPH (inches)")
    for entry in data.get("model", []):
        name = entry["reading"]
        model = worked(entry["is"], values)
        if name in spans:
            span = spans[name]
            seen = abs(span["b"] - span["a"]) / scales[span["ruler"]]
            off = model - seen
            ok = abs(off) <= max(SPAN_TOLERANCE[0], SPAN_TOLERANCE[1] * seen)
            verdict = "agrees" if ok else "DIFFERS"
            print(f"  {name:36} photo {seen:6.2f}  model {model:6.2f}  {off:+6.2f}  {verdict}")
        elif name in uprights:
            upright = uprights[name]
            px = pitches[upright["count"]] if "count" in upright else float(upright["px"])
            most = px / scales[upright["ruler"]]
            ok = model <= most * (1 + UPRIGHT_TOLERANCE)
            verdict = "fits" if ok else f"TOO TALL by {model - most:.2f}: the ruler rules it out"
            print(f"  {name:36} photo at most {most:6.2f}  model {model:6.2f}  {verdict}")
        else:
            raise ValueError(f"model: no span or upright reading is named {name!r}")
        differ += not ok
    print(f"{differ} of {len(data.get('model', []))} differ")
    return 0


def measure(path: Path) -> int:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    scales: dict[str, float] = {}
    pitches: dict[str, float] = {}
    print("RULERS (px per inch)")
    for r in data.get("rulers", []):
        marks = [float(m) for m in r["marks"]]
        gaps = [b - a for a, b in itertools.pairwise(marks)]
        scale = scale_of(r)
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
    if len(sys.argv) == 4 and sys.argv[1] == "check":
        return check(Path(sys.argv[2]), Path(sys.argv[3]))
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
