"""End-to-end verification of resolve_spec, benchmarks, and firing across all 85 design2 specs."""

from __future__ import annotations

import json

import pytest

from kilndesigner.v2.bom import bom_from_spec
from kilndesigner.v2.geometry import geometry_preview_from_spec
from kilndesigner.v2.reference_data import reference_kiln_ids
from kilndesigner.v2.report import design_spec, design_spec_with_firing
from kilndesigner.v2.resolve import resolve_spec
from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR, load_spec, reference_specs
from kilndesigner.v2.statics.from_spec import statics_from_spec

ALL_DESIGN2_PATHS = sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))
REFERENCE_SPECS = reference_specs()


def test_resolve_spec_keeps_strict_default_false() -> None:
    fast = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    strict_rep = design_spec(fast, run_firing=False)
    assert strict_rep.resolved is False
    assert strict_rep.choices == ()
    assert any(m.path == "heat.fuel" for m in strict_rep.missing)


def test_all_85_design2_specs_resolve_and_stand() -> None:
    ref_ids = set(reference_kiln_ids())
    assert len(ref_ids) == 52
    for path in ALL_DESIGN2_PATHS:
        raw = load_spec(path)
        res = resolve_spec(raw)
        geom = geometry_preview_from_spec(res.spec)
        assert len(geom.chambers) >= 1, path.name
        st = statics_from_spec(res.spec, allow_flat_roof=True)
        assert st.all_stand is True, f"{path.name}: stands={st.stands}, missing={st.missing}"
        bom = bom_from_spec(res.spec)
        assert bom.total_volume_m3 > 0.0, path.name


@pytest.mark.slow
@pytest.mark.parametrize("kiln_id", sorted(REFERENCE_SPECS))
def test_all_52_reference_kilns_fire_and_score_benchmarks(kiln_id: str) -> None:
    assert len(REFERENCE_SPECS) == 52
    spec = REFERENCE_SPECS[kiln_id]
    report, firing = design_spec_with_firing(
        spec,
        run_firing=True,
        resolve=True,
        n_rays=800,
    )
    assert report.resolved is True, kiln_id
    assert report.statics is not None, kiln_id
    assert report.statics.all_stand is True, kiln_id
    assert report.heat is not None, kiln_id
    assert firing is not None, f"{kiln_id}: firing did not run ({report.heat.missing})"
    assert len(firing.times) >= 2, kiln_id
    assert report.spatial_cones is not None, kiln_id
    assert len(report.benchmarks) >= 1, f"{kiln_id}: missing benchmarks"
    assert report.benchmarks[0]["metric"] == "standing"
    assert report.benchmarks[0]["status"] == "match"
    serialized = json.dumps(report.to_dict(), allow_nan=False)
    assert serialized
