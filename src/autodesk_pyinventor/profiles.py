"""Rounded plate/frame recipes composed from existing planar feature operations."""

from __future__ import annotations

import math

from .exceptions import InventorValidationError
from .plan import CircleExtrude, FeatureOperation, FeaturePlan, Operation, RectangleExtrude
from .validation import non_negative_mm, numeric_mm, positive_mm


def _dimensions(width: float, height: float, radius: float) -> tuple[float, float, float]:
    w = positive_mm("width", width)
    h = positive_mm("height", height)
    r = non_negative_mm("corner_radius", radius)
    if r > min(w, h) / 2:
        raise InventorValidationError("Corner radius exceeds half the smaller dimension.")
    return w, h, r


def _operations(
    w: float, h: float, r: float, t: float, x: float, y: float, z: float, *, cut: bool
) -> list[Operation]:
    operation: FeatureOperation = "cut" if cut else "join"
    if r == 0:
        return [RectangleExtrude(w, h, x, y, z, t, operation=operation)]
    result: list[Operation] = []
    if w > 2 * r:
        result.append(RectangleExtrude(w - 2 * r, h, x, y, z, t, operation=operation))
    if h > 2 * r:
        result.append(RectangleExtrude(w, h - 2 * r, x, y, z, t, operation=operation))
    for cx in sorted({x - w / 2 + r, x + w / 2 - r}):
        for cy in sorted({y - h / 2 + r, y + h / 2 - r}):
            result.append(CircleExtrude(2 * r, cx, cy, z, t, operation=operation))
    return result


def rounded_plate_plan(
    *,
    width: float,
    height: float,
    thickness: float,
    corner_radius: float,
    name: str = "rounded_plate",
    x: float = 0,
    y: float = 0,
    z: float = 0,
) -> FeaturePlan:
    """An XY plate with exact circular corners, including square/capsule limits.

    Values are literal mm geometry: regenerate the plan to change the profile.
    """
    w, h, r = _dimensions(width, height, corner_radius)
    t = positive_mm("thickness", thickness)
    xyz = tuple(numeric_mm(axis, value) for axis, value in zip("xyz", (x, y, z), strict=True))
    return FeaturePlan(name, operations=_operations(w, h, r, t, *xyz, cut=False))


def rounded_frame_plan(
    *,
    width: float,
    height: float,
    thickness: float,
    corner_radius: float,
    opening_width: float,
    opening_height: float,
    opening_corner_radius: float,
    name: str = "rounded_frame",
    x: float = 0,
    y: float = 0,
    z: float = 0,
) -> FeaturePlan:
    """A plate with a centered through-opening, checked at curved corners too.

    Positive geometric wall thickness is required. Printer/nozzle clearances and
    minimum manufacturing wall thickness remain the caller's design constraints.
    """
    w, h, r = _dimensions(width, height, corner_radius)
    iw, ih, ir = _dimensions(opening_width, opening_height, opening_corner_radius)
    # The inner rounded rectangle is the convex hull of four disks. Each disk
    # must fit inside the outer rounded rectangle, not just its bounding box.
    qx = iw / 2 - ir - (w / 2 - r)
    qy = ih / 2 - ir - (h / 2 - r)
    signed_distance = math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r
    if signed_distance + ir >= -1e-10:
        raise InventorValidationError("Opening must fit inside the curved outer corners.")
    plan = rounded_plate_plan(
        width=w, height=h, thickness=thickness, corner_radius=r, name=name, x=x, y=y, z=z
    )
    plan.operations.extend(_operations(iw, ih, ir, float(thickness), x, y, z, cut=True))
    plan.validate()
    return plan
