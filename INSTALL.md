# Installing lidar-mcp

## Prerequisites

| Tool | Purpose | Install |
|------|---------|---------|
| Claude Desktop | Required MCP host (extension options) | [download](https://claude.ai/download) |
| Git | Clone repo (Options C/D) | `winget install Git.Git` |
| uv | Run server (other clients / from source; the installers add it for you) | `winget install astral-sh.uv` |
| YDLIDAR sensor | LiDAR hardware | See Buying Guide in `llms-full.txt` |

## Option 0 - Desktop app installer (Windows, includes the web console)

1. Download `lidar-mcp-0.6.1-setup.exe` from the
   [latest release](https://github.com/sandraschi/lidar-mcp/releases/latest).
2. Run it. It is unsigned: SmartScreen may warn - choose **More info > Run anyway**.
3. It installs per-user to `%LOCALAPPDATA%\lidar-mcp` (no admin) with the
   desktop shell, embedded backend and the 18-page web console. Start `lidar-mcp`
   from the Start menu; the backend listens on `127.0.0.1:11346`,
   so it runs beside a source checkout (`start.ps1`, 11228).
4. Plug in the LiDAR - the sensor is auto-discovered, no port setting needed.

## Option A - Plug and Play (Recommended)

1. Plug the YDLIDAR into a USB port.
   On Windows the adapter is a Silicon Labs CP2102: if no COM port appears, install
   the CP210x driver (Windows Update or Microsoft Update Catalog;
   `pnputil /add-driver silabser.inf /install`).
2. Install the Claude Desktop extension with Option B (one line).
3. Done - no port setting is required; the server auto-discovers the adapter.

## Option B - Claude Desktop extension (one line)

Claude Desktop on Windows only:

```powershell
irm https://github.com/sandraschi/lidar-mcp/releases/latest/download/install.ps1 | iex
```

The installer fetches the latest `lidar-mcp.mcpb` bundle, verifies its SHA256,
installs `uv` first if it is missing, and registers the extension with Claude
Desktop. Quit Claude Desktop from the tray and relaunch afterwards.

Manual alternative: download `lidar-mcp.mcpb` from the
[latest release](https://github.com/sandraschi/lidar-mcp/releases/latest) and
double-click it.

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
