# lidar-mcp native build log

Running record for Tauri/NSIS builds. Newest entry first.

## 2026-12-26 - 0.6.1

Problems found in the checklist run (TAURI_PRODUCTION_PITFALLS A-L) and their fixes:

- The installed app used the dev backend port 11228. It now uses the claimed `lidar-mcp-native` port 11346 in
  `backend.rs`, the CSP, the CUA config and the frontend. `build.ps1` reads the port from `backend.rs` and bakes it
  in as `VITE_API_BASE`; a plain `bun run build` still uses 11228.
- `run_server.py` preferred `LIDAR_API_PORT` over the port the shell passes. The shell's port now wins in the app.
- API Docs used the relative paths `/docs` and `/redoc`, which the webview answers with the app itself. They use the
  absolute base now, and the CSP has a `frame-src` for it.
- The first page fetched once, before the backend was up. Reads now retry until it answers (45 s at most).
- `build.ps1` had no check of the frozen backend. It now needs HTTP 200 from `/api/health`, a tool list from
  `/api/tools`, and a stdio MCP handshake (`scripts/smoke_stdio.py`), on a free port.
- The sandbox run of 0.6.0 counted 11 visible PowerShell windows: the `free_port` calls had no CREATE_NO_WINDOW. All
  helper calls in `backend.rs` and the Python backend have it now (BUG-136 fix itself was already in). The elevated
  `-Verb RunAs` retry in `free_port` is gone, it showed a UAC prompt.

Known gap: the Skills page is empty in the installed app, because the skill files are not in the bundle.
