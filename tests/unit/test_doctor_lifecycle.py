from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from autodesk_pyinventor import backend as backend_module
from autodesk_pyinventor import cli
from autodesk_pyinventor.app import InventorApp
from autodesk_pyinventor.backend import InventorBackend
from autodesk_pyinventor.exceptions import InventorConnectionError


def _doctor_fakes(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    calls: list[Any] = []

    def dependency(name: str) -> object:
        assert name == "win32com.client"
        calls.append(("dependency", name))
        # No dispatch methods exist: doctor must delegate all native connection work.
        return SimpleNamespace()

    monkeypatch.setattr(cli, "WINDOWS_OS_NAME", cli.os.name)
    monkeypatch.setattr(cli, "import_module", dependency)
    monkeypatch.setattr(cli, "_cwd_is_writable", lambda: True)
    monkeypatch.setattr(cli, "find_standard_part_template", lambda app, **_: "fake/Standard.ipt")
    monkeypatch.setattr(
        backend_module, "import_module", lambda name: pytest.fail("No native imports in unit tests")
    )
    return calls


@pytest.mark.parametrize("launched", [False, True])
def test_doctor_uses_owned_connection_cleanup_without_inspecting_visibility(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    launched: bool,
) -> None:
    calls = _doctor_fakes(monkeypatch)

    class RawApp:
        SoftwareVersion = "Inventor 2026 fake"

        @property
        def Visible(self) -> bool:  # noqa: N802 - COM name
            pytest.fail("Doctor must not use visibility to infer ownership")

        def Quit(self) -> None:  # noqa: N802 - COM name
            calls.append("owned_quit")

    app = RawApp()
    connection = InventorApp(
        InventorBackend(app, SimpleNamespace(kPartDocumentObject=12290), launched)
    )

    def fake_connect(*, visible: bool) -> InventorApp:
        calls.append(("connect", visible))
        return connection

    monkeypatch.setattr(cli, "connect", fake_connect)
    assert cli.main(["doctor", "--strict"]) == 0
    output = capsys.readouterr().out
    assert "Inventor COM: connected OK" in output
    assert "Inventor version: Inventor 2026 fake OK" in output
    assert "Part template: found (fake/Standard.ipt) OK" in output
    assert calls == [("dependency", "win32com.client"), ("connect", False)] + (
        ["owned_quit"] if launched else []
    )


def test_doctor_reports_connection_failure_without_a_second_dispatch_path(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls = _doctor_fakes(monkeypatch)

    def failed_connect(*, visible: bool) -> InventorApp:
        calls.append(("connect", visible))
        raise InventorConnectionError("Present raw server cannot be wrapped; do not launch")

    monkeypatch.setattr(cli, "connect", failed_connect)
    assert cli.main(["doctor", "--strict"]) == 1
    assert "Inventor COM: failed FAIL" in capsys.readouterr().out
    assert calls == [("dependency", "win32com.client"), ("connect", False)]


def test_doctor_cleans_up_its_connection_when_template_lookup_fails(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls = _doctor_fakes(monkeypatch)
    connection = SimpleNamespace(
        raw=SimpleNamespace(SoftwareVersion="Inventor fake"),
        backend=SimpleNamespace(constants=SimpleNamespace()),
        quit_if_launched=lambda: calls.append("owned_cleanup"),
    )

    def template_failure(*args: Any, **kwargs: Any) -> None:
        raise OSError("Missing fake template")

    monkeypatch.setattr(cli, "connect", lambda **_: connection)
    monkeypatch.setattr(cli, "find_standard_part_template", template_failure)
    assert cli.main(["doctor", "--strict"]) == 1
    assert "Part template: not found FAIL" in capsys.readouterr().out
    assert calls == [("dependency", "win32com.client"), "owned_cleanup"]


def test_doctor_reports_broken_version_getters_and_still_cleans_up(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls = _doctor_fakes(monkeypatch)

    class RawApp:
        @property
        def SoftwareVersion(self) -> str:  # noqa: N802 - COM name
            raise OSError("Broken fake version getter")

        @property
        def Version(self) -> str:  # noqa: N802 - COM name
            raise OSError("Broken fake legacy getter")

    connection = SimpleNamespace(
        raw=RawApp(),
        backend=SimpleNamespace(constants=SimpleNamespace()),
        quit_if_launched=lambda: calls.append("owned_cleanup"),
    )
    monkeypatch.setattr(cli, "connect", lambda **_: connection)
    assert cli.main(["doctor", "--strict"]) == 1
    assert "Inventor version: unavailable FAIL" in capsys.readouterr().out
    assert calls == [("dependency", "win32com.client"), "owned_cleanup"]
