from __future__ import annotations

from types import SimpleNamespace

import pytest

from autodesk_pyinventor.backend import InventorBackend, _inventor_fallback_constants
from autodesk_pyinventor.exceptions import InventorGeometryError, InventorPlanError, ValidationError
from autodesk_pyinventor.plan import (
    Coil,
    FeaturePlan,
    OuterCylinder,
    ParameterBinding,
    TypedParameter,
)

PROFILE = ((24.6, -0.6), (25.6, -1.6), (25.6, 1.6), (24.6, 0.6))


def test_legacy_parameters_reject_boolean_before_float_conversion():
    with pytest.raises(InventorPlanError, match="booleans"):
        FeaturePlan("bad", parameters={"width": True})


class Parameters:
    def __init__(self):
        self.values = {}
        self.created = []

    def Item(self, name):
        return self.values[name]

    def AddByExpression(self, name, expression, units):
        self.created.append((name, expression, units))
        self.values[name] = SimpleNamespace(Expression=expression)

    def AddByValue(self, name, value, units):
        self.created.append((name, value, units))
        self.values[name] = SimpleNamespace(Value=value)


def parameter_document(parameters):
    return SimpleNamespace(
        ComponentDefinition=SimpleNamespace(Parameters=SimpleNamespace(UserParameters=parameters))
    )


def test_legacy_serialization_and_mm_backend_calls_remain_unchanged():
    plan = FeaturePlan("legacy", [OuterCylinder(10, 0, 2)], {"wall": 2})
    assert plan.to_dict() == {
        "name": "legacy",
        "units": "mm",
        "parameters": {"wall": 2},
        "operations": [{"type": "outer_cylinder", "diameter": 10, "z": 0, "length": 2}],
    }
    parameters = Parameters()
    backend = InventorBackend(app=object(), constants=SimpleNamespace())
    backend._add_user_parameters(parameter_document(parameters), plan.parameters)
    assert parameters.created == [("wall", "2 mm", "mm")]


def test_typed_parameter_roundtrip_append_and_explain():
    first = FeaturePlan("typed", typed_parameters={"z": TypedParameter(20, "ul")})
    second = FeaturePlan(
        "more",
        typed_parameters={
            "angle": TypedParameter(26.73, "deg"),
            "author": TypedParameter('관측 "A"', "text"),
        },
    )
    merged = first.append_plan(second).add_operation(OuterCylinder(10, 0, 2))
    assert FeaturePlan.from_json(merged.to_json()) == merged
    assert merged.to_dict()["typed_parameters"]["z"] == {"value": 20, "units": "ul"}
    assert "typed_parameters:" in merged.explain()
    assert merged.typed_parameters["author"].value == '관측 "A"'


@pytest.mark.parametrize(
    "value,units",
    [
        (True, "ul"),
        (float("nan"), "deg"),
        (float("inf"), "mm"),
        ("20", "ul"),
        (3, "text"),
        (1, "cm"),
    ],
)
def test_invalid_typed_values_are_rejected(value, units):
    with pytest.raises(InventorPlanError):
        TypedParameter(value, units)


def test_typed_parameter_name_collision_is_rejected():
    with pytest.raises(InventorPlanError, match="both"):
        FeaturePlan("bad", parameters={"x": 1}, typed_parameters={"x": TypedParameter(2, "ul")})


def test_invalid_typed_json_is_rejected():
    with pytest.raises(InventorPlanError):
        FeaturePlan.from_dict({"name": "bad", "typed_parameters": {"z": {"value": 20}}})


def test_typed_backend_preserves_units_and_updates_text_as_a_literal():
    parameters = Parameters()
    backend = InventorBackend(app=object(), constants=SimpleNamespace(kTextUnits=11346))
    document = parameter_document(parameters)
    specifications = {
        "z": TypedParameter(20, "ul"),
        "tilt": TypedParameter(90, "deg"),
        "bore": TypedParameter(12.5, "mm"),
        "author": TypedParameter('A "B"', "text"),
    }
    backend._add_typed_user_parameters(document, specifications)
    assert parameters.created == [
        ("z", "20 ul", "ul"),
        ("tilt", "90 deg", "deg"),
        ("bore", "12.5 mm", "mm"),
        ("author", 'A "B"', 11346),
    ]
    backend._add_typed_user_parameters(
        document, {"author": TypedParameter("새 이름", "text"), "z": TypedParameter(24, "ul")}
    )
    assert len(parameters.created) == 4
    assert parameters.values["author"].Value == "새 이름"
    assert parameters.values["z"].Expression == "24 ul"
    assert _inventor_fallback_constants().kTextUnits == 11346


def test_typed_existing_update_failure_is_not_treated_as_missing():
    class RefusesUpdate:
        @property
        def Expression(self):
            return "1 mm"

        @Expression.setter
        def Expression(self, value):
            raise RuntimeError("incompatible existing unit")

    parameters = Parameters()
    parameters.values["x"] = RefusesUpdate()
    backend = InventorBackend(app=object(), constants=SimpleNamespace())
    with pytest.raises(InventorGeometryError, match="incompatible"):
        backend._add_typed_user_parameters(
            parameter_document(parameters), {"x": TypedParameter(2, "ul")}
        )
    assert parameters.created == []


def test_coil_plan_roundtrip_and_binding_target_contract():
    plan = FeaturePlan(
        "coil",
        operations=[Coil(PROFILE, 8, 6.5)],
        parameters={"pitch": 8},
        typed_parameters={"turns": TypedParameter(6.5, "ul")},
        parameter_bindings=[
            ParameterBinding(0, "pitch", "pitch"),
            ParameterBinding(0, "revolutions", "turns"),
        ],
    )
    assert FeaturePlan.from_json(plan.to_json()) == plan
    assert 'axis="+Z"' in plan.explain()
    assert 'ends="natural"' in plan.explain()
    with pytest.raises(InventorPlanError):
        FeaturePlan(
            "bad",
            operations=[Coil(PROFILE, 8, 1)],
            parameter_bindings=[ParameterBinding(0, "extent", "8 mm")],
        )
    with pytest.raises(InventorPlanError):
        FeaturePlan(
            "bad",
            operations=[OuterCylinder(10, 0, 2)],
            parameter_bindings=[ParameterBinding(0, "pitch", "8 mm")],
        )


@pytest.mark.parametrize(
    "overrides",
    [
        {"pitch_mm": 0},
        {"revolutions": -1},
        {"revolutions": float("nan")},
        {"clockwise": 1},
        {"reverse_axis": "False"},
        {"operation": "surface"},
        {"profile_rz_mm": ((0, 0), (1, 0), (1, 1))},
        {"profile_rz_mm": ((1, 0), (1, 1), (1, 2))},
        {"profile_rz_mm": ((1, 0), (2, 0), (2, 1), (1, 0))},
        {"profile_rz_mm": ((1, 0), (3, 3), (1, 3), (3, 0), (4, 1))},
    ],
)
def test_invalid_coil_geometry_and_flags_are_rejected(overrides):
    arguments = dict(profile_rz_mm=PROFILE, pitch_mm=8, revolutions=1)
    arguments.update(overrides)
    with pytest.raises((InventorPlanError, ValidationError)):
        Coil(**arguments)


def test_coil_cut_requires_existing_solid_and_strict_json_flags():
    with pytest.raises(InventorPlanError, match="preceding solid"):
        FeaturePlan("bad", operations=[Coil(PROFILE, 8, 1, operation="cut")])
    raw = Coil(PROFILE, 8, 1).to_dict()
    raw["clockwise"] = 1
    with pytest.raises(InventorPlanError):
        FeaturePlan.from_dict({"name": "bad", "operations": [raw]})


def fake_coil_document():
    calls = SimpleNamespace(
        model_points=[], sketch_points=[], lines=[], grounds=[], axes=[], coils=[]
    )
    feature = SimpleNamespace(
        Extent=SimpleNamespace(
            Pitch=SimpleNamespace(Expression="8 mm"),
            Revolution=SimpleNamespace(Expression="6.5 ul"),
        )
    )

    def point(x, y, z):
        calls.model_points.append((x, y, z))
        return (x, y, z)

    def add_sketch_point(mapped, hole_center):
        assert mapped[0] == "mapped"
        assert hole_center is False
        calls.sketch_points.append(mapped)
        return mapped

    def add_axis(origin, vector, construction):
        calls.axes.append((origin, vector, construction))
        return SimpleNamespace()

    def add_coil(*arguments):
        calls.coils.append(arguments)
        return feature

    sketch = SimpleNamespace(
        ModelToSketchSpace=lambda p: ("mapped", p),
        SketchPoints=SimpleNamespace(Add=add_sketch_point),
        SketchLines=SimpleNamespace(AddByTwoPoints=lambda a, b: calls.lines.append((a, b))),
        GeometricConstraints=SimpleNamespace(AddGround=lambda p: calls.grounds.append(p)),
        Profiles=SimpleNamespace(AddForSolid=lambda: "profile"),
    )
    geometry = SimpleNamespace(CreatePoint=point, CreateUnitVector=lambda x, y, z: (x, y, z))
    definition = SimpleNamespace(
        WorkPlanes=SimpleNamespace(Item=lambda index: ("plane", index)),
        Sketches=SimpleNamespace(Add=lambda plane: sketch),
        WorkAxes=SimpleNamespace(AddFixed=add_axis),
        Features=SimpleNamespace(CoilFeatures=SimpleNamespace(AddByPitchAndRevolution=add_coil)),
    )
    backend = InventorBackend(
        app=SimpleNamespace(TransientGeometry=geometry),
        constants=SimpleNamespace(kJoinOperation=20481, kCutOperation=20482),
    )
    return backend, SimpleNamespace(ComponentDefinition=definition), calls, feature


@pytest.mark.parametrize("operation,enum", [("join", 20481), ("cut", 20482)])
def test_coil_backend_converts_only_lengths_and_maps_global_z(operation, enum):
    backend, document, calls, feature = fake_coil_document()
    result = backend._add_coil(document, Coil(PROFILE, 8, 6.5, operation, True, True))
    assert result is feature
    assert calls.model_points[:4] == [(r / 10, 0, z / 10) for r, z in PROFILE]
    assert calls.axes == [((0, 0, 0), (0, 0, 1), False)]
    assert len(calls.lines) == len(calls.grounds) == 4
    arguments = calls.coils[0]
    assert arguments[0] == "profile"
    assert arguments[2:] == (
        0.8,
        6.5,
        enum,
        True,
        True,
        "0 deg",
        False,
        "90 deg",
        "90 deg",
        False,
        "90 deg",
        "90 deg",
    )


def test_coil_pitch_and_revolution_bindings_reach_separate_parameters():
    backend, _, _, feature = fake_coil_document()
    backend._bind_feature_parameter(feature, "in_pitch", target="pitch")
    backend._bind_feature_parameter(feature, "in_turns", target="revolutions")
    assert feature.Extent.Pitch.Expression == "in_pitch"
    assert feature.Extent.Revolution.Expression == "in_turns"


def test_coil_binding_casts_early_bound_extent_when_needed(monkeypatch):
    backend, _, _, _ = fake_coil_document()
    extent = object()
    parameter = SimpleNamespace(Expression="")
    seen = []

    def cast(value, interface):
        seen.append((value, interface))
        return SimpleNamespace(Pitch=parameter)

    monkeypatch.setattr("autodesk_pyinventor.backend._cast_to", cast)
    backend._bind_feature_parameter(SimpleNamespace(Extent=extent), "pitch", target="pitch")
    assert seen == [(extent, "PitchAndRevolutionCoilExtent")]
    assert parameter.Expression == "pitch"


def test_execute_plan_dispatches_coil_and_wraps_native_failure():
    backend, document, calls, feature = fake_coil_document()
    parameters = Parameters()
    document.ComponentDefinition.Parameters = SimpleNamespace(UserParameters=parameters)
    plan = FeaturePlan(
        "coil",
        operations=[Coil(PROFILE, 8, 6.5)],
        parameters={"pitch": 8},
        typed_parameters={"turns": TypedParameter(6.5, "ul")},
        parameter_bindings=[
            ParameterBinding(0, "pitch", "pitch"),
            ParameterBinding(0, "revolutions", "turns"),
        ],
    )
    backend.execute_plan(document, plan)
    assert parameters.created == [("pitch", "8 mm", "mm"), ("turns", "6.5 ul", "ul")]
    assert len(calls.coils) == 1
    assert feature.Extent.Pitch.Expression == "pitch"
    assert feature.Extent.Revolution.Expression == "turns"

    def fail(*args):
        raise RuntimeError("native coil failed")

    document.ComponentDefinition.Features.CoilFeatures.AddByPitchAndRevolution = fail
    with pytest.raises(InventorGeometryError, match="native coil failed"):
        backend._add_coil(document, Coil(PROFILE, 8, 1))


def test_custom_interface_cast_exposes_early_bound_extent():
    from types import SimpleNamespace

    from autodesk_pyinventor.backend import InventorBackend

    parameter = SimpleNamespace(Expression="52 mm")
    base_extent = object()
    calls = []

    def cast_extent(obj, name):
        calls.append((obj, name))
        assert obj is base_extent and name == "DistanceExtent"
        return SimpleNamespace(Distance=parameter)

    backend = InventorBackend(None, None, interface_cast=cast_extent)
    backend._bind_feature_parameter(SimpleNamespace(Extent=base_extent), "in_pitch * 6.5 ul")
    assert parameter.Expression == "in_pitch * 6.5 ul"
    assert calls == [(base_extent, "DistanceExtent")]
