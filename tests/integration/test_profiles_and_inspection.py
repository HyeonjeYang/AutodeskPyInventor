from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any

import pytest

import autodesk_pyinventor as api
from autodesk_pyinventor.plan import ParameterBinding

pytestmark = pytest.mark.skipif(
    os.name != "nt" or os.getenv("AUTODESK_PYINVENTOR_RUN_INTEGRATION") != "1",
    reason="Inventor integration tests require Windows, Inventor, and opt-in env var.",
)


@pytest.mark.inventor
def test_rounded_frame_reopen_measurement_and_stl_units(inventor_app: Any, tmp_path: Path) -> None:
    app = inventor_app
    path = tmp_path / "rounded_frame.ipt"
    plan = api.rounded_frame_plan(
        width=50,
        height=36,
        thickness=3,
        corner_radius=4,
        opening_width=42,
        opening_height=28,
        opening_corner_radius=2,
    )
    part = api.Part.from_plan(app=app, plan=plan, path=path)
    try:
        dirty_before = bool(part.document.Dirty)
        result = part.inspect()
        assert bool(part.document.Dirty) == dirty_before
        assert result.solid_body_count == 1 and not result.requires_update
        assert result.bounds_mm.size == pytest.approx((50, 36, 3), abs=0.01)
        assert result.volume_mm3 == pytest.approx(3 * (624 - (4 - math.pi) * 12), abs=0.05)
        part.save()
        stl = tmp_path / "rounded_frame.stl"
        part.export_stl(stl)
        api.require_stl_size(stl, (50, 36, 3), tolerance_mm=0.05)
    finally:
        part.close()
    reopened = app.backend._as_interface(app.raw.Documents.Open(str(path), False), "PartDocument")
    try:
        result = api.inspect_part(reopened)
        assert result.solid_body_count == 1 and not result.requires_update
        assert result.bounds_mm.size == pytest.approx((50, 36, 3), abs=0.01)
    finally:
        app.backend.close_document(reopened)


@pytest.mark.inventor
def test_coil_typed_parameters_and_live_extent_bindings(inventor_app: Any, tmp_path: Path) -> None:
    app = inventor_app
    plan = api.FeaturePlan(
        "coil",
        operations=[api.Coil(((8, 0), (9, 0), (9, 1), (8, 1)), 3, 2)],
        typed_parameters={
            "coil_pitch": api.TypedParameter(3, "mm"),
            "coil_turns": api.TypedParameter(2, "ul"),
            "mount_angle": api.TypedParameter(30, "deg"),
            "label": api.TypedParameter('Sample "A"', "text"),
        },
        parameter_bindings=[
            ParameterBinding(0, "pitch", "coil_pitch"),
            ParameterBinding(0, "revolutions", "coil_turns"),
        ],
    )
    part = api.Part.from_plan(app=app, plan=plan, path=tmp_path / "coil.ipt")
    try:
        result = part.inspect()
        assert result.solid_body_count == 1
        assert result.bounds_mm.size[2] == pytest.approx(7, abs=0.02)
        parameters = part.document.ComponentDefinition.Parameters.UserParameters
        assert parameters.Item("label").Value == 'Sample "A"'
        parameters.Item("coil_pitch").Expression = "4 mm"
        parameters.Item("coil_turns").Expression = "2.5 ul"
        assert part.document.Update2(False)
        assert part.inspect().bounds_mm.size[2] == pytest.approx(11, abs=0.02)
        part.save()
    finally:
        part.close()
