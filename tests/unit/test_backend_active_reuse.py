from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from autodesk_pyinventor import backend as backend_module
from autodesk_pyinventor.backend import InventorBackend
from autodesk_pyinventor.exceptions import InventorConnectionError


class _FakeComError(OSError):
    def __init__(self, hresult: int) -> None:
        super().__init__("ROT lookup failed")
        self.hresult = hresult


@pytest.mark.parametrize("visible", [False, True])
@pytest.mark.parametrize("initial_visible", [False, True])
def test_stale_active_wrapper_reuses_raw_server_without_launch_or_cache(
    monkeypatch: pytest.MonkeyPatch, visible: bool, initial_visible: bool
) -> None:
    calls: list[Any] = []
    dispatch = object()
    user_app = SimpleNamespace(Visible=initial_visible, Quit=lambda: calls.append("quit"))

    def stale_wrapper(prog_id: str) -> None:
        calls.append(("wrapped_active", prog_id))
        raise KeyError("_dispobj_")

    def raw_active(prog_id: str) -> Any:
        calls.append(("raw_active", prog_id))
        return SimpleNamespace(QueryInterface=query_interface)

    def query_interface(iid: Any) -> Any:
        calls.append(("query_interface", iid))
        return dispatch

    def dumb_dispatch(raw: Any) -> Any:
        assert raw is dispatch
        calls.append("dumb_dispatch")
        return user_app

    def forbidden_launch(value: Any) -> None:
        raise AssertionError("Cache/launch path was reached despite a running raw server")

    client = SimpleNamespace(
        GetActiveObject=stale_wrapper,
        gencache=SimpleNamespace(EnsureDispatch=forbidden_launch),
        dynamic=SimpleNamespace(DumbDispatch=dumb_dispatch, Dispatch=forbidden_launch),
        constants=SimpleNamespace(),
    )
    modules = {
        "pythoncom": SimpleNamespace(
            CoInitialize=lambda: calls.append("initialize"),
            GetActiveObject=raw_active,
            IID_IDispatch="IID_IDispatch",
        ),
        "win32com.client": client,
    }
    monkeypatch.setattr(backend_module.os, "name", "nt")
    monkeypatch.setattr(backend_module, "import_module", modules.__getitem__)

    backend = InventorBackend.connect(visible=visible)

    assert backend.app is user_app
    assert backend.launched is False
    assert user_app.Visible is (initial_visible or visible)
    assert backend.constants.kPartDocumentObject == 12290
    assert backend.quit_if_launched() is False
    assert calls == [
        "initialize",
        ("wrapped_active", "Inventor.Application"),
        ("raw_active", "Inventor.Application"),
        ("query_interface", "IID_IDispatch"),
        "dumb_dispatch",
    ]


@pytest.mark.parametrize("failure", ["query_interface", "dumb_dispatch"])
def test_present_raw_server_attachment_failure_never_launches_duplicate(
    monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    launches: list[Any] = []

    def stale_wrapper(prog_id: str) -> None:
        raise KeyError("_dispobj_")

    def query_interface(iid: Any) -> Any:
        if failure == "query_interface":
            raise OSError("raw attachment failure")
        return object()

    def dumb_dispatch(raw: Any) -> None:
        raise OSError("raw attachment failure")

    client = SimpleNamespace(
        GetActiveObject=stale_wrapper,
        gencache=SimpleNamespace(EnsureDispatch=lambda value: launches.append(value)),
        dynamic=SimpleNamespace(DumbDispatch=dumb_dispatch,
                                Dispatch=lambda value: launches.append(value)),
        constants=SimpleNamespace(),
    )
    modules = {
        "pythoncom": SimpleNamespace(
            CoInitialize=lambda: None,
            GetActiveObject=lambda prog_id: SimpleNamespace(QueryInterface=query_interface),
            IID_IDispatch="IID_IDispatch",
        ),
        "win32com.client": client,
    }
    monkeypatch.setattr(backend_module.os, "name", "nt")
    monkeypatch.setattr(backend_module, "import_module", modules.__getitem__)

    with pytest.raises(InventorConnectionError, match="No new instance was launched"):
        InventorBackend.connect(visible=False)
    assert launches == []


@pytest.mark.parametrize("visible", [False, True])
@pytest.mark.parametrize("hresult", [None, -2147024891, -2147023174])
def test_unexpected_raw_lookup_error_never_launches_or_changes_an_application(
    monkeypatch: pytest.MonkeyPatch, visible: bool, hresult: int | None
) -> None:
    calls: list[str] = []
    raw_error = OSError("ROT lookup failed") if hresult is None else _FakeComError(hresult)

    def stale_wrapper(prog_id: str) -> None:
        calls.append("cached_lookup")
        raise KeyError("_dispobj_")

    def raw_lookup(prog_id: str) -> None:
        calls.append("raw_lookup")
        raise raw_error

    def forbidden_side_effect(*args: Any, **kwargs: Any) -> None:
        pytest.fail("Unexpected lookup failure must not touch an application")

    class NoConnection(InventorBackend):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            forbidden_side_effect()

    client = SimpleNamespace(
        GetActiveObject=stale_wrapper,
        gencache=SimpleNamespace(EnsureDispatch=forbidden_side_effect),
        dynamic=SimpleNamespace(
            DumbDispatch=forbidden_side_effect, Dispatch=forbidden_side_effect
        ),
        DispatchEx=forbidden_side_effect,
    )
    modules = {
        "pythoncom": SimpleNamespace(CoInitialize=lambda: None, GetActiveObject=raw_lookup),
        "win32com.client": client,
    }
    monkeypatch.setattr(backend_module.os, "name", "nt")
    monkeypatch.setattr(backend_module, "import_module", modules.__getitem__)

    with pytest.raises(InventorConnectionError, match="No new instance was launched") as error:
        NoConnection.connect(visible=visible)

    assert error.value.__cause__ is raw_error
    assert calls == ["cached_lookup", "raw_lookup"]


@pytest.mark.parametrize("visible", [False, True])
def test_documented_raw_object_unavailable_allows_a_new_owned_connection(
    monkeypatch: pytest.MonkeyPatch, visible: bool
) -> None:
    calls: list[str] = []
    new_app = SimpleNamespace(Visible=None)
    unavailable = _FakeComError(-2147221021)

    def no_active_object(prog_id: str) -> None:
        calls.append("lookup")
        raise unavailable

    def launch(prog_id: str) -> Any:
        assert prog_id == "Inventor.Application"
        calls.append("launch")
        return new_app

    client = SimpleNamespace(
        GetActiveObject=no_active_object,
        gencache=SimpleNamespace(EnsureDispatch=launch),
        constants=SimpleNamespace(),
    )
    modules = {
        "pythoncom": SimpleNamespace(
            CoInitialize=lambda: None, GetActiveObject=no_active_object
        ),
        "win32com.client": client,
    }
    monkeypatch.setattr(backend_module.os, "name", "nt")
    monkeypatch.setattr(backend_module, "import_module", modules.__getitem__)

    connection = InventorBackend.connect(visible=visible)

    assert connection.app is new_app
    assert connection.launched is True
    assert new_app.Visible is visible
    assert calls == ["lookup", "lookup", "launch"]
