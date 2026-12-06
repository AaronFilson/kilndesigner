"""What the Olsen updrafts' sheets share: one window for every view, and the heights down the
side of each section."""

from __future__ import annotations

from matplotlib.axes import Axes

from kilndesigner.resolved.drawing import inches, label, short, vdim
from kilndesigner.resolved.updraft import UpdraftGeometry

VIEW = (128.0, 116.0)  # in: each view's window, so all are drawn to one scale
FT3 = 0.3048**3


def middle(g: UpdraftGeometry) -> float:
    """The height a view's window is centred on (in)."""
    return (inches(g.ground) + inches(g.top)) / 2 + 2.0


def levels(ax: Axes, g: UpdraftGeometry, left: float) -> None:
    """The heights both sections share, down the left of the view."""
    out = left - 3.0
    low, high, top = inches(g.bottom), inches(g.height), inches(g.top)
    vdim(ax, inches(g.ground), low, out, f"{short(g.stand)} stand", ref=left)
    vdim(ax, low, 0.0, out, f"{short(-g.bottom)} floor", ref=left)
    vdim(ax, 0.0, high, out, f"{label(g.height)} to the springing", ref=left)
    vdim(ax, high, top, out, short(g.top - g.height), ref=left)
    vdim(ax, low, top, out - 14.0, label(g.top - g.bottom), ref=out)
