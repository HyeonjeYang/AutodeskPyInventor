from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from autodesk_pyinventor import backend as backend_module
from autodesk_pyinventor import cli
from autodesk_pyinventor.app import InventorApp
from autodesk_pyinventor.backend import InventorBackend
from autodesk_pyinventor.exceptions import InventorConnectionError


class _FakeInventor:
    def __init__(self) -> None:
        self.quit_calls = 0

    def Quit(self) -> None:  # noqa: N802 - COM name
        self.quit_calls += 1


def _app(*, launched: bool) -> tuple[InventorApp, _FakeInventor]:
    raw = _FakeInventor()
    backend = InventorBackend(app=raw, constants=SimpleNamespace(), launched=launched)
    return InventorApp(backend=backend), raw


def test_quit_if_launched_only_quits_instances_this_connection_started() -> None:
    launched_app, launched_raw = _app(launched=True)
    reused_app, reused_raw = _app(launched=False)

    assert launched_app.quit_if_launched() is True
    assert launched_app.quit_if_launched() is False  # already quit
    assert reused_app.quit_if_launched() is False
    assert (launched_raw.quit_calls, reused_raw.quit_calls) == (1, 0)


def _fake_exit_wait(
    monkeypatch: pytest.MonkeyPatch, calls: list[Any], *, result: int = 0
) -> Any:
    handle = SimpleNamespace(Close=lambda: calls.append("close"))

    def get_process_id(hwnd: int) -> tuple[int, int]:
        calls.append(("pid", hwnd))
        return 7, 42

    def open_process(access: int, inherit: bool, process_id: int) -> Any:
        calls.append(("open", access, inherit, process_id))
        return handle

    def wait_for_exit(process: Any, timeout_ms: int) -> int:
        assert process is handle
        calls.append(("wait", timeout_ms))
        return result

    modules = {
        "win32process": SimpleNamespace(GetWindowThreadProcessId=get_process_id),
        "win32api": SimpleNamespace(OpenProcess=open_process),
        "win32event": SimpleNamespace(WaitForSingleObject=wait_for_exit, WAIT_TIMEOUT=258),
    }
    monkeypatch.setattr(backend_module, "import_module", modules.__getitem__)
    return modules


def test_owned_quit_waits_for_normal_process_exit_and_closes_handle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[Any] = []
    _fake_exit_wait(monkeypatch, calls)
    raw = SimpleNamespace(MainFrameHWND=123, Quit=lambda: calls.append("quit"))
    backend = InventorBackend(app=raw, constants=SimpleNamespace(), launched=True)

    assert backend.quit_if_launched() is True
    assert backend.quit_if_launched() is False
    assert calls == [
        ("pid", 123),
        ("open", 0x00100000, False, 42),
        "quit",
        ("wait", 10_000),
        "close",
    ]
    assert backend.launched is False


def test_reused_quit_never_inspects_window_or_imports_wait_apis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class UserInventor:
        @property
        def MainFrameHWND(self) -> int:  # noqa: N802 - COM name
            pytest.fail("must not inspect a reused user instance")

        def Quit(self) -> None:  # noqa: N802 - COM name
            pytest.fail("must not quit a reused user instance")

    monkeypatch.setattr(
        backend_module, "import_module", lambda name: pytest.fail("must not import wait APIs")
    )
    backend = InventorBackend(app=UserInventor(), constants=SimpleNamespace(), launched=False)

    assert backend.quit_if_launched() is False


def test_owned_quit_without_window_does_not_need_wait_apis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        backend_module, "import_module", lambda name: pytest.fail("window is unavailable")
    )
    app, raw = _app(launched=True)

    assert app.quit_if_launched() is True
    assert raw.quit_calls == 1


def test_owned_quit_with_unavailable_process_handle_is_nonfatal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[Any] = []
    modules = _fake_exit_wait(monkeypatch, calls)

    def denied_handle(*args: Any) -> None:
        raise OSError("access denied")

    modules["win32api"].OpenProcess = denied_handle
    raw = SimpleNamespace(MainFrameHWND=123, Quit=lambda: calls.append("quit"))
    backend = InventorBackend(app=raw, constants=SimpleNamespace(), launched=True)

    assert backend.quit_if_launched() is True
    assert calls == [("pid", 123), "quit"]
    assert backend.launched is False


def test_owned_quit_exit_timeout_is_bounded_and_nonfatal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[Any] = []
    _fake_exit_wait(monkeypatch, calls, result=258)
    raw = SimpleNamespace(MainFrameHWND=123, Quit=lambda: calls.append("quit"))
    backend = InventorBackend(app=raw, constants=SimpleNamespace(), launched=True)

    with pytest.warns(RuntimeWarning, match="did not exit within 10 seconds"):
        assert backend.quit_if_launched() is True

    assert calls[-3:] == ["quit", ("wait", 10_000), "close"]
    assert backend.launched is False


def test_owned_quit_failure_closes_handle_without_waiting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[Any] = []
    _fake_exit_wait(monkeypatch, calls)

    def failed_quit() -> None:
        calls.append("quit")
        raise OSError("quit failed")

    raw = SimpleNamespace(MainFrameHWND=123, Quit=failed_quit)
    backend = InventorBackend(app=raw, constants=SimpleNamespace(), launched=True)

    with pytest.raises(InventorConnectionError, match="quit failed"):
        backend.quit_if_launched()

    assert calls == [("pid", 123), ("open", 0x00100000, False, 42), "quit", "close"]
    assert backend.launched is True


class _UnavailableObjectError(OSError):
    hresult = -2147221021


def _fake_win32(running: SimpleNamespace | None, launched: SimpleNamespace) -> Any:
    def get_active_object(prog_id: str) -> SimpleNamespace:
        if running is None:
            raise _UnavailableObjectError("Operation unavailable")
        return running

    client = SimpleNamespace(
        GetActiveObject=get_active_object,
        gencache=SimpleNamespace(
            EnsureDispatch=lambda value: launched if isinstance(value, str) else value
        ),
        constants=SimpleNamespace(),
    )
    modules = {
        "pythoncom": SimpleNamespace(
            CoInitialize=lambda: None, GetActiveObject=get_active_object
        ),
        "win32com.client": client,
    }
    return modules.__getitem__


def test_connect_hidden_never_hides_a_reused_user_session(monkeypatch: pytest.MonkeyPatch) -> None:
    user_session = SimpleNamespace(Visible=True)
    monkeypatch.setattr(backend_module.os, "name", "nt")
    monkeypatch.setattr(
        backend_module, "import_module", _fake_win32(user_session, SimpleNamespace())
    )

    backend = InventorBackend.connect(visible=False)

    assert backend.app is user_session
    assert backend.launched is False
    assert user_session.Visible is True


def test_connect_hides_and_marks_an_instance_it_launched(monkeypatch: pytest.MonkeyPatch) -> None:
    new_instance = SimpleNamespace(Visible=True)
    monkeypatch.setattr(backend_module.os, "name", "nt")
    monkeypatch.setattr(backend_module, "import_module", _fake_win32(None, new_instance))

    backend = InventorBackend.connect(visible=False)

    assert backend.app is new_instance
    assert backend.launched is True
    assert new_instance.Visible is False


@pytest.mark.parametrize("cache_failure", [False, True])
def test_reused_session_loads_type_library_and_handles_empty_constants(
    monkeypatch: pytest.MonkeyPatch, cache_failure: bool
) -> None:
    user_session = SimpleNamespace(Visible=True)
    calls: list[Any] = []

    def ensure_dispatch(value: Any) -> Any:
        calls.append(value)
        if cache_failure:
            raise AttributeError("broken gen_py cache")
        return value

    client = SimpleNamespace(
        GetActiveObject=lambda prog_id: user_session,
        gencache=SimpleNamespace(EnsureDispatch=ensure_dispatch),
        constants=SimpleNamespace(),
    )
    modules = {"pythoncom": SimpleNamespace(CoInitialize=lambda: None), "win32com.client": client}
    monkeypatch.setattr(backend_module.os, "name", "nt")
    monkeypatch.setattr(backend_module, "import_module", modules.__getitem__)

    backend = InventorBackend.connect(visible=False)

    assert calls == [user_session]
    assert backend.app is user_session
    assert backend.launched is False
    assert backend.constants.kPartDocumentObject == 12290
    assert backend.constants.kJoinOperation == 20481
    assert user_session.Visible is True


def test_reused_session_keeps_loaded_type_library_constants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_session = SimpleNamespace(Visible=True)
    typed_session = SimpleNamespace(Visible=True)
    constants = SimpleNamespace(kPartDocumentObject=12290, kSingleUserMode=12345)
    client = SimpleNamespace(
        GetActiveObject=lambda prog_id: user_session,
        gencache=SimpleNamespace(EnsureDispatch=lambda value: typed_session),
        constants=constants,
    )
    modules = {"pythoncom": SimpleNamespace(CoInitialize=lambda: None), "win32com.client": client}
    monkeypatch.setattr(backend_module.os, "name", "nt")
    monkeypatch.setattr(backend_module, "import_module", modules.__getitem__)

    backend = InventorBackend.connect(visible=False)

    assert backend.app is typed_session
    assert backend.constants is constants
    assert backend.constants.kSingleUserMode == 12345
    assert backend.launched is False
    assert user_session.Visible is True


@pytest.mark.parametrize(
    ("visible", "launched", "expected_quits"),
    [(False, True, 1), (False, False, 0), (True, True, 0)],
)
def test_cli_session_quits_only_a_hidden_instance_it_launched(
    monkeypatch: pytest.MonkeyPatch, visible: bool, launched: bool, expected_quits: int
) -> None:
    app, raw = _app(launched=launched)
    monkeypatch.setattr(cli, "connect", lambda *, visible: app)

    with pytest.raises(RuntimeError):
        with cli._inventor_session(visible=visible):
            raise RuntimeError("build failed")

    assert raw.quit_calls == expected_quits
