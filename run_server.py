"""PyInstaller / desktop entry point for the lidar-mcp web backend.

Serves the FastAPI webapp (REST API + built SPA) on 127.0.0.1:11228 (or PORT /
LIDAR_API_PORT). Used by the Tauri sidecar (native/resources/lidar-mcp-backend.exe)
and usable directly for a frozen smoke test.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

base = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
for candidate in (base / "src", base):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

# Freeze the mcp bootstrap before fastmcp touches it (TAURI_PRODUCTION_PITFALLS sec E).
# PyInstaller lazy-import traps (fleet Tauri protocol)
import _datetime  # noqa: E402, F401
import _strptime  # noqa: E402, F401

import mcp.types  # noqa: E402, F401


def _run_http() -> None:
    import uvicorn

    from lidar_mcp.webapp import app

    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("LIDAR_API_PORT") or os.environ.get("PORT") or "11228")
    log_level = os.environ.get("LOG_LEVEL", "info").lower()
    uvicorn.run(app, host=host, port=port, log_level=log_level)


if __name__ == "__main__":
    _run_http()
