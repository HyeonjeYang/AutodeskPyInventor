# Changelog

## 0.2.0 — Unreleased

- Recover running Inventor sessions when generated COM wrappers are stale, without
  starting another instance or modifying the global wrapper cache.
- Wait briefly for an owned Inventor process to exit; preserve reused applications.
- Use the same connection and ownership rules in `doctor`.
- Correct the document close flag and save only the specified document.
- Add typed parameters and native coils with pitch/revolution parameter bindings.
- Add rounded plate and frame recipes with curved-corner opening validation.
- Add read-only solid measurements and binary/ASCII STL size checks.
- Add opt-in UTF-8 error logs, troubleshooting notes, and credential ignore rules.
- Add regression tests and opt-in Inventor checks for the new geometry and bindings.
