"""Read-only solid measurements and unitless STL bounds; no mesh repair or COM startup."""

from __future__ import annotations

import math
import struct
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from .exceptions import InventorExportError, InventorGeometryError
from .units import cm_to_mm
from .validation import non_negative_mm, positive_mm

Point3 = tuple[float, float, float]


@dataclass(frozen=True)
class Bounds3D:
    """Axis-aligned bounds. Units come from the measurement source."""

    minimum: Point3
    maximum: Point3

    @property
    def size(self) -> Point3:
        low, high = self.minimum, self.maximum
        return high[0] - low[0], high[1] - low[1], high[2] - low[2]


@dataclass(frozen=True)
class PartInspection:
    solid_body_count: int
    bounds_mm: Bounds3D
    volume_mm3: float
    requires_update: bool


@dataclass(frozen=True)
class StlInspection:
    """STL coordinates have no intrinsic units. This is not a topology check."""

    triangle_count: int
    encoding: Literal["binary", "ascii"]
    bounds: Bounds3D


class _Bounds:
    def __init__(self) -> None:
        self.low = [math.inf] * 3
        self.high = [-math.inf] * 3

    def add(self, point: Sequence[float]) -> None:
        if len(point) != 3 or not all(math.isfinite(v) for v in point):
            raise ValueError("Non-finite coordinate")
        for i, value in enumerate(point):
            self.low[i] = min(self.low[i], value)
            self.high[i] = max(self.high[i], value)

    def result(self) -> Bounds3D:
        if not all(math.isfinite(v) for v in self.low):
            raise ValueError("No vertices")
        return Bounds3D(
            (self.low[0], self.low[1], self.low[2]),
            (self.high[0], self.high[1], self.high[2]),
        )


def inspect_part(document: Any, *, volume_precision: float = 0.001) -> PartInspection:
    """Measure all solid bodies in mm/mm³ without updating, saving or grounding.

    ``volume_precision`` is forwarded unchanged to SurfaceBody.Volume's relative
    accuracy argument; it is not an absolute mm³ tolerance. PreciseRangeBox needs
    Inventor2022+. A report does not certify feature health or manufacturability.
    """
    precision = positive_mm("volume_precision", volume_precision)
    try:
        bodies = document.ComponentDefinition.SurfaceBodies
        bounds = _Bounds()
        count = 0
        volume = 0.0
        for i in range(1, int(bodies.Count) + 1):
            body = bodies.Item(i)
            if not body.IsSolid:
                continue
            box = body.PreciseRangeBox
            bounds.add(tuple(cm_to_mm(getattr(box.MinPoint, axis)) for axis in "XYZ"))
            bounds.add(tuple(cm_to_mm(getattr(box.MaxPoint, axis)) for axis in "XYZ"))
            value = float(body.Volume(precision)) * 1000
            if not math.isfinite(value) or value < 0:
                raise ValueError("Invalid solid volume")
            volume += value
            count += 1
        return PartInspection(count, bounds.result(), volume, bool(document.RequiresUpdate))
    except Exception as exc:
        raise InventorGeometryError(f"Could not inspect part solids: {exc}") from exc


def inspect_stl(path: str | Path) -> StlInspection:
    """Read binary/ASCII STL bounds, rejecting truncated and non-finite vertices.

    Binary detection uses the record count and file size, including binary headers
    beginning with ``solid``. Normal vectors are ignored. Coordinates are unitless.
    """
    source = Path(path)
    bounds = _Bounds()
    try:
        size = source.stat().st_size
        with source.open("rb") as stream:
            header = stream.read(84)
            if len(header) == 84:
                count = struct.unpack_from("<I", header, 80)[0]
                if size == 84 + count * 50:
                    for _ in range(count):
                        values = struct.unpack("<12fH", stream.read(50))
                        for start in (3, 6, 9):
                            bounds.add(tuple(values[start : start + 3]))
                    return StlInspection(count, "binary", bounds.result())
        count = 0
        state = "solid"
        with source.open(encoding="ascii") as stream:
            for line in stream:
                words = line.split()
                if not words:
                    continue
                if state == "solid" and words[0] == "solid":
                    state = "facet"
                elif state == "facet" and words[:2] == ["facet", "normal"]:
                    if len(words) != 5:
                        raise ValueError("Malformed facet normal")
                    state = "loop"
                elif state == "loop" and words == ["outer", "loop"]:
                    state = "v0"
                elif state in ("v0", "v1", "v2") and words[0] == "vertex":
                    if len(words) != 4:
                        raise ValueError("Malformed vertex")
                    bounds.add(tuple(float(v) for v in words[1:]))
                    state = {"v0": "v1", "v1": "v2", "v2": "endloop"}[state]
                elif state == "endloop" and words == ["endloop"]:
                    state = "endfacet"
                elif state == "endfacet" and words == ["endfacet"]:
                    count += 1
                    state = "facet"
                elif state == "facet" and words[0] == "endsolid":
                    state = "done"
                else:
                    raise ValueError(f"Malformed ASCII STL near {words[0]!r}")
        if state != "done" or not count:
            raise ValueError("Incomplete or empty STL")
        return StlInspection(count, "ascii", bounds.result())
    except (OSError, ValueError, struct.error, OverflowError) as exc:
        raise InventorExportError(f"Could not inspect STL {source}: {exc}") from exc


def require_stl_size(
    path: str | Path,
    expected_mm: Point3,
    *,
    tolerance_mm: float = 0.1,
) -> StlInspection:
    """Compare every axis against expected mm sizes; never rescale the file."""
    tolerance = non_negative_mm("tolerance_mm", tolerance_mm)
    if len(expected_mm) != 3:
        raise ValueError("Expected three dimensions")
    expected = tuple(non_negative_mm("expected_mm", value) for value in expected_mm)
    result = inspect_stl(path)
    if any(abs(a - b) > tolerance for a, b in zip(result.bounds.size, expected, strict=True)):
        raise InventorExportError(
            f"STL size {result.bounds.size} does not match expected {expected} mm "
            f"within {tolerance:g} mm. STL has no unit metadata; check export units."
        )
    return result
