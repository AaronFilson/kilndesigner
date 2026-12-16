"""What every kind of resolved kiln shares: the registry the build, the command and the
modelling scripts go through, and the solid's own helpers."""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path
from typing import Any, cast

import build123d as bd
import pytest

from kilndesigner.resolved import elements
from kilndesigner.resolved.build import KINDS, geometry, kind_of, load, varied
from kilndesigner.resolved.model import (
    FigureSpec,
    QuestionSpec,
    Resolved,
    Strict,
    UnmodeledItem,
    Value,
    read,
)
from kilndesigner.resolved.solid import MM, KilnPart, Solid, box, fresh, overlaps, pieces

ROOT = Path(__file__).parents[3]
EXAMPLES = sorted((ROOT / "examples" / "resolved").glob("*.yaml"))
SKUTT = ROOT / "examples" / "resolved" / "skutt-km-1227-3.yaml"
PATENT = ROOT / "examples" / "resolved" / "olsen-50-patent.yaml"
IN = 0.0254


def test_there_are_examples_of_every_kind() -> None:
    assert {read(path)["kind"] for path in EXAMPLES} == set(KINDS)


@pytest.mark.parametrize("design", EXAMPLES, ids=lambda path: path.stem)
def test_every_example_is_a_kind_the_build_knows(design: Path) -> None:
    read_in = load(design)
    assert isinstance(read_in, Resolved)
    kiln = cast(Any, read_in)  # each kind's own sections are asked for below
    kind = kind_of(kiln)
    assert KINDS[kiln.kind] is kind
    assert type(read_in) is kind.model
    assert dataclasses.is_dataclass(geometry(kiln))
    # Every value says where it comes from, and a choice says why
    assert all((v.source is None) != (v.choice is None) for _, v in kiln.values())
    assert all(v.choice for _, v in kiln.choices())
    rating = kiln.rating.temperature.kelvin()
    assert kind.loss(kiln, rating).total > 0
    # A kiln has elements or it burns fuel: one of the two is asked of it, never both
    assert (kind.draft is None) != (kind.surface_load is None)
    if kind.draft is not None:
        assert math.isfinite(kind.draft(kiln, rating))


def test_an_electric_kilns_surface_load_is_its_elements() -> None:
    kiln: Any = load(SKUTT)
    kind = kind_of(kiln)
    assert kind.surface_load is not None
    worked = elements.design(kiln, geometry(kiln)).surface_load_w_in2
    assert kind.surface_load(kiln) == pytest.approx(worked)


def test_a_variant_is_the_file_with_values_changed() -> None:
    kiln: Any = varied(PATENT, {"hardware.hinges": "4", "door.thickness": "6 in"}, "a test")
    # A number stays a number where the file's value is one; a length stays as written
    assert kiln.hardware.hinges.value == 4
    assert kiln.hardware.hinges.choice == "a test"
    assert kiln.door.thickness.metres() == pytest.approx(6 * IN)
    # A value the file leaves out is set as written
    rate: Any = varied(PATENT, {"burners.firing_rate": "9000 Btu/hr/ft^3"})
    assert rate.burners.firing_rate.choice == "a variant"
    plain: Any = load(PATENT)
    assert plain.hardware.hinges.value == 3
    assert plain.burners.firing_rate is None


def test_a_file_of_no_known_kind_is_refused(tmp_path: Path) -> None:
    odd = tmp_path / "odd.yaml"
    odd.write_text("schema: 3\nkind: anagama\nname: x\nsources: {}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"odd\.yaml: no kind of kiln 'anagama'; there are: "):
        load(odd)


# The solid's helpers


def cube(name: str, x: float, size: float = 1.0, kind: str = "wall") -> KilnPart:
    return KilnPart(name, kind, "brick", box((x, 0.0, 0.0), (x + size, size, size)))


@pytest.mark.geometry
def test_parts_that_share_space_are_found_with_how_much() -> None:
    # b laps a by a quarter of a metre; c only touches b; d stands apart
    parts = (cube("a", 0.0), cube("b", 0.75), cube("c", 1.75), cube("d", 5.0))
    shared = overlaps(Solid(None, parts))
    assert [(a, b) for a, b, _ in shared] == [("a", "b")]
    assert shared[0][2] == pytest.approx(0.25)
    assert overlaps(Solid(None, parts[1:])) == []
    # A sliver under the least asked for is passed
    near = (cube("a", 0.0), cube("b", 1.0 - 1e-7))
    assert overlaps(Solid(None, near), least=1e-6) == []
    assert len(overlaps(Solid(None, near), least=1e-9)) == 1


@pytest.mark.geometry
def test_bodies_that_touch_are_one_piece() -> None:
    # 0 and 2 touch only through 1; 3 is 1 mm off; 4 is far away
    xs = (0.0, 1.0, 2.0, 3.001, 9.0)
    bodies = [cube(str(i), x).solid for i, x in enumerate(xs)]
    assert pieces(bodies) == [[0, 1, 2], [3], [4]]
    assert pieces(bodies, gap=0.002) == [[0, 1, 2, 3], [4]]
    assert pieces([bodies[4], bodies[0], bodies[1]]) == [[0], [1, 2]]
    assert pieces([]) == []


@pytest.mark.geometry
def test_a_part_is_in_one_solid_at_a_time() -> None:
    parts = (cube("a", 0.0), cube("b", 1.0), cube("door", 2.0, kind="door"))
    kiln = Solid(None, parts)
    assert len(kiln.compound.children) == 3
    # A second solid of the same bodies would take them out of the first: refused, by name
    without = Solid(None, parts[:2])
    with pytest.raises(ValueError, match=r"a, b: already part of another solid; .* fresh\(\)"):
        _ = without.compound
    # Fresh bodies are new ones: the view has its own, the kiln keeps all of its
    view = Solid(None, tuple(fresh(p) for p in parts[:2]))
    assert len(view.compound.children) == 2
    assert len(kiln.compound.children) == 3
    assert view.volume() == pytest.approx(2.0)
    assert all(p.solid.parent is view.compound for p in view.parts)
    # Moved as it is made new
    moved = fresh(parts[2], bd.Pos(0, 0, 3 * MM))
    assert pytest.approx(3.0) == moved.solid.bounding_box().min.Z / MM
    assert pytest.approx(0.0) == parts[2].solid.bounding_box().min.Z
    assert (moved.name, moved.kind, moved.material) == ("door", "door", "brick")
    assert moved.solid.volume == pytest.approx(parts[2].solid.volume)
    many = Solid(None, tuple(cube(str(i), float(i)) for i in range(5)))
    _ = many.compound
    with pytest.raises(ValueError, match=r"0, 1, 2 and others: already part of another solid"):
        _ = Solid(None, many.parts).compound


def test_design3_schema_and_cross_references() -> None:
    val_printed = Value(value="12 in", source="fig-1", band=("10 in", "14 in"), courses=3)
    assert val_printed.resolved_status() == "printed"
    val_scaled = Value(value="9 in", source="fig-1", status="scaled")
    assert val_scaled.resolved_status() == "scaled"
    val_choice = Value(value="4 in", choice="standard course", question="q-1")
    assert val_choice.resolved_status() == "choice"

    with pytest.raises(ValueError, match="courses must be at least 1"):
        Value(value="4 in", source="s", courses=0)

    fig = FigureSpec(
        title="Elevation",
        page="p.94",
        pdf="docs/research/kiln-reference.pdf",
        pdf_page=80,
        crop=(0.1, 0.2, 0.9, 0.8),
        kind="ortho-section",
        camera_side="left",
    )
    assert fig.state == "finished"

    with pytest.raises(ValueError, match="pdf_page must be >= 1"):
        FigureSpec(title="Bad", page="p.1", pdf_page=0, kind="schematic", camera_side="top")
    with pytest.raises(ValueError, match="crop must satisfy"):
        FigureSpec(
            title="Bad crop",
            page="p.1",
            crop=(0.5, 0.2, 0.5, 0.8),
            kind="schematic",
            camera_side="top",
        )

    q = QuestionSpec(ask="Height?", chooses=("36 in", "40 in"), taken="40 in", impact="Wall rise")
    u = UnmodeledItem(
        fact="Wood shelf props", source="fig-1", disposition="defer", why="Minor detail"
    )

    # Section subclass wrapper inside Resolved exercises _sources_exist
    class MiniSection(Strict):
        w: Value
        h: Value

    class MiniResolved(Resolved):
        schema_version: int  # type: ignore[assignment]
        sec: MiniSection

    ok = MiniResolved(
        schema_version=3,
        name="mini",
        sources={"s1": "book p.1"},
        figures={"fig-1": fig},
        questions={"q-1": q},
        unmodeled=(u,),
        sec=MiniSection(w=val_printed, h=val_choice),
    )
    assert ok.unmodeled[0].disposition == "defer"

    with pytest.raises(ValueError, match="source 'missing-fig' is not in the file's sources"):
        MiniResolved(
            schema_version=3,
            name="bad-src",
            sources={"s1": "book p.1"},
            sec=MiniSection(
                w=Value(value="1 in", source="missing-fig"), h=Value(value="1 in", choice="ok")
            ),
        )
    with pytest.raises(ValueError, match="question 'missing-q' is not in the file's questions"):
        MiniResolved(
            schema_version=3,
            name="bad-q",
            sources={"s1": "book p.1"},
            sec=MiniSection(
                w=Value(value="1 in", source="s1"),
                h=Value(value="1 in", choice="ok", question="missing-q"),
            ),
        )
    with pytest.raises(ValueError, match="unmodeled: source 'missing-fig' is not in the file's"):
        MiniResolved(
            schema_version=3,
            name="bad-u",
            sources={"s1": "book p.1"},
            unmodeled=(
                UnmodeledItem(fact="f", source="missing-fig", disposition="out-of-scope", why="w"),
            ),
            sec=MiniSection(w=Value(value="1 in", source="s1"), h=Value(value="1 in", choice="ok")),
        )


@pytest.mark.geometry
def test_overlaps_and_pieces_non_box_shapes() -> None:
    assert overlaps(Solid(None, ())) == []
    cyl_a = KilnPart("ca", "wall", "brick", bd.Pos(0, 0, 0) * bd.Cylinder(radius=1.0, height=2.0))
    cyl_b = KilnPart("cb", "wall", "brick", bd.Pos(1.5, 0, 0) * bd.Cylinder(radius=1.0, height=2.0))
    cyl_c = KilnPart("cc", "wall", "brick", bd.Pos(2.5, 0, 0) * bd.Cylinder(radius=1.0, height=2.0))
    cyl_far = KilnPart(
        "cf", "wall", "brick", bd.Pos(10.0, 0, 0) * bd.Cylinder(radius=1.0, height=2.0)
    )
    # Orthogonal Z-offset non-overlapping cylinders test o1/o2 quick rejects and solid union
    cyl_z = KilnPart("cz", "wall", "brick", bd.Pos(0, 0, 5.0) * bd.Cylinder(radius=1.0, height=2.0))
    ov = overlaps(Solid(None, (cyl_a, cyl_b, cyl_z, cyl_far)))
    assert len(ov) == 1
    assert ov[0][0] == "ca"
    assert ov[0][1] == "cb"

    # Diamond/cycle in pieces exercises path compression + already-same-root skip in non_box_pairs
    c_mid_top = KilnPart(
        "ct", "wall", "brick", bd.Pos(1.25, 0.5, 0) * bd.Cylinder(radius=1.0, height=2.0)
    )
    # Put chain reversed so rb < ra hits both union directions
    grp = pieces([cyl_far.solid, cyl_c.solid, cyl_b.solid, c_mid_top.solid, cyl_a.solid])
    assert sorted(sorted(g) for g in grp) == [[0], [1, 2, 3, 4]]
