"""Opt-in local exception logs for Inventor automation scripts."""

from __future__ import annotations

import json
import logging
import platform
import sys
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class _LocalErrorFileHandler(logging.FileHandler):
    """A handler owned by this module, scoped to one repository log directory."""

    def __init__(self, path: Path) -> None:
        super().__init__(path, encoding="utf-8")
        self.log_directory = path.parent


def configure_error_logging(
    *,
    repo_root: str | Path,
    logger: logging.Logger | None = None,
    context: Mapping[str, Any] | None = None,
) -> Path:
    """Attach one UTF-8 error handler per repository and return its daily path.

    Call ``logger.exception(...)`` inside an exception handler to preserve the
    traceback, including a pywin32 COM error's HRESULT and exception details.
    Only the supplied context is recorded; environment variables are not read.
    """

    target_logger = logger if logger is not None else logging.getLogger("autodesk_pyinventor")
    directory = Path(repo_root).resolve() / "local_errors"
    directory.mkdir(parents=True, exist_ok=True)
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = directory / f"{date}.log"
    for handler in target_logger.handlers[:]:
        if isinstance(handler, _LocalErrorFileHandler) and handler.log_directory == directory:
            if Path(handler.baseFilename) == path:
                return path
            target_logger.removeHandler(handler)
            handler.close()

    handler = _LocalErrorFileHandler(path)
    handler.setLevel(logging.ERROR)
    formatter = logging.Formatter("%(asctime)sZ %(levelname)s %(name)s: %(message)s")
    formatter.converter = time.gmtime
    handler.setFormatter(formatter)
    target_logger.addHandler(handler)
    metadata = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "executable": sys.executable,
        "platform": platform.platform(),
        "context": dict(context or {}),
    }
    handler.stream.write(json.dumps(metadata, ensure_ascii=False, default=str) + "\n")
    handler.flush()
    return path
