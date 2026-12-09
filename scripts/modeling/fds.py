"""A kiln's gas as a fluid: cases for NIST's Fire Dynamics Simulator, and its answers read back.

FDS (pages.nist.gov/fds-smv; public domain) solves the low-speed flow of hot gas with its
buoyancy, the mixing-limited burning of a fuel in it, the gas's and the soot's radiation, and
the heat to every face, on a rectilinear grid. It is the open solver made for a fire in a room
with openings, which is what a kiln on its own draft is. It is run in a container built from
NIST's own Linux bundle; nothing of it is in the engine. The steps, and what it has been
checked for here: docs/research/fluid-dynamics.md.

    uv.exe run python scripts/modeling/fds.py case <design.yaml> <name> [cells=1.5x3x1.5]
        [air=1.2 | at=<ware °C> [firing=held|open]] [inlets=open|held|<share open>]
        [damper=<share open>] [soot=0] [seconds=10] [radiation=gray|wsgg]
        [seed=<whole number>] [solver=fft|uglmat]
    wsl -d Debian --cd <repo> -- bash scripts/modeling/fds-image/run.sh <processes> <name>...
    uv.exe run python scripts/modeling/fds.py read <name> [share]
    uv.exe run python scripts/modeling/fds.py series <name> [measurement ...]
    uv.exe run --with fdsreader python scripts/modeling/fds.py picture <name>

``case`` writes scratch/fds/<name>/<name>.fds and, beside it, what the project's own heat
model (``resolved.stoked``, ``resolved.chimney``) says of the same state. The kiln is held as
that model has it: the brick's hot faces and the ware at one temperature, the chimney's faces
at the temperatures the model gives them, and wood gas let off the firebox floor at the rate
the model burns. The ware is the design's own pieces standing apart, each cut as a square
post as wide as the round piece, so the gas goes between them as well as beside and over them
(a setting is not a block: the owner, 2026-12-07). FDS then finds what the model takes from a
handbook or cannot see at all: the air the kiln draws through its real openings, where the
gas is hot and where it is not, how much of it goes through the setting, and the heat to
each face.

The state is either the model settled at the rated temperature at an air ratio (``air=``), or
a point in the design's own firing, the first minute with the ware at or past ``at=`` °C: a
small fire and a cold chimney early, the reducing fire late. At a point in the firing the
stoker is holding air back. ``inlets=held`` (the choice with ``at=``) does the same: the
inlets are shut to the room and the 1-D model's air is blown in over their area, so the two
models have the same fire and FDS answers for the gas's temperatures and the heat kept; its
firebox pressure is the drop the stoker's hold has to make. ``inlets=open`` (the choice with
``air=``) leaves every inlet open to the room and FDS finds the air: at a point in the firing
that is several times the fire's need, and it is set beside the model's figure for the same
thing.

A slow start is made three ways, all of them used (the owner, 2026-12-06): a small fire with
everything open (``firing=open``: the 1-D model's firing held by the wood alone, which burns
more of it, and the inlets open), the inlets part shut, and a damper part shut. The last two
are cut as they are built: ``inlets=0.1`` leaves a tenth of the inlets' area open, the ones
nearest the middle first; ``damper=0.1`` lays a slab over the chimney's top with a slot a
tenth of the flue's width. FDS then finds the air through what is left, and it is set beside
the air the 1-D model's fire takes. ``inlets=held`` is none of the three: it is the 1-D
model's air without saying how it is held. A case prints how long the chamber's gas takes
to change at the 1-D model's flow: give ``seconds`` two or three times that, or the run reads
its own starting state.

``cells`` are the cells' sizes across, along and up, in inches (one number for cubes); a
trailing ``r`` halves them across and up in the two end slabs, where the inlets, the exits and
the turn into the chimney are. Openings are snapped to whole cells before they are written,
and the areas cut are printed beside the kiln's own. ``read`` averages the run's last
``share`` (half, unless given) and sets FDS beside the 1-D model. Only a groundhog is written
so far.

``seed`` changes the noise FDS starts the flow with: the same case run with two seeds says
how far any number moves by chance. ``solver=uglmat`` takes FDS's pressure solver that is
exact where meshes meet and at solid faces, in place of the one it iterates.
"""

from __future__ import annotations

import csv
import importlib
import itertools
import json
import math
import sys
from pathlib import Path
from typing import Any

from kilndesigner.resolved import build
from kilndesigner.resolved import groundhog_heat as heat
from kilndesigner.resolved.groundhog import GroundhogKiln, HogGeometry

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "scratch" / "fds"
IN = 0.0254
KELVIN = 273.15
PRESSURE = 101325.0  # Pa, FDS's own room pressure
R_AIR = 287.05  # J/(kg K), dry air's gas constant
# The space modelled round the kiln (in): its sides and ends, and over the chimney's top
BESIDE, FRONT, BEHIND, OVER = 1.5, 21.0, 7.5, 18.0
FINE_TO = 36.0  # in above the ware floor: the refined boxes' top, over the vault
FINE_ENDS = 36.0  # in: each refined end slab's length
SHOWN = ("air in", "gas out of the chamber", "T exits", "burned in the kiln", "p chimney foot")
# The pressure solver: FDS's own choice (FFT, mesh by mesh, iterated to a tolerance at mesh and
# solid boundaries) or UGLMAT, exact at both (FDS User's Guide; docs/research/fds-practice.md)
SOLVERS = {"fft": "", "uglmat": "UGLMAT"}


def snap(low: float, size: float, step: float) -> tuple[float, float]:
    """An opening's two edges on the grid's lines: its low edge to the nearest line, its size
    to the nearest whole number of cells (at least one)."""
    start = round(low / step) * step
    return start, start + max(1, round(size / step)) * step


def centred(middle: float, size: float, step: float) -> tuple[float, float]:
    """The two edges, on the grid's lines, of something placed across the kiln by its middle:
    a whole number of cells wide (at least one), its middle moved to the nearest place a
    width of that many cells can stand, a tie going outward. Two openings the same distance
    each side of the centre line are then cut the same distance each side, which rounding
    each one's low edge does not do (a tie went to the even cell: found 2026-12-08, when a
    mirrored kiln's exits came out a cell from the mirror)."""
    cells = max(1, round(size / step))
    odd = 0.5 if cells % 2 else 0.0  # an odd width's middle is a cell's middle, not a line
    # A hair more than a half, so a tie goes outward whatever the last digit of a division is
    at = math.floor(abs(middle) / step - odd + 0.5 + 1e-9)
    place = math.copysign((at + odd) * step, middle)
    return place - cells * step / 2, place + cells * step / 2


class Case:
    """An FDS input file being written, its sizes given in inches."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.cells = 0

    @staticmethod
    def xb(box: tuple[float, ...]) -> str:
        return ",".join(f"{v * IN:.5f}" for v in box)

    def add(self, line: str) -> None:
        self.lines.append(line)

    def obst(self, box: tuple[float, ...], surf: str | tuple[str, ...]) -> None:
        """A block; one surface for all its faces, or six: x low, x high, y, y, z, z."""
        if isinstance(surf, str):
            self.add(f"&OBST XB={self.xb(box)}, SURF_ID='{surf}' /")
        else:
            six = ",".join(f"'{s}'" for s in surf)
            self.add(f"&OBST XB={self.xb(box)}, SURF_ID6={six} /")

    def hole(self, box: tuple[float, ...]) -> None:
        self.add(f"&HOLE XB={self.xb(box)} /")

    def devc(self, ident: str, box: tuple[float, ...], rest: str) -> None:
        self.add(f"&DEVC ID='{ident}', XB={self.xb(box)}, {rest} /")

    def mesh(self, box: tuple[float, ...], sizes: tuple[float, float, float], process: int) -> None:
        i, j, k = (round((box[2 * n + 1] - box[2 * n]) / sizes[n]) for n in range(3))
        self.cells += i * j * k
        self.add(f"&MESH IJK={i},{j},{k}, XB={self.xb(box)}, MPI_PROCESS={process} /")


def one_d(
    kiln: GroundhogKiln, air_ratio: float, at: float | None, open_up: bool = False
) -> dict[str, Any]:
    """The 1-D model's state a case is held at.

    ``at`` None: settled at the rated temperature, the chimney warmed through, nothing held
    back and the wood keeping pace with the air at ``air_ratio``. ``at`` a ware temperature
    (°C): the first minute at or past it in the design's own firing (its rate of climb, its
    air ratios), the chimney's brick as warm as that firing has left it. There the stoker
    holds air back, which an FDS case with every inlet open does not: FDS's air is to be set
    beside ``open_air_kg_s``, what the 1-D model says the chimney would draw at that minute's
    gas temperatures with nothing held back. ``open_up``: the firing held by the wood alone,
    everything open while the fire is clear (``stoked.fire``), where the fire takes nearly
    all of that air."""
    burning = heat.stoker(kiln)
    if at is None:
        rating = kiln.rating.temperature.kelvin()
        path = heat.gas_path(kiln, rating, air_ratio)
        drawn = heat.settled(kiln, rating, air_ratio)
        return {
            "state": f"settled at the rating, air ratio {air_ratio:g}",
            "hours": None,
            "air_ratio": air_ratio,
            "ware_K": rating,
            "shell_K": heat.steady_loss(kiln, rating).parts["vault"].surface,
            "fuel_kg_s": path.fuel,
            "air_kg_s": path.air,
            "open_air_kg_s": path.air,
            "gas_K": path.gas_temperature,
            "stack_K": list(drawn.rise.gas),
            "stack_faces_K": list(drawn.rise.faces),
            "top_K": path.top,
            "heat_W": path.heat,
            "kept_W": path.kept,
            "to_chimney_W": drawn.rise.given,
            "lift_Pa": path.lift,
        }
    firing = heat.fire(kiln, paced=True, open_up=open_up)
    index = next(
        (i for i, s in enumerate(firing.stokes) if s.chamber >= at + KELVIN),
        len(firing.stokes) - 1,
    )
    stoke = firing.stokes[index]
    prod = burning.products(stoke.air_ratio)
    given = stoke.fuel * prod.mass * (prod.h(stoke.gas) - prod.h(stoke.top))
    return {
        "state": f"{stoke.time / 3600:.1f} h into the design's firing"
        f"{' with everything open' if open_up else ''}, the ware at "
        f"{stoke.chamber - KELVIN:.0f} C",
        "hours": stoke.time / 3600,
        "air_ratio": stoke.air_ratio,
        "ware_K": stoke.chamber,
        "shell_K": firing.points[index + 1].surface,
        "fuel_kg_s": stoke.fuel,
        "air_kg_s": stoke.air,
        "open_air_kg_s": stoke.most_air,
        "gas_K": stoke.gas,
        "stack_K": list(stoke.pieces),
        "stack_faces_K": list(stoke.faces),
        "top_K": stoke.top,
        "heat_W": stoke.heat,
        "kept_W": stoke.kept,
        "to_chimney_W": given,
        "lift_Pa": stoke.lift,
    }


def write_case(
    design: Path,
    name: str,
    *,
    cells: str = "1.5x3x1.5",
    air_ratio: float = 1.2,
    at: float | None = None,
    soot: float = 0.0,
    seconds: float = 10.0,
    radiation: str = "gray",
    inlets: str | None = None,
    damper: float = 1.0,
    open_up: bool = False,
    seed: int | None = None,
    solver: str = "fft",
    out: Path = CASES,
) -> dict[str, Any]:
    """Write the case and the 1-D model's state beside it; return that state."""
    if solver not in SOLVERS:
        raise ValueError(f"solver {solver!r}: one of {', '.join(SOLVERS)}")
    kiln = build.load(design)
    if not isinstance(kiln, GroundhogKiln):
        raise ValueError(f"{design.name}: an FDS case is written for a groundhog only so far")
    if radiation not in ("gray", "wsgg"):
        raise ValueError(f"radiation {radiation!r}: FDS's gray gas ('gray') or its 'wsgg'")
    inlets = inlets or ("open" if at is None or open_up else "held")
    try:
        bricked = None if inlets in ("open", "held") else float(inlets)
    except ValueError:
        bricked = 0.0
    if bricked is not None and not 0 < bricked < 1:
        raise ValueError(
            f"inlets {inlets!r}: 'open' to the room, 'held' to the 1-D model's air, or the "
            "share of their area left open (over 0, under 1)"
        )
    if not 0 < damper <= 1:
        raise ValueError(f"damper {damper:g}: the share of the flue's top left open, to 1")
    refined = cells.endswith("r")
    cx, cy, cz = (float(v) for v in (cells.rstrip("r").split("x") * 3)[:3])
    g = HogGeometry.of(kiln)
    held = one_d(kiln, air_ratio, at, open_up)
    rating = float(held["ware_K"])
    ambient = kiln.site.ambient.kelvin()
    burning = heat.stoker(kiln)
    shell = float(held["shell_K"])
    water = kiln.fire.moisture.number() / (1 - kiln.fire.moisture.number())
    eps = kiln.shell.brick_emissivity.number()

    # The layout in inches: the ware floor's top at z 0, the front wall's inside at y 0
    half = g.width / IN / 2
    end, firebox, long = g.end / IN, g.firebox / IN, (g.firebox + g.length) / IN
    # The vault's outside at its crown, on a grid line (its ring and the course over it need
    # not make whole cells); the stone banked at the sides is outside the gas and left out
    crown, top = g.crown / IN, round((g.crown + g.vault) / IN / cz) * cz
    flue, wall, high = g.chimney_depth / IN, g.chimney_wall / IN, g.chimney_height / IN
    outer = half + g.pit_wall / IN
    back = long + end  # the flue's front
    z0 = -g.step / IN
    x0, x1 = -outer - BESIDE, outer + BESIDE
    y0, y1 = -end - FRONT, back + flue + wall + BEHIND
    z1 = high + OVER
    for low, up, step in ((x0, x1, cx), (y0, y1, cy), (z0, z1, cz)):
        if abs((up - low) / step - round((up - low) / step)) > 1e-9:
            raise ValueError(f"cells of {step:g} in don't divide the {up - low:g} in modelled")

    case = Case()
    case.add(f"&HEAD CHID='{name}', TITLE='{kiln.name.replace(chr(39), '')}' /")
    case.add(f"&TIME T_END={seconds:g} /")
    # FDS starts every run with a little noise in the flow; another seed is another run of
    # the same case, and the two set a size on what the noise alone does
    noise = "" if seed is None else f", RND_SEED={seed}"
    case.add(f"&MISC TMPA={ambient - KELVIN:.2f}{noise} /")
    if SOLVERS[solver]:
        case.add(f"&PRES SOLVER='{SOLVERS[solver]}' /")
    case.add(
        "&DUMP DT_DEVC=0.25, DT_HRR=0.25, DT_SLCF=1.0, DT_BNDF=1.0E6, SMOKE3D=F, MASS_FILE=F /"
    )
    whole, fine = (cx, cy, cz), (cx / 2, cy, cz / 2)
    if refined:
        middle = (y0 + y1) / 2
        case.mesh((x0, x1, y0, y0 + FINE_ENDS, z0, FINE_TO), fine, 0)
        case.mesh((x0, x1, y0, y0 + FINE_ENDS, FINE_TO, z1), whole, 0)
        case.mesh((x0, x1, y0 + FINE_ENDS, middle, z0, z1), whole, 1)
        case.mesh((x0, x1, middle, y1 - FINE_ENDS, z0, z1), whole, 2)
        case.mesh((x0, x1, y1 - FINE_ENDS, y1, z0, FINE_TO), fine, 3)
        case.mesh((x0, x1, y1 - FINE_ENDS, y1, FINE_TO, z1), whole, 3)
    else:
        span = (y1 - y0) / 4
        for i in range(4):
            case.mesh((x0, x1, y0 + i * span, y0 + (i + 1) * span, z0, z1), whole, i)
    for side in ("XMIN", "XMAX", "YMIN", "YMAX", "ZMAX"):
        case.add(f"&VENT MB='{side}', SURF_ID='OPEN' /")

    # The fuel: the project's wood surrogate CH1.43O0.66 with the wood's water in it as vapour
    # (it adds H and O and needs no more air); its heat the wood's net as fired, per kg of
    # the wet gas
    moles = water * (12.011 + 1.43 * 1.008 + 0.66 * 15.999) / 18.015
    case.add(f"&SPEC ID='WOOD GAS', FORMULA='CH{1.43 + 2 * moles:.4f}O{0.66 + moles:.4f}' /")
    case.add(
        "&REAC FUEL='WOOD GAS', "
        f"HEAT_OF_COMBUSTION={burning.heat_of_fuel / 1000 / (1 + water):.1f}, "
        f"SOOT_YIELD={soot:g}, CO_YIELD=0., RADIATIVE_FRACTION=0. /"
    )
    case.add("&RADI PATH_LENGTH=0.5 /" if radiation == "gray" else "&RADI WSGG_MODEL=T /")
    hot = rating - KELVIN
    case.add(f"&SURF ID='HOT', TMP_FRONT={hot:.1f}, EMISSIVITY={eps}, COLOR='ORANGE' /")
    case.add(f"&SURF ID='WARE', TMP_FRONT={hot:.1f}, EMISSIVITY={eps}, COLOR='GOLDENROD' /")
    case.add(
        f"&SURF ID='SHELL', TMP_FRONT={shell - KELVIN:.1f}, EMISSIVITY={eps}, COLOR='FIREBRICK' /"
    )
    faces: list[float] = held["stack_faces_K"]
    fuel = float(held["fuel_kg_s"])
    for i, face in enumerate(faces):
        case.add(f"&SURF ID='STACK{i + 1}', TMP_FRONT={face - KELVIN:.1f}, EMISSIVITY={eps} /")
    floor = g.width * g.firebox
    # The firebox floor lets the wood gas off cold and takes no heat itself: the fuel comes in
    # at the room's temperature, as the 1-D model's does
    case.add(
        "&SURF ID='FIRE', SPEC_ID(1)='WOOD GAS', "
        f"MASS_FLUX(1)={fuel * (1 + water) / floor:.6f}, EMISSIVITY=0., "
        "HEAT_TRANSFER_COEFFICIENT=0., COLOR='RED' /"
    )
    case.add(f"&VENT XB={case.xb((-half, half, 0, firebox, z0, z0))}, SURF_ID='FIRE' /")

    # The side walls, the kiln's whole length; then the vault in steps, a column of cells at
    # a time, with the end walls under it
    ends = (-end, long + end)
    case.obst((-outer, -half, *ends, z0, top), ("SHELL", "HOT", "SHELL", "SHELL", "HOT", "SHELL"))
    case.obst((half, outer, *ends, z0, top), ("HOT", "SHELL", "SHELL", "SHELL", "HOT", "SHELL"))
    for i in range(round(2 * half / cx)):
        xa = -half + i * cx
        mid = xa + cx / 2
        under = round(math.sqrt(max(half**2 - mid**2, 0.0)) * crown / half / cz) * cz
        roof = ("HOT", "HOT", "SHELL", "HOT", "HOT", "SHELL")
        case.obst((xa, xa + cx, *ends, under, top), roof)
        front = ("SHELL", "SHELL", "SHELL", "HOT", "HOT", "HOT")
        case.obst((xa, xa + cx, -end, 0, z0, under), front)
        case.obst((xa, xa + cx, long, long + end, z0, under), "HOT")
    case.obst((-half, half, firebox, long, z0, 0), "HOT")  # the riser and the fill behind it
    # The setting: each piece a square post as wide as the round piece, on the grid's lines,
    # so the gas has the model's gaps to go through (a square shows 4/π of a round one's side)
    # Each piece of a row stands to its own height, the design's room under the vault left
    # over it; ``tall`` is the tallest
    heights = [max(cz, snap(0.0, h / IN, cz)[1]) for h in g.setting_heights]
    tall = max(heights)
    wide = g.setting_piece / IN
    posts = [
        (*centred(x / IN, wide, cx), *snap(y / IN - wide / 2, wide, cy))
        for x, y in g.setting_places
    ]
    tops = [heights[i % g.setting_across] for i in range(len(posts))]
    for post, top_z in zip(posts, tops, strict=True):
        case.obst((*post, 0, top_z), "WARE")
    lanes = sorted({(xa, xz) for xa, xz, _, _ in posts})
    ranks = sorted({(ya, yz) for _, _, ya, yz in posts})
    gaps = [
        min((b[0] - a[1] for a, b in itertools.pairwise(group)), default=math.inf)
        for group in (lanes, ranks)
    ]
    if min(gaps) <= 0:
        raise ValueError(
            f"cells of {cx:g} by {cy:g} in close the setting's gaps "
            f"({g.setting_gaps[0] / IN:.1f} in in a row, {g.setting_gaps[1] / IN:.1f} between rows)"
        )
    ware_faces = sum(
        2 * ((xz - xa) + (yz - ya)) * top_z + (xz - xa) * (yz - ya)
        for (xa, xz, ya, yz), top_z in zip(posts, tops, strict=True)
    )
    ih = snap(0.0, g.inlet_height / IN, cz)[1]
    eh = snap(0.0, g.exit_height / IN, cz)[1]
    cut = [centred(x / IN, g.inlet_width / IN, cx) for x in (*g.door_inlets, *g.wall_inlets)]
    inlet_area = sum(xz - xa for xa, xz in cut) * ih
    exits = 0.0
    if inlets == "open":
        for xa, xz in cut:
            case.hole((xa, xz, -end - cy / 2, cy / 2, z0, z0 + ih))
    elif bricked is not None:
        # The stoker's bricks: the inlets nearest the middle left open, whole ones first and
        # then one part way up from its sill, to the share of the area asked for (a choice
        # of this tool's: no source says which a stoker shuts first)
        rows = round(ih / cz)
        left = max(1, round(bricked * rows * len(cut)))
        inlet_area = 0.0
        for xa, xz in sorted(cut, key=lambda edges: abs(edges[0] + edges[1])):
            up = min(left, rows) * cz
            if up > 0:
                case.hole((xa, xz, -end - cy / 2, cy / 2, z0, z0 + up))
                inlet_area += (xz - xa) * up
            left -= min(left, rows)
    else:
        # The stoker's hold on the air, as its result: the inlets shut to the room and the
        # 1-D model's air blown in over their whole area at the room's temperature. The face
        # it comes through takes no radiation: left black and cold it drew 50 kW off the
        # brick at cone 10, which a bricked-up inlet doesn't and the 1-D model hasn't
        speed = float(held["air_kg_s"]) / (PRESSURE / (R_AIR * ambient)) / (inlet_area * IN**2)
        case.add(
            f"&SURF ID='AIR', VEL={-speed:.5f}, TMP_FRONT={ambient - KELVIN:.2f}, "
            "EMISSIVITY=0., COLOR='BLUE' /"
        )
        for xa, xz in cut:
            case.add(f"&VENT XB={case.xb((xa, xz, 0, 0, z0, z0 + ih))}, SURF_ID='AIR' /")
    for x in g.exit_places:
        xa, xz = centred(x / IN, g.exit_width / IN, cx)
        exits += (xz - xa) * eh
        case.hole((xa, xz, long - cy / 2, long + end + cy / 2, 0, eh))
    # The chimney: its base, then its walls in the 1-D model's pieces
    deep = back + flue + wall
    case.obst(
        (-outer, outer, back, deep, z0, 0), ("SHELL", "SHELL", "SHELL", "SHELL", "SHELL", "STACK1")
    )
    for i in range(len(faces)):
        za, zb = i * high / len(faces), (i + 1) * high / len(faces)
        s, o = f"STACK{i + 1}", "SHELL"
        case.obst((-outer, -half, back, deep, za, zb), (o, s, o, o, o, o))
        case.obst((half, outer, back, deep, za, zb), (s, o, o, o, o, o))
        case.obst((-half, half, back + flue, deep, za, zb), (o, o, s, o, o, o))
        if zb > top:  # its own front wall, above the vault
            case.obst((-outer, outer, back - wall, back, max(za, top), zb), (o, o, o, s, o, o))
    flue_top = 2 * half * flue
    if damper < 1:
        # A slab laid over the chimney's top, shut from both sides to leave a slot in the
        # middle across the flue's whole depth (this tool's choice of damper)
        slot = max(1, round(damper * half / cx)) * cx
        for xa, xz in ((-outer, -slot), (slot, outer)):
            case.obst((xa, xz, back - wall, deep, high, high + cz), "SHELL")
        flue_top = 2 * slot * flue
    # The kiln starts full of hot gas, so the draft is there from the first second
    gas_c = float(held["gas_K"]) - KELVIN
    case.add(f"&INIT XB={case.xb((-half, half, 0, long, z0, crown))}, TEMPERATURE={gas_c:.0f} /")
    case.add(
        f"&INIT XB={case.xb((-half, half, back, back + flue, 0, high))}, TEMPERATURE={gas_c:.0f} /"
    )

    area = "SPATIAL_STATISTIC='AREA INTEGRAL'"
    mean = "QUANTITY='TEMPERATURE', SPATIAL_STATISTIC='MEAN'"
    surface = "SPATIAL_STATISTIC='SURFACE INTEGRAL'"
    inlet = (-half, half, -end / 2, -end / 2, z0, z0 + ih)
    leaving = (-half, half, long + end / 2, long + end / 2, 0, eh)
    topped = (-half, half, back, back + flue, high - cz, high - cz)
    case.devc("air in", inlet, f"QUANTITY='MASS FLUX Y', {area}")
    case.devc("gas out of the chamber", leaving, f"QUANTITY='MASS FLUX Y', {area}")
    case.devc("gas out of the top", topped, f"QUANTITY='MASS FLUX Z', {area}")
    # Whether the flue runs full: the gas going down through its top and through its middle
    down = f"QUANTITY='MASS FLUX Z', {area}, QUANTITY_RANGE(2)=0."
    halfway = round(high / 2 / cz) * cz
    case.devc("gas down at the top", topped, down)
    case.devc("gas down halfway up", (-half, half, back, back + flue, halfway, halfway), down)
    case.devc("heat out of the chamber", leaving, f"QUANTITY='ENTHALPY FLUX Y', {area}")
    case.devc("heat out of the top", topped, f"QUANTITY='ENTHALPY FLUX Z', {area}")
    case.devc("T firebox", (-half, half, 0, firebox, z0, crown), mean)
    case.devc("T chamber", (-half, half, firebox, long, 0, crown), mean)
    case.devc("T exits", (-half, half, long, long + end, 0, eh), mean)
    for i in range(len(faces)):
        za, zb = i * high / len(faces), (i + 1) * high / len(faces)
        case.devc(f"T chimney {i + 1}", (-half, half, back, back + flue, za, zb), mean)
        case.devc(
            f"heat to chimney {i + 1}",
            (-half - 1, half + 1, back - 1, back + flue + 1, -1, high + 1),
            f"QUANTITY='TOTAL HEAT FLUX', SURF_ID='STACK{i + 1}', {surface}",
        )
    middle_y = firebox + (long - firebox) / 2
    for where, (ya, yb) in (("front", (firebox, middle_y)), ("back", (middle_y, long))):
        case.devc(f"T {where} low", (-half, half, ya, yb, 0, 12), mean)
        case.devc(f"T {where} crown", (-half, half, ya, yb, 18, crown), mean)
        case.devc(
            f"heat to ware {where}",
            (-half, half, ya, yb, -1, crown),
            f"QUANTITY='TOTAL HEAT FLUX', SURF_ID='WARE', {surface}",
        )
    # Which pieces take the heat: each row's from the front, each file's from the left. Half a
    # cell round a row takes in its own faces and none of the next row's
    ware = f"QUANTITY='TOTAL HEAT FLUX', SURF_ID='WARE', {surface}"
    for i, (ya, yz) in enumerate(ranks):
        case.devc(
            f"heat to ware row {i + 1}", (-half, half, ya - cy / 2, yz + cy / 2, -1, crown), ware
        )
    for i, (xa, xz) in enumerate(lanes):
        case.devc(
            f"heat to ware file {i + 1}", (xa - cx / 2, xz + cx / 2, 0, long, -1, crown), ware
        )
    # Where the gas goes at the middle row: between its pieces, beside them, and over them
    ya, yz = ranks[len(ranks) // 2]
    row = round((ya + yz) / 2 / cy) * cy
    edge = lanes[-1][1]
    for where, (xa, xz, za, zb) in (
        ("between the pieces", (-edge, edge, 0, tall)),
        # FDS takes no comma in a device's name
        ("beside the setting on the left", (-half, -edge, 0, tall)),
        ("beside the setting on the right", (edge, half, 0, tall)),
        ("over the setting", (-half, half, tall, crown)),
    ):
        case.devc(f"gas {where}", (xa, xz, row, row, za, zb), f"QUANTITY='MASS FLUX Y', {area}")
    # The same for pieces of more than one height, where the tallest piece's top divides
    # nothing: over each file from its own top (its strip reaching half way to its
    # neighbours), and in each lane between two files up to the lower one's top. Of a lane
    # between unequal files, the half beside the taller one above the lower one's top is in
    # neither
    mids = [round((lanes[i][1] + lanes[i + 1][0]) / 2 / cx) * cx for i in range(len(lanes) - 1)]
    bounds = [-edge, *mids, edge]
    for i, top in enumerate(heights):
        strip = (bounds[i], bounds[i + 1], row, row, top, crown)
        case.devc(f"gas over file {i + 1}", strip, f"QUANTITY='MASS FLUX Y', {area}")
    for i in range(len(lanes) - 1):
        lane = (lanes[i][1], lanes[i + 1][0], row, row, 0, min(heights[i], heights[i + 1]))
        between = f"gas between files {i + 1} and {i + 2}"
        case.devc(between, lane, f"QUANTITY='MASS FLUX Y', {area}")
    inside = (-half - 1, half + 1, -1, long + 1, z0 - 1, crown + 1)
    for what in ("TOTAL", "RADIATIVE", "CONVECTIVE"):
        case.devc(
            f"{what.lower()} heat to brick",
            inside,
            f"QUANTITY='{what} HEAT FLUX', SURF_ID='HOT', {surface}",
        )
    burn = "QUANTITY='HRRPUV', SPATIAL_STATISTIC='VOLUME INTEGRAL'"
    case.devc("burned in the kiln", (-half, half, 0, long, z0, crown), burn)
    case.devc("burned in the chimney", (-half, half, long, back + flue, 0, high), burn)
    case.devc(
        "O2 at the exits",
        (-half, half, long, long + end, 0, eh),
        "QUANTITY='VOLUME FRACTION', SPEC_ID='OXYGEN', SPATIAL_STATISTIC='MEAN'",
    )
    # Pressures against the still room's at the same height. The one under the chimney's top
    # is taken to one side, under a damper's slab where there is one: the drop it makes
    for ident, x, y, z in (
        ("p firebox", 0.0, firebox / 2, z0 + ih / 2),
        ("p chimney foot", 0.0, back + flue / 2, eh / 2),
        ("p under the top", half / 2, back + flue / 2, high - cz / 2),
    ):
        point = ",".join(f"{v * IN:.5f}" for v in (x, y, z))
        case.add(f"&DEVC ID='{ident}', XYZ={point}, QUANTITY='PRESSURE' /")
    # What the setting's rows cost: the section's mean pressure a cell before the first row
    # and a cell behind the last
    for ident, ya in (("before", ranks[0][0] - cy), ("behind", ranks[-1][1])):
        slab = (-half, half, ya, ya + cy, 0, crown)
        case.devc(f"p {ident} the setting", slab, "QUANTITY='PRESSURE', SPATIAL_STATISTIC='MEAN'")
    for plane, quantity in (
        (f"PBX={cx / 2 * IN:.5f}", "TEMPERATURE"),
        (f"PBX={cx / 2 * IN:.5f}", "V-VELOCITY"),
        (f"PBZ={round(tall / 2 / cz) * cz * IN + cz / 2 * IN:.5f}", "TEMPERATURE"),
        (f"PBZ={round(tall / 2 / cz) * cz * IN + cz / 2 * IN:.5f}", "V-VELOCITY"),
    ):
        case.add(f"&SLCF {plane}, QUANTITY='{quantity}', CELL_CENTERED=T /")
    case.add("&TAIL /")

    folder = out / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.fds").write_text(
        "\n".join(case.lines) + "\n", encoding="ascii", newline="\n"
    )
    # How long the chamber's gas takes to change: a run shorter than this hasn't settled
    through = fuel * (1 + water) + float(held["air_kg_s"])
    change = heat.hearth(kiln).volume * PRESSURE / (R_AIR * float(held["gas_K"])) / through
    state: dict[str, Any] = {
        "name": name,
        "kiln": kiln.name,
        "cells": cells,
        "cell_count": case.cells,
        "inlets": inlets,
        "damper": damper,
        "flue_top_sq_in": flue_top,
        "kiln_flue_sq_in": 2 * half * flue,
        "seconds": seconds,
        "change_s": change,
        "inlets_sq_in": inlet_area,
        "exits_sq_in": exits,
        "kiln_inlets_sq_in": g.inlet_area / IN**2,
        "kiln_exits_sq_in": g.exit_area / IN**2,
        "pieces": len(posts),
        "piece_in": [posts[0][1] - posts[0][0], posts[0][3] - posts[0][2], tall],
        "gaps_in": gaps,  # the least in a row and between rows; none to give is infinite
        "ware_faces_sq_ft": ware_faces / 144,
        "kiln_ware_faces_sq_ft": g.setting_faces / (12 * IN) ** 2,
        "soot_yield": soot,
        "radiation": radiation,
        "seed": seed,
        "solver": solver,
        "ambient_K": ambient,
        "water_kg_s": fuel * water,
        **held,
    }
    (folder / "one_d.json").write_text(json.dumps(state, indent=1), encoding="utf-8")
    return state


def table(path: Path) -> tuple[list[str], list[list[float]]]:
    """An FDS csv: a row of units, a row of names, then numbers."""
    with path.open(newline="") as handle:
        rows = list(csv.reader(handle))
    names = [n.strip().strip('"') for n in rows[1]]
    return names, [[float(v) for v in row] for row in rows[2:] if len(row) == len(names)]


def averaged(path: Path, share: float) -> tuple[dict[str, float], dict[str, float], float, float]:
    """Each column's mean and spread over the run's last ``share``, and that stretch's ends."""
    names, data = table(path)
    end = data[-1][0]
    late = [row for row in data if row[0] >= end * (1 - share)]
    mean = {n: sum(r[i] for r in late) / len(late) for i, n in enumerate(names)}
    spread = {
        n: math.sqrt(sum((r[i] - mean[n]) ** 2 for r in late) / len(late))
        for i, n in enumerate(names)
    }
    return mean, spread, late[0][0], end


def pressure(path: Path, start: float) -> tuple[int, int, int, float]:
    """What a run's ``.out`` says of its pressure solver from ``start`` seconds on: the cap on
    iterations, the steps it printed, how many of those stopped at the cap, and the worst
    velocity error left across a mesh cut or a solid face, m/s (fds-practice.md, "The
    pressure solver")."""
    cap, steps, capped, worst, late = 0, 0, 0, 0.0, False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        words = line.split()
        if line.strip().startswith("Max pressure iterations:"):
            cap = int(words[-1])
        elif "Total Time:" in line:
            late = float(words[-2]) >= start
        elif late and line.strip().startswith("Pressure Iterations:"):
            steps += 1
            capped += int(words[-1]) >= cap
        elif late and line.strip().startswith("Maximum Velocity Error:"):
            worst = max(worst, float(words[3]))
    return cap, steps, capped, worst


def compare(
    one: dict[str, Any], dev: dict[str, float], fire: float
) -> list[tuple[str, float, float]]:
    """What both models give, the 1-D model's then FDS's."""
    fuel = one["fuel_kg_s"] + one["water_kg_s"]
    air = dev["gas out of the chamber"] - fuel  # steadier than the inlets' own pulsing flow
    pieces = range(len(one["stack_K"]))
    mode = one.get("inlets", "open")
    if mode == "held":
        first = ("air let in, kg/h", one["air_kg_s"] * 3600, air * 3600)
    elif mode != "open" or one.get("damper", 1.0) < 1:
        # Bricks at the inlets or a damper: FDS's air through what is left open, beside the
        # air the 1-D model's fire takes
        first = ("air drawn as held back, kg/h", one["air_kg_s"] * 3600, air * 3600)
    else:
        first = ("air drawn, nothing held back, kg/h", one["open_air_kg_s"] * 3600, air * 3600)
    return [
        first,
        ("air ratio", one["air_ratio"], one["air_ratio"] * air / one["air_kg_s"]),
        ("gas in the chamber, C", one["gas_K"] - KELVIN, dev["T chamber"]),
        ("gas at the exits, C", one["gas_K"] - KELVIN, dev["T exits"]),
        *(
            (
                f"gas in chimney piece {i + 1}, C",
                one["stack_K"][i] - KELVIN,
                dev[f"T chimney {i + 1}"],
            )
            for i in pieces
        ),
        ("fire: the fuel's whole heat, kW", one["heat_W"] / 1000, fire),
        # Short of air the 1-D model's gas is at equilibrium, part burned: it has no figure
        # for what burned, only for what was kept
        (
            "burned in the kiln, kW",
            one["heat_W"] / 1000 if one["air_ratio"] >= 1 else math.nan,
            dev["burned in the kiln"],
        ),
        (
            "kept: heat to brick and ware, kW",
            one["kept_W"] / 1000,
            dev["total heat to brick"] + dev["heat to ware front"] + dev["heat to ware back"],
        ),
        (
            "heat to the chimney's faces, kW",
            one["to_chimney_W"] / 1000,
            sum(dev[f"heat to chimney {i + 1}"] for i in pieces),
        ),
    ]


def read(name: str, share: float = 0.5, cases: Path = CASES) -> int:
    folder = cases / name
    one = json.loads((folder / "one_d.json").read_text(encoding="utf-8"))
    dev, spread, start, end = averaged(folder / f"{name}_devc.csv", share)
    burned = averaged(folder / f"{name}_hrr.csv", share)[0]
    print(
        f"{name}: {one['kiln']}, {one['cell_count']:,} cells of {one['cells']} in, soot "
        f"{one['soot_yield']:g}, {one['radiation']}; averaged {start:.1f} to {end:.1f} s"
    )
    print(f"held at: {one['state']}")
    log = folder / f"{name}.out"
    if log.exists():
        cap, steps, capped, worst = pressure(log, start)
        print(
            f"pressure solver ({one.get('solver', 'fft')}): {capped} of {steps} printed steps "
            f"stopped at the cap of {cap} iterations; worst velocity error {worst:.3f} m/s"
        )
    print(f"{'':34s} {'1-D':>9s} {'FDS':>9s}")
    for what, ours, theirs in compare(one, dev, burned["HRR"]):
        print(f"{what:34s} {'-' if math.isnan(ours) else f'{ours:.1f}':>9s} {theirs:9.1f}")
    print("in FDS only:")
    for what in sorted(set(dev) - {"Time"}):
        if what.startswith(("T front", "T back", "heat to ware", "p ", "O2", "burned in the chim")):
            print(f"  {what:32s} {dev[what]:10.3f}  +/- {spread[what]:.3f}")
        elif what.startswith("gas down"):
            down, swing = -dev[what] * 3600, spread[what] * 3600
            print(f"  {what + ', kg/h':32s} {down:10.1f}  +/- {swing:.1f}")
        elif what.startswith(("gas between", "gas beside", "gas over")):
            flow, swing = dev[what] * 3600, spread[what] * 3600
            print(f"  {what + ', kg/h':32s} {flow:10.1f}  +/- {swing:.1f}")
    return 0


def series(name: str, wanted: tuple[str, ...] = SHOWN, cases: Path = CASES) -> int:
    """Some measurements second by second, to see when the flow settles."""
    names, data = table(cases / name / f"{name}_devc.csv")
    cols = [names.index(w) for w in wanted]
    scale = [3600 if "air" in w or "gas out" in w else 1 for w in wanted]
    print("   s " + "  ".join(f"{w[:22]:>22s}" for w in wanted))
    second, bucket = 0.0, list[list[float]]()
    for row in data:
        bucket.append(row)
        if row[0] >= second + 1.0 - 1e-9:
            means = [
                sum(r[c] for r in bucket) / len(bucket) * s
                for c, s in zip(cols, scale, strict=True)
            ]
            print(f"{row[0]:4.0f} " + "  ".join(f"{v:22.1f}" for v in means))
            second, bucket = row[0], []
    return 0


def picture(name: str, cases: Path = CASES) -> Path:  # pragma: no cover - needs a finished run
    """The gas's temperature on the centre plane and in plan over the setting, averaged over
    the run's last half (fdsreader and matplotlib: run with ``--with fdsreader``)."""
    reader: Any = importlib.import_module("fdsreader")
    pyplot: Any = importlib.import_module("matplotlib.pyplot")
    np: Any = importlib.import_module("numpy")
    folder = cases / name
    reader.settings.ENABLE_CACHING = False
    sim = reader.Simulation(str(folder))
    fig, axes = pyplot.subplots(2, 1, figsize=(13, 9), dpi=110)
    views = (
        (axes[0], 1, "Gas temperature on the centre line, front (left) to chimney (right)"),
        (axes[1], 3, "Gas temperature in plan, through the setting at half its height"),
    )
    for ax, orientation, title in views:
        slc = next(
            s
            for s in sim.slices
            if s.quantity.name == "TEMPERATURE" and s.orientation == orientation
        )
        data, coords = slc.to_global(masked=True, fill=np.nan, return_coordinates=True)
        late = np.nanmean(data[len(slc.times) // 2 :], axis=0)
        a, b = (coords[k] / IN for k in ("x", "y", "z") if k in coords and len(coords[k]) > 1)
        shown = late.T if orientation == 1 else late
        across, up = (a, b) if orientation == 1 else (b, a)
        low, high = (float(v) for v in np.nanpercentile(late, (1, 99.8)))
        mesh = ax.pcolormesh(across, up, shown, cmap="inferno", vmin=low, vmax=high, shading="auto")
        ax.set_aspect("equal")
        ax.set_title(title, loc="left", fontsize=10)
        ax.set_xlabel("in along the kiln")
        ax.set_ylabel("in up" if orientation == 1 else "in across")
        fig.colorbar(mesh, ax=ax, label="°C (white: solid)", shrink=0.8)
    out = folder / f"{name}-temperature.png"
    fig.tight_layout()
    fig.savefig(out)
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("case", "read", "series", "picture"):
        print(__doc__)
        return 2
    if argv[0] == "case":
        options = dict(a.split("=", 1) for a in argv[3:])
        state = write_case(
            Path(argv[1]),
            argv[2],
            cells=options.get("cells", "1.5x3x1.5"),
            air_ratio=float(options.get("air", 1.2)),
            at=float(options["at"]) if "at" in options else None,
            soot=float(options.get("soot", 0.0)),
            seconds=float(options.get("seconds", 10.0)),
            radiation=options.get("radiation", "gray"),
            inlets=options.get("inlets"),
            damper=float(options.get("damper", 1.0)),
            open_up=options.get("firing", "held") == "open",
            seed=int(options["seed"]) if "seed" in options else None,
            solver=options.get("solver", "fft"),
        )
        print(f"{CASES / argv[2]}: {state['cell_count']:,} cells; {state['state']}")
        print(
            f"inlets {state['inlets']}; {state['seconds']:g} s of flow, the chamber's gas "
            f"changing in about {state['change_s']:.0f} s"
        )
        print(
            f"1-D: {state['fuel_kg_s'] * 3600:.1f} kg/h of dry wood, "
            f"{state['air_kg_s'] * 3600:.0f} kg/h of air, gas at {state['gas_K'] - KELVIN:.0f} C"
        )
        print(
            f"cut: inlets {state['inlets_sq_in']:.1f} sq in (the kiln's "
            f"{state['kiln_inlets_sq_in']:.1f}), exits {state['exits_sq_in']:.1f} "
            f"({state['kiln_exits_sq_in']:.1f}), the flue's top {state['flue_top_sq_in']:.1f} "
            f"({state['kiln_flue_sq_in']:.1f})"
        )
        across, along, tall = state["piece_in"]
        print(
            f"setting: {state['pieces']} pieces cut {across:g} by {along:g} by {tall:g} in, "
            f"showing the gas {state['ware_faces_sq_ft']:.0f} sq ft (the kiln's round ones "
            f"{state['kiln_ware_faces_sq_ft']:.0f})"
        )
        return 0
    if argv[0] == "read":
        return read(argv[1], float(argv[2]) if len(argv) > 2 else 0.5)
    if argv[0] == "series":
        return series(argv[1], tuple(argv[2:]) or SHOWN)
    print(picture(argv[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
