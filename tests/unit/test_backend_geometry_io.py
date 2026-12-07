from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from autodesk_pyinventor.backend import InventorBackend
from autodesk_pyinventor.exceptions import InventorPlanError
from autodesk_pyinventor.plan import (
    CircleExtrude,
    CircularEdgeChamfer,
    FeaturePlan,
    ParameterBinding,
)


def test_plan_rejects_binding_target_that_does_not_fit_operation() -> None:
    with pytest.raises(InventorPlanError, match="cannot bind"):
        FeaturePlan(
            name="bad",
            operations=[
                CircleExtrude(
                    diameter_mm=20, x_mm=0, y_mm=0, z_mm=0, length_mm=5, operation="join"
                ),
                CircularEdgeChamfer(edge_diameter_mm=20, z_mm=5, distance_mm=1),
            ],
            parameter_bindings=[ParameterBinding(1, "diameter", "d")],
        )


def test_chamfer_requires_preceding_solid() -> None:
    with pytest.raises(InventorPlanError, match="preceding solid"):
        FeaturePlan(
            name="bad",
            operations=[CircularEdgeChamfer(edge_diameter_mm=20, z_mm=0, distance_mm=1)],
        )


def test_backend_applies_every_binding_of_one_operation(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = InventorBackend(app=object(), constants=SimpleNamespace())
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(backend, "_add_user_parameters", lambda document, parameters: None)
    monkeypatch.setattr(backend, "_add_circle_extrude", lambda document, operation: "extrude")
    monkeypatch.setattr(
        backend, "_add_circular_edge_chamfer", lambda document, operation: "chamfer"
    )
    monkeypatch.setattr(
        backend,
        "_bind_feature_parameter",
        lambda feature, expression, *, target: calls.append((target, expression)),
    )

    plan = FeaturePlan(
        "bored_plate",
        operations=[
            CircleExtrude(40, 0, 0, 0, 5, operation="join"),
            CircleExtrude(20, 0, 0, 0, 3, operation="cut"),
            CircularEdgeChamfer(20, 0, 1),
        ],
        parameter_bindings=[
            ParameterBinding(0, "diameter", "outer_diameter"),
            ParameterBinding(0, "extent", "height"),
            ParameterBinding(1, "diameter", "bore_diameter"),
            ParameterBinding(1, "extent", "bore_depth"),
            ParameterBinding(2, "distance", "edge_relief"),
        ],
    )
    backend.execute_plan(object(), plan)

    assert calls == [
        ("diameter", "outer_diameter"),
        ("extent", "height"),
        ("diameter", "bore_diameter"),
        ("extent", "bore_depth"),
        ("distance", "edge_relief"),
    ]


class _FakeOptions:
    def __init__(self) -> None:
        self.values: dict[str, object] = {"ExportUnits": 2, "Resolution": 4, "OutputFileType": 1}

    def SetValue(self, name: str, value: object) -> None:  # noqa: N802 - COM name
        assert name in self.values
        self.values[name] = value


class _FakeTranslator:
    def __init__(self, *, fail: bool = False) -> None:
        self.Activated = False
        self.fail = fail
        self.options: _FakeOptions | None = None

    def Activate(self) -> None:  # noqa: N802 - COM name
        self.Activated = True

    def HasSaveCopyAsOptions(self, document: object, context: object, options: Any) -> bool:  # noqa: N802
        self.options = options
        return True

    def SaveCopyAs(self, document: object, context: object, options: Any, medium: Any) -> None:  # noqa: N802
        if self.fail or not self.Activated:
            return
        Path(medium.FileName).write_bytes(b"\0" * 84)


def _fake_app(translator: _FakeTranslator) -> Any:
    return SimpleNamespace(
        ApplicationAddIns=SimpleNamespace(ItemById=lambda _id: translator),
        TransientObjects=SimpleNamespace(
            CreateTranslationContext=lambda: SimpleNamespace(Type=None),
            CreateNameValueMap=_FakeOptions,
            CreateDataMedium=lambda: SimpleNamespace(FileName=""),
        ),
    )


def test_export_stl_forces_millimeters_and_high_resolution(tmp_path: Path) -> None:
    translator = _FakeTranslator()
    backend = InventorBackend(app=_fake_app(translator), constants=SimpleNamespace())

    backend.export_stl(object(), tmp_path / "part.stl")

    assert (tmp_path / "part.stl").exists()
    assert translator.Activated
    assert translator.options is not None
    assert translator.options.values == {"ExportUnits": 5, "Resolution": 0, "OutputFileType": 0}


def test_export_stl_warns_and_falls_back_to_save_as(tmp_path: Path) -> None:
    translator = _FakeTranslator(fail=True)
    backend = InventorBackend(app=_fake_app(translator), constants=SimpleNamespace())
    saved: list[str] = []
    document = SimpleNamespace(SaveAs=lambda path, copy: saved.append(path))

    with pytest.warns(RuntimeWarning, match="SaveAs"):
        backend.export_stl(document, tmp_path / "part.stl")

    assert saved == [str(tmp_path / "part.stl")]
