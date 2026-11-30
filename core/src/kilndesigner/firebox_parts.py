"""Fireboxes laid out in brick: their walls, floors and roofs, the inlet flues into the chamber,
the stoke holes and ash-pit mouths, and the grate bars (geometry.lining_parts).

Each firebox is the design's (fire.fireboxes): its inside ``width`` across its mouth, ``length``
from its mouth back, ``height`` from the grate (or its floor) up, and ``ash_pit`` from the grate
down. Its walls, floor and roof take the kiln's own layers, as the shells do (massing.py): the
walls' layers round its sides, the floor's under it, and the walls' layers laid flat over it. No
source here gives a firebox a lining of its own, so it is built as the kiln is.

- **Against a wall** (front, back, left or right): the firebox stands outside the kiln's wall,
  its grate at the chamber floor's level, its inside running ``length`` out from the wall. The
  wall between is cut by the inlet flues (``inlet`` × ``inlets``, spread across the firebox, at
  the foot of the wall), or, with none given, by the firebox's whole mouth.
- **Under the floor**: below the chamber's floor, which roofs it, along the middle of the run.
  The inlet flues go up through the floor at its far end, ``inlet``'s width across the firebox, as
  in Olsen's fast-fire kiln: "4½ in × the firebox width at the far end of each firebox" (The Kiln
  Book, 4th ed., p.141). With none given the floor is left solid, and said so.
- **Troughs, one to a chamber**: fireboxes against the front or back that don't fit side by side,
  one to each chamber in a row, are troughs sunk in each chamber's floor along its front, as in
  the Kyoto kilns' himae, "a 9 in (23 cm) trough along the front wall" (p.92); open to the
  chamber, lined below the floor with the floor's layers. In a row, a second firebox at the front
  or back feeds the next chamber the same way, as Olsen's second-chamber firebox does, sunk under
  that chamber's inlet flue (p.206).

Fireboxes side by side are spread evenly, or, where that leaves no room for their walls, packed
so each has its own walls, touching. A firebox whose height isn't given is drawn as tall as it is
wide, as the shells draw it.

The stoke hole (``stoke_hole``) is cut in the firebox's mouth wall, its foot at the grate, where
the fuel is thrown; Olsen puts "a 9 × 13 in stoke hole in each firebox door" (p.188). The ash pit's
mouth is left fully open below the grate, "the ash-pit entrance fully open" (p.188). Grate bars
are drawn ¾ in round, the least Olsen gives, "metal rods ¾–1 in in diameter" (p.199–200), the
grate's ``gap`` apart, running from the mouth back; with no gap given they aren't drawn.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal

from kilndesigner.corbel import Corbel, corbel
from kilndesigner.model import Firebox, Kiln
from kilndesigner.shape import chamber_shape
from kilndesigner.sheet import Sheet
from kilndesigner.units import Q_, si
from kilndesigner.working import Finding, length_text

if TYPE_CHECKING:
    from kilndesigner.geometry import Part
    from kilndesigner.hardware import Piece

IN = 25.4
BAR = 0.75 * IN  # Olsen's least grate bar (p.199–200)
GRATE_SOURCE = "Olsen, The Kiln Book, 4th ed., p.199–200 (grate bars ¾–1 in rods)"
FIREBOX_SOURCE = "Olsen, The Kiln Book, 4th ed., p.92, p.141, p.145, p.188"
EPS = 1.0  # mm: openings reach this far past the faces they cut

type Vec = tuple[float, float, float]
type Side = Literal["-x", "+x", "-y", "+y", "up"]
SIDE_FACE = {"-x": "left", "+x": "right", "-y": "front", "+y": "back"}
OPPOSITE: dict[str, Side] = {"-x": "+x", "+x": "-x", "-y": "+y", "+y": "-y"}


@dataclass(frozen=True)
class FireboxBox:
    """One firebox's inside, laid out level (mm): the ash pit included."""

    index: int  # from 1, over all the kiln's fireboxes
    box: Firebox
    lo: Vec
    hi: Vec
    grate_z: float
    kiln_side: Side  # the side of the inside the chamber is on: where the inlet flues go
    trough: bool = False
    chamber: int | None = None
    level: float = 0.0  # the chamber floor's height beside it
    under_mouth: Side = "-y"  # under the floor: the end it is fed from (Firebox.mouth)
    gas: bool = False  # the burners' firebox (heat.gas.firebox), not a fuel's
    opens: tuple[Side, ...] = ()  # sides whose wall its neighbour shares, built once

    @property
    def mouth(self) -> Side:
        """The side of the inside the firebox is fed from: across from the chamber, or the end
        it is fed from under the floor (the front or the left, unless the design says)."""
        return self.under_mouth if self.kiln_side == "up" else OPPOSITE[self.kiln_side]

    @property
    def along_y(self) -> bool:
        """Whether its length runs along y."""
        if self.kiln_side == "up":
            return self.under_mouth in ("-y", "+y")
        return self.kiln_side in ("-y", "+y")


@dataclass(frozen=True)
class Opening:
    """A hole cut through the lining: a box, round about ``axis`` when ``round``."""

    name: str
    lo: Vec
    hi: Vec
    round: bool = False
    axis: int = 1


@dataclass(frozen=True)
class GrateBars:
    name: str
    title: str
    detail: str
    bars: int
    length: float  # each, mm
    axis: int  # 0 or 1: the way they run
    centres: tuple[Vec, ...]  # mm


@dataclass(frozen=True)
class Site:
    """Where the kiln's inside and walls are, to set fireboxes against (mm)."""

    width: float
    front: float  # the first chamber's inside front face, y
    back: float  # the last chamber's inside back face, y
    reach: dict[str, float]  # each wall's thickness
    floor_t: float
    height: float
    radius: float | None  # a round kiln's inside radius
    outer: float | None  # and its outside
    chambers: int
    fronts: tuple[float, ...]  # each chamber's inside front face
    floors: tuple[float, ...]  # each chamber's floor height

    @property
    def length(self) -> float:
        return self.back - self.front

    @property
    def middle(self) -> float:
        return (self.front + self.back) / 2

    def floor_at(self, y: float) -> float:
        k = 0
        for i, f in enumerate(self.fronts):
            if y >= f - 1e-6:
                k = i
        return self.floors[k]


def site(kiln: Kiln) -> Site:
    from kilndesigner.geometry import in_a_row, thicknesses

    c = kiln.chamber
    floor_t = sum(t for _, t in thicknesses(kiln, "floor"))
    walls = sum(si(x.thickness, "mm") for x in kiln.lining.walls)
    w, h = si(c.width, "mm"), si(c.height, "mm")
    if c.shape == "round":
        r = w / 2
        faces: tuple[str, ...] = ("left", "right", "front", "back")
        return Site(
            w, -r, r, dict.fromkeys(faces, walls), floor_t, h, r, r + walls, 1, (-r,), (0.0,)
        )
    reach: dict[str, float] = {
        f: sum(t for _, t in thicknesses(kiln, f)) for f in ("left", "right", "front", "back")
    }
    if in_a_row(kiln):
        from kilndesigner.run_parts import run_layout

        run = run_layout(kiln)
        n = run.chambers
        return Site(
            w, run.front(0), run.back(n - 1), reach, floor_t, h, None, None, n,
            tuple(run.front(i) for i in range(n)), tuple(run.floor(i) for i in range(n)),
        )  # fmt: skip
    d = si(c.depth, "mm")
    return Site(w, -d / 2, d / 2, reach, floor_t, h, None, None, 1, (-d / 2,), (0.0,))


def _outside(s: Site, face: str, u0: float, u1: float) -> float:
    """How far out from the kiln's centre line the wall's outside face is, behind a firebox from
    u0 to u1 along it (mm). A round wall's is taken where it reaches furthest, at the firebox's
    nearest point to the middle; the corners are filled to the curve."""
    if s.outer is not None:
        near = 0.0 if u0 <= 0 <= u1 else min(abs(u0), abs(u1))
        return math.sqrt(max(s.outer**2 - near**2, 0.0))
    if face == "front":
        return -s.front + s.reach["front"]
    if face == "back":
        return s.back + s.reach["back"]
    return s.width / 2 + s.reach[face]


GRATE_HEIGHT_SOURCE = (
    "Olsen, The Kiln Book, 4th ed., p.199–200 and Fig. 8-2 (the grate at the vertical midpoint; "
    "12–18 in below and above on 30–100 ft³ kilns), p.188 (a 9–12 in rise from the grate to the "
    "chamber floor), p.179 (a 12–15 in step up)"
)


def grate_heights(fb: Firebox) -> tuple[float, float, float]:
    """A firebox's space above the grate, its ash pit below and the step up from the grate to
    the chamber floor (mm). With a grate, an ash pit left out is as deep as the space above,
    Olsen's grate at the vertical midpoint (p.199–200). A step left out is 0: the grate level with
    the chamber floor, the firebox open to the first chamber; the report gives Olsen's 9–12 in
    (p.188) as the other choice. Without a grate the fuel burns on the floor."""
    fh = si(fb.height, "mm") if fb.height is not None else si(fb.width, "mm")
    grate = fb.grate is not None
    ash = si(fb.ash_pit, "mm") if fb.ash_pit is not None else (fh if grate else 0.0)
    step = si(fb.step, "mm") if fb.step is not None else 0.0
    return fh, ash, step


DIAGONAL = ("front-left", "front-right", "back-left", "back-right")


def fireboxes_of(kiln: Kiln) -> list[tuple[Firebox, bool]]:
    """Every firebox the design has: the fuel's, then the one the gas burners fire into (with
    True)."""
    fire, gas = kiln.heat.fire, kiln.heat.gas
    out = [(fb, False) for fb in (fire.fireboxes if fire is not None else [])]
    if gas is not None and gas.firebox is not None:
        out.append((gas.firebox, True))
    return out


def has_fireboxes(kiln: Kiln) -> bool:
    return bool(fireboxes_of(kiln))


def _diagonal(s: Site, fb: Firebox) -> tuple[str, float]:
    """A firebox on a diagonal, as one against the front or back wall (B2): its wall, and how far
    its middle stands across it from the kiln's centre line (mm, +x to the right). On a round
    kiln its middle is on the 45° line, where the diagonal meets the inside; on a box kiln, as far
    into the corner as its width lets it, its side flush with the side wall's inside."""
    wall, side = fb.position.split("-")
    sign = -1.0 if side == "left" else 1.0
    if s.radius is not None:
        return wall, sign * s.radius * math.sqrt(0.5)
    return wall, sign * max(s.width / 2 - si(fb.width, "mm") / 2, 0.0)


def firebox_boxes(kiln: Kiln) -> list[FireboxBox]:
    """Every firebox's inside, where it stands."""
    boxes = fireboxes_of(kiln)
    if not boxes:
        return []
    s = site(kiln)
    out: list[FireboxBox] = []
    j = 0
    ends = 0  # fireboxes at the ends of a row so far: the later ones feed the later chambers
    for fb, gas in boxes:
        walls = sum(t for _, t in _layers(kiln, fb)[0])
        fw, fl = si(fb.width, "mm"), si(fb.length, "mm")
        fh, ash, step = grate_heights(fb)
        n, face = fb.count, fb.position
        if face in DIAGONAL:
            j += 1
            out.append(_diagonal_box(s, fb, j, gas))
            continue
        if face == "under" and fb.runs == "across":
            out += _across(s, fb, gas, j, walls)
            j += n
            continue
        first = 0
        troughs = n * fw > s.width + 1e-6 and 1 < n <= s.chambers
        if s.chambers > 1 and face in ("front", "back"):
            first, ends = ends, ends + (n if troughs else 1)
        if face in ("front", "back") and (troughs or 0 < first < s.chambers):
            half = min(fl, s.width) / 2
            for i in range(first, min(first + n, s.chambers)):
                j += 1
                y, z = s.fronts[i], s.floors[i]
                lo, hi = (-half, y, z - fh - ash), (half, y + fw, z)
                out.append(FireboxBox(j, fb, lo, hi, z - fh, "up", True, i + 1, z, gas=gas))
            continue
        across = s.width if face in ("front", "back", "under") else s.length
        pitch = max(across / n, fw + 2 * walls)
        for i in range(n):
            j += 1
            c = pitch * (i - (n - 1) / 2)
            u0, u1 = c - fw / 2, c + fw / 2
            if face == "under":
                long = min(fl, s.length)
                level = s.floors[0]
                top = level - s.floor_t
                lo = (u0, s.middle - long / 2, top - fh - ash)
                hi = (u1, s.middle + long / 2, top)
                mouth: Side = "+y" if _mouths(fb)[i] == "back" else "-y"
                out.append(FireboxBox(j, fb, lo, hi, top - fh, "up", level=level,
                                      under_mouth=mouth, gas=gas))  # fmt: skip
                continue
            if face in ("front", "back"):
                y_out = _outside(s, face, u0, u1)
                level = s.floors[0] if face == "front" else s.floors[-1]
                g = level - step
                if face == "front":
                    lo, hi = (u0, -y_out - fl, g - ash), (u1, -y_out, g + fh)
                    side: Side = "+y"
                else:
                    lo, hi = (u0, y_out, g - ash), (u1, y_out + fl, g + fh)
                    side = "-y"
            else:
                y0, y1 = s.middle + u0, s.middle + u1
                level = s.floor_at(s.middle + c)
                g = level - step
                x_out = _outside(s, face, u0, u1)
                if face == "left":
                    lo, hi = (-x_out - fl, y0, g - ash), (-x_out, y1, g + fh)
                    side = "+x"
                else:
                    lo, hi = (x_out, y0, g - ash), (x_out + fl, y1, g + fh)
                    side = "-x"
            out.append(FireboxBox(j, fb, lo, hi, g, side, level=level, gas=gas))
    return out


def _mouths(fb: Firebox) -> list[str | None]:
    """Each firebox's mouth (Firebox.mouth), one entry for each of the count."""
    if isinstance(fb.mouth, list):
        return list(fb.mouth)
    return [fb.mouth] * fb.count


ACROSS_SOURCE = (
    "Olsen, The Kiln Book, 4th ed., p.204 ('placed along the front and back wall'), Fig 5-37 (the "
    "S: two channels 13½ in wide with one wall between, each open at one end, its inlet flue at "
    "the closed end), Fig 5-44 (the flame rises against the chamber wall, the firebox's end "
    "under it)"
)


def _across(s: Site, fb: Firebox, gas: bool, j: int, walls: float) -> list[FireboxBox]:
    """Fireboxes running across under the floor (B2): along the front and back walls, side by
    side along the run with one wall between them, centred on the run's middle; each fed from
    its mouth's side, its far end under the far side wall's inside face so its inlet flues come
    up on the floor against that wall (ACROSS_SOURCE)."""
    fw, fl = si(fb.width, "mm"), si(fb.length, "mm")
    fh, ash, _ = grate_heights(fb)
    level = s.floors[0]
    top = level - s.floor_t
    n = fb.count
    pitch = fw + walls
    out: list[FireboxBox] = []
    for i, m in enumerate(_mouths(fb)):
        c = s.middle + pitch * (i - (n - 1) / 2)
        right = m == "right"
        x0, x1 = (-s.width / 2, -s.width / 2 + fl) if right else (s.width / 2 - fl, s.width / 2)
        opens: tuple[Side, ...] = (("+y",) if i < n - 1 else ()) + (("-y",) if i > 0 else ())
        out.append(
            FireboxBox(j + i + 1, fb, (x0, c - fw / 2, top - fh - ash), (x1, c + fw / 2, top),
                       top - fh, "up", level=level, under_mouth="+x" if right else "-x", gas=gas,
                       opens=opens)
        )  # fmt: skip
    return out


def _diagonal_box(s: Site, fb: Firebox, index: int, gas: bool) -> FireboxBox:
    """A firebox on a diagonal: against the front or back wall, its middle across it where the
    diagonal is (_diagonal), its grate its step below that end's floor."""
    fw, fl = si(fb.width, "mm"), si(fb.length, "mm")
    fh, ash, step = grate_heights(fb)
    face, c = _diagonal(s, fb)
    u0, u1 = c - fw / 2, c + fw / 2
    y_out = _outside(s, face, u0, u1)
    level = s.floors[0] if face == "front" else s.floors[-1]
    g = level - step
    if face == "front":
        return FireboxBox(index, fb, (u0, -y_out - fl, g - ash), (u1, -y_out, g + fh), g, "+y",
                          level=level, gas=gas)  # fmt: skip
    return FireboxBox(index, fb, (u0, y_out, g - ash), (u1, y_out + fl, g + fh), g, "-y",
                      level=level, gas=gas)  # fmt: skip


# --- Parts --------------------------------------------------------------------------------------


def _layers(
    kiln: Kiln, fb: Firebox | None = None
) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
    """A firebox's walls (its own lining, else the kiln's walls') and the floor's layers (mm)."""
    from kilndesigner.geometry import thicknesses

    own = fb.lining if fb is not None and fb.lining is not None else kiln.lining.walls
    walls = [(x.material, si(x.thickness, "mm")) for x in own]
    return walls, thicknesses(kiln, "floor")


def _lined(
    kiln: Kiln,
    tag: str,
    lo: Vec,
    hi: Vec,
    open_side: Side | tuple[Side, ...] | None,
    roof: bool,
    chamber: int | None,
    floor_: bool = True,
    fb: Firebox | None = None,
) -> list[Part]:
    """A box's walls, floor (unless not ``floor_``) and (with ``roof``) roof round the inside
    lo–hi, the walls' layers (``fb``'s own, else the kiln's) wrapped like the kiln's own
    (geometry._level_parts): the walls across x run through, those across y fit between them.
    ``open_side`` is left unbuilt: the kiln's wall, or a neighbour's shared wall, is there."""
    from kilndesigner.castable import resolve_material
    from kilndesigner.geometry import Part

    walls, floor = _layers(kiln, fb)
    parts: list[Part] = []
    opens = (open_side,) if isinstance(open_side, str) else tuple(open_side or ())
    built = {side: side not in opens for side in ("-x", "+x", "-y", "+y")}
    total = sum(t for _, t in walls)

    def out(side: str, r: float) -> float:
        return r if built[side] else 0.0

    def add(name: str, mat: str, face: str, a: Vec, b: Vec) -> None:
        if any(q - p < 1e-6 for p, q in zip(a, b, strict=True)):
            return
        kind = resolve_material(kiln, mat).kind
        parts.append(Part(f"{tag}/{name}", mat, kind, a, b, face=face, chamber=chamber))  # type: ignore[arg-type]

    (x0, y0, z0), (x1, y1, z1) = lo, hi
    r = 0.0
    for k, (mat, th) in enumerate(walls):
        rr = r + th
        if built["-x"]:
            add(f"{k + 1}-{mat}-left", mat, "left", (x0 - rr, y0 - out("-y", rr), z0),
                (x0 - r, y1 + out("+y", rr), z1))  # fmt: skip
        if built["+x"]:
            add(f"{k + 1}-{mat}-right", mat, "right", (x1 + r, y0 - out("-y", rr), z0),
                (x1 + rr, y1 + out("+y", rr), z1))  # fmt: skip
        if built["-y"]:
            add(f"{k + 1}-{mat}-front", mat, "front", (x0 - out("-x", r), y0 - rr, z0),
                (x1 + out("+x", r), y0 - r, z1))  # fmt: skip
        if built["+y"]:
            add(f"{k + 1}-{mat}-back", mat, "back", (x0 - out("-x", r), y1 + r, z0),
                (x1 + out("+x", r), y1 + rr, z1))  # fmt: skip
        r = rr
    xs = (x0 - out("-x", total), x1 + out("+x", total))
    ys = (y0 - out("-y", total), y1 + out("+y", total))
    cum = 0.0
    for k, (mat, th) in enumerate(floor if floor_ else []):
        add(f"{k + 1}-{mat}-floor", mat, "floor", (xs[0], ys[0], z0 - cum - th),
            (xs[1], ys[1], z0 - cum))  # fmt: skip
        cum += th
    if roof:
        cum = 0.0
        for k, (mat, th) in enumerate(walls):
            add(f"{k + 1}-{mat}-roof", mat, "roof", (xs[0], ys[0], z1 + cum),
                (xs[1], ys[1], z1 + cum + th))  # fmt: skip
            cum += th
    return parts


def _trough_floor(kiln: Kiln, tag: str, b: FireboxBox) -> list[Part]:
    """The floor's layers under a trough shallower than the floor, in the floor's cut."""
    from kilndesigner.castable import resolve_material
    from kilndesigner.geometry import Part

    out: list[Part] = []
    cum = 0.0
    for k, (mat, th) in enumerate(_layers(kiln)[1]):
        z = b.lo[2] - cum
        out.append(
            Part(f"{tag}/{k + 1}-{mat}-floor", mat, resolve_material(kiln, mat).kind,
                 (b.lo[0], b.lo[1], z - th), (b.hi[0], b.hi[1], z), face="floor",
                 chamber=b.chamber)
        )  # fmt: skip
        cum += th
    return out


COURSE_IN = 2.5  # a 9 × 4½ × 2½ in brick's course (combustion-and-masonry.md §5)
COURSE_SOURCE = "a 9 × 4½ × 2½ in brick's 2½ in course, combustion-and-masonry.md §5"


def brick_wall_in(kiln: Kiln, fb: Firebox | None = None) -> float:
    """The walls' brick from the hot face out, before the first layer that isn't brick (in): the
    masonry a corbel is laid in (a firebox's own lining, else the kiln's walls)."""
    from kilndesigner.castable import resolve_material
    from kilndesigner.shape import BRICK

    total = 0.0
    for mat, th in _layers(kiln, fb)[0]:
        if resolve_material(kiln, mat).kind not in BRICK:
            break
        total += th / IN
    return total


def firebox_corbel(kiln: Kiln, fb: Firebox) -> Corbel | None:
    """A corbel-roofed firebox's corbel over its width, laid in the walls' brick; None for a flat
    roof, or where the walls have no brick to corbel."""
    if fb.roof != "corbel":
        return None
    wall = brick_wall_in(kiln, fb)
    if wall <= 0:
        return None
    return corbel(fb.width, Q_(COURSE_IN, "in"), Q_(wall, "in"), fb.corbel_step)


def corbel_refusal(kiln: Kiln, b: FireboxBox) -> str | None:
    """Why a corbel-roofed firebox is drawn flat instead, or None when its corbel is drawn."""
    fb = b.box
    if fb.roof != "corbel":
        return None
    if b.trough:
        return "it is a trough open to the chamber, with no roof of its own to corbel"
    c = firebox_corbel(kiln, fb)
    if c is None:
        return "the walls' hot face isn't brick, and a corbel is laid in brick courses"
    fh = grate_heights(fb)[0]
    if c.rise * IN >= fh - 1e-6:
        return (
            f"its {c.courses} stepped course(s), {c.rise:g} in, don't fit under its "
            f"{fh / IN:g} in height: make it taller"
        )
    return None


def _corbel_parts(kiln: Kiln, tag: str, b: FireboxBox, c: Corbel) -> list[Part]:
    """The corbel's courses inside the firebox's top: course k up from the bottom one projecting
    k steps out from each side wall, running the firebox's length; the roof over them bridges
    what is left."""
    from kilndesigner.castable import resolve_material
    from kilndesigner.geometry import Part

    mat = _layers(kiln, b.box)[0][0][0]
    kind = resolve_material(kiln, mat).kind
    (x0, y0, _), (x1, y1, z1) = b.lo, b.hi
    base = z1 - c.rise * IN
    parts: list[Part] = []
    for k in range(1, c.courses + 1):
        za, zb, p = base + (k - 1) * c.course * IN, base + k * c.course * IN, k * c.step * IN
        if b.along_y:
            sides = (((x0, y0, za), (x0 + p, y1, zb)), ((x1 - p, y0, za), (x1, y1, zb)))
        else:
            sides = (((x0, y0, za), (x1, y0 + p, zb)), ((x0, y1 - p, za), (x1, y1, zb)))
        for side, (lo, hi) in zip(("a", "b"), sides, strict=True):
            parts.append(Part(f"{tag}/corbel-{k}{side}-{mat}", mat, kind, lo, hi,
                              face="roof", chamber=b.chamber))  # fmt: skip
    return parts


def firebox_parts(kiln: Kiln) -> list[Part]:
    """Every firebox's walls, floor and roof, as boxes; a corbel roof's courses inside its top."""
    s = site(kiln)
    parts: list[Part] = []
    boxes = firebox_boxes(kiln)
    for b in boxes:
        tag = f"firebox-{b.index}"
        fb = b.box
        c = firebox_corbel(kiln, fb) if corbel_refusal(kiln, b) is None else None
        if c is not None:
            parts += _corbel_parts(kiln, tag, b, c)
        parts += roof_fill_parts(kiln, b)
        if b.trough:
            bottom = b.level - s.floor_t
            if b.lo[2] < bottom - 1e-6:
                parts += _lined(kiln, tag, b.lo, (b.hi[0], b.hi[1], bottom), None, False,
                                b.chamber, fb=fb)  # fmt: skip
            else:
                # Shallower than the floor: the floor's layers under it, in the cut
                parts += _trough_floor(kiln, tag, b)
            continue
        if b.kiln_side == "up":
            parts += _lined(kiln, tag, b.lo, b.hi, b.opens, False, b.chamber, fb=fb)
            if "+y" in b.opens:
                after = next(x for x in boxes if x.index == b.index + 1)
                parts += _shared_wall(kiln, tag, b, after)
            continue
        # Below the kiln's floor the kiln has no wall, so the firebox builds its own there
        cut = b.level - s.floor_t
        if b.lo[2] < cut - 1e-6:
            parts += _lined(kiln, f"{tag}/pit", b.lo, (b.hi[0], b.hi[1], cut), None, False,
                            b.chamber, fb=fb)  # fmt: skip
            parts += _lined(kiln, tag, (b.lo[0], b.lo[1], cut), b.hi, b.kiln_side, True,
                            b.chamber, floor_=False, fb=fb)  # fmt: skip
        else:
            parts += _lined(kiln, tag, b.lo, b.hi, b.kiln_side, True, b.chamber, fb=fb)
    return parts


def _shared_wall(kiln: Kiln, tag: str, a: FireboxBox, b: FireboxBox) -> list[Part]:
    """The one wall between two fireboxes side by side under the floor (Fig 5-37's middle row),
    from the first one's side: its layers in order over the gap, as long as both boxes and their
    end walls, from the floor of the ash pits to the chamber floor's underside."""
    from kilndesigner.castable import resolve_material
    from kilndesigner.geometry import Part

    walls, floor = _layers(kiln, a.box)
    total = sum(t for _, t in walls)
    x0 = min(a.lo[0], b.lo[0]) - total
    x1 = max(a.hi[0], b.hi[0]) + total
    depth = sum(t for _, t in floor)
    z0, z1 = a.lo[2] - depth, a.hi[2]
    out: list[Part] = []
    y = a.hi[1]
    for k, (mat, th) in enumerate(walls):
        kind = resolve_material(kiln, mat).kind
        out.append(Part(f"{tag}/{k + 1}-{mat}-between", mat, kind, (x0, y, z0), (x1, y + th, z1),
                        face="back", chamber=a.chamber))  # fmt: skip
        y += th
    return out


# --- Openings -----------------------------------------------------------------------------------


def _spread(u0: float, u1: float, width: float, k: int) -> list[tuple[float, float]]:
    """``k`` holes ``width`` wide, spread evenly across u0–u1, each in its own share of it; one
    hole the whole way across if they don't fit side by side."""
    if k * width >= u1 - u0 - 1e-6:
        return [(u0, u1)]
    share = (u1 - u0) / k
    return [(u0 + share * (i + 0.5) - width / 2, u0 + share * (i + 0.5) + width / 2)
            for i in range(k)]  # fmt: skip


def inlets_fit(b: FireboxBox) -> bool:
    """Whether a firebox's inlet flues fit side by side across it."""
    fb = b.box
    if fb.inlet is None:
        return True
    w = fb.inlet.size_in()[0] * IN
    u0, u1 = (b.lo[0], b.hi[0]) if b.along_y else (b.lo[1], b.hi[1])
    return fb.inlets * w < u1 - u0 - 1e-6


def openings(kiln: Kiln) -> list[Opening]:
    """The holes the fireboxes need: inlet flues (or the open mouth) into the chamber, troughs
    sunk in the floor, stoke holes and ash-pit mouths."""
    s = site(kiln)
    out: list[Opening] = []
    for b in firebox_boxes(kiln):
        tag = f"firebox-{b.index}"
        fb = b.box
        walls = sum(t for _, t in _layers(kiln, fb)[0])
        (x0, y0, z0), (x1, y1, z1) = b.lo, b.hi
        if b.trough:
            # Through the floor's whole depth: the trough is lined below it
            bottom = min(z0, b.level - s.floor_t)
            out.append(Opening(f"{tag}/trough", (x0, y0, bottom), (x1, y1, b.level + EPS)))
            continue
        if b.kiln_side == "up":
            if fb.inlet is not None:
                out += _under_inlets(b, s.floor_t, (s.front, s.back))
        else:
            # Through the kiln's wall, from the firebox's face to the chamber's inside
            kiln_side = b.kiln_side
            axis = 1 if b.along_y else 0
            if axis == 1:
                near = y1 if kiln_side == "+y" else y0
            else:
                near = x1 if kiln_side == "+x" else x0
            u0, u1 = (x0, x1) if axis == 1 else (y0 - s.middle, y1 - s.middle)
            inner = _inside_face(s, kiln_side, near, (u0, u1))
            a, z = (min(near, inner) - EPS, max(near, inner) + EPS), b.level
            u0, u1 = (x0, x1) if axis == 1 else (y0, y1)
            # No wider than the chamber's inside behind it
            lim = (s.width / 2) if axis == 1 else None
            lo_u, hi_u = (max(u0, -lim), min(u1, lim)) if lim is not None else (u0, u1)
            if fb.inlet is not None:
                iw, ih = fb.inlet.size_in()
                iw, ih = iw * IN, ih * IN
                for a0, a1 in _spread(lo_u, hi_u, iw, fb.inlets):
                    round_ = fb.inlet.round and a1 - a0 < iw + 1e-6
                    out.append(_through(f"{tag}/inlet", axis, a, (a0, a1), (z, z + ih), round_))
            else:
                lo_u, hi_u, height = _mouth(kiln, s, kiln_side, (lo_u, hi_u), z1 - z)
                if height > 1e-6 and hi_u - lo_u > 1e-6:
                    out.append(_through(f"{tag}/mouth", axis, a, (lo_u, hi_u), (z, z + height),
                                        False))  # fmt: skip
        # The mouth wall: its stoke hole, and the ash pit's open mouth
        mouth = b.mouth
        axis = 0 if mouth in ("-x", "+x") else 1
        face = {"-x": x0, "+x": x1, "-y": y0, "+y": y1}[mouth]
        outward = face - walls if mouth.startswith("-") else face + walls
        a = (min(face, outward) - EPS, max(face, outward) + EPS)
        u0, u1 = (y0, y1) if axis == 0 else (x0, x1)
        if fb.stoke_hole is not None:
            sw, sh = fb.stoke_hole.size_in()
            sw, sh = sw * IN, sh * IN
            c = (u0 + u1) / 2
            foot = b.grate_z + (si(fb.sill, "mm") if fb.sill is not None else 0.0)
            zs = (min(foot, z1), min(foot + sh, z1))
            hole = _through(f"{tag}/stoke-hole", axis, a, (c - sw / 2, c + sw / 2), zs, False)
            if zs[1] - zs[0] > 1e-6:
                out.append(replace(hole, round=fb.stoke_hole.round))
        if b.gas:
            out += gas_ports(kiln, b, axis, a, (u0, u1))
        if fb.grate is not None and b.grate_z - z0 > 1e-6:
            out.append(_through(f"{tag}/ash-pit", axis, a, (u0, u1), (z0, b.grate_z), False))
    return out


def _mouth(
    kiln: Kiln, s: Site, kiln_side: str, u: tuple[float, float], tall: float
) -> tuple[float, float, float]:
    """The largest rectangle, no taller than the firebox, that fits the chamber's inside where the
    firebox's mouth opens through the wall: under the arch or dome that meets an end wall of a
    single chamber, or up to the springline (u0, u1, height; mm)."""
    from kilndesigner.geometry import in_a_row, inside_top

    if s.radius is not None or in_a_row(kiln) or kiln_side in ("+x", "-x"):
        return u[0], u[1], min(tall, s.height)
    face = "front" if kiln_side == "+y" else "back"
    sign = 1 if face == "front" else -1  # across, seen from outside: x for the front, -x behind

    def top(x: float) -> float:
        return inside_top(kiln, face, sign * x)

    best = (u[0], u[1], 0.0)
    xs = [u[0] + (u[1] - u[0]) * k / 64 for k in range(65)]
    for h in sorted({min(tall, top(x)) for x in xs}):
        if h <= 0:
            continue
        inside = [x for x in xs if top(x) >= h - 1e-6]
        a, b = min(inside), max(inside)
        if (b - a) * h > (best[1] - best[0]) * best[2]:
            best = (a, b, h)
    return best


def _inside_face(s: Site, kiln_side: str, near: float, u: tuple[float, float]) -> float:
    """The chamber's inside face behind a firebox's face at ``near``: a round wall's where it
    comes nearest the middle across the firebox, so the hole reaches the inside everywhere."""
    if s.radius is not None:
        far = min(max(abs(u[0]), abs(u[1])), 0.99 * s.radius)
        return math.copysign(math.sqrt(s.radius**2 - far**2), near)
    if kiln_side == "+y":
        return s.front
    if kiln_side == "-y":
        return s.back
    return -s.width / 2 if kiln_side == "+x" else s.width / 2


def _through(
    name: str, axis: int, along: tuple[float, float], u: tuple[float, float],
    z: tuple[float, float], round_: bool,
) -> Opening:  # fmt: skip
    if axis == 1:
        return Opening(name, (u[0], along[0], z[0]), (u[1], along[1], z[1]), round_, 1)
    return Opening(name, (along[0], u[0], z[0]), (along[1], u[1], z[1]), round_, 0)


def _under_inlets(
    b: FireboxBox, floor_t: float, inside: tuple[float, float] = (-math.inf, math.inf)
) -> list[Opening]:
    """An under-floor firebox's inlet flues up through the floor (B2): side by side across its
    far end from the mouth, or ('spread') one row down its middle, evenly along its length, each
    ``inlet``'s width across and its height along the run. One running across opens on the floor
    only where no end wall stands over its channel (``inside``: the chamber's front and back)."""
    fb = b.box
    assert fb.inlet is not None
    iw, ih = (v * IN for v in fb.inlet.size_in())
    (x0, y0, _), (x1, y1, z1) = b.lo, b.hi
    zs = (z1 - EPS, z1 + floor_t + EPS)
    tag = f"firebox-{b.index}/inlet"
    out: list[Opening] = []
    if fb.inlets_at == "spread":
        half = min(iw, x1 - x0) / 2
        c = (x0 + x1) / 2
        for v0, v1 in _spread(y0, y1, ih, fb.inlets):
            whole = v1 - v0 < ih + 1e-6 and half * 2 >= iw - 1e-6
            out.append(Opening(tag, (c - half, v0, zs[0]), (c + half, v1, zs[1]),
                               fb.inlet.round and whole, 2))  # fmt: skip
        return out
    if not b.along_y:  # running across: its far end against a side wall (Fig 5-44)
        far = (x1 - ih, x1) if b.under_mouth == "-x" else (x0, x0 + ih)
        for a0, a1 in _spread(max(y0, inside[0]), min(y1, inside[1]), iw, fb.inlets):
            out.append(Opening(tag, (far[0], a0, zs[0]), (far[1], a1, zs[1]),
                               fb.inlet.round and a1 - a0 < iw + 1e-6, 2))  # fmt: skip
        return out
    far = (y1 - ih, y1) if b.under_mouth == "-y" else (y0, y0 + ih)
    for a0, a1 in _spread(x0, x1, iw, fb.inlets):
        out.append(Opening(tag, (a0, far[0], zs[0]), (a1, far[1], zs[1]),
                           fb.inlet.round and a1 - a0 < iw + 1e-6, 2))  # fmt: skip
    return out


def burner_port_in(kiln: Kiln) -> tuple[float, float, bool] | None:
    """The gas burners' port (width, height in inches, round): the design's, or the one its
    model's sources give (thermal_bridge.BURNER_PORTS); None when neither is known."""
    from kilndesigner.thermal_bridge import BURNER_PORTS

    gas = kiln.heat.gas
    assert gas is not None
    if gas.burners.port is not None:
        w, h = gas.burners.port.size_in()
        return w, h, gas.burners.port.round
    spec = BURNER_PORTS.get(gas.burners.model or "")
    if spec is None:
        return None
    shape, w, h = spec[0]
    return w, h, shape == "round"


def gas_ports(
    kiln: Kiln, b: FireboxBox, axis: int, along: tuple[float, float], u: tuple[float, float]
) -> list[Opening]:
    """The burners' ports through a gas firebox's mouth wall (B2): spread evenly across it, each
    in its own share, their centres ``burners.up`` above its floor, or a 2½ in course up plus half
    a port, as in a chamber's wall (Pitelka [S4]). None where they don't fit side by side, or
    their size isn't known (gas_firebox_findings says so)."""
    gas = kiln.heat.gas
    assert gas is not None
    size = burner_port_in(kiln)
    n = gas.burners.wanted or 0
    if size is None or n == 0:
        return []
    pw, ph, rnd = size[0] * IN, size[1] * IN, size[2]
    if n * pw >= u[1] - u[0] - 1e-6:
        return []
    up = si(gas.burners.up, "mm") if gas.burners.up is not None else COURSE_IN * IN + ph / 2
    z = (b.grate_z + up - ph / 2, b.grate_z + up + ph / 2)
    if z[1] > b.hi[2] + 1e-6:
        return []
    out: list[Opening] = []
    for i, (a0, a1) in enumerate(_spread(u[0], u[1], pw, n)):
        hole = _through(f"firebox-{b.index}/burner-port-{i + 1}", axis, along, (a0, a1), z, False)
        out.append(replace(hole, round=rnd))
    return out


def gas_burner_pieces(kiln: Kiln, body: tuple[float, float] | None, detail: str) -> list[Piece]:
    """A burner outside each gas firebox port, ½ in back from it (Ward [S1]), along the port."""
    from kilndesigner.hardware import Cylinder, Piece

    if body is None:
        return []
    dia, length = body[0] * IN, body[1] * IN
    ports = [o for o in openings(kiln) if "/burner-port-" in o.name]
    boxes = {b.index: b for b in firebox_boxes(kiln)}
    out: list[Piece] = []
    for i, o in enumerate(ports):
        b = boxes[int(o.name.split("/")[0].split("-")[1])]
        ax = o.axis
        outward = -1.0 if b.mouth.startswith("-") else 1.0
        face = o.lo[ax] if outward < 0 else o.hi[ax]
        centre = [(p + q) / 2 for p, q in zip(o.lo, o.hi, strict=True)]
        centre[ax] = face + outward * (0.5 * IN + length / 2)
        cyl = Cylinder(1 if ax == 1 else 0, (centre[0], centre[1], centre[2]), dia / 2, length)
        title = f"Burner {i + 1} of {len(ports)}"
        said = (
            f"{detail}. Fires into the firebox through its mouth wall, set ½ in back from the "
            "port (kiln-hardware.md §1.1 [S1])."
        )
        out.append(Piece(f"burner/{i + 1}", "burner", title, said, cylinders=(cyl,)))
    return out


ROMAN_STEPS = 16  # straight pieces each quarter of a Roman arch's curve is drawn with


def roof_fill_parts(kiln: Kiln, b: FireboxBox) -> list[Part]:
    """A Roman or sloped firebox roof (B2), as the brick filling the top of the firebox's box
    outside the curve or the slope: a Roman arch's two haunches, the corners between its
    semicircle (radius half the width, its crown at the box's top) and the box; a sloped roof's
    wedge, deepest at the mouth, rising at roof_slope to the box's top at the chamber end. Laid in
    the walls' hot-face brick and counted by volume, cut to the curve."""
    from kilndesigner.castable import resolve_material
    from kilndesigner.geometry import Part

    fb = b.box
    if fb.roof not in ("roman", "sloped") or b.trough or fill_refusal(b) is not None:
        return []
    mat = _layers(kiln, fb)[0][0][0]
    kind = resolve_material(kiln, mat).kind
    (x0, y0, _), (x1, y1, z1) = b.lo, b.hi
    tag = f"firebox-{b.index}/1-{mat}"
    if fb.roof == "roman":
        w0, w1 = (x0, x1) if b.along_y else (y0, y1)
        r, c = (w1 - w0) / 2, (w0 + w1) / 2
        zc = z1 - r
        arc = [(c + r * math.cos(math.pi * (1 - k / (2 * ROMAN_STEPS))),
                zc + r * math.sin(math.pi * (1 - k / (2 * ROMAN_STEPS))))
               for k in range(2 * ROMAN_STEPS + 1)]  # fmt: skip
        halves = (
            ((*arc[: ROMAN_STEPS + 1], (w0, z1)), (w0, c)),
            ((*arc[ROMAN_STEPS:], (w1, z1)), (c, w1)),
        )
        parts: list[Part] = []
        for name, (profile, (a, e)) in zip(("haunch-a", "haunch-b"), halves, strict=True):
            lo, hi = ((a, y0, zc), (e, y1, z1)) if b.along_y else ((x0, a, zc), (x1, e, z1))
            part = Part(f"{tag}-{name}", mat, kind, lo, hi, face="roof", profile=profile)
            parts.append(replace(part, across=not b.along_y, chamber=b.chamber))
        return parts
    assert fb.roof_slope is not None
    k0, k1 = (y0, y1) if b.along_y else (x0, x1)
    drop = slope_drop(b)
    mouth_at = k0 if b.mouth.startswith("-") else k1
    chamber_at = k1 if mouth_at == k0 else k0
    profile = ((mouth_at, z1), (mouth_at, z1 - drop), (chamber_at, z1))
    lo, hi = ((x0, y0, z1 - drop), (x1, y1, z1))
    return [Part(f"{tag}-slope", mat, kind, lo, hi, face="roof", profile=profile,
                 across=b.along_y, chamber=b.chamber)]  # fmt: skip


def slope_drop(b: FireboxBox) -> float:
    """How far a sloped firebox roof comes down at the mouth (mm): the run times the slope's
    tangent, from the box's top at the chamber end."""
    fb = b.box
    assert fb.roof_slope is not None
    run = (b.hi[1] - b.lo[1]) if b.along_y else (b.hi[0] - b.lo[0])
    return run * math.tan(si(fb.roof_slope, "radian"))


def fill_refusal(b: FireboxBox) -> str | None:
    """Why a Roman or sloped roof can't be drawn in this firebox, or None."""
    fb = b.box
    above = b.hi[2] - b.grate_z
    if fb.roof == "roman":
        half = ((b.hi[0] - b.lo[0]) if b.along_y else (b.hi[1] - b.lo[1])) / 2
        if half > above + 1e-6:
            return (
                f"its Roman arch, rising half its {2 * half / IN:g} in width, doesn't fit under "
                f"its {above / IN:g} in height: make it taller"
            )
    if fb.roof == "sloped" and slope_drop(b) >= above - 1e-6:
        return (
            f"its roof, falling {slope_drop(b) / IN:.1f} in from the chamber to the mouth, would "
            f"come down to the grate in its {above / IN:g} in height: make it taller or the "
            "slope less"
        )
    return None


# --- Carving boxes ------------------------------------------------------------------------------


def _plain(p: Part) -> bool:
    return (
        p.arch is None and p.profile is None and p.dome is None and p.revolve is None
        and p.plan is None and p.groin is None
    )  # fmt: skip


def carve(parts: list[Part], holes: list[Opening]) -> list[Part]:
    """The parts with each hole taken out of the plain boxes it passes through: a box less a box
    is up to six boxes, named after the box with a letter. Curved parts keep their volume and are
    cut in the model only."""
    out: list[Part] = []
    for p in parts:
        pieces = [p]
        if _plain(p):
            for h in holes:
                pieces = [q for piece in pieces for q in _minus(piece, h.lo, h.hi)]
        if len(pieces) == 1:
            out.append(replace(pieces[0], name=p.name))
            continue
        out += [replace(q, name=f"{p.name}-{chr(ord('a') + k)}") for k, q in enumerate(pieces)]
    return out


def _minus(p: Part, lo: Vec, hi: Vec) -> list[Part]:
    """The box less the box lo–hi: the slabs either side of it, axis by axis."""
    a, b = p.lo, p.hi
    if any(hi[i] <= a[i] + 1e-6 or lo[i] >= b[i] - 1e-6 for i in range(3)):
        return [p]
    pieces: list[Part] = []
    cur_lo, cur_hi = list(a), list(b)
    for i in range(3):
        if lo[i] > cur_lo[i] + 1e-6:
            q_hi = list(cur_hi)
            q_hi[i] = lo[i]
            pieces.append(replace(p, lo=(cur_lo[0], cur_lo[1], cur_lo[2]),
                                  hi=(q_hi[0], q_hi[1], q_hi[2])))  # fmt: skip
            cur_lo[i] = lo[i]
        if hi[i] < cur_hi[i] - 1e-6:
            q_lo = list(cur_lo)
            q_lo[i] = hi[i]
            pieces.append(replace(p, lo=(q_lo[0], q_lo[1], q_lo[2]),
                                  hi=(cur_hi[0], cur_hi[1], cur_hi[2])))  # fmt: skip
            cur_hi[i] = hi[i]
    return pieces


# --- Grates -------------------------------------------------------------------------------------


def grates(kiln: Kiln) -> list[GrateBars]:
    """Each grate's bars: ¾ in round, the grate's gap apart, from the mouth back."""
    us = kiln.units == "us"
    out: list[GrateBars] = []
    for b in firebox_boxes(kiln):
        g = b.box.grate
        if g is None or g.gap is None or b.trough:
            continue
        gw, gl, gap = si(g.width, "mm"), si(g.length, "mm"), si(g.gap, "mm")
        (x0, y0, _), (x1, y1, _) = b.lo, b.hi
        along = 1 if b.along_y else 0
        span = (x1 - x0) if along == 1 else (y1 - y0)
        gw = min(gw, span)
        long = min(gl, (y1 - y0) if along == 1 else (x1 - x0))
        n = max(1, math.floor((gw + gap) / (BAR + gap) + 1e-9))
        width = n * BAR + (n - 1) * gap
        mouth = b.mouth
        start = {"-y": y0, "+y": y1, "-x": x0, "+x": x1}[mouth]
        mid_run = start + long / 2 if mouth.startswith("-") else start - long / 2
        mid_u = ((x0 + x1) / 2) if along == 1 else ((y0 + y1) / 2)
        z = b.grate_z - BAR / 2
        centres: list[Vec] = []
        for i in range(n):
            u = mid_u - width / 2 + BAR / 2 + i * (BAR + gap)
            centres.append((u, mid_run, z) if along == 1 else (mid_run, u, z))
        out.append(
            GrateBars(
                f"firebox-{b.index}/grate", f"Firebox {b.index}, grate",
                f"{n} bars of ¾ in round steel, {length_text(long, us)} long, "
                f"{length_text(gap, us)} apart (Olsen p.199–200: rods ¾–1 in)",
                n, long, along, tuple(centres),
            )
        )  # fmt: skip
    return out


def grate_pieces(kiln: Kiln) -> list[Piece]:
    """The grate bars as hardware pieces, for the model."""
    from kilndesigner.hardware import Cylinder, Piece

    out: list[Piece] = []
    for g in grates(kiln):
        axis: Literal[0, 1] = 1 if g.axis == 1 else 0
        cyl = tuple(Cylinder(axis, c, BAR / 2, g.length) for c in g.centres)
        out.append(Piece(g.name, "steel", g.title, g.detail, cylinders=cyl))
    return out


def firing_bits(kiln: Kiln, b: FireboxBox) -> list[str]:
    """What the B2 fields add to a firebox's note: its mouth and inlets under the floor, its
    Roman or sloped roof, its stoke hole's sill, its coal pit and the burners firing into it."""
    us = kiln.units == "us"
    fb = b.box
    bits: list[str] = []
    if b.gas:
        bits.append("the burners' firebox: they fire into it through its mouth wall")
        n = kiln.heat.gas.burners.wanted if kiln.heat.gas is not None else None
        if n and not any(f"firebox-{b.index}/burner-port-" in o.name for o in openings(kiln)):
            bits.append(f"its {n} burner ports aren't cut, as they don't fit side by side across "
                        "its mouth wall under its top, or their size isn't known: give "
                        "burners.port, fewer burners or a wider firebox")  # fmt: skip
    if b.kiln_side == "up" and not b.trough:
        if b.mouth == "+y":
            bits.append("fed from the back of the run, its mouth and ash pit's mouth there")
        if fb.inlets_at == "spread" and fb.inlet is not None:
            bits.append(f"its {fb.inlets} inlet flues spread evenly along it, one row down its "
                        "middle")  # fmt: skip
    refused = fill_refusal(b) if fb.roof in ("roman", "sloped") and not b.trough else None
    if refused is not None:
        bits.append(f"its {fb.roof} roof refused and drawn flat, as {refused}")
    elif fb.roof == "roman" and not b.trough:
        bits.append("roofed with a Roman (semicircular) arch across its width, its crown at the "
                    "top of its height, the haunches filled with brick")  # fmt: skip
    elif fb.roof == "sloped" and not b.trough and fb.roof_slope is not None:
        bits.append(f"its roof sloping up {si(fb.roof_slope, 'degree'):g}° from the mouth to the "
                    f"chamber, {length_text(slope_drop(b), us)} lower at the mouth, the wedge "
                    "under it filled with brick")  # fmt: skip
    if fb.sill is not None and fb.stoke_hole is not None:
        bits.append(f"its stoke hole's sill {length_text(si(fb.sill, 'mm'), us)} above the "
                    f"{'grate' if fb.grate is not None else 'firebox floor'}")  # fmt: skip
    if fb.coal_pit is not None:
        p = fb.coal_pit
        depth = (f", {length_text(si(p.depth, 'mm'), us)} deep" if p.depth is not None
                 else ", its depth not given")  # fmt: skip
        bits.append(f"a coal pit outside its mouth, {length_text(si(p.width, 'mm'), us)} across "
                    f"and {length_text(si(p.length, 'mm'), us)} out{depth}, dug, not built, so no "
                    "brick is counted for it")  # fmt: skip
    return bits


def firebox_findings(kiln: Kiln) -> list[Finding]:
    """How the fireboxes are built, and what is left out."""
    boxes = firebox_boxes(kiln)
    if not boxes:
        return []
    us = kiln.units == "us"
    notes: list[str] = []
    for b in boxes:
        fb = b.box
        where = (
            f"a trough sunk in chamber {b.chamber}'s floor along its front"
            if b.trough
            else "under the floor"
            if b.kiln_side == "up"
            else f"against the {fb.position} wall"
        )
        if b.kiln_side == "up" and not b.trough and not b.along_y:
            wall = "front" if b.lo[1] + b.hi[1] < 0 else "back"
            side = "left" if b.mouth == "-x" else "right"
            where += (
                f", running across along the {wall} wall, fed from the {side}, its inlet flue "
                "at its far end against the other side wall (Olsen p.204, Fig 5-37)"
            )
        if fb.lining is not None:
            where += ", built of its own lining: " + " + ".join(
                f"{length_text(si(x.thickness, 'mm'), us)} {x.material}" for x in fb.lining
            )
        if fb.position in DIAGONAL:
            wall = fb.position.split("-")[0]
            where = (
                f"on the {fb.position} diagonal, drawn against the {wall} wall with its middle on "
                "the diagonal and running out square to that wall, not turned to it"
            )
        bits = [f"Firebox {b.index}, {where}"]
        bits += firing_bits(kiln, b)
        if fb.height is None:
            bits.append(f"drawn {length_text(si(fb.width, 'mm'), us)} tall, as wide as it is, as "
                        "its height isn't given")  # fmt: skip
        if b.kiln_side == "up" and not b.trough and fb.inlet is None:
            bits.append("no inlet flue size is given, so the floor over it is left solid: give "
                        "the firebox an inlet")  # fmt: skip
        if not inlets_fit(b):
            bits.append(f"its {fb.inlets} inlet flues don't fit side by side across it, so one "
                        "opening its whole width is cut")  # fmt: skip
        refused = corbel_refusal(kiln, b)
        if refused is not None:
            bits.append(f"its corbel roof refused and drawn flat, as {refused}")
        elif fb.roof == "corbel":
            bits.append("roofed with a corbel, its courses stepped in over the top of its height")
        if fb.grate is not None and fb.grate.gap is None:
            bits.append("its grate's bar spacing isn't given, so no bars are drawn or listed")
        if fb.grate is not None:
            ash = grate_heights(fb)[1]
            said = []
            if fb.ash_pit is None:
                said.append(f"its ash pit {length_text(ash, us)} deep, as deep as the space "
                            "above the grate (Olsen's grate at the vertical midpoint, "
                            "p.199–200)")  # fmt: skip
            if fb.step is None and b.kiln_side != "up":
                said.append("its grate level with the chamber floor, as no step is given")
            if said:
                bits.append("drawn with " + " and ".join(said))
        notes.append(", ".join(bits))
    message = (
        "Fireboxes are built of the kiln's own layers, the walls' round their sides and over "
        "their roofs, the floor's under them, unless the design gives one its own lining "
        "(firebox.lining, where the book builds it of other brick). "
        "Against a wall, the grate sits its step below the chamber floor, so smouldering coals "
        "fall into the front stacking (p.188), and the inlet flues are cut at the floor's level "
        "in the wall between; below the kiln's floor the firebox has walls of its own. Stoke "
        "holes are cut with their foot at the grate (p.188), and ash pits are left open at the "
        "mouth (p.188). The roofs are drawn of the walls' layers laid flat: span a flat one with "
        "an arch, bricks or kiln shelves as Olsen does (p.145), or give it a corbel roof. "
        + "; ".join(notes)
        + "."
    )
    return [Finding(level="info", message=message, reference=FIREBOX_SOURCE),
            *grate_findings(kiln, boxes)]  # fmt: skip


def grate_sheets(kiln: Kiln, b: FireboxBox) -> list[Sheet]:
    """The one thing a grate firebox against a wall must do whatever it is fired for: rise above
    the chamber floor, so its flame has a way in. Its heights otherwise are the builder's choice
    and are reported, not judged (grate_findings)."""
    if b.kiln_side == "up" or b.trough:
        return []
    fh, _, step = grate_heights(b.box)
    given = "the design: the firebox"
    s = Sheet(f"firebox.reaches-floor.{b.index}",
              f"Firebox {b.index} rises above the chamber floor",
              reference=FIREBOX_SOURCE)  # fmt: skip
    s.given("a", "space above the grate", Q_(fh, "mm").to("in"), "in", source=given)
    s.given("e", "grate to chamber floor", Q_(step, "mm").to("in"), "in", source=given)
    s.require("a", ">", "e")
    s.lever("a", Q_(1, "in"), Q_(60, "in"))
    return [s]


def grate_findings(kiln: Kiln, boxes: list[FireboxBox]) -> list[Finding]:
    """Each grate firebox's heights, with what Olsen gives for each way of firing. A wood or coal
    firebox is built for the effect wanted, so these are options to weigh, not limits: the most
    heat from a high grate with the most air under it (his fast-fire kilns), an even burn from the
    grate at the midpoint, or ash carried up round the ware for ash glazing and flashing, the
    firebox part of the first chamber (the user, a kiln builder, 2026-10-30)."""
    us = kiln.units == "us"
    ft3 = chamber_shape(kiln).volume / si(Q_(1, "ft**3"), "m**3")
    out: list[Finding] = []
    for b in boxes:
        if b.box.grate is None:
            continue
        fh, ash, step = grate_heights(b.box)
        for sheet in grate_sheets(kiln, b):
            if (check := sheet.check()).status != "pass":
                out.append(Finding.failed(check, (
                    f"Firebox {b.index} is {length_text(fh, us)} tall above its grate, which is "
                    f"{length_text(step, us)} below the chamber floor, so it doesn't reach the "
                    "floor and its flame has no way into the chamber: make it taller or the step "
                    "less.")))  # fmt: skip
        share = ash / (ash + fh) if ash + fh > 0 else 0.0
        where = (
            f", the grate {length_text(step, us)} below the chamber floor"
            if b.kiln_side != "up" and not b.trough
            else ""
        )
        band = (
            f" This kiln is {ft3:.0f} ft³, inside the 30–100 ft³ for which Olsen gives 12–18 in "
            "below the grate and the same above (p.199)."
            if 30 <= ft3 <= 100
            else f" This kiln is {ft3:.0f} ft³; Olsen's 12–18 in below and above is for "
            "30–100 ft³ kilns (p.199), and the shortest he gives is 12½ in with the grate at "
            "6–7 in, on a 12–16 ft³ fast-fire kiln."
        )
        out.append(Finding(level="info", reference=GRATE_HEIGHT_SOURCE, message=(
            f"Firebox {b.index}: {length_text(fh, us)} above the grate and an ash pit "
            f"{length_text(ash, us)} below it ({share:.0%} of its height below the grate){where}. "
            "How high to set the grate depends on the firing wanted. Olsen sets it at the "
            "vertical midpoint (Fig. 8-2, p.199–200; the Breda kiln's equal volumes above and "
            "below, p.167); for the most heat his fast-fire kilns put more than half below, for "
            "the most air under the coals (p.140, p.204); a grate set too low chokes the coals "
            "(p.199). A 9–12 in rise from the grate to the chamber floor drops smouldering coals "
            "into the front stacking (p.188), and Fig. 7-3 steps up 12–15 in (p.179). Kilns "
            "fired for ash glazing and flashing make the firebox part of the first chamber, so "
            "the ash rides up round the pots: a step of 0 in, the default." + band
        )))  # fmt: skip
    return out


def model_holes(kiln: Kiln) -> list[tuple[Vec, Vec, object]]:
    """The fireboxes' openings as solids, to cut the model's curved parts."""
    from kilndesigner.geometry import _box, _cylinder  # pyright: ignore[reportPrivateUsage]

    out: list[tuple[Vec, Vec, object]] = []
    for o in openings(kiln):
        if any(q - p < 1e-6 for p, q in zip(o.lo, o.hi, strict=True)):
            continue
        if o.round:
            centre = tuple((p + q) / 2 for p, q in zip(o.lo, o.hi, strict=True))
            across = [o.hi[i] - o.lo[i] for i in range(3) if i != o.axis]
            solid = _cylinder(o.axis, centre, min(across) / 2, o.hi[o.axis] - o.lo[o.axis])  # type: ignore[arg-type]
        else:
            solid = _box(o.lo, o.hi)
        out.append((o.lo, o.hi, solid))
    return out


__all__ = [
    "FireboxBox",
    "GrateBars",
    "carve",
    "firebox_boxes",
    "firebox_findings",
    "firebox_parts",
    "grate_pieces",
    "grates",
    "model_holes",
    "openings",
]
