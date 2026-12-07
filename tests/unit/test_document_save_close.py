from types import SimpleNamespace

import pytest

from autodesk_pyinventor.backend import InventorBackend
from autodesk_pyinventor.exceptions import InventorDocumentError


@pytest.mark.parametrize("save_changes", [False, True])
def test_close_uses_skip_save_and_saves_only_explicit_document(save_changes: bool) -> None:
    calls = []
    document = SimpleNamespace(
        Save2=lambda dependents: calls.append(("save", dependents)),
        Close=lambda skip_save: calls.append(("close", skip_save)),
    )
    backend = InventorBackend(app=object(), constants=object())
    backend.close_document(document, save_changes=save_changes)
    assert calls == ([("save", False)] if save_changes else []) + [("close", True)]


def test_failed_save_keeps_document_open() -> None:
    def refuse_save(dependents: bool) -> None:
        raise OSError("disk full")

    document = SimpleNamespace(Save2=refuse_save, Close=lambda _: pytest.fail("must stay open"))
    backend = InventorBackend(app=object(), constants=object())
    with pytest.raises(InventorDocumentError, match="disk full"):
        backend.close_document(document, save_changes=True)
