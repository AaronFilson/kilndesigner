"""Parts written as copies of others (ADR 0018): ``like`` copies another part of the same kind,
its own fields replacing the copy's; ``mirror: y`` reflects the copy across the frame's centre
line (y = 0). The copy is worked out in full when the design is read, so a correction to the part
it copies reaches it, and nothing is written twice (YAML anchors and merge keys are refused by the
loader).

A reflection negates every distance across the kiln from the origin, swaps a part's left and right
faces, a value's left and right faces (a size's named ends among them) and readings' sides, and
negates bearings. It reflects only
what it can: a position across the kiln measured from a datum, or from a part's y_centre, or a
derived distance across the kiln, is refused with the reason, so the part is written in full.
"""

from __future__ import annotations

import copy
from typing import Any

from kilndesigner.units import format_quantity, parse_quantity

KEPT = frozenset({"says", "source", "like", "mirror", "inherited"})
"""What a copy doesn't take from the part it copies: why it is in the design is its own."""

SWAP = {"left": "right", "right": "left", "flank-left": "flank-right", "flank-right": "flank-left"}


def expand_parts(parts: dict[str, Any]) -> dict[str, Any]:
    """The parts with every copy worked out in full, each copy's ``inherited`` naming the fields
    it takes from the part it copies (so what they rest on includes the copy's own source, A4)."""
    for name, raw in parts.items():
        if isinstance(raw, dict) and "inherited" in raw:
            raise ValueError(f"{name}: inherited is worked out when the design is read: omit it")
    out: dict[str, Any] = {}
    for name in parts:
        out[name] = _expanded(name, parts, [])
    return out


def _expanded(name: str, parts: dict[str, Any], busy: list[str]) -> Any:
    raw = parts[name]
    if not isinstance(raw, dict) or "like" not in raw:
        return raw
    if name in busy:
        raise ValueError(f"{name} copies itself: {' → '.join([*busy, name])}")
    like = raw["like"]
    if like not in parts:
        raise ValueError(f"{name} is like {like!r}, which isn't a part")
    base = _expanded(like, parts, [*busy, name])
    if not isinstance(base, dict) or base.get("kind") != raw.get("kind"):
        raise ValueError(f"{name} is like {like}, a part of another kind")
    if raw.get("mirror") not in (None, "y"):
        raise ValueError(f"{name}: mirror takes y, the frame's centre line")
    full = inherited(name, like, base, raw.get("mirror") == "y")
    own = set(raw)
    taken = {k: v for k, v in full.items() if k not in own}
    _refuse_borrowed(name, like, taken, parts)
    full.update(dict(raw.items()))
    full["inherited"] = tuple(sorted(k for k in taken if k != "kind"))
    return full


def inherited(name: str, like: str, base: dict[str, Any], mirror: bool) -> dict[str, Any]:
    """What a copy takes from the part it copies: its fields but ``KEPT``, reflected where it
    mirrors, and the base's name renamed to the copy's in every reference (c2-29): its faces,
    paths, derivation inputs, ``in.part``, joins and a size's named ends."""
    full: dict[str, Any] = {k: copy.deepcopy(v) for k, v in base.items() if k not in KEPT}
    if mirror:
        full = _reflect(full, f"{name} (mirroring {like})")
    words = _literal_words(str(base.get("kind")))
    return {
        k: v
        if like in words.get(k, frozenset()) and _plainly(v, like)
        else _rename(v, like, name, k)
        for k, v in full.items()
    }


def _plainly(v: Any, word: str) -> bool:
    """Whether a field holds the word itself (plain, or as its value), or a list of words holding
    it: a closed list's word that happens to be the part's name (a fuel named wood, an opening
    named mouth, an opening named vent whose roles also list vent, r4-11), never a reference
    (r3-10). A reference to the part copied names more than it (``mouth.width``)."""
    inner: Any = v.get("value") if isinstance(v, dict) else v  # pyright: ignore[reportUnknownMemberType]
    return inner == word or (isinstance(inner, list) and word in inner)


def _literal_words(kind: str) -> dict[str, frozenset[str]]:
    """The words of a closed list each field of a part of this kind takes (its ``Literal``'s,
    through ``Sourced`` and unions), so a copy leaves them as written (r3-10)."""
    from typing import Literal, get_args, get_origin

    from kilndesigner.design2.parts import Part

    def words(t: Any, seen: set[int]) -> set[str]:
        if id(t) in seen:
            return set()
        seen.add(id(t))
        inner = getattr(t, "__value__", None)
        if inner is not None and type(t).__name__ == "TypeAliasType":
            return words(inner, seen)
        if get_origin(t) is Literal:
            return {a for a in get_args(t) if isinstance(a, str)}
        meta = getattr(t, "__pydantic_generic_metadata__", None)
        args = meta["args"] if meta and meta.get("origin") is not None else get_args(t)
        out: set[str] = set()
        for a in args:
            out |= words(a, seen)
        return out

    union = get_args(get_args(Part.__value__)[0])
    for cls in union:
        if words(cls.model_fields["kind"].annotation, set()) == {kind}:
            return {f: frozenset(words(i.annotation, set())) for f, i in cls.model_fields.items()}
    return {}


WORDS = frozenset(
    {"printed", "reason", "says", "note", "words", "ask", "read", "meanwhile", "record", "what"}
    | {"why", "fact", "is", "origin", "spread", "against", "nominal_why", "rule", "expr", "book"}
)
"""Fields that hold words, never a reference: a copy's renaming leaves them as written."""


def _head(ref: str) -> str:
    for i, ch in enumerate(ref):
        if ch in ".#[":
            return ref[:i]
    return ref


def _rename(data: Any, old: str, new: str, key: str = "") -> Any:
    if isinstance(data, str):
        return new + data[len(old) :] if key not in WORDS and _head(data) == old else data
    if isinstance(data, list):
        return [_rename(x, old, new, key) for x in data]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(data, dict):
        return {str(k): _rename(v, old, new, str(k)) for k, v in data.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    return data


def _owners(raw: Any) -> list[str]:
    """The parts a part is in, on or joins: what it belongs to."""
    if not isinstance(raw, dict):
        return []
    out: list[str] = []
    host: Any = raw.get("in")  # pyright: ignore[reportUnknownMemberType]
    if isinstance(host, dict) and isinstance(host.get("part"), str):  # pyright: ignore[reportUnknownMemberType]
        out.append(str(host["part"]))  # pyright: ignore[reportUnknownArgumentType]
    joins: Any = raw.get("joins")  # pyright: ignore[reportUnknownMemberType]
    if isinstance(joins, list):
        out += [str(j) for j in joins if isinstance(j, str)]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(raw.get("within"), str):  # pyright: ignore[reportUnknownMemberType]
        out.append(str(raw["within"]))  # pyright: ignore[reportUnknownArgumentType]
    return out


def _refs(data: Any, key: str = "") -> list[str]:
    if isinstance(data, str):
        return [] if key in WORDS else [data]
    if isinstance(data, list):
        return [r for x in data for r in _refs(x, key)]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(data, dict):
        return [r for k, v in data.items() for r in _refs(v, str(k))]  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    return []


def _refuse_borrowed(name: str, like: str, taken: dict[str, Any], parts: dict[str, Any]) -> None:
    """A copy can't rename a reference to a part that belongs to its base (an opening in it, a
    flue joining it): which of its own is meant isn't written, so the copy is refused."""
    owned = {p for p, raw in parts.items() if p != name and like in _owners(raw)}
    for ref in _refs(taken):
        if _head(ref) in owned:
            raise ValueError(
                f"{name} is like {like}, but takes {like}'s reference to {ref!r}, which belongs to "
                f"{like}: a copy can't rename it, so write that field for {name}"
            )


def _negate(text: Any, where: str) -> Any:
    if isinstance(text, int | float) and not isinstance(text, bool):
        return -text
    if isinstance(text, str):
        q = parse_quantity(text)
        return format_quantity(-q)
    raise ValueError(f"{where}: a mirror reflects a written distance, not {text!r}")


def _reflect_gap(gap: Any, where: str) -> Any:
    """A place or a distance not given, reflected: not given still (final-fixes item 11), its
    candidates reflected with it (a distance negated, a side swapped)."""
    if not isinstance(gap, dict) or not isinstance(gap.get("candidates"), list):
        return gap
    out: list[Any] = []
    for c in gap["candidates"]:  # pyright: ignore[reportUnknownVariableType]
        if isinstance(c, str) and c in SWAP:
            out.append(SWAP[c])
            continue
        try:
            out.append(_negate(c, where))
        except ValueError:
            out.append(c)  # a candidate that isn't a distance (a part, a face) stays as it is
    return {**gap, "candidates": out}  # pyright: ignore[reportUnknownArgumentType]


def _reflect_value(v: Any, where: str) -> Any:
    """A distance across the kiln, negated: a point, a band (its ends and their sources swapped),
    readings; not given, still not given."""
    if not isinstance(v, dict):
        return _negate(v, where)
    out: dict[str, Any] = dict(v)  # pyright: ignore[reportUnknownArgumentType]
    if "derive" in out or "same_as" in out:
        raise ValueError(f"{where}: a mirror can't reflect a derived distance; write it in full")
    if "not_given" in out:
        out["not_given"] = _reflect_gap(out["not_given"], where)
    if "value" in out:
        out["value"] = _negate(out["value"], where)
    lo, hi = out.pop("least", None), out.pop("most", None)
    if hi is not None:
        out["least"] = _negate(hi, where)
    if lo is not None:
        out["most"] = _negate(lo, where)
    lo_source, hi_source = out.pop("least_source", None), out.pop("most_source", None)
    if hi_source is not None:
        out["least_source"] = hi_source
    if lo_source is not None:
        out["most_source"] = lo_source
    if out.get("nominal") is not None:
        out["nominal"] = _negate(out["nominal"], where)
    if isinstance(out.get("readings"), list):
        out["readings"] = [_reflect_value(r, where) for r in out["readings"]]
    return out


def _reflect_offset(o: Any, where: str) -> Any:
    if isinstance(o, str) and o[:1].isalpha():
        return _reflect_from(o, where)
    if not isinstance(o, dict):
        return _negate(o, where)
    out: dict[str, Any] = dict(o)  # pyright: ignore[reportUnknownArgumentType]
    if "not_given" in out:  # a place not given, reflected as not given (final-fixes item 11)
        out["not_given"] = _reflect_gap(out["not_given"], where)
        return out
    out["from"] = _reflect_from(out.get("from", "origin"), where)
    if out.get("by") is not None:
        out["by"] = _reflect_value(out["by"], f"{where}.by")
    return out


def _reflect_from(ref: str, where: str) -> str:
    if ref == "origin":
        return ref
    part, _, face = ref.partition(".")
    if face in SWAP:
        return f"{part}.{SWAP[face]}"
    raise ValueError(
        f"{where} is measured across the kiln from {ref!r}: a mirror reflects distances from the "
        "origin or from a part's left or right face; write the part in full"
    )


FACE_WORDS = ("face", "faces", "shares", "rises_toward", "falls_toward")
"""Fields whose words name a side: left and right swap, written plainly or in full (a value, its
readings, a not-given one's candidates)."""


def _swap_words(x: Any) -> Any:
    if isinstance(x, str):
        return SWAP.get(x, x)
    if isinstance(x, list):
        return [_swap_words(i) for i in x]  # pyright: ignore[reportUnknownVariableType]
    return x


def _swap_choice(v: dict[str, Any]) -> dict[str, Any]:
    """A side written in full, its value, its readings' values and its candidates swapped."""
    out = dict(v)
    if "value" in out:
        out["value"] = _swap_words(out["value"])
    readings: Any = out.get("readings")
    if isinstance(readings, list):
        out["readings"] = [_swap_choice(r) if isinstance(r, dict) else r for r in readings]  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
    gap: Any = out.get("not_given")
    if isinstance(gap, dict) and isinstance(gap.get("candidates"), list):  # pyright: ignore[reportUnknownMemberType]
        out["not_given"] = {**gap, "candidates": _swap_words(gap["candidates"])}  # pyright: ignore[reportUnknownArgumentType]
    return out


PAIRS = {"y_from": "y_to", "y_to": "y_from", "z_left": "z_right", "z_right": "z_left"}
"""Fields that trade places in a reflection: a right end becomes a left end."""

HOLDS = ("holds", "against")
"""A restraint's fields naming parts or a part's faces ('chamber.left'): a side's face swaps."""


def _swap_face(ref: str) -> str:
    """A part's face named in a reference, its side swapped ('chamber.left' → 'chamber.right')."""
    part, _, face = ref.partition(".")
    return f"{part}.{SWAP[face]}" if face in SWAP else ref


def _renumbered(data: dict[str, Any], where: str) -> None:
    """A pattern a reflection runs the other way round (evenly across the kiln, from its start to
    its end; a ring's bearings; a loop's way round) numbers its members afresh, so a mirrored one
    with members is refused (r2-21): which member is which isn't written."""
    pattern: Any = data.get("pattern")
    if not isinstance(pattern, dict) or not data.get("members"):
        return
    kind, axis = pattern.get("type"), pattern.get("axis")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if kind in ("ring", "loop") or (kind == "evenly" and axis == "y"):
        raise ValueError(
            f"{where}.pattern: a mirrored {kind} pattern numbers its members the other way round: "
            "write the part in full"
        )


def _is_segment(data: dict[str, Any]) -> bool:
    """An outline's segment (B0.4): its y_from and y_to are its start's and its end's, each
    reflected in place, never traded (its bows, out or in, stay as they are)."""
    shape: Any = data.get("shape")
    readings: Any = shape.get("readings") if isinstance(shape, dict) else None  # pyright: ignore[reportUnknownMemberType]
    words: list[Any] = (
        [r.get("value") for r in readings if isinstance(r, dict)]  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        if isinstance(readings, list)
        else [shape.get("value") if isinstance(shape, dict) else shape]  # pyright: ignore[reportUnknownMemberType]
    )
    return bool(words) and all(w in ("straight", "arc") for w in words)


def _reflect(data: Any, where: str, key: str = "") -> Any:
    """A part's data reflected across y = 0, by each field's meaning: positions across the kiln
    negated, a right end and a left end traded, sides' names swapped, pitches across negated,
    bearings negated. Where a field's reflection needs what the data doesn't hold, refused."""
    if isinstance(data, list):
        return [_reflect(x, where, key) for x in data]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(data, str):
        return SWAP.get(data, data) if key in FACE_WORDS else data
    if not isinstance(data, dict):
        return data
    if key in FACE_WORDS:
        return _swap_choice(data)  # pyright: ignore[reportUnknownArgumentType]
    _renumbered(data, where)  # pyright: ignore[reportUnknownArgumentType]
    out: dict[str, Any] = {}
    axis_y = data.get("axis") == "y"
    segment = _is_segment(data)  # pyright: ignore[reportUnknownArgumentType]
    for k, v in data.items():  # pyright: ignore[reportUnknownVariableType]
        k = str(k)  # pyright: ignore[reportUnknownArgumentType]
        here = f"{where}.{k}"
        if k == "y_face":
            raise ValueError(
                f"{here}: a wall along the kiln mirrored needs its other face, its thickness "
                "added: write the wall in full"
            )
        if k in HOLDS and data.get("kind") == "restraint":  # the faces it holds swap (r2-21)
            out[k] = [_swap_face(str(x)) for x in v] if isinstance(v, list) else v  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
            continue
        if k in PAIRS and not segment:  # an outline's segment keeps its start and its end
            target = PAIRS[k]
            out[target] = _reflect_offset(v, here) if k.startswith("y_") else _reflect(v, here, k)
        elif k.startswith("y_") or k in ("y", "first_y") or (axis_y and k in ("first",)):
            out[k] = _reflect_offset(v, here)
        elif axis_y and k in ("start", "end"):
            out["end" if k == "start" else "start"] = _reflect_offset(v, here)
        elif k == "phase" and data.get("type") == "loop":  # a loop starts from a face (c3-10)
            out[k] = SWAP.get(str(v), v)  # pyright: ignore[reportUnknownArgumentType]
        elif (axis_y and k == "pitch") or k in ("pitch_y", "bearing", "phase"):
            out[k] = _reflect_value(v, here)
        elif k in ("springings", "width_at", "walls", "ends", "ends_source") and isinstance(
            v, dict
        ):
            out[k] = {
                SWAP.get(str(kk), str(kk)): _reflect(vv, here, str(kk))  # pyright: ignore[reportUnknownArgumentType]
                for kk, vv in v.items()  # pyright: ignore[reportUnknownVariableType]
            }
        else:
            out[k] = _reflect(v, here, k)
    return out
