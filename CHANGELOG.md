# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.6.1] - 2026-12-26

### Changed
- The desktop app has its own backend port, 11346. It used 11228, the port of a source checkout, so the two could
  not run side by side.
- The packaged backend also works as an MCP server over stdio (`--stdio` or `MCP_TRANSPORT=stdio`).

### Fixed
- API Docs page in the desktop app: it showed the app itself instead of the backend's Swagger and ReDoc pages.
- First page after the start: it waits for the backend instead of staying on "Stats failed".
- Helper programs (PowerShell, taskkill, nvidia-smi) no longer flash windows, and the app no longer asks for admin
  rights when its port is busy.
- The desktop app writes start errors to
  `backend-spawn.log`.
- Closing the desktop app left its backend server running, and the next start used that old server, also after
  an update (fleet BUG-136). The app now stops the whole backend on exit, and at startup removes a server that an
  earlier run left behind. Dev servers and services on the port are not touched.

## [0.6.0] - 2026-12-17

### Added - live stream + recording (Scope)
- `GET /api/stream` SSE: one JSON frame per 360-degree rotation (seq, ts, rpm,
  points, valid_count) assembled by a background streamer; stops the motor
  after 5 s with no subscriber or recording. Capture operations auto-pause the
  streamer and SSE clients reconnect afterwards.
- Recording: `POST /api/sessions/record` / `stop`, sessions stored as
  `data/sessions/<id>.jsonl` + `.meta.json` (frames, points, valid_points,
  avg_rpm, duration_ms); `GET /api/sessions`, `/api/sessions/{id}`,
  `/api/sessions/{id}/export?format=csv|json|pcd`.
- MCP operations: `record` (timeout_s = capture window, note), `sessions`,
  `session` (summary + optional frame=N points).
- Scope page rewritten: live SSE radar with rpm/frame counters, Record /
  Stop recording, session picker with play/pause, frame slider, and CSV/JSON/PCD
  export links.

### Added - zones + watch
- `zones.py`: alert zones are angular wedges (wrap across 0; 0..360 = full
  circle) with optional radial band; nearest valid return = zone distance,
  state present/clear. Stored in `data/zones.json`.
- MCP operations: `zone_set`, `zones`, `zone_delete`, `zone_check`, `watch`
  (baseline = first rotation, change = state flip or distance delta beyond
  tolerance_mm, 2-frame debounce, before/after scans saved, optional
  `LIDAR_WEBHOOK_URL` POST, timeout clamped 1-120 s).
- REST: `GET/POST /api/zones`, `DELETE /api/zones/{name}`,
  `POST /api/zones/check`.
- New web console page **Zones** (nav under Mapping) with zone editor, delete,
  Check now, and per-zone state/distance. Page count is now 18.

### Fixed
- First launch: backend dot now shows an amber "Starting backend..." state
  instead of red "Backend unreachable" while the frozen sidecar self-extracts
  (45 s budget before it turns red).
- Web console sidebar version label updated; webapp package version aligned.
- Streamer rpm is read from the ring-start packet's CT field (was 0 because the
  last packet of a lap is a normal packet).

### Tests
- 108 tests pass, 72% coverage: zones (validation, wrap, full circle, radial
  band, change detection, store), streaming (frame encode/compact roundtrip,
  session store/load/export csv/json/pcd, streamer fan-out + recording, meta
  finalize), new tool ops (zone_set/zones/zone_delete/zone_check/watch with
  fakes, record/sessions/session), REST endpoints.

## [0.5.0] - 2026-12-16

### Fixed
- Driver now speaks the real YDLIDAR SDK protocol (verified live on a
  YDLIDAR T-mini Plus, model 151, 230400 baud):
  - command codes corrected: device info 0x90, health 0x92 (scan 0x60, stop 0x65)
  - 7-byte A5 5A answer header parsed as size:30 + subtype:2 (uint32 LE) + type
  - scan data parsed as AA 55 packets (10-byte header "aa 55 ct count fsa lsa cs"
    plus 2/3/4-byte nodes chosen by XOR checksum: plain distance, intensity +
    distance, or 16-bit intensity + distance), replacing the old 5-byte point
    stream that never matched the hardware
  - angles interpolated from first/last angle, ring-start packet ends the lap,
    low 2 distance bits masked, motor spin-up (~0.6 s) covered by the scan deadline
- Model names follow the YDLIDAR SDK enum (6 = X4, 5 = G4, 151 = TminiPlus, ...)

### Added
- Windows desktop app: Tauri 2 shell (`native/`) with embedded FastAPI backend
  (PyInstaller sidecar) and the 17-page web console, NSIS installer
  `lidar-mcp-0.5.0-setup.exe` (per-user, 43 MB). Frontend uses an absolute
  API base in production (CSP + CORS allow `tauri.localhost`), backend supports
  `PORT`/`HOST`, `_MEIPASS` SPA dir and `%LOCALAPPDATA%\lidar-mcp\data` when
  frozen, plus `GET /api/v1/request-log` for the CUA backend-receipt proof.
  `just build-native` and `just cua-nsis-test`; CUA NSIS smoke 12/12 phases
  passed on the shipped installer (`cua-reports/cua-result.json`).
- MCPB bundle for Claude Desktop (`mcpb/manifest.json`, icon, 3-4-100 prompts:
  system.md 3412 words, user.md 4488 words, examples.json 110 entries;
  `just mcpb-pack` -> `dist/lidar-mcp-v0.5.0.mcpb`, `lidar-mcp.mcpb`,
  `install.ps1`). `python -m lidar_mcp` entry point added for the bundle.
- Port auto-discovery: `LIDAR_PORT` is now an optional hint. If unset, or the
  configured port no longer exists after replugging the adapter, the driver
  probes CP210x/CH340 USB-serial ports (Bluetooth COM ports excluded) and uses
  the first port that answers as a YDLIDAR.
- Repo-root `.env` is loaded on package import from any working directory
  (real environment variables take precedence).
- `scan` returns the resolved `port`; `lidar://status` and `/api/status`
  report configured=true when a LiDAR USB adapter is present.
- `docs/CONFIGURATION.md`, `TROUBLESHOOTING.md`, `ONBOARDING.md`, `INSTALL.md`
  and `README.md` document autodiscovery and the Windows CP210x driver step.

### Tests
- 77 tests pass (was 69), coverage 72%; protocol fixtures rewritten for the
  real header/scan-packet layout, plus checksum, plain-node autodetect and
  autodiscovery tests.

## [0.4.0] - 2026-09-24

### Added (webapp)
- FastAPI web backend on 11217 (frontend dev 11218): scan/map/diff/status,
  dashboard, tools/skills/logs, LLM proxy (local discovery + cloud keys),
  robot companion probes (yahboom live, norirobotics planned), POST /shutdown
- SOTA SPA: Dashboard, Console, Scope, Mapper (pose-tagged stitching, not SLAM),
  Raspbot Link (obstacle guard + honest E-STOP), Diff Lab, PTZ 3D capture,
  Scan Library, Tools, Skills, Apps, Chat, API Docs, Settings, Help, Logs
- `start.ps1` runs the web stack (zombie-clear, TCP readiness poll, browser);
  `just serve-web/web-install/web-build/gates` recipes

## [Unreleased]

### Added
- `GET /api/capabilities` (WEBAPP_STANDARDS §1.4 shape: server, tool_surface,
  features, inventory, runtime, timestamp)
- MCP `lidar://status` resource (port-configured flag, ports, version — no secrets)
- MCP `room_scan_workflow` prompt (single / compare / map scenarios)
- SkillsDirectoryProvider over `.opencode/skills` so the domain skill is served
  over MCP, not only via `GET /api/skills`
- Webapp Inbox page (recent scans + warning/error log feed, filter + count) and
  Scan Library filter box with result count

### Fixed
- Web backend moved 11217/11218 → 11228/11227 on 2026-10-03 (11217/11218 collided
  with raspberrypi-mcp); 0.4.0 entry below predates the move

### Fixed
- `show_lidar_health_card` rebuilt against the installed prefab-ui API
  (`PrefabApp(view=...)`, `Heading(content=...)`, `Text` rows): the old
  `Row(label=, value=)` kwargs and `app.add()` calls raised at runtime, and
  the no-port branch returned an empty card
- `ydlidar_driver` uses `reset_input_buffer/output_buffer` instead of the
  deprecated `flushInput/flushOutput` aliases (pyserial 3.5+ canonical names)
- `lidar_scan` / `show_lidar_health_card` type `ctx` as `Context | None`

### Added
- `pyright` + `pre-commit` in dev deps; `.git/hooks/pre-commit` materialised;
  CI runs a `pyright src/` typecheck step (0 errors)
- Session context injection for OpenCode (`.opencode/skills/lidar-mcp/SKILL.md`)
  and Antigravity (`.agents/skills/config.json`)

## [0.3.0] - 2026-09-06

### Added
- Map-experiment operations on `lidar_scan`: `save` (persist with note),
  `scans` (list), `map` (polar SVG + occupancy grid, live or saved id),
  `diff` (per-sector change with noise tolerance)
- 8 new mocked tests (30 total, ~79% coverage)

## [0.2.0] - 2026-09-06

### Fixed
- SSE default port moved 11074 → 11075 (11074 is registered to sysinternals-mcp
  in WEBAPP_PORTS.md; lidar-mcp had no registry entry)
- `connect()` auto-baud loop crashed with UnboundLocalError when the serial
  constructor itself raised; now skips to the next baud rate (found by mocked
  hardware test)

### Added
- `lidar_shutdown` self-termination tool (fleet os._exit pattern, DESTRUCTIVE)
- Hardware-mocked test suite: 22 tests, 75% coverage, `--cov-fail-under=70`
- Module logger + `_error_response` helper with traceback auto-logging
- `output_schema` on dialogic tools, T20 print-ban in ruff select
- CI (windows-latest: ruff, format check, pytest), pre-commit config,
  renovate.json
- Session context injection: `.cursorrules` section, `.windsurfrules`,
  `.claude-plugin`, `.github/copilot-instructions.md`
- `just test` recipe; `uv.lock` now committed (was gitignored)

## [0.1.0] - 2026-07-14

### Added
- Initial release: FastMCP 3.4+ server for YDLIDAR USB LiDAR sensors (X2/X4/G1/G4/S series)
- `lidar_scan` portmanteau tool with 5 operations: ports, status, scan, stream_start/stop/read
- `show_lidar_health_card` Prefab UI card with scan statistics
- Raw SDK2 serial protocol driver (ydlidar_driver.py): CRC16, auto-baud detect, sync-delta scan
- Dual transport: stdio (default) and SSE on port 11074
- Documentation: README, INSTALL, CONFIGURATION, DEVELOPMENT, TOOLS, TROUBLESHOOTING
- llms.txt + llms-full.txt for LLM discovery
- glama.json for MCP registry
