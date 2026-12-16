"""Check a resolved kiln against the figure it was modelled from, by measurement, not by eye.

    uv.exe run --with pymupdf python scripts/modeling/figfit.py grid <anchors.yaml> [figure]
        Writes each figure's crop with a labelled pixel grid (out/<kiln>/figfit/<figure>-grid.png):
        read dimension endpoints off it to write the anchors.
    uv.exe run --with pymupdf python scripts/modeling/figfit.py check <anchors.yaml> [figure]
            [brief] [path=value ...]
        For each figure: (1) the scale each printed dimension implies, and which disagree;
        (2) each printed dimension against the model's value; (3) the model's section laid on
        the scan through the anchors, and for every straight line of the section where the
        drawing really has that line: here, moved by so many inches, or not drawn;
        (4) out/<kiln>/figfit/<figure>-overlay.png. `path=value` changes a value of the kiln
        first (chamber.width="31 in"), to see what the check makes of it.

The anchors file (docs/modeling/<kiln>-anchors.yaml) is the dimension table: for each figure its
page and crop, an origin (one pixel whose place in the view is known), and each printed
dimension with the pixels of its two ends, its axis, its value in inches and the model's name
for it. The figure's scale and tilt come from the printed dimensions alone, never from the
model: x and z each get their own scale (photographed pages are stretched) and their own
direction (pages are tilted and curled).
"""

from __future__ import annotations

import importlib
import math
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import build123d as bd
import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

from kilndesigner.resolved.build import solid, varied
from kilndesigner.resolved.drawing import cut
from kilndesigner.resolved.solid import MM

ROOT = Path(__file__).resolve().parents[2]
IN = 0.0254
REACH = 6.0  # in: how far either side of its place a line is looked for
STEP = 0.1  # in
FOUND = 0.6  # the share of a line that must lie on ink for it to count as drawn
NEAR = 0.75  # in: a line drawn within this of the model's is "here"
LEANS = (-0.05, -0.025, 0.0, 0.025, 0.05)  # slopes tried for each line: up to about 3 degrees
SCALE_OFF = 0.08  # a dimension whose scale is this far from its axis's median is flagged
AGREES = 0.26  # in: a printed dimension and the model's value this close agree


@dataclass(frozen=True)
class Frame:
    """Inches in the view (X across, Z up) to pixels in the crop."""

    origin: tuple[float, float]
    at: tuple[float, float]
    u: tuple[float, float]  # one inch along +X, in pixels
    v: tuple[float, float]  # one inch along +Z, in pixels

    def px(self, x: float, z: float) -> tuple[float, float]:
        dx, dz = x - self.at[0], z - self.at[1]
        return (
            self.origin[0] + dx * self.u[0] + dz * self.v[0],
            self.origin[1] + dx * self.u[1] + dz * self.v[1],
        )


def render(pdf: Path, figure: dict[str, Any]) -> Image.Image:
    fitz: Any = importlib.import_module("pymupdf")  # not in the lock: --with pymupdf
    with fitz.open(pdf) as doc:
        page = doc[figure["page"] - 1]
        x0, y0, x1, y1 = figure["crop"]
        r = page.rect
        clip = fitz.Rect(x0 * r.width, y0 * r.height, x1 * r.width, y1 * r.height)
        pix = page.get_pixmap(dpi=figure.get("dpi", 520), clip=clip, colorspace=fitz.csGRAY)
        return Image.frombytes("L", (pix.width, pix.height), pix.samples)


def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype("arial.ttf", size)
    except OSError:
        return ImageFont.load_default()


def grid(image: Image.Image, target: Path) -> None:
    out = image.convert("RGB")
    draw = ImageDraw.Draw(out)
    face = font(30)
    for x in range(0, out.width, 100):
        draw.line([(x, 0), (x, out.height)], fill=(0, 140, 255), width=3 if x % 500 == 0 else 1)
        if x % 200 == 0:
            draw.text((x + 4, 4), str(x), fill=(0, 60, 200), font=face)
            draw.text((x + 4, out.height - 36), str(x), fill=(0, 60, 200), font=face)
    for y in range(0, out.height, 100):
        draw.line([(0, y), (out.width, y)], fill=(255, 120, 0), width=3 if y % 500 == 0 else 1)
        if y % 200 == 0:
            draw.text((4, y + 4), str(y), fill=(200, 60, 0), font=face)
            draw.text((out.width - 90, y + 4), str(y), fill=(200, 60, 0), font=face)
    out.save(target)
    print(f"wrote {target} ({out.width}x{out.height}; grid every 100 px)")


def frame_of(figure: dict[str, Any]) -> tuple[Frame, list[dict[str, Any]]]:
    """The figure's frame from its printed dimensions, and a row for each dimension."""
    rows: list[dict[str, Any]] = []
    vectors: dict[str, list[tuple[float, float]]] = {"x": [], "z": []}
    for d in figure["dimensions"]:
        (ax, ay), (bx, by) = d["a"], d["b"]
        dx, dy = bx - ax, by - ay
        if (d["axis"] == "x" and dx < 0) or (d["axis"] == "z" and dy > 0):
            dx, dy = -dx, -dy  # +X runs right, +Z runs up the page
        scale = math.hypot(dx, dy) / d["inches"]
        rows.append({**d, "scale": scale, "tilt": math.degrees(math.atan2(dy, dx))})
        if not d.get("not_for_scale"):
            vectors[d["axis"]].append((dx, dy))
    axes: dict[str, tuple[float, float]] = {}
    for axis in ("x", "z"):
        if not vectors[axis]:
            raise ValueError(f"no printed dimension along {axis}: the figure can't be scaled")
        # The scale is the median weighted by length (a long dimension says more than a short
        # one); the direction is the long way round: the sum of the dimensions' own vectors
        used = sorted(
            (r["scale"], r["inches"])
            for r in rows
            if r["axis"] == axis and not r.get("not_for_scale")
        )
        half, run, scale = sum(w for _, w in used) / 2, 0.0, used[-1][0]
        for value, weight in used:
            run += weight
            if run >= half:
                scale = value
                break
        # The direction: a drawn line known to be level (or plumb) if the anchors name one,
        # for a dimension line is often drawn on a slope of its own; else the dimensions' sum
        known = figure.get("level" if axis == "x" else "plumb")
        if known:
            (px0, py0), (px1, py1) = known
            sx, sy = px1 - px0, py1 - py0
            if (axis == "x" and sx < 0) or (axis == "z" and sy > 0):
                sx, sy = -sx, -sy
        else:
            sx = sum(vx for vx, _ in vectors[axis])
            sy = sum(vy for _, vy in vectors[axis])
        length = math.hypot(sx, sy)
        axes[axis] = (sx / length * scale, sy / length * scale)
    u, v = axes["x"], axes["z"]
    medians = {"x": math.hypot(*u), "z": math.hypot(*v)}
    for row in rows:
        row["off"] = row["scale"] / medians[row["axis"]] - 1
    origin = figure["origin"]
    return Frame(tuple(origin["px"]), tuple(origin["at"]), (u[0], u[1]), (v[0], v[1])), rows


def geometry_inches(geometry: Any) -> dict[str, Any]:
    """The geometry's lengths in inches, for the anchors' `model:` expressions."""
    names: dict[str, Any] = {"math": math}
    for name in dir(geometry):
        if name.startswith("_"):
            continue
        try:
            value = getattr(geometry, name)
        except Exception:
            continue
        if isinstance(value, bool):
            continue
        if isinstance(value, float):
            names[name] = value / IN
        elif isinstance(value, int):
            names[name] = value
        elif isinstance(value, tuple):
            if all(isinstance(v, float) for v in value):
                names[name] = [v / IN for v in value]
            elif all(isinstance(v, int) and not isinstance(v, bool) for v in value):
                names[name] = list(value)
    ports = getattr(geometry, "ports", None)
    if ports is not None:
        names["port_z"] = [p.z / IN for p in ports]  # the left wall's, then the right's
    return names


def lines_of(cuts: list[Any]) -> list[dict[str, Any]]:
    """The section's straight level and upright lines, merged where parts share one, and each
    part's curved runs."""
    merged: dict[tuple[str, float], list[tuple[float, float, str]]] = {}
    curves: list[dict[str, Any]] = []
    for part in cuts:
        for loop in part.loops:
            run: list[tuple[float, float]] = []
            n = len(loop)
            for i in range(n):
                (x0, z0), (x1, z1) = loop[i], loop[(i + 1) % n]
                if abs(x1 - x0) < 1e-6 and abs(z1 - z0) > 1e-6:
                    merged.setdefault(("v", round(x0, 3)), []).append(
                        (min(z0, z1), max(z0, z1), part.kind)
                    )
                elif abs(z1 - z0) < 1e-6 and abs(x1 - x0) > 1e-6:
                    merged.setdefault(("h", round(z0, 3)), []).append(
                        (min(x0, x1), max(x0, x1), part.kind)
                    )
                elif abs(x1 - x0) > 1e-6:
                    run += [(x0, z0), (x1, z1)]
            if len(run) >= 8:
                curves.append({"kind": "curve", "part": part.kind, "points": run})
    out: list[dict[str, Any]] = []
    for (way, where), spans in merged.items():
        spans.sort()
        low, high, kinds = spans[0][0], spans[0][1], {spans[0][2]}
        pieces: list[tuple[float, float, set[str]]] = []
        for a, b, kind in spans[1:]:
            if a <= high + 1e-6:
                high, kinds = max(high, b), kinds | {kind}
            else:
                pieces.append((low, high, kinds))
                low, high, kinds = a, b, {kind}
        pieces.append((low, high, kinds))
        for a, b, kinds in pieces:
            if b - a >= 3.0:
                out.append(
                    {"kind": way, "where": where, "from": a, "to": b, "parts": sorted(kinds)}
                )
    return out + curves


def samples(line: dict[str, Any], shift: float, lean: float = 0.0) -> list[tuple[float, float]]:
    """Points along a line moved ``shift`` inches off its place and leaning ``lean`` (a slope)
    about its middle: a curled page bends what was drawn straight."""
    if line["kind"] == "curve":
        return [(x, z + shift) for x, z in line["points"]]
    count = max(2, int((line["to"] - line["from"]) / 0.2))
    middle = (line["from"] + line["to"]) / 2
    along = [line["from"] + (line["to"] - line["from"]) * (i + 0.5) / count for i in range(count)]
    if line["kind"] == "v":
        return [(line["where"] + shift + lean * (t - middle), t) for t in along]
    return [(t, line["where"] + shift + lean * (t - middle)) for t in along]


def coverage(ink: np.ndarray, frame: Frame, points: list[tuple[float, float]]) -> float:
    hit = inside = 0
    for x, z in points:
        px, py = frame.px(x, z)
        col, row = round(px), round(py)
        if 0 <= row < ink.shape[0] and 0 <= col < ink.shape[1]:
            inside += 1
            hit += bool(ink[row, col])
    return hit / inside if inside >= len(points) / 2 else float("nan")


def judge(ink: np.ndarray, frame: Frame, line: dict[str, Any]) -> dict[str, Any]:
    shifts = [round(i * STEP, 2) for i in range(int(-REACH / STEP), int(REACH / STEP) + 1)]
    leans = LEANS if line["kind"] != "curve" else (0.0,)
    scores = [max(coverage(ink, frame, samples(line, s, lean)) for lean in leans) for s in shifts]
    here = scores[shifts.index(0.0)]
    if math.isnan(here):
        return {**line, "verdict": "off the figure", "here": here, "shift": None, "best": here}
    best = max((s for s in scores if not math.isnan(s)), default=0.0)
    # Of the places as good as the best, the nearest to the model's
    shift = min((s for s, c in zip(shifts, scores, strict=True) if c >= best - 0.03), key=abs)
    if best < FOUND:
        verdict = "not drawn"
    elif abs(shift) <= NEAR:
        verdict = "here"
    else:
        verdict = "moved"
    return {**line, "verdict": verdict, "here": here, "shift": shift, "best": best}


def name(line: dict[str, Any]) -> str:
    if line["kind"] == "curve":
        return f"curve of the {line['part']}"
    way = "upright at X" if line["kind"] == "v" else "level at Z"
    axis = "Z" if line["kind"] == "v" else "X"
    return (
        f"{way} {line['where']:7.2f}, {axis} {line['from']:6.1f} to {line['to']:6.1f} "
        f"({', '.join(line['parts'])})"
    )


def plane_of(view: dict[str, Any], g: Any) -> bd.Plane:
    kind = view["kind"]
    if kind == "side":
        return bd.Plane.YZ.offset(view.get("at", 0.0) * IN * MM)
    if kind == "across":
        y = view["at"] * IN if "at" in view else g.depth / 2
        return bd.Plane(origin=(0, y * MM, 0), x_dir=(1, 0, 0), z_dir=(0, -1, 0))
    if kind == "plan":
        z = float(view.get("at", 0.0)) * IN
        z_dir = (0, 0, -1 if view.get("flip_y") else 1)
        return bd.Plane(origin=(0, 0, z * MM), x_dir=(0, 1, 0), z_dir=z_dir)
    raise ValueError(f"no view {kind!r}: across, side or plan")


def load(design: Path, changes: dict[str, str]) -> tuple[Any, Any]:
    kiln = varied(design, changes, "figfit")
    return kiln, solid(kiln)


def overlay(
    image: Image.Image, frame: Frame, rows: list[dict[str, Any]], judged: list[dict[str, Any]]
) -> Image.Image:
    out = Image.blend(image.convert("RGB"), Image.new("RGB", image.size, "white"), 0.45)
    draw = ImageDraw.Draw(out)
    colours = {"here": (0, 150, 60), "moved": (235, 120, 0), "not drawn": (220, 0, 40)}
    for line in judged:
        colour = colours.get(line["verdict"], (120, 120, 120))
        draw.line([frame.px(x, z) for x, z in samples(line, 0.0)], fill=colour, width=5)
        if line["verdict"] == "moved":
            there = [frame.px(x, z) for x, z in samples(line, line["shift"])]
            for i in range(0, len(there) - 1, 3):
                draw.line(there[i : i + 2], fill=(0, 90, 255), width=4)
    face = font(34)
    for row in rows:
        colour = (200, 0, 160) if abs(row["off"]) > SCALE_OFF else (0, 90, 255)
        for x, y in (row["a"], row["b"]):
            draw.ellipse([x - 9, y - 9, x + 9, y + 9], outline=colour, width=4)
        draw.text((row["a"][0] + 12, row["a"][1] + 8), str(row["text"]), fill=colour, font=face)
    key = [
        ("model line, drawn here", colours["here"]),
        ("model line, drawn elsewhere (blue dashes: where)", colours["moved"]),
        ("model line, not drawn", colours["not drawn"]),
        ("printed dimension's ends", (0, 90, 255)),
    ]
    for i, (text, colour) in enumerate(key):
        draw.rectangle([10, 10 + i * 42, 46, 40 + i * 42], fill=colour)
        draw.text((56, 6 + i * 42), text, fill=(0, 0, 0), font=face)
    return out


def check(
    anchors: dict[str, Any],
    label: str,
    figure: dict[str, Any],
    changes: dict[str, str],
    brief: bool,
    built_solid: Any | None = None,
) -> None:
    solid_obj = built_solid if built_solid is not None else load(Path(anchors["kiln"]), changes)[1]
    g = solid_obj.geometry
    image = render(ROOT / anchors["pdf"], figure)
    frame, rows = frame_of(figure)
    names = geometry_inches(g)
    grey = np.asarray(image)
    ink = ndimage.binary_dilation(grey < 150, iterations=2)
    judged = [
        judge(ink, frame, line) for line in lines_of(cut(solid_obj, plane_of(figure["view"], g)))
    ]
    judged = [j for j in judged if j["verdict"] != "off the figure"]
    for row in rows:  # the model's value for each printed dimension that names one
        try:
            row["is"] = (
                eval(row["model"], {"__builtins__": {}}, names) if row.get("model") else None
            )
        except Exception:
            row["is"] = None
    checked = [r for r in rows if r["is"] is not None]
    wrong = [r for r in checked if abs(r["is"] - r["inches"]) >= AGREES]
    differ = f"printed dimensions: {len(checked) - len(wrong)} of {len(checked)} agree" + (
        " (DIFFER: " + ", ".join(str(r["text"]) for r in wrong) + ")" if wrong else ""
    )
    tally = {v: sum(1 for j in judged if j["verdict"] == v) for v in ("here", "moved", "not drawn")}
    moved = [abs(j["shift"]) for j in judged if j["verdict"] == "moved"]
    # One number: how far, on average, a section line lies from where the figure draws it;
    # a line the figure doesn't draw counts as half the reach
    miss = [abs(j["shift"]) if j["verdict"] != "not drawn" else REACH / 2 for j in judged]
    summary = (
        f"{label}: {len(judged)} section lines: {tally['here']} drawn here, {tally['moved']} "
        f"moved (mean {statistics.fmean(moved) if moved else 0:.1f} in), {tally['not drawn']} "
        f"not drawn; mean miss {statistics.fmean(miss):.2f} in; {differ}"
    )
    if brief:
        print(
            ("  " + ", ".join(f"{k}={v}" for k, v in changes.items()) + ": " if changes else "")
            + summary
        )
        return
    print(f"\n== {label}: {figure.get('title', '')}")
    sx, sz = math.hypot(*frame.u), math.hypot(*frame.v)
    tilt_x = math.degrees(math.atan2(frame.u[1], frame.u[0]))
    tilt_z = math.degrees(math.atan2(-frame.v[0], -frame.v[1]))
    print(
        f"scale: {sx:.2f} px/in across, {sz:.2f} px/in up (ratio {sz / sx:.2f}); "
        f"tilt {tilt_x:+.1f} deg across, {tilt_z:+.1f} deg up"
    )
    print("printed dimensions:  text  axis  px/in  against axis   model  verdict")
    for row in rows:
        model = row["is"]
        said = "" if model is None else f"{model:6.2f}"
        agree = (
            ""
            if model is None
            else ("agrees" if abs(model - row["inches"]) < AGREES else "DIFFERS")
        )
        flag = "  SCALE OFF" if abs(row["off"]) > SCALE_OFF else ""
        print(
            f"  {row['text']!s:>18} {row['axis']}  {row['scale']:6.2f}  {row['off']:+6.0%}"
            f"   {said:>6}  {agree}{flag}"
        )
    print(summary)
    for j in sorted(judged, key=lambda j: (j["verdict"], -(abs(j["shift"] or 0)))):
        if j["verdict"] == "here":
            continue
        shift = f"{j['shift']:+5.1f} in" if j["verdict"] == "moved" else "        "
        print(
            f"  {j['verdict']:9} {shift}  ink {j['here']:.0%} here, {j['best']:.0%} best  {name(j)}"
        )
    out_val = anchors.get("out", f"out/{Path(anchors['kiln']).stem}/figfit")
    out_raw = Path(out_val)
    out = out_raw if out_raw.is_absolute() else (ROOT / out_raw)
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{label}-overlay.png"
    overlay(image, frame, rows, judged).save(target)
    print(f"overlay: {target}")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    command, source = sys.argv[1], Path(sys.argv[2])
    rest = sys.argv[3:]
    changes = dict(a.split("=", 1) for a in rest if "=" in a and not a.startswith("kiln="))
    brief = "brief" in rest
    wanted = [a for a in rest if "=" not in a and a != "brief"]
    anchors: dict[str, Any] = yaml.safe_load(source.read_text(encoding="utf-8"))
    anchors["kiln"] = str(ROOT / anchors["kiln"])
    for a in rest:
        if a.startswith("kiln="):  # another file of the same kiln: an earlier model
            anchors["kiln"] = a.split("=", 1)[1]
    for label, figure in anchors["figures"].items():
        if wanted and label not in wanted:
            continue
        if command == "grid":
            out = ROOT / "out" / Path(anchors["kiln"]).stem / "figfit"
            out.mkdir(parents=True, exist_ok=True)
            grid(render(ROOT / anchors["pdf"], figure), out / f"{label}-grid.png")
        elif command == "check":
            check(anchors, label, figure, changes, brief)
        else:
            print(__doc__)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
