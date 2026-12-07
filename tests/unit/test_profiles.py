import pytest

from autodesk_pyinventor import rounded_frame_plan, rounded_plate_plan
from autodesk_pyinventor.exceptions import InventorValidationError
from autodesk_pyinventor.plan import CircleExtrude, FeaturePlan


def test_rounded_frame_serializes_exact_circular_corners_after_outer_joins() -> None:
    plan = rounded_frame_plan(
        width=50,
        height=36,
        thickness=3,
        corner_radius=4,
        opening_width=42,
        opening_height=28,
        opening_corner_radius=2,
        x=8,
        y=-2,
        z=6,
    )
    assert FeaturePlan.from_json(plan.to_json()) == plan
    assert all(op.operation == "join" for op in plan.operations[:6])
    assert all(op.operation == "cut" for op in plan.operations[6:])
    circles = [op for op in plan.operations if isinstance(op, CircleExtrude)]
    assert sorted(op.diameter_mm for op in circles) == [4] * 4 + [8] * 4
    assert all(op.z_mm == 6 and op.length_mm == 3 for op in circles)


def test_hole_bounding_box_fits_but_square_corners_cross_rounded_outer_is_rejected() -> None:
    with pytest.raises(InventorValidationError, match="curved"):
        rounded_frame_plan(
            width=20,
            height=20,
            thickness=2,
            corner_radius=8,
            opening_width=18,
            opening_height=18,
            opening_corner_radius=0,
        )
    rounded_frame_plan(
        width=20,
        height=20,
        thickness=2,
        corner_radius=8,
        opening_width=18,
        opening_height=18,
        opening_corner_radius=7,
    ).validate()


@pytest.mark.parametrize("width,height,radius,count", [(10, 8, 0, 1), (10, 8, 4, 3), (8, 8, 4, 1)])
def test_square_capsule_and_circle_limits_have_no_zero_width_operations(
    width: float, height: float, radius: float, count: int
) -> None:
    plan = rounded_plate_plan(width=width, height=height, thickness=2, corner_radius=radius)
    assert len(plan.operations) == count
    plan.validate()


@pytest.mark.parametrize("overrides", [{"thickness": 0}, {"corner_radius": 9}, {"width": True}])
def test_invalid_plate_dimensions_are_rejected(overrides) -> None:
    kwargs = dict(width=20, height=10, thickness=2, corner_radius=2)
    with pytest.raises(InventorValidationError):
        rounded_plate_plan(**(kwargs | overrides))
