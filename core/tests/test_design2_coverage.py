"""Targeted branch-coverage tests for ``kilndesigner.design2`` modules."""
# pyright: reportPrivateUsage=false

from __future__ import annotations

import copy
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
from kilndesigner.design2.parts import Between, Chamber, Loop, Opening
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
