# lidar-mcp

FastMCP 3.4+ server for YDLIDAR USB LiDAR sensors (X2/X4/G1/G4/S series).

## Quick Start
```powershell
uv run python -m lidar_mcp.main          # stdio (Claude Desktop)
set MCP_PORT=11075 && uv run python -m lidar_mcp.main  # SSE
```

## Port
- SSE: 11075

## Tools
- `lidar_scan` — portmanteau: ports, status, scan, stream_start/stop/read
- `show_lidar_health_card` — Prefab card with scan point stats
- `lidar_shutdown` — graceful self-termination

## Docs
- [README](README.md), [INSTALL](INSTALL.md), [TOOLS](docs/TOOLS.md)
- [CHANGELOG](CHANGELOG.md), [AGENTS](AGENTS.md)

## Config
- `LIDAR_PORT` env var (optional hint, e.g. COM3 or /dev/ttyUSB0). Repo-root `.env`
  is loaded on import; when unset or stale the port is auto-discovered by probing
  CP210x/CH340 adapter ports.
