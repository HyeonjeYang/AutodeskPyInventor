# Modeling and verification

## Rounded frames

```python
from autodesk_pyinventor import rounded_frame_plan

plan = rounded_frame_plan(
    width=50, height=36, thickness=3, corner_radius=4,
    opening_width=42, opening_height=28, opening_corner_radius=2,
)
plan.validate()
print(plan.to_json())
```

The profile is centered on XY; optional `x`, `y`, and `z` values locate it in mm.
Corners are circular surfaces made from rectangles and circles. Zero radius gives
square corners; half the smaller dimension gives a capsule or circle. Outer joins
precede all opening cuts. Openings that cross a curved outer corner are rejected.

Dimensions are literal geometry. Regenerate the plan when changing the profile;
these recipes do not bind every dimension to Inventor user parameters. A positive
wall is a geometric condition, not a printer's minimum wall thickness.

## Typed parameters and coils

Legacy `FeaturePlan.parameters` remains a millimeter mapping. Use
`typed_parameters` for quantities with another meaning:

```python
from autodesk_pyinventor import Coil, FeaturePlan, TypedParameter
from autodesk_pyinventor.plan import ParameterBinding

plan = FeaturePlan(
    "coil",
    operations=[Coil(((8, 0), (9, 0), (9, 1), (8, 1)), pitch_mm=3, revolutions=2)],
    typed_parameters={
        "coil_pitch": TypedParameter(3, "mm"),
        "coil_turns": TypedParameter(2, "ul"),
        "mount_angle": TypedParameter(30, "deg"),
        "label": TypedParameter('Sample "A"', "text"),
    },
    parameter_bindings=[
        ParameterBinding(0, "pitch", "coil_pitch"),
        ParameterBinding(0, "revolutions", "coil_turns"),
    ],
)
```

Coil profile points are `(radius, axial_z)` in mm with implicit closure. The axis
is global Z. `clockwise` and `reverse_axis` are separate boolean options. Ends are
natural; conical coils, transitions, and arbitrary paths are outside this operation.
A cut coil requires an existing solid. A valid planar profile does not guarantee
that Inventor can build every self-overlapping pitch/profile combination.

Bindings retain associativity for supported feature parameters. Fixed offset work
planes and literal profile points must be regenerated when their placement changes.
Text parameters use literal values so quotes are not parsed as expressions.

## Check the saved geometry and export

```python
from autodesk_pyinventor import Part, connect, require_stl_size, rounded_frame_plan

plan = rounded_frame_plan(
    width=50, height=36, thickness=3, corner_radius=4,
    opening_width=42, opening_height=28, opening_corner_radius=2,
)
connection = connect(visible=False)
part = None
try:
    part = Part.new(app=connection, name=plan.name, path="generated/frame.ipt")
    part.execute(plan)
    report = part.inspect()
    assert report.solid_body_count == 1 and not report.requires_update
    part.save()
    part.export_stl("generated/frame.stl")
    require_stl_size("generated/frame.stl", (50, 36, 3), tolerance_mm=0.1)
finally:
    if part is not None:
        part.close()
    connection.quit_if_launched()
```

`inspect_part(document)` also accepts a native part document. It reads all solid
bodies, uses `SurfaceBody.PreciseRangeBox` (Inventor2022+), and converts database cm
and cm³ to mm and mm³. Its `volume_precision` argument is passed unchanged to
`SurfaceBody.Volume` as a relative accuracy request. Compare successive values when
measuring a small difference between large volumes.

Inspection does not update or save a document, alter sketch constraints, or repair
features. `requires_update=True` is reported unchanged. For a saved-file check,
close and reopen the explicit part, then inspect it again.

STL carries no unit metadata. The reader checks record structure and finite
vertices; it does not establish watertightness, wall thickness, self-intersections,
or printability. `require_stl_size` compares all three dimensions and never rescales
the mesh. Choose tolerances for the part's intended use rather than numerical noise.

For a seating lip, latch, or aperture, also inspect the actual exported sections.
A later through-cut can remove a lip while leaving the overall bounds unchanged.
Likewise, width and height checks alone miss obstruction at rounded opening corners.
Geometry checks do not establish material strength, retention force, or moving-part
clearances.
