# Troubleshooting

## Start with doctor

```powershell
autodesk-pyinventor doctor
```

It checks OS, Python, pywin32, Inventor COM, constants, part template discovery, and current directory
writability.

Use strict mode in automation:

```powershell
autodesk-pyinventor doctor --strict
```

## `pywin32 is not installed`

Run:

```powershell
python -m pip install pywin32
```

## `Inventor COM connection failed`

Make sure Autodesk Inventor is installed and starts normally.

## Stale wrappers, `_dispobj_`, or unavailable constants

A wrapper-cache exception does not establish that Inventor is absent. The
connection helper tries cache-independent attachment and a narrow constants
fallback before considering another launch. It never deletes the global `gen_py`
cache. If a registered server cannot be attached, the original error is reported.
Close or repair that session explicitly, then rerun `doctor`; do not start a loop
that launches another application for every connection error.

## `Template not found`

Pass a template explicitly:

```powershell
autodesk-pyinventor disk --template C:\path\to\Standard.ipt --output C:\temp\disk.ipt --od 80
```

## CLI dry run works but real execution fails

Dry run only validates the feature plan. Real execution also needs Windows, pywin32, Autodesk
Inventor, a writable output directory, and a part template.

## Integration tests are skipped

Set the opt-in environment variable:

```powershell
$env:AUTODESK_PYINVENTOR_RUN_INTEGRATION=1
pytest tests/integration
```

## Local automation error logs

Scripts can opt in to UTF-8 exception logs in the repository's git-ignored
`local_errors/` directory. Nothing is uploaded. Call `logger.exception` inside
an exception handler to retain the full traceback and COM HRESULT details.
Repeated setup on the same logger does not duplicate the file handler.

```python
import logging
from pathlib import Path
from autodesk_pyinventor.diagnostics import configure_error_logging

logger = logging.getLogger("cad_build")
log_path = configure_error_logging(
    repo_root=Path.cwd(),  # Run from the repository checkout.
    logger=logger,
    context={"model": "frame", "operation": "build"},
)
try:
    run_build()
except Exception:
    logger.exception("Build failed")
    raise
```

Logs include Python/platform details and caller-provided context. They do not
collect environment variables. Close/remove the file handler when a long-running
host no longer needs it.

## Save prompts or unexpected saves while closing

Inventor's `Document.Close` argument is `SkipSave`. `Close(True)` discards unsaved
changes and closes silently. The public `Part.close(save_changes=False)` follows
that meaning; `save_changes=True` first saves the specified document with
`Save2(False)`, then closes it. Dirty dependent documents are left alone. If saving
fails, the part remains open.

## Export succeeded but the model is the wrong size

Use the STL translator with explicit mm units and compare all three dimensions
using `require_stl_size`. A successful translator call or nonempty file does not
establish scale. The library will not silently multiply a suspect mesh by ten.
See [modeling and verification](modeling.md) for a complete example.

## Suppressed occurrences and mesh imports

Unsuppress an occurrence before assigning its transformation; suppress it again
after the placement change. Skip suppressed occurrences when checking active
assembly references and interference.

`MeshFeatures.Add` returned `E_NOTIMPL` in Inventor2026 experiments. Opening through
the STL translator worked with explicit mm import units. Disable color import for
an STL with no intended color data; unused triangle attributes can otherwise make
the imported object appear black. Native mesh import and 3MF writing are not
exposed by this library yet.

## Shutdown RPC diagnostics in pytest

Inventor2026 checks have completed successfully while pytest's Windows exception
handler printed `0x800706ba` during session teardown. Keep the full log and check the
test exit code, saved/reopened geometry, and owned-process shutdown separately.
Treat a nonzero exit or unfinished owned process as an unresolved failure. Do not
terminate a reused application to silence a diagnostic.

## Keep credentials out of commits

`.env`, `.env.*`, common private-key files, and local error logs are ignored.
`.env.example` and `.env.sample` may be tracked with placeholders only. Ignore rules
do not remove tracked files or old commits. Review `git diff --cached` and use a
secret scanner before publishing. If a real credential was committed, revoke it
at its provider; removing the current file does not invalidate the old value.

Logs preserve tracebacks and caller-supplied context. Keep credentials out of that
context and review logs before sharing them.
