"""One-command geometric, sheet-clash, figure-overlay, and photo verification for Design 3.

uv.exe run --with pymupdf python scripts/modeling/verify_pack.py examples/resolved/bidai.yaml
uv.exe run python scripts/modeling/verify_pack.py examples/resolved/skutt-km-1227-3.yaml
"""

from __future__ import annotations

import contextlib
import importlib
import importlib.util
import io
import math
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from PIL import Image

from kilndesigner.resolved.build import kind_of, load
from kilndesigner.resolved.drawing import geometry_label_clashes, label_clashes, outside_view
from kilndesigner.resolved.solid import MM, Solid, box, fresh, overlaps, pieces

ROOT = Path(__file__).resolve().parents[2]
NON_STRUCTURAL = frozenset({"overcoat", "fill", "bank", "hillside"})
DETACHED_FIXTURES = frozenset({"steel", "hardware", "burner", "manifold", "damper"})
ENCLOSING_KINDS = frozenset(
    {
        "floor",
        "wall",
        "wall-brick",
        "arch",
        "firebox",
        "lid",
        "door",
        "front",
        "face-arch",
        "extension",
        "port-block",
        "surround",
        "cap",
        "pier",
        "skewback",
        "wall-backup",
        "arch-backup",
        "plug",
    }
)

_CAMERA_DIRS: dict[str, tuple[float, float, float]] = {
    "front": (0.0, -1.0, 0.22),
    "back": (0.0, 1.0, 0.22),
    "left": (-1.0, 0.0, 0.18),
    "right": (1.0, 0.0, 0.18),
    "top": (0.0, -0.15, 1.0),
    "oblique-front-left": (-0.75, -0.80, 0.35),
    "oblique-front-right": (0.75, -0.80, 0.35),
    "oblique-rear-left": (-0.75, 0.80, 0.35),
    "oblique-rear-right": (0.75, 0.80, 0.35),
    "interior": (-0.35, -0.45, 0.15),
}


def _load_tool(name: str) -> ModuleType:
    path = Path(__file__).with_name(f"{name}.py")
    spec = importlib.util.spec_from_file_location(f"modeling_tool_{name}", path)
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def camera_vectors(
    camera_side: str,
    bbox_min: tuple[float, float, float],
    bbox_max: tuple[float, float, float],
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Return ``(eye, look_at)`` in metres matching a figure's declared ``camera_side``."""
    look = (
        0.5 * (bbox_min[0] + bbox_max[0]),
        0.5 * (bbox_min[1] + bbox_max[1]),
        0.5 * (bbox_min[2] + bbox_max[2]),
    )
    span = max(
        bbox_max[0] - bbox_min[0],
        bbox_max[1] - bbox_min[1],
        bbox_max[2] - bbox_min[2],
        1.0,
    )
    dx, dy, dz = _CAMERA_DIRS.get(camera_side, _CAMERA_DIRS["oblique-front-left"])
    norm = math.hypot(dx, dy, dz)
    dist = 1.8 * span if camera_side == "interior" else 2.6 * span
    eye = (
        look[0] + dx / norm * dist,
        look[1] + dy / norm * dist,
        look[2] + dz / norm * dist,
    )
    return eye, look


def _render_3d_view(
    kiln_solid: Solid[Any],
    eye: tuple[float, float, float],
    look_at: tuple[float, float, float],
    title: str,
    out_png: Path,
) -> None:
    fig = Figure(figsize=(8, 7), dpi=140, facecolor="white")
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    outside_view(ax, kiln_solid, eye, look_at, title)
    fig.savefig(out_png, dpi=140, bbox_inches="tight")
    fig.clear()


def _render_pdf_crop(
    pdf_path: Path, pdf_page_1based: int, crop: list[float], out_png: Path
) -> None:
    pymupdf: Any = importlib.import_module("pymupdf")
    with pymupdf.open(pdf_path) as doc:
        page = doc[pdf_page_1based - 1]
        r = page.rect
        x0, y0, x1, y1 = crop
        clip = pymupdf.Rect(
            r.x0 + x0 * r.width,
            r.y0 + y0 * r.height,
            r.x0 + x1 * r.width,
            r.y0 + y1 * r.height,
        )
        pix = page.get_pixmap(dpi=520, clip=clip)
        pix.save(out_png)


def _stitch_side_by_side(panels: list[Path], out_png: Path) -> None:
    height = 1000
    gap = 20
    loaded: list[Image.Image] = []
    for p in panels:
        im = Image.open(p).convert("RGB")
        w, h = im.size
        loaded.append(im.resize((max(1, round(w * height / h)), height), Image.Resampling.LANCZOS))
    total_w = sum(im.width for im in loaded) + gap * (len(loaded) - 1)
    sheet = Image.new("RGB", (total_w, height), "white")
    x = 0
    for im in loaded:
        sheet.paste(im, (x, 0))
        x += im.width + gap
    sheet.save(out_png)


def _probe_hits_any(probe: Any, items: list[tuple[Any, Any]]) -> bool:
    pbb = probe.bounding_box()
    for p, bb in items:
        if (
            bb.max.X <= pbb.min.X + 1e-6
            or pbb.max.X <= bb.min.X + 1e-6
            or bb.max.Y <= pbb.min.Y + 1e-6
            or pbb.max.Y <= bb.min.Y + 1e-6
            or bb.max.Z <= pbb.min.Z + 1e-6
            or pbb.max.Z <= bb.min.Z + 1e-6
        ):
            continue
        inter = p.solid & probe
        if sum(s.volume for s in inter.solids()) > 1.0:
            return True
    return False


def check_enclosure(built: Solid[Any]) -> list[str]:
    """Detect missing roofs, stair-stepped dome slits, or open arch gable ends via ray probes."""
    enclosing = [p for p in built.parts if p.kind in ENCLOSING_KINDS]
    if not enclosing:
        return []
    boxes = [(p, p.solid.bounding_box()) for p in enclosing]
    by0 = min(bb.min.Y / MM for _, bb in boxes)
    by1 = max(bb.max.Y / MM for _, bb in boxes)
    if by1 - by0 <= 0.1:
        return []
    leaks: list[str] = []
    half_ray = 0.01  # 20 mm x 20 mm cross-section
    for yf in (0.18, 0.34, 0.50, 0.66, 0.82):
        ys = by0 + yf * (by1 - by0)
        slice_items = [
            (p, bb) for p, bb in boxes if (bb.min.Y / MM - 0.05) <= ys <= (bb.max.Y / MM + 0.05)
        ]
        if not slice_items:
            continue
        lx0 = min(bb.min.X / MM for _, bb in slice_items)
        lx1 = max(bb.max.X / MM for _, bb in slice_items)
        lz0 = min(bb.min.Z / MM for _, bb in slice_items)
        lz1 = max(bb.max.Z / MM for _, bb in slice_items)
        span_x = lx1 - lx0
        span_z = lz1 - lz0
        if span_x <= 0.1 or span_z <= 0.1:
            continue
        xm = 0.5 * (lx0 + lx1)
        z_up0 = lz0 + 0.48 * span_z
        z_up1 = lz1 + 0.15
        for xf in (-0.14, 0.14):
            xs = xm + xf * span_x
            ray = box((xs - half_ray, ys - half_ray, z_up0), (xs + half_ray, ys + half_ray, z_up1))
            if not _probe_hits_any(ray, slice_items):
                leaks.append(f"open top at x={xs:.2f} m, y={ys:.2f} m (above z={z_up0:.2f} m)")
    for yf in (0.25, 0.50, 0.75):
        ys = by0 + yf * (by1 - by0)
        slice_items = [
            (p, bb) for p, bb in boxes if (bb.min.Y / MM - 0.05) <= ys <= (bb.max.Y / MM + 0.05)
        ]
        if not slice_items:
            continue
        lx0 = min(bb.min.X / MM for _, bb in slice_items)
        lx1 = max(bb.max.X / MM for _, bb in slice_items)
        lz0 = min(bb.min.Z / MM for _, bb in slice_items)
        lz1 = max(bb.max.Z / MM for _, bb in slice_items)
        span_x = lx1 - lx0
        span_z = lz1 - lz0
        if span_x <= 0.1 or span_z <= 0.1:
            continue
        xm = 0.5 * (lx0 + lx1)
        zs = lz0 + 0.68 * span_z
        ray_l = box((lx0 - 0.12, ys - half_ray, zs - half_ray), (xm, ys + half_ray, zs + half_ray))
        if not _probe_hits_any(ray_l, slice_items):
            # Ignore a narrow intentional circular port flanked on both sides by solid wall
            y_lo, y_hi = max(by0 + 0.01, ys - 0.10), min(by1 - 0.01, ys + 0.10)
            flank_l1 = box(
                (lx0 - 0.12, y_lo - half_ray, zs - half_ray), (xm, y_lo + half_ray, zs + half_ray)
            )
            flank_l2 = box(
                (lx0 - 0.12, y_hi - half_ray, zs - half_ray), (xm, y_hi + half_ray, zs + half_ray)
            )
            if not (
                _probe_hits_any(flank_l1, slice_items) and _probe_hits_any(flank_l2, slice_items)
            ):
                leaks.append(f"open left side at y={ys:.2f} m, z={zs:.2f} m")
        ray_r = box((xm, ys - half_ray, zs - half_ray), (lx1 + 0.12, ys + half_ray, zs + half_ray))
        if not _probe_hits_any(ray_r, slice_items):
            y_lo, y_hi = max(by0 + 0.01, ys - 0.10), min(by1 - 0.01, ys + 0.10)
            flank_r1 = box(
                (xm, y_lo - half_ray, zs - half_ray), (lx1 + 0.12, y_lo + half_ray, zs + half_ray)
            )
            flank_r2 = box(
                (xm, y_hi - half_ray, zs - half_ray), (lx1 + 0.12, y_hi + half_ray, zs + half_ray)
            )
            if not (
                _probe_hits_any(flank_r1, slice_items) and _probe_hits_any(flank_r2, slice_items)
            ):
                leaks.append(f"open right side at y={ys:.2f} m, z={zs:.2f} m")
    return leaks


def _render_6view_proof(built: Solid[Any], out_png: Path) -> None:
    """Render 6-view contact sheet (front, back, left, right, top, oblique) onto one PNG."""
    bbox = built.compound.bounding_box()
    bmin = (float(bbox.min.X) / MM, float(bbox.min.Y) / MM, float(bbox.min.Z) / MM)
    bmax = (float(bbox.max.X) / MM, float(bbox.max.Y) / MM, float(bbox.max.Z) / MM)
    views = ("front", "back", "left", "right", "top", "oblique-front-right")
    fig = Figure(figsize=(15.0, 9.5), dpi=130, facecolor="white")
    FigureCanvasAgg(fig)
    for idx, side in enumerate(views, start=1):
        ax = fig.add_subplot(2, 3, idx)
        eye, look = camera_vectors(side, bmin, bmax)
        outside_view(ax, built, eye, look, side.upper())
    fig.subplots_adjust(left=0.02, right=0.98, top=0.95, bottom=0.02, wspace=0.06, hspace=0.14)
    fig.savefig(out_png, dpi=130, bbox_inches="tight")
    fig.clear()


def verify_kiln(
    design_path: Path,
    *,
    out_dir: Path | None = None,
    skip_pdf: bool = False,
    render_proof: bool | None = None,
) -> tuple[bool, Path]:
    """Run all automated geometry, sheet, figfit, photo, and contact-sheet checks."""
    out = out_dir or (ROOT / "out" / design_path.stem / "verify")
    out.mkdir(parents=True, exist_ok=True)
    kiln = load(design_path)
    kind = kind_of(kiln)
    built = kind.solid(kiln)

    ov = overlaps(built)
    leaks = check_enclosure(built)
    full_groups = pieces([p.solid for p in built.parts])
    masonry_parts = [
        p for p in built.parts if p.kind not in NON_STRUCTURAL and p.kind not in DETACHED_FIXTURES
    ]
    masonry_groups = pieces([p.solid for p in masonry_parts]) if masonry_parts else full_groups

    proof_enabled = (not skip_pdf) if render_proof is None else render_proof
    if proof_enabled:
        _render_6view_proof(built, out / "proof-6views.png")

    sheet = kind.sheet(kiln, built)
    try:
        text_clashes = label_clashes(sheet)
        geom_clashes = geometry_label_clashes(sheet)
        sheet.savefig(out / "sheet.png", dpi=150, bbox_inches="tight")
    finally:
        sheet.clear()

    figfit_lines: list[str] = []
    photo_lines: list[str] = []
    beside_files: list[str] = []

    if not skip_pdf:
        anchor_paths: list[Path] = []
        reading_paths: list[Path] = []
        for f in kiln.figures.values():
            if f.anchors and ROOT / f.anchors not in anchor_paths:
                anchor_paths.append(ROOT / f.anchors)
            if f.readings and ROOT / f.readings not in reading_paths:
                reading_paths.append(ROOT / f.readings)

        if anchor_paths:
            figfit = _load_tool("figfit")
            for apath in anchor_paths:
                if not apath.is_file():
                    continue
                anchors: dict[str, Any] = yaml.safe_load(apath.read_text(encoding="utf-8"))
                pdf_file = ROOT / str(anchors["pdf"])
                if not pdf_file.is_file():
                    continue
                anchors["kiln"] = str(design_path)
                anchors["out"] = str(out / "figfit")
                for label, figure in dict(anchors.get("figures") or {}).items():
                    buf = io.StringIO()
                    with contextlib.redirect_stdout(buf):
                        figfit.check(anchors, label, figure, {}, False, built_solid=built)
                    for line in buf.getvalue().splitlines():
                        if "section lines:" in line or "overlay:" in line:
                            figfit_lines.append(line.strip())

        if reading_paths:
            photo = _load_tool("photo")
            for rpath in reading_paths:
                if not rpath.is_file():
                    continue
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    photo.check(rpath, design_path)
                for line in buf.getvalue().splitlines():
                    photo_lines.append(line.strip())

        photo_figs = {
            fid: f
            for fid, f in kiln.figures.items()
            if f.kind in ("photo-finished", "photo-in-progress") and f.pdf and f.pdf_page and f.crop
        }
        if photo_figs:
            box = built.compound.bounding_box()
            bmin = (float(box.min.X) / MM, float(box.min.Y) / MM, float(box.min.Z) / MM)
            bmax = (float(box.max.X) / MM, float(box.max.Y) / MM, float(box.max.Z) / MM)
            has_overcoat = any(p.kind == "overcoat" for p in built.parts)
            brick_solid = (
                Solid(
                    built.geometry,
                    tuple(fresh(p) for p in built.parts if p.kind != "overcoat"),
                )
                if has_overcoat
                else built
            )
            tmp_dir = out / "_panels"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            for fid, fig_spec in photo_figs.items():
                pdf_file = ROOT / str(fig_spec.pdf)
                if not pdf_file.is_file():
                    continue
                eye, look = camera_vectors(fig_spec.camera_side, bmin, bmax)
                crop_png = tmp_dir / f"{fid}-book.png"
                brick_png = tmp_dir / f"{fid}-brickwork.png"
                full_png = tmp_dir / f"{fid}-finished.png"
                crop_vals = list(fig_spec.crop or ())
                _render_pdf_crop(pdf_file, int(fig_spec.pdf_page or 1), crop_vals, crop_png)
                only_brick = has_overcoat and (
                    fig_spec.kind == "photo-in-progress"
                    or fig_spec.state == "in-progress"
                    or "before earth" in fig_spec.title.lower()
                )
                both_views = (
                    has_overcoat and not only_brick and fig_spec.camera_side.startswith("oblique")
                )
                panels = [crop_png]
                if only_brick or both_views:
                    _render_3d_view(
                        brick_solid,
                        eye,
                        look,
                        f"CAD brickwork ({fig_spec.camera_side})",
                        brick_png,
                    )
                    panels.append(brick_png)
                if not only_brick:
                    _render_3d_view(
                        built,
                        eye,
                        look,
                        f"CAD finished ({fig_spec.camera_side})",
                        full_png,
                    )
                    panels.append(full_png)
                contact = out / f"beside-{fid}.png"
                _stitch_side_by_side(panels, contact)
                beside_files.append(contact.name)

    passed = (
        len(ov) == 0
        and len(leaks) == 0
        and (
            len(full_groups) == 1
            or (
                any(p.kind in (NON_STRUCTURAL | DETACHED_FIXTURES) for p in built.parts)
                and len(masonry_groups) == 1
            )
        )
        and len(masonry_groups) == 1
        and len(text_clashes) == 0
        and len(geom_clashes) == 0
    )

    lines = [
        f"# Verification Summary: {kiln.name}",
        "",
        f"- **Design:** `{design_path}`",
        f"- **Verdict:** **{'PASS' if passed else 'FAIL'}**",
        f"- **Parts:** {len(built.parts)} (masonry core: {len(masonry_parts)})",
        f"- **Overlaps:** {len(ov)}",
        f"- **Enclosure leaks:** {len(leaks)}",
        f"- **Connected components (all parts):** {len(full_groups)}",
        f"- **Connected components (masonry core):** {len(masonry_groups)}",
        f"- **Sheet clashes:** {len(text_clashes)} text-vs-text, "
        f"{len(geom_clashes)} text-vs-masonry",
        f"- **Design 3 metadata:** {len(kiln.figures)} figures, {len(kiln.questions)} questions, "
        f"{len(kiln.unmodeled)} unmodeled",
        "",
    ]
    if ov:
        lines += ["## Overlaps", *(f"- {a} / {b}: {v:.6f} m³" for a, b, v in ov[:20]), ""]
    if leaks:
        lines += ["## Enclosure Leaks", *(f"- {lk}" for lk in leaks), ""]
    if text_clashes or geom_clashes:
        lines += [
            "## Sheet clashes",
            *(f"- text: `{a}` vs `{b}` ({area:.1f} px²)" for a, b, area in text_clashes),
            *(f"- masonry: `{lbl}` ({area:.1f} px²)" for lbl, area in geom_clashes),
            "",
        ]
    if figfit_lines:
        lines += ["## figfit Overlays", *(f"- {ln}" for ln in figfit_lines), ""]
    if photo_lines:
        lines += ["## photo.py Checks", *(f"- {ln}" for ln in photo_lines), ""]
    if beside_files:
        lines += ["## Camera-matched Contact Sheets", *(f"- `{name}`" for name in beside_files), ""]
    (out / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    return passed, out / "summary.md"


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print(__doc__)
        return 2
    skip_pdf = "--skip-pdf" in args
    out_dir: Path | None = None
    positional: list[str] = []
    i = 0
    while i < len(args):
        if args[i] == "--skip-pdf":
            i += 1
        elif args[i] == "--out" and i + 1 < len(args):
            out_dir = Path(args[i + 1])
            i += 2
        else:
            positional.append(args[i])
            i += 1
    if not positional:
        print(__doc__)
        return 2
    passed, summary_path = verify_kiln(Path(positional[0]), out_dir=out_dir, skip_pdf=skip_pdf)
    print(summary_path.read_text(encoding="utf-8"))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
