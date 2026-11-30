"""The design format of ADR 0018 (proposed), revision 1: its values, frame, parts, checks,
reference mode, reader and writer, the prototypes re-entered in it, and the C1 translator. The
format adversary's probe cases (scratch/review-1118/phase3/adv-format) are the tests marked with
their ids: each now passes or is refused with its reason."""

from __future__ import annotations

import ast
import copy
import inspect
import math
import re
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal

import pytest
from pydantic import BaseModel, ValidationError

from kilndesigner import design2
from kilndesigner.design2 import (
    Design,
    facts,
    firing,
    frame,
    load,
    members,
    parse,
    parts,
    reference_problems,
    values,
)
from kilndesigner.design2 import design as design_module
from kilndesigner.design2.coverage import coverage
from kilndesigner.design2.derive import NotGivenError, OpenConflictError, Resolver, sub, working
from kilndesigner.design2.loader import DesignFileError, read_yaml
from kilndesigner.design2.translate import translate
from kilndesigner.design2.writer import design_data, write
from kilndesigner.model import Kiln

ROOT = Path(__file__).parents[2]
EXAMPLES = ROOT / "examples" / "design2"

REFERENCE = [
    "kitade-tojilo",
    "hollyweird",
    "breda-bottle",
    "fujiwara-bizen",
    "tamba",
    "hotchkiss-raw-clay",
    "bidai",
    "kannofen",
    "ellington-new-hog",
    "church-skaelskor",
    "miravet",
    "singh-lowfire",
    "kaneko-car",
    "kahler-salt",
    "electric-car-45",
]
USER = ["pnw-hybrid-crossdraft"]
NAMES = [*REFERENCE, *USER]

LOAD_REFUSED: dict[str, str] = {}
"""The prototypes whose current files the format refuses, each with its cause, until they are
re-entered. None since Part C's re-entry (2026-11-23): Tamba, refused once B0.11 applied a size's
named ends, now names wall-end at its end chamber's back (blind round 4, B4-11) and reads its
segments' length over the flue walls as written (``seg-1.length.written``)."""

LOADED = [n for n in NAMES if n not in LOAD_REFUSED]
LOADED_REFERENCE = [n for n in REFERENCE if n not in LOAD_REFUSED]

REFUSED = {
    "bidai": "no target cone or temperature is given; model.py's firing needs one",
    "breda-bottle": "firebox's length or width isn't given; model.py's firebox needs both",
    "church-skaelskor": "no target cone or temperature is given; model.py's firing needs one",
    "electric-car-45": "the roof's form isn't given (roof): model.py's roof needs its form",
    "ellington-new-hog": "chamber.walls.front: none of its layers has what model.py's lining needs",
    "fujiwara-bizen": "himitsu sits within draft-flue: model.py has no space inside another",
    "hotchkiss-raw-clay": "no target cone or temperature is given; model.py's firing needs one",
    "kahler-salt": "burns a gas not given: model.py's burners burn propane or natural gas",
    "kaneko-car": "chamber.length's faces not-stated can't be applied",
    "kannofen": "chamber.walls.sides: none of its layers has what model.py's lining needs",
    "kitade-tojilo": "no target cone or temperature is given; model.py's firing needs one",
    "miravet": "sub-chamber is a space under chamber's floor: model.py has no space under a floor",
    "pnw-hybrid-crossdraft": "cylinders.count is the tool's to find",
    "singh-lowfire": "none of the fireboxes has what model.py's firebox needs",
    "tamba": "seg-1.length's ends (front: inner, back: wall-1-2) can't be applied",
}
"""The prototypes the translation refuses, each for model.py's limit (its own refusal, or a value
it needs that the design doesn't give) or for a qualifier the design gives no way to apply; the
translator refuses for no reason of its own, and never fills a value. Part C's re-entry
(2026-11-23, each from its ledger) moved five here and changed two reasons:

- Breda: the firebox's own length isn't printed (ledger row 43) and the grate's width is
  assumed with no basis (row 51); the record's 24 × 96 in box is v1's alone (rows 42, 44).
- The Church kiln: no target cone; the record's cone 10 is borrowed from other kilns (A6, row 137).
- The Kannofen: its setting's furniture, greenware setter tiles (p.164), has no sourced density.
- Singh: neither of its fireboxes, the trench and the pit, has what v1's firebox needs.
- Tamba, which loads again: its segments' insides rest on the flue walls' unprinted thickness
  (B0.11; ledger rows 11, 84).
- The electric car's roof form isn't given (g7-29, g7-30 name no rule whose condition it meets,
  ledger row 36); Fujiwara's himitsu sits within its draft flue, which model.py can't hold, and
  its first chamber's place along the run isn't given.
- Ellington and the Kannofen (R5-2, 2026-11-24): their front and side walls' thickness, set at
  the least p.41 allows, is not given, so their linings are refused first (the Kannofen's setter
  tiles' density, Ellington's changing width, behind them)."""

TRANSLATED = [n for n in LOADED if n not in REFUSED]

MIN = """
schema: 2
name: min
mode: user
frame: {origin: the chamber's front inside face on its centre line at the floor, front: the firebox}
datums:
  floor: {axis: z, is: the floor, at: origin}
  springline: {axis: z, is: the walls' top, at: {from: floor, by: 30 in}}
parts:
  box:
    kind: chamber
    plan: rectangle
    length: 48 in
    width: 36 in
    x_from: origin
    y_centre: origin
    floor:
      stretches: {all: {z: floor, z_end: floor}}
      below: ground
    walls:
      sides: {faces: [all], layers: [{material: ifb, library: ifb-k26, thickness: 4.5 in}]}
  arch:
    kind: roof
    over: [box]
    form: vault
    spans: across
    springings: {left: {face: left, z: springline}, right: {face: right, z: springline}}
    rise: 6 in
  fb:
    kind: firebox
    fires: [box]
    role: main
    lies: outside
    axis: along
    stoking: {faces: [front]}
    length: 24 in
    width: 18 in
    x_from: -28.5 in
    y_centre: origin
    z_floor: {from: floor, by: -12 in}
  stoke:
    kind: opening
    role: stoke-hole
    in: {part: fb, face: front}
    width: 9 in
    height: 9 in
    z_point: foot
    z: {from: floor, by: -6 in}
  wood: {kind: fuel, fuel: wood, burns_in: [fb]}
firing:
  draft: {kinds: [cross]}
  targets: {top: {zone: box, cone: "10"}}
"""


def base() -> dict[str, Any]:
    return copy.deepcopy(read_yaml(MIN))


def build(change: Callable[[dict[str, Any]], object] | None = None) -> Design:
    data = base()
    if change is not None:
        change(data)
    return Design.model_validate(data)


def refused(change: Callable[[dict[str, Any]], object], message: str) -> None:
    with pytest.raises((ValidationError, ValueError), match=message):
        build(change)


def _round(v: tuple[float, float, float | None]) -> tuple[float, float, float | None]:
    lo, hi, point = v
    return round(lo, 6) + 0.0, round(hi, 6) + 0.0, None if point is None else round(point, 6) + 0.0


def span(d: Design, path: str) -> tuple[float, float, float | None]:
    """A path's least, most and point, inches, to a millionth (the floats run through metres)."""
    return _round(Resolver(d).path(path).span().magnitudes("inch"))


# ---- the prototypes -------------------------------------------------------------------------


ALL = sorted(p.stem for p in EXAMPLES.glob("*.yaml"))
"""Every design in the folder: the prototypes, the 69 designs Phase 4 entered from their fact
ledgers, the users' examples and the templates."""

DESIGN_FAULTS: dict[str, str] = {
    "example-corbel-firebox-crossdraft": (
        "checks: 1 does not load: chamber.width borrows fast-fire's chamber.width (27 in vs 36 in)"
    ),
    "example-gas-crossdraft": ("checks: 1 rules' ranges not given"),
    "example-olsen-32cuft-propane-wood-fastfire": (
        "checks: 1 inference on its own part's source or another kiln's row"
    ),
    "example-olsen-two-chamber": ("checks: 1 scaled readings with no spread"),
    "example-pnw-hybrid-crossdraft-castable": ("checks: 1 rules' ranges not given"),
    "template-gas-crossdraft": ("checks: 1 rules' ranges not given"),
    "template-gas-updraft": (
        "checks: 9 rules printing no number or term, 1 rules' ranges not given"
    ),
    "template-hybrid-crossdraft": (
        "checks: 1 does not load: a source borrows a whole variant, no value of it (R5-9)"
    ),
    "template-wood-two-chamber": ("checks: 1 scaled readings with no spread"),
}
"""The designs that don't yet pass their mode's self-contained checks (``reference_problems`` for
a reference design, ``user_problems`` for a user's design or template), each with its reason. A
design leaves this list once its checks pass; all 52 reference designs already pass."""


def design_faults(name: str) -> list[str]:
    """What a design breaks on its own record: load refusal, else its mode's checks."""
    from kilndesigner.design2.sources import user_problems

    try:
        d = load(EXAMPLES / f"{name}.yaml")
    except ValueError as e:
        return [f"does not load: {e}"]
    return reference_problems(d) if d.mode == "reference" else user_problems(d)


def test_the_folder_holds_every_prototype_and_all_designs() -> None:
    assert set(NAMES) <= set(ALL)
    assert len(ALL) == 85
    assert set(DESIGN_FAULTS) <= set(ALL)


@pytest.mark.parametrize("name", ALL)
def test_every_design_meets_its_mode_s_checks(name: str) -> None:
    """A reference design meets ``reference_problems``, a user's design or template
    ``user_problems``. A design in DESIGN_FAULTS still breaks one (the list says why); one that
    passes leaves the list."""
    found = design_faults(name)
    if name in DESIGN_FAULTS:
        assert found, f"{name} passes: take it off DESIGN_FAULTS"
    else:
        assert found == []


@pytest.mark.parametrize(("name", "cause"), LOAD_REFUSED.items())
def test_each_prototype_the_format_now_refuses_is_refused_for_its_cause(
    name: str, cause: str
) -> None:
    """Until Part C re-enters it, the file is refused for what the format now applies (once
    re-entered and loading, it leaves LOAD_REFUSED)."""
    with pytest.raises(ValueError, match=cause.replace("(", r"\(").replace(")", r"\)")):
        load(EXAMPLES / f"{name}.yaml")


REFERENCE_RESIDUALS: dict[str, list[str]] = {}
"""The reference problems a prototype keeps until its fix lands, each with its fix. None since
R5-2 (2026-11-24): the three walls set at p.41's 9 in, the rule's condition read back as a
thickness (R5-1), are not given, the limit noted on each."""


@pytest.mark.parametrize("name", LOADED_REFERENCE)
def test_each_reference_prototype_sources_every_value(name: str) -> None:
    """The full checks, revision 3's among them, each worked out from the schema: A1 (each
    status's fields, prose), A2's qualifiers asked by each value's type (its faces, a size's ends,
    measured along x where the kiln climbs), A3 (every addressed field), A4's copies and a cone's
    series (c3-15). Part C re-entered every prototype from its ledger (the decisions' A12,
    2026-11-23): none has a problem but the residuals, each of which still stands."""
    found = reference_problems(load(EXAMPLES / f"{name}.yaml"))
    allowed = REFERENCE_RESIDUALS.get(name, [])
    assert [p for p in found if not any(p.startswith(a) for a in allowed)] == []
    for start in allowed:
        assert any(p.startswith(start) for p in found), start


def test_a1_a3_the_prototypes_outstanding_problems_are_counted() -> None:
    from kilndesigner.design2.sources import (
        addressed_problems,
        measured_problems,
        qualifier_problems,
        series_problems,
        status_problems,
        text_problems,
    )

    total = qualified = 0
    for name in LOADED_REFERENCE:
        d = load(EXAMPLES / f"{name}.yaml")
        total += len(status_problems(d) + text_problems(d) + addressed_problems(d))
        qualified += len(qualifier_problems(d) + measured_problems(d) + series_problems(d))
    # re-entered from the ledgers (A12, Part C, 2026-11-23): the guard is strict, its residuals
    # each a fix not yet landed (REFERENCE_RESIDUALS)
    assert total == sum(len(found) for found in REFERENCE_RESIDUALS.values())
    assert qualified == 0  # the qualifiers the old lists didn't ask (a width at an end, a pitch)


@pytest.mark.parametrize("name", USER)
def test_the_owner_s_kiln_is_a_user_design(name: str) -> None:
    d = load(EXAMPLES / f"{name}.yaml")
    assert d.mode == "user"
    assert "a reference design says mode: reference" in reference_problems(d)


@pytest.mark.parametrize("name", LOADED)
def test_each_prototype_is_written_one_way_and_read_back_unchanged(name: str) -> None:
    """The canonical form (one unit per kind, the parts by kind) reads back as the same kiln and
    writes the same again: a file in feet and its canonical form in inches mean one kiln."""
    d = load(EXAMPLES / f"{name}.yaml")
    again = parse(write(d))
    assert design_data(again) == design_data(d)
    assert write(again) == write(d)


@pytest.mark.parametrize("name", LOADED)
def test_each_variant_of_each_prototype_is_a_design(name: str) -> None:
    d = load(EXAMPLES / f"{name}.yaml")
    for variant in d.variants:
        assert isinstance(d.with_variant(variant), Design)


@pytest.mark.parametrize("name", LOADED)
def test_facts_are_the_dataset_s_view_with_each_position_s_datum(name: str) -> None:
    d = load(EXAMPLES / f"{name}.yaml")
    found = facts(d)
    assert found
    positions = [f for f in found if "frame" in f]
    assert positions
    assert all("from" in f for f in positions)
    assert all(
        f.get("rests_on") for f in found if "frame" not in f and f.get("status") != "not given"
    )


@pytest.mark.parametrize("name", TRANSLATED)
def test_each_prototype_v1_can_hold_becomes_a_kiln_with_its_approximations(name: str) -> None:
    t = translate(load(EXAMPLES / f"{name}.yaml"))
    assert t.refused is None, t.refused
    assert isinstance(t.kiln, Kiln)
    assert t.approximations
    assert all(a.what and a.v1 and a.why for a in t.approximations)


@pytest.mark.parametrize(("name", "reason"), REFUSED.items())
def test_each_prototype_v1_can_t_hold_is_refused_with_its_reason(name: str, reason: str) -> None:
    t = translate(load(EXAMPLES / f"{name}.yaml"))
    assert t.kiln is None
    assert t.refused is not None
    assert reason in t.refused
    assert "model.py" in t.refused or "can't be applied" in t.refused


def test_hollyweird_carries_the_confirmed_springline_and_stations() -> None:
    """fa-58, fa-59, fa-60: the confirmed 39–45 in, the stations at 104 and 111 in, the station
    widths a share of the chamber's width. Re-entered by Part C (ledger p2/hollyweird.tsv, rows
    43–53, hol-8): each station's width is a derived share of the chamber's 48–57.5 in, so the
    taper's start works out a band holding the record's 51.7 in, its point the share of the
    chamber's 53 in."""
    d = load(EXAMPLES / "hollyweird.yaml")
    assert span(d, "springline-1")[:2] == (39.0, 45.0)
    chamber = d.parts["chamber-2"]
    assert isinstance(chamber, parts.Chamber)
    stations = chamber.stations
    assert stations is not None
    assert "s104" in stations
    assert stations["s121"].width.derive is not None
    assert stations["taper-start"].width.derive is not None
    width = Resolver(d).value(stations["taper-start"].width, "w").span().magnitudes("inch")
    assert _round(width) == (46.824, 56.09125, 51.7015)


def test_hollyweird_s_flues_have_both_confirmed_readings_each_from_its_floor() -> None:
    """fa-62: the Fig 4-114 reading from the back chamber's floor beside the Fig 4-113 one."""
    d = load(EXAMPLES / "hollyweird.yaml")
    flues = d.parts["flues-1-2"]
    assert isinstance(flues, parts.Opening)
    assert flues.z is not None
    by = flues.z.by
    assert by is not None
    assert by.readings is not None
    readings = {r.id: r for r in by.readings}
    assert readings["fig-4-114"].from_ == "floor-2"
    refuted = readings.get("upper-scale")
    assert refuted is None or refuted.reading == "flagged"  # dropped, or kept flagged (fa-62)


def test_breda_s_rings_and_dome_are_as_the_record_reads_them() -> None:
    """fa-63, fa-64 and conflicts.yaml: the dome's rise is p.51's band over the 15 ft span, its
    middle no rule (revision 4, R4-1: rows 19 and 21), so no point. The record settles the 21 exit
    flues' ring at 73 in (69½–75), the cone's inner face (conflicts.yaml, breda-bottle,
    settled_by, 2026-11-23): taken, Phase 1's 81½ in beside it flagged (it measures the ring of
    cone holes), the 84 in gone (v1's scaling, ledger row 97, v1-only). Settled, it is asked of no
    one (final-fixes item 2): the question that stood in for the audit is gone."""
    d = load(EXAMPLES / "breda-bottle.yaml")
    assert span(d, "dome.rise") == (37.5, 45.0, None)
    exits = d.parts["perimeter-exits"]
    assert isinstance(exits, parts.Opening)
    assert isinstance(exits.pattern, parts.Ring)
    radius = exits.pattern.radius
    rings = radius.readings
    assert rings is not None
    assert not radius.open
    assert [r.id for r in rings if r.taken] == ["inner-face"]
    assert span(d, "perimeter-exits.pattern.radius") == (69.5, 75.0, 73.0)
    points = sorted(
        _round(Resolver(d).value(r, r.id).span().magnitudes("inch"))[2] or 0 for r in rings
    )
    assert points == [73.0, 81.5]
    assert {r.id: r.reading for r in rings}["under-wall"] == "flagged"
    cone_holes = d.parts["cone-holes"]  # the 81½ in ring, a fact of its own (Fig 6-50)
    assert isinstance(cone_holes, parts.Opening)
    assert isinstance(cone_holes.pattern, parts.Ring)
    assert span(d, "cone-holes.pattern.radius")[:2] == (81.0, 81.5)
    asked = [q for q in d.questions.values() if {"g5-36", "g5-adv-3"} <= set(q.findings or [])]
    assert asked == []


# ---- values and units (u) ---------------------------------------------------------------------


def test_u1_a_climb_written_in_degrees_is_its_tangent_never_a_share() -> None:
    d = build(lambda x: x.update(climb="18.26 degree"))
    assert d.climb is not None
    assert d.climb.value is not None
    assert abs(d.climb.value.to("percent").magnitude - 33.0) < 0.05


def test_u2_a_share_isn_t_an_angle_and_an_angle_isn_t_a_percent() -> None:
    def share(x: dict[str, Any]) -> None:
        x["parts"]["arch"]["cover"] = None
        x["firing"]["log"] = [{"when": {"stage": None}, "sets": {"stoke": "30 degree"}}]

    refused(share, "not a share")

    def angle(x: dict[str, Any]) -> None:
        x["parts"]["fb"]["bearing"] = "45 percent"

    refused(angle, "not an angle")


def test_u3_a_derived_result_is_checked_against_its_field_with_its_path() -> None:
    def derive(x: dict[str, Any]) -> None:
        x["parts"]["arch"]["rise"] = {
            "derive": {"expr": "atan(r / w)", "inputs": {"r": "box.length", "w": "box.width"}}
        }

    refused(derive, "arch.rise works out as a angle, not a length")


def test_u4_a_ratio_and_a_percent_and_a_pitch_are_one_kind() -> None:
    for text in ("33 percent", "0.33", "33:100"):
        d = build(lambda x, t=text: x.update(climb=t))  # pyright: ignore[reportUnknownLambdaType]
        assert d.climb is not None
        assert d.climb.value is not None
        assert abs(d.climb.value.to("").magnitude - 0.33) < 1e-9


def test_u5_a_bare_number_has_no_unit_where_a_length_is_needed() -> None:
    refused(lambda x: x["parts"]["box"].update(length=48), "48")


def test_u6_a_cone_is_quoted_and_a_band_of_cones_is_in_orton_s_order() -> None:
    refused(
        lambda x: x["firing"]["targets"]["top"].update(cone={"least": "10", "most": "06"}), "least"
    )
    d = build(lambda x: x["firing"]["targets"]["top"].update(cone={"least": "012", "most": "010"}))
    assert d.firing is not None


# ---- derivations (d) ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("expr", "message"),
    [
        ("w ** 2", r"works out as a \[length\] \*\* 2, not a length"),
        ("w ** w", "isn't one exact number"),
        ("floor(w)", "takes the step it rounds to"),
        ("__import__('os')", "calls __import__"),
        ("w.real", "isn't arithmetic"),
        ("(lambda: w)()", "isn't arithmetic"),
        ("w[0]", "isn't arithmetic"),
        ("w if w else w", "isn't arithmetic"),
        ("open(w)", "calls open"),
        ("w * 0.33", "only whole numbers"),
    ],
)
def test_d_a_derivation_is_arithmetic_over_its_inputs_only(expr: str, message: str) -> None:
    def change(x: dict[str, Any]) -> None:
        x["parts"]["arch"]["rise"] = {"derive": {"expr": expr, "inputs": {"w": "box.width"}}}

    refused(change, message)


def test_d8_a_constant_with_a_unit_is_a_sourced_input() -> None:
    def bare(x: dict[str, Any]) -> None:
        x["parts"]["arch"]["rise"] = {
            "derive": {"expr": "w * k", "inputs": {"w": "box.width", "k": "1.5 in/ft"}}
        }

    refused(bare, "sourced constant")
    d = build(
        lambda x: x["parts"]["arch"].update(
            rise={
                "derive": {
                    "expr": "w * k",
                    "inputs": {
                        "w": "box.width",
                        "k": {
                            "value": "1.5 in/ft",
                            "status": "assumed",
                            "reason": "Olsen's least, p.51",
                        },
                    },
                }
            }
        )
    )
    assert span(d, "arch.rise") == (4.5, 4.5, 4.5)


RISE_RULE = {
    "least": "4 in/ft",
    "most": "6 in/ft",
    "nominal": "5 in/ft",
    "nominal_why": "the middle of the printed range",
    "status": "printed",
    "page": "p.296",
    "printed": "4 to 6 in of rise per foot",
    "least_source": {"status": "printed", "page": "p.296", "printed": "4"},
    "most_source": {"status": "printed", "page": "p.296", "printed": "6"},
    "nominal_source": {
        "status": "assumed",
        "rule": {
            "words": "the rule as printed, 3ft. as a rule",
            "condition": "the middle, stated",
            "meets": "met as stated",
        },
    },
}


def test_r3_a7_a_constant_as_a_band_is_carried_through_the_arithmetic() -> None:
    def inline(x: dict[str, Any]) -> None:
        x["parts"]["arch"]["rise"] = {
            "derive": {"expr": "w * k", "inputs": {"w": "box.width", "k": RISE_RULE}}
        }

    assert span(build(inline), "arch.rise") == (12.0, 18.0, 15.0)

    def shared(x: dict[str, Any]) -> None:
        x["constants"] = {"rise-rule": RISE_RULE}
        x["parts"]["arch"]["rise"] = {
            "derive": {"expr": "w * k", "inputs": {"w": "box.width", "k": "constants.rise-rule"}}
        }

    d = build(shared)
    assert span(d, "arch.rise") == (12.0, 18.0, 15.0)
    assert write(parse(write(d))) == write(d)
    k = Resolver(d).path("constants.rise-rule").span().magnitudes("inch / foot")
    assert _round(k) == (4.0, 6.0, 5.0)
    nominal_alone = {"nominal": "5 in/ft", "status": "assumed", "value": "5 in/ft"}
    refused(
        lambda x: x["parts"]["arch"].update(
            rise={"derive": {"expr": "w * k", "inputs": {"w": "box.width", "k": nominal_alone}}}
        ),
        "give the band",
    )


def _station(at: Any, value: str) -> dict[str, Any]:
    return {
        "at": at,
        "value": {"value": value, "status": "printed", "page": "p.1", "printed": value},
    }


@pytest.mark.parametrize(
    ("along", "stations"),
    [
        (
            "x",
            {
                "front": _station("origin", "4 in"),
                "back": _station({"from": "origin", "by": "48 in"}, "6 in"),
            },
        ),
        ("y", {"c": _station("origin", "4 in")}),
        ("z", {"foot": _station("floor", "4 in"), "head": _station("springline", "6 in")}),
        ("slope", {"a": _station("origin", "4 in")}),
        (
            "bearing",
            {
                "n": {
                    "bearing": {
                        "value": "0 deg",
                        "status": "printed",
                        "page": "p.1",
                        "printed": "N",
                    },
                    "value": "4 in",
                }
            },
        ),
    ],
)
def test_r3_b0_2_varies_on_any_length(along: str, stations: dict[str, Any]) -> None:
    def change(x: dict[str, Any]) -> None:
        x["parts"]["box"]["walls"]["sides"]["layers"][0]["thickness"] = {
            "value": "4.5 in",
            "varies": {"along": along, "stations": stations, "between": "stepped"},
        }

    d = build(change)
    assert write(parse(write(d))) == write(d)
    t = translate(d)
    assert any("varies along " + along in a.why for a in t.approximations)


def test_r3_b0_2_varies_is_a_length_s_and_each_station_says_where() -> None:
    refused(
        lambda x: x["parts"]["box"].update(
            width={"value": "36 in", "varies": {"along": "z", "stations": {"a": {"value": "4 in"}}}}
        ),
        "gives a position",
    )
    refused(
        lambda x: x["parts"]["stoke"].update(
            z_point={
                "value": "foot",
                "varies": {"along": "z", "stations": {"a": _station("floor", "1 in")}},
            }
        ),
        "varies is a length's",
    )


def test_r3_r2_16_a_floor_s_thickness_varies_from_crown_to_edge() -> None:
    def change(x: dict[str, Any]) -> None:
        x["parts"]["box"]["floor"]["lining"] = {"thickness": _floor_thickness()}

    d = build(change)
    lining = d.parts["box"].floor.lining  # type: ignore[union-attr]
    assert lining is not None
    assert lining.thickness is not None
    st = lining.thickness.taken
    assert st.varies is not None
    assert set(st.varies.stations) == {"crown", "edge"}
    assert span(d, "box.floor.lining.thickness") == (6.5, 6.5, 6.5)


def _floor_thickness() -> dict[str, Any]:
    """Singh's floor, 6½ in at its crown to 15–16 in at its walls (g4-31)."""
    return {
        "value": "6.5 in",
        "status": "printed",
        "page": "p.1",
        "printed": "6½ in",
        "varies": {
            "along": "y",
            "stations": {
                "crown": _station("origin", "6.5 in"),
                "edge": {
                    "at": {"from": "origin", "by": "18 in"},
                    "value": {
                        "least": "15 in",
                        "most": "16 in",
                        "status": "printed",
                        "page": "p.1",
                        "printed": "15–16 in",
                    },
                },
            },
        },
    }


def test_r3_r2_15_a_roof_s_linings_by_height_reach_v1_as_the_highest_band_said() -> None:
    def layer(t: str) -> dict[str, Any]:
        return {
            "faces": ["all"],
            "layers": [{"material": "ifb", "library": "ifb-k26", "thickness": t}],
        }

    def change(x: dict[str, Any]) -> None:
        low = layer("9 in") | {"z_from": "springline", "z_to": {"from": "springline", "by": "3 in"}}
        high = layer("4.5 in") | {
            "z_from": {"from": "springline", "by": "3 in"},
            "z_to": {"from": "springline", "by": "6 in"},
        }
        x["parts"]["arch"]["linings"] = {"earth": low, "crown": high}

    t = translate(build(change))
    assert t.document is not None
    assert any(a.what == "arch.linings" and "highest band" in a.why for a in t.approximations)
    assert not any(a.what == "arch.lining" for a in t.approximations)


def test_d9_an_input_used_twice_is_worked_out_jointly_never_widened_twice() -> None:
    def twice(x: dict[str, Any]) -> None:
        x["parts"]["box"]["length"] = {
            "least": "46 in",
            "most": "50 in",
            "nominal": "48 in",
            "nominal_why": "the middle",
        }
        x["parts"]["arch"]["rise"] = {
            "derive": {"expr": "l - l + w / 6", "inputs": {"l": "box.length", "w": "box.width"}}
        }

    assert span(build(twice), "arch.rise") == (6.0, 6.0, 6.0)


def test_d10_a_position_isn_t_a_distance() -> None:
    def length(x: dict[str, Any]) -> None:
        x["parts"]["arch"]["rise"] = {"derive": {"expr": "b", "inputs": {"b": "box.back"}}}

    refused(length, "works out a position in x, not a distance")

    def two(x: dict[str, Any]) -> None:
        x["parts"]["arch"]["rise"] = {"derive": {"expr": "b + b", "inputs": {"b": "box.back"}}}

    refused(two, "adds two positions")
    d = build(
        lambda x: x["parts"]["arch"].update(
            rise={"derive": {"expr": "(b - f) / 8", "inputs": {"b": "box.back", "f": "box.front"}}}
        )
    )
    assert span(d, "arch.rise") == (6.0, 6.0, 6.0)


def test_d11_a_derivation_that_rests_on_itself_is_refused_with_the_chain() -> None:
    refused(
        lambda x: x["parts"]["arch"].update(
            rise={"derive": {"expr": "r", "inputs": {"r": "arch.rise"}}}
        ),
        "rests on itself",
    )


def test_d12_a_derivation_can_t_rest_on_a_value_not_given() -> None:
    def gap(x: dict[str, Any]) -> None:
        x["parts"]["box"]["width"] = {"not_given": {"kind": "not-printed"}}
        x["parts"]["arch"]["rise"] = {"derive": {"expr": "w / 6", "inputs": {"w": "box.width"}}}

    refused(gap, "isn't given")


# ---- qualifiers --------------------------------------------------------------------------------


def test_faces_outside_less_both_walls_and_not_stated_is_the_band_between() -> None:
    d = build(lambda x: x["parts"]["box"].update(width={"value": "45 in", "faces": "outside"}))
    assert span(d, "box.left") == (18.0, 18.0, 18.0)
    d = build(lambda x: x["parts"]["box"].update(width={"value": "45 in", "faces": "not-stated"}))
    assert span(d, "box.left") == (18.0, 22.5, None)


def _kenzan(x: dict[str, Any]) -> None:
    """Kenzan's kiln: "2½" (feet) across the top, its wall 4 in thick (kenzan-muffle.md), 22 in
    inside."""
    x["parts"]["box"]["width"] = {"value": "2.5 ft", "faces": "outside"}
    x["parts"]["box"]["walls"]["sides"]["layers"][0]["thickness"] = "4 in"


def test_a2_a_path_to_a_size_is_the_resolved_size_and_written_the_number() -> None:
    d = build(_kenzan)
    assert span(d, "box.width") == (22.0, 22.0, 22.0)
    left, right = span(d, "box.left"), span(d, "box.right")
    assert left[0] - right[0] == 22.0
    assert span(d, "box.width.written") == (30.0, 30.0, 30.0)

    def unstated(x: dict[str, Any]) -> None:
        _kenzan(x)
        x["parts"]["box"]["width"]["faces"] = "not-stated"

    assert span(build(unstated), "box.width") == (22.0, 30.0, None)

    def no_walls(x: dict[str, Any]) -> None:
        _kenzan(x)
        sides = {"faces": ["all"], "not_given": {"kind": "not-printed"}}
        x["parts"]["box"]["walls"]["sides"] = sides

    with pytest.raises(NotGivenError):
        Resolver(build(no_walls)).path("box.width")


def test_a2_a_full_width_firebox_by_same_as_is_its_chamber_s_inside() -> None:
    def full(x: dict[str, Any]) -> None:
        _kenzan(x)
        x["parts"]["fb"]["width"] = {
            "same_as": "box.width",
            "status": "assumed",
            "reason": "the firebox the chamber's full width",
        }

    assert span(build(full), "fb.width") == (22.0, 22.0, 22.0)


def test_faces_a_size_can_t_be_measured_between_arrow_tips() -> None:
    refused(
        lambda x: x["parts"]["box"].update(width={"value": "45 in", "faces": "arrow-tips"}),
        "faces arrow-tips on a size: its type takes",
    )


def test_measured_along_the_slope_is_levelled_by_the_climb() -> None:
    def slope(x: dict[str, Any]) -> None:
        x["climb"] = "75 percent"
        x["parts"]["box"]["length"] = {"value": "60 in", "measured": "along-slope"}

    assert span(build(slope), "box.back") == (48.0, 48.0, 48.0)


def test_z_point_is_given_wherever_z_is_and_applied() -> None:
    refused(lambda x: x["parts"]["stoke"].pop("z_point"), "z_point")
    d = build(lambda x: x["parts"]["stoke"].update(z_point="head"))
    assert _round(Resolver(d).opening_foot("stoke").span().magnitudes("inch")) == (
        -15.0,
        -15.0,
        -15.0,
    )
    d = build(lambda x: x["parts"]["stoke"].update(z_point="not-stated"))
    assert _round(Resolver(d).opening_foot("stoke").span().magnitudes("inch")) == (
        -15.0,
        -6.0,
        None,
    )


def test_a_reading_has_its_own_datum_and_point() -> None:
    def readings(x: dict[str, Any]) -> None:
        x["parts"]["stoke"]["z"] = {
            "from": "floor",
            "by": {
                "readings": [
                    {"id": "a", "taken": True, "value": "-6 in"},
                    {"id": "b", "from": "springline", "value": "-36 in", "point": "head"},
                ]
            },
        }

    d = build(readings)
    assert span(d, "stoke.z") == (-6.0, -6.0, -6.0)


# ---- the reference mode (r) ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("48 in", "is the user's"),
        ({"value": "48 in", "status": "printed"}, "give its page"),
        (
            {"value": "48 in", "status": "scaled", "page": "p.1", "figure": "Fig 1"},
            "scaled against",
        ),
        ({"value": "48 in", "status": "assumed"}, "is assumed with no basis"),
        (
            {
                "least": "46 in",
                "most": "50 in",
                "nominal": "48 in",
                "status": "printed",
                "page": "p.1",
            },
            "its nominal has no source of its own",  # R4-1, R4-2: never its nominal_why alone
        ),
        (
            {
                "least": "46 in",
                "most": "50 in",
                "status": "printed",
                "page": "p.1",
                "least_source": {"status": "assumed"},
            },
            "least_source is assumed",
        ),
        ({"value": "48 in", "src": "fig-1"}, "page and figure"),
    ],
)
def test_r_reference_mode_asks_each_source_for_what_it_needs(value: object, message: str) -> None:
    def change(x: dict[str, Any]) -> None:
        x["mode"] = "reference"
        x["sources"] = {"fig-1": {"status": "drawing"}}
        x["parts"]["box"]["length"] = value

    assert any(message in p for p in reference_problems(build(change)))


def test_r_a_constant_s_source_and_every_part_s_are_checked() -> None:
    def change(x: dict[str, Any]) -> None:
        x["mode"] = "reference"
        x["parts"]["arch"]["rise"] = {
            "derive": {
                "expr": "w * k",
                "inputs": {"w": "box.width", "k": {"value": "1.5 in/ft", "status": "printed"}},
            }
        }

    problems = reference_problems(build(change))
    assert any("derive.inputs.k is printed: give its page" in p for p in problems)
    assert any("box: say why the part is in the design" in p for p in problems)
    assert any("stoke: give its count" in p for p in problems)
    assert any("box: say what it holds" in p for p in problems)


def test_r_a_cited_source_or_answer_must_be_in_its_table() -> None:
    refused(
        lambda x: x["parts"]["box"].update(length={"value": "48 in", "src": "nowhere"}),
        "isn't in sources",
    )
    refused(
        lambda x: x["parts"]["box"].update(
            length={"value": "48 in", "status": "owner", "owner": "nobody"}
        ),
        "isn't in answers",
    )


# ---- frame and geometry (f) ---------------------------------------------------------------------


type Change = Callable[[dict[str, Any]], object]

GEOMETRY: list[tuple[Change, str]] = [
    (lambda x: x["parts"]["fb"].update(axis="none"), "no axis is round"),
    (lambda x: x["parts"]["fb"].update(stoking={"faces": ["crown"]}), "a firebox hasn't"),
    (lambda x: x["parts"]["fb"].update(shares=["back"]), "give within"),
    (lambda x: x["parts"]["fb"].update(width_at={"left": "12 in"}), "isn't an end of its axis"),
    (lambda x: x["parts"]["arch"].pop("spans"), "which way it spans"),
    (lambda x: x["parts"]["arch"].update(form="floor-above"), "names it"),
    (
        lambda x: x["parts"]["arch"].update(
            springings={"front": {"face": "front", "z": "springline"}}
        ),
        "spans across, but springs from its front",
    ),
    (lambda x: x["parts"]["box"].update(plan="outline"), "gives its outline's segments"),
    (
        lambda x: x["parts"].update(
            w={
                "kind": "wall",
                "between": ["box", "fb"],
                "runs": "across",
                "y_face": "origin",
                "lining": {"thickness": "4.5 in"},
            }
        ),
        "x_face",
    ),
    (lambda x: x["parts"]["stoke"].update(x="10 in"), "isn't there"),
    (lambda x: x["frame"].update(zero={"x": "box.back"}), "not the origin"),
    (
        lambda x: x["parts"]["box"]["walls"].update(back={"faces": ["back"], "thickness": "9 in"}),
        "two linings over one height",
    ),
    (
        lambda x: x["parts"]["box"]["floor"].update(
            stretches={
                "a": {"x_to": "20 in", "z": "floor", "z_end": "floor"},
                "b": {"x_from": "24 in", "z": "floor", "z_end": "floor"},
            }
        ),
        "a gap between its stretches",
    ),
    (
        lambda x: x["parts"]["stoke"].update(
            count=12,
            pattern={
                "type": "ring",
                "radius": "10 in",
                "radius_to": "centre",
                "x_centre": "origin",
                "y_centre": "origin",
                "pitch": {"value": "9 in", "measured": "chord"},
            },
        ),
        "doesn't fit 12",
    ),
    (
        lambda x: x["parts"]["arch"].update(z_crown={"from": "springline", "by": "9 in"}),
        "not its rise",
    ),
]


@pytest.mark.parametrize(("change", "message"), GEOMETRY)
def test_f_the_geometry_s_facts_stated_twice_agree(change: Change, message: str) -> None:
    refused(change, message)


def test_f_a_wall_runs_along_the_kiln_with_its_faces_right_and_left() -> None:
    def wall(x: dict[str, Any]) -> None:
        # the box's own lining leaves its left to the wall: one wall, recorded once (r2-25)
        x["parts"]["box"]["walls"]["sides"]["faces"] = ["right", "front", "back"]
        x["parts"]["mid"] = {
            "kind": "wall",
            "between": ["box", "outside"],
            "runs": "along",
            "y_face": "box.left",
            "lining": {"thickness": "4.5 in"},
        }

    assert span(build(wall), "mid.left") == (22.5, 22.5, 22.5)


def test_f_a_copy_is_its_part_s_reflection_across_the_centre_line() -> None:
    def copies(x: dict[str, Any]) -> None:
        x["parts"]["fb"]["y_centre"] = "9 in"
        x["parts"]["fb2"] = {"kind": "firebox", "like": "fb", "mirror": "y"}

    d = build(copies)
    assert span(d, "fb2.y_centre") == (-9.0, -9.0, -9.0)
    fb2 = d.parts["fb2"]
    assert isinstance(fb2, parts.Firebox)
    assert fb2.stoking.names == ["front"]


def _fireboxes(x: dict[str, Any]) -> None:
    fb = x["parts"]["fb"]
    fb["y_centre"] = "9 in"
    fb["grate"] = {
        "z": {"from": "fb.floor", "by": "6 in"},
        "z_face": "top",
        "y_from": "fb.right",
        "y_to": "fb.left",
    }
    x["parts"]["stoke"]["role"] = "mouth"
    x["parts"]["inlet"] = {
        "kind": "opening",
        "role": "inlet-flue",
        "in": {"part": "fb", "face": "back"},
        "joins": ["fb", "box"],
        "width": "9 in",
        "height": "9 in",
        "z_point": "foot",
        "z": {"from": "fb.floor", "by": "0 in"},
    }
    x["parts"]["fb2"] = {"kind": "firebox", "like": "fb", "mirror": "y"}
    front2 = {"part": "fb2", "face": "front"}
    x["parts"]["stoke2"] = {"kind": "opening", "like": "stoke", "in": front2}
    x["parts"]["inlet2"] = {
        "kind": "opening",
        "like": "inlet",
        "in": {"part": "fb2", "face": "back"},
        "joins": ["fb2", "box"],
    }


def test_c2_29_a_mirrored_copy_names_itself_in_every_reference_it_takes() -> None:
    d = build(_fireboxes)
    fb2 = d.parts["fb2"]
    assert isinstance(fb2, parts.Firebox)
    assert fb2.grate is not None
    assert fb2.grate.z.from_ == "fb2.floor"
    assert fb2.grate.y_from is not None
    assert fb2.grate.y_from.from_ == "fb2.right"
    assert fb2.grate.y_to is not None
    assert fb2.grate.y_to.from_ == "fb2.left"
    assert span(d, "fb2.grate.z") == (-6.0, -6.0, -6.0)
    assert span(d, "fb2.y_centre") == (-9.0, -9.0, -9.0)
    assert span(d, "fb2.grate.y_to") == span(d, "fb2.left")
    again = parse(write(d))
    assert design_data(again) == design_data(d)


def test_c2_29_a_copy_taking_a_reference_it_can_t_rename_is_refused() -> None:
    def borrowed(x: dict[str, Any]) -> None:
        _fireboxes(x)
        x["parts"]["fb"]["grate"]["x_to"] = {"from": "inlet.front"}

    refused(borrowed, "a copy can't rename it")


def test_f_a_floor_s_level_is_read_where_it_is_said_to_be() -> None:
    def slope(x: dict[str, Any]) -> None:
        x["parts"]["box"]["floor"]["stretches"] = {
            "all": {"z": "floor", "z_end": {"from": "floor", "by": "12 in"}}
        }
        x["parts"]["stoke"]["z"] = {"from": "box.floor", "at_x": "24 in", "by": "0 in"}
        x["parts"]["stoke"]["in"] = {"part": "box", "face": "left"}

    assert span(build(slope), "stoke.z") == (6.0, 6.0, 6.0)


def test_f_a_firebox_on_a_diagonal_is_placed_by_its_centre() -> None:
    def turned(x: dict[str, Any]) -> None:
        fb = x["parts"]["fb"]
        fb.pop("x_from")
        fb.update(x_centre="-12 in", y_centre="12 in", bearing="45 degree")

    d = build(turned)
    with pytest.raises(ValueError, match="turned by its bearing"):
        Resolver(d).face("fb", "front")


# ---- names, firing, questions (n, c, q) ----------------------------------------------------------


NAMING: list[tuple[Change, str]] = [
    (lambda x: x["parts"].update({"2nd": x["parts"]["wood"]}), "isn't a name"),
    (lambda x: x["parts"].update({"ground": x["parts"].pop("wood")}), "a word of the format's"),
    (
        lambda x: x["firing"].update(stages={"box": {"brings_up": ["box"]}}),
        "a stage or an event and a part",
    ),
    (
        lambda x: x["firing"].update(stages={"a": {"after": "b"}, "b": {"after": "a"}}),
        "first stages",
    ),
    (
        lambda x: x["firing"].update(stages={"a": {}, "b": {"after": "a"}, "c": {"after": "a"}}),
        "all follow a",
    ),
    (
        lambda x: x["parts"]["stoke"].update(
            states=[{"open": "0 percent"}, {"open": "100 percent"}]
        ),
        "covers the same span",
    ),
    (
        lambda x: x["parts"]["stoke"].update(
            states=[{"when": {"hours": ["5 hour", "2 hour"]}, "open": "0 percent"}]
        ),
        "the earlier to the later",
    ),
    (
        lambda x: x["firing"].update(stages={"a": {"until": {"event": "dawn"}}}),
        "isn't an event",
    ),
    (
        lambda x: x["parts"]["box"].update(length={"value": "48 in", "question": "q"}),
        "isn't a question",
    ),
]


@pytest.mark.parametrize(("change", "message"), NAMING)
def test_n_names_and_the_firing_s_order_are_checked(change: Change, message: str) -> None:
    refused(change, message)


def test_q1_an_answered_question_takes_its_reading_and_is_its_source() -> None:
    answer = {"record": "inputs §1", "date": "2026-11-19", "words": "48 in"}

    def question(x: dict[str, Any], taken: str, status: str) -> None:
        x["answers"] = {"a1": answer}
        x["questions"] = {
            "q": {
                "ask": "which?",
                "chooses": ["box.length#a", "box.length#b"],
                "answer": "a1",
                "took": "box.length#b",
            }
        }
        x["parts"]["box"]["length"] = {
            "readings": [
                {"id": "a", "taken": taken == "a", "value": "46 in"},
                {
                    "id": "b",
                    "taken": taken == "b",
                    "value": "48 in",
                    "status": status,
                    "owner": "a1",
                },
            ]
        }

    refused(lambda x: question(x, "a", "owner"), "mark that reading taken")
    assert build(lambda x: question(x, "b", "owner")).questions["q"].took == "box.length#b"


def test_a_variant_is_worked_out_when_the_design_is_read_and_may_add_and_drop_parts() -> None:
    def broken(x: dict[str, Any]) -> None:
        x["variants"] = {"v": {"says": "wider", "set": {"box.width": "nonsense"}}}

    refused(broken, "the variant v doesn't hold")

    def adds(x: dict[str, Any]) -> None:
        x["variants"] = {
            "v": {
                "says": "a second hole",
                "add": {
                    "spy": {
                        "kind": "opening",
                        "role": "spy-hole",
                        "in": {"part": "box", "face": "back"},
                    }
                },
                "drop": ["stoke"],
            }
        }

    d = build(adds)
    v = d.with_variant("v")
    assert "spy" in v.parts
    assert "stoke" not in v.parts


# ---- the reader and the writer -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("a: 1\na: 2\n", "written twice"),
        ("a: &x 1\nb: *x\n", "an anchor"),
        ("a: {b: 1}\nc:\n  <<: {b: 1}\n", "a merge key"),
        ("a: {printed: 4 6, wide}\n", "a comma inside an unquoted value"),
    ],
)
def test_the_reader_refuses_what_yaml_reads_otherwise_than_written(text: str, message: str) -> None:
    with pytest.raises(DesignFileError, match=message):
        read_yaml(text)


def test_yaml_s_on_and_yes_stay_words() -> None:
    assert read_yaml("on: yes\noff: no\n") == {"on": "yes", "off": "no"}


def test_the_writer_writes_a_design_one_way() -> None:
    d = build()
    text = write(d)
    assert "length: 48 in" in text
    assert "x_from: origin" in text
    assert parse(text).data() == d.data()


# ---- the translator (C1) -------------------------------------------------------------------------


def test_r2_20_the_writer_writes_an_empty_mapping_as_one_never_as_origin() -> None:
    d = build(lambda x: x.update(variants={}))
    text = write(d)
    assert "origin" not in text.split("variants:", 1)[1].splitlines()[0]
    again = parse(text)
    assert again.variants == {}
    assert design_data(again) == design_data(d)


def test_t_a_minimal_design_becomes_a_kiln() -> None:
    t = translate(build())
    assert t.kiln is not None, t.refused


def test_t_gas_without_a_supply_is_refused_for_model_py_s_need() -> None:
    def gas(x: dict[str, Any]) -> None:
        del x["parts"]["fb"], x["parts"]["stoke"]
        x["parts"]["wood"] = {"kind": "fuel", "fuel": "propane", "burns_in": ["box"]}
        x["parts"]["burners"] = {
            "kind": "burners",
            "fires": "box",
            "type": "venturi",
            "count": 2,
            "fuel": "wood",
        }

    t = translate(build(gas))
    assert t.refused is not None
    assert "model.py's gas needs its supply" in t.refused

    def supplied(x: dict[str, Any]) -> None:
        gas(x)
        x["parts"]["tank"] = {
            "kind": "gas-supply",
            "form": "tank",
            "fuel": "wood",
            "capacity": "500 gallon",
        }

    t = translate(build(supplied))
    assert t.kiln is not None, t.refused
    assert t.kiln.heat.gas is not None


def test_t_elements_with_their_supply_and_hand_over_become_v1_s() -> None:
    def electric(x: dict[str, Any]) -> None:
        x["parts"]["el"] = {
            "kind": "elements",
            "in": [{"part": "box", "face": "left"}],
            "supply": {"voltage": "240 V", "breaker": "60 A"},
            "off_above": "1650 degF",
        }

    t = translate(build(electric))
    assert t.kiln is not None, t.refused
    assert t.kiln.heat.electric is not None
    assert t.kiln.heat.electric.off_above is not None


def test_t_not_given_never_becomes_a_number() -> None:
    def gap(x: dict[str, Any]) -> None:
        x["parts"]["fb"]["axis"] = {"not_given": {"kind": "not-printed"}}

    t = translate(build(gap))
    assert t.refused is not None
    assert "axis isn't given" in t.refused


# ---- revision 2: the R1 adversary's probes (scratch/review-1118/phase3/adv-r1) -------------------


def reference_min(change: Change | None = None) -> Design:
    """MIN as a reference design, every value sourced, so a probe's problem stands alone."""

    def change_all(x: dict[str, Any]) -> None:
        x["mode"] = "reference"
        if change is not None:
            change(x)

    return build(change_all)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("slope: 5:12\n", "quote a ratio"),
        ("climb: 1:3\n", "quote a ratio"),
        ("hours: [0:30, 1:30]\n", "quote a ratio"),
        ("width: ~\n", "a null"),
        ("width:\n", "a null"),
    ],
)
def test_r2_v_fa1e_the_reader_reads_yaml_1_2_s_core_schema(text: str, message: str) -> None:
    with pytest.raises(DesignFileError, match=message):
        read_yaml(text)


def test_r2_n_yaml_octal_a_leading_zero_is_decimal() -> None:
    assert read_yaml("count: 010\nslope: '5:12'\n") == {"count": 10, "slope": "5:12"}


def test_r2_v_fa2c_a_chimney_section_s_faces_are_applied() -> None:
    def chimney(x: dict[str, Any]) -> None:
        x["parts"]["stack"] = {
            "kind": "chimney",
            "stands": "beside",
            "z_foot": "floor",
            "z_top": {"from": "floor", "by": "180 in"},
            "walls": {"all": {"faces": ["all"], "thickness": "4.5 in"}},
            "sections": {
                "foot": {"z": "floor", "diameter": {"value": "30 in", "faces": "outside"}}
            },
        }

    d = build(chimney)
    stack = d.parts["stack"]
    assert isinstance(stack, parts.Chimney)
    assert stack.sections is not None
    q = Resolver(d).section(
        "stack", stack.sections["foot"].diameter, "stack.sections.foot.diameter"
    )
    assert _round(q.span().magnitudes("inch")) == (21.0, 21.0, 21.0)


def _flues(section: dict[str, Any]) -> Callable[[dict[str, Any]], None]:
    def chimney(x: dict[str, Any]) -> None:
        x["parts"]["stack"] = {
            "kind": "chimney",
            "stands": "beside",
            "x_centre": {"from": "origin", "by": "60 in"},
            "y_centre": "origin",
            "z_foot": "floor",
            "z_top": {"from": "floor", "by": "180 in"},
            "sections": {"foot": {"z": "floor", **section}},
        }

    return chimney


GRID = {
    "type": "grid",
    "first_x": {"from": "origin", "by": "51 in"},
    "first_y": {"from": "origin", "by": "-9 in"},
    "pitch_x": "9 in",
    "pitch_y": "9 in",
    "along_x": 2,
    "along_y": 3,
}


@pytest.mark.parametrize(
    ("section", "v1"),
    [
        ({"width": "9 in", "depth": "9 in", "count": 3}, {"width": "27 inch", "depth": "9 inch"}),
        (
            {"width": "9 in", "depth": "9 in", "pattern": GRID},
            {"width": "54 inch", "depth": "9 inch"},
        ),
        ({"diameter": "10 in", "count": 4}, {"diameter": "20 inch"}),
    ],
)
def test_r3_r2_14_a_chimney_section_of_several_flues_carries_count_times_each(
    section: dict[str, Any], v1: dict[str, str]
) -> None:
    d = build(_flues(section))
    assert write(parse(write(d))) == write(d)
    t = translate(d)
    assert t.document is not None
    assert t.document["draft"]["chimney"]["inside"] == v1
    assert any("flues' area" in a.v1 for a in t.approximations)


def test_r3_r2_14_a_pattern_of_flues_with_no_count_is_refused() -> None:
    row = {"type": "row", "axis": "y", "first": "origin", "pitch": "12 in"}
    t = translate(build(_flues({"width": "9 in", "depth": "9 in", "pattern": row})))
    assert t.refused is not None
    assert "pattern of flues with no count" in t.refused


@pytest.mark.parametrize(
    ("face", "place", "across"),
    [
        ("right", {"x": {"from": "origin", "by": "36 in"}}, "12 inch"),
        ("left", {"x": {"from": "origin", "by": "36 in"}}, "-12 inch"),
        ("back", {"y": {"from": "origin", "by": "6 in"}}, "6 inch"),
        ("front", {"y": {"from": "origin", "by": "6 in"}}, "-6 inch"),
    ],
)
def test_r3_a10_r2_8_a_hole_in_each_wall_is_placed_across(
    face: str, place: dict[str, Any], across: str
) -> None:
    def exit_(x: dict[str, Any]) -> None:
        x["parts"]["exit"] = {
            "kind": "opening",
            "role": "exit-flue",
            "in": {"part": "box", "face": face},
            "width": "4.5 in",
            "height": "9 in",
            "z_point": "foot",
            "z": "floor",
            **place,
        }

    t = translate(build(exit_))
    assert t.document is not None
    assert t.document["draft"]["exits"][0]["places"] == [{"across": across}]
    assert t.kiln is not None, t.refused


def test_r3_a10_v1_s_default_air_is_said_where_no_inlet_is_given() -> None:
    from kilndesigner.design2 import translate as tr

    d = build()
    t = tr._Translator(d)  # pyright: ignore[reportPrivateUsage]
    t.kiln()
    assert any(a.what == "fb's air" for a in t.bent)


def test_r3_a10_r2_23_every_refusal_cause_is_collected() -> None:
    def two(x: dict[str, Any]) -> None:
        x["parts"]["box"]["within"] = "fb"
        x["parts"]["box"]["floor"]["below"] = "box2"
        x["parts"]["box2"] = copy.deepcopy(x["parts"]["box"])
        x["parts"]["box2"].pop("within")
        x["parts"]["box2"]["floor"]["below"] = "ground"

    t = translate(build(two))
    assert t.refused is not None
    assert "sits within fb" in t.refused
    assert "space under box's floor" in t.refused


def test_r2_v_fa2d_an_opening_s_size_is_its_clear_opening() -> None:
    refused(
        lambda x: x["parts"]["stoke"].update(width={"value": "9 in", "faces": "outside"}),
        "faces outside on a opening: its type takes clear, inside, not-stated",
    )


def test_r2_v_fa2b_the_translator_refuses_a_qualifier_it_can_t_apply() -> None:
    def outside(x: dict[str, Any]) -> None:
        x["parts"]["box"]["length"] = {"value": "90 in", "faces": "outside"}
        x["parts"]["box"]["walls"] = {
            "sides": {
                "faces": ["left", "right"],
                "layers": [{"material": "ifb", "library": "ifb-k26", "thickness": "4.5 in"}],
            }
        }

    t = translate(build(outside))
    assert t.refused is not None
    assert "faces outside can't be applied" in t.refused


def test_r2_v_fa3b_a_length_along_a_one_stretch_floor_is_levelled() -> None:
    def along(x: dict[str, Any]) -> None:
        x["parts"]["box"]["length"] = {"value": "60 in", "measured": "along-floor"}
        x["parts"]["box"]["floor"]["stretches"] = {
            "all": {"z": "floor", "z_end": {"from": "floor", "by": "36 in"}}
        }

    assert span(build(along), "box.back") == (48.0, 48.0, 48.0)


def test_r2_v_fa5b_every_reading_of_what_lies_below_names_a_part() -> None:
    def below(x: dict[str, Any]) -> None:
        x["parts"]["box"]["floor"]["below"] = {
            "readings": [
                {"id": "a", "taken": True, "value": "ground"},
                {"id": "b", "value": "nowhere"},
            ]
        }

    refused(below, "'nowhere', which isn't a part")


HEIGHTS: list[Change] = [
    lambda x: x["parts"]["stoke"].update(
        z=None, pattern={"type": "row", "axis": "z", "first": "floor", "pitch": "6 in"}, count=2
    ),
    lambda x: x["parts"]["stoke"].update(
        pattern={"type": "row", "axis": "y", "first": "origin", "pitch": "6 in"},
        count=2,
        members=[{"n": 2, "z": {"from": "floor", "by": "3 in"}}],
    ),
]


@pytest.mark.parametrize("change", HEIGHTS)
def test_r2_v_fa6b_every_height_of_an_opening_says_its_point(change: Change) -> None:
    def without(x: dict[str, Any]) -> None:
        change(x)
        x["parts"]["stoke"] = {
            k: v for k, v in x["parts"]["stoke"].items() if v is not None and k != "z_point"
        }

    refused(without, "z_point")


def test_r2_v_fa11b_rests_on_follows_positions_and_faces() -> None:
    def assumed(x: dict[str, Any]) -> None:
        x["mode"] = "reference"
        x["datums"]["floor"]["source"] = {"status": "printed", "page": "p.1"}
        x["datums"]["springline"]["source"] = {"status": "printed", "page": "p.1"}
        x["datums"]["springline"]["at"]["by"] = {
            "value": "30 in",
            "status": "assumed",
            "reason": "Olsen's p.40",
        }
        x["parts"]["arch"]["rise"] = {
            "derive": {"expr": "s - f", "inputs": {"s": "springline", "f": "floor"}}
        }

    found = {f["what"]: f for f in facts(build(assumed))}
    assert found["arch.rise"]["rests_on"] == "assumed"
    assert "rests_on" in found["fb.x_from"]


SOURCES: list[tuple[Change | None, str]] = [
    (None, "a datum says where it comes from"),
    (None, "a position written as 'origin' alone: say why"),
    (None, "address shape"),
    (
        lambda x: x["frame"].update(book_names=[{"book": "LEFT", "frame": "left"}]),
        "book_names[0]",
    ),
    (lambda x: x.update(gaps=[{"what": "spy holes", "kind": "none-drawn"}]), "gaps[0]"),
    (  # a stock phrase is no basis: A1's rule refuses it, not a list of phrases
        lambda x: x["parts"]["box"].update(
            length={"value": "48 in", "status": "assumed", "reason": "the rule's constant"}
        ),
        "assumed with no basis",
    ),
    (
        lambda x: x["parts"]["box"].update(
            length={"value": "48 in", "status": "assumed", "reason": "the v1 design's depth"}
        ),
        "isn't a source of the kiln",
    ),
    (
        lambda x: x["parts"]["fb"].update(z_floor={"by": "-12 in"}),
        "say what the distance is measured from",
    ),
    (
        lambda x: x["parts"]["box"].update(
            width={"value": "36 in", "status": "printed", "page": "p.1"}
        ),
        "say which faces",
    ),
]


@pytest.mark.parametrize(("change", "message"), SOURCES)
def test_r2_v_fa12_reference_mode_asks_every_source_and_qualifier(
    change: Change | None, message: str
) -> None:
    problems = reference_problems(reference_min(change))
    assert any(message in p for p in problems), problems[:8]


def test_r2_r1_4_a_qualifier_s_printed_words_are_its_own() -> None:
    def copied(x: dict[str, Any]) -> None:
        words = "a modern wood firebox"
        x["parts"]["fb"]["source"] = {"status": "printed", "page": "p.1", "printed": words}
        x["parts"]["fb"]["role"] = {
            "value": "main",
            "status": "printed",
            "page": "p.1",
            "printed": words,
        }

    assert any("are fb.source's" in p for p in reference_problems(reference_min(copied)))


def test_r2_v_fa17a_an_answer_closes_a_question_on_a_position_s_reading() -> None:
    def answered(x: dict[str, Any]) -> None:
        x["answers"] = {"a1": {"record": "inputs §1", "date": "2026-11-19", "words": "the low one"}}
        x["parts"]["stoke"]["z"] = {
            "from": "floor",
            "by": {
                "readings": [
                    {
                        "id": "low",
                        "taken": True,
                        "value": "-6 in",
                        "status": "owner",
                        "owner": "a1",
                    },
                    {"id": "high", "value": "-3 in"},
                ]
            },
        }
        x["questions"] = {
            "q": {
                "ask": "which?",
                "chooses": ["stoke.z#low", "stoke.z#high"],
                "answer": "a1",
                "took": "stoke.z#low",
            }
        }

    assert build(answered).questions["q"].took == "stoke.z#low"


CHECKS: list[tuple[Change, str]] = [
    (
        lambda x: x["parts"]["box"]["walls"].update(
            sides={
                "faces": ["left"],
                "z_from": "floor",
                "z_to": {"from": "floor", "by": "48 in"},
                "thickness": "9 in",
            },
            upper={
                "faces": ["left"],
                "z_from": {"from": "floor", "by": "36 in"},
                "z_to": {"from": "floor", "by": "72 in"},
                "thickness": "4.5 in",
            },
        ),
        "overlap in height",
    ),
    (
        lambda x: x["parts"]["stoke"].update(
            states=[
                {"when": {"hours": ["0 hour", "5 hour"]}, "open": "100 percent"},
                {"when": {"hours": ["3 hour", "8 hour"]}, "open": "0 percent"},
            ]
        ),
        "hours overlap",
    ),
    (
        lambda x: x["parts"].update(
            hole={
                "kind": "opening",
                "role": "vent",
                "in": {"part": "box", "face": "back"},
                "joins": ["fb", "outside"],
                "width": "4 in",
                "height": "4 in",
            }
        ),
        "neither of which is box",
    ),
    (
        lambda x: x["parts"].update(
            hole={
                "kind": "opening",
                "role": "spy-hole",
                "in": {"part": "box", "face": "left"},
                "x": "200 in",
                "diameter": "2 in",
            }
        ),
        "isn't on box's left",
    ),
    (
        lambda x: x["parts"].update(
            w={
                "kind": "wall",
                "between": ["box", "fb"],
                "runs": "across",
                "x_face": "origin",
                "lining": {"thickness": "9 in"},
            }
        ),
        "facing face",
    ),
]


@pytest.mark.parametrize(("change", "message"), CHECKS)
def test_r2_r1_19_the_missing_consistency_checks(change: Change, message: str) -> None:
    refused(change, message)


def test_r2_n_corner_a_band_over_a_non_monotone_expression_is_sound() -> None:
    def radius(x: dict[str, Any]) -> None:
        x["parts"]["arch"]["rise"] = {
            "least": "14 in",
            "most": "22 in",
            "nominal": "18 in",
            "nominal_why": "the middle",
        }
        x["parts"]["arch"]["profile"] = {
            "name": "circular-segment",
            "radius": {
                "derive": {
                    "expr": "(s * s + 4 * h * h) / (8 * h)",
                    "inputs": {"s": "box.width", "h": "arch.rise"},
                }
            },
        }

    lo, hi, point = span(build(radius), "arch.profile.radius")
    # over a rise straddling the semicircle's 18 in on the 36 in span, the radius runs 18 to
    # 18.57 in; the corners (18.36 to 18.57) miss the least, the sound band holds it
    assert lo <= 18.0
    assert hi >= 18.571
    assert point == 18.0

    def distance(x: dict[str, Any]) -> None:
        x["parts"]["fb"]["y_centre"] = {
            "from": "origin",
            "by": {
                "least": "-1 in",
                "most": "1 in",
                "nominal": "0 in",
                "nominal_why": "the middle",
            },
        }
        x["parts"]["arch"]["rise"] = {
            "derive": {
                "expr": "sqrt((a - b) * (a - b))",
                "inputs": {"a": "fb.y_centre", "b": "box.y_centre"},
            }
        }

    lo, _, _ = span(build(distance), "arch.rise")
    assert lo == 0.0


def test_r2_n_wall_order_a_lining_is_chosen_by_height_not_order() -> None:
    def banded(order: list[str]) -> Change:
        def change(x: dict[str, Any]) -> None:
            bands = {
                "low": {
                    "faces": ["all"],
                    "z_to": {"from": "floor", "by": "30 in"},
                    "thickness": "13.5 in",
                },
                "high": {
                    "faces": ["all"],
                    "z_from": {"from": "floor", "by": "30 in"},
                    "thickness": "4.5 in",
                },
            }
            x["parts"]["box"]["walls"] = {k: bands[k] for k in order}
            x["parts"]["box"]["length"] = {"value": "99 in", "faces": "outside"}

        return change

    assert (
        span(build(banded(["high", "low"])), "box.back")
        == span(build(banded(["low", "high"])), "box.back")
        == (72.0, 72.0, 72.0)
    )


def test_r2_n_mirror_a_copy_is_reflected_by_each_field_s_meaning() -> None:
    def copies(x: dict[str, Any]) -> None:
        # the box's own lining leaves its back to the walls: one wall, recorded once (r2-25)
        x["parts"]["box"]["walls"]["sides"]["faces"] = ["left", "right", "front"]
        x["parts"]["w1"] = {
            "kind": "wall",
            "between": ["box", "outside"],
            "runs": "across",
            "x_face": "box.back",
            "y_from": "5 in",
            "y_to": "27 in",
            "lining": {"thickness": "4.5 in"},
        }
        x["parts"]["w2"] = {"kind": "wall", "like": "w1", "mirror": "y"}
        x["parts"]["fb"]["roof"] = {"form": "sloped", "rises_toward": "left", "slope": "10 percent"}
        x["parts"]["fb2"] = {"kind": "firebox", "like": "fb", "mirror": "y"}

    d = build(copies)
    assert span(d, "w2.right") == (-27.0, -27.0, -27.0)
    assert span(d, "w2.left") == (-5.0, -5.0, -5.0)
    fb2 = d.parts["fb2"]
    assert isinstance(fb2, parts.Firebox)
    assert fb2.roof is not None
    assert fb2.roof.rises_toward == "right"


def test_r2_n_variant_like_a_variant_reaches_the_copies() -> None:
    def varied(x: dict[str, Any]) -> None:
        x["parts"]["fb2"] = {"kind": "firebox", "like": "fb", "y_centre": "20 in"}
        x["variants"] = {"v": {"says": "a wider box", "set": {"fb.width": "16 in"}}}

    v = build(varied).with_variant("v")
    assert span(v, "fb2.left")[0] - span(v, "fb2.right")[0] == 16.0


def test_r2_r1_10_a_copy_is_written_so_that_it_reads_back() -> None:
    d = build(
        lambda x: x["parts"].update(fb2={"kind": "firebox", "like": "fb", "y_centre": "20 in"})
    )
    text = write(d)
    assert "like: fb" in text
    assert parse(text).data() == d.data()


def test_r2_n_canonical_two_files_meaning_one_kiln_write_alike() -> None:
    a = build(lambda x: x["parts"]["box"].update(length="4 ft"))
    b = build(lambda x: x.update(parts=dict(reversed(list(x["parts"].items())))))
    assert write(a) == write(b)


def test_r2_r1_3_v1_fires_to_the_firing_s_end_not_a_stage_s() -> None:
    def hand_over(x: dict[str, Any]) -> None:
        x["firing"]["stages"] = {
            "electric": {"brings_up": ["box"]},
            "gas": {"after": "electric", "brings_up": ["box"]},
        }
        x["firing"]["targets"] = {
            "hand-over": {
                "zone": "box",
                "during": "electric",
                "cone": {"least": "012", "most": "010"},
            },
            "top": {"zone": "box", "cone": "10"},
        }

    t = translate(build(hand_over))
    assert t.kiln is not None, t.refused
    assert t.kiln.firing.cone == "10"
    assert any(a.what == "firing.targets.hand-over" for a in t.approximations)


def _two_stages(x: dict[str, Any], targets: dict[str, Any]) -> None:
    # written last stage first: the order in the file never decides
    x["firing"]["stages"] = {
        "glaze": {"after": "body", "brings_up": ["box"]},
        "body": {"brings_up": ["box"]},
    }
    x["firing"]["targets"] = targets


def test_a6_c4_1_the_top_cone_during_the_last_stage_is_v1_s() -> None:
    d = build(
        lambda x: _two_stages(
            x,
            {
                "top": {"zone": "box", "during": "glaze", "cone": "11"},
                "early": {"zone": "box", "during": "body", "cone": "08"},
            },
        )
    )
    assert firing.end_targets(d.firing) == {"box": ["top"]}  # type: ignore[arg-type]
    t = translate(d)
    assert t.kiln is not None, t.refused
    assert t.kiln.firing.cone == "11"
    said = {a.what: a for a in t.approximations}
    assert "the stage no other follows" in said["firing.targets.top"].why
    assert "another stage follows" in said["firing.targets.early"].why


def test_a6_c4_2_a_final_temperature_with_a_stage_cone_fires_to_the_temperature() -> None:
    d = build(
        lambda x: _two_stages(
            x,
            {
                "stage-cone": {"zone": "box", "during": "body", "cone": "06"},
                "final": {"zone": "box", "temperature": "2300 degF"},
            },
        )
    )
    t = translate(d)
    assert t.kiln is not None, t.refused
    assert t.kiln.firing.cone is None
    assert t.document is not None
    assert t.document["firing"]["top_temperature"] == "2300 degF"


def test_a6_two_end_targets_without_places_are_refused() -> None:
    refused(
        lambda x: x["firing"]["targets"].update(hot={"zone": "box", "temperature": "2350 degF"}),
        "end targets at one place",
    )


def test_a6_end_targets_at_two_places_give_v1_the_hottest_whatever_the_order() -> None:
    def placed(order: list[str]) -> Callable[[dict[str, Any]], None]:
        both = {
            "front": {"zone": "box", "position": "front", "cone": "9"},
            "back": {"zone": "box", "position": "back", "cone": "11"},
        }
        return lambda x: x["firing"].update(targets={k: both[k] for k in order})

    for order in (["front", "back"], ["back", "front"]):
        t = translate(build(placed(order)))
        assert t.kiln is not None
        assert t.kiln.firing.cone == "11"


def test_a6_target_time_and_sized_for_reach_v1() -> None:
    def gas(x: dict[str, Any]) -> None:
        x["firing"]["target_time"] = {"least": "8 h", "most": "12 h"}
        x["parts"]["wood"]["fuel"] = "propane"
        x["parts"]["b"] = {
            "kind": "burners",
            "fires": "box",
            "type": "venturi",
            "count": 2,
            "fuel": "wood",
            "supply": "line",
            "sized_for": "fast",
        }
        x["parts"]["line"] = {
            "kind": "gas-supply",
            "form": "line",
            "fuel": "wood",
            "pressure": "11 inch_H2O",
        }

    d = build(gas)
    t = translate(d)
    assert t.kiln is not None, t.refused
    assert t.document is not None
    assert t.document["firing"]["target_time"] == "10 hour"
    assert t.document["heat"]["gas"]["firing_speed"] == "fast"
    assert any(a.what == "firing.target_time" for a in t.approximations)
    assert t.kiln.firing.target_time is not None


def _elements(power: Any, breaker: Any = "60 A") -> Callable[[dict[str, Any]], None]:
    def add(x: dict[str, Any]) -> None:
        x["parts"]["el"] = {
            "kind": "elements",
            "in": [{"part": "box", "face": "left"}],
            "power": power,
            "supply": {"voltage": "240 V", "breaker": breaker},
        }

    return add


SOLVE = {"solve": {"rule": "the circuit's own sizing, worked on each run"}}


def test_a5_a_solved_value_stores_no_number_and_facts_say_the_tool_finds_it() -> None:
    d = build(_elements(SOLVE))
    with pytest.raises(NotGivenError, match="the tool's to find"):
        Resolver(d).path("el.power")
    found = {f["what"]: f for f in facts(d)}
    assert found["el.power"]["status"] == "solved by the tool"
    assert "value" not in found["el.power"]
    refused(_elements({**SOLVE, "value": "12 kW"}), "give one of a value")
    refused(_elements({**SOLVE, "status": "printed"}), "solves for has no source")


def test_a5_the_translator_hands_v1_its_own_sizing_and_says_so() -> None:
    t = translate(build(_elements(SOLVE)))
    assert t.kiln is not None, t.refused
    assert t.document is not None
    assert "power" not in t.document["heat"]["electric"]
    said = {a.what: a for a in t.approximations}
    assert "v1's own sizing" in said["el.power"].why


def test_a5_the_translator_refuses_a_solved_value_v1_can_t_size_naming_it() -> None:
    t = translate(build(_elements("10 kW", SOLVE)))
    assert t.kiln is None
    assert t.refused is not None
    assert "el.supply.breaker is the tool's to find" in t.refused


def test_a5_a_reference_solved_value_names_its_rule_s_page() -> None:
    d = build(_elements(SOLVE))
    assert "el.power is the tool's to find: give its rule's page (or src)" in reference_problems(d)
    paged = build(_elements({"solve": {**SOLVE["solve"], "page": "p.256"}}))
    assert not any("el.power" in p for p in reference_problems(paged))


def test_a5_pnw_stores_no_breaker_and_no_cylinder_count() -> None:
    d = load(EXAMPLES / "pnw-hybrid-crossdraft.yaml")
    for path in ("elements.supply.breaker", "cylinders.count"):
        with pytest.raises(NotGivenError, match="the tool's to find"):
            Resolver(d).path(path)
    assert "60 A" not in (EXAMPLES / "pnw-hybrid-crossdraft.yaml").read_text(encoding="utf-8")


def test_a5_c4_9_input_and_accepts_a_range_of_choices_is_not_a_band() -> None:
    def one(**extra: Any) -> Callable[[dict[str, Any]], None]:
        return lambda x: x["parts"]["box"].update(length={"value": "48 in", **extra})

    d = build(one(input="required", accepts={"least": "36 in", "most": "72 in"}))
    assert span(d, "box.length") == (48.0, 48.0, 48.0)  # the accepted range isn't uncertainty
    refused(one(accepts={"least": "36 in"}), "give input")
    refused(one(input="optional", accepts={"least": "72 in", "most": "36 in"}), "more than")
    refused(one(input="optional", accepts={}), "least, its most or both")


def _pending(confirm: Any) -> Callable[[dict[str, Any]], None]:
    return lambda x: x["parts"]["box"].update(
        width={
            "value": "36 in",
            "status": "drawing",
            "page": "p.9",
            "figure": "Fig 1-1",
            "confirm": confirm,
        }
    )


def test_a8_a_pending_value_is_reported_by_facts_and_the_audit() -> None:
    from kilndesigner.design2.audit import Record, audit

    d = build(_pending({"pending": "a blind reading of Fig 1-1"}))
    found = {f["what"]: f for f in facts(d)}
    assert found["box.width"]["pending"] == "a blind reading of Fig 1-1"
    said = [p for p in audit(d, Record()) if p.path == "box.width"]
    assert "pending: a blind reading of Fig 1-1" in [p.says for p in said]


def test_a8_reference_mode_refuses_a_pending_value_that_names_no_check() -> None:
    bare = build(_pending("pending"))
    assert any("box.width is pending: name the check" in p for p in reference_problems(bare))
    named = build(_pending({"pending": "question q1"}))
    assert not any("is pending" in p for p in reference_problems(named))


def test_a8_a_check_s_text_may_name_a_file_path() -> None:
    d = build(_pending({"pending": "blind reading, docs/reviews/x/pending-readings.yaml pr-1"}))
    from kilndesigner.design2.sources import text_problems

    assert text_problems(d) == []
    said = build(
        lambda x: x["parts"]["box"].update(
            width={"value": "36 in", "status": "inferred", "reason": "see docs/x/y.yaml"}
        )
    )
    assert text_problems(said)  # elsewhere the path rule still holds


def test_a8_a_bare_pending_survives_a_write_and_a_read_back() -> None:
    d = build(_pending("pending"))
    again = parse(write(d))
    assert write(again) == write(d)
    found = {f["what"]: f for f in facts(again)}
    assert found["box.width"]["pending"] == "no check named"
    assert any("box.width is pending: name the check" in p for p in reference_problems(again))


READ_IN_ROUND_3 = {
    "hotchkiss-raw-clay": ["pr-1"],
    "ellington-new-hog": ["pr-2"],
    "bidai": ["pr-3", "pr-5", "pr-6"],
    "fujiwara-bizen": ["pr-4", "pr-7"],
    "kannofen": ["pr-8"],
}
"""The agents' readings of revisions 2 and 3 entered pending (pr-1 to pr-8), which blind round 3
read (record/blind-round-3.yaml) and Part C entered as it answered them."""


@pytest.mark.parametrize("name", LOADED)
def test_a8_the_agents_readings_await_their_blind_reading(name: str) -> None:
    """A reading blind round 3 confirmed is no longer pending; what Part C read on the scan and no
    blind round has confirmed yet awaits the next, each mark naming it: "blind round 5"."""
    d = load(EXAMPLES / f"{name}.yaml")
    pending = {str(f["pending"]) for f in facts(d) if "pending" in f}
    for check in READ_IN_ROUND_3.get(name, []):
        assert not any(p.endswith(f"pending-readings.yaml {check}") for p in pending), check
    assert all(p.startswith("blind round 5") for p in pending), pending


def test_r2_r1_37_a_vault_from_the_floor_reaches_v1_as_its_catenary_arch() -> None:
    def floor_vault(x: dict[str, Any]) -> None:
        x["parts"]["arch"]["springings"] = {
            "left": {"face": "left", "z": "floor"},
            "right": {"face": "right", "z": "floor"},
        }
        x["parts"]["arch"]["z_crown"] = {"from": "floor", "by": "40 in"}
        x["parts"]["arch"].pop("rise")

    t = translate(build(floor_vault))
    assert t.document is not None
    assert t.document["roof"]["type"] == "catenary_arch"


def test_r2_r1_39_no_chimney_is_said() -> None:
    t = translate(build())
    assert any(a.what == "the chimney" for a in t.approximations)


# ---- the coverage note and purity ----------------------------------------------------------------


def _classes() -> dict[str, type[BaseModel]]:
    out: dict[str, type[BaseModel]] = {}
    for mod in (design_module, firing, frame, parts, values):
        for name, obj in vars(mod).items():
            if inspect.isclass(obj) and issubclass(obj, BaseModel):
                out[name] = obj
    return out


def test_the_coverage_note_lists_the_78_requirements_once_each_by_real_fields() -> None:
    items = coverage()
    ids = [c.id for c in items]
    assert len(ids) == len(set(ids)) == 78
    classes = _classes()
    for c in items:
        assert c.fields or c.functions, c.id
        for f in c.fields:
            cls, _, name = f.partition(".")
            assert cls in classes, f"{c.id}: {cls}"
            assert name in classes[cls].model_fields, f"{c.id}: {f}"
        for fn in c.functions:
            module, *rest = fn.split(".")
            obj: Any = __import__(f"kilndesigner.design2.{module}", fromlist=["*"])
            for attr in rest:
                obj = getattr(obj, attr)
            assert callable(obj), f"{c.id}: {fn}"
        assert c.carried == "yes" or c.note, f"{c.id} isn't carried in full: say what's missing"
        assert set(c.prototypes) <= set(NAMES)


def _a1(change: Callable[[dict[str, Any]], object]) -> list[str]:
    from kilndesigner.design2.sources import status_problems, text_problems

    d = build(change)
    return status_problems(d) + text_problems(d)


def test_a1_a_plain_user_value_is_free() -> None:
    assert _a1(lambda x: None) == []


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ({"value": "36 in", "status": "assumed", "reason": "centred"}, "assumed with no basis"),
        ({"value": "36 in", "status": "printed", "page": "p.9"}, "words as printed"),
        ({"value": "36 in", "status": "printed", "printed": "3 FT"}, "give its page"),
        (
            {
                "value": "36 in",
                "status": "scaled",
                "page": "p.9",
                "figure": "Fig 1",
                "spread": "±1",
            },
            "scaled against",
        ),
        ({"value": "36 in", "status": "drawing", "page": "p.9"}, "page and figure"),
        ({"value": "36 in", "status": "inferred"}, "rests on"),
        ({"value": "36 in", "status": "owner"}, "give the answer"),
        ({"value": "36 in", "status": "proposed"}, "rule or the run"),
    ],
)
def test_a1_each_status_requires_its_fields(value: dict[str, Any], message: str) -> None:
    problems = _a1(lambda x: x["parts"]["box"].update(width=value))
    assert any(message in p and p.startswith("box.width") for p in problems), problems


@pytest.mark.parametrize(
    "value",
    [
        {
            "value": "36 in",
            "status": "assumed",
            "rule": {
                "words": "the rule as printed, 3ft. as a rule",
                "page": "p.9",
                "condition": "it is wood",
                "meets": "met as stated",
            },
        },
        {"value": "36 in", "status": "printed", "page": "p.9", "printed": "3 FT"},
    ],
)
def test_a1_a_status_with_its_fields_stands(value: dict[str, Any]) -> None:
    """(A borrowed basis stands where its link resolves: the A4 tests, with two designs.)"""
    assert [p for p in _a1(lambda x: x["parts"]["box"].update(width=value)) if "box." in p] == []


def test_a1_every_source_is_found_by_walking_positions_readings_and_stoking() -> None:
    def change(x: dict[str, Any]) -> None:
        bare = {"status": "assumed", "reason": "on the centre line"}
        x["parts"]["box"]["y_centre"] = {"from": "origin", "source": bare}
        x["parts"]["fb"]["stoking"] = {"faces": [["front"]][0], "source": dict(bare)}
        x["parts"]["box"]["length"] = {
            "readings": [
                {"id": "a", "value": "48 in", "status": "printed", "page": "p.1", "taken": True},
                {"id": "b", "value": "50 in", "status": "printed", "page": "p.2", "printed": "50"},
            ]
        }

    problems = _a1(change)
    assert any(p.startswith("box.y_centre.source is assumed") for p in problems), problems
    assert any(p.startswith("fb.stoking.faces is assumed") for p in problems), problems
    assert any(p.startswith("box.length.readings[0]#a is printed") for p in problems), problems
    assert not any("#b" in p for p in problems)


def test_a1_an_empty_source_is_refused() -> None:
    refused(lambda x: x["parts"]["box"].update(source={}), "an empty source isn't a source")


@pytest.mark.parametrize(
    "reason",
    [
        "as in examples/tamba.yaml",
        "the v1 design's",
        "taken from the dataset",
        "kept from round 2",
        "as the earlier prototype had it",
    ],
)
def test_a1_prose_never_names_what_isn_t_a_source(reason: str) -> None:
    rule = {
        "words": "the rule as printed, 3ft. as a rule",
        "page": "p.9",
        "condition": "it is wood",
        "meets": "met as stated",
    }
    value = {"value": "36 in", "status": "assumed", "rule": rule, "reason": reason}
    problems = _a1(lambda x: x["parts"]["box"].update(width=value))
    assert any(p.startswith("box.width.reason names") for p in problems), problems


def test_a1_reference_mode_refuses_a_status_without_its_fields() -> None:
    d = build(
        lambda x: x["parts"]["box"].update(
            width={"value": "36 in", "status": "assumed", "reason": "about right"}
        )
    )
    assert any("assumed with no basis" in p for p in reference_problems(d))
    assert not any("assumed with no basis" in p for p in reference_problems(d, sources=False))


def test_a3_every_field_with_a_default_says_what_reference_mode_asks_of_it() -> None:
    """Every field with a default, on every part, the design, the frame and the firing, is either
    addressed in reference mode, a stated absence, or presentation only: no default decides a
    meaning unmarked. (The value and source machinery in values.py are a value's own parts.)"""
    unmarked: list[str] = []
    count = 0
    for cname, cls in _classes().items():
        if cls.__module__.endswith(".values"):
            continue
        for name, info in cls.model_fields.items():
            if info.is_required():
                continue
            count += 1
            if values.reference_rule(info) is None:
                unmarked.append(f"{cname}.{name}")
    assert count > 300
    assert unmarked == [], unmarked
    assert values.reference_rule(values.Offset.model_fields["from_"]) is None  # see below


def test_a3_a_position_s_datum_isn_t_left_to_its_default_in_reference_mode() -> None:
    d = build(lambda x: x["parts"]["box"].update(y_centre={"by": "0 in"}))
    assert any("what the distance is measured from" in p for p in reference_problems(d))


def _a3(change: Callable[[dict[str, Any]], object]) -> list[str]:
    from kilndesigner.design2.sources import addressed_problems

    return addressed_problems(build(change))


A3_UNADDRESSED: list[tuple[Change, str]] = [
    (lambda x: x["parts"]["arch"].pop("rise"), "arch: address rise"),
    (lambda x: x["parts"]["stoke"].pop("z"), "stoke: address x or y or z or bearing"),
    (lambda x: x["parts"]["box"].pop("y_centre"), "box: address y_centre"),
]


@pytest.mark.parametrize(("change", "message"), A3_UNADDRESSED)
def test_a3_a_field_a_consumer_reads_is_asked_from_the_schema(change: Change, message: str) -> None:
    assert any(p.startswith(message) for p in _a3(change)), _a3(change)


def test_a3_not_given_addresses_a_field() -> None:
    def change(x: dict[str, Any]) -> None:
        x["parts"]["arch"]["rise"] = {"not_given": {"kind": "not-printed"}}

    assert not any(p.startswith("arch: address rise") for p in _a3(change))


def _length_fields() -> list[tuple[str, str, Any]]:
    """Every field of every model that holds a length value (a ``Sourced[Length]``, alone, in a
    list or a dict), with its annotation."""
    out: list[tuple[str, str, Any]] = []

    def holds_length(t: Any, seen: set[int]) -> bool:
        if id(t) in seen:
            return False
        seen.add(id(t))
        meta = getattr(t, "__pydantic_generic_metadata__", None)
        if inspect.isclass(t) and issubclass(t, values.Valued) and meta and meta.get("args"):
            return values.dimension_of(meta["args"][0]) == ("[length]", "length")
        inner = getattr(t, "__value__", None)
        if inner is not None and type(t).__name__ == "TypeAliasType":
            return holds_length(inner, seen)
        return any(holds_length(a, seen) for a in typing_args(t))

    for cls_name, cls in _classes().items():
        for name, info in cls.model_fields.items():
            if cls_name in ("VaryStation",) or name in ("least", "most", "nominal", "value"):
                continue  # a value's own parts, and a station's value (its parent's qualifiers)
            if holds_length(info.annotation, set()):
                # a required field's Annotated markers are moved to its metadata by pydantic
                marked = Annotated[info.annotation, *info.metadata] if info.metadata else None
                out.append((cls_name, name, marked or info.annotation))
    return out


def typing_args(t: Any) -> tuple[Any, ...]:
    from typing import get_args

    return get_args(t)


def test_a2_every_length_field_of_every_part_kind_takes_qualifiers_by_its_type() -> None:
    """Each length field's type declares the qualifiers it takes, and each has its rule (A2)."""
    fields = _length_fields()
    assert len(fields) > 60
    untyped = [f"{c}.{n}" for c, n, a in fields if values.takes_of(a) is None]
    assert untyped == [], untyped
    for c, n, a in fields:
        takes = values.takes_of(a)
        assert takes is not None
        rules = values.QUALIFIER_RULES[takes.kind]
        assert takes.faces | takes.measured <= set(rules), f"{c}.{n}: a qualifier with no rule"
    by = {f"{c}.{n}": values.takes_of(a) for c, n, a in fields}
    assert by["Station.width"] is values.SIZE
    assert by["RoofStation.span"] is values.WITHIN
    assert by["Grate.width"] is by["AshPit.length"] is by["AshPit.width"] is values.WITHIN
    assert by["Bars.pitch"] is by["Ring.pitch"] is values.PITCH
    assert by["Row.pitch"] is by["Grid.pitch_x"] is values.PITCH_LINE  # round no ring
    assert by["Bars.gap"] is values.GAP  # clear between bars: its rule takes a bar off centres
    assert by["BagWall.thickness"] is by["Ring.radius"] is values.PLAIN


@pytest.mark.parametrize(
    ("where", "value", "message"),
    [
        (("box", "walls"), None, None),
        (("box", "width"), {"value": "45 in", "faces": "clear"}, "faces clear on a size"),
        (("box", "width"), {"value": "45 in", "measured": "arc"}, "measured arc on a size"),
        (
            ("box", "width"),
            {"value": "45 in", "faces": "inside", "ends": {"left": "inner"}},
            "faces or its ends, not both",
        ),
        (
            ("stoke", "width"),
            {"value": "9 in", "faces": "centres"},
            "faces centres on a opening",
        ),
    ],
)
def test_a2_a_qualifier_with_no_rule_on_its_type_is_refused_at_load(
    where: tuple[str, str], value: Any, message: str | None
) -> None:
    if message is None:
        return
    part, field = where
    refused(lambda x: x["parts"][part].update({field: value}), message)


def test_a2_a_reading_s_qualifier_is_checked_by_its_field_s_type() -> None:
    refused(
        lambda x: x["parts"]["box"].update(
            width={
                "readings": [
                    {"id": "a", "value": "45 in", "faces": "inside", "taken": True},
                    {"id": "b", "value": "47 in", "faces": "clear"},
                ]
            }
        ),
        "faces clear on a size",
    )


def test_a2_a_grate_s_width_takes_outside_and_a_bar_gap_takes_clear() -> None:
    for t, q in ((values.WITHIN, "outside"), (values.PITCH, "clear")):
        t.check(values.Sourced[Any].model_validate({"value": "4 in", "faces": q}))
    with pytest.raises(ValueError, match="faces clear on a within"):
        values.WITHIN.check(values.Sourced[Any].model_validate({"value": "4 in", "faces": "clear"}))


def test_the_format_imports_no_engine_but_the_translator_model_py() -> None:
    """The import-linter contract forbids design2 every engine module but units, and allows the
    translator alone to import model.py (ADR 0018)."""
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    contracts = config["tool"]["importlinter"]["contracts"]
    (contract,) = [c for c in contracts if c["source_modules"] == ["kilndesigner.design2"]]
    package = Path(design2.__file__).parents[1]
    engine = {
        f"kilndesigner.{p.stem if p.is_file() else p.name}"
        for p in package.iterdir()
        if (p.suffix == ".py" and p.stem != "__init__") or (p / "__init__.py").exists()
    } - {"kilndesigner.units", "kilndesigner.design2"}
    assert engine <= set(contract["forbidden_modules"])
    assert contract["ignore_imports"] == ["kilndesigner.design2.translate -> kilndesigner.model"]
    for path in Path(design2.__file__).parent.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imported = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        allowed = {"kilndesigner.units"}
        if path.stem == "translate":
            allowed.add("kilndesigner.model")
        engine_imports = {m for m in imported if m.startswith("kilndesigner.")} - allowed
        assert all(m.startswith("kilndesigner.design2") for m in engine_imports), path.name


# ---- revision 3, stream B: values, sources, checks, firing and fuel -----------------------------

BRICK = {
    "value": "9 in",
    "status": "assumed",
    "rule": {
        "page": "p.2",
        "words": "a standard brick",
        "condition": "the courses are brick",
        "meets": "met as stated",
    },
}
"""A brick's length assumed on a rule, the reference a figure is scaled against (c1-15)."""


def _rests_on(d: Design, path: str) -> str:
    return next(str(f["rests_on"]) for f in facts(d) if f["what"] == path)


def _scaled_against(ref: Any) -> Change:
    def change(x: dict[str, Any]) -> None:
        x["constants"] = {"brick": BRICK}
        x["sources"] = {"brick-size": {"status": "assumed", "rule": BRICK["rule"]}}
        x["parts"]["box"]["length"] = {
            "value": "48 in",
            "status": "printed",
            "page": "p.1",
            "printed": "4'",
        }
        x["parts"]["fb"]["width"] = {
            "value": "18 in",
            "status": "scaled",
            "page": "p.1",
            "figure": "Fig 1",
            "against": ref,
            "spread": "±1 in, the drawn line",
        }

    return change


def test_r3_c2_7_against_names_a_sourced_value_its_status_flowing_into_rests_on() -> None:
    from kilndesigner.design2.sources import status_problems

    assert _rests_on(build(_scaled_against("constants.brick")), "fb.width") == "assumed"
    assert _rests_on(build(_scaled_against("brick-size")), "fb.width") == "assumed"
    printed = build(_scaled_against("box.length"))
    assert _rests_on(printed, "fb.width") == "scaled"
    assert not [p for p in status_problems(printed) if p.startswith("fb.width")]
    words = build(_scaled_against("the printed 4' length"))
    assert _rests_on(words, "fb.width") == "scaled"  # words name nothing: refused, not ranked
    said = [p for p in status_problems(words) if p.startswith("fb.width")]
    assert said
    assert "name the sourced value it is scaled on" in said[0]
    several = build(_scaled_against(["box.length", "constants.brick"]))
    assert _rests_on(several, "fb.width") == "assumed"


FIG_SCALE = {
    "least": "11 px/in",
    "most": "13 px/in",
    "status": "scaled",
    "page": "p.1",
    "figure": "Fig 1",
    "against": "constants.brick",
}


def _drawn(px: str) -> dict[str, Any]:
    return {"value": px, "status": "drawing", "page": "p.1", "figure": "Fig 1", "drawn": px}


def _one_scale(x: dict[str, Any]) -> None:
    x["constants"] = {"brick": BRICK, "fig-1": FIG_SCALE}
    stoke = x["parts"]["stoke"]
    for field, px in (("width", "110 px"), ("height", "99 px")):
        stoke[field] = {
            "derive": {"expr": "d / s", "inputs": {"d": _drawn(px), "s": "constants.fig-1"}}
        }


def test_r3_b0_13_values_scaled_off_one_figure_move_together_on_its_one_scale() -> None:
    from kilndesigner.design2.sources import status_problems

    d = build(_one_scale)
    assert span(d, "stoke.width")[:2] == (round(110 / 13, 6), 10.0)
    assert span(d, "stoke.height")[:2] == (round(99 / 13, 6), 9.0)
    r = Resolver(d)
    lo, hi, _ = sub(r.path("stoke.width"), r.path("stoke.height")).span().magnitudes("inch")
    assert 0.8 < lo <= 11 / 13  # 11 in over the scale: never −0.54 to 2.38 in
    assert 1.0 <= hi < 1.06
    assert _rests_on(d, "stoke.width") == "assumed"  # on the scale, on the assumed brick
    assert not [p for p in status_problems(d) if p.startswith("stoke.")]

    def apart(x: dict[str, Any]) -> None:
        _one_scale(x)
        x["parts"]["fb"]["width"] = {
            "least": "17 in",
            "most": "19 in",
            "status": "scaled",
            "page": "p.1",
            "figure": "Fig 1",
            "against": "constants.brick",
        }

    said = [p for p in status_problems(build(apart)) if p.startswith("fb.width")]
    assert said == [
        "fb.width is scaled off Fig 1, whose scale is constants.fig-1: derive it from that "
        "scale, so the values scaled off one figure move together"
    ]


def test_r3_b0_13_a_derivation_off_a_figure_s_scale_may_be_scaled() -> None:
    def scaled(x: dict[str, Any]) -> None:
        _one_scale(x)
        width = x["parts"]["stoke"]["width"]
        width.update(status="scaled", page="p.1", figure="Fig 1", against="constants.fig-1")
        width.update(faces="clear")

    problems = reference_problems(reference_min(scaled))
    assert not [p for p in problems if p.startswith("stoke.width")], problems


def test_r3_c2_60_a_reading_s_qualifiers_are_checked_like_a_value_s() -> None:
    """Singh's door (c2-60, the coverage's sc08): its outside width, a reading beside the clear
    one, is refused as a value's would be; so are a reading's measured, ends and series."""
    door = {
        "readings": [
            {"id": "inside", "taken": True, "faces": "clear", "least": "20.6 in", "most": "22 in"},
            {"id": "outside", "faces": "outside", "least": "26 in", "most": "27.4 in"},
        ]
    }
    refused(lambda x: x["parts"]["stoke"].update(width=door), "faces outside on a opening")

    def two(**second: Any) -> dict[str, Any]:
        return {"readings": [{"id": "a", "value": "48 in", "taken": True}, {"id": "b", **second}]}

    refused(
        lambda x: x["parts"]["box"].update(length=two(value="50 in", measured="arc")),
        "measured arc on a size",
    )
    refused(
        lambda x: x["parts"]["stoke"].update(width=two(value="9 in", ends={"left": "inner"})),
        "only a part's size names its ends",
    )
    refused(
        lambda x: x["parts"]["box"].update(length=two(value="50 in", series="orton")),
        "series is a cone's",
    )


def test_r3_c3_14_each_reading_of_a_position_names_its_own_datum() -> None:
    """The oil's head (c3-14): 10 ft over the top plate (the text) and 9 ft over the gate valve
    (the figure), each reading from its own datum; one place, read two ways."""

    def drip(x: dict[str, Any]) -> None:
        for name, at in (("plates", "20 in"), ("valve", "32 in")):
            x["datums"][name] = {"axis": "z", "is": name, "at": {"from": "floor", "by": at}}
        x["parts"]["oil"] = {"kind": "fuel", "fuel": "oil", "burns_in": ["fb"]}
        readings = [
            {"id": "text", "taken": True, "value": "10 ft"},
            {"id": "figure", "value": "9 ft", "from": "valve"},
        ]
        x["parts"]["drips"] = {
            "kind": "oil-drip",
            "in": "fb",
            "fuel": "oil",
            "count": 3,
            "feed": {"z_head": {"from": "plates", "by": {"readings": readings}}},
        }

    d = build(drip)
    assert span(d, "drips.feed.z_head") == (140.0, 140.0, 140.0)
    read = {f["reading_id"]: f for f in facts(d) if "reading_id" in f}
    assert read["figure"]["from"] == "valve"
    assert "from" not in read["text"]  # the position's own datum


def test_r3_c1_12_a_position_ranks_by_what_it_rests_on_a_gap_as_not_given() -> None:
    """A face ranks by the fields it is worked out from (Conrad's station placed from a printed
    back face rests on printed, not on an assumed width); a distance not given is not given."""

    def conrad(x: dict[str, Any]) -> None:
        printed = {"status": "printed", "page": "p.1", "printed": "4'"}
        x["parts"]["box"]["length"] = {"value": "48 in", **printed}
        x["parts"]["box"]["x_from"] = {"from": "origin", "source": printed}
        x["parts"]["box"]["width"] = {"value": "36 in", "status": "assumed", "reason": "about"}
        x["datums"]["neck"] = {
            "axis": "x",
            "is": "the neck",
            "at": {"from": "box.back", "by": {"value": "-19 in", **printed}},
        }
        x["datums"]["gap"] = {"axis": "z", "is": "a level", "at": {"from": "floor"}}
        x["datums"]["gap"]["at"]["by"] = _unsaid()

    d = build(conrad)
    by = {f["what"]: f.get("rests_on") for f in facts(d)}
    assert by["neck.at"] == "printed"
    assert by["gap.at"] == "not given"


def _printed(value: str, words: str) -> dict[str, Any]:
    return {"value": value, "status": "printed", "page": "p.9", "printed": words}


def test_r3_c3_8_c1_11_a_derivation_takes_a_power_and_a_cube_root() -> None:
    """Olsen's three-chamber kiln's chambers each a cube of the printed 120 cu ft (c1-11), a
    kit's stacking cube (c3-8): the side is the volume's cube root, written either way; a square's
    area is its side squared; a power may be a sourced constant's."""

    def cube(expr: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            box = x["parts"]["box"]
            box["volume"] = _printed("120 ft**3", "each chamber is 120 cu. ft")
            box["volume_is"] = "inside"
            box["width"] = {"derive": {"expr": expr, "inputs": {"v": "box.volume"}}}

        return change

    for expr in ("cbrt(v)", "v ** (1 / 3)"):
        lo, hi, point = span(build(cube(expr)), "box.width")
        assert round(lo, 3) == round(hi, 3) == round(120 ** (1 / 3) * 12, 3)  # 59.2 in
        assert point is not None

    def square(x: dict[str, Any]) -> None:
        stoke = x["parts"]["stoke"]
        stoke.update(shape="rectangle", area_is="clear", count=1)
        stoke["area"] = {"derive": {"expr": "w ** 2", "inputs": {"w": "stoke.width"}}}

    area = Resolver(build(square)).path("stoke.area").span().magnitudes("inch**2")
    assert _round(area)[:2] == (81.0, 81.0)  # its sizes agree
    half = {
        "value": "0.5",
        "status": "assumed",
        "rule": {
            "words": "the rule as printed, 3ft. as a rule",
            "page": "p.9",
            "condition": "stated",
            "meets": "met as stated",
        },
    }

    def side(of: Any) -> Change:
        def change(x: dict[str, Any]) -> None:
            square(x)
            rise = {"derive": {"expr": "a ** k", "inputs": {"a": of, "k": half}}}
            x["parts"]["arch"]["rise"] = rise

        return change

    assert span(build(side("stoke.area")), "arch.rise")[:2] == (9.0, 9.0)
    below = {"least": "-1 in**2", "most": "4 in**2", "status": "assumed", "rule": half["rule"]}
    refused(side(below), "falls below zero")


def test_r3_c1_11_floor_and_ceil_a_count_whole_and_a_step() -> None:
    """The Kyoto type's flues (c1-11): as many 5 in flues as fit across, 9 in apart (5 on 73 in,
    12 on 168 in), a count worked out whole; a size rounded up to a half brick (c2-45)."""
    flue = {"value": "5 in", "status": "printed", "page": "p.96", "printed": "5 in flues"}
    apart = {"value": "9 in", "status": "printed", "page": "p.96", "printed": "9 in apart"}

    def flues(expr: str) -> Change:
        count = {"derive": {"expr": expr, "inputs": {"w": "box.width", "f": flue, "g": apart}}}
        return lambda x: x["parts"]["stoke"].update(count=count)

    d = build(flues("floor((w + g) / (f + g))"))
    assert Resolver(d).path("stoke.count").span().magnitudes("")[:2] == (3.0, 3.0)  # on 36 in
    refused(flues("(w + g) / (f + g)"), "isn't whole, where the field takes a count")
    half = {"value": "4.5 in", "status": "printed", "page": "p.77", "printed": "a half brick"}
    rise = {"derive": {"expr": "ceil(w / 5, h)", "inputs": {"w": "box.width", "h": half}}}
    d = build(lambda x: x["parts"]["arch"].update(rise=rise))
    assert span(d, "arch.rise")[:2] == (9.0, 9.0)  # 7.2 in, up to two half bricks


def _stages(petit: dict[str, Any]) -> Change:
    """La Borne's firing (c1-11): the preheat 2½–3 days, le petit feu up to four, le grand feu
    about one; the firing's time their sum."""

    def change(x: dict[str, Any]) -> None:
        x["firing"]["stages"] = {
            "preheat": {"duration": {"least": "2.5 d", "most": "3 d"}},
            "petit": {"after": "preheat", "duration": petit},
            "grand": {"after": "petit", "duration": "1 d"},
        }
        stages = x["firing"]["stages"]
        inputs = {k: f"firing.stages.{s}.duration" for k, s in zip("abc", stages, strict=True)}
        x["firing"]["time"] = {"derive": {"expr": "a + b + c", "inputs": inputs}}

    return change


def test_r3_c1_11_an_up_to_band_s_least_is_not_given_never_minus_infinity() -> None:
    d = build(_stages({"most": "4 d"}))
    (time,) = [f for f in facts(d) if f["what"] == "firing.time"]
    assert time["least"] == "not given"
    assert Resolver(d).path("firing.time").span().magnitudes("day")[1] == 8.0
    rate = {
        "value": "1 in/d",
        "status": "assumed",
        "rule": {
            "words": "the rule as printed, 3ft. as a rule",
            "page": "p.1",
            "condition": "a probe",
            "meets": "met as stated",
        },
    }

    def least_of_it(x: dict[str, Any]) -> None:
        _stages({"most": "4 d"})(x)
        rise = {"derive": {"expr": "least(t) * k", "inputs": {"t": "firing.time", "k": rate}}}
        x["parts"]["arch"]["rise"] = rise

    refused(least_of_it, "least isn't given")
    stated = {
        "least": "0 d",
        "most": "4 d",
        "least_source": {"status": "inferred", "reason": "a stage's time can't be less than none"},
    }
    d = build(_stages(stated))
    (time,) = [f for f in facts(d) if f["what"] == "firing.time"]
    assert time["least"] != "not given"
    assert Resolver(d).path("firing.time").span().magnitudes("day")[0] == 3.5


def test_r3_c1_11_least_and_most_are_a_band_s_ends() -> None:
    def ends(x: dict[str, Any]) -> None:
        x["parts"]["box"]["width"] = {"least": "34 in", "most": "38 in"}
        x["parts"]["arch"]["rise"] = {
            "derive": {"expr": "most(w) / 4 - least(w) / 4", "inputs": {"w": "box.width"}}
        }

    assert span(build(ends), "arch.rise") == (1.0, 1.0, 1.0)


def test_r3_c1_9_same_as_names_a_word_of_its_kind() -> None:
    """One brick for walls, arch and floor (c1-9): the arch's layer is the walls' material and
    library by same_as, a word never evaluated, reaching facts and the translation; a word of
    another kind, or a quantity, is refused."""
    walls = "box.walls.sides.layers[0]"
    basis = {
        "status": "assumed",
        "rule": {
            "words": "the rule as printed, 3ft. as a rule",
            "page": "p.26",
            "condition": "one brick throughout",
            "meets": "met as stated",
        },
    }

    def one_brick(material: str = f"{walls}.material") -> Change:
        def change(x: dict[str, Any]) -> None:
            layer = x["parts"]["box"]["walls"]["sides"]["layers"][0]
            layer["material"] = _printed("K-26 insulating brick", "K-26")
            x["parts"]["arch"]["lining"] = {
                "layers": [
                    {
                        "material": {"same_as": material, **basis},
                        "library": {"same_as": f"{walls}.library", **basis},
                        "thickness": "4.5 in",
                    }
                ]
            }

        return change

    d = build(one_brick())
    said = {f["what"]: f for f in facts(d)}
    assert said["arch.lining.layers[0].material"]["value"] == "K-26 insulating brick"
    assert said["arch.lining.layers[0].material"]["rests_on"] == "assumed"  # over printed
    assert said["arch.lining.layers[0].library"]["value"] == "ifb-k26"
    t = translate(d)
    assert t.document is not None
    assert t.document["lining"]["roof"] == [{"material": "ifb-k26", "thickness": "4.5 inch"}]
    refused(one_brick("box"), "the same as box, which isn't a value")
    refused(one_brick(f"{walls}.thickness"), "which isn't a value its field takes")  # a length
    refused(
        lambda x: x["parts"]["box"].update(holds={"same_as": "fb.axis", **basis}),
        "'along', which isn't a value its field takes",  # a choice of another list
    )


def test_r3_c1_25_bands_are_compared_as_intervals_never_by_their_middles() -> None:
    """Groundhog's ware platform (c1-25): a stretch's end printed as a band (14–28 ft) agrees with
    the chamber's back (12–24 ft) where the two overlap, though their middles differ."""

    def platform(least: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["parts"]["box"]["length"] = {"least": "144 in", "most": "288 in"}
            end = {"by": {"least": least, "most": "336 in"}}
            x["parts"]["box"]["floor"]["stretches"]["all"]["x_to"] = end

        return change

    build(platform("168 in"))  # middles 216 and 252 in, the bands overlapping: they agree
    refused(platform("300 in"), "last stretch doesn't end at its back")


def _stoke_holes(first: str, n: Any, members: list[dict[str, Any]] | None = None) -> Change:
    """A row of stoke holes across the firebox's front (its face runs from y −9 to 9 in)."""

    def change(x: dict[str, Any]) -> None:
        stoke = x["parts"]["stoke"]
        stoke["count"] = n
        stoke["pattern"] = {"type": "row", "axis": "y", "first": first, "pitch": "6 in"}
        if members is not None:
            stoke["members"] = members

    return change


def test_r3_a9_a_pattern_s_members_lie_on_their_face() -> None:
    build(_stoke_holes("-6 in", 3))  # at −6, 0 and 6 in
    refused(_stoke_holes("-6 in", 4), r"stoke's last member, 12–12 in along y, isn't on fb's front")
    refused(
        _stoke_holes("-6 in", 3, [{"n": 2, "y": "20 in"}]), "stoke's member 2, 20–20 in along y"
    )
    refused(
        _stoke_holes("-6 in", 3, [{"n": 1, "x": "0 in"}]),
        "stoke's member 1 is in fb's front, but its x isn't there",
    )


def test_r3_a9_r1_29_no_member_beyond_a_count_band_s_most() -> None:
    refused(
        _stoke_holes("-6 in", {"least": 2, "most": 3}, [{"n": 4, "width": "6 in"}]),
        "stoke.members: member 4 of 3 at most",
    )

    def chimney(x: dict[str, Any]) -> None:
        x["parts"]["stack"] = {
            "kind": "chimney",
            "stands": "beside",
            "sections": {
                "foot": {
                    "count": 2,
                    "pattern": {"type": "row", "axis": "y", "first": "0 in", "pitch": "9 in"},
                    "members": [{"n": 3, "width": "6 in"}],
                }
            },
        }

    refused(chimney, "stack.sections.foot.members: member 3 of 2")


def test_r3_a9_states_over_overlapping_temperature_bands_contradict() -> None:
    def states(first: dict[str, Any], second: dict[str, Any]) -> Change:
        return lambda x: x["parts"]["stoke"].update(
            states=[{"when": first, "open": "100 percent"}, {"when": second, "open": "0 percent"}]
        )

    low, high = ["600 degC", "900 degC"], ["800 degC", "1000 degC"]
    refused(states({"temperature": low}, {"temperature": high}), "temperatures overlap")
    rising, falling = {"direction": "rising"}, {"direction": "falling"}
    build(states({"temperature": low, **rising}, {"temperature": high, **falling}))
    build(states({"temperature": low}, {"temperature": ["900 degC", "1000 degC"]}))


def test_r3_a9_half_open_linings_that_overlap_are_refused() -> None:
    def linings(foot: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["parts"]["box"]["walls"] = {
                "low": {
                    "faces": ["left"],
                    "z_to": {"from": "floor", "by": "20 in"},
                    "thickness": "9 in",
                },
                "high": {
                    "faces": ["left"],
                    "z_from": {"from": "floor", "by": foot},
                    "thickness": "4.5 in",
                },
                "rest": {"faces": ["right", "front", "back"], "thickness": "4.5 in"},
            }

        return change

    refused(linings("10 in"), "box's left: the linings low and high overlap in height")
    build(linings("20 in"))


def test_r3_a9_a_firebox_s_shared_face_is_its_host_s() -> None:
    def inside(x_from: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            fb = x["parts"]["fb"]
            fb.update(lies="inside", within="box", shares=["back"], x_from=x_from, z_floor="floor")
            x["parts"]["stoke"]["z"] = {"from": "floor", "by": "6 in"}  # on its front (R5-5)

        return change

    build(inside("24 in"))  # its back at the chamber's, 48 in
    refused(inside("20 in"), "fb shares its back with box, but stands -4 in off box's back")


def test_r3_a9_a_reading_not_taken_is_measured_along_its_position_s_axis() -> None:
    def from_(datum: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["datums"]["mark"] = {"axis": "x", "is": "a mark on the front", "at": "origin"}
            x["datums"]["sill"] = {
                "axis": "z",
                "is": "the sill",
                "at": {"from": "floor", "by": "-2 in"},
            }
            readings = [
                {"id": "a", "value": "-6 in", "taken": True},
                {"id": "b", "value": "-4 in", "from": datum},
            ]
            x["parts"]["stoke"]["z"] = {"from": "floor", "by": {"readings": readings}}

        return change

    build(from_("sill"))
    refused(from_("mark"), "stoke.z.by#b is measured from 'mark'")


def test_r3_a9_a_sloped_firebox_roof_s_slope_against_its_left_and_right() -> None:
    def roof(left: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["parts"]["fb"]["roof"] = {
                "form": "sloped",
                "slope": "50 percent",
                "rises_toward": "left",
                "z_left": {"from": "floor", "by": left},
                "z_right": "floor",
            }

        return change

    build(roof("9 in"))  # 9 in over its 18 in width
    refused(roof("12 in"), "fb.roof: its slope and its ends' levels disagree")


def test_r3_a9_a_slope_over_100_percent_is_said_steep_and_none_is_negative() -> None:
    refused(lambda x: x.update(climb="120 percent"), "climb is over 100 %")
    build(lambda x: x.update(climb={"value": "120 percent", "steep": True}))
    refused(
        lambda x: x["parts"]["box"].update(width={"value": "36 in", "steep": True}),
        "steep is a slope's",
    )

    def grate(slope: str) -> Change:
        grate = {"z": "floor", "z_face": "top", "slope": slope, "falls_toward": "back"}
        return lambda x: x["parts"]["fb"].update(grate=grate)

    build(grate("10 percent"))
    refused(grate("-10 percent"), "fb.grate.slope is negative")


def test_r3_a9_r2_25_one_wall_recorded_twice_is_refused() -> None:
    def back_wall(own: list[str]) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["parts"]["box"]["walls"]["sides"]["faces"] = own
            x["parts"]["end"] = {
                "kind": "wall",
                "between": ["box", "outside"],
                "runs": "across",
                "x_face": "box.back",
                "lining": {"thickness": "9 in"},
            }

        return change

    build(back_wall(["left", "right", "front"]))
    refused(back_wall(["all"]), "box.walls.sides lines its back, where the wall end stands")


def test_r3_a9_r2_29_the_field_descriptions_state_their_directions() -> None:
    def said(model: type[BaseModel], name: str) -> str:
        return str(model.model_fields[name].description)

    width = said(parts.Opening, "width")
    assert "in plan" in width
    assert "round its arc, never the chord" in width
    assert "in plan" in said(parts.Opening, "length")
    assert "firebox's axis" in said(parts.AshPit, "length")
    assert "positive towards rises_toward" in said(parts.FireboxRoof, "slope")
    assert "positive towards falls_toward" in said(parts.Grate, "slope")


def test_r3_a9_r2_21_a_mirror_refuses_evenly_members_and_swaps_held_faces() -> None:
    def evenly(x: dict[str, Any]) -> None:
        stoke = x["parts"]["stoke"]
        stoke.update(count=3, members=[{"n": 1, "width": "6 in"}])
        stoke["pattern"] = {"type": "evenly", "axis": "y", "start": "-9 in", "end": "9 in"}
        x["parts"]["stoke2"] = {"kind": "opening", "like": "stoke", "mirror": "y"}

    refused(evenly, "a mirrored evenly pattern numbers its members the other way round")

    def held(x: dict[str, Any]) -> None:
        x["parts"]["held"] = {"kind": "restraint", "holds": ["box.left"], "by": "buttresses"}
        x["parts"]["held2"] = {"kind": "restraint", "like": "held", "mirror": "y"}

    copy_ = build(held).parts["held2"]
    assert isinstance(copy_, parts.Restraint)
    assert copy_.holds == ["box.right"]


def test_r3_a2_reference_mode_asks_measured_of_x_distances_where_the_kiln_climbs() -> None:
    from kilndesigner.design2.sources import measured_problems

    assert measured_problems(build()) == []  # it doesn't climb
    d = build(lambda x: x.update(climb="30 percent"))
    said = measured_problems(d)
    assert any(p.startswith("fb.x_from.by: the kiln climbs") for p in said), said
    assert any("the kiln climbs" in p for p in reference_problems(d))
    level = {"value": "-28.5 in", "measured": "level"}
    d = build(
        lambda x: (x.update(climb="30 percent"), x["parts"]["fb"].update(x_from={"by": level}))
    )
    assert not any(p.startswith("fb.x_from") for p in measured_problems(d))


def test_r3_a9_a_firebox_floor_s_below_names_parts() -> None:
    def below(what: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            fb = x["parts"]["fb"]
            fb.pop("z_floor")
            down = {"from": "floor", "by": "-12 in"}  # where it stood, its stoke hole on its front
            fb["floor"] = {"stretches": {"all": {"z": down, "z_end": down}}, "below": what}

        return change

    build(below("ground"))
    refused(below("nowhere"), "fb.floor.below names 'nowhere', which isn't a part")


def _b0_9_rest(x: dict[str, Any]) -> None:
    """B0.9's remaining relations, each left not given as the book may leave it: what a firebox
    fires, what a roof is over, the spaces a wall stands between, the face a roof springs from, a
    target's zone, the burners' fuel and supply."""
    p = x["parts"]
    p["fb"]["fires"] = _unsaid(says="drawn apart from the chambers")
    p["arch"]["over"] = _unsaid(says="what the arch covers isn't printed")
    p["arch"]["springings"]["left"]["face"] = _unsaid(
        candidates=["left", "floor"], says="which face the springing sits on isn't printed"
    )
    p["box"]["walls"]["sides"]["faces"] = ["left", "right", "front"]
    p["end"] = {
        "kind": "wall",
        "between": _unsaid(says="the spaces the end wall stands between aren't printed"),
        "runs": "across",
        "x_face": "box.back",
        "lining": {"thickness": "9 in"},
    }
    x["firing"]["targets"]["top"]["zone"] = _unsaid(
        candidates=["box", "kiln"], says="which zone the target heat is read in isn't stated"
    )
    p["propane"] = {"kind": "fuel", "fuel": "propane", "burns_in": ["box"]}
    p["tank"] = {"kind": "gas-supply", "form": "tank", "fuel": "propane"}
    p["gas"] = {
        "kind": "burners",
        "fires": "box",
        "fuel": _unsaid(says="the burner fuel isn't printed"),
        "supply": _unsaid(says="the gas supply isn't stated"),
    }


def test_r3_b0_9_the_remaining_relations_take_not_given() -> None:
    d = build(_b0_9_rest)
    fb, arch, end, gas = (d.parts[n] for n in ("fb", "arch", "end", "gas"))
    assert isinstance(fb, parts.Firebox)
    assert isinstance(fb.fires, values.Gap)
    assert isinstance(arch, parts.Roof)
    assert isinstance(arch.over, values.Gap)
    assert arch.springings is not None
    assert isinstance(arch.springings["left"].face, values.Gap)
    assert isinstance(end, parts.Wall)
    assert isinstance(end.between, values.Gap)
    assert isinstance(gas, parts.Burners)
    assert isinstance(gas.fuel, values.Gap)
    assert isinstance(gas.supply, values.Gap)
    assert d.firing is not None
    assert d.firing.targets is not None
    assert isinstance(d.firing.targets["top"].zone, values.Gap)
    assert design_data(parse(write(d))) == design_data(d)
    problems = reference_problems(reference_min(_b0_9_rest))
    gaps = ("fb.fires", "arch.over", "end.between", "left.face", "top.zone", "gas.fuel")
    assert not [p for p in problems if any(g in p for g in (*gaps, "gas.supply"))]
    assert not [p for p in problems if "address fuel" in p or "address supply" in p]
    t = translate(d)  # it says or refuses; it never fills one
    assert t.kiln is None
    assert t.refused is not None
    assert "which chamber fb fires isn't given" in t.refused


def test_r3_b0_9_a_relation_s_candidates_are_parts_and_faces_of_their_kind() -> None:
    refused(
        lambda x: x["parts"]["fb"].update(fires=_unsaid(candidates=["box", "nowhere"])),
        "fb.fires names 'nowhere', which isn't a part",
    )
    refused(
        lambda x: x["parts"]["arch"]["springings"]["left"].update(
            face=_unsaid(candidates=["left", "crown"])
        ),
        "springs from 'crown'",
    )
    refused(
        lambda x: x["firing"]["targets"]["top"].update(zone=_unsaid(candidates=["box", "fb2"])),
        "firing.targets.top.zone names 'fb2', which isn't a part",
    )


def test_r3_b0_9_the_translator_says_the_relations_it_can_t_use() -> None:
    def placed(x: dict[str, Any]) -> None:
        _b0_9_rest(x)
        p = x["parts"]
        p["fb"]["fires"] = ["box"]
        p["arch"]["over"] = ["box"]
        p["arch"]["springings"]["left"]["face"] = "left"
        p["gas"]["fuel"] = "propane"

    t = translate(build(placed))
    said = {a.what: a for a in t.approximations}
    assert "which supply feeds the burners isn't given" in said["gas.supply"].why
    assert "the zone it is for isn't given" in said["firing.targets.top"].why


def _borne(**front: Any) -> Change:
    """La Borne's targets along the tunnel (c1-16): about 1300 °C by the firebox, 1200 °C in the
    middle third, about 1100 °C at the rear (p.111), each at its place along the kiln."""

    def change(x: dict[str, Any]) -> None:
        x["firing"]["targets"] = {
            "front": {"zone": "box", "x": "6 in", "temperature": "1300 degC", **front},
            "middle": {"zone": "box", "x": "16 in", "x_to": "32 in", "temperature": "1200 degC"},
            "rear": {"zone": "box", "x": "42 in", "temperature": "1100 degC"},
        }

    return change


def test_r3_c1_16_a_target_s_place_is_a_position_a_region_or_the_whole_kiln() -> None:
    d = build(_borne())
    t = translate(d)
    assert t.document is not None
    assert t.document["firing"]["top_temperature"] == "2372 degF"
    said = {a.what: a for a in t.approximations}
    assert "the hottest of its end targets at their places" in said["firing.targets.front"].why
    region = {"firing.targets.middle.x", "firing.targets.middle.x_to"}
    assert {f["what"] for f in facts(d)} >= region
    refused(_borne(x_to="2 in"), "firing.targets.front: its region runs back")
    refused(_borne(x="60 in"), r"firing.targets.front.x, 60–60 in along x, isn't in box")
    refused(_borne(x=None, x_to="2 in"), "give its x too")

    def suzuki(x: dict[str, Any]) -> None:  # the whole kiln to cone 8–9 (p.93)
        x["firing"]["targets"] = {"kiln": {"zone": "kiln", "cone": {"least": "8", "most": "9"}}}

    t = translate(build(suzuki))
    assert t.document is not None
    assert t.document["firing"]["cone"] == "9"


def _evenness(spread: Any, zone: str = "box") -> Change:
    """Updraft test 1's result (c3-11): a ½ to 1 cone difference from top to bottom (p.74)."""

    def change(x: dict[str, Any]) -> None:
        x["firing"]["observations"] = {
            "evenness": {
                "about": ["box"],
                "says": "a ½ to 1 cone difference between top and bottom",
                "spread": spread,
                "cones": [
                    {"cone": "10", "place": "top", "zone": zone, "state": "down"},
                    {"cone": _unsaid(says="½ to 1 cone under the top"), "place": "bottom"},
                ],
            }
        }

    return change


def test_r3_c3_11_a_firing_s_results_are_observations_by_place() -> None:
    d = build(_evenness({"least": 0.5, "most": 1}))
    (spread,) = [f for f in facts(d) if f["what"] == "firing.observations.evenness.spread"]
    assert (spread["least"], spread["most"]) == (0.5, 1.0)
    cones = [f for f in facts(d) if f["what"].startswith("firing.observations.evenness.cones")]
    assert {f.get("status") for f in cones} >= {"not given"}
    refused(_evenness({"least": -1, "most": 1}), "between places: not negative")
    refused(_evenness(1, zone="nowhere"), r"cones\[0\]\.zone names 'nowhere', which isn't a part")


def test_r3_c2_37_a_reference_kiln_s_site_is_its_reference_s() -> None:
    def aspen(x: dict[str, Any]) -> None:  # Anderson's fast-fire kiln stood at 8600 ft (p.82)
        printed = {"status": "printed", "page": "p.82"}
        x["reference"] = {
            "book": "Olsen, The Kiln Book, 4th ed.",
            "pages": "p.82",
            "kiln": "fast-fire-anderson",
            "elevation": {"value": "8600 ft", "printed": "8600 ft", **printed},
            "place": {"value": "Aspen, Colorado", "printed": "Aspen", **printed},
        }

    d = reference_min(aspen)
    said = {f["what"]: f for f in facts(d)}
    assert said["reference.place"]["value"] == "Aspen, Colorado"
    t = translate(d)
    assert t.document is not None
    assert t.document["site"] == {"elevation": "8600 ft"}
    assert any(a.what == "reference.elevation" for a in t.approximations)


def test_r3_c2_39_a_variant_applies_under_a_sourced_condition() -> None:
    """The fast-fire's high-altitude sizes, over 4000 ft (p.140): a variant with its condition."""

    def high(source: bool) -> Change:
        def change(x: dict[str, Any]) -> None:
            applies: dict[str, Any] = {"says": "over 4000 ft", "elevation": {"least": "4000 ft"}}
            if source:
                applies["source"] = {"status": "printed", "page": "p.140", "printed": "4000 ft"}
            x["variants"] = {
                "high": {"says": "the high-altitude sizes", "set": {"box.width": "40 in"}}
            }
            x["variants"]["high"]["applies"] = applies

        return change

    d = build(high(True))
    assert span(d.with_variant("high"), "box.width") == (40.0, 40.0, 40.0)
    said = {a.what: a for a in translate(d).approximations}
    assert "it applies under a condition (over 4000 ft)" in said["variants.high"].why
    asked = "variants.high.applies: give where the book gives the condition (source)"
    assert asked not in reference_problems(reference_min(high(True)))
    assert asked in reference_problems(reference_min(high(False)))


def _gas_path(exit_: dict[str, Any], front_is: str = "firing-end") -> Change:
    def change(x: dict[str, Any]) -> None:
        x["frame"]["front_is"] = front_is
        x["parts"]["exit"] = {"kind": "opening", "role": "exit-flue", "width": "9 in", **exit_}

    return change


def test_r3_c2_46_the_front_rule_by_the_gas_path() -> None:
    """The front is where the fire enters the ware chamber, the back where the gas leaves it: an
    exit in the chamber's front half, or a fire entering behind its way out, is refused where the
    frame says its front is the firing end (the Phoenix's front read at the chimney, pn05)."""
    wall = {"height": "9 in", "z_point": "foot", "z": "floor"}
    build(_gas_path({"in": {"part": "box", "face": "back"}, **wall}))
    refused(
        _gas_path({"in": {"part": "box", "face": "front"}, **wall}),
        "exit leaves box in its front half",
    )
    build(_gas_path({"in": {"part": "box", "face": "front"}, **wall}, "loading-end"))

    def inlet_behind(x: dict[str, Any]) -> None:
        _gas_path({"in": {"part": "box", "face": "floor"}, "length": "9 in", "x": "30 in"})(x)
        x["parts"]["inlet"] = {
            "kind": "opening",
            "role": "inlet-flue",
            "in": {"part": "box", "face": "floor"},
            "width": "9 in",
            "length": "9 in",
            "x": "40 in",
        }

    refused(inlet_behind, "the fire enters box at inlet behind where it leaves at exit")


P209 = {"status": "printed", "page": "p.209"}


def _diesel(**more: Any) -> Change:
    """The #2 diesel as p.209 prints it (c3-16): each property the book's, sourced."""

    def change(x: dict[str, Any]) -> None:
        x["parts"]["oil"] = {
            "kind": "fuel",
            "fuel": "oil",
            "burns_in": ["fb"],
            "grade": {"value": "#2 diesel", "printed": "#2 diesel fuel", **P209},
            "specific_gravity": {"value": 0.85, "printed": "0.85 specific gravity", **P209},
            "heating_value": {"value": "18610 BTU/lb", "printed": "18,610 BTU per lb", **P209},
            "heating_value_volume": {
                "least": "132000 BTU/gallon",
                "most": "140000 BTU/gallon",
                "printed": "132,000 and 140,000BTU per gallon",
                **P209,
            },
            "composition": {
                "sulphur": {"value": "0.3 percent", "printed": "0.3% sulphur content", **P209}
            },
            "library": "fuel-oil-no-2",
            **more,
        }

    return change


def test_r3_c3_16_a_fuel_spec_holds_what_the_book_says_each_sourced() -> None:
    from kilndesigner.design2.sources import addressed_problems

    d = build(_diesel())
    said = {f["what"]: f for f in facts(d)}
    assert said["oil.specific_gravity"]["printed"] == "0.85 specific gravity"
    assert said["oil.composition.sulphur"]["rests_on"] == "printed"
    assert said["oil.library"]["value"] == "fuel-oil-no-2"  # what nobody states: the library's
    assert "oil: address heating_value_basis" in " ".join(addressed_problems(d))
    net = {
        "value": "net",
        "status": "assumed",
        "rule": {
            "words": "the rule as printed, 3ft. as a rule",
            "page": "p.209",
            "condition": "said",
            "meets": "met as stated",
        },
    }
    assert "heating_value_basis" not in " ".join(
        addressed_problems(build(_diesel(heating_value_basis=net)))
    )
    whole = {"carbon": "86 percent", "hydrogen": "14 percent", "sulphur": "0.3 percent"}
    refused(_diesel(composition=whole), "its composition comes to 100.3 % at the least")


def _wood(**more: Any) -> Change:
    """The user's own wood (c4-4): 19 MJ/kg net of the oven-dry wood, 12 % moisture wet, a 25 %
    firebox, 3,450 lb a cord, each the user's."""

    def change(x: dict[str, Any]) -> None:
        x["site"] = {
            "wood": {
                "heating_value": "19 MJ/kg",
                "heating_value_basis": "net",
                "heating_value_state": "dry",
                "moisture": "12 percent",
                "moisture_basis": "wet",
                "firebox_efficiency": "25 percent",
                "cord_weight": "3450 lb/cord",
                **more,
            }
        }

    return change


def test_r3_c4_4_the_user_s_wood_is_a_fuel_spec_and_v1_s_site_wood() -> None:
    t = translate(build(_wood()))
    assert t.document is not None
    assert t.document["site"]["wood"] == {
        "heating_value": "19 MJ/kg",
        "moisture": "12 percent",
        "firebox_efficiency": "25 percent",
        "cord_weight": "3450 lb/cord",
    }
    gross = translate(build(_wood(heating_value_basis="gross")))
    assert gross.document is not None
    assert "wood" not in gross.document.get("site", {})
    said = {a.what: a for a in gross.approximations}
    assert "its heating value is gross; v1's is net" in said["site.wood"].why
    unsaid = translate(build(_wood(heating_value_basis=None, heating_value_state=None)))
    said = {a.what: a for a in unsaid.approximations}
    assert "v1 takes its heating value as net, of the oven-dry wood" in said["site.wood"].why


def _burners(**more: Any) -> Change:
    """Bowen's MR 750s (c3-20): 75,000 BTU/hr at 8 in. w.c., beside an 11 in. w.c. supply."""

    def change(x: dict[str, Any]) -> None:
        p = x["parts"]
        p["propane"] = {"kind": "fuel", "fuel": "propane", "burns_in": ["box"]}
        p["line"] = {"kind": "gas-supply", "form": "line", "fuel": "propane"}
        p["line"]["pressure"] = "11 inch_H2O"
        p["gas"] = {
            "kind": "burners",
            "fires": "box",
            "type": "venturi",
            "count": 2,
            "rating": "75000 BTU/hour",
            "rated_at": "8 inch_H2O",
            "fuel": "propane",
            "supply": "line",
            "pressure": "11 inch_H2O",
            **more,
        }

    return change


def test_r3_c3_20_a_burner_s_rating_carries_the_pressure_it_is_rated_at() -> None:
    t = translate(build(_burners()))
    said = {a.what: a for a in t.approximations}
    assert "rated at 8 in. w.c. and the supply's is 11 in. w.c." in said["gas.rating"].why
    refused(_burners(rating=None), "rated_at is the pressure the rating is at")
    readings = {
        "readings": [
            {"id": "p222", "value": "75000 BTU/hour", "taken": True},
            {"id": "p221", "least": "17490 BTU/hour", "most": "78440 BTU/hour"},
        ]
    }
    at = {
        "readings": [
            {"id": "p222", "value": "8 inch_H2O", "taken": True},
            {"id": "x", "value": "9.5 inch_H2O"},
        ]
    }
    refused(_burners(rating=readings, rated_at=at), "rated_at's readings are the rating's")
    at["readings"][1]["id"] = "p221"
    build(_burners(rating=readings, rated_at=at))


def test_r3_c2_5_a_reason_that_cites_an_engine_s_result_is_refused() -> None:
    """The dataset's setting masses (c2-5), 'the ware 60–260 kg/m³ × the chamber zone's volume as
    v2 traces it': an engine result, never a design's input."""
    from kilndesigner.design2.sources import text_problems

    def mass(reason: str) -> Change:
        value: dict[str, Any] = {"least": "149 kg", "most": "843 kg", "status": "assumed"}
        value |= {
            "reason": reason,
            "rule": {
                "words": "the rule as printed, 3ft. as a rule",
                "page": "p.1",
                "condition": "a probe",
                "meets": "met as stated",
            },
        }
        return lambda x: x["firing"].update(settings={"box": {"chamber": "box", "mass": value}})

    for reason in ("the chamber zone's 0.255 m³ as v2 traces it", "the engine's default wall"):
        said = text_problems(build(mass(reason)))
        assert any("cites an engine's result" in p for p in said), said
    assert not text_problems(build(mass("the setting weighed, as printed")))


# ---- revision 3, A4: copies, following and borrowing ---------------------------------------------


ALIKE = {
    "status": "assumed",
    "rule": {
        "page": "p.2",
        "words": "the fireboxes alike",
        "condition": "both are its fireboxes",
        "meets": "met as stated",
    },
}


def _copied_firebox(source: dict[str, Any] | None) -> Change:
    def change(x: dict[str, Any]) -> None:
        fb = x["parts"]["fb"]
        fb["y_centre"] = "9 in"
        fb["width"] = {
            "value": "18 in",
            "status": "printed",
            "page": "p.1",
            "printed": "18 in",
            "faces": "inside",
        }
        x["parts"]["fb2"] = {"kind": "firebox", "like": "fb", "mirror": "y"}
        if source is not None:
            x["parts"]["fb2"]["source"] = source
        x["parts"]["arch"]["rise"] = {"derive": {"expr": "w", "inputs": {"w": "fb2.width"}}}

    return change


def test_r3_a4_r2_5_a_copy_s_inherited_values_rest_on_its_own_source() -> None:
    d = build(_copied_firebox(ALIKE))
    assert "width" in d.parts["fb2"].inherited
    assert "source" not in d.parts["fb2"].inherited
    found = {f["what"]: f for f in facts(d)}
    assert found["fb.width"]["rests_on"] == "printed"
    assert "taken_as" not in found["fb.width"]
    taken = found["fb2.width"]
    assert (taken["status"], taken["page"]) == ("printed", "p.1")  # as read for its base
    assert (taken["taken_as"], taken["taken_status"]) == ("fb", "assumed")
    assert taken["rests_on"] == "assumed"
    assert found["fb2.y_centre"]["taken_as"] == "fb"  # a position it takes, reflected
    assert found["arch.rise"]["rests_on"] == "assumed"  # worked from a value a copy takes
    same = build(_copied_firebox({"status": "printed", "page": "p.2", "printed": "the same"}))
    assert {f["what"]: f for f in facts(same)}["fb2.width"]["rests_on"] == "printed"


def test_r3_a4_a_copy_s_own_fields_rest_on_their_own_sources() -> None:
    def own(x: dict[str, Any]) -> None:
        _copied_firebox(ALIKE)(x)
        x["parts"]["fb2"]["width"] = {
            "value": "20 in",
            "status": "printed",
            "page": "p.3",
            "printed": "20 in",
            "faces": "inside",
        }

    found = {f["what"]: f for f in facts(build(own))}
    assert "taken_as" not in found["fb2.width"]
    assert found["fb2.width"]["rests_on"] == "printed"


def test_r3_a4_inherited_is_worked_out_never_written() -> None:
    refused(lambda x: x["parts"]["fb"].update(inherited=["width"]), "inherited is worked out")
    d = build(_copied_firebox(ALIKE))
    assert "inherited" not in write(d)


def _copy_basis(source: dict[str, Any] | None, *, sources: bool = True) -> list[str]:
    d = reference_min(_copied_firebox(source))
    return [p for p in reference_problems(d, sources=sources) if p.startswith("fb2 is like fb")]


def test_r3_a4_reference_mode_asks_each_copy_to_state_its_basis() -> None:
    assert "it gives no source" in _copy_basis(None)[0]
    scaled = {
        "status": "scaled",
        "page": "p.1",
        "figure": "Fig 1",
        "against": "fb.width",
        "spread": "a pixel either way",
    }
    assert "its source is scaled" in _copy_basis(scaled)[0]
    assert _copy_basis(ALIKE) == []
    assert _copy_basis({"status": "printed", "page": "p.2", "printed": "the same"}) == []
    assert _copy_basis(None, sources=False) == []  # counted with A1 on the prototypes (A12)


def _designs(folder: Path, texts: dict[str, str]) -> Path:
    for name, text in texts.items():
        (folder / f"{name}.yaml").write_text(text, encoding="utf-8")
    return folder


def _base_text(width: str = "36 in", *, reference: bool = False) -> str:
    def change(x: dict[str, Any]) -> None:
        x["parts"]["box"]["width"] = {
            "value": width,
            "status": "printed",
            "page": "p.1",
            "printed": width,
            "faces": "inside",
        }
        if reference:
            x["mode"] = "reference"
            x["reference"] = {"book": "The Kiln Book", "pages": "p.1", "kiln": "min"}

    return write(build(change))


LONGER = """
schema: 2
name: longer
mode: user
follows: {design: min, drop: [stoke]}
parts:
  box: {length: 60 in}
"""


def test_r3_a4_a_design_follows_another_its_own_values_over_the_other_s(tmp_path: Path) -> None:
    folder = _designs(tmp_path, {"min": _base_text(), "longer": LONGER})
    d = load(folder / "longer.yaml")
    assert d.name == "longer"
    assert d.follows is not None
    assert (d.follows.design, d.follows.drop) == ("min", ["stoke"])
    assert span(d, "box.length") == (60.0, 60.0, 60.0)  # its own
    assert span(d, "box.width") == (36.0, 36.0, 36.0)  # the other's, keeping its source
    width = {f["what"]: f for f in facts(d)}["box.width"]
    assert (width["status"], width["page"], width["printed"]) == ("printed", "p.1", "36 in")
    assert "stoke" not in d.parts
    assert "fb" in d.parts
    # a correction to the design it follows reaches it: nothing was copied
    _designs(tmp_path, {"min": _base_text("40 in")})
    assert span(load(folder / "longer.yaml"), "box.width") == (40.0, 40.0, 40.0)
    # written whole, its link kept, it reads back the same, alone or beside the other
    again = parse(write(d))
    assert design_data(again) == design_data(d)
    assert design_data(parse(write(d), folder)) == design_data(d)


@pytest.mark.parametrize(
    ("texts", "message"),
    [
        ({"longer": LONGER}, "follows min, which isn't a design beside it"),
        (
            {"min": _base_text(), "longer": LONGER.replace("[stoke]", "[chute]")},
            "drops chute, which isn't one of its parts",
        ),
        (
            {
                "min": _base_text().replace("mode: user", "mode: user\nfollows: longer"),
                "longer": LONGER,
            },
            "follows it round",
        ),
    ],
)
def test_r3_a4_a_link_that_doesn_t_resolve_is_refused(
    tmp_path: Path, texts: dict[str, str], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        load(_designs(tmp_path, texts) / "longer.yaml")


def test_r3_a4_a_user_s_design_never_takes_the_other_s_reference(tmp_path: Path) -> None:
    folder = _designs(tmp_path, {"min": _base_text(reference=True), "longer": LONGER})
    d = load(folder / "longer.yaml")
    assert d.mode == "user"
    assert d.reference is None
    refused(
        lambda x: x.update(reference={"book": "The Kiln Book", "pages": "p.1", "kiln": "min"}),
        "a user's design made from one follows it",
    )


def _borrower(path: str | None, value: str = "36 in", kiln: str = "lender") -> str:
    def change(x: dict[str, Any]) -> None:
        x["name"] = "borrower"
        lent = {"kiln": kiln, "value": "its box 36 in wide", "why": "the book: 'the same kiln'"}
        if path is not None:
            lent["path"] = path
        x["parts"]["box"]["width"] = {"value": value, "status": "assumed", "borrowed": lent}

    return write(build(change))


def _lender(width: Any) -> str:
    def change(x: dict[str, Any]) -> None:
        x["name"] = "lender"
        x["parts"]["box"]["width"] = width

    return write(build(change))


def _width_problems(d: Design) -> list[str]:
    from kilndesigner.design2.sources import status_problems

    return [p for p in status_problems(d) if p.startswith("box.width")]


def test_r3_a4_a_borrowed_value_resolves_in_the_design_it_names(tmp_path: Path) -> None:
    folder = _designs(tmp_path, {"lender": _lender("36 in"), "borrower": _borrower("box.width")})
    d = load(folder / "borrower.yaml")
    assert _width_problems(d) == []  # a basis: its link resolves
    alone = parse((folder / "borrower.yaml").read_text(encoding="utf-8"))
    assert "read alone" in _width_problems(alone)[0]
    band = {"least": "34 in", "most": "38 in", "nominal": "36 in"}
    folder = _designs(tmp_path, {"lender": _lender(band)})
    assert _width_problems(load(folder / "borrower.yaml")) == []  # taken as the band's point


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        ("box.width", "40 in", "the value differs"),
        ("box.breadth", "36 in", "no value there is named so"),
        (None, "36 in", "give the path of what it takes there"),
    ],
)
def test_r3_a4_a_borrowed_value_that_isn_t_the_source_s_is_refused(
    tmp_path: Path, path: str | None, value: str, message: str
) -> None:
    texts = {"lender": _lender("36 in"), "borrower": _borrower(path, value)}
    with pytest.raises(ValueError, match=message):
        load(_designs(tmp_path, texts) / "borrower.yaml")


def test_r3_a4_a_borrowed_value_from_a_design_not_beside_it_is_no_basis(tmp_path: Path) -> None:
    folder = _designs(tmp_path, {"borrower": _borrower("box.width", kiln="nowhere")})
    said = _width_problems(load(folder / "borrower.yaml"))
    assert "assumed with no basis" in said[0]
    assert "nowhere doesn't resolve: no such design beside it" in said[0]


def _unsaid(kind: str = "not-printed", **known: Any) -> dict[str, Any]:
    return {"not_given": {"kind": kind, **known}}


def _b0_9(x: dict[str, Any]) -> None:
    """Every relation and choice B0.9 names, left not given as the book leaves it (c1-7, c3-18,
    c4-11, c2-4)."""
    p = x["parts"]
    p["fb"]["stoking"] = {"faces": _unsaid(says="the mouth isn't drawn")}
    side = _unsaid(
        candidates=["left", "right"], says="which side wall holds the door isn't printed"
    )
    p["door"] = {"kind": "opening", "role": "door", "in": {"part": "box", "face": side}}
    p["salt"] = {
        "kind": "opening",
        "role": "salt-port",
        "in": _unsaid("not-drawn", says="the salt port location isn't shown in the drawing"),
    }
    p["gas"] = {
        "kind": "burners",
        "fires": _unsaid(candidates=["box", "fb"], says="where the burners fire isn't printed"),
    }
    p["oil"] = {
        "kind": "fuel",
        "fuel": "oil",
        "burns_in": _unsaid(says="where the oil burns isn't stated"),
    }
    p["drips"] = {
        "kind": "oil-drip",
        "in": _unsaid(says="where the drips enter isn't stated"),
        "fuel": "oil",
        "count": 6,
    }
    p["damper"] = {
        "kind": "damper",
        "form": _unsaid(says="the damper form isn't stated"),
        "at": _unsaid(says="where the damper sits isn't stated"),
    }
    x["firing"]["additions"] = {
        "salting": {
            "what": "salt",
            "through": _unsaid(says="which port is salted through isn't printed"),
        }
    }


def test_r3_b0_9_a_relation_or_a_choice_the_book_doesn_t_give_is_not_given() -> None:
    d = build(_b0_9)
    door, salt = d.parts["door"], d.parts["salt"]
    assert isinstance(door, parts.Opening)
    assert isinstance(salt, parts.Opening)
    assert (door.host, door.on) == ("box", None)
    assert isinstance(door.in_, parts.Surface)
    assert door.in_.candidates == ["left", "right"]
    assert (salt.host, salt.on) == (None, None)
    fb = d.parts["fb"]
    assert isinstance(fb, parts.Firebox)
    assert fb.stoking.names == []
    gas, drips = d.parts["gas"], d.parts["drips"]
    assert isinstance(gas, parts.Burners)
    assert isinstance(gas.fires, values.Gap)
    assert isinstance(drips, parts.OilDrip)
    assert isinstance(drips.in_, values.Gap)
    assert design_data(parse(write(d))) == design_data(d)
    translate(d)  # the translator says or refuses; it never fills them


def test_r3_b0_9_reference_mode_takes_not_given_for_each() -> None:
    problems = reference_problems(reference_min(_b0_9))
    named = ("salt.in", "gas.fires", "drips.in", "oil.burns_in", "damper.at", "fb.stoking")
    assert not [p for p in problems if p.startswith(named) and "address" in p]
    assert not any(p.startswith("salt.in") for p in problems)  # a gap needs no surface's source


def test_r3_b0_9_a_not_given_face_s_candidates_are_the_part_s_faces() -> None:
    def chute(x: dict[str, Any]) -> None:
        _b0_9(x)
        x["parts"]["door"]["in"]["face"] = _unsaid(candidates=["left", "chute"])

    refused(chute, "'chute'")


def test_r3_b0_9_the_translator_says_what_it_can_t_place() -> None:
    def placed(x: dict[str, Any]) -> None:
        _b0_9(x)
        x["parts"]["fb"]["stoking"] = {"faces": ["front"]}
        for name in ("gas", "oil", "drips", "damper"):
            x["parts"].pop(name)
        x["firing"].pop("additions")

    t = translate(build(placed))
    said = {a.what: a for a in t.approximations}
    assert "its surface isn't given" in said["salt"].why
    assert said["door"].why == "which face it is in isn't given"


def _faces(faces: Any) -> Change:
    return lambda x: x["parts"]["fb"].update(stoking={"faces": faces})


def _two(a: Any, b: Any) -> dict[str, Any]:
    return {"readings": [{"id": "a", "value": a, "taken": True}, {"id": "b", "value": b}]}


def test_r3_b0_1_c4_13_stoking_faces_take_readings_or_candidates() -> None:
    d = build(_faces(_two(["left"], ["right"])))
    fb = d.parts["fb"]
    assert isinstance(fb, parts.Firebox)
    assert fb.stoking.names == ["left"]
    read = [f for f in facts(d) if f["what"].startswith("fb.stoking.faces")]
    assert {f["reading_id"] for f in read} == {"a", "b"}
    build(_faces(_unsaid(candidates=["left", "right"])))  # a side, not said
    refused(_faces(_unsaid(candidates=["left", "side"])), "candidate 'side' isn't a value")
    refused(_faces(_two(["left"], ["flank-left"])), "fb's 'flank-left', which a firebox hasn't")


def test_r3_b0_1_c2_48_the_draft_s_readings_stand_side_by_side() -> None:
    def two(x: dict[str, Any]) -> None:
        x["firing"]["draft"] = {
            "readings": [
                {"id": "text", "kinds": ["cross"], "named": "a cross-draft chamber", "taken": True},
                {"id": "heading", "kinds": ["down"], "named": "downward draft"},
            ]
        }

    d = build(two)
    assert d.firing is not None
    assert d.firing.draft.taken_kinds == ["cross"]

    def draft(candidates: list[str]) -> Change:
        return lambda x: x["firing"].update(draft=_unsaid(candidates=candidates))

    build(draft(["cross", "down"]))
    refused(draft(["cross", "sideways"]), "candidate 'sideways' isn't a value")


def test_r3_b0_1_a_closed_list_choice_takes_readings_a_cone_too() -> None:
    def grate(x: dict[str, Any]) -> None:
        x["parts"]["fb"]["grate"] = {
            "z": {"from": "fb.floor", "by": "6 in"},
            "z_face": "top",
            "slope": "10 percent",
            "falls_toward": _two("back", "front"),
        }
        x["firing"]["targets"]["top"]["cone"] = _two("6", "06")  # c2-25

    d = build(grate)
    fb = d.parts["fb"]
    assert isinstance(fb, parts.Firebox)
    assert fb.grate is not None
    assert fb.grate.falls_toward is not None
    assert fb.grate.falls_toward.taken.value == "back"
    assert design_data(parse(write(d))) == design_data(d)


def test_r3_b0_1_a_value_s_candidates_are_values_of_its_kind() -> None:
    def width(candidates: list[str]) -> Change:
        return lambda x: x["parts"]["box"].update(width=_unsaid(candidates=candidates))

    build(width(["36 in", "40 in"]))
    refused(width(["36 in", "wide"]), "candidate 'wide' isn't a value")
    refused(
        lambda x: x["parts"].update(
            gas={"kind": "burners", "fires": _unsaid(candidates=["a", "b"])}
        ),
        "gas.fires names 'a', which isn't a part",
    )


def test_r3_b0_1_a_mirror_swaps_a_side_written_in_full() -> None:
    def copies(x: dict[str, Any]) -> None:
        fb = x["parts"]["fb"]
        fb["y_centre"] = "9 in"
        fb["stoking"] = {"faces": _two(["left"], ["front"])}
        x["parts"]["fb2"] = {"kind": "firebox", "like": "fb", "mirror": "y"}

    fb2 = build(copies).parts["fb2"]
    assert isinstance(fb2, parts.Firebox)
    readings = fb2.stoking.faces.readings
    assert readings is not None
    assert [r.value for r in readings] == [["right"], ["front"]]


def _printed_area(area: Any, total: Any = None, *, approx: bool = False) -> Change:
    def change(x: dict[str, Any]) -> None:
        stoke = x["parts"]["stoke"]
        stoke.update(shape="rectangle", count=4, area_is="clear")
        if area is not None:
            stoke["area"] = {"value": area, "approx": True, "status": "printed"} if approx else area
        if total is not None:
            stoke["total_area"] = total

    return change


def test_r3_b0_6_a_printed_area_stands_beside_its_sizes_and_agrees() -> None:
    build(_printed_area("81 in**2", "324 in**2"))  # 9 × 9 in, four of them
    refused(_printed_area("100 in**2"), r"stoke.area, 100 sq in, isn't what its sizes give, 81 sq")
    refused(_printed_area(None, "400 in**2"), r"stoke.total_area, 400 sq in, .* 324 sq in")
    build(_printed_area("100 in**2", approx=True))  # printed as about: not held to its sizes


def test_r3_b0_6_c2_53_an_area_printed_with_no_sizes_is_carried() -> None:
    def inlets(x: dict[str, Any]) -> None:
        x["parts"]["inlets"] = {
            "kind": "opening",
            "role": "inlet-flue",
            "in": {"part": "fb", "face": "back"},
            "total_area": {"value": "500 in**2", "approx": True, "status": "printed"},
            "area_is": "clear",
        }

    d = build(inlets)
    assert Resolver(d).path("inlets.total_area").span().magnitudes("inch**2")[2] == 500.0
    for field in ("area", "total_area"):  # what it measures is asked, never defaulted
        said = _a3(lambda x, field=field: x["parts"]["stoke"].update({field: "81 in**2"}))
        assert any(p.startswith("stoke: address area_is") for p in said), field
    assert not any("area_is" in p for p in _a3(lambda x: None))


def _volume(floor_area: str | None, volume: str | None, kiln: str | None = None) -> Change:
    def change(x: dict[str, Any]) -> None:
        box = x["parts"]["box"]
        if floor_area is not None:
            box["floor"].update(area=floor_area, area_is="plan")
        if volume is not None:
            box.update(volume=volume, volume_is="to-springline")
        if kiln is not None:
            x.update(volume=kiln, volume_is="to-springline")

    return change


def test_r3_b0_6_c1_10_a_floor_s_area_and_a_volume_to_the_springline_agree() -> None:
    build(_volume("12 ft**2", "30 ft**3", "30 ft**3"))  # 48 × 36 in, 30 in to the springline
    refused(_volume("14 ft**2", None), r"box.floor.area, 2016 sq in, isn't what its sizes give")
    refused(_volume(None, "40 ft**3"), r"box.volume, 6.912e\+04 cu in, isn't what its sizes give")
    refused(_volume(None, "30 ft**3", "50 ft**3"), r"volume, 8.64e\+04 cu in, isn't")


def test_r3_b0_6_c2_23_a_firebox_or_a_flue_prints_its_volume() -> None:
    def fb(x: dict[str, Any]) -> None:
        x["parts"]["fb"].update(volume="7 ft**3", volume_is="inside")
        x["parts"]["duct"] = {
            "kind": "flue",
            "form": "duct",
            "joins": ["fb", "box"],
            "width": "9 in",
            "height": "9 in",
            "length": "12 in",
            "volume": "972 in**3",
            "volume_is": "inside",
        }

    d = build(fb)
    assert Resolver(d).path("fb.volume").span().magnitudes("ft**3")[2] == pytest.approx(7.0)

    def larger(x: dict[str, Any]) -> None:
        fb(x)
        x["parts"]["duct"]["volume"] = "2000 in**3"

    refused(larger, r"duct.volume, 2000 cu in, isn't what its sizes give, 972 cu in")


def _under(below: list[str]) -> Change:
    """c2-28: two fireboxes under one floor, the floor their roof."""

    def change(x: dict[str, Any]) -> None:
        fb = x["parts"]["fb"]
        fb.update(y_centre="9 in", lies="under-floor", roof={"form": "chamber-floor"})
        x["parts"]["fb2"] = {"kind": "firebox", "like": "fb", "mirror": "y"}
        x["parts"]["box"]["floor"]["below"] = below

    return change


def test_r3_b0_5_c2_28_a_floor_names_every_firebox_under_it() -> None:
    d = build(_under(["fb", "fb2"]))
    box = d.parts["box"]
    assert isinstance(box, parts.Chamber)
    assert box.floor.below_parts() == ["fb", "fb2"]
    refused(_under(["fb"]), "fb2's roof is its chamber's floor, but no floor it fires names it")
    refused(_under(["fb", "chute"]), "box.floor.below names 'chute', which isn't a part")


def _duct(within: Any) -> Change:
    def change(x: dict[str, Any]) -> None:
        x["parts"]["duct"] = {"kind": "flue", "form": "duct", "joins": ["fb", "box"]}
        x["parts"]["duct"]["within"] = within

    return change


def test_r3_b0_5_a_flue_lies_within_one_space_or_several() -> None:
    flue = build(_duct(["box", "fb"])).parts["duct"]
    assert isinstance(flue, parts.Flue)
    assert flue.within == ["box", "fb"]
    build(_duct("box"))
    refused(_duct(["box", "nowhere"]), "duct.within names 'nowhere', which isn't a part")
    refused(_duct(["box", "stoke"]), "duct.within names 'stoke', a opening")


def test_r3_b0_5_a_setting_rests_on_several_parts() -> None:
    def setting(rests_on: list[str]) -> Change:
        return lambda x: x["firing"].update(
            settings={"main": {"chamber": "box", "rests_on": rests_on}}
        )

    d = build(setting(["fb", "arch"]))
    assert d.firing is not None
    assert d.firing.settings is not None
    assert d.firing.settings["main"].rests_on == ["fb", "arch"]
    refused(setting(["fb", "shelf"]), "firing.settings.main.rests_on names 'shelf'")


# ---- revision 3, c1-3: stations and varies give the side faces at each place ------------------

TEARDROP = {  # Conrad's teardrop (Fig 4-140, p.124): its printed widths at its stations, inside
    "front": ("0 in", "39 in"),
    "widest": ("37 in", "51.5 in"),
    "at-48": ("70 in", "48 in"),
    "neck-start": ("86 in", "16 in"),
    "neck": ("98 in", "12 in"),
    "end": ("117 in", "12 in"),
}


def _teardrop(width: str = "51.5 in", **more: Any) -> Change:
    def change(x: dict[str, Any]) -> None:
        box = x["parts"]["box"]
        box.update(length="117 in", width=width)
        box["stations"] = {k: {"x": at, "width": w} for k, (at, w) in TEARDROP.items()} | more

    return change


def _side(d: Design, face: str, at: Any) -> tuple[float, float, float | None]:
    r = Resolver(d)
    x = r.coord(frame.Offset.model_validate(at), "x", "probe")
    return _round(r.side("box", face, x).span().magnitudes("inch"))


def _hole(face: str, x: str | None, y: str | None) -> Change:
    def change(x_: dict[str, Any]) -> None:
        x_["parts"]["spy"] = {
            "kind": "opening",
            "role": "spy-hole",
            "in": {"part": "box", "face": face},
            "diameter": "2 in",
            "z_point": "centre",
            "z": "6 in",
        } | {k: v for k, v in (("x", x), ("y", y)) if v is not None}

    return change


def _both(*changes: Change) -> Change:
    def change(x: dict[str, Any]) -> None:
        for c in changes:
            c(x)

    return change


def test_r3_c1_3_conrad_s_stations_give_its_side_faces_at_each_place() -> None:
    d = build(_teardrop())
    assert _side(d, "left", "0 in") == (19.5, 19.5, 19.5)
    assert _side(d, "left", "37 in") == (25.75, 25.75, 25.75)
    assert _side(d, "right", "53.5 in") == (-24.875, -24.875, -24.875)  # straight between
    assert _side(d, "left", "100 in") == (6.0, 6.0, 6.0)  # the neck, 12 in
    lo, hi, point = _side(d, "left", {"from": "origin", "by": {"least": "30 in", "most": "40 in"}})
    assert point is None  # a place over a station: the band over both pieces
    assert lo < 25.75 < hi
    with pytest.raises(NotGivenError, match="box's left face changes along the run"):
        Resolver(d).face("box", "left")
    at = {"from": "box.left", "at_x": "100 in", "by": "-1 in"}
    datum = {"axis": "y", "is": "the neck's left face", "at": at}
    neck = build(_both(_teardrop(), lambda x: x["datums"].update(side=datum)))
    assert span(neck, "side") == (5.0, 5.0, 5.0)


def test_r3_c1_3_conrad_s_teardrop_is_no_box_to_the_checks() -> None:
    """The plan's area is the stations' (4224 sq in), not 51½ × 117 in; an opening in a wall is
    checked against the wall where it stands."""
    build(_both(_teardrop(), _volume("4224 in**2", None)))
    refused(
        _both(_teardrop(), _volume("6025.5 in**2", None)),
        r"box.floor.area, 6026 sq in, isn't what its sizes give, 4224 sq in",
    )
    build(_both(_teardrop(), _hole("left", "100 in", "6 in")))
    refused(_both(_teardrop(), _hole("left", "100 in", "25.75 in")), "spy is in box's left, but")
    build(_both(_teardrop(), _hole("front", None, "18 in")))
    refused(_both(_teardrop(), _hole("front", None, "22 in")), r"spy's y, 22–22 in, isn't on box's")


def test_r3_c1_3_a_width_no_station_holds_is_refused() -> None:
    refused(_teardrop("30 in"), r"box.width, 30 in, is no station's width \(box.stations.front")
    build(_teardrop("4 ft"))  # the 48 in station's
    gap = {"x": {"from": "origin", "by": {"not_given": {"kind": "not-printed"}}}, "width": "20 in"}
    d = build(_teardrop("30 in", narrowed=gap))  # a station not given may hold it: not checked
    with pytest.raises(NotGivenError, match="not given"):
        _side(d, "left", "50 in")


def _tapered(value: str, between: str = "linear") -> Change:
    def change(x: dict[str, Any]) -> None:
        x["parts"]["box"]["width"] = {
            "value": value,
            "varies": {
                "along": "x",
                "between": between,
                "stations": {
                    "front": _station("origin", "36 in"),
                    "back": _station({"from": "origin", "by": "48 in"}, "24 in"),
                },
            },
        }

    return change


def test_r3_c1_3_a_width_varying_along_the_run_gives_the_side_faces_too() -> None:
    assert _side(build(_tapered("36 in")), "left", "24 in") == (15.0, 15.0, 15.0)
    assert _side(build(_tapered("36 in", "stepped")), "left", "24 in") == (18.0, 18.0, 18.0)
    refused(_tapered("30 in"), r"box.width, 30 in, is no station's width")


# ---- revision 3, B0.4: plan and section outlines (c2-2, c1-13, c1-17, c4-12) ------------------


def _seg(
    start: tuple[str, str],
    end: tuple[str, str],
    radius: str | None = None,
    bows: str = "out",
    axes: str = "xy",
) -> dict[str, Any]:
    a, b = axes
    out: dict[str, Any] = {"shape": "straight" if radius is None else "arc"}
    out |= {f"{a}_from": start[0], f"{b}_from": start[1], f"{a}_to": end[0], f"{b}_to": end[1]}
    if radius is not None:
        out.update(radius=radius, bows=bows)
    return out


TEARDROP_OUTLINE = {  # a teardrop of the kind Fig 4-140 draws, inside: the test's own numbers
    "front": _seg(("0 in", "-19.5 in"), ("0 in", "19.5 in")),
    "left-bulge": _seg(("0 in", "19.5 in"), ("70 in", "24 in"), "145 in"),
    "left-reverse": _seg(("70 in", "24 in"), ("98 in", "6 in"), "32 in", "in"),
    "left-neck": _seg(("98 in", "6 in"), ("117 in", "6 in")),
    "back": _seg(("117 in", "6 in"), ("117 in", "-6 in")),
    "right-neck": _seg(("117 in", "-6 in"), ("98 in", "-6 in")),
    "right-reverse": _seg(("98 in", "-6 in"), ("70 in", "-24 in"), "32 in", "in"),
    "right-bulge": _seg(("70 in", "-24 in"), ("0 in", "-19.5 in"), "145 in"),
}

STADIUM = {  # 48 in straight sides 24 in apart, a half circle at each end
    "right": _seg(("0 in", "-12 in"), ("48 in", "-12 in")),
    "back": _seg(("48 in", "-12 in"), ("48 in", "12 in"), "12 in"),
    "left": _seg(("48 in", "12 in"), ("0 in", "12 in")),
    "front": _seg(("0 in", "12 in"), ("0 in", "-12 in"), "12 in"),
}


def _outlined(segments: dict[str, Any], **more: Any) -> Change:
    def change(x: dict[str, Any]) -> None:
        box = x["parts"]["box"]
        for f in ("length", "width", "x_from", "y_centre"):
            box.pop(f)
        box.update(plan="outline", outline=copy.deepcopy(segments), **more)

    return change


def _bulge_y(p0: tuple[float, float], p1: tuple[float, float], r: float, x: float, s: int) -> float:
    """Independent arithmetic: the arc of radius r from p0 to p1 bulging to +y (s 1) or to −y (s
    −1) of its chord, at x."""
    (x0, y0), (x1, y1) = p0, p1
    c = math.hypot(x1 - x0, y1 - y0)
    h = math.sqrt(r * r - c * c / 4)
    nx, ny = -(y1 - y0) / c, (x1 - x0) / c  # left of the chord, walking along +x: +y
    cx, cy = (x0 + x1) / 2 - s * h * nx, (y0 + y1) / 2 - s * h * ny
    return cy + s * math.sqrt(r * r - (x - cx) ** 2)


def test_r3_b0_4_c1_13_an_outline_gives_the_side_faces_at_each_place() -> None:
    d = build(_outlined(TEARDROP_OUTLINE))
    assert span(d, "box.front") == (0.0, 0.0, 0.0)
    assert span(d, "box.back") == (117.0, 117.0, 117.0)
    assert _side(d, "left", "0 in") == (19.5, 19.5, 19.5)
    assert _side(d, "right", "100 in") == (-6.0, -6.0, -6.0)  # the neck
    bulge = _side(d, "left", "35 in")[2]
    assert bulge is not None
    assert bulge == pytest.approx(_bulge_y((0, 19.5), (70, 24), 145, 35, 1), abs=1e-6)
    assert bulge > 21.75 + 4  # bowing out of its chord's 21.75 in
    reverse = _side(d, "right", "84 in")[2]
    assert reverse is not None
    assert reverse == pytest.approx(_bulge_y((70, -24), (98, -6), 32, 84, 1), abs=1e-6)
    assert reverse > -15  # bowing into the plan from its chord's −15 in
    with pytest.raises(NotGivenError, match="box's left face changes along the run"):
        Resolver(d).face("box", "left")
    build(_both(_outlined(TEARDROP_OUTLINE), _hole("left", "100 in", "6 in")))
    refused(
        _both(_outlined(TEARDROP_OUTLINE), _hole("left", "100 in", "10 in")),
        "spy is in box's left, but its y isn't there",
    )
    assert not any("box: give its centre line" in p for p in reference_problems(d))
    assert design_data(parse(write(d))) == design_data(d)


def test_r3_b0_4_the_translator_gives_v1_an_outline_s_widths_along_its_run() -> None:
    t = translate(build(_outlined(TEARDROP_OUTLINE)))
    assert t.document is not None, t.refused
    chamber = t.document["chamber"]
    assert chamber["depth"] == "117 inch"
    widths = {
        round(float(w["at"].split()[0]), 3): float(w["width"].split()[0]) for w in chamber["widths"]
    }
    c = math.hypot(70, 4.5)  # the bulge's chord, its centre below it
    h = math.sqrt(145**2 - c * c / 4)
    widest_x, widest = 35 + h * 4.5 / c, 21.75 - h * 70 / c + 145
    assert set(widths) == {0.0, 35.0, round(widest_x, 3), 70.0, 84.0, 98.0, 117.0}
    assert widths[0.0] == pytest.approx(39.0)
    assert widths[98.0] == pytest.approx(12.0)
    assert float(chamber["width"].split()[0]) == pytest.approx(2 * widest, abs=1e-4)
    said = {a.what: a for a in t.approximations}
    assert "straight between" in said["box.outline"].v1


def test_r3_b0_4_an_outline_s_area_is_its_polygon_and_its_arcs() -> None:
    def printed(area: str) -> Change:
        return _both(_outlined(STADIUM), _volume(area, None))

    d = build(printed("1604.4 in**2"))  # 48 × 24 in and a 12 in circle
    expected = 48 * 24 + math.pi * 12 * 12
    area = Resolver(d).plan_area("box")
    assert area is not None
    assert area.span().magnitudes("inch**2")[2] == pytest.approx(expected)
    assert span(d, "box.front") == (-12.0, -12.0, -12.0)
    assert _side(d, "left", "-6 in")[2] == pytest.approx(math.sqrt(144 - 36))
    refused(printed("1700 in**2"), r"box.floor.area, 1700 sq in, isn't what its sizes give, 1604")
    lens = {  # two arcs alone: their ends enclose nothing
        "a": _seg(("0 in", "6 in"), ("40 in", "6 in"), "25 in"),
        "b": _seg(("40 in", "6 in"), ("0 in", "6 in"), "25 in"),
    }
    d = build(_outlined(lens))
    seg = 25 * 25 * math.atan(20 / 15) - 20 * 15
    lens_area = Resolver(d).plan_area("box")
    assert lens_area is not None
    assert lens_area.span().magnitudes("inch**2")[2] == pytest.approx(2 * seg)
    assert _side(d, "left", "20 in")[2] == pytest.approx(16.0)
    assert _side(d, "right", "20 in")[2] == pytest.approx(-4.0)

    def mirrored(x: dict[str, Any]) -> None:
        _outlined(lens)(x)
        x["parts"]["box2"] = {"kind": "chamber", "like": "box", "mirror": "y"}

    copy_ = build(mirrored)
    r = Resolver(copy_)
    at = r.coord(frame.Offset.model_validate("20 in"), "x", "probe")
    assert r.side("box2", "left", at).span().magnitudes("inch")[2] == pytest.approx(4.0)
    assert r.side("box2", "right", at).span().magnitudes("inch")[2] == pytest.approx(-16.0)


def _crossing_plan() -> dict[str, Any]:
    """c2-2: a fire zone where a tube along the run crosses one across it, its walls curving in
    between the arms (the test's own sizes): the segments written in no order round it."""
    corners: list[tuple[tuple[int, int], tuple[int, int], int | None]] = [
        ((0, -24), (36, -24), None),
        ((36, -24), (42, -30), 6),
        ((42, -30), (42, -60), None),
        ((42, -60), (78, -60), None),
        ((78, -60), (78, -30), None),
        ((78, -30), (84, -24), 6),
        ((84, -24), (120, -24), None),
        ((120, -24), (120, 24), None),
        ((120, 24), (84, 24), None),
        ((84, 24), (78, 30), 6),
        ((78, 30), (78, 60), None),
        ((78, 60), (42, 60), None),
        ((42, 60), (42, 30), None),
        ((42, 30), (36, 24), 6),
        ((36, 24), (0, 24), None),
        ((0, 24), (0, -24), None),
    ]
    out: dict[str, Any] = {}
    for i, (a, b, r) in reversed(list(enumerate(corners))):
        out[f"s{i}"] = _seg(
            (f"{a[0]} in", f"{a[1]} in"),
            (f"{b[0]} in", f"{b[1]} in"),
            None if r is None else f"{r} in",
            "in",
        )
    return out


def test_r3_b0_4_c2_2_a_crossing_plan_curves_in_between_its_arms() -> None:
    d = build(_outlined(_crossing_plan()))
    assert _side(d, "left", "20 in") == (24.0, 24.0, 24.0)  # the tube along the run
    assert _side(d, "right", "60 in") == (-60.0, -60.0, -60.0)  # the tube across it
    assert _side(d, "left", "42 in") == (60.0, 60.0, 60.0)  # at the arm's front wall
    curving = _side(d, "left", "39 in")[2]
    assert curving == pytest.approx(30 - math.sqrt(36 - 9))  # on the 6 in curve in
    area = Resolver(d).plan_area("box")
    assert area is not None
    fillets = 4 * (36 - math.pi * 36 / 4)
    assert area.span().magnitudes("inch**2")[2] == pytest.approx(120 * 48 + 36 * 72 + fillets)


def test_r3_b0_4_an_outline_s_segments_chain_end_to_start() -> None:
    gap = {k: v for k, v in STADIUM.items() if k != "back"}
    refused(_outlined(gap), "left's start meets no segment's end: a plan's outline closes")
    small = STADIUM | {"back": STADIUM["back"] | {"radius": "10 in"}}
    refused(_outlined(small), "its radius, 10 in, is less than half its chord, 24 in")
    upright = STADIUM | {"front": _seg(("0 in", "12 in"), ("0 in", "-12 in"), axes="yz")}
    refused(_outlined(upright), "a plan's outline is placed on x and y")
    refused(_outlined(STADIUM, width="24 in"), "an outlined chamber is its outline's segments")
    bowed = STADIUM | {"left": STADIUM["left"] | {"bows": "in"}}
    refused(_outlined(bowed), "radius and bows are an arc's")


SECTION = {  # c1-17: a pointed teardrop of a section rising from the floor (the test's own)
    "left": _seg(("18 in", "0 in"), ("0 in", "40 in"), "30 in", axes="yz"),
    "right": _seg(("0 in", "40 in"), ("-18 in", "0 in"), "30 in", axes="yz"),
}


def _shell(crown: str | None = None, section: dict[str, Any] = SECTION) -> Change:
    def change(x: dict[str, Any]) -> None:
        arch = x["parts"]["arch"]
        arch.pop("rise")
        arch["springings"] = {s: {"face": s, "z": "floor"} for s in ("left", "right")}
        arch["profile"] = {"name": "teardrop", "outline": copy.deepcopy(section)}
        if crown is not None:
            arch["z_crown"] = {"from": "floor", "by": crown}

    return change


def test_r3_b0_4_c1_17_a_section_s_outline_gives_its_crown() -> None:
    d = build(_shell())
    assert span(d, "arch.crown") == (40.0, 40.0, 40.0)
    build(_shell("40 in"))
    refused(_shell("42 in"), "its highest level isn't the roof's z_crown")
    along = {
        "left": _seg(("18 in", "0 in"), ("0 in", "40 in"), "30 in", axes="xz"),
        "right": _seg(("0 in", "40 in"), ("-18 in", "0 in"), "30 in", axes="xz"),
    }
    refused(_shell(section=along), "a vault spanning across has its section on y and z")
    flat = {"left": _seg(("18 in", "0 in"), ("0 in", "40 in"), "30 in")}
    refused(_shell(section=flat), "a section's outline is placed on z and the axis across")
    t = translate(build(_shell("40 in")))
    assert any(a.what == "arch.profile.outline" for a in t.approximations)


def _polygon(across: str = "flats", **layer: Any) -> Change:
    def change(x: dict[str, Any]) -> None:
        box = x["parts"]["box"]
        for f in ("length", "width", "x_from"):
            box.pop(f)
        box.update(plan="polygon", sides=12, across=across, diameter="27 in", x_centre="13.5 in")
        wall = {"material": "ifb", "library": "ifb-k26", "thickness": "3 in", **layer}
        box["walls"] = {"round": {"faces": ["wall"], "layers": [wall]}}
        x["parts"]["arch"] = {
            "kind": "roof",
            "over": ["box"],
            "form": "dome",
            "springings": {"rim": {"face": "wall", "z": "springline"}},
            "rise": "4 in",
        }

    return change


def test_r3_c4_12_a_polygon_s_faces_lie_between_its_flats_and_its_corners() -> None:
    d = build(_polygon())
    corner = 13.5 / math.cos(math.pi / 12)
    lo, hi, point = span(d, "box.front")  # which way it is turned isn't given: no point
    assert (lo, hi, point) == (round(13.5 - corner, 6), 0.0, None)
    area = 12 * 13.5**2 * math.tan(math.pi / 12)
    build(_both(_polygon(), _volume(f"{area:.1f} in**2", None)))
    refused(_both(_polygon(), _volume("620 in**2", None)), "box.floor.area, 620 sq in, isn't")
    corners = build(_polygon("corners"))
    assert span(corners, "box.back")[:2] == (round(13.5 + 13.5 * math.cos(math.pi / 12), 6), 27.0)
    refused(lambda x: (_polygon()(x), x["parts"]["box"].update(sides=2)), "three sides or more")


def test_r3_c4_12_a_round_wall_s_rings_and_bond_reach_v1() -> None:
    t = translate(build(_polygon(rings="cut", bond="stacked")))
    assert t.document is not None, t.refused
    chamber = t.document["chamber"]
    assert chamber["shape"] == "round"
    mean = 13.5 + 13.5 / math.cos(math.pi / 12)
    assert float(chamber["width"].split()[0]) == pytest.approx(mean, abs=1e-4)
    assert chamber["rings"] == "cut"
    said = {a.what: a for a in t.approximations}
    assert "a polygon of 12 sides" in said["box"].why
    assert said["box.walls.round.layers[0].bond"].why == "v1 has no field for the courses' bond"
    refused(
        lambda x: x["parts"]["box"]["walls"]["sides"]["layers"][0].update(rings="cut"),
        "rings say how a round wall's courses turn on its curve",
    )


def _bulging(curve: str) -> Change:
    def change(x: dict[str, Any]) -> None:
        x["parts"]["box"]["stations"] = {
            "front": {"x": "0 in", "width": "36 in", "curve": curve, "radius": "60 in"},
            "back": {"x": "48 in", "width": "36 in"},
        }

    return change


def test_r3_c1_13_a_station_s_sides_run_on_an_arc_to_the_next() -> None:
    h = math.sqrt(60 * 60 - 24 * 24)
    sagitta = 60 - h
    out, in_ = build(_bulging("convex")), build(_bulging("concave"))
    assert _side(out, "left", "24 in")[2] == pytest.approx(18 + sagitta)
    assert _side(in_, "right", "24 in")[2] == pytest.approx(-18 + sagitta)
    seg = 60 * 60 * math.atan(24 / h) - 24 * h
    area = Resolver(out).plan_area("box")
    assert area is not None
    assert area.span().magnitudes("inch**2")[2] == pytest.approx(48 * 36 + 2 * seg)
    t = translate(out)
    assert any(a.what == "box.stations.front.curve" for a in t.approximations)


# ---- revision 3, B0.3: members on any repeated thing (c2-3, c2-8, c3-10) -----------------------


def _thirds(**change: Any) -> Change:
    """c2-3: a chimney segmented in thirds, each flue with its own passive air and shelf damper,
    the firing's option drawing the draft to one flue (the test's own sizes)."""

    def change_(x: dict[str, Any]) -> None:
        names = ("flue-right", "flue-centre", "flue-left")
        p = x["parts"]
        p["chimney"] = {
            "kind": "chimney",
            "rises_from": "box",
            "stands": "beside",
            "sections": {
                "foot": {
                    "width": "27 in",
                    "depth": "9 in",
                    "count": 3,
                    "members": [{"n": i + 1, "name": n} for i, n in enumerate(names)],
                }
            },
        }
        p["damper"] = {
            "kind": "damper",
            "form": "slot-shelf",
            "at": ["chimney"],
            "count": 3,
            "members": [
                {"n": i + 1, "name": n.replace("flue", "shelf"), "at": [f"chimney.{n}"]}
                for i, n in enumerate(names)
            ],
        }
        p["passive-right"] = {
            "kind": "opening",
            "role": "passive-air",
            "in": {"part": "chimney", "face": "back"},
            "joins": ["outside", "chimney.flue-right"],
        }
        shut = [{"open": "0 percent"}]
        sets = {"damper.shelf-centre": shut, "damper.shelf-left": shut}
        x["firing"]["options"] = {"right": {"says": "the right flue only", "sets": sets}}
        for path, value in change.items():
            _put_at(x, path, value)

    return change_


def _put_at(x: dict[str, Any], path: str, value: Any) -> None:
    """Put a value at a slash-separated path of the design's data (list items by index)."""
    here: Any = x
    *head, last = path.split("/")
    for key in head:
        here = here[int(key)] if isinstance(here, list) else here[key]
    if isinstance(here, list):
        here[int(last)] = value
    else:
        here[last] = value


def test_r3_b0_3_c2_3_a_chimney_s_flues_are_named_divisions() -> None:
    d = build(_thirds())
    assert set(members.named(d, "chimney")) == {"flue-right", "flue-centre", "flue-left"}
    found = members.member(d, "damper.shelf-left")
    assert found is not None
    assert found[1].at == ["chimney.flue-left"]
    assert design_data(parse(write(d))) == design_data(d)
    t = translate(d)
    assert any(a.what == "damper.members" for a in t.approximations)
    m = "parts/damper/members/2/at"
    refused(_thirds(**{m: ["chimney.flue-far"]}), "isn't a part or a named member")
    refused(
        _thirds(**{"parts/passive-right/joins": ["outside", "chimney.flue-far"]}),
        "passive-right.joins names 'chimney.flue-far', which isn't a part",
    )
    left = "parts/chimney/sections/foot/members/2/name"
    refused(_thirds(**{left: "left"}), "its name, 'left', is a chimney's face or field")
    refused(_thirds(**{left: "flue-centre"}), "chimney has two members named 'flue-centre'")
    refused(_thirds(**{"parts/damper/count": 2}), "damper.members: member 3 of 2")
    refused(
        _thirds(**{"firing/options/right/sets": {"damper.shelf-far": [{"open": "0 percent"}]}}),
        "names 'damper.shelf-far', which isn't a part",
    )
    twice = [{"open": "0 percent"}, {"open": "50 percent"}]
    refused(
        _thirds(**{"parts/damper/members/0/states": twice}),
        r"damper.members\[0\].states\[1\] covers the same span as states\[0\]",
    )


def test_r3_b0_3_every_repeated_thing_takes_its_members_alike() -> None:
    """One rule on every model with a pattern: its members and its count beside it, the members
    a pattern's or a count's, a member's at a damper's member's alone."""
    holders = [c for c, cls in _classes().items() if "pattern" in cls.model_fields]
    assert set(holders) >= {"Opening", "Damper", "ChimneySection", "Flue", "Supports"}
    for name in holders:
        fields = _classes()[name].model_fields
        assert {"members", "count"} <= set(fields), name
    one = [{"n": 1}]
    cases: list[tuple[type[BaseModel], dict[str, Any]]] = [
        (parts.Opening, {"kind": "opening", "role": "vent", "in": {"part": "a", "face": "top"}}),
        (parts.Damper, {"kind": "damper", "form": "slot-shelf", "at": ["a"]}),
        (parts.ChimneySection, {}),
        (parts.Flue, {"kind": "flue", "form": "duct", "joins": ["a", "b"]}),
        (parts.Supports, {"form": "ring-arches"}),
    ]
    for cls, data in cases:
        with pytest.raises(ValidationError, match="members are a pattern's or a count's"):
            cls.model_validate(data | {"members": one})
        cls.model_validate(data | {"members": one, "count": 1})
        if cls is not parts.Damper:
            with pytest.raises(ValidationError, match="a member's at is what a damper's member"):
                cls.model_validate(data | {"members": [{"n": 1, "at": ["a"]}], "count": 1})


def _arches(pattern: dict[str, Any] | None = None, holes: int = 3) -> Change:
    """c2-8: ring arches carrying the floor across, the floor's flue holes in the gaps between
    them (the test's own sizes)."""

    def change(x: dict[str, Any]) -> None:
        pitch = {"value": "9 in", "faces": "clear"}
        row = {"type": "row", "axis": "x", "first": "4.5 in", "pitch": pitch}
        x["parts"]["box"]["floor"]["supports"] = {
            "form": "ring-arches",
            "spans": "across",
            "count": 4,
            "width": "4.5 in",
            "pattern": pattern or row,
        }
        x["parts"]["exits"] = {
            "kind": "opening",
            "role": "exit-flue",
            "in": {"part": "box", "face": "floor"},
            "shape": "rectangle",
            "width": "4.5 in",
            "length": "4.5 in",
            "count": holes,
            "pattern": {"type": "between", "of": "box.floor.supports"},
        }

    return change


def test_r3_b0_3_c2_8_a_floor_s_holes_lie_between_the_arches_that_carry_it() -> None:
    d = build(_arches())
    exits = d.parts["exits"]
    assert isinstance(exits, parts.Opening)
    pattern = exits.pattern
    assert isinstance(pattern, parts.Between)
    axis, centres = members.between_centres(Resolver(d), "exits.pattern", pattern)
    assert axis == "x"
    at = [round(c.span().magnitudes("inch")[2] or 0, 6) for c in centres]
    assert at == [11.25, 24.75, 38.25]  # the arches' centres 4.5, 18, 31.5 and 45 in
    refused(_arches(holes=4), "4 laid in the gaps between box.floor.supports's 4, which leave 3")
    evenly = {"type": "evenly", "axis": "x", "start": "0 in", "end": "48 in"}
    refused(_arches(evenly), "lies between box.floor.supports's members: give that thing a row")

    def floor_itself(x: dict[str, Any]) -> None:
        _arches()(x)
        x["parts"]["exits"]["pattern"]["of"] = "box.floor"

    refused(floor_itself, "names 'box.floor', which isn't a repeated thing")
    t = translate(d)
    assert t.document is not None, t.refused
    (exit_,) = t.document["draft"]["exits"]
    assert [p["along"] for p in exit_["places"]] == ["-12.75 inch", "0.75 inch", "14.25 inch"]


def _loop(pitch: str | None = None, around: str = "box") -> Change:
    """c3-10: burners evenly round a rectangular loop in from the walls (the test's own)."""

    def change(x: dict[str, Any]) -> None:
        loop: dict[str, Any] = {"type": "loop", "around": around, "inset": "2.25 in"}
        loop["phase"] = "left"
        if pitch is not None:
            loop["pitch"] = pitch
        x["parts"]["ports"] = {
            "kind": "opening",
            "role": "burner-port",
            "in": {"part": "box", "face": "floor"},
            "diameter": "2 in",
            "count": 12,
            "pattern": loop,
        }

    return change


def test_r3_b0_3_c3_10_members_run_round_a_loop_at_an_inset() -> None:
    d = build(_loop("12.5 in"))
    ports = d.parts["ports"]
    assert isinstance(ports, parts.Opening)
    assert isinstance(ports.pattern, parts.Loop)
    length = members.loop_length(Resolver(d), ports.pattern, "ports.pattern")
    assert length.span().magnitudes("inch")[2] == pytest.approx(150.0)  # (43.5 + 31.5) × 2
    refused(_loop("11.5 in"), "12 round a loop 150–150 in long aren't spaced at its pitch")
    refused(_loop(around="stoke"), "runs round 'stoke', which isn't a chamber or a firebox")

    def mirrored(x: dict[str, Any]) -> None:
        _loop()(x)
        x["parts"]["ports2"] = {"kind": "opening", "like": "ports", "mirror": "y"}

    copy_ = build(mirrored).parts["ports2"]
    assert isinstance(copy_, parts.Opening)
    assert isinstance(copy_.pattern, parts.Loop)
    assert copy_.pattern.phase == "right"


# ---- revision 3, c1-14: grate forms -------------------------------------------------------------


def _fan(**grate: Any) -> Change:
    """c1-14: a fanned grate, its bars spread like spokes, wider at its mouth than at its back,
    an unbarred strip in line with the mouth (the test's own sizes)."""

    def change(x: dict[str, Any]) -> None:
        fb = x["parts"]["fb"]
        fb["width"] = "40 in"
        fb["grate"] = {
            "z": {"from": "floor", "by": "-10 in"},
            "z_face": "top",
            "shape": "fanned",
            "length": "14 in",
            "width_at": {"front": "38 in", "back": "31 in"},
            "bars": {"angle": "14 degree"},
            "strip": "9 in",
            "strip_at": "centre-line",
        } | grate

    return change


def test_r3_c1_14_a_fanned_grate_gives_its_ends_widths_its_fan_and_its_strip() -> None:
    d = build(_fan())  # tan 14° ≈ (38 − 31) / 2 over 14 in
    assert design_data(parse(write(d))) == design_data(d)
    refused(_fan(bars={"angle": "20 degree"}), r"bars.angle, 20 degree, isn't its widths' spread")
    left = {"left": "38 in", "back": "31 in"}
    refused(_fan(width_at=left), r"fb.grate.width_at.left isn't an end of its firebox's axis")
    refused(_fan(strip="40 in"), r"fb.grate.strip, 40 in, is as wide as fb.grate.width_at.front")
    refused(_fan(shape="level"), "a bars' angle is a fanned grate's")
    refused(_fan(strip=None), "strip_at places an unbarred strip")
    said = _a3(_fan(strip_at=None))
    assert any(p.startswith("fb.grate: address strip_at") for p in said), said
    t = translate(d)
    assert any(a.what == "fb.grate" and "fan" in a.why for a in t.approximations)


def _holes(grate: bool = True) -> Change:
    """c1-14: a bonded brick arch for a grate, nine holes a row through it (the test's own)."""

    def change(x: dict[str, Any]) -> None:
        fb = x["parts"]["fb"]
        if grate:
            fb["grate"] = {
                "z": {"from": "floor", "by": "-10 in"},
                "z_face": "top",
                "shape": "brick-arch-with-holes",
            }
        row = {"type": "row", "axis": "y", "first": "-8 in", "pitch": "2 in"}
        x["parts"]["holes"] = {
            "kind": "opening",
            "role": "air-inlet",
            "in": {"part": "fb", "face": "grate"},
            "joins": ["fb", "outside"],
            "shape": "rectangle",
            "width": "1.5 in",
            "length": "1.5 in",
            "count": 9,
            "pattern": row,
        }

    return change


def test_r3_c1_14_a_brick_arch_grate_s_holes_are_openings_in_its_grate() -> None:
    d = build(_holes())
    holes = d.parts["holes"]
    assert isinstance(holes, parts.Opening)
    assert (holes.host, holes.on) == ("fb", "grate")
    refused(_holes(grate=False), "holes is in fb's grate, which isn't given")
    t = translate(d)
    said = {a.what: a for a in t.approximations}
    assert said["fb.grate.shape"].why == "a brick-arch-with-holes grate; v1's grate is bars"
    assert said["holes"].v1 == "left out"


# ---- revision 3, roof relations (c2-1, c3-19, r2-17, c4-24) -------------------------------------


def _springs(*faces: str, z: str = "springline") -> dict[str, Any]:
    return {f: {"face": f, "z": z} for f in faces}


def _cross(meets: str = "groin", **arch2: Any) -> Change:
    """c2-1: a vault along the run crossing the one across it, meeting it in a groin."""

    def change(x: dict[str, Any]) -> None:
        x["parts"]["arch"]["crosses"] = {"roof": "arch2", "meets": meets}
        x["parts"]["arch2"] = {
            "kind": "roof",
            "over": ["box"],
            "form": "vault",
            "spans": "along",
            "springings": _springs("front", "back"),
            "rise": "8 in",
        } | arch2

    return change


def test_r3_c2_1_a_roof_names_the_roof_it_crosses_and_they_span_two_ways() -> None:
    d = build(_cross())
    arch = d.parts["arch"]
    assert isinstance(arch, parts.Roof)
    assert arch.crosses is not None
    assert arch.crosses.roof == "arch2"
    sideways = _cross(spans="across", springings=_springs("left", "right"))
    refused(sideways, "arch crosses arch2, but both span across: crossing roofs span different")
    refused(_cross(over=["fb"]), "arch crosses arch2, but they are over no part in common")
    refused(
        lambda x: (_cross()(x), x["parts"]["arch"]["crosses"].update(roof="box")),
        "arch.crosses names 'box', which isn't another roof",
    )
    said = [a for a in translate(d).approximations if a.what == "arch and arch2"]
    assert said == []

    def unsaid(x: dict[str, Any]) -> None:
        _cross()(x)
        x["parts"]["arch"].pop("crosses")

    said = [a for a in translate(build(unsaid)).approximations if a.what == "arch and arch2"]
    assert "nothing says the two cross" in said[0].why
    butts = translate(build(_cross("butts"))).approximations
    assert any(a.what == "arch and arch2" and "they meet butts" in a.why for a in butts)


def _along(front: str = "30 in", back: str = "32 in", **roof: Any) -> Change:
    """A vault along the run springing from the front and back walls (c3-19: at two levels)."""

    def change(x: dict[str, Any]) -> None:
        springings = {
            "front": {"face": "front", "z": {"from": "floor", "by": front}},
            "back": {"face": "back", "z": {"from": "floor", "by": back}},
        }
        x["parts"]["arch"].update(spans="along", springings=springings, **roof)

    return change


def _over_floor(by: str) -> dict[str, str]:
    return {"from": "floor", "by": by}


def test_r3_c3_19_a_rise_over_springings_that_differ_names_its_springing() -> None:
    refused(_along(), r"arch: its springings differ in level \(front, back\), so name the one")
    build(_along(rise_from="back", z_crown=_over_floor("38 in")))
    refused(
        _along(rise_from="back", z_crown=_over_floor("37 in")),
        r"arch: its crown is 5 in over its back springing, not its rise \(6 in\)",
    )
    d = build(_along(rise_from="front", z_crown=_over_floor("36 in")))  # 6 in over the front's
    t = translate(d)
    assert t.document is not None, t.refused
    roof, chamber = t.document["roof"], t.document["chamber"]
    assert roof["along"] is True
    assert (roof["rise"], roof["front_springline"]) == ("4 inch", "30 inch")  # over the back's
    assert chamber["height"] == "32 inch"


def test_r3_r2_17_a_vault_along_s_x_crown_is_its_peak_and_v1_s_peak_at() -> None:
    d = build(_along("30 in", "30 in", x_crown="30 in"))
    t = translate(d)
    assert t.document is not None, t.refused
    assert t.document["roof"]["peak_at"] == "62.5 percent"  # 30 in along the 48 in run
    refused(
        lambda x: x["parts"]["arch"].update(x_crown="30 in"),
        "arch.x_crown: a vault spanning across has its crown all along",
    )
    refused(
        _along("30 in", "30 in", x_crown="60 in"),
        r"arch.x_crown, 60 in, lies outside box's run \(0 in to 48 in\)",
    )


def _ring(*roles: tuple[str | None, bool]) -> Change:
    """c4-24: a roof's layers, which make its ring and which are only its load."""

    def change(x: dict[str, Any]) -> None:
        layers: list[dict[str, Any]] = []
        for role, bonded in roles:
            layer: dict[str, Any] = {"material": "ifb", "library": "ifb-k26", "thickness": "2 in"}
            if role is not None:
                layer["role"] = role
            if bonded:
                layer["bonded"] = True
            layers.append(layer)
        x["parts"]["arch"]["lining"] = {"layers": layers}

    return change


def test_r3_c4_24_a_roof_layer_s_role_reaches_v1_s_ring() -> None:
    t = translate(build(_ring(("ring", False), ("ring", True), ("insulation", False))))
    assert t.document is not None, t.refused
    assert (t.document["roof"]["ring"], t.document["roof"]["rings_bonded"]) == (2, True)
    refused(
        _ring(("insulation", False), ("ring", False)),
        r"arch.lining.layers\[1\] is its ring, outside its insulation \(layers\[0\]\)",
    )
    refused(_ring(("ring", True)), r"arch.lining.layers\[0\] is bonded to the layer inside it")
    refused(_ring(("ring", False), ("load", True)), r"layers\[1\] is bonded to the layer inside")
    refused(
        lambda x: x["parts"]["box"]["walls"]["sides"]["layers"][0].update(role="ring"),
        "box.walls.sides: its layers' roles and bonds are a roof's or an arched head's",
    )
    faced = translate(build(_ring(("face", False), ("ring", False))))
    assert faced.document is not None, faced.refused
    assert faced.document["roof"]["ring"] == 2
    assert any("its face is counted in it" in a.why for a in faced.approximations)


# ---- revision 3, parts: posts, bag walls, recesses, serves, moving, context, sets, chimneys ------


def _post(**post: Any) -> Change:
    """c1-24: a T-shaped post at the back, its head a bar whose underside is printed (the test's
    own sizes)."""

    def change(x: dict[str, Any]) -> None:
        x["parts"]["post"] = {
            "kind": "post",
            "in": "box",
            "x": "40 in",
            "y": "origin",
            "width": "7 in",
            "depth": "4.5 in",
            "z_foot": "floor",
            "z_top": {"from": "floor", "by": "33 in"},
            "head": {"width": "18 in", "z_underside": {"from": "floor", "by": "30 in"}},
            "before": ["stoke"],
        } | post

    return change


def _stack_part(**chimney: Any) -> dict[str, Any]:
    return {
        "kind": "chimney",
        "rises_from": "box",
        "stands": "beside",
        "z_foot": "floor",
        "z_top": {"from": "floor", "by": "120 in"},
    } | chimney


def test_r3_c1_24_a_post_stands_in_a_space_its_head_s_underside_its_own() -> None:
    d = build(_post())
    assert isinstance(d.parts["post"], parts.Post)
    assert design_data(parse(write(d))) == design_data(d)
    high = {"width": "18 in", "z_underside": {"from": "floor", "by": "34 in"}}
    refused(_post(head=high), "post.head's underside, 34 in, isn't between its foot and top")
    refused(_post(z_top={"from": "floor", "by": "-1 in"}), "post's top isn't above its foot")
    refused(_post(**{"in": "stoke"}), "post.in names 'stoke', a opening: a post stands in a space")
    refused(_post(before=["box"]), "post.before names 'box', which isn't an opening")

    def in_chimney(x: dict[str, Any]) -> None:
        _post(**{"in": "chimney"})(x)
        x["parts"]["chimney"] = _stack_part()
        x["parts"]["baffle"] = {"kind": "bag-wall", "in": "chimney", "plan": "straight"}

    build(in_chimney)  # a post, and a bag wall, may stand in a chimney (c1-24)
    said = {a.what: a for a in translate(d).approximations}
    assert said["post"].why == "v1 has no field for this post"


def _bag(**bag: Any) -> Change:
    """c2-31: a bag wall running along the chamber, its right and left faces 4½ in apart (the
    test's own sizes)."""

    def change(x: dict[str, Any]) -> None:
        x["parts"]["bag"] = {
            "kind": "bag-wall",
            "in": "box",
            "plan": "straight",
            "runs": "along",
            "y_from": "4.5 in",
            "y_to": "9 in",
            "x_from": "origin",
            "x_to": "24 in",
            "thickness": "4.5 in",
            "z_top": {"from": "floor", "by": "36 in"},
        } | bag

    return change


def test_r3_c2_31_a_bag_wall_s_run_its_two_faces_and_its_thickness_between() -> None:
    d = build(_bag())
    assert span(d, "bag.left") == (9.0, 9.0, 9.0)
    assert span(d, "bag.back") == (24.0, 24.0, 24.0)  # its end, running along
    refused(_bag(thickness="2.5 in"), r"bag's faces are 4.5 in apart \(y_from to y_to\), not its")
    assert span(build(_bag(y_to=None)), "bag.left") == (9.0, 9.0, 9.0)  # its right plus 4½ in
    across = {"runs": "across", "x_from": "10 in", "x_to": "14.5 in", "y_from": "-12 in"}
    assert span(build(_bag(**across, y_to="12 in")), "bag.front") == (10.0, 10.0, 10.0)
    refused(_bag(**across, y_to="12 in", thickness="9 in"), "not its thickness")

    def kato(x: dict[str, Any]) -> None:  # c2-31: the other 4'8" from this one's inside face
        _bag()(x)
        x["parts"]["bag2"] = {
            "kind": "bag-wall",
            "in": "box",
            "plan": "straight",
            "runs": "along",
            "y_from": {"from": "bag.left", "by": "56 in"},
            "thickness": "4.5 in",
        }

    assert span(build(kato), "bag2.left") == (69.5, 69.5, 69.5)


def _notch(**notch: Any) -> Change:
    """c2-57: a recess in the chamber's wall, not through it (the test's own sizes)."""

    def change(x: dict[str, Any]) -> None:
        x["parts"]["notch"] = {
            "kind": "opening",
            "role": "recess",
            "in": {"part": "box", "face": "left"},
            "width": "24 in",
            "height": "30 in",
            "depth": "3 in",
            "count": 1,
            "x": "24 in",
            "z_point": "foot",
            "z": "floor",
        } | notch

    return change


def test_r3_c2_57_a_recess_is_shallower_than_its_host_and_may_taper() -> None:
    build(_notch())
    refused(_notch(depth="5 in"), r"notch.depth, 5 in, reaches through box's left wall \(4.5 in\)")
    refused(_notch(role="stoke-hole"), "notch has a depth into its host, so it is a recess")
    refused(_notch(depth=None), "notch is a recess: give its depth into its host")
    taper: dict[str, Any] = {"along": "z", "stations": {"foot": _station("floor", "3 in")}}
    taper["stations"]["head"] = _station({"from": "floor", "by": "30 in"}, "1 in")
    build(_notch(depth={"value": "3 in", "varies": taper}))
    deep = copy.deepcopy(taper)
    deep["stations"]["head"]["value"] = "6 in"
    refused(_notch(depth={"value": "3 in", "varies": deep}), "stations.head, 6 in, reaches")


def _serves(serves: list[str]) -> Change:
    """p2-11: a cone hole behind an exit flue, serving it (the test's own)."""

    def change(x: dict[str, Any]) -> None:
        for name, role in (("exit", "exit-flue"), ("cone-hole", "cone-hole")):
            x["parts"][name] = {
                "kind": "opening",
                "role": role,
                "in": {"part": "box", "face": "back"},
                "joins": ["box", "outside"],
            }
        x["parts"]["cone-hole"]["serves"] = serves

    return change


def test_r3_p2_11_an_opening_names_the_opening_or_flue_it_serves() -> None:
    d = build(_serves(["exit"]))
    hole = d.parts["cone-hole"]
    assert isinstance(hole, parts.Opening)
    assert hole.serves == ["exit"]
    refused(_serves(["box"]), "cone-hole.serves names 'box', a chamber: it serves openings")
    refused(_serves(["cone-hole"]), "cone-hole.serves names itself")
    refused(_serves(["nowhere"]), "cone-hole.serves names 'nowhere', which isn't a part")
    said = {a.what: a for a in translate(d).approximations}
    assert said["cone-hole.serves"].why == "v1 doesn't hold what an opening serves"


def test_r3_c3_9_a_moving_part_names_parts_of_parts() -> None:
    def moving(form: str, moves: list[str]) -> Change:
        return lambda x: x["parts"].update(car={"kind": "moving", "form": form, "moves": moves})

    car = build(moving("car", ["box.floor"])).parts["car"]  # a car carrying only the floor
    assert isinstance(car, parts.Moving)
    assert car.moves == ["box.floor"]
    build(moving("box", ["box.left", "box.right", "box.back", "arch"]))  # walls, not the hearth
    refused(moving("car", ["box.chute"]), "car.moves names box's 'chute', which a chamber hasn't")
    refused(moving("car", ["cart.floor"]), "car.moves names 'cart', which isn't a part")
    said = {a.what: a for a in translate(build(moving("box", ["box.left"]))).approximations}
    assert "v1's moving parts are a car, a lid and a hung door" in said["car"].why


def _tandem(**first: Any) -> Change:
    """B0.15, c1-26: a neighbouring kiln's two chambers beside this one, one common wall between
    all three (the test's own sizes)."""

    def change(x: dict[str, Any]) -> None:
        x["neighbours"] = {"tandem": {"says": "a two-chamber kiln sharing the common wall"}}
        for name, at in (("first", "0 in"), ("second", "24 in")):
            x["parts"][name] = {
                "kind": "chamber",
                "of": "tandem",
                "plan": "rectangle",
                "length": "24 in",
                "width": "30 in",
                "x_from": at,
                "y_centre": "42 in",
                "floor": {"stretches": {"all": {"z": "floor", "z_end": "floor"}}},
            }
            x["parts"][name]["floor"]["below"] = "ground"
        x["parts"]["first"] |= first
        # the box's own lining leaves its left to the common wall: one wall, recorded once (r2-25)
        x["parts"]["box"]["walls"]["sides"]["faces"] = ["right", "front", "back"]
        x["parts"]["common"] = {
            "kind": "wall",
            "between": ["box", "first", "second"],
            "runs": "along",
            "y_face": "18 in",
            "x_from": "origin",
            "x_to": "48 in",
            "lining": {"thickness": "9 in"},
        }

    return change


def test_r3_b0_15_c1_26_a_neighbour_s_parts_are_context_fired_apart() -> None:
    d = build(_tandem())
    wall = d.parts["common"]
    assert isinstance(wall, parts.Wall)
    assert wall.between == ["box", "first", "second"]  # a wall facing three spaces
    refused(_tandem(of="nowhere"), "first.of names 'nowhere', which isn't one of the design's")
    refused(
        _both(_tandem(), lambda x: x["firing"]["targets"]["top"].update(zone="first")),
        "firing.targets.top.zone names 'first', context",
    )
    t = translate(d)
    assert t.document is not None, t.refused
    assert "chambers" not in t.document["chamber"]  # v1's kiln is this one's chamber alone
    said = {a.what: a for a in t.approximations}
    assert said["first"].why == "context: tandem's, a neighbouring structure, fired apart"


def test_r3_b0_9_stream_a_s_checks_never_read_a_relation_not_given_as_a_name() -> None:
    """B0.9's relations not given meet stream A's checks: what a crossing roof or a vault with a
    peak is over, a target's zone beside a neighbour's parts, a vault along's springing face. Each
    is not checked against and never taken as a name (its candidates are what it may be)."""
    build(_cross(over=_unsaid()))  # no part in common isn't known
    build(_along("30 in", "30 in", x_crown="60 in", over=_unsaid()))  # no run to lie within
    zone = _unsaid(candidates=["box", "kiln"])
    unzoned = _both(_tandem(), lambda x: x["firing"]["targets"]["top"].update(zone=zone))
    assert isinstance(build(unzoned).parts["first"], parts.Chamber)  # names no context part

    def unsaid_face(x: dict[str, Any]) -> None:
        _along(rise_from="back", z_crown=_over_floor("38 in"))(x)
        x["parts"]["arch"]["springings"]["front"]["face"] = _unsaid(candidates=["front", "floor"])

    t = translate(build(unsaid_face))
    assert t.document is not None, t.refused
    assert "front_springline" not in t.document["roof"]  # its front isn't known to be the front
    assert any(a.what == "arch.springings" for a in t.approximations)


def _largest(value: str = "48 in", **s: Any) -> Change:
    """B0.14, c1-22: 'the largest of its chambers was 4 ft long', which one not said (the test's
    own sizes)."""

    def change(x: dict[str, Any]) -> None:
        x["parts"]["box2"] = {"kind": "chamber", "like": "box", "x_from": "60 in"}
        x["parts"]["box2"]["length"] = "40 in"
        x["sets"] = {
            "largest": {
                "of": ["box", "box2"],
                "which": "largest",
                "member": {"kind": "not-printed"},
                "field": "length",
                "value": value,
            }
            | s
        }

    return change


def test_r3_b0_14_c1_22_a_fact_about_an_unnamed_member_stands_on_the_set() -> None:
    d = build(_largest())
    assert isinstance(d.sets["largest"].member, values.NotGiven)
    assert any(f["what"].startswith("sets.largest.value") for f in facts(d))
    refused(_largest("40 in"), r"box.length, 48 in, goes past the largest's \(40 in")
    refused(_largest(field="colour"), "sets.largest.field: 'colour' isn't a chamber's field")
    refused(_largest(of=["box", "fb"]), "sets.largest.of names parts of 2 kinds")
    refused(_largest(member="fb"), "sets.largest.member names 'fb', which isn't one of the set's")
    refused(_largest("wide"), "sets.largest.value isn't a value of length's kind")


def _stack(**top: Any) -> Change:
    """c1-18: a chimney stepped at a jog in its back, its foot's own centre; its sections written
    top first, ordered by their levels (the test's own sizes)."""

    def change(x: dict[str, Any]) -> None:
        sections = {
            "top": {"z": {"from": "floor", "by": "24 in"}, "width": "9 in", "depth": "9 in"} | top,
            "foot": {
                "z": "floor",
                "width": "9 in",
                "depth": "11 in",
                "to_next": "holds",
                "x_centre": "61 in",
            },
        }
        x["parts"]["chimney"] = _stack_part(
            profile="stepped", x_centre="60 in", y_centre="origin", sections=sections
        )

    return change


def test_r3_c1_18_a_chimney_s_sections_go_by_their_levels_and_hold_or_taper() -> None:
    t = translate(build(_stack()))
    assert t.document is not None, t.refused
    chimney = t.document["draft"]["chimney"]
    assert chimney["inside"] == {"width": "9 inch", "depth": "11 inch"}  # the foot's, by z
    assert chimney["top"] == {"width": "9 inch", "depth": "9 inch"}
    said = {a.what: a for a in t.approximations}
    assert "a step" in said["chimney.sections.foot.to_next"].why
    assert "one centre" in said["chimney.sections"].why
    refused(_stack(to_next="tapers"), "chimney.sections.top tapers to the next level, but")
    unplaced = {a.what: a for a in translate(build(_stack(z=None))).approximations}
    assert "can't be ordered by its height" in unplaced["chimney.sections.top"].why


# ---- revision 3, c3-12 and c3-13: the oil drip as a proper part ---------------------------------


def _drips(**drips: Any) -> Change:
    """c3-12, c3-13: oil drip units standing in the firebox's front face, three plates a unit,
    nine in all, fed from a drum through gate valves, the oil's head 10 ft over the top plate (the
    test's own sizes, after pp.207–208)."""

    def change(x: dict[str, Any]) -> None:
        x["parts"]["diesel"] = {"kind": "fuel", "fuel": "oil", "burns_in": ["fb"]}
        x["parts"]["drips"] = {
            "kind": "oil-drip",
            "in": "fb",
            "through": "stoke",
            "face": "front",
            "fuel": "diesel",
            "count": 3,
            "plates": 3,
            "plates_total": 9,
            "plate_width": "5 in",
            "plate_length": "9 in",
            "plate_spacing": "3 in",
            "overlap": "2 in",
            "lip": "a lip along the side",
            "z_top": {"from": "floor", "by": "-2 in"},
            "feed": {
                "vessel": "a 20 gallon drum",
                "capacity": "20 gallon",
                "valves": "gate valves",
                "valve_count": 3,
                "tubing": "1/4 in brass tube",
                "z_head": {"from": "drips.z_top", "by": "10 ft"},
            },
        } | drips

    return change


def test_r3_c3_12_an_oil_drip_s_plates_per_unit_and_in_all_its_spacing_its_feed() -> None:
    d = build(_drips())
    assert span(d, "drips.feed.z_head") == (118.0, 118.0, 118.0)
    assert design_data(parse(write(d))) == design_data(d)
    refused(_drips(plates_total=8), "drips: 3 plates a unit in 3 units are 9 in all, not 8")
    refused(_drips(overlap="10 in"), r"drips.overlap, 10 in, isn't less than its plates' length")
    refused(_drips(face="crown"), "drips.face names fb's 'crown', which a firebox hasn't")
    refused(_drips(through="box"), "drips.through names 'box', which isn't an opening")
    low = {"from": "drips.z_top", "by": "-1 ft"}
    refused(_drips(feed={"z_head": low}), "drips.feed.z_head: the oil's head isn't above its top")
    said = {a.what: a for a in translate(d).approximations}
    assert said["drips"].why == "v1 has no field for this oil-drip"


def test_r3_c3_13_c3_14_the_head_is_read_from_its_own_datum_each_way() -> None:
    def valve(x: dict[str, Any]) -> None:
        _drips()(x)
        at = {"from": "drips.z_top", "by": "1 ft"}
        x["datums"]["valve"] = {"axis": "z", "is": "the gate valve", "at": at}
        x["parts"]["drips"]["feed"]["z_head"] = {
            "from": "drips.z_top",
            "by": {
                "readings": [
                    {"id": "plates", "taken": True, "value": "10 ft"},
                    {"id": "valve", "from": "valve", "value": "9 ft"},
                ]
            },
        }

    d = build(valve)
    assert span(d, "drips.feed.z_head") == (118.0, 118.0, 118.0)
    air = {"kind": "opening", "role": "air-inlet", "in": {"part": "drips", "face": "front"}}
    build(_both(_drips(), lambda x: x["parts"].update({"drip-air": air})))  # its own air face


# ---- revision 3, c2-41 (c4-21, c2-43): one field per form for a firebox's top -----------------


def _fb_roof(**roof: Any) -> Change:
    return lambda x: x["parts"]["fb"].update(roof=roof)


def _above(by: str) -> dict[str, str]:
    return {"from": "floor", "by": by}


def test_r3_c2_41_one_field_per_form_for_a_firebox_s_top() -> None:
    assert span(build(_fb_roof(form="flat", z=_above("6 in"))), "fb.top") == (6.0, 6.0, 6.0)
    roman = build(_fb_roof(form="roman", z_crown=_above("3 in")))
    assert span(roman, "fb.top") == (3.0, 3.0, 3.0)
    feet = {s: {"face": s, "z": _above("-6 in")} for s in ("left", "right")}
    vault = build(_fb_roof(form="vault", springings=feet, rise="9 in"))
    assert span(vault, "fb.top") == (3.0, 3.0, 3.0)
    refused(_fb_roof(form="roman", z=_above("3 in")), "roman firebox roof's top is z_crown: z is")
    refused(_fb_roof(form="flat", z_crown=_above("3 in")), "z_crown is an arched firebox roof's")
    refused(
        _fb_roof(form="chamber-floor", z=_above("3 in")),
        "chamber-floor firebox roof's top is the floor's underside over it",
    )
    with pytest.raises(NotGivenError, match="its top isn't one level"):
        Resolver(build(_fb_roof(form="sloped"))).path("fb.top")


def _under_arched(
    face: str | None = "underside", rise: str = "8.5 in", roof_rise: str | None = None
) -> Change:
    def change(x: dict[str, Any]) -> None:
        roof = {"form": "chamber-floor"} | ({} if roof_rise is None else {"rise": roof_rise})
        x["parts"]["fb"].update(lies="under-floor", roof=roof)
        low = {"z": {"from": "floor", "by": "-12 in"}, "height": "1 in"}  # under its top (R5-6)
        x["parts"]["stoke"].update(low)
        floor = x["parts"]["box"]["floor"]
        floor.update(below=["fb"], surface="arched", rise=rise, lining={"thickness": "15 in"})
        if face is not None:
            floor["face"] = face

    return change


def test_r3_c2_41_a_firebox_under_an_arched_floor_takes_its_underside_as_its_top() -> None:
    """The floor 15 in at its walls: its underside springs 15 in down and rises 8.5 in; a top's
    4 in rise less 15 in puts the underside's crown 11 in down."""
    assert span(build(_under_arched()), "fb.top") == (-6.5, -6.5, -6.5)
    assert span(build(_under_arched("top", "4 in")), "fb.top") == (-11.0, -11.0, -11.0)
    with pytest.raises(NotGivenError, match="which surface its profile describes"):
        Resolver(build(_under_arched(None))).path("fb.top")
    build(_under_arched(roof_rise="8.5 in"))  # the floor's rise, stated twice
    refused(
        _under_arched(roof_rise="15.75 in"),
        r"fb.roof is box's floor, but its rise isn't the floor's \(8.5 in\)",
    )

    def flat(x: dict[str, Any]) -> None:
        x["parts"]["fb"].update(lies="under-floor", roof={"form": "chamber-floor", "rise": "6 in"})
        x["parts"]["box"]["floor"].update(
            below=["fb"], surface="flat", lining={"thickness": "9 in"}
        )

    refused(flat, "fb.roof is box's floor, which is flat: its underside has no rise")


def test_r3_c1_19_a_firebox_s_height_is_its_roof_s_top_over_its_floor() -> None:
    def height(h: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            fb = x["parts"]["fb"]
            fb.update(lies="under-floor", roof={"form": "chamber-floor"}, height=h)
            x["parts"]["box"]["floor"].update(below=["fb"], lining={"thickness": "9 in"})
            low = {"z": {"from": "floor", "by": "-12 in"}, "height": "1 in"}  # under its top
            x["parts"]["stoke"].update(low)

        return change

    build(height("3 in"))  # its floor 12 in down, under 9 in of the chamber's floor
    refused(height("5 in"), r"fb: its height isn't its roof's top over its floor \(3 in\)")


def test_r3_c2_41_c2_42_the_translator_reads_z_crown_for_a_roman_roof_and_says_so() -> None:
    t = translate(build(_fb_roof(form="roman", z_crown=_above("6 in"))))
    assert t.document is not None
    box = t.document["heat"]["fire"]["fireboxes"][0]
    assert (box["roof"], box["height"]) == ("roman", "18 inch")
    assert any(a.what == "fb.roof.z_crown" and "crown" in a.v1 for a in t.approximations)

    def under(x: dict[str, Any]) -> None:
        x["parts"]["fb"].update(
            lies="under-floor", roof={"form": "roman", "z_crown": _above("-3 in")}
        )
        x["parts"]["box"]["floor"]["below"] = ["fb"]
        x["parts"]["stoke"]["z"] = {"from": "floor", "by": "-12 in"}  # under its crown (R5-6)

    t = translate(build(under))
    assert t.document is not None, t.refused
    box = t.document["heat"]["fire"]["fireboxes"][0]
    assert (box["position"], box["roof"], box["height"]) == ("under", "roman", "9 inch")


# ---- revision 3, c2-9 and c2-10: a floor's profile, as a roof's; its thickness one field ------


def _dome(face: str = "top", lining: Any = "9 in", **profile: Any) -> Change:
    """Niñodaguia's floor (p.156): a dome of soldier courses in a very shallow rise, about 11½ in
    (Fig 6-14), a 9 in brick on end."""

    def change(x: dict[str, Any]) -> None:
        floor = x["parts"]["box"]["floor"]
        floor.update(surface="domed", face=face, lining={"thickness": lining}, **profile)

    return change


def _crown(d: Design, what: str = "floor_crown") -> tuple[float, float, float | None]:
    return _round(getattr(Resolver(d), what)("box").span().magnitudes("inch"))


def test_r3_c2_9_a_floor_s_profile_gives_its_springing_crown_and_surface() -> None:
    top = build(_dome(rise="11.5 in"))  # its top springs at the floor's level at its walls
    assert _crown(top) == (11.5, 11.5, 11.5)
    assert _crown(top, "underside") == (2.5, 2.5, 2.5)
    build(_dome(rise="11.5 in", z_crown=_above("11.5 in")))  # the rise derived, the same
    refused(
        _dome(rise="11.5 in", z_crown=_above("14 in")),
        r"box.floor: its crown is 14 in over its springing, not its rise \(11.5 in\)",
    )
    under = build(_dome("underside", rise="6 in"))  # an underside springs under its edge
    assert _crown(under, "springing") == (-9.0, -9.0, -9.0)
    assert _crown(under, "underside") == (-3.0, -3.0, -3.0)
    own = build(_dome("underside", z_springing=_above("-12 in"), z_crown=_above("-4 in")))
    assert _crown(own, "underside") == (-4.0, -4.0, -4.0)
    refused(
        lambda x: x["parts"]["box"]["floor"].update(surface="flat", rise="2 in"),
        "rise: a domed or arched floor's profile, not a flat one's",
    )


def test_r3_c2_10_a_floor_s_thickness_is_one_field_its_lining_s() -> None:
    refused(
        lambda x: x["parts"]["box"]["floor"].update(thickness="9 in"),
        "a floor's thickness is one field, its lining's",
    )
    varying = build(_dome(lining=_floor_thickness(), rise="11.5 in"))
    with pytest.raises(NotGivenError, match="thickness varies, so its thickness at its crown"):
        Resolver(varying).underside("box")
    singh = build(
        _dome("underside", _floor_thickness(), z_springing=_above("-15.5 in"), rise="9 in")
    )
    assert _crown(singh, "underside") == (-6.5, -6.5, -6.5)  # 6½ in at its crown
    t = translate(singh)
    assert any(a.what == "box.floor" and "domed" in a.why for a in t.approximations)


# ---- revision 3, B0.12 (c1-4): a lining's backing, apart from its layers ----------------------

CLAY = [{"material": "fired clay", "library": "ifb-k26", "thickness": "9 in"}]
HILL = {"by": "hillside", "thickness": {"not_given": {"kind": "not-printed"}}}


def _backed(backing: Any, layers: list[dict[str, Any]] | None = None) -> Change:
    def change(x: dict[str, Any]) -> None:
        sides = x["parts"]["box"]["walls"]["sides"]
        sides["layers"] = copy.deepcopy(layers or CLAY)
        if backing is not None:
            sides["backing"] = backing

    return change


def _outside(x: dict[str, Any]) -> None:
    x["parts"]["box"].update(width={"value": "54 in", "faces": "outside"})


def test_r3_b0_12_c1_4_the_anagama_s_clay_stands_against_its_hill() -> None:
    """The anagama dug into a bank (pp.83-84): its 9 in of fired clay stands against the hill,
    whose extent isn't given; written as a layer, the hill would leave the lining's total not
    given."""
    d = build(_backed(HILL))
    assert span(d, "box.walls.sides.thickness") == (9.0, 9.0, 9.0)
    assert span(build(_both(_backed(HILL), _outside)), "box.width") == (36.0, 36.0, 36.0)
    hill_layer = [*CLAY, {"material": "the hill", "thickness": HILL["thickness"]}]
    with pytest.raises(NotGivenError, match="not given"):
        Resolver(build(_backed(None, hill_layer))).path("box.walls.sides.thickness")
    t = translate(d)
    assert any(
        a.what == "box.walls.sides.backing" and "hillside" in a.why for a in t.approximations
    )


def test_r3_b0_12_a_backing_is_the_earth_the_air_or_another_part_by_name() -> None:
    build(_backed({"by": "part", "part": "fb"}))
    build(_backed({"by": "earth"}))
    refused(_backed({"by": "part"}), r"a lining backed by another part names it \(part\)")
    refused(_backed({"by": "earth", "part": "fb"}), "names it \\(part\\), and only it does")
    refused(
        _backed({"by": "part", "part": "hill"}), "backing.part names 'hill', which isn't a part"
    )
    refused(_backed({"by": "part", "part": "box"}), "isn't backed by the part itself")


# ---- revision 3, B0.10 (c3-2): a part's own geometry stands when its place isn't given --------

NOT_DRAWN = {"not_given": {"kind": "not-drawn"}}


def _apart(depth: str | None = "10.5 in", slab: str = "fb-slab") -> Change:
    """Kenzan's firebox (p.165, Fig 6-47), drawn apart below the kiln: its foot not placed, its
    grate's front edge 10½ in over it, the open front 8½ in over the grate to the slab."""

    def change(x: dict[str, Any]) -> None:
        x["datums"].update(
            {
                "fb-foot": {
                    "axis": "z",
                    "is": "its walls' feet",
                    "at": {"from": "floor", "by": NOT_DRAWN},
                },
                "fb-grate": {
                    "axis": "z",
                    "is": "the grate",
                    "at": {"from": "fb-foot", "by": "10.5 in"},
                },
                "fb-slab": {
                    "axis": "z",
                    "is": "the slab",
                    "at": {"from": "fb-grate", "by": "8.5 in"},
                },
            }
        )
        fb = x["parts"]["fb"]
        del fb["z_floor"]
        fb.update(
            x_from=NOT_DRAWN,
            grate={"z": "fb-grate", "z_face": "top"},
            ash_pit={"z_floor": "fb-foot"} | ({} if depth is None else {"depth": depth}),
            roof={"form": "flat", "z": "fb-slab"},
        )
        rise = {"expr": "s - g", "inputs": {"s": slab, "g": "fb-grate"}}
        x["parts"]["stoke"].update(z="fb-grate", height={"derive": rise})

    return change


def test_r3_b0_10_c3_2_a_box_drawn_apart_keeps_its_own_geometry() -> None:
    d = build(_apart())
    assert span(d, "stoke.height") == (8.5, 8.5, 8.5)  # the foot cancels
    r = Resolver(d)
    with r.relative():
        run = sub(r.face("fb", "back"), r.face("fb", "front"))
    assert _round(run.span().magnitudes("inch")) == (24.0, 24.0, 24.0)
    with pytest.raises(NotGivenError, match=r"fb\.x_from is not given"):
        r.face("fb", "front")  # no place invented for it
    with pytest.raises(NotGivenError, match=r"fb-foot\.by is not given"):
        r.path("fb-grate")
    refused(_apart(slab="floor"), r"stoke.height is worked out from a value that isn't given")
    refused(_apart("12 in"), r"fb.ash_pit: its depth isn't its grate over its floor \(10.5 in\)")


def test_r3_b0_10_the_translator_keeps_the_box_s_own_heights_and_says_so() -> None:
    for depth in ("10.5 in", None):
        t = translate(build(_apart(depth)))
        assert t.document is not None, t.refused
        box = t.document["heat"]["fire"]["fireboxes"][0]
        assert (box["height"], box["ash_pit"]) == ("8.5 inch", "10.5 inch")
        said = {a.what for a in t.approximations if "B0.10" in a.why}
        assert said == ({"fb's height"} if depth else {"fb's height", "fb's ash pit"})


# ---- revision 3, B0.11 (c1-1): a size's named ends are applied --------------------------------

IFB = {"material": "ifb", "library": "ifb-k26", "thickness": "4.5 in"}
UNPRINTED = {"not_given": {"kind": "not-printed"}}


def _wall_part(between: list[str], x_face: Any, thickness: Any = "9 in") -> dict[str, Any]:
    """A Wall part across the kiln, its one lining on all its faces."""
    layer = {"material": "ifb", "library": "ifb-k26", "thickness": thickness}
    return {
        "kind": "wall",
        "between": between,
        "runs": "across",
        "x_face": x_face,
        "lining": {"faces": ["all"], "layers": [layer]},
    }


def _over_wall(at: str = "48 in", length: Any = None) -> Change:
    """The ADR's probe: the box's 57 in printed over a 9 in Wall part at its back, its own
    lining on its other faces, the wall's front face at ``at``."""

    def change(x: dict[str, Any]) -> None:
        box = x["parts"]["box"]
        box["length"] = length or {"value": "57 in", "ends": {"front": "inner", "back": "wall-b"}}
        box["walls"]["sides"]["faces"] = ["front", "left", "right"]
        x["parts"]["wall-b"] = _wall_part(["box", "outside"], {"from": "origin", "by": at})

    return change


def test_r3_b0_11_a_length_printed_over_a_named_wall_is_its_inside_less_the_wall() -> None:
    d = build(_over_wall())
    assert span(d, "box.length") == (48.0, 48.0, 48.0)
    assert span(d, "box.length.written") == (57.0, 57.0, 57.0)
    assert span(d, "box.back") == span(d, "wall-b.front") == (48.0, 48.0, 48.0)
    assert span(d, "wall-b.back") == (57.0, 57.0, 57.0)
    # read as written, the box's back would stand at the wall's back: the record disagrees
    refused(_over_wall("57 in"), "wall-b stands between box, outside, but its faces don't meet")


@pytest.mark.parametrize(
    ("front", "back", "inside"),
    [
        ("inner", "inner", (60.0, 60.0, 60.0)),
        ("inner", "outer", (55.5, 55.5, 55.5)),
        ("outer", "outer", (51.0, 51.0, 51.0)),
        ("centre", "centre", (55.5, 55.5, 55.5)),
        ("open", "step", (60.0, 60.0, 60.0)),
        ("inner", "not-stated", (55.5, 60.0, None)),
        ("not-stated", "not-stated", (51.0, 60.0, None)),
        ("inner", "wall-b", (51.0, 51.0, 51.0)),
        ("outer", "wall-b", (46.5, 46.5, 46.5)),
    ],
)
def test_r3_b0_11_each_end_resolves_exactly_as_named(
    front: str, back: str, inside: tuple[float, float, float | None]
) -> None:
    """60 in from end to end, the box's own wall 4.5 in, the Wall part 9 in: an inner face, an
    open end and a step take nothing off; an outer face its own wall; a wall's centre half of it;
    not stated, the band between; a named Wall part its thickness."""

    def change(x: dict[str, Any]) -> None:
        box = x["parts"]["box"]
        box["length"] = {"value": "60 in", "ends": {"front": front, "back": back}}
        if back == "wall-b":
            box["walls"]["sides"]["faces"] = ["front", "left", "right"]
            x["parts"]["wall-b"] = _wall_part(["box", "outside"], "box.back")

    d = build(change)
    assert span(d, "box.length") == inside
    if inside[2] is not None:
        assert span(d, "box.back") == inside
    assert span(d, "box.length.written") == (60.0, 60.0, 60.0)


def _wall_to_wall(middle: Any = None) -> Change:
    """Three chambers wall to wall, two 9 in walls between them, each length printed over the wall
    at its back (the middle one's, ``middle``, may run over both), each wall placed from the
    chamber before it: the row c1-1 found refused at load, its back resting on itself."""

    def change(x: dict[str, Any]) -> None:
        box = x["parts"]["box"]
        box["length"] = {"value": "57 in", "ends": {"front": "inner", "back": "w12"}}
        box["walls"]["sides"]["faces"] = ["front", "left", "right"]
        x["parts"]["w12"] = _wall_part(["box", "c2"], "box.back")
        x["parts"]["c2"] = {
            "kind": "chamber",
            "like": "box",
            "length": middle or {"value": "57 in", "ends": {"front": "inner", "back": "w23"}},
            "x_from": "w12.back",
            "walls": {"sides": {"faces": ["left", "right"], "layers": [IFB]}},
        }
        x["parts"]["w23"] = _wall_part(["c2", "c3"], "c2.back")
        x["parts"]["c3"] = {
            "kind": "chamber",
            "like": "box",
            "length": {"value": "52.5 in", "ends": {"front": "inner", "back": "outer"}},
            "x_from": "w23.back",
            "walls": {"sides": {"faces": ["left", "right", "back"], "layers": [IFB]}},
        }

    return change


def test_r3_b0_11_a_row_of_chambers_printed_over_the_walls_loads_and_resolves() -> None:
    for middle in (None, {"value": "66 in", "ends": {"front": "w12", "back": "w23"}}):
        d = build(_wall_to_wall(middle))
        places = {
            "box.back": 48.0,
            "w12.back": 57.0,
            "c2.front": 57.0,
            "c2.back": 105.0,
            "w23.back": 114.0,
            "c3.front": 114.0,
            "c3.back": 162.0,
        }
        for path, at in places.items():
            assert span(d, path) == (at, at, at), path
        assert span(d, "c2.length") == span(d, "c3.length") == (48.0, 48.0, 48.0)
        written = 57.0 if middle is None else 66.0
        assert span(d, "c2.length.written") == (written, written, written)


def _vault_from_floor(width: Any, sides: Any = None, springs: str = "floor") -> Change:
    """The groundhog (p.112, Fig 4-85): its arch springs from the floor, so it has no side walls
    of its own; its width printed to the arch's outside (c1-1)."""

    def change(x: dict[str, Any]) -> None:
        box = x["parts"]["box"]
        box["width"] = width
        box["walls"] = {"ends": {"faces": ["front", "back"], "layers": [IFB]}}
        if sides is not None:
            box["walls"]["sides"] = sides
        arch = x["parts"]["arch"]
        arch["springings"] = {
            "left": {"face": "left", "z": springs},
            "right": {"face": "right", "z": springs},
        }
        layer = {"material": "ifb", "library": "ifb-k26", "thickness": "9 in"}
        arch["lining"] = {"layers": [layer]}

    return change


def test_r3_b0_11_a_vault_from_the_floor_is_the_chamber_s_wall_at_its_springing() -> None:
    ends = {"value": "120 in", "ends": {"right": "outer", "left": "outer"}}
    d = build(_vault_from_floor(ends))
    assert span(d, "box.width") == (102.0, 102.0, 102.0)
    assert span(d, "box.left") == (51.0, 51.0, 51.0)
    outside = build(_vault_from_floor({"value": "120 in", "faces": "outside"}))
    assert span(outside, "box.width") == (102.0, 102.0, 102.0)
    unstated = build(_vault_from_floor({"value": "120 in", "faces": "not-stated"}))
    assert span(unstated, "box.width") == (102.0, 120.0, None)
    # Tamba's way: the sides said to be none, the vault from the floor its wall
    none = {"faces": ["left", "right"], "not_given": {"kind": "none"}}
    assert span(build(_vault_from_floor(ends, none)), "box.width") == (102.0, 102.0, 102.0)
    # a vault springing from walls above the floor isn't the chamber's wall: not given, never filled
    raised = build(_vault_from_floor(ends, springs="springline"))
    with pytest.raises(NotGivenError, match="box's right wall's lining isn't given"):
        Resolver(raised).path("box.width")
    with pytest.raises(NotGivenError, match=r"box has no right wall \(box.walls.sides says none\)"):
        Resolver(build(_vault_from_floor(ends, none, "springline"))).path("box.width")


def test_r3_b0_11_the_resolver_finds_no_wall_by_its_place() -> None:
    """A size over a Wall part names it: one written inner-to-outer, with no wall of the box's own
    at its back, isn't worked out (it was, by a search for the Wall part by its place)."""
    d = build(_over_wall(length={"value": "57 in", "faces": "inner-to-outer"}))
    with pytest.raises(NotGivenError, match="box's back wall's lining isn't given"):
        Resolver(d).path("box.length")


def _segments(path: str = "box.length.written", end: str = "outer") -> Change:
    """Tamba's tube (pp.85–88): door segments laid from one flue wall's back face to the next's,
    each segment's length printed over its wall, the walls' thickness not printed, each wall
    placed from the next segment's front by a distance not given; the next segment begins one
    length (``path``) after the one before. ``end``: the last segment's back."""

    def change(x: dict[str, Any]) -> None:
        box = x["parts"]["box"]
        box["length"] = {"value": "60 in", "ends": {"front": "inner", "back": "w12"}}
        box["walls"]["sides"]["faces"] = ["front", "left", "right"]
        for wall, between, nxt in (
            ("w12", ["box", "seg-2"], "seg-2"),
            ("w23", ["seg-2", "seg-3"], "seg-3"),
        ):
            x["parts"][wall] = _wall_part(
                between, {"from": f"{nxt}.front", "by": UNPRINTED}, UNPRINTED
            )
        taken = {"status": "assumed", "reason": "the segments taken alike", "same_as": path}
        sides = {"faces": ["left", "right"], "layers": [IFB]}
        for n, back in ((2, "w23"), (3, end)):
            x["parts"][f"seg-{n}"] = {
                "kind": "chamber",
                "like": "box",
                "length": taken | {"ends": {"front": "inner", "back": back}},
                "x_from": {"by": {"derive": {"expr": f"{n - 1} * l", "inputs": {"l": path}}}},
                "walls": {
                    "sides": sides | ({"faces": ["left", "right", "back"]} if n == 3 else {})
                },
            }

    return change


def test_r3_b0_11_tamba_like_segments_over_unprinted_flue_walls() -> None:
    d = build(_segments())
    assert span(d, "box.length.written") == span(d, "seg-2.length.written") == (60.0, 60.0, 60.0)
    assert span(d, "seg-2.front") == (60.0, 60.0, 60.0)
    assert span(d, "seg-3.front") == (120.0, 120.0, 120.0)
    # each segment's inside rests on its flue wall's thickness, which isn't printed: not given
    unprinted = r"w12\.lining\.layers\[0\]\.thickness is not given"
    with pytest.raises(NotGivenError, match=unprinted):
        Resolver(d).path("box.length")
    with pytest.raises(NotGivenError, match=unprinted):
        Resolver(d).face("box", "back")
    t = translate(d)
    assert t.refused is not None
    assert "box.length's ends (front: inner, back: w12) can't be applied" in t.refused
    # a path to the size means its inside (A2): read over the wall, it says .written; read
    # resolved, the copy's own ends would be applied again to the box's inside (Revision 5)
    said = "seg-2.length is the same as box.length, read resolved: its ends"
    refused(_segments("box.length"), said)
    # the last segment names no flue wall at its back that isn't there (Tamba's seg-7 did)
    refused(
        _segments(end="w12"), "seg-3.length.ends.back names 'w12', which stands between box, seg-2"
    )


def test_c2_29_tamba_s_segments_each_end_at_their_own_flue_wall() -> None:
    """c2-29 and blind round 4's B4-11, as Part C re-entered Tamba (ledger p2/tamba.tsv, rows 11
    and 126-127): each door segment's length is printed over the flue wall at its back, the end
    chamber's over the tube's end wall (wall-end, which carries the exit holes); each is the
    first's as written, each segment placed by it, and each inside not given, the walls'
    thickness unprinted (B0.11, as the Tamba-like segments above). Revision 4 (R4-1): the design
    runs on the least of the printed 6–8 door segments, six, the end chamber the sixth."""
    d = load(EXAMPLES / "tamba.yaml")
    written = span(d, "seg-1.length.written")
    assert written == (232.870974, 240.0, None)
    for n in range(1, 7):
        seg = d.parts[f"seg-{n}"]
        assert isinstance(seg, parts.Chamber)
        assert seg.length is not None
        ends = seg.length.taken.ends
        assert ends is not None
        assert ends["back"] == (f"wall-{n}-{n + 1}" if n < 6 else "wall-end")
        assert span(d, f"seg-{n}.length.written") == written
        with pytest.raises(NotGivenError, match=r"\.lining\.layers\[0\]\.thickness is not given"):
            Resolver(d).path(f"seg-{n}.length")
    assert span(d, "seg-2.front") == written
    holes = d.parts["chimney-holes"]
    assert isinstance(holes, parts.Opening)
    assert isinstance(holes.in_, parts.Surface)
    assert holes.in_.part == "wall-end"


@pytest.mark.parametrize(
    ("ends", "message"),
    [
        (
            {"left": "inner"},
            "box.length.ends names 'left': a size along x ends at its front and its back",
        ),
        ({"back": "nowhere"}, "box.length.ends.back names 'nowhere', which isn't a part"),
        ({"back": "fb"}, "names 'fb', a firebox: a size runs to a Wall part's far face"),
        ({"back": "wall-a"}, "names 'wall-a', a wall along: a size along x ends at a wall across"),
        ({"back": "wall-c"}, "names 'wall-c', which stands between fb, outside, not box"),
    ],
)
def test_r3_b0_11_a_size_s_ends_are_checked_when_the_design_is_read(
    ends: dict[str, str], message: str
) -> None:
    def change(x: dict[str, Any]) -> None:
        x["parts"]["box"]["length"] = {"value": "48 in", "ends": ends}
        x["parts"]["wall-a"] = {
            "kind": "wall",
            "between": ["box", "outside"],
            "runs": "along",
            "y_face": {"from": "box.left", "by": "1 in"},
            "lining": {"thickness": "4.5 in"},
        }
        x["parts"]["wall-c"] = _wall_part(["fb", "outside"], {"from": "fb.front", "by": "-9 in"})

    refused(change, message)


def test_r3_b0_11_a_reading_s_ends_and_a_round_size_s_are_checked_too() -> None:
    def reading(x: dict[str, Any]) -> None:
        x["parts"]["box"]["length"] = {
            "readings": [
                {"id": "a", "taken": True, "value": "48 in", "ends": {"front": "inner"}},
                {"id": "b", "value": "50 in", "ends": {"right": "inner"}},
            ]
        }

    refused(reading, r"box.length#b.ends names 'right'")

    def round_(x: dict[str, Any]) -> None:
        fb = x["parts"]["fb"]
        fb.update(axis="none", diameter={"value": "18 in", "ends": {"front": "inner"}})
        del fb["length"], fb["width"]

    refused(round_, "fb.diameter: a round size has no named ends")


def test_r3_b0_11_a_firebox_s_ends_follow_its_axis_and_a_mirror_swaps_its_sides() -> None:
    def across(x: dict[str, Any]) -> None:
        x["parts"]["fb"]["width"] = {"value": "18 in", "ends": {"front": "inner"}}

    refused(across, "fb.width.ends names 'front': a size along y ends at its right and its left")

    def mirrored(x: dict[str, Any]) -> None:
        x["parts"]["fb"]["width"] = {"value": "18 in", "ends": {"right": "inner", "left": "open"}}
        x["parts"]["fb"]["y_centre"] = "9 in"
        x["parts"]["fb2"] = {"kind": "firebox", "like": "fb", "mirror": "y"}

    fb2 = build(mirrored).parts["fb2"]
    assert isinstance(fb2, parts.Firebox)
    assert fb2.width is not None
    assert fb2.width.ends == {"left": "inner", "right": "open"}


# ---- revision 3, A2: a path to any length field means its resolved meaning, by its type -------


def test_r3_a2_every_kind_of_length_has_its_rule_and_its_way() -> None:
    """Each kind of length a type declares has the rule a path resolves it by (``Resolver.
    _resolve_<kind>``) and a rule for each qualifier it takes; each size and each size laid within
    a host says which way it runs (``values.Runs``), so its ends and its walls follow from it."""
    for takes in values.TAKES:
        assert callable(getattr(Resolver, f"_resolve_{takes.kind}", None)), takes.kind
        assert takes.kind in values.QUALIFIER_RULES, takes.kind
    fields = _length_fields()
    unruled = [
        f"{c}.{n}"
        for c, n, a in fields
        if (t := values.takes_of(a)) is not None
        and t.kind in ("size", "within")
        and values.runs_of(a) is None
    ]
    assert unruled == [], unruled
    ways = {f"{c}.{n}": values.runs_of(a) for c, n, a in fields}
    assert ways["Chamber.length"] is values.ALONG_X
    assert ways["Station.width"] is ways["Chamber.width"] is values.ACROSS_Y
    assert ways["Firebox.width_at"] is ways["Grate.width"] is values.ACROSS_AXIS
    assert ways["RoofStation.span"] is values.ALONG_SPAN
    assert ways["Row.pitch"] is values.ALONG_PATTERN
    assert ways["Ring.pitch"] is None  # round the ring: along no axis of the frame


def _resolved(change: Change, path: str) -> tuple[float, float, float | None]:
    """A path's resolved meaning, and its number as written beside it, both read by a
    derivation too (the arch's rise a sixth of it), so the derivation reads the resolved one."""

    def rise(x: dict[str, Any]) -> None:
        change(x)
        x["parts"]["arch"]["rise"] = {"derive": {"expr": "q / 6", "inputs": {"q": path}}}

    d = build(rise)
    got = span(d, path)
    lo, hi, point = span(d, "arch.rise")
    read = (lo * 6, hi * 6, None if point is None else point * 6)
    assert read == pytest.approx(got, abs=1e-5)
    return got


def _a_station(x: dict[str, Any]) -> None:
    x["parts"]["box"]["stations"] = {
        "mid": {"x": "24 in", "width": {"value": "45 in", "faces": "outside"}}
    }


def _grate(x: dict[str, Any]) -> None:
    fb = x["parts"]["fb"]
    fb["walls"] = {"all": {"faces": ["all"], "layers": [IFB | {"thickness": "3 in"}]}}
    fb["grate"] = {
        "z": {"from": "fb.floor", "by": "6 in"},
        "z_face": "top",
        "width": {"value": "18 in", "faces": "outside"},
        "length": {"value": "24 in", "faces": "not-stated"},
        "bars": {
            "width": "1 in",
            "gap": {"value": "2 in", "faces": "centres"},
            "pitch": {"value": "2 in", "faces": "clear"},
        },
    }


def _span(x: dict[str, Any]) -> None:
    x["parts"]["arch"]["stations"] = {
        "s": {"x": "origin", "span": {"value": "45 in", "faces": "outside"}}
    }


def _row_of_holes(x: dict[str, Any]) -> None:
    x["parts"]["stoke"].update(
        count=2,
        pattern={
            "type": "row",
            "axis": "y",
            "first": "-9 in",
            "pitch": {"value": "9 in", "faces": "clear"},
        },
    )


def _ring_of_holes(x: dict[str, Any]) -> None:
    x["parts"]["vents"] = {
        "kind": "opening",
        "role": "vent",
        "in": {"part": "box", "face": "floor"},
        "diameter": "2 in",
        "count": 6,
        "pattern": {
            "type": "ring",
            "radius": "10 in",
            "radius_to": "centre",
            "x_centre": "24 in",
            "y_centre": "origin",
            "pitch": {"value": "10 in", "measured": "chord"},
        },
    }


def _climb(x: dict[str, Any]) -> None:
    x["climb"] = "75 percent"
    x["datums"]["mark"] = {
        "axis": "x",
        "is": "a mark along the floor",
        "at": {"from": "origin", "by": {"value": "10 in", "measured": "along-slope"}},
    }


@pytest.mark.parametrize(
    ("change", "path", "meaning"),
    [
        (_a_station, "box.stations.mid.width", (36.0, 36.0, 36.0)),  # a size: less both walls
        (_grate, "fb.grate.width", (12.0, 12.0, 12.0)),  # within its host: the firebox's walls
        (_grate, "fb.grate.length", (18.0, 24.0, None)),  # not stated: the band
        (_span, "arch.stations.s.span", (36.0, 36.0, 36.0)),  # what the roof is over
        (_grate, "fb.grate.bars.pitch", (3.0, 3.0, 3.0)),  # a pitch: clear plus a bar
        (_grate, "fb.grate.bars.gap", (1.0, 1.0, 1.0)),  # a gap: centres less a bar
        (_row_of_holes, "stoke.pattern.pitch", (18.0, 18.0, 18.0)),  # clear plus a hole
        (_ring_of_holes, "vents.pattern.pitch", (10.471976, 10.471976, 10.471976)),  # its arc
        (_climb, "mark.at.by", (8.0, 8.0, 8.0)),  # a distance, levelled by the climb
    ],
)
def test_r3_a2_a_path_to_a_length_means_its_resolved_meaning(
    change: Change, path: str, meaning: tuple[float, float, float | None]
) -> None:
    assert _resolved(change, path) == pytest.approx(meaning)


def test_r3_a2_each_length_s_number_as_written_stays_its_written() -> None:
    assert span(build(_a_station), "box.stations.mid.width.written") == (45.0, 45.0, 45.0)
    assert span(build(_grate), "fb.grate.bars.gap.written") == (2.0, 2.0, 2.0)
    assert span(build(_ring_of_holes), "vents.pattern.pitch.written") == (10.0, 10.0, 10.0)
    # an opening's clear size and a plain thickness are as written, whatever they say
    clear = build(
        lambda x: x["parts"]["stoke"].update(width={"value": "9 in", "faces": "not-stated"})
    )
    assert span(clear, "stoke.width") == (9.0, 9.0, 9.0)
    assert span(build(_grate), "fb.grate.bars.width") == (1.0, 1.0, 1.0)


def test_r3_a2_the_translator_gives_v1_a_grate_s_resolved_sizes_and_its_clear_gap() -> None:
    t = translate(build(_grate))
    assert t.document is not None, t.refused
    grate = t.document["heat"]["fire"]["fireboxes"][0]["grate"]
    inches = {k: float(str(grate[k]).split()[0]) for k in ("width", "length", "gap")}
    assert inches == {"width": 12.0, "length": 21.0, "gap": 1.0}  # its length's band: its middle


def test_r3_a2_a_chimney_section_is_its_inside_at_its_level() -> None:
    def chimney(x: dict[str, Any]) -> None:
        x["parts"]["stack"] = {
            "kind": "chimney",
            "stands": "beside",
            "x_centre": "60 in",
            "y_centre": "origin",
            "z_foot": "floor",
            "z_top": {"from": "floor", "by": "10 ft"},
            "walls": {  # a rectangular chimney's, lined face by face: its width's right and left
                "low": {"faces": ["left", "right"], "z_to": "springline", "layers": [IFB]},
                "high": {
                    "faces": ["left", "right"],
                    "z_from": "springline",
                    "layers": [IFB | {"thickness": "2 in"}],
                },
            },
            "sections": {
                "foot": {"z": "floor", "width": {"value": "18 in", "faces": "outside"}},
                "top": {
                    "z": {"from": "floor", "by": "8 ft"},
                    "width": {"value": "18 in", "faces": "outside"},
                },
            },
        }

    assert _resolved(chimney, "stack.sections.foot.width") == (9.0, 9.0, 9.0)
    assert _resolved(chimney, "stack.sections.top.width") == (14.0, 14.0, 14.0)


def test_r3_a2_a_rule_that_needs_what_isn_t_given_is_not_given_never_filled() -> None:
    def two_chambers(x: dict[str, Any]) -> None:
        _span(x)
        x["parts"]["arch"]["over"] = ["box", "fb"]

    d = build(two_chambers)
    with pytest.raises(
        NotGivenError, match="its host or which way it runs isn't given, so outside"
    ):
        Resolver(d).path("arch.stations.s.span")
    assert span(d, "arch.stations.s.span.written") == (45.0, 45.0, 45.0)
    refused(
        lambda x: (
            two_chambers(x),
            x["parts"]["arch"].update(
                rise={"derive": {"expr": "q / 6", "inputs": {"q": "arch.stations.s.span"}}}
            ),
        ),
        "arch.rise is worked out from a value that isn't given",
    )


# ---- revision 3: no hand-kept lists, every check following from the types --------------------

OLD_SIZE_FIELDS = {
    "Chamber": ("length", "width", "diameter"),
    "Firebox": ("length", "width", "diameter", "width_top"),
    "Opening": ("width", "height", "length", "diameter"),
    "Flue": ("width", "height", "depth", "diameter"),
    "ChimneySection": ("width", "depth", "diameter"),
    "Station": ("width",),
    "RoofStation": ("span",),
    "Grate": ("length", "width"),
}
"""provenance's SIZE_FIELDS, the sizes it asked their faces, kept as test data: the types ask
each still."""

OLD_ADDRESSED: dict[str, tuple[tuple[str, ...], ...]] = {
    "Chamber": (
        ("plan",),
        ("length", "diameter"),
        ("width", "diameter"),
        ("x_from", "x_centre"),
        ("y_centre",),
        ("walls",),
        ("holds",),
    ),
    "Roof": (("form",), ("lining",)),
    "Firebox": (
        ("role",),
        ("lies",),
        ("axis",),
        ("length", "diameter"),
        ("width", "diameter"),
        ("x_from", "x_centre"),
        ("y_centre",),
        ("z_floor", "floor", "grate"),
        ("walls",),
        ("roof",),
    ),
    "Opening": (
        ("role",),
        ("shape",),
        ("count",),
        ("width", "diameter"),
        ("height", "length", "diameter"),
    ),
    "Chimney": (("stands",), ("z_top", "height"), ("sections",)),
    "Flue": (("form",), ("width", "diameter"), ("height", "depth", "diameter")),
    "Damper": (("form",),),
    "Burners": (("type",), ("count",), ("model", "rating"), ("fuel",), ("supply",)),
    "Elements": (("power",), ("supply",)),
    "GasSupply": (("form",),),
    "Wall": (("lining",),),
    "BagWall": (("height", "z_top"), ("thickness",)),
    "Shell": (("finish",),),
    "Moving": (("runs_on",),),
}
"""provenance's ADDRESSED, the fields it asked each kind of part, kept as test data: the schema's
metadata asks each (A3)."""

STOCK = [
    r"taken as the value it is the same as",
    r"the rule'?s constant",
    r"reason isn'?t recorded",
    r"no reason is recorded",
    r"the point the round-1 entry ran on",
    r"^as the (?:part|roof|volume|height|value|chamber|firebox)'?s source$",
    r"^as drawn$",
    r"^as described$",
    r"^one, as drawn$",
    r"^as the volume's source$",
    r"which face of the bars isn'?t stated$",
    r"which point its height locates isn'?t stated$",
    r"which point isn'?t stated$",
    r"which point of the hole the radius reaches isn'?t stated$",
    r"^a chamber the book sets with ware$",
    r"^a wall across the run between chambers$",
]
"""The phrases that stood for a reason without giving one (r1-23), kept as tests, not as a guard
(A1): an assumed value resting on one has no basis, which A1's rule refuses."""

STOCK_WORDS = [
    "taken as the value it is the same as",
    "the rule's constant",
    "its reason isn't recorded",
    "as the part's source",
    "as drawn",
    "which point isn't stated",
    "a wall across the run between chambers",
]


def test_r3_the_hand_kept_lists_are_gone() -> None:
    from kilndesigner.design2 import consistency, provenance

    for name in ("ADDRESSED", "SIZE_FIELDS", "STOCK"):
        assert not hasattr(provenance, name), name
    for name in ("SIZE_FACES", "SIZES", "SECTION_FACES"):
        assert not hasattr(consistency, name), name


def test_r3_every_field_the_old_lists_named_is_asked_by_its_type() -> None:
    """Every field the old lists asked is asked by the schema: each size asked its faces is a
    field whose type takes faces, and each field asked to be addressed is required or addressed in
    the metadata. The types ask more than the lists did."""
    fields = {f"{c}.{n}": a for c, n, a in _length_fields()}
    faced = {k for k, a in fields.items() if (t := values.takes_of(a)) is not None and t.faces}
    old = {f"{c}.{n}" for c, names in OLD_SIZE_FIELDS.items() for n in names}
    assert old <= faced, old - faced
    more = {"Firebox.width_at", "AshPit.width", "Grate.width_at", "Row.pitch", "Bars.gap"}
    assert more <= faced - old
    classes = _classes()
    for cname, groups in OLD_ADDRESSED.items():
        for group in groups:
            infos = [classes[cname].model_fields[f] for f in group]
            asked = [
                i.is_required() or (values.reference_rule(i) or {}).get("reference") == "addressed"
                for i in infos
            ]
            assert any(asked), (cname, group)


def _qualifiers(change: Change) -> list[str]:
    from kilndesigner.design2.sources import qualifier_problems

    return qualifier_problems(build(change))


def _bars(x: dict[str, Any]) -> None:
    x["parts"]["fb"]["grate"] = {
        "z": {"from": "fb.floor", "by": "6 in"},
        "z_face": "top",
        "width": "12 in",
        "bars": {"width": "1 in", "gap": "1 in"},
    }


def _members(x: dict[str, Any]) -> None:
    x["parts"]["stoke"].update(
        count=2,
        pattern={"type": "row", "axis": "y", "first": "-9 in", "pitch": "18 in"},
        members=[{"n": 1, "width": "8 in"}],
    )


def _as_min(x: dict[str, Any]) -> None:
    """MIN as it is: its plain sizes say no faces."""


QUALIFIERS_ASKED: list[tuple[Change, str]] = [
    (_as_min, "box.length: say which faces it runs between (faces, or its ends"),
    (_as_min, "stoke.width: say which faces it runs between (faces;"),
    (_a_station, "box.width: say which faces"),
    (
        lambda x: x["parts"]["box"].update(stations={"mid": {"x": "24 in", "width": "36 in"}}),
        "box.stations.mid.width: say which faces",
    ),
    (_bars, "fb.grate.width: say which faces"),
    (_bars, "fb.grate.bars.gap: say which faces"),
    (_members, "stoke.pattern.pitch: say which faces"),
    (_members, "stoke.members[0].width: say which faces"),
    (
        lambda x: x["parts"]["box"].update(length={"value": "60 in", "ends": {"back": "outer"}}),
        "box.length: name what its front end is measured to (ends)",
    ),
]


@pytest.mark.parametrize(("change", "asked"), QUALIFIERS_ASKED)
def test_r3_reference_mode_asks_each_qualifier_a_value_s_type_takes(
    change: Change, asked: str
) -> None:
    problems = _qualifiers(change)
    assert any(p.startswith(asked) for p in problems), problems


def test_r3_a_size_naming_both_ends_and_a_plain_length_are_asked_nothing_more() -> None:
    def stated(x: dict[str, Any]) -> None:
        x["parts"]["box"]["length"] = {
            "value": "48 in",
            "ends": {"front": "inner", "back": "outer"},
        }
        x["parts"]["box"]["width"] = {"value": "36 in", "faces": "not-stated"}

    problems = _qualifiers(stated)
    assert not any(p.startswith(("box.length", "box.width", "fb.z_floor")) for p in problems)


def test_r3_reference_mode_asks_measured_of_each_length_along_x_by_its_type() -> None:
    from kilndesigner.design2.sources import measured_problems

    said = measured_problems(build(lambda x: x.update(climb="30 percent")))
    for asked in ("box.length", "fb.length", "fb.x_from.by"):  # sizes and a distance along x
        assert any(p.startswith(f"{asked}: the kiln climbs") for p in said), (asked, said)
    for not_asked in ("box.width", "fb.width", "stoke.width", "stoke.z.by"):  # across, or plumb
        assert not any(p.startswith(f"{not_asked}:") for p in said), not_asked


def test_r3_a_pitch_along_an_axis_takes_no_arc_and_a_station_takes_its_field_s_qualifiers() -> None:
    def arc(x: dict[str, Any]) -> None:
        _members(x)
        x["parts"]["stoke"]["pattern"]["pitch"] = {"value": "18 in", "measured": "arc"}

    refused(arc, "measured arc on a pitch: its type takes along-slope, level, not-stated")

    def varying(faces: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            at = {"from": "floor", "by": "6 in"}
            station = {"at": at, "value": {"value": "36 in", "faces": faces}}
            x["parts"]["box"]["width"] = {
                "value": "36 in",
                "faces": "inside",
                "varies": {"along": "z", "stations": {"a": station}},
            }

        return change

    build(varying("inside"))
    refused(varying("clear"), r"box.width.varies.stations.a.value: faces clear on a size")


def test_r3_a3_a_round_opening_is_addressed_by_its_diameter_alone() -> None:
    def round_(x: dict[str, Any]) -> None:
        stoke = x["parts"]["stoke"]
        del stoke["width"], stoke["height"]
        stoke["diameter"] = "9 in"

    assert not any(p.startswith("stoke: address height or length") for p in _a3(round_))
    unsized = _a3(lambda x: x["parts"]["stoke"].pop("height"))
    assert any(p.startswith("stoke: address height or length") for p in unsized), unsized


@pytest.mark.parametrize("phrase", STOCK_WORDS)
def test_r3_a1_a_stock_phrase_is_no_basis_for_an_assumed_value(phrase: str) -> None:
    value = {"value": "48 in", "faces": "inside", "status": "assumed", "reason": phrase}
    problems = reference_problems(reference_min(lambda x: x["parts"]["box"].update(length=value)))
    assert any(p.startswith("box.length is assumed with no basis") for p in problems), problems
    assert any(re.search(p, phrase, flags=re.IGNORECASE) for p in STOCK)  # one of the old phrases


def test_r3_a1_no_prototype_s_prose_is_a_stock_phrase() -> None:
    from kilndesigner.design2.walk import nodes

    found: list[str] = []
    for name in LOADED:
        for node in nodes(load(EXAMPLES / f"{name}.yaml")):
            for field, info in type(node.value).model_fields.items():
                text = getattr(node.value, field, None)
                if not isinstance(text, str) or not values.is_prose(values.field_type(info)):
                    continue
                if any(re.search(p, text.strip(), flags=re.IGNORECASE) for p in STOCK):
                    found.append(f"{name}: {node.path}.{field}: {text!r}")
    assert found == []


# ---- revision 3, A1 in user mode: every value that claims a status is checked ----------------

RULE = {
    "page": "p.9",
    "words": "a box as wide as its shelf",
    "condition": "one shelf across it",
    "meets": "the box holds one shelf across",
    "on": ["box"],
}
BORROWED = {"kiln": "other", "path": "box.width", "value": "36 in", "why": "the same box"}


def _user_width(value: Any) -> list[str]:
    """What A1 finds in user mode on the min design (a user's) with the box's width as given."""
    from kilndesigner.design2.sources import user_problems

    return user_problems(build(lambda x: x["parts"]["box"].update(width=value)))


@pytest.mark.parametrize(
    ("value", "found"),
    [
        ({"value": "36 in", "status": "owner"}, "box.width is the owner's: give the answer"),
        (
            {"value": "36 in", "status": "proposed"},
            "box.width is proposed: give the rule or the run",
        ),
        (
            {"value": "36 in", "status": "assumed", "reason": "about right"},
            "box.width is assumed with no basis",
        ),
        (  # a borrowed value whose link doesn't resolve is no basis
            {"value": "36 in", "status": "assumed", "borrowed": BORROWED},
            "box.width is assumed with no basis",
        ),
        (
            {"value": "36 in", "status": "printed", "page": "p.9"},
            "box.width is printed: give its words",
        ),
        (  # a claiming source's words name nothing that isn't a source of the kiln
            {
                "value": "36 in",
                "status": "assumed",
                "rule": RULE,
                "reason": "as the v1 file had it",
            },
            "box.width.reason names v1 as a source",
        ),
    ],
)
def test_r3_a1_user_mode_checks_every_value_that_claims_a_status(value: Any, found: str) -> None:
    problems = _user_width(value)
    assert any(p.startswith(found) for p in problems), problems


@pytest.mark.parametrize(
    "value",
    [
        "36 in",  # plain: the user's own
        {
            "value": "36 in",
            "status": "owner",
            "owner": {"record": "r", "date": "2026-11-23", "words": "36"},
        },
        {"value": "36 in", "status": "proposed", "run": "the sizing run of 2026-11-23"},
        {"value": "36 in", "status": "proposed", "rule": RULE},
        {"value": "36 in", "status": "assumed", "rule": RULE},
        {"not_given": {"kind": "undecided", "says": "as the v1 file had it, not decided"}},
    ],
)
def test_r3_a1_user_mode_frees_a_plain_value_and_one_with_what_its_status_needs(value: Any) -> None:
    assert _user_width(value) == []


def test_r3_a1_user_mode_runs_when_a_design_is_read_or_written_and_never_refuses_it() -> None:
    proposed = {"value": "36 in", "status": "proposed"}
    d = build(lambda x: x["parts"]["box"].update(width=proposed))
    assert d.problems == ()  # built in code: not yet read or written
    text = write(d)
    assert any(p.startswith("box.width is proposed") for p in d.problems)  # checked as written
    again = parse(text)
    assert any(p.startswith("box.width is proposed") for p in again.problems)  # and as read
    assert parse(write(build())).problems == ()  # plain values are free
    ref = reference_min()
    assert parse(write(ref)).problems == ()  # a reference design's are its reference_problems
    assert any("is the user's (a plain value)" in p for p in reference_problems(ref))


def test_r3_a1_user_mode_a_borrowed_value_resolves_beside_it(tmp_path: Path) -> None:
    borrows = {"value": "36 in", "status": "assumed", "borrowed": BORROWED}
    file = tmp_path / "mine.yaml"
    file.write_text(write(build(lambda x: x["parts"]["box"].update(width=borrows))), "utf-8")
    alone = load(file)
    said = "its link to other doesn't resolve: no such design beside it"
    assert any(said in p for p in alone.problems), alone.problems
    (tmp_path / "other.yaml").write_text(write(build()), "utf-8")
    assert load(file).problems == ()  # beside it, and the same value there


def test_r3_a1_the_owner_s_kiln_s_problems_are_found_as_it_is_read() -> None:
    """The PNW kiln, a user's design: what A1 finds is found as it is read, never refusing it.
    Part C re-entered it from its ledger (final-fixes.md 0b, 2026-11-23): each tool-* block gives
    the tool's run, each assumption its basis, so the 59 the old file had are none; a proposal
    whose run is taken out is found again as the kiln is read."""
    from kilndesigner.design2.sources import user_problems
    from kilndesigner.design2.writer import dump

    d = load(EXAMPLES / "pnw-hybrid-crossdraft.yaml")
    assert d.problems == tuple(user_problems(d)) == ()
    data = design_data(d)
    del data["sources"]["tool-flue"]["run"]
    again = parse(dump(data))
    assert any("is proposed: give the rule or the run" in p for p in again.problems)


# ---- revision 3, the smaller items left open -----------------------------------------------------


def test_r3_c3_15_reference_mode_asks_a_cone_its_series() -> None:
    from kilndesigner.design2.sources import series_problems

    asked = series_problems(build())  # MIN's target is cone "10", its series not said
    assert any(p.startswith("firing.targets.top.cone: say the cone's series") for p in asked)
    assert any("say the cone's series" in p for p in reference_problems(reference_min()))
    for series in ("orton", "seger", "not-stated"):
        cone = {"value": "10", "series": series}
        said = build(lambda x, c=cone: x["firing"]["targets"]["top"].update(cone=c))
        assert series_problems(said) == [], series
    unprinted = build(lambda x: x["firing"]["targets"]["top"].update(cone=UNPRINTED))
    assert series_problems(unprinted) == []  # a cone not given has no series to say


def _sized(sized_for: str, least: str, most: str) -> Change:
    """Gas burners sized for a firing, and the time the user wants, both given."""

    def change(x: dict[str, Any]) -> None:
        x["parts"]["burners"] = {
            "kind": "burners",
            "fires": "box",
            "type": "venturi",
            "count": 2,
            "rating": "60000 BTU/hr",
            "sized_for": sized_for,
        }
        x["firing"]["target_time"] = {"least": least, "most": most}

    return change


def test_r3_a6_sized_for_against_target_time_is_never_refused_and_facts_report_both() -> None:
    """The coordinator's correction (final-fixes.md item 0): the burners' sizing against the time
    the user wants is never refused, and no threshold comes in from a source the design doesn't
    cite (Ward's guide refused a target faster than about 6 h for fast, 14 h for slow). Firing
    speed is adjustable (the owner's rule): Olsen's own fast-fire is cone 10 in 3½ h (p.139).
    Where both are given, facts() reports both, for the engine to compare."""
    for sized_for, least, most in (
        ("fast", "3 h", "4 h"),  # p.139's fast-fire
        ("slow", "8 h", "12 h"),  # the owner's 8–12 h
        ("slow", "1 h", "2 h"),
        ("slow", "14 h", "18 h"),
        ("fast", "6 h", "8 h"),
    ):
        d = build(_sized(sized_for, least, most))  # loads: nothing refuses the pair
        found = {f["what"]: f for f in facts(d)}
        assert found["burners.sized_for"]["value"] == sized_for
        time = found["firing.target_time"]
        assert (time["least"], time["most"]) == (least, most)


def _key(doc: Any, key: str) -> Any:
    """The first value under ``key`` anywhere in a translation's document."""
    if isinstance(doc, dict):
        if key in doc:
            return doc[key]  # pyright: ignore[reportUnknownVariableType]
        for v in doc.values():  # pyright: ignore[reportUnknownVariableType]
            found = _key(v, key)
            if found is not None:
                return found
    return None


def test_r3_a10_the_translator_says_which_face_s_lining_a_firebox_takes() -> None:
    def lined(x: dict[str, Any]) -> None:
        x["parts"]["fb"]["walls"] = {
            "sides": {"faces": ["left", "right"], "layers": [IFB | {"thickness": "3 in"}]},
            "ends": {"faces": ["front", "back"], "layers": [IFB]},
        }

    t = translate(build(lined))
    assert t.document is not None, t.refused
    said = [a for a in t.approximations if a.what == "fb.walls"]
    assert said
    assert "its left face's, on every face" in said[0].v1
    assert "its left face's lining, else its front's; ends left out" in said[0].why
    one = translate(
        build(lambda x: x["parts"]["fb"].update(walls={"all": {"faces": ["all"], "layers": [IFB]}}))
    )
    assert not any(a.what == "fb.walls" for a in one.approximations)  # one lining all round


def test_r3_a10_a_rectangular_chimney_s_sides_come_from_its_per_face_linings() -> None:
    def stack(x: dict[str, Any]) -> None:
        x["parts"]["stack"] = {
            "kind": "chimney",
            "stands": "beside",
            "x_centre": "60 in",
            "y_centre": "origin",
            "z_foot": "floor",
            "z_top": {"from": "floor", "by": "10 ft"},
            "walls": {"sides": {"faces": ["front", "back", "left", "right"], "layers": [IFB]}},
            "sections": {
                "foot": {
                    "z": "floor",
                    "width": {"value": "18 in", "faces": "outside"},
                    "depth": {"value": "13.5 in", "faces": "outside"},
                }
            },
        }

    d = build(stack)
    assert span(d, "stack.sections.foot.width") == (9.0, 9.0, 9.0)  # less its right and left
    assert span(d, "stack.sections.foot.depth") == (4.5, 4.5, 4.5)  # less its front and back
    t = translate(d)
    assert t.document is not None, t.refused
    inside = _key(t.document, "chimney")["inside"]
    assert (inside["width"], inside["depth"]) == ("9 inch", "4.5 inch")
    said = {a.what: a for a in t.approximations}
    assert "face by face" in said["stack.sections.foot (width, depth)"].v1
    assert not any("can't be applied" in a.why for a in t.approximations)


def _b0_9_facts(x: dict[str, Any]) -> None:
    """The facts of a kiln B0.9's scan found with no not-given form, each left not given as the
    book may leave it: a bag wall's and a post's host, the elements' surfaces, a flue's joins, a
    restraint's holds, a shell's covers, a gas supply's fuel, a ledge's face, a sloped firebox
    roof's rising face, an oil drip's fuel, a roof's floor_of, what a moving part moves, a
    setting's chamber and a fuel use's fuel."""
    p = x["parts"]
    p["baffle"] = {
        "kind": "bag-wall",
        "in": _unsaid(candidates=["box", "fb"]),
        "plan": "straight",
        "runs": "across",
        "thickness": "4.5 in",
        "height": "12 in",
    }
    p["pier"] = {"kind": "post", "in": _unsaid(candidates=["box", "fb"])}
    p["heat"] = {"kind": "elements", "in": _unsaid(says="in the walls; which isn't said")}
    p["duct"] = {"kind": "flue", "form": "duct", "joins": _unsaid()}
    p["ties"] = {"kind": "restraint", "holds": _unsaid(), "by": "tie-rods"}
    p["skin"] = {"kind": "shell", "covers": _unsaid(), "finish": "painted"}
    p["tank"] = {"kind": "gas-supply", "form": "tank", "fuel": _unsaid()}
    p["car"] = {"kind": "moving", "form": "car", "moves": _unsaid()}
    p["drips"] = {"kind": "oil-drip", "in": "fb", "fuel": _unsaid()}
    p["upper"] = {"kind": "roof", "over": ["fb"], "form": "floor-above", "floor_of": _unsaid()}
    ledge = {"face": _unsaid(candidates=["left", "right"]), "width": "2 in"}
    p["fb"]["ash_pit"] = {"z_floor": {"from": "fb.floor", "by": "-12 in"}, "ledges": {"l": ledge}}
    p["fb"]["roof"] = {"form": "sloped", "slope": "10 percent", "rises_toward": _unsaid()}
    x["firing"]["settings"] = {"ware": {"chamber": _unsaid(), "says": "shelves of ware"}}
    x["firing"]["fuel"] = {"wood": {"fuel": _unsaid(), "amount": "500 lb"}}


B0_9_FACTS = [
    ("baffle", "in_"),
    ("pier", "in_"),
    ("heat", "in_"),
    ("duct", "joins"),
    ("ties", "holds"),
    ("skin", "covers"),
    ("tank", "fuel"),
    ("car", "moves"),
    ("drips", "fuel"),
    ("upper", "floor_of"),
]


def test_r3_b0_9_every_fact_the_scan_found_takes_not_given() -> None:
    d = build(_b0_9_facts)
    for name, field in B0_9_FACTS:
        assert isinstance(getattr(d.parts[name], field), values.Gap), (name, field)
    fb = d.parts["fb"]
    assert isinstance(fb, parts.Firebox)
    assert fb.ash_pit is not None
    assert fb.ash_pit.ledges is not None
    assert isinstance(fb.ash_pit.ledges["l"].face, values.Gap)
    assert fb.roof is not None
    assert isinstance(fb.roof.rises_toward, values.Gap)
    assert d.firing is not None
    assert d.firing.settings is not None
    assert d.firing.fuel is not None
    assert isinstance(d.firing.settings["ware"].chamber, values.Gap)
    assert isinstance(d.firing.fuel["wood"].fuel, values.Gap)
    assert design_data(parse(write(d))) == design_data(d)
    problems = reference_problems(reference_min(_b0_9_facts))
    asked = ("drips: address fuel", "upper: address floor_of", "fb.roof: address rises_toward")
    assert not [p for p in problems if p.startswith(asked)]
    translate(d)  # it says or refuses; it never fills one

    def nowhere(x: dict[str, Any]) -> None:
        _b0_9_facts(x)
        x["parts"]["pier"]["in"] = _unsaid(candidates=["box", "nowhere"])

    refused(nowhere, "pier.in names 'nowhere', no part")  # a candidate is checked as its kind


STILL_REQUIRED = {
    "a kind": "BagWall.kind Between.type Burners.kind Chamber.kind Chimney.kind Damper.kind "
    "Design.mode Design.schema_version Elements.kind Evenly.type Firebox.kind Flue.kind Fuel.kind "
    "GasSupply.kind Grid.type Loop.type Moving.kind OilDrip.kind Opening.kind Post.kind "
    "Related.how Restraint.kind Ring.type Roof.kind Row.type Shell.kind Wall.kind",
    "a source": "BagWall.source Burners.source Chamber.source Chimney.source Damper.source "
    "Elements.source Firebox.source FireboxRoof.source Flue.source Fuel.source GasSupply.source "
    "Moving.source OilDrip.source Opening.source PartBase.source Post.source Restraint.source "
    "Roof.source RunNote.source Shell.source Springing.source Stretch.source Surface.source "
    "Wall.source",
    "a name or the record's own": "Borrowed.kiln Derivation.expr Design.name DraftReading.id "
    "Follows.design InputIf.equals InputIf.path Member.n OwnerAnswer.date OwnerAnswer.record "
    "PartSet.field Reading.id "
    "Reference.kiln Reference.pages Related.kiln RuleEntry.page",
    "the not-given form itself": "Draft.not_given Gap.not_given Lining.not_given Missing.kind "
    "NotGiven.kind PartSet.member",
    "a record whose values each take not_given": "Chamber.floor Chamber.outline Chamber.walls "
    "Chimney.sections Chimney.walls Design.frame Design.parts Draft.kinds Draft.readings "
    "DraftReading.kinds Elements.supply Firebox.floor Firebox.grate Firebox.roof Firebox.stoking "
    "Firebox.walls Firing.targets Floor.stretches Lining.layers LogEntry.when Mix.ingredients "
    "Roof.cover Roof.linings Roof.profile Roof.springings Varies.stations",
    "what the record is of or along": "Between.of Crossing.roof Datum.axis Evenly.axis Loop.around "
    "Observation.about PartSet.of Row.axis RunNote.about Surface.part Varies.along",
}
"""The fields B0.9's scan still finds forcing a value, each with why it stays required: none holds
a fact of the kiln the book may leave out (each of those takes not_given, the test above)."""


def _forcing() -> set[str]:
    """B0.9's scan (scratch/rev3-b09/forced.py): every field that forces a value, required or
    addressed in reference mode, whose type admits no not_given form."""
    from typing import Union, get_origin

    def admits(t: Any, seen: set[int]) -> bool:
        if id(t) in seen:
            return False
        seen.add(id(t))
        inner = getattr(t, "__value__", None)
        if inner is not None and type(t).__name__ == "TypeAliasType":
            return admits(inner, seen)
        origin = get_origin(t)
        if origin is Annotated:
            return admits(typing_args(t)[0], seen)
        if origin is Union or type(t).__name__ == "UnionType":
            return any(admits(a, seen) for a in typing_args(t))
        if inspect.isclass(t) and issubclass(t, BaseModel):
            return "not_given" in t.model_fields
        meta = getattr(t, "__pydantic_generic_metadata__", None)
        return bool(meta and meta.get("origin") is not None and admits(meta["origin"], seen))

    out: set[str] = set()
    for cname, cls in _classes().items():
        for name, info in cls.model_fields.items():
            rule = values.reference_rule(info) or {}
            if not (info.is_required() or rule.get("reference") == "addressed"):
                continue
            if values.is_prose(values.field_type(info)):
                continue
            if not admits(info.annotation, set()):
                out.add(f"{cname}.{name}")
    return out


def test_r3_b0_9_every_field_still_forcing_a_value_is_one_that_may() -> None:
    reviewed = {f for fields in STILL_REQUIRED.values() for f in fields.split()}
    assert _forcing() == reviewed  # a new forcing field is reviewed here, or takes not_given
    assert len(reviewed) == 110  # from the scan's 119, the facts above taking not_given; R4-1's
    # rules table adds a rule's page (a rule is its page, words and condition), R4-6's run notes
    # the parts a note is about, Revision 5 (R5-7, r4-7) a reference design's note its source,
    # an input's choice (input_if, 2026-11-27) its path and word


def test_r3_a_roof_whose_form_isn_t_given_is_refused_in_its_own_words() -> None:
    t = translate(build(lambda x: x["parts"]["arch"].update(form=UNPRINTED)))
    assert t.refused is not None
    assert "the roof's form isn't given (arch): model.py's roof needs its form" in t.refused
    assert "differ in form" not in t.refused


# ---- revision 3, c3-1: a row's pitch is applied as clear gap or centre to centre --------------


def _exits(faces: str | None, first: str = "-6.75 in") -> Change:
    """Tasmania's floor exits (p.148, Fig 5-72): two 4½ in flue channels, 9 in apart, the 9 in
    the gap between them, so the exits stand at ±6¾ in."""

    def change(x: dict[str, Any]) -> None:
        pitch = {"value": "9 in"} | ({} if faces is None else {"faces": faces})
        x["parts"]["exits"] = {
            "kind": "opening",
            "role": "exit-flue",
            "in": {"part": "box", "face": "floor"},
            "shape": "rectangle",
            "width": "4.5 in",
            "length": "4.5 in",
            "count": 2,
            "x": "6.75 in",
            "pattern": {"type": "row", "axis": "y", "first": first, "pitch": pitch},
        }

    return change


def _pitch(d: Design) -> tuple[float, float, float | None]:
    exits = d.parts["exits"]
    assert isinstance(exits, parts.Opening)
    row = exits.pattern
    assert isinstance(row, parts.Row)
    q = Resolver(d).pitch("exits", row.pitch, "y", "exits.pattern.pitch")
    return _round(q.span().magnitudes("inch"))


def test_r3_c3_1_a_pitch_is_its_clear_gap_or_its_centres_as_declared() -> None:
    assert _pitch(build(_exits("clear"))) == (13.5, 13.5, 13.5)  # the gap and a member
    assert _pitch(build(_exits("centres"))) == (9.0, 9.0, 9.0)
    assert _pitch(build(_exits(None))) == (9.0, 9.0, 9.0)
    lo, hi, point = _pitch(build(_exits("not-stated")))
    assert (lo, hi, point) == (9.0, 13.5, None)  # the band between, no point
    refused(_exits("outside"), "faces outside on a pitch: its type takes centres, clear")


def test_r3_c3_1_tasmania_s_second_exit_stands_at_six_and_three_quarters() -> None:
    t = translate(build(_exits("clear")))
    assert t.document is not None, t.refused
    places = t.document["draft"]["exits"][0]["places"]
    assert [p["across"] for p in places] == ["6.75 inch", "-6.75 inch"]  # not -2.25 in
    assert any(a.what == "exits.pattern.pitch" for a in t.approximations)
    places = translate(build(_exits("centres"))).document["draft"]["exits"][0]["places"]  # type: ignore[index]
    assert [p["across"] for p in places] == ["6.75 inch", "-2.25 inch"]


def test_r3_a4_the_prototypes_borrowed_links_resolve_or_are_counted(tmp_path: Path) -> None:
    """Breda's link to Miravet's floor resolves beside it. A link to a kiln not entered is
    counted, never resolved: Bidai's to Kawaii was, until Part C entered Bidai from its ledger
    (2026-11-23: rows 120 and 178, borrowed from Kawaii, are assumed with no basis, A1 and A4,
    and none of its values borrows now), so a design that borrows from Kawaii stands in for it."""
    from kilndesigner.design2.sources import status_problems

    breda = load(EXAMPLES / "breda-bottle.yaml")  # Miravet's floor, its 13½ in point
    assert not any("readings[0]#miravet" in p for p in status_problems(breda))
    bidai = status_problems(load(EXAMPLES / "bidai.yaml"))
    assert not any("kawaii" in p for p in bidai)  # no link to Kawaii left to count
    folder = _designs(tmp_path, {"borrower": _borrower("box.width", kiln="kawaii")})
    said = _width_problems(load(folder / "borrower.yaml"))  # Kawaii isn't entered yet
    assert any("kawaii doesn't resolve" in p for p in said)


# ---- revision 3, B0.1: readings with none taken, a conflict the record leaves open ------------


def _open_width(taken: str | None = None, question: bool = True) -> Change:
    """The box's width read three ways (a drawing's 34 in, a scale's 36–38 in, a printed 40 in),
    none taken unless ``taken`` names one; a derived value (the firebox's width, half the box's)
    rests on it."""

    def change(x: dict[str, Any]) -> None:
        readings: list[dict[str, Any]] = [
            {"id": "drawn", "value": "34 in", "status": "drawing", "drawn": "the plan's box"},
            {"id": "scaled", "least": "36 in", "most": "38 in", "status": "scaled"},
            {"id": "printed", "value": "40 in", "status": "printed", "page": "p.9"},
        ]
        for r in readings:
            r["taken"] = r["id"] == taken
        x["parts"]["box"]["width"] = {"readings": readings}
        if question:
            x["parts"]["box"]["width"]["question"] = "box-width"
        x["questions"] = {
            "box-width": {
                "ask": "How wide is the box: the plan's 34 in, the scale's 36–38 in, or 40 in?",
                "chooses": [f"box.width#{r['id']}" for r in readings],
            }
        }
        x["parts"]["fb"]["width"] = {"derive": {"expr": "w / 2", "inputs": {"w": "box.width"}}}

    return change


def _box_width(d: Design) -> values.Sourced[Any]:
    box = d.parts["box"]
    assert isinstance(box, parts.Chamber)
    assert box.width is not None
    return box.width


def test_r3_b0_1_readings_may_be_left_with_none_taken_naming_the_question() -> None:
    width = _box_width(build(_open_width()))
    assert width.open
    assert [r.id for r in width.readings or []] == ["drawn", "scaled", "printed"]
    assert len(width.every()) == 3
    assert not _box_width(build(_open_width(taken="scaled"))).open
    refused(_open_width(question=False), "a conflict the record leaves open: name the question")

    def two_taken(x: dict[str, Any]) -> None:
        _open_width()(x)
        for r in x["parts"]["box"]["width"]["readings"][:2]:
            r["taken"] = True

    refused(two_taken, "mark one reading taken .the one the design runs on., or none")


def test_r3_b0_1_the_resolver_and_facts_report_every_reading_of_an_open_conflict() -> None:
    d = build(_open_width())
    r = Resolver(d)
    on_each = r.each(working(_box_width(d), "w"))
    found = {on: _round(q.span().magnitudes("inch")) for on, q in on_each.items()}
    assert found == {
        "w#drawn": (34.0, 34.0, 34.0),
        "w#scaled": (36.0, 38.0, None),
        "w#printed": (40.0, 40.0, 40.0),
    }
    fb = d.parts["fb"]
    assert isinstance(fb, parts.Firebox)
    assert fb.width is not None
    halves = r.each(working(fb.width, "fb.width"))  # a value resting on it: on each reading
    assert {on: _round(q.span().magnitudes("inch"))[2] for on, q in halves.items()} == {
        "box.width#drawn": 17.0,
        "box.width#scaled": None,
        "box.width#printed": 20.0,
    }
    told = {f["what"]: f for f in facts(d)}
    conflict = told["box.width"]
    assert conflict["status"] == "open conflict"
    assert conflict["readings"] == ["drawn", "scaled", "printed"]
    assert conflict["question"] == "box-width"
    assert conflict["rests_on"] == "drawing"  # the weakest of its readings
    assert [told[f"box.width.readings[{i}]"]["taken"] for i in range(3)] == [False] * 3
    assert set(told["fb.width"]["on_readings"]) == set(halves)
    assert "value" not in told["fb.width"]  # never one reading's, never a blend


def test_r3_b0_1_a_reader_that_needs_one_value_refuses_naming_the_open_conflict() -> None:
    d = build(_open_width())
    named = r"open conflict.*drawn, scaled, printed.*box-width"
    for path in ("box.width", "fb.width"):
        with pytest.raises(OpenConflictError, match=named):
            Resolver(d).path(path)
    with pytest.raises(OpenConflictError, match="question box-width"):
        _ = _box_width(d).taken

    def open_form(x: dict[str, Any]) -> None:  # a choice the part itself needs to be read
        x["parts"]["arch"]["form"] = {
            "readings": [{"id": "drawn", "value": "vault"}, {"id": "said", "value": "dome"}],
            "question": "arch-form",
        }
        x["questions"] = {"arch-form": {"ask": "Is the roof a vault or a dome?"}}

    # revision 5 (R5-10): readings with none taken stand on every field, a closed list's choice
    # among them; a reader that needs the one value refuses, naming the conflict
    arch = build(open_form).parts["arch"]
    assert isinstance(arch, parts.Roof)
    with pytest.raises(OpenConflictError, match=r"none of its readings taken .drawn, said"):
        _ = arch.form.taken


def test_r3_b0_1_the_translator_takes_one_reading_and_says_which_and_why() -> None:
    t = translate(build(_open_width()))
    assert t.kiln is not None, t.refused
    said = [a for a in t.approximations if a.what == "box.width"]
    assert len(said) == 1  # once, though the box's width and the firebox's both rest on it
    assert said[0].v1 == "its reading printed"  # printed ranks over scaled over drawn
    assert "question box-width" in said[0].why
    assert "the record still takes none" in said[0].why
    assert "temporary (the owner's rule)" in said[0].why
    assert _box_width(build(_open_width())).open  # the design's record stays open


def test_r3_b0_1_a_place_resting_on_an_open_conflict_is_given_on_each_reading() -> None:
    """final-fixes.md items 10 and 16: reference mode's place check read a place resting on an
    open conflict as not given (a chamber's width read three ways; Singh's trench on its ring
    wall's thickness). It is worked out on each reading, as facts() reports it: given on each, it
    is given."""
    d = reference_min(_open_width())  # the box's width open, the firebox's half of it
    assert [p for p in reference_problems(d) if "its place" in p] == []
    lefts = Resolver(d).each(lambda r: r.face("fb", "left"))
    places = {k.rsplit("#", 1)[1]: _round(q.span().magnitudes("inch")) for k, q in lefts.items()}
    assert places == {
        "drawn": (8.5, 8.5, 8.5),
        "scaled": (9.0, 9.5, None),
        "printed": (10.0, 10.0, 10.0),
    }


def test_r3_b0_1_breda_s_ring_is_settled_and_its_dome_flues_follow_it() -> None:
    """The record settles the 21 exit flues' ring at 73 in (69½–75: conflicts.yaml, breda-bottle,
    settled_by, 2026-11-23), so the 8 dome flues' ring, a share of it (0.50–0.70, dome-share), is
    one band about the settlement's 44 in (ledger row 112), no longer a value on each of three
    readings; the translator takes no reading of an open conflict for the ring."""
    d = load(EXAMPLES / "breda-bottle.yaml")
    r = Resolver(d)
    exits = d.parts["centre-exits"]
    assert isinstance(exits, parts.Opening)
    assert isinstance(exits.pattern, parts.Ring)
    on = r.each(working(exits.pattern.radius, "centre-exits.pattern.radius"))
    assert {k: _round(q.span().magnitudes("inch")) for k, q in on.items()} == {
        "": (34.75, 52.5, 43.8)
    }
    t = translate(d)
    assert not any(a.what == "perimeter-exits.pattern.radius" for a in t.approximations)


# ---- revision 3, B0.7: moments, logs and several firings (c2-24, c2-25, c2-26) ----------------


def _row(at: str, **more: Any) -> dict[str, Any]:
    return {"when": {"at": at}, **more}


def _runs(typical: str | None = "p309", own_cone: str | None = None) -> Change:
    """A fast-fire's firings (pp.139, 143, 309): p.139's 3½ h and p.309's log on its own clock,
    its cone 6 printed down at 7:00 that must be 06 (c2-25), each row sourced."""

    def change(x: dict[str, Any]) -> None:
        cone_6 = {
            "readings": [{"id": "printed", "value": "6"}, {"id": "meant", "value": "06"}],
            "question": "cone-6",
        }
        log = [
            _row("5 min", temperature="190 degC", source={"status": "printed", "page": "p.309"}),
            _row(
                "125 min",
                cones=[{"cone": cone_6, "state": "down", "place": "top", "zone": "box"}],
                sets={"stoke": "50 percent"},
                fuel=[{"fuel": "wood", "count": "3", "unit": "armful"}],
                says="the other firebox started",
            ),
            _row("245 min", cones=[{"cone": {"value": "10", "series": "orton"}, "state": "down"}]),
        ]
        p309: dict[str, Any] = {"says": "the p.309 log, called slow", "time": "285 min", "log": log}
        if own_cone is not None:
            p309["targets"] = {"top": {"zone": "box", "cone": own_cone}}
        x["firing"]["runs"] = {
            "p139": {"says": "cone 10 in 3½ h with a quarter cord", "time": "3.5 hour"},
            "p309": p309,
        }
        if typical is not None:
            x["firing"]["typical"] = typical
        x["questions"] = {"cone-6": {"ask": "Is p.309's cone 6 down at 7:00 a cone 06?"}}

    return change


def _log(d: Design, run: str = "p309") -> list[firing.LogEntry]:
    assert d.firing is not None
    assert d.firing.runs is not None
    return d.firing.runs[run].log or []


def test_r3_b0_7_a_moment_is_at_a_span_is_hours() -> None:
    log = _log(build(_runs()))
    moments = [row.when.at for row in log]
    assert [None if m is None else m.to("minute").magnitude for m in moments] == [5, 125, 245]
    assert all(row.when.hours is None for row in log)
    assert log[0].when.key()[0] == "at"

    def as_span(x: dict[str, Any]) -> None:  # a moment written as a span of no length
        x["firing"]["log"] = [{"when": {"hours": ["65 min", "65 min"]}}]

    refused(as_span, "a moment is at")

    def both(x: dict[str, Any]) -> None:
        x["firing"]["log"] = [{"when": {"hours": ["60 min", "70 min"], "at": "65 min"}}]

    refused(both, "key a state by one of stage, hours, at")


def test_r3_b0_7_a_log_row_holds_cones_by_place_their_state_and_series() -> None:
    row = _log(build(_runs()))[1]
    assert row.cones is not None
    cone = row.cones[0]
    assert (cone.place, cone.zone, cone.state.value if cone.state else None) == (
        "top",
        "box",
        "down",
    )
    readings = {r.id: r.value for r in cone.cone.readings or []}
    assert readings == {"printed": "6", "meant": "06"}  # 6 and 06 stay apart, none taken
    assert values.cone_order("6") != values.cone_order("06")
    assert cone.cone.open
    last = _log(build(_runs()))[2].cones
    assert last is not None
    assert last[0].cone.series == "orton"
    assert row.sets is not None
    assert row.sets["stoke"].value is not None
    assert row.fuel is not None
    assert row.fuel[0].fuel == "wood"
    assert row.says is not None
    assert row.says.value == "the other firebox started"

    def bad_set(x: dict[str, Any]) -> None:
        _runs()(x)
        x["firing"]["runs"]["p309"]["log"][1]["sets"] = {"nope": "50 percent"}

    refused(bad_set, r"firing.runs.p309.log\[1\].sets names 'nope', which isn't a part")

    def bad_zone(x: dict[str, Any]) -> None:
        _runs()(x)
        x["firing"]["runs"]["p309"]["log"][1]["cones"][0]["zone"] = "nope"

    refused(bad_zone, r"firing.runs.p309.log\[1\].cones\[0\].zone names 'nope'")

    def bad_fuel(x: dict[str, Any]) -> None:
        _runs()(x)
        x["firing"]["runs"]["p309"]["log"][1]["fuel"][0]["fuel"] = "stoke"

    refused(bad_fuel, r"log\[1\].fuel\[0\].fuel names 'stoke', a opening; it takes a fuel")


def test_r3_b0_7_a_design_holds_named_firings_with_the_typical_one_named() -> None:
    d = build(_runs())
    assert d.firing is not None
    assert d.firing.runs is not None
    assert set(d.firing.runs) == {"p139", "p309"}
    assert d.firing.typical == "p309"
    refused(_runs(typical="p143"), "typical names 'p143', which isn't one of the runs")

    def other_clock(x: dict[str, Any]) -> None:
        _runs()(x)
        x["firing"]["runs"]["p309"]["log"][0]["when"]["run"] = "p143"

    refused(other_clock, "is on the clock of 'p143', which isn't a recorded firing")

    def own_clock(x: dict[str, Any]) -> None:
        _runs()(x)
        x["firing"]["runs"]["p309"]["log"][0]["when"]["run"] = "p309"

    assert build(own_clock)


def test_r3_b0_7_the_translator_passes_the_typical_firing_and_says_so() -> None:
    t = translate(build(_runs()))
    assert t.kiln is not None, t.refused
    said = {a.what: a for a in t.approximations}
    assert said["firing.runs.p309"].v1 == "v1's firing"
    assert "the typical firing" in said["firing.runs.p309"].why
    assert said["firing.runs.p139"].v1 == "left out"
    assert said["firing.runs.p309.log"].v1 == "left out"
    assert t.document is not None
    assert t.document["firing"]["cone"] == "10"
    t = translate(build(_runs(own_cone="9")))  # the typical firing's own targets are v1's
    assert t.document is not None
    assert t.document["firing"]["cone"] == "9"
    assert "firing.runs.p309.targets.top" in {a.what for a in t.approximations}
    t = translate(build(_runs(typical=None)))
    said = {a.what: a for a in t.approximations}
    assert "none is named typical" in said["firing.runs.p309"].why


# ---- revision 3, B0.8: fuel quantities of their own kind (c2-27, c2-54, c3-17) ------------------


def _fuels(**uses: dict[str, Any]) -> Change:
    def change(x: dict[str, Any]) -> None:
        x["parts"]["coal"] = {"kind": "fuel", "fuel": "coal", "burns_in": ["fb"]}
        x["parts"]["oil"] = {"kind": "fuel", "fuel": "oil", "burns_in": ["fb"]}
        x["firing"]["fuel"] = uses

    return change


QUARTER_CORD = {
    "fuel": "wood",
    "volume": {
        "value": "0.25 cord",
        "status": "printed",
        "page": "p.139",
        "printed": "about a quarter of a cord",
        "approx": True,
    },
}
"""p.139: 'about a quarter of a cord' (c2-27), a stacked volume."""


def test_r3_b0_8_fuel_is_a_mass_a_stacked_or_liquid_volume_or_a_count() -> None:
    d = build(
        _fuels(
            p139=QUARTER_CORD,
            p143={"fuel": "wood", "volume": {"most": "0.25 cord"}},  # less than a quarter cord
            diesel={"fuel": "oil", "volume": {"least": "60 gallon", "most": "75 gallon"}},
            reduction={  # Kato: 10 to 12 shovels of coal every 20 minutes (c2-54)
                "fuel": "coal",
                "count": {"least": 10, "most": 12},
                "unit": "shovelful",
                "unit_mass": "5 lb",  # the conversion: here the user's own
                "per": "stoking",
                "interval": "20 min",
            },
            singh={
                "fuel": "coal",
                "count": 3.5,
                "unit": "shovelful",
                "per": "stoking",
                "each": "firebox",
                "interval": "45 min",
            },
            weighed={"fuel": "wood", "amount": "1800 kg"},
        )
    )
    assert d.firing is not None
    fuel = d.firing.fuel or {}
    volume = fuel["p139"].volume
    assert volume is not None
    assert volume.value is not None
    assert round(volume.value.to("ft**3").magnitude, 6) == 32.0  # a cord is 128 cu ft
    p143 = fuel["p143"].volume
    assert p143 is not None
    assert (p143.least, p143.most is not None) == (None, True)  # an 'up to' band
    count = fuel["reduction"].count
    assert count is not None
    assert (count.least, count.most) == (10.0, 12.0)
    assert fuel["reduction"].unit_mass is not None
    assert fuel["singh"].count is not None
    assert fuel["singh"].count.value == 3.5  # a count may be fractional
    interval = fuel["reduction"].interval
    assert interval is not None
    assert interval.value is not None
    assert interval.value.to("minute").magnitude == 20


def test_r3_b0_8_each_fuel_quantity_is_refused_where_it_isn_t_whole() -> None:
    coal = {"fuel": "coal", "unit": "shovelful"}
    refused(_fuels(none={"fuel": "wood"}), "give the fuel's quantity: a mass")
    refused(_fuels(bare={"fuel": "coal", "count": 3}), "a count says what one is")
    refused(_fuels(conv={"fuel": "coal", "unit_mass": "5 lb"}), "unit_mass converts a count")
    refused(_fuels(s={**coal, "count": 3, "per": "stoking"}), "fuel per stoking says its interval")
    refused(_fuels(i={**coal, "count": 3, "interval": "20 min"}), "interval is fuel per stoking's")
    refused(_fuels(cord={"fuel": "wood", "amount": "0.25 cord"}), "not a mass")
    refused(_fuels(gal={"fuel": "oil", "volume": "60 lb"}), "volume")
    not_said = {
        **coal,
        "count": 3,
        "per": "stoking",
        "interval": {"not_given": {"kind": "not-printed"}},
    }
    assert build(_fuels(s=not_said))  # an interval the book doesn't give is said not given


def test_r3_b0_8_the_translator_says_the_fuel_is_a_check_left_out() -> None:
    t = translate(build(_fuels(p139=QUARTER_CORD)))
    assert t.kiln is not None, t.refused
    said = {a.what: a for a in t.approximations}
    assert said["firing.fuel.p139"].v1 == "left out"
    assert "a check, not an input" in said["firing.fuel.p139"].why


# ---- revision 3, c4-10: a door's head ring, its reveals and its bricking ----------------------


def _layer(thickness: str) -> dict[str, Any]:
    return {"layers": [{"material": "ifb", "library": "ifb-k26", "thickness": thickness}]}


def _door(sized: bool = True, **fields: Any) -> Change:
    """An arched door in the box's front: its own head ring, reveals and bricking, as given."""

    def change(x: dict[str, Any]) -> None:
        door: dict[str, Any] = {
            "kind": "opening",
            "role": "door",
            "in": {"part": "box", "face": "front"},
            "shape": "round-head",
            "closure": "bricked",
        }
        if sized:
            door |= {"width": "24 in", "height": "28 in", "z_point": "foot", "z": "floor"}
        x["parts"]["door"] = door | fields

    return change


def test_r3_c4_10_a_door_s_ring_reveals_and_bricking_are_each_its_own_field() -> None:
    d = build(
        _door(head_ring=_layer("4.5 in"), reveals=_layer("2.5 in"), bricking=_layer("4.5 in"))
    )
    door = d.parts["door"]
    assert isinstance(door, parts.Opening)
    assert (door.head_ring, door.reveals, door.bricking) != (None, None, None)
    assert door.lining is None
    refused(_door(lining=_layer("4.5 in")), "a door's lining is three, each its own field")


def test_r3_c4_10_the_translator_maps_the_head_ring_to_v1_s_door_ring() -> None:
    t = translate(build(_door(head_ring=_layer("4.5 in"), reveals=_layer("2.5 in"))))
    assert t.kiln is not None, t.refused
    assert t.document is not None
    assert t.document["loading"]["opening"]["ring"] == "4.5 inch"
    said = {a.what: a for a in t.approximations}
    assert said["door.head_ring"].v1 == "a 4.5 inch ring"
    assert said["door.reveals"].v1 == "the wall's own lining"
    t = translate(build(_door()))  # no ring given: v1's own, the roof's, said
    assert t.document is not None
    assert "ring" not in t.document["loading"]["opening"]
    said = {a.what: a for a in t.approximations}
    assert said["door.head_ring"].v1 == "v1's default, the roof's ring"


def test_r3_c4_10_the_translator_maps_the_bricking_to_v1_s_door_lining() -> None:
    t = translate(build(_door(sized=False, bricking=_layer("4.5 in"))))  # the whole wall the door
    assert t.kiln is not None, t.refused
    assert t.document is not None
    assert "opening" not in t.document["loading"]
    assert [layer["thickness"] for layer in t.document["lining"]["door"]] == ["4.5 inch"]
    leaf = _door(sized=False, closure="hinged-door", leaf=_layer("3 in"))  # a door leaf's layers
    t = translate(build(leaf))
    assert t.document is not None
    assert [layer["thickness"] for layer in t.document["lining"]["door"]] == ["3 inch"]
    t = translate(build(_door(bricking=_layer("4.5 in"))))  # in part of a wall: the wall's layers
    assert t.kiln is not None, t.refused
    assert t.document is not None
    assert "door" not in t.document["lining"]
    said = {a.what: a for a in t.approximations}
    assert said["door.bricking"].v1 == "the wall's own layers"


def test_r3_c4_10_an_arched_door_reaches_v1_as_its_arch_said_round() -> None:
    """final-fixes.md item 1: an opening's shape arched (the owner's own word for the PNW door's
    head), its profile not given, reaches v1 as an arch, its head ring with it, and the translator
    says v1 takes it as a round head."""
    t = translate(build(_door(shape="arched", head_ring=_layer("4.5 in"))))
    assert t.document is not None, t.refused
    assert t.document["loading"]["opening"]["head"] == "arch"
    assert t.document["loading"]["opening"]["ring"] == "4.5 inch"
    said = {a.what: a for a in t.approximations}
    assert said["door.shape"].v1 == "v1's arch head, round"
    assert said["door.head_ring"].v1 == "a 4.5 inch ring"


def test_r3_c4_10_the_pnw_kiln_s_door_ring_reaches_v1_not_the_roof_s() -> None:
    t = translate(load(EXAMPLES / "pnw-hybrid-crossdraft.yaml"))  # refused for its cylinders
    said = {a.what: a for a in t.approximations}
    assert said["door.head_ring"].v1 == "a 4.5 inch ring"
    assert not any("the roof's ring" in a.v1 for a in t.approximations)


# ---- revision 3, c4-3: a user's castable mixes -------------------------------------------------


HOT_FACE: dict[str, Any] = {
    "name": "Foamed grog and fireclay hot face",
    "ingredients": [
        {"ingredient": "mulcoa-70", "mass": "26 lb", "price": "1.00 USD/lb"},
        {"ingredient": "greenstripe", "mass": "15 lb"},
        {"ingredient": "kyanite", "mass": "4 lb"},
        {"ingredient": "dextrin", "mass": "5 lb"},
    ],
    "water": "12 lb",
    "foam": "55 percent",
}
"""The DIY test kiln's hot face (c4-3): the user's own recipe, so plain values are the user's."""


def _mixes(
    mix: dict[str, Any] = HOT_FACE, key: str = "diy-hot-face", cite: str | None = None
) -> Change:
    def change(x: dict[str, Any]) -> None:
        x["mixes"] = {key: mix}
        hot = {"material": "the hot face mix", "mix": cite or key, "thickness": "2 in"}
        x["parts"]["box"]["walls"]["sides"]["layers"].insert(0, hot)

    return change


def test_r3_c4_3_a_user_s_castable_mixes_are_a_table_its_layers_cite() -> None:
    d = build(_mixes())
    assert set(d.mixes) == {"diy-hot-face"}
    mix = d.mixes["diy-hot-face"]
    assert [i.ingredient.value for i in mix.ingredients] == [
        "mulcoa-70",
        "greenstripe",
        "kyanite",
        "dextrin",
    ]
    assert mix.foam is not None
    assert mix.foam.value is not None
    assert mix.foam.value.to("percent").magnitude == 55
    refused(_mixes(cite="nope"), "cites the mix 'nope', which isn't in mixes")
    refused(_mixes(key="DIY"), "'DIY' isn't a name")

    def both(x: dict[str, Any]) -> None:
        _mixes()(x)
        x["parts"]["box"]["walls"]["sides"]["layers"][0]["library"] = "ifb-k26"

    refused(both, "a library material or with a mix of the design's .mix., not both")


def test_r3_c4_3_the_translator_gives_v1_the_mixes_as_its_castables() -> None:
    measured = {"fired_density": "60 lb/ft**3", "shrinkage": "1.5 percent", "fired_to": "2340 degF"}
    t = translate(build(_mixes({**HOT_FACE, "measured": measured})))
    assert t.kiln is not None, t.refused
    assert t.kiln.castable("diy-hot-face") is not None
    assert t.document is not None
    (cast,) = t.document["castables"]
    assert cast["id"] == "diy-hot-face"
    assert cast["water"] == "12 lb"
    assert cast["foam"] == 55
    assert cast["ingredients"][0] == {
        "ingredient": "mulcoa-70",
        "mass": "26 lb",
        "price": "1 USD/lb",
    }
    assert cast["measured"]["linear_shrinkage"] == 1.5
    walls = t.document["lining"]["walls"]
    assert [w["material"] for w in walls] == ["diy-hot-face", "ifb-k26"]


def test_r3_c4_3_a_mix_v1_can_t_hold_is_left_out_with_its_layers_said() -> None:
    dry = {k: v for k, v in HOT_FACE.items() if k != "water"}
    t = translate(build(_mixes(dry)))
    assert t.kiln is not None, t.refused
    said = {a.what: a for a in t.approximations}
    assert said["mixes.diy-hot-face"].v1 == "left out"
    assert "its water isn't given" in said["mixes.diy-hot-face"].why
    assert t.document is not None
    assert "castables" not in t.document
    assert [w["material"] for w in t.document["lining"]["walls"]] == ["ifb-k26"]
    assert any("its mix, diy-hot-face, can't be given to v1" in a.why for a in t.approximations)


# ---- revision 3, A11: the fact ledgers, and the audit against them ------------------------------


LEDGER_HEAD = "n\tfact\tvalue\tstatus\tsource\tfield\tflag\tnote"


def _cells(
    fact: str,
    value: str,
    status: str = "printed",
    *,
    flag: str = "",
    note: str = "",
    field: str = "none — the field",
) -> tuple[str, ...]:
    """A ledger row's cells after its number; its field names no path unless given (R4-3)."""
    return (fact, value, status, "p.9", field, flag, note)


def _ledger_text(*rows: tuple[str, ...], head: str = LEDGER_HEAD) -> str:
    """A small ledger, its rows numbered from 1."""
    lines = [head, *("\t".join((str(i), *cells)) for i, cells in enumerate(rows, start=1))]
    return "\n".join(lines) + "\n"


@pytest.mark.parametrize(
    ("text", "kind", "least", "most", "band"),
    [
        ("8 ft", "quantity", "8 ft", "8 ft", False),
        ("52..56.5 in", "quantity", "52 in", "56.5 in", True),
        ("..56 in", "quantity", None, "56 in", True),
        ("18.. in", "quantity", "18 in", None, True),
        ("-10..-9.5 in", "quantity", "-10 in", "-9.5 in", True),
        ("1.05 m", "quantity", "1.05 m", "1.05 m", False),
        ("30 deg", "quantity", "30 degree", "30 degree", False),
        ("33 percent", "quantity", "33 percent", "33 percent", False),
        ("2345 degF", "quantity", "2345 degF", "2345 degF", False),
        ("150 ft3", "quantity", "150 ft**3", "150 ft**3", False),
        ("216 in**2", "quantity", "216 in**2", "216 in**2", False),
        ("1.4 in/ft", "quantity", "1.4 in/ft", "1.4 in/ft", False),
        ("8 inH2O", "quantity", "8 inch_H2O", "8 inch_H2O", False),
        ("'5:12'", "ratio", "0.416666666667 dimensionless", "0.416666666667 dimensionless", False),
        ("1:3", "ratio", "0.333333333333 dimensionless", "0.333333333333 dimensionless", False),
        ("2", "count", 2, 2, False),
        ("2..3", "count", 2, 3, True),
        ("..500", "count", None, 500, True),
        ("5 courses", "count", 5, 5, False),
        ("cone-10", "cone", "10", "10", False),
        ("cone-06", "cone", "06", "06", False),
        ("cone-9..cone-10", "cone", "9", "10", True),
        ("10 cone", "cone", "10", "10", False),
        ("9..10 cone", "cone", "9", "10", True),
    ],
)
def test_r3_a11_the_ledger_reader_reads_each_number_of_the_grammar(
    text: str, kind: str, least: Any, most: Any, band: bool
) -> None:
    import pint

    from kilndesigner.design2.ledger import read_value
    from kilndesigner.units import parse_quantity

    v = read_value(text)
    assert v.kind == kind
    assert v.band == band
    for got, want in ((v.least, least), (v.most, most)):
        if isinstance(want, str) and kind in ("quantity", "ratio"):
            q = parse_quantity(want)
            assert isinstance(got, pint.Quantity)
            assert got.check(q.dimensionality)
            assert got.to(q.units).magnitude == pytest.approx(q.magnitude)
        else:
            assert got == want


def test_r3_a11_the_reader_reads_words_texts_and_the_rounding_each_end_prints() -> None:
    from kilndesigner.design2.ledger import read_value

    assert read_value("covered-after-stoking").words == ("covered-after-stoking",)
    assert read_value("chamber.front").kind == "word"  # a part's face (the p3 group's)
    assert read_value("[front, left]").words == ("front", "left")
    assert read_value('"fireclay, dirt and straw"').words == ("fireclay, dirt and straw",)
    assert read_value("not_given").kind == "not_given"
    assert read_value("-").kind == "extra"
    assert read_value("13.3 in").places == (1, 1)
    assert read_value("3.3..3.65 in").places == (1, 2)
    assert read_value("24 in").places == (0, 0)
    assert read_value("5 courses").of == "courses"


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("132000..140000 BTU/gal", ("132000 BTU/gallon", "140000 BTU/gallon")),
        ("18610 BTU/lb", ("18610 BTU/lb", "18610 BTU/lb")),
        ("32 lb/ft³", ("32 lb/ft**3", "32 lb/ft**3")),
        ("5.3 lb/ft3", ("5.3 lb/ft**3", "5.3 lb/ft**3")),
        ("6000 BTU/ft³/hr", ("6000 BTU/ft**3/hr", "6000 BTU/ft**3/hr")),
        ("7000..10000 BTU/ft3/hr", ("7000 BTU/ft**3/hr", "10000 BTU/ft**3/hr")),
    ],
)
def test_r3_the_ledger_reader_reads_a_fuel_s_heating_value_a_density_and_an_input_rate(
    text: str, want: tuple[str, str]
) -> None:
    import pint

    from kilndesigner.design2.ledger import read_value
    from kilndesigner.units import parse_quantity

    v = read_value(text)
    assert v.kind == "quantity"
    for got, expected in zip((v.least, v.most), want, strict=True):
        q = parse_quantity(expected)
        assert isinstance(got, pint.Quantity)
        assert got.to(q.units).magnitude == pytest.approx(q.magnitude)


def test_r3_the_ledger_reader_reads_a_band_of_ratios() -> None:
    import pint

    from kilndesigner.design2.ledger import read_value

    for text in ("'1:3'..'1:2'", "1:3..1:2"):
        v = read_value(text)
        assert (v.kind, v.band) == ("ratio", True)
        assert isinstance(v.least, pint.Quantity)
        assert isinstance(v.most, pint.Quantity)
        assert (v.least.magnitude, v.most.magnitude) == pytest.approx((1 / 3, 0.5))
    one = read_value("..'1:2'")
    assert one.least is None
    assert isinstance(one.most, pint.Quantity)
    with pytest.raises(ValueError, match="the band's least is over its most"):
        read_value("'1:2'..'1:3'")


def test_r3_the_ledger_reader_reads_a_user_s_statuses() -> None:
    from kilndesigner.design2.ledger import parse_ledger

    statuses = ("user", "proposed", "owner", "borrowed")
    rows = [_cells(f"the {s} fact", "3 ft", s) for s in statuses]
    led = parse_ledger(_ledger_text(*rows), "min")
    assert led.problems == ()
    assert tuple(r.known_status for r in led.rows.values()) == statuses


def test_r3_a11_a_borrowed_row_is_cited_by_a_value_assumed_on_what_it_borrows() -> None:
    row = _cells("the box's width", "3 ft", "borrowed")
    lent = {"status": "assumed", "borrowed": BORROWED, "value": "36 in", "ledger": ["min#1"]}
    said = _ledger_said(build(lambda x: x["parts"]["box"].update(width=lent)), row)
    assert not any("the row's status" in s for s in said), said
    ruled = {"status": "assumed", "rule": RULE, "value": "36 in", "ledger": ["min#1"]}
    said = _ledger_said(build(lambda x: x["parts"]["box"].update(width=ruled)), row)
    assert any("the row's status is borrowed, its assumed" in s for s in said), said


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("10.30 pm", "the unit 'pm' isn't one the ledgers' grammar lists"),
        ("2300 F", "the unit 'F' isn't one the ledgers' grammar lists"),
        ("67.5 in²", "the unit 'in²' isn't one the ledgers' grammar lists"),
        ("15,000 cu ft (425 cu m)", "it isn't a value the ledgers' grammar reads"),
        ("Tobe Village, Shikoku", "it isn't a value the ledgers' grammar reads"),
        ("True", "it isn't a value the ledgers' grammar reads"),
        ("sprung_arch", "it isn't a value the ledgers' grammar reads"),
        ("56..52 in", "the band's least is over its most"),
        ("3..2", "the band's least is over its most"),
        ("cone-10..cone-9", "the band's least cone is over its most"),
        ("cone-1234", "'1234' isn't a cone's name"),
        ("'5:0'", "a ratio's run can't be 0"),
        ("2.5 courses", "a count is a whole number"),
        (".. in", "a band gives its least, its most or both"),
        ("", "the value is empty"),
    ],
)
def test_r3_a11_the_reader_says_why_it_can_t_read_a_value_and_never_guesses(
    text: str, why: str
) -> None:
    from kilndesigner.design2.ledger import read_value

    with pytest.raises(ValueError, match=why):
        read_value(text)


def test_r3_a11_a_row_the_reader_can_t_read_is_reported_and_kept_with_no_value() -> None:
    from kilndesigner.design2.ledger import parse_ledger

    text = _ledger_text(
        _cells("a width", "3 ft"),
        _cells("a time", "10.30 pm"),
        _cells("a guess", "4 in", "guessed"),
        _cells("a contradiction", "4 in", "not_given"),
        _cells("a flag", "4 in", flag="bent"),
    )
    text += "6\ttoo few\tcells\n"
    text += "N7\tan unnumbered row\t4 in\tprinted\tp.9\tthe field\t\t\n"
    led = parse_ledger(text, "min")
    assert sorted(led.rows) == [1, 2, 3, 4, 5]
    assert led.rows[1].value is not None
    assert led.rows[1].unread is None
    assert led.rows[2].value is None
    assert "the unit 'pm'" in (led.rows[2].unread or "")
    assert led.rows[3].known_status is None
    assert led.rows[4].value is None  # its status says not given, its value doesn't
    assert led.rows[5].flags == ("bent",)
    said = "\n".join(led.problems)
    for words in (
        "row 2: its value '10.30 pm' can't be read",
        "row 3: its status 'guessed' isn't one the record knows",
        "row 4: its status is not_given, but its value '4 in'",
        "row 5: its flag bent isn't one of",
        "line 7: 3 cells, not the header's 8",
        "line 8: its number 'N7' isn't a row's number",
    ):
        assert words in said, words


def test_r3_a11_a_row_number_given_twice_can_t_be_cited() -> None:
    from kilndesigner.design2.ledger import parse_ledger

    text = _ledger_text(_cells("a", "3 ft"), _cells("b", "4 ft"), _cells("c", "5 ft"))
    text += "1\ta again\t6 ft\tprinted\tp.9\tthe field\t\t\n"
    led = parse_ledger(text, "min")
    assert sorted(led.rows) == [2, 3]
    assert any("row 1: its number is given twice" in p for p in led.problems)


def test_r4_a_ledger_has_eight_columns_every_group_s() -> None:
    """r3-15: the prototype groups' stale prototype and match columns are dropped (the audit
    compares each row by its path); the reader takes the eight columns, every group's, and a
    header with the old two is no ledger's."""
    from kilndesigner.design2.ledger import COLUMNS, LedgerError, parse_ledger

    assert len(COLUMNS) == 8
    led = parse_ledger(_ledger_text(_cells("a width", "3 ft")), "min")
    assert led.rows[1].fact == "a width"
    old = "\t".join([*COLUMNS[:7], "prototype", "match", "note"])
    with pytest.raises(LedgerError, match="not a ledger's"):
        parse_ledger(
            old + "\n1\ta width\t3 ft\tprinted\tp.9\tbox.width\t\tbox.width\tagree\t\n", "x"
        )
    with pytest.raises(LedgerError, match="not a ledger's"):
        parse_ledger("kiln\tfacts\tcarried\n", "counts")


def test_r3_a11_a_kiln_s_ledger_is_found_in_its_group_in_the_record_s_folder(
    tmp_path: Path,
) -> None:
    from kilndesigner.design2.ledger import LedgerError, find_ledger

    one = tmp_path / "ledgers" / "p9" / "min.tsv"
    one.parent.mkdir(parents=True)
    one.write_text(_ledger_text(_cells("a width", "3 ft")), encoding="utf-8")
    assert find_ledger(tmp_path, "min") == one
    assert find_ledger(tmp_path / "ledgers", "min") == one
    assert find_ledger(tmp_path, "other") is None
    two = tmp_path / "ledgers" / "c9" / "min.tsv"
    two.parent.mkdir()
    two.write_text(_ledger_text(_cells("a width", "3 ft")), encoding="utf-8")
    with pytest.raises(LedgerError, match="c9 and p9"):
        find_ledger(tmp_path, "min")


def _cite(rows: Any, value: str = "36 in", status: str = "printed") -> Change:
    """box.width, its source citing the ledger's rows."""
    return lambda x: x["parts"]["box"].update(
        width={"value": value, "status": status, "page": "p.9", "printed": "3'", "ledger": rows}
    )


def test_r3_a11_a_source_cites_ledger_rows_by_kiln_and_number() -> None:
    d = build(_cite(["min#1", "min#12"]))
    assert _box_width(d).ledger == ["min#1", "min#12"]
    for bad in (["min 1"], ["#1"], ["min#0"], ["Min#1"], ["min#01"], ["min#1a"], []):
        refused(_cite(bad), "ledger")
    refused(_cite(["min#1", "min#1"]), "cites the ledger's min#1 twice")
    again = parse(write(d))
    assert _box_width(again).ledger == ["min#1", "min#12"]
    assert write(again) == write(d)


def test_r3_a11_a_value_not_given_cites_its_row_with_no_status_of_its_own() -> None:
    d = build(
        lambda x: x["parts"]["box"].update(
            width={"not_given": {"kind": "not-printed"}, "ledger": ["min#3"]}
        )
    )
    assert _box_width(d).ledger == ["min#3"]
    refused(
        lambda x: x["parts"]["box"].update(width={"value": "36 in", "ledger": ["min#3"]}),
        "ledger say where a value comes from: give its status too",
    )


def test_r3_a11_extras_and_the_v1_design_s_values_aren_t_facts_to_cite() -> None:
    from kilndesigner.design2.ledger import COLUMNS, parse_ledger

    rows = [
        ("a fact", "3 ft", "printed", ""),
        ("the p2 group's extra", "-", "none", "source"),
        ("the p1 group's extra, its match column dropped", "2 ft", "none", "source"),
        ("the v1 design's alone", "0 in", "v1-only", "source"),
    ]
    lines = [
        f"{i}\t{fact}\t{value}\t{status}\tp.9\tf\t{flag}\t"
        for i, (fact, value, status, flag) in enumerate(rows, start=1)
    ]
    led = parse_ledger("\n".join(["\t".join(COLUMNS), *lines]), "min")
    assert [r.is_fact for r in led.rows.values()] == [True, False, False, False]
    assert [r.extra for r in led.rows.values()] == [False, True, True, False]


# ---- the audit against the ledger (A11) ---------------------------------------------------------


def _record(*rows: tuple[str, ...], kiln: str = "min", **ledgers: str) -> Any:
    """A record holding one small ledger for the kiln (and any other kilns' ledgers, by text)."""
    from kilndesigner.design2.audit import Record
    from kilndesigner.design2.ledger import parse_ledger

    found = {kiln: parse_ledger(_ledger_text(*rows), kiln)}
    found |= {k: parse_ledger(text, k) for k, text in ledgers.items()}
    return Record(ledgers=found)


def _ledger_said(d: Design, *rows: tuple[str, ...]) -> list[str]:
    """What the audit says of a design against a small ledger, each as 'level path: says'."""
    from kilndesigner.design2.audit import ledger_problems

    return [f"{p.level} {p.path}: {p.says}" for p in ledger_problems(d, _record(*rows))]


def _width(rows: list[str] | None = None, status: str = "printed", **value: Any) -> Change:
    """box.width as a sourced value, citing the ledger's rows."""
    fields: dict[str, Any] = {"status": status, "page": "p.9", "printed": "3'", **value}
    if rows is not None:
        fields["ledger"] = rows
    return lambda x: x["parts"]["box"].update(width=fields)


def test_r3_a11_the_audit_asks_every_row_of_the_kiln_s_ledger_to_be_cited() -> None:
    rows = (
        _cells("the box's width", "3 ft"),
        _cells("the box's length", "4 ft"),
        _cells("a value of the v1 design's alone", "2 ft", "v1-only"),
        _cells("an extra", "-", "none"),
    )
    assert _ledger_said(reference_min(_cite(["min#1"])), *rows) == [
        "error min#2: not cited: the box's length (4 ft, printed)"
    ]
    assert len(_ledger_said(reference_min(), *rows)) == 2
    from kilndesigner.design2.audit import Record, ledger_problems

    assert [p.says for p in ledger_problems(reference_min(), Record())] == [
        "the record holds no ledger for min"
    ]


@pytest.mark.parametrize(
    ("row", "value", "level"),
    [
        ("3 ft", {"value": "36 in"}, None),
        ("91.44 cm", {"value": "36 in"}, None),
        ("36.1 in", {"value": "36 in"}, None),  # within 0.5 % of it
        ("36.2 in", {"value": "36 in"}, "error"),  # past its rounding and the 0.5 %
        ("37 in", {"value": "36 in"}, "error"),
        ("35..37 in", {"value": "36 in"}, "error"),  # a band holding the point isn't the point
        ("..36 in", {"value": "36 in"}, "error"),  # an overlap is an error, not a check (R5-4)
        ("13.3 in", {"value": "13.34 in"}, None),  # rounded to the row's last place
        ("13 in", {"value": "13.34 in"}, "error"),  # a whole number read as printed
        ("18.8..19.1 in", {"least": "18.81 in", "most": "19.14 in"}, None),
        ("21.9..22.4 in", {"least": "21.75 in", "most": "22.33 in"}, "error"),
        ("23..24 in", {"least": "21.75 in", "most": "22.33 in"}, "error"),
        ("18.. in", {"least": "18 in"}, None),
        ("18.. in", {"least": "18 in", "most": "20 in"}, "error"),  # an end left out only by both
        ("18..20 in", {"least": "18 in"}, "error"),
    ],
)
def test_r3_a11_a_citing_value_equals_its_row_units_converted_bands_as_intervals(
    row: str, value: dict[str, Any], level: str | None
) -> None:
    said = _ledger_said(build(_width(["min#1"], **value)), _cells("the box's width", row))
    assert [s.split(" ")[0] for s in said] == ([level] if level else [])
    if level:
        assert said[0].startswith(f"{level} box.width: cites min#1 (the box's width): the row ")


def test_r3_a11_a_value_is_said_in_its_row_s_unit() -> None:
    said = _ledger_said(build(_cite(["min#1"], value="40 in")), _cells("the box's width", "3 ft"))
    assert said == [
        "error box.width: cites min#1 (the box's width): the row gives 3 ft; the value is "
        "3.33333 ft"
    ]


def test_r3_a11_a_pitch_s_sign_is_its_direction_so_a_row_giving_its_size_agrees() -> None:
    def cited(x: dict[str, Any]) -> None:
        _exits("centres", first="4.5 in")(x)
        x["parts"]["exits"]["pattern"]["pitch"] = {
            "value": "-9 in",
            "faces": "centres",
            "status": "printed",
            "page": "p.9",
            "printed": '9"',
            "ledger": ["min#1"],
        }

    d = build(cited)
    assert _ledger_said(d, _cells("the exits apart", "9 in")) == []
    assert _ledger_said(d, _cells("the exits apart", "-9 in")) == []
    assert _ledger_said(d, _cells("the exits apart", "10 in")) == [
        "error exits.pattern.pitch: cites min#1 (the exits apart): the row gives 10 in; the value "
        "is -9 in"
    ]


def test_r3_a11_a_derived_value_is_worked_out_and_a_same_as_followed() -> None:
    def rise(rows: list[str]) -> Change:
        derive = {"expr": "w / 6", "inputs": {"w": "box.width"}}
        return lambda x: x["parts"]["arch"].update(rise={"derive": derive, "ledger": rows})

    assert _ledger_said(build(rise(["min#1"])), _cells("the rise", "6 in", "derived")) == []
    said = _ledger_said(build(rise(["min#1"])), _cells("the rise", "7 in", "derived"))
    assert said == [
        "error arch.rise: cites min#1 (the rise): the row gives 7 in; it works out 6 in"
    ]
    copied = {"same_as": "box.length", "status": "assumed", "ledger": ["min#1"]}
    d = build(lambda x: x["parts"]["box"].update(width=copied))
    assert _ledger_said(d, _cells("the width, as the length", "4 ft", "assumed")) == []


def test_r3_a11_the_statuses_agree() -> None:
    d = build(_width(["min#1"], status="scaled", value="36 in", figure="Fig 1-1"))
    assert _ledger_said(d, _cells("the box's width", "3 ft")) == [
        "error box.width: cites min#1 (the box's width): the row's status is printed, its scaled"
    ]
    unsaid = {"not_given": {"kind": "not-printed"}, "ledger": ["min#1"]}
    gone = build(lambda x: x["parts"]["box"].update(width=unsaid))
    assert _ledger_said(gone, _cells("the box's width", "not_given", "not_given")) == []
    assert _ledger_said(gone, _cells("the box's width", "3 ft", "assumed-no-basis")) == []
    assert _ledger_said(gone, _cells("the box's width", "3 ft")) == [
        "error box.width: cites min#1 (the box's width): the row gives 3 ft; the value is not "
        "given",
        "error box.width: cites min#1 (the box's width): the row's status is printed, its "
        "not_given",
    ]
    rule = {"words": "a rule", "condition": "met", "meets": "met as stated"}
    taken = build(_width(["min#1"], status="assumed", value="36 in", rule=rule))
    assert _ledger_said(taken, _cells("the box's width", "3 ft", "assumed-no-basis")) == [
        "error box.width: cites min#1 (the box's width): the row's status is assumed-no-basis, "
        "its assumed"
    ]


@pytest.mark.parametrize(
    ("row", "climb", "level"),
    [
        ("33 percent", "33 percent", None),
        ("18.26 deg", "33 percent", None),  # an angle on a ratio's field, by its tangent
        ("'33:100'", "33 percent", None),
        ("30 deg", "33 percent", "error"),
        ("8 ft", "33 percent", "error"),
    ],
)
def test_r3_a11_a_row_is_read_as_its_citing_field_reads_its_kind(
    row: str, climb: str, level: str | None
) -> None:
    source = {"value": climb, "status": "printed", "page": "p.9", "printed": "SLOPE 33%"}
    d = build(lambda x: x.update(climb={**source, "ledger": ["min#1"]}))
    said = _ledger_said(d, _cells("the climb", row))
    assert [s.split(" ")[0] for s in said] == ([level] if level else [])
    if row == "8 ft":
        assert "isn't a value its field takes (a ratio)" in said[0]


def test_r3_a11_words_and_cones_are_the_row_s() -> None:
    form = {"value": "vault", "status": "drawing", "page": "p.9", "figure": "Fig 1-1"}
    d = build(lambda x: x["parts"]["arch"].update(form={**form, "ledger": ["min#1"]}))
    assert _ledger_said(d, _cells("the roof's form", "vault", "drawing")) == []
    assert _ledger_said(d, _cells("the roof's form", "dome", "drawing")) == [
        "error arch.form: cites min#1 (the roof's form): the row gives dome; the value is vault"
    ]
    cone = {"value": "10", "status": "printed", "page": "p.9", "printed": "cone 10"}
    c = build(lambda x: x["firing"]["targets"]["top"].update(cone={**cone, "ledger": ["min#1"]}))
    for row, level in (("cone-10", None), ("10 cone", None), ("cone-9", "error")):
        said = _ledger_said(c, _cells("the cone", row))
        assert [s.split(" ")[0] for s in said] == ([level] if level else []), row
    said = _ledger_said(c, _cells("the cone", "cone-9..cone-10"))
    assert said[0].startswith("error"), said  # a cone in the band isn't the band (R5-4)
    assert "it overlaps the row, but isn't the same within the row's rounding" in said[0]


def _sill(by: Any) -> Change:
    """A datum 10 in under the springline (30 in over the floor), its distance citing rows."""

    def change(x: dict[str, Any]) -> None:
        x["datums"]["sill"] = {
            "axis": "z",
            "is": "the sill",
            "at": {"from": "springline", "by": by},
        }

    return change


def test_r3_a11_a_position_s_distance_agrees_in_either_sign_and_by_its_place() -> None:
    by = {"value": "-10 in", "status": "drawing", "page": "p.9", "figure": "Fig 1-1"}
    d = build(_sill({**by, "ledger": ["min#1"]}))
    for row in ("-10 in", "10 in", "20 in"):  # its distance, its size, its place over the floor
        assert _ledger_said(d, _cells("the sill", row, "drawing")) == [], row
    said = _ledger_said(d, _cells("the sill", "15 in", "drawing"))
    assert said == [  # by the springline's floor too, the distances added (R5-4)
        "error sill.at.by: cites min#1 (the sill): the row gives 15 in; its distance from "
        "springline is -10 in; its distance from floor is 20 in; its place in the frame is 20 in"
    ]
    up = build(_sill({**by, "value": "10 in", "ledger": ["min#1"]}))
    assert _ledger_said(up, _cells("the sill", "-10 in", "drawing"))[0].startswith("error")


def test_r3_a11_a_reading_of_a_distance_has_its_own_datum_s_place() -> None:
    src = {"status": "drawing", "page": "p.9", "figure": "Fig 1-1"}
    readings = [
        {**src, "id": "a", "value": "-10 in", "taken": True, "ledger": ["min#1"]},
        {**src, "id": "b", "value": "5 in", "from": "floor", "ledger": ["min#2"]},
    ]
    d = build(_sill({"readings": readings}))
    rows = (
        _cells("the sill, reading a", "20 in", "drawing"),
        _cells("reading b", "5 in", "drawing"),
    )
    assert _ledger_said(d, *rows) == []
    said = _ledger_said(d, rows[0], _cells("reading b", "25 in", "drawing"))
    assert said == [
        "error sill.at.by#b: cites min#2 (reading b): the row gives 25 in; its distance from "
        "floor is 5 in; its place in the frame is 5 in"
    ]


def test_r3_a11_a_position_s_and_a_datum_s_own_source_are_compared_by_their_place() -> None:
    def centred(rows: list[str]) -> Change:
        drawn = {"status": "drawing", "page": "p.9", "figure": "Fig 1-1", "ledger": rows}

        def change(x: dict[str, Any]) -> None:
            x["parts"]["fb"]["y_centre"] = {"from": "origin", "source": drawn}
            x["datums"]["springline"]["source"] = {**drawn, "ledger": ["min#2"]}

        return change

    d = build(centred(["min#1"]))
    rows = (
        _cells("on the centre line", "0 in", "drawing"),
        _cells("springline", "30 in", "drawing"),
    )
    assert _ledger_said(d, *rows) == []
    said = _ledger_said(d, _cells("on the centre line", "3 in", "drawing"), rows[1])
    assert said == [
        "error fb.y_centre.source: cites min#1 (on the centre line): the row gives 3 in; its "
        "distance from origin is 0 in; its place in the frame is 0 in"
    ]


def test_r3_a11_a_citation_that_doesn_t_resolve_is_refused() -> None:
    def said(rows: list[str], *cells: tuple[str, ...], **ledgers: str) -> list[str]:
        from kilndesigner.design2.audit import ledger_problems

        problems = ledger_problems(build(_cite(rows)), _record(*cells, **ledgers))
        return [p.says for p in problems if p.path == "box.width"]

    width = _cells("the box's width", "3 ft")
    assert said(["other#1"], width) == ["cites other#1: the record holds no ledger for other"]
    assert said(["min#9"], width) == ["cites min#9, which isn't a row of the ledger"]
    assert said(["min#1"], _cells("the box's width", "10.30 pm")) == [
        "cites min#1, a row the reader can't read: its value '10.30 pm' can't be read: the unit "
        "'pm' isn't one the ledgers' grammar lists; compare it by hand"
    ]
    assert said(["min#1"], _cells("an extra", "-", "none")) == [
        "cites min#1, an extra: a prototype value no row of the record supports"
    ]
    other = _ledger_text(_cells("its width", "3 ft"))
    assert said(["min#1", "other#1"], width, other=other) == []


def test_r3_a11_a_shared_source_block_cites_no_row() -> None:
    """A block of the sources table is shared by the values that cite it, so a ledger row cited
    on one is refused when the design is read, a variant's too, not left to the audit (the
    owner's ruling): each value citing the block cites its own row, its status the block's."""

    def block(**more: Any) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["sources"] = {"p9": {"status": "printed", "page": "p.9"} | more}
            x["parts"]["box"]["width"] = {"src": "p9", "printed": "3'", "value": "36 in"}

        return change

    said = "a block of the sources table, which values share: a row is one fact, cited on its value"
    refused(block(ledger=["min#1"]), f"sources.p9 cites min#1 on {said}")
    refused(block(ledger=["min#1", "min#2"]), f"sources.p9 cites min#1, min#2 on {said}")

    def on_the_value(x: dict[str, Any]) -> None:
        block()(x)
        x["parts"]["box"]["width"]["ledger"] = ["min#1"]

    assert _ledger_said(build(on_the_value), _cells("the box's width", "3 ft")) == []

    def in_a_variant(x: dict[str, Any]) -> None:
        on_the_value(x)
        x["variants"] = {
            "cited": {"says": "the block cites it", "set": {"sources.p9.ledger": ["min#1"]}}
        }

    refused(in_a_variant, f"(?s)the variant cited doesn't hold: .*sources.p9 cites min#1 on {said}")


def test_r3_a11_a_not_modelled_entry_and_a_gap_cite_their_rows() -> None:
    def left_out(gap_row: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            source = {"status": "printed", "page": "p.9", "ledger": ["min#1"]}
            x["not_modelled"] = [{"fact": "the bricks' maker", "why": "no field", "source": source}]
            drawn = {"status": "drawing", "page": "p.9", "figure": "Fig 1-1", "ledger": [gap_row]}
            x["gaps"] = [{"what": "spy holes", "kind": "none-drawn", "source": drawn}]

        return change

    rows = (
        _cells("the bricks' maker", '"Smithfield"'),
        _cells("spy holes", "not_given", "not_given"),
    )
    assert _ledger_said(build(left_out("min#2")), *rows) == []
    said = _ledger_said(build(left_out("min#2")), rows[0], _cells("spy holes", "2", "drawing"))
    assert said == [
        "check gaps[0].source: cites min#2 (spy holes): the row gives 2; the gap's part isn't"
    ]


def test_r3_a11_a_copy_s_inherited_citation_is_its_base_s_checked_once() -> None:
    def copied(x: dict[str, Any]) -> None:
        x["parts"]["stoke"]["width"] = {
            "value": "9 in",
            "status": "printed",
            "page": "p.9",
            "printed": '9"',
            "ledger": ["min#1"],
        }
        x["parts"]["stoke-2"] = {
            "kind": "opening",
            "like": "stoke",
            "z": {"from": "floor", "by": "-3 in"},
        }

    said = _ledger_said(build(copied), _cells("the stoke holes' width", "10 in"))
    assert said == [
        "error stoke.width: cites min#1 (the stoke holes' width): the row gives 10 in; the value "
        "is 9 in"
    ]


def test_r3_a11_a_variant_s_own_values_cite_rows_checked_in_the_variant() -> None:
    def variant(x: dict[str, Any]) -> None:
        wider = {
            "value": "40 in",
            "status": "printed",
            "page": "p.9",
            "printed": '40"',
            "ledger": ["min#2"],
        }
        x["variants"] = {"wider": {"says": "the text's width", "set": {"box.width": wider}}}

    rows = (_cells("the box's width", "3 ft"), _cells("the text's width", "40 in"))
    d = build(_both(_cite(["min#1"]), variant))
    assert _ledger_said(d, *rows) == []
    said = _ledger_said(d, rows[0], _cells("the text's width", "41 in"))
    assert said == [
        "error variant wider: box.width: cites min#2 (the text's width): the row gives 41 in; the "
        "value is 40 in"
    ]


def test_r3_a11_a_value_with_readings_cites_its_rows_on_each_reading() -> None:
    src = {"status": "printed", "page": "p.9", "printed": "3'"}
    readings = [
        {**src, "id": "a", "value": "36 in", "taken": True, "ledger": ["min#1"]},
        {**src, "id": "b", "value": "40 in", "ledger": ["min#2"]},
    ]
    d = build(lambda x: x["parts"]["box"].update(width={"readings": readings}))
    rows = (_cells("the width, reading a", "36 in"), _cells("the width, reading b", "40 in"))
    assert _ledger_said(d, *rows) == []
    held = {"readings": readings, "status": "printed", "ledger": ["min#1"]}
    on = build(lambda x: x["parts"]["box"].update(width=held))
    assert _ledger_said(on, *rows) == [
        "check box.width: cites min#1 (the width, reading a), a value with readings: cite each "
        "reading's row on the reading (a fact read two ways is two rows)"
    ]


def test_r3_a11_owner_and_also_findings_are_asked_to_be_cited() -> None:
    from kilndesigner.design2.audit import Record, audit

    def finding(kiln: str, state: str, also: Any = None) -> dict[str, Any]:
        return {"kiln": kiln, "state": state, "also": also, "fix": f"{kiln}'s fix"}

    record = Record(
        decisions={
            "g9-1": finding("min", "owner"),
            "g9-2": finding("other", "accept", ["min"]),
            "g9-3": finding("other", "accept", [{"file": "x.md", "paths": ["min.width"]}]),
            "g9-4": finding("other", "accept"),
            "g9-5": finding("min", "drop"),
            "g9-6": finding("other", "accept", ["min-two"]),
        }
    )
    asked = {p.says.split(" ")[0] for p in audit(build(), record) if p.path == "(not cited)"}
    assert asked == {"g9-1", "g9-2"}
    filed = [p.says for p in audit(build(), record) if p.says.startswith("g9-2")]
    assert filed == ["g9-2 (accept, filed on other with this kiln in its also): other's fix"]

    def cites(*fids: str) -> Change:
        return _width(None, value="36 in", findings=list(fids))

    said = [p.says for p in audit(build(cites("g9-2", "g9-4", "g9-6")), record)]
    assert "cites g9-2, a finding on other" not in said
    assert "cites g9-4, a finding on other" in said
    assert "cites g9-6, a finding on other" in said  # 'min' isn't 'min-two'


def test_r3_a11_the_audit_reads_the_tracked_record_s_folder(tmp_path: Path) -> None:
    from kilndesigner.design2.audit import audit, load_record

    (tmp_path / "record").mkdir()
    (tmp_path / "record" / "decisions.yaml").write_text(
        "decisions:\n- {id: g9-1, kiln: min, state: accept, fix: the fix}\n", encoding="utf-8"
    )
    ledger = tmp_path / "ledgers" / "p9" / "min.tsv"
    ledger.parent.mkdir(parents=True)
    ledger.write_text(_ledger_text(_cells("the box's length", "4 ft")), encoding="utf-8")
    said = {(p.path, p.says) for p in audit(reference_min(), load_record(tmp_path))}
    assert ("(not cited)", "g9-1 (accept): the fix") in said
    assert ("min#1", "not cited: the box's length (4 ft, printed)") in said


# ---- the final fixes (scratch/review-1118/phase3/final-fixes.md) --------------------------------


SETTLED = {
    "kiln": "min",
    "findings": ["g9-1"],
    "value": "the box's width",
    "settled_by": "a further blind reading",
}
OPEN = {k: v for k, v in SETTLED.items() if k != "settled_by"}


def _conflict_said(d: Design, *conflicts: dict[str, Any]) -> list[str]:
    """What the audit's conflict check says of a design against a record of these conflicts."""
    from kilndesigner.design2.audit import Record, conflict_problems

    record = Record(conflicts=list(conflicts))
    return [f"{p.path}: {p.says}" for p in conflict_problems(d, record, "min")]


def _read_two_ways(*, taken: bool, asked: list[str] | None = None) -> Change:
    """box.width read two ways, each citing g9-1, the first taken or none; and, where ``asked``,
    a question citing those findings."""
    src = {"status": "printed", "page": "p.9", "printed": "3'", "findings": ["g9-1"]}
    readings = [
        {**src, "id": "a", "value": "36 in", "taken": taken},
        {**src, "id": "b", "value": "40 in"},
    ]

    def change(x: dict[str, Any]) -> None:
        width: dict[str, Any] = {"readings": readings}
        if asked is not None:
            x["questions"] = {"q": {"ask": "Which width?", "findings": asked}}
            if not taken:
                width["question"] = "q"
        x["parts"]["box"]["width"] = width

    return change


def test_final_2_a_settled_conflict_wants_its_settled_value_never_readings_and_a_question() -> None:
    """conflicts.yaml's settled_by: a conflict a further reading (or the owner's words) settles
    wants its settled value, citing its findings, with no question; the other readings may stay
    beside it as notes, untaken, but its value is never left open. One the record leaves open is
    still entered as readings with its question."""
    settled = build(_width(None, value="36 in", findings=["g9-1"]))
    assert _conflict_said(settled, SETTLED) == []
    assert _conflict_said(settled, OPEN) == [
        "(conflicts): the conflict ['g9-1'] (the box's width) isn't entered as readings with its "
        "question"
    ]
    assert _conflict_said(build(_read_two_ways(taken=True, asked=["g9-1"])), OPEN) == []
    assert _conflict_said(build(_read_two_ways(taken=True)), SETTLED) == []  # the notes beside it
    assert _conflict_said(build(_read_two_ways(taken=False, asked=["g9-1"])), SETTLED) == [
        "box.width: the conflict ['g9-1'] (the box's width) is settled (settled_by), but its "
        "readings are left open: take the settled reading, the others kept beside it as notes"
    ]
    assert _conflict_said(build(), SETTLED) == [
        "(conflicts): the conflict ['g9-1'] (the box's width) is settled (settled_by): enter its "
        "settled value, citing its findings"
    ]


def test_final_2_readings_left_open_for_an_open_conflict_aren_t_a_settled_one_s() -> None:
    """One finding may stand in a settled conflict and an open one (Kähler's g6-20: the front
    circles settled as spy holes, the crown's datum open): readings left open on it are the open
    conflict's."""
    still = {**OPEN, "findings": ["g9-1", "g9-2"]}
    settled = {**SETTLED, "findings": ["g9-1", "g9-3"]}
    d = build(_read_two_ways(taken=False, asked=["g9-1", "g9-2"]))
    assert _conflict_said(d, still, settled) == []
    assert _conflict_said(d, settled) != []  # alone, the settled one wants its reading taken


def test_final_2_the_prototypes_settled_conflicts_carry_no_stand_in() -> None:
    """Hotchkiss's settled g2-34/g2-35 (a gable over jambs) and Fujiwara's g2-16 (the himichi
    entered) needed a stand-in for the audit: a 'pointed' reading and questions that asked
    nothing. The settled head is the gable alone, and no question stands for either."""
    hotchkiss = load(EXAMPLES / "hotchkiss-raw-clay.yaml")
    hole = hotchkiss.parts["stoke-2-l"]
    assert isinstance(hole, parts.Opening)
    assert hole.shape is not None
    assert hole.shape.readings is None
    assert hole.shape.value == "gable"
    asked = [set(q.findings or []) for q in hotchkiss.questions.values()]
    assert not any({"g2-34", "g2-35"} <= f for f in asked)
    fujiwara = load(EXAMPLES / "fujiwara-bizen.yaml")
    assert not any("g2-16" in (q.findings or []) for q in fujiwara.questions.values())


def test_final_13_a_question_cites_a_finding_its_conflict_names_wherever_it_is_filed() -> None:
    """The Church kiln's crowns conflict names g4-8, filed on the Fireworks kiln: its question
    cites it, as the conflict check asks, and the citation check accepts it. A value citing it
    is still citing another kiln's finding."""
    from kilndesigner.design2.audit import Record, audit

    record = Record(
        decisions={
            "g9-1": {"kiln": "min", "state": "accept", "fix": "min's fix"},
            "g9-4": {"kiln": "other", "state": "accept", "fix": "other's fix"},
        },
        conflicts=[{"kiln": "min", "findings": ["g9-1", "g9-4"], "value": "the box's width"}],
    )
    said = [
        p.says for p in audit(build(_read_two_ways(taken=True, asked=["g9-1", "g9-4"])), record)
    ]
    assert "cites g9-4, a finding on other" not in said
    assert not any(s.startswith("the conflict") for s in said)
    value = build(_width(None, value="36 in", findings=["g9-4"]))
    assert "cites g9-4, a finding on other" in [p.says for p in audit(value, record)]


def _scaled_by(k: dict[str, Any]) -> Change:
    """box.length worked from fb's length by a constant scaled off a figure."""
    return lambda x: x["parts"]["box"].update(
        length={
            "derive": {"expr": "k * l", "inputs": {"k": k, "l": "fb.length"}},
            "faces": "inside",
        }
    )


def test_final_3_a_derived_constant_keeps_its_against() -> None:
    """reference_problems read a derivation's constant through a few of its source's fields, so a
    scaled constant's own against was dropped and it had to take one from a sources block (Breda's
    dome share, its bottle's outside): it reads every field of the constant's source now."""
    scale = {
        "value": "2",
        "status": "scaled",
        "page": "p.9",
        "figure": "Fig 1-1",
        "against": "fb.length",
        "spread": "the figure's two lines, within 5 %",
    }
    asked = "box.length.derive.inputs.k is scaled: give the printed dimension it was scaled against"
    assert asked not in reference_problems(reference_min(_scaled_by(scale)))
    assert span(reference_min(_scaled_by(scale)), "box.length") == (48.0, 48.0, 48.0)
    bare = {k: v for k, v in scale.items() if k != "against"}
    assert asked in reference_problems(reference_min(_scaled_by(bare)))


@pytest.mark.parametrize("name", LOADED_REFERENCE)
def test_final_2_no_prototype_asks_what_the_record_settles(name: str) -> None:
    """A question is the owner's copy's: none stands in for a settled conflict (Breda's ring,
    Ellington's rise, Kähler's front circles were such), asking nothing or saying the record
    settles it."""
    d = load(EXAMPLES / f"{name}.yaml")
    for key, q in d.questions.items():
        said = f"{q.ask} {q.record or ''} {q.meanwhile or ''}".lower()
        assert not q.ask.startswith("None"), key
        assert "none for the owner" not in said, key
        assert "not an owner's question" not in said, key
        assert not (q.meanwhile or "").lower().startswith("settled"), key


DRAWN = {"status": "drawing", "page": "p.9", "figure": "Fig 1-1", "drawn": "drawn so"}


def _field_source(**sources: dict[str, Any]) -> Change:
    """The firebox's plain fields (its fires) each with a source of its own."""
    return lambda x: x["parts"]["fb"].update(field_sources=sources)


def test_final_4_a_relation_cites_its_row_on_its_own_source() -> None:
    """Rows for relations, lists, words and the front rule could only be cited on a source with
    no value (a part's), so the audit compared their status alone: a plain field's own source
    (field_sources) cites them, and the audit compares the field's words with the row."""
    fires = {**DRAWN, "ledger": ["min#1"]}
    d = build(_field_source(fires=fires))
    assert _ledger_said(d, _cells("what the firebox fires", "[box]", "drawing")) == []
    assert _ledger_said(d, _cells("what the firebox fires", "box", "drawing")) == []
    said = _ledger_said(d, _cells("what the firebox fires", "[fb]", "drawing"))
    assert said == [
        "error fb.field_sources.fires: cites min#1 (what the firebox fires): the row gives "
        "[fb]; its fires is box"
    ]
    said = _ledger_said(d, _cells("what the firebox fires", "[box]"))
    assert said == [
        "error fb.field_sources.fires: cites min#1 (what the firebox fires): the row's status is "
        "printed, its drawing"
    ]
    assert span(d, "fb.length") == (24.0, 24.0, 24.0)  # nothing of the firebox changes
    again = parse(write(d))
    assert write(again) == write(d)


def test_final_4_the_front_rule_and_a_pattern_s_type_cite_their_rows() -> None:
    def frame(x: dict[str, Any]) -> None:
        x["frame"]["front_is"] = "firing-end"
        x["frame"]["field_sources"] = {"front_is": {**DRAWN, "ledger": ["min#1"]}}
        x["parts"]["stoke"].update(
            count=2,
            pattern={
                "type": "row",
                "axis": "y",
                "first": {"from": "origin", "by": "-4.5 in"},
                "pitch": {"value": "9 in", "faces": "centres"},
                "field_sources": {"type": {**DRAWN, "ledger": ["min#2"]}},
            },
        )

    rows = (_cells("the front", "firing-end", "drawing"), _cells("a row", "row", "drawing"))
    assert _ledger_said(build(frame), *rows) == []


@pytest.mark.parametrize(
    ("sources", "message"),
    [
        ({"nothing": DRAWN}, "field_sources names 'nothing', which isn't a field here"),
        ({"fed_from": DRAWN}, "field_sources names fed_from, which isn't given"),
        ({"length": DRAWN}, "field_sources names length, which carries sources of its own"),
        ({"stoking": DRAWN}, "field_sources names stoking, which carries sources of its own"),
    ],
)
def test_final_4_a_field_s_own_source_is_a_plain_field_s(
    sources: dict[str, Any], message: str
) -> None:
    refused(_field_source(**sources), message)


def test_final_4_a_relation_not_given_cites_its_row_on_its_not_given() -> None:
    def unsaid(x: dict[str, Any]) -> None:
        x["parts"]["stoke"]["in"]["face"] = {"not_given": {"kind": "not-printed"}}
        x["parts"]["stoke"]["field_sources"] = {"in": DRAWN}

    refused(unsaid, "field_sources names in, which carries sources of its own")

    def gap(x: dict[str, Any]) -> None:
        x["parts"]["drips"] = {
            "kind": "oil-drip",
            "in": "fb",
            "fuel": {"not_given": {"kind": "not-printed"}},
            "field_sources": {"fuel": DRAWN},
        }

    refused(gap, "field_sources names fuel, which isn't given: cite its rows on its not_given")


RECORD_MODELS = {
    "the design's header and its links": "Design Follows Reference Related Neighbour Applies",
    "a source's own parts": "OwnerAnswer Borrowed Rule RuleEntry Confirm Solve Derivation Range "
    "InputIf",
    "a value's own parts": "NotGiven Offset Varies VaryStation",
    "the owner's copy, the run's notes and the record's gaps": "Question Variant Missing "
    "NotModelled PartSet RunNote",
}
"""The models a plain field of which holds no fact of the kiln a ledger row records: the record's
own machinery, each with why (final-fixes item 4)."""

UNRECORDED = frozenset({"kind", "type", "inherited", "like", "mirror", "of", "id", "n"})
"""A part's kind and a pattern's type (discriminators), a copy's machinery, a name or a number."""


def _plain_annotation(t: Any, seen: set[int]) -> bool:
    """Whether a field's type holds no model (but the not-given form)."""
    if id(t) in seen:
        return True
    seen.add(id(t))
    inner = getattr(t, "__value__", None)
    if inner is not None and type(t).__name__ == "TypeAliasType":
        return _plain_annotation(inner, seen)
    if inspect.isclass(t) and issubclass(t, BaseModel):
        return t is values.Gap
    return all(_plain_annotation(a, seen) for a in typing_args(t))


def test_final_4_every_model_with_a_plain_field_takes_its_own_sources() -> None:
    """Checks follow from the types: every model of the schema whose fields hold a relation, a
    list or a word written as it is takes field_sources, so its rows are cited on it, but the
    record's own machinery (RECORD_MODELS)."""
    machinery = {m for models in RECORD_MODELS.values() for m in models.split()}
    missing: list[str] = []
    for name, cls in _classes().items():
        if name.startswith("_") or name in machinery:
            continue  # a module's loop variable, or the record's own
        if issubclass(cls, values.Source | values.FieldSourced):
            continue
        for field, info in cls.model_fields.items():
            rule = values.reference_rule(info) or {}
            if rule.get("reference") == "presentation" or field in UNRECORDED:
                continue
            if values.is_prose(values.field_type(info)):
                continue
            if _plain_annotation(info.annotation, set()):
                missing.append(f"{name}.{field}")
    assert missing == []


def test_final_4_a_value_the_tool_solves_cites_its_row_with_no_status_of_its_own() -> None:
    """A solve's source is its rule: its ledger rows and findings need no status or src."""
    solved = {"solve": {"rule": "the tool sizes it", "page": "p.9"}, "ledger": ["min#1"]}
    d = build(lambda x: x["parts"]["box"].update(width=solved | {"findings": ["g9-1"]}))
    assert _ledger_said(d, _cells("the box's width", "not_given", "not_given")) == []
    said = _ledger_said(d, _cells("the box's width", "3 ft"))
    assert said == [
        "check box.width: cites min#1 (the box's width): the row gives 3 ft; the tool finds it on "
        "each run (the tool finds it on each run)"
    ]
    refused(
        lambda x: x["parts"]["box"].update(width={"value": "36 in", "ledger": ["min#1"]}),
        "ledger say where a value comes from: give its status too",
    )


def _width_faces(**faces_source: Any) -> Change:
    fields = {"status": "printed", "page": "p.9", "printed": "3'", "value": "36 in"}
    fields |= {"faces": "inside", "faces_source": faces_source, "ledger": ["min#1"]}
    return lambda x: x["parts"]["box"].update(width=fields)


INFERRED = {"status": "inferred", "evidence": ["box.length"], "reason": "measured alike"}


def test_final_5_a_size_s_faces_take_a_source_of_their_own() -> None:
    """The electric car's printed 106 in, its faces inferred inside from the sentence giving the
    45 in inside width: the faces' own source says so, and cites its row; the value rests on it."""
    d = build(_width_faces(**INFERRED, ledger=["min#2"]))
    rows = (_cells("the box's width", "3 ft"), _cells("the width's faces", "inside", "inferred"))
    assert _ledger_said(d, *rows) == []
    said = _ledger_said(d, rows[0], _cells("the width's faces", "outside", "inferred"))
    assert said == [
        "error box.width.faces_source: cites min#2 (the width's faces): the row gives outside; "
        "its faces are inside"
    ]
    found = {f["what"]: f for f in facts(d)}
    assert found["box.width"]["rests_on"] == "inferred"
    assert found["box.width"]["faces_source"]["status"] == "inferred"
    assert write(parse(write(d))) == write(d)
    bare = reference_problems(reference_min(_width_faces(status="inferred")))
    assert any(
        p.startswith("box.width.faces_source is inferred: give what it rests on") for p in bare
    )
    refused(
        lambda x: x["parts"]["box"].update(
            width={"value": "36 in", "faces_source": INFERRED | {"ledger": ["min#2"]}}
        ),
        "faces_source is the faces' own source: give faces",
    )


def test_final_5_each_named_end_takes_a_source_of_its_own() -> None:
    ends = {"front": "inner", "back": "outer"}
    named = {"back": {**INFERRED, "ledger": ["min#2"]}}

    def change(x: dict[str, Any]) -> None:
        x["parts"]["box"]["length"] = {
            "value": "48 in",
            "status": "printed",
            "page": "p.9",
            "printed": "4'",
            "ends": ends,
            "ends_source": named,
            "ledger": ["min#1"],
        }

    d = build(change)
    rows = (_cells("the box's length", "4 ft"), _cells("its back end", "outer", "inferred"))
    assert _ledger_said(d, *rows) == []
    assert {f["what"]: f for f in facts(d)}["box.length"]["rests_on"] == "inferred"

    def stray(x: dict[str, Any]) -> None:
        change(x)
        x["parts"]["box"]["length"]["ends_source"] = {"left": INFERRED}

    refused(stray, "ends_source names the end left, which ends doesn't name")


def test_final_5_a_mirror_swaps_a_named_end_s_source_with_its_end() -> None:
    from kilndesigner.design2.mirror import inherited

    base = {"kind": "opening", "width": {"ends": {"left": "inner"}, "ends_source": {"left": DRAWN}}}
    copy_ = inherited("b", "a", base, mirror=True)
    assert set(copy_["width"]["ends_source"]) == {"right"}
    assert set(copy_["width"]["ends"]) == {"right"}


def test_final_15_a_face_or_a_lining_not_given_cites_its_row() -> None:
    """Bidai's row 199 (the aizashiguchi's side wall, not printed): a face not given (B0.9), and a
    lining not given, cite their rows on their not_given, compared as values not given."""

    def unsaid(x: dict[str, Any]) -> None:
        x["parts"]["stoke"]["in"]["face"] = {
            "not_given": {
                "kind": "not-printed",
                "candidates": ["front", "back"],
                "ledger": ["min#1"],
            }
        }
        x["parts"]["box"]["floor"]["lining"] = {
            "not_given": {"kind": "not-printed", "ledger": ["min#2"]}
        }

    d = build(unsaid)
    rows = (
        _cells("the stoke hole's face", "not_given", "not_given"),
        _cells("the floor's lining", "not_given", "not_given"),
    )
    assert _ledger_said(d, *rows) == []
    said = _ledger_said(d, _cells("the stoke hole's face", "front"), rows[1])
    assert said == [
        "error stoke.in.face.not_given: cites min#1 (the stoke hole's face): the row gives front; "
        "it is not given",
        "error stoke.in.face.not_given: cites min#1 (the stoke hole's face): the row's status is "
        "printed, its not_given",
    ]
    assert write(parse(write(d))) == write(d)
    refused(
        lambda x: x["parts"]["box"].update(
            width={"not_given": {"kind": "not-printed", "ledger": ["min#1"]}}
        ),
        "a value not given cites its ledger rows on itself",
    )
    refused(
        lambda x: x["parts"]["box"]["floor"].update(
            lining={"not_given": {"kind": "not-printed", "ledger": ["min#1", "min#1"]}}
        ),
        "cites the ledger's min#1 twice",
    )


def test_final_7_a_user_design_cites_only_the_rows_its_values_claim() -> None:
    """In user mode a row is cited only by a value that claims it: each is compared with its row,
    and a row no value cites is no problem, nor a kiln with no ledger."""
    from kilndesigner.design2.audit import Record, ledger_problems

    rows = (_cells("the box's width", "3 ft"), _cells("the box's length", "4 ft"))
    assert _ledger_said(build(_cite(["min#1"])), *rows) == []
    assert _ledger_said(build(_cite(["min#1"], value="40 in")), *rows) == [
        "error box.width: cites min#1 (the box's width): the row gives 3 ft; the value is 3.33333 "
        "ft"
    ]
    assert ledger_problems(build(), Record()) == []
    assert _ledger_said(reference_min(_cite(["min#1"])), *rows) == [
        "error min#2: not cited: the box's length (4 ft, printed)"
    ]


def _round_port(**fields: Any) -> Change:
    """A round spy hole in the box's back wall, sized by its width or its diameter."""
    port: dict[str, Any] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "box", "face": "back"},
    }
    port |= {"shape": "circle", "count": 1, "y": "origin", "z_point": "centre"}
    port |= {"z": {"from": "floor", "by": "12 in"}, **fields}
    return lambda x: x["parts"].update(spy=port)


def _round_stack(shape: str) -> Change:
    """A chimney beside the box, its one section of the shape given and 12 in wide."""
    section = {"z": "floor", "shape": shape, "width": "12 in"}
    return lambda x: x["parts"].update(
        stack={
            "kind": "chimney",
            "stands": "beside",
            "x_centre": {"from": "origin", "by": "60 in"},
            "y_centre": "origin",
            "z_foot": "floor",
            "z_top": {"from": "floor", "by": "180 in"},
            "sections": {"foot": section},
        }
    )


def test_final_6_a_round_shape_s_second_dimension_isn_t_asked() -> None:
    """A3 asked a round port or section its height or depth, which the prototypes then wrote the
    same as its diameter: a round one's second dimension isn't asked, by its diameter or its
    circle, and a reader takes its width or diameter for it."""
    from kilndesigner.design2.sources import addressed_problems

    for size in ({"width": "3 in"}, {"diameter": "3 in"}):
        said = addressed_problems(build(_round_port(**size)))
        assert not any(p.startswith("spy: address height or length") for p in said), said
    square = addressed_problems(build(_round_port(width="3 in", shape="rectangle")))
    assert any(p.startswith("spy: address height or length") for p in square)
    round_ = addressed_problems(build(_round_stack("circle")))
    assert not any("address depth" in p for p in round_)
    assert any("address depth" in p for p in addressed_problems(build(_round_stack("rectangle"))))
    d = build(_round_port(width="3 in"))
    assert _round(Resolver(d).opening_height("spy").span().magnitudes("inch")) == (3.0, 3.0, 3.0)


@pytest.mark.parametrize("name", LOADED)
def test_final_6_no_prototype_writes_a_round_one_s_second_dimension_as_its_diameter(
    name: str,
) -> None:
    from kilndesigner.design2.walk import nodes

    d = load(EXAMPLES / f"{name}.yaml")
    for node in nodes(d):
        v = node.value
        if node.field not in ("height", "length", "depth") or not isinstance(v, values.Valued):
            continue
        if getattr(node.parent, "diameter", None) is None:
            continue
        refs = [v.same_as] if v.same_as else list((v.derive.inputs if v.derive else {}).values())
        named = [r for r in refs if isinstance(r, str)]
        assert not any(r.removesuffix(".written").endswith("diameter") for r in named), node.path


def test_final_9_one_printed_sentence_sources_several_values_through_one_src_key() -> None:
    """p.180's "opened or closed as needed" sources the Church kiln's six air ports' behaviour
    and Fig 7-4's "Built into door when bricked up" its doors' closures and ports: values citing
    one block of the sources table for its words aren't copies, the words restated on them or
    not; the same words written inline on values of different meanings still are."""
    words = "a modern wood firebox"

    def by_key(*, restated: bool) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["sources"] = {"p1": {"status": "printed", "page": "p.1", "printed": words}}
            x["parts"]["fb"]["source"] = {"src": "p1"}
            role: dict[str, Any] = {"value": "main", "src": "p1"}
            x["parts"]["fb"]["role"] = role | ({"printed": words} if restated else {})

        return change

    def copied(problems: list[str]) -> list[str]:
        return [p for p in problems if "printed words" in p]

    for restated in (False, True):
        assert copied(reference_problems(reference_min(by_key(restated=restated)))) == []

    def inline(x: dict[str, Any]) -> None:
        printed = {"status": "printed", "page": "p.1", "printed": words}
        x["parts"]["fb"]["source"] = dict(printed)
        x["parts"]["fb"]["role"] = {"value": "main", **printed}

    assert copied(reference_problems(reference_min(inline))) != []
    church = load(EXAMPLES / "church-skaelskor.yaml")
    port = church.parts["pit-anagama"]
    assert isinstance(port, parts.Opening)
    assert port.behaviour is not None
    assert port.behaviour.src == "p180-air"
    assert {f["what"]: f for f in facts(church)}["pit-anagama.behaviour"]["status"] == "printed"


def test_final_11_a_mirror_reflects_a_position_not_given_as_not_given() -> None:
    """Mirroring a copy whose inherited position isn't given was refused (the mirror wrote it a
    datum): it is mirrored not given, its candidates reflected with it."""

    def mirrored(x: dict[str, Any]) -> None:
        x["parts"]["stoke"]["y"] = {"not_given": {"kind": "not-printed"}}
        x["parts"]["stoke-2"] = {
            "kind": "opening",
            "like": "stoke",
            "mirror": "y",
            "source": {"status": "assumed", "rule": RULE, "reason": "the other side's"},
        }

    d = build(mirrored)
    copy_ = d.parts["stoke-2"]
    assert isinstance(copy_, parts.Opening)
    assert copy_.y is not None
    assert copy_.y.not_given is not None
    from kilndesigner.design2.mirror import inherited

    base: dict[str, Any] = {"kind": "opening", "y": {"by": {"not_given": {"kind": "not-printed"}}}}
    base["x"] = {"not_given": {"kind": "not-printed", "candidates": ["2 in", "left"]}}
    reflected = inherited("b", "a", base, mirror=True)
    assert reflected["x"] == base["x"]  # x isn't reflected
    base["y"] = {"not_given": {"kind": "not-printed", "candidates": ["2 in", "left"]}}
    reflected = inherited("b", "a", base, mirror=True)
    assert reflected["y"]["not_given"]["candidates"] == ["-2 in", "right"]


def test_final_17_a3_doesn_t_ask_a_ring_or_a_row_what_its_rule_forbids() -> None:
    """Singh's inlets: a ring of openings refuses their own x and y, the ring placing them, and
    A3 asked for them; a row along an axis refuses that axis too. A3 asks neither. (A ring lies
    in plan, so in a floor: on a wall it would run through the wall, R4-4.)"""
    from kilndesigner.design2.sources import addressed_problems

    def ring(x: dict[str, Any]) -> None:
        x["parts"]["stoke"].pop("z")
        x["parts"]["stoke"]["in"] = {"part": "fb", "face": "floor"}
        x["parts"]["stoke"].update(
            count=4,
            pattern={
                "type": "ring",
                "radius": "3 in",
                "radius_to": "centre",
                "x_centre": {"from": "origin", "by": "-12 in"},
                "y_centre": "origin",
                "phase": "0 degree",
            },
        )

    def place(change: Change) -> list[str]:
        return [p for p in addressed_problems(build(change)) if "bearing" in p]

    assert place(ring) == [
        "stoke: address z or bearing (a value, or not_given where the book doesn't give it)"
    ]

    def row(x: dict[str, Any]) -> None:
        x["parts"]["stoke"].pop("z")
        x["parts"]["stoke"].update(
            count=2,
            pattern={"type": "row", "axis": "z", "first": "floor", "pitch": "6 in"},
        )

    assert place(row) == [
        "stoke: address x or y or bearing (a value, or not_given where the book doesn't give it)"
    ]


def test_final_18_a_path_honours_its_reading() -> None:
    """Miravet's B4-71 readings on a lining's thickness, and a datum's reading in a derivation's
    input (Tamba's tube-end#fig-4-7): a path naming a reading reads that reading, never the taken
    one."""

    def readings(x: dict[str, Any]) -> None:
        x["parts"]["box"]["walls"]["sides"] = {
            "faces": ["all"],
            "thickness": {
                "readings": [
                    {"id": "note", "taken": True, "value": "4.5 in"},
                    {"id": "apart", "value": "9 in"},
                ]
            },
        }
        x["datums"]["springline"]["at"]["by"] = {
            "readings": [
                {"id": "a", "taken": True, "value": "30 in"},
                {"id": "b", "value": "36 in"},
            ]
        }
        x["parts"]["arch"]["rise"] = {
            "derive": {"expr": "b - a", "inputs": {"b": "springline#b", "a": "springline"}}
        }

    d = build(readings)
    assert span(d, "box.walls.sides.thickness") == (4.5, 4.5, 4.5)
    assert span(d, "box.walls.sides.thickness#apart") == (9.0, 9.0, 9.0)
    assert span(d, "springline") == (30.0, 30.0, 30.0)
    assert span(d, "springline#b") == (36.0, 36.0, 36.0)
    assert span(d, "arch.rise") == (6.0, 6.0, 6.0)
    with pytest.raises(ValueError, match="the datum's place has no reading 'c'"):
        Resolver(d).path("springline#c")


def test_final_workarounds_the_open_readings_stand_open() -> None:
    """The workarounds Part C entered for the place check (final-fixes, step 3): Tamba's tube
    width, read three ways by Fig 4-12, and the Kannofen's floor width at the firebox end, read
    three ways by the label, are left open (oq-60, oq-33), no reading taken and no not-given
    stand-in among them; each place resting on them is worked out on each reading."""
    tamba = load(EXAMPLES / "tamba.yaml")
    seg = tamba.parts["seg-1"]
    assert isinstance(seg, parts.Chamber)
    assert seg.width is not None
    assert seg.width.open
    assert [r.id for r in seg.width.readings or []] == ["holes", "inner-edge", "outer-line"]
    assert all(r.not_given is None for r in seg.width.readings or [])
    kannofen = load(EXAMPLES / "kannofen.yaml")
    chamber = kannofen.parts["chamber"]
    assert isinstance(chamber, parts.Chamber)
    assert chamber.width is not None
    assert chamber.width.open
    on = Resolver(kannofen).each(lambda r: r.face("chamber", "left"))
    assert len(on) == 3  # the chamber's left face on each of the three readings


def test_final_workarounds_hotchkiss_s_average_width_is_entered_once_not_stated() -> None:
    """p.56's 5 × 5 × 6 ft, whose faces aren't stated (ledger rows 14 and 16): the width is
    entered once with its faces not stated, the band from inside to over the chamber's own side
    walls. The length stays read two ways, inside taken: its walls at front and back are Wall
    parts, the front one's thickness hidden (row 154), and an end not stated between the inner face
    and a named Wall part has no form (B0.11, left open)."""
    d = load(EXAMPLES / "hotchkiss-raw-clay.yaml")
    chamber = d.parts["chamber-1"]
    assert isinstance(chamber, parts.Chamber)
    assert chamber.width is not None
    widths = {r.id: r for r in chamber.width.readings or []}
    assert widths["p56"].faces == "not-stated"
    assert set(widths) == {"p56", "fig-2-40"}
    assert span(d, "chamber-1.width")[:2] == (40.0, 60.0)
    assert chamber.length is not None
    assert [r.id for r in chamber.length.readings or []] == ["inside", "outside"]


# ---- final fixes, step 4: the small gaps (items 8, 12, 19 and the four kilns' list) ----------


def _cited_on_not_modelled(d: Design, row: str) -> bool:
    return any(row in ((nm.source.ledger if nm.source else None) or []) for nm in d.not_modelled)


def test_final_8_breda_s_ledges_stand_on_faces_not_given() -> None:
    """A ledge's face may be not given, with its candidates (B0.9, the probe b03b's refusal
    gone): Breda's two ledges beside the grate (rows 63, 64), Fig 6-51's sides not named in the
    frame, are entered, and leave not_modelled."""
    d = load(EXAMPLES / "breda-bottle.yaml")
    fb = d.parts["firebox"]
    assert isinstance(fb, parts.Firebox)
    assert fb.ash_pit is not None
    ledges = fb.ash_pit.ledges or {}
    assert set(ledges) == {"printed", "drawn"}
    for ledge in ledges.values():
        assert isinstance(ledge.face, values.Gap)
        assert ledge.face.not_given.candidates == ["left", "right"]
    assert ledges["printed"].width.ledger == ["breda-bottle#63"]
    assert ledges["drawn"].width.ledger == ["breda-bottle#64"]
    assert not _cited_on_not_modelled(d, "breda-bottle#63")


def test_final_8_a_damper_names_the_openings_it_is_reached_through() -> None:
    """Breda's damper blocks, reached through the cone holes (row 103, g5-36): a damper names the
    openings it is worked through (reached_through), each an opening, its own source citing the
    row."""
    damper = {"kind": "damper", "form": "top-slab", "at": ["stoke"], "reached_through": ["stoke"]}
    d = build(lambda x: x["parts"].update(blade=damper))
    blade = d.parts["blade"]
    assert isinstance(blade, parts.Damper)
    assert blade.reached_through == ["stoke"]
    refused(
        lambda x: x["parts"].update(blade=damper | {"reached_through": ["box"]}),
        "blade.reached_through names 'box', a chamber; it takes a opening",
    )
    breda = load(EXAMPLES / "breda-bottle.yaml")
    blocks = breda.parts["damper-blocks"]
    assert isinstance(blocks, parts.Damper)
    assert blocks.reached_through == ["cone-holes"]
    assert (blocks.field_sources or {})["reached_through"].ledger == ["breda-bottle#103"]
    assert not _cited_on_not_modelled(breda, "breda-bottle#103")
    fires = {**DRAWN, "ledger": ["min#1"]}
    cited = build(
        lambda x: x["parts"].update(blade=damper | {"field_sources": {"reached_through": fires}})
    )
    assert _ledger_said(cited, _cells("what the blade is worked through", "stoke", "drawing")) == []


def test_final_8_a_bag_wall_s_openings_join_the_space_either_side_of_it() -> None:
    """A bag wall isn't a space: its openings join the space it stands in, either side of it
    (the probe b16 loads), so Breda's bag-wall openings join the chamber to itself."""
    d = load(EXAMPLES / "breda-bottle.yaml")
    holes = d.parts["bag-wall-openings"]
    assert isinstance(holes, parts.Opening)
    assert holes.joins == ["chamber", "chamber"]
    assert (holes.field_sources or {})["joins"].status == "inferred"

    def elsewhere(x: dict[str, Any]) -> None:
        x["parts"]["baffle"] = {
            "kind": "bag-wall",
            "in": "box",
            "plan": "straight",
            "runs": "across",
            "thickness": "4.5 in",
            "height": "12 in",
        }
        x["parts"]["slots"] = {
            "kind": "opening",
            "role": "flue",
            "in": {"part": "baffle", "face": "front"},
            "joins": ["fb", "outside"],
        }

    refused(elsewhere, "slots joins fb, outside, neither of which is baffle")


def _leaf_door(leaf: bool = True, **spy: Any) -> Change:
    """A door in the box's front wall, closed by its leaf (or not), with a spy hole through it."""
    door: dict[str, Any] = {
        "kind": "opening",
        "role": "door",
        "in": {"part": "box", "face": "front"},
        "width": "20 in",
        "height": "24 in",
        "y": "origin",
        "z_point": "foot",
        "z": "floor",
    }
    if leaf:
        door["leaf"] = {"thickness": "4.5 in"}
    hole: dict[str, Any] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "door", "face": "leaf"},
        "shape": "circle",
        "diameter": "2 in",
        "y": "origin",
        "z_point": "centre",
        "z": {"from": "floor", "by": "12 in"},
        **spy,
    }
    return lambda x: x["parts"].update(door=door, spy=hole)


def test_final_8_an_opening_goes_through_a_door_s_leaf() -> None:
    """An opening in a door sat on its bricking alone (k3): a door's leaf is a face of its own,
    for the openings through a hinged, hung or cased door (Kähler's spy holes down the
    steel-cased door, Kaneko's marks in the hung door's panel). A door with no leaf has none,
    and the leaf is plumb, so an opening in it takes no length."""
    d = build(_leaf_door())
    spy = d.parts["spy"]
    assert isinstance(spy, parts.Opening)
    assert spy.on == "leaf"
    refused(_leaf_door(leaf=False), "spy.in is on door's leaf, which has none")
    refused(
        _leaf_door(length="2 in", shape="rectangle", diameter=None),
        "an opening's length runs in plan",
    )
    kahler = load(EXAMPLES / "kahler-salt.yaml")
    for name in ("spy-low", "spy-middle", "spy-top"):
        hole = kahler.parts[name]
        assert isinstance(hole, parts.Opening)
        assert hole.on == "leaf"
    kaneko = load(EXAMPLES / "kaneko-car.yaml")
    marks = kaneko.parts["door-marks"]
    assert isinstance(marks, parts.Opening)
    assert (marks.host, marks.on) == ("door", "leaf")
    assert not any("leaf" in nm.fact for nm in kahler.not_modelled)


def test_final_12_kaneko_s_steel_frame_holds_what_isn_t_shown() -> None:
    """A restraint's holds may be not given (B0.9): Kaneko's steel frame (rows 51, 52), what it
    holds not shown and its members not sized, is a part, and leaves not_modelled."""
    d = load(EXAMPLES / "kaneko-car.yaml")
    steel = d.parts["steel-frame"]
    assert isinstance(steel, parts.Restraint)
    assert isinstance(steel.holds, values.Gap)
    assert steel.by.ledger == ["kaneko-car#51"]
    assert steel.size is not None
    assert steel.size.not_given is not None
    assert steel.size.ledger == ["kaneko-car#52"]
    assert not _cited_on_not_modelled(d, "kaneko-car#51")


def test_final_19_a_cover_says_whether_it_is_porous() -> None:
    """Singh's shard cover, always porous and different each firing (the owner, row 19)."""
    cover = parts.Cover.model_validate(
        {"porous": {"status": "owner", "owner": "cover", "reason": "shards", "value": True}}
    )
    assert cover.porous is not None
    assert cover.porous.value is True
    d = load(EXAMPLES / "singh-lowfire.yaml")
    shards = d.parts["shards"]
    assert isinstance(shards, parts.Roof)
    assert shards.cover is not None
    assert shards.cover.porous is not None
    assert shards.cover.porous.ledger == ["singh-lowfire#19"]
    assert not _cited_on_not_modelled(d, "singh-lowfire#19")


def _floor_holes(**member: Any) -> Change:
    """Two holes up through the box's floor in a row across, the first with its own sizes."""
    holes = {
        "kind": "opening",
        "role": "inlet-flue",
        "in": {"part": "box", "face": "floor"},
        "width": "4 in",
        "length": "4 in",
        "count": 2,
        "x": {"from": "origin", "by": "24 in"},
        "pattern": {
            "type": "row",
            "axis": "y",
            "first": {"from": "origin", "by": "-6 in"},
            "pitch": "12 in",
        },
        "members": [{"n": 1, **member}],
    }
    return lambda x: x["parts"].update(holes=holes)


def test_final_19_a_member_gives_its_own_length() -> None:
    """A pattern's member takes its own length (s06): Singh's far-side inlet flue, printed 4" ×
    4" (row 69); on a plumb wall a member's length is refused, as an opening's is."""
    d = build(_floor_holes(length="5 in"))
    holes = d.parts["holes"]
    assert isinstance(holes, parts.Opening)
    assert holes.members is not None
    assert holes.members[0].length is not None

    def in_a_wall(x: dict[str, Any]) -> None:
        x["parts"]["stoke"].update(count=2, members=[{"n": 1, "length": "9 in"}])

    refused(in_a_wall, "an opening's length runs in plan")
    singh = load(EXAMPLES / "singh-lowfire.yaml")
    inlets = singh.parts["inlets"]
    assert isinstance(inlets, parts.Opening)
    assert inlets.members is not None
    first = inlets.members[0].length
    assert first is not None
    assert first.ledger == ["singh-lowfire#69"]
    assert not _cited_on_not_modelled(singh, "singh-lowfire#69")


def test_final_19_a_hole_s_run_through_its_host() -> None:
    """A hole that passes through runs its host's thickness; where the book gives the run apart
    (Kitade's flue inlet, the 9" of 9" X 12", row 118), it is the opening's run, never a recess's
    depth: both are refused. The drawn 9¼ in, its scale not recorded, stays in not_modelled."""
    d = build(lambda x: x["parts"]["stoke"].update(run="9 in"))
    stoke = d.parts["stoke"]
    assert isinstance(stoke, parts.Opening)
    assert stoke.run is not None
    refused(
        lambda x: x["parts"]["stoke"].update(run="9 in", depth="4 in"),
        "a recess's depth runs into its host and stops",
    )
    kitade = load(EXAMPLES / "kitade-tojilo.yaml")
    inlet = kitade.parts["flue-inlet"]
    assert isinstance(inlet, parts.Opening)
    assert inlet.run is not None
    assert inlet.run.ledger == ["kitade-tojilo#118"]
    assert not _cited_on_not_modelled(kitade, "kitade-tojilo#118")
    assert _cited_on_not_modelled(kitade, "kitade-tojilo#120")


def test_final_19_a_flame_hole_is_a_role() -> None:
    """Bidai's flame holes through the arches, left by sticks fired out (p.95, row 207): a role
    of their own, their arches, count and places not given."""
    d = build(lambda x: x["parts"]["stoke"].update(role="flame-hole"))
    assert isinstance(d.parts["stoke"], parts.Opening)
    bidai = load(EXAMPLES / "bidai.yaml")
    holes = bidai.parts["flame-holes"]
    assert isinstance(holes, parts.Opening)
    assert holes.role.value == "flame-hole"
    assert holes.role.ledger == ["bidai#207"]
    assert isinstance(holes.in_, values.Gap)
    assert not _cited_on_not_modelled(bidai, "bidai#207")


def test_final_list_a_firebox_roof_takes_its_own_lining() -> None:
    """Hotchkiss's dome of tiles over the firebox (row 153), its material not named: a firebox's
    roof takes a lining of its own, here not given, citing its row."""
    roof = {"form": "flat", "z": {"from": "floor", "by": "12 in"}}
    layers = {"layers": [{"material": "ifb", "thickness": "4.5 in"}]}
    d = build(lambda x: x["parts"]["fb"].update(roof=roof | {"lining": layers}))
    fb = d.parts["fb"]
    assert isinstance(fb, parts.Firebox)
    assert fb.roof is not None
    assert fb.roof.lining is not None
    hotchkiss = load(EXAMPLES / "hotchkiss-raw-clay.yaml")
    main = hotchkiss.parts["firebox"]
    assert isinstance(main, parts.Firebox)
    assert main.roof is not None
    assert main.roof.lining is not None
    assert main.roof.lining.not_given is not None
    assert main.roof.lining.not_given.ledger == ["hotchkiss-raw-clay#153"]
    assert not _cited_on_not_modelled(hotchkiss, "hotchkiss-raw-clay#153")


def _setting(**fields: Any) -> Change:
    def change(x: dict[str, Any]) -> None:
        x["firing"]["settings"] = {"ware": {"chamber": "box", **fields}}

    return change


def test_final_list_a_setting_fills_a_share_of_its_chamber() -> None:
    """The kedo's pots fill about two thirds of the chamber (Fujiwara, row 89)."""
    d = build(_setting(fill="66.7 %"))
    assert d.firing is not None
    assert d.firing.settings is not None
    assert d.firing.settings["ware"].fill is not None
    fujiwara = load(EXAMPLES / "fujiwara-bizen.yaml")
    assert fujiwara.firing is not None
    kedo = (fujiwara.firing.settings or {})["kedo"]
    assert kedo.fill is not None
    assert kedo.fill.ledger == ["fujiwara-bizen#89"]
    assert not _cited_on_not_modelled(fujiwara, "fujiwara-bizen#89")


def test_final_list_shelves_given_in_part() -> None:
    """A setting's shelves no longer require every field: a reference design addresses each (a
    value, or not_given), a user's gives what it knows, and the translator leaves out shelves not
    given in full, said."""
    d = build(_setting(shelves={"length": "24 in", "width": "12 in"}))
    t = translate(d)
    assert any(
        a.what == "firing.settings.ware" and a.why == "its shelves aren't given in full"
        for a in t.approximations
    )
    asked = reference_problems(reference_min(_setting(shelves={"length": "24 in"})))
    said = "(a value, or not_given where the book doesn't give it)"
    for field in ("width", "thickness", "material", "per_layer", "layers"):
        assert f"firing.settings.ware.shelves: address {field} {said}" in asked
    assert f"firing.settings.ware.shelves: address length {said}" not in asked


def test_final_list_an_observation_reports_a_time() -> None:
    """Hollyweird's over 1500 hours at top temperature in 25 years (row 243)."""
    d = load(EXAMPLES / "hollyweird.yaml")
    assert d.firing is not None
    service = (d.firing.observations or {})["service"]
    assert service.duration is not None
    assert service.duration.ledger == ["hollyweird#243"]
    assert span_of(service.duration) == (1500.0, None)
    assert not _cited_on_not_modelled(d, "hollyweird#243")


def span_of(v: values.Sourced[Any]) -> tuple[float | None, float | None]:
    """A value's least and most, hours."""
    lo = None if v.least is None else float(v.least.to("hour").magnitude)
    hi = None if v.most is None else float(v.most.to("hour").magnitude)
    return lo, hi


def test_final_list_a_question_cites_the_rows_of_the_owner_s_questions() -> None:
    """A question carried no source, so its rows stood in not_modelled (Hollyweird's 256–258):
    it cites them itself, the audit comparing each as a value not given (the owner's to
    answer)."""

    def asked(rows: list[str]) -> Change:
        return lambda x: x.update(questions={"which": {"ask": "Which way?", "ledger": rows}})

    question = _cells("owner question: which way", "not_given", "not_given")
    assert _ledger_said(build(asked(["min#1"])), question) == []
    said = _ledger_said(build(asked(["min#1"])), _cells("the box's width", "3 ft"))
    assert said == [
        "error questions.which: cites min#1 (the box's width): the row gives 3 ft; it asks the "
        "owner",
        "error questions.which: cites min#1 (the box's width): the row's status is printed, its "
        "not_given",
    ]
    refused(asked(["min#1", "min#1"]), "cites the ledger's min#1 twice")
    d = load(EXAMPLES / "hollyweird.yaml")
    rows = {q: d.questions[q].ledger for q in ("door-bricking", "steps", "dome-height")}
    assert rows == {
        "door-bricking": ["hollyweird#256"],
        "steps": ["hollyweird#257"],
        "dome-height": ["hollyweird#258"],
    }
    assert not _cited_on_not_modelled(d, "hollyweird#256")


def test_final_list_a_fuel_unit_s_thickness() -> None:
    """Fujiwara's wood by stage, each a band of thickness (rows 163, 165, 167)."""
    d = load(EXAMPLES / "fujiwara-bizen.yaml")
    rows = {}
    for name in ("air-duct-wood", "fire-mouth-wood", "chamber-wood"):
        fuel = d.parts[name]
        assert isinstance(fuel, parts.Fuel)
        assert fuel.unit is not None
        assert fuel.unit.thickness is not None
        rows[name] = fuel.unit.thickness.ledger
    assert rows == {
        "air-duct-wood": ["fujiwara-bizen#163"],
        "fire-mouth-wood": ["fujiwara-bizen#165"],
        "chamber-wood": ["fujiwara-bizen#167"],
    }
    assert not _cited_on_not_modelled(d, "fujiwara-bizen#163")


def test_final_list_a_moment_s_at_cites_its_row_compared_as_a_time() -> None:
    """When.at takes a source of its own (field_sources): Fujiwara's proper temperature reached
    at the end of six and a half days (row 186), compared by its time, not as words."""
    d = load(EXAMPLES / "fujiwara-bizen.yaml")
    assert d.firing is not None
    soak = (d.firing.observations or {})["soak"]
    assert soak.when is not None
    assert soak.when.at is not None
    assert (soak.when.field_sources or {})["at"].ledger == ["fujiwara-bizen#186"]
    assert not _cited_on_not_modelled(d, "fujiwara-bizen#186")

    def moment(x: dict[str, Any]) -> None:
        at = {"at": "6.5 d", "field_sources": {"at": {**DRAWN, "ledger": ["min#1"]}}}
        x["firing"]["observations"] = {"soak": {"about": ["box"], "when": at, "says": "soaked"}}

    assert _ledger_said(build(moment), _cells("the soak's moment", "6.5 d", "drawing")) == []
    said = _ledger_said(build(moment), _cells("the soak's moment", "7 d", "drawing"))
    assert said == [
        "error firing.observations.soak.when.field_sources.at: cites min#1 (the soak's moment): "
        "the row gives 7 d; its at is 6.5 d"
    ]


def test_final_list_a_layer_s_unit_and_a_grate_s_spacers() -> None:
    """Tamba's tatami brick, conical with a hole along its axis (row 39): a layer's unit as laid,
    its shape and sizes; Hollyweird's bars spaced with broken shelves and wedged with wadding
    (row 90), the wadding's two mixes left in not_modelled."""
    unit = {"shape": "conical", "length": "9 in", "width": "4.5 in", "height": "2.5 in"}

    def bricks(x: dict[str, Any]) -> None:
        x["parts"]["box"]["walls"]["sides"]["layers"][0]["unit"] = unit

    d = build(bricks)
    box = d.parts["box"]
    assert isinstance(box, parts.Chamber)
    assert box.walls is not None
    sides = box.walls["sides"].layers
    assert sides is not None
    assert sides[0].unit is not None
    tamba = load(EXAMPLES / "tamba.yaml")
    vault = tamba.parts["vault"]
    assert isinstance(vault, parts.Roof)
    assert vault.lining is not None
    assert vault.lining.layers is not None
    shape = vault.lining.layers[0].unit
    assert shape is not None
    assert shape.shape is not None
    assert shape.shape.ledger == ["tamba#39"]
    assert not _cited_on_not_modelled(tamba, "tamba#39")
    hollyweird = load(EXAMPLES / "hollyweird.yaml")
    fb = hollyweird.parts["firebox-2"]
    assert isinstance(fb, parts.Firebox)
    assert fb.grate is not None
    assert fb.grate.bars is not None
    assert fb.grate.bars.spacers is not None
    assert fb.grate.bars.spacers.ledger == ["hollyweird#90"]
    assert any("wadding's two mixes" in nm.fact for nm in hollyweird.not_modelled)


@pytest.mark.parametrize("name", LOADED_REFERENCE)
def test_final_every_format_limit_in_not_modelled_cites_its_probe(name: str) -> None:
    """A not_modelled entry kept for a limit of the format cites the probe that shows it."""
    d = load(EXAMPLES / f"{name}.yaml")
    bare = [nm.fact for nm in d.not_modelled if nm.limit == "format" and not nm.probe]
    assert bare == []


def test_b6_blind_round_6_s_outcomes_are_entered() -> None:
    """Blind round 6 (2026-11-24). B6-01: Tamba's stoke holes' centres stand 29.2–30.9 in over the
    first chamber's floor line (Fig 4-16 on the printed 3½' and 6'; row 105), in place of 31–32
    in; the right row mirrors it. B6-02: Kitade's back wall below the flue inlet continues the face
    above it, one straight line (row 184, B4-104's lean withdrawn), 3.5–3.6 in thick there (row
    183), the wall above the inlet 8.3–9.3 in (row 33), the firebox's back worked from it (row
    62)."""
    tamba = load(EXAMPLES / "tamba.yaml")
    assert span(tamba, "stoke-1-l.z.by") == (29.2, 30.9, None)
    assert span(tamba, "stoke-1-r.z.by") == (29.2, 30.9, None)
    kitade = load(EXAMPLES / "kitade-tojilo.yaml")
    assert span(kitade, "back-low.at.by") == (0.0, 0.0, 0.0)
    assert span(kitade, "low-wall.at.by") == (3.5, 3.6, None)
    assert span(kitade, "chamber-1.walls.front.layers[0].thickness") == (8.3, 9.3, 8.6)
    assert span(kitade, "wall-out.at.by") == (-9.3, -8.3, -8.6)


# ---- revision 4, R4-2: no requirement is met by prose -------------------------------------------


def _r4_width(value: dict[str, Any]) -> list[str]:
    """Reference mode's problems on the min design with the box's width as given."""
    return reference_problems(
        reference_min(lambda x: x["parts"]["box"].update(width={"faces": "inside", **value}))
    )


SCALED = {"status": "scaled", "page": "p.9", "figure": "Fig 1-1", "against": "box.length"}


@pytest.mark.parametrize(
    ("value", "said"),
    [
        (  # a reason is commentary, never what is drawn
            {
                "value": "36 in",
                "status": "drawing",
                "page": "p.9",
                "figure": "Fig 1-1",
                "reason": "drawn as wide as the shelf",
            },
            "box.width is read off a drawing: say what is drawn (drawn)",
        ),
        (  # nor what an inference rests on
            {"value": "36 in", "status": "inferred", "reason": "the shelf fits it"},
            "box.width is inferred: give what it rests on",
        ),
        (  # an inference's evidence resolves (r3-16)
            {"value": "36 in", "status": "inferred", "evidence": ["shelf.width", "nothing"]},
            "box.width is inferred from 'shelf.width', which names nothing of the design",
        ),
        (  # a derivation's rule is words for people, never a basis
            {
                "status": "assumed",
                "derive": {
                    "expr": "l * 3 / 4",
                    "inputs": {"l": "box.length"},
                    "rule": "three quarters of its length, about right",
                },
            },
            "box.width is assumed with no basis",
        ),
        (  # a scaled point's spread says something (r3-16)
            {"value": "36 in", **SCALED, "spread": "none"},
            "box.width is scaled: its spread 'none' says nothing of how it was found",
        ),
    ],
)
def test_r4_2_a_reason_or_a_note_meets_no_requirement(value: dict[str, Any], said: str) -> None:
    problems = _r4_width(value)
    assert any(p.startswith(said) for p in problems), problems


@pytest.mark.parametrize(
    "value",
    [
        {
            "value": "36 in",
            "status": "drawing",
            "page": "p.9",
            "figure": "Fig 1-1",
            "drawn": "the box drawn as wide as its shelf",
        },
        {"value": "36 in", "status": "inferred", "evidence": ["box.length", "fb", "min#3"]},
        {"value": "36 in", **SCALED, "spread": "±½ in"},
        {"value": "36 in", **SCALED, "spread": "not measured: the figure's line is cut"},
        {
            "status": "assumed",
            "derive": {
                "expr": "l * k",
                "inputs": {
                    "l": "box.length",
                    "k": {"value": "0.75", "status": "assumed", "rule": RULE},
                },
            },
        },
    ],
)
def test_r4_2_each_status_s_structured_fields_meet_its_requirement(value: dict[str, Any]) -> None:
    problems = [p for p in _r4_width(value) if p.startswith("box.width")]
    assert problems == []


def test_r4_2_a_nominal_rests_on_a_source_of_its_own_or_on_a_measure_s_spread() -> None:
    band = {"least": "34 in", "most": "38 in", "nominal": "36 in", "basis": "printed-range"}
    printed = {"status": "printed", "page": "p.9", "printed": '34-38"', **band}
    chosen = "box.width: its nominal has no source of its own, and its band is printed"
    assert any(p.startswith(chosen) for p in _r4_width(printed))
    why = {**printed, "nominal_why": "the middle of the printed band"}  # commentary: still none
    assert any(p.startswith(chosen) for p in _r4_width(why))
    own = {"status": "printed", "page": "p.9", "printed": 'about 36"'}
    assert not any(p.startswith("box.width") for p in _r4_width({**printed, "nominal_source": own}))
    rule = {"status": "assumed", "rule": RULE}
    said = _r4_width({**printed, "nominal_source": rule})
    assert any(p.startswith("box.width: its nominal's source is assumed") for p in said), said
    measured = {**SCALED, "least": "34 in", "most": "38 in", "nominal": "36 in"}
    assert not any(p.startswith("box.width") for p in _r4_width(measured))  # the reading's point
    bare = {**printed, "nominal": None}
    assert not any(p.startswith("box.width") for p in _r4_width(bare))  # no nominal_why asked


@pytest.mark.parametrize(
    "reason",
    [
        "the verdict's 7 in",
        "taken from the kiln doc's step A table",
        "phase 0's value, kept",
        "as Part C entered it",
        "the old dataset's 7 in",
    ],
)
def test_r4_2_the_prose_guard_scans_the_adversary_s_phrases_too(reason: str) -> None:
    """A second scan only: the requirement is met by structured fields whatever the words."""
    from kilndesigner.design2.sources import text_problems

    value = {
        "value": "36 in",
        "status": "printed",
        "page": "p.9",
        "printed": "3'",
        "reason": reason,
    }
    found = text_problems(build(lambda x: x["parts"]["box"].update(width=value)))
    assert any(p.startswith("box.width.reason names") for p in found), found


def test_r4_2_an_inference_s_ledger_row_is_the_record_s() -> None:
    value = {"value": "36 in", "status": "inferred", "evidence": ["min#1", "min#9"]}
    d = build(lambda x: x["parts"]["box"].update(width=value))
    said = _ledger_said(d, _cells("the box's width", "3 ft"))
    assert "error box.width: is inferred from min#9: it isn't a row of the ledger" in said
    assert not any("min#1:" in s for s in said if "inferred" in s)


def test_r4_2_the_prototypes_values_resting_on_prose_alone_are_re_sourced() -> None:
    """Re-entered from their ledger rows' book sources (R4-2): Tamba's tube width carries no
    nominal from the verdict's 78 in (row 17); Kitade's second air hole has no reading of Fig 8-11
    of its own, the 71 in being a table's (row 99, assumed-no-basis), so the pitch's arrow readings
    are not given; Breda's dome rise is p.51's band, its middle no rule (rows 19, 21); and no
    prototype has a drawing source with no drawn, or an inference with no evidence."""
    from kilndesigner.design2.design import effective
    from kilndesigner.design2.walk import nodes

    tamba = load(EXAMPLES / "tamba.yaml")
    holes = Resolver(tamba).find("seg-1.width#holes")[0]
    assert isinstance(holes, values.Valued)
    assert holes.nominal is None
    kitade = load(EXAMPLES / "kitade-tojilo.yaml")
    assert "step-a" not in kitade.sources
    for reading in ("arrow-front", "arrow-back"):
        found = Resolver(kitade).find(f"air-holes.pattern.pitch#{reading}")[0]
        assert isinstance(found, values.Valued)
        assert found.not_given is None  # P5-p1-14: scaled 46-48 in (fix pass, 2026-11-28)
        assert found.ledger == ["kitade-tojilo#99"]
    breda = load(EXAMPLES / "breda-bottle.yaml")
    rise = Resolver(breda).find("dome.rise")[0]
    assert isinstance(rise, values.Valued)
    assert (rise.nominal, rise.nominal_source) == (None, None)
    bare: list[str] = []
    for name in LOADED:
        d = load(EXAMPLES / f"{name}.yaml")
        for node in nodes(d):
            s = node.value
            if not isinstance(s, values.Source):
                continue
            plain = s.status is None and s.src is None
            if isinstance(s, values.Valued) and (s.not_given is not None or plain):
                continue
            said = effective(d, s)
            if said["status"] == "drawing" and said.get("drawn") is None:
                bare.append(f"{name}: {node.path} (drawing)")
            if said["status"] == "inferred" and not said.get("evidence"):
                bare.append(f"{name}: {node.path} (inferred)")
    assert bare == []


# ---- revision 4, R4-1: an assumption's basis is structured ---------------------------------------

P296 = {
    "page": "p.296",
    "words": "a rise of 4 to 6in. per foot of span (1 in 3 to 1 in 2), with a span of 4 to 8ft",
    "condition": "a chamber kiln's arch spanning 4 to 8 ft",
    "least": "4 in/ft",
    "most": "6 in/ft",
}


def _rise(k: dict[str, Any], rules: dict[str, Any] | None = None) -> list[str]:
    """Reference mode's problems on the arch's rise worked from a constant k on the box's width,
    and on the rules table's entries (each read once, R5-1)."""

    def change(x: dict[str, Any]) -> None:
        if rules is not None:
            x["rules"] = rules
        x["parts"]["arch"]["rise"] = {
            "derive": {"expr": "w * k", "inputs": {"w": "box.width", "k": k}}
        }

    found = reference_problems(reference_min(change))
    return [p for p in found if p.startswith(("arch.rise", "rules."))]


@pytest.mark.parametrize(
    ("rule", "said"),
    [
        ({"condition": "it seemed about right for a kiln of this size"}, "gives no page, words"),
        ({"page": "p.296", "condition": "a chamber kiln"}, "gives no words"),
        (
            {"page": "p.296", "words": "a rise of 4in. per foot", "condition": "a chamber kiln"},
            "say how this kiln meets its condition (meets)",
        ),
        (
            {"page": "p.296", "words": "a rise of 4in. per foot", "meets": "spans 4 ft"},
            "gives no condition",
        ),
    ],
)
def test_r4_1_a_rule_is_its_page_words_condition_and_how_this_kiln_meets_it(
    rule: dict[str, Any], said: str
) -> None:
    """A condition alone is refused, and so is 'it seemed about right' (the adversary's probe on
    the electric car's walls)."""
    found = _rise({"value": "4 in/ft", "status": "assumed", "rule": rule})
    assert any(said in p for p in found), found


def test_r4_1_a_rules_table_holds_each_rule_cited_by_key() -> None:
    meets = {"key": "p296-rise", "meets": "the arch is a chamber kiln's", "on": ["arch"]}
    band = {"least": "4 in/ft", "most": "6 in/ft", "status": "assumed", "rule": meets}
    assert _rise(band, {"p296-rise": P296}) == []
    refused(
        lambda x: x["parts"]["arch"].update(
            rise={"value": "6 in", "status": "assumed", "rule": meets}
        ),
        "cites the rule 'p296-rise', which isn't in rules",
    )
    both = {"key": "p296-rise", "page": "p.296", "meets": "the arch spans 3 ft"}
    refused(
        lambda x: x["parts"]["arch"].update(
            rise={"value": "6 in", "status": "assumed", "rule": both}
        ),
        "a rule cited by key takes its page from the rules table",
    )
    d = reference_min(lambda x: x.update(rules={"p296-rise": P296}))
    assert write(parse(write(d))) == write(d)


def test_r4_1_a_point_chosen_inside_a_printed_range_is_no_rule() -> None:
    """The value is the band: its top, its middle or a typical value is a choice, and a band other
    than the rule's is refused; a nominal stands only where the rule's own words print the point.
    A rules table's nominal at the middle of p.296's 4 to 6 in a foot is a choice written into the
    table, not the rule: refused, and so is the value's nominal resting on it (r4-9). The table's
    entries are reported at their key (R5-1)."""
    rules = {"p296-rise": P296}
    meets = {"key": "p296-rise", "meets": "the arch is a chamber kiln's", "on": ["arch"]}
    top = _rise({"value": "6 in/ft", "status": "assumed", "rule": meets}, rules)
    assert any("a point chosen inside its rule's printed range" in p for p in top), top
    narrow = {"least": "5 in/ft", "most": "6 in/ft", "status": "assumed", "rule": meets}
    assert any("band isn't its rule's printed range" in p for p in _rise(narrow, rules))
    middle = {"least": "4 in/ft", "most": "6 in/ft", "nominal": "5 in/ft", "status": "assumed"}
    said = _rise({**middle, "rule": meets}, rules)
    assert any("its nominal has no source of its own" in p for p in said), said
    chosen = {"p296-rise": {**P296, "nominal": "5 in/ft"}}  # p.296's words print no 5
    said = _rise({**middle, "rule": meets}, chosen)
    assert any("rules.p296-rise gives its nominal as 5 in/ft, which its words" in p for p in said)
    assert any("its nominal has no source of its own" in p for p in said), said
    worded = "a rise of 4 to 6in. a foot of span, 5in. as a rule"  # a rule that prints its point
    printed = {"p296-rise": {**P296, "page": "p.9", "words": worded, "nominal": "5 in/ft"}}
    assert _rise({**middle, "rule": meets}, printed) == []
    unranged = {"p296-rise": {k: v for k, v in P296.items() if k not in ("least", "most")}}
    said = _rise({"value": "6 in/ft", "status": "assumed", "rule": meets}, unranged)
    assert any("rules.p296-rise prints a range in its words (4–6)" in p for p in said), said


def test_r4_1_prints_range_reads_a_rule_s_words_figures_aside() -> None:
    from kilndesigner.design2.sources import prints_range

    for words in (
        "is 9 to 10in. thick",
        "6-8 door segments",
        "(cone 9-10) is reached",
        "[5] to 6in.",
    ):
        assert prints_range(words), words
    for words in (
        "spaced ¾in. (2cm) apart",
        "A 9 x 13in. stoke hole",
        "series ([Fig.] 1-11).",
        "Figure 9-16 shows three 7in. (18cm) wall constructions",
    ):
        assert not prints_range(words), words


def test_r4_9_prints_point_reads_a_rule_s_own_numbers() -> None:
    """A rule's nominal is a point its words print, a figure's number aside (r4-9)."""
    from kilndesigner.design2.sources import prints_point

    assert prints_point("is 9½in. thick as a rule", "9.5 in")
    assert prints_point("about 6in. (Fig. 4-5)", "6 in")
    assert not prints_point("a rise of 4 to 6in. per foot (Fig. 5-2)", "5 in/ft")
    assert not prints_point("see Fig. 5-2", "5 in")
    assert not prints_point("a rise of 4 to 6in.", "a point")


def test_r4_1_a_variant_builds_on_another() -> None:
    def variants(x: dict[str, Any]) -> None:
        x["variants"] = {
            "wide": {"says": "wider", "set": {"box.width": "40 in"}},
            "long": {"says": "longer too", "on": "wide", "set": {"box.length": "52 in"}},
        }

    d = build(variants)
    long_ = d.with_variant("long")
    assert (span(long_, "box.width")[0], span(long_, "box.length")[0]) == (40.0, 52.0)

    def round_(x: dict[str, Any]) -> None:
        variants(x)
        x["variants"]["wide"]["on"] = "long"

    refused(round_, "builds on itself round")


def test_r4_1_the_prototypes_rules_are_re_entered_by_their_structured_bases() -> None:
    """Tamba's 6–8 door segments: the design on the least, six, the end chamber the sixth; the
    variants seven and eight add one each, none taken, with the question segments (rows 9–11).
    Kitade's and Fujiwara's rises are p.296's band, their profiles not given (Kitade rows 40–41,
    Fujiwara 74, 76, 77); Hollyweird's domes p.51's (rows 155, 161). Rules whose condition the
    kiln doesn't meet give no basis: Tamba's vault on p.99's climbing-kiln wall (row 42),
    Hotchkiss's five troughs on p.205 (rows 156–159, now a gap), Kitade's and Singh's wall bricks
    on p.18 (rows 35–36, 97–98), Singh's top band's least on outside sources (row 22)."""
    tamba = load(EXAMPLES / "tamba.yaml")
    segments = sorted(n for n in tamba.parts if n.startswith("seg-"))
    assert segments == [f"seg-{k}" for k in range(1, 7)]
    assert span(tamba, "seg-1.length.written")[:2] == (232.870974, 240.0)
    for name, count in (("seven", 7), ("eight", 8)):
        variant = tamba.with_variant(name)
        assert sorted(n for n in variant.parts if n.startswith("seg-")) == [
            f"seg-{k}" for k in range(1, count + 1)
        ]
        wall_end = variant.parts["wall-end"]
        assert isinstance(wall_end, parts.Wall)
        assert wall_end.between == [f"seg-{count}", "outside"]
    assert tamba.questions["segments"].chooses == ["variant:seven", "variant:eight"]
    assert not any("6–8 door segments" in nm.fact for nm in tamba.not_modelled)
    vault = tamba.parts["vault"]
    assert isinstance(vault, parts.Roof)
    assert vault.lining is not None
    assert vault.lining.layers is not None
    thickness = vault.lining.layers[0].thickness
    assert thickness is not None
    assert thickness.readings is not None
    assert thickness.readings[0].not_given is not None
    kitade = load(EXAMPLES / "kitade-tojilo.yaml")
    assert span(kitade, "roof-1.rise#rule")[:2] == (16.0, 24.0)  # P5-p1-16: beside the drawn 36 in
    fujiwara = load(EXAMPLES / "fujiwara-bizen.yaml")
    assert span(fujiwara, "roof-1.rise")[:2] == (18.0, 27.0)
    assert span(fujiwara, "springline-1.at.by")[:2] == (33.0, 42.0)
    hollyweird = load(EXAMPLES / "hollyweird.yaml")
    assert span(hollyweird, "roof-2.rise")[:2] == (10.0, 14.375)
    hotchkiss = load(EXAMPLES / "hotchkiss-raw-clay.yaml")
    assert not any(n.startswith("trough") for n in hotchkiss.parts)
    assert any("side-stoking channels" in g.what for g in hotchkiss.gaps)
    for name, path in (
        ("kitade-tojilo", "chamber-1.walls.sides.layers[0].material"),
        ("singh-lowfire", "chamber.walls.wall.layers[0].material"),
    ):
        found = Resolver(load(EXAMPLES / f"{name}.yaml")).find(path)[0]
        assert isinstance(found, values.Valued)
        assert found.not_given is not None
    singh = load(EXAMPLES / "singh-lowfire.yaml")
    assert singh.firing is not None
    assert singh.firing.targets is not None
    top = singh.firing.targets["top"].temperature
    assert top is not None
    assert top.least is None


# ---- revision 4, R4-3: the audit compares every row by its path ---------------------------------


def _by_path(change: Change, *rows: tuple[str, ...]) -> list[str]:
    """The audit's errors on the min design, as a reference design, against a small ledger."""
    from kilndesigner.design2.audit import ledger_problems

    d = reference_min(change)
    return [f"{p.path}: {p.says}" for p in ledger_problems(d, _record(*rows)) if p.level == "error"]


def test_r4_3_a_row_s_field_names_its_paths() -> None:
    from kilndesigner.design2.audit import row_paths
    from kilndesigner.design2.ledger import parse_ledger

    text = _ledger_text(
        _cells("a", "3 ft", field="parts.box.width — the box's width {faces: inside}"),
        _cells("b", "3 ft", field="box.width ; arch.rise.most — two values"),
        _cells("c", "2", field="count:chamber — the chambers"),
        _cells("d", "3 ft", field="none — a part's source"),
        _cells("e", "3 ft", field="parts.box.width {faces: inside}"),
    )
    rows = parse_ledger(text, "min").rows
    assert [row_paths(r) for r in rows.values()] == [
        ["box.width"],
        ["box.width", "arch.rise.most"],
        ["count:chamber"],
        None,
        ["parts.box.width {faces: inside}"],  # not a path: reported as naming nothing
    ]


def test_r4_3_every_row_is_compared_by_its_path_cited_or_not() -> None:
    """A row is compared with the value at its path whether or not that value cites it: a band's
    end, a value, a count of parts; a path naming nothing is reported, to fix in the ledger."""
    band = {"status": "printed", "page": "p.9", "printed": "up to 6 in", "most": "6 in"}
    band |= {
        "most_source": {"status": "printed", "page": "p.9", "printed": "6", "ledger": ["min#1"]}
    }

    def rise(x: dict[str, Any]) -> None:
        x["parts"]["arch"]["rise"] = band

    end = _cells("the rise's most", "6 in", field="arch.rise.most — its most")
    assert _by_path(rise, end) == []
    wrong = {**band, "most": "7 in"}
    said = _by_path(lambda x: x["parts"]["arch"].update(rise=wrong), end)
    assert any(s.startswith("min#1: by its path arch.rise.most") for s in said), said
    nothing = _cells("the rise's most", "6 in", field="arch.crown.most — a path naming nothing")
    said = _by_path(rise, nothing)
    assert any("names nothing of the design" in s for s in said), said
    least = _cells("a least with no basis", "2 in", "assumed-no-basis", field="arch.rise.least")
    left = {"fact": "the rise's least", "why": "no basis", "limit": "none"}
    left |= {
        "source": {"status": "printed", "page": "p.9", "printed": "up to", "ledger": ["min#2"]}
    }

    def left_out(x: dict[str, Any]) -> None:
        rise(x)
        x["not_modelled"] = [left]

    assert not any(s.startswith("min#2") for s in _by_path(left_out, end, least))

    def least_given(x: dict[str, Any]) -> None:
        left_out(x)
        x["parts"]["arch"]["rise"] = {**band, "least": "2 in"}

    said = _by_path(least_given, end, least)
    assert any("min#2: by its path arch.rise.least" in s for s in said), said
    count = _cells("the chambers", "1", field="count:chamber — one chamber")
    assert not any("count:chamber" in s for s in _by_path(rise, end, count))
    two = _cells("the chambers", "2", field="count:chamber — two chambers")
    assert any("by its path count:chamber" in s for s in _by_path(rise, end, two))


def test_r4_3_a_value_that_claims_a_status_and_cites_no_row_is_an_error() -> None:
    """R4-3: in a reference design a value that claims a status cites its ledger row, and one
    that cites none is an error; a user's design is asked for no citation (final-fixes item 7)."""
    from kilndesigner.design2.audit import ledger_problems, uncited

    value = {"value": "36 in", "status": "printed", "page": "p.9", "printed": "3'"}
    d = reference_min(lambda x: x["parts"]["box"].update(width=value))
    found = [p for p in uncited(d) if p.path == "box.width"]
    assert [p.level for p in found] == ["error"]
    row = _cells("the box's width", "36 in", field="box.width — its width")
    said = [p for p in ledger_problems(d, _record(row)) if p.path == "box.width"]
    assert [(p.level, "cites no ledger row" in p.says) for p in said] == [("error", True)]
    cited = {**value, "ledger": ["min#1"]}
    d = reference_min(lambda x: x["parts"]["box"].update(width=cited))
    assert not any(p.path == "box.width" for p in uncited(d))
    assert not any(p.level == "error" for p in ledger_problems(d, _record(row)))
    user = build(lambda x: x["parts"]["box"].update(width=value))
    assert not any(p.path == "box.width" for p in ledger_problems(user, _record(row)))


def test_r4_3_a_part_copy_position_or_field_source_that_cites_no_row_is_an_error() -> None:
    """r4-3: a part's own source (that the part is in the kiln), a copy's, a position's whose place
    is given, and a field's own source (a relation the record states) cite their rows as a value
    does; a place not given claims none."""
    from kilndesigner.design2.audit import uncited

    drawn = {"status": "drawing", "page": "p.9", "figure": "Fig 1-1", "drawn": "as drawn"}
    cited = {**drawn, "ledger": ["min#1"]}

    def said(change: Change) -> dict[str, str]:
        return {p.path: p.says for p in uncited(reference_min(change)) if p.level == "error"}

    found = said(lambda x: x["parts"]["box"].update(source=drawn))
    assert "a part's own source claims a status (drawing)" in found["box.source"]
    assert "box.source" not in said(lambda x: x["parts"]["box"].update(source=cited))

    def copy_stoke(x: dict[str, Any]) -> None:
        x["parts"]["stoke"]["source"] = cited
        x["parts"]["stoke-2"] = {"kind": "opening", "like": "stoke", "source": drawn}

    assert "a copy's own source" in said(copy_stoke)["stoke-2.source"]
    place = {"from": "origin", "source": drawn}
    found = said(lambda x: x["parts"]["fb"].update(y_centre=place))
    assert "a position's source" in found["fb.y_centre.source"]
    unknown = {"not_given": {"kind": "not-printed"}, "source": drawn}
    assert "fb.y_centre.source" not in said(lambda x: x["parts"]["fb"].update(y_centre=unknown))
    found = said(lambda x: x["parts"]["fb"].update(field_sources={"fires": drawn}))
    assert "a field's own source" in found["fb.field_sources.fires"]
    fires = {"fires": cited}
    assert "fb.field_sources.fires" not in said(
        lambda x: x["parts"]["fb"].update(field_sources=fires)
    )


def test_r4_3_no_reference_prototype_holds_a_value_that_cites_no_row() -> None:
    """The prototypes' 412 values that claimed a status and cited no row (R4-3) each cite one now,
    a row added where the record had none (2026-11-24); so do their 184 parts, 73 copies, 305
    positions and 2 field sources (r4-3)."""
    from kilndesigner.design2.audit import uncited

    left = {name: len(uncited(load(EXAMPLES / f"{name}.yaml"))) for name in REFERENCE}
    assert left == dict.fromkeys(REFERENCE, 0)


# ---- revision 4, R4-4, R4-5, R4-7: patterns, splays and hosts -----------------------------------


def _stoke_row(axis: str) -> Change:
    def change(x: dict[str, Any]) -> None:
        x["parts"]["stoke"].update(
            count=2, pattern={"type": "row", "axis": axis, "first": "-9 in", "pitch": "12 in"}
        )

    return change


def test_r4_4_a_pattern_lies_in_its_face_s_plane() -> None:
    """r3-4's probes: a row along its face's own normal (x on a front, z in a floor) runs through
    the face, and so does a grid laid in plan on a wall; a row along the face (y) lies in it, and
    a grid in a floor."""
    build(_stoke_row("y"))
    refused(_stoke_row("x"), "row lies along x, fb's front's own normal: a pattern lies in its")
    grid = {"type": "grid", "first_x": "-24 in", "first_y": "-9 in", "along_x": 2, "along_y": 1}
    grid |= {"pitch_x": "6 in", "pitch_y": "18 in"}
    refused(
        lambda x: x["parts"]["stoke"].update(count=2, pattern=grid),
        "grid lies along x, fb's front's own normal",
    )

    def in_floor(pattern: dict[str, Any]) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["parts"]["stoke"].pop("z")
            x["parts"]["stoke"]["in"] = {"part": "fb", "face": "floor"}
            x["parts"]["stoke"].update(count=2, pattern=pattern)

        return change

    build(in_floor(grid))
    refused(
        in_floor({"type": "row", "axis": "z", "first": "floor", "pitch": "6 in"}),
        "row lies along z, fb's floor's own normal",
    )


def test_r4_5_a_length_varies_through_a_wall_by_depth() -> None:
    """c2-60's splayed door: its width at the hot face and at the cold, each station at its depth
    from the hot face (a plain length on no frame axis); a station placed on a frame axis is
    refused for a variation through the wall."""
    splay = {"value": "9 in", "faces": "clear"}
    splay |= {
        "varies": {
            "along": "through",
            "stations": {
                "hot": {"depth": "0 in", "value": "9 in"},
                "cold": {"depth": "4.5 in", "value": "12 in"},
            },
        }
    }
    d = build(lambda x: x["parts"]["stoke"].update(width=splay))
    assert write(parse(write(d))) == write(d)
    stoke = d.parts["stoke"]
    assert isinstance(stoke, parts.Opening)
    assert stoke.width is not None
    assert stoke.width.varies is not None
    at = {
        "value": "9 in",
        "varies": {"along": "through", "stations": {"hot": {"at": "1 in", "value": "9 in"}}},
    }
    refused(
        lambda x: x["parts"]["stoke"].update(width=at),
        "varies along through: station hot gives a depth from the hot face",
    )
    depth_on_x = {
        "value": "9 in",
        "varies": {"along": "x", "stations": {"a": {"depth": "1 in", "value": "9 in"}}},
    }
    refused(lambda x: x["parts"]["stoke"].update(width=depth_on_x), "station a gives a position")


def test_r4_7_a_part_fits_its_host() -> None:
    """c1-2's decision, r3-7's probes: a firebox within a chamber but wider than it, a setting
    longer than its chamber's inside and an opening wider than its face are refused; parts within
    their hosts load."""

    def inside(width: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            fb = x["parts"]["fb"]
            fb.update(lies="inside", within="box", shares=["back"], x_from="24 in", z_floor="floor")
            fb.update(width=width)
            x["parts"]["stoke"]["z"] = {"from": "floor", "by": "2 in"}  # on its face (R5-5)

        return change

    build(inside("18 in"))
    refused(inside("60 in"), "fb lies within box, but is at least 60.0 in along y, more than box's")

    def setting(length: str) -> Change:
        return lambda x: x["firing"].update(settings={"ware": {"chamber": "box", "length": length}})

    build(setting("40 in"))
    refused(setting("60 in"), "the setting ware is at least 60.0 in by its length, more than box")
    refused(
        lambda x: x["parts"]["stoke"].update(width="40 in"),
        "stoke is at least 40.0 in wide, more than fb's front across",
    )


# ---- revision 4, R4-6: an opening's open share means one thing ----------------------------------


def _states(*opens: Any) -> Change:
    return lambda x: x["parts"]["stoke"].update(states=[{"open": o} for o in opens])


EVERY_STATE = "an open share of 0–100 % is every state, not an uncertainty about one"


def test_r4_6_a_band_on_an_open_share_is_one_state_s_uncertainty() -> None:
    """r3-6: a band on an open share is uncertainty about one state, never a range of choices: 0 to
    100 % is every state, and is refused, on an opening or in a firing option. One state known to a
    band loads, a share not given loads, and so does a user's choice, an input with accepts."""
    build(_states("50 %"))
    build(_states({"least": "40 %", "most": "60 %"}))
    build(_states({"not_given": {"kind": "not-printed", "says": "opened or closed as needed"}}))
    choice = {"input": "required", "value": "50 %", "accepts": {"least": "0 %", "most": "100 %"}}
    build(_states(choice))
    refused(_states({"least": "0 %", "most": "100 %"}), EVERY_STATE)
    refused(_states("50 %", {"least": "0 %", "most": "100 %"}), EVERY_STATE)
    option = {
        "says": "the flue choked",
        "sets": {"stoke": [{"open": {"least": "0 %", "most": "1"}}]},
    }
    refused(lambda x: x["firing"].update(options={"choke": option}), EVERY_STATE)


def test_r4_6_the_owner_s_report_every_state_is_a_run_note() -> None:
    """The owner's 'report every state' is an instruction for the engine's run, a run note on the
    firing, never a band: it names the openings and dampers whose states it reports, and whose
    instruction it is; the states stay not given."""
    answer = {"record": "11-17-26-inputs.md §2", "date": "2026-11-17", "kind": "instruction"}
    answer["words"] = "Where the book is silent, report the result for each state; don't pick one."

    def note(about: list[str]) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["answers"] = {"mouth": answer}
            unsaid = {"not_given": {"kind": "not-printed", "says": "each state reported"}}
            x["parts"]["stoke"]["states"] = [{"open": unsaid}]
            said = {"says": "report the result for each state", "about": about}
            x["firing"]["run_notes"] = {
                "mouth": said | {"source": {"status": "owner", "owner": "mouth"}}
            }

        return change

    d = build(note(["stoke"]))
    assert d.firing is not None
    assert d.firing.run_notes is not None
    assert d.firing.run_notes["mouth"].about == ["stoke"]
    assert write(parse(write(d))) == write(d)
    refused(note(["nowhere"]), "firing.run_notes.mouth.about names 'nowhere', which isn't a part")
    build(note(["box"]))  # any part it concerns (Revision 5, Phase 4's gap), a chamber too


R4_6_KILNS = (
    "bidai",
    "church-skaelskor",
    "fujiwara-bizen",
    "hollyweird",
    "kitade-tojilo",
    "miravet",
)


def test_r4_6_the_six_prototypes_states_are_re_entered() -> None:
    """r3-6's six designs (24 bands from 0 to 100 %): the firer's choices are not given in the
    book's words (the Church's air and its steering shelves, Fujiwara's damper, Miravet's flues
    in the wood-chips stage), the owner's report-each-state is a run note (Bidai's and Fujiwara's
    fire mouths, Kitade's and Hollyweird's front air), and Miravet's back corner flues are open in
    the initial firing by the record's inference (row 54), a point, no longer a band's nominal."""
    from kilndesigner.design2.walk import nodes

    notes: dict[str, dict[str, list[str]]] = {}
    for kiln in R4_6_KILNS:
        d = load(EXAMPLES / f"{kiln}.yaml")
        assert d.firing is not None
        notes[kiln] = {k: n.about for k, n in (d.firing.run_notes or {}).items()}
        bands = [
            n.path
            for n in nodes(d)
            if isinstance(n.value, firing.State)
            and any(v.least is not None and v.most is not None for v in n.value.open.every())
        ]
        assert bands == [], kiln
    assert notes == {
        "bidai": {"mouth-states": ["air-opening", "stoking"]},
        "church-skaelskor": {},
        "fujiwara-bizen": {"mouth-states": ["air-duct"]},
        "hollyweird": {"front-air-closed": ["front-air", "grate-air"]},
        "kitade-tojilo": {"front-closing": ["air-holes"]},
        "miravet": {},
    }
    church = load(EXAMPLES / "church-skaelskor.yaml")
    pit = church.parts["pit-anagama"]
    assert isinstance(pit, parts.Opening)
    assert pit.states is not None
    unsaid = pit.states[0].open.not_given
    assert unsaid is not None
    assert unsaid.says is not None
    assert "'should be able to be opened or closed as needed' (p.180)" in unsaid.says
    flues = load(EXAMPLES / "miravet.yaml").parts["corner-flues"]
    assert isinstance(flues, parts.Opening)
    assert flues.members is not None
    for m in flues.members[2:]:
        assert m.states is not None
        first, chips = m.states[0].open, m.states[1].open
        assert first.value is not None
        assert (float(first.value.to("percent").magnitude), first.status) == (100.0, "inferred")
        assert first.ledger == ["miravet#54"]
        assert chips.not_given is not None


# ---- revision 4's minors (r3-10 to r3-19) -------------------------------------------------------


def test_r4_a_copy_renames_references_never_a_closed_list_s_word() -> None:
    """r3-10: a copy renames its base's name in references only. A fuel named wood (its fuel
    wood) and openings named mouth and vent (roles mouth and vent) copy with their words as
    written, and a reference to the part copied (its height worked from its own width) is the
    copy's."""

    def copies(x: dict[str, Any]) -> None:
        stoke = x["parts"].pop("stoke")
        x["parts"]["wood-b"] = {"kind": "fuel", "like": "wood"}
        height = {"derive": {"expr": "w", "inputs": {"w": "mouth.width"}}}
        x["parts"]["mouth"] = stoke | {"role": "mouth", "height": height}
        low = {"from": "floor", "by": "-3 in"}
        x["parts"]["mouth-b"] = {"kind": "opening", "like": "mouth", "z": low}
        x["parts"]["vent"] = stoke | {"role": {"status": "user", "value": "vent"}}
        lower = {"from": "floor", "by": "-2 in"}
        x["parts"]["vent-b"] = {"kind": "opening", "like": "vent", "z": lower}

    d = build(copies)
    fuel, mouth, vent = d.parts["wood-b"], d.parts["mouth-b"], d.parts["vent-b"]
    assert isinstance(fuel, parts.Fuel)
    assert isinstance(mouth, parts.Opening)
    assert isinstance(vent, parts.Opening)
    assert fuel.fuel.taken.value == "wood"
    assert (mouth.role.taken.value, vent.role.taken.value) == ("mouth", "vent")
    assert mouth.height is not None
    assert mouth.height.derive is not None
    assert mouth.height.derive.inputs["w"] == "mouth-b.width"


def test_r4_a_conditional_end_target_stands_beside_the_zone_s_own() -> None:
    """r3-11: two end targets at one place are refused, but one under a condition (a soak if the
    pots are saggared) stands beside the zone's own, and the translator leaves it out, said; a
    place is its words however cased or stopped ('at the top' and 'At the top.' are one)."""

    def soak(condition: str | None) -> Change:
        def change(x: dict[str, Any]) -> None:
            t: dict[str, Any] = {"zone": "box", "temperature": "2200 degF"}
            x["firing"]["targets"]["soak"] = t | ({"condition": condition} if condition else {})

        return change

    d = build(soak("if the pots are saggared"))
    said = {a.what: a for a in translate(d).approximations}
    assert "a target under a condition" in said["firing.targets.soak"].why
    refused(soak(None), "box has 2 end targets at one place")

    def placed(a: str, b: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["firing"]["targets"] = {
                "one": {"zone": "box", "position": a, "cone": "10"},
                "two": {"zone": "box", "position": b, "temperature": "2300 degF"},
            }

        return change

    build(placed("at the top", "at the bottom"))
    refused(placed("at the top", "At the top."), "box has 2 end targets at one place")


def test_r4_the_translator_says_the_hottest_only_after_comparing() -> None:
    """r3-12: a cone at one place and a temperature at another give v1 the cone, never 'the
    hottest' (nothing compares a cone with a temperature), and the temperature is said left out;
    a roof hole whose place isn't given goes to the chamber's centre, said so, never 'at its
    place'."""

    def mixed(x: dict[str, Any]) -> None:
        x["firing"]["targets"] = {
            "front": {"zone": "box", "x": "6 in", "cone": "6"},
            "rear": {"zone": "box", "x": "42 in", "temperature": "1400 degC"},
        }

    t = translate(build(mixed))
    assert t.document is not None
    assert t.document["firing"]["cone"] == "6"
    said = {a.what: a for a in t.approximations}
    assert "hottest" not in said["firing.targets.front"].why
    assert said["firing.targets.rear"].v1 == "left out"
    assert "a temperature isn't compared with a cone" in said["firing.targets.rear"].why

    def hole(x: dict[str, Any]) -> None:
        spy = {"kind": "opening", "role": "spy-hole", "in": {"part": "arch", "face": "crown"}}
        x["parts"]["spy"] = spy | {"shape": "circle", "diameter": "2 in", "count": 1}

    said = {a.what: a for a in translate(build(hole)).approximations}
    assert said["spy"].v1 == "through the roof at the chamber's centre along and across"
    assert "isn't given: v1 puts it at 0" in said["spy"].why


def test_r4_a_roof_s_crown_is_worked_from_its_springing_and_rise() -> None:
    """r3-14: a vault's crown where z_crown isn't written is its rise over its springing (MIN's
    30 in springline and 6 in rise: 36 in), so a datum placed at it resolves; over springings at
    two levels it is the rise over the one it is from (rise_from), which such a roof must name."""
    crown = Resolver(build()).face("arch", "crown").span().magnitudes("inch")
    assert _round(crown)[:2] == (36.0, 36.0)

    def datum(x: dict[str, Any]) -> None:
        x["datums"]["peak"] = {"axis": "z", "is": "the vault's crown", "at": "arch.crown"}

    peak = Resolver(build(datum)).datum("peak").span().magnitudes("inch")
    assert _round(peak)[:2] == (36.0, 36.0)

    def apart(rise_from: str | None) -> Change:
        def change(x: dict[str, Any]) -> None:
            arch = x["parts"]["arch"]
            arch["springings"]["right"]["z"] = {"from": "floor", "by": "32 in"}
            if rise_from is not None:
                arch["rise_from"] = rise_from

        return change

    high = Resolver(build(apart("right"))).face("arch", "crown").span().magnitudes("inch")
    assert _round(high)[:2] == (38.0, 38.0)
    refused(apart(None), "its springings differ in level")


def test_r4_an_owner_s_answer_by_key_answers_for_what_it_is_about() -> None:
    """r3-16's probe: an assumption resting on an unrelated owner's instruction ('use cone 6 for
    the test kilns', on a chamber's width) is refused. An instruction an assumption rests on says
    what it answers for (about), and a value outside it is refused; a value within it stands."""
    from kilndesigner.design2.sources import user_problems

    answer = {"record": "x.md", "date": "2026-11-01", "kind": "instruction"}
    answer["words"] = "use cone 6 for the test kilns"

    def rests(about: list[str] | None) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["answers"] = {"unrelated": answer | ({} if about is None else {"about": about})}
            x["parts"]["box"]["width"] = {
                "value": "36 in",
                "status": "assumed",
                "owner": "unrelated",
            }

        return change

    said = user_problems(build(rests(None)))
    assert any(
        "assumed on the owner's instruction unrelated: say what it answers" in p for p in said
    )
    said = user_problems(build(rests(["firing.targets"])))
    assert any(
        "rests on the owner's unrelated, which is about firing.targets, not it" in p for p in said
    )
    assert not any("unrelated" in p for p in user_problems(build(rests(["box"]))))


def test_r4_an_input_is_refused_in_a_reference_design() -> None:
    """r3-18: an input is a template's value, each user's to set; a reference design records the
    book's, so an input there is refused (A5)."""
    data = read_yaml((EXAMPLES / "electric-car-45.yaml").read_text(encoding="utf-8"))
    data["parts"]["chamber"]["length"]["input"] = "required"
    said = reference_problems(Design.model_validate(data))
    assert any("chamber.length is an input, a user's to set" in p for p in said)


# ---- revision 5, R5-1: a rule's range is its words', in every wording ---------------------------

R5_WORDINGS = [
    ("a rise of 4 to 6in. per foot of span", (4.0, 6.0)),
    ("walls 7in. (18cm) to 9in. (23cm) thick", (7.0, 9.0)),
    ("walls from 7in. to 9in. thick", (7.0, 9.0)),
    ("walls between 7 and 9in. thick", (7.0, 9.0)),
    ("walls 7in. or 9in. thick", (7.0, 9.0)),
    ("choose from 4½in. (11.5cm), 6¾in. (17cm) or 9in. (23cm)", (4.5, 9.0)),
    ("choose from 4½in., 6¾in. or 9in. (23cm) and over", (4.5, None)),
    ("walls seven to nine inches thick", (7.0, 9.0)),
    ("twenty-five to thirty courses", (25.0, 30.0)),
    ("walls of 7in.-9in.", (7.0, 9.0)),
    ("walls of 7–9in.", (7.0, 9.0)),
    ("when maximum temperature (cone 9-10) is reached", (9.0, 10.0)),
    ("the thickness built up to [5] to 6in.", (5.0, 6.0)),
    ("up to 6in. thick", (None, 6.0)),
    ("cannot be higher than 8ft (2.44m)", (None, 8.0)),
    ("should not exceed 48in. (122cm) in height", (None, 48.0)),
    ("no more than 12in. wide", (None, 12.0)),
    ("at least 9in. thick", (9.0, None)),
    ("a minimum of 9in.", (9.0, None)),
    ("9in. or more", (9.0, None)),
]
"""The book's wordings of a range or a limit (R5-1), each with the range it prints."""

R5_NOT_RANGES = [
    "spaced ¾in. (2cm) apart",
    "A 9 x 13in. (23 x 33cm) stoke hole",
    "a rise of 1-½ inches per foot",
    "a rise of 1 1/2in. per foot",
    "see Fig. 1-11 and Table 1-4",
    "as on pp.94–95",
    "a rise per foot of span (1 in 3 to 1 in 2)",
    "Figure 9-16 shows three 7in. (18cm) wall constructions",
    "it seemed about right",
]


@pytest.mark.parametrize(("words", "printed"), R5_WORDINGS)
def test_r5_1_a_rule_s_range_is_read_in_every_wording(
    words: str, printed: tuple[float | None, float | None]
) -> None:
    from kilndesigner.design2.rules import spans

    assert [s.ends() for s in spans(words)] == [printed]


@pytest.mark.parametrize("words", R5_NOT_RANGES)
def test_r5_1_a_number_figures_pages_and_restatements_aside_print_no_range(words: str) -> None:
    from kilndesigner.design2.rules import spans

    assert spans(words) == []


def test_r5_1_the_numbers_a_rule_prints_in_the_book_s_typography() -> None:
    from kilndesigner.design2.rules import numbers, points

    assert [p.value for p in numbers("a 9½in. wall, 1-½ in a foot, 1 1/2 in, six of them")] == [
        9.5,
        1.5,
        1.5,
        6.0,
    ]
    assert [p.value for p in numbers("(2) a 9in. (23cm) wall ([Fig.] 1-11) on p.41")] == [9.0]
    assert [p.value for p in points("a rise of 4 to 6in. a foot, 5in. as a rule")] == [5.0]


def _rule_on_width(rule: dict[str, Any], value: dict[str, Any] | None = None) -> list[str]:
    """Reference mode's problems on the box's width resting on a rule (MIN as a reference)."""
    width = {"value": "36 in", "status": "assumed", "rule": rule} if value is None else value
    d = reference_min(lambda x: x["parts"]["box"].update(width=width))
    return [p for p in reference_problems(d) if p.startswith("box.width")]


@pytest.mark.parametrize(("words", "printed"), R5_WORDINGS)
def test_r5_1_a_point_on_a_rule_printing_a_range_in_any_wording_is_refused(
    words: str, printed: tuple[float | None, float | None]
) -> None:
    """r4-1 (a): the point loads in no wording. With no range given the rule is refused for the
    range its words print; given it, the point is a choice inside it."""
    rule: dict[str, Any] = {"page": "p.9", "words": words, "condition": "a box"}
    rule |= {"meets": "it is one", "on": ["box"]}
    said = _rule_on_width(rule)
    assert any("prints a range in its words" in p for p in said), said
    lo, hi = printed
    ranged = rule | ({} if lo is None else {"least": f"{lo:g}"})
    ranged |= {} if hi is None else {"most": f"{hi:g}"}
    said = _rule_on_width(ranged)
    assert any("is a point chosen inside its rule's printed range" in p for p in said), said
    assert not any("prints a range in its words" in p for p in said), said


def test_r5_1_a_rules_entry_s_range_and_point_are_numbers_its_words_print() -> None:
    """r4-1 (b): p.296's least narrowed to 5.5 in a foot, a nominal at its top (6) or at a middle
    it doesn't print (5), and its span's 4 to 8 ft (the condition's) given as the rise's range are
    each refused; the entry as printed stands."""
    meets = {"key": "p296-rise", "meets": "a chamber kiln's arch", "on": ["arch"]}
    band = {"least": "4 in/ft", "most": "6 in/ft", "status": "assumed", "rule": meets}
    assert _rise(band, {"p296-rise": P296}) == []
    said = _rise({**band, "least": "5.5 in/ft"}, {"p296-rise": {**P296, "least": "5.5 in/ft"}})
    assert any("rules.p296-rise gives its least as 5.5 in/ft, which its words" in p for p in said)
    said = _rise(band, {"p296-rise": {**P296, "nominal": "6 in/ft"}})
    assert any("gives a nominal (6 in/ft) its words print only as a range's end" in p for p in said)
    said = _rise(band, {"p296-rise": {**P296, "nominal": "5 in/ft"}})
    assert any("gives its nominal as 5 in/ft, which its words don't print" in p for p in said)
    span = {"p296-rise": {**P296, "most": "8 in/ft"}}
    said = _rise({**band, "most": "8 in/ft"}, span)
    assert any("rules.p296-rise's range (4 in/ft–8 in/ft) isn't a range" in p for p in said), said


def test_r5_1_a_nominal_on_a_ranged_rule_is_its_point_or_a_point_of_its_own() -> None:
    """r4-1 (c): a nominal at the range's top, its source inferred from the value's own part or
    printed as the top, is refused; a point of its own (inferred from another fact, as Bidai's
    9½ in brick on p.99's 9 to 10 in) stands."""
    rules = {"p296-rise": P296}
    meets = {"key": "p296-rise", "meets": "a chamber kiln's arch", "on": ["arch"]}
    band = {"least": "4 in/ft", "most": "6 in/ft", "status": "assumed", "rule": meets}
    inferred = {"status": "inferred", "evidence": ["arch"]}
    said = _rise({**band, "nominal": "6 in/ft", "nominal_source": inferred}, rules)
    assert any("nominal (6 in/ft) is an end of its rule's range" in p for p in said), said
    printed = {"status": "printed", "page": "p.296", "printed": "6in."}
    said = _rise({**band, "nominal": "6 in/ft", "nominal_source": printed}, rules)
    assert any("nominal (6 in/ft) is an end of its rule's range" in p for p in said), said
    said = _rise({**band, "nominal": "5 in/ft", "nominal_source": inferred}, rules)
    assert any("nominal (5 in/ft) is inferred from the value itself" in p for p in said), said
    own = {"status": "inferred", "evidence": ["box.width"]}
    said = _rise({**band, "nominal": "5 in/ft", "nominal_source": own}, rules)
    assert not any("'s nominal (5 in/ft)" in p for p in said), said


def test_r5_1_a_rule_s_words_print_a_number_or_a_term_the_value_uses() -> None:
    """r4-1 (d): 'it seemed about right' prints no number and no term, as an inline rule with
    every field given; a word value's rule may print its term alone (p.18's intermediate brick)."""
    weak = {"page": "p.248", "words": "it seemed about right", "condition": "a kiln of this size"}
    weak |= {"meets": "this kiln is of this size", "on": ["box"]}
    said = _rule_on_width(weak)
    assert any("prints no number and no term it uses" in p for p in said), said
    termed = {"page": "p.18", "words": "an intermediate brick is well suited"}
    termed |= {"condition": "a potter's kiln", "meets": "it is one", "on": ["box"]}
    material = {"value": "intermediate firebrick", "status": "assumed", "rule": termed}

    def change(x: dict[str, Any]) -> None:
        x["parts"]["box"]["walls"]["sides"]["layers"][0]["material"] = material

    said = reference_problems(reference_min(change))
    assert not any("prints no number and no term" in p for p in said), said


def test_r5_1_a_rule_s_condition_is_checked_against_the_kiln_s_features() -> None:
    """A rule names the features its condition is checked against (on), each resolving; where
    the condition prints a range of their quantity they lie within it: MIN's box spans 3 ft, under
    p.296's 4 to 8 ft, a box of 60 in meets it."""
    rules = {"p296-rise": P296}
    band = {"least": "4 in/ft", "most": "6 in/ft", "status": "assumed"}
    said = _rise({**band, "rule": {"key": "p296-rise", "meets": "a chamber kiln"}}, rules)
    assert any("name the kiln's features its condition is checked against (on" in p for p in said)
    stray = {"key": "p296-rise", "meets": "a chamber kiln", "on": ["nowhere.width"]}
    said = _rise({**band, "rule": stray}, rules)
    assert any("checked against 'nowhere.width', which names nothing" in p for p in said), said
    span = {"key": "p296-rise", "meets": "a chamber kiln's arch", "on": ["box.width"]}
    said = _rise({**band, "rule": span}, rules)
    assert any("its condition's 4 ft–8 ft isn't met by box.width" in p for p in said), said

    def wide(x: dict[str, Any]) -> None:
        x["rules"] = rules
        x["parts"]["box"]["width"] = "60 in"
        k = {**band, "rule": span}
        x["parts"]["arch"]["rise"] = {
            "derive": {"expr": "w * k", "inputs": {"w": "box.width", "k": k}}
        }

    assert not any("isn't met by" in p for p in reference_problems(reference_min(wide)))


def test_r5_1_a_value_at_its_rule_s_condition_is_the_condition_read_back() -> None:
    """r4-2: p.41 limits a 9 in wall's height; a wall's thickness set at its 9 in is the condition
    read back, the least a limit allows, no value."""
    p41 = {"page": "p.41", "on": ["box"], "meets": "the wall stands under 8 ft"}
    p41["words"] = (
        "(2) an unsupported wall 9in. (23cm) thick, tied by alternate header and stretcher "
        "courses, cannot be higher than 8ft (2.44m)"
    )
    p41["condition"] = "an unsupported wall 9 in thick, its courses tied, no higher than 8 ft"
    thickness = {"value": "9 in", "status": "assumed", "rule": p41}

    def change(x: dict[str, Any]) -> None:
        x["parts"]["box"]["walls"]["sides"]["layers"][0]["thickness"] = thickness

    said = reference_problems(reference_min(change))
    assert any("thickness is its rule's condition (9" in p for p in said), said


def _ref_probe(name: str, change: Change) -> list[str]:
    """The reference problems a change to a prototype adds."""
    data = read_yaml((EXAMPLES / f"{name}.yaml").read_text(encoding="utf-8"))
    base = set(reference_problems(Design.model_validate(copy.deepcopy(data)).read_from(EXAMPLES)))
    change(data)
    return [
        p
        for p in reference_problems(Design.model_validate(data).read_from(EXAMPLES))
        if p not in base
    ]


def test_r5_1_the_adversary_s_rule_probes_are_refused() -> None:
    """probes4a's [R4-1 ...] probes on the electric car and Kitade, each refused now."""

    def walls(rule: dict[str, Any]) -> Change:
        # The car's side walls are not given since the fix pass (P5-p1-30): the probe puts back the
        # assumed 7 in they had, on the rule tried.
        assumed = {"status": "assumed", "value": "7 in", "reason": "the probe's", "rule": rule}
        return lambda x: x["parts"]["chamber"]["walls"]["sides"].update(thickness=assumed)

    weak = {"page": "p.248", "words": "it seemed about right", "condition": "a kiln of this size"}
    said = _ref_probe("electric-car-45", walls(weak | {"meets": "this kiln is of this size"}))
    assert any("prints no number and no term" in p for p in said), said

    def with_rule(x: dict[str, Any]) -> None:
        x.setdefault("rules", {})["p248-walls"] = {
            "page": "p.248",
            "figure": "Fig 9-16",
            "words": "Figure 9-16 shows three 7in. (18cm) wall constructions",
            "condition": "an electric kiln's wall",
        }
        walls({"key": "p248-walls", "meets": "it seemed right"})(x)

    said = _ref_probe("electric-car-45", with_rule)
    assert any("checked against (on" in p for p in said), said
    for words, _ in R5_WORDINGS[:7]:
        rule = {"page": "p.248", "words": words, "condition": "an electric kiln's wall"}
        rule |= {"meets": "an electric kiln (p.244)", "on": ["elements"]}
        assert any("prints a range" in p for p in _ref_probe("electric-car-45", walls(rule))), words

    def k(**fields: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["parts"]["roof-1"]["rise"]["readings"][0]["derive"]["inputs"]["k"].update(fields)

        return change

    def table(**fields: str) -> Change:
        return lambda x: x["rules"]["p296-rise"].update(fields)

    said = _ref_probe(
        "kitade-tojilo", lambda x: (table(least="5.5 in/ft")(x), k(least="5.5 in/ft")(x))
    )
    assert any("gives its least as 5.5 in/ft" in p for p in said), said
    for point in ("6 in/ft", "5 in/ft"):
        said = _ref_probe(
            "kitade-tojilo", lambda x, p=point: (table(nominal=p)(x), k(nominal=p)(x))
        )
        assert any("rules.p296-rise gives" in p and point in p for p in said), said
    source = {"nominal": "6 in/ft"}

    def inferred_top(x: dict[str, Any]) -> None:
        k(**source)(x)
        x["parts"]["roof-1"]["rise"]["readings"][0]["derive"]["inputs"]["k"]["nominal_source"] = {
            "status": "inferred",
            "evidence": ["roof-1"],
        }

    said = _ref_probe("kitade-tojilo", inferred_top)
    assert any("is an end of its rule's range" in p for p in said), said
    limit = {"page": "p.41", "on": ["chamber"], "meets": "the side walls stand under 8 ft"}
    limit["words"] = "(2) an unsupported wall 9in. (23cm) thick ... cannot be higher than 8ft"
    limit["condition"] = "an unsupported wall 9 in thick, no higher than 8 ft"

    def at_limit(x: dict[str, Any]) -> None:
        walls(limit)(x)
        x["parts"]["chamber"]["walls"]["sides"]["thickness"]["value"] = "9 in"

    said = _ref_probe("electric-car-45", at_limit)
    assert any("is its rule's condition (9" in p for p in said), said


def test_r5_1_every_prototype_rule_is_its_words_and_names_what_it_is_checked_against() -> None:
    """Every rules entry of every prototype read by its words (its range and point as printed),
    and every rule a reference prototype cites naming the features it is checked against."""
    from kilndesigner.design2.sources import RULE_FIELDS, entry_problems
    from kilndesigner.design2.walk import nodes

    entries = cited = 0
    for name in LOADED:
        d = load(EXAMPLES / f"{name}.yaml")
        for key, e in d.rules.items():
            entries += 1
            assert entry_problems(key, {f: getattr(e, f) for f in RULE_FIELDS}) == [], key
        for node in nodes(d):
            rule = getattr(node.value, "rule", None)
            if isinstance(rule, values.Rule) and d.mode == "reference":
                cited += 1
                assert rule.on, f"{name}: {node.path}"
    # a variant's own citations are its worked design's; R5-2 took four (the three walls at
    # p.41's limit and Hollyweird's front grate on p.117's rule, each now not given), and r5a-10
    # dropped 8 unused rules across the prototypes
    assert (entries, cited) == (41, 73)


# ---- revision 5, R5-9: follows and borrowing (Phase 4's PNW and wood groups) --------------------


def _text(change: Change) -> str:
    return write(build(change))


def _lent(path: str, value: Any, kiln: str = "lender", **more: Any) -> dict[str, Any]:
    lent = {"kiln": kiln, "path": path, "value": "its box", "why": "the book: 'the same kiln'"}
    out = {"status": "assumed", "borrowed": lent, **more}
    return out | ({"value": value} if not isinstance(value, dict) else value)


def test_r5_9_a_variant_s_borrowed_values_are_checked_and_a_path_reaches_into_a_variant(
    tmp_path: Path,
) -> None:
    """A 99 in borrowed in a variant against the lender's 36 in is refused (it loaded unchecked);
    a value borrowed from the lender's variant (variants.wide.box.width) is that variant's."""
    wide = {"wide": {"says": "wider", "set": {"box.width": "40 in"}}}
    lender = _text(lambda x: x.update(name="lender", variants=wide))

    def borrower(path: str, value: str) -> str:
        mine = {"mine": {"says": "the lender's", "set": {"box.width": _lent(path, value)}}}
        return _text(lambda x: x.update(name="borrower", variants=mine))

    folder = _designs(tmp_path, {"lender": lender, "borrower": borrower("box.width", "99 in")})
    with pytest.raises(ValueError, match=r"variants\.mine: box\.width borrows lender's box\.width"):
        load(folder / "borrower.yaml")
    _designs(tmp_path, {"borrower": borrower("variants.wide.box.width", "40 in")})
    assert load(folder / "borrower.yaml").variants["mine"].set
    for path, value, said in (
        ("variants.wide.box.width", "41 in", "the value differs"),
        ("variants.narrow.box.width", "40 in", "there is no variant narrow there"),
    ):
        _designs(tmp_path, {"borrower": borrower(path, value)})
        with pytest.raises(ValueError, match=said):
            load(folder / "borrower.yaml")


def test_r5_9_a_borrowed_value_is_compared_like_with_like(tmp_path: Path) -> None:
    """A reading borrowed with its faces outside (45 in over MIN's 4½ in walls) agrees as written
    with the lender's written outside reading, and its inside one as resolved; written alike but
    with other faces it is refused."""
    printed = {"status": "printed", "page": "p.1", "printed": "45"}
    readings = [
        {"id": "site", "value": "45 in", "faces": "outside", "taken": True, **printed},
        {"id": "inside", "value": "36 in", "faces": "inside", **printed},
    ]
    lender = _text(
        lambda x: (x.update(name="lender"), x["parts"]["box"].update(width={"readings": readings}))
    )

    def borrower(faces: str) -> str:
        mine = [
            {"id": "site", "taken": True, **_lent("box.width#site", "45 in", faces=faces)},
            {"id": "inside", **_lent("box.width#inside", "36 in", faces="inside")},
        ]
        return _text(
            lambda x: (
                x.update(name="borrower"),
                x["parts"]["box"].update(width={"readings": mine}),
            )
        )

    folder = _designs(tmp_path, {"lender": lender, "borrower": borrower("outside")})
    assert span(load(folder / "borrower.yaml"), "box.width")[:2] == (36.0, 36.0)
    _designs(tmp_path, {"borrower": borrower("inside")})
    with pytest.raises(
        ValueError, match=r"box\.width\.readings\[0\] borrows lender's box\.width#site"
    ):
        load(folder / "borrower.yaml")


def test_r5_9_a_cone_band_is_borrowed_word_for_word(tmp_path: Path) -> None:
    band = {"least": "012", "most": "010"}
    lender = _text(
        lambda x: (x.update(name="lender"), x["firing"]["targets"]["top"].update(cone=band))
    )

    def borrower(least: str) -> str:
        cone = _lent("firing.targets.top.cone", {"least": least, "most": "010"})
        return _text(
            lambda x: (x.update(name="borrower"), x["firing"]["targets"]["top"].update(cone=cone))
        )

    folder = _designs(tmp_path, {"lender": lender, "borrower": borrower("012")})
    load(folder / "borrower.yaml")
    _designs(tmp_path, {"borrower": borrower("011")})
    with pytest.raises(ValueError, match="the words differ"):
        load(folder / "borrower.yaml")


FOLLOWER = """
schema: 2
name: follower
mode: user
follows: {design: base, drop: [box.says, questions.ring, variants.wide, 'not_modelled[0]']}
parts:
  box: {floor: {surface: flat}}
firing:
  targets: {top: {cone: '6'}}
rules: {p10: {page: p.10, words: 'a 9in. wall', condition: a wall}}
not_modelled:
- {fact: the follower's fact, why: its own}
"""


def _base_with_tables() -> str:
    def change(x: dict[str, Any]) -> None:
        x["name"] = "base"
        x["parts"]["box"]["says"] = "the base's box"
        x["questions"] = {"ring": {"ask": "which ring?"}, "keep": {"ask": "kept?"}}
        x["variants"] = {"wide": {"says": "wider", "set": {"box.width": "40 in"}}}
        x["rules"] = {"p9": {"page": "p.9", "words": "a 3ft. box", "condition": "a box"}}
        x["not_modelled"] = [
            {"fact": "the base's first fact", "why": "dropped"},
            {"fact": "the base's second fact", "why": "kept"},
        ]

    return _text(change)


def test_r5_9_follows_merges_by_key_at_every_depth_and_drops_by_path(tmp_path: Path) -> None:
    """A follower restates one key of a nested field (the box's floor's surface, the top target's
    cone) and keeps the rest (the floor's stretches, the target's zone, the draft); it drops a
    part's field, a question, a variant and a not_modelled entry by path; its rules and its
    not_modelled entries add to the base's."""
    folder = _designs(tmp_path, {"base": _base_with_tables(), "follower": FOLLOWER})
    d = load(folder / "follower.yaml")
    box = d.parts["box"]
    assert isinstance(box, parts.Chamber)
    assert box.says is None
    assert box.floor.surface is not None
    assert box.floor.surface.taken.value == "flat"
    assert list(box.floor.stretches) == ["all"]
    assert d.firing is not None
    assert d.firing.targets is not None
    assert (d.firing.targets["top"].zone, d.firing.targets["top"].cone.value) == ("box", "6")  # type: ignore[union-attr]
    assert d.firing.draft.kinds == ["cross"]
    assert list(d.questions) == ["keep"]
    assert d.variants == {}
    assert sorted(d.rules) == ["p10", "p9"]
    assert [nm.fact for nm in d.not_modelled] == ["the base's second fact", "the follower's fact"]
    bad = FOLLOWER.replace("not_modelled[0]", "not_modelled[5]")
    _designs(tmp_path, {"follower": bad})
    with pytest.raises(ValueError, match=r"drops not_modelled\[5\], which isn't in it"):
        load(folder / "follower.yaml")


def _owned(words: str, row: str) -> dict[str, Any]:
    owner = {"record": "inputs §1", "date": "2026-11-24", "words": words}
    return {"status": "owner", "owner": owner, "ledger": [row]}


def test_r5_9_follows_input_and_accepts_take_sources_that_cite_rows(tmp_path: Path) -> None:
    """The follows link, an input and its accepted range each take a source of their own, citing
    its ledger rows, which the audit compares; an input may start with no value, each user's to
    set (not given, user-sets)."""
    from kilndesigner.design2.audit import ledger_problems

    follows = {"design": "base", "source": _owned("a version of it", "follower#1")}
    cone = {"input": "required", "input_source": _owned("each user sets it", "follower#2")}
    cone["accepts"] = {"least": "6", "most": "10", "source": _owned("6 to 10", "follower#3")}
    data = {"schema": 2, "name": "follower", "mode": "user", "follows": follows}
    data["firing"] = {"targets": {"top": {"cone": cone}}}
    folder = _designs(tmp_path, {"base": _base_with_tables(), "follower": yaml_flow(data)})
    d = load(folder / "follower.yaml")
    assert d.firing is not None
    assert d.firing.targets is not None
    top = d.firing.targets["top"].cone
    assert top is not None
    assert top.not_given is not None
    assert (top.not_given.kind, top.input) == ("user-sets", "required")
    rows = (
        _cells("the version", "base", "owner", field="none — follows"),
        _cells("what each user sets", "required", "owner"),
        _cells("the range accepted", "cone-6..cone-10", "owner"),
    )
    found = ledger_problems(d, _record(*rows, kiln="follower"), "follower")
    assert [p for p in found if p.level == "error"] == [], found
    refused(
        lambda x: x["parts"]["box"].update(length={"not_given": {"kind": "user-sets"}}),
        "not given, user-sets, is a template's input",
    )


def yaml_flow(x: Any) -> str:
    """Data as YAML flow text (JSON is YAML 1.2)."""
    import json

    return json.dumps(x)


def test_r5_9_the_audit_reads_variants_follows_and_the_ledger_s_figures(tmp_path: Path) -> None:
    """A finding cited only in a variant is cited; one taken through follows is the base's,
    neither checked again nor asked of the follower; a figure the kiln's ledger names isn't
    reported as missing from its record; a pending mark in a part a variant adds is reported."""
    from kilndesigner.design2.audit import Record, audit
    from kilndesigner.design2.ledger import parse_ledger

    decisions = {
        "g9-1": {"kiln": "follower", "state": "accept", "fix": "the variant's"},
        "g9-2": {"kiln": "base", "state": "accept", "fix": "the base's"},
    }
    ledger = _ledger_text(_cells("a figure's fact", "1", field="none — Fig 9-9"))
    record = Record(decisions=decisions, ledgers={"follower": parse_ledger(ledger, "follower")})
    length = {"value": "48 in", "status": "printed", "page": "p.1", "printed": "4'"}
    base = _text(
        lambda x: (
            x.update(name="base"),
            x["parts"]["box"].update(length=length | {"findings": ["g9-2"]}),
        )
    )
    drawn = {"status": "drawing", "page": "p.9", "figure": "Fig 9-9", "drawn": "a spy hole"}
    spy = {"kind": "opening", "role": "spy-hole", "in": {"part": "box", "face": "back"}}
    spy |= {"diameter": "2 in", "count": 1, "source": drawn | {"confirm": {"pending": "a look"}}}
    width = {"value": "40 in", "status": "printed", "page": "p.1", "printed": "40"}
    wide = {
        "says": "wider",
        "set": {"box.width": width | {"findings": ["g9-1"]}},
        "add": {"spy": spy},
    }
    data = {"schema": 2, "name": "follower", "mode": "user", "follows": "base"}
    folder = _designs(
        tmp_path, {"base": base, "follower": yaml_flow(data | {"variants": {"wide": wide}})}
    )
    said = [
        (p.level, p.path, p.says) for p in audit(load(folder / "follower.yaml"), record, "follower")
    ]
    assert not any("g9-1" in s or "g9-2" in s for _, _, s in said), said
    assert not any("Fig 9-9 isn't named" in s for _, _, s in said), said
    assert ("check", "variant wide: spy.source", "pending: a look") in said, said


def test_r5_9_a_closed_list_of_whole_numbers_reads_a_count_row_and_by_path_names_root_fields() -> (
    None
):
    """A supply's phase (1 or 3) against its count row; a row naming a root field (units), and
    one naming a field by the name the YAML writes (a datum's 'is')."""
    from kilndesigner.design2.audit import ledger_problems

    phase = {"value": 3, "status": "printed", "page": "p.9", "printed": "three-phase"}
    supply = {"voltage": "240 V", "phase": phase | {"ledger": ["min#1"]}}
    heat = {"kind": "elements", "in": [{"part": "box", "face": "left"}], "supply": supply}
    d = reference_min(lambda x: x["parts"].update(heat=heat))
    rows = (
        _cells("the phase", "3"),
        _cells("the units", "us", field="units — the units"),
        _cells("the floor datum", '"the floor"', field="floor.is — what it is"),
    )
    found = [
        f"{p.path}: {p.says}"
        for p in ledger_problems(d, _record(*rows))
        if p.level == "error" and ("by its path" in p.says or p.path == "heat.supply.phase")
    ]
    assert found == [], found
    said = [p.says for p in ledger_problems(d, _record(_cells("the phase", "1")))]
    assert any("the row gives 1" in s for s in said), said


@pytest.mark.parametrize(
    ("reason", "refused_"),
    [
        ("kept from round 2", True),
        ("as the review's round 3 had it", True),
        ("the owner's answer, 10-30-26.md round 4", False),
        ("read by blind round 4 (B4-29)", False),
    ],
)
def test_r5_9_the_prose_guard_refuses_a_review_s_round_only(reason: str, refused_: bool) -> None:
    from kilndesigner.design2.sources import text_problems

    value = {
        "value": "36 in",
        "status": "printed",
        "page": "p.9",
        "printed": "3'",
        "reason": reason,
    }
    said = text_problems(build(lambda x: x["parts"]["box"].update(width=value)))
    assert bool([p for p in said if p.startswith("box.width.reason")]) == refused_, said


# ---- revision 5, R5-10: open bands, open readings on every field, the small gaps ---------------


def test_r5_10_an_open_ended_band_carries_through_the_arithmetic_its_open_end_open() -> None:
    """Updraft test 1's '5 ft-plus' less itself cancels (∞ − ∞ is no longer refused), and plus a
    foot its open end stays open; a design springing its arch from an open-ended level loads, and
    its translation refuses with its cause or translates, never raises."""
    from kilndesigner.design2.bands import add, band, const, sub
    from kilndesigner.units import Q_

    x = band("x", Q_(5.0, "ft"), None, None)
    assert sub(x, x).bounds()[:2] == (0.0, 0.0)
    lo, hi, _ = add(x, const(Q_(1.0, "ft"))).bounds()
    assert (round(lo / 0.3048, 6), hi) == (6.0, math.inf)
    open_level = {"from": "floor", "by": {"least": "30 in"}}
    d = build(lambda x: x["datums"]["springline"].update(at=open_level))
    t = translate(d)
    assert t.refused is None or isinstance(t.refused, str)


def _open(*values: Any) -> dict[str, Any]:
    readings = [{"id": f"r{i}", "value": v} for i, v in enumerate(values)]
    return {"readings": readings, "question": "which"}


def test_r5_10_readings_with_none_taken_stand_on_every_field() -> None:
    """A roof's span read two ways (the oil drip's along or across) and an opening's count read
    two ways (Sturt's six or eight) stay open, none taken, as a closed list's choice does; a
    consumer that needs one value refuses, naming the open question."""

    def asked(x: dict[str, Any]) -> None:
        x["questions"] = {"which": {"ask": "which way, how many?"}}

    spans = build(lambda x: (asked(x), x["parts"]["arch"].update(spans=_open("across", "along"))))
    arch = spans.parts["arch"]
    assert isinstance(arch, parts.Roof)
    assert arch.spans is not None
    assert arch.spans.open
    count = build(lambda x: (asked(x), x["parts"]["stoke"].update(count=_open(6, 8))))
    stoke = count.parts["stoke"]
    assert isinstance(stoke, parts.Opening)
    assert stoke.count is not None
    assert stoke.count.open
    with pytest.raises(OpenConflictError, match="none of its readings taken"):
        Resolver(count).value(stoke.count, "stoke.count")
    for d in (spans, count):  # the translator takes one reading and says so (ADR 0018, C1)
        t = translate(d)
        assert t.refused is not None or t.document is not None


@pytest.mark.parametrize(
    ("text", "least", "most"),
    [("0.85", 0.85, 0.85), ("2½", 2.5, 2.5), ("½..1 cone", 0.5, 1.0), ("0.5..1", 0.5, 1.0)],
)
def test_r5_10_the_ledger_grammar_reads_a_plain_number_that_isn_t_whole(
    text: str, least: float, most: float
) -> None:
    from kilndesigner.design2.ledger import read_value

    v = read_value(text)
    assert v.kind == "quantity"
    assert v.least is not None
    assert v.most is not None
    assert (float(v.least.magnitude), float(v.most.magnitude)) == (least, most)  # type: ignore[union-attr]
    assert read_value("3").kind == "count"
    assert read_value("10 cone").kind == "cone"


def test_r5_10_a_loop_s_first_member_and_a_restraint_s_count_and_levels() -> None:
    """p.171's ports 6 to 12 in from the corners (a loop's first), and a restraint's count and
    the heights it holds at."""
    loop: dict[str, Any] = {"type": "loop", "around": "box", "inset": "3 in", "z": "floor"}
    loop["first"] = {"least": "6 in", "most": "12 in"}

    def ports(x: dict[str, Any]) -> None:
        x["parts"]["ports"] = {
            "kind": "opening",
            "role": "burner-port",
            "in": {"part": "box", "face": "floor"},
            "diameter": "2 in",
            "count": 4,
            "pattern": loop,
        }
        x["parts"]["bands"] = {
            "kind": "restraint",
            "holds": ["box"],
            "by": "iron-bands",
            "count": 2,
            "z_levels": {"low": "floor", "high": "springline"},
        }

    d = build(ports)
    pattern = d.parts["ports"].pattern  # type: ignore[union-attr]
    assert isinstance(pattern, parts.Loop)
    assert pattern.first is not None
    bands = d.parts["bands"]
    assert isinstance(bands, parts.Restraint)
    assert bands.z_levels is not None
    assert list(bands.z_levels) == ["low", "high"]


# ---- revision 5, R5-11: a reference follower takes a value only where its own ledger states it ---


def _cite_base(path: str) -> Change:
    """A change citing base#1 on the record at a path of MIN (its value or its source)."""

    def change(x: dict[str, Any]) -> None:
        x["mode"] = "reference"
        x["name"] = "base"
        x["reference"] = {"book": "The Kiln Book", "pages": "p.1", "kiln": "base"}
        x["not_modelled"] = [{"fact": "a fact", "why": "kept", "source": dict(PRINTED)}]
        x["gaps"] = [{"what": "the spy holes", "kind": "not-drawn", "source": dict(PRINTED)}]
        x["firing"]["targets"]["top"]["cone"] = {"value": "10", "series": "orton", **PRINTED}
        x["datums"]["floor"]["source"] = dict(PRINTED)
        x["parts"]["box"]["width"] = {"value": "36 in", "faces": "inside", **PRINTED}
        x["parts"]["box"]["floor"]["lining"] = {"thickness": {"value": "4.5 in", **PRINTED}}
        here: Any = x
        for tok in re.split(r"\.|\[(\d+)\]", path):
            if tok:
                here = here[int(tok)] if tok.isdigit() else here[tok]
        here["ledger"] = ["base#1"]

    return change


PRINTED = {"status": "printed", "page": "p.1", "printed": "as printed"}

R5_11_INHERITED = [
    ("a part's field", "parts.box.width", "box.width"),
    ("a part's nested field", "parts.box.floor.lining.thickness", "box.floor.lining.thickness"),
    ("a datum", "datums.floor.source", "floor.source"),
    ("the firing, at depth", "firing.targets.top.cone", "firing.targets.top.cone"),
    ("a not_modelled entry", "not_modelled[0].source", "not_modelled[0].source"),
    ("a gap", "gaps[0].source", "gaps[0].source"),
]
"""Every kind of record a follower takes from its base (follows.merged's): a part's field, a field
of a part's field, a table's entry (a datum), a record's field at depth (the firing), and a list's
entry (not_modelled, gaps)."""


@pytest.mark.parametrize(("kind", "where", "path"), R5_11_INHERITED)
def test_r5_11_a_reference_follower_takes_a_value_only_where_its_own_ledger_states_it(
    tmp_path: Path, kind: str, where: str, path: str
) -> None:
    """In reference mode, a record taken through follows that cites only the base's row is an
    error; citing a row of the follower's own ledger too, it stands; a user's follower takes its
    base's values as its starting point."""
    from kilndesigner.design2.audit import taken_problems

    base = _text(_cite_base(where))
    ref = {"book": "The Kiln Book", "pages": "p.1", "kiln": "kit"}
    follower = {
        "schema": 2,
        "name": "kit",
        "mode": "reference",
        "follows": "base",
        "reference": ref,
    }
    folder = _designs(tmp_path, {"base": base, "kit": yaml_flow(follower)})
    d = load(folder / "kit.yaml")
    said = {p.path: p.says for p in taken_problems(d, "kit")}
    assert "taken through follows from base" in said.get(path, ""), (kind, said)
    both = base.replace("['base#1']", "['base#1', 'kit#1']").replace("[base#1]", "[base#1, kit#1]")
    _designs(tmp_path, {"base": both})
    assert path not in {p.path for p in taken_problems(load(folder / "kit.yaml"), "kit")}
    user = {k: v for k, v in follower.items() if k != "reference"} | {"mode": "user"}
    _designs(tmp_path, {"base": base, "kit": yaml_flow(user)})
    assert taken_problems(load(folder / "kit.yaml"), "kit") == []


def test_r5_11_drop_takes_a_firing_s_runs_and_observations(tmp_path: Path) -> None:
    """A kit leaves its base's recorded firings and observations out by path, where it blanked
    them with {}."""

    def base(x: dict[str, Any]) -> None:
        x["name"] = "base"
        x["firing"]["observations"] = {"glow": {"says": "an even glow", "about": ["box"]}}

    follower: dict[str, Any] = {"schema": 2, "name": "kit", "mode": "user"}
    follower["follows"] = {"design": "base", "drop": ["firing.observations"]}
    folder = _designs(tmp_path, {"base": _text(base), "kit": yaml_flow(follower)})
    d = load(folder / "kit.yaml")
    assert d.firing is not None
    assert not d.firing.observations


# ---- revision 5, R5-3: the parts and relations are ledger facts ---------------------------------


def test_r5_3_every_source_that_claims_a_status_cites_a_row_by_type() -> None:
    """No exemptions (R5-3): a datum's, a springing's, a surface's, a floor stretch's, a stage's,
    an event's, a constant's and a nominal's own source each cite their rows, as a value does;
    the sources table's blocks and the shared constants stay the values' to cite."""
    from kilndesigner.design2.audit import uncited

    drawn = {"status": "drawing", "page": "p.9", "figure": "Fig 1-1", "drawn": "as drawn"}

    def every(x: dict[str, Any]) -> None:
        x["datums"]["floor"]["source"] = dict(drawn)
        x["parts"]["arch"]["springings"]["left"]["source"] = dict(drawn)
        x["parts"]["stoke"]["in"]["source"] = dict(drawn)
        x["parts"]["box"]["floor"]["stretches"]["all"]["source"] = dict(drawn)
        k = {"value": "0.5", **drawn}
        x["parts"]["arch"]["rise"] = {
            "derive": {"expr": "w * k", "inputs": {"w": "box.width", "k": k}}
        }
        x["sources"] = {"block": dict(drawn)}

    found = {p.path for p in uncited(reference_min(every)) if p.level == "error"}
    for path in (
        "floor.source",
        "arch.springings.left.source",
        "stoke.in.source",
        "box.floor.stretches.all.source",
        "arch.rise.derive.inputs.k",
    ):
        assert path in found, (path, found)
    assert not any(p.startswith("sources.") for p in found)


def test_r5_3_a_part_cites_the_row_that_names_it_and_the_row_is_cited_by_it() -> None:
    """A part's own source cites a row naming it (its field names <part>.source): a duplicate
    citing the original's row is caught, and so is a part row its part doesn't cite."""
    from kilndesigner.design2.audit import ledger_problems

    drawn = {"status": "drawing", "page": "p.9", "figure": "Fig 1-1", "drawn": "the stoke hole"}

    def parts_cite(*extra: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["parts"]["stoke"]["source"] = drawn | {"ledger": ["min#1"]}
            x["parts"]["fb"]["source"] = dict(drawn)  # a source citing none of the rows
            for name in extra:
                x["parts"][name] = copy.deepcopy(x["parts"]["stoke"])

        return change

    def errors(change: Change, *rows: tuple[str, ...]) -> list[str]:
        found = ledger_problems(reference_min(change), _record(*rows))
        return [f"{p.path}: {p.says}" for p in found if p.level == "error"]

    row = _cells("the stoke hole", '"a stoke hole"', "drawing", field="stoke.source — it")
    said = errors(parts_cite(), row)
    assert not any("naming it" in s or "doesn't cite it" in s for s in said), said
    said = errors(parts_cite("stoke-2"), row)
    assert any(s.startswith("stoke-2.source: cites no row naming it") for s in said), said
    other = _cells("a fire box", '"a fire box"', "drawing", field="fb.source — it")
    said = errors(parts_cite(), row, other)
    assert any(s.startswith("min#2: names fb.source, which doesn't cite it") for s in said), said


def test_r5_3_a_count_row_compares_the_design_s_count_of_its_kind_exactly() -> None:
    """count:<kind> and count:<kind>:<role>: a part added or dropped disagrees with the row."""
    from kilndesigner.design2.audit import ledger_problems

    def stokes(n: int) -> Change:
        def change(x: dict[str, Any]) -> None:
            for i in range(2, n + 1):
                x["parts"][f"stoke-{i}"] = {"kind": "opening", "like": "stoke"}

        return change

    row = _cells("the stoke holes", "2", field="count:opening:stoke-hole — two")
    chambers = _cells("the chamber", "1", field="count:chamber — one")
    for n, ok in ((2, True), (3, False), (1, False)):
        found = ledger_problems(reference_min(stokes(n)), _record(row, chambers))
        said = [p.says for p in found if "by its path count" in p.says]
        assert (said == []) == ok, (n, said)


def test_r5_3_a_relation_the_record_states_cites_its_row_and_a_change_is_an_error() -> None:
    """A firebox's fires, an opening's joins and serves, a part's within: each given in a
    reference design cites its row on its own source, and the audit compares the words, a
    change an error."""
    from kilndesigner.design2.audit import ledger_problems, relation_problems_

    drawn = {"status": "drawing", "page": "p.9", "figure": "Fig 1-1", "drawn": "the box fired"}

    def sourced(x: dict[str, Any]) -> None:
        x["parts"]["fb"]["source"] = drawn | {"ledger": ["min#2"]}

    said = {p.path: p.says for p in relation_problems_(reference_min(sourced))}
    assert "states its fires (box) with no row" in said["fb.fires"], said

    def fires(x: dict[str, Any]) -> None:
        sourced(x)
        x["parts"]["fb"]["field_sources"] = {"fires": drawn | {"ledger": ["min#1"]}}

    assert relation_problems_(reference_min(fires)) == []
    part = _cells("the firebox", '"a firebox"', "drawing", field="fb.source — it")
    for written, ok in (("[box]", True), ("[fb]", False)):
        row = _cells("the firebox fires the box", written, "drawing", field="fb.fires — it")
        found = ledger_problems(reference_min(fires), _record(row, part))
        bad = [p for p in found if p.level == "error" and "min#1" in p.says]
        assert (bad == []) == ok, (written, bad)


# ---- revision 5, R5-4: every value compared, nominals and variants included ---------------------


@pytest.mark.parametrize(
    ("text", "kind", "nominal"),
    [
        ("9..10 in ~9.5", "quantity", "9.5 in"),
        ("..56 in ~50", "quantity", "50 in"),
        ("18.. in ~20", "quantity", "20 in"),
        ("9.1..14.3 percent ~12.5", "quantity", "12.5 percent"),
        ("0.44..0.58 m ~0.525", "quantity", "0.525 m"),
        ("½..1 cone ~0.75", "quantity", "0.75 dimensionless"),
        ("'1:11'..'1:7' ~'1:8'", "ratio", "0.125 dimensionless"),
        ("1:11..1:7 ~1:8", "ratio", "0.125 dimensionless"),
        ("2..4 ~3", "count", 3),
        ("5..7 courses ~6", "count", 6),
        ("cone-9..cone-11 ~cone-10", "cone", "10"),
        ("9..11 cone ~cone-10", "cone", "10"),
    ],
)
def test_r5_4_the_ledger_reads_a_band_s_nominal_in_every_kind(
    text: str, kind: str, nominal: Any
) -> None:
    """A band's nominal, ' ~<point>' after it, in the band's unit (R5-4): of each kind a band
    may be, an open band's too."""
    import pint

    from kilndesigner.design2.ledger import read_value
    from kilndesigner.units import parse_quantity

    v = read_value(text)
    assert (v.kind, v.band, v.written) == (kind, True, text)
    if isinstance(nominal, str) and kind in ("quantity", "ratio"):
        q = parse_quantity(nominal)
        assert isinstance(v.nominal, pint.Quantity)
        assert v.nominal.to(q.units).magnitude == pytest.approx(q.magnitude)
    else:
        assert v.nominal == nominal
    assert read_value("9..10 in ~9.5").nominal_places == 1
    assert read_value("9..10 in").nominal is None


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("9 in ~9", "a nominal is a band's point"),
        ("9..10 in ~11", "lies outside its band"),
        ("9..10 in ~8", "lies outside its band"),
        ("9..10 in ~nine", "isn't a number in the band's unit"),
        ("2..4 ~3.5", "isn't a whole number"),
        ("cone-9..cone-11 ~12", "isn't a cone"),
        ("cone-9..cone-11 ~cone-12", "lies outside its band"),
        ("'1:11'..'1:7' ~eight", "isn't a ratio"),
        ("vault ~arch", "a nominal is a band's point"),
        ("[left, right] ~left", "a nominal is a band's point"),
    ],
)
def test_r5_4_a_nominal_the_grammar_can_t_read_is_refused(text: str, why: str) -> None:
    from kilndesigner.design2.ledger import read_value

    with pytest.raises(ValueError, match=why):
        read_value(text)


def test_r5_4_a_text_s_tilde_is_its_own_words() -> None:
    from kilndesigner.design2.ledger import read_value

    v = read_value('"about 3 ~ 4 in"')
    assert (v.kind, v.words, v.nominal) == ("text", ("about 3 ~ 4 in",), None)


def _box_band(rows: list[str], **more: Any) -> Change:
    """box.width a band, citing the ledger's rows."""
    return _width(rows, least="35 in", most="37 in", **more)


def _errors_at(change: Change, path: str, *rows: tuple[str, ...]) -> list[str]:
    return [s for s in _by_path(change, *rows) if s.startswith(f"{path}:")]


def test_r5_4_a_band_s_nominal_is_its_row_s_and_none_where_the_row_gives_none() -> None:
    """A written band's nominal against its row's (R5-4): equal, it agrees; another point, or a
    nominal the row doesn't give, or none where the row gives one, is an error."""
    width = _box_band(["min#1"], nominal="36 in")
    for row, said in (
        ("35..37 in ~36", None),
        ("35..37 in ~36.1", None),  # within the row's rounding (0.5 % of 36.1)
        ("35..37 in ~35.5", "its nominal is 36 in, the row's 35.5 in"),
        ("35..37 in", "the row gives no nominal; the design's is 36 in"),
    ):
        found = _errors_at(width, "box.width", _cells("the box's width", row))
        if said is None:
            assert found == [], (row, found)
        else:
            assert len(found) == 1, (row, found)
            assert said in found[0], (row, found)
    bare = _box_band(["min#1"])
    found = _errors_at(bare, "box.width", _cells("the box's width", "35..37 in ~36"))
    assert len(found) == 1
    assert "the row's nominal is 36 in; the design gives none" in found[0]
    assert _errors_at(bare, "box.width", _cells("the box's width", "35..37 in")) == []


def test_r5_4_a_nominal_with_its_own_row_rests_on_that_row() -> None:
    """A nominal citing its own row (nominal_source, R5-3) is compared there: the band's row
    needn't give it, and the nominal's row is compared as a point."""
    own = {"status": "printed", "page": "p.9", "printed": "36", "ledger": ["min#2"]}
    width = _box_band(["min#1"], nominal="36 in", nominal_source=own)
    rows = (_cells("the box's width", "35..37 in"), _cells("its nominal", "36 in"))
    assert _errors_at(width, "box.width", *rows) == []
    moved = (_cells("the box's width", "35..37 in"), _cells("its nominal", "35.5 in"))
    found = [s for s in _by_path(width, *moved) if "min#2" in s]
    assert found, found
    assert "its nominal is 36 in" in found[0], found


def _rise_k(k: dict[str, Any]) -> Change:
    """arch.rise worked from a sourced constant k (its own row min#2), the rise citing min#1."""

    def change(x: dict[str, Any]) -> None:
        constant = {"status": "printed", "page": "p.9", "printed": "the rule", "ledger": ["min#2"]}
        x["parts"]["arch"]["rise"] = {
            "derive": {"expr": "w * k", "inputs": {"w": "box.width", "k": constant | k}},
            "status": "derived",
            "ledger": ["min#1"],
        }

    return change


def test_r5_4_a_constant_s_nominal_and_a_worked_value_s_point_are_compared() -> None:
    """A constant's band and nominal against its row, of a quantity's or a ratio's kind; a value
    worked from it compared at its point (its inputs' points worked through) where its row gives
    a nominal; a worked point claims nothing where the row gives none."""
    share = _rise_k({"least": "15 percent", "most": "20 percent", "nominal": "16 percent"})
    rise = _cells("the rise", "5.4..7.2 in", "derived")
    for row, ok in (
        ("15..20 percent ~16", True),
        ("15..20 percent", False),
        ("15..20 percent ~17", False),
    ):
        found = [s for s in _by_path(share, rise, _cells("the share", row)) if "min#2" in s]
        assert (found == []) == ok, (row, found)
    k = _cells("the share", "15..20 percent ~16")
    for row, ok in (("5.4..7.2 in", True), ("5.4..7.2 in ~5.76", True), ("5.4..7.2 in ~6", False)):
        found = _errors_at(share, "arch.rise", _cells("the rise", row, "derived"), k)
        assert (found == []) == ok, (row, found)
    ratio = _rise_k({"least": "1:7", "most": "1:5", "nominal": "1:6"})
    rise = _cells("the rise", "5.14..7.2 in", "derived")
    rows = (rise, _cells("the share", "'1:7'..'1:5' ~'1:6'"))
    assert [s for s in _by_path(ratio, *rows) if "min#2" in s] == []
    rows = (rise, _cells("the share", "'1:7'..'1:5'"))
    found = [s for s in _by_path(ratio, *rows) if "min#2" in s]
    assert found, found
    assert "the row gives no nominal" in found[0], found


def test_r5_4_a_position_s_distance_and_a_reading_carry_their_nominals() -> None:
    """A position's distance (a datum's place) and a reading are compared with their nominals,
    as any band; the position's own source by its place, its distance's nominal its own row's."""

    def springline(x: dict[str, Any]) -> None:
        x["datums"]["springline"]["at"]["by"] = {
            "status": "scaled",
            "page": "p.9",
            "figure": "Fig 1-1",
            "against": "box.length",
            "least": "29 in",
            "most": "31 in",
            "nominal": "30 in",
            "ledger": ["min#1"],
        }

    rows = (_cells("the springline", "29..31 in ~30", "scaled"),)
    assert _errors_at(springline, "springline.at.by", *rows) == []
    no_nominal = _cells("the springline", "29..31 in", "scaled")
    found = _errors_at(springline, "springline.at.by", no_nominal)
    assert found, found
    assert "the row gives no nominal" in found[0], found

    def read(x: dict[str, Any]) -> None:
        x["parts"]["box"]["width"] = {
            "readings": [
                {
                    "id": "drawn",
                    "taken": True,
                    "status": "printed",
                    "page": "p.9",
                    "printed": "3'",
                    "least": "35 in",
                    "most": "37 in",
                    "nominal": "36 in",
                    "ledger": ["min#1"],
                },
                {
                    "id": "said",
                    "status": "printed",
                    "page": "p.9",
                    "printed": "38",
                    "value": "38 in",
                    "ledger": ["min#2"],
                },
            ],
        }

    rows = (_cells("the box's width", "35..37 in ~36"), _cells("the box's width, said", "38 in"))
    assert _errors_at(read, "box.width#drawn", *rows) == []
    rows = (_cells("the box's width", "35..37 in"), _cells("the box's width, said", "38 in"))
    found = _errors_at(read, "box.width#drawn", *rows)
    assert found, found
    assert "the row gives no nominal" in found[0], found


@pytest.mark.parametrize(
    ("value", "row", "kind"),
    [
        ({"least": "35 in", "most": "37 in"}, "35..36 in", "quantity band"),
        ({"least": "35 in", "most": "37 in"}, "36 in", "quantity point"),
        ({"value": "36 in"}, "35..37 in", "a point inside a band"),
        ({"value": "36.5 in"}, "36 in", "a point past the rounding"),
    ],
)
def test_r5_4_a_value_that_overlaps_its_row_is_an_error(
    value: dict[str, Any], row: str, kind: str
) -> None:
    """A value that overlaps its row but isn't the same within the row's rounding is an error,
    not a check (R5-4): a band end mistyped, a point in a band."""
    from kilndesigner.design2.audit import ledger_problems

    d = reference_min(_width(["min#1"], **value))
    found = [
        p
        for p in ledger_problems(d, _record(_cells("the box's width", row)))
        if p.path == "box.width"
    ]
    assert [p.level for p in found] == ["error"], (kind, found)
    assert "overlaps the row" in found[0].says or "the row gives" in found[0].says


def test_r5_4_a_count_a_cone_and_words_are_exact_and_a_text_stays_a_check() -> None:
    """A count is exact however many (601 isn't 600); a cone point isn't a cone band; words
    missing a word disagree; a text's other words are read again (a check), never refused."""
    from kilndesigner.design2.audit import ledger_problems

    def count(n: int) -> Change:
        sourced = {"status": "printed", "page": "p.9", "printed": "the holes", "ledger": ["min#1"]}
        return lambda x: x["parts"]["stoke"].update(count=sourced | {"value": n})

    for n, ok in ((600, True), (601, False), (599, False)):
        d = reference_min(count(n))
        found = [
            p
            for p in ledger_problems(d, _record(_cells("the holes", "600")))
            if p.path == "stoke.count"
        ]
        assert (found == []) == ok, (n, found)
        assert all(p.level == "error" for p in found), (n, found)

    def cone(x: dict[str, Any]) -> None:
        x["firing"]["targets"]["top"]["cone"] = {
            "value": "10",
            "status": "printed",
            "page": "p.9",
            "printed": "cone 10",
            "ledger": ["min#1"],
        }

    for row, ok in (("cone-10", True), ("cone-9..cone-10", False), ("cone-9", False)):
        d = reference_min(cone)
        found = [
            p for p in ledger_problems(d, _record(_cells("the cone", row))) if "cone" in p.path
        ]
        assert (found == []) == ok, (row, found)
        assert all(p.level == "error" for p in found), (row, found)
    drawn = {"status": "drawing", "page": "p.9", "figure": "Fig 1-1", "drawn": "the box fired"}

    def fires(x: dict[str, Any]) -> None:
        x["parts"]["fb"]["source"] = drawn | {"ledger": ["min#2"]}
        x["parts"]["fb"]["field_sources"] = {"fires": drawn | {"ledger": ["min#1"]}}

    part = _cells("the firebox", '"a firebox"', "drawing", field="fb.source — it")
    for row, ok in (("[box]", True), ("[box, arch]", False)):
        d = reference_min(fires)
        found = [
            p
            for p in ledger_problems(d, _record(_cells("it fires", row, "drawing"), part))
            if "min#1" in p.says
        ]
        assert (found == []) == ok, (row, found)
        assert all(p.level == "error" for p in found), (row, found)
    text = _cells("the box's width", '"three feet across, inside"')
    d = reference_min(_width(["min#1"], value="36 in"))
    found = [p for p in ledger_problems(d, _record(text)) if p.path == "box.width"]
    assert found  # a number against words: apart
    assert all(p.level == "error" for p in found)

    def form(x: dict[str, Any]) -> None:
        x["parts"]["arch"]["form"] = {
            "value": "vault",
            "status": "printed",
            "page": "p.9",
            "printed": "a barrel vault",
            "ledger": ["min#1"],
        }

    for row, level in (('"a barrel vault"', None), ('"a sprung arch"', "check")):
        d = reference_min(form)
        found = [
            p for p in ledger_problems(d, _record(_cells("the roof", row))) if p.path == "arch.form"
        ]
        assert [p.level for p in found] == ([] if level is None else [level]), (row, found)


def test_r5_4_a_variant_s_value_at_the_design_s_path_citing_the_same_row_is_compared() -> None:
    """A variant's value at a path the design also holds, citing the same row, is compared like
    any other (it was never compared: the citations seen were keyed by path alone); the same
    value in a variant isn't compared twice."""
    from kilndesigner.design2.audit import ledger_problems

    def wider(width: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            _width(["min#1"], value="36 in")(x)
            cited = {
                "value": width,
                "status": "printed",
                "page": "p.9",
                "printed": "3'",
                "ledger": ["min#1"],
            }
            x["variants"] = {"wide": {"says": "a wider box", "set": {"box.width": cited}}}

        return change

    row = _cells("the box's width", "36 in")
    found = [
        f"{p.level} {p.path}: {p.says}"
        for p in ledger_problems(reference_min(wider("40 in")), _record(row))
    ]
    assert any(s.startswith("error variant wide: box.width: cites min#1") for s in found), found
    same = [f"{p.path}" for p in ledger_problems(reference_min(wider("36 in")), _record(row))]
    assert not any(s.startswith("variant wide:") for s in same), same


def test_r5_4_a_position_agrees_by_its_distance_from_any_datum_it_rests_on() -> None:
    """A row giving a position's distance from a datum its datum rests on (a sill over the pit,
    the sill placed from a ledge placed from the pit) agrees through the chain of datums."""

    def chain(x: dict[str, Any]) -> None:
        x["datums"]["pit"] = {"axis": "z", "is": "the pit", "at": {"from": "floor", "by": "-12 in"}}
        x["datums"]["ledge"] = {"axis": "z", "is": "a ledge", "at": {"from": "pit", "by": "4 in"}}
        by = {
            "value": "2 in",
            "status": "printed",
            "page": "p.9",
            "printed": '6"',
            "ledger": ["min#1"],
        }
        x["parts"]["stoke"]["z"] = {"from": "ledge", "by": by}

    assert _errors_at(chain, "stoke.z.by", _cells("the sill over the pit", "6 in")) == []
    assert _errors_at(chain, "stoke.z.by", _cells("the sill over the ledge", "2 in")) == []
    assert _errors_at(chain, "stoke.z.by", _cells("the sill in the frame", "-6 in")) == []
    found = _errors_at(chain, "stoke.z.by", _cells("the sill over the pit", "7 in"))
    assert found, found
    assert "its distance from pit is 6 in" in found[0], found


def test_r5_4_a_worked_value_is_compared_at_its_inputs_corners() -> None:
    """A value worked from inputs used more than once, nonlinearly, has a sound band a little
    wider than its corners' (bands.py); the audit compares the band a record works by hand, at
    its inputs' joint corners (Q.corners)."""
    k = {"least": "5 in", "most": "6 in"}

    def rise(x: dict[str, Any]) -> None:
        constant = {"status": "printed", "page": "p.9", "printed": "5 to 6 in", "ledger": ["min#2"]}
        x["parts"]["arch"]["rise"] = {
            "derive": {"expr": "k * k / k", "inputs": {"k": constant | k}},
            "status": "derived",
            "ledger": ["min#1"],
        }

    d = reference_min(rise)
    q = Resolver(d).path("arch.rise")
    sound = q.span().magnitudes("inch")
    corners = q.corners().magnitudes("inch")
    assert sound[0] < 5 - 1e-6, sound
    assert sound[1] > 6 + 1e-6, sound
    assert corners[:2] == pytest.approx((5.0, 6.0))
    rows = (_cells("the rise", "5..6 in", "derived"), _cells("the constant", "5..6 in"))
    assert _errors_at(rise, "arch.rise", *rows) == []


# ---- revision 5, R5-5: patterns lie on their face, for every holder ------------------------------


def _spy_hole(face: dict[str, Any], **more: Any) -> dict[str, Any]:
    hole = {"kind": "opening", "role": "spy-hole", "in": face, **more}
    pattern = more.get("pattern") or {}
    if "z" in more or pattern.get("axis") == "z":
        hole.setdefault("z_point", "centre")  # which point its heights locate
    return hole


def _row_along(axis: str, first: str = "0 in", pitch: str = "6 in", n: int = 2) -> dict[str, Any]:
    return {"count": n, "pattern": {"type": "row", "axis": axis, "first": first, "pitch": pitch}}


def _with_parts(**holes: dict[str, Any]) -> Change:
    def change(x: dict[str, Any]) -> None:
        x["parts"].update(holes)

    return change


def _two_doors(x: dict[str, Any]) -> None:
    """A door in the box's left wall and one in its back, each of its own face."""
    door = {"kind": "opening", "role": "door", "width": "20 in", "height": "28 in"}
    door |= {"z_point": "foot", "z": "floor"}
    door |= {"leaf": {"layers": [{"material": "ifb", "library": "ifb-k26", "thickness": "4.5 in"}]}}
    x["parts"]["side-door"] = door | {"in": {"part": "box", "face": "left"}, "x": "24 in"}
    x["parts"]["back-door"] = door | {"in": {"part": "box", "face": "back"}, "y": "0 in"}


@pytest.mark.parametrize(
    ("face", "along", "fits"),
    [
        ({"part": "box", "face": "back"}, "y", True),
        ({"part": "box", "face": "back"}, "z", True),
        ({"part": "box", "face": "back"}, "x", False),
        ({"part": "box", "face": "left"}, "x", True),
        ({"part": "box", "face": "left"}, "y", False),
        ({"part": "arch", "face": "flank-left"}, "x", True),
        ({"part": "arch", "face": "flank-left"}, "y", False),
        ({"part": "arch", "face": "flank-front"}, "y", True),
        ({"part": "arch", "face": "flank-front"}, "x", False),
        ({"part": "arch", "face": "crown"}, "x", True),
        ({"part": "arch", "face": "crown"}, "z", False),
        ({"part": "side-door", "face": "bricking"}, "x", True),
        ({"part": "side-door", "face": "bricking"}, "y", False),
        ({"part": "back-door", "face": "bricking"}, "y", True),
        ({"part": "back-door", "face": "bricking"}, "x", False),
        ({"part": "side-door", "face": "leaf"}, "z", True),
        ({"part": "back-door", "face": "leaf"}, "x", False),
    ],
)
def test_r5_5_a_row_lies_in_its_face_s_plane_for_every_holder(
    face: dict[str, Any], along: str, fits: bool
) -> None:
    """A row along one of its face's in-plane axes (parts.PLACE_ON) loads; along any other it runs
    off the face (R5-5): a chamber's walls, a roof's flanks and crown, and a door's bricking or
    leaf, which lies in the door's own face (a side-wall door's in x and z, coordinator D2)."""
    first = {"x": "24 in", "y": "0 in", "z": "6 in"}[along]
    change = _both(
        _two_doors,
        _with_parts(holes=_spy_hole(face, **_row_along(along, first=first, pitch="2 in"))),
    )
    if fits:
        build(change)
    else:
        refused(change, rf"holes's row lies along {along}")


def test_r5_5_a_ring_in_plan_lies_on_a_floor_and_on_a_curved_wall_not_a_flat_one() -> None:
    """A ring (laid in plan) lies on a floor, and on a curved wall's face (a round chamber's, the
    Phase 4 gap R4-4 refused); on a flat wall's face it runs off it."""
    ring = {"type": "ring", "radius": "6 in", "radius_to": "centre"}
    ring |= {"x_centre": "24 in", "y_centre": "0 in"}
    build(_with_parts(holes=_spy_hole({"part": "box", "face": "floor"}, count=6, pattern=ring)))
    flat = _with_parts(
        holes=_spy_hole({"part": "box", "face": "back"}, count=6, pattern=ring, z="12 in")
    )
    refused(flat, "holes's ring lies along x")

    def round_box(x: dict[str, Any]) -> None:
        x["parts"]["box"].update(plan="circle", diameter="36 in")
        x["parts"]["box"].pop("length")
        x["parts"]["box"].pop("width")
        x["parts"]["box"]["x_centre"] = "18 in"
        x["parts"]["box"].pop("x_from")
        x["parts"]["holes"] = _spy_hole(
            {"part": "box", "face": "back"}, count=6, pattern=ring, z="12 in"
        )

    build(round_box)  # its back a curved wall's face: the ring lies on it


def test_r5_5_members_above_a_wall_s_top_off_a_wall_part_and_a_ring_past_its_floor() -> None:
    """r4-5's probes: a vent 70 in up in the back wall, and a row whose members stand 60 in up,
    under the vault's 36 in crown; a ring of radius 100 in on the 48 x 36 in floor; a row in a
    Wall part across the back, its members at y -30, 0 and 30 in on its 36 in; each refused, and
    each one inside its face loads."""
    back = {"part": "box", "face": "back"}
    refused(
        _with_parts(vent=_spy_hole(back, y="0 in", z_point="foot", z="70 in")),
        "vent's place, 70–70 in along z",
    )
    build(_with_parts(vent=_spy_hole(back, y="0 in", z_point="foot", z="20 in")))
    refused(
        _with_parts(vents=_spy_hole(back, z="60 in", **_row_along("y", first="-6 in"))),
        "vents's members' place",
    )
    build(_with_parts(vents=_spy_hole(back, z="20 in", **_row_along("y", first="-6 in"))))
    refused(
        _with_parts(
            vents=_spy_hole(back, y="0 in", **_row_along("z", first="30 in", pitch="9 in"))
        ),
        "last member",
    )

    def ring(radius: str) -> Change:
        pattern = {"type": "ring", "radius": radius, "radius_to": "centre"}
        pattern |= {"x_centre": "24 in", "y_centre": "0 in"}
        return _with_parts(
            holes=_spy_hole({"part": "box", "face": "floor"}, count=6, pattern=pattern)
        )

    refused(ring("100 in"), "ring's frontmost member")
    build(ring("10 in"))

    def wall_part(first: str, pitch: str, z: str = "10 in") -> Change:
        def change(x: dict[str, Any]) -> None:
            x["parts"]["box"]["walls"]["sides"]["faces"] = ["left", "right", "front"]
            x["parts"]["w1"] = {
                "kind": "wall",
                "between": ["box", "outside"],
                "runs": "across",
                "x_face": "box.back",
                "y_from": "-18 in",
                "y_to": "18 in",
                "z_foot": "floor",
                "z_top": "36 in",
                "lining": {"thickness": "4.5 in"},
            }
            row = _row_along("y", first=first, pitch=pitch, n=3)
            x["parts"]["holes"] = _spy_hole({"part": "w1", "face": "front"}, z=z, **row)

        return change

    refused(wall_part("-30 in", "30 in"), "holes's first member, -30–-30 in along y, isn't on w1's")
    build(wall_part("-12 in", "12 in"))
    refused(wall_part("-12 in", "12 in", z="40 in"), "holes's members' place, 40–40 in along z")


def test_r5_5_an_opening_in_a_door_s_bricking_is_on_the_door_s_own_face() -> None:
    """Coordinator D2: an opening in a side-wall door's bricking lies in the door's own face, its
    y the left wall's; one placed off it is refused."""
    spy = {"part": "side-door", "face": "bricking"}
    build(
        _both(
            _two_doors,
            _with_parts(spy=_spy_hole(spy, x="24 in", y="18 in", z_point="foot", z="10 in")),
        )
    )
    off = _both(
        _two_doors, _with_parts(spy=_spy_hole(spy, x="24 in", y="10 in", z_point="foot", z="10 in"))
    )
    refused(off, "spy is in side-door's bricking, in box's left, but its y isn't there")


# ---- revision 5: a copy read resolved is its value's meaning, its qualifiers applied once ------


def _square(faces: str | None = "not-stated", copied: str = "box.length") -> Change:
    """La Borne's shape (Phase 5, c1c-B-38): the box's width the same as its length, its faces
    not stated as the length's are, and the arch's rise a quarter of the width (the owner's
    chimney rule's ¼ of the chamber's width)."""

    def change(x: dict[str, Any]) -> None:
        width: dict[str, Any] = {"same_as": copied, "status": "assumed", "reason": "a square box"}
        if faces is not None:
            width["faces"] = faces
        x["parts"]["box"].update(length={"value": "48 in", "faces": "not-stated"}, width=width)
        x["parts"]["arch"]["rise"] = {"derive": {"expr": "w / 4", "inputs": {"w": "box.width"}}}

    return change


def _copied_pitch(x: dict[str, Any]) -> None:
    """A second row of exits whose pitch is the first's, read resolved: both clear gaps."""
    _exits("clear")(x)
    second = copy.deepcopy(x["parts"]["exits"])
    second["x"] = "30 in"
    copied = {"same_as": "exits.pattern.pitch", "status": "assumed", "reason": "spaced alike"}
    second["pattern"]["pitch"] = copied | {"faces": "clear"}
    x["parts"]["exits-2"] = second


def _copied_distance(x: dict[str, Any]) -> None:
    """A climbing kiln's two datums along x, the second's distance the first's, read resolved:
    both measured along the slope."""
    x["climb"] = "75 percent"
    by = {"value": "30 in", "measured": "along-slope"}
    x["datums"]["mid"] = {"axis": "x", "is": "a probe", "at": {"from": "origin", "by": by}}
    again = {
        "same_as": "mid.at.by",
        "status": "assumed",
        "reason": "as far",
        "measured": "along-slope",
    }
    x["datums"]["mid-2"] = {"axis": "x", "is": "its copy", "at": {"from": "origin", "by": again}}


def test_r5_a_copy_read_resolved_takes_its_value_s_qualifiers_once_by_every_rule() -> None:
    """A value the same as another, read resolved, is that value's resolved meaning, its
    qualifiers applied there (A2); its own, the same, are never applied again (Phase 5's
    c1c-B-38: La Borne's chamber width, the same as its bag wall station's 10 ft, the faces not
    stated on both, read 7-10 ft through a path and its ¼ 21-30 in, its facts 8.5-10 ft). Every
    reader agrees, by every rule that applies a qualifier: a size's faces (through a path, the
    part's size, the value its facts read and a derivation), a pitch's faces, a distance's
    levelling."""
    d = build(_square())
    r = Resolver(d)
    assert span(d, "box.length") == (39.0, 48.0, None)
    assert span(d, "box.width") == (39.0, 48.0, None)  # never 30-48 in
    width = d.parts["box"].width  # type: ignore[union-attr]
    assert width is not None
    for q in (r.size("box", "width", "y"), r.value(width, "box.width")):
        assert _round(q.span().magnitudes("inch")) == (39.0, 48.0, None)
    assert span(d, "arch.rise") == (9.75, 12.0, None)  # its ¼, never 7.5-12 in

    d = build(_copied_pitch)
    second = d.parts["exits-2"]
    assert isinstance(second, parts.Opening)
    assert isinstance(second.pattern, parts.Row)
    q = Resolver(d).pitch("exits-2", second.pattern.pitch, "y", "exits-2.pattern.pitch")
    assert _round(q.span().magnitudes("inch")) == (13.5, 13.5, 13.5)  # never 18 in
    assert span(d, "exits-2.pattern.pitch") == (13.5, 13.5, 13.5)

    d = build(_copied_distance)
    assert span(d, "mid.at.by") == (24.0, 24.0, 24.0)
    assert span(d, "mid-2.at.by") == (24.0, 24.0, 24.0)  # never 19.2 in
    assert span(d, "mid-2") == span(d, "mid")


def test_r5_a_copy_s_own_qualifiers_apply_once_to_a_written_number_and_never_unsaid() -> None:
    """A copy of a number as written (``.written``) applies its own qualifiers, once (Tamba's
    segments over their own flue walls, groundhog-basic's firebox). A copy read resolved may
    write what its meaning is (a size's inside, an opening's clear, level: its rule's 'as
    written') or its value's own qualifier again; one its rule would apply to the resolved
    number, its value's own or not, is refused when the design is read, never applied twice or
    dropped unsaid: on the value and on each reading."""
    assert span(build(_square(copied="box.length.written")), "box.width") == (39.0, 48.0, None)
    assert span(build(_square(faces="inside")), "box.width") == (39.0, 48.0, None)
    assert span(build(_square(faces=None)), "box.width") == (39.0, 48.0, None)
    said = "box.width is the same as box.length, read resolved: its faces outside"
    refused(_square(faces="outside"), said)
    refused(_square(faces="centres"), "its faces centres")

    def reading(x: dict[str, Any]) -> None:
        _square()(x)
        copy_of = {"id": "copied", "taken": True, "same_as": "box.length", "faces": "outside"}
        copy_of |= {"status": "assumed", "reason": "a square box"}
        x["parts"]["box"]["width"] = {"readings": [copy_of, {"id": "drawn", "value": "36 in"}]}

    refused(reading, "is the same as box.length, read resolved: its faces outside")

    def written_pitch(x: dict[str, Any]) -> None:
        _copied_pitch(x)
        x["parts"]["exits-2"]["pattern"]["pitch"]["same_as"] = "exits.pattern.pitch.written"

    d = build(written_pitch)
    assert span(d, "exits-2.pattern.pitch") == (13.5, 13.5, 13.5)  # 9 in as written, clear once

    def levelled_again(x: dict[str, Any]) -> None:
        _copied_distance(x)
        x["datums"]["mid"]["at"]["by"].pop("measured")

    refused(levelled_again, "mid-2.at.by is the same as mid.at.by, read resolved: its measured")


# ---- revision 5, R5-6: host fit on every axis, with placement ----------------------------------


def _fb_inside(**place: Any) -> Change:
    """The firebox (24 x 18 in) moved inside the box, its floor the box's and its stoke hole on its
    front, then placed as given."""

    def change(x: dict[str, Any]) -> None:
        fb = x["parts"]["fb"]
        fb.update(lies="inside", within="box", x_from="4 in", z_floor="floor")
        fb.update(place)
        x["parts"]["stoke"]["z"] = {"from": "floor", "by": "6 in"}

    return change


@pytest.mark.parametrize(
    ("place", "said"),
    [
        ({}, None),
        ({"x_from": "-2 in"}, "its front stands at -2 in along x, past box's front at 0 in"),
        ({"x_from": "30 in"}, "its back stands at 54 in along x, past box's back at 48 in"),
        ({"y_centre": "12 in"}, "its left stands at 21 in along y, past box's left at 18 in"),
        ({"y_centre": "-12 in"}, "its right stands at -21 in along y, past box's right at -18 in"),
        ({"z_floor": {"from": "floor", "by": "-6 in"}}, "its floor stands at -6 in along z"),
        (
            {"roof": {"form": "flat", "z": {"from": "floor", "by": "40 in"}}},
            "its top stands at 40 in along z, past box's crown at 36 in",
        ),
    ],
)
def test_r5_6_a_firebox_within_its_chamber_fits_on_every_axis_by_its_place(
    place: dict[str, Any], said: str | None
) -> None:
    """A firebox within a chamber lies inside it on all three axes, by its place and its size
    (R5-6): its front, back, right, left, floor and top each within the chamber's, the top under
    the crown of the roof over the chamber. R4-7 compared its size alone."""
    if said is None:
        build(_fb_inside(**place))
    else:
        refused(_fb_inside(**place), f"fb lies within box, but {said}")


def _setting_of(height: str, foot: str | None = None) -> Change:
    def change(x: dict[str, Any]) -> None:
        s: dict[str, Any] = {"chamber": "box", "height": height}
        if foot is not None:
            s["z_from"] = {"from": "floor", "by": foot}
        x["firing"]["settings"] = {"main": s}

    return change


def test_r5_6_a_setting_stands_under_its_chamber_s_crown() -> None:
    """A setting's height stands under the crown of its chamber's roof, from its foot (R5-6): the
    checker's old description said it checked the height, and didn't."""
    build(_setting_of("30 in"))
    refused(_setting_of("40 in"), "the setting main's top, at least 40 in, is over box's crown, at")
    refused(_setting_of("30 in", foot="10 in"), "the setting main's top, at least 40 in")


def _wall_door(face: str, height: str, **place: str) -> Change:
    def change(x: dict[str, Any]) -> None:
        door = {"kind": "opening", "role": "door", "in": {"part": "box", "face": face}}
        door |= {"width": "12 in", "height": height, "z_point": "foot", "z": "floor"}
        x["parts"]["door"] = door | place

    return change


def test_r5_6_a_door_stands_under_the_springing_or_the_crown_as_its_wall_allows() -> None:
    """A door in a wall the roof springs from stands under the springing; in an end wall, under
    the crown (R5-6)."""
    build(_wall_door("left", "28 in", x="24 in"))
    refused(
        _wall_door("left", "32 in", x="24 in"),
        "door's head, at least 32 in, is over box's springing",
    )
    build(_wall_door("back", "34 in", y="0 in"))
    refused(
        _wall_door("back", "38 in", y="0 in"), "door's head, at least 38 in, is over box's crown"
    )


def _spy(face: str, **place: str) -> Change:
    def change(x: dict[str, Any]) -> None:
        spy = {"kind": "opening", "role": "spy-hole", "in": {"part": "box", "face": face}}
        spy |= {"width": "6 in", "height": "6 in", "z_point": "centre", "z": "15 in"}
        x["parts"]["spy"] = spy | place

    return change


def test_r5_6_an_opening_lies_on_its_face_by_its_edges_on_the_face_s_own_axes() -> None:
    """An opening's edges lie on its face, along the face's own axis (R5-6): in a back wall its y
    and half its width within the right and left; in a side wall its x within the front and back;
    in a floor, its width across y and its length along x (R4-7 read a floor opening's width along
    x)."""
    build(_spy("back", y="10 in"))
    refused(_spy("back", y="16 in"), "spy's left edge, at 19 in along y, is past box's back")
    build(_spy("left", x="40 in"))
    refused(_spy("left", x="46 in"), "spy's back edge, at 49 in along x, is past box's left")

    def exit_(width: str, length: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            flue = {"kind": "opening", "role": "exit-flue", "in": {"part": "box", "face": "floor"}}
            x["parts"]["exit"] = flue | {
                "width": width,
                "length": length,
                "x": "24 in",
                "y": "0 in",
            }

        return change

    build(exit_("30 in", "40 in"))  # 30 in across the 36, 40 in along the 48
    refused(exit_("40 in", "30 in"), "exit is at least 40.0 in wide, more than box's floor across")


# ---- revision 5, R5-8: a printed area or volume against its sizes, within its own rounding -----


def _round_floor(area: Any) -> Change:
    """Singh's case (Phase 4's coal kilns): a round box 7 ft across, its floor 38.48 sq ft, beside
    a printed floor area."""

    def change(x: dict[str, Any]) -> None:
        box = x["parts"]["box"]
        for key in ("length", "width", "x_from"):
            box.pop(key)
        box.update(plan="circle", diameter="84 in", x_centre="42 in")
        box["floor"].update(area=area, area_is="plan")

    return change


def test_r5_8_a_printed_area_holds_half_its_last_printed_digit() -> None:
    """A printed area or volume is compared with its sizes within its own rounding, half its last
    printed digit (R5-8): Singh's 38 sq ft holds 37.5-38.5 sq ft, so its 7 ft circle's 38.48 sq ft
    agrees, and so does 38.5 sq ft (38.45-38.55); 38.3 sq ft holds 38.25-38.35 and 37 sq ft
    36.5-37.5, and neither does."""
    build(_round_floor("38 sq ft"))
    build(_round_floor("38.5 sq ft"))
    refused(_round_floor("38.3 sq ft"), "box.floor.area, .*isn't what its sizes give")
    refused(_round_floor("37 sq ft"), "box.floor.area, .*isn't what its sizes give")


def test_r5_8_a_book_disagreement_is_two_readings_one_of_them_its_sizes() -> None:
    """A printed area its sizes don't give, beyond its rounding, is a book disagreement, not a
    refusal (R5-8): the design enters the printed area and the worked one as two readings (Kato's
    30 sq ft floor and its 5 sq ft grate on 30 x 22 in), and one of them agrees with the sizes;
    readings none of which does are refused."""
    printed = {"id": "printed", "taken": True, "value": "30 sq ft"}
    worked = {"id": "worked", "value": "38.48 sq ft"}
    build(_round_floor({"readings": [printed, worked]}))
    other = {"id": "other", "value": "31 sq ft"}
    refused(_round_floor({"readings": [printed, other]}), "isn't what its sizes give")


# ---- revision 5, R5-7: the minors (r4-7, r4-10, r4-11) ------------------------------------------


def test_r5_7_a_copy_keeps_a_list_s_closed_list_words() -> None:
    """r4-11: a copy keeps a closed list's words in a list as it keeps a field's one word: an
    opening named vent whose roles also list vent copies with also [vent] (r3-10 kept the scalar
    word and renamed the list's, 'vent-b' isn't a role)."""

    def copies(x: dict[str, Any]) -> None:
        stoke = x["parts"].pop("stoke")
        x["parts"]["vent"] = stoke | {"role": "spy-hole", "also": ["vent"]}
        lower = {"from": "floor", "by": "-2 in"}
        x["parts"]["vent-b"] = {"kind": "opening", "like": "vent", "z": lower}

    vent = build(copies).parts["vent-b"]
    assert isinstance(vent, parts.Opening)
    assert vent.also == ["vent"]


def test_r5_7_a_rules_entry_of_one_number_survives_its_design_s_variants() -> None:
    """r4-14: a rules entry whose least is its most is the rule's range as its words print it,
    written back so, never as a value (a rules entry has no field for one): Kitade's narrowed
    p.296 broke every variant of the design."""

    def change(x: dict[str, Any]) -> None:
        x["rules"] = {"p296-rise": P296 | {"least": "6 in/ft", "most": "6 in/ft"}}
        x["variants"] = {"v": {"says": "a wider firebox", "set": {"fb.width": "16 in"}}}

    d = build(change)
    assert d.with_variant("v").rules is not None
    assert design_data(parse(write(d))) == design_data(d)


def _share(lo: str, hi: str) -> Change:
    def change(x: dict[str, Any]) -> None:
        x["parts"]["stoke"]["states"] = [{"open": {"least": lo, "most": hi}}]

    return change


@pytest.mark.parametrize(
    ("lo", "hi", "ok"),
    [
        ("0 percent", "100 percent", False),
        ("0 percent", "95 percent", False),
        ("5 percent", "100 percent", False),
        ("3 percent", "97 percent", False),
        ("10 percent", "100 percent", True),
        ("0 percent", "90 percent", True),
        ("40 percent", "60 percent", True),
    ],
)
def test_r5_7_an_open_share_near_every_state_is_a_choice(lo: str, hi: str, ok: bool) -> None:
    """r4-7: a band on an open share reaching within 5 % of both shut and open (0-95 %, 5-100 %)
    is every state but a sliver, the firer's choice, refused as 0-100 % is (R4-6); a band that
    leaves a tenth out at either end is an uncertainty about one state."""
    if ok:
        build(_share(lo, hi))
    else:
        refused(_share(lo, hi), "is every state, not an uncertainty about one")


def _splay(*depths: str) -> Change:
    """A spy hole in the box's 4.5 in back wall, its width splaying through the wall."""

    def change(x: dict[str, Any]) -> None:
        stations = {f"s{i}": {"depth": d, "value": f"{6 + i} in"} for i, d in enumerate(depths)}
        width = {"value": "6 in", "varies": {"along": "through", "stations": stations}}
        spy = {"kind": "opening", "role": "spy-hole", "in": {"part": "box", "face": "back"}}
        spy |= {"width": width, "height": "6 in", "z_point": "centre", "z": "15 in", "y": "0 in"}
        x["parts"]["spy"] = spy

    return change


def test_r5_7_a_splay_s_stations_lie_within_the_wall_it_runs_through() -> None:
    """r4-10: a station through a wall lies from its hot face (0) to its cold face (the wall's
    thickness there), and only an opening's size varies through a wall: a door's station 30 in deep
    in a 4.5 in wall, one 5 in out of its hot face and a chamber's length 'through' are refused."""
    build(_splay("0 in", "4.5 in"))
    refused(_splay("0 in", "30 in"), "spy.width's station s1 lies 30 in deep, past box's back")
    refused(_splay("-5 in", "4.5 in"), "spy.width's station s0 lies -5 in deep")

    def chamber(x: dict[str, Any]) -> None:
        stations = {"a": {"depth": "0 in", "value": "48 in"}}
        x["parts"]["box"]["length"] = {
            "value": "48 in",
            "varies": {"along": "through", "stations": stations},
        }

    refused(chamber, "box.length varies through a wall: only an opening's or a wall's value does")


# ---- revision 5: every fuel's price at the site (the integration's templates) -----------------


SITE_PRICES = {
    "natural_gas_price": ("1.58 USD/therm", "1.58 USD/lb"),
    "propane_price": ("2.5 USD/gallon", "2.5 USD/lb"),
    "oil_price": ("3.1 USD/gallon", "3.1 USD/kWh"),
    "electricity_price": ("0.12 USD/kWh", "0.12 USD/gallon"),
    "wood_price": ("250 USD/cord", "250 USD/lb"),
    "coal_price": ("180 USD/ton", "180 USD/gallon"),
    "butane_price": ("3 USD/gallon", "3 USD/lb"),
}
"""Each price the site takes, one in its kind and one in another (template-coal's coal by its
weight, template-gas-chambers' butane by the gallon as propane is)."""


def test_r5_the_site_s_prices_are_every_fuel_s_each_in_its_kind() -> None:
    """Every fuel's price at the site is a sourced value of its own kind, and the list is all the
    site's prices: the coal and butane templates' among them. One of another kind is refused; the
    translator passes the three v1 takes and says the others are left out."""
    assert {f for f in design_module.Site.model_fields if f.endswith("_price")} == set(SITE_PRICES)
    taken = {"natural_gas_price", "propane_price", "electricity_price"}
    for field, (good, bad) in SITE_PRICES.items():
        d = build(lambda x, f=field, v=good: x.setdefault("site", {}).update({f: v}))
        assert d.site is not None
        assert getattr(d.site, field) is not None, field
        refused(lambda x, f=field, v=bad: x.setdefault("site", {}).update({f: v}), field)
        said = {a.what for a in translate(d).approximations}
        assert (f"site.{field}" in said) == (field not in taken), (field, said)


def test_an_input_resting_on_the_gas_is_asked_only_for_that_gas(tmp_path: Path) -> None:
    """The owner (2026-11-27): "no reason to require two fuels if only one is used". The gas
    chamber template's prices rest on its gas (``input_if``): each case of the choice asks for
    the one price, and an open choice asks for neither until it is made."""
    from kilndesigner.design2.sources import inputs_asked

    for name in ("olsen-three-chamber.yaml", "template-gas-chambers.yaml"):
        (tmp_path / name).write_text((EXAMPLES / name).read_text(encoding="utf-8"), "utf-8")
    prices = {"site.propane_price", "site.butane_price"}

    def asked(gas: str | None) -> set[str]:
        file = tmp_path / "mine.yaml"
        text = "schema: 2\nname: mine\nmode: user\nfollows: template-gas-chambers\n"
        if gas:  # the user's gas, the reference's input (the owner, 2026-11-28)
            text += f"parts:\n  lp:\n    fuel: {gas}\n"
        file.write_text(text, "utf-8")
        d = load(file)
        assert not [p for p in d.problems if "input rests on" in p], d.problems
        return set(inputs_asked(d)) & prices

    assert asked("propane") == {"site.propane_price"}
    assert asked("butane") == {"site.butane_price"}
    assert asked(None) == set()  # the gas not chosen: neither price yet
    template = load(EXAMPLES / "template-gas-chambers.yaml")
    assert set(inputs_asked(template)) & prices == set()
    assert "firing.target_time" in inputs_asked(template)  # an input on no choice is asked
    # input_if is an input's; a path naming no value is found as the design is read
    when = {"value": "48 in", "input_if": {"path": "box.length", "equals": "x"}}
    refused(lambda x: x["parts"]["box"].update(length=when), "give input")
    lost = {"input": "required", "input_if": {"path": "box.nothing", "equals": "x"}}
    d = build(lambda x: x["parts"]["box"].update(length={"value": "48 in", **lost}))
    from kilndesigner.design2.sources import user_problems

    assert any("rests on box.nothing, which isn't a value" in p for p in user_problems(d))


# ---- revision 5, R5-7 (r4-14): a rule's page is a source's ------------------------------------


def test_r5_7_a_rule_s_page_is_checked_as_a_source_s_page() -> None:
    """r4-14: a rule's page, in the rules table or written inline, is a page of the book, as a
    source's is: past the book's pages it is an error of the audit, on either."""
    from kilndesigner.design2.audit import audit

    def at(page: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["rules"] = {"p296-rise": P296 | {"page": page}}
            rule = {"page": page, "on": ["box"], "meets": "the walls stand under 8 ft"}
            rule["words"] = (
                "(2) an unsupported wall 9in. (23cm) thick ... cannot be higher than 8ft"
            )
            rule["condition"] = "an unsupported wall 9 in thick, no higher than 8 ft"
            thickness = {"value": "9 in", "status": "assumed", "rule": rule}
            x["parts"]["box"]["walls"]["sides"]["layers"][0]["thickness"] = thickness

        return change

    def unpaged(page: str) -> list[str]:
        said = audit(reference_min(at(page)), _record())
        return sorted(p.path for p in said if "isn't a page of the book" in p.says)

    assert unpaged("p.41") == []
    found = unpaged("p.941")
    assert len(found) == 2, found
    assert any("p296-rise" in p for p in found), found
    assert any(p.endswith("thickness.rule") for p in found), found


# ---- revision 5, R5-7 (r4-7): a share's readings are two sources'; a run note says whose ------


def test_r5_7_two_readings_of_one_share_cite_two_sources() -> None:
    """r4-7: an open share entered as readings is two sources' readings. The Church kiln's
    'opened or closed as needed' entered as a 0 % and a 100 % reading on the same words is the
    firer's choice as a conflict, refused; a printed and a drawn reading load."""
    words = {"status": "printed", "page": "p.180", "printed": "opened or closed as needed"}
    drawn = {"status": "drawing", "page": "p.181", "figure": "Fig 7-3", "drawn": "drawn open"}

    def readings(second: dict[str, Any]) -> Change:
        def change(x: dict[str, Any]) -> None:
            shut = {"id": "shut", "taken": True, **words, "value": "0 percent"}
            other = {"id": "open", **second, "value": "100 percent"}
            x["parts"]["stoke"]["states"] = [{"open": {"readings": [shut, other]}}]

        return change

    refused(readings(words), "the open share's readings shut and open cite one source")
    build(readings(drawn))


def test_r5_7_a_reference_design_s_run_note_says_whose_instruction_it_is() -> None:
    """r4-7: in a reference design a run note's source is asked (Bidai's mouth-states loaded with
    its source dropped, whose instruction it is unasked); a user's own needs none."""

    def note(source: bool) -> Change:
        def change(x: dict[str, Any]) -> None:
            n: dict[str, Any] = {"says": "report every state of the stoke hole", "about": ["stoke"]}
            if source:
                n["source"] = {"status": "owner", "owner": "states"}
                x["answers"] = {
                    "states": {
                        "record": "11-17-26-inputs.md §2",
                        "date": "2026-11-17",
                        "words": "x",
                    }
                }
            x["firing"]["run_notes"] = {"stoke-states": n}

        return change

    asked = [p for p in reference_problems(reference_min(note(False))) if "run_notes" in p]
    assert asked, asked
    answered = [p for p in reference_problems(reference_min(note(True))) if "run_notes" in p]
    assert answered == [], answered
    build(note(False))  # a user's design: the user's own instruction


# ---- revision 5, R5-7 (r4-12): the conditional end targets' edge cases ------------------------


@pytest.mark.parametrize(
    ("second", "ok"),
    [
        ({"condition": "if the pots are saggared"}, True),
        ({"condition": "always"}, False),
        ({"condition": "Always."}, False),
        ({"condition": "in every firing"}, False),
        ({"purpose": "the maker's rated top"}, True),
        ({}, False),
    ],
)
def test_r5_7_only_a_real_condition_or_a_purpose_stands_beside_the_end_target(
    second: dict[str, Any], ok: bool
) -> None:
    """r4-12: a target beside the zone's end target at one place holds under a condition that
    names when it applies, or serves a purpose of its own (c4-19: a maker's rated top beside the
    firing's cone); a condition that says it always holds names none, so its target is a second
    end target, refused."""

    def change(x: dict[str, Any]) -> None:
        x["firing"]["targets"]["top2"] = {"zone": "box", "temperature": "2300 degF"} | second

    if ok:
        build(change)
    else:
        refused(change, "box has 2 end targets at one place")


def test_r5_7_a_place_is_its_words_whatever_their_punctuation() -> None:
    """r4-12: 'At the top!' and 'at the top' are one place (r3-11 took a full stop off only)."""

    def placed(a: str, b: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            x["firing"]["targets"] = {
                "one": {"zone": "box", "position": a, "cone": "10"},
                "two": {"zone": "box", "position": b, "temperature": "2300 degF"},
            }

        return change

    for a, b in (("At the top!", "at the top"), ("at the top -- front", "at the top, front")):
        refused(placed(a, b), "box has 2 end targets at one place")
    build(placed("at the top", "at the bottom"))


def test_r5_7_the_translator_says_when_all_a_zone_s_end_targets_are_conditional() -> None:
    """r4-12: a zone whose end targets all hold under conditions reached the translator as 'no
    target cone or temperature is given', though two are; it now says they are conditional."""

    def change(x: dict[str, Any]) -> None:
        x["firing"]["targets"] = {
            "salted": {"zone": "box", "cone": "10", "condition": "if it is salted"},
            "glazed": {"zone": "box", "cone": "6", "condition": "if it is glazed only"},
        }

    t = translate(build(change))
    assert t.refused is not None
    assert "all of box's end targets are conditional" in t.refused, t.refused


# ---- revision 5, R5-7 (r4-8): the prose requirements have structured forms --------------------


def _width_said(**source: Any) -> list[str]:
    """Reference mode's problems on box.width, sourced as given (the box's length cites a row, so
    the kiln's own ledger is min's)."""

    def change(x: dict[str, Any]) -> None:
        x["parts"]["box"]["width"] = {"value": "36 in", "page": "p.9", **source}
        x["parts"]["box"]["length"] = {"value": "48 in", "status": "printed", "page": "p.9"}
        x["parts"]["box"]["length"] |= {"printed": "4'", "ledger": ["min#1"]}

    return [p for p in reference_problems(reference_min(change)) if p.startswith("box.width")]


@pytest.mark.parametrize(
    ("spread", "ok"),
    [
        ("±½ in", True),
        ("8.3–10.2 px/in", True),
        ("9.25 to 9.5 in", True),
        ("both readers within ½ in", True),
        ("read once, on the printed 5'", True),
        ("not to scale: a perspective", True),
        ("not measured: on the plan's one scale", True),
        ("no spread recorded", False),
        ("the plan's two scales", False),
        ("165 px at 23.3 px/in, the 15\" width's scale; no spread recorded", False),
    ],
)
def test_r5_7_a_scaled_point_s_spread_is_its_own_or_says_why_none(spread: str, ok: bool) -> None:
    """r4-8: a scaled point's spread is a number of the reading's own (a ±, a band, its reach) or
    says why none was measured; words that only name a scale, or a scale's digits, are neither."""
    scaled = {"status": "scaled", "figure": "Fig 1-1", "against": "box.length", "spread": spread}
    found = [p for p in _width_said(**scaled) if "spread" in p]
    assert (found == []) == ok, found


@pytest.mark.parametrize(
    ("field", "words"),
    [
        ("drawn", "as the step A table has it"),
        ("drawn", "seemed rectangular"),
        ("drawn", "as the earlier table read it"),
        ("drawn", "as the review settled it in its second pass"),
        ("drawn", "the doc's width"),
    ],
)
def test_r5_7_the_prose_guard_reads_the_work_s_own_words(field: str, words: str) -> None:
    """r4-8: a drawing's words, a rule's meets and the other prose say what the book shows, never
    the work's own tables, its review or its doc, or an impression ('seemed')."""
    drawn = {"status": "drawing", "figure": "Fig 1-1", field: words}
    assert any("as a source" in p for p in _width_said(**drawn)), _width_said(**drawn)
    clean = _width_said(status="drawing", figure="Fig 1-1", drawn="the box drawn 3 ft across")
    assert not any("as a source" in p for p in clean), clean


def test_r5_7_an_inference_rests_on_what_it_isn_t_and_this_kiln_s_rows() -> None:
    """r4-8: an inference's evidence is never the value itself, its own part's source (which says
    the part is there, not what it is) or another kiln's row (tamba#15 as the car's plan's)."""

    def inferred(*evidence: str) -> list[str]:
        said = _width_said(status="inferred", evidence=list(evidence), reason="as its length")
        return [p for p in said if "inferred from" in p]

    assert any("its own part's source" in p for p in inferred("box.source"))
    assert any("its own value's source" in p for p in inferred("box.width"))
    assert any("another kiln's row" in p for p in inferred("tamba#15"))
    assert inferred("box.length", "min#2") == []


# ---- revision 5, R5-5: the extents of a roof's faces and a door's bricking --------------------


def test_r5_5_members_lie_within_a_roof_s_faces_and_a_door_s_bricking() -> None:
    """R5-5's extents for the holders once checked in their plane only: a vault's (or a dome's)
    crown spans the plan of the box it is over; a flank runs along its side and up from the
    springing (30 in) to the crown (36 in); a door's bricking spans the door's own opening (the
    side door's 20 in round x 24 in, 28 in up). Inside each a member loads; past each it is
    refused."""
    crown = {"part": "arch", "face": "crown"}

    def on_crown(n: int) -> Change:
        row = _row_along("x", first="6 in", pitch="12 in", n=n)
        return _with_parts(holes=_spy_hole(crown, y="0 in", **row))

    build(on_crown(3))  # 6 to 30 in along the 48 in box
    refused(on_crown(5), "isn't on arch's crown")
    left, front = {"part": "arch", "face": "flank-left"}, {"part": "arch", "face": "flank-front"}
    build(_with_parts(vent=_spy_hole(left, x="24 in", z="33 in")))
    refused(_with_parts(vent=_spy_hole(left, x="24 in", z="40 in")), "isn't on arch's flank-left")
    refused(_with_parts(vent=_spy_hole(left, x="60 in", z="33 in")), "isn't on arch's flank-left")
    build(_with_parts(vent=_spy_hole(front, y="0 in", z="33 in")))
    refused(_with_parts(vent=_spy_hole(front, y="25 in", z="33 in")), "isn't on arch's flank-front")
    spy = {"part": "side-door", "face": "bricking"}

    def in_bricking(x: str, z: str) -> Change:
        hole = _spy_hole(spy, x=x, y="18 in", z_point="foot", z=z)
        return _both(_two_doors, _with_parts(spy=hole))

    build(in_bricking("24 in", "10 in"))
    refused(in_bricking("40 in", "10 in"), "isn't on side-door's bricking")
    refused(in_bricking("24 in", "30 in"), "isn't on side-door's bricking")


def test_r5_6_a_firebox_that_lies_outside_never_stands_inside_its_chamber() -> None:
    """R5-6, 'or beside it as the design says': a firebox that lies outside the chamber it fires
    stands beside it; moved inside the box on every axis it is refused (it read the firebox's
    fires as one name and never ran)."""

    def placed(x_from: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            fb = x["parts"]["fb"]
            fb.update(x_from=x_from, roof={"form": "flat", "z": {"from": "floor", "by": "6 in"}})

        return change

    build(placed("-28.5 in"))  # its back 4.5 in short of the box's front
    refused(placed("10 in"), "fb lies outside box, but stands inside it on every axis")


# ---- revision 5: an angle scaled by a number stays an angle (Phase 4's gas group) -------------


@pytest.mark.parametrize(
    ("expr", "degrees"),
    [
        ("tan(a)", 40.0),
        ("tan(a / 4)", 10.0),
        ("tan(a / 4.0)", 10.0),
        ("tan(a / n)", 10.0),
        ("tan(a * 0.25)", 10.0),
        ("tan(0.25 * a)", 10.0),
        ("tan(2 * a)", 80.0),
    ],
)
def test_r5_an_angle_scaled_by_a_number_stays_an_angle(expr: str, degrees: float) -> None:
    """An angle times or over a plain number (a whole number, a decimal, a constant, on either
    side of a product) is an angle still: tan(a / 4) was refused, 'tan() takes an angle'."""
    from kilndesigner.design2.derive import const, evaluate
    from kilndesigner.units import Q_

    q = evaluate(expr, {"a": const(Q_(40.0, "degree")), "n": const(Q_(4.0, ""))})
    assert math.isclose(float(q.span().lo.magnitude), math.tan(math.radians(degrees)))


def test_r5_a_number_over_an_angle_or_a_length_by_one_is_no_angle() -> None:
    """Only a plain number keeps an angle an angle: a number over an angle, and an angle times a
    length, are none."""
    from kilndesigner.design2.derive import const, evaluate
    from kilndesigner.units import Q_

    env = {"a": const(Q_(40.0, "degree")), "n": const(Q_(4.0, "")), "w": const(Q_(2.0, "ft"))}
    for expr in ("tan(n / a)", "tan(a * w)"):
        with pytest.raises(ValueError, match=r"tan\(\) takes an angle"):
            evaluate(expr, env)


# ---- revision 5: the frame's front rule takes readings (Phase 4's gap) ------------------------


def test_r5_the_front_rule_is_a_word_or_its_readings() -> None:
    """frame.front_is is a front rule, or its readings where the book can be read two ways (a
    kiln fired from its loading end): the taken reading's rule places the front, an open conflict
    places none (the front check waits), and a word that isn't a front rule is refused, written
    plainly or as a reading."""

    def front(rule: Any) -> Change:
        return lambda x: x["frame"].update(front_is=rule)

    assert build(front("firing-end")).frame.front_rule() == "firing-end"
    readings = [
        {"id": "fired", "taken": True, "value": "firing-end"},
        {"id": "loaded", "value": "loading-end"},
    ]
    assert build(front({"readings": readings})).frame.front_rule() == "firing-end"
    for rule in ("middle", {"readings": [{"id": "a", "taken": True, "value": "middle"}]}):
        refused(front(rule), "front_is")


# ---- revision 5: two springings on one banded datum are one level (Phase 4's gap) -------------


def test_r5_two_springings_on_one_banded_datum_are_one_level() -> None:
    """A vault springing from both walls at one datum whose level is a band, a worked one (the
    product of two bands, 25-36 in), springs at one level: its crown is its 6 in rise over it,
    never refused as differing (the Olsen kits and Phoenix named rise_from to get round it). Two
    springings 2 in apart still differ."""

    def worked(x: dict[str, Any]) -> None:
        printed = {"status": "printed", "page": "p.9", "printed": "5 to 6"}
        bands = {
            "a": {"least": "5 in", "most": "6 in", **printed},
            "k": {"least": "5", "most": "6", **printed},
        }
        x["datums"]["springline"]["at"]["by"] = {"derive": {"expr": "a * k", "inputs": bands}}

    crown = Resolver(build(worked)).face("arch", "crown")
    assert _round(crown.span().magnitudes("inch"))[:2] == (31.0, 42.0)

    def apart_(x: dict[str, Any]) -> None:
        worked(x)
        x["parts"]["arch"]["springings"]["right"]["z"] = {"from": "springline", "by": "2 in"}

    refused(apart_, "springings differ in level")


def test_r5_a_run_note_concerns_any_part() -> None:
    """A run note (the owner's instruction for the engine's run) concerns the parts it names, of
    any kind: an opening, a firebox (Phase 4: RunNote.about took openings and dampers only); a
    name that isn't a part is refused."""

    def note(*about: str) -> Change:
        n = {"says": "report every state", "about": list(about)}
        return lambda x: x["firing"].update(run_notes={"states": n})

    build(note("stoke"))
    build(note("fb", "stoke"))
    refused(note("nowhere"), "firing.run_notes.states.about names 'nowhere'")


# ---- the integration of Revision 5 and Phase 4 (2026-11-27): four checks wrong for a case the
# ---- format means to allow --------------------------------------------------------------------


def test_integration_the_book_s_own_words_and_a_question_may_say_it_seems() -> None:
    """The impression scan ('seemed') is for a record's own prose. A source's ``printed`` is the
    book's words as printed ('It seems that larger kilns...' is a quotation, p.174) and a question
    says what the scan seems to draw: neither names an impression as a source. A drawing's own
    words still do."""
    from kilndesigner.design2.sources import text_problems

    def width(source: dict[str, Any]) -> Change:
        return lambda x: x["parts"]["box"].update(width={"value": "36 in", **source})

    quoted = {
        "status": "printed",
        "page": "p.9",
        "printed": '"It seems that larger kilns need more"',
    }
    assert text_problems(build(width(quoted))) == []
    unquoted = {
        "status": "printed",
        "page": "p.9",
        "printed": "the drawing seems to give about 3 ft",
    }
    assert any("impression" in p for p in text_problems(build(width(unquoted))))
    asked = build(
        lambda x: x.update(questions={"q": {"ask": "the scan seems to draw a ring: is it?"}})
    )
    assert text_problems(asked) == []
    meanwhile = build(
        lambda x: x.update(
            questions={"q": {"ask": "ring?", "meanwhile": "it seemed about 3 ft, taken"}}
        )
    )
    assert any("impression" in p for p in text_problems(meanwhile))
    recorded = build(
        lambda x: x.update(questions={"q": {"ask": "ring?", "record": "it seemed clear enough"}})
    )
    assert any("impression" in p for p in text_problems(recorded))
    seen = {"status": "drawing", "page": "p.9", "figure": "Fig 1-1", "drawn": "it seemed square"}
    found = text_problems(build(width(seen)))
    assert any("impression" in p for p in found), found


def test_integration_a_rule_may_print_its_number_as_a_fraction_in_words() -> None:
    """p.199's 'half the space allotted to the ash pit' prints a number, 0.5, as p.51's '1½in.'
    does: a rule's words print a number in a fraction written as a word, which a range's end never
    is (``rules.numbers`` reads none)."""
    from kilndesigner.design2 import rules

    words = "The grate should be placed at the vertical midpoint, with half the space allotted"
    assert rules.every_number(words) == [0.5]
    assert rules.every_number("a quarter of the width and a third of the depth") == [0.25, 1 / 3]
    assert rules.every_number("it seemed about right") == []
    assert rules.numbers(words) == []


def test_integration_a_rule_s_page_naming_another_document_isn_t_the_book_s() -> None:
    """A rule from a code or a note ('curved-kilns.md, Part B, ... p.3, citing TMS 402') has a
    page that names its own document, whose 402 is no page of the book; a page of the book's own
    form ('p.41', 'pp.40-41, Fig 5-12') past its pages ('p.941') still is none."""
    from kilndesigner.design2.audit import audit

    def unpaged(page: str) -> list[str]:
        def change(x: dict[str, Any]) -> None:
            rule = {"page": page, "on": ["box"], "meets": "the walls stand under 8 ft"}
            rule["words"] = (
                "(2) an unsupported wall 9in. (23cm) thick ... cannot be higher than 8ft"
            )
            rule["condition"] = "an unsupported wall 9 in thick, no higher than 8 ft"
            thickness = {"value": "9 in", "status": "assumed", "rule": rule}
            x["parts"]["box"]["walls"]["sides"]["layers"][0]["thickness"] = thickness

        said = audit(reference_min(change), _record())
        return sorted(p.path for p in said if "isn't a page of the book" in p.says)

    assert (
        unpaged("curved-kilns.md, Part B, Corbel overhang (BIA, Corbels, p.3, citing TMS 402)")
        == []
    )
    assert unpaged("p.41") == []
    assert unpaged("pp.40-41, Fig 5-12") == []
    assert len(unpaged("p.941")) == 1
    assert len(unpaged("pp.40-941 and Fig 5-12")) == 1


def test_r5a_1_a_book_page_is_well_formed_whatever_words_stand_beside_it() -> None:
    """r5a-1: a page is the book's, well formed ('p.N', 'pp.N–M', a caption's page, a figure
    beside it), each page bounded by the book's, or another document named by its file ('<file>.md
    ...'). A word beside a page no longer turns the bound off: the adversary's 'p.941 top', 'p.94l'
    and 'Plate 941' are refused, and a page naming no page ('the frame's front rule') is too."""
    from kilndesigner.design2.audit import page_problems

    good = [
        "p.41",
        "pp.83–84",
        "pp.112-113",
        "pp.94, 201",
        "p.149, p.151",
        "p.202; caption p.203",
        "p.202; captions p.203",
        "pp.40-41, Fig 5-12",
        "p.296 Fig 5-12",
        "kiln-fuels.md §5",
        "kiln-fuelwood-by-region.md, [K1] p.17",
        "curved-kilns.md, Part B, Corbel overhang (BIA, Corbels, p.3, citing TMS 402)",
        "Skutt's specification sheet, as electric-kiln-survey.md records it",
    ]
    for page in good:
        assert page_problems(page) == [], page
    past = ["p.941", "pp.40-941 and Fig 5-12", "p.0", "p.202; caption p.999"]
    for page in past:
        assert any("isn't a page of the book" in p for p in page_problems(page)), page
    assert page_problems("pp.84-83") == ["pages 84–83 run backward"]
    unformed = [
        "p.941 top",
        "p.999 top",
        "p.941, left column",
        "pp.40-941 (scan)",
        "p.94l",
        "Plate 941",
        "the frame's front rule",
        "Fig 5-12",
        "page 41",
        "41",
    ]
    for page in unformed:
        assert any("names no page of the book" in p for p in page_problems(page)), page


def test_r5a_2_input_if_is_checked_in_both_modes_its_word_one_the_choice_takes() -> None:
    """r5a-2: an input resting on a choice (input_if) is checked in reference mode as in user
    mode: its path names a value, that value is a word, and ``equals`` is one of the words it can
    take (its field's closed list, or the words its value, readings or candidates name). The
    adversary's probes: 'gas.feul', 'propnae' and a path to a length are each refused, in both
    modes; 'propane' passes and is asked."""
    from kilndesigner.design2.sources import inputs_asked, user_problems

    def gas(mode: str, path: str, equals: str, fuel: Any = "propane") -> tuple[list[str], Design]:
        def change(x: dict[str, Any]) -> None:
            x["mode"] = mode
            x["parts"]["gas"] = {"kind": "fuel", "fuel": fuel, "burns_in": ["fb"]}
            price = {"input": "required", "input_if": {"path": path, "equals": equals}}
            price["not_given"] = {"kind": "undecided", "says": "the price"}
            x["site"] = {"propane_price": price}

        d = build(change)
        found = reference_problems(d) if mode == "reference" else user_problems(d)
        return [p for p in found if "its input rests on" in p], d

    for mode in ("reference", "user"):
        said, _ = gas(mode, "gas.feul", "propane")
        assert said == ["site.propane_price: its input rests on gas.feul, which isn't a value"]
        said, _ = gas(mode, "gas.fuel", "propnae")
        assert len(said) == 1, said
        assert "'propnae', which isn't one of the words" in said[0], said
        assert "propane" in said[0]
        said, _ = gas(mode, "box.length", "propane")
        assert said == ["site.propane_price: its input rests on box.length, which isn't a word"]
        said, d = gas(mode, "gas.fuel", "propane")
        assert said == []
        assert "site.propane_price" in inputs_asked(d)
    open_choice = {"input": "required", "not_given": {"kind": "undecided", "says": "x"}}
    said, d = gas("user", "gas.fuel", "propane", fuel=open_choice)
    assert said == []
    assert "site.propane_price" not in inputs_asked(d)

    def dropping(drop: list[str]) -> list[str]:
        def change(x: dict[str, Any]) -> None:
            x["mode"] = "reference"
            x["parts"]["gas"] = {"kind": "fuel", "fuel": "propane", "burns_in": ["fb"]}
            price = {"input": "required", "input_if": {"path": "gas.fuel", "equals": "propane"}}
            x["site"] = {"propane_price": price | {"not_given": {"kind": "undecided"}}}
            x["variants"] = {"v": {"says": "the other fuel", "drop": drop}}

        return [p for p in reference_problems(build(change)) if "its input rests on" in p]

    assert dropping(["gas"]) == []  # nothing burns the gas in the variant: never asked, no slip
    assert dropping(["stoke"]) == []


type _TwoAlias = Literal["a", "b"]


def test_r5a_2_a_choice_s_words_are_its_closed_list_or_the_words_it_names() -> None:
    """r5a-2: the words a choice can take. A closed list (a Literal, through a type alias or a
    union) is its words; a free word field takes the words its value, readings and candidates
    name; a length is no word."""
    from typing import Literal as Lit

    from kilndesigner.design2.sources import (
        _literal_words,  # pyright: ignore[reportPrivateUsage]
        choice_words,
    )
    from kilndesigner.design2.values import Sourced
    from kilndesigner.units import Length

    assert _literal_words(_TwoAlias) == {"a", "b"}
    assert _literal_words(Lit["a"] | None) == {"a"}
    assert _literal_words(str) is None
    assert _literal_words(str | None) is None
    free = Sourced[str].model_validate(
        {"not_given": {"kind": "undecided", "says": "x", "candidates": ["oak", "pine"]}}
    )
    assert choice_words(free) == (True, {"oak", "pine"})
    assert choice_words(Sourced[str].model_validate("ash")) == (True, {"ash"})
    assert choice_words(Sourced[Length].model_validate("3 ft"))[0] is False


def test_r5a_6_the_book_pages_and_figures_a_text_names() -> None:
    """r5a-6: the pages a source or a row cites, each of a range or a list, and the figures and
    tables a text names, each of a list."""
    from kilndesigner.design2.audit import _figures, book_pages  # pyright: ignore[reportPrivateUsage]

    assert book_pages("p.9") == {9}
    assert book_pages("pp.83–84") == {83, 84}
    assert book_pages("pp.112-113; p.40") == {112, 113, 40}
    assert book_pages("pp.83–4") == {83, 84}
    assert book_pages("pp.94, 201") == {94, 201}
    assert book_pages("pp.40-41, Fig 5-12") == {40, 41}
    assert book_pages("dataset gaps; verdict roof") == set()
    assert _figures("Figs 2-43, 2-44, 2-45, 2-49 §9.8") == {"F2-43", "F2-44", "F2-45", "F2-49"}
    assert _figures("p.204; Table 5-2") == {"T5-2"}
    assert _figures("Fig. 4-55 and Fig 4-56") == {"F4-55", "F4-56"}


def test_r5a_6_a_source_s_page_is_among_its_row_s() -> None:
    """r5a-6: a source read off a page (printed, drawing, scaled) citing a row read off one is on
    one of the row's pages, or names one of its figures; else the audit asks for a reading again
    (a check). A row with no basis or not given names other pages, and is left out; so is a row
    naming no page, and a source of another status."""

    def said(page: str, row_source: str, status: str = "printed", **extra: Any) -> list[str]:
        row = ("the box's width", "3 ft", status, row_source, "box.width", "", "")
        width = {"value": "36 in", "status": "printed", "page": page, "printed": "3'", **extra}
        d = reference_min(lambda x: x["parts"]["box"].update(width=width | {"ledger": ["min#1"]}))
        return [s for s in _ledger_said(d, row) if "r5a-6" in s]

    assert said("p.9", "p.9") == []
    assert said("p.9", "pp.8-10; verdict width") == []
    assert said("p.9", "p.11 Fig 4-1", figure="Fig 4-1") == []
    assert said("p.9", "dataset width") == []
    assert said("p.9", "p.11", status="assumed-no-basis") == []
    found = said("p.9", "p.11; verdict width")
    assert found == [
        "check box.width: cites min#1 on p.9, but the row found it on p.11 "
        "(r5a-6): read the page again"
    ]
    assert said("p.9", "p.11 Fig 4-1", figure="Fig 4-2")


def test_r5a_1_the_audit_refuses_an_annotated_page_on_a_rule_and_a_source() -> None:
    """r5a-1, the adversary's probes: on a rule and on a printed source, an annotated page is
    refused by the audit; a well-formed one passes."""
    from kilndesigner.design2.audit import audit

    def rule_at(page: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            rule = {"page": page, "on": ["box"], "meets": "the walls stand under 8 ft"}
            rule["words"] = (
                "(2) an unsupported wall 9in. (23cm) thick ... cannot be higher than 8ft"
            )
            rule["condition"] = "an unsupported wall 9 in thick, no higher than 8 ft"
            thickness = {"value": "9 in", "status": "assumed", "rule": rule}
            x["parts"]["box"]["walls"]["sides"]["layers"][0]["thickness"] = thickness

        return change

    def source_at(page: str) -> Change:
        def change(x: dict[str, Any]) -> None:
            width = {"value": "36 in", "status": "printed", "page": page, "printed": "3'"}
            x["parts"]["box"]["width"] = width | {"faces": "inside"}

        return change

    def paged(change: Change) -> list[str]:
        said = audit(reference_min(change), _record())
        return [p.says for p in said if p.says.startswith(("page", "pages"))]

    for page in ("p.941 top", "p.941, left column", "pp.40-941 (scan)", "p.94l", "Plate 941"):
        assert paged(rule_at(page)), page
    assert paged(source_at("p.999 top"))
    assert paged(source_at("p.999"))
    assert paged(rule_at("p.41")) == []
    assert paged(source_at("p.9")) == []


def test_integration_a_user_follower_s_inherited_rows_are_its_base_s(tmp_path: Path) -> None:
    """A user's design takes its base's values as its starting point (R5-11): a value it takes
    unchanged, citing the base's row, is compared with that row in the base, not again in the
    follower, whose own rows and overrides are still compared. A reference follower's inherited
    rows are asked of it, for its own ledger's rows (``taken_problems``)."""
    from kilndesigner.design2.audit import ledger_problems

    wrong = {"value": "40 in", "status": "printed", "page": "p.9", "printed": "40 in"}
    base = _text(
        lambda x: (
            x.update(name="base"),
            x["parts"]["box"].update(width=wrong | {"ledger": ["base#1"]}),
        )
    )
    kit = {"schema": 2, "name": "kit", "mode": "user", "follows": "base"}
    own = kit | {"parts": {"box": {"width": wrong | {"ledger": ["base#1"]}}}}
    folder = _designs(
        tmp_path, {"base": base, "kit": yaml_flow(kit), "own": yaml_flow(own | {"name": "own"})}
    )
    record = _record(_cells("the box's width", "3 ft"), kiln="base")

    def errors(name: str) -> list[str]:
        d = load(folder / f"{name}.yaml")
        return [p.says for p in ledger_problems(d, record, name) if p.level == "error"]

    assert any("base#1" in s for s in errors("base")), errors("base")
    assert errors("kit") == []
    assert any("base#1" in s for s in errors("own")), errors("own")


def test_r5a_7_status_derived_is_refused_without_a_derivation_and_pi_is_built_in() -> None:
    """r5a-7: status derived is a Valued derivation's alone; a part's, a position's, a springing's,
    a constant's or a not_modelled entry's source of status derived works nothing out and is
    refused (a sources.* block cited by a derivation passes). ``pi`` is built into derivations."""
    from kilndesigner.design2.sources import status_problems

    def with_derived(change: Change) -> list[str]:
        return [p for p in status_problems(build(change)) if "works nothing out" in p]

    assert with_derived(
        lambda x: x["parts"]["arch"]["springings"]["left"].update(
            source={"status": "derived", "reason": "from the chamber's width"}
        )
    ) == [
        "arch.springings.left.source is derived, but works nothing out: status derived is a "
        "derivation's (give inferred with its evidence, or assumed with its rule)"
    ]
    assert with_derived(
        lambda x: x.update(
            not_modelled=[
                {
                    "fact": "area",
                    "why": "not stored",
                    "source": {"status": "derived", "reason": "w * h"},
                }
            ]
        )
    ) == [
        "not_modelled[0].source is derived, but works nothing out: status derived is a "
        "derivation's (give inferred with its evidence, or assumed with its rule)"
    ]
    assert with_derived(
        lambda x: x["parts"]["box"].update(
            width={
                "status": "derived",
                "faces": "inside",
                "derive": {
                    "expr": "w * p",
                    "inputs": {
                        "w": "box.length",
                        "p": {"value": "3.14159", "status": "derived", "reason": "pi"},
                    },
                },
            }
        )
    ) == [
        "box.width.derive.inputs.p is derived, but works nothing out: status derived is a "
        "derivation's (give inferred with its evidence, or assumed with its rule)"
    ]
    d = build(
        lambda x: (
            x.update(sources={"calc": {"status": "derived", "reason": "pi * w"}}),
            x["parts"]["box"].update(
                width={
                    "src": "calc",
                    "faces": "inside",
                    "derive": {"expr": "pi * d", "inputs": {"d": "box.length"}},
                }
            ),
        )
    )
    assert [p for p in status_problems(d) if "works nothing out" in p] == []
    expected = round(math.pi * 48.0, 6)
    assert span(d, "box.width") == (expected, expected, expected)


def test_r5a_3_fraction_words_parse_mixed_and_compound_and_reject_non_fractions() -> None:
    """r5a-3: mixed and compound word fractions parse as single numbers ('four and a half' -> 4.5,
    'two-thirds' -> 2/3, 'one-half' -> 0.5); ordinals ('the third chamber'), hyphenated nouns
    ('a half-bat'), adverbs ('halfway up') and ungrounded 'half right' are ignored."""
    from kilndesigner.design2 import rules

    assert rules.every_number("four and a half in.") == [4.5]
    assert rules.every_number("2 and a half inches") == [2.5]
    assert rules.every_number("twenty-one and three-fourths in.") == [21.75]
    assert rules.every_number("1 and two thirds of an inch") == [pytest.approx(1 + 2 / 3)]
    assert rules.every_number("one-half in.") == [0.5]
    assert rules.every_number("two-thirds of the width") == [pytest.approx(2 / 3)]
    assert rules.every_number("three quarters of the chamber") == [0.75]
    assert rules.every_number("the third chamber is 9in. wide") == [9.0]
    assert rules.every_number("it seemed about half right") == []
    assert rules.every_number("a half-bat on the corner") == []
    assert rules.every_number("halfway up the wall") == []
    assert [p.value for p in rules.numbers("four and a half in.")] == [4.5]
    assert [p.value for p in rules.numbers("two-thirds of the width")] == [pytest.approx(2 / 3)]
    assert rules.prints_number("leave four and a half inches below", "4.5 in")
    assert rules.prints_point("one-half in. clear", "0.5 in")
    assert not rules.prints_number("the third chamber is 9in. wide", "0.33 in")
    assert [
        (s.least.value if s.least else None, s.most.value if s.most else None)
        for s in rules.spans("two and a half to four and a half in.")
    ] == [(2.5, 4.5)]


def test_r5a_10_unused_rules_table_entry_is_reported(tmp_path: Path) -> None:
    """r5a-10: an entry in a design's own ``rules`` table that no value or variant cites is
    refused, while rules cited inside a variant or inherited via ``follows`` (r5a-10, R5-9)
    pass."""
    from kilndesigner.design2.sources import rules_table_problems, status_problems

    unused = {
        "p9-idle": {
            "page": "p.9",
            "words": "9 in walls",
            "condition": "a 9 in wall",
        }
    }
    bad = build(lambda x: x.update(rules=unused))
    assert rules_table_problems(bad) == [
        "rules.p9-idle is defined, but no value cites it: drop it, or cite it (r5a-10)"
    ]
    assert any("rules.p9-idle" in p for p in status_problems(bad))

    in_variant = build(
        lambda x: (
            x.update(rules=unused),
            x.update(
                variants={
                    "alt": {
                        "says": "use p9-idle",
                        "set": {
                            "box.width": {
                                "value": "36 in",
                                "faces": "inside",
                                "status": "assumed",
                                "rule": {"key": "p9-idle", "meets": "a 9 in wall"},
                            }
                        },
                    }
                }
            ),
        )
    )
    assert rules_table_problems(in_variant) == []
    assert [
        p for p in status_problems(in_variant.with_variant("alt"), variant=True) if "r5a-10" in p
    ] == []

    base_text = _text(
        lambda x: (
            x.update(name="base", rules=unused),
            x["parts"]["box"].update(
                width={
                    "value": "36 in",
                    "faces": "inside",
                    "status": "assumed",
                    "rule": {"key": "p9-idle", "meets": "a 9 in wall"},
                }
            ),
        )
    )
    follower = {
        "schema": 2,
        "name": "follower",
        "mode": "user",
        "follows": "base",
        "parts": {"box": {"width": {"value": "40 in", "faces": "inside"}}},
    }
    folder = _designs(tmp_path, {"base": base_text, "follower": yaml_flow(follower)})
    assert rules_table_problems(load(folder / "follower.yaml")) == []


def test_r5a_5_not_given_requires_meaningful_says_in_reference_mode() -> None:
    """r5a-5: every ``not_given`` in a reference design must state what the book does or doesn't
    show (``says``), refusing empty strings and bare kind echoes while leaving user designs free."""
    from kilndesigner.design2.sources import user_problems

    def atm(ng: dict[str, Any]) -> Change:
        return lambda x: x["firing"].update(atmosphere={"not_given": ng})

    empty = reference_problems(reference_min(atm({"kind": "not-printed"})))
    assert any("r5a-5" in p and "says nothing" in p for p in empty), empty

    echo = reference_problems(reference_min(atm({"kind": "not-printed", "says": "not printed"})))
    assert any("r5a-5" in p and "says nothing" in p for p in echo), echo

    echo2 = reference_problems(reference_min(atm({"kind": "not-drawn", "says": "Not Drawn"})))
    assert any("r5a-5" in p for p in echo2), echo2

    ok = reference_problems(
        reference_min(
            atm({"kind": "not-printed", "says": "the firing atmosphere isn't stated in the text"})
        )
    )
    assert not [p for p in ok if "r5a-5" in p], ok

    assert user_problems(build(atm({"kind": "not-printed"}))) == []
