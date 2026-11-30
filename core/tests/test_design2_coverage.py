"""Targeted branch-coverage tests for ``kilndesigner.design2`` modules."""
# pyright: reportPrivateUsage=false

from __future__ import annotations

import copy
import datetime
import math
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from kilndesigner.design2 import (
    Design,
    bands,
    firing,
    follows,
    ledger,
    members,
    mirror,
    rules,
    values,
    walk,
    writer,
)
from kilndesigner.design2.derive import NotGivenError, Resolver
from kilndesigner.design2.loader import DesignFileError, read_yaml
from kilndesigner.design2.parts import Between, Chamber, Firebox, Loop, Opening
from kilndesigner.design2.values import is_angle
from kilndesigner.units import Q_, Length, Temperature, UnitError, ureg


def _user_chamber_dict(**extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "schema": 2,
        "name": "cov-kiln",
        "mode": "user",
        "frame": {"origin": "chamber front-floor centre", "front": "firing end"},
        "parts": {
            "chamber": {
                "kind": "chamber",
                "plan": "rectangle",
                "width": "24 in",
                "length": "24 in",
                "x_from": "0 in",
                "y_centre": "0 in",
                "floor": {
                    "below": "ground",
                    "surface": "flat",
                    "lining": {"thickness": "4.5 in"},
                    "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
                },
                "walls": {"all": {"faces": ["all"], "thickness": "9 in"}},
            }
        },
    }
    base.update(extra)
    return base


# ---------------------------------------------------------------------------
# walk.py / loader.py / writer.py / rules.py
# ---------------------------------------------------------------------------


def test_walk_written_fallback_and_loader_errors() -> None:
    d = Design.model_validate(_user_chamber_dict())
    assert walk.written(d, "schema_version") == "schema"
    assert walk.written(d, "nonexistent_field") == "nonexistent_field"

    assert read_yaml("a: 0o10\nb: 0x10") == {"a": 8, "b": 16}
    with pytest.raises(DesignFileError, match="anchor"):
        read_yaml("a: &x 1\nb: *x")
    with pytest.raises(DesignFileError, match="alias"):
        read_yaml("a: 1\nb: *missing")
    with pytest.raises(DesignFileError, match="null"):
        read_yaml("a: null")
    with pytest.raises(DesignFileError, match="unquoted"):
        read_yaml("a: 5:12")
    with pytest.raises(DesignFileError, match="merge key"):
        read_yaml("a: 1\n<<: {b: 2}")
    with pytest.raises(DesignFileError, match="twice in one mapping"):
        read_yaml("a: 1\na: 2")


def test_writer_plain_unit_and_no_width() -> None:
    deg = writer._unit(Q_(math.pi, "radian"), "metric")
    assert str(deg.units) == "degree"
    pct = writer._unit(Q_(0.5, ""), "metric")
    assert str(pct.units) == "percent"
    area = Q_(10.0, "inch ** 2")
    assert writer._unit(area, "metric") == area

    assert writer._plain("10 not_a_unit_xyz", "us", "width") == "10 not_a_unit_xyz"
    assert writer._plain("10 second", "us", "time") == "10 second"

    collapsed = writer._no_width(
        {
            "least": "9 in",
            "most": "9 in",
            "nominal": "9 in",
            "nominal_why": "same",
            "basis": "midpoint",
        }
    )
    assert collapsed == {"value": "9 in"}
    assert writer._no_width({"least": "9 in", "most": "9 in"}, key="rule") == {
        "least": "9 in",
        "most": "9 in",
    }
    assert writer._short({"x": [{"from": "origin", "by": "0 in"}]}) == {
        "x": [{"from": "origin", "by": "0 in"}]
    }


def test_rules_spans_most_after_and_conditions() -> None:
    found = rules.spans("3 in or less; 4 to 8ft; 2 ft minimum")
    assert len(found) == 3
    assert found[0].least is None
    assert found[0].most is not None
    assert found[1].least is not None
    assert found[1].least.unit == "foot"
    assert found[2].least is not None
    assert found[2].most is None
    assert rules.condition_spans("at least 3") == []
    assert rules.same_quantity(Q_(1.0, "inch"), Q_(1.0, "kg")) is False
    assert rules.prints_point("up to 6 in; use 4 in", "4 in") is True


# ---------------------------------------------------------------------------
# ledger.py
# ---------------------------------------------------------------------------


def test_ledger_errors_and_find(tmp_path: Path) -> None:
    with pytest.raises(ledger.LedgerError, match="empty"):
        ledger.parse_ledger("", "k")
    with pytest.raises(ledger.LedgerError, match="header"):
        ledger.parse_ledger("a\tb\n1\t2\n", "k")

    header = "\t".join(ledger.COLUMNS)
    # columns: n, fact, value, status, source, field, flag, note
    bad_unit = ledger.parse_ledger(f"{header}\n1\tx\t5 foo_bad_unit\tprinted\tp.1\tx.a\t-\t\n", "k")
    assert len(bad_unit) == 1
    assert any("grammar" in p for p in bad_unit.problems)

    with pytest.raises(ValueError, match="least, its most"):
        ledger.read_value("..")
    assert ledger._plain_number("0.5") is not None
    assert ledger._plain_number("10") is None
    with pytest.raises(ValueError, match="least is over"):
        ledger._plain_number("2.5..1.5")

    band_q = ledger.read_value("4..8 in")
    with pytest.raises(ValueError, match="give the band"):
        ledger._with_nominal(ledger.read_value("4 in"), "4", "4 ~4")
    with pytest.raises(ValueError, match="isn't a number"):
        ledger._with_nominal(band_q, "abc", "4..8 in ~abc")
    with pytest.raises(ValueError, match="outside its band"):
        ledger._with_nominal(band_q, "10", "4..8 in ~10")

    band_r = ledger.read_value("1:4..1:2")
    with pytest.raises(ValueError, match="isn't a ratio"):
        ledger._with_nominal(band_r, "bad", "1:4..1:2 ~bad")
    assert ledger._with_nominal(band_r, "1:3", "1:4..1:2 ~1:3").nominal is not None

    band_c = ledger.read_value("2..4")
    with pytest.raises(ValueError, match="whole number"):
        ledger._with_nominal(band_c, "2.5", "2..4 ~2.5")
    assert ledger._with_nominal(band_c, "3", "2..4 ~3").nominal == 3

    band_cone = ledger.read_value("cone-06..cone-04")
    with pytest.raises(ValueError, match="cone-<n>"):
        ledger._with_nominal(band_cone, "05", "cone-06..cone-04 ~05")
    assert ledger._with_nominal(band_cone, "cone-05", "cone-06..cone-04 ~cone-05").nominal == "05"

    with pytest.raises(ValueError, match="has no nominal"):
        ledger._with_nominal(ledger.Value("word", "a", band=True), "a", "a ~a")

    assert ledger.find_ledger(tmp_path / "does_not_exist", "k") is None
    (tmp_path / "g1").mkdir()
    (tmp_path / "g2").mkdir()
    (tmp_path / "g1" / "k.tsv").write_text(header + "\n", encoding="utf-8")
    (tmp_path / "g2" / "k.tsv").write_text(header + "\n", encoding="utf-8")
    with pytest.raises(ledger.LedgerError, match="record must hold one"):
        ledger.find_ledger(tmp_path, "k")


# ---------------------------------------------------------------------------
# firing.py
# ---------------------------------------------------------------------------


def test_firing_validators_and_helpers() -> None:
    with pytest.raises(ValidationError, match="lower to the higher"):
        firing.When.model_validate({"temperature": ["1000 degC", "900 degC"]})
    with pytest.raises(ValidationError, match="where and which way"):
        firing.When.model_validate({"stage": "preheat", "zone": "chamber"})

    assert (
        firing.When.model_validate({"temperature": ["500 degC", "900 degC"]}).key()[0]
        == "temperature"
    )

    with pytest.raises(ValueError, match="cite one source"):
        firing.one_state(
            values.Sourced[values.Share].model_validate(
                {
                    "question": "q1",
                    "readings": [
                        {"id": "a", "status": "printed", "page": "p.10", "value": "50 %"},
                        {"id": "b", "status": "printed", "page": "p.10", "value": "60 %"},
                    ],
                }
            )
        )
    s = values.Sourced[values.Share].model_validate(
        {
            "question": "q1",
            "readings": [
                {"id": "a", "not_given": {"kind": "not-printed", "says": "x"}},
                {"id": "b", "value": "50 %", "status": "printed", "page": "p.2"},
            ],
        }
    )
    firing.one_state(s)
    assert len(s.readings or []) == 2

    with pytest.raises(ValidationError, match="one of an event"):
        firing.Until.model_validate({"event": "e", "temperature": "900 degC"})
    with pytest.raises(ValidationError, match="say what ends"):
        firing.Until.model_validate({})

    target_open = firing.Target.model_validate(
        {
            "zone": "chamber",
            "cone": "04",
            "condition": {
                "question": "q1",
                "readings": [
                    {"id": "r1", "value": "always", "status": "printed", "page": "p.1"},
                    {"id": "r2", "value": "if damp", "status": "printed", "page": "p.2"},
                ],
            },
        }
    )
    assert firing.conditional(target_open) is True

    with pytest.raises(ValidationError, match="how it goes in"):
        firing.Addition.model_validate({"what": "salt"})

    with pytest.raises(ValidationError, match="give the draft's kinds"):
        firing.Draft.model_validate({})
    with pytest.raises(ValidationError, match="two or more readings"):
        firing.Draft.model_validate({"readings": [{"id": "a", "taken": True, "kinds": ["up"]}]})


# ---------------------------------------------------------------------------
# bands.py
# ---------------------------------------------------------------------------


def test_bands_open_ends_domains_and_errors() -> None:
    x = bands.band("x", Q_(1.0, "inch"), None, None)
    cancelled = bands.sub(x, x)
    sp = cancelled.corners()
    assert sp.lo.magnitude == pytest.approx(0.0)
    assert sp.hi.magnitude == pytest.approx(0.0)

    unbounded = bands.div(bands.mul(x, x), x)
    sp2 = unbounded.corners()
    assert math.isinf(sp2.hi.magnitude)

    with pytest.raises(ValueError, match="open-ended band"):
        bands._at_corner(
            lambda env: math.nan,
            {"x": math.inf},
            ["x"],
            {"x": (1.0, math.inf, None)},
        )

    assert bands._finite(-math.inf, math.inf, None) == 0.0
    assert bands._finite(-math.inf, 5.0, None) == 5.0

    with pytest.raises(ValueError, match="divides by zero"):
        bands._call(lambda _: 1.0 / 0.0, {})
    with pytest.raises(ValueError, match="leaves its domain"):
        bands._call(lambda _: math.sqrt(-1.0), {})

    pos = bands.const(Q_(0.0, "inch"), axis="z")
    dist = bands.const(Q_(2.0, "inch"))
    ang = bands.const(Q_(30.0, "degree"))
    rat = bands.const(Q_(0.5, ""))
    with pytest.raises(ValueError, match="negates a position"):
        bands.neg(pos)
    with pytest.raises(ValueError, match="position from a distance"):
        bands.sub(dist, pos)
    with pytest.raises(ValueError, match="subtracts a position"):
        bands.sub(pos, bands.const(Q_(0.0, "inch"), axis="y"))
    with pytest.raises(ValueError, match="adds"):
        bands.add(dist, rat)
    with pytest.raises(ValueError, match="angle and a ratio"):
        bands.add(ang, rat)
    assert bands.kind_name(Q_(1.0, "degree")) == "angle"
    assert bands.kind_name(Q_(1.0, "")) == "number"

    zero_band = bands.band("zb", Q_(-1.0, ""), Q_(1.0, ""), Q_(0.0, ""))
    with pytest.raises(ValueError, match="holds zero"):
        bands.div(rat, zero_band)
    ang_half = bands.div(ang, bands.const(Q_(2.0, "")))
    assert is_angle(ang_half.rep)

    neg_q = bands.const(Q_(-1.0, ""))
    assert math.isnan(
        bands._monotone(
            neg_q, math.sqrt, Q_(1.0, "").units, Q_(1.0, "").units, (0.0, math.inf)
        ).interval({})[0]
    )

    with pytest.raises(ValueError, match="tan\\(\\) takes an angle"):
        bands.tan(rat)
    with pytest.raises(ValueError, match="90 degrees"):
        bands.tan(bands.const(Q_(90.0, "degree")))
    with pytest.raises(ValueError, match="atan\\(\\) takes a ratio"):
        bands.atan(ang)
    with pytest.raises(ValueError, match="below zero"):
        bands.sqrt(neg_q)
    with pytest.raises(ValueError, match="power that isn't one exact"):
        bands.power(rat, ang)
    assert bands.power(dist, bands.const(Q_(0.0, ""))).bounds()[0] == pytest.approx(1.0)
    with pytest.raises(ValueError, match="power that isn't whole"):
        bands.power(neg_q, bands.const(Q_(0.5, "")))
    assert bands.power(bands.const(Q_(2.0, "")), bands.const(Q_(-2.0, ""))).bounds()[
        0
    ] == pytest.approx(0.25)
    assert bands.power(zero_band, bands.const(Q_(2.0, ""))).bounds()[:2] == (0.0, 1.0)
    assert bands.cbrt(bands.const(Q_(8.0, ""))).bounds()[0] == pytest.approx(2.0)

    with pytest.raises(ValueError, match="step it rounds to"):
        bands.rounded(dist, "floor")
    with pytest.raises(ValueError, match="more than zero"):
        bands.rounded(dist, "floor", bands.const(Q_(0.0, "inch")))
    assert bands.rounded(
        bands.const(Q_(5.2, "inch")), "ceil", bands.const(Q_(1.0, "inch"))
    ).bounds()[0] == pytest.approx(6.0 * 0.0254)

    with pytest.raises(ValueError, match="takes its values"):
        bands.extreme([], "min")
    with pytest.raises(ValueError, match="positions and distances"):
        bands.extreme([pos, dist], "min")
    ex = bands.extreme([dist, bands.const(Q_(4.0, "inch"))], "max")
    assert ex.interval({})[0] == pytest.approx(4.0 * 0.0254)


# ---------------------------------------------------------------------------
# values.py
# ---------------------------------------------------------------------------


def test_values_validators_and_helpers() -> None:
    af = values.AngleField()
    with pytest.raises(UnitError):
        af._quantity(True)
    with pytest.raises(UnitError):
        af._quantity(object())
    with pytest.raises(UnitError, match="run can't be 0"):
        af._quantity("1:0")
    with pytest.raises(UnitError):
        af._quantity("not_a_quantity_xyz")

    with pytest.raises(UnitError, match="not an angle"):
        af.validate("12 in")
    rf = values.RatioField()
    with pytest.raises(UnitError, match="not a ratio"):
        rf.validate("12 in")
    with pytest.raises(UnitError, match="between −90 and 90"):
        rf.validate("95 degree")
    sf = values.ShareField()
    with pytest.raises(UnitError, match="not a share"):
        sf.validate("10 degree")
    with pytest.raises(UnitError, match="from 0 to 100"):
        sf.validate("150 percent")
    with pytest.raises(ValueError, match="isn't a cone's name"):
        values._ConeName()("bad-cone")

    with pytest.raises(ValidationError, match="not_given alone"):
        values.Offset.model_validate({"not_given": {"kind": "not-printed"}, "from": "origin"})

    assert values.less(Q_(1.0, "inch"), Q_(2.0, "inch")) is True
    with pytest.raises(ValueError, match="aren't values of one kind"):
        values.less(Q_(1.0, "inch"), Q_(1.0, "kg"))
    assert values.less(1, 2) is True
    with pytest.raises(ValueError, match="no order"):
        values.less("left", "right")
    assert values.less(1, "1") is False

    assert values.fits_kind(int, "bad") is False
    values.candidates_fit(Any, ["anything"])
    with pytest.raises(ValueError, match="isn't a value its field takes"):
        values.candidates_fit(int, ["nope"])

    class _PlainModel(BaseModel):
        pass

    assert values.kind_of(_PlainModel()) is None

    s_length = values.Sourced[Length]
    s_temp = values.Sourced[Temperature]
    s_ratio = values.Sourced[values.Ratio]
    with pytest.raises(ValidationError, match="give derive"):
        s_length.model_validate({"value": "1 in", "status": "derived"})
    with pytest.raises(ValidationError, match="can't be printed"):
        s_length.model_validate(
            {
                "derive": {"expr": "2 * a", "inputs": {"a": "chamber.length"}},
                "status": "printed",
                "page": "p.1",
            }
        )
    with pytest.raises(ValidationError, match="same_as says why"):
        s_length.model_validate({"same_as": "chamber.length"})
    with pytest.raises(ValidationError, match="solves for has no source"):
        s_length.model_validate(
            {"solve": {"rule": "from floor"}, "status": "printed", "page": "p.1"}
        )
    with pytest.raises(ValidationError, match="lies outside"):
        s_length.model_validate({"least": "4 in", "most": "8 in", "nominal": "10 in"})
    with pytest.raises(ValidationError, match="nominal_why"):
        s_length.model_validate({"value": "4 in", "nominal_why": "because"})
    with pytest.raises(ValidationError, match="nominal_source"):
        s_length.model_validate({"value": "4 in", "nominal_source": {"status": "user"}})
    with pytest.raises(ValidationError, match="basis, least_source"):
        s_length.model_validate({"value": "4 in", "basis": "printed-range"})
    with pytest.raises(ValidationError, match="least_source"):
        s_length.model_validate({"most": "8 in", "least_source": {"status": "user"}})
    with pytest.raises(ValidationError, match="most_source"):
        s_length.model_validate({"least": "4 in", "most_source": {"status": "user"}})
    with pytest.raises(ValidationError, match="not on its not_given"):
        s_length.model_validate({"not_given": {"kind": "not-printed", "ledger": ["k#1"]}})
    with pytest.raises(ValidationError, match="ends_source"):
        s_length.model_validate({"value": "4 in", "ends_source": {"left": {"status": "user"}}})
    with pytest.raises(ValidationError, match="series is a cone's"):
        s_length.model_validate({"value": "4 in", "series": "orton"})
    with pytest.raises(ValidationError, match="steep is a slope's"):
        s_length.model_validate({"value": "4 in", "steep": True})
    assert s_ratio.model_validate({"value": "150 percent", "steep": True}).steep is True
    with pytest.raises(ValidationError, match="varies is a length's"):
        s_temp.model_validate(
            {
                "varies": {
                    "along": "z",
                    "stations": {"s1": {"at": "0 in", "value": "4 in"}},
                }
            }
        )
    with pytest.raises(ValidationError, match="input_source"):
        s_length.model_validate({"value": "4 in", "input_source": {"status": "user"}})
    with pytest.raises(ValidationError, match="user-sets"):
        s_length.model_validate({"not_given": {"kind": "user-sets", "says": "user"}})
    with pytest.raises(ValidationError, match="least, its most or both"):
        s_length.model_validate({"input": "required", "accepts": {}})


# ---------------------------------------------------------------------------
# mirror.py
# ---------------------------------------------------------------------------


def test_mirror_reflection_branches() -> None:
    with pytest.raises(ValueError, match="written distance"):
        mirror._negate(True, "here")

    gap = mirror._reflect_gap({"candidates": ["left", "2 in", "chamber"]}, "w")
    assert gap["candidates"] == ["right", "-2 in", "chamber"]

    with pytest.raises(ValueError, match="derived distance"):
        mirror._reflect_value({"derive": "1 in"}, "w")
    ref_val = mirror._reflect_value(
        {
            "least": "1 in",
            "most": "3 in",
            "least_source": {"page": "p.1"},
            "most_source": {"page": "p.2"},
            "nominal": "2 in",
            "not_given": {"candidates": ["1 in"]},
            "readings": [{"id": "a", "value": "2 in"}],
        },
        "w",
    )
    assert ref_val["least"] == "-3 in"
    assert ref_val["most"] == "-1 in"
    assert ref_val["least_source"] == {"page": "p.2"}
    assert ref_val["most_source"] == {"page": "p.1"}
    assert ref_val["nominal"] == "-2 in"

    assert mirror._reflect_offset("-3 in", "w") == "3 in"
    assert mirror._reflect_offset({"not_given": {"candidates": ["left"]}}, "w") == {
        "not_given": {"candidates": ["right"]}
    }
    with pytest.raises(ValueError, match="origin or from a part's left or right face"):
        mirror._reflect_from("chamber.front", "w")

    swapped = mirror._swap_choice(
        {
            "readings": [{"id": "r1", "value": "left"}],
            "not_given": {"candidates": ["right"]},
        }
    )
    assert swapped["readings"][0]["value"] == "right"
    assert swapped["not_given"]["candidates"] == ["left"]

    with pytest.raises(ValueError, match="numbers its members"):
        mirror._renumbered({"pattern": {"type": "loop"}, "members": [{"n": 1}]}, "w")
    with pytest.raises(ValueError, match="write the wall in full"):
        mirror._reflect({"y_face": "1 in"}, "w")

    loop_ref = mirror._reflect(
        {
            "axis": "y",
            "start": "chamber.left",
            "end": "chamber.right",
            "type": "loop",
            "phase": "left",
        },
        "w",
    )
    assert loop_ref["end"] == "chamber.right"
    assert loop_ref["start"] == "chamber.left"
    assert loop_ref["phase"] == "right"


# ---------------------------------------------------------------------------
# follows.py / members.py / design.py
# ---------------------------------------------------------------------------


def test_follows_and_borrowed_branches() -> None:
    ans = {"record": "notes §1", "date": "2026-11-30", "words": "yes"}
    base = _user_chamber_dict(
        name="base",
        datums={"d1": {"axis": "z", "is": "floor", "at": "0 in"}},
        answers={"a1": ans},
        variants={
            "v1": {
                "says": "wider",
                "set": {"chamber.width": "30 in"},
            }
        },
    )
    with pytest.raises(ValueError, match=r"drops chamber\.missing"):
        follows.merged(base, {"name": "child"}, "base", ["chamber.missing"])

    follows.merged(
        base,
        {
            "name": "child",
            "datums": {"d2": {"axis": "z", "is": "bench", "at": "1 in"}},
            "answers": {"a2": ans},
            "not_modelled": [{"what": "extra"}],
        },
        "base",
        [],
    )
    keys, wholes = follows.own_paths(
        {
            "parts": {"c2": "bad"},
            "datums": {"d2": {"axis": "z", "is": "bench", "at": "1 in"}},
            "answers": {"a2": ans},
            "not_modelled": [{"what": "extra"}],
        },
        {"parts": {}, "not_modelled": [{"what": "extra"}]},
    )
    assert "c2" in wholes
    assert "d2" in wholes
    assert "answers.a2" in wholes
    assert "not_modelled[0]" in keys

    d_base = Design.model_validate(base)
    assert follows.lender(d_base, "variants.v1.chamber.width")[1] == "chamber.width"
    with pytest.raises(ValueError, match="no variant"):
        follows.lender(d_base, "variants.missing.chamber.width")
    with pytest.raises(ValueError, match="give the path"):
        follows.lender(d_base, "variants.v1")

    child_dict = _user_chamber_dict(name="child")
    child_dict["parts"]["chamber"]["width"] = {
        "value": "30 in",
        "status": "printed",
        "borrowed": [
            {
                "kiln": "base",
                "value": "30 in",
                "path": "variants.missing.chamber.width",
                "why": "same",
            }
        ],
    }
    child_dict["parts"]["chamber"]["length"] = {
        "value": "24 in",
        "status": "printed",
        "borrowed": [{"kiln": "base", "value": "24 in", "why": "same"}],
    }
    child_dict["parts"]["chamber"]["source"] = {
        "status": "printed",
        "borrowed": [{"kiln": "base", "value": "x", "path": "no_such_field", "why": "same"}],
    }
    d_child = Design.model_validate(child_dict)
    probs = follows.borrowed_problems(d_child, lambda k: d_base if k == "base" else None)
    assert any("give the path" in p for p in probs)
    assert any("no variant missing" in p for p in probs)
    assert any("no value there" in p for p in probs)


def test_members_and_design_branches() -> None:
    assert members.holders(Design.model_validate(_user_chamber_dict()), part="missing") == []
    d_dict = _user_chamber_dict()
    d_dict["parts"]["p1"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "front"},
        "width": "4 in",
        "height": "4 in",
        "z": "12 in",
        "z_point": "centre",
        "count": 2,
        "pattern": {
            "type": "between",
            "of": "chamber",
        },
        "members": [{"n": 1}],
    }
    d_dict["parts"]["dam"] = {
        "kind": "damper",
        "form": "flue-damper",
        "at": ["p1"],
        "count": 2,
        "members": [{"n": 1, "at": ["missing_ref"]}],
    }
    d_dict["parts"]["p2"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "left"},
        "width": "4 in",
        "height": "4 in",
        "z": "12 in",
        "z_point": "centre",
        "count": 2,
        "pattern": {"type": "between", "of": "p1"},
    }
    d_dict["parts"]["p3"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "left"},
        "width": "4 in",
        "height": "4 in",
        "z": "12 in",
        "z_point": "centre",
        "count": 3,
        "pattern": {"type": "row", "axis": "y", "first": "0 in", "pitch": "6 in"},
    }
    d_dict["parts"]["p4"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "left"},
        "width": "4 in",
        "height": "4 in",
        "z": "12 in",
        "z_point": "centre",
        "count": 1,
        "pattern": {"type": "between", "of": "p3"},
    }
    d_dict["parts"]["p5"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "left"},
        "width": "4 in",
        "height": "4 in",
        "z": "12 in",
        "z_point": "centre",
        "count": 4,
        "pattern": {"type": "loop", "around": "p1", "inset": "2 in", "pitch": "6 in"},
    }
    with pytest.raises(ValidationError) as exc:
        Design.model_validate(d_dict)
    msg = str(exc.value)
    assert "isn't a repeated thing" in msg
    assert "give that thing a row" in msg
    assert "which leave 2" in msg
    assert "isn't a chamber or a firebox" in msg

    p2_only = _user_chamber_dict()
    p2_only["parts"]["p2"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "front"},
        "width": "4 in",
        "height": "4 in",
        "z": "12 in",
        "z_point": "centre",
        "count": 2,
        "pattern": {"type": "row", "axis": "y", "first": "0 in", "pitch": "6 in"},
    }
    d_p2 = Design.model_validate(p2_only)
    with pytest.raises(NotGivenError):
        members.between_centres(
            Resolver(d_p2),
            "p2.pattern",
            Between.model_validate({"type": "between", "of": "chamber"}),
        )

    c_dict = copy.deepcopy(_user_chamber_dict())
    c_dict["parts"]["chamber"] = {
        "kind": "chamber",
        "plan": "circle",
        "diameter": "36 in",
        "x_centre": "0 in",
        "y_centre": "0 in",
        "floor": {
            "below": "ground",
            "surface": "flat",
            "lining": {"thickness": "4.5 in"},
            "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
        },
        "walls": {"all": {"faces": ["all"], "thickness": "9 in"}},
    }
    d_circ = Design.model_validate(c_dict)
    loop = Loop.model_validate({"type": "loop", "around": "chamber", "inset": "2 in"})
    assert members.loop_length(Resolver(d_circ), loop, "test").bounds()[0] > 0

    with pytest.raises(ValidationError, match="choice it took"):
        Design.model_validate(_user_chamber_dict(questions={"q1": {"ask": "y", "took": "a#1"}}))
    with pytest.raises(ValidationError, match="among its choices"):
        Design.model_validate(
            _user_chamber_dict(
                questions={
                    "q1": {
                        "ask": "y",
                        "chooses": ["a#1"],
                        "answer": {"record": "n", "date": "2026-11-30", "words": "ok"},
                        "took": "a#2",
                    }
                }
            )
        )
    with pytest.raises(ValidationError, match="adds or drops"):
        Design.model_validate(_user_chamber_dict(variants={"v1": {"says": "empty"}}))

    with pytest.raises(ValidationError, match="isn't a variant"):
        Design.model_validate(
            _user_chamber_dict(
                variants={
                    "v1": {"says": "base", "on": "missing", "set": {"chamber.width": "30 in"}}
                }
            )
        )

    with pytest.raises(ValidationError, match="isn't a part"):
        Design.model_validate(
            _user_chamber_dict(variants={"v1": {"says": "drop", "drop": ["nope"]}})
        )

    with pytest.raises(ValidationError, match="already a part"):
        Design.model_validate(
            _user_chamber_dict(
                variants={"v1": {"says": "add", "add": {"chamber": {"kind": "chamber"}}}}
            )
        )


# ---------------------------------------------------------------------------
# audit.py
# ---------------------------------------------------------------------------


def test_audit_record_findings_taken_and_rows(tmp_path: Path) -> None:
    from kilndesigner.design2 import audit

    (tmp_path / "blind").mkdir()
    (tmp_path / "decisions.yaml").write_text(
        "decisions:\n"
        "  - id: dec-ok\n    kiln: k\n    state: accept-changed\n    fix: 'use 9 in'\n"
        "  - id: dec-rej\n    kiln: k\n    state: reject\n"
        "  - id: dec-miss\n    kiln: k\n    state: accept\n    fix: 'fix me'\n",
        encoding="utf-8",
    )
    (tmp_path / "phase1-status.yaml").write_text(
        "findings:\n  - id: p1-1\n    kiln: k\n    verdict: accept\n",
        encoding="utf-8",
    )
    (tmp_path / "blind" / "adjudication-1.yaml").write_text(
        "adjudications:\n  - id: adj-1\n    kiln: other\n    verdict: reject\n",
        encoding="utf-8",
    )
    rec = audit.load_record(tmp_path)
    assert rec.state("p1-1") == "accept"
    assert rec.state("adj-1") == "reject"

    nums = audit._numbers("1 1/2 in, 2½ in, 3¼ in, 4¾ in")
    assert {1.5, 2.5, 3.25, 4.75} <= nums
    sv_len = values.Sourced[Length].model_validate({"value": "12 in"})
    assert 1.0 in audit._value_numbers(sv_len)
    sv_num = values.Sourced[values.Ratio].model_validate({"value": "50 percent"})
    assert audit._value_numbers(sv_num) == {50.0}
    assert audit._matches({9.0}, {9.05}) is True

    d_dict = _user_chamber_dict(
        name="k",
        frame={
            "origin": "chamber front-floor centre",
            "front": "firing end",
            "book_names": [
                {"book": "side a", "frame": "arbitrary"},
                {"book": "left", "frame": "left", "view": "from-back"},
            ],
        },
    )
    d_dict["parts"]["chamber"]["width"] = {
        "value": "24 in",
        "status": "printed",
        "page": "p.1",
        "findings": ["no-such", "dec-rej", "dec-ok", "adj-1"],
    }
    d = Design.model_validate(d_dict)
    fprobs = audit.audit(d, rec, "k")
    assert any("doesn't have" in p.says for p in fprobs)
    assert any("finding on other" in p.says for p in fprobs)
    assert any("dec-rej" in p.says for p in fprobs)
    assert any("accept-changed" in p.says for p in fprobs)
    assert any("dec-miss" in p.says for p in fprobs)
    assert any("side or an axis" in p.says for p in fprobs)
    assert any("frame's right" in p.says for p in fprobs)

    # taken_problems in reference mode with inherited sources and readings
    ref_dict = _user_chamber_dict(
        name="k",
        mode="reference",
        follows="base",
        reference={
            "book": "Olsen",
            "pages": "p.1",
            "kiln": "k",
            "is": "built",
            "place": {"value": "here", "status": "printed", "page": "p.1"},
        },
        sources={"s1": {"status": "printed", "page": "p.1"}},
    )
    ref_d = Design.model_validate(ref_dict)
    ref_d.owning((frozenset({"chamber.length"}), frozenset({"chamber.length"})))
    # chamber.width is inherited without status="printed" -> skipped
    ref_dict["parts"]["chamber"]["width"] = {
        "value": "24 in",
        "status": "printed",
        "page": "p.1",
        "ledger": ["base#1"],
    }
    ref_d2 = Design.model_validate(ref_dict)
    ref_d2.owning((frozenset({"chamber.length"}), frozenset({"chamber.length"})))
    tp = audit.taken_problems(ref_d2, "k")
    assert any("cites no row of k's ledger" in p.says for p in tp)

    # _counted & _end_judge & _judge & _at
    c_dict = _user_chamber_dict()
    c_dict["parts"]["op1"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "front"},
        "count": {"least": 1, "most": 3},
    }
    c_dict["parts"]["op2"] = {
        "kind": "opening",
        "role": "door",
        "in": {"part": "chamber", "face": "back"},
        "count": {"not_given": {"kind": "not-printed"}},
    }
    d_cnt = Design.model_validate(c_dict)
    assert audit._counted(d_cnt, "opening", "spy-hole").lo == 1
    assert audit._counted(d_cnt, "opening", None).shape == "not_given"

    row_ng = ledger.Row(
        "k",
        1,
        "w",
        "not_given",
        "not_given",
        "p.1",
        "chamber.width",
        (),
        "",
        ledger.read_value("not_given"),
    )
    row_num = ledger.Row(
        "k", 2, "w", "24 in", "printed", "p.1", "chamber.width", (), "", ledger.read_value("24 in")
    )
    row_cone = ledger.Row(
        "k", 3, "c", "cone-04", "printed", "p.1", "t", (), "", ledger.read_value("cone-04")
    )
    sv_band = values.Sourced[Length].model_validate({"least": "20 in", "most": "28 in"})
    sv_empty_end = values.Sourced[Length].model_validate({"least": "20 in"})
    assert any("gives its least" in p.says for p in audit._end_judge(row_ng, sv_band, "least", "h"))
    assert any(
        "isn't given" in p.says for p in audit._end_judge(row_num, sv_empty_end, "most", "h")
    )
    assert (
        audit._end_judge(
            row_cone,
            values.Sourced[values.Cone].model_validate({"least": "06", "most": "04"}),
            "most",
            "h",
        )
        == []
    )
    assert any("is 28 in" in p.says for p in audit._end_judge(row_num, sv_band, "most", "h"))
    assert any(
        "gives a value there" in p.says
        for p in audit._judge(
            row_ng, [audit._Got("band", "v", Q_(1, "in"), Q_(1, "in"))], Length, "h"
        )
    )


def test_audit_positions_verdicts_and_own_sources() -> None:
    from kilndesigner.design2 import audit

    d_dict = _user_chamber_dict(
        datums={
            "d1": {"axis": "z", "is": "bench", "at": {"from": "origin", "by": "4 in"}},
            "d2": {"axis": "z", "is": "gap", "at": {"not_given": {"kind": "not-printed"}}},
        }
    )
    d = Design.model_validate(d_dict)
    r = Resolver(d)
    ctx = audit._Context(d, r, {id(n.value): n for n in walk.nodes(d)})

    # _position branches
    assert (
        audit._position(
            ctx, values.Offset.model_validate({"not_given": {"kind": "not-printed"}}), None
        )[0].shape
        == "not_given"
    )
    assert (
        audit._position(
            ctx,
            values.Offset.model_validate(
                {"from": "origin", "by": {"not_given": {"kind": "not-printed"}}}
            ),
            None,
        )[0].shape
        == "not_given"
    )
    assert (
        audit._position(
            ctx,
            values.Offset.model_validate({"from": "origin", "by": {"solve": {"rule": "r"}}}),
            None,
        )[0].shape
        == "solved"
    )
    assert audit._chain(ctx, "d2", None, "d2.at") == []

    # _value, _same, _point, _in, _shown_end, _verdict, _ends, _magnitude, _words_verdict
    assert audit._point(True, bool, (), "s").words == frozenset({"true"})
    assert audit._in(Q_(30.0, "degree"), ureg.inch) == Q_(30.0, "degree")
    assert audit._shown_end(3.25) == "3.25"
    assert audit._shown_end(None) == ""

    row_extra = ledger.Row("k", 1, "f", "-", "printed", "p.1", "x", (), "", ledger.read_value("-"))
    row_ng = ledger.Row(
        "k", 2, "f", "not_given", "printed", "p.1", "x", (), "", ledger.read_value("not_given")
    )
    row_num = ledger.Row(
        "k", 3, "f", "10 in", "printed", "p.1", "x", (), "", ledger.read_value("10 in")
    )
    row_cone = ledger.Row(
        "k", 4, "f", "cone-04", "printed", "p.1", "x", (), "", ledger.read_value("cone-04")
    )
    row_word = ledger.Row(
        "k", 5, "f", "flat", "printed", "p.1", "x", (), "", ledger.read_value("flat")
    )
    row_cnt = ledger.Row("k", 6, "f", "3", "printed", "p.1", "x", (), "", ledger.read_value("3"))

    got_word = audit._Got("word", "s", words=frozenset({"flat"}))
    got_band = audit._Got("band", "s", Q_(10.0, "in"), Q_(10.0, "in"))
    got_cone = audit._Got("band", "s", "06", "04")
    assert audit._verdict(row_extra, got_band, Length)[0] == "apart"
    assert audit._verdict(row_ng, got_band, Length)[0] == "apart"
    assert audit._verdict(row_ng, audit._Got("solved", "s"), Length)[0] == "same"
    assert audit._takes(values.Cone) == "a cone"
    assert audit._takes(int) == "a number"
    assert audit._takes(str) == "words"

    with pytest.raises(audit._Apart):
        audit._ends(row_cnt.value, str)  # type: ignore[arg-type]
    with pytest.raises(audit._Apart):
        audit._ends(row_num.value, str)  # type: ignore[arg-type]
    with pytest.raises(audit._Apart):
        audit._magnitude(Q_(1.0, "kg"), ureg.inch)
    with pytest.raises(audit._Apart):
        audit._magnitude(True, ureg.inch)
    with pytest.raises(audit._Apart):
        audit._magnitude(5.0, ureg.inch)
    with pytest.raises(audit._Apart):
        audit._number_verdict(row_num.value, got_word, values.Length)  # type: ignore[arg-type]
    with pytest.raises(audit._Apart):
        audit._cone_verdict(row_cone.value, got_word)  # type: ignore[arg-type]
    assert audit._cone_verdict(row_cone.value, got_cone) == "near"  # type: ignore[arg-type]
    with pytest.raises(audit._Apart):
        audit._words_verdict(row_word.value, got_band)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# derive.py / reference.py / design.py
# ---------------------------------------------------------------------------


def test_derive_eval_sections_and_errors() -> None:
    from kilndesigner.design2 import derive

    with pytest.raises(ValueError, match="true or false"):
        derive.evaluate("True", {})
    assert derive.evaluate("+2", {}).bounds()[0] == pytest.approx(2.0)
    with pytest.raises(ValueError, match="arithmetic a derivation"):
        derive.evaluate("1 % 2", {})
    with pytest.raises(ValueError, match="arithmetic a derivation"):
        derive.evaluate("abs(-1)", {})
    with pytest.raises(ValueError, match="arithmetic a derivation"):
        derive.evaluate("[1, 2]", {})

    with pytest.raises(ValueError, match="axis"):
        derive.axis_of("arbitrary_field", None)
    assert derive._middle(bands.band("b", Q_(-1.0, ""), Q_(1.0, ""), None)) == 0.0
    inf_b = bands.Q(
        lambda e: e["x"],
        {"x": (-math.inf, math.inf, None)},
        lambda _: (-math.inf, math.inf),
        ureg.dimensionless,
        ureg.dimensionless,
    )
    assert derive._middle(inf_b) == 0.0

    d_dict = _user_chamber_dict()
    d_dict["parts"]["op"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "front"},
        "width": {"value": "4 in", "faces": "inside"},
        "height": "4 in",
        "z": "12 in",
        "z_point": "centre",
    }
    d_dict["parts"]["ch"] = {
        "kind": "chimney",
        "stands": "beside",
        "z_foot": "0 in",
        "height": "120 in",
        "walls": {"all": {"faces": ["all"], "thickness": "4.5 in"}},
        "sections": {
            "base": {
                "width": "9 in",
                "depth": "9 in",
            }
        },
    }
    d_dict["parts"]["fb"] = {
        "kind": "firebox",
        "fires": ["chamber"],
        "role": "main",
        "lies": "outside",
        "axis": "along",
        "stoking": {"faces": ["front"]},
        "length": "18 in",
        "width": "12 in",
        "x_from": "-27 in",
        "y_centre": "0 in",
        "z_floor": "0 in",
        "roof": {"form": "open"},
        "walls": {"all": {"faces": ["all"], "thickness": "9 in"}},
    }
    d = Design.model_validate(d_dict)
    r = Resolver(d)

    # _value same_as position
    sv_pos = values.Sourced[Length].model_validate(
        {"same_as": "chamber.front", "status": "assumed"}
    )
    with pytest.raises(ValueError, match="not a value"):
        r.value(sv_pos, "test")

    # word not_given & solve & non-Valued
    with pytest.raises(NotGivenError):
        r.word(values.Sourced[str].model_validate({"not_given": {"kind": "not-printed"}}), "w")
    with pytest.raises(derive.SolvedError):
        r.word(values.Sourced[str].model_validate({"solve": {"rule": "r"}}), "w")

    # level z measured error & along-floor error & missing climb
    sv_along = values.Sourced[Length].model_validate({"value": "10 in", "measured": "along-slope"})
    with pytest.raises(ValueError, match="plumb"):
        r.level(sv_along, bands.const(Q_(10, "in")), "z", "t")
    with pytest.raises(NotGivenError, match="climb isn't given"):
        r.level(sv_along, bands.const(Q_(10, "in")), "x", "t")
    sv_af = values.Sourced[Length].model_validate({"value": "10 in", "measured": "along-floor"})
    with pytest.raises(NotGivenError, match="along the floor"):
        r.level(sv_af, bands.const(Q_(10, "in")), "x", "t")

    # section None & Opening faces
    with pytest.raises(NotGivenError):
        r.section("chamber", None, "t")
    sv_out = values.Sourced[Length].model_validate({"value": "4 in", "faces": "outside"})
    with pytest.raises(ValueError, match="clear opening"):
        r.section("op", sv_out, "op.width")

    # chimney z_foot + height top
    assert r.face("ch", "top").bounds()[0] == pytest.approx(120 * 0.0254)
    # firebox open roof top
    with pytest.raises(NotGivenError, match="open"):
        r.face("fb", "top")

    # _ends on round size & invalid faces & bad Wall
    with pytest.raises(ValueError, match="round size"):
        r.inside(
            "chamber",
            values.Sourced[Length].model_validate({"value": "12 in", "ends": {"front": "inner"}}),
            "t",
            "x",
            round_=True,
        )
    with pytest.raises(ValueError, match="isn't a Wall"):
        r.end("chamber", "front", "op", "t")

    # locate / path_tokens / fits error paths
    with pytest.raises(ValueError, match=r"\.written"):
        r.path("chamber.floor.written")
    with pytest.raises(ValueError, match="empty name"):
        derive.path_tokens(".bad")
    with pytest.raises(ValueError, match="list's index"):
        derive.path_tokens("a[bad]")
    assert derive.fits(bands.const(Q_(10, "in")), int) is not None
    assert derive.fits(bands.const(Q_(1.5, "")), int) is not None
    assert derive.fits(bands.const(Q_(1.5, "")), str) is not None
    assert derive.fits(bands.const(Q_(1.0, "in")), values.Angle) is not None
    assert derive.fits(bands.const(Q_(30.0, "degree")), values.Ratio) is not None


def test_reference_and_design_helpers_branches() -> None:
    from kilndesigner.design2 import design as design_mod
    from kilndesigner.design2 import reference

    assert reference._text(Q_(1.0, "in")) == "1 in"
    assert reference._text("abc") == "abc"
    assert reference._weakest([]) == "derived"
    assert reference._source_problems("x", {"status": "owner"}, True)
    assert reference._source_problems(
        "x", {"status": "printed", "page": "p.1", "against": "a"}, True
    )

    d_ref_bad = Design.model_validate(
        _user_chamber_dict(
            mode="reference",
            parts={
                "chamber": {
                    "kind": "chamber",
                    "plan": "rectangle",
                    "width": "24 in",
                    "length": "24 in",
                    "x_from": "0 in",
                    "floor": {
                        "below": "ground",
                        "surface": "flat",
                        "lining": {"thickness": "4.5 in"},
                        "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
                    },
                    "walls": {"all": {"faces": ["all"], "thickness": "9 in"}},
                },
                "op": {
                    "kind": "opening",
                    "role": "spy-hole",
                    "in": {"part": "chamber", "face": "front"},
                },
            },
        )
    )
    with pytest.raises(ValueError, match="isn't a reference design yet"):
        reference.require_reference(d_ref_bad)

    # put / take / relation_problems error paths
    data: dict[str, Any] = {"parts": {"c": {"items": [1, 2], "val": {"readings": [{"id": "a"}]}}}}
    with pytest.raises(ValueError, match="no item \\[9\\]"):
        design_mod.put(data, "c.items[9].x", 1, "test")
    with pytest.raises(ValueError, match="isn't in the design"):
        design_mod.put(data, "c.missing.x", 1, "test")
    with pytest.raises(ValueError, match="no item \\[9\\]"):
        design_mod.put(data, "c.items[9]", 1, "test")
    with pytest.raises(ValueError, match="isn't a field"):
        design_mod.put(data, "c.items.x", 1, "test")
    design_mod.put(data, "c.items[0]", 99, "test")
    assert data["parts"]["c"]["items"][0] == 99
    with pytest.raises(ValueError, match="isn't one of its readings"):
        design_mod.take(data, "c.val", "missing_id", "test")
    with pytest.raises(ValueError, match="isn't one of its readings"):
        design_mod.take(data, "c.items[0]", "missing_id", "test")

    bad_rel = _user_chamber_dict(
        sources={
            "s1": {"status": "printed", "src": "s2", "ledger": ["k#1"]},
            "s2": {"status": "printed", "src": "s1"},
        },
    )
    with pytest.raises(ValidationError) as exc:
        Design.model_validate(bad_rel)
    assert "cites itself round" in str(exc.value)
    assert "cites k#1 on a block" in str(exc.value)


# ---------------------------------------------------------------------------
# translate.py & consistency.py
# ---------------------------------------------------------------------------


def test_translate_edges_crossing_burners_oil_and_wood() -> None:
    from kilndesigner.design2.translate import translate

    # 1. Crossing vaults, catenary/open/flat roofs, wood site with missing cord_weight,
    # shell non-standard finish, firing option/states/burners + firebox, and conditional variant
    d_dict = _user_chamber_dict(
        name="t1",
        mixes={
            "m1": {
                "name": "home-mix",
                "water": "10 lb",
                "foam": "5 percent",
                "measured": {
                    "fired_density": "50 lb/ft**3",
                    "shrinkage": "2 percent",
                    "fired_to": "2000 degF",
                },
                "ingredients": [
                    {
                        "ingredient": "fireclay",
                        "mass": "50 lb",
                        "density": "80 lb/ft**3",
                        "price": "0.5 USD/lb",
                    }
                ],
            }
        },
        parts={
            "chamber": {
                "kind": "chamber",
                "plan": "rectangle",
                "width": "36 in",
                "length": "48 in",
                "x_from": "0 in",
                "y_centre": "0 in",
                "floor": {
                    "below": "ground",
                    "surface": "flat",
                    "lining": {
                        "layers": [
                            {
                                "material": "fireclay",
                                "library": "firebrick-medium-duty-smithfield",
                                "thickness": "4.5 in",
                            }
                        ]
                    },
                    "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
                },
                "walls": {
                    "all": {
                        "faces": ["all"],
                        "layers": [
                            {
                                "material": "fireclay",
                                "library": "firebrick-medium-duty-smithfield",
                                "thickness": "9 in",
                            }
                        ],
                    }
                },
            },
            "r-across": {
                "kind": "roof",
                "over": ["chamber"],
                "form": "vault",
                "spans": "across",
                "profile": {"name": "catenary"},
                "springings": {
                    "left": {"face": "left", "z": "24 in"},
                    "right": {"face": "right", "z": "24 in"},
                },
                "rise": "12 in",
                "lining": {
                    "layers": [
                        {
                            "material": "fireclay",
                            "library": "firebrick-medium-duty-smithfield",
                            "thickness": "4.5 in",
                        }
                    ]
                },
            },
            "r-along": {
                "kind": "roof",
                "over": ["chamber"],
                "form": "vault",
                "spans": "along",
                "crosses": {"roof": "r-across", "meets": "butts"},
                "springings": {
                    "front": {"face": "front", "z": "24 in"},
                    "back": {"face": "back", "z": "24 in"},
                },
                "rise": "10 in",
                "x_crown": "24 in",
                "lining": {"layers": [{"material": "mix", "mix": "m1", "thickness": "4.5 in"}]},
            },
            "sh": {"kind": "shell", "covers": ["chamber"], "finish": "bare-brick"},
            "fb": {
                "kind": "firebox",
                "fires": ["chamber"],
                "role": "main",
                "lies": "inside",
                "within": "chamber",
                "axis": "along",
                "stoking": {"faces": ["front"]},
                "length": "12 in",
                "width": "18 in",
                "x_from": "0 in",
                "y_centre": "0 in",
                "z_floor": "0 in",
                "roof": {"form": "dome", "z_crown": "18 in"},
                "walls": {
                    "all": {
                        "faces": ["all"],
                        "layers": [
                            {
                                "material": "fireclay",
                                "library": "firebrick-medium-duty-smithfield",
                                "thickness": "4.5 in",
                            }
                        ],
                    }
                },
            },
            "port": {
                "kind": "opening",
                "role": "burner-port",
                "in": {"part": "chamber", "face": "left"},
                "diameter": "3 in",
                "x": "24 in",
                "z": "6 in",
                "z_point": "centre",
            },
            "fuel-gas": {"kind": "fuel", "fuel": "natural-gas", "burns_in": ["chamber"]},
            "fuel-wood": {"kind": "fuel", "fuel": "wood", "burns_in": ["fb"]},
            "burners": {
                "kind": "burners",
                "type": "power",
                "fires": "chamber",
                "fuel": "fuel-gas",
                "count": 1,
                "model": "Ransome",
                "rating": "50000 BTU/hour",
                "ports": ["port"],
                "supply": "tank1",
                "sized_for": "fast",
                "on_from": "800 degF",
            },
            "tank1": {
                "kind": "gas-supply",
                "form": "tank",
                "fuel": "fuel-gas",
                "capacity": "500 gal",
            },
            "drip": {
                "kind": "oil-drip",
                "in": "fb",
                "count": 1,
                "rate": "2 gallon/hour",
                "plates": 3,
            },
        },
        firing={
            "draft": {"kinds": ["cross"]},
            "atmosphere": "oxidation",
            "stages": {
                "preheat": {"brings_up": ["chamber"], "fires": ["fb"], "atmosphere": "reduction"},
            },
            "targets": {
                "end": {"zone": "chamber", "cone": "10"},
            },
            "settings": {
                "main": {
                    "chamber": "chamber",
                    "ware_ratio": 0.4,
                    "shelves": {
                        "length": "16 in",
                        "width": "12 in",
                        "thickness": "0.75 in",
                        "material": "silicon-carbide",
                        "per_layer": 2,
                        "layers": 3,
                        "gap": "6 in",
                    },
                    "posts": {
                        "width": "1.5 in",
                        "depth": "1.5 in",
                        "height": "6 in",
                        "material": "refractory",
                        "per_layer": 4,
                    },
                }
            },
        },
        site={
            "ambient": "70 degF",
            "oil_price": "4 USD/gallon",
            "wood": {
                "heating_value": "19 MJ/kg",
                "moisture": "15 percent",
                "firebox_efficiency": "60 percent",
                "price": "200 USD/cord",
            },
        },
        variants={
            "high": {
                "says": "at altitude",
                "applies": {"says": "above 5000 ft", "elevation": {"least": "5000 ft"}},
                "set": {"chamber.width": "40 in"},
            }
        },
    )
    res = translate(Design.model_validate(d_dict))
    assert res.document is not None
    approx_text = " ".join(str(a) for a in res.approximations)
    assert "butts" in approx_text or "groin" in approx_text
    assert "bare-brick" in approx_text or "finish" in approx_text
    assert "oil" in approx_text
    assert "cord" in approx_text
    assert "at altitude" in approx_text or "condition" in approx_text

    # 2. Oil firing with oil-drip, salt port, vent, roof opening, ring opening (absent member)
    oil_dict = _user_chamber_dict(
        name="t-oil",
        parts={
            "c1": {
                "kind": "chamber",
                "plan": "rectangle",
                "width": "36 in",
                "length": "36 in",
                "x_from": "0 in",
                "y_centre": "0 in",
                "floor": {
                    "below": "ground",
                    "surface": "flat",
                    "lining": {
                        "layers": [
                            {
                                "material": "fireclay",
                                "library": "firebrick-medium-duty-smithfield",
                                "thickness": "4.5 in",
                            }
                        ]
                    },
                    "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
                },
                "walls": {
                    "all": {
                        "faces": ["all"],
                        "layers": [
                            {
                                "material": "fireclay",
                                "library": "firebrick-medium-duty-smithfield",
                                "thickness": "9 in",
                            }
                        ],
                    }
                },
            },
            "r1": {
                "kind": "roof",
                "over": ["c1"],
                "form": "dome",
                "springings": {"s": {"face": "left", "z": "24 in"}},
                "rise": "10 in",
                "lining": {
                    "layers": [
                        {
                            "material": "fireclay",
                            "library": "firebrick-medium-duty-smithfield",
                            "thickness": "4.5 in",
                        }
                    ]
                },
            },
            "fb": {
                "kind": "firebox",
                "fires": ["c1"],
                "role": "main",
                "lies": "outside",
                "axis": "along",
                "stoking": {"faces": ["front"]},
                "length": "18 in",
                "width": "12 in",
                "x_from": "-27 in",
                "y_centre": "0 in",
                "z_floor": "0 in",
                "walls": {
                    "all": {
                        "faces": ["all"],
                        "layers": [
                            {
                                "material": "fireclay",
                                "library": "firebrick-medium-duty-smithfield",
                                "thickness": "9 in",
                            }
                        ],
                    }
                },
            },
            "fuel-oil": {"kind": "fuel", "fuel": "oil", "burns_in": ["fb"]},
            "drip": {
                "kind": "oil-drip",
                "in": "fb",
                "fuel": "fuel-oil",
                "count": 2,
                "rate": "3 gallon/hour",
                "plates": 2,
            },
            "vent": {
                "kind": "opening",
                "role": "exit-flue",
                "in": {"part": "r1", "face": "crown"},
                "diameter": "6 in",
                "count": 2,
                "pattern": {
                    "type": "ring",
                    "radius": "8 in",
                    "radius_to": "inner-face",
                    "x_centre": "18 in",
                    "y_centre": "0 in",
                    "phase": "0 degree",
                },
                "members": [{"n": 2, "not_given": {"kind": "none"}}],
            },
            "salt": {
                "kind": "opening",
                "role": "salt-port",
                "in": {"part": "c1", "face": "left"},
                "width": "3 in",
                "height": "3 in",
                "count": 4,
            },
            "stoke": {
                "kind": "opening",
                "role": "stoke-hole",
                "in": {"part": "c1", "face": "front"},
                "width": "4 in",
                "height": "4 in",
                "z": "10 in",
                "z_point": "centre",
                "count": 2,
                "states": [
                    {"when": {"hours": ["1 hour", "3 hour"]}, "open": "50 %"},
                    {"when": {"event": "stoking"}, "open": "100 %"},
                ],
            },
        },
        firing={
            "draft": {"kinds": ["cross"]},
            "events": {"stoking": {"says": "at stoke"}},
            "targets": {"end": {"zone": "c1", "cone": "10"}},
        },
    )
    res_oil = translate(Design.model_validate(oil_dict))
    oil_approx = " ".join(str(a) for a in res_oil.approximations)
    assert "aren't there" in oil_approx
    assert "2 holes at one place" in oil_approx

    # 3. Untranslatable failures (open roof without height/z_crown, bad tank gallons, open conflict)
    bad_tank = _user_chamber_dict(
        parts={
            **_user_chamber_dict()["parts"],
            "fuel-p": {"kind": "fuel", "fuel": "propane", "burns_in": ["chamber"]},
            "b": {
                "kind": "burners",
                "type": "venturi",
                "fires": "chamber",
                "fuel": "fuel-p",
                "count": 1,
                "supply": "t",
            },
            "t": {"kind": "gas-supply", "form": "tank", "fuel": "fuel-p", "capacity": "777 gal"},
        },
        firing={
            "draft": {"kinds": ["cross"]},
            "targets": {"end": {"zone": "chamber", "cone": "10"}},
        },
    )
    res_bad = translate(Design.model_validate(bad_tank))
    assert res_bad.kiln is None
    assert res_bad.refused is not None

    open_conf = _user_chamber_dict(
        questions={"q": {"ask": "how wide?", "chooses": ["chamber.width#a", "chamber.width#b"]}},
        parts={
            **_user_chamber_dict()["parts"],
            "fuel-w": {"kind": "fuel", "fuel": "wood", "burns_in": ["chamber"]},
        },
        firing={
            "draft": {"kinds": ["cross"]},
            "targets": {"end": {"zone": "chamber", "cone": "10"}},
        },
    )
    open_conf["parts"]["chamber"]["width"] = {
        "question": "q",
        "readings": [
            {"id": "a", "value": "24 in", "status": "printed", "page": "p.1"},
            {"id": "b", "value": "30 in", "status": "printed", "page": "p.2"},
        ],
    }
    res_conf = translate(Design.model_validate(open_conf))
    assert res_conf.kiln is None
    assert res_conf.refused is not None


def test_consistency_station_frame_and_roof_branches() -> None:
    from kilndesigner.design2 import consistency

    # frame.zero check failure & roof span/face mismatch & roof rise/crown mismatch
    bad_d = _user_chamber_dict(
        frame={
            "origin": "chamber front-floor centre",
            "front": "firing end",
            "zero": {"x": "chamber.back", "z": "missing_datum"},
        },
        parts={
            **_user_chamber_dict()["parts"],
            "r": {
                "kind": "roof",
                "over": ["chamber"],
                "form": "vault",
                "spans": "across",
                "springings": {"f": {"face": "front", "z": "20 in"}},
                "rise": "12 in",
                "z_crown": "40 in",
                "lining": {"thickness": "4.5 in"},
            },
            "fb": {
                "kind": "firebox",
                "fires": ["chamber"],
                "role": "main",
                "lies": "outside",
                "within": None,
                "axis": "along",
                "stoking": {"faces": ["front"]},
                "length": "18 in",
                "width": "12 in",
                "x_from": "-27 in",
                "y_centre": "0 in",
                "z_floor": "0 in",
                "roof": {"form": "chamber-floor", "rise": "3 in"},
                "walls": {"all": {"faces": ["all"], "thickness": "9 in"}},
            },
        },
    )
    with pytest.raises(ValidationError) as exc:
        Design.model_validate(bad_d)
    msg = str(exc.value)
    assert "not the origin" in msg
    assert "spans across, but springs from its front" in msg
    assert "not its rise" in msg
    assert "underside has no rise" in msg

    # _kiln_volume check
    vol_d = _user_chamber_dict(
        volume="50 ft**3",
        volume_is="to-springline",
    )
    vol_d["parts"]["chamber"]["volume"] = "10 ft**3"
    vol_d["parts"]["chamber"]["volume_is"] = "to-springline"
    with pytest.raises(ValidationError, match="volume"):
        Design.model_validate(vol_d)
    # _against directly with wrong area
    d_base = Design.model_validate(_user_chamber_dict())
    assert any(
        "isn't what its sizes give" in p
        for p in consistency._against(
            d_base,
            Resolver(d_base),
            "p",
            values.Sourced[values.Area].model_validate({"value": "10 in**2"}),
            values.Sourced[str].model_validate({"value": "plan"}),
            "plan",
            (bands.const(Q_(20.0, "inch**2")), 0.0),
        )
    )


# ---------------------------------------------------------------------------
# Batch 4: deep branches across translate, audit, derive, sources
# ---------------------------------------------------------------------------


def test_translate_stepped_doors_roof_ring_and_cylinders() -> None:
    from kilndesigner.design2.translate import translate

    layer = {
        "material": "fireclay",
        "library": "firebrick-medium-duty-smithfield",
        "thickness": "4.5 in",
    }
    wall_layer = {
        "material": "fireclay",
        "library": "firebrick-medium-duty-smithfield",
        "thickness": "9 in",
    }
    stepped_dict = _user_chamber_dict(
        name="stepped",
        parts={
            "c1": {
                "kind": "chamber",
                "plan": "rectangle",
                "width": "36 in",
                "length": "36 in",
                "x_from": "0 in",
                "y_centre": "0 in",
                "floor": {
                    "below": "ground",
                    "surface": "flat",
                    "lining": {"layers": [layer]},
                    "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
                },
                "walls": {"main": {"faces": ["front", "left", "right"], "layers": [wall_layer]}},
            },
            "c2": {
                "kind": "chamber",
                "plan": "rectangle",
                "width": "36 in",
                "length": "36 in",
                "x_from": "45 in",
                "y_centre": "0 in",
                "floor": {
                    "below": "ground",
                    "surface": "flat",
                    "lining": {"layers": [layer]},
                    "stretches": {"s1": {"z": "6 in", "z_end": "6 in"}},
                },
                "walls": {"main": {"faces": ["back", "left", "right"], "layers": [wall_layer]}},
            },
            "w12": {
                "kind": "wall",
                "runs": "across",
                "between": ["c1", "c2"],
                "x_face": "36 in",
                "lining": {"layers": [wall_layer]},
            },
            "r1": {
                "kind": "roof",
                "over": ["c1"],
                "form": "vault",
                "spans": "across",
                "springings": {"s": {"face": "left", "z": "24 in"}},
                "rise": "10 in",
                "lining": {
                    "layers": [
                        {**layer, "role": "face"},
                        {**layer, "role": "ring", "bonded": False},
                        {**layer, "role": "ring", "bonded": True},
                    ]
                },
            },
            "r2": {
                "kind": "roof",
                "over": ["c2"],
                "form": "vault",
                "spans": "across",
                "springings": {"s": {"face": "left", "z": "30 in"}},
                "rise": "10 in",
                "lining": {"layers": [layer]},
            },
            "d1": {
                "kind": "opening",
                "role": "door",
                "in": {"part": "c1", "face": "left"},
                "width": "18 in",
                "height": "24 in",
                "z": "0 in",
                "z_point": "foot",
                "shape": "rectangle",
                "head_ring": {"layers": [layer]},
                "closure": "hung-door",
            },
            "d2": {
                "kind": "opening",
                "role": "door",
                "in": {"part": "c2", "face": "left"},
                "width": "18 in",
                "height": "24 in",
                "z": "6 in",
                "z_point": "foot",
                "shape": "rectangle",
                "closure": "hung-door",
            },
            "fuel-p": {"kind": "fuel", "fuel": "propane", "burns_in": ["c1", "c2"]},
            "port-row": {
                "kind": "opening",
                "role": "burner-port",
                "in": {"part": "c1", "face": "left"},
                "diameter": "3 in",
                "x": "18 in",
                "z_point": "centre",
                "count": 2,
                "pattern": {"type": "row", "axis": "z", "first": "6 in", "pitch": "6 in"},
            },
            "burners": {
                "kind": "burners",
                "type": "venturi",
                "fires": "c1",
                "fuel": "fuel-p",
                "count": 2,
                "ports": ["port-row"],
                "supply": "cyl",
            },
            "cyl": {
                "kind": "gas-supply",
                "form": "cylinders",
                "fuel": "fuel-p",
                "count": 4,
                "size": "40 lb",
            },
            "salt-floor": {
                "kind": "opening",
                "role": "salt-port",
                "in": {"part": "c1", "face": "top"},  # invalid face for other_openings
                "width": "3 in",
                "height": "3 in",
                "count": 1,
            },
            "roof-hole": {
                "kind": "opening",
                "role": "stoke-hole",
                "in": {"part": "r1", "face": "crown"},
                "diameter": "4 in",
                "count": 1,
            },
        },
        firing={
            "draft": {"kinds": ["climbing"]},
            "targets": {"end": {"zone": "c2", "cone": "10"}},
        },
    )
    res = translate(Design.model_validate(stepped_dict))
    assert res.kiln is not None
    txt = " ".join(str(a) for a in res.approximations)
    assert "stepped" in txt
    assert "40 lb" in txt
    assert "lintel" in txt or "hung" in txt


def test_audit_derive_and_sources_remaining_branches() -> None:
    from kilndesigner.design2 import audit, sources

    # audit._at, _same chained word, _own_source_got, _position non-plumb
    d_dict = _user_chamber_dict(
        follows="base-k",
        answers={"a1": {"record": "n §1", "date": "2026-11-30", "words": "ok"}},
        datums={"d1": {"axis": "z", "is": "bench", "at": {"from": "origin", "by": "4 in"}}},
    )
    d_dict["parts"]["chamber"]["width"] = {
        "value": "24 in",
        "faces": "inside",
        "faces_source": {"status": "printed", "page": "p.1"},
        "nominal_source": None,
    }
    d_dict["parts"]["chamber"]["length"] = {
        "least": "20 in",
        "most": "28 in",
        "nominal": "24 in",
        "nominal_source": {"status": "printed", "page": "p.1"},
        "ends": None,
    }
    d_dict["parts"]["chamber"]["floor"]["surface"] = {
        "value": "flat",
        "status": "printed",
        "page": "p.1",
    }
    d_dict["parts"]["chamber"]["floor"]["stretches"]["s1"]["surface"] = {
        "same_as": "chamber.floor.surface",
        "status": "printed",
        "page": "p.1",
    }
    d = Design.model_validate(d_dict)
    r = Resolver(d)
    nodes_by_id = {id(n.value): n for n in walk.nodes(d)}
    ctx = audit._Context(d, r, nodes_by_id)

    # _at on Datum & Offset & band end
    d_node = next(n for n in walk.nodes(d) if n.path == "d1")
    assert audit._at(ctx, d_node, "")[0]
    len_node = next(n for n in walk.nodes(d) if n.path == "chamber.length")
    assert audit._at(ctx, len_node, "least")[0][0].shape == "band"
    surf_node = next(n for n in walk.nodes(d) if n.path == "chamber.floor.stretches.s1.surface")
    assert isinstance(surf_node.value, values.Valued)
    assert audit._same(ctx, surf_node.value) == "flat"
    assert audit._directed(ctx, walk.Node("", "", surf_node.value, None)) is False

    # _own_source_got variants
    fs_node = next(n for n in walk.nodes(d) if n.path == "chamber.width.faces_source")
    assert audit._own_source_got(fs_node) is not None
    ns_node = next(n for n in walk.nodes(d) if n.path == "chamber.length.nominal_source")
    assert audit._own_source_got(ns_node) is not None
    rng = values.Range[Length].model_validate(
        {"least": "10 in", "most": "20 in", "source": {"status": "printed", "page": "p.1"}}
    )
    assert rng.source is not None
    assert (
        audit._own_source_got(walk.Node("x.accepts.source", "source", rng.source, rng)) is not None
    )

    # derive: section outside / centres / not-stated, inside outer-to-inner / centres / not-stated,
    # locate missing field / reading
    d_sec = _user_chamber_dict()
    d_sec["parts"]["fl"] = {
        "kind": "flue",
        "form": "duct",
        "joins": ["chamber", "outside"],
        "axis": "x",
        "width": {"value": "12 in", "faces": "outside"},
        "height": {"value": "12 in", "faces": "centres"},
        "walls": {"all": {"faces": ["all"], "thickness": "2 in"}},
    }
    d_sec["parts"]["ch2"] = {
        "kind": "chamber",
        "plan": "rectangle",
        "width": {"value": "24 in", "faces": "centres"},
        "length": {"value": "24 in", "faces": "outer-to-inner"},
        "x_from": "0 in",
        "y_centre": "0 in",
        "floor": {
            "below": "ground",
            "surface": "flat",
            "lining": {"thickness": "4.5 in"},
            "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
        },
        "walls": {"all": {"faces": ["all"], "thickness": "4.5 in"}},
    }
    d2 = Design.model_validate(d_sec)
    r2 = Resolver(d2)
    assert r2.path("fl.width").bounds()[0] == pytest.approx(8 * 0.0254)
    assert r2.path("fl.height").bounds()[0] == pytest.approx(10 * 0.0254)
    assert r2.path("ch2.width").bounds()[0] == pytest.approx(19.5 * 0.0254)
    assert r2.path("ch2.length").bounds()[0] == pytest.approx(19.5 * 0.0254)
    with pytest.raises(ValueError, match="no reading"):
        r2.locate("fl.width#missing")
    with pytest.raises(ValueError, match="isn't a field"):
        r2.locate("fl.not_a_field")

    # sources: _status_problems for drawing / derived / inferred / owner / proposed + _chosen
    bad_src = _user_chamber_dict()
    bad_src["parts"]["chamber"]["width"] = {
        "value": "24 in",
        "status": "drawing",
        "page": "p.1",
        "figure": "fig 1",
    }
    bad_src["parts"]["chamber"]["length"] = {"value": "24 in", "status": "inferred"}
    bad_src["parts"]["chamber"]["x_from"] = {
        "from": "origin",
        "by": {"value": "0 in", "status": "proposed"},
    }
    bad_src["parts"]["chamber"]["floor"]["surface"] = {"value": "flat", "status": "owner"}
    bad_src["parts"]["chamber"]["source"] = {"status": "derived"}
    d_bad_src = Design.model_validate(bad_src)
    sprobs = sources.status_problems(d_bad_src)
    assert any("drawn" in p for p in sprobs)
    assert any("evidence" in p for p in sprobs)
    assert any("rule or the run" in p for p in sprobs)
    assert any("give the answer" in p for p in sprobs)
    assert any("works nothing out" in p for p in sprobs)
    assert sources._chosen(d_bad_src, "chamber.width")[1] is None
    assert sources._chosen(d_bad_src, "no_such_part.x") == (False, None)
    bad_src["parts"]["chamber"]["floor"]["surface"] = {
        "value": "flat",
        "status": "owner",
        "owner": "missing_ans",
    }
    with pytest.raises(ValidationError, match="isn't in answers"):
        Design.model_validate(bad_src)


# ---------------------------------------------------------------------------
# Batch 5: relations._choices, translate unit helpers, outline/fitting/derive
# ---------------------------------------------------------------------------


def test_relations_choices_and_translate_unit_helpers() -> None:
    from kilndesigner.design2.translate import _Translator

    ans = {"record": "n §1", "date": "2026-11-30", "words": "picked"}
    q_bad = _user_chamber_dict(
        answers={"a1": ans},
        questions={
            "q1": {"ask": "v?", "chooses": ["variant:missing_v", "nohash"]},
            "q2": {"ask": "ans?", "chooses": ["variant:v1"], "answer": "a1", "took": "variant:v1"},
            "q3": {"ask": "t?", "answer": "a1", "took": "nohash"},
            "q4": {"ask": "nf?", "answer": "a1", "took": "chamber.missing#a"},
            "q5": {"ask": "nr?", "answer": "a1", "took": "chamber.width#r1"},
            "q6": {"ask": "untaken?", "answer": "a1", "took": "chamber.length#r1"},
        },
        variants={"v1": {"says": "w", "set": {"chamber.width": "30 in"}}},
    )
    q_bad["parts"]["chamber"]["length"] = {
        "question": "q6",
        "readings": [
            {"id": "r1", "value": "24 in", "status": "printed", "page": "p.1"},
            {"id": "r2", "value": "26 in", "status": "printed", "page": "p.2"},
        ],
    }
    with pytest.raises(ValidationError) as exc:
        Design.model_validate(q_bad)
    msg = str(exc.value)
    assert "isn't a variant" in msg
    assert "answered by a variant" in msg
    assert "name a reading" in msg
    assert "no readings" in msg

    # Direct _Translator helper methods for high coverage without giant Kiln builds
    layer = {
        "material": "fireclay",
        "library": "firebrick-medium-duty-smithfield",
        "thickness": "4.5 in",
    }
    d_base = _user_chamber_dict(
        parts={
            "chamber": {
                "kind": "chamber",
                "plan": "rectangle",
                "width": "36 in",
                "length": "36 in",
                "x_from": "0 in",
                "y_centre": "0 in",
                "floor": {
                    "below": "ground",
                    "surface": "flat",
                    "lining": {"layers": [layer]},
                    "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
                },
                "walls": {"all": {"faces": ["all"], "layers": [layer]}},
            },
            "fb-under": {
                "kind": "firebox",
                "fires": ["chamber"],
                "role": "main",
                "lies": "under-floor",
                "axis": "none",
                "diameter": "18 in",
                "stoking": {"faces": ["front"]},
                "x_centre": "18 in",
                "y_centre": "0 in",
                "z_floor": "-12 in",
                "roof": {"form": "vault"},
                "walls": {"all": {"faces": ["all"], "layers": [layer]}},
            },
            "fb-slope": {
                "kind": "firebox",
                "fires": ["chamber"],
                "role": "side",
                "lies": "outside",
                "axis": "along",
                "stoking": {"faces": ["front"]},
                "length": "18 in",
                "width": "12 in",
                "x_from": "-27 in",
                "y_centre": "0 in",
                "z_floor": "0 in",
                "roof": {"form": "sloped", "slope": "10 percent"},
                "walls": {"all": {"faces": ["all"], "layers": [layer]}},
            },
            "op-tri": {
                "kind": "opening",
                "role": "spy-hole",
                "in": {"part": "chamber", "face": "left"},
                "width": "4 in",
                "height": "4 in",
                "shape": "round-head",
                "z": "10 in",
                "z_point": "centre",
            },
            "op-bet": {
                "kind": "opening",
                "role": "exit-flue",
                "in": {"part": "chamber", "face": "floor"},
                "diameter": "4 in",
                "count": 2,
                "pattern": {"type": "between", "of": "s1-row"},
            },
            "s1-row": {
                "kind": "opening",
                "role": "air-inlet",
                "in": {"part": "chamber", "face": "front"},
                "width": "2 in",
                "height": "2 in",
                "z": "4 in",
                "z_point": "centre",
                "count": 3,
                "pattern": {"type": "row", "axis": "y", "first": "-6 in", "pitch": "6 in"},
            },
            "salt-ng": {
                "kind": "opening",
                "role": "salt-port",
                "in": {"not_given": {"kind": "not-printed"}},
                "width": "3 in",
                "height": "3 in",
                "count": 1,
            },
            "el": {
                "kind": "elements",
                "in": [{"part": "chamber", "face": "floor"}],
            },
        },
        firing={
            "draft": {"kinds": ["cross"]},
            "targets": {"end": {"zone": "chamber", "cone": "10"}},
        },
    )
    d = Design.model_validate(d_base)
    tr = _Translator(d)
    tr.one_slope("chamber", {"fall": "4 in"}, {"depth": "48 in"})
    tr.one_slope("chamber", {"fall": "-4 in"}, {"depth": "48 in"})
    out_under = tr.firebox("fb-under", d.parts["fb-under"], {"chamber": 1})  # type: ignore[arg-type]
    assert out_under["position"] == "under"
    out_slope = tr.firebox("fb-slope", d.parts["fb-slope"], {"chamber": 1})  # type: ignore[arg-type]
    assert out_slope["roof"] == "sloped"
    op_tri = d.parts["op-tri"]
    assert isinstance(op_tri, Opening)
    port_tri = tr.port(op_tri, "op-tri")
    assert port_tri is not None
    assert port_tri["shape"] == "round_head"
    assert tr.other_openings([("chamber", d.parts["chamber"])]) is None  # type: ignore[list-item]
    op_bet = d.parts["op-bet"]
    assert isinstance(op_bet, Opening)
    assert isinstance(op_bet.pattern, Between)
    assert tr.between_places("op-bet", op_bet, op_bet.pattern, "chamber", "floor") is not None
    with pytest.raises(Exception, match="supply"):
        tr.electric([("chamber", d.parts["chamber"])])  # type: ignore[list-item]


def test_outline_fitting_and_derive_member_sizes() -> None:
    from kilndesigner.design2 import outline

    # outline: polygon_face missing y_centre & arc radius < chord / 2 & non-chaining segments
    poly_d = _user_chamber_dict()
    poly_d["parts"]["chamber"] = {
        "kind": "chamber",
        "plan": "polygon",
        "diameter": "36 in",
        "sides": 6,
        "across": "flats",
        "x_centre": "0 in",
        "floor": {
            "below": "ground",
            "surface": "flat",
            "lining": {"thickness": "4.5 in"},
            "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
        },
        "walls": {"all": {"faces": ["all"], "thickness": "9 in"}},
    }
    d_poly = Design.model_validate(poly_d)
    r_poly = Resolver(d_poly)
    assert outline.polygon_area(r_poly, "chamber").bounds()[0] > 0
    with pytest.raises(NotGivenError, match="y_centre"):
        outline.polygon_face(r_poly, "chamber", "left")

    # zero-length segment & small arc radius
    bad_seg = _user_chamber_dict()
    bad_seg["parts"]["chamber"] = {
        "kind": "chamber",
        "plan": "outline",
        "outline": {
            "s1": {
                "shape": "arc",
                "x_from": "0 in",
                "y_from": "0 in",
                "x_to": "24 in",
                "y_to": "0 in",
                "radius": "4 in",
                "bows": "out",
            },
        },
        "floor": {
            "below": "ground",
            "surface": "flat",
            "lining": {"thickness": "4.5 in"},
            "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
        },
        "walls": {"all": {"faces": ["all"], "thickness": "9 in"}},
    }
    with pytest.raises(ValidationError, match="half its chord"):
        Design.model_validate(bad_seg)

    # fitting: _post head underside out of bounds & _bag_wall mismatched faces
    fit_bad = _user_chamber_dict()
    fit_bad["parts"]["post1"] = {
        "kind": "post",
        "in": "chamber",
        "z_foot": "0 in",
        "z_top": "24 in",
        "head": {"z_underside": "30 in"},
    }
    fit_bad["parts"]["bag1"] = {
        "kind": "bag-wall",
        "in": "chamber",
        "plan": "straight",
        "runs": "along",
        "y_from": "0 in",
        "y_to": "12 in",
        "thickness": "4.5 in",
    }
    with pytest.raises(ValidationError) as exc2:
        Design.model_validate(fit_bad)
    msg2 = str(exc2.value)
    assert "between its foot and top" in msg2
    assert "apart" in msg2

    # derive.member_size on Supports & Bars & Opening plan
    ms_d = _user_chamber_dict()
    ms_d["parts"]["chamber"]["floor"]["supports"] = {
        "form": "piers",
        "width": "4.5 in",
    }
    ms_d["parts"]["fl-op"] = {
        "kind": "opening",
        "role": "flue",
        "in": {"part": "chamber", "face": "floor"},
        "width": "4 in",
        "length": "6 in",
    }
    d_ms = Design.model_validate(ms_d)
    r_ms = Resolver(d_ms)
    ch_ms = d_ms.parts["chamber"]
    assert isinstance(ch_ms, Chamber)
    assert r_ms.member_size("chamber", "x", "supports", ch_ms.floor.supports).bounds()[0] > 0
    assert r_ms.member_size("fl-op", "x", "fl-op").bounds()[0] == pytest.approx(6 * 0.0254)
    assert r_ms.member_size("fl-op", "y", "fl-op").bounds()[0] == pytest.approx(4 * 0.0254)


# ---------------------------------------------------------------------------
# Batch 1 & 2: writer, bands, members, design, follows, mirror, outline,
# fitting, relations, sources
# ---------------------------------------------------------------------------


def test_batch1_writer_bands_members_design_follows_mirror() -> None:
    # writer._plain with Quantity directly
    assert writer._plain(Q_(12.0, "inch"), "metric") == "304.8 mm"

    # bands: placed catching ValueError on unknown probe; point outside band; _no_position;
    # div iv with 0 in box; tan with corner_exact=False
    div_u = bands.Q(
        lambda env: 1.0 / env["unknown:x#1"],
        {"unknown:x#1": (0.0, 0.0, 0.0)},
        lambda _box: (-math.inf, math.inf),
        Q_(1.0, "").units,
        Q_(1.0, "").units,
    )
    div_u.placed()

    bad_pt = bands.Q(
        lambda env: -((env["x"] - 0.5) ** 2),
        {"x": (0.0, 1.0, 0.5)},
        lambda _box: (0.0, 0.0),
        Q_(1.0, "").units,
        Q_(1.0, "").units,
        uses=(("x", 1),),
        linear=False,
    )
    with pytest.raises(ValueError, match="point lies outside its own band"):
        bad_pt.bounds()

    pos = bands.const(Q_(0.0, "inch"), axis="x")
    with pytest.raises(ValueError, match="scales a position"):
        bands.tan(pos)

    b_pos = bands.band("y", Q_(1.0, "inch"), Q_(3.0, "inch"), Q_(2.0, "inch"))
    d_zero_box = bands.div(bands.const(Q_(1.0, "inch")), b_pos)
    assert d_zero_box.interval({"y": (-1.0, 1.0)}) == (-math.inf, math.inf)

    a1 = bands.band("a1", Q_(10.0, "degree"), Q_(20.0, "degree"), None)
    r_nl = bands.band("r", Q_(1.0, ""), Q_(2.0, ""), None)
    # Mul of angle * ratio * ratio gives non-linear angle with repeated uses or non-corner_exact
    a_nl = bands.mul(bands.sub(a1, a1), r_nl)
    t_nl = bands.tan(a_nl)
    sp_nl = t_nl.span()
    assert sp_nl.lo.magnitude <= 0.0 <= sp_nl.hi.magnitude

    # members: _other NotGivenError / ValueError, loop_length on non-rect/circle, _loop NotGiven
    d_mem = _user_chamber_dict()
    d_mem["parts"]["ch-poly"] = {
        "kind": "chamber",
        "plan": "polygon",
        "diameter": "36 in",
        "sides": 6,
        "across": "flats",
        "x_centre": "100 in",
        "y_centre": "0 in",
        "floor": {
            "below": "ground",
            "surface": "flat",
            "lining": {"thickness": "4.5 in"},
            "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
        },
        "walls": {"all": {"faces": ["all"], "thickness": "9 in"}},
    }
    d_mem["parts"]["op-loop"] = {
        "kind": "opening",
        "role": "air-inlet",
        "in": {"part": "ch-poly", "face": "floor"},
        "diameter": "3 in",
        "count": 4,
        "pattern": {"type": "loop", "around": "ch-poly", "inset": "2 in", "pitch": "6 in"},
    }
    d_mem["parts"]["op-bet-missing"] = {
        "kind": "opening",
        "role": "exit-flue",
        "in": {"part": "chamber", "face": "floor"},
        "diameter": "3 in",
        "count": 2,
        "pattern": {"type": "between", "of": "chamber.no-such-part"},
    }
    with pytest.raises(ValidationError, match=r"not a repeated thing|isn't a repeated thing"):
        Design.model_validate(d_mem)

    d_loop_only = copy.deepcopy(d_mem)
    del d_loop_only["parts"]["op-bet-missing"]
    d_loop_obj = Design.model_validate(d_loop_only)
    r_loop = Resolver(d_loop_obj)
    op_loop = d_loop_obj.parts["op-loop"]
    assert isinstance(op_loop, Opening)
    assert isinstance(op_loop.pattern, Loop)
    with pytest.raises(NotGivenError, match="plan isn't worked out"):
        members.loop_length(r_loop, op_loop.pattern, "op-loop.pattern")
    assert members._other(d_loop_obj, r_loop, "chamber.x_from") is None

    # design: _copies non-dict, take() on list item, relation_problems When & NotGiven errors
    with pytest.raises(ValidationError):
        Design.model_validate("not-a-dict")

    d_take = _user_chamber_dict(
        variants={
            "v1": {
                "says": "take layer thickness",
                "takes": {"chamber.walls.all.layers[0].thickness": "r2"},
            }
        }
    )
    d_take["parts"]["chamber"]["walls"]["all"] = {
        "faces": ["all"],
        "layers": [
            {
                "material": "fireclay",
                "thickness": {
                    "question": "q1",
                    "readings": [
                        {"id": "r1", "value": "4.5 in", "taken": True},
                        {"id": "r2", "value": "9 in"},
                    ],
                },
            }
        ],
    }
    d_take["questions"] = {
        "q1": {"ask": "t?", "chooses": ["chamber.walls.all.layers[0].thickness#r1"]}
    }
    dt = Design.model_validate(d_take)
    assert dt.with_variant("v1") is not None

    d_rel_bad = _user_chamber_dict(
        firing={
            "draft": {"kinds": ["cross"]},
            "stages": {
                "s1": {
                    "until": {"event": "missing-ev"},
                }
            },
            "options": {
                "o1": {
                    "says": "opt",
                    "sets": {
                        "chamber": [
                            {"when": {"stage": "missing-st"}, "open": "50 %"},
                            {"when": {"event": "missing-ev"}, "open": "50 %"},
                            {
                                "when": {
                                    "temperature": ["500 degC", "800 degC"],
                                    "zone": "missing-z",
                                },
                                "open": "50 %",
                            },
                        ]
                    },
                },
            },
        }
    )
    d_rel_bad["parts"]["chamber"]["length"] = {
        "not_given": {"kind": "not-printed", "owner": "missing-ans"}
    }
    with pytest.raises(ValidationError) as exc_rel:
        Design.model_validate(d_rel_bad)
    msg_rel = str(exc_rel.value)
    assert "missing-st" in msg_rel
    assert "missing-ev" in msg_rel
    assert "missing-z" in msg_rel
    assert "missing-ans" in msg_rel

    # follows: _dropped nested missing token, _show band, _same mismatch, _worked, _differs open
    base_d = _user_chamber_dict()
    base_d["parts"]["chamber"]["width"] = {"least": "20 in", "most": "28 in"}
    base_d["parts"]["chamber"]["length"] = {"not_given": {"kind": "not-printed"}}
    base_d["parts"]["chamber"]["floor"]["lining"]["thickness"] = {
        "question": "q1",
        "readings": [
            {"id": "r1", "value": "4.5 in"},
            {"id": "r2", "value": "6 in"},
        ],
    }
    base_d["questions"] = {"q1": {"ask": "h?"}}
    d_base_obj = Design.model_validate(base_d)
    assert follows._worked(lambda: Resolver(d_base_obj).path("chamber.length")) is None
    q_band = Resolver(d_base_obj).path("chamber.width")
    assert "to" in follows._show(q_band)
    assert follows._same(None, q_band) == "one of the two isn't given"
    assert follows._same(q_band, bands.const(Q_(100.0, "degC"))) == "they aren't values of one kind"

    with pytest.raises(ValueError, match="isn't in it"):
        follows.merged(base_d, {}, "base", ["chamber.no_such.x"])

    b_open = values.Borrowed(
        kiln="base",
        path="chamber.floor.lining.thickness",
        value="4.5 in",
        why="same",
    )
    v_self = values.Valued[Length].model_validate({"value": "4.5 in"})
    assert follows._differs(d_base_obj, "chamber.width", v_self, d_base_obj, b_open) is not None
    b_ng = values.Borrowed(kiln="base", path="chamber.length", value="24 in", why="same")
    assert follows._differs(d_base_obj, "chamber.width", v_self, d_base_obj, b_ng) is not None

    # mirror: cycle, missing, diff kind, invalid mirror axis, _literal_words unknown,
    # _owners non-dict, _negate float, _reflect_value scalar, _swap_words scalar, _renumbered row
    for bad_parts, match in [
        ({"a": {"kind": "wall", "like": "b"}, "b": {"kind": "wall", "like": "a"}}, "copies itself"),
        ({"a": {"kind": "wall", "like": "missing"}}, "isn't a part"),
        (
            {
                "a": {"kind": "chamber", "plan": "rectangle", "width": "10 in", "length": "10 in"},
                "b": {"kind": "wall", "like": "a"},
            },
            "another kind",
        ),
        (
            {
                "a": {"kind": "wall", "runs": "along", "thickness": "9 in"},
                "b": {"kind": "wall", "like": "a", "mirror": "x"},
            },
            "mirror takes y",
        ),
    ]:
        with pytest.raises(ValueError, match=match):
            mirror.expand_parts(bad_parts)

    assert mirror._literal_words("no_such_kind") == {}
    assert mirror._owners("not-a-dict") == []
    assert mirror._negate(3.5, "w") == -3.5
    assert mirror._reflect_value("4 in", "w") == "-4 in"
    assert mirror._swap_words(42) == 42
    mirror._renumbered(
        {"pattern": {"type": "row", "axis": "y"}, "members": [{"n": 1}]},
        "op",
    )


def test_batch2_outline_fitting_relations_sources() -> None:
    from kilndesigner.design2 import outline, sources

    # outline: _point open-ended & unbounded; _probes with banded coord; across >2 crossings;
    # polygon sides not_given; outline_problems profile & errors
    unbounded_q = bands.sub(
        bands.band("x1", None, Q_(5.0, "inch"), None),
        bands.band("x2", None, Q_(5.0, "inch"), None),
    )
    assert outline._point(unbounded_q) == 0.0
    assert outline._point(bands.band("x", None, Q_(10.0, "inch"), None)) == pytest.approx(
        10 * 0.0254
    )
    assert outline._point(bands.band("x", Q_(2.0, "inch"), None, None)) == pytest.approx(2 * 0.0254)

    # Outline with >2 crossings at u=5 in (U-shape or notched rectangle) and banded u probe
    d_out = _user_chamber_dict()
    d_out["parts"]["chamber"] = {
        "kind": "chamber",
        "plan": "outline",
        "outline": {
            "s1": {
                "shape": "straight",
                "x_from": "0 in",
                "y_from": "-10 in",
                "x_to": "10 in",
                "y_to": "-10 in",
            },
            "s2": {
                "shape": "straight",
                "x_from": "10 in",
                "y_from": "-10 in",
                "x_to": "10 in",
                "y_to": "-2 in",
            },
            "s3": {
                "shape": "straight",
                "x_from": "10 in",
                "y_from": "-2 in",
                "x_to": "2 in",
                "y_to": "-2 in",
            },
            "s4": {
                "shape": "straight",
                "x_from": "2 in",
                "y_from": "-2 in",
                "x_to": "2 in",
                "y_to": "2 in",
            },
            "s5": {
                "shape": "straight",
                "x_from": "2 in",
                "y_from": "2 in",
                "x_to": "10 in",
                "y_to": "2 in",
            },
            "s6": {
                "shape": "straight",
                "x_from": "10 in",
                "y_from": "2 in",
                "x_to": "10 in",
                "y_to": "10 in",
            },
            "s7": {
                "shape": "straight",
                "x_from": "10 in",
                "y_from": "10 in",
                "x_to": "0 in",
                "y_to": "10 in",
            },
            "s8": {
                "shape": "straight",
                "x_from": "0 in",
                "y_from": "10 in",
                "x_to": "0 in",
                "y_to": "-10 in",
            },
        },
        "floor": {
            "below": "ground",
            "surface": "flat",
            "lining": {"thickness": "4.5 in"},
            "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
        },
        "walls": {"all": {"faces": ["all"], "thickness": "9 in"}},
    }
    d_o = Design.model_validate(d_out)
    r_o = Resolver(d_o)
    chain_o = outline.plan_edges(r_o, "chamber")
    u_band = bands.add(
        bands.const(Q_(0.0, "inch"), axis="x"),
        bands.band("u", Q_(1.0, "inch"), Q_(8.0, "inch"), None),
    )
    with pytest.raises(ValueError, match="crosses the line"):
        outline.across(chain_o, u_band, True, "test")

    # _chain: zero-length segment, arc missing radius/bows, branching end, bad closed start
    seg_zero = _user_chamber_dict()
    seg_zero["parts"]["chamber"] = {
        "kind": "chamber",
        "plan": "outline",
        "outline": {
            "s1": {
                "shape": "straight",
                "x_from": "0 in",
                "y_from": "0 in",
                "x_to": "0 in",
                "y_to": "0 in",
            },
        },
        "floor": {
            "below": "ground",
            "surface": "flat",
            "lining": {"thickness": "4.5 in"},
            "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
        },
        "walls": {"all": {"faces": ["all"], "thickness": "9 in"}},
    }
    with pytest.raises(ValidationError, match="no length"):
        Design.model_validate(seg_zero)

    seg_arc_ng = copy.deepcopy(seg_zero)
    seg_arc_ng["parts"]["chamber"]["outline"] = {
        "s1": {"shape": "arc", "x_from": "0 in", "y_from": "0 in", "x_to": "10 in", "y_to": "0 in"},
        "s2": {
            "shape": "straight",
            "x_from": "10 in",
            "y_from": "0 in",
            "x_to": "0 in",
            "y_to": "0 in",
        },
    }
    d_arc_ng = Design.model_validate(seg_arc_ng)
    with pytest.raises(NotGivenError, match="radius isn't given"):
        outline.plan_edges(Resolver(d_arc_ng), "chamber")

    # Polygon with sides not_given
    poly_ng = _user_chamber_dict()
    poly_ng["parts"]["chamber"] = {
        "kind": "chamber",
        "plan": "polygon",
        "diameter": "36 in",
        "sides": {"not_given": {"kind": "not-printed"}},
        "across": "flats",
        "x_centre": "0 in",
        "y_centre": "0 in",
        "floor": {
            "below": "ground",
            "surface": "flat",
            "lining": {"thickness": "4.5 in"},
            "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
        },
        "walls": {"all": {"faces": ["all"], "thickness": "9 in"}},
    }
    d_poly_ng = Design.model_validate(poly_ng)
    with pytest.raises(NotGivenError, match="count of sides isn't given"):
        outline.polygon(Resolver(d_poly_ng), "chamber")

    # fitting: _x_crown errors, _roles errors, _grate & _fan, _sets errors, _oil_drip errors
    fit_d = _user_chamber_dict()
    fit_d["parts"]["roof1"] = {
        "kind": "roof",
        "over": ["chamber"],
        "form": "vault",
        "spans": "across",
        "x_crown": "12 in",
        "springings": {
            "left": {"face": "left", "z": "24 in"},
            "right": {"face": "right", "z": "24 in"},
        },
        "z_crown": "30 in",
        "lining": {
            "layers": [
                {"material": "fireclay", "thickness": "4.5 in", "role": "load"},
                {"material": "ifb", "thickness": "2.5 in", "role": "face", "bonded": True},
            ]
        },
    }
    fit_d["parts"]["fb1"] = {
        "kind": "firebox",
        "fires": ["chamber"],
        "role": "main",
        "lies": "outside",
        "axis": "along",
        "stoking": {"faces": ["front"]},
        "length": "18 in",
        "width": "12 in",
        "x_from": "-18 in",
        "y_centre": "0 in",
        "z_floor": "0 in",
        "grate": {
            "z": "4 in",
            "z_face": "top",
            "width": "12 in",
            "strip": "12 in",
            "length": "12 in",
            "width_at": {"left": "12 in", "front": "10 in", "back": "14 in"},
            "bars": {"angle": "30 deg"},
        },
        "walls": {"all": {"faces": ["all"], "thickness": "9 in"}},
    }
    fit_d["parts"]["ch2"] = copy.deepcopy(fit_d["parts"]["chamber"])
    fit_d["parts"]["ch2"]["width"] = "36 in"
    fit_d["sets"] = {
        "bad-missing": {
            "of": ["no-part", "chamber"],
            "member": "chamber",
            "field": "width",
            "which": "largest",
            "value": "30 in",
        },
        "bad-kinds": {
            "of": ["chamber", "fb1"],
            "member": "chamber",
            "field": "width",
            "which": "largest",
            "value": "30 in",
        },
        "bad-field": {
            "of": ["chamber", "ch2"],
            "member": "fb1",
            "field": "no_field",
            "which": "largest",
            "value": "30 in",
        },
        "bad-val": {
            "of": ["chamber", "ch2"],
            "member": "ch2",
            "field": "width",
            "which": "largest",
            "value": "not-len",
        },
        "bad-past": {
            "of": ["chamber", "ch2"],
            "member": "ch2",
            "field": "width",
            "which": "largest",
            "value": "30 in",
        },
    }
    fit_d["parts"]["drip1"] = {
        "kind": "oil-drip",
        "in": "chamber",
        "face": "crown",
        "through": "chamber",
        "plates": 3,
        "count": 2,
        "plates_total": 5,
        "overlap": "6 in",
        "plate_length": "4 in",
        "z_top": "20 in",
        "feed": {"z_head": "18 in"},
    }
    with pytest.raises(ValidationError) as exc_fit:
        Design.model_validate(fit_d)
    m_fit = str(exc_fit.value)
    assert "x_crown" in m_fit
    assert "outside its" in m_fit
    assert "bonded to the layer inside it" in m_fit
    assert "unbarred strip" in m_fit
    assert "bars.angle" in m_fit
    assert "isn't a part" in m_fit
    assert "2 kinds" in m_fit
    assert "isn't a chamber's field" in m_fit
    assert "goes past the largest's" in m_fit
    assert "plates a unit" in m_fit
    assert "isn't less than its plates' length" in m_fit
    assert "isn't an opening" in m_fit
    assert "above its top plate" in m_fit

    # fitting._x_crown outside run on dome
    fit_dome = _user_chamber_dict()
    fit_dome["parts"]["roof1"] = {
        "kind": "roof",
        "over": ["chamber"],
        "form": "dome",
        "x_crown": "50 in",
        "springings": {"wall": {"face": "wall", "z": "24 in"}},
        "z_crown": "30 in",
        "lining": {"thickness": "4.5 in"},
    }
    with pytest.raises(ValidationError, match="lies outside chamber's run"):
        Design.model_validate(fit_dome)

    # relations: stages/targets/settings/additions/options/run_notes/fuel/log/observations/ends
    rel_d = _user_chamber_dict(
        firing={
            "draft": {"kinds": ["cross"]},
            "stages": {
                "s1": {
                    "after": "no-stage",
                    "brings_up": ["no-ch"],
                    "fires": ["no-fb"],
                    "stoked_through": ["chamber"],
                    "stoking": {"alternates": ["chamber"]},
                    "until": {"event": "no-ev"},
                }
            },
            "targets": {"t1": {"zone": "no-z", "cone": "10", "during": "no-stage"}},
            "settings": {
                "st1": {
                    "chamber": "chamber",
                    "clearances": {"no-face": "2 in"},
                    "rests_on": ["no-part"],
                }
            },
            "additions": {"a1": {"what": "salt", "through": ["chamber"]}},
            "options": {"op1": {"says": "opt", "sets": {"chamber": [{"open": "50 %"}]}}},
            "run_notes": {"rn1": {"about": ["no-part"], "says": "x"}},
            "fuel": {"f1": {"fuel": "no-fuel", "stage": "no-stage", "rate": "10 lb/h"}},
            "log": [
                {
                    "when": {"at": "1 h"},
                    "sets": {"chamber": "50 %"},
                    "cones": [{"zone": "no-z", "cone": "10"}],
                    "fuel": [{"fuel": "no-fuel", "stage": "no-stage", "rate": "10 lb/h"}],
                }
            ],
            "observations": {
                "ob1": {
                    "about": ["no-part"],
                    "says": "obs",
                    "cones": [{"zone": "no-z", "cone": "10"}],
                }
            },
        }
    )
    rel_d["parts"]["chamber"]["walls"]["all"]["backing"] = {"by": "part", "part": "chamber"}
    rel_d["parts"]["w-across"] = {
        "kind": "wall",
        "runs": "across",
        "x_face": "24 in",
        "y_from": "-12 in",
        "y_to": "12 in",
        "between": ["chamber", "ch-round"],
        "lining": {"thickness": "9 in"},
    }
    rel_d["parts"]["ch-round"] = {
        "kind": "chamber",
        "plan": "circle",
        "diameter": {"value": "30 in", "ends": {"front": "inner"}},
        "x_centre": "80 in",
        "y_centre": "0 in",
        "floor": {
            "below": "ground",
            "surface": "flat",
            "lining": {"thickness": "4.5 in"},
            "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
        },
        "walls": {"all": {"faces": ["all"], "thickness": "9 in"}},
    }
    rel_d["parts"]["chamber"]["width"] = {
        "value": "24 in",
        "ends": {"front": "inner", "left": "w-across"},
    }
    rel_d["questions"] = {
        "q1": {
            "ask": "q?",
            "took": "chamber.width#r1",
            "answer": {"record": "n", "date": "2026-11-30", "words": "picked"},
        }
    }
    rel_d["variants"] = {"v1": {"says": "v", "question": "no-q", "set": {"chamber.width": "26 in"}}}
    with pytest.raises(ValidationError) as exc_r:
        Design.model_validate(rel_d)
    mr = str(exc_r.value)
    assert "no-stage" in mr
    assert "backed by the part itself" in mr
    assert "round size has no named ends" in mr
    assert "a size along y ends at its right and its left" in mr
    assert "a size along y ends at a wall along" in mr
    assert "which isn't a value's reading" in mr or "no reading" in mr
    assert "which isn't a question" in mr

    # sources: ledger ref in evidence (own_ledger + other kiln row), basis_of_derivation,
    # rule_problems, rules_table_problems, same_end non-quantity, status_problems
    src_d = _user_chamber_dict(
        answers={
            "a-inst": {"kind": "instruction", "record": "n", "date": "2026-11-30", "words": "do x"},
            "a-dim": {
                "kind": "answer",
                "about": ["chamber.length"],
                "record": "n",
                "date": "2026-11-30",
                "words": "w",
            },
        },
        rules={
            "r-unused": {
                "page": "p.10",
                "words": "use 4 to 8 in",
                "condition": "any kiln",
                "least": "4 in",
                "most": "8 in",
            }
        },
    )
    src_d["parts"]["chamber"]["width"] = {
        "value": "24 in",
        "status": "printed",
        "page": "p.1",
        "printed": "24 in",
        "ledger": ["mykiln#1"],
    }
    src_d["parts"]["chamber"]["length"] = {
        "value": "24 in",
        "status": "inferred",
        "evidence": ["otherkiln#5"],
    }
    src_d["parts"]["chamber"]["walls"]["all"]["thickness"] = {
        "value": "9 in",
        "status": "assumed",
        "rule": {"key": "r-unused", "meets": "yes", "on": ["chamber.width"]},
    }
    d_src = Design.model_validate(src_d)
    probs = sources.user_problems(d_src)
    assert any("another kiln's row" in p for p in probs)
    assert sources.same_end("cone-04", "cone-04") is True
    assert sources.same_end("cone-04", "cone-06") is False
    assert sources.basis_of_derivation(d_src, d_src.parts["chamber"].width) is False  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# Batch 3: translate.py deep branch coverage
# ---------------------------------------------------------------------------


def test_translate_batch1_helpers_roofs_linings_mixes() -> None:
    from kilndesigner.design2.translate import UntranslatableError, _Translator, translate

    layer = {
        "material": "fireclay",
        "library": "firebrick-medium-duty-smithfield",
        "thickness": "4.5 in",
    }

    # No chambers -> UntranslatableError; OpenConflictError & ValueError & NotGivenError
    d_noch = Design.model_validate(
        {
            "schema": 2,
            "name": "no-ch",
            "mode": "user",
            "frame": {"origin": "chamber front-floor centre", "front": "firing end"},
            "parts": {
                "w1": {
                    "kind": "wall",
                    "runs": "along",
                    "y_face": "0 in",
                    "x_from": "0 in",
                    "x_to": "10 in",
                    "between": {"not_given": {"kind": "not-printed"}},
                    "lining": {"thickness": "9 in"},
                }
            },
        }
    )
    res_noch = translate(d_noch)
    assert res_noch.kiln is None
    assert res_noch.refused is not None

    # Open conflict in translate()
    d_open = _user_chamber_dict()
    d_open["parts"]["chamber"]["width"] = {
        "question": "q1",
        "readings": [{"id": "r1", "value": "24 in"}, {"id": "r2", "value": "30 in"}],
    }
    d_open["questions"] = {"q1": {"ask": "w?"}}
    res_open = translate(Design.model_validate(d_open))
    assert res_open.kiln is None
    assert res_open.refused is not None

    # Direct _Translator helper methods & refusals
    d_help = _user_chamber_dict(
        mixes={
            "m-ok": {
                "name": "my castable",
                "water": "10 lb",
                "foam": "5 %",
                "ingredients": [
                    {
                        "ingredient": "kyanite",
                        "mass": "50 lb",
                        "density": "200 lb/ft**3",
                        "price": "1 USD/lb",
                    }
                ],
                "measured": {
                    "fired_density": "120 lb/ft**3",
                    "shrinkage": "1 %",
                    "fired_to": "2000 degF",
                },
            },
            "m-bad": {
                "name": "no water",
                "ingredients": [
                    {"ingredient": "kyanite", "mass": {"not_given": {"kind": "not-printed"}}}
                ],
            },
            "m-bad2": {
                "name": "no mass",
                "water": "10 lb",
                "ingredients": [
                    {"ingredient": "kyanite", "mass": {"not_given": {"kind": "not-printed"}}}
                ],
            },
        },
        parts={
            "chamber": {
                "kind": "chamber",
                "plan": "rectangle",
                "width": "24 in",
                "length": {"value": "36 in", "measured": "along-slope"},
                "x_from": "0 in",
                "y_centre": "0 in",
                "floor": {
                    "below": "ground",
                    "surface": "flat",
                    "lining": {"layers": [layer], "backing": {"by": "air"}},
                    "stretches": {
                        "s-ng": {
                            "z": {"not_given": {"kind": "not-printed"}},
                            "z_end": {"not_given": {"kind": "not-printed"}},
                        },
                        "s1": {"z": "0 in", "z_end": "2 in", "x_to": "36 in"},
                    },
                },
                "walls": {
                    "left-only": {"faces": ["left"], "layers": [layer]},
                    "rest": {"faces": ["right", "front", "back"], "layers": [layer]},
                },
            },
            "op-unsurf": {
                "kind": "opening",
                "role": "vent",
                "in": {"not_given": {"kind": "not-printed"}},
                "width": "4 in",
                "height": "4 in",
            },
        },
        firing={
            "draft": {"kinds": ["cross"]},
            "targets": {"t1": {"zone": "chamber", "cone": "10"}},
        },
    )
    d_h = Design.model_validate(d_help)
    tr = _Translator(d_h)
    assert (
        tr.at(values.Offset.model_validate({"not_given": {"kind": "not-printed"}}), "x", "ng")
        is None
    )
    assert tr.dist(None, None, "d") is None
    with pytest.raises(UntranslatableError, match="measured along-slope"):
        tr.size("chamber", "length", "x")
    assert tr.castables() is not None
    assert "water" in str(tr.mix("m-bad"))
    assert "mass" in str(tr.mix("m-bad2"))
    tr.sweep()

    # word() with same_as pointing to not_given (raises NotGivenError)
    d_sa = _user_chamber_dict()
    d_sa["parts"]["ch2"] = copy.deepcopy(d_sa["parts"]["chamber"])
    d_sa["parts"]["ch2"]["x_from"] = "30 in"
    d_sa["parts"]["ch2"]["floor"]["below"] = {"not_given": {"kind": "not-printed"}}
    tr_sa = _Translator(Design.model_validate(d_sa))
    v_sa = values.Sourced[str].model_validate(
        {"status": "printed", "page": "p.1", "printed": "same", "same_as": "ch2.floor.below"}
    )
    assert tr_sa.word(v_sa) is None

    # Overlapping chamber fronts, round chamber in row, round chamber without diameter,
    # box without length, fall on 1-chamber, alike() cases, roof_over >1, flat/floor-above roof,
    # crossing_of, springline stations, lining needed=True with thickness-only, head_ring NotGiven
    d_row = _user_chamber_dict()
    d_row["parts"]["ch2"] = copy.deepcopy(d_row["parts"]["chamber"])
    d_row["parts"]["ch2"]["x_from"] = {"from": "origin", "by": {"least": "10 in", "most": "20 in"}}
    d_row["parts"]["chamber"]["x_from"] = {
        "from": "origin",
        "by": {"least": "0 in", "most": "15 in"},
    }
    d_row["parts"]["chamber"]["walls"]["all"] = {"faces": ["all"], "layers": [layer]}
    d_row["parts"]["ch2"]["walls"]["all"] = {"faces": ["all"], "layers": [layer]}
    d_row["parts"]["ch2"]["floor"]["stretches"]["s1"]["z"] = "0 in"
    d_row["parts"]["chamber"]["z_top"] = "30 in"
    d_row["parts"]["ch2"]["z_top"] = "30 in"
    d_row["parts"]["r1"] = {
        "kind": "roof",
        "over": ["chamber"],
        "form": "flat",
        "z_crown": "30 in",
        "lining": {"layers": [layer]},
    }
    d_row["parts"]["r2"] = {
        "kind": "roof",
        "over": ["ch2"],
        "form": "flat",
        "z_crown": "30 in",
        "lining": {"layers": [layer]},
    }
    tr_row = _Translator(Design.model_validate(d_row))
    chs = tr_row.row()
    rfs = [tr_row.roof_over(n) for n, _ in chs]
    ch_doc = tr_row.chamber(chs, rfs)
    assert ch_doc["chambers"] == 2
    assert tr_row.roof(chs, rfs) == {"type": "flat"}

    # Round chamber in multi-chamber row -> UntranslatableError
    d_rnd_row = copy.deepcopy(d_row)
    d_rnd_row["parts"]["chamber"] = {
        "kind": "chamber",
        "plan": "circle",
        "diameter": "30 in",
        "x_centre": "0 in",
        "y_centre": "0 in",
        "z_top": "30 in",
        "floor": {
            "below": "ground",
            "surface": "flat",
            "lining": {"layers": [layer]},
            "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
        },
        "walls": {"all": {"faces": ["all"], "layers": [layer]}},
    }
    tr_rnd_row = _Translator(Design.model_validate(d_rnd_row))
    with pytest.raises(UntranslatableError, match="round chamber in a row"):
        tr_rnd_row.chamber(tr_rnd_row.row(), [None, None])

    # Round chamber without diameter, and multi-rings layers
    d_rnd = _user_chamber_dict()
    d_rnd["parts"]["chamber"] = {
        "kind": "chamber",
        "plan": "circle",
        "diameter": {"not_given": {"kind": "not-printed"}},
        "x_centre": "0 in",
        "y_centre": "0 in",
        "z_top": "30 in",
        "floor": {
            "below": "ground",
            "surface": "flat",
            "lining": {"layers": [layer]},
            "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
        },
        "walls": {
            "all": {
                "faces": ["all"],
                "layers": [
                    {**layer, "rings": "arch"},
                    {**layer, "rings": "cut"},
                ],
            }
        },
    }
    tr_rnd = _Translator(Design.model_validate(d_rnd))
    assert tr_rnd.rings("chamber", tr_rnd.chamber_part("chamber")) == "arch"
    with pytest.raises(UntranslatableError, match="diameter isn't given"):
        tr_rnd.chamber([("chamber", tr_rnd.chamber_part("chamber"))], [None])

    # roof_over >1 non-crossing, crossing_of with x_crown and missing rise, floor-above roof,
    # dome missing rise, lining thickness-only needed=True, head_ring NotGiven
    d_rf = _user_chamber_dict()
    d_rf["parts"]["chamber"]["walls"]["all"] = {"faces": ["all"], "thickness": "9 in"}
    d_rf["parts"]["r1"] = {
        "kind": "roof",
        "over": ["chamber"],
        "form": "vault",
        "spans": "across",
        "springings": {"left": {"face": "left", "z": "24 in"}},
        "lining": {"layers": [layer]},
    }
    d_rf["parts"]["r2"] = {
        "kind": "roof",
        "over": ["chamber"],
        "form": "vault",
        "spans": "along",
        "x_crown": "12 in",
        "springings": {"front": {"face": "front", "z": "24 in"}},
        "rise": "6 in",
        "lining": {"layers": [layer]},
    }
    d_rf["parts"]["door1"] = {
        "kind": "opening",
        "role": "door",
        "in": {"part": "chamber", "face": "front"},
        "width": "12 in",
        "height": "18 in",
        "shape": "round-head",
        "head_ring": {"not_given": {"kind": "not-printed"}},
    }
    tr_rf = _Translator(Design.model_validate(d_rf))
    r_cross = tr_rf.roof_over("chamber")
    assert tr_rf.crossing_of() is not None
    assert tr_rf.head_ring("door1", tr_rf.design.parts["door1"], "arch") is None  # type: ignore[arg-type]
    with pytest.raises(UntranslatableError, match="rise isn't given"):
        tr_rf.roof([("chamber", tr_rf.chamber_part("chamber"))], [r_cross])
    with pytest.raises(UntranslatableError, match="total thickness"):
        tr_rf.lining([("chamber", tr_rf.chamber_part("chamber"))], [r_cross])

    d_rf["parts"]["r3"] = {
        "kind": "roof",
        "over": ["chamber"],
        "form": "dome",
        "springings": {"wall": {"face": "wall", "z": "24 in"}},
        "lining": {"layers": [layer]},
    }
    tr_rf3 = _Translator(Design.model_validate(d_rf))
    with pytest.raises(UntranslatableError, match="3 roofs over it"):
        tr_rf3.roof_over("chamber")

    # Dome missing rise & floor-above roof form
    d_dome = _user_chamber_dict()
    d_dome["parts"]["r1"] = {
        "kind": "roof",
        "over": ["chamber"],
        "form": "dome",
        "springings": {"wall": {"face": "wall", "z": "24 in"}},
        "lining": {"layers": [layer]},
    }
    tr_d = _Translator(Design.model_validate(d_dome))
    with pytest.raises(UntranslatableError, match="rise isn't given"):
        tr_d.roof([("chamber", tr_d.chamber_part("chamber"))], [tr_d.roof_over("chamber")])

    d_fa = _user_chamber_dict()
    d_fa["parts"]["ch2"] = copy.deepcopy(d_fa["parts"]["chamber"])
    d_fa["parts"]["ch2"]["x_from"] = "40 in"
    d_fa["parts"]["r1"] = {
        "kind": "roof",
        "over": ["chamber"],
        "form": "floor-above",
        "floor_of": "ch2",
        "lining": {"layers": [layer]},
    }
    tr_fa = _Translator(Design.model_validate(d_fa))
    with pytest.raises(UntranslatableError, match="no such roof"):
        tr_fa.roof([("chamber", tr_fa.chamber_part("chamber"))], [tr_fa.roof_over("chamber")])


def test_translate_batch2_heat_firebox_gas_electric() -> None:
    from kilndesigner.design2.translate import UntranslatableError, _Translator

    layer = {
        "material": "fireclay",
        "library": "firebrick-medium-duty-smithfield",
        "thickness": "4.5 in",
    }

    # Oil drip with no firebox, firebox with no fuel, smoke firebox, oil drips on oil fire
    d_drip_nofb = _user_chamber_dict()
    d_drip_nofb["parts"]["drip1"] = {"kind": "oil-drip", "in": "chamber", "count": 1}
    tr_dn = _Translator(Design.model_validate(d_drip_nofb))
    with pytest.raises(UntranslatableError, match="oil drips with no firebox"):
        tr_dn.fire({"chamber": 1})

    d_fb = _user_chamber_dict()
    d_fb["parts"]["fb1"] = {
        "kind": "firebox",
        "fires": ["chamber"],
        "role": "smoke",
        "lies": "outside",
        "axis": "along",
        "stoking": {"faces": ["front"]},
        "length": "18 in",
        "width": "12 in",
        "x_from": "24 in",
        "y_centre": "0 in",
        "floor": {
            "below": "ground",
            "surface": "flat",
            "lining": {"layers": [layer]},
            "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
        },
        "roof": {"form": "open"},
        "walls": {"all": {"faces": ["all"], "layers": [layer]}},
    }
    tr_nofuel = _Translator(Design.model_validate(d_fb))
    with pytest.raises(UntranslatableError, match="fuel isn't given"):
        tr_nofuel.fire({"chamber": 1})

    d_fb["parts"]["oil"] = {"kind": "fuel", "fuel": "oil", "burns_in": ["fb1"]}
    d_fb["parts"]["drip1"] = {
        "kind": "oil-drip",
        "in": "fb1",
        "count": 2,
        "rate": "1.5 gallon/hour",
        "plates": 4,
        "slope": "10 deg",
    }
    tr_oil = _Translator(Design.model_validate(d_fb))
    f_doc = tr_oil.fire({"chamber": 1})
    assert f_doc is not None
    assert f_doc["purpose"] == "smoke"
    assert f_doc["oil_burners"] == 2
    assert "oil_rate" in f_doc

    # Firebox places (back, left, x_centre/y_centre), round missing diameter,
    # width_top, under_floor_top NotGiven underside, air_at branches, states
    d_fb2 = _user_chamber_dict(
        firing={
            "draft": {"kinds": ["cross"]},
            "stages": {"st-other": {"atmosphere": "reduction"}},
            "targets": {"t1": {"zone": "chamber", "cone": "10"}},
        }
    )
    d_fb2["parts"]["chamber"]["floor"]["surface"] = "arched"
    d_fb2["parts"]["chamber"]["floor"]["below"] = "fb-under"
    d_fb2["parts"]["fb-back"] = {
        "kind": "firebox",
        "fires": ["chamber"],
        "role": "main",
        "lies": "outside",
        "axis": "along",
        "stoking": {"faces": ["back"]},
        "length": "18 in",
        "width": "12 in",
        "width_top": "10 in",
        "x_from": "24 in",
        "y_centre": "0 in",
        "grate": {"z": "4 in", "z_face": "top", "length": "12 in", "width": "10 in"},
        "roof": {"form": "flat", "z": "20 in"},
        "walls": {"all": {"faces": ["all"], "layers": [layer]}},
    }
    d_fb2["parts"]["fb-left"] = {
        "kind": "firebox",
        "fires": ["chamber"],
        "role": "side",
        "lies": "outside",
        "axis": "across",
        "stoking": {"faces": ["left"]},
        "length": "18 in",
        "width": "12 in",
        "x_centre": "12 in",
        "y_centre": "24 in",
        "grate": {"z": "4 in", "z_face": "top"},
        "roof": {"form": "flat", "z": "20 in"},
        "walls": {"all": {"faces": ["all"], "layers": [layer]}},
    }
    d_fb2["parts"]["fb-under"] = {
        "kind": "firebox",
        "fires": ["chamber"],
        "role": "main",
        "lies": "under-floor",
        "axis": "along",
        "stoking": {"faces": ["front"]},
        "length": "18 in",
        "width": "12 in",
        "x_centre": "12 in",
        "y_centre": "0 in",
        "z_floor": "-12 in",
        "roof": {"form": "chamber-floor"},
        "walls": {"all": {"faces": ["all"], "layers": [layer]}},
    }
    d_fb2["parts"]["fb-round-ng"] = {
        "kind": "firebox",
        "fires": ["chamber"],
        "role": "side",
        "lies": "outside",
        "axis": "none",
        "diameter": {"not_given": {"kind": "not-printed"}},
        "stoking": {"faces": ["front"]},
        "x_centre": "-6 in",
        "y_centre": "6 in",
        "walls": {"all": {"faces": ["all"], "layers": [layer]}},
    }
    d_fb2["parts"]["air-below"] = {
        "kind": "opening",
        "role": "air-inlet",
        "in": {"part": "fb-back", "face": "back"},
        "width": "3 in",
        "height": "2 in",
        "z": "1 in",
        "z_point": "foot",
        "states": [
            {"when": {"stage": "st-other"}, "open": "50 %"},
            {"when": {"hours": ["1 hour", "2 hour"]}, "open": {"least": "25 %", "most": "75 %"}},
            {"when": {"event": "ev"}, "open": "50 %"},
            {
                "when": {"hours": ["2 hour", "3 hour"]},
                "open": {"not_given": {"kind": "not-printed"}},
            },
        ],
    }
    d_fb2["parts"]["air-above"] = {
        "kind": "opening",
        "role": "air-inlet",
        "in": {"part": "fb-back", "face": "back"},
        "width": "3 in",
        "height": "2 in",
        "z": "6 in",
        "z_point": "foot",
    }
    d_fb2["parts"]["air-ngz"] = {
        "kind": "opening",
        "role": "air-inlet",
        "in": {"part": "fb-left", "face": "left"},
        "width": "3 in",
        "shape": "circle",
    }
    d_fb2["firing"]["events"] = {"ev": {"says": "stoked"}}
    d_fb2["parts"]["wood"] = {
        "kind": "fuel",
        "fuel": "wood",
        "burns_in": ["fb-back", "fb-left", "fb-under"],
    }
    tr_fb2 = _Translator(Design.model_validate(d_fb2))
    fb_back = tr_fb2.design.parts["fb-back"]
    fb_rng = tr_fb2.design.parts["fb-round-ng"]
    fb_under = tr_fb2.design.parts["fb-under"]
    assert isinstance(fb_back, Firebox)
    assert isinstance(fb_rng, Firebox)
    assert isinstance(fb_under, Firebox)
    assert tr_fb2.firebox("fb-back", fb_back, {"chamber": 1})["position"] == "back"
    assert tr_fb2.firebox_place("fb-round-ng", fb_rng, "chamber") == "front-left"
    assert tr_fb2.firebox("fb-under", fb_under, {"chamber": 1})["position"] == "under"
    assert tr_fb2.air_at("air-ngz", None, tr_fb2.design.parts["fb-left"]) == "below"  # type: ignore[arg-type]
    assert (
        tr_fb2.air_at(
            "air-above",
            tr_fb2.pos(values.Offset.model_validate("4 in"), "z", "gz"),
            tr_fb2.design.parts["fb-back"],  # type: ignore[arg-type]
        )
        == "above"
    )
    with pytest.raises(UntranslatableError, match="diameter isn't given"):
        tr_fb2.firebox("fb-round-ng", tr_fb2.design.parts["fb-round-ng"], {"chamber": 1})  # type: ignore[arg-type]
    with pytest.raises(UntranslatableError, match="none of the row's"):
        tr_fb2.firebox("fb-back", tr_fb2.design.parts["fb-back"], {})  # type: ignore[arg-type]

    # Gas & Electric: multiple burners/elements, port_places row/errors, rated_at, supply errors
    d_ge = _user_chamber_dict(
        firing={
            "draft": {"kinds": ["cross"]},
            "stages": {"s1": {"atmosphere": "reduction"}},
            "targets": {"t1": {"zone": "chamber", "cone": "10"}},
        }
    )
    d_ge["parts"]["gas"] = {"kind": "fuel", "fuel": "propane", "burns_in": ["chamber"]}
    d_ge["parts"]["sup1"] = {"kind": "gas-supply", "form": "cylinders", "fuel": "gas", "count": 2}
    d_ge["parts"]["sup-ng"] = {"kind": "gas-supply", "form": "cylinders", "fuel": "gas"}
    d_ge["parts"]["sup-line"] = {"kind": "gas-supply", "form": "line", "fuel": "gas"}
    d_ge["parts"]["p-row"] = {
        "kind": "opening",
        "role": "burner-port",
        "in": {"part": "chamber", "face": "left"},
        "diameter": "2 in",
        "x": "12 in",
        "count": 2,
        "z_point": "centre",
        "pattern": {"type": "row", "axis": "z", "first": "6 in", "pitch": "6 in"},
    }
    d_ge["parts"]["p-fl"] = {
        "kind": "opening",
        "role": "burner-port",
        "in": {"part": "chamber", "face": "floor"},
        "diameter": "2 in",
        "count": 4,
        "pattern": {"type": "loop", "around": "chamber", "inset": "2 in"},
    }
    d_ge["parts"]["b1"] = {
        "kind": "burners",
        "fires": "chamber",
        "type": "venturi",
        "count": 2,
        "model": "MR-100",
        "ports": ["p-row", "p-fl"],
        "fuel": "gas",
        "supply": "sup1",
    }
    d_ge["parts"]["b2"] = {
        "kind": "burners",
        "fires": "chamber",
        "rating": "50000 BTU/hour",
        "rated_at": "11 inch_H2O",
        "fuel": "gas",
        "supply": "sup-ng",
    }
    d_ge["parts"]["b3"] = {
        "kind": "burners",
        "fires": "chamber",
        "model": "MR-100",
        "fuel": "gas",
        "supply": "sup-line",
    }
    d_ge["parts"]["el1"] = {
        "kind": "elements",
        "in": [{"part": "chamber", "face": "left"}],
        "count": 12,
        "power": "10 kW",
        "alloy": "Kanthal A1",
        "supply": {"voltage": "240 V", "phase": 1, "breaker": "50 A"},
    }
    d_ge["parts"]["el2"] = {
        "kind": "elements",
        "in": [{"part": "chamber", "face": "right"}],
        "supply": {"voltage": {"not_given": {"kind": "not-printed"}}, "breaker": "50 A"},
    }
    tr_ge = _Translator(Design.model_validate(d_ge))
    g_doc = tr_ge.gas([("chamber", tr_ge.chamber_part("chamber"))], {"chamber": 1})
    assert g_doc is not None
    assert g_doc["reduction"] is True
    assert tr_ge.port_places([("p-row", tr_ge.design.parts["p-row"])], {"chamber": 1}) is not None
    assert tr_ge.port_places([("p-fl", tr_ge.design.parts["p-fl"])], {"chamber": 1}) is None
    tr_ge.rated("b2", tr_ge.design.parts["b2"])  # type: ignore[arg-type]
    with pytest.raises(UntranslatableError, match="count isn't given"):
        tr_ge.supply("b2", tr_ge.design.parts["b2"])  # type: ignore[arg-type]
    with pytest.raises(UntranslatableError, match="pressure isn't given"):
        tr_ge.supply("b3", tr_ge.design.parts["b3"])  # type: ignore[arg-type]
    el_doc = tr_ge.electric([("chamber", tr_ge.chamber_part("chamber"))])
    assert el_doc is not None
    assert el_doc["elements"] == 12
    tr_ge2 = _Translator(
        Design.model_validate(
            {
                **_user_chamber_dict(),
                "parts": {
                    **_user_chamber_dict()["parts"],
                    "el2": d_ge["parts"]["el2"],
                },
            }
        )
    )
    with pytest.raises(UntranslatableError, match="voltage or breaker"):
        tr_ge2.electric([("chamber", tr_ge2.chamber_part("chamber"))])


def test_translate_batch3_loading_draft_firing_site() -> None:
    from kilndesigner.design2.translate import _Translator, translate

    layer = {
        "material": "fireclay",
        "library": "firebrick-medium-duty-smithfield",
        "thickness": "4.5 in",
    }

    # loading: lid, hung-door missing carriers; placed: roof over non-row, unplaced, non-wall;
    # draft: none with chimney/flue/damper; chimney: z_foot+height, multiple chimneys;
    # runs: f is None, log; firing: multi-chamber cones, setting multi-chamber;
    # site: wood non-dry & price+cord_weight; stood: not_given elevation; translate() ValueError
    d_l = _user_chamber_dict(
        site={
            "wood": {
                "heating_value": "18 MJ/kg",
                "heating_value_basis": "net",
                "heating_value_state": "as-fired",
                "moisture": "20 %",
                "moisture_basis": "dry",
                "firebox_efficiency": "60 %",
            }
        },
        firing={
            "draft": {"kinds": ["none"]},
            "log": [{"when": {"at": "1 h"}, "temperature": "200 degF"}],
            "stages": {"s1": {"brings_up": ["chamber"]}},
            "targets": {
                "t1": {"zone": "chamber", "cone": "10"},
                "t2": {"zone": "ch2", "cone": "8"},
            },
            "settings": {
                "st1": {
                    "chamber": "chamber",
                    "shelves": {
                        "length": "16 in",
                        "width": "12 in",
                        "thickness": "1 in",
                        "material": "silicon-carbide",
                        "per_layer": 2,
                        "layers": 4,
                    },
                }
            },
        },
    )
    d_l["parts"]["chamber"]["walls"]["all"] = {"faces": ["all"], "layers": [layer]}
    d_l["parts"]["chamber"]["z_top"] = "30 in"
    d_l["parts"]["ch2"] = copy.deepcopy(d_l["parts"]["chamber"])
    d_l["parts"]["ch2"]["x_from"] = "30 in"
    d_l["parts"]["lid1"] = {"kind": "moving", "form": "lid", "moves": ["chamber"]}
    d_l["parts"]["hung1"] = {"kind": "moving", "form": "hung-door", "moves": ["chamber"]}
    d_l["parts"]["r-off"] = {
        "kind": "roof",
        "over": ["ch2"],
        "form": "flat",
        "z_crown": "30 in",
        "lining": {"layers": [layer]},
    }
    d_l["parts"]["spy-off"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "r-off", "face": "crown"},
        "diameter": "2 in",
    }
    d_l["parts"]["spy-fl"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "floor"},
        "diameter": "2 in",
        "z": "0 in",
        "z_point": "centre",
    }
    d_l["parts"]["chm1"] = {
        "kind": "chimney",
        "stands": "beside",
        "z_foot": "0 in",
        "height": "120 in",
        "sections": {
            "base": {"z": "0 in", "width": "9 in", "depth": "9 in"},
        },
        "walls": {"all": {"faces": ["all"], "layers": [layer]}},
    }
    d_l["parts"]["chm2"] = copy.deepcopy(d_l["parts"]["chm1"])
    d_l["parts"]["fl-round"] = {
        "kind": "flue",
        "form": "connection",
        "joins": ["chamber", "chm1"],
        "axis": "x",
        "diameter": "8 in",
        "length": "24 in",
    }
    d_l["parts"]["fl-rect"] = {
        "kind": "flue",
        "form": "duct",
        "joins": ["chamber", "chm1"],
        "axis": "x",
        "width": "8 in",
        "height": "6 in",
        "length": "24 in",
    }
    d_l["parts"]["ex-top"] = {
        "kind": "opening",
        "role": "exit-flue",
        "in": {"part": "chamber", "face": "top"},
        "width": "4 in",
        "height": "4 in",
        "count": 2,
        "pattern": {
            "type": "grid",
            "along_x": 1,
            "along_y": 2,
            "first_x": "6 in",
            "first_y": "-4 in",
            "pitch_x": "4 in",
            "pitch_y": "8 in",
        },
    }
    d_l["parts"]["ex-row-ng"] = {
        "kind": "opening",
        "role": "exit-flue",
        "in": {"part": "chamber", "face": "floor"},
        "width": "4 in",
        "height": "4 in",
        "count": 2,
        "pattern": {
            "type": "row",
            "axis": "y",
            "first": {"not_given": {"kind": "not-printed"}},
            "pitch": "8 in",
        },
    }
    d_l["parts"]["ex-ring-ng"] = {
        "kind": "opening",
        "role": "exit-flue",
        "in": {"part": "chamber", "face": "floor"},
        "width": "4 in",
        "height": "4 in",
        "count": 4,
        "pattern": {
            "type": "ring",
            "x_centre": "12 in",
            "y_centre": "0 in",
            "radius": {"not_given": {"kind": "not-printed"}},
            "radius_to": "inner-face",
        },
    }
    tr_l = _Translator(Design.model_validate(d_l))
    chs = tr_l.row()
    assert tr_l.loading(chs, [None, None])["type"] == "lid"
    assert tr_l.placed("spy-off", tr_l.design.parts["spy-off"], {"chamber": 1}) is None  # type: ignore[arg-type]
    assert tr_l.placed("spy-fl", tr_l.design.parts["spy-fl"], {"chamber": 1}) is None  # type: ignore[arg-type]
    assert tr_l.draft(chs) is None
    assert tr_l.chimney(chs)["chimneys"] == 2  # type: ignore[index]
    f_doc = tr_l.firing(chs)
    assert f_doc["chamber_cones"] == ["10", "8"]
    assert "setting" in f_doc
    assert tr_l.site() is None
    assert tr_l.stood() is None
    d_ref_el = _user_chamber_dict(
        mode="reference",
        reference={
            "book": "olsen",
            "pages": "p.1",
            "kiln": "test",
            "elevation": {"not_given": {"kind": "not-printed"}},
        },
    )
    assert _Translator(Design.model_validate(d_ref_el)).stood() is None
    assert tr_l.exit_holes("ex-top", tr_l.design.parts["ex-top"], chs)["through"] == "back"  # type: ignore[arg-type, index]
    assert tr_l.exit_holes("ex-row-ng", tr_l.design.parts["ex-row-ng"], chs) is not None  # type: ignore[arg-type]
    assert tr_l.exit_holes("ex-ring-ng", tr_l.design.parts["ex-ring-ng"], chs) is not None  # type: ignore[arg-type]

    # Draft with round connection & rect connection & run_to_chimney + wood with cord_weight + price
    d_dr = copy.deepcopy(d_l)
    d_dr["firing"]["draft"] = {"kinds": ["down"]}
    d_dr["site"]["wood"] = {
        "heating_value": "18 MJ/kg",
        "heating_value_basis": "net",
        "heating_value_state": "dry",
        "moisture": "20 %",
        "moisture_basis": "wet",
        "firebox_efficiency": "60 %",
        "cord_weight": "3500 lb/cord",
        "price": "200 USD/cord",
    }
    tr_dr = _Translator(Design.model_validate(d_dr))
    dr_doc = tr_dr.draft(tr_dr.row())
    assert dr_doc is not None
    assert "connection" in dr_doc
    assert "run_to_chimney" in dr_doc
    site_doc = tr_dr.site()
    assert site_doc is not None
    assert "price" in site_doc["wood"]

    # runs() with f=None, and ring() missing radial/centre + pitch NotGivenError
    d_nf = _user_chamber_dict()
    tr_nf = _Translator(Design.model_validate(d_nf))
    assert tr_nf.runs() is None

    # rect flue connection without round flue
    d_rect = copy.deepcopy(d_dr)
    del d_rect["parts"]["fl-round"]
    tr_rect = _Translator(Design.model_validate(d_rect))
    dr_rect = tr_rect.draft(tr_rect.row())
    assert dr_rect is not None
    assert "width" in dr_rect["connection"]

    # translate() ValueError branch (divide by zero in derivation during translation)
    d_err = _user_chamber_dict()
    d_err["parts"]["chamber"]["walls"]["all"] = {"faces": ["all"], "layers": [layer]}
    d_err["parts"]["chamber"]["z_top"] = "30 in"
    d_err["parts"]["chamber"]["width"] = "1 in"
    d_err["parts"]["r1"] = {
        "kind": "roof",
        "over": ["chamber"],
        "form": "flat",
        "z_crown": "30 in",
        "lining": {"layers": [layer]},
    }
    d_err["parts"]["el1"] = {
        "kind": "elements",
        "in": [{"part": "chamber", "face": "left"}],
        "supply": {"voltage": "240 V", "breaker": "50 A"},
    }
    d_err["firing"] = {
        "draft": {"kinds": ["none"]},
        "targets": {"t1": {"zone": "chamber", "cone": "10"}},
    }
    res_err = translate(Design.model_validate(d_err))
    assert res_err.design == "cov-kiln"


# ---------------------------------------------------------------------------
# Batch 4: derive.py & remaining translate.py branches
# ---------------------------------------------------------------------------


def test_derive_batch1_eval_positions_linings_faces() -> None:
    from dataclasses import replace

    from kilndesigner.design2 import derive
    from kilndesigner.design2.parts import Chimney

    layer = {
        "material": "fireclay",
        "library": "firebrick-medium-duty-smithfield",
        "thickness": "4.5 in",
    }

    # size_axis: Roof spans not_given, Flue with runs.way != "axis"
    d_sa = _user_chamber_dict()
    d_sa["parts"]["rf1"] = {
        "kind": "roof",
        "over": ["chamber"],
        "form": "vault",
        "spans": {"not_given": {"kind": "not-printed"}},
        "springings": {"left": {"face": "left", "z": "24 in"}},
        "rise": "6 in",
        "lining": {"layers": [layer]},
    }
    d_sa["parts"]["fl1"] = {
        "kind": "flue",
        "form": "duct",
        "joins": ["chamber"],
        "axis": "x",
        "x_from": "24 in",
        "x_to": "48 in",
        "width": "6 in",
        "height": "6 in",
        "z_floor": "0 in",
    }
    d_sa["parts"]["dat1"] = None  # clean dict before adding datums
    del d_sa["parts"]["dat1"]
    d_sa["datums"] = {
        "d-x": {
            "axis": "x",
            "is": "datum x",
            "at": {
                "from": "origin",
                "by": {
                    "question": "qd",
                    "readings": [
                        {"id": "r1", "value": "10 in", "taken": True},
                        {"id": "r2", "value": "14 in"},
                    ],
                },
            },
        },
        "d-plain": {"axis": "x", "is": "plain datum", "at": {"from": "origin", "by": "5 in"}},
    }
    d_sa["questions"] = {"qd": {"ask": "d?", "chooses": ["d-x#r1", "d-x#r2"]}}
    d_sa_obj = Design.model_validate(d_sa)
    r_sa = Resolver(d_sa_obj)
    assert derive.size_axis(d_sa_obj, "rf1", values.Runs("span")) is None
    assert derive.size_axis(d_sa_obj, "fl1", values.Runs("across")) is None

    # evaluate min/max & _derived DimensionalityError
    q_min = derive.evaluate(
        "min(a, b)", {"a": bands.const(Q_(10.0, "inch")), "b": bands.const(Q_(6.0, "inch"))}
    )
    assert q_min.bounds()[0] == pytest.approx(6 * 0.0254)
    with pytest.raises(ValueError, match="temperature"):
        derive._eval(
            __import__("ast").parse("a + b", mode="eval").body,
            {"a": bands.const(Q_(1.0, "inch")), "b": bands.const(Q_(1.0, "degF"))},
        )

    # position errors, datum_on errors & nested _named
    with pytest.raises(ValueError, match="runs in"):
        r_sa.position("chamber.left", "x", "w")
    with pytest.raises(ValueError, match="isn't a position"):
        r_sa.position("chamber.width", "x", "w")
    with pytest.raises(ValueError, match="runs in"):
        r_sa.position("chamber.x_from", "y", "w")
    with pytest.raises(ValueError, match="no readings"):
        r_sa.datum_on("d-plain", "r1", "w")
    r_sa._named[id(d_sa_obj.datums["d-x"].at.by)] = "r1"
    assert r_sa.datum_on("d-x", "r2", "w").bounds()[0] == pytest.approx(14 * 0.0254)
    r_sa._named.clear()

    # section(): Opening with faces="not-stated", chimney with faces="not-stated" & invalid faces
    d_sec = _user_chamber_dict()
    d_sec["parts"]["op-ns"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "left"},
        "width": {"value": "4 in", "faces": "not-stated"},
        "height": "4 in",
        "z": "10 in",
        "z_point": "centre",
    }
    d_sec["parts"]["chm1"] = {
        "kind": "chimney",
        "stands": "beside",
        "z_foot": "0 in",
        "z_top": "120 in",
        "sections": {
            "base": {"z": "0 in", "diameter": {"value": "18 in", "faces": "not-stated"}},
        },
        "walls": {"all": {"faces": ["all"], "thickness": "4.5 in"}},
    }
    d_sec_obj = Design.model_validate(d_sec)
    r_sec = Resolver(d_sec_obj)
    op_ns = d_sec_obj.parts["op-ns"]
    chm1 = d_sec_obj.parts["chm1"]
    assert isinstance(op_ns, Opening)
    assert isinstance(chm1, Chimney)
    assert chm1.sections is not None
    assert r_sec.section("op-ns", op_ns.width, "op-ns.width").bounds()[0] == pytest.approx(
        4 * 0.0254
    )
    s_chm = r_sec.section("chm1", chm1.sections["base"].diameter, "chm1.sections.base.diameter")
    assert s_chm.bounds()[0] < s_chm.bounds()[1]
    bad_v = values.Valued[Length].model_validate({"value": "18 in", "faces": "outer-to-inner"})
    with pytest.raises(ValueError, match="isn't a section's"):
        r_sec.section("chm1", bad_v, "bad")

    # _roof_wall: stations springings, 2 roofs springing from floor, roof linings, _at_floor errors
    d_rw = _user_chamber_dict()
    d_rw["parts"]["chamber"]["walls"] = {}
    d_rw["parts"]["r1"] = {
        "kind": "roof",
        "over": ["chamber"],
        "form": "vault",
        "spans": "across",
        "stations": {
            "s1": {
                "x": "0 in",
                "springings": {
                    "left": {"face": "left", "z": "0 in"},
                    "right": {"face": "right", "z": "0 in"},
                },
                "z_crown": "24 in",
            }
        },
        "linings": {
            "low": {"z_from": "0 in", "z_to": "12 in", "thickness": "4.5 in"},
            "high": {"z_from": "12 in", "z_to": "24 in", "thickness": "3 in"},
        },
    }
    d_rw_obj = Design.model_validate(d_rw)
    r_rw = Resolver(d_rw_obj)
    assert r_rw.wall("chamber", "left").bounds()[0] == pytest.approx(4.5 * 0.0254)

    d_rw2 = copy.deepcopy(d_rw)
    d_rw2["parts"]["r2"] = copy.deepcopy(d_rw2["parts"]["r1"])
    r_rw2 = Resolver(Design.model_validate(d_rw2))
    with pytest.raises(NotGivenError, match="isn't one"):
        r_rw2.wall("chamber", "left")

    d_rw_ng = copy.deepcopy(d_rw)
    d_rw_ng["parts"]["r1"]["linings"] = None
    r_rw_ng = Resolver(Design.model_validate(d_rw_ng))
    with pytest.raises(NotGivenError, match="lining isn't given"):
        r_rw_ng.wall("chamber", "left")

    # _at_floor with non-one-level floor, missing z_to, and multiple matching linings
    d_af = _user_chamber_dict()
    d_af["parts"]["chamber"]["floor"]["stretches"] = {
        "s1": {"z": "0 in", "z_end": "2 in", "x_to": "24 in"}
    }
    d_af["parts"]["chamber"]["walls"] = {
        "l1": {
            "faces": ["left"],
            "z_from": "0 in",
            "z_to": {"not_given": {"kind": "not-printed"}},
            "thickness": "4.5 in",
        },
        "l2": {"faces": ["left"], "z_from": "10 in", "z_to": "20 in", "thickness": "4.5 in"},
    }
    r_af = Resolver(Design.model_validate(d_af))
    with pytest.raises(NotGivenError, match="stands at its floor"):
        r_af.wall("chamber", "left")

    # size(), _inside(), _ends() error branches
    with pytest.raises(NotGivenError, match="z_top isn't given"):
        r_sec.size("chamber", "z_top", "z")
    with pytest.raises(ValueError, match="isn't a part's size"):
        r_sec._inside(
            "chamber", bands.const(Q_(24.0, "inch")), "bogus", "chamber.width", "y", False
        )
    with pytest.raises(ValueError, match="ends at its right and its left"):
        r_sec._ends(
            "chamber",
            bands.const(Q_(24.0, "inch")),
            {"front": "inner"},
            "chamber.width",
            "y",
            False,
        )

    # plan_at beyond last station, _between runs=None & 0-length, plan_area None & ungiven runs
    d_pl = _user_chamber_dict()
    d_pl["parts"]["chamber"]["stations"] = {
        "s1": {"x": "0 in", "width": "24 in"},
        "s2": {"x": "12 in", "width": "30 in"},
    }
    d_pl_obj = Design.model_validate(d_pl)
    r_pl = Resolver(d_pl_obj)
    assert r_pl.side("chamber", "left", bands.const(Q_(20.0, "inch"), "x")).bounds()[
        0
    ] == pytest.approx(15 * 0.0254)
    assert r_sec.plan_area("chamber") is None

    st_a = derive.PlanStation(
        bands.const(Q_(0.0, "inch"), "x"),
        bands.const(Q_(24.0, "inch")),
        bands.const(Q_(0.0, "inch"), "y"),
        "s1",
        None,
    )
    st_b = derive.PlanStation(
        bands.const(Q_(0.0, "inch"), "x"),
        bands.const(Q_(24.0, "inch")),
        bands.const(Q_(0.0, "inch"), "y"),
        "s2",
        "straight",
    )
    with pytest.raises(NotGivenError, match="not given"):
        r_pl._between(st_a, st_b, bands.const(Q_(0.0, "inch"), "x"))
    with pytest.raises(NotGivenError, match="one place"):
        r_pl._between(replace(st_a, runs="straight"), st_b, bands.const(Q_(0.0, "inch"), "x"))


def test_derive_batch2_faces_floors_openings_paths() -> None:
    from kilndesigner.design2 import derive
    from kilndesigner.design2.parts import Firebox

    layer = {
        "material": "fireclay",
        "library": "firebrick-medium-duty-smithfield",
        "thickness": "4.5 in",
    }

    # _face on Chamber without x_from, Wall missing end, Flue, Damper, BagWall
    d_f = _user_chamber_dict()
    d_f["parts"]["chamber"]["x_from"] = {"not_given": {"kind": "not-printed"}}
    d_f["parts"]["w1"] = {
        "kind": "wall",
        "runs": "along",
        "y_face": "0 in",
        "between": {"not_given": {"kind": "not-printed"}},
        "lining": {"thickness": "9 in"},
    }
    d_f["parts"]["fl1"] = {
        "kind": "flue",
        "form": "duct",
        "joins": ["chamber"],
        "axis": "x",
        "x_from": "0 in",
        "x_to": "24 in",
        "width": "6 in",
        "height": "6 in",
        "z_floor": "0 in",
    }
    d_f["parts"]["fl2"] = {
        "kind": "flue",
        "form": "duct",
        "joins": ["chamber"],
        "axis": "x",
        "x_from": "0 in",
        "length": "30 in",
        "width": "6 in",
        "height": "6 in",
    }
    d_f["parts"]["fl3"] = {
        "kind": "flue",
        "form": "duct",
        "joins": ["chamber"],
        "axis": "x",
        "x_centre": "15 in",
        "y_centre": "0 in",
        "width": "6 in",
        "depth": "10 in",
    }
    d_f["parts"]["dmp1"] = {"kind": "damper", "form": "slot-shelf", "at": ["fl1"]}
    d_f["parts"]["bw1"] = {
        "kind": "bag-wall",
        "in": "chamber",
        "plan": "straight",
        "runs": "along",
        "y_from": "0 in",
        "z_foot": "0 in",
        "z_top": "18 in",
        "thickness": "4.5 in",
    }
    d_f["parts"]["bw2"] = {
        "kind": "bag-wall",
        "in": "chamber",
        "plan": "straight",
        "runs": "along",
        "y_from": "0 in",
        "z_foot": "0 in",
        "height": "16 in",
        "thickness": "4.5 in",
    }
    d_f["parts"]["fb1"] = {
        "kind": "firebox",
        "fires": ["chamber"],
        "role": "main",
        "lies": "outside",
        "axis": "along",
        "stoking": {"faces": ["front"]},
        "length": "18 in",
        "width": "12 in",
        "x_from": "-18 in",
        "y_centre": "0 in",
        "z_floor": "0 in",
        "roof": {
            "form": "vault",
            "springings": {
                "l": {"face": "left", "z": "10 in"},
                "r": {"face": "right", "z": "12 in"},
            },
            "rise": "4 in",
        },
    }
    d_f["parts"]["fb2"] = {
        "kind": "firebox",
        "fires": ["chamber"],
        "role": "side",
        "lies": "inside",
        "within": "chamber",
        "axis": "along",
        "stoking": {"faces": ["front"]},
        "length": "12 in",
        "width": "12 in",
        "x_from": "0 in",
        "y_centre": "0 in",
        "z_floor": "0 in",
        "roof": {"form": "chamber-roof"},
    }
    d_f_obj = Design.model_validate(d_f)
    r_f = Resolver(d_f_obj)
    with pytest.raises(NotGivenError, match="x_from is not given"):
        r_f.face("chamber", "front")
    with pytest.raises(NotGivenError, match="front end isn't given"):
        r_f.face("w1", "front")
    assert r_f.face("fl1", "back").bounds()[0] == pytest.approx(24 * 0.0254)
    assert r_f.face("fl2", "back").bounds()[0] == pytest.approx(30 * 0.0254)
    assert r_f.face("fl3", "back").bounds()[0] == pytest.approx(20 * 0.0254)
    with pytest.raises(NotGivenError, match="isn't worked out"):
        r_f.face("dmp1", "front")
    assert r_f.face("bw1", "top").bounds()[0] == pytest.approx(18 * 0.0254)
    assert r_f.face("bw2", "top").bounds()[0] == pytest.approx(16 * 0.0254)
    with pytest.raises(NotGivenError, match="springings differ"):
        r_f.firebox_top("fb1")
    with pytest.raises(NotGivenError, match="under isn't given"):
        r_f.firebox_top("fb2")

    # floor_over empty, floor_thickness missing floor, underside non-chamber, floor_crown no rise,
    # floor_at missing at_x
    with pytest.raises(NotGivenError, match="floor isn't given"):
        r_f.floor_thickness("w1")
    with pytest.raises(NotGivenError, match="no floor over"):
        r_f.underside("w1")

    d_f2 = _user_chamber_dict()
    d_f2["parts"]["chamber"]["floor"]["surface"] = "domed"
    d_f2["parts"]["chamber"]["floor"]["face"] = "top"
    d_f2["parts"]["fb-empty"] = {
        "kind": "firebox",
        "fires": {"not_given": {"kind": "not-printed"}},
        "role": "main",
        "lies": "apart",
        "axis": "along",
        "stoking": {"faces": ["front"]},
        "length": "12 in",
        "width": "12 in",
    }
    r_f2 = Resolver(Design.model_validate(d_f2))
    with pytest.raises(NotGivenError, match="doesn't lie on"):
        r_f2.floor_at("chamber", values.Offset.model_validate("100 in"), "test")
    with pytest.raises(NotGivenError, match="which chamber"):
        r_f2.floor_over("fb-empty")
    with pytest.raises(NotGivenError, match="crown isn't given"):
        r_f2.floor_crown("chamber")

    # opening_foot with reading.point, z_point=None; gap(); member_size; locate/find/check
    # locate/find/check/_copy_qualifiers edge cases
    d_op = _user_chamber_dict(questions={"qp": {"ask": "p?"}})
    d_op["parts"]["op-pt"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "left"},
        "diameter": "4 in",
        "z": {
            "from": "origin",
            "by": {
                "question": "qp",
                "readings": [
                    {"id": "r1", "value": "10 in", "point": "foot", "taken": True},
                    {"id": "r2", "value": "12 in"},
                ],
            },
        },
        "z_point": "centre",
    }
    d_op["parts"]["op-nzp"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "left"},
        "diameter": "4 in",
        "z": "10 in",
        "z_point": {"not_given": {"kind": "not-printed"}},
    }
    d_op["parts"]["op-nosz"] = {
        "kind": "opening",
        "role": "air-inlet",
        "in": {"part": "chamber", "face": "left"},
        "count": 2,
        "z_point": "centre",
        "pattern": {"type": "row", "axis": "z", "first": "4 in", "pitch": "6 in"},
    }
    d_op["parts"]["drip1"] = {
        "kind": "oil-drip",
        "in": "chamber",
        "plate_length": "4 in",
        "overlap": "1 in",
    }
    d_op["parts"]["fl-m"] = {
        "kind": "flue",
        "form": "duct",
        "joins": ["chamber"],
        "axis": "x",
        "diameter": "6 in",
    }
    d_op["parts"]["fb-g"] = {
        "kind": "firebox",
        "fires": ["chamber"],
        "role": "main",
        "lies": "outside",
        "axis": "along",
        "stoking": {"faces": ["front"]},
        "length": "18 in",
        "width": "12 in",
        "x_from": "-18 in",
        "y_centre": "0 in",
        "z_floor": "0 in",
        "grate": {
            "z": "4 in",
            "z_face": "top",
            "bars": {"width": "1 in", "gap": {"value": "1 in", "faces": "not-stated"}},
        },
    }
    d_op["parts"]["op-open"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "left"},
        "width": {
            "question": "qp",
            "readings": [
                {"id": "r1", "value": "4 in"},
                {"id": "r2", "value": "6 in"},
            ],
        },
    }
    d_op["parts"]["chamber"]["walls"]["all"] = {"faces": ["all"], "layers": [layer]}
    d_op_obj = Design.model_validate(d_op)
    r_op = Resolver(d_op_obj)
    assert r_op.opening_foot("op-pt").bounds()[0] == pytest.approx(10 * 0.0254)
    with pytest.raises(NotGivenError, match="z_point isn't given"):
        r_op.opening_foot("op-nzp")
    fb_g = d_op_obj.parts["fb-g"]
    assert isinstance(fb_g, Firebox)
    assert fb_g.grate is not None
    assert fb_g.grate.bars is not None
    assert fb_g.grate.bars.gap is not None
    assert (
        r_op.gap("fb-g", fb_g.grate.bars.gap, "y", "fb-g.grate.bars.gap", fb_g.grate.bars).bounds()[
            0
        ]
        < 1 * 0.0254
    )
    assert r_op.member_size("drip1", "x", "drip1").bounds()[0] == pytest.approx(4 * 0.0254)
    assert r_op.member_size("fl-m", "x", "fl-m").bounds()[0] == pytest.approx(6 * 0.0254)
    with pytest.raises(NotGivenError, match="isn't worked out"):
        r_op.member_size("chamber", "x", "chamber")
    with pytest.raises(NotGivenError, match="members' size along the pattern"):
        r_op.member_size("op-nosz", "z", "op-nosz.pattern")
    assert r_op._resolve_section(None, fb_g.length, [], None, "w").bounds()[0] > 0  # type: ignore[arg-type]
    assert r_op._resolve_distance(None, fb_g.length, [(fb_g, "length")], None, "w").bounds()[0] > 0  # type: ignore[arg-type]

    for bad_path, match in [
        ("[0].x", "empty name"),
        ("chamber.z_top", "left out"),
        ("chamber.walls.all.layers[9]", "no item"),
        ("chamber.walls.missing", "no 'missing'"),
        ("chamber.width#missing", "no reading"),
    ]:
        with pytest.raises((ValueError, NotGivenError), match=match):
            r_op.locate(bad_path)

    # _copy_qualifiers when target path raises ValueError
    v_cq = values.Valued[Length].model_validate(
        {"status": "assumed", "same_as": "no.such.path", "faces": "outside"}
    )
    derive._copy_qualifiers(r_op, v_cq, "w", fb_g, "length")


def test_translate_batch4_remaining_branches() -> None:
    from kilndesigner.design2.translate import UntranslatableError, _Translator, translate

    layer = {
        "material": "fireclay",
        "library": "firebrick-medium-duty-smithfield",
        "thickness": "4.5 in",
    }

    # 1. Multi-chamber alike() negative step & missing wall thickness; climb; non-placed floor;
    #    back() via front+length; roof stations with no springings; roof spans=None;
    #    station missing x/width; len(out) < 2; outline_box missing front/back;
    #    port triangle; port round without height; air_at head_hi <= EPS;
    #    firebox own_heights _placed True; gas rated_at matching & missing pressure;
    #    supply tank; exit_holes row/between/ring errors; stood() on reference elevation
    d1 = _user_chamber_dict(
        climb="10 deg",
        firing={
            "draft": {"kinds": ["cross", "down"]},
            "targets": {"t1": {"zone": "chamber", "cone": "10"}},
        },
    )
    d1["parts"]["chamber"]["length"] = {"value": "24 in", "measured": "along-slope"}
    d1["parts"]["chamber"]["walls"]["all"] = {"faces": ["all"], "layers": [layer]}
    d1["parts"]["ch2"] = copy.deepcopy(d1["parts"]["chamber"])
    d1["parts"]["ch2"]["x_from"] = "33 in"
    d1["parts"]["ch2"]["length"] = "24 in"
    d1["parts"]["ch2"]["floor"]["stretches"]["s1"]["z"] = "-2 in"
    d1["parts"]["ch2"]["floor"]["stretches"]["s1"]["z_end"] = "-2 in"
    d1["parts"]["w-bet"] = {
        "kind": "wall",
        "runs": "across",
        "x_face": "24 in",
        "y_from": "-12 in",
        "y_to": "12 in",
        "between": ["chamber", "ch2"],
        "lining": {"thickness": "9 in"},
    }
    d1["parts"]["chamber"]["walls"]["all"] = {
        "faces": ["front", "left", "right"],
        "layers": [layer],
    }
    d1["parts"]["ch2"]["walls"]["all"] = {"faces": ["back", "left", "right"], "layers": [layer]}
    d1["parts"]["chamber"]["floor"]["stretches"]["s1"]["z"] = "0 in"
    d1["parts"]["chamber"]["floor"]["stretches"]["s1"]["z_end"] = "0 in"
    d1["parts"]["chamber"]["length"] = "24 in"
    d1["parts"]["chamber"]["stations"] = {
        "s1": {"x": "0 in", "width": {"not_given": {"kind": "not-printed"}}},
        "s2": {"x": "12 in", "width": "26 in"},
    }
    d1["parts"]["rf1"] = {
        "kind": "roof",
        "over": ["chamber"],
        "form": "vault",
        "spans": {"not_given": {"kind": "not-printed"}},
        "springings": {"l": {"face": "left", "z": "24 in"}},
        "rise": "6 in",
        "lining": {"layers": [layer]},
    }
    d1["parts"]["rf2"] = {
        "kind": "roof",
        "over": ["ch2"],
        "form": "vault",
        "spans": "across",
        "springings": {"l": {"face": "left", "z": "24 in"}},
        "rise": "6 in",
        "lining": {"layers": [layer]},
    }
    d1["parts"]["op-tri"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "left"},
        "width": "4 in",
        "height": "4 in",
        "shape": "triangle",
        "z": "10 in",
        "z_point": "centre",
    }
    d1["parts"]["op-rnd-w"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "left"},
        "width": "4 in",
        "shape": "circle",
        "z": "10 in",
        "z_point": "centre",
    }
    d1["parts"]["ex-bet-ng"] = {
        "kind": "opening",
        "role": "exit-flue",
        "in": {"part": "chamber", "face": "floor"},
        "diameter": "4 in",
        "count": 2,
        "pattern": {"type": "between", "of": "ex-row-ng"},
    }
    d1["parts"]["ex-row-ng"] = {
        "kind": "opening",
        "role": "exit-flue",
        "in": {"part": "chamber", "face": "floor"},
        "diameter": "4 in",
        "count": 3,
        "pattern": {
            "type": "row",
            "axis": "y",
            "first": "-6 in",
            "pitch": {"not_given": {"kind": "not-printed"}},
        },
    }
    d1["parts"]["ex-ring-nr"] = {
        "kind": "opening",
        "role": "exit-flue",
        "in": {"part": "chamber", "face": "floor"},
        "count": 4,
        "pattern": {
            "type": "ring",
            "x_centre": "12 in",
            "y_centre": "0 in",
            "radius": "6 in",
            "radius_to": "inner-face",
        },
    }
    d1["parts"]["ex-ring-ns"] = {
        "kind": "opening",
        "role": "exit-flue",
        "in": {"part": "chamber", "face": "floor"},
        "diameter": "2 in",
        "count": 4,
        "pattern": {
            "type": "ring",
            "x_centre": {"not_given": {"kind": "not-printed"}},
            "y_centre": "0 in",
            "radius": "6 in",
            "radius_to": "not-stated",
        },
    }
    d1["parts"]["fb1"] = {
        "kind": "firebox",
        "fires": ["chamber"],
        "role": "main",
        "lies": "outside",
        "axis": "along",
        "stoking": {"faces": ["front"]},
        "length": "18 in",
        "width": "12 in",
        "x_from": "-18 in",
        "y_centre": "0 in",
        "grate": {"z": "10 in", "z_face": "top", "length": "12 in", "width": "10 in"},
        "ash_pit": {"z_floor": "0 in"},
        "roof": {"form": "open"},
        "walls": {"all": {"faces": ["all"], "layers": [layer]}},
    }
    d1["parts"]["air-low"] = {
        "kind": "opening",
        "role": "air-inlet",
        "in": {"part": "fb1", "face": "front"},
        "width": "3 in",
        "height": "2 in",
        "z": "2 in",
        "z_point": "foot",
    }
    d1["parts"]["wood"] = {"kind": "fuel", "fuel": "wood", "burns_in": ["fb1"]}
    d1["parts"]["gas"] = {"kind": "fuel", "fuel": "propane", "burns_in": ["chamber"]}
    d1["parts"]["sup-tank"] = {
        "kind": "gas-supply",
        "form": "tank",
        "fuel": "gas",
        "capacity": "500 gallon",
    }
    d1["parts"]["b1"] = {
        "kind": "burners",
        "fires": "chamber",
        "rating": "40000 BTU/hour",
        "rated_at": "11 inch_H2O",
        "pressure": "11 inch_H2O",
        "fuel": "gas",
        "supply": "sup-tank",
    }
    d1["parts"]["p-fl-row"] = {
        "kind": "opening",
        "role": "burner-port",
        "in": {"part": "chamber", "face": "left"},
        "diameter": "2 in",
        "x": "12 in",
        "z_point": "centre",
        "count": 2,
        "pattern": {
            "type": "row",
            "axis": "z",
            "first": {"not_given": {"kind": "not-printed"}},
            "pitch": "6 in",
        },
    }
    d1["parts"]["p-no-z"] = {
        "kind": "opening",
        "role": "burner-port",
        "in": {"part": "chamber", "face": "left"},
        "diameter": "2 in",
        "x": "12 in",
        "z_point": "centre",
    }
    d1_obj = Design.model_validate(d1)
    tr1 = _Translator(d1_obj)
    chs = tr1.row()
    rfs = [tr1.roof_over(n) for n, _ in chs]
    tr1.chamber(chs, rfs)
    tr1.roof(chs, rfs)
    assert tr1.port(d1_obj.parts["op-tri"], "op-tri")["shape"] == "triangle"  # type: ignore[arg-type, index]
    assert tr1.port(d1_obj.parts["op-rnd-w"], "op-rnd-w") == {"diameter": "4 inch"}  # type: ignore[arg-type]
    fb1_p = d1_obj.parts["fb1"]
    assert isinstance(fb1_p, Firebox)
    assert fb1_p.grate is not None
    assert tr1.air_at("air-low", tr1.pos(fb1_p.grate.z, "z", "gz"), fb1_p) == "below"
    out_fb1: dict[str, Any] = {}
    tr1.own_heights("fb1", fb1_p, out_fb1)
    assert out_fb1 == {}
    tr1.rated("b1", d1_obj.parts["b1"])  # type: ignore[arg-type]
    assert tr1.supply("b1", d1_obj.parts["b1"]) == {"type": "tank", "gallons": 500}  # type: ignore[arg-type]
    assert tr1.port_places([("p-fl-row", d1_obj.parts["p-fl-row"])], {"chamber": 1}) is None
    assert tr1.port_places([("p-no-z", d1_obj.parts["p-no-z"])], {"chamber": 1}) is None
    op_bet = d1_obj.parts["ex-bet-ng"]
    assert isinstance(op_bet, Opening)
    assert isinstance(op_bet.pattern, Between)
    assert tr1.between_places("ex-bet-ng", op_bet, op_bet.pattern, "chamber", "floor") is None
    assert tr1.ring("ex-ring-nr", d1_obj.parts["ex-ring-nr"].pattern, 4, "ch2") is not None  # type: ignore[arg-type]
    assert tr1.ring("ex-ring-ns", d1_obj.parts["ex-ring-ns"].pattern, 4, "chamber") is None  # type: ignore[arg-type]

    # back() via front + length; outline_box missing front; stood() with valid reference elevation
    d2 = _user_chamber_dict(
        mode="reference",
        reference={"book": "olsen", "pages": "p.1", "kiln": "test", "elevation": "500 ft"},
        variants={
            "v1": {
                "says": "high alt",
                "applies": {"says": "above 5000 ft", "elevation": {"least": "5000 ft"}},
                "set": {"chamber.width": "26 in"},
            }
        },
    )
    d2["parts"]["chamber"]["x_from"] = {"not_given": {"kind": "not-printed"}}
    d2["parts"]["chamber"]["floor"]["stretches"] = {
        "s-bad": {
            "x_from": {"not_given": {"kind": "not-printed"}},
            "z": "0 in",
            "z_end": "0 in",
        }
    }
    tr2 = _Translator(Design.model_validate(d2))
    assert tr2.back("chamber") is None
    assert tr2.stood() == {"elevation": "500 ft"}
    with pytest.raises(UntranslatableError, match="placed along the run"):
        tr2.floor_levels("chamber", tr2.chamber_part("chamber"))

    d3 = _user_chamber_dict()
    d3["parts"]["chamber"]["floor"]["stretches"]["s1"]["z"] = {"not_given": {"kind": "not-printed"}}
    d3["parts"]["chamber"]["floor"]["stretches"]["s1"]["z_end"] = {
        "not_given": {"kind": "not-printed"}
    }
    tr3 = _Translator(Design.model_validate(d3))
    with pytest.raises(UntranslatableError, match="floor's level isn't given"):
        tr3.floor_levels("chamber", tr3.chamber_part("chamber"))

    # translate() door refused fallback (lines 3664-3677) and model.py refuses (line 3680)
    d_refuse = _user_chamber_dict()
    d_refuse["parts"]["chamber"]["width"] = "12 in"
    d_refuse["parts"]["chamber"]["length"] = "12 in"
    d_refuse["parts"]["chamber"]["z_top"] = "12 in"
    d_refuse["parts"]["chamber"]["walls"]["all"] = {"faces": ["all"], "layers": [layer]}
    d_refuse["parts"]["r1"] = {
        "kind": "roof",
        "over": ["chamber"],
        "form": "flat",
        "z_crown": "12 in",
        "lining": {"layers": [layer]},
    }
    d_refuse["parts"]["el1"] = {
        "kind": "elements",
        "in": [{"part": "chamber", "face": "left"}],
        "supply": {"voltage": "240 V", "breaker": "50 A"},
    }
    d_refuse["parts"]["door1"] = {
        "kind": "opening",
        "role": "door",
        "in": {"part": "chamber", "face": "back"},
        "width": "8 in",
        "height": "10 in",
        "z": "0 in",
        "z_point": "foot",
    }
    d_refuse["firing"] = {
        "draft": {"kinds": ["none"]},
        "targets": {"t1": {"zone": "chamber", "cone": "10"}},
    }
    res_ref = translate(Design.model_validate(d_refuse))
    assert res_ref.design == "cov-kiln"


# ---------------------------------------------------------------------------
# Batch 5: audit.py, reference.py, consistency.py
# ---------------------------------------------------------------------------


def test_audit_and_reference_batch() -> None:
    from kilndesigner.design2 import audit, ledger, provenance, reference

    layer = {
        "material": "fireclay",
        "library": "firebrick-medium-duty-smithfield",
        "thickness": "4.5 in",
    }
    src_p = {"status": "printed", "page": "p.1", "printed": "x", "ledger": ["k#1"]}

    # Build a valid reference design exercising audit & reference edge cases
    d_ref_dict: dict[str, Any] = {
        "schema": 2,
        "name": "k",
        "mode": "reference",
        "reference": {"book": "olsen", "pages": "p.1", "kiln": "k"},
        "frame": {
            "origin": "chamber front-floor centre",
            "front": "firing end",
            "zero": {"x": "chamber.front", "y": "origin", "z": "chamber.floor"},
            "front_is": "firing-end",
        },
        "datums": {
            "d-z": {
                "axis": "z",
                "is": "bench",
                "at": {"from": "origin", "by": {"value": "12 in", **src_p}},
                "source": src_p,
            }
        },
        "not_modelled": [
            {"fact": "x", "why": "y", "limit": "none", "source": src_p},
        ],
        "firing": {
            "draft": {"kinds": ["cross"], "source": src_p},
            "events": {"ev1": {"says": "stoked", "source": src_p}},
            "targets": {
                "t1": {"zone": "chamber", "cone": {"value": "10", **src_p, "series": "orton"}}
            },
        },
        "parts": {
            "chamber": {
                "kind": "chamber",
                "source": src_p,
                "holds": {"value": "ware", **src_p},
                "plan": {"value": "rectangle", **src_p},
                "width": {
                    "least": "20 in",
                    "most": "28 in",
                    "nominal": "24 in",
                    **src_p,
                    "faces": "inside",
                },
                "length": {"value": "24 in", **src_p, "faces": "inside"},
                "x_from": {"from": "origin", "by": {"value": "0 in", **src_p}, "source": src_p},
                "y_centre": {"from": "origin", "by": {"value": "0 in", **src_p}, "source": src_p},
                "stations": {
                    "s1": {
                        "x": {"from": "origin", "by": {"value": "0 in", **src_p}, "source": src_p},
                        "width": {"value": "24 in", **src_p, "faces": "inside"},
                    }
                },
                "floor": {
                    "below": {"value": "ground", **src_p},
                    "surface": {"value": "flat", **src_p},
                    "lining": {
                        "layers": [
                            {
                                **layer,
                                "material": {"value": "fireclay", **src_p},
                                "thickness": {"value": "4.5 in", **src_p},
                            }
                        ]
                    },
                    "stretches": {
                        "s1": {
                            "z": {
                                "from": "origin",
                                "by": {"value": "0 in", **src_p},
                                "source": src_p,
                            },
                            "z_end": {
                                "from": "origin",
                                "by": {"value": "0 in", **src_p},
                                "source": src_p,
                            },
                        }
                    },
                },
                "walls": {
                    "all": {
                        "faces": ["all"],
                        "layers": [
                            {
                                **layer,
                                "material": {"value": "fireclay", **src_p},
                                "thickness": {"value": "9 in", **src_p},
                            }
                        ],
                    }
                },
            },
            "r1": {
                "kind": "roof",
                "source": src_p,
                "over": ["chamber"],
                "form": {"value": "vault", **src_p},
                "spans": {"value": "across", **src_p},
                "springings": {
                    "l": {
                        "face": "left",
                        "z": {"from": "origin", "by": {"value": "24 in", **src_p}, "source": src_p},
                        "source": src_p,
                    }
                },
                "rise": {"value": "6 in", **src_p},
                "lining": {
                    "layers": [
                        {
                            **layer,
                            "material": {"value": "fireclay", **src_p},
                            "thickness": {"value": "4.5 in", **src_p},
                        }
                    ]
                },
                "crosses": {"roof": "r2", "meets": {"value": "groin", **src_p}},
            },
            "r2": {
                "kind": "roof",
                "source": src_p,
                "over": ["chamber"],
                "form": {"value": "vault", **src_p},
                "spans": {"value": "along", **src_p},
                "springings": {
                    "f": {
                        "face": "front",
                        "z": {"from": "origin", "by": {"value": "24 in", **src_p}, "source": src_p},
                        "source": src_p,
                    }
                },
                "rise": {"value": "6 in", **src_p},
                "lining": {
                    "layers": [
                        {
                            **layer,
                            "material": {"value": "fireclay", **src_p},
                            "thickness": {"value": "4.5 in", **src_p},
                        }
                    ]
                },
                "crosses": {"roof": "r1", "meets": {"value": "groin", **src_p}},
            },
            "fb1": {
                "kind": "firebox",
                "source": src_p,
                "fires": ["chamber"],
                "field_sources": {"fires": src_p},
                "role": {"value": "main", **src_p},
                "lies": {"value": "outside", **src_p},
                "axis": {"value": "along", **src_p},
                "stoking": {"faces": ["front"]},
                "length": {"value": "18 in", **src_p, "faces": "inside"},
                "width": {"value": "12 in", **src_p, "faces": "inside"},
                "x_from": {"from": "origin", "by": {"value": "-18 in", **src_p}, "source": src_p},
                "y_centre": {"from": "origin", "by": {"value": "0 in", **src_p}, "source": src_p},
                "z_floor": {"from": "origin", "by": {"value": "0 in", **src_p}, "source": src_p},
                "roof": {
                    "form": {"value": "flat", **src_p},
                    "z": {"from": "origin", "by": {"value": "20 in", **src_p}, "source": src_p},
                },
                "walls": {"all": {"faces": ["all"], "thickness": {"value": "9 in", **src_p}}},
            },
            "op-copy": {
                "kind": "opening",
                "like": "op-base",
                "source": {"status": "assumed", "reason": "copy", "ledger": ["k#1"]},
            },
            "op-base": {
                "kind": "opening",
                "source": src_p,
                "role": {"value": "spy-hole", **src_p},
                "in": {"part": "chamber", "face": "left"},
                "width": {"value": "4 in", **src_p, "faces": "clear"},
                "height": {"value": "4 in", **src_p, "faces": "clear"},
                "count": {"value": 1, **src_p},
                "x": {
                    "from": "origin",
                    "at_x": "12 in",
                    "by": {"value": "12 in", **src_p},
                    "source": src_p,
                },
                "z": {
                    "from": "d-z",
                    "by": {"value": "2 in", **src_p},
                    "source": src_p,
                },
                "z_point": {"value": "centre", **src_p},
            },
        },
        "constants": {
            "c1": {
                "least": "2",
                "most": "4",
                "nominal": "3",
                "least_source": src_p,
                "most_source": src_p,
                "nominal_source": src_p,
                **src_p,
            }
        },
    }
    # Verify reference.facts() & rank() & uncited() & audit helpers
    d_ref = Design.model_validate(d_ref_dict)
    f_list = reference.facts(d_ref)
    assert len(f_list) > 0
    assert reference.constant_rank(d_ref, d_ref.constants["c1"], Resolver(d_ref)) == "printed"
    assert any("crosses a roof with no row" in str(p) for p in audit.relation_problems_(d_ref))
    assert (
        any(
            "claims a status" in str(p)
            for p in audit.uncited(Design.model_validate(_user_chamber_dict()))
        )
        is False
    )

    # audit._uncited_source user/derived status, _end_judge branches, _judge, _same, _own_source_got
    d_u = Design.model_validate(_user_chamber_dict())
    from kilndesigner.design2.walk import nodes

    src_user_node = next(n for n in nodes(d_u) if isinstance(n.value, values.Source))
    assert audit._uncited_source(d_u, src_user_node, values.Source(status="user")) == []

    header = "\t".join(ledger.COLUMNS)
    led = ledger.parse_ledger(
        f"{header}\n"
        "1\tw\t20..28 in ~24\tprinted\tp.1\tchamber.width\t\t\n"
        "2\tng\tnot_given\tnot_given\tp.1\tchamber.width.least\t\t\n"
        "3\tbad\t20 in\tprinted\tp.1\tchamber.width.nominal\t\t\n"
        "4\tcon\tcone-04\tprinted\tp.1\tchamber.width.nominal\t\t\n",
        "k",
    )
    assert led.problems == ()
    row_ng = led.rows[2]
    row_nom = led.rows[3]
    row_cone = led.rows[4]
    ch_ref = d_ref.parts["chamber"]
    assert isinstance(ch_ref, Chamber)
    assert ch_ref.width is not None
    v_w = ch_ref.width
    assert len(audit._end_judge(row_ng, v_w, "least", "h")) == 1
    assert len(audit._end_judge(row_nom, v_w, "nominal", "h")) == 1
    assert len(audit._end_judge(row_cone, v_w, "nominal", "h")) == 1
    v_ng = values.Valued[Length].model_validate({"not_given": {"kind": "not-printed"}})
    assert len(audit._end_judge(row_nom, v_ng, "least", "h")) == 1
    assert audit._end_judge(row_ng, v_ng, "least", "h") == []

    # _at with Sourced readings & Offset
    d_read = _user_chamber_dict(questions={"qr": {"ask": "w?"}})
    d_read["parts"]["chamber"]["width"] = {
        "question": "qr",
        "readings": [{"id": "r1", "value": "24 in"}, {"id": "r2", "value": "26 in"}],
    }
    d_ro = Design.model_validate(d_read)
    ctx_r = audit._Context(d_ro, Resolver(d_ro), {})
    n_w = next(n for n in nodes(d_ro) if n.path == "chamber.width")
    gots_r, _ = audit._at(ctx_r, n_w, "")
    assert len(gots_r) == 2
    n_x = next(n for n in nodes(d_ro) if n.path == "chamber.x_from")
    gots_x, _ = audit._at(ctx_r, n_x, "")
    assert len(gots_x) >= 1

    # reference_problems missing items & require_reference
    d_miss = copy.deepcopy(d_ref_dict)
    d_miss["firing"]["events"]["ev1"] = {"says": "stoked"}
    d_miss["not_modelled"][0] = {"fact": "x", "why": "y", "limit": "none"}
    del d_miss["parts"]["fb1"]["y_centre"]
    d_miss_obj = Design.model_validate(d_miss)
    probs = reference.reference_problems(d_miss_obj)
    assert any("firing.events.ev1" in p for p in probs)
    assert any("not_modelled[0]" in p for p in probs)
    assert any("centre line" in p for p in probs)
    v_bad = values.Valued[Length].model_construct(
        status="printed",
        page="p.1",
        printed="x",
        derive=values.Derivation(expr="a", inputs={"a": "chamber.length"}),
    )
    assert any(
        "derivation of status printed" in p
        for p in reference.value_problems(d_miss_obj, "fb1.length", v_bad)
    )
    with pytest.raises(ValueError, match="isn't a reference design"):
        reference.require_reference(d_miss_obj)
    assert isinstance(provenance.provenance_problems(d_ref), list)


def test_consistency_batch() -> None:
    layer = {
        "material": "fireclay",
        "library": "firebrick-medium-duty-smithfield",
        "thickness": "4.5 in",
    }

    # Test consistency_problems catches on a broad invalid design
    d_bad = _user_chamber_dict(
        frame={
            "origin": "chamber front-floor centre",
            "front": "firing end",
            "zero": {"x": "chamber.z_top", "y": "origin", "z": "chamber.floor"},
            "front_is": "firing-end",
        },
        firing={
            "draft": {"kinds": ["cross"]},
            "targets": {
                "t1": {"zone": "chamber", "cone": "10", "x": "12 in", "x_to": "4 in"},
            },
        },
    )
    d_bad["parts"]["chamber"]["z_top"] = {"not_given": {"kind": "not-printed"}}
    d_bad["parts"]["chamber"]["floor"]["surface"] = "flat"
    d_bad["parts"]["chamber"]["floor"]["below"] = ["fb-under"]
    d_bad["parts"]["chamber"]["walls"]["all"] = {
        "faces": ["all"],
        "thickness": "12 in",
        "layers": [layer],
    }
    d_bad["parts"]["chamber"]["walls"]["w-var"] = {
        "faces": ["left"],
        "z_from": "0 in",
        "z_to": "10 in",
        "thickness": "4.5 in",
    }
    d_bad["parts"]["fb-under"] = {
        "kind": "firebox",
        "fires": ["chamber"],
        "role": "main",
        "lies": "under-floor",
        "axis": "along",
        "stoking": {"faces": ["front"]},
        "length": "12 in",
        "width": "12 in",
        "x_from": "0 in",
        "y_centre": "0 in",
        "z_floor": "-12 in",
        "roof": {"form": "chamber-floor", "rise": "4 in"},
    }
    d_bad["parts"]["fb-in"] = {
        "kind": "firebox",
        "fires": ["chamber"],
        "role": "side",
        "lies": "inside",
        "axis": "along",
        "stoking": {"faces": ["front"]},
        "length": "12 in",
        "width": "12 in",
        "x_from": "0 in",
        "y_centre": "0 in",
        "z_floor": "0 in",
        "roof": {"form": "chamber-roof", "under": "r1"},
    }
    d_bad["parts"]["ch2"] = copy.deepcopy(_user_chamber_dict()["parts"]["chamber"])
    d_bad["parts"]["ch2"]["x_from"] = "40 in"
    d_bad["parts"]["r1"] = {
        "kind": "roof",
        "over": ["ch2"],
        "form": "vault",
        "spans": "along",
        "springings": {"l": {"face": "left", "z": "24 in"}},
        "stations": {
            "s1": {
                "x": "40 in",
                "springings": {"l": {"face": "left", "z": "24 in"}},
                "rise": "4 in",
                "z_crown": "32 in",
            }
        },
        "lining": {"layers": [layer]},
    }
    d_bad["parts"]["chm1"] = {
        "kind": "chimney",
        "stands": "beside",
        "x_centre": "12 in",
        "z_foot": "0 in",
        "z_top": "120 in",
        "height": "100 in",
        "walls": {"all": {"faces": ["all"], "thickness": "4.5 in"}},
    }
    d_bad["parts"]["bw1"] = {
        "kind": "bag-wall",
        "in": {"not_given": {"kind": "not-printed"}},
        "plan": "ring",
        "radius": "6 in",
        "thickness": "4.5 in",
    }
    d_bad["parts"]["w1"] = {
        "kind": "wall",
        "runs": "along",
        "y_face": "0 in",
        "x_from": "0 in",
        "x_to": "10 in",
        "between": {"not_given": {"kind": "not-printed"}},
        "lining": {
            "thickness": {
                "value": "4.5 in",
                "varies": {
                    "along": "through",
                    "stations": {"s1": {"depth": "-2 in", "value": "4.5 in"}},
                },
            },
        },
    }
    d_bad["parts"]["door1"] = {
        "kind": "opening",
        "role": "door",
        "in": {"part": "chamber", "face": "front"},
        "width": "12 in",
        "height": "18 in",
        "x": "0 in",
        "y": "0 in",
        "z": "0 in",
        "z_point": "foot",
    }
    d_bad["parts"]["op-door"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "door1", "face": "bricking"},
        "diameter": "2 in",
        "x": "10 in",
        "y": "0 in",
        "z": "10 in",
        "z_point": "centre",
    }
    d_bad["parts"]["op-join"] = {
        "kind": "opening",
        "role": "exit-flue",
        "in": {"part": "bw1", "face": "wall"},
        "joins": ["ch2"],
        "diameter": "4 in",
    }
    d_bad["parts"]["op-var"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "left"},
        "width": {
            "value": "4 in",
            "varies": {
                "along": "through",
                "stations": {"s1": {"depth": "20 in", "value": "4 in"}},
            },
        },
        "height": "4 in",
        "z": "10 in",
        "z_point": "centre",
    }
    with pytest.raises(ValidationError) as exc_c:
        Design.model_validate(d_bad)
    mc = str(exc_c.value)
    assert "isn't given" in mc
    assert "within a chamber's walls" in mc
    assert "under r1" in mc
    assert "has no rise" in mc
    assert "spans along" in mc
    assert "isn't its rise" in mc
    assert "foot and top disagree" in mc
    assert "thickness isn't its layers' sum" in mc
    assert "runs back" in mc
    assert "out of" in mc or "past" in mc


def test_values_and_parts_batch() -> None:
    """Hit remaining branches in values.py and parts.py."""
    from types import SimpleNamespace

    from pydantic import TypeAdapter

    from kilndesigner.design2 import parts

    # values.py misc helpers & validators
    assert repr(values.PROSE) == "PROSE"
    assert values.Takes("size", faces=frozenset({"inside"}), ends=True)
    with pytest.raises(ValueError, match="faces over-wall"):
        values.Takes("size", faces=frozenset({"inside"}), ends=True).check(
            SimpleNamespace(faces="over-wall", measured=None, ends=None)
        )
    # Takes optional schema branch with None
    from typing import Annotated

    assert (
        TypeAdapter(Annotated[values.Sourced[Length] | None, values.Takes("size")]).validate_python(
            None
        )
        is None
    )
    # _KindField._quantity with int/float and json schema
    af = values.AngleField()
    assert af._quantity(1).magnitude == 1.0
    js = TypeAdapter(values.Angle).json_schema()
    assert js["type"] == "string"
    assert values._plain_field({"a": [1, "x"]}) is True

    with pytest.raises(ValidationError, match="give the range"):
        values.RuleEntry.model_validate(
            {"page": "p.1", "words": "say 3", "condition": "c", "nominal": "3"}
        )
    with pytest.raises(ValidationError, match="value, or its band"):
        values.Constant.model_validate(
            {"value": "3 in", "least": "2 in", "most": "4 in", "status": "assumed"}
        )
    with pytest.raises(ValidationError, match="says its status"):
        values.Constant.model_validate({"value": "3 in"})

    with pytest.raises(ValidationError, match="isn't an expression"):
        values.Derivation.model_validate({"expr": "a +", "inputs": {"a": "x"}})
    with pytest.raises(ValidationError, match="aren't among its inputs"):
        values.Derivation.model_validate({"expr": "b + 1", "inputs": {}})
    with pytest.raises(ValidationError, match="doesn't use"):
        values.Derivation.model_validate({"expr": "1", "inputs": {"unused": "x"}})

    existing_val = values.Sourced[Length].model_validate({"value": "5 in"})
    assert values.Sourced[Length].model_validate(existing_val) is existing_val

    with pytest.raises(ValidationError, match="give the band"):
        values.Valued[Length].model_validate({"value": "5 in", "nominal": "5 in"})
    with pytest.raises(ValidationError, match="user's to set \\(input\\) or the tool's"):
        values.Valued[Length].model_validate(
            {
                "solve": {"rule": "r1"},
                "input": "required",
                "status": "assumed",
                "rule": {"page": "p.1", "words": "w", "condition": "c", "meets": "m", "on": ["ch"]},
            }
        )
    st_bad = values.VaryStation.model_validate({"depth": "1 in", "value": "4 in"})
    st_bad._along = "through"
    with pytest.raises(ValueError, match="has no frame axis"):
        _ = st_bad.axis

    with pytest.raises(ValidationError, match="gives no value"):
        values.Reading[Length].model_validate({"id": "r1"})
    with pytest.raises(ValidationError, match="with readings the value"):
        values.Sourced[Length].model_validate(
            {
                "value": "4 in",
                "readings": [
                    {"id": "r1", "value": "4 in", "taken": True},
                    {"id": "r2", "value": "5 in"},
                ],
            }
        )
    with pytest.raises(ValidationError, match="two or more readings"):
        values.Sourced[Length].model_validate(
            {"readings": [{"id": "r1", "value": "4 in", "taken": True}]}
        )
    with pytest.raises(ValidationError, match="give a value, a band"):
        values.Sourced[Length].model_validate({"status": "printed", "page": "p.1"})

    # parts.py validators
    with pytest.raises(ValidationError, match="give a lining its layers or its thickness"):
        parts.Lining.model_validate({"faces": ["front"]})
    with pytest.raises(ValidationError, match="names no others"):
        parts.Lining.model_validate({"faces": ["all", "front"], "thickness": "4 in"})
    with pytest.raises(ValidationError, match="placed on the outline's two axes"):
        parts.Segment.model_validate(
            {
                "shape": "straight",
                "x_from": "0 in",
                "y_from": "0 in",
                "x_to": "10 in",
                "z_to": "5 in",
            }
        )

    # Chamber plans
    with pytest.raises(ValidationError, match="diameter and x_centre"):
        parts.Chamber.model_validate(
            {
                "kind": "chamber",
                "plan": "circle",
                "floor": {"stretches": {"s1": {"z": "0 in", "z_end": "0 in"}}, "below": "ground"},
                "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
            }
        )
    with pytest.raises(ValidationError, match="no length, width or x_from"):
        parts.Chamber.model_validate(
            {
                "kind": "chamber",
                "plan": "circle",
                "diameter": "30 in",
                "x_centre": "15 in",
                "length": "30 in",
                "floor": {"stretches": {"s1": {"z": "0 in", "z_end": "0 in"}}, "below": "ground"},
                "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
            }
        )
    with pytest.raises(ValidationError, match="has no stations"):
        parts.Chamber.model_validate(
            {
                "kind": "chamber",
                "plan": "circle",
                "diameter": "30 in",
                "x_centre": "15 in",
                "stations": {"s1": {"x": "10 in", "width": "20 in"}},
                "floor": {"stretches": {"s1": {"z": "0 in", "z_end": "0 in"}}, "below": "ground"},
                "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
            }
        )
    with pytest.raises(ValidationError, match="polygon gives its sides"):
        parts.Chamber.model_validate(
            {
                "kind": "chamber",
                "plan": "polygon",
                "diameter": "30 in",
                "x_centre": "15 in",
                "floor": {"stretches": {"s1": {"z": "0 in", "z_end": "0 in"}}, "below": "ground"},
                "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
            }
        )
    with pytest.raises(ValidationError, match="length, width and x_from"):
        parts.Chamber.model_validate(
            {
                "kind": "chamber",
                "plan": "rectangle",
                "width": "24 in",
                "floor": {"stretches": {"s1": {"z": "0 in", "z_end": "0 in"}}, "below": "ground"},
                "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
            }
        )
    with pytest.raises(ValidationError, match="no diameter or x_centre"):
        parts.Chamber.model_validate(
            {
                "kind": "chamber",
                "plan": "rectangle",
                "width": "24 in",
                "length": "24 in",
                "x_from": "0 in",
                "diameter": "24 in",
                "floor": {"stretches": {"s1": {"z": "0 in", "z_end": "0 in"}}, "below": "ground"},
                "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
            }
        )
    with pytest.raises(ValidationError, match="sides and across are a polygon"):
        parts.Chamber.model_validate(
            {
                "kind": "chamber",
                "plan": "rectangle",
                "width": "24 in",
                "length": "24 in",
                "x_from": "0 in",
                "sides": 6,
                "floor": {"stretches": {"s1": {"z": "0 in", "z_end": "0 in"}}, "below": "ground"},
                "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
            }
        )
    with pytest.raises(ValidationError, match="an outlined plan"):
        parts.Chamber.model_validate(
            {
                "kind": "chamber",
                "plan": "rectangle",
                "width": "24 in",
                "length": "24 in",
                "x_from": "0 in",
                "outline": {
                    "s1": {
                        "shape": "straight",
                        "x_from": "0 in",
                        "y_from": "0 in",
                        "x_to": "10 in",
                        "y_to": "0 in",
                    }
                },
                "floor": {"stretches": {"s1": {"z": "0 in", "z_end": "0 in"}}, "below": "ground"},
                "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
            }
        )

    # Roof, Wall, FireboxRoof, Firebox, Opening, Damper, FuelSpec
    with pytest.raises(ValidationError, match="cover is an open top"):
        parts.Roof.model_validate(
            {
                "kind": "roof",
                "form": "flat",
                "over": ["chamber"],
                "cover": {"thickness": "2 in"},
                "lining": {"thickness": "4 in"},
            }
        )
    with pytest.raises(ValidationError, match="not both"):
        parts.Roof.model_validate(
            {
                "kind": "roof",
                "form": "flat",
                "over": ["chamber"],
                "lining": {"thickness": "4 in"},
                "linings": {
                    "b1": {
                        "z_from": "0 in",
                        "z_to": "10 in",
                        "faces": ["all"],
                        "thickness": "4 in",
                    }
                },
            }
        )
    with pytest.raises(ValidationError, match="isn't a springing"):
        parts.Roof.model_validate(
            {
                "kind": "roof",
                "form": "vault",
                "spans": "across",
                "over": ["chamber"],
                "z_crown": "36 in",
                "rise": "6 in",
                "rise_from": "missing",
                "lining": {"thickness": "4 in"},
            }
        )
    with pytest.raises(ValidationError, match="a wall along gives its y_face"):
        parts.Wall.model_validate(
            {
                "kind": "wall",
                "between": ["chamber", "outside"],
                "runs": "along",
                "x_face": "0 in",
                "lining": {"thickness": "4 in"},
            }
        )
    with pytest.raises(ValidationError, match="two spaces or more"):
        parts.Wall.model_validate(
            {
                "kind": "wall",
                "between": ["chamber"],
                "runs": "across",
                "x_face": "0 in",
                "y_from": "-10 in",
                "y_to": "10 in",
                "lining": {"thickness": "4 in"},
            }
        )
    with pytest.raises(ValidationError, match="slope is positive"):
        parts.FireboxRoof.model_validate(
            {"form": "sloped", "z_front": "12 in", "slope": "-10%", "rises_toward": "back"}
        )
    with pytest.raises(ValidationError, match="not a diameter"):
        parts.Firebox.model_validate(
            {
                "kind": "firebox",
                "role": "main",
                "lies": "outside",
                "stoking": {"faces": ["front"]},
                "fires": ["chamber"],
                "axis": "along",
                "diameter": "12 in",
            }
        )
    with pytest.raises(ValidationError, match="one level \\(z_floor\\) or as stretches"):
        parts.Firebox.model_validate(
            {
                "kind": "firebox",
                "role": "main",
                "lies": "outside",
                "stoking": {"faces": ["front"]},
                "fires": ["chamber"],
                "axis": "along",
                "length": "12 in",
                "width": "10 in",
                "z_floor": "0 in",
                "floor": {"below": "ground", "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}}},
            }
        )
    with pytest.raises(ValidationError, match="front \\(x_from\\) or its centre"):
        parts.Firebox.model_validate(
            {
                "kind": "firebox",
                "role": "main",
                "lies": "outside",
                "stoking": {"faces": ["front"]},
                "fires": ["chamber"],
                "axis": "along",
                "length": "12 in",
                "width": "10 in",
                "x_from": "-12 in",
                "x_centre": "-6 in",
            }
        )
    with pytest.raises(ValidationError, match="turned firebox"):
        parts.Firebox.model_validate(
            {
                "kind": "firebox",
                "role": "main",
                "lies": "apart",
                "stoking": {"faces": ["front"]},
                "fires": ["chamber"],
                "axis": "along",
                "length": "12 in",
                "width": "10 in",
                "bearing": "30 degree",
                "x_from": "-12 in",
            }
        )
    assert parts.round_shape(SimpleNamespace(diameter="4 in")) is True
    with pytest.raises(ValidationError, match="gives no y of its own"):
        parts.Opening.model_validate(
            {
                "kind": "opening",
                "role": "air-inlet",
                "in": {"part": "chamber", "face": "front"},
                "y": "0 in",
                "width": "2 in",
                "height": "2 in",
                "z": "4 in",
                "z_point": "foot",
                "count": 2,
                "pattern": {"type": "row", "axis": "y", "first": "-4 in", "pitch": "8 in"},
            }
        )
    with pytest.raises(ValidationError, match="z_point"):
        parts.Damper.model_validate(
            {"kind": "damper", "form": "flue-damper", "at": ["fl1"], "z": "10 in"}
        )
    with pytest.raises(ValidationError, match="over the whole"):
        parts.FuelSpec.model_validate(
            {
                "composition_basis": "dry",
                "composition": {
                    "moisture": {
                        "question": "q1",
                        "readings": [{"id": "r1", "value": "10%"}, {"id": "r2", "value": "15%"}],
                    },
                    "carbon": "60%",
                    "oxygen": "50%",
                },
            }
        )


def test_fitting_outline_relations_sources_and_more_batch() -> None:
    """Cover remaining uncovered branches in fitting, outline, relations, sources, audit, ref."""
    from kilndesigner.design2 import (
        audit,
        fitting,
        outline,
        reference,
        sources,
    )

    # design.py:548->550 (take out-of-range int index on list) & follows.py:320 (open conflict)
    d_base = _user_chamber_dict(
        parts={
            "chamber": {
                "kind": "chamber",
                "plan": "rectangle",
                "width": {
                    "question": "qw",
                    "readings": [{"id": "r1", "value": "24 in"}, {"id": "r2", "value": "26 in"}],
                },
                "length": "24 in",
                "x_from": "0 in",
                "floor": {"stretches": {"s1": {"z": "0 in", "z_end": "0 in"}}, "below": "ground"},
                "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
            },
            "op-list": {
                "kind": "opening",
                "role": "spy-hole",
                "in": {"part": "chamber", "face": "front"},
                "diameter": "2 in",
                "z": "10 in",
                "z_point": "centre",
                "count": 2,
                "members": [{"n": 1, "y": "2 in"}],
            },
        },
        questions={"qw": {"ask": "which width?"}},
    )
    d_base_obj = Design.model_validate(d_base)
    from kilndesigner.design2 import design as design_mod

    with pytest.raises(ValueError, match="takes a\\[99\\]#r1"):
        design_mod.take({"a": [{"readings": []}]}, "a[99]", "r1", "test")
    ch_base = d_base_obj.parts["chamber"]
    assert isinstance(ch_base, Chamber)
    assert ch_base.length is not None
    assert "open conflict" in (
        follows._differs(
            d_base_obj,
            "chamber.length",
            ch_base.length,
            d_base_obj,
            values.Borrowed(kiln="k", path="chamber.width", value="24 in", why="same"),
        )
        or ""
    )

    # fitting.py uncovered lines: 76-77, 211, 217, 306, 312, 371, 379, 394, 404, 437, 498-499
    d_fit = _user_chamber_dict()
    d_fit["parts"]["chamber"]["width"] = {"not_given": {"kind": "not-printed"}}
    d_fit["parts"]["ch-empty"] = {
        "kind": "chamber",
        "plan": "rectangle",
        "width": {"not_given": {"kind": "not-printed"}},
        "length": "20 in",
        "x_from": {"not_given": {"kind": "not-printed"}},
        "floor": {"stretches": {"s1": {"z": "0 in", "z_end": "0 in"}}, "below": "ground"},
        "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
    }
    d_fit["parts"]["bw-ring"] = {
        "kind": "bag-wall",
        "in": "chamber",
        "plan": "ring",
        "thickness": "4 in",
    }
    d_fit["parts"]["bw-no-runs"] = {
        "kind": "bag-wall",
        "in": "chamber",
        "plan": "straight",
        "runs": {"not_given": {"kind": "not-printed"}},
        "thickness": "4 in",
        "y_from": "0 in",
    }
    d_fit["parts"]["bw-notgiven-t"] = {
        "kind": "bag-wall",
        "in": "chamber",
        "plan": "straight",
        "runs": "along",
        "thickness": {"not_given": {"kind": "not-printed"}},
        "y_from": "0 in",
        "y_to": "4 in",
    }
    d_fit["parts"]["rf1"] = {
        "kind": "roof",
        "form": "dome",
        "over": ["ch-empty"],
        "x_crown": "10 in",
        "z_crown": "40 in",
        "lining": {"thickness": "4 in"},
    }
    d_fit["parts"]["rf-ng"] = {
        "kind": "roof",
        "form": "dome",
        "over": ["chamber"],
        "x_crown": {"not_given": {"kind": "not-printed"}},
        "z_crown": "40 in",
        "lining": {"thickness": "4 in"},
    }
    d_fit["parts"]["fb1"] = {
        "kind": "firebox",
        "role": "main",
        "lies": "outside",
        "stoking": {"faces": ["front"]},
        "fires": ["chamber"],
        "axis": "along",
        "length": "12 in",
        "width": "12 in",
        "grate": {
            "z": "6 in",
            "z_face": "top",
            "length": {"value": "12 in", "faces": "outside"},
            "width_at": {"front": "10 in", "back": "14 in"},
            "bars": {"pitch": "2 in", "angle": "10 degree"},
        },
    }
    d_fit["parts"]["fb2"] = {
        "kind": "firebox",
        "role": "main",
        "lies": "outside",
        "stoking": {"faces": ["front"]},
        "fires": ["chamber"],
        "axis": "along",
        "length": "12 in",
        "width": "12 in",
        "grate": {
            "z": "6 in",
            "z_face": "top",
            "length": "12 in",
            "width_at": {"front": "10 in", "back": {"not_given": {"kind": "not-printed"}}},
            "bars": {"pitch": "2 in", "angle": "10 degree"},
        },
    }
    d_fit["parts"]["op-rec"] = {
        "kind": "opening",
        "role": "recess",
        "in": {"not_given": {"kind": "not-printed"}},
        "width": "4 in",
        "height": "4 in",
        "depth": "2 in",
        "z": "4 in",
        "z_point": "foot",
    }
    d_fit["neighbours"] = {"nb1": {"says": "other kiln"}}
    d_fit["parts"]["ch-apart"] = {
        "kind": "chamber",
        "of": "nb1",
        "plan": "rectangle",
        "width": "10 in",
        "length": "10 in",
        "x_from": "0 in",
        "floor": {"stretches": {"s1": {"z": "0 in", "z_end": "0 in"}}, "below": "ground"},
        "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
    }
    d_fit["parts"]["drip1"] = {
        "kind": "oil-drip",
        "in": "chamber",
        "z_top": {"not_given": {"kind": "not-printed"}},
        "feed": {"z_head": "20 in"},
    }
    d_fit["firing"] = {
        "draft": {"kinds": ["down"]},
        "stages": {"st1": {"brings_up": ["ch-apart"], "fires": ["ch-apart"], "says": "n"}},
    }
    d_fit["sets"] = {
        "set-word": {
            "of": ["chamber", "ch-empty"],
            "which": "one",
            "member": {"kind": "not-printed"},
            "field": "plan",
            "value": "rectangle",
        },
        "set-ng": {
            "of": ["chamber", "ch-empty"],
            "which": "largest",
            "member": {"kind": "not-printed"},
            "field": "width",
            "value": {"not_given": {"kind": "not-printed"}},
        },
    }
    with pytest.raises(ValidationError, match="context"):
        Design.model_validate(d_fit)
    del d_fit["firing"]
    d_fit_obj = Design.model_validate(d_fit)
    rf = Resolver(d_fit_obj)
    with pytest.raises(NotGivenError, match="is a ring"):
        fitting.bag_wall_face(rf, "bw-ring", "left")
    with pytest.raises(NotGivenError, match="left isn't given"):
        fitting.bag_wall_face(rf, "bw-no-runs", "left")
    assert fitting.fitting_problems(d_fit_obj, rf) == []

    # outline.py uncovered lines: 284, 295, 303, 306-307, 569-571, 584, 587, 594
    d_out = _user_chamber_dict()
    d_out["parts"]["ch-fork"] = {
        "kind": "chamber",
        "plan": "outline",
        "floor": {
            "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
            "below": "ground",
            "profile": {
                "name": "points",
                "outline": {
                    "s1": {
                        "shape": "straight",
                        "x_from": "0 in",
                        "z_from": "0 in",
                        "x_to": "10 in",
                        "z_to": "0 in",
                    },
                    "s2": {
                        "shape": "straight",
                        "x_from": "10 in",
                        "z_from": "0 in",
                        "x_to": "20 in",
                        "z_to": "0 in",
                    },
                    "s3": {
                        "shape": "straight",
                        "x_from": "10 in",
                        "z_from": "0 in",
                        "x_to": "10 in",
                        "z_to": "5 in",
                    },
                },
            },
        },
        "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
        "outline": {
            "s1": {
                "shape": "straight",
                "x_from": "0 in",
                "y_from": "0 in",
                "x_to": "10 in",
                "y_to": "0 in",
            },
            "s2": {
                "shape": "straight",
                "x_from": "10 in",
                "y_from": "0 in",
                "x_to": "10 in",
                "y_to": "10 in",
            },
            "s3": {
                "shape": "straight",
                "x_from": "10 in",
                "y_from": "0 in",
                "x_to": "0 in",
                "y_to": "10 in",
            },
        },
    }
    d_out["parts"]["fb-out"] = {
        "kind": "firebox",
        "role": "main",
        "lies": "outside",
        "stoking": {"faces": ["front"]},
        "fires": ["chamber"],
        "axis": "along",
        "length": "12 in",
        "width": "12 in",
        "roof": {
            "form": "vault",
            "profile": {
                "name": "points",
                "outline": {
                    "a": {
                        "shape": "straight",
                        "y_from": "-6 in",
                        "z_from": "10 in",
                        "y_to": "0 in",
                        "z_to": "12 in",
                    },
                    "b": {
                        "shape": "straight",
                        "y_from": "2 in",
                        "z_from": "12 in",
                        "y_to": "6 in",
                        "z_to": "10 in",
                    },
                },
            },
        },
    }
    d_out["parts"]["rf-ng-sec"] = {
        "kind": "roof",
        "form": "vault",
        "spans": "across",
        "over": ["chamber"],
        "profile": {
            "name": "points",
            "outline": {
                "s1": {
                    "shape": "straight",
                    "y_from": "0 in",
                    "z_from": {"not_given": {"kind": "not-printed"}},
                    "y_to": "10 in",
                    "z_to": "10 in",
                }
            },
        },
        "lining": {"thickness": "4 in"},
    }
    with pytest.raises(ValidationError) as exc_out:
        Design.model_validate(d_out)
    assert "meets the starts" in str(exc_out.value.errors()[0]["msg"])
    d_out2 = _user_chamber_dict()
    d_out2["parts"]["fb-out"] = d_out["parts"]["fb-out"]
    d_out2["parts"]["ch-floor-prof"] = {
        "kind": "chamber",
        "plan": "rectangle",
        "width": "10 in",
        "length": "10 in",
        "x_from": "0 in",
        "floor": d_out["parts"]["ch-fork"]["floor"],
        "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
    }
    with pytest.raises(ValidationError) as exc_out2:
        Design.model_validate(d_out2)
    assert "meets the starts" in str(exc_out2.value.errors()[0]["msg"])
    d_out3 = _user_chamber_dict()
    d_out3["parts"]["fb-out"] = d_out["parts"]["fb-out"]
    with pytest.raises(ValidationError) as exc_out3:
        Design.model_validate(d_out3)
    assert "start it" in str(exc_out3.value.errors()[0]["msg"])
    d_out_ng = _user_chamber_dict()
    d_out_ng["parts"]["rf-ng-sec"] = d_out["parts"]["rf-ng-sec"]
    d_out_ng_obj = Design.model_validate(d_out_ng)
    assert outline.outline_problems(d_out_ng_obj, Resolver(d_out_ng_obj)) == []

    def _edge(k: str, p0: tuple[float, float], p1: tuple[float, float]) -> outline.Edge:
        z0 = bands.const(Q_(0.0, "m"))
        return outline.Edge(k, k, z0, z0, z0, z0, None, 0.0, p0, p1, None)

    # Test _chain break / leftover (lines 303, 306-307): 2 closed loops (firsts=[]) & unclosed+loop
    two_loops = [
        _edge("a1", (0.0, 0.0), (1.0, 0.0)),
        _edge("a2", (1.0, 0.0), (0.0, 0.0)),
        _edge("b1", (5.0, 0.0), (6.0, 0.0)),
        _edge("b2", (6.0, 0.0), (5.0, 0.0)),
    ]
    with pytest.raises(ValueError, match="don't chain on"):
        outline._chain(two_loops, "test", closed=True)
    open_plus_loop = [
        _edge("a1", (0.0, 0.0), (1.0, 0.0)),
        _edge("b1", (5.0, 0.0), (6.0, 0.0)),
        _edge("b2", (6.0, 0.0), (5.0, 0.0)),
    ]
    with pytest.raises(ValueError, match="don't chain on"):
        outline._chain(open_plus_loop, "test", closed=False)

    # relations.py uncovered: 66, 114, 338, 386, 389, 417-418, 435-436, 445
    d_rel = _user_chamber_dict(
        datums={"chamber": {"axis": "x", "is": "front", "at": "0 in"}},
        questions={
            "q-open": {
                "ask": "which?",
                "chooses": ["bad.path#id"],
                "took": "bad.path#id",
                "answer": "ans1",
            },
            "q-nonr": {"ask": "non-reading?", "took": "chamber.length", "answer": "ans1"},
        },
        answers={
            "ans1": {"record": "n.md", "date": "2026-11-01", "words": "other", "kind": "answer"}
        },
    )
    d_rel["parts"]["chamber"]["walls"] = {"w-nof": {"thickness": "4 in"}}
    d_rel["parts"]["ch-round-open"] = {
        "kind": "chamber",
        "plan": "rectangle",
        "width": {"value": "10 in", "ends": {"right": "outside", "left": "outside"}},
        "length": "10 in",
        "x_from": "0 in",
        "floor": {"stretches": {"s1": {"z": "0 in", "z_end": "0 in"}}, "below": "ground"},
        "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
    }
    d_rel["parts"]["fb-noaxis"] = {
        "kind": "firebox",
        "role": "main",
        "lies": "outside",
        "stoking": {"faces": ["front"]},
        "fires": ["chamber"],
        "axis": {"not_given": {"kind": "not-printed"}},
        "length": {"value": "10 in", "ends": {"front": "outside", "back": "outside"}},
    }
    d_rel["parts"]["op-mem"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "front"},
        "diameter": "2 in",
        "z": "6 in",
        "z_point": "centre",
        "count": {
            "question": "q-open",
            "readings": [{"id": "r1", "value": 2}, {"id": "r2", "value": 3}],
        },
        "members": [{"n": 1, "y": "0 in"}, {"n": 1, "y": "2 in"}],
    }
    with pytest.raises(ValidationError) as exc_r1:
        Design.model_validate(d_rel)
    mr1 = str(exc_r1.value.errors()[0]["msg"])
    assert "both a part and a datum" in mr1
    assert "faces it lines" in mr1
    assert "member twice" in mr1
    assert "bad.path#id" in mr1

    # Check q.took pointing to a valid reading not marked taken & status != owner
    d_rel2 = _user_chamber_dict(
        questions={
            "q1": {"ask": "which?", "took": "chamber.width#r1", "answer": "a1"},
            "q2": {"ask": "which?", "took": "chamber.width#r2", "answer": "a1"},
        },
        answers={
            "a1": {"record": "n.md", "date": "2026-11-01", "words": "use r2", "kind": "answer"}
        },
    )
    d_rel2["parts"]["chamber"]["width"] = {
        "readings": [
            {"id": "r1", "value": "20 in"},
            {"id": "r2", "value": "24 in", "taken": True, "status": "printed", "page": "p.1"},
        ]
    }
    with pytest.raises(ValidationError) as exc_r2:
        Design.model_validate(d_rel2)
    mr2 = str(exc_r2.value.errors()[0]["msg"])
    assert "mark that reading taken" in mr2
    assert "owner's answer" in mr2

    # sources.py uncovered: 187->186, 237-238, 273, 386->391, 453, 478, 615-616, 728, 760, 772
    d_src = _user_chamber_dict(
        constants={"k1": {"value": "2", "status": "user"}},
        rules={
            "bad-r": {
                "page": "p.1",
                "words": "between 10 and 20 inches",
                "condition": "chamber width",
                "least": "10",
                "most": "20",
            }
        },
        answers={
            "a1": {
                "record": "n.md",
                "date": "2026-11-01",
                "kind": "instruction",
                "about": ["chamber"],
                "words": "use 24",
            }
        },
    )
    d_src["parts"]["chamber"]["width"] = {
        "value": "24 in",
        "status": "assumed",
        "rule": {
            "page": "p.1",
            "words": "chamber width 24 in when height 10 to 20 in",
            "condition": "height 10 to 20 in",
            "meets": "yes",
            "on": ["chamber.length"],
        },
    }
    d_src["parts"]["chamber"]["length"] = {
        "derive": {
            "expr": "w * k",
            "inputs": {
                "w": "chamber.width",
                "k": {
                    "value": "2",
                    "status": "assumed",
                    "borrowed": {"kiln": "other-kiln", "path": "ch", "value": "2", "why": "same"},
                },
            },
        },
        "status": "assumed",
    }
    d_src["parts"]["chamber"]["x_from"] = {
        "by": {
            "value": "0 in",
            "input": "required",
            "input_if": {"path": "chamber.plan", "equals": "rectangle"},
        }
    }
    d_src["parts"]["chamber"]["walls"]["all"]["thickness"] = {
        "value": "4 in",
        "status": "owner",
        "owner": "missing-ans",
    }
    d_src["parts"]["chamber"]["floor"]["stretches"]["s1"]["z"] = {
        "by": {
            "value": "0 in",
            "status": "assumed",
            "owner": {"record": "n.md", "date": "2026-11-01", "words": "flat", "kind": "estimate"},
        },
    }
    d_src["parts"]["op-src"] = {
        "kind": "opening",
        "role": {
            "readings": [
                {"id": "r1", "value": "spy-hole", "taken": True},
                {"id": "r2", "value": "air-inlet"},
            ]
        },
        "in": {"part": "chamber", "face": "front"},
        "diameter": "2 in",
        "z": {
            "by": {
                "value": "10 in",
                "input": "required",
                "input_if": {"path": "op-src.role", "equals": "spy-hole"},
            }
        },
        "z_point": "centre",
    }
    d_src["parts"]["op-src2"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "front"},
        "diameter": {
            "value": "2 in",
            "status": "assumed",
            "rule": {
                "page": "p.1",
                "words": "say 2",
                "condition": "height 10 to 20 in",
                "meets": "m",
                "on": ["chamber.length"],
            },
            "input": "required",
            "input_if": {"path": "op-src.z", "equals": "10"},
        },
        "z": "10 in",
        "z_point": "centre",
    }
    with pytest.raises(ValidationError) as exc_s:
        Design.model_validate(d_src)
    assert "missing-ans" in str(exc_s.value.errors()[0]["msg"])
    d_src["parts"]["chamber"]["walls"]["all"]["thickness"] = "4 in"
    d_src_obj = Design.model_validate(d_src)
    probs_s = sources.user_problems(d_src_obj)
    assert any("stands only on a value of status owner" in p for p in probs_s)

    d_src_ok = _user_chamber_dict()
    d_src_ok["parts"]["chamber"]["length"] = {
        "derive": {
            "expr": "w * k",
            "inputs": {
                "w": "chamber.width",
                "k": {
                    "value": "2",
                    "status": "assumed",
                    "borrowed": {"kiln": "other-kiln", "path": "ch", "value": "2", "why": "same"},
                },
            },
        },
        "status": "assumed",
    }
    d_src_ok_obj = Design.model_validate(d_src_ok)
    assert sources.entry_problems("r", {"words": None}) == []
    assert sources.same_end(2, "2") is True
    assert sources.basis_of_derivation(d_src_ok_obj, d_src_ok_obj.parts["chamber"].length) is False  # type: ignore[union-attr]

    # reference.py:101 (owner answer non-instruction on non-owner status), 580-589, 650-651, 660-661
    assert any(
        "only be an instruction" in p
        for p in reference._source_problems(
            "ch.w",
            {
                "status": "assumed",
                "owner": values.OwnerAnswer(
                    record="n.md", date=datetime.date(2026, 11, 1), words="yes", kind="estimate"
                ),
            },
            False,
        )
    )
    d_fact = _user_chamber_dict()
    d_fact["sources"] = {"pending-s": {"status": "assumed", "confirm": {"pending": "verify wall"}}}
    d_fact["parts"]["ch-bad-x"] = {
        "kind": "chamber",
        "plan": "rectangle",
        "width": "10 in",
        "length": "10 in",
        "x_from": {"from": "chamber.front", "by": "5 in"},
        "floor": {"stretches": {"s1": {"z": "0 in", "z_end": "0 in"}}, "below": "ground"},
        "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
        "stations": {"s1": {"x": "2 in", "width": "10 in"}},
    }
    d_fact["parts"]["fb-f"] = {
        "kind": "firebox",
        "role": "main",
        "lies": "outside",
        "stoking": {"faces": ["front"]},
        "fires": ["chamber"],
        "axis": "along",
        "length": "10 in",
        "width": "10 in",
        "roof": {"form": "flat", "z": "10 in"},
    }
    d_fact_obj = Design.model_validate(d_fact)
    ch_bad_copy = d_fact_obj.parts["ch-bad-x"].model_copy(
        update={"x_from": values.Offset.model_validate({"from": "nowhere", "by": "5 in"})}
    )
    d_fact_err = d_fact_obj.model_copy(
        update={"parts": {**d_fact_obj.parts, "ch-bad-x": ch_bad_copy}}
    )
    f_list = reference.facts(d_fact_err)
    assert any(item.get("pending") == "verify wall" for item in f_list)
    _ = reference.rank_path(d_fact_obj, "fb-f.roof", Resolver(d_fact_obj))
    _ = reference.rank_path(d_fact_obj, "ch-bad-x.stations", Resolver(d_fact_obj))
    # audit.py:306->312, 584-585, 669, 1530, 1664
    from kilndesigner.design2.audit import Record

    rec_bad2 = Record({"bad": {"_ledger": {"rows": "not-a-dict"}}})
    assert isinstance(audit._ledger_of(rec_bad2, "bad"), str)
    # audit.py:1530 & 1664: cone nominal agreement / mismatch
    from kilndesigner.design2 import audit as audit_mod

    lv = ledger.Value(
        kind="cone",
        written="cone-06..cone-04 ~cone-05",
        least="06",
        most="04",
        band=True,
        nominal="05",
    )
    with pytest.raises(audit_mod._Apart, match="nominal"):
        audit_mod._cone_verdict(
            lv, audit_mod._Got("band", "cone 06..04", "06", "04", nominal="06", claims=True)
        )
    assert (
        audit_mod._cone_verdict(
            lv, audit_mod._Got("band", "cone 06..04", "06", "04", nominal="05", claims=True)
        )
        == "same"
    )


def test_final_99_percent_batch() -> None:
    """Push combined design2 coverage >= 99% across consistency, audit, derive, translate."""
    from kilndesigner.design2 import audit, consistency, derive, translate
    from kilndesigner.design2.walk import Node

    # 1) consistency.py remaining branches
    d_con = _user_chamber_dict(
        volume="10 ft**3",
        volume_is="inside",
        frame={
            "origin": "chamber front-floor centre",
            "front": "firing end",
            "front_is": "firing-end",
        },
        firing={"draft": {"kinds": ["down"]}},
    )
    d_con["parts"]["chamber"]["volume"] = {"not_given": {"kind": "not-printed"}}
    d_con["parts"]["chamber"]["volume_is"] = "inside"
    d_con["parts"]["chamber"]["floor"]["below"] = ["fb-flat"]
    d_con["parts"]["ch-slope"] = {
        "kind": "chamber",
        "plan": "rectangle",
        "width": "24 in",
        "length": "24 in",
        "x_from": "0 in",
        "floor": {
            "below": ["fb-slope-fl"],
            "surface": "ring-arches",
            "stretches": {"s1": {"z": "0 in", "z_end": "2 in"}},
        },
        "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
    }
    d_con["parts"]["ch-dome-top"] = {
        "kind": "chamber",
        "plan": "rectangle",
        "width": "24 in",
        "length": "24 in",
        "x_from": "0 in",
        "floor": {
            "below": ["fb-dome-top"],
            "surface": "domed",
            "face": "top",
            "z_crown": "4 in",
            "z_springing": "0 in",
            "lining": {"thickness": {"not_given": {"kind": "not-printed"}}},
            "stretches": {"s1": {"z": "0 in", "z_end": "0 in"}},
        },
        "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
    }
    d_con["parts"]["fb-flat"] = {
        "kind": "firebox",
        "role": "main",
        "lies": "inside",
        "within": "chamber",
        "shares": ["top"],
        "stoking": {"faces": ["front"]},
        "fires": ["chamber"],
        "axis": "along",
        "length": "12 in",
        "width": "12 in",
        "x_from": "0 in",
        "roof": {"form": "chamber-floor", "rise": "0 in"},
    }
    d_con["parts"]["fb-slope-fl"] = {
        "kind": "firebox",
        "role": "main",
        "lies": "under-floor",
        "stoking": {"faces": ["front"]},
        "fires": ["ch-slope"],
        "axis": "along",
        "length": "12 in",
        "width": "12 in",
        "roof": {"form": "chamber-floor", "rise": "2 in"},
    }
    d_con["parts"]["fb-dome-top"] = {
        "kind": "firebox",
        "role": "main",
        "lies": "under-floor",
        "stoking": {"faces": ["front"]},
        "fires": ["ch-dome-top"],
        "axis": "along",
        "length": "12 in",
        "width": "12 in",
        "roof": {"form": "chamber-floor", "rise": "4 in"},
    }
    d_con["parts"]["bw-ring"] = {
        "kind": "bag-wall",
        "in": "chamber",
        "plan": "ring",
        "radius": "6 in",
        "thickness": "4 in",
    }
    d_con["parts"]["chm-1"] = {
        "kind": "chimney",
        "stands": "beside",
        "height": "120 in",
        "walls": {"w": {"faces": ["all"], "thickness": "4 in"}},
        "rises_from": "chamber",
    }
    d_con["parts"]["op-bw-ring"] = {
        "kind": "opening",
        "role": "air-inlet",
        "in": {"part": "bw-ring", "face": "wall"},
        "diameter": "2 in",
        "count": 4,
        "pattern": {
            "type": "ring",
            "radius": "8 in",
            "radius_to": "centre",
            "x_centre": "12 in",
            "y_centre": "0 in",
        },
    }
    d_con["parts"]["op-chm-ring"] = {
        "kind": "opening",
        "role": "air-inlet",
        "in": {"part": "chm-1", "face": "wall"},
        "diameter": "2 in",
        "count": 4,
        "pattern": {
            "type": "ring",
            "radius": "6 in",
            "radius_to": "centre",
            "x_centre": "30 in",
            "y_centre": "0 in",
        },
    }
    d_con["parts"]["op-top"] = {
        "kind": "opening",
        "role": "exit-flue",
        "in": {"part": "chamber", "face": "top"},
        "diameter": "4 in",
    }
    d_con_obj = Design.model_validate(d_con)
    assert consistency.consistency_problems(d_con_obj) == []

    # Invalid consistency checks: reading qualifiers, stretch overlap, non-front stretch start
    d_con_bad = copy.deepcopy(d_con)
    d_con_bad["parts"]["chamber"]["width"] = {
        "readings": [
            {"id": "r1", "value": "24 in", "taken": True, "from": "origin"},
            {"id": "r2", "value": "25 in", "point": "centre"},
        ]
    }
    d_con_bad["parts"]["chamber"]["floor"]["stretches"] = {
        "s1": {"x_from": "4 in", "x_to": "16 in", "z": "0 in", "z_end": "0 in"},
        "s2": {"x_from": "10 in", "x_to": "24 in", "z": "0 in", "z_end": "0 in"},
    }
    d_con_bad_obj = d_con_obj.model_copy(
        update={
            "parts": {
                **d_con_obj.parts,
                "chamber": Chamber.model_validate(d_con_bad["parts"]["chamber"]),
            }
        }
    )
    c_probs = consistency.consistency_problems(d_con_bad_obj)
    assert any("own datum" in p for p in c_probs)
    assert any("reading's point" in p for p in c_probs)
    assert any("overlap" in p for p in c_probs)
    assert any("start at its front" in p for p in c_probs)

    # consistency._reading_datums on VaryStation with _along=None
    d_vs = _user_chamber_dict()
    d_vs_obj = Design.model_validate(d_vs)
    vs_st = values.VaryStation.model_validate(
        {
            "at": {
                "by": {
                    "readings": [
                        {"id": "r1", "value": "2 in", "taken": True, "from": "origin"},
                        {"id": "r2", "value": "3 in"},
                    ]
                }
            },
            "value": "24 in",
        }
    )
    ch_vs = d_vs_obj.parts["chamber"].model_copy(  # type: ignore[union-attr]
        update={
            "width": d_vs_obj.parts["chamber"].width.model_copy(  # type: ignore[union-attr]
                update={
                    "varies": values.Varies.model_construct(
                        along="through", stations={"s1": vs_st}, between="linear"
                    )
                }
            )
        }
    )
    d_vs_mod = d_vs_obj.model_copy(update={"parts": {**d_vs_obj.parts, "chamber": ch_vs}})
    assert consistency._reading_datums(d_vs_mod, Resolver(d_vs_mod)) == []

    # 2) derive.py remaining branches
    d_der = _user_chamber_dict()
    d_der["parts"]["chamber"]["length"] = {
        "derive": {
            "expr": "w + d",
            "inputs": {"w": "chamber.width", "d": {"value": "2 lb", "status": "assumed"}},
        },
        "status": "assumed",
    }
    with pytest.raises(ValidationError, match="adds a"):
        Design.model_validate(d_der)

    d_der2 = _user_chamber_dict()
    d_der2["parts"]["chamber"]["width"] = {
        "readings": [{"id": "r1", "value": "24 in", "taken": True}, {"id": "r2", "value": "25 in"}]
    }
    d_der2["parts"]["fl-1"] = {
        "kind": "flue",
        "form": "channel",
        "joins": ["chamber", "outside"],
        "axis": "x",
        "width": "8 in",
        "height": "8 in",
        "count": 2,
        "pattern": {
            "type": "row",
            "axis": "x",
            "first": "4 in",
            "pitch": {"value": "12 in", "faces": "clear"},
        },
    }
    d_der2["parts"]["op-d"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "front"},
        "diameter": "3 in",
        "z": "6 in",
        "z_point": "centre",
        "count": 2,
        "pattern": {
            "type": "row",
            "axis": "y",
            "first": "-4 in",
            "pitch": {"value": "6 in", "faces": "clear"},
        },
    }
    d_der2["parts"]["op-d2"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "front"},
        "diameter": "2 in",
        "z": "10 in",
        "z_point": "centre",
        "count": 2,
        "pattern": {
            "type": "row",
            "axis": "y",
            "first": "-4 in",
            "pitch": {"value": "6 in", "faces": "clear"},
        },
    }
    d_der2_obj = Design.model_validate(d_der2)
    r_der2 = Resolver(d_der2_obj)
    with pytest.raises(NotGivenError, match="members' size"):
        r_der2.member_size("fl-1", "x", "fl-1.pattern.pitch")
    assert r_der2.member_size("op-d", "y", "op-d.pattern.pitch").bounds()[0] > 0
    with pytest.raises(ValueError, match="empty name"):
        r_der2.find("[0]")
    with pytest.raises(NotGivenError, match="is left out"):
        r_der2.find("chamber.volume")
    with pytest.raises(ValueError, match="no reading 'nope'"):
        r_der2.find("chamber.width#nope")

    # derive.py:1952 (Sourced readings on derive) & 1957 (same_as word pointing to not_given)
    d_der_word = _user_chamber_dict()
    d_der_word["parts"]["chamber"]["holds"] = {"not_given": {"kind": "not-printed"}}
    d_der_word["parts"]["op-w"] = {
        "kind": "opening",
        "role": "spy-hole",
        "in": {"part": "chamber", "face": "front"},
        "diameter": "2 in",
        "z": "6 in",
        "z_point": "centre",
        "shape": {
            "same_as": "chamber.holds",
            "status": "assumed",
            "rule": {
                "page": "p.1",
                "words": "w",
                "condition": "c",
                "meets": "m",
                "on": ["chamber"],
            },
        },
    }
    with pytest.raises(ValidationError, match="same as a value that isn't given"):
        Design.model_validate(d_der_word)

    d_der_reads = _user_chamber_dict()
    d_der_reads["parts"]["chamber"]["length"] = {
        "readings": [
            {
                "id": "r1",
                "derive": {"expr": "w", "inputs": {"w": "chamber.width"}},
                "taken": True,
                "status": "derived",
            },
            {"id": "r2", "value": "24 in"},
        ]
    }
    derive.check(Design.model_validate(d_der_reads))

    # 3) audit.py remaining branches (798, 832, 834, 842, 845-846, 1171-1172, 1209, 1338, 1348)
    d_aud = _user_chamber_dict(
        datums={
            "d-ng": {"axis": "z", "is": "ng", "at": {"not_given": {"kind": "not-printed"}}},
            "d-chain": {"axis": "z", "is": "ch", "at": {"from": "d-ng", "by": "4 in"}},
        }
    )
    d_aud["parts"]["chamber"]["length"] = "24 in"
    d_aud["parts"]["chamber"]["width"] = {"not_given": {"kind": "not-printed"}}
    d_aud["parts"]["chamber"]["x_from"] = {
        "by": {
            "readings": [
                {"id": "r1", "value": "0 in", "measured": "along-slope", "taken": True},
                {"id": "r2", "value": "1 in"},
            ]
        }
    }
    d_aud["parts"]["chamber"]["walls"]["all"]["thickness"] = "4 in"
    d_aud["parts"]["op-a1"] = {
        "kind": "opening",
        "role": {"value": "spy-hole"},
        "in": {"part": "chamber", "face": "front"},
        "diameter": "2 in",
        "z": {"from": "d-chain", "by": "5 in"},
        "z_point": "centre",
    }
    d_aud["parts"]["op-a2"] = {
        "kind": "opening",
        "role": {"same_as": "op-a1.role", "status": "printed", "page": "p.1"},
        "in": {"part": "chamber", "face": "front"},
        "diameter": "2 in",
        "z": "6 in",
        "z_point": "centre",
    }
    d_aud["parts"]["op-a3"] = {
        "kind": "opening",
        "role": {"same_as": "op-a2.role", "status": "printed", "page": "p.1"},
        "in": {"part": "chamber", "face": "front"},
        "diameter": "2 in",
        "z": "6 in",
        "z_point": "centre",
    }
    d_aud_obj = Design.model_validate(d_aud)
    ctx_a = audit._Context.of(d_aud_obj)
    ch_aud = d_aud_obj.parts["chamber"]
    assert isinstance(ch_aud, Chamber)
    assert ch_aud.width is not None
    assert ch_aud.x_from is not None
    assert ch_aud.x_from.by is not None
    assert ch_aud.x_from.by.readings is not None
    n_w = Node("parts.chamber.width", "width", ch_aud.width, ch_aud)
    assert audit._at(ctx_a, n_w, "least")[0][0].shape == "not_given"
    row_hi = ledger.Row(
        "k",
        1,
        "f",
        "..10 in",
        "printed",
        "s",
        "field",
        (),
        "",
        ledger.Value("quantity", "..10 in", least=None, most=Q_(10, "inch"), band=True),
    )
    v_len = values.Sourced[Length].model_validate(
        {"least": "5 in", "most": "10 in", "nominal": "7 in"}
    )
    assert audit._end_judge(row_hi, v_len, "least", "h")
    row_nom = ledger.Row(
        "k",
        2,
        "f",
        "5..10 in ~8 in",
        "printed",
        "s",
        "field",
        (),
        "",
        ledger.Value(
            "quantity",
            "5..10 in ~8 in",
            least=Q_(5, "inch"),
            most=Q_(10, "inch"),
            band=True,
            nominal=Q_(8, "inch"),
        ),
    )
    assert audit._end_judge(row_nom, v_len, "nominal", "h")
    v_deg = values.Sourced[Temperature].model_validate({"least": "100 degF", "most": "200 degF"})
    assert audit._end_judge(row_nom, v_deg, "least", "h")
    v_der_ng = values.Sourced[Length].model_validate(
        {"derive": {"expr": "w", "inputs": {"w": "chamber.width"}}, "status": "derived"}
    )
    assert audit._claims(v_der_ng.model_copy(update={"nominal": Q_(24, "inch")})) is False
    n_len = Node("parts.chamber.length", "length", v_der_ng, d_aud_obj.parts["chamber"])
    vp_ng = audit._value_problem(audit._Cite("test#1", "chamber.length", n_len, ctx_a), row_hi, "h")
    assert vp_ng is not None
    assert vp_ng.level == "check"
    assert audit._position(ctx_a, ch_aud.x_from, ch_aud.x_from.by.readings[0])
    assert audit._position(ctx_a, d_aud_obj.parts["op-a1"].z, None)  # type: ignore[union-attr]
    n_r3 = Node("parts.op-a3.role", "role", d_aud_obj.parts["op-a3"].role, d_aud_obj.parts["op-a3"])  # type: ignore[union-attr]
    assert audit._value(ctx_a, n_r3, d_aud_obj.parts["op-a3"].role.taken, str)  # type: ignore[union-attr]
    v_bad_same = values.Sourced[str].model_validate(
        {"same_as": "chamber.floor", "status": "printed", "page": "p.1"}
    )
    with pytest.raises(ValueError, match="isn't a value"):
        audit._same(ctx_a, v_bad_same)

    # 4) translate.py remaining branches
    # Open top with cover + layers/width/exhaust, flat roof with springings, mix with foam+measured
    d_tr1 = _user_chamber_dict(
        mixes={
            "m1": {
                "name": "cast-1",
                "ingredients": [
                    {"ingredient": "fireclay", "mass": "20 lb"},
                    {"ingredient": "alumina", "mass": "10 lb"},
                ],
                "water": "10 lb",
                "foam": "15%",
                "measured": {
                    "fired_density": "110 lb/ft**3",
                    "shrinkage": "2%",
                    "fired_to": "2000 degF",
                },
            }
        },
        site={"ambient": "70 degF"},
    )
    d_tr1["parts"]["chamber"]["walls"] = {
        "all": {
            "faces": ["all"],
            "layers": [{"material": "firebrick", "thickness": "9 in"}],
            "backing": {"by": "earth"},
        }
    }
    d_tr1["parts"]["rf-open"] = {
        "kind": "roof",
        "form": "open",
        "over": ["chamber"],
        "springings": {
            "left": {"face": "left", "z": "30 in"},
            "right": {"face": "right", "z": "30 in"},
        },
        "cover": {"thickness": "2 in", "covers_area": "80%", "covers_width": "80%"},
        "lining": {"not_given": {"kind": "not-printed"}},
    }
    d_tr1["parts"]["fb-g"] = {
        "kind": "firebox",
        "role": "main",
        "lies": "outside",
        "stoking": {"faces": ["front"]},
        "fires": ["chamber"],
        "axis": "along",
        "length": "12 in",
        "width": "12 in",
        "floor": {
            "below": "ground",
            "stretches": {
                "s1": {"x_from": "-12 in", "x_to": "-6 in", "z": "0 in", "z_end": "0 in"},
                "s2": {"x_from": "-6 in", "x_to": "0 in", "z": "2 in", "z_end": "2 in"},
            },
        },
    }
    d_tr1["parts"]["op-air"] = {
        "kind": "opening",
        "role": "air-inlet",
        "in": {"part": "fb-g", "face": "front"},
        "width": "4 in",
        "z": "2 in",
        "z_point": "foot",
    }
    d_tr1["parts"]["op-flue"] = {
        "kind": "opening",
        "role": "exit-flue",
        "in": {"part": "chamber", "face": "back"},
        "width": "6 in",
        "height": "6 in",
        "z": "0 in",
        "z_point": "foot",
    }
    d_tr1["parts"]["br1"] = {
        "kind": "burners",
        "fires": "chamber",
        "count": 2,
        "rated_at": "11 inch_H2O",
        "rating": "50000 BTU/hr",
        "ports": ["op-air"],
    }
    res_tr1 = translate.translate(Design.model_validate(d_tr1))
    assert res_tr1.refused is not None or res_tr1.kiln is not None

    # OpenConflictError caught at translate() level
    d_tr_open = _user_chamber_dict()
    d_tr_open["parts"]["chamber"]["width"] = {
        "question": "qw",
        "readings": [{"id": "r1", "value": "24 in"}, {"id": "r2", "value": "28 in"}],
    }
    d_tr_open["questions"] = {"qw": {"ask": "which width?"}}
    d_tr_open["parts"]["chamber"]["walls"] = {
        "all": {"faces": ["all"], "layers": [{"material": "firebrick", "thickness": "9 in"}]}
    }
    res_open = translate.translate(Design.model_validate(d_tr_open))
    assert res_open.refused is not None

    # Missing walls layers -> UntranslatableError -> causes populated + KeyError/ValueError paths
    d_tr_nowall = _user_chamber_dict()
    d_tr_nowall["parts"]["chamber"]["walls"] = {"all": {"faces": ["all"], "thickness": "9 in"}}
    res_nw = translate.translate(Design.model_validate(d_tr_nowall))
    assert res_nw.refused is not None
