# Installing lidar-mcp

## Prerequisites

| Tool | Purpose | Install |
|------|---------|---------|
| Claude Desktop | Required MCP host | [download](https://claude.ai/download) |
| Git | Clone repo (Options C/D) | `winget install Git.Git` |
| Python + uv | Run server (Options C/D) | `winget install astral-sh.uv` |
| YDLIDAR sensor | LiDAR hardware | See Buying Guide in `llms-full.txt` |

## Option A — Plug and Play (Recommended)

1. Plug the YDLIDAR into a USB port.
   On Windows the adapter is a Silicon Labs CP2102: if no COM port appears, install
   the CP210x driver (Windows Update or Microsoft Update Catalog;
   `pnputil /add-driver silabser.inf /install`).
2. Find the port: `lidar_scan(operation="ports")` (optional - the server
   auto-discovers the adapter when `LIDAR_PORT` is unset or stale)
3. Set `LIDAR_PORT` in the Claude Desktop config if you want to pin it (see Option C)
4. Done

## Option B — mcpb CLI

Not yet available. Coming in a future release.

## Option C1 — Web Console (no Claude needed)

1. Clone + deps + webapp deps:
```bash
git clone https://github.com/sandraschi/lidar-mcp
cd lidar-mcp
uv sync
cd webapp && bun install && bun run build && cd ..
```
2. Run `.\start.ps1` — API on 11228, SPA served, browser opens.
3. Set `LIDAR_PORT` in `.env` (copy `.env.example`) or pick the port in Console.

## Option C — Manual Configuration

1. Clone:
```bash
git clone https://github.com/sandraschi/lidar-mcp
cd lidar-mcp
```

2. Install deps:
```bash
uv sync
```

3. Add to `%APPDATA%\Claude\claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "lidar": {
      "command": "uv",
      "args": ["--directory", "C:\\path\\to\\lidar-mcp",
               "run", "python", "-m", "lidar_mcp.main"],
      "env": { "PYTHONUNBUFFERED": "1", "LIDAR_PORT": "COM3" }
    }
  }
}
```

4. Restart Claude Desktop

## Option D — Developer Mode

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Verify Installation

Open Claude and say:
> "Scan with the LiDAR."

You should see a point cloud with angles and distances. If you get "no port",
run `lidar_scan(operation="ports")` and check `lidar_scan(operation="status")`:
the port is auto-discovered, so a missing or stale `LIDAR_PORT` is not the cause
unless no YDLIDAR answers (see Troubleshooting for the CP210x driver).
