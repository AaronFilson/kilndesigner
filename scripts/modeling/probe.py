"""A first look at a resolved kiln before its sheet is drawn: its sizes, its parts, what
overlaps and what floats.

    uv.exe run python scripts/modeling/probe.py examples/resolved/olsen-50-patent.yaml
    uv.exe run python scripts/modeling/probe.py <design.yaml> solid
    uv.exe run python scripts/modeling/probe.py <design.yaml> solid door.thickness="9 in"

Without ``solid`` it prints every length the kiln's geometry works out, in inches (and the
areas and volumes it names, in sq in and cu ft): the envelope's sums, to set beside what the
source prints before anything is built. With ``solid`` it builds the solid and adds each kind
of part with its count, its volume and its weight, every pair of parts that share space, the
pieces the steel falls into (a member that touches no other is a mistake in the layout; a
hinged door's steel is rightly a piece of its own), and the solid's extent, which is where a
leg or a latch standing outside the frame shows. ``path=value`` changes a value for this look
only.

This is the no-overlap test used as a design tool (docs/modeling/process.md): run it from the
first partial solid, not after the tests are written.
"""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path
from typing import Any

from kilndesigner import library
from kilndesigner.resolved.build import geometry, solid, varied
from kilndesigner.resolved.solid import MM, overlaps, pieces
from kilndesigner.units import parse_quantity, si

IN = 0.0254
FT3 = 0.3048**3
LB = 0.45359237
# A geometry's numbers are lengths unless their name says otherwise
AREA = ("area", "section")
VOLUME = ("volume",)
BARE = ("angle", "skew", "ratio", "count", "sides", "courses", "per_", "flues", "hinges", "latches")
JOINED = ("steel",)  # kinds whose parts should hang together
NON_STRUCTURAL = frozenset({"overcoat", "fill", "bank", "hillside"})


def shown(name: str, value: float) -> str:
    if any(word in name for word in VOLUME):
        return f"{value / FT3:10.3f} cu ft"
    if any(word in name for word in AREA):
        return f"{value / IN**2:10.2f} sq in"
    if any(word in name for word in BARE):
        return f"{value:10.4g}"
    return f"{value / IN:10.4f} in"


def sizes(g: Any) -> list[tuple[str, Any]]:
    """Every number the geometry holds or works out, fields first, then properties."""
    names = [f.name for f in dataclasses.fields(g)]
    names += [
        name
        for name in dir(type(g))
        if isinstance(getattr(type(g), name), property) and name not in names
    ]
    out: list[tuple[str, Any]] = []
    for name in names:
        try:
            out.append((name, getattr(g, name)))
        except Exception as error:  # a property that refuses is worth seeing
            out.append((name, f"refused: {error}"))
    return out


def density(material: str) -> float | None:
    """kg/m³ of a library material; nothing for what the library doesn't hold (steel, burners)."""
    try:
        held = library.material(material)
    except Exception:
        return None
    return si(parse_quantity(held.density, "[mass] / [length] ** 3"), "kg/m**3")


def look(design: Path, changes: dict[str, str], with_solid: bool) -> int:
    kiln = varied(design, changes, "probe")
    built = solid(kiln) if with_solid else None
    print(kiln.name)
    for name, value in sizes(geometry(kiln)):
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, int):
            print(f"  {name:22} {value:10d}")
        elif isinstance(value, float):
            print(f"  {name:22} {shown(name, value)}")
        elif isinstance(value, tuple) and value and all(isinstance(v, float) for v in value):
            print(f"  {name:22} " + ", ".join(f"{v / IN:.3f}" for v in value) + " in")
        elif isinstance(value, str):
            print(f"  {name:22} {value}")
    if built is None:
        return 0
    print(f"{len(built.parts)} parts")
    total = 0.0
    for kind in dict.fromkeys(p.kind for p in built.parts):
        parts = [p for p in built.parts if p.kind == kind]
        weight = 0.0
        known = True
        for part in parts:
            rho = density(part.material)
            known = known and rho is not None
            weight += (rho or 0.0) * part.solid.volume / MM**3
        total += weight
        heavy = f"{weight / LB:9.0f} lb" if known else "         -"
        print(
            f"  {kind:14} {len(parts):3} {built.volume(kind) / IN**3:12.1f} cu in {heavy}  "
            f"{parts[0].material}"
        )
    print(f"  brick and slab, at the library's densities: {total / LB:.0f} lb")
    shared = overlaps(built)
    print(f"overlaps: {len(shared)}")
    for a, b, volume in shared:
        print(f"  OVERLAP {a} / {b}: {volume / IN**3:.3f} cu in")
    for kind in JOINED:
        parts = [p for p in built.parts if p.kind == kind]
        if not parts:
            continue
        groups = pieces([p.solid for p in parts])
        print(f"{kind}: {len(parts)} parts in {len(groups)} piece(s)")
        for group in groups[1:] if len(groups) > 1 else []:
            print("  apart from the first: " + ", ".join(parts[i].name for i in group))
    assembly = pieces([p.solid for p in built.parts])
    print(f"assembly: {len(built.parts)} parts in {len(assembly)} connected component(s)")
    for group in assembly[1:] if len(assembly) > 1 else []:
        print("  detached component: " + ", ".join(built.parts[i].name for i in group[:8]))
    if any(p.kind in NON_STRUCTURAL for p in built.parts):
        masonry = [p for p in built.parts if p.kind not in NON_STRUCTURAL and p.kind != "steel"]
        masonry_groups = pieces([p.solid for p in masonry])
        print(
            f"masonry core (without overcoat/fill/bank/hillside/steel): {len(masonry)} parts in "
            f"{len(masonry_groups)} connected component(s)"
        )
        for group in masonry_groups[1:] if len(masonry_groups) > 1 else []:
            print("  detached masonry: " + ", ".join(masonry[i].name for i in group[:8]))
    if kiln.figures or kiln.questions or kiln.unmodeled:
        print(
            f"design3: {len(kiln.figures)} figures, {len(kiln.questions)} questions, "
            f"{len(kiln.unmodeled)} unmodeled"
        )
    box = built.compound.bounding_box()
    reach = ", ".join(
        f"{axis.lower()} {getattr(box.min, axis) / 25.4:.2f} to {getattr(box.max, axis) / 25.4:.2f}"
        for axis in "XYZ"
    )
    print(f"extent (in): {reach}")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    args = sys.argv[1:]
    changes = dict(a.split("=", 1) for a in args[1:] if "=" in a)
    return look(Path(args[0]), changes, "solid" in args)


if __name__ == "__main__":
    raise SystemExit(main())
