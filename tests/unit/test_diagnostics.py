from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from autodesk_pyinventor import diagnostics
from autodesk_pyinventor.diagnostics import configure_error_logging


def test_repeated_setup_writes_one_traceback_with_context(tmp_path: Path) -> None:
    logger = logging.Logger("dobsonian-test")
    try:
        path = configure_error_logging(
            repo_root=tmp_path, logger=logger, context={"phase": 0, "part": "미러"}
        )
        assert configure_error_logging(repo_root=tmp_path, logger=logger) == path
        assert len(logger.handlers) == 1
        try:
            raise RuntimeError("COM failure HRESULT=-2147352567")
        except RuntimeError:
            logger.exception("Extrude failed")
        contents = path.read_text(encoding="utf-8")
        header = json.loads(contents.splitlines()[0])
        assert header["context"] == {"phase": 0, "part": "미러"}
        assert header["python"]
        assert header["executable"]
        assert header["platform"]
        assert contents.count("Traceback (most recent call last)") == 1
        assert "RuntimeError: COM failure HRESULT=-2147352567" in contents
    finally:
        for handler in logger.handlers:
            handler.close()


def test_logging_only_records_errors_and_preserves_console_handler(tmp_path: Path) -> None:
    logger = logging.Logger("level-test", level=logging.DEBUG)
    console = logging.NullHandler()
    logger.addHandler(console)
    try:
        path = configure_error_logging(repo_root=tmp_path, logger=logger)
        logger.warning("ignored warning")
        logger.error("recorded error")
        contents = path.read_text(encoding="utf-8")
        assert console in logger.handlers
        assert "ignored warning" not in contents
        assert "recorded error" in contents
        assert path.parent == tmp_path / "local_errors"
    finally:
        for handler in logger.handlers:
            handler.close()


def test_utc_midnight_replaces_only_this_repositorys_owned_handler(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    logger = logging.Logger("midnight-test")
    console = logging.NullHandler()
    unrelated = logging.FileHandler(tmp_path / "user.log", encoding="utf-8")
    logger.addHandler(console)
    logger.addHandler(unrelated)
    now = [datetime(2026, 11, 27, 23, 59, tzinfo=timezone.utc)]
    monkeypatch.setattr(diagnostics, "datetime", SimpleNamespace(now=lambda tz: now[0]))
    try:
        first = configure_error_logging(repo_root=tmp_path, logger=logger)
        first_handler = logger.handlers[-1]
        configure_error_logging(repo_root=tmp_path / "other_repo", logger=logger)
        other_repository_handler = logger.handlers[-1]
        logger.error("before-midnight")

        now[0] = datetime(2026, 11, 28, 0, 1, tzinfo=timezone.utc)
        second = configure_error_logging(repo_root=tmp_path, logger=logger)
        logger.error("after-midnight")

        assert first != second
        assert first_handler not in logger.handlers
        assert first_handler.stream is None
        assert console in logger.handlers
        assert unrelated in logger.handlers
        assert unrelated.stream is not None
        assert other_repository_handler in logger.handlers
        assert other_repository_handler.stream is not None
        assert "before-midnight" in first.read_text(encoding="utf-8")
        assert "after-midnight" not in first.read_text(encoding="utf-8")
        assert "after-midnight" in second.read_text(encoding="utf-8")
        assert configure_error_logging(repo_root=tmp_path, logger=logger) == second
        assert len(logger.handlers) == 4
    finally:
        for handler in logger.handlers:
            handler.close()
