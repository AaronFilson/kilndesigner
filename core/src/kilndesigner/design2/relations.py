"""The relations a design states by name (ADR 0018): every part, face, stage, event, reading and
choice a design names exists, and is of a kind that can stand there."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from kilndesigner.design2.members import member
from kilndesigner.design2.parts import (
    FACES,
    Backing,
    BagWall,
    Burners,
    Chamber,
    Chimney,
    Damper,
    Elements,
    Firebox,
    Flue,
    Fuel,
    GasSupply,
    Lining,
    Moving,
    OilDrip,
    Opening,
    Restraint,
    Roof,
    Shell,
    Surface,
    Wall,
)
from kilndesigner.design2.values import (
    ENDS,
    NAME,
    Gap,
    Reading,
    Sourced,
    field_type,
    named,
    runs_of,
    settled,
)
from kilndesigner.design2.walk import nodes

if TYPE_CHECKING:
    from kilndesigner.design2.design import Design

SPACES = ("chamber", "firebox", "flue", "chimney")
AXIS_ENDS = {"along": ("front", "back"), "across": ("left", "right"), "none": ()}


def relations(d: Design) -> list[str]:
    from kilndesigner.design2.design import RESERVED, Design

    out: list[str] = []
    parts = d.parts
    f = d.firing
    stages = set((f.stages or {}) if f else {})
    events = set((f.events or {}) if f else {})
    names = [*parts, *d.datums, *d.questions, *d.variants, *stages, *events]
    for name in names:
        if not re.match(NAME, name):
            out.append(f"{name!r} isn't a name: a letter first, then lower case, digits, hyphens")
    if clash := sorted(set(parts) & set(d.datums)):
        out.append(f"{', '.join(clash)} name both a part and a datum")
    if clash := sorted((stages | events) & (set(parts) | set(d.datums))):
        out.append(f"{', '.join(clash)} name a stage or an event and a part or a datum")
    if taken := sorted((set(parts) | set(d.datums)) & (set(Design.model_fields) | RESERVED)):
        out.append(f"{', '.join(taken)}: a word of the format's; give the part another name")

    def need(
        where: str,
        name: str | None,
        kinds: tuple[str, ...] | None = None,
        also: tuple[str, ...] = (),
    ) -> None:
        if name is None or name in also:
            return
        part = parts.get(name)
        if part is None and member(d, name) is not None:  # B0.3: a part's named member
            part = parts[name.partition(".")[0]]
        if part is None:
            out.append(f"{where} names {name!r}, which isn't a part")
        elif kinds is not None and part.kind not in kinds:
            out.append(f"{where} names {name!r}, a {part.kind}; it takes a {' or '.join(kinds)}")

    def names_in(x: object) -> list[str]:
        """The parts a relation names: its own, or where it isn't given, the ones it may be (its
        candidates, B0.1), each checked alike."""
        if isinstance(x, Gap):
            found: list[str] = []
            for c in x.not_given.candidates or []:
                found += [str(n) for n in c] if isinstance(c, list) else [str(c)]  # pyright: ignore[reportUnknownVariableType]
            return found
        if isinstance(x, str):
            return [x]
        if isinstance(x, list):
            return [str(n) for n in x]  # pyright: ignore[reportUnknownVariableType]
        return []

    def faces_of(where: str, part: str, faces: list[str]) -> None:
        host = parts.get(part)
        if host is None:
            return
        allowed = FACES.get(host.kind, frozenset())
        for face in faces:
            if face != "all" and face not in allowed:
                out.append(f"{where} names {part}'s {face!r}, which a {host.kind} hasn't")

    def linings(where: str, part: str, walls: dict[str, Lining] | None) -> None:
        for key, lining in (walls or {}).items():
            if lining.faces is None:
                out.append(f"{where}.walls.{key}: name the faces it lines ([all] for every one)")
            else:
                faces_of(f"{where}.walls.{key}", part, [str(x) for x in lining.faces])

    for name, p in parts.items():
        w = name
        if isinstance(p, Chamber):
            within = p.within if isinstance(p.within, list) else [p.within]
            for host in within:
                need(f"{w}.within", host, ("chamber", "firebox", "flue"))
            for reading in p.floor.below.readings or [p.floor.below]:  # each reading names parts
                below = reading.value if isinstance(reading.value, list) else [reading.value]
                for b in below:
                    need(f"{w}.floor.below", b, None, ("ground", "air"))
            linings(w, name, p.walls)
        elif isinstance(p, Roof):
            for over in names_in(p.over):  # its own, or its candidates where not given (B0.9)
                need(f"{w}.over", over, ("chamber", "firebox"))
            for below in names_in(p.floor_of):
                need(f"{w}.floor_of", below, ("chamber", "firebox"))
            springings = dict(p.springings or {})
            for key, st in (p.stations or {}).items():
                springings.update(
                    {f"stations.{key}.{k}": s for k, s in (st.springings or {}).items()}
                )
            for key, s in springings.items():
                for face in names_in(s.face):
                    if face not in ("front", "back", "left", "right", "wall", "floor"):
                        out.append(
                            f"{w}.springings.{key} springs from {face!r}: a wall's face or the "
                            "floor"
                        )
        elif isinstance(p, Wall):
            for b in names_in(p.between):
                need(f"{w}.between", b, SPACES, ("outside",))
        elif isinstance(p, Firebox):
            for c in names_in(p.fires):
                need(f"{w}.fires", c, ("chamber",))
            need(f"{w}.within", p.within, ("chamber",))
            for b in p.floor.below_parts() if p.floor is not None else []:  # A9: a part each
                need(f"{w}.floor.below", b, None, ("ground", "air"))
            need(f"{w}.fed_from", p.fed_from, ("firebox",))
            if p.roof is not None:
                need(f"{w}.roof.under", p.roof.under, ("roof",))
            for reading in p.stoking.faces.readings or [p.stoking.faces]:
                faces_of(f"{w}.stoking", name, [str(x) for x in reading.value or []])
            faces_of(f"{w}.shares", name, [str(x) for x in p.shares or []])
            axis = settled(p.axis)
            ends = AXIS_ENDS.get(str(axis), ())
            for key in p.width_at or {}:
                if key not in ends:
                    out.append(
                        f"{w}.width_at.{key} isn't an end of its axis ({', '.join(ends) or 'none'})"
                    )
            linings(w, name, p.walls)
        elif isinstance(p, Opening):
            if isinstance(p.in_, Surface):  # not given (B0.9): it names no part
                need(f"{w}.in", p.in_.part)
                faces_of(f"{w}.in", p.in_.part, p.in_.candidates)
                door = parts.get(p.in_.part)
                if "leaf" in p.in_.candidates and isinstance(door, Opening) and door.leaf is None:
                    out.append(
                        f"{w}.in is on {p.in_.part}'s leaf, which has none: give the door its "
                        "leaf (its layers, or not_given)"
                    )
            for j in p.joins or []:
                need(f"{w}.joins", j, None, ("outside",))
        elif isinstance(p, BagWall):  # a bag wall, or a baffle, may stand in a chimney (c1-24)
            for host in names_in(p.in_):
                need(f"{w}.in", host, ("chamber", "firebox", "flue", "chimney"))
        elif isinstance(p, Flue):
            for j in names_in(p.joins):
                need(f"{w}.joins", j, None, ("outside",))
            for host in names_in(p.within):  # one space or several (B0.5)
                need(f"{w}.within", host, SPACES)
            linings(w, name, p.walls)
        elif isinstance(p, Chimney):
            need(f"{w}.rises_from", p.rises_from)
            linings(w, name, p.walls)
        elif isinstance(p, Damper):
            for a in names_in(p.at):
                need(f"{w}.at", a)
            for hole in p.reached_through or []:
                need(f"{w}.reached_through", hole, ("opening",))
        elif isinstance(p, Restraint):
            for h in names_in(p.holds):
                part, _, face = h.partition(".")
                need(f"{w}.holds", part)
                if face:
                    faces_of(f"{w}.holds", part, [face])
        elif isinstance(p, Shell):
            for c in names_in(p.covers):
                need(f"{w}.covers", c)
        elif isinstance(p, Fuel):
            for b in names_in(p.burns_in):
                need(f"{w}.burns_in", b, ("firebox", "chamber", "flue"))
        elif isinstance(p, Burners):
            for c in names_in(p.fires):
                need(f"{w}.fires", c, ("firebox", "chamber"))
            for port in p.ports or []:
                need(f"{w}.ports", port, ("opening",))
            for fuel in names_in(p.fuel):
                need(f"{w}.fuel", fuel, ("fuel",))
            for supply in names_in(p.supply):
                need(f"{w}.supply", supply, ("gas-supply",))
        elif isinstance(p, GasSupply):
            for fuel in names_in(p.fuel):
                need(f"{w}.fuel", fuel, ("fuel",))
        elif isinstance(p, Elements):
            for s in p.in_ if isinstance(p.in_, list) else []:  # not given (B0.9): no surface
                need(f"{w}.in", s.part)
                faces_of(f"{w}.in", s.part, s.candidates)
        elif isinstance(p, OilDrip):
            for c in names_in(p.in_):
                need(f"{w}.in", c)
            for fuel in names_in(p.fuel):
                need(f"{w}.fuel", fuel, ("fuel",))
        elif isinstance(p, Moving):  # parts, or parts of parts (c3-9: a car carrying the floor)
            for m in names_in(p.moves):
                part, _, sub = m.partition(".")
                need(f"{w}.moves", part)
                if sub:
                    faces_of(f"{w}.moves", part, [sub])

    if f is not None:
        for key, st in (f.stages or {}).items():
            w = f"firing.stages.{key}"
            if st.after is not None and st.after not in stages:
                out.append(f"{w} follows {st.after!r}, which isn't a stage")
            for c in st.brings_up:
                need(f"{w}.brings_up", c, ("chamber",))
            for s in st.fires:
                need(f"{w}.fires", s)
            for o in st.stoked_through or []:
                need(f"{w}.stoked_through", o, ("opening", "firebox"))
            for o in (st.stoking.alternates or []) if st.stoking else []:
                need(f"{w}.stoking.alternates", o, ("opening", "firebox"))
            if st.until is not None and st.until.event is not None and st.until.event not in events:
                out.append(f"{w} lasts until {st.until.event!r}, which isn't an event")
        for key, t in (f.targets or {}).items():
            for zone in names_in(t.zone):  # a part, the whole kiln (c1-16), or not given (B0.9)
                need(f"firing.targets.{key}.zone", zone, None, ("kiln",))
            if t.during is not None and t.during not in stages:
                out.append(f"firing.targets.{key} is during {t.during!r}, which isn't a stage")
        for key, s in (f.settings or {}).items():
            for chamber in names_in(s.chamber):  # its own, or its candidates (B0.9)
                need(f"firing.settings.{key}.chamber", chamber, ("chamber",))
                for face in s.clearances or {}:
                    faces_of(f"firing.settings.{key}.clearances", chamber, [face])
            for part in s.rests_on or []:  # the parts its first shelf rests on (B0.5)
                need(f"firing.settings.{key}.rests_on", part)
        for key, a in (f.additions or {}).items():
            for o in names_in(a.through):
                need(f"firing.additions.{key}.through", o, ("opening",))
        for key, opt in (f.options or {}).items():
            for o in opt.sets or {}:
                need(f"firing.options.{key}.sets", o, ("opening", "damper"))
        for key, note in (f.run_notes or {}).items():  # R4-6: the parts it concerns, any kind
            for o in note.about:  # (a firebox's, a burner's instructions too, Phase 4)
                need(f"firing.run_notes.{key}.about", o)
        # the firing's own record, and each recorded firing's (B0.7): fuel, log rows, results
        held = [("firing", f.fuel, f.log, f.observations, None)] + [
            (f"firing.runs.{k}", run.fuel, run.log, run.observations, run.targets)
            for k, run in (f.runs or {}).items()
        ]
        for w, fuels, log, observations, targets in held:
            uses = [(f"{w}.fuel.{key}", u) for key, u in (fuels or {}).items()]
            for i, entry in enumerate(log or []):
                for o in entry.sets or {}:
                    need(f"{w}.log[{i}].sets", o, ("opening", "damper"))
                for j, c in enumerate(entry.cones or []):
                    need(f"{w}.log[{i}].cones[{j}].zone", c.zone, None, ("kiln",))
                uses += [(f"{w}.log[{i}].fuel[{j}]", u) for j, u in enumerate(entry.fuel or [])]
            for where, u in uses:
                for fuel in names_in(u.fuel):
                    need(f"{where}.fuel", fuel, ("fuel",))
                if u.stage is not None and u.stage not in stages:
                    out.append(f"{where} is for {u.stage!r}, which isn't a stage")
            for key, ob in (observations or {}).items():
                for a in ob.about:
                    if a not in stages:
                        need(f"{w}.observations.{key}.about", a)
                for j, c in enumerate(ob.cones or []):  # results by place (c3-11): in a part
                    need(f"{w}.observations.{key}.cones[{j}].zone", c.zone, None, ("kiln",))
            for key, t in (targets or {}).items():
                for zone in names_in(t.zone):
                    need(f"{w}.targets.{key}.zone", zone, None, ("kiln",))

    for node in nodes(d):  # B0.12: a lining backed by another part names one
        backing = node.value
        if isinstance(backing, Backing) and backing.part is not None:
            need(f"{node.path}.part", backing.part)
            if node.path.split(".", 1)[0] == backing.part:
                out.append(f"{node.path}: a part's lining isn't backed by the part itself")
        out += _members(node.path, node.value)
    out += _choices(d)
    out += _ends(d)
    return out


def _ends(d: Design) -> list[str]:
    """A size's named ends (B0.11), on the value and on each reading: each key an end of the way
    its field's type says it runs (``values.Runs``: front and back along x, right and left across
    y), and each end a word of the format's or a Wall part standing at that end (its ``between``
    names the part, where given; across the kiln at a front or a back, along it at a right or a
    left). A round size has no named ends."""
    from kilndesigner.design2.derive import end_faces, size_axis

    out: list[str] = []
    for node in nodes(d):
        v, parent = node.value, node.parent
        if not isinstance(v, Sourced) or parent is None:
            continue
        named_ends = [(r, r.ends) for r in v.every() if r.ends is not None]
        info = type(parent).model_fields.get(node.field)
        if not named_ends or info is None:
            continue
        runs = runs_of(field_type(info))
        part = node.path.split(".", 1)[0]
        if runs is not None and runs.way == "round":
            out.append(f"{node.path}: a round size has no named ends (its ends are its one wall)")
            continue
        axis = size_axis(d, part, runs)
        if axis is None:
            continue  # which way it runs isn't given: nothing to check its ends against
        near, far = end_faces(axis)
        for r, ends in named_ends:
            said = node.path + (f"#{r.id}" if isinstance(r, Reading) else "")
            for key, end in ends.items():
                if key not in (near, far):
                    out.append(
                        f"{said}.ends names {key!r}: a size along {axis} ends at its {near} and "
                        f"its {far}"
                    )
                elif end not in ENDS:
                    out += _end_wall(d, f"{said}.ends.{key}", part, end, axis)
    return out


def _end_wall(d: Design, where: str, part: str, end: str, axis: str) -> list[str]:
    """A size's end naming a part: a Wall part standing at that end of it."""
    wall = d.parts.get(end)
    if wall is None:
        return [
            f"{where} names {end!r}, which isn't a part: an end is inner, outer, centre, open, "
            "step, not-stated or a Wall part"
        ]
    if not isinstance(wall, Wall):
        return [f"{where} names {end!r}, a {wall.kind}: a size runs to a Wall part's far face"]
    out: list[str] = []
    beside = named(wall.between)  # not given (B0.9): nothing to check it against
    if beside and part not in beside:
        out.append(f"{where} names {end!r}, which stands between {', '.join(beside)}, not {part}")
    want = "across" if axis == "x" else "along"
    runs = None if wall.runs.open else wall.runs.taken.value
    if runs is not None and runs != want:
        out.append(
            f"{where} names {end!r}, a wall {runs}: a size along {axis} ends at a wall {want}"
        )
    return out


def _members(path: str, x: object) -> list[str]:
    """Members of any repeated thing (an opening's, a flue's, a chimney section's, a damper's, a
    floor's supports') name each member once, and none beyond the count: a point's, or a band's
    most (A9, r1-29)."""
    members = getattr(x, "members", None)
    if not isinstance(members, list) or not members:
        return []
    out: list[str] = []
    numbers = [int(getattr(m, "n", 0)) for m in members]  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    if len(set(numbers)) != len(numbers):
        out.append(f"{path}.members names a member twice")
    count = getattr(x, "count", None)
    if not isinstance(count, Sourced) or count.open:
        return out
    taken = count.taken
    most = taken.value if taken.value is not None else taken.most
    if isinstance(most, int):
        said = "" if taken.value is not None else " at most"
        out += [f"{path}.members: member {n} of {most}{said}" for n in numbers if n > most]
    return out


def _choices(d: Design) -> list[str]:
    from kilndesigner.design2.derive import Resolver
    from kilndesigner.design2.design import effective

    out: list[str] = []
    r = Resolver(d)
    for key, q in d.questions.items():
        for c in q.chooses or []:
            if c.startswith("variant:"):
                if c.removeprefix("variant:") not in d.variants:
                    out.append(f"questions.{key} chooses {c!r}, which isn't a variant")
                continue
            if "#" not in c:
                out.append(
                    f"questions.{key} chooses {c!r}: a value's reading (path#id) or a variant"
                )
                continue
            try:
                r.find(c)
            except ValueError as e:
                out.append(f"questions.{key} chooses {c!r}: {e}")
        if q.took is not None:
            if q.took.startswith("variant:"):
                out.append(
                    f"questions.{key} is answered by a variant: put the variant's values in the "
                    "design, the answer their source"
                )
                continue
            if "#" not in q.took:
                out.append(f"questions.{key} took {q.took!r}: name a reading (path#id)")
                continue
            try:  # the same lookup as chooses: a position's readings are its distance's
                chosen, _, _ = r.find(q.took)
            except ValueError as e:
                out.append(f"questions.{key} took {q.took!r}: {e}")
                continue
            if not isinstance(chosen, Reading):
                out.append(f"questions.{key} took {q.took!r}, which isn't a value's reading")
                continue
            source = effective(d, chosen)
            answer = q.answer if isinstance(q.answer, str) else None
            same = source.get("owner_key") == answer if answer else source.get("owner") == q.answer
            if not chosen.taken:
                out.append(
                    f"questions.{key} is answered with {chosen.id!r}: mark that reading taken"
                )
            elif source.get("status") != "owner" or not same:
                out.append(
                    f"questions.{key} is answered: its taken reading's source is the owner's "
                    "answer (status owner, owner: the answer)"
                )
    for key, var in d.variants.items():
        if var.question is not None and var.question not in d.questions:
            out.append(f"variants.{key} answers {var.question!r}, which isn't a question")
    return out
