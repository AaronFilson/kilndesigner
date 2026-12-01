import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest

from kilndesigner import load_design
from kilndesigner.drawings import course_plan_svg, section_views, view_svg
from kilndesigner.masonry import plan_masonry
from kilndesigner.model import Kiln
from kilndesigner.plans import LAYING_WORDS, Plans, build_plans, plan_data
from kilndesigner.report import Report, design_report

EXAMPLES = Path(__file__).parents[2] / "examples"


@pytest.fixture(scope="module")
def kiln():  # type: ignore[no-untyped-def]
    return load_design(EXAMPLES / "electric-front-loader.yaml")


def test_sections_cut_the_right_parts(kiln) -> None:  # type: ignore[no-untyped-def]
    front, side, plan = section_views(kiln, element_rows=9, coil_mm=10)
    front_parts = {r.layer.split("/")[0] for r in front.rects}
    assert front_parts == {"floor", "left", "right", "roof"}
    side_parts = {r.layer.split("/")[0] for r in side.rects}
    assert side_parts == {"floor", "back", "door", "roof"}
    assert {r.layer.split("/")[0] for r in plan.rects} == {"left", "right", "back", "door"}
    # elements on the left and right walls show in section A–A; on the back wall in B–B
    assert len(front.circles) == 18
    assert len(side.circles) == 9


def test_svgs_are_well_formed(kiln) -> None:  # type: ignore[no-untyped-def]
    for view in section_views(kiln):
        ElementTree.fromstring(view_svg(view))
    for layer in plan_masonry(kiln).layers:
        root = ElementTree.fromstring(course_plan_svg(layer, us=True))
        rects = root.findall(".//{http://www.w3.org/2000/svg}rect")
        assert len(rects) == len(layer.pieces)


def test_plans_compile_and_are_deterministic(kiln, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    report = design_report(kiln)
    first = build_plans(kiln, report, dxf_path=tmp_path / "a.dxf")
    second = build_plans(kiln, report)
    assert first.pdf.startswith(b"%PDF")
    assert first.pdf == second.pdf
    assert first.pages_png == ()  # PNG pages only when a preview is asked for
    assert (tmp_path / "a.dxf").read_text(encoding="utf-8").startswith("  0\nSECTION")


def test_dxf_has_a_layer_per_part(kiln, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from ezdxf.filemanagement import readfile  # pyright: ignore[reportMissingTypeStubs]

    build_plans(kiln, design_report(kiln), dxf_path=tmp_path / "s.dxf")
    doc = readfile(tmp_path / "s.dxf")
    names = {layer.dxf.name for layer in doc.layers}
    assert "left_1-ifb-jm26" in names
    assert "dimensions" in names


def _data(kiln: Kiln, report: Report) -> dict[str, Any]:
    assert report.bom is not None
    return plan_data(kiln, report, plan_masonry(kiln), report.bom)


def _labels(rows: list[list[Any]]) -> list[str]:
    return [row[0] for row in rows]


def _row(rows: list[list[Any]], label: str) -> Any:
    (value,) = [row[1] for row in rows if row[0] == label]
    return value


def _titles(data: dict[str, Any]) -> list[str]:
    return [w["title"] for w in data["working"]]


@pytest.fixture(scope="module")
def hybrid() -> tuple[Kiln, Report]:
    kiln = load_design(EXAMPLES / "pnw-hybrid-crossdraft.yaml")
    return kiln, design_report(kiln)


@pytest.fixture(scope="module")
def hybrid_plans(hybrid: tuple[Kiln, Report]) -> Plans:
    return build_plans(*hybrid, preview_ppi=10)


def test_an_electric_kilns_plans_carry_its_summary_and_case(kiln) -> None:  # type: ignore[no-untyped-def]
    report = design_report(kiln)
    data = _data(kiln, report)
    summary = data["summary"]
    assert _labels(summary) == [
        "Chamber volume",
        "Materials (priced items)",
    ]
    assert _row(summary, "Chamber volume") == "7.03 ft³"  # 22.5 × 22.5 × 24 in
    assert report.bom is not None
    assert _row(summary, "Materials (priced items)") == report.bom.total_text()
    assert report.bom.total_text().startswith(f"${report.bom.total:,.0f}")
    assert {"faces", "elements", "gas"} & set(data) == set()
    assert data["paper"] == "us-letter"
    # A welded case, not a frame
    assert _titles(data) == ["Case"]


def test_a_dual_heat_kilns_plans_carry_its_frame_and_drawings(
    hybrid: tuple[Kiln, Report],
) -> None:
    kiln, report = hybrid
    data = _data(kiln, report)
    assert _titles(data) == ["Steel frame"]
    assert data["frame"]["rows"]


def test_castables_get_their_batches_schedule_and_working() -> None:
    kiln = load_design(EXAMPLES / "diy-castable-test-kiln.yaml")
    report = design_report(kiln)
    data = _data(kiln, report)
    castables = data["castables"]
    assert isinstance(castables, list)
    assert [c["name"] for c in castables] == [m.name for m in kiln.castables or []]
    for c, r in zip(castables, report.castables, strict=True):  # pyright: ignore[reportUnknownVariableType]
        # The batch: each ingredient, then the water
        assert [row[0] for row in c["batch"]] == [*(b.name for b in r.mix.batch), "Water"]
        assert c["batch"][-1][1] == r.mix.water
        assert _row(c["rows"], "Placed / batches") == f"{r.placed} / {r.batches}"
        assert len(c["schedule"]) == len(r.schedule)
        assert len(c["layers"]) == len(r.layers)
    titles = _titles(data)
    assert [t for t in titles if t.startswith("Castable: ")] == [
        f"Castable: {m.name}" for m in kiln.castables or []
    ]


def test_a_hybrids_plans_carry_its_drawings(
    hybrid: tuple[Kiln, Report], hybrid_plans: Plans
) -> None:
    kiln = hybrid[0]
    kinds = [d.kind for d in hybrid_plans.drawings]
    layers = plan_masonry(kiln).layers
    assert kinds == ["section"] * 3 + ["course plan"] * len(layers)
    sections = hybrid_plans.drawings[:3]
    assert [d.file for d in sections] == ["view-1.svg", "view-2.svg", "view-3.svg"]
    assert [d.title for d in sections] == [v.title for v in section_views(kiln)]
    for d, layer in zip(hybrid_plans.drawings[3:], layers, strict=True):
        cut = sum(1 for p in layer.pieces if not p.is_whole)
        assert d.title == layer.title()
        assert d.description == (
            f"{len(layer.courses)} courses of {LAYING_WORDS[layer.laying]}: "
            f"{len(layer.pieces) - cut} whole bricks and {cut} cut pieces."
        )
        assert d.svg == course_plan_svg(layer, us=True)
    for d in hybrid_plans.drawings:
        ElementTree.fromstring(d.svg)


def test_preview_pages_are_one_png_per_pdf_page(hybrid_plans: Plans) -> None:
    pages = len(re.findall(rb"/Type\s*/Page\b(?!s)", hybrid_plans.pdf))
    assert pages > 1
    assert len(hybrid_plans.pages_png) == pages
    assert all(p.startswith(b"\x89PNG\r\n\x1a\n") for p in hybrid_plans.pages_png)


def test_a_gas_kiln_compiles_with_its_castables_and_no_elements(tmp_path: Path) -> None:
    kiln = load_design(EXAMPLES / "diy-castable-test-kiln.yaml")
    plans = build_plans(kiln, design_report(kiln), dxf_path=tmp_path / "s.dxf")
    assert plans.pdf.startswith(b"%PDF")
    sections = [d for d in plans.drawings if d.kind == "section"]
    assert len(sections) == 3
    assert "<circle" not in "".join(d.svg for d in sections)  # no elements to draw
    assert not [d for d in plans.drawings if d.kind == "chart"]
    assert (tmp_path / "s.dxf").exists()


def test_round_kiln_builds_ring_course_plans() -> None:
    kiln = load_design(EXAMPLES / "round-electric.yaml")
    plans = build_plans(kiln, design_report(kiln))
    assert plans.pdf.startswith(b"%PDF")
    assert any(d.kind == "course plan" for d in plans.drawings)
