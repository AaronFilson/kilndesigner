"""A chimney's own heat: how its build and its warming set the draft.

A chimney draws by the weight of the air outside it less the weight of the gas inside it, so
what counts is how hot the gas is *in the chimney*, not in the kiln. The gas enters at the
kiln's exit and gives heat to the chimney's walls all the way up. Early in a firing the brick
is cold and takes a great deal, so the gas is far cooler in the chimney than in the kiln and
the pull is weak. As the brick warms through it takes less, the gas stays hot to the top, and
the chimney pulls harder. How fast that happens is the chimney's build: a thin wall warms
sooner than a thick one, and a tall narrow flue cools its gas more than a short wide one.

**The model.** The chimney is cut into equal pieces up its height. In each piece the gas gives
heat to the wall's inside face by convection (flow in a duct: the larger of Baehr–Stephan's
developing laminar flow and Gnielinski's turbulent correlation, as ``v2.heat.zone.duct_h``) and
by its own radiation (the products' H₂O and CO₂ as Bordbar's 2014 grey gases over the flue's
mean beam length, 3.6 V/A, to a grey wall: ``v2.heat.gasrad.enclosed``). With the face at one
temperature over a piece, the gas falls toward it as

    T_out = T_face + (T_in − T_face)·e^(−hA/(ṁ·c_p))

(an energy balance on the gas: Incropera's eq. 8.41b), and its mean over the piece is what
weighs in the draft. The wall behind each face is the project's transient wall
(``thermal.transient``), its outside in still air: the face's temperature each minute is the
one at which the gas gives what the brick takes. ``warmed`` is the same chimney after a long
hold, each wall in steady conduction.

The pieces are zones of the draft solver's path (``Stack.elements``), so each weighs and rubs
at its own temperature.

**What it leaves out.** A side the chimney shares with the kiln is hot from the kiln's side: it
is taken to give the gas nothing and take nothing. Air leaking in through the brickwork and
through a passive damper, which cools the gas and slows the pull; soot's radiation; wind across
the top; the unburnt gas of a reducing fire burning where it meets air, in the chimney or at
its top. The corners of the brickwork are shared out in proportion to each side's width.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache

import numpy as np
from scipy.optimize import brentq

from kilndesigner import library
from kilndesigner.resolved.firing import Region
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import StepResult, TransientWall
from kilndesigner.thermal.wall import solve_wall
from kilndesigner.v2.heat import draft, gas, gasrad
from kilndesigner.v2.heat.zone import duct_h

BEAM = 3.6  # the mean beam length of a gas volume, 3.6 V/A (radiation-exchange.md)
SETTLE = 3  # passes to settle a piece's film against its own temperatures
STILL = 1.0  # K: a gas this near the room has no draft worth working
HOTTEST_FACE = 1900.0  # K: a warmed chimney's steady loss is tabulated to here
FACE_POINTS = 24


@dataclass(frozen=True)
class Stack:
    """A chimney as the heat model needs it: a straight rectangular flue in one brick."""

    height: float  # m, its foot to its top
    width: float  # m, inside
    depth: float  # m, inside
    material: library.Material
    thickness: float  # m, its walls
    emissivity: float  # the brick's, inside and out
    shared: float = 0.0  # m of its inside perimeter that is the kiln's own wall
    shared_to: float = 0.0  # m up from its foot that it is
    pieces: int = 4

    def __post_init__(self) -> None:
        if min(self.height, self.width, self.depth, self.thickness) <= 0 or self.pieces < 1:
            raise ValueError("a chimney has a height, a flue and walls, each more than nothing")
        if not 0 <= self.shared < self.perimeter or not 0 <= self.shared_to <= self.height:
            raise ValueError(
                "a chimney shares less than its whole perimeter with the kiln, no higher than "
                "it stands"
            )

    @property
    def area(self) -> float:
        return self.width * self.depth

    @property
    def perimeter(self) -> float:
        return 2 * (self.width + self.depth)

    @property
    def hydraulic(self) -> float:
        return 4 * self.area / self.perimeter

    @property
    def beam(self) -> float:
        """The flue's mean beam length (m)."""
        return BEAM * self.area / self.perimeter

    @property
    def piece(self) -> float:
        """Each piece's height (m)."""
        return self.height / self.pieces

    @property
    def zones(self) -> tuple[str, ...]:
        """The draft path's zone for each piece, foot first."""
        return tuple(f"chimney {i + 1}" for i in range(self.pieces))

    def losing(self, i: int) -> float:
        """The inside perimeter of piece ``i`` whose wall stands in the air (m)."""
        low = i * self.piece
        covered = min(max(self.shared_to - low, 0.0), self.piece) / self.piece
        return self.perimeter - self.shared * covered

    def wall(self, i: int, ambient: float) -> Region:
        """Piece ``i``'s wall: its area grows outward as a free chimney's does, by eight
        thicknesses round the whole perimeter, shared out by the perimeter it loses from."""
        inside = self.losing(i)
        grown = 8 * self.thickness * inside / self.perimeter
        return Region(
            f"chimney, piece {i + 1}",
            self.material,
            self.thickness,
            lambda x: (inside + grown * x / self.thickness) * self.piece,
            StillAirSurface("vertical", self.height, self.emissivity),
        )

    def elements(self, entry: float = 0.0) -> tuple[draft.Element, ...]:
        """The chimney as the draft solver's elements: each piece its friction and its lift,
        in its own zone. ``entry``: how far above the foot the gas comes in (m)."""
        out: list[draft.Element] = []
        for i, zone in enumerate(self.zones):
            rise = self.piece - (entry if i == 0 else 0.0)
            out.append(draft.duct(f"{zone}, its flue", zone, self.width, self.depth, self.piece))
            out.append(draft.column(f"{zone}, its height", zone, rise))
        return tuple(out)


@dataclass(frozen=True)
class Rise:
    """The gas on its way up the chimney."""

    entering: float  # K
    gas: tuple[float, ...]  # K, its mean in each piece, foot first
    leaving: float  # K, at the top
    faces: tuple[float, ...]  # K, each piece's inside face
    given: float  # W to the walls

    @property
    def mean(self) -> float:
        """K, over the chimney's height."""
        return sum(self.gas) / len(self.gas)

    def temps(self, stack: Stack) -> dict[str, float]:
        """Each piece's gas temperature under its zone's name, for the draft."""
        return dict(zip(stack.zones, self.gas, strict=True))


def glow(prod: gas.Products, beam: float, t_gas: float, t_face: float, eps: float) -> float:
    """The gas's own radiation to a grey face round it (W/m²), over a mean beam length (m).
    A gas with no CO₂ or H₂O in it (air) radiates nothing."""
    water = float(np.interp(t_gas, prod.temps, prod.x_h2o))
    carbon = float(np.interp(t_gas, prod.temps, prod.x_co2))
    if water <= 0.0 or carbon <= 1e-9:
        return 0.0
    grey = _grey(round(min(max(water / carbon, 0.01), 4.0), 2))
    return gasrad.enclosed(grey, (water + carbon) * beam, t_gas, t_face, eps)


@cache
def _grey(ratio: float) -> gasrad.WSGG:
    """Bordbar's set at a molar ratio H₂O/CO₂, to the nearest hundredth."""
    return gasrad.bordbar2014(ratio)


def film(stack: Stack, prod: gas.Products, flow: float, t_gas: float, t_face: float) -> float:
    """The gas's coefficient on the chimney's inside face, W/(m²·K): convection and its own
    radiation, the radiation over the difference it is driven by."""
    rho, mu, k, cp = prod.props(t_gas)
    h = duct_h(rho, mu, k, cp, flow / (rho * stack.area), stack.hydraulic, stack.height)
    if t_gas - t_face > 1e-6:
        h += max(0.0, glow(prod, stack.beam, t_gas, t_face, stack.emissivity)) / (t_gas - t_face)
    return h


def _piece(
    stack: Stack,
    i: int,
    prod: gas.Products,
    flow: float,
    entering: float,
    start: float,
    face_for: Callable[[float], float],
) -> tuple[float, float, float, float]:
    """One piece: the gas's mean and leaving temperatures, the face's, and the heat given
    (W). ``face_for`` gives the face's temperature for the W/K the gas offers it, ṁ·c_p·(1 −
    e^(−NTU)); ``start`` is where to begin the face."""
    face, mean = start, entering
    area = stack.losing(i) * stack.piece
    leaving, given = entering, 0.0
    for _ in range(SETTLE):
        capacity = flow * prod.props(mean)[3]
        ntu = film(stack, prod, flow, mean, face) * area / capacity
        offered = capacity * -math.expm1(-ntu)
        face = face_for(offered)
        given = offered * (entering - face)
        leaving = entering - given / capacity
        mean = face + (entering - leaving) / ntu if ntu > 1e-9 else entering
    return mean, leaving, face, given


class Warming:
    """A chimney's walls through a firing: each piece's transient wall, cold at the start."""

    def __init__(self, stack: Stack, ambient: float) -> None:
        self.stack = stack
        self.ambient = ambient
        regions = [stack.wall(i, ambient) for i in range(stack.pieces)]
        self.walls = [
            TransientWall(r.layers, r.surface, ambient, ambient, area=r.area) for r in regions
        ]
        self.faces = tuple(ambient for _ in regions)
        self._seconds = 0.0
        self._results: list[Callable[[float], StepResult]] = []
        self._lines: list[tuple[float, float]] = []

    def prepare(self, seconds: float) -> None:
        """Set up the walls' next step; ``rise`` then works within it, and ``commit`` ends it."""
        self._seconds = seconds
        self._results = [w.prepare(seconds) for w in self.walls]
        self._lines = [w.heat_in_line(seconds) for w in self.walls]

    def rise(self, prod: gas.Products, flow: float, entering: float) -> Rise:
        """The gas's way up through the prepared step at a flow (kg/s), each face where the
        gas gives what the brick takes over the step. With no flow the gas stands at the
        faces' temperatures."""
        dt = self._seconds
        if flow <= 0.0:
            faces = tuple(-a / b for a, b in self._lines)
            return Rise(entering, faces, faces[-1], faces, 0.0)
        gases: list[float] = []
        faces_out: list[float] = []
        given = 0.0
        t_in = entering
        for i, (a, b) in enumerate(self._lines):

            def face_for(offered: float, a: float = a, b: float = b, t_in: float = t_in) -> float:
                return (offered * t_in * dt - a) / (b + offered * dt)

            mean, t_in, face, q = _piece(self.stack, i, prod, flow, t_in, self.faces[i], face_for)
            gases.append(mean)
            faces_out.append(face)
            given += q
        return Rise(entering, tuple(gases), t_in, tuple(faces_out), given)

    def commit(self, rise: Rise) -> None:
        for wall, result, face in zip(self.walls, self._results, rise.faces, strict=True):
            wall.commit(face, result(face).surface)
        self.faces = rise.faces


class Settled:
    """A chimney warmed through, as after a long hold: each piece's wall in steady conduction
    to the air (ASTM C680's method, ``thermal.wall``), its loss tabulated against its face's
    temperature once and read between."""

    def __init__(self, stack: Stack, ambient: float) -> None:
        self.stack = stack
        self.ambient = ambient
        self.faces = np.linspace(ambient + 1.0, HOTTEST_FACE, FACE_POINTS)
        self.lost: list[np.ndarray] = []
        for i in range(stack.pieces):
            r = stack.wall(i, ambient)
            self.lost.append(
                np.array(
                    [
                        solve_wall(r.slabs, float(t), ambient, r.surface, area=r.area).heat_flow
                        for t in self.faces
                    ]
                )
            )

    def rise(self, prod: gas.Products, flow: float, entering: float) -> Rise:
        """The gas's way up at a flow (kg/s), each face where the gas gives what its wall
        conducts away."""
        ambient = self.ambient
        if flow <= 0.0 or entering - ambient < STILL:
            still = tuple(ambient for _ in range(self.stack.pieces))
            return Rise(entering, still, ambient, still, 0.0)
        gases: list[float] = []
        faces: list[float] = []
        given = 0.0
        t_in = entering
        low = float(self.faces[0])
        for i, lost in enumerate(self.lost):

            def face_for(offered: float, lost: np.ndarray = lost, t_in: float = t_in) -> float:
                def spare(face: float) -> float:
                    return offered * (t_in - face) - float(np.interp(face, self.faces, lost))

                if t_in <= low or spare(low) <= 0.0:
                    return low
                face = brentq(spare, low, t_in, xtol=1e-4)
                assert isinstance(face, float)
                return face

            start = (t_in + ambient) / 2
            mean, t_in, face, q = _piece(self.stack, i, prod, flow, t_in, start, face_for)
            gases.append(mean)
            faces.append(face)
            given += q
        return Rise(entering, tuple(gases), t_in, tuple(faces), given)
