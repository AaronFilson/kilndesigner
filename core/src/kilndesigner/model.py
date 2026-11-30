"""The design file: what a kiln is, before anything is calculated.

A design is the user's intent: the chamber, the lining, the roof, the heat source and the site.
Everything derived from it (areas, heat loss, elements, geometry, plans) lives elsewhere and is
recalculated, never stored in the design. The YAML file, the API's JSON and the database's JSONB
document are all this model (ADR 0003, ADR 0006).
"""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from kilndesigner import cones
from kilndesigner.rings import FLOOR_COURSE_IN
from kilndesigner.units import (
    Q_,
    Angle,
    Current,
    Density,
    Duration,
    EnergyPrice,
    Flow,
    GasPrice,
    HeatingValue,
    Length,
    Mass,
    MassPrice,
    Money,
    Power,
    Pressure,
    Rate,
    Share,
    SpecificHeat,
    SpringRate,
    Temperature,
    Voltage,
    VolumePrice,
    si,
)

SCHEMA_VERSION = 1

type Face = Literal["left", "right", "back", "front", "floor", "roof"]
type ElementWall = Literal["left", "right", "back", "front"]


class Spec(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, validate_default=True, populate_by_name=True
    )


class Layer(Spec):
    """One layer of a lining, from the hot face outwards."""

    material: str = Field(description="A material id from the library, for example 'ifb-k26'")
    thickness: Length
    specific_heat: SpecificHeat | None = Field(
        default=None,
        description=(
            "The material's specific heat, from its maker's sheet, for the firing simulation of a "
            "material the library has no sourced value for (castables, for one)"
        ),
    )


class ConicalBrick(Spec):
    """A custom conical (tatami) brick, rolled by hand and laid end-on, its narrow end at the hot
    face (Olsen, The Kiln Book, 4th ed., p.85, Fig. 4-6). No source sizes them: the builder does.
    The defaults are a starting size, not a sourced one (the user, 2026-10-31)."""

    length: Length = Field(default_factory=lambda: Q_(9, "in"))
    wide: Length = Field(
        default_factory=lambda: Q_(4.5, "in"), description="The outer end's diameter"
    )
    narrow: Length = Field(
        default_factory=lambda: Q_(2.5, "in"), description="The hot-face end's diameter"
    )
    proportions: Literal["given", "fig-4-6"] = Field(
        default="given",
        description="'given': the wide and narrow ends as written; 'fig-4-6': the ends scaled "
        "from the length by the brick Olsen draws (p.85, Fig. 4-6): wide end = length / 2.40, "
        "narrow end = wide / 1.49 (scaled from the figure; the taper is real, as drawn), with the "
        "user's ¾ in bore and ¾ in groove (the user, 2026-10-31)",
    )
    bore: Length | None = Field(
        default=None,
        description="The hole along the brick's axis from the wide end, ¾ of the way in "
        "(Fig. 4-6; the user's estimate), taken out of its volume",
    )
    groove: Length | None = Field(
        default=None,
        description="The half-round spiral groove in the side from the wide end, ¾ of the way "
        "down (Fig. 4-6; the user's estimate), taken out of its volume",
    )

    @model_validator(mode="after")
    def _tapers(self) -> ConicalBrick:
        # Fig. 4-6 sets the ends, bore and groove. A saved design writes the defaults back, so
        # only sizes other than the defaults are refused.
        own = (
            si(self.wide, "in") != 4.5
            or si(self.narrow, "in") != 2.5
            or self.bore is not None
            or self.groove is not None
        )
        if self.proportions == "fig-4-6" and own:
            raise ValueError(
                "Fig. 4-6's proportions set the ends, bore and groove: give the length"
            )
        if not si(self.wide, "m") > si(self.narrow, "m") > 0 or si(self.length, "m") <= 0:
            raise ValueError("a conical brick's wide end is wider than its narrow end")
        if self.bore is not None and not 0 <= si(self.bore, "m") < si(self.narrow, "m"):
            raise ValueError("a conical brick's bore is narrower than its narrow end")
        return self


class Lining(Spec):
    """The layers of each face, hot face first. Unset faces use the walls' layers."""

    walls: list[Layer] = Field(min_length=1)
    floor: list[Layer] | None = Field(default=None, min_length=1)
    roof: list[Layer] | None = Field(default=None, min_length=1)
    door: list[Layer] | None = Field(default=None, min_length=1)
    shapes: Literal["olsen", "apg"] = Field(
        default="olsen",
        description="The tapered brick shapes arches and rings are turned from: 'olsen', the "
        "simpler shapes of Olsen's tables (The Kiln Book, 4th ed., p.303–305), as most studio "
        "potters build; 'apg', A.P. Green's full set, adding the No. 1-X wedge and the 3 in "
        "series' No. 4 arch and No. 1 wedge (Firebrick Shapes, p.96, p.98)",
    )
    conical: ConicalBrick | None = Field(
        default=None,
        description="Custom conical (tatami) bricks for arches and domes, sized by the builder",
    )
    back: list[Layer] | None = Field(
        default=None,
        min_length=1,
        description=(
            "The back wall's own layers, where it is built thicker or thinner than the sides, as "
            "Mr Kato's 10 in back wall by the chimney (Olsen, 4th ed. Fig 5-4). Left out: the "
            "walls' layers. A door in the back wall takes lining.door, when given, before this"
        ),
    )
    between: list[Layer] | None = Field(
        default=None,
        min_length=1,
        description=(
            "The layers of each wall between chambers in a row, front to back, where the book "
            "prints its thickness, as the 9 in wall of Olsen's two-chamber kiln (Fig 8-17). Left "
            "out: Olsen's common wall, which carries the arches of the chambers either side: the "
            "walls' layers, the hot face 4½ in thicker, and never narrower than the two arches' "
            "feet on it (The Kiln Book, 4th ed., p.46). Under a tube's vault, a flat roof or a "
            "catenary, which throw nothing on it, the walls' layers"
        ),
    )

    def for_face(self, face: Face, *, door_face: Face | None = None) -> list[Layer]:
        if face == door_face and self.door is not None:
            return self.door
        if face == "floor" and self.floor is not None:
            return self.floor
        if face == "roof" and self.roof is not None:
            return self.roof
        if face == "back" and self.back is not None:
            return self.back
        return self.walls


class PlanOutline(Spec):
    """A box chamber's plan as a curve rather than a rectangle (docs/planning/complex-curves.md):
    a teardrop or an oval, chosen by name and a few sizes, filling the chamber's width and depth.
    The walls stand on the curve; the floor, the walls and a dome over them take their areas and
    volume from it."""

    shape: Literal["teardrop", "oval"] = Field(
        description=(
            "A teardrop: a round end of the chamber's width at the front, two sides tangent to it "
            "meeting in a point at the back, as Calimpong's kiln (Olsen, 4th ed. Fig 4-140). An "
            "oval: four arcs, round ends of end_radius on the long axis"
        )
    )
    front_width: Length | None = Field(
        default=None,
        description=(
            "A teardrop's flat front wall, narrower than the chamber: its round end cut square, "
            "as Calimpong's firebox end (39 in). Left out: the front is round"
        ),
    )
    side_radius: Length | None = Field(
        default=None,
        description=(
            "A teardrop's sides as arcs of this radius, bulging out, rather than straight; more "
            "than half the chamber's width"
        ),
    )
    end_radius: Length | None = Field(
        default=None,
        description="An oval's round ends' radius, less than half the chamber's width",
    )
    neck_width: Length | None = Field(
        default=None,
        description=(
            "A teardrop whose sides turn in a reverse (concave) curve into a straight, "
            "parallel-sided neck this wide, closed by a flat back wall, rather than meeting in a "
            "point: Calimpong's plan as the book draws it (12 in, Fig 4-140). Takes front_width, "
            "side_radius, neck_length and neck_radius with it"
        ),
    )
    neck_length: Length | None = Field(
        default=None,
        description="The neck's straight run, to the back wall (Calimpong's 19 in)",
    )
    neck_radius: Length | None = Field(
        default=None,
        description="The radius of the reverse curve that turns each side into the neck",
    )

    @model_validator(mode="after")
    def _sizes_for_its_shape(self) -> PlanOutline:
        neck = (self.neck_width, self.neck_length, self.neck_radius)
        if self.shape == "oval" and (self.end_radius is None or self.front_width is not None
                                     or self.side_radius is not None
                                     or any(x is not None for x in neck)):  # fmt: skip
            raise ValueError("an oval takes end_radius only")
        if self.shape == "teardrop" and self.end_radius is not None:
            raise ValueError("a teardrop takes front_width and side_radius, not end_radius")
        if any(x is not None for x in neck) and (
            any(x is None for x in neck) or self.front_width is None or self.side_radius is None
        ):
            raise ValueError(
                "a teardrop's neck takes neck_width, neck_length and neck_radius together, with "
                "front_width and side_radius"
            )
        return self


FOUNDATION_STRENGTH_PSI = 3500
FOUNDATION_STRENGTH_SOURCE = (
    "IRC Table R402.2's least f′c for slabs exposed to the weather where the weathering potential "
    "is severe, the most it asks of any slab (concrete-foundations.md §C1)"
)


class Foundation(Spec):
    """What the kiln stands on: a concrete platform or slab under the kiln and its firebox, and
    its strength."""

    material: str = Field(
        default="concrete", description="What the platform is, for example concrete"
    )
    compressive_strength: Pressure = Field(
        default_factory=lambda: Q_(FOUNDATION_STRENGTH_PSI, "psi"),
        description=(
            "Its compressive strength (concrete's f′c), for example 1800 psi. Left out: 3500 psi, "
            "the International Residential Code's least for a slab exposed to the weather where "
            "frost is severe (Table R402.2)"
        ),
    )
    strength_source: str = Field(
        default=FOUNDATION_STRENGTH_SOURCE,
        description=(
            "Where the strength comes from: a test, a mix's specification, or the user's own "
            "starting value. It is reported with every number worked from it; needed when the "
            "strength is given"
        ),
    )
    thickness: Length | None = Field(
        default=None,
        description=(
            "How thick the platform is under the kiln's floor, on the ground. Given, the floor's "
            "heat goes through it into the soil, and its top face's temperature is checked; left "
            "out, neither is worked out (there is no default: a platform's thickness is the "
            "builder's)"
        ),
    )

    @model_validator(mode="after")
    def _a_given_strength_has_its_source(self) -> Foundation:
        given = "compressive_strength" in self.model_fields_set
        if given and "strength_source" not in self.model_fields_set:
            raise ValueError(
                "a platform's compressive_strength needs its strength_source: a test, a mix's "
                "specification, or your own starting value"
            )
        if self.thickness is not None and si(self.thickness, "in") <= 0:
            raise ValueError("a platform's thickness must be more than zero")
        return self


class Chamber(Spec):
    """The inside of the kiln: the space the lining encloses."""

    shape: Literal["box", "round"] = Field(
        default="box",
        description=(
            "A box, or round: a cylinder, as bottle and many folk kilns are, whose width and "
            "depth are its diameter"
        ),
    )
    width: Length = Field(description="Inside, side to side (a round chamber's diameter)")
    depth: Length = Field(
        description="Inside, front to back (a round chamber's diameter); of one chamber in a row"
    )
    height: Length = Field(
        description=(
            "Inside, floor to the roof: to the springline of a sprung arch or a dome, to the crown "
            "of a catenary arch"
        )
    )
    chambers: int = Field(
        default=1,
        ge=1,
        description=(
            "Chambers of this size in a row, front to back, the gases passing from each into the "
            "next: a climbing or tandem kiln"
        ),
    )
    slope: Angle | None = Field(
        default=None,
        description=(
            "How steeply the floor climbs from the firing end to the flue end: a climbing kiln, "
            "an anagama or a tunnel kiln, as an angle (a 20 % slope is atan 0.2 = 11.3 degree)"
        ),
    )
    floors: Literal["stepped", "sloped"] = Field(
        default="stepped",
        description=(
            "With a slope and chambers in a row: 'stepped', each chamber's floor level, one step "
            "up from the one before; 'sloped', each floor following the slope, rising inside the "
            "chamber, as a climbing kiln built on its hillside can be (Kitade's 33 %, Olsen Fig "
            "8-11)"
        ),
    )
    bend: Angle | None = Field(
        default=None,
        description=(
            "How far the run turns in plan, from the firing end to the flue end, for a kiln built "
            "round a hillside or a corner: a box chamber's centreline on a circular arc, turning "
            "left as you look from the firing end. Only its drawing changes: a section swept "
            "along an arc has the same inside area and volume as along a straight line of the "
            "same length (Pappus's theorems), so the heat loss is worked out as for a straight run"
        ),
    )
    on_ground: bool = Field(
        default=False,
        description=(
            "The floor is built on the ground or a foundation, as most wood kilns are, not raised "
            "on a stand with air under it. Its loss goes into dry soil, worked out at steady state"
        ),
    )
    foundation: Foundation | None = Field(
        default=None,
        description=(
            "A concrete platform or slab under the kiln and its firebox, with its compressive "
            "strength: the bearing under the walls is checked against it (AISC 360-16 §J8, as ACI "
            "318), and with its thickness the floor's loss through it and its top face's "
            "temperature (EN 1992-1-2, ACI 349). A frame's posts then stand on it, held at their "
            "feet"
        ),
    )
    floor_inside: bool = Field(
        default=False,
        description=(
            "A round electric kiln's floor slab sits inside the wall's lowest 4½ in course, the "
            "walls running to the bottom (Paragon's TnF-27-3: 27 in of wall, 22¼ in inside), "
            "rather than under the walls (Skutt's KM-1227-3: 27 in of wall and inside). The "
            "height is still the inside height: the wall is one course taller, and that course "
            "carries no elements"
        ),
    )
    rings: Literal["mortar", "cut", "featheredge", "arch"] | None = Field(
        default=None,
        description=(
            "How a round wall's 4½ in brick rings are turned: 'mortar', straights with their "
            "inside faces on the curve and the wedge-shaped joints behind filled with mortar "
            "(Olsen, The Kiln Book, 4th ed., Fig. 2-13, p.45); 'cut', straights cut to the angle, "
            "the norm in electric kilns; 'featheredge', straights with featheredges among them; "
            "'arch', arch bricks, possible but not recommended (p.45). Left out: 'cut' for an "
            "electric kiln, 'mortar' otherwise"
        ),
    )
    dome_bricks: Literal["courses", "norton", "radial"] | None = Field(
        default=None,
        description=(
            "How a round kiln's 9 in brick dome is counted: 'courses', course by course in "
            "straights pitched to the dome's radius (Olsen, The Kiln Book, 4th ed., p.51); "
            "'norton', Norton's ring count in straights, No. 1 wedges and No. 1 keys "
            "(Refractories, 1949, pp.731–732); 'radial', Norton's radial dome brick, tapered to "
            "the dome's centre (Table 155, 4 to 40 ft inside radius). Left out: 'courses'"
        ),
    )
    outline: PlanOutline | None = Field(
        default=None,
        description=(
            "A box chamber's plan as a teardrop or an oval inside its width and depth, the walls "
            "standing on the curve. Left out: a rectangle"
        ),
    )
    sizes: list[ChamberSize] | None = Field(
        default=None,
        min_length=2,
        description=(
            "Chambers in a row of different sizes, front to back, one entry each: its depth, and "
            "where it differs, its springline height and its roof's rise (Bidai's 42, 46 and 36 "
            "in, Olsen Fig 4-36). The chamber's depth, height and the roof's rise are then the "
            "ones left out of an entry take. Left out: every chamber the chamber's size"
        ),
    )
    widths: list[WidthAt] | None = Field(
        default=None,
        min_length=2,
        description=(
            "One chamber whose plan width changes along its depth: its inside width at stations "
            "measured from the front wall, straight between them, as a tunnel's arch sections "
            "(Kannofen, Fig 6-37) or a groundhog tapering to its chimney (Ellington, Fig 4-95). "
            "A sprung arch keeps its shape at every station: its rise scales with the width, from "
            "roof.rise at the chamber's width. Left out: the chamber's width all along"
        ),
    )

    @model_validator(mode="after")
    def _a_shape_it_can_be(self) -> Chamber:
        if self.shape == "round" and abs(si(self.width, "in") - si(self.depth, "in")) > 1e-6:
            raise ValueError("a round chamber's width and depth are both its diameter")
        if self.dome_bricks is not None and self.shape != "round":
            raise ValueError("dome_bricks counts a round kiln's dome; this chamber is a box")
        if self.shape == "round" and self.chambers > 1:
            raise ValueError("chambers in a row are boxes; a round kiln is one chamber")
        if self.slope is not None:
            if f"{self.slope.units}" not in ("degree", "radian"):
                raise ValueError(
                    "give the slope as an angle, for example '11.3 degree': a slope in percent is "
                    "the rise over the run, and 20 % is atan(0.2) = 11.3 degree"
                )
            if not 0 <= si(self.slope, "degree") < 60:
                raise ValueError("a floor's slope must be from 0 to under 60 degrees")
        if self.bend is not None:
            if f"{self.bend.units}" not in ("degree", "radian"):
                raise ValueError("give the bend as an angle, for example '45 degree'")
            if not 0 <= si(self.bend, "degree") <= 180:
                raise ValueError("a run's bend must be from 0 to 180 degrees")
            if self.shape == "round" and si(self.bend, "degree") > 0:
                raise ValueError("a round chamber has no run to bend")
        return self

    @model_validator(mode="after")
    def _a_size_for_each(self) -> Chamber:
        if self.sizes is not None and len(self.sizes) != self.chambers:
            raise ValueError(
                f"give a size for each of the {self.chambers} chambers, not {len(self.sizes)}"
            )
        return self

    @property
    def length(self) -> Length:
        """The whole run, front to back, of the chambers in a row (their walls between left out)."""
        if self.sizes is not None:
            total = self.sizes[0].depth
            for s in self.sizes[1:]:
                total = total + s.depth
            return total
        return self.depth * self.chambers


BUTTRESSED = (
    "The roof's thrust is carried by masonry, not steel: thick or battered walls, buttresses, or "
    "the earth of a hillside or a mound (Olsen, 4th ed. p.53, Fig. 2-35B; p.186). No steel is "
    "sized"
)


class FlatRoof(Spec):
    type: Literal["flat"] = "flat"


class Crossing(Spec):
    """A second arched tube crossing the chamber's at right angles, as in Olsen's multi-directional
    kilns: an anagama-style tube (the chamber, front to back, under the roof's arch) crossed by a
    groundhog-style tube running side to side, their vaults meeting in a groin over the fire zone
    (The Kiln Book, 4th ed., Ch. 7, p.178–183, Figs 7-1, 7-2). Fig 7-1 is a concept, not a built
    kiln: the tubes' spans, heights and lengths are the designer's (docs/research/curved-kilns.md).
    Both vaults spring from the chamber's height, the walls laid level all round."""

    span: Length = Field(description="The crossing tube's inside width, front to back")
    rise: Length = Field(
        description=(
            "Its arch's rise above the springline (the chamber's height), at most half its span: "
            "a semicircle"
        )
    )
    length: Length = Field(
        description=(
            "Its inside length, end wall to end wall, side to side: at least the chamber's width. "
            "Longer, it runs out past the chamber's side walls as two arms"
        )
    )
    at: Length | None = Field(
        default=None,
        description=(
            "How far its centreline stands behind the chamber's front wall. Left out: the "
            "chamber's middle"
        ),
    )


class SprungArch(Spec):
    """A circular arch springing from the side walls, spanning the chamber's width."""

    type: Literal["sprung_arch"] = "sprung_arch"
    rise: Length = Field(description="Height of the arch's inside above the springline")
    ring: int = Field(
        default=1,
        ge=1,
        description=(
            "How many of the roof's layers, from the inside, make the arch's ring. Layers laid "
            "over the ring, such as insulation, are only its load"
        ),
    )
    rings_bonded: bool = Field(
        default=False,
        description=(
            "With a ring of more than one layer: the layers are bonded through with headers or "
            "shapes, so they act as one ring. Left out, rings laid one on another act separately "
            "(Sarhosis et al. 2016: ring separation cut arch strength 33-71 % in tests), and the "
            "statics check the inside layer alone, carrying the rest as its load"
        ),
    )
    ties: Literal["rigid", "springs"] = Field(
        default="rigid",
        description=(
            "How the tie rods hold the arch: nutted tight to the frame (rigid), or through a "
            "compression spring at each end, so the frame gives as the arch grows hot"
        ),
    )
    spring_rate: SpringRate | None = Field(
        default=None,
        description="Each spring's rate, from its maker's listing, for example 283 lbf/in",
    )
    buttressed: bool = Field(default=False, description=BUTTRESSED)
    building_frame: bool = Field(
        default=False,
        description=(
            "With buttressed: a steel frame holds the arch only while the kiln is built and the "
            "mortar sets, and the mortared masonry (and any platform it is built into) holds it "
            "in service. The frame is still sized and listed for the builder; the in-service "
            "checks don't count on it. As the user reads Bowen Mountain, mortared into its "
            "concrete platform (2026-10-31)"
        ),
    )
    tube: bool = Field(
        default=False,
        description=(
            "Chambers in a row under one vault: the arch spans the width and runs the whole "
            "length, as a tube kiln's, 'an anagama extended' (Olsen, 4th ed. p.85), the walls "
            "between the chambers standing under it. Left out, each chamber in a row has its own "
            "arch spanning along the draft, as Olsen's climbing kilns' do (p.94–95)"
        ),
    )
    along: bool = Field(
        default=False,
        description=(
            "One chamber under an arch spanning its depth, front to back, springing from the "
            "front and back walls at the chamber's height, the side walls filled up to it: so the "
            "chamber's section across the width rises from the springline at the ends to the "
            "crown mid-way, as Olsen's Bowen Mountain salt kiln's (4th ed. Fig 4-153, p.127). "
            "Chambers in a row (chamber.chambers) have their arches along the draft already"
        ),
    )
    across: bool = Field(
        default=False,
        description=(
            "Chambers in a row, each under its own arch spanning the width, springing from the "
            "side walls, the walls between the chambers standing to the crown: a row of "
            "chambers, each a short tube, rather than a climbing kiln's arches along the draft "
            "or one vault over all (tube). Left out, a row's arches run along the draft"
        ),
    )
    front_springline: Length | None = Field(
        default=None,
        description=(
            "With along: the arch's springline on the front wall, from the floor, where it isn't "
            "the back wall's (the chamber's height), as Bowen Mountain's front springing reads "
            "about 16 in to the back's 18 in (Fig 4-153). The arch is then the circle through "
            "both springings with its crown the rise above the back's springline. Left out, it "
            "springs level"
        ),
    )
    rods_above_crown: Length | None = Field(
        default=None,
        description=(
            "With along: how far above the roof's outside at the crown the frame's tie rods run, "
            "as Bowen Mountain's about 1½ ft (the user's reading of the photos). The posts reach "
            "up to them. Left out: at the crown"
        ),
    )
    crossing: Crossing | None = Field(
        default=None,
        description=(
            "A second vault crossing this one at right angles, the two meeting in a groin over "
            "the fire zone: Olsen's multi-directional kilns (Ch. 7, Figs 7-1, 7-2). This arch is "
            "then the anagama-style tube's, front to back"
        ),
    )
    peak_at: Share | None = Field(
        default=None,
        description=(
            "An arch along the draft whose peak is set back from the middle of its span: how far "
            "along the span, from the front springing, the peak stands, for example '60 percent'. "
            "The arch is then two circular arcs of different radii, each level at the peak (a "
            "double-radius or offset-peak arch: the Kyoto kilns' and Bidai's, peaked toward the "
            "back, Olsen 4th ed. p.91–92, p.95). Left out: one circle, its crown mid-span"
        ),
    )

    @property
    def acting_ring(self) -> int:
        """The layers the statics take as the ring: all of ``ring`` when bonded through, else the
        inside one alone, the rest its load (mortar-and-brick-strength.md S6 [R10])."""
        return self.ring if self.rings_bonded else 1

    @model_validator(mode="after")
    def _springs_have_a_rate(self) -> SprungArch:
        if self.ties == "springs" and self.spring_rate is None:
            raise ValueError("springs on the tie rods need their spring_rate, from the listing")
        if self.along and self.tube:
            raise ValueError("a tube's vault spans the width: leave out along, or tube")
        if self.across and (self.along or self.tube):
            raise ValueError("across is a row's own arches over the width: not with along or tube")
        if self.along and self.ties == "springs":
            raise ValueError(
                "springs on the rods of an arch along the chamber's depth aren't worked out: tie "
                "its rods rigid"
            )
        if self.rods_above_crown is not None and (
            not self.along or si(self.rods_above_crown, "in") < 0
        ):
            raise ValueError(
                "rods_above_crown is for one chamber's arch along its depth (along), and can't be "
                "below the crown"
            )
        if self.building_frame and not self.buttressed:
            raise ValueError(
                "building_frame says the masonry holds the arch once built: set buttressed too, "
                "or leave building_frame out to have the frame hold it in service"
            )
        if self.building_frame and self.tube:
            raise ValueError("a building frame for a tube's vault isn't worked out")
        if self.front_springline is not None and not self.along:
            raise ValueError(
                "front_springline is for one chamber's arch along its depth (along): a level "
                "arch's springings are the side walls' tops, the chamber's height"
            )
        return self


def arches_along(kiln: Kiln) -> bool:
    """Arches spanning the chambers' depth, along the draft, springing from the front and back
    walls: each chamber's in a row (Olsen's climbing kilns, p.94–95), or one chamber's
    (``roof.along``, Bowen Mountain, Fig 4-153)."""
    roof = kiln.roof
    return (
        isinstance(roof, SprungArch)
        and not roof.tube
        and not roof.across
        and (kiln.chamber.chambers > 1 or roof.along)
    )


class CatenaryArch(Spec):
    """A catenary arch springing from the floor, so that it is the side walls and the roof in one
    (combustion-and-masonry.md §6.6). The chamber's width is its span at the floor and its height
    is to the crown; the front and back walls close its ends."""

    type: Literal["catenary_arch"] = "catenary_arch"
    buttressed: bool = Field(default=False, description=BUTTRESSED)


class Dome(Spec):
    """A dome on all four walls: a sphere through the chamber's top corners, rising above the
    springline at the centre (a sail dome, combustion-and-masonry.md §6.7)."""

    type: Literal["dome"] = "dome"
    rise: Length = Field(description="Height of the dome's inside above the springline, mid-dome")
    crown_at: Length | None = Field(
        default=None,
        description=(
            "Over a curved plan (chamber.outline): how far behind the front wall the crown stands. "
            "The dome is then the sphere centred over that point through the plan's farthest "
            "point, rising 'rise' above the springline there. Left out: the plan's middle"
        ),
    )
    buttressed: bool = Field(default=False, description=BUTTRESSED)
    ring: int = Field(
        default=1,
        ge=1,
        description=(
            "How many of the roof's layers, from the inside, make the dome's shell. Layers laid "
            "over it, such as insulation, are only its load"
        ),
    )
    rings_bonded: bool = Field(
        default=False,
        description=(
            "With a ring of more than one layer: the layers are bonded through with headers or "
            "shapes, so they act as one ring. Left out, rings laid one on another act separately "
            "(Sarhosis et al. 2016: ring separation cut arch strength 33-71 % in tests), and the "
            "statics check the inside layer alone, carrying the rest as its load"
        ),
    )

    @property
    def acting_ring(self) -> int:
        """The layers the statics take as the ring: all of ``ring`` when bonded through, else the
        inside one alone, the rest its load (mortar-and-brick-strength.md S6 [R10])."""
        return self.ring if self.rings_bonded else 1


class OpenTop(Spec):
    """No built roof: the setting is covered with shards or broken ware for each firing, as in
    folk updraft kilns (Olsen, 4th ed. p.152–157). Its heat loss isn't worked out."""

    type: Literal["open"] = "open"
    cover: Length | None = Field(
        default=None,
        description=(
            "How thick the shards lie over the setting, where it is known: Singh's low-fire kiln, "
            "3 in (the owner's estimate, 2026-11-18). Left out: not given"
        ),
    )
    covered: Share | None = Field(
        default=None,
        description=(
            "With a cover: the share of the top it covers, the rest left open as the exhaust "
            "(Singh's low-fire kiln, 80 %, the owner's estimate). Left out: all of it"
        ),
    )

    @model_validator(mode="after")
    def _a_cover(self) -> OpenTop:
        if self.covered is not None and self.cover is None:
            raise ValueError("covered is the cover's share of the top: give the cover")
        if self.cover is not None and si(self.cover, "in") <= 0:
            raise ValueError("a cover's thickness must be more than 0")
        if self.covered is not None and not 0 < si(self.covered, "") <= 1:
            raise ValueError("a cover covers more than 0 and at most 100 % of the top")
        return self


type Roof = Annotated[
    FlatRoof | SprungArch | CatenaryArch | Dome | OpenTop, Field(discriminator="type")
]


type WallFace = Literal["left", "right", "back", "front"]


class DoorOpening(Spec):
    """A door in part of a wall, as Olsen's built kilns have them (door-openings.md): a doorway
    with brick jambs and a semicircular arch over it, bricked up for each firing (the Tamba and
    Kanayama kilns, Figs 4-11, 4-14, 4-15, 7-17, 7-18, 7-25) or closed by a swing door (Fig 5-42),
    or a rectangular opening framed in angle iron, closed by a hinged door (Fig 6-69), its head a
    steel lintel (steel-design.md §S5)."""

    width: Length = Field(description="The opening's width, inside the jambs")
    height: Length = Field(
        description="From the sill to the top of the opening: an arched head's crown"
    )
    across: Length = Field(
        default_factory=lambda: Q_(0, "in"),
        description=(
            "From the middle of the wall to the door's centre: to your right, standing outside "
            "and facing the wall, or to your left when negative"
        ),
    )
    sill: Length = Field(
        default_factory=lambda: Q_(0, "in"), description="From the chamber floor up to the sill"
    )
    head: Literal["arch", "lintel", "flat"] = Field(
        default="arch",
        description=(
            "A semicircular brick arch on the jambs (Olsen Figs 4-15, 5-42, 7-18), a steel "
            "lintel over a rectangular opening (Fig 6-69; steel-design.md §S5), or 'flat': a flat "
            "head with rounded corners, as Calimpong's door is drawn (Fig 4-140), laid out but not "
            "checked, as no source gives what spans it"
        ),
    )
    corner: Length | None = Field(
        default=None,
        description=(
            "A flat head's rounded corners' radius, less than half the door's width. Left out: "
            "square corners"
        ),
    )
    ring: Length | None = Field(
        default=None,
        description=(
            "An arched head's ring depth, when the door's ring isn't laid as the roof's: under a "
            "cast dome Olsen lays the door's brick ring arch first and casts the shell over it "
            "(Kanayama Figs 7-17, 7-25; Höhr-Grenzhausen Figs 4-135, 4-137), and lays 'another "
            "ring arch, resting on top of the door arch' (door-headers.md [H11]). Left out: the "
            "roof's ring"
        ),
    )
    each_chamber: bool = Field(
        default=False,
        description=(
            "Chambers in a row: the same door into each chamber, in the same side wall, as "
            "climbing kilns have them (Olsen Figs 4-36, 4-45); 'across' is then from the middle "
            "of each chamber's stretch of the wall"
        ),
    )


class Loading(Spec):
    """How ware goes in: through a door in one wall, on a car that rolls out through it, or from
    the top under a hinged lid.

    On a car kiln the floor is the car's deck and the wall at ``face`` rides on the car. Left out,
    ``opening`` makes the whole wall the door. A lid is a round electric kiln's flat roof, a slab
    of mortared straights in a steel band that carries its hinge (electric-kiln-survey.md); its
    walls are all wall, and ``face`` is then the wall the peepholes go in.
    """

    type: Literal["door", "car", "lid", "top"] = Field(
        default="door",
        description=(
            "Through a door in a wall, on a car, from the top under a hinged lid (a round "
            "electric kiln's flat roof), or 'top': over the walls of an open-topped kiln, with no "
            "door at all, as Singh's low-fire kiln is set (Olsen, 4th ed. Fig 6-11)"
        ),
    )
    face: WallFace = Field(
        default="front",
        description="The wall with the door, or the car's end; under a lid, the peepholes' wall",
    )
    door: Literal["bricked", "hinged"] | None = Field(
        default=None,
        description=(
            "A door bricked up for each firing, or one hung on hinges. Left out: hinged on an "
            "electric kiln, bricked on a gas one"
        ),
    )
    opening: DoorOpening | None = Field(
        default=None, description="A door in part of the wall. Left out: the whole wall is the door"
    )
    car_hardware_cost: Money | None = Field(
        default=None,
        description="Wheels, rails, frame and seal for a car; no sourced prices exist for these",
    )
    hung: HungDoor | None = Field(
        default=None,
        description=(
            "The door hangs on its own frame, from an overhead beam on trolleys, rather than on "
            "hinges or the car: Kaneko's suspended door (Olsen, 4th ed. Fig 6-64). Its weight is "
            "checked against the trolleys' rating"
        ),
    )


class Ramp(Spec):
    """One segment of a firing schedule: heat (or cool) at a rate to a temperature, then hold."""

    to: Temperature
    rate: Rate | None = Field(
        default=None,
        description="Per hour, for example '200 delta_degF/hour'. Left out: as fast as it can",
    )
    hold: Duration | None = Field(default=None, description="How long to hold at ``to``")

    @model_validator(mode="after")
    def _a_rate(self) -> Ramp:
        if self.rate is not None and si(self.rate, "K/hour") <= 0:
            raise ValueError("a ramp's rate must be more than zero; its `to` sets the direction")
        if self.hold is not None and si(self.hold, "s") < 0:
            raise ValueError("a hold can't be negative")
        return self


class Shelves(Spec):
    """The kiln shelves in a full setting."""

    length: Length
    width: Length
    thickness: Length
    material: str = Field(
        description="mullite, silicon-carbide or cordierite: the shelves Olsen weighs (p.33–35)"
    )
    per_layer: int = Field(ge=1, description="Shelves in each layer")
    layers: int = Field(ge=1, description="Layers of shelves")

    @model_validator(mode="after")
    def _weighable(self) -> Shelves:
        from kilndesigner.furniture import density_lb_in3

        density_lb_in3(self.material)  # refuses a material with no sourced density
        return self


class Posts(Spec):
    """The posts under each layer of shelves."""

    width: Length
    depth: Length
    height: Length
    material: str = Field(description="mullite, silicon-carbide or cordierite, as the shelves")
    per_layer: int = Field(ge=1, description="Posts under each layer of shelves")

    @model_validator(mode="after")
    def _weighable(self) -> Posts:
        from kilndesigner.furniture import density_lb_in3

        density_lb_in3(self.material)
        return self


class Setting(Spec):
    """The kiln furniture in a full setting, and the ware as a multiple of its weight."""

    shelves: Shelves
    posts: Posts | None = None
    ware_ratio: float = Field(
        default=7.0,
        ge=0,
        description=(
            "The ware's weight over the setting's (shelves and posts), any value from 0 (an empty "
            "setting) up; the author's typical load is 6 to 8, so 7 by default"
        ),
    )


class Firing(Spec):
    """The hottest the kiln must reach: a cone, a temperature, or both (the temperature wins)."""

    cone: str | None = Field(default=None, description="An Orton cone, for example '10' or '06'")
    final_rate: Literal[60, 100, 150, 600] = Field(
        default=60,
        description=(
            "Heating rate at the end of the firing, °C per hour, for the cone. Cones 15 to 42 are "
            "tabulated at one rate each: 150, or 100 for cone 38 and 600 for cones 39 to 42"
        ),
    )
    top_temperature: Temperature | None = None
    schedule: list[Ramp] | None = Field(
        default=None,
        min_length=1,
        description=(
            "The firing schedule, for the firing simulation. Left out: as fast as the heat allows "
            "to 100 °C below the top, then the final rate to the top"
        ),
    )
    ware: Mass | None = Field(
        default=None, description="Ware and kiln furniture set in the kiln, for the simulation"
    )
    target_time: Duration | None = Field(
        default=None,
        description=(
            "A firing time to solve the burners for, for example '4 h': the burner input, the "
            "burners, the propane supply and the cost it takes, found with the firing simulation"
        ),
    )
    setting: Setting | None = Field(
        default=None,
        description=(
            "The shelves and posts, weighed by the engine, and the ware as a multiple of them: "
            "instead of a single ware weight"
        ),
    )
    chamber_cones: list[str | None] | None = Field(
        default=None,
        min_length=2,
        description=(
            "Chambers in a row: the cone each reaches, front to back, as Suzuki's '10, 10, 8–9 … "
            "bisque' (Olsen, 4th ed. Fig 4-35), at the firing's final_rate. None for a chamber "
            "takes the firing's cone or top temperature, the hottest. The kiln's heat loss is "
            "then each chamber's share at its own temperature. Left out: every chamber at the top"
        ),
    )

    @model_validator(mode="after")
    def _one_target(self) -> Firing:
        if self.ware is not None and self.setting is not None:
            raise ValueError(
                "give the firing a ware weight or a setting to weigh, not both: the setting "
                "works out the weight the ware gives"
            )
        if self.cone is None and self.top_temperature is None:
            raise ValueError("give the firing a cone or a top_temperature")
        if self.cone is not None:
            cones.cone_rates(self.cone)  # refuses a cone that isn't in the table
            if self.top_temperature is None:
                cones.cone_temperature(self.cone, self.final_rate)  # refuses an untabulated pair
        for cone in self.chamber_cones or []:
            if cone is not None:
                cones.cone_temperature(cone, self.final_rate)  # refuses an untabulated cone
        return self


class ElectricSupply(Spec):
    voltage: Voltage
    phase: Literal[1, 3] = 1
    breaker: Current = Field(description="The circuit breaker's rating")


class Electric(Spec):
    """Electric elements in grooves in the walls."""

    supply: ElectricSupply
    alloy: str = Field(default="kanthal-a1", description="An alloy id from the library")
    walls: list[ElementWall] = Field(default=["left", "right", "back"], min_length=1)
    elements: int | None = Field(
        default=None, ge=1, description="How many elements; chosen for you when left out"
    )
    power: Power | None = Field(
        default=None, description="The power to install; the circuit's continuous limit if unset"
    )
    off_above: Temperature | None = Field(
        default=None,
        description="In a hybrid kiln, the temperature where the elements hand over to gas",
    )


class PortState(Spec):
    """How far open a port stands over part of a firing: the book's state, or a band from the
    least to the most open where it gives none (the fire mouth, flues closed early, damper
    bricks; 11-17-26-inputs.md §2)."""

    stage: int | None = Field(
        default=None,
        ge=1,
        description=(
            "The chamber whose stage this is, from 1 at the front, in a staged firing (the front "
            "firebox's stage is chamber 1's). Left out: the whole firing"
        ),
    )
    hours: list[Duration] | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        description=(
            "Where the book times it by the clock rather than by a stage: from and to, in the "
            "firing's hours ('0 hour', '3 hour'), as Singh's stoke holes open in hours 1–3 and "
            "bricked up from hour 4 (Olsen Table 5-1). Left out: the whole stage, or the firing"
        ),
    )
    least: Share = Field(
        description="The least open, as a share of the port's area: '0 percent' is closed"
    )
    most: Share | None = Field(
        default=None, description="The most open. Left out: the least, a single state"
    )

    @model_validator(mode="after")
    def _a_share(self) -> PortState:
        lo = si(self.least, "")
        hi = lo if self.most is None else si(self.most, "")
        if not 0 <= lo <= hi <= 1:
            raise ValueError("a port's open share runs from 0 to 100 %, the least first")
        if self.hours is not None:
            start, end = (si(t, "hour") for t in self.hours)
            if not 0 <= start < end:
                raise ValueError("a state's hours run from its start to a later end, from 0")
            if self.stage is not None:
                raise ValueError("time a state by its stage or by hours, not both")
        return self


class Port(Spec):
    """The size of a hole through a wall: round, by its diameter, or by its width (across the
    wall) and height, a rectangle unless its shape says otherwise."""

    diameter: Length | None = None
    width: Length | None = None
    height: Length | None = None
    shape: Literal["rectangle", "triangle", "round_head", "pointed"] = Field(
        default="rectangle",
        description=(
            "With a width and height: 'rectangle'; 'triangle', two stones leaning together, the "
            "width at the base and the height to the apex (Moveros' firebox mouth, Olsen Fig "
            "6-3); 'round_head', a rectangle under a half circle on the width, the height to the "
            "top of the curve (Niñodaguia's mouth, Fig 6-14; Bae's, Fig 4-69); 'pointed', two "
            "circular arcs meeting in a point, an equilateral arch from the sill (Hotchkiss's "
            "openings, Fig 2-48)"
        ),
    )
    states: list[PortState] | None = Field(
        default=None,
        min_length=1,
        description=(
            "How far it stands open over the firing, where the book says it changes: Kitade's "
            "fire mouth closed after the first chamber (p.202), Miravet's two front flues closed "
            "in the initial firing (p.159), the oil-drip ports' damper bricks (Fig 8-20). Left "
            "out: open all firing"
        ),
    )

    @model_validator(mode="after")
    def _one_shape(self) -> Port:
        sizes = [s for s in (self.diameter, self.width, self.height) if s is not None]
        if self.diameter is not None and (self.width is not None or self.height is not None):
            raise ValueError("give a port a diameter, or a width and a height, not both")
        if self.diameter is None and (self.width is None or self.height is None):
            raise ValueError("give a port a diameter, or both a width and a height")
        if any(si(s, "in") <= 0 for s in sizes):
            raise ValueError("a port's sizes must be more than zero")
        if self.diameter is not None and self.shape != "rectangle":
            raise ValueError(
                "a round port is its diameter: give a shape only with width and height"
            )
        if self.diameter is None:
            w, h = self.size_in()
            if self.shape == "round_head" and h < w / 2:
                raise ValueError("a round-headed port is at least half its width tall")
            if self.shape == "pointed" and h < math.sqrt(3) / 2 * w:
                raise ValueError("a pointed (equilateral) port is at least √3/2 of its width tall")
        stages = [
            (s.stage, None if s.hours is None else tuple(si(t, "hour") for t in s.hours))
            for s in self.states or []
        ]
        if len(stages) != len(set(stages)):
            raise ValueError("give each stage's state once")
        return self

    def area_in2(self) -> float:
        """The open area at full open, in² (a pointed arch's as the equilateral arch's, its
        springing at the height less the arch's rise of √3/2 of the width)."""
        w, h = self.size_in()
        if self.diameter is not None:
            return math.pi * w * w / 4
        if self.shape == "triangle":
            return w * h / 2
        if self.shape == "round_head":
            return w * (h - w / 2) + math.pi * w * w / 8
        if self.shape == "pointed":
            rise = math.sqrt(3) / 2 * w
            arch = w * w * (2 * math.pi / 6 - math.sqrt(3) / 4)
            return (h - rise) * w + arch
        return w * h

    @property
    def round(self) -> bool:
        return self.diameter is not None

    def size_in(self) -> tuple[float, float]:
        """Width and height, inches (a round port's are its diameter)."""
        if self.diameter is not None:
            d = si(self.diameter, "in")
            return d, d
        assert self.width is not None
        assert self.height is not None
        return si(self.width, "in"), si(self.height, "in")


class Place(Spec):
    """Where a port goes on a wall."""

    wall: WallFace
    across: Length = Field(
        default_factory=lambda: Q_(0, "in"),
        description=(
            "From the middle of the wall to the port's centre: to your right, standing outside "
            "and facing the wall, or to your left when negative"
        ),
    )
    up: Length = Field(description="From the chamber floor up to the port's centre")


class Burners(Spec):
    type: Literal["venturi", "power"] = Field(
        default="venturi", description="Venturi (natural draft, no power) or power (blower)"
    )
    count: int | None = Field(default=None, ge=1, description="Chosen for you when left out")
    model: str | None = Field(default=None, description="For example 'GACO MR100'")
    rating: Power | None = Field(
        default=None,
        description=(
            "Each burner's input at the supply's pressure, from its maker or the plans, for a "
            "burner the library doesn't list: for example '36000 BTU/hr'. Give the count with it"
        ),
    )
    wall: WallFace | Literal["floor"] = Field(
        default="front",
        description=(
            "The wall the burners fire through, or the floor: an updraft's burners fire up through "
            "ports round the edge of the floor"
        ),
    )
    walls: list[WallFace] | None = Field(
        default=None,
        min_length=2,
        description=(
            "Two or more walls the burners fire through, for example [left, right]: the burners "
            "are shared between them in the order given, as evenly as the count allows, and "
            "spread evenly along each. Give this or wall, not both"
        ),
    )
    port: Port | None = Field(
        default=None,
        description="The burner ports' size. Left out: the size the burner's sources give",
    )
    up: Length | None = Field(
        default=None,
        description=(
            "From the floor up to the ports' centres. Left out: the ports' bottoms are one 2½ in "
            "course above the floor"
        ),
    )
    places: list[Place] | None = Field(
        default=None,
        min_length=1,
        description="Where each burner's port goes. Left out: spread evenly along the wall",
    )
    per_side: int | None = Field(
        default=None,
        ge=0,
        description=(
            "Floor burners: how many along each side (the left and right walls), as Kaneko's ten "
            "each side (Olsen p.172). Give per_end with it"
        ),
    )
    per_end: int | None = Field(
        default=None,
        ge=0,
        description=(
            "Floor burners: how many along each end (the front and back walls), as Kaneko's six "
            "at each end (p.172). Give per_side with it"
        ),
    )
    centre: int | None = Field(
        default=None,
        ge=1,
        description=(
            "Floor burners: how many fire up through the middle of the floor, under the setting, "
            "spaced evenly down its centre line from front to back, as the Olsen 24 kit's 'two "
            "bottom' burners (p.174). The rest go round the edge"
        ),
    )
    corner_offset: Length | None = Field(
        default=None,
        description=(
            "Floor burners round the edge: from each inside corner, along the wall, to the "
            "nearest burner's centre; the rest spaced evenly between. Olsen gives 6–12 in "
            "(p.171–173). Left out: each burner in the middle of an even share of its wall"
        ),
    )

    @model_validator(mode="after")
    def _floor_layout(self) -> Burners:
        """Floor burners by side and end, in the middle, or set in from the corners (B2)."""
        by_wall = self.per_side is not None or self.per_end is not None
        given = by_wall or self.centre is not None or self.corner_offset is not None
        if given and (self.wall != "floor" or self.walls is not None):
            raise ValueError(
                "per_side, per_end, centre and corner_offset lay out floor burners: give wall: "
                "floor"
            )
        if by_wall and (self.per_side is None or self.per_end is None):
            raise ValueError("give floor burners' per_side and per_end together")
        if self.corner_offset is not None and si(self.corner_offset, "in") <= 0:
            raise ValueError("a corner offset must be more than zero")
        if by_wall:
            total = 2 * (self.per_side or 0) + 2 * (self.per_end or 0) + (self.centre or 0)
            if self.count is not None and self.count != total:
                raise ValueError(
                    f"{self.per_side} a side, {self.per_end} an end and {self.centre or 0} in the "
                    f"middle make {total} burners, not the count's {self.count}"
                )
        elif self.centre is not None and self.count is not None and self.centre > self.count:
            raise ValueError("more burners in the middle of the floor than the count")
        return self

    @model_validator(mode="after")
    def _a_place_each(self) -> Burners:
        if self.places is not None and self.count is not None and len(self.places) != self.count:
            raise ValueError(
                f"give a place for each of the {self.count} burners, not {len(self.places)}"
            )
        if self.wall == "floor" and self.places is not None:
            raise ValueError(
                "floor burners are spaced round the edge of the floor for you: give their count, "
                "not their places"
            )
        if self.walls is not None:
            if "wall" in self.model_fields_set:
                raise ValueError("give the burners' wall or their walls, not both")
            if self.places is not None:
                raise ValueError(
                    "the burners' places say which wall each is in: give places or walls, not both"
                )
            if len(set(self.walls)) != len(self.walls):
                raise ValueError("name each of the burners' walls once")
        if self.rating is not None and self.wanted is None:
            raise ValueError("give the count of burners with their rating")
        if self.rating is not None and self.model is not None:
            raise ValueError(
                "give a burner model from the library, or a rating for one it doesn't list, not "
                "both"
            )
        return self

    @model_serializer(mode="wrap")
    def _no_wall_with_walls(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Burners over several walls are written without the single wall's default, which the
        design would refuse beside them when read back."""
        data: dict[str, Any] = handler(self)
        if self.walls is not None:
            data.pop("wall", None)
        return data

    @property
    def wanted(self) -> int | None:
        """How many burners the design asks for: its count, or one for each place."""
        if self.count is not None:
            return self.count
        if self.per_side is not None and self.per_end is not None:
            return 2 * self.per_side + 2 * self.per_end + (self.centre or 0)
        return len(self.places) if self.places is not None else None

    @property
    def spread_over(self) -> list[WallFace | Literal["floor"]]:
        """The walls (or the floor) the burners are spread over when not placed one by one."""
        return list(self.walls) if self.walls is not None else [self.wall]

    def shares(self, count: int) -> list[int]:
        """How many of ``count`` burners each of the walls takes: as evenly as it divides, the
        first walls named taking one more when it doesn't."""
        n = len(self.spread_over)
        return [count // n + (1 if i < count % n else 0) for i in range(n)]


class PlacedHole(Spec):
    """One hole through a wall or up through the roof, in one chamber: a spy hole or a stoke
    hole placed by the design (B2)."""

    port: Port = Field(description="Its size")
    wall: WallFace | Literal["roof"] = Field(
        description="The wall it goes through, or 'roof': straight up through the arch or dome"
    )
    across: Length = Field(
        default_factory=lambda: Q_(0, "in"),
        description=(
            "In a wall: from the middle of the wall (of its chamber's stretch, in a side wall of "
            "chambers in a row) to its centre, to your right standing outside and facing the "
            "wall, or to your left when negative. Through the roof: from the kiln's centre line "
            "to its centre, to the right looking from the front"
        ),
    )
    up: Length | None = Field(
        default=None,
        description="In a wall: from its chamber's floor up to its centre. Not for the roof",
    )
    along: Length = Field(
        default_factory=lambda: Q_(0, "in"),
        description=(
            "Through the roof: from the middle of its chamber, front to back, to its centre, "
            "towards the back when positive"
        ),
    )
    chamber: int = Field(default=1, ge=1, description="Which chamber in a row, from the front")

    @model_validator(mode="after")
    def _up_in_a_wall(self) -> PlacedHole:
        if self.wall == "roof" and self.up is not None:
            raise ValueError("a hole through the roof has no height up a wall: leave out up")
        if self.wall != "roof" and self.up is None:
            raise ValueError("a hole in a wall needs its height: give up")
        if self.wall != "roof" and si(self.along, "in") != 0:
            raise ValueError("along places a hole through the roof; in a wall, give across")
        return self


class SpyHoles(Spec):
    """The spy holes, for watching the cones. Left out: three in the door, or in a top-loader's
    wall (loading.face)."""

    count: int | None = Field(default=None, ge=0, le=12, description="Three when left out")
    port: Port | None = Field(
        default=None,
        description=(
            "Their size. Left out: 2¼ × 2½ in, a quarter brick, in a gas kiln; 1 in round in an "
            "electric one"
        ),
    )
    places: list[Place] | None = Field(
        default=None,
        description="Where each one goes. Left out: up the door, a little off centre",
    )

    holes: list[PlacedHole] | None = Field(
        default=None,
        min_length=1,
        description=(
            "More spy holes, each with its own size and place: in any chamber of a row, in a "
            "wall or up through the roof's arch or dome, as Bidai's one round hole high in each "
            "arch (Olsen Fig 4-36) or the fast-fire kiln's 2½ × 2½ in hole open at the top "
            "centre (p.141). Cut beside the holes above"
        ),
    )

    @model_validator(mode="after")
    def _a_place_each(self) -> SpyHoles:
        if self.places is not None and self.count is not None and len(self.places) != self.count:
            raise ValueError(
                f"give a place for each of the {self.count} spy holes, not {len(self.places)}"
            )
        return self

    @property
    def wanted(self) -> int:
        if self.count is not None:
            return self.count
        return len(self.places) if self.places is not None else 3


class Cylinders(Spec):
    type: Literal["cylinders"] = "cylinders"
    count: int = Field(ge=1)
    size: Literal["100 lb"] = "100 lb"


class Tank(Spec):
    type: Literal["tank"] = "tank"
    gallons: Literal[120, 150, 250, 325, 500, 1000]


class Line(Spec):
    """Gas piped to the kiln: natural gas from the meter, or propane from a large tank through
    its regulators. Nothing is vaporized at the kiln, so only the pressure matters."""

    type: Literal["line"] = "line"
    pressure: Pressure = Field(
        description="At the burners: for example '8 inch_H2O' for natural gas, or '2 psi'"
    )


type GasSupply = Annotated[Cylinders | Tank | Line, Field(discriminator="type")]


class Gas(Spec):
    fuel: Literal["propane", "natural_gas"] = "propane"
    burners: Burners = Field(default_factory=Burners)
    supply: GasSupply
    reduction: bool = Field(default=True, description="Whether the kiln is fired in reduction")
    on_from: Temperature | None = Field(
        default=None,
        description=(
            "In a hybrid kiln, the temperature from which the burners are lit while the elements "
            "are still on: both heat together up to the elements' off_above. Left out: the burners "
            "take over at off_above"
        ),
    )
    firing_speed: Literal["fast", "slow"] = Field(
        default="slow",
        description=(
            "Burners sized for a slow firing (Olsen's 10,000 BTU per ft³ per hour for insulating "
            "brick, 16,000 for dense: the low end of Ward's range, about 8 hours in Olsen's IFB "
            "updraft) or a fast one (the high end of Ward's, about 6–7 hours)"
        ),
    )

    firebox: Firebox | None = Field(
        default=None,
        description=(
            "A firebox the burners fire into, rather than straight into the chamber, as Bowen "
            "Mountain's burners fire into the firebox across its front, 12 in below the floor "
            "(Olsen Fig 4-153). The burners' ports are cut in its mouth wall, spread across it "
            "at burners.up above its floor (a course up, left out); its inlet flues carry the "
            "flame into the chamber. Built as a fuel firebox is"
        ),
    )

    @model_validator(mode="after")
    def _a_firebox_for_burners(self) -> Gas:
        fb = self.firebox
        if fb is None:
            return self
        b = self.burners
        if b.walls is not None or b.places is not None or b.wall == "floor":
            raise ValueError(
                "burners firing into a firebox go in its mouth wall: leave out the burners' "
                "walls and places, and don't put them in the floor"
            )
        if fb.count != 1 or fb.grate is not None or fb.coal_pit is not None:
            raise ValueError(
                "a gas firebox is one firebox with no grate or coal pit: the burners fire into it"
            )
        if b.wanted is None or (b.port is None and b.model is None):
            raise ValueError(
                "burners firing into a firebox are laid out across its mouth wall: give their "
                "count, and their port or model"
            )
        return self

    @model_validator(mode="after")
    def _a_supply_for_the_gas(self) -> Gas:
        if self.fuel == "natural_gas" and not isinstance(self.supply, Line):
            raise ValueError(
                "natural gas comes from a line: give the supply as a line, with its pressure"
            )
        return self


class Grate(Spec):
    """The grate the fuel burns on."""

    width: Length = Field(description="Across the firebox")
    length: Length = Field(description="Along the firebox, from its mouth")
    gap: Length | None = Field(default=None, description="The clear space between its bars")


class CoalPit(Spec):
    """An open pit outside a firebox's mouth, where the stoker stands and the ash is raked out
    (Singh's 4 × 2 ft, Olsen Fig 5-10)."""

    width: Length = Field(description="Across the mouth")
    length: Length = Field(description="Out from the firebox's mouth wall")
    depth: Length | None = Field(
        default=None, description="Below the ground. Left out: not given, and said so"
    )

    @model_validator(mode="after")
    def _a_pit(self) -> CoalPit:
        sizes = [self.width, self.length] + ([self.depth] if self.depth is not None else [])
        if any(si(s, "in") <= 0 for s in sizes):
            raise ValueError("a coal pit's sizes must be more than zero")
        return self


class Firebox(Spec):
    """A firebox, where wood, coal or oil burns before the flame enters the chamber."""

    count: int = Field(default=1, ge=1, description="How many fireboxes of this size")
    chambers: list[int] | None = Field(
        default=None,
        min_length=1,
        description=(
            "In a row, the chambers it fires, from 1 at the front, one firebox of this entry in "
            "each: the himae troughs across each chamber's front of the Kyoto kilns (Olsen Fig "
            "4-28), beside a main firebox entered on its own. Left out: the front firebox, "
            "chamber 1's"
        ),
    )
    position: Literal[
        "front",
        "back",
        "left",
        "right",
        "under",
        "front-left",
        "front-right",
        "back-left",
        "back-right",
    ] = Field(
        default="front",
        description=(
            "Against which wall, or under the chamber's floor; or at a corner, on a diagonal "
            "('front-left', 'front-right', 'back-left', 'back-right'), as Singh's four fireboxes "
            "stand evenly round his round kiln (Olsen Fig 5-10). A diagonal firebox is drawn "
            "against the front or back wall, its middle on the diagonal (a round kiln's 45° line, "
            "a box kiln's corner), running out square to that wall, not turned to the diagonal"
        ),
    )
    width: Length = Field(description="Inside, across its mouth")
    length: Length = Field(description="Inside, from its mouth back")
    height: Length | None = Field(
        default=None, description="Inside, from the grate (or its floor) up to its roof"
    )
    grate: Grate | None = Field(
        default=None, description="Left out: the fuel burns on the firebox's floor"
    )
    ash_pit: Length | None = Field(
        default=None,
        description="From the grate down; left out with a grate, as deep as the firebox is tall "
        "above it, Olsen's grate at the vertical midpoint (The Kiln Book, 4th ed., p.199–200)",
    )
    step: Length | None = Field(
        default=None,
        description="From the grate up to the chamber floor beside it. Left out, 0 in: the grate "
        "level with the floor, the firebox part of the first chamber, as kilns fired for ash and "
        "flashing are; Olsen's 9–12 in drops smouldering coals into the front stacking (p.188)",
    )
    inlet: Port | None = Field(
        default=None, description="Each inlet flue from the firebox into the chamber"
    )
    inlets: int = Field(default=1, ge=1, description="How many inlet flues each firebox has")
    stoke_hole: Port | None = None
    stoke_holes: int = Field(
        default=1,
        ge=1,
        description=(
            "How many stoke holes of that size each firebox has, side by side across its mouth: "
            "Ellington's three over its air holes (Olsen Fig 4-97), Hotchkiss's three in its "
            "front (Fig 2-48)"
        ),
    )
    air: Port | None = Field(
        default=None,
        description=(
            "Each of its own air inlets, left open while it fires, in its mouth wall or door: "
            "the air holes under or beside the stoke hole, which is covered after each stoking "
            "(the owner, 2026-11-18). Ellington's three 13½ × 9 in under its stoke holes (Olsen "
            "Fig 4-97), Kitade's two 12 × 18 in air-draft and ash-pit holes (Fig 8-11), "
            "Hollyweird's 15 × 18 in inlet in its door (p.117). Left out: a grate's ash pit open "
            "at its mouth, or a floor-fired firebox's mouth (its stoke hole) taking the fuel and "
            "the air"
        ),
    )
    airs: int = Field(default=1, ge=1, description="How many air inlets each firebox has")
    air_at: Literal["below", "above"] = Field(
        default="below",
        description=(
            "Where the air inlets let the air in: 'below' the grate, into the ash pit (in place of "
            "the pit's open mouth), or 'above' it, over the fire"
        ),
    )
    roof: Literal["flat", "corbel", "roman", "sloped"] = Field(
        default="flat",
        description=(
            "'flat': the walls' layers laid flat over it. 'corbel': its side walls' brick courses "
            "stepped in over the top of its height until one brick bridges what is left, 6 in or "
            "less (Rhodes, Kilns p.101–102; TMS 402 per BIA's Corbels brief; Olsen p.49, a corbel "
            "arch spans up to 24 in). 'roman': a semicircular (Roman) arch across its width, "
            "its crown at the top of its height, the corners above the curve filled with the "
            "walls' brick, as the Phoenix kilns' fireboxes (Olsen Fig 5-67). 'sloped': "
            "its roof rising from the mouth towards the chamber at roof_slope, the wedge under "
            "the top of its height filled with brick, as Kitade's (Fig 8-11, 30°)"
        ),
    )
    roof_slope: Angle | None = Field(
        default=None,
        description=(
            "With a sloped roof: how steeply it rises from the mouth to the chamber, as an angle "
            "(Kitade's 30°, Fig 8-11). Its height is the roof's at the chamber end"
        ),
    )
    runs: Literal["along", "across"] = Field(
        default="along",
        description=(
            "Under the floor: which way it runs. 'along': from the firing end towards the flue "
            "end, side by side across the chamber, as Phoenix's (Fig 5-67). 'across': from side "
            "to side, along the front and back walls, side by side along the run with one wall "
            "between each pair, its far end under the far side wall so its inlet flues come up "
            "on the floor against it, as the fast-fire's two in an S (Olsen p.204, Fig 5-37, "
            "Fig 5-44)"
        ),
    )
    mouth: (
        Literal["front", "back", "left", "right"]
        | list[Literal["front", "back", "left", "right"]]
        | None
    ) = Field(
        default=None,
        description=(
            "Under the floor: the end it is fed from, its mouth and ash pit's mouth there: "
            "'front' or 'back' for one running along the run, 'left' or 'right' for one running "
            "across it. Left out: the front, or the left. Phoenix's is stoked from the chimney "
            "end (Fig 5-67), 'back'. Or one per firebox of this entry, front to back (or left to "
            "right): the fast-fire's S is fed from opposite sides, the front one from the right "
            "and the back one from the left (Fig 5-37), [right, left]"
        ),
    )
    inlets_at: Literal["far", "spread"] = Field(
        default="far",
        description=(
            "Under the floor: where the inlet flues rise through the floor. 'far': side by side "
            "across its far end from the mouth, as Olsen's fast-fire kiln's (p.141). 'spread': "
            "evenly along its length, one row down its middle, as the Breda kiln's and Falcone's "
            "floors have them over the firebox (Figs 6-51, 6-31)"
        ),
    )
    sill: Length | None = Field(
        default=None,
        description=(
            "The stoke hole's (the mouth's) sill: from the grate, or the firebox floor without "
            "one, up to the stoke hole's foot. Left out: at the grate, where Olsen throws the "
            "fuel (p.188). Miravet's mouth is 3 ft up (Fig 6-19)"
        ),
    )
    coal_pit: CoalPit | None = Field(
        default=None,
        description=(
            "An open pit dug outside the firebox's mouth for the stoker and the ash, as Singh's "
            "4 × 2 ft at each firebox (Fig 5-10). Reported with its size; dug, not built, so no "
            "brick is counted for it"
        ),
    )
    corbel_step: Length | None = Field(
        default=None,
        description=(
            "With a corbel roof: how far each course steps in. Left out, the most TMS 402 allows, "
            "min(h/2, d/3) of the course height h and the wall's brick thickness d"
        ),
    )
    lining: list[Layer] | None = Field(
        default=None,
        min_length=1,
        description=(
            "The firebox's own walls, hot face first, where the book builds it of other brick "
            "than the chamber, as the fast-fire's straight low-duty firebrick (Olsen Fig 5-39, "
            "'90 required'). Left out: the kiln's walls' layers"
        ),
    )

    @model_validator(mode="after")
    def _firing_fields_fit(self) -> Firebox:
        """The roof, mouth, inlets, sill and coal pit (B2): each where it can be built."""
        under = self.position == "under"
        if self.chambers is not None and (
            len(self.chambers) != self.count or len(set(self.chambers)) != self.count
        ):
            raise ValueError(f"give each of the {self.count} fireboxes its own chamber")
        if (self.roof == "sloped") != (self.roof_slope is not None):
            raise ValueError("a sloped firebox roof takes its roof_slope, and only it does")
        if self.roof_slope is not None:
            if f"{self.roof_slope.units}" not in ("degree", "radian"):
                raise ValueError("give the roof_slope as an angle, for example '30 degree'")
            if not 0 < si(self.roof_slope, "degree") < 60:
                raise ValueError("a firebox roof's slope must be more than 0 and under 60 degrees")
            if under:
                raise ValueError(
                    "a firebox under the floor is roofed by the chamber's floor: it has no roof "
                    "of its own to slope"
                )
        laid = self.mouth is not None or self.inlets_at != "far" or self.runs != "along"
        if not under and laid:
            raise ValueError(
                "mouth, inlets_at and runs are for a firebox under the floor: one against a wall "
                "is fed from across the firebox from the chamber, its inlets in the wall between"
            )
        ends = {"along": ("front", "back"), "across": ("left", "right")}[self.runs]
        mouths = self.mouth if isinstance(self.mouth, list) else [self.mouth]
        if any(m is not None and m not in ends for m in mouths):
            raise ValueError(
                f"a firebox running {self.runs} the run is fed from its {' or '.join(ends)}"
            )
        if isinstance(self.mouth, list) and len(self.mouth) != self.count:
            raise ValueError(f"give one mouth for each of the {self.count} fireboxes")
        if self.runs == "across" and (self.count > 2 or self.inlets_at != "far"):
            raise ValueError(
                "fireboxes running across under the floor are laid as the fast-fire's S: one or "
                "two, their inlets at the far end"
            )
        if self.inlets_at == "spread" and self.inlet is None:
            raise ValueError("inlets spread over the floor need their size: give the inlet")
        if self.air is None and (self.airs != 1 or self.air_at != "below"):
            raise ValueError("airs and air_at are the air inlets': give the air")
        if self.air is not None and self.air_at == "below" and self.grate is None:
            raise ValueError(
                "air below the grate needs a grate; a floor-fired firebox's air is 'above', over "
                "its floor"
            )
        if self.stoke_holes != 1 and self.stoke_hole is None:
            raise ValueError("stoke_holes counts the stoke_hole: give its size")
        if self.sill is not None:
            if self.stoke_hole is None:
                raise ValueError("a sill is the stoke hole's: give the stoke_hole")
            if si(self.sill, "in") < 0:
                raise ValueError("a stoke hole's sill can't be below the grate")
        if self.coal_pit is not None and under:
            raise ValueError(
                "a coal pit is dug outside a firebox's mouth in a wall: under the floor, the "
                "mouth's ground is the run's front or back"
            )
        if self.position in ("front-left", "front-right", "back-left", "back-right") and (
            self.count != 1
        ):
            raise ValueError("a firebox on a diagonal stands alone at its corner: give count 1")
        return self

    @model_validator(mode="after")
    def _corbel_fits(self) -> Firebox:
        if self.roof != "corbel":
            if self.corbel_step is not None:
                raise ValueError("corbel_step is for a corbel roof: give roof: corbel")
            return self
        if self.position == "under":
            raise ValueError(
                "a firebox under the floor is roofed by the chamber's floor: it has no roof of "
                "its own to corbel"
            )
        if si(self.width, "in") > 24.0:
            raise ValueError(
                f"a corbel over {si(self.width, 'in'):g} in is past the 24 in Olsen gives for a "
                "corbel arch (The Kiln Book, 4th ed., p.49), and no source gives one wider: roof "
                "it flat or with a sprung arch"
            )
        if self.corbel_step is not None and si(self.corbel_step, "in") <= 0:
            raise ValueError("each corbel course must step in by something")
        return self


class Fire(Spec):
    """Wood, coal or oil, burned in fireboxes. The chimney draws the kiln (natural draft), unless
    a blower drives the burners (forced draft)."""

    fuel: Literal["wood", "coal", "oil"] = "wood"
    purpose: Literal["heat", "smoke"] = Field(
        default="heat",
        description="'smoke': a small firebox stoked with kindling to reduce a kiln the elements "
        "or burners heat, 'not to add heat' (Olsen, The Kiln Book, 4th ed., p.250, Fig. 9-25)",
    )
    fireboxes: list[Firebox] = Field(min_length=1)
    forced: bool = Field(
        default=False, description="A blower drives the air, as forced-oil burners do"
    )
    oil_burners: int | None = Field(default=None, ge=1, description="Oil burners or drip units")
    oil_rate: Flow | None = Field(
        default=None, description="Each oil burner's flow at full fire, for example '2 gallon/hour'"
    )

    @model_validator(mode="after")
    def _oil_with_oil(self) -> Fire:
        if self.fuel != "oil" and (self.oil_burners is not None or self.oil_rate is not None):
            raise ValueError("oil burners and their rate are for oil firing")
        if self.purpose == "smoke" and self.fuel != "wood":
            raise ValueError("a smoke firebox burns wood (Olsen p.250)")
        return self


class Heat(Spec):
    electric: Electric | None = None
    gas: Gas | None = None
    fire: Fire | None = Field(default=None, description="Wood, coal or oil in fireboxes")

    @model_validator(mode="after")
    def _some_heat(self) -> Heat:
        if self.electric is None and self.gas is None and self.fire is None:
            raise ValueError("give the kiln a heat source: electric, gas, a fire, or more than one")
        if (
            self.fire is not None
            and self.fire.purpose == "smoke"
            and self.electric is None
            and self.gas is None
        ):
            raise ValueError("a smoke firebox doesn't heat the kiln: give it elements or burners")
        return self


class Section(Spec):
    """A flue's or a chimney's inside cross-section: round, by its diameter, or a rectangle, by its
    two sides."""

    diameter: Length | None = None
    width: Length | None = None
    depth: Length | None = None

    @model_validator(mode="after")
    def _one_shape(self) -> Section:
        sides = (self.width, self.depth)
        if self.diameter is not None and any(s is not None for s in sides):
            raise ValueError("give a section a diameter, or a width and a depth, not both")
        if self.diameter is None and any(s is None for s in sides):
            raise ValueError("give a section a diameter, or both a width and a depth")
        if any(si(s, "in") <= 0 for s in (self.diameter, *sides) if s is not None):
            raise ValueError("a section's sizes must be more than zero")
        return self

    def area_in2(self) -> float:
        """The inside area, in²."""
        if self.diameter is not None:
            return math.pi / 4 * si(self.diameter, "in") ** 2
        assert self.width is not None
        assert self.depth is not None
        return si(self.width, "in") * si(self.depth, "in")


class Chimney(Spec):
    """A chimney as built: how tall, and its inside section."""

    height: Length = Field(
        description=(
            "From the chamber floor to the chimney's top; with height_most, the least of a band"
        )
    )
    height_most: Length | None = Field(
        default=None,
        description=(
            "Where the book only bounds the height, the band's most, height its least: Conrad's "
            "55–119 in, its top cut off in Fig 4-140; the anagama's flue rising 72–145 in to the "
            "hill (Fig 4-5). Left out: height alone"
        ),
    )
    inside: Section | None = Field(
        default=None, description="Inside, at the base. Left out: the size the engine works out"
    )
    top: Section | None = Field(
        default=None,
        description="Inside, at the top, for a chimney that tapers. Left out: as at the base",
    )

    @model_validator(mode="after")
    def _a_band(self) -> Chimney:
        if self.height_most is not None and si(self.height_most, "in") < si(self.height, "in"):
            raise ValueError("a chimney's height_most can't be under its height, the band's least")
        return self


# ---- Openings: exit flues, flues between chambers, dampers, chimneys, vents, salt ports ----------

type Through = Literal["front", "back", "left", "right", "floor", "roof"]


class HoleSpot(Spec):
    """Where one hole of a set goes. In a wall: ``across`` from the middle of the wall, to your
    right standing outside and facing it, and ``up`` from the chamber floor to the hole's centre.
    In the floor or the roof: ``across`` from the middle of the chamber, to your right facing the
    back wall from the front, and ``along`` from the middle towards the back."""

    across: Length = Field(default_factory=lambda: Q_(0, "in"))
    along: Length = Field(default_factory=lambda: Q_(0, "in"))
    up: Length | None = Field(
        default=None, description="In a wall only. Left out: the hole's foot on the floor"
    )


class Holes(Spec):
    """A set of holes of one size through one wall, the floor or the roof."""

    through: Through = Field(description="The wall, the floor or the roof they go through")
    port: Port = Field(description="Each hole's size")
    count: int | None = Field(
        default=None, ge=1, le=200, description="How many. Left out: one, or one per place"
    )
    places: list[HoleSpot] | None = Field(
        default=None,
        min_length=1,
        description=(
            "Where each one goes. Left out: spread evenly along a wall at its foot, or in an even "
            "grid over the floor or the roof"
        ),
    )

    @model_validator(mode="after")
    def _a_place_each(self) -> Holes:
        if self.places is not None and self.count is not None and len(self.places) != self.count:
            raise ValueError(
                f"give a place for each of the {self.count} holes, not {len(self.places)}"
            )
        in_wall = self.through not in ("floor", "roof")
        for p in self.places or []:
            if in_wall and si(p.along, "in") != 0:
                raise ValueError("a hole in a wall has no along: give its across and up")
            if not in_wall and p.up is not None:
                raise ValueError("a hole in the floor or the roof has no up: give across and along")
        return self

    @property
    def wanted(self) -> int:
        if self.count is not None:
            return self.count
        return len(self.places) if self.places is not None else 1

    def area_in2(self) -> float:
        """One hole's area, in²."""
        w, h = self.port.size_in()
        return math.pi * w * w / 4 if self.port.round else w * h

    def total_in2(self) -> float:
        return self.wanted * self.area_in2()


class BetweenFlues(Spec):
    """The flue holes through each wall between chambers, in place of Olsen's standard 4½ × 9 in
    flues 9 in apart (p.96, p.45)."""

    count: int = Field(ge=1, le=40, description="How many in each wall between chambers")
    port: Port = Field(description="Each one's width across the kiln and its height")
    sill: Length | None = Field(
        default=None,
        description=(
            "From the higher chamber's floor up to the flues' foot, where they don't start at "
            "the floor: Hollyweird's 15½–18 in (Figs 4-113, 4-114). Left out: at the floor"
        ),
    )


class Damper(Spec):
    """The chimney's damper as built: a shelf in a slot in the chimney, or a slab on its top."""

    kind: Literal["slot", "top"] = Field(
        default="slot",
        description="'slot': a shelf slid into a slot in the chimney; 'top': a slab over its top",
    )
    port: Port | None = Field(
        default=None,
        description=(
            "With a slot: the slot's width and height. Left out: one course high and 3 in wider "
            "than the chimney inside"
        ),
    )
    up: Length | None = Field(
        default=None,
        description=(
            "With a slot: from the chamber floor to its foot. Left out: a foot above the flue"
        ),
    )
    states: list[PortState] | None = Field(
        default=None,
        min_length=1,
        description=(
            "How far open it stands over the firing, as a share of the chimney's passage, where "
            "the book logs it: the fast-fire's ¾ closed at the start, ½, ¾ and fully open by the "
            "clock (Olsen p.309), Anderson Ranch's ¼, ½ and ¾ open (Table 5-2). Given without "
            "the damper's size, which the book doesn't print. Left out: not logged"
        ),
    )

    @model_validator(mode="after")
    def _a_slot_or_a_top(self) -> Damper:
        if self.kind == "top" and (self.port is not None or self.up is not None):
            raise ValueError("a damper on the chimney's top has no slot: leave out its port and up")
        timed = [
            (s.stage, None if s.hours is None else tuple(si(t, "hour") for t in s.hours))
            for s in self.states or []
        ]
        if len(timed) != len(set(timed)):
            raise ValueError("give each of the damper's states once")
        return self


class Openings(Spec):
    """Holes in the kiln that aren't the draft's: vent holes in a dome or roof, salt ports and
    vapour holes. Each is cut through the lining and taken out of the brick count."""

    vents: list[Holes] | None = Field(
        default=None, min_length=1, description="Vent or cooling holes, as in a dome"
    )
    salt_ports: list[Holes] | None = Field(
        default=None, min_length=1, description="Ports for throwing in salt"
    )
    vapour_holes: list[Holes] | None = Field(
        default=None, min_length=1, description="Vapour holes, as in an arch"
    )

    def all(self) -> list[tuple[str, Holes]]:
        """Each set with its kind's name."""
        return [
            (name, h)
            for name, sets in (
                ("vent", self.vents),
                ("salt port", self.salt_ports),
                ("vapour hole", self.vapour_holes),
            )
            for h in sets or []
        ]


class Draft(Spec):
    """How the flame travels through the kiln to the chimney."""

    type: Literal["cross", "down", "up"]
    flue_wall: WallFace = Field(default="back", description="Where the gases leave (cross-draft)")
    run_to_chimney: Length = Field(
        default_factory=lambda: Q_(9, "in"),
        description="From the outside of the flue wall to the chimney's base",
    )
    flue_port: Port | None = Field(
        default=None,
        description=(
            "The exit flue's size. Left out: Ward's area, a whole number of courses high, at the "
            "foot of the flue wall (or square, in the roof of an up-draft)"
        ),
    )
    flue_across: Length | None = Field(
        default=None,
        description=(
            "From the middle of the flue wall to the flue's centre, to your right facing the wall "
            "from outside; the chimney moves with it. Left out: in the middle"
        ),
    )
    chimney: Chimney | None = Field(
        default=None,
        description=(
            "The chimney as built, to check against Olsen's rules. Left out: the engine sizes it"
        ),
    )
    exits: list[Holes] | None = Field(
        default=None,
        min_length=1,
        description=(
            "The exit flues as built, any count and size, through the walls, the floor or the "
            "roof; their areas add up to the flue area the rules use. Give this or flue_port"
        ),
    )
    connection: Port | None = Field(
        default=None,
        description=(
            "The flue (duct or channel) from the kiln into the chimney. Left out: the exit flue's "
            "size, or Ward's area with several exits"
        ),
    )
    chimneys: int = Field(
        default=1,
        ge=1,
        le=6,
        description="How many chimneys of this size, side by side along the flue wall",
    )
    chimney_through: Literal["beside", "crown"] = Field(
        default="beside",
        description="'beside': standing outside the flue wall; 'crown': rising through the roof",
    )
    damper: Damper | None = Field(
        default=None, description="Left out: a shelf in a slot about a foot above the flue"
    )
    passive_air: Port | None = Field(
        default=None,
        description="A passive air hole (a passive damper) through the chimney's foot",
    )
    between: BetweenFlues | None = Field(
        default=None,
        description=(
            "The flues through each wall between chambers. Left out: Olsen's standard 4½ × 9 in, "
            "9 in apart, as many as fit"
        ),
    )

    @model_validator(mode="after")
    def _flue_in_a_wall(self) -> Draft:
        if self.type == "up" and self.flue_across is not None:
            raise ValueError("an up-draft's flue is in the roof, so it has no flue_across")
        if self.exits is not None and (self.flue_port is not None or self.flue_across is not None):
            raise ValueError(
                "give the exit flues as exits, or one flue as flue_port and flue_across, not both"
            )
        if self.chimney_through == "crown" and self.chimneys > 1:
            raise ValueError("one chimney rises through the crown: give chimneys: 1")
        return self

    def exit_area_in2(self) -> float | None:
        """The stated exit flues' areas added up (in²), or None when none are stated."""
        if self.exits is not None:
            return sum(h.total_in2() for h in self.exits)
        if self.flue_port is not None:
            w, h = self.flue_port.size_in()
            return math.pi * w * w / 4 if self.flue_port.round else w * h
        return None

    def exit_sum_text(self) -> str:
        """How the stated exit flues add up, for the working."""
        assert self.exits is not None
        parts = []
        for h in self.exits:
            w, ht = h.port.size_in()
            size = f"{w:g} in round" if h.port.round else f"{w:g} × {ht:g} in"
            parts.append(f"{h.wanted} × {size} ({h.area_in2():.1f} in²) in the {h.through}")
        return " + ".join(parts)


class Shell(Spec):
    """The kiln's outside skin. Its finish sets how much heat it radiates."""

    finish: Literal["painted", "oxidised_steel", "rolled_steel_sheet"] = "oxidised_steel"


class Site(Spec):
    ambient: Temperature = Field(
        default_factory=lambda: Q_(70, "degF"), description="The air around the kiln"
    )
    coldest_ambient: Temperature | None = Field(
        default=None, description="The coldest air the kiln will be fired in"
    )
    elevation: Length | None = Field(
        default=None,
        description=(
            "The site's height above sea level. Thinner air weakens burners and draft (Olsen "
            "p.81, p.230). Left out: sea level"
        ),
    )
    electricity_price: EnergyPrice | None = None
    propane_price: VolumePrice | None = None
    natural_gas_price: GasPrice | None = Field(
        default=None,
        description=(
            "Your natural gas rate, from the bill: per therm (for example '1.5822 USD/therm'), "
            "per kWh or MJ, or per ft³ or m³ (taken at 1000 BTU/ft³, Olsen p.230). No default: "
            "left out, the firing's cost isn't given"
        ),
    )
    wood: WoodFuel | None = Field(
        default=None,
        description=(
            "Your wood: its heating value, moisture and the firebox's efficiency, all your own "
            "estimates (docs/research/wood-fuel.md lists sourced starting values). No default: "
            "left out, the wood per firing isn't given"
        ),
    )
    materials_budget: Money | None = None


class WoodFuel(Spec):
    """The wood a kiln burns, as the user estimates it. Nothing here has a default: wood varies
    by species, moisture and how it is stacked (docs/research/wood-fuel.md)."""

    heating_value: HeatingValue = Field(
        description=(
            "Net (lower) heating value of the oven-dry wood, for example '19 MJ/kg' (Forest "
            "Research's oven-dry wood) or '8600 BTU/lb'"
        )
    )
    moisture: Share = Field(
        description=(
            "Moisture content on the wet basis: water ÷ (wood + water), for example '20 percent' "
            "for air-dried logs"
        )
    )
    firebox_efficiency: Share = Field(
        description=(
            "The share of the wood's net heat, at its moisture, that goes into the kiln's walls "
            "and ware; the rest leaves up the chimney. No sourced value for a kiln firebox exists"
        )
    )
    cord_weight: Density | None = Field(
        default=None,
        description=(
            "Oven-dry weight of a stacked cord of your wood, for example '2250 lb/cord'. Left "
            "out: the wood is given by weight only"
        ),
    )
    price: VolumePrice | None = Field(
        default=None,
        description="What a cord costs you, for example '250 USD/cord'. Needs cord_weight",
    )

    @model_validator(mode="after")
    def _in_range(self) -> WoodFuel:
        if si(self.heating_value, "J/kg") <= 0:
            raise ValueError("the wood's heating value must be more than zero")
        if not 0 <= si(self.moisture, "") < 1:
            raise ValueError("the wood's moisture must be at least 0 % and under 100 % (wet basis)")
        if not 0 < si(self.firebox_efficiency, "") <= 1:
            raise ValueError("the firebox efficiency must be more than 0 % and at most 100 %")
        if self.cord_weight is not None and si(self.cord_weight, "kg/m**3") <= 0:
            raise ValueError("the cord weight must be more than zero")
        if self.price is not None and self.cord_weight is None:
            raise ValueError("a price per cord needs the cord_weight, to turn weight into cords")
        return self


class Allowances(Spec):
    """What is bought over the count in the kiln, for breakage, spills and mistakes. Left out, each
    takes its sourced default (docs/research/brick-waste.md); give your own from experience."""

    brick: Share | None = Field(
        default=None,
        description="Over the bricks counted, whole and cut. Left out: 5 % (BIA Technical Note 10)",
    )
    shaped: Share | None = Field(
        default=None,
        description="Over the arch and wedge bricks counted. Left out: 5 %, as for straights",
    )
    castable: Share | None = Field(
        default=None,
        description=(
            "Over the castable a lining needs, bought or mixed. Left out: 5 % (PCO Refractories "
            "application instructions, 10 % or more in hard conditions)"
        ),
    )
    sheet: Share | None = Field(
        default=None,
        description="Over the blanket and board area. Left out: none, as no source gives one",
    )

    @model_validator(mode="after")
    def _between_none_and_all(self) -> Allowances:
        for name in ("brick", "shaped", "castable", "sheet"):
            value = getattr(self, name)
            if value is not None and not 0 <= si(value, "") < 1:
                raise ValueError(f"the {name} allowance must be at least 0 % and under 100 %")
        return self


class MixPart(Spec):
    """One ingredient of a castable, by its mass in one batch."""

    ingredient: str = Field(description="An ingredient id from the library, for example 'kyanite'")
    mass: Mass = Field(description="How much goes into one batch")
    density: Density | None = Field(
        default=None,
        description=(
            "The ingredient's true (particle) density, for an ingredient whose density the "
            "library doesn't have"
        ),
    )
    price: MassPrice | None = Field(
        default=None, description="What it costs, for the materials list"
    )


class Measured(Spec):
    """What test pieces of the mix measured, after firing. These replace the estimates."""

    fired_density: Density | None = None
    linear_shrinkage: float | None = Field(
        default=None, ge=-5, le=20, description="Linear shrinkage after firing, % (negative grows)"
    )
    fired_to: Temperature | None = Field(default=None, description="The test pieces' firing")


class CastableMix(Spec):
    """A castable mixed by the builder: its recipe for one batch. A lining layer uses it by id."""

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$", description="How lining layers name it")
    name: str = Field(min_length=1)
    ingredients: list[MixPart] = Field(min_length=1)
    water: Mass = Field(description="Water added to one batch")
    foam: float | None = Field(
        default=None,
        ge=0,
        le=85,
        description="Air folded in as foam, % of the cast volume",
    )
    measured: Measured | None = None


# --- Chambers and shell: sizes along a row, widths along a run, the door's hanging -------------


class ChamberSize(Spec):
    """One chamber of a row whose chambers differ (chamber.sizes)."""

    depth: Length = Field(description="Inside, front to back, along the draft")
    height: Length | None = Field(
        default=None,
        description="Floor to the springline, where it isn't the chamber's height",
    )
    rise: Length | None = Field(
        default=None,
        description="Its arch's or dome's rise over the springline, where it isn't the roof's",
    )
    width: Length | None = Field(
        default=None, description="Its inside width, where it isn't the chamber's"
    )
    widths: list[WidthAt] | None = Field(
        default=None,
        min_length=2,
        description=(
            "Its plan width at stations from its own front wall, where it changes along its "
            "depth: Hollyweird's back chamber narrowing into the chimney (Olsen Fig 4-110)"
        ),
    )
    step: Length | None = Field(
        default=None,
        description=(
            "Its floor above the floor of the chamber before it, at the wall between; negative "
            "where it is lower. Left out: as the slope sets it, else level (Hollyweird's steps, "
            "Fig 4-110)"
        ),
    )
    fall: Length | None = Field(
        default=None,
        description=(
            "How far its floor drops from its front wall to its back wall (negative: rises), "
            "where it isn't level: Hollyweird's back chamber falling toward its chimney (the "
            "owner, 2026-11-18)"
        ),
    )
    peak_at: Share | None = Field(
        default=None,
        description=(
            "Its arch's peak, how far along its span from the front springing, where it isn't the "
            "roof's (roof.peak_at): Bidai's three arches peaking 49, 62 and 56 % along their "
            "chambers (Olsen Fig 4-36, scaled)"
        ),
    )

    @model_validator(mode="after")
    def _positive(self) -> ChamberSize:
        if self.peak_at is not None and not 0 < si(self.peak_at, "") < 1:
            raise ValueError("an arch's peak stands between its springings, 0 to 100 % along")
        if si(self.depth, "in") <= 0:
            raise ValueError("a chamber's depth must be more than 0")
        if self.width is not None and si(self.width, "in") <= 0:
            raise ValueError("a chamber's width must be more than 0")
        if self.width is not None and self.widths is not None:
            raise ValueError("give a chamber one width, or its widths along it, not both")
        if self.height is not None and si(self.height, "in") <= 0:
            raise ValueError("a chamber's height must be more than 0")
        if self.rise is not None and si(self.rise, "in") <= 0:
            raise ValueError("a chamber's rise must be more than 0")
        return self


class WidthAt(Spec):
    """The chamber's inside width at a station along its depth (chamber.widths)."""

    at: Length = Field(description="From the inside of the front wall, along the chamber")
    width: Length = Field(description="The inside width there")
    crown: Length | None = Field(
        default=None,
        description=(
            "From the floor there up to the roof's inside crown, where the book prints it: "
            "Kannofen's 1.82, 1.69, 1.56 and 1.43 m over its four arch sections (Olsen Fig 6-37). "
            "Left out: the chamber's height and the roof's rise"
        ),
    )
    floor: Length | None = Field(
        default=None,
        description=(
            "The floor there above the floor at the front wall, where it steps: Kannofen's +15, "
            "+26 and +38 cm (Fig 6-37). Left out: as the chamber's slope sets it"
        ),
    )

    @model_validator(mode="after")
    def _a_crown_above_the_floor(self) -> WidthAt:
        if self.crown is not None and si(self.crown, "in") <= 0:
            raise ValueError("a station's crown must stand above its floor")
        return self


class HungDoor(Spec):
    """A door hung on its own frame from an overhead beam on trolleys (Olsen, 4th ed. Fig 6-64,
    Kaneko's: an I-beam, two half-ton trolleys, spring latches)."""

    trolleys: int = Field(ge=1, description="How many trolleys carry it")
    trolley_rating: Mass = Field(
        description="Each trolley's rated load, from its maker, for example '1000 lb' (half a ton)"
    )

    @model_validator(mode="after")
    def _rated(self) -> HungDoor:
        if si(self.trolley_rating, "lb") <= 0:
            raise ValueError("a trolley's rating must be more than 0")
        return self


class Kiln(Spec):
    """A kiln design: everything the user decides, and nothing that is calculated."""

    schema_version: Literal[1] = Field(default=SCHEMA_VERSION, alias="schema")
    name: str = Field(min_length=1)
    units: Literal["us", "metric"] = Field(default="us", description="How results are shown")
    firing: Firing
    chamber: Chamber
    roof: Roof = Field(default_factory=FlatRoof)
    loading: Loading = Field(default_factory=Loading)
    lining: Lining
    shell: Shell = Field(default_factory=Shell)
    heat: Heat
    draft: Draft | None = None
    spy_holes: SpyHoles | None = None
    stoke_holes: list[PlacedHole] | None = Field(
        default=None,
        min_length=1,
        description=(
            "Stoke holes into the chambers themselves, beside any firebox's: in a tube's side or "
            "vault, a side wall of each chamber in a row, or bricked into a door, as the "
            "side-stoked climbing and tube kilns have them (Olsen Figs 4-7, 4-10, 4-46, 4-96). "
            "They are covered after each stoking, so they aren't air inlets (the owner, "
            "2026-11-18)"
        ),
    )
    air_inlets: list[PlacedHole] | None = Field(
        default=None,
        min_length=1,
        description=(
            "Air inlets into the chambers themselves, left open while firing: a side-stoked "
            "chamber's air intake under its stoke hole (Olsen Fig 8-10: the stoke hole above the "
            "air intake and fire-pit access), an air hole in a door's bricking, a tube under a "
            "second grate (Hollyweird's 5 in, p.116). A chamber with none takes its air from the "
            "chambers before it"
        ),
    )
    openings: Openings | None = Field(
        default=None, description="Vent holes, salt ports and vapour holes"
    )
    site: Site = Field(default_factory=Site)
    castables: list[CastableMix] | None = Field(
        default=None, min_length=1, description="Castables you mix yourself"
    )
    allowances: Allowances = Field(
        default_factory=Allowances, description="What to buy over the count, for waste"
    )

    @model_validator(mode="after")
    def _mixes_named_once(self) -> Kiln:
        ids = [m.id for m in self.castables or []]
        if len(ids) != len(set(ids)):
            raise ValueError("each castable needs its own id")
        return self

    def _floor_fits_inside(self) -> None:
        """A floor slab inside the walls: only in a round wall of 2½ or 3 in brick cut to the
        angle, laid in 4½ in courses, as electric kilns are (electric-kiln-survey.md), and no
        thicker than the course it sits in."""
        c = self.chamber
        cut = c.rings == "cut" or (c.rings is None and self.heat.electric is not None)
        hot = si(self.lining.walls[0].thickness, "in")
        if c.shape != "round" or not cut or not any(abs(hot - t) < 0.04 for t in (2.5, 3.0)):
            raise ValueError(
                "a floor inside the walls (chamber.floor_inside) is for a round wall of 2½ or 3 "
                "in brick cut to the angle, in 4½ in courses, as electric kilns are built "
                "(Paragon's TnF-27-3): no source shows it in another wall"
            )
        floor = sum(si(x.thickness, "in") for x in self.lining.for_face("floor"))
        if floor > FLOOR_COURSE_IN + 1e-6:
            raise ValueError(
                f"a floor inside the walls sits in their lowest {FLOOR_COURSE_IN:g} in course, so "
                f"it can be at most {FLOOR_COURSE_IN:g} in thick; this one is {floor:g} in"
            )

    @model_validator(mode="after")
    def _holes_it_can_cut(self) -> Kiln:
        """Spy and stoke holes placed by the design (B2): in a chamber the kiln has, through a
        roof that is built, and only into a box chamber's walls or roof."""
        extra = (self.spy_holes.holes if self.spy_holes else None) or []
        for what, h in [("spy hole", h) for h in extra] + [
            ("stoke hole", h) for h in self.stoke_holes or []
        ]:
            if h.chamber > self.chamber.chambers:
                raise ValueError(
                    f"a {what} is in chamber {h.chamber}, but the kiln has {self.chamber.chambers}"
                )
            if h.wall == "roof" and isinstance(self.roof, OpenTop):
                raise ValueError(f"an open top has no roof for a {what} to go through")
            if self.chamber.shape == "round" or self.chamber.outline is not None:
                raise ValueError(
                    f"a {what} placed by the design is laid out in a box chamber's straight walls "
                    "or roof: on a round or curved plan, use spy_holes.places"
                )
            w, ht = h.port.size_in()
            across, along = abs(si(h.across, "in")), abs(si(h.along, "in"))
            width, depth = si(self.chamber.width, "in"), si(self.chamber.depth, "in")
            if h.wall == "roof" and (across + w / 2 > width / 2 or along + ht / 2 > depth / 2):
                raise ValueError(
                    f"a {what} through the roof, {w:g} × {ht:g} in, {across:g} in across and "
                    f"{along:g} in along, reaches past its chamber's {width:g} × {depth:g} in"
                )
            in_row = self.chamber.chambers > 1 or arches_along(self)
            if in_row and h.wall in ("left", "right") and across + w / 2 > depth / 2:
                raise ValueError(
                    f"a {what} in the {h.wall} wall of chamber {h.chamber}, {w:g} in wide and "
                    f"{across:g} in off the middle, reaches past the chamber's {depth:g} in"
                )
            if in_row and h.wall in ("front", "back"):
                end = 1 if h.wall == "front" else self.chamber.chambers
                if h.chamber != end:
                    raise ValueError(
                        f"the {h.wall} wall is chamber {end}'s: a {what} in it is in that chamber"
                    )
        gas = self.heat.gas
        off = gas.burners.corner_offset if gas is not None else None
        if off is not None and gas is not None:
            short = min(si(self.chamber.width, "in"), si(self.chamber.depth, "in"))
            if si(off, "in") >= short / 2:
                raise ValueError(
                    f"the floor burners' corner offset must be less than half the shorter inside "
                    f"wall, {short / 2:g} in"
                )
            if gas.burners.per_side is None:
                raise ValueError("a corner offset sets in burners by side and end: give per_side")
        return self

    @model_validator(mode="after")
    def _a_setting_that_fits(self) -> Kiln:
        setting = self.firing.setting
        if setting is None:
            return self
        sh = setting.shelves
        layer = si(sh.thickness, "in") + (
            si(setting.posts.height, "in") if setting.posts is not None else 0.0
        )
        stack, height = sh.layers * layer, si(self.chamber.height, "in")
        if stack > height + 1e-9:
            raise ValueError(
                f"{sh.layers} layers of shelves, each {layer:g} in with its posts, stand "
                f"{stack:g} in high: more than the chamber's {height:g} in"
            )
        return self

    @model_validator(mode="after")
    def _a_roof_it_can_build(self) -> Kiln:
        powered = self.heat.gas is not None or self.heat.electric is not None
        if isinstance(self.roof, OpenTop) and powered:
            raise ValueError(
                "an open top's heat loss isn't worked out, so burners or elements can't be sized "
                "for it: fire it with wood, coal or oil, or give it a roof"
            )
        if self.chamber.floor_inside:
            self._floor_fits_inside()
        if self.chamber.shape == "round":
            if isinstance(self.roof, SprungArch | CatenaryArch):
                raise ValueError("a round chamber takes a dome or a flat roof, not an arch")
            if self.heat.electric is not None and self.chamber.rings not in (None, "cut"):
                raise ValueError(
                    "elements in a round kiln are designed only in a faceted wall, straights cut "
                    "to the angle (chamber.rings: cut), as electric kilns are built; not in a "
                    "curved one"
                )
            if isinstance(self.roof, Dome):
                rise, radius = si(self.roof.rise, "in"), si(self.chamber.width, "in") / 2
                if not 0 < rise <= radius:
                    raise ValueError(
                        "a round chamber's dome must rise more than 0 and at most its radius, "
                        f"{radius:g} in (a hemisphere)"
                    )
            return self
        if isinstance(self.roof, SprungArch):
            along = arches_along(self)
            rise = si(self.roof.rise, "in")
            one = self.roof.along  # one chamber's arch along its depth
            span = si(self.chamber.depth if one else self.chamber.width, "in")
            if not 0 < rise <= span / 2:
                raise ValueError(
                    "a sprung arch's rise must be more than 0 and at most half its span, the "
                    f"chamber's {'depth' if one else 'width'}, {span / 2:g} in: past that it "
                    "isn't a segment of a circle"
                )
            if one and self.chamber.chambers > 1:
                raise ValueError(
                    "chambers in a row have their arches along the draft already: leave out along"
                )
            if self.roof.building_frame and (
                self.chamber.chambers > 1
                or self.chamber.shape != "box"
                or self.roof.crossing is not None
            ):
                raise ValueError(
                    "a building frame is worked out for one box chamber's arch only: no frame is "
                    "sized for chambers in a row, crossing vaults or a curved plan"
                )
            if self.roof.front_springline is not None:
                from kilndesigner.shape import uneven_refusal

                front = si(self.roof.front_springline, "in")
                if front <= 0:
                    raise ValueError(
                        "the arch's front springline must be above the floor, more than 0"
                    )
                why = uneven_refusal(span, rise, si(self.chamber.height, "in") - front)
                if why is not None:
                    raise ValueError(why)
            layers = len(self.lining.for_face("roof"))
            if self.roof.ring > layers:
                raise ValueError(
                    f"the arch's ring can't be {self.roof.ring} layers: the roof has {layers}"
                )
            # The arch's skewbacks stand on the side walls, and a door or car is a whole wall;
            # chambers in a row under arches along the draft spring from their front and back
            # walls instead, and take a door in part of a side wall, as climbing kilns do (Olsen
            # Figs 4-36, 4-45; door-openings.md)
            side_door = self.loading.face in ("left", "right") and self.loading.opening is not None
            if self.roof.tube and side_door and not self.roof.buttressed:
                raise ValueError(
                    "a tube's doors are in its side, through the springing of its vault, which is "
                    "turned as an arch over each, with a 'supporting wall in front of all doors' "
                    "(Tamba, Olsen Figs 4-11, 4-15): the vault's thrust over the door has no wall "
                    "under it, so the masonry must hold it. Buttress the vault (roof.buttressed), "
                    "or put the door in the front or back wall"
                )
            if self.loading.face in ("left", "right") and not (
                (along or self.roof.tube) and side_door
            ):
                what = "the car" if self.loading.type == "car" else "the door"
                raise ValueError(
                    f"a sprung arch springs from the left and right walls, so {what} can't be "
                    f"the {self.loading.face} wall: nothing would carry the arch over it. Put it "
                    "in the front or back wall, under the arch's end"
                )
        if isinstance(self.roof, Dome):
            layers = len(self.lining.for_face("roof"))
            if self.roof.ring > layers:
                raise ValueError(
                    f"the dome's ring can't be {self.roof.ring} layers: the roof has {layers}"
                )
            rise = si(self.roof.rise, "in")
            corner = math.hypot(si(self.chamber.width, "in"), si(self.chamber.depth, "in")) / 2
            # A curved plan's dome is checked against the plan's reach (_a_plan_it_can_build)
            if self.chamber.outline is None and not 0 < rise < corner:
                raise ValueError(
                    "a dome's rise must be more than 0 and less than half the chamber's diagonal, "
                    f"{corner:.1f} in, or it would bulge out past the walls"
                )
        if isinstance(self.roof, CatenaryArch):
            if self.heat.electric is not None:
                raise ValueError(
                    "elements in a catenary kiln aren't designed here, because its walls curve: "
                    "fire it with gas"
                )
            walls: list[tuple[str, str]] = [("the door or car", self.loading.face)]
            gas = self.heat.gas
            if gas is not None:
                if gas.burners.places is None:
                    walls += [("the burners", w) for w in gas.burners.spread_over]
                for p in gas.burners.places or []:
                    walls.append(("a burner", p.wall))
            for p in (self.spy_holes.places if self.spy_holes else None) or []:
                walls.append(("a spy hole", p.wall))
            for h in (self.spy_holes.holes if self.spy_holes else None) or []:
                walls.append(("a spy hole", h.wall))
            for h in self.stoke_holes or []:
                walls.append(("a stoke hole", h.wall))
            if self.draft is not None and self.draft.type != "up":
                walls.append(("the flue", self.draft.flue_wall))
            for what, wall in walls:
                if wall in ("left", "right"):
                    raise ValueError(
                        f"a catenary arch is its own side walls, so {what} can't go in the {wall} "
                        "wall: use the front or back wall"
                    )
        return self

    @model_validator(mode="after")
    def _a_plan_it_can_build(self) -> Kiln:
        """A curved plan (chamber.outline) is laid out for one level, straight box chamber under
        a dome or a flat roof, fired with fuel: the shapes that have been checked (ADR 0009)."""
        c, roof = self.chamber, self.roof
        if isinstance(roof, Dome) and roof.crown_at is not None and c.outline is None:
            raise ValueError("a dome's crown_at is for a curved plan (chamber.outline)")
        if c.outline is None:
            return self
        if c.shape != "box" or c.chambers > 1 or c.slope is not None or c.bend is not None:
            raise ValueError(
                "a curved plan (chamber.outline) is laid out for one level, straight chamber: "
                "leave out its shape, chambers, slope and bend"
            )
        if not isinstance(roof, Dome | FlatRoof):
            raise ValueError(
                "a curved plan takes a dome or a flat roof: an arch or vault over a teardrop or "
                "an oval isn't described here (docs/planning/complex-curves.md)"
            )
        if self.heat.electric is not None:
            raise ValueError(
                "elements are laid out along straight walls only, not round a curved plan: fire "
                "it with gas or fuel"
            )
        from kilndesigner.form import crown_of, plan_of

        try:
            plan = plan_of(self, "in")
        except ValueError as e:
            raise ValueError(f"the chamber's {c.outline.shape} can't be drawn: {e}") from e
        w, d = si(c.width, "in"), si(c.depth, "in")
        x0, x1, y0, y1 = plan.bounds
        if x1 - x0 > w * 1.001 or y1 - y0 > d * 1.001:
            raise ValueError(
                f"the {c.outline.shape} is {x1 - x0:.1f} × {y1 - y0:.1f} in, larger than the "
                f"chamber's {w:g} × {d:g} in: make its sides' radius larger"
            )
        from kilndesigner.outline import offset

        walls = sum(si(x.thickness, "in") for x in self.lining.walls)
        try:
            offset(plan, walls)
        except ValueError as e:
            raise ValueError(f"the walls can't follow the {c.outline.shape}: {e}") from e
        if isinstance(roof, Dome):
            if not roof.buttressed:
                raise ValueError(
                    "a dome over a curved plan is held by masonry here (roof.buttressed: true), as "
                    "Olsen's cast domes are, the walls buttressed with stones and concrete "
                    "(Calimpong, Fig 4-145; Gulgong, Fig 4-124; p.186): the frame's buttress "
                    "angles run along straight walls (steel-design.md §S5), and no source sizes "
                    "steel round a teardrop or an oval"
                )
            crown = crown_of(self, "in")
            try:
                far = plan.farthest(crown)
                plan.reach(0.0, crown)
            except ValueError:
                raise ValueError("the dome's crown (crown_at) must stand over the plan") from None
            if not plan.sees_all(crown):
                raise ValueError(
                    "the dome's crown (crown_at) must see the whole plan: from where it stands, "
                    "the neck's reverse curve hides part of the wall, and the dome is laid out as "
                    "a surface over each direction from the crown"
                )
            rise = si(roof.rise, "in")
            if not 0 < rise < far:
                raise ValueError(
                    f"the dome's rise must be more than 0 and less than {far:.1f} in, the plan's "
                    "farthest reach from its crown, or it would bulge out past the walls"
                )
        return self

    @model_validator(mode="after")
    def _a_lid_it_can_build(self) -> Kiln:
        if self.loading.type != "lid":
            return self
        if (
            self.chamber.shape != "round"
            or self.heat.electric is None
            or not isinstance(self.roof, FlatRoof)
        ):
            raise ValueError(
                "a lid is laid out only on a round electric kiln with a flat roof, the lid, as "
                "top-loaders are built (electric-kiln-survey.md): use a door, or make it round, "
                "electric and flat-roofed"
            )
        if self.loading.opening is not None or self.lining.door is not None:
            raise ValueError(
                "a top-loader's lid is its roof, in the roof's layers, and its walls have no door: "
                "leave out loading.opening and lining.door"
            )
        return self

    @model_validator(mode="after")
    def _an_opening_it_can_build(self) -> Kiln:
        door = self.loading.opening
        if door is None:
            return self
        face = self.loading.face
        if self.loading.type == "car":
            raise ValueError(
                "a car's door is its whole end, which rolls out with it: leave out the opening"
            )
        electric = self.heat.electric
        if electric is not None and self.heat.gas is None:
            raise ValueError(
                "an electric kiln's door here is its whole front, hinged in its case: leave out "
                "the opening"
            )
        if electric is not None and face in electric.walls:
            # A hybrid's door in part of a wall: its elements' grooves run the wall's whole length
            # (electric.py), so they can't share a wall with the door
            raise ValueError(
                f"the elements' grooves run the whole {face} wall, so a door can't be cut in it: "
                "put the elements in other walls or the door in another wall"
            )
        if self.lining.door is not None:
            raise ValueError(
                "a door in part of a wall is laid in the wall's own layers: leave out lining.door"
            )
        w, h = si(door.width, "in"), si(door.height, "in")
        across, sill = si(door.across, "in"), si(door.sill, "in")
        if w <= 0 or h <= 0 or sill < 0:
            raise ValueError("a door's width and height must be more than 0, its sill not below 0")
        if door.head == "arch" and h < w / 2:
            raise ValueError(
                f"an arched door's height takes its semicircular head, {w / 2:g} in: make it at "
                "least that tall"
            )
        if door.corner is not None:
            corner = si(door.corner, "in")
            if door.head != "flat":
                raise ValueError("a door's corner is a flat head's: set head to 'flat'")
            if not 0 <= corner < min(w / 2, h):
                raise ValueError(
                    "a flat head's corners must be rounded to less than half the door's width and "
                    "its height"
                )
        if door.ring is not None:
            if door.head != "arch":
                raise ValueError(
                    "a door's ring is an arched head's: leave it out under a lintel or a flat head"
                )
            if si(door.ring, "in") <= 0:
                raise ValueError("a door arch's ring must be more than 0 deep")
        row = self.chamber.chambers > 1 or arches_along(self)
        tube = isinstance(self.roof, SprungArch) and self.roof.tube
        if arches_along(self):
            if face in ("front", "back"):
                raise ValueError(
                    "each chamber's arch springs from the front and back walls, so a door in part "
                    f"of the {face} wall would be under a springing: no source here allows it. Put "
                    "it in a side wall, as climbing kilns do (Olsen Figs 4-36, 4-45), or leave out "
                    "the opening, so the whole wall is the door"
                )
        elif row and face in ("left", "right") and not tube:
            raise ValueError(
                "a door in part of a side wall of chambers in a row is laid out only under arches "
                "along the draft or a tube's vault: put it in the front or back wall"
            )
        if door.each_chamber and not (row and face in ("left", "right")):
            raise ValueError(
                "a door in each chamber is for chambers in a row, in a side wall: leave out "
                "each_chamber, or put the door in the left or right wall"
            )
        along = self.chamber.width if face in ("front", "back") else self.chamber.depth
        half = si(along, "in") / 2
        if row and face in ("left", "right"):
            from kilndesigner.run_parts import run_layout

            run = run_layout(self)
            lo, hi = run.front(0) / 25.4, run.back(run.chambers - 1) / 25.4
            half = (hi - lo) / 2
            shift = across if face == "right" else -across
            if door.each_chamber:
                # Each chamber's own stretch of the wall, from its middle
                for k in range(run.chambers):
                    a, b = run.front(k) / 25.4, run.back(k) / 25.4
                    u = (a + b) / 2 + shift
                    if u - w / 2 < a - 1e-9 or u + w / 2 > b + 1e-9:
                        raise ValueError(
                            f"the door, {w:g} in wide and {across:g} in off the middle of chamber "
                            f"{k + 1}, doesn't fit between its walls across the run, "
                            f"{b - a:.1f} in apart: move it or make it narrower"
                        )
                half = math.inf
            u = (lo + hi) / 2 + shift
            if not door.each_chamber and not any(
                run.front(k) / 25.4 - 1e-9 <= u - w / 2 and u + w / 2 <= run.back(k) / 25.4 + 1e-9
                for k in range(run.chambers)
            ):
                raise ValueError(
                    "a door in a side wall of chambers in a row must open into one chamber, "
                    "between the walls across the run: move it along"
                )
        if abs(across) + w / 2 > half * (0.95 if self.chamber.shape == "round" else 1) + 1e-9:
            raise ValueError(
                f"the door, {w:g} in wide and {across:g} in off the middle, doesn't fit in the "
                f"{face} wall, {2 * half:g} in long inside"
            )
        top = si(self.chamber.height, "in")
        if isinstance(self.roof, CatenaryArch):
            from kilndesigner.shape import CatenaryCurve

            curve = CatenaryCurve(si(self.chamber.width, "in"), top)
            top = min(curve.z(across - w / 2), curve.z(across + w / 2))
        elif isinstance(self.roof, Dome) and self.chamber.shape != "round" and not row:
            # A sail dome meets each wall in a curve that rises above the springline towards the
            # wall's middle (geometry.inside_top): the door may reach up to it at both its jambs,
            # as Calimpong's 37 in door does under walls of 35 in (Olsen Fig 4-140)
            from kilndesigner.geometry import inside_top

            top = min(inside_top(self, face, (across + e) * 25.4) for e in (-w / 2, w / 2)) / 25.4
        elif arches_along(self) and self.chamber.chambers == 1 and face in ("left", "right"):
            # One chamber's arch along its depth meets the side walls in its own curve, so the
            # side wall rises from the springline at the ends to the crown mid-way (Bowen
            # Mountain, Fig 4-153): the door may reach up to it at both its jambs
            from kilndesigner.geometry import inside_top
            from kilndesigner.vault import door_in_vault

            u = across if face == "right" else -across  # along y
            top = min(inside_top(self, face, (u + e) * 25.4) for e in (-w / 2, w / 2)) / 25.4
            into = door_in_vault(self)
            if into is None and sill + h > top + 1e-9 and door.head != "arch":
                raise ValueError(
                    f"the door's top, {sill + h:g} in up, is above the wall's inside top there, "
                    f"{top:.1f} in, into the vault: a door whose head rises into the vault is "
                    "laid out arched (head: arch), its ring turned in the vault's edge. Lower it "
                    "or arch it"
                )
            if into is not None:
                if into.springing > min(into.jamb_tops) + 1e-9:
                    raise ValueError(
                        f"the door's jambs, {into.springing:g} in up to its springing, rise past "
                        f"the vault's inside there, {min(into.jamb_tops):.1f} in: only its arched "
                        "head may rise into the vault. Lower the door or narrow it"
                    )
                if into.cut >= into.vault_ring - 1e-9 or into.ring <= 0:
                    raise ValueError(
                        f"the door's head, {sill + h:g} in up, would cut through the vault's "
                        f"{into.vault_ring:g} in ring: lower the door"
                    )
            if door.head == "arch":
                top = math.inf  # the arched head is checked against the vault itself, above
        elif (
            isinstance(self.roof, SprungArch)
            and not arches_along(self)
            and not self.roof.crossing
            and face in ("front", "back")
        ):
            # The end wall under an arch across the width rises with the arch's own curve, so a
            # door there may reach up to it at both its jambs: Ellington's 27 in door and Meaders
            # David's under arches springing from the floor (Olsen Figs 4-97, 4-105). The engine
            # doesn't cut such a door yet (02-plan.md, the designs round of 2026-11-18)
            span, rise = si(self.chamber.width, "in"), si(self.roof.rise, "in")
            radius = (span * span / 4 + rise * rise) / (2 * rise)
            # the lower jamb is the one farther from the middle
            jamb = min(max(abs(across - w / 2), abs(across + w / 2)), span / 2)
            top += math.sqrt(max(radius * radius - jamb * jamb, 0.0)) - (radius - rise)
        elif tube and face in ("left", "right"):
            # The door rises through the vault's springing, the vault turned as an arch over it
            # (Tamba, Figs 4-11, 4-15): its ring, laid as the vault's, stays under the crown
            assert isinstance(self.roof, SprungArch)
            roof_ring = self.lining.for_face("roof")[: self.roof.ring]
            depth = (
                si(door.ring, "in")
                if door.ring is not None
                else sum(si(x.thickness, "in") for x in roof_ring)
            )
            crown = top + si(self.roof.rise, "in")
            if door.head != "arch":
                raise ValueError(
                    "a door through a tube's springing is arched, the vault turned over it (Tamba, "
                    "Figs 4-11, 4-15): no lintel can carry the vault's foot"
                )
            if sill + h + depth > crown + 1e-9:
                raise ValueError(
                    f"the door's top, {sill + h:g} in up, and its {depth:g} in ring reach past the "
                    f"vault's crown, {crown:g} in: lower the door"
                )
            top = crown
        if sill + h > top + 1e-9:
            raise ValueError(
                f"the door's top, {sill + h:g} in up, is above the wall's inside top there, "
                f"{top:.1f} in: lower it"
            )
        return self

    @model_validator(mode="after")
    def _a_crossing_it_can_build(self) -> Kiln:
        """Two crossing vaults (roof.crossing) are laid out for one level, straight box chamber,
        fired with fuel and buttressed, as Olsen's multi-directional kilns are: the range that has
        been checked (ADR 0009)."""
        roof = self.roof
        if not isinstance(roof, SprungArch) or roof.crossing is None:
            return self
        c, x = self.chamber, roof.crossing
        if (c.shape != "box" or c.chambers > 1 or c.slope is not None or c.bend is not None
                or c.outline is not None):  # fmt: skip
            raise ValueError(
                "crossing vaults are laid out over one level, straight box chamber: leave out its "
                "shape, chambers, slope, bend and outline"
            )
        if roof.tube or roof.along or roof.front_springline is not None:
            raise ValueError(
                "crossing vaults both spring level from the chamber's height, across their tubes: "
                "leave out tube, along and front_springline"
            )
        if not roof.buttressed:
            raise ValueError(
                "crossing vaults are held by masonry here (roof.buttressed: true), as Olsen "
                "buttresses his multi-directional kilns with dirt, rocks and concrete (Kanayama, "
                "p.186): each tube's side walls are open where the other passes, and the groin "
                "gathers both vaults' thrust onto the crossing's corners, so no source sizes a "
                "steel frame round it"
            )
        if self.heat.fire is None or self.heat.gas is not None or self.heat.electric is not None:
            raise ValueError(
                "crossing vaults are laid out for a kiln fired with fuel, as Olsen's "
                "multi-directional kilns are (Ch. 7): no burners or elements are placed in them"
            )
        if self.loading.opening is not None or self.lining.door is not None:
            raise ValueError(
                "a door in part of a wall, or a door with its own lining, isn't laid out in "
                "crossing vaults: the whole front wall is the door, bricked up in the walls' own "
                "layers, as the fireboxes of Olsen's multi-directional kilns are (p.178–179)"
            )
        span, rise, length = si(x.span, "in"), si(x.rise, "in"), si(x.length, "in")
        width, depth = si(c.width, "in"), si(c.depth, "in")
        at = si(x.at, "in") if x.at is not None else depth / 2
        if not 0 < rise <= span / 2:
            raise ValueError(
                "the crossing vault's rise must be more than 0 and at most half its span, "
                f"{span / 2:g} in: past that it isn't a segment of a circle"
            )
        if at - span / 2 < -1e-9 or at + span / 2 > depth + 1e-9:
            raise ValueError(
                f"the crossing vault, {span:g} in wide with its centreline {at:g} in behind the "
                f"front wall, must lie within the chamber's {depth:g} in depth"
            )
        if length < width - 1e-9:
            raise ValueError(
                f"the crossing vault's length must be at least the chamber's width, {width:g} in: "
                "it runs side to side through the chamber"
            )
        if length > width + 1e-9:
            placed: list[tuple[str, str]] = [("the flue", self.draft.flue_wall)] if (
                self.draft is not None and self.draft.type != "up") else []  # fmt: skip
            placed += [("a firebox", b.position) for b in self.heat.fire.fireboxes]
            placed += [("a spy hole", p.wall) for p in (self.spy_holes.places
                       if self.spy_holes else None) or []]  # fmt: skip
            for what, wall in placed:
                if wall in ("left", "right"):
                    raise ValueError(
                        f"with the crossing vault's arms out past the side walls, {what} can't go "
                        f"in the {wall} wall: the engine places it on the chamber's side wall, "
                        "which the crossing opens there. Put it in the front or back wall, or "
                        "make the crossing as long as the chamber is wide"
                    )
        walls = sum(si(t.thickness, "in") for t in self.lining.walls)
        shell = sum(si(t.thickness, "in") for t in self.lining.for_face("roof"))
        for name, s, r in (("chamber's", width, si(roof.rise, "in")), ("crossing", span, rise)):
            radius = (s * s / 4 + r * r) / (2 * r)
            below = radius - r  # the circle's centre under the springline
            foot = math.sqrt(max((radius + shell) ** 2 - below**2, 0.0))
            if foot > s / 2 + walls + 1e-6:
                raise ValueError(
                    f"the {name} vault's {shell:g} in ring meets the springline {foot:.1f} in from "
                    f"its middle, past the walls' outside, {s / 2 + walls:g} in: the ring must "
                    "stand on its walls. Thicken the walls or raise the vault"
                )
        return self

    @model_validator(mode="after")
    def _chambers_and_shell(self) -> Kiln:
        """No door, a hung door, a cone for each chamber, chambers of different sizes, a width
        changing along the run and an offset-peak arch: each in the range worked out (ADR 0009)."""
        from kilndesigner.shell import check_shell

        check_shell(self)
        return self

    @property
    def door_wall(self) -> Face | None:
        """The wall that is the door, when the whole wall is; None for a door in part of one, or
        a top-loader, whose walls are all wall."""
        if self.loading.opening is not None or self.loading.type in ("lid", "top"):
            return None
        return self.door_face

    def castable(self, mix_id: str) -> CastableMix | None:
        return next((m for m in self.castables or [] if m.id == mix_id), None)

    @property
    def door_face(self) -> Face:
        return self.loading.face

    @property
    def door_kind(self) -> Literal["bricked", "hinged"] | None:
        """How the door is built, or None for a car kiln, a door hung on its own frame, or a kiln
        set over its walls with no door; a top-loader's lid is hinged."""
        if self.loading.type in ("car", "top") or self.loading.hung is not None:
            return None
        if self.loading.type == "lid":
            return "hinged"
        if self.loading.door is not None:
            return self.loading.door
        return "hinged" if self.heat.gas is None and self.heat.fire is None else "bricked"
