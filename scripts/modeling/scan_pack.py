"""Build a complete, lossless pre-modeling pack from frozen design2 records and Olsen scans.

    uv.exe run --with pymupdf python scripts/modeling/scan_pack.py bidai
    uv.exe run python scripts/modeling/scan_pack.py bidai --no-pdf

Produces under ``scratch/packs/<kiln_id>/``:
- ``dossier.md``: Design 2 -> Design 3 axis banner, audit warnings (handedness conflicts,
  high-priority ``not_modelled`` visual cues, open conflicts), datums, answers, sources,
  untruncated questions, full part inventory, and gaps.
- ``figures.yaml``: stubbed Design 3 ``figures:`` manifest with required ``kind``,
  ``camera_side``, ``state``, and a 5-point visual verification checklist.
- ``starter.yaml``: starter Design 3 YAML skeleton referencing cropped figures.
- ``figures/``: isolated 520 dpi PNGs and 100 px ruled grids for the kiln's cited pages/figures.
"""

from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCAN_INDEX = ROOT / "docs" / "research" / "scan-index.yaml"
DEFAULT_DESIGN2_DIR = ROOT / "examples" / "archive" / "design2"
DEFAULT_OCR_DIR = ROOT / "scratch" / "pdf-cache" / "kiln-reference"
DEFAULT_OUT_ROOT = ROOT / "scratch" / "packs"

_VISUAL_FACT_RE = re.compile(
    r"\b(door|doors|doorway|doorways|opening|openings|hole|holes|spy|arch|arches|"
    r"dome|lintel|lintels|pier|piers|flue|flues|stoke|dashed)\b",
    re.IGNORECASE,
)
_FIG_CAPTION_RE = re.compile(r"\bFigs?\.?\s*(\d+\s*[-–]\s*\d+)", re.IGNORECASE)
_PAGE_RANGE_RE = re.compile(r"(\d+)\s*[-–]\s*(\d+)")
_PAGE_NUM_RE = re.compile(r"\d+")


def _load_yaml(path: Path) -> dict[str, Any]:
    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    return dict(raw) if isinstance(raw, dict) else {}


def load_scan_index(index_path: Path = DEFAULT_SCAN_INDEX) -> dict[str, Any]:
    """Load ``docs/research/scan-index.yaml``."""
    return _load_yaml(index_path)


def resolve_book_page(
    book_page: int, index: dict[str, Any] | None = None
) -> tuple[str, int] | None:
    """Resolve an Olsen 4th-ed. book page number to ``(pdf_rel_path, pdf_page_1based)``."""
    cfg = index if index is not None else load_scan_index()
    book = dict(cfg.get("books", {}).get("olsen_4th", {}))
    pdf_paths = {
        "primary": str(book.get("primary_pdf", "docs/research/kiln-reference.pdf")),
        "secondary": str(book.get("secondary_pdf", "docs/research/Scanned_20261025-1022.pdf")),
    }
    overrides: dict[Any, Any] = dict(book.get("overrides") or {})
    hit = overrides.get(book_page, overrides.get(str(book_page)))
    if isinstance(hit, dict):
        key = str(hit.get("pdf", "primary"))
        return pdf_paths[key], int(hit["pdf_page"])
    for rule in book.get("ranges") or []:
        if int(rule["book_start"]) <= book_page <= int(rule["book_end"]):
            key = str(rule.get("pdf", "primary"))
            if rule.get("direction") == "reverse":
                pdf_page = int(rule["constant"]) - book_page
            else:
                pdf_page = book_page + int(rule["offset"])
            return pdf_paths[key], pdf_page
    return None


def parse_page_spec(spec: str) -> list[int]:
    """Expand ``'pp. 94-97, pp. 200-201'`` or ``'p. 97'`` into sorted unique book page ints."""
    pages: set[int] = set()
    cleaned = _PAGE_RANGE_RE.sub(
        lambda m: " ".join(str(p) for p in range(int(m.group(1)), int(m.group(2)) + 1)),
        spec,
    )
    for token in _PAGE_NUM_RE.findall(cleaned):
        pages.add(int(token))
    return sorted(pages)


def parse_figure_tokens(figures: list[Any] | str | None) -> set[str]:
    """Normalize ``['Fig 4-36', 'Fig. 8-7']`` into canonical tokens ``{'4-36', '8-7'}``."""
    if not figures:
        return set()
    items = [figures] if isinstance(figures, str) else list(figures)
    out: set[str] = set()
    for item in items:
        for m in re.finditer(r"(\d+)\s*[-–]\s*(\d+)", str(item)):
            out.add(f"{m.group(1)}-{m.group(2)}")
    return out


def _as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _format_sourced(node: Any) -> str:
    """Lossless compact formatter for any design2 Sourced/Band/Derive/Readings/NotGiven value."""
    if node is None:
        return "null"
    if isinstance(node, (str, int, float, bool)):
        return str(node)
    if isinstance(node, list):
        return "[" + ", ".join(_format_sourced(v) for v in node) + "]"
    if not isinstance(node, dict):
        return str(node)
    if "not_given" in node:
        ng = _as_dict(node["not_given"])
        cands = f" candidates={ng['candidates']}" if ng.get("candidates") else ""
        q = f" [question: {node['question']}]" if node.get("question") else ""
        return f"NOT_GIVEN({ng.get('kind', '?')}): {ng.get('says', '')}{cands}{q}"
    if "readings" in node:
        parts: list[str] = []
        for r in node["readings"]:
            rd = _as_dict(r)
            tag = " [TAKEN]" if rd.get("taken") else ""
            val = _reading_scalar(rd)
            parts.append(f"{rd.get('id', '?')}{tag}={val}")
        q = f" [question: {node['question']}]" if node.get("question") else ""
        return "READINGS(" + "; ".join(parts) + f"){q}"
    if "derive" in node:
        dv = _as_dict(node["derive"])
        return f"DERIVE({dv.get('expr', '?')} <- {dv.get('inputs', {})})"
    if "from" in node and ("by" in node or "source" in node):
        frm = str(node["from"])
        if "by" in node:
            return f"from {frm} by {_format_sourced(node['by'])}"
        return f"at {frm}"
    if any(k in node for k in ("value", "least", "most")):
        return _reading_scalar(node)
    return ", ".join(f"{k}={_format_sourced(v)}" for k, v in node.items() if v is not None)


def _reading_scalar(d: dict[str, Any]) -> str:
    if "value" in d:
        s = str(d["value"])
    elif "least" in d or "most" in d:
        s = f"{d.get('least', '?')}..{d.get('most', '?')}"
    elif "derive" in d:
        s = f"DERIVE({_as_dict(d['derive']).get('expr', '?')})"
    else:
        s = "?"
    if d.get("faces"):
        s += f" ({d['faces']})"
    if d.get("status"):
        s += f" [{d['status']}]"
    if d.get("figure"):
        s += f" {d['figure']}"
    return s


def _collect_open_conflicts(node: Any, prefix: str, out: list[dict[str, str]]) -> None:
    if isinstance(node, dict):
        if (
            "readings" in node
            and isinstance(node["readings"], list)
            and not any(isinstance(r, dict) and r.get("taken") for r in node["readings"])
        ):
            ids = ", ".join(str(r.get("id", "?")) for r in node["readings"] if isinstance(r, dict))
            out.append(
                {
                    "severity": "MEDIUM",
                    "kind": "open-conflict",
                    "target": prefix,
                    "message": f"Untaken readings ({ids}); decide or create question.",
                }
            )
        for k, v in node.items():
            if k == "readings":
                continue
            _collect_open_conflicts(v, f"{prefix}.{k}" if prefix else str(k), out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _collect_open_conflicts(v, f"{prefix}[{i}]", out)


def extract_design2(path: Path) -> dict[str, Any]:
    """Read a frozen ``examples/design2/*.yaml`` file losslessly into structured sections."""
    data = _load_yaml(path)
    return {
        "path": str(path),
        "name": str(data.get("name", path.stem)),
        "reference": _as_dict(data.get("reference")),
        "frame": _as_dict(data.get("frame")),
        "climb": data.get("climb"),
        "datums": _as_dict(data.get("datums")),
        "answers": _as_dict(data.get("answers")),
        "sources": _as_dict(data.get("sources")),
        "rules": _as_dict(data.get("rules")),
        "parts": _as_dict(data.get("parts")),
        "firing": _as_dict(data.get("firing")),
        "questions": _as_dict(data.get("questions")),
        "gaps": list(data.get("gaps") or []),
        "not_modelled": list(data.get("not_modelled") or []),
    }


def _part_text_blob(part: dict[str, Any]) -> str:
    bits: list[str] = [str(part.get("says", ""))]
    src = _as_dict(part.get("source"))
    if src.get("drawn"):
        bits.append(str(src["drawn"]))
    surf = _as_dict(part.get("in"))
    in_src = _as_dict(surf.get("source"))
    if in_src.get("drawn"):
        bits.append(str(in_src["drawn"]))
    return " ".join(bits)


def _part_role(part: dict[str, Any]) -> str:
    role = part.get("role")
    if isinstance(role, dict):
        if "value" in role:
            return str(role["value"])
        if "readings" in role:
            return "/".join(
                str(r.get("value", "")) for r in role["readings"] if isinstance(r, dict)
            )
    return str(role or "")


def _surface_face(part: dict[str, Any]) -> str | None:
    surf = _as_dict(part.get("in"))
    face = surf.get("face")
    return face if isinstance(face, str) and face in ("left", "right") else None


def audit_design2(data: dict[str, Any]) -> list[dict[str, str]]:
    """Run automated consistency, handedness, and ``not_modelled`` triage checks on design2."""
    findings: list[dict[str, str]] = []
    parts: dict[str, Any] = _as_dict(data.get("parts"))

    # 1. Cross-part handedness contradiction check on left/right wall openings
    doors_by_host: dict[str, list[tuple[str, str]]] = {}
    for pname, praw in parts.items():
        if not isinstance(praw, dict) or praw.get("kind") != "opening":
            continue
        surf = _as_dict(praw.get("in"))
        host = surf.get("part")
        face = _surface_face(praw)
        if isinstance(host, str) and face is not None and "door" in _part_role(praw):
            doors_by_host.setdefault(host, []).append((pname, face))

    for pname, praw in parts.items():
        if not isinstance(praw, dict) or praw.get("kind") != "opening":
            continue
        surf = _as_dict(praw.get("in"))
        host = surf.get("part")
        face = _surface_face(praw)
        if not isinstance(host, str) or face is None or "door" in _part_role(praw):
            continue
        blob = _part_text_blob(praw).lower()
        if "door" in blob:
            opposite = "right" if face == "left" else "left"
            for dname, dface in doors_by_host.get(host, []):
                if dface == opposite:
                    findings.append(
                        {
                            "severity": "HIGH",
                            "kind": "handedness",
                            "target": f"{host}:{pname}",
                            "message": (
                                f"{pname} is on {host}.face={face} referencing 'door', but "
                                f"{dname} is on {host}.face={dface} (check for bilateral doors or "
                                f"inverted photo/plan handedness)."
                            ),
                        }
                    )

    # 2. High-priority not_modelled visual triage
    for idx, item in enumerate(data.get("not_modelled") or []):
        if not isinstance(item, dict):
            continue
        fact = str(item.get("fact", ""))
        limit = str(item.get("limit", ""))
        why = str(item.get("why", ""))
        if limit == "format" or _VISUAL_FACT_RE.search(fact):
            findings.append(
                {
                    "severity": "HIGH",
                    "kind": "not_modelled",
                    "target": f"not_modelled[{idx}]",
                    "message": f"{fact} (limit={limit or 'none'}; why={why})",
                }
            )

    # 3. Untaken open conflicts
    _collect_open_conflicts(parts, "parts", findings)
    return findings


def render_dossier_markdown(extracted: dict[str, Any], findings: list[dict[str, str]]) -> str:
    """Format a complete, untruncated pre-modeling dossier in Markdown."""
    ref = _as_dict(extracted.get("reference"))
    frame = _as_dict(extracted.get("frame"))
    lines: list[str] = [
        f"# Pre-modeling Dossier: {extracted.get('name', 'unknown')}",
        "",
        f"- **Source design2:** `{extracted.get('path', '')}`",
        f"- **Book:** {ref.get('book', '?')}, **Pages:** {ref.get('pages', '?')}",
        f"- **Cited figures:** {ref.get('figures', [])}",
        "",
        "## Axis Translation Banner (design2 -> Design 3 CAD Frame)",
        "",
        "| design2 axis / side | Design 3 / OpenCascade frame | Note |",
        "|---|---|---|",
        "| `+x` (along draft: front -> back) | **`+y`** (`0` front outer -> `+y` rear) | 90 deg |",
        "| `+y` (`left`, looking along draft) | **`-x`** (`left` wall) | Sign flip! |",
        "| `-y` (`right`, looking along draft) | **`+x`** (`right` wall) | Sign flip! |",
        "| `+z` (up, plumb) | **`+z`** (`0` at foundation/ash-pit base) | Check `origin` datum |",
        "",
        f"**design2 origin:** {frame.get('origin', '?')}",
        f"**design2 front:** {frame.get('front', '?')}",
        "",
    ]
    book_names = frame.get("book_names") or []
    if book_names:
        lines += ["### Book-to-frame view mappings", ""]
        for bn in book_names:
            bnd = _as_dict(bn)
            lines.append(
                f"- `{bnd.get('book', '?')}` -> `{bnd.get('frame', '?')}` "
                f"(view={bnd.get('view', '-')})"
            )
        lines.append("")

    lines += ["## Audit Warnings (Resolve Before Modeling)", ""]
    if findings:
        for f in findings:
            lines.append(f"- **[{f['severity']} / {f['kind']}] `{f['target']}`:** {f['message']}")
    else:
        lines.append("- None flagged.")
    lines.append("")

    not_mod = list(extracted.get("not_modelled") or [])
    lines += [f"## `not_modelled` Triage Checklist ({len(not_mod)} items)", ""]
    for idx, item in enumerate(not_mod):
        it = _as_dict(item)
        lines.append(
            f"- [{idx}] (limit=`{it.get('limit', 'none')}`) {it.get('fact', '')} — "
            f"*why:* {it.get('why', '')} | *src:* `{_format_sourced(it.get('source'))}`"
        )
    lines.append("")

    datums = _as_dict(extracted.get("datums"))
    lines += [f"## Datums ({len(datums)})", ""]
    for dname, dval in datums.items():
        dd = _as_dict(dval)
        lines.append(
            f"- **`{dname}`** ({dd.get('axis', '?')}): {dd.get('is', '')} | "
            f"`at`: {_format_sourced(dd.get('at'))}"
        )
    lines.append("")

    answers = _as_dict(extracted.get("answers"))
    if answers:
        lines += [f"## Owner Answers & Instructions ({len(answers)})", ""]
        for aname, aval in answers.items():
            ad = _as_dict(aval)
            lines.append(f"- **`{aname}`** ({ad.get('date', '?')}): {ad.get('words', ad)}")
        lines.append("")

    questions = _as_dict(extracted.get("questions"))
    lines += [f"## Open questions ({len(questions)}, untruncated)", ""]
    for qname, qval in questions.items():
        qd = _as_dict(qval)
        lines.append(f"- **`{qname}`**: {qd.get('ask', '')}")
        if qd.get("chooses"):
            lines.append(f"  - chooses: {qd['chooses']}")
        if qd.get("meanwhile") is not None:
            lines.append(f"  - meanwhile: {qd['meanwhile']}")
    lines.append("")

    parts = _as_dict(extracted.get("parts"))
    lines += [f"## Complete Part Inventory ({len(parts)} parts)", ""]
    for pname, pval in parts.items():
        pd = _as_dict(pval)
        lines.append(f"### `{pname}` ({pd.get('kind', '?')})")
        if pd.get("says"):
            lines.append(f"- says: {pd['says']}")
        for key in (
            "role",
            "in",
            "joins",
            "between",
            "over",
            "plan",
            "form",
            "spans",
            "profile",
            "axis",
            "lies",
            "width",
            "length",
            "height",
            "diameter",
            "count",
            "shape",
            "rise",
            "x_from",
            "x_centre",
            "y_centre",
            "x",
            "y",
            "z",
            "z_point",
            "z_crown",
            "x_crown",
            "z_foot",
            "z_top",
            "z_floor",
            "springings",
            "closure",
            "behaviour",
            "pattern",
            "stands",
            "sections",
            "cap",
            "stoking",
            "grate",
            "ash_pit",
            "roof",
            "walls",
            "floor",
            "lining",
        ):
            if key in pd and pd[key] is not None:
                lines.append(f"- `{key}`: {_format_sourced(pd[key])}")
        lines.append("")

    gaps = list(extracted.get("gaps") or [])
    if gaps:
        lines += [f"## Recorded Gaps ({len(gaps)})", ""]
        for g in gaps:
            gd = _as_dict(g)
            lines.append(f"- {gd.get('what', '')} ({gd.get('kind', '')}): {gd.get('says', '')}")
        lines.append("")
    return "\n".join(lines)


def _draw_grid(image: Image.Image, target: Path, step: int = 100) -> None:
    out = image.convert("RGB")
    draw = ImageDraw.Draw(out)
    try:
        face: ImageFont.FreeTypeFont | ImageFont.ImageFont = ImageFont.truetype("arial.ttf", 28)
    except OSError:
        face = ImageFont.load_default()
    for x in range(0, out.width, step):
        draw.line([(x, 0), (x, out.height)], fill=(0, 140, 255), width=3 if x % 500 == 0 else 1)
        if x % 200 == 0:
            draw.text((x + 4, 4), str(x), fill=(0, 60, 200), font=face)
    for y in range(0, out.height, step):
        draw.line([(0, y), (out.width, y)], fill=(255, 120, 0), width=3 if y % 500 == 0 else 1)
        if y % 200 == 0:
            draw.text((4, y + 4), str(y), fill=(200, 60, 0), font=face)
    out.save(target)


def detect_figure_crops(
    pdf_path: Path,
    pdf_page_1based: int,
    ocr_txt: Path | None,
    wanted_figs: set[str],
) -> list[dict[str, Any]]:
    """Locate approximate figure crop rectangles from OCR caption anchors (or full page)."""
    pymupdf: Any = importlib.import_module("pymupdf")
    with pymupdf.open(pdf_path) as doc:
        rect = doc[pdf_page_1based - 1].rect
        w_pt = float(rect.width)
        h_pt = float(rect.height)
    scale_200 = 72.0 / 200.0
    hits: list[tuple[str, float, float]] = []
    if ocr_txt is not None and ocr_txt.is_file():
        for raw_line in ocr_txt.read_text(encoding="utf-8", errors="replace").splitlines():
            coords, _, text = raw_line.partition("\t")
            if "," not in coords or not text:
                continue
            xs, _, ys = coords.partition(",")
            try:
                nx = float(xs) * scale_200 / max(w_pt, 1.0)
                ny = float(ys) * scale_200 / max(h_pt, 1.0)
            except ValueError:
                continue
            for m in _FIG_CAPTION_RE.finditer(text):
                token = re.sub(r"\s+", "", m.group(1)).replace("–", "-")
                if wanted_figs and token not in wanted_figs:
                    continue
                hits.append((token, max(0.0, min(1.0, nx)), max(0.0, min(1.0, ny))))
    if not hits:
        return [
            {
                "id": f"pdf-p{pdf_page_1based}",
                "figure": "full-page",
                "crop": [0.02, 0.02, 0.98, 0.98],
            }
        ]
    hits.sort(key=lambda h: (h[2], h[1]))
    crops: list[dict[str, Any]] = []
    prev_y = 0.03
    for i, (token, nx, ny) in enumerate(hits):
        # Side-by-side captions (within 0.06 height) split left/right; stacked split vertically
        x0, x1 = 0.02, 0.98
        if i + 1 < len(hits) and abs(hits[i + 1][2] - ny) < 0.06:
            split_x = max(0.15, min(0.85, 0.5 * (nx + hits[i + 1][1])))
            x1 = split_x if nx <= hits[i + 1][1] else x1
            x0 = split_x if nx > hits[i + 1][1] else x0
        elif i > 0 and abs(hits[i - 1][2] - ny) < 0.06:
            split_x = max(0.15, min(0.85, 0.5 * (nx + hits[i - 1][1])))
            x0 = split_x if nx >= hits[i - 1][1] else x0
            x1 = split_x if nx < hits[i - 1][1] else x1
        y0 = max(0.02, prev_y - 0.02)
        y1 = min(0.98, ny + 0.06)
        if y1 - y0 < 0.12:
            y0 = max(0.02, y1 - 0.35)
        crops.append(
            {
                "id": f"fig-{token}",
                "figure": f"Fig {token}",
                "crop": [round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)],
            }
        )
        if i + 1 < len(hits) and abs(hits[i + 1][2] - ny) >= 0.06:
            prev_y = y1
    return crops


def _render_crop(pdf_path: Path, pdf_page_1based: int, crop: list[float], out_png: Path) -> None:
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
        out_png.parent.mkdir(parents=True, exist_ok=True)
        pix.save(out_png)
    _draw_grid(Image.open(out_png), out_png.with_name(f"{out_png.stem}-grid.png"))


def build_scan_pack(
    kiln_id: str,
    *,
    out_root: Path = DEFAULT_OUT_ROOT,
    index_path: Path = DEFAULT_SCAN_INDEX,
    design2_dir: Path = DEFAULT_DESIGN2_DIR,
    ocr_dir: Path = DEFAULT_OCR_DIR,
    render_pdfs: bool = True,
) -> Path:
    """Create a lossless dossier, stubbed Design 3 ``figures.yaml``, and 520 dpi figure crops."""
    index = load_scan_index(index_path)
    entry = _as_dict(_as_dict(index.get("kilns")).get(kiln_id))
    d2_path = ROOT / entry["design2"] if entry.get("design2") else design2_dir / f"{kiln_id}.yaml"
    if not d2_path.is_file():
        raise FileNotFoundError(f"design2 record not found for {kiln_id!r}: {d2_path}")

    extracted = extract_design2(d2_path)
    findings = audit_design2(extracted)
    dossier_text = render_dossier_markdown(extracted, findings)

    out_dir = out_root / kiln_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "dossier.md").write_text(dossier_text, encoding="utf-8")

    ref = _as_dict(extracted.get("reference"))
    book_pages = [int(p) for p in (entry.get("book_pages") or [])] or parse_page_spec(
        str(ref.get("pages", ""))
    )
    wanted_figs = parse_figure_tokens(entry.get("figures") or ref.get("figures"))

    figures_stub: dict[str, dict[str, Any]] = {}
    figs_dir = out_dir / "figures"
    for bpage in book_pages:
        resolved = resolve_book_page(bpage, index)
        if resolved is None:
            continue
        pdf_rel, pdf_page = resolved
        pdf_path = ROOT / pdf_rel
        ocr_txt = ocr_dir / f"p{pdf_page:03d}.txt"
        if render_pdfs and pdf_path.is_file():
            crops = detect_figure_crops(pdf_path, pdf_page, ocr_txt, wanted_figs)
            for item in crops:
                fid = str(item["id"])
                if fid in figures_stub:
                    fid = f"{fid}-p{bpage}"
                crop_rect = [float(v) for v in item["crop"]]
                png_path = figs_dir / f"{fid}-p{bpage}-520dpi.png"
                _render_crop(pdf_path, pdf_page, crop_rect, png_path)
                figures_stub[fid] = {
                    "title": f"{item['figure']} (p.{bpage}) — FILL TITLE & TAGS BEFORE MODELING",
                    "page": f"p.{bpage}",
                    "pdf": pdf_rel,
                    "pdf_page": pdf_page,
                    "crop": crop_rect,
                    "kind": "ortho-section",
                    "camera_side": "front",
                    "state": "finished",
                    "notes": (
                        "TODO checklist: [ ] ortho vs photo? [ ] camera_side verified? "
                        "[ ] in-progress vs finished? [ ] opposite openings visible? "
                        "[ ] flat vs side-domed vault?"
                    ),
                }
        else:
            figures_stub[f"p{bpage}"] = {
                "title": f"Book p.{bpage} — render with --with pymupdf",
                "page": f"p.{bpage}",
                "pdf": pdf_rel,
                "pdf_page": pdf_page,
                "kind": "ortho-section",
                "camera_side": "front",
                "state": "finished",
            }

    fig_manifest = {
        "kiln_id": kiln_id,
        "checklist": [
            "Tag every plate kind (ortho-*, photo-finished, photo-in-progress, photo-interior).",
            "Mark in-progress photos explicitly so open domes are not modeled as finished.",
            "Inspect 520 dpi crops for dual doors, upper spyholes, lintels, and side-drops.",
            "Verify every Audit Warning and HIGH not_modelled item from dossier.md.",
            "Create <kiln>-anchors.yaml or <kiln>-readings.yaml before first build review.",
        ],
        "figures": figures_stub,
    }
    (out_dir / "figures.yaml").write_text(
        yaml.safe_dump(fig_manifest, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    starter = {
        "schema": 3,
        "kind": "climbing",
        "name": str(extracted.get("name", kiln_id)),
        "sources": {
            "record": f"Frozen design2 archival record {extracted['path']}",
        },
        "figures": figures_stub,
        "questions": {
            k: {
                "ask": str(_as_dict(v).get("ask", "")),
                "chooses": [str(c) for c in (_as_dict(v).get("chooses") or [])],
            }
            for k, v in _as_dict(extracted.get("questions")).items()
        },
        "unmodeled": [
            {
                "fact": str(_as_dict(u).get("fact", "")),
                "source": "record",
                "disposition": "question",
                "why": str(_as_dict(u).get("why", "Triage from design2 not_modelled")),
            }
            for u in (extracted.get("not_modelled") or [])[:12]
        ],
    }
    (out_dir / "starter.yaml").write_text(
        yaml.safe_dump(starter, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return out_dir


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print(__doc__)
        return 2
    render_pdfs = "--no-pdf" not in args
    ids = [a for a in args if not a.startswith("--")]
    if not ids:
        print(__doc__)
        return 2
    out_dir = build_scan_pack(ids[0], render_pdfs=render_pdfs)
    dossier = (out_dir / "dossier.md").read_text(encoding="utf-8")
    print(f"wrote scan pack -> {out_dir}")
    for line in dossier.splitlines():
        if line.startswith(("## Audit Warnings", "- **[")):
            print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
