# Inventor COM Quirks

Current avoidance rules:

- Use the shared connection helper, which loads generated wrappers when available
  and retains cache-independent attachment when they are stale.
- Load `win32com.client.constants` after dispatch; an empty constants object needs
  the backend's narrow fallback enum set.
- Fail clearly if required Inventor constants are unavailable.
- Do not use `Documents.Add()` for MVP part creation.
- Find a standard `.ipt` template, copy it to the output path, then open the copy.
- Never save modifications back to the original template.
- Use Inventor collection `.Item(n)` calls.
- Treat Inventor collections as one-indexed.
- Use `WorkPlanes.Item(3)` for XY.
- Do not create a zero-offset work plane.
- Hide nonzero offset work planes.
- Do not rely on annular profile detection from concentric circles.
- Create all outer solids first.
- Apply the central bore once at the end.
- Export STL through the STL translator add-in
  (`{533E9A98-FC3B-11D4-8E7E-0010B541CD80}`, cast to `TranslatorAddIn`) with explicit
  options: `ExportUnits` 5 = mm (4 = cm, 2 = inch), `Resolution` 0/1/2 = high/medium/low.
  `part_doc.SaveAs(stl_path, True)` silently reuses the translator's last saved units.
- Call `Activate()` on the STL translator first: an inactive translator accepts
  `SaveCopyAs` without error but writes no file.
- Gencache (early-bound) wrappers return base interfaces that hide members until
  `win32com.client.CastTo`: `ExtrudeFeature.Extent` → `"DistanceExtent"` (for
  `Distance`), `Documents.Open`/`Documents.Add` → `"PartDocument"` or
  `"AssemblyDocument"` (for `ComponentDefinition`), an add-in → `"TranslatorAddIn"`.
- The default `Standard.ipt` template may be inch-based; set
  `UnitsOfMeasure.LengthUnits = kMillimeterLengthUnits` if the saved part should display mm.
- A hidden Inventor (`Visible = False`) started through COM is not registered for
  `GetActiveObject`, so later connections cannot reuse it, and it keeps running after
  Python exits. Call `app.quit_if_launched()` (the CLI does this unless `--visible`).
- A session found by `GetActiveObject` belongs to the user: never hide or quit it.
- `Application.Quit()` can return before its COM server finishes exiting. For a
  process launched by this connection, `quit_if_launched()` captures the process
  from `MainFrameHWND` and waits up to 10 seconds with a synchronization-only
  handle. Missing window/process access falls back to `Quit()`; a timeout warns
  without terminating the process. Reused user sessions are never inspected or waited on.

Assembly placement rule for future work:

```python
tg = app.TransientGeometry
matrix = tg.CreateMatrix()
vec = tg.CreateVector(x_cm, y_cm, z_cm)
matrix.SetTranslation(vec)
```

Do not write translation by assigning matrix cells.

- Reusing a running COM Application still requires EnsureDispatch on that object to load its type library. If the generated wrapper cache is broken, retain the running object and use the narrow backend fallback constants; an empty win32com.client.constants object is not a loaded enum set. Never delete the user's global cache automatically.

## Workplanes and document updates

- `MeasureTools.GetMinimumDistance` may return `(distance, context)` through an early-bound wrapper because of its ByRef context argument. Unwrap the first item before converting the internal-centimeter result to millimeters.
- Determine an offset work plane's sign from the actual base plane normal. The installed Standard.ipt XZ plane normal is +Y; assuming -Y doubled an assembly's lateral axis offset.
- Set `Application.SilentOperation` before `Documents.Open`, not only after opening. A saved assembly whose referenced parts changed can otherwise wait on its update question. Preserve the previous setting after the owned operation.
- Generated CAD and detailed exception logs remain local; `local_errors/` is ignored.

## Active-object wrapper cache failure

- `win32com.client.GetActiveObject` can successfully find the running Inventor and then raise `KeyError('_dispobj_')` inside its generated Python `__WrapDispatch` constructor. That exception does not mean Inventor is absent.
- After cached active-object lookup fails, query `pythoncom.GetActiveObject`, request `IID_IDispatch`, and use `win32com.client.dynamic.DumbDispatch` to attach without generated wrapper/type-info caches. Skip `EnsureDispatch` after this recovery; use the existing narrow constants fallback when enums are unavailable.
- A raw server that cannot be wrapped is a connection error: do not launch another Inventor. Recovered sessions are reused, never hidden or quit by this connection. No global `gen_py` cache is deleted.
- Offline regressions cover stale cached wrappers with a raw active server, both visibility requests, and raw attachment failure without a duplicate launch.

- When a project uses a generated type-library class constructor after raw recovery, pass the underlying IDispatch (`typelib.Application(backend.app._oleobj_)`), not the `dynamic.CDispatch` Python wrapper itself. This is a caller-side cast requirement; the reused backend connection is already valid.

## Further Inventor 2026 native observations

These are measured API behaviors from owned scratch documents. Detailed raw
exceptions and geometry reports stay in the ignored `local_errors/` directory.

- Clockwise rounded-triangle arcs created by
  `SketchArcs.AddByCenterStartEndPoint` returned the requested end point as
  `StartSketchPoint`, and the requested start point as `EndSketchPoint`. The
  returned points reused the original constrained SketchPoints. Match canonical
  endpoint identities to the requested direction before adding coincidence
  constraints; forcing the opposite pair overconstrains the sketch.
- `RectangularPatternDefinition.YCount` rejected a linked parameter name before
  feature creation despite the parameter and spacing being valid. A numeric
  initial count, followed by the created pattern's `YCount.Expression` binding,
  retained associativity: changing the source row parameter10 to9 to10 produced
  210,189,210 real bodies and pattern elements. Do not replace that expression
  with a permanently evaluated numeric count.
- In a document with multiple bodies, `FilletFeatures.AddSimple` with
  `AllFillets=True` selected the global/default body even when another body's
  `ConcaveEdges` was supplied. Creating a `FilletDefinition`, adding a constant
  radius edge set from the intended body's native `ConcaveEdges`, and then
  adding the definition scoped the operation correctly. The resulting edge set
  reported `AllFillets=False`; geometry, referenced edges, radius changes,
  dimensional changes, and suppression/restoration were checked independently.
- `SurfaceBody.Volume(PrecisionPercent)` requests relative accuracy, not a fixed
  absolute error. Subtracting two large volumes to measure a small fillet can
  amplify measurement error. Tighten the requested accuracy successively and
  compare the resulting local change against its actual error budget. Autodesk
  documents hardcoded convergence limits and recommends this comparison:
  https://help.autodesk.com/cloudhelp/2026/ENU/Inventor-API/files/SurfaceBody_Volume.htm
- A work-plane expression can use only parameters available in its own document.
  Linking a derived style output does not also link every parameter used by its
  source formula. Prefer expressions in the already linked outputs or explicitly
  add the required links before assigning a plane offset.
- The iLogic security scanner rejected an external read-only collector before
  `Main` because it used `Marshal.IsComObject` and `Type.IsEnum`. Security settings
  were retained. Exact Inventor interface checks with `TypeOf` and an enum
  carrier check with `TypeOf ... Is System.Enum` passed the scanner and matched
  the existing Python collector's complete three-document result. This is a
  mechanism test, not qualification of the optional full-project collector.

- Only `MK_E_UNAVAILABLE` from the raw ROT lookup is treated as no running
  server. Access-denied, rejected RPC calls and unexpected lookup failures raise
  `InventorConnectionError` without launching, hiding, or claiming ownership of
  another application.
- Reconfiguring local diagnostics after UTC midnight replaces only the helper's
  own handler for the same resolved repository directory. External handlers and
  explicitly configured handlers for another repository are preserved.


## Doctor diagnostics and offline tests

- The `doctor` command performs live COM diagnostics. It uses the shared
  connection helper so stale cached active wrappers receive the backend's raw
  ROT recovery and ownership rules. Cleanup calls `quit_if_launched()`; it never
  infers ownership from visibility or quits a reused application.
- Unit tests for diagnostics must replace both dependency imports and the
  connection helper. An unmocked `main(["doctor"])` in the former output test
  could activate Inventor on Windows, despite the unit test itself passing.
  The replacement tests use fake applications and reject native imports.

## Read-only checks and save scope

- `Document.Close` takes `SkipSave`, so passing a variable named `save_changes`
  directly reverses its meaning. Save explicitly when requested, then close with
  `SkipSave=True`. `Save2(False)` saves only the specified document.
- Grounding sketch entities changes the document. Keep repair routines separate
  from inspection; do not ground a sketch merely to make a health report pass.
- Overall bounds do not prove the presence of a retaining lip or an unobstructed
  rounded opening. Check actual solid/exported sections at the feature's height.
- A rigid assembly placement requires a proper rotation with determinant+1.
  Swapping two axes while retaining the third produces a reflection.
