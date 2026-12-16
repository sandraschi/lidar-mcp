# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the lidar-mcp web backend (Tauri sidecar).
# Fleet rules: TAURI_PRODUCTION_PITFALLS.md sec E (upx=False, noarchive=True,
# hiddenimports for FastMCP/JWT/mcp, .dist-info preserve list).
import os
import sys

site_pkgs = os.path.abspath(".venv/Lib/site-packages")
if site_pkgs not in sys.path:
    sys.path.insert(0, site_pkgs)

from PyInstaller.utils.hooks import (
    collect_all,
    collect_submodules,
    copy_metadata,
)

pkg_name = "lidar_mcp"

datas = [
    ("src/lidar_mcp", "lidar_mcp"),
    ("webapp/dist", "webapp/dist"),
]
for pkg in (
    "fastmcp",
    "fastapi",
    "uvicorn",
    "pydantic",
    "starlette",
    "httpx",
    "prefab-ui",
    "prefab_ui",
    "pyserial",
    "mcp",
    "lidar-mcp",
):
    try:
        datas += copy_metadata(pkg)
    except Exception:
        pass

hiddenimports = [
    "_strptime",
    "_datetime",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.httptools_impl",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "lidar_mcp.server",
    "lidar_mcp.webapp",
    "lidar_mcp.main",
    "lidar_mcp.companions",
    "lidar_mcp.llm_providers",
    "lidar_mcp.ydlidar_driver",
    "lidar_mcp.tools.lidar_tools",
    "serial.tools.list_ports",
    "serial.serialwin32",
    # FastMCP chain + 3.4+ JWT + frozen-mcp bootstrap (TAURI_PRODUCTION_PITFALLS sec E)
    "cachetools",
    "joserfc",
    "joserfc.jwk",
    "joserfc.jwt",
    "mcp.types",
    "beartype",
    "websockets",
    "sqlite3",
    "jwt",
    "pytz",
    "jsonschema",
]

hiddenimports += collect_submodules("lidar_mcp")
try:
    hiddenimports += collect_submodules("key_value")
except Exception:
    pass
try:
    hiddenimports += collect_submodules("serial.tools")
except Exception:
    pass
for extras_pkg in ("cachetools", "beartype", "pytz", "jsonschema", "prefab_ui", "fastmcp"):
    try:
        d, b, h = collect_all(extras_pkg)
        datas += d
        hiddenimports += h
    except Exception:
        pass

a = Analysis(
    ["run_server.py"],
    pathex=["src", site_pkgs],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pandas", "scipy", "torch", "tensorflow", "pytest"],
    noarchive=True,  # MANDATORY: PYZ importer breaks stdlib in onefile
    optimize=0,
)

# NOTE: dist-info metadata is intentionally kept. Stripping it (to keep only
# mcp/opentelemetry) broke pydantic's network types at runtime:
# importlib.metadata.version("email-validator") raised PackageNotFoundError.

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="lidar-mcp-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
