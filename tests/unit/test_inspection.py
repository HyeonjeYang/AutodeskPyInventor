from __future__ import annotations

import struct
from pathlib import Path
from types import SimpleNamespace

import pytest

from autodesk_pyinventor import Part, inspect_part, inspect_stl, require_stl_size
from autodesk_pyinventor.exceptions import (
    InventorDocumentError,
    InventorExportError,
    InventorGeometryError,
)

VERTICES = ((-10, -15, 0), (10, -15, 0), (0, 15, 4))


def binary_stl(path: Path, *, scale: float = 1, header: bytes = b"solid binary") -> None:
    values = [0.0, 0.0, 0.0] + [v * scale for point in VERTICES for v in point]
    path.write_bytes(header.ljust(80, b" ") + struct.pack("<I12fH", 1, *values, 0))


def ascii_stl() -> str:
    vertices = "\n".join(f"vertex {x} {y} {z}" for x, y, z in VERTICES)
    return (
        f"solid sample\nfacet normal 0 0 0\nouter loop\n{vertices}\nendloop\nendfacet\nendsolid\n"
    )


@pytest.mark.parametrize("encoding", ["binary", "ascii"])
def test_bounds_and_triangle_count_in_both_encodings(tmp_path: Path, encoding: str) -> None:
    path = tmp_path / "part.stl"
    if encoding == "binary":
        binary_stl(path)
    else:
        path.write_text(ascii_stl(), encoding="ascii")
    report = inspect_stl(path)
    assert report.encoding == encoding
    assert report.triangle_count == 1
    assert report.bounds.minimum == (-10, -15, 0)
    assert report.bounds.maximum == (10, 15, 4)
    assert require_stl_size(path, (20, 30, 4), tolerance_mm=0).bounds.size == (20, 30, 4)


def test_centimeter_export_is_rejected_without_repairing_source(tmp_path: Path) -> None:
    path = tmp_path / "wrong_scale.stl"
    binary_stl(path, scale=0.1)
    before = path.read_bytes()
    with pytest.raises(InventorExportError, match="unit metadata"):
        require_stl_size(path, (20, 30, 4))
    assert path.read_bytes() == before


@pytest.mark.parametrize("bad", [b"", b"solid empty\nendsolid\n", b"binary" * 20])
def test_empty_and_malformed_stl_is_rejected(tmp_path: Path, bad: bytes) -> None:
    path = tmp_path / "bad.stl"
    path.write_bytes(bad)
    with pytest.raises(InventorExportError):
        inspect_stl(path)


def test_truncated_binary_and_incomplete_ascii_are_rejected(tmp_path: Path) -> None:
    path = tmp_path / "bad.stl"
    binary_stl(path)
    path.write_bytes(path.read_bytes()[:-1])
    with pytest.raises(InventorExportError):
        inspect_stl(path)
    path.write_text(ascii_stl().replace("endfacet", ""), encoding="ascii")
    with pytest.raises(InventorExportError):
        inspect_stl(path)


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_nonfinite_vertices_are_rejected(tmp_path: Path, value: float) -> None:
    path = tmp_path / "bad.stl"
    binary_stl(path, scale=value)
    with pytest.raises(InventorExportError, match="finite"):
        inspect_stl(path)


def test_inspection_measures_all_solids_without_update_or_sketch_changes() -> None:
    calls = []

    def body(lo, hi, volume):
        return SimpleNamespace(
            IsSolid=True,
            PreciseRangeBox=SimpleNamespace(
                MinPoint=SimpleNamespace(**dict(zip("XYZ", lo, strict=True))),
                MaxPoint=SimpleNamespace(**dict(zip("XYZ", hi, strict=True))),
            ),
            Volume=lambda precision: calls.append(precision) or volume,
        )

    bodies = [
        body((-1, 0, 0), (1, 2, 3), 0.5),
        SimpleNamespace(IsSolid=False),
        body((2, 1, -1), (5, 2, 0), 0.25),
    ]
    document = SimpleNamespace(
        ComponentDefinition=SimpleNamespace(
            SurfaceBodies=SimpleNamespace(Count=3, Item=lambda i: bodies[i - 1])
        ),
        RequiresUpdate=True,
        Dirty=False,
    )
    result = inspect_part(document, volume_precision=0.002)
    assert result.solid_body_count == 2
    assert result.bounds_mm.minimum == (-10, 0, -10)
    assert result.bounds_mm.maximum == (50, 20, 30)
    assert result.volume_mm3 == 750
    assert result.requires_update is True
    assert document.Dirty is False
    assert calls == [0.002, 0.002]


def test_empty_native_part_and_unopened_facade_are_explicit_errors() -> None:
    document = SimpleNamespace(
        ComponentDefinition=SimpleNamespace(SurfaceBodies=SimpleNamespace(Count=0))
    )
    with pytest.raises(InventorGeometryError, match="No vertices"):
        inspect_part(document)
    with pytest.raises(InventorDocumentError, match="open document"):
        Part.dry_run(name="unbuilt").inspect()
