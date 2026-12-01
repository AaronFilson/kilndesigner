"""Engine v2's statics: rigid-block limit analysis via pure solvers and ``KilnSpec`` adapters.

Built on SciPy's HiGHS (the limit-analysis linear programs, and the mixed-integer fallback for
non-associative friction) and pure ``build123d`` block/contact primitives
(`docs/research/tool-triples.md` §1).

Heyman's assumptions hold unless a module says otherwise: no tension across a joint, friction at
each joint, compression unlimited except where the hot crushing stand-in applies.
"""
