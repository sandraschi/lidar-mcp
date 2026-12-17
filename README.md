# lidar-mcp

Turn a $30 YDLIDAR USB sensor into an AI-controllable 2D laser scanner — get
point clouds, device health, and live streaming, all through MCP.

```
Plug in a YDLIDAR X4/G4/S2 → talk to it from Claude:
  "scan the room and tell me what distances you see"
  "show me the LiDAR health card"
  "what's the closest object?"
```

## How It Works

YDLIDAR sensors (X2, X4, G1, G4, T-mini Plus, S2, S4, S2B, S4B) are 2D
LiDARs that communicate over USB serial using the YDLIDAR SDK protocol
(A5 5A command/answer headers, AA 55 scan packets). They do 360-degree sweeps
at 5-12 Hz, returning distance readings at each angle step. This server wraps
that protocol for AI agents.

Tested on hardware: YDLIDAR T-mini Plus (model 151, 230400 baud, intensity
nodes).

## Features

- Single 360-degree scan with angle/distance/quality per point
- Live stream: SSE (`/api/stream`) one frame per rotation into the Scope page (rpm, closest/farthest, valid ratio)
- Record / replay: capture continuous rotations to a session, scrub/play them back, export CSV, JSON or PCD
- Alert zones + watch: named angular wedges with radial bands; `watch` waits for a change (2-frame debounce), saves before/after scans, optional webhook
- Device info and health (temperature, error codes)
- Serial port auto-discovery: `LIDAR_PORT` is optional; the driver probes
  CP210x/CH340 adapter ports and finds the sensor even after replugging into
  another USB socket (COM number change)
- `.env` in the repo root is loaded automatically (real env vars win)
- Rich Prefab card with point cloud summary (min/max distance, valid count)
- All over a $30-$80 USB sensor - no ROS, no Python SDK, no compilation

## Install

### Desktop app (Windows) - installer with the web console

Download and run **`lidar-mcp-0.5.0-setup.exe`** from the
[latest release](https://github.com/sandraschi/lidar-mcp/releases/latest):

```powershell
irm https://github.com/sandraschi/lidar-mcp/releases/latest/download/lidar-mcp-0.5.0-setup.exe -OutFile lidar-mcp-0.5.0-setup.exe
.\lidar-mcp-0.5.0-setup.exe
```

Installs the desktop shell plus the embedded backend and the full 17-page web
console (API on 127.0.0.1:11228, per-user install in `%LOCALAPPDATA%\lidar-mcp`,
no admin). Start it from the Start menu - the window opens with Dashboard,
Console, Scope, Mapper, Diff Lab, Scan Library and the rest.

The installer is unsigned, so Windows SmartScreen may show a warning: choose
**More info > Run anyway**. Antivirus may flag the packed Python backend on
first run; it is built locally from this repository's source.

### Claude Desktop extension (Windows) - one line

Claude Desktop only (`.mcpb` bundles are not read by Cursor, VS Code or Claude Code):

```powershell
irm https://github.com/sandraschi/lidar-mcp/releases/latest/download/install.ps1 | iex
```

This downloads the `lidar-mcp.mcpb` bundle from the latest release, verifies its
SHA256, installs it as a Claude Desktop extension and installs `uv` first if it
is missing. Quit Claude Desktop from the tray and relaunch after installing.

### Other MCP clients (uvx)

```json
{
  "mcpServers": {
    "lidar": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/sandraschi/lidar-mcp", "lidar-mcp"]
    }
  }
}
```

### From source

```json
{
  "mcpServers": {
    "lidar": {
      "command": "uv",
      "args": ["--directory", "C:\\path\\to\\lidar-mcp", "run",
               "python", "-m", "lidar_mcp.main"],
      "env": { "PYTHONUNBUFFERED": "1" }
    }
  }
}
```

`LIDAR_PORT` is optional: leave it unset (or set it in the repo-root `.env`)
and the server auto-discovers the sensor. Plug in the LiDAR, run
`lidar_scan(operation="status")` to confirm the port, add to
`claude_desktop_config.json`, restart. See [INSTALL.md](INSTALL.md).

Releases: [github.com/sandraschi/lidar-mcp/releases](https://github.com/sandraschi/lidar-mcp/releases).
Each release carries `lidar-mcp-v<version>.mcpb`, the stable `lidar-mcp.mcpb`,
`install.ps1`, and the Python wheel and sdist.

> Windows note: the CP2102 USB-to-UART adapter needs the Silicon Labs CP210x
> driver. If Device Manager shows "CP2102 USB to UART Bridge Controller" with
> a warning icon and no COM port appears, install that driver (Windows Update
> or Microsoft Update Catalog) - see [Troubleshooting](docs/TROUBLESHOOTING.md).

## Web Console (v0.4+)

The desktop installer above ships the console. To run it from source instead:

```powershell
.\start.ps1   # API 11228 + SPA, browser auto-opens
```

Eighteen pages: Dashboard, Console, Inbox (recent scans + warning/error feed),
live Scope (SSE stream + session replay/export), Mapper (pose-tagged stitching),
Diff Lab, Zones (alert wedges), PTZ 3D capture, Scan Library, Raspbot Link
(Yahboom companion + obstacle guard), Tools, Skills, Apps, Chat, API Docs,
Settings, Help, Logs. Swagger at `http://127.0.0.1:11228/docs`.

## What You Can Do

```
"Find my LiDAR port."
"Scan once and show me the data."
"Show the LiDAR health card."
"What's the minimum distance in the current scan?"
```

## Fleet Ecosystem

| Layer | Repo | What it provides | Hardware |
|-------|------|-----------------|----------|
| **LiDAR** | **lidar-mcp** (you are here) | 2D point clouds, device status | YDLIDAR X2/X4/G4/S2 ($30–80) |
| **Robot** | [yahboom-mcp](https://github.com/sandraschi/yahboom-mcp) | Obstacle avoidance, motor control | Yahboom ROS robot |
| **Simulation** | [ros-mcp](https://github.com/sandraschi/ros-mcp) | ROS 2 bridge, node graph | ROS 2 Humble |

`lidar-mcp` exposes raw scan data. `yahboom-mcp` consumes it for obstacle
avoidance. `ros-mcp` bridges it into a full ROS 2 ecosystem.

## Documentation

| Doc | Contents |
|-----|----------|
| [Installation](INSTALL.md) | All install methods, prerequisites |
| [Configuration](docs/CONFIGURATION.md) | Env vars (LIDAR_PORT, etc.) |
| [Tool Reference](docs/TOOLS.md) | Full tool list with examples |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Common issues |
| [Full Reference](llms-full.txt) | YDLIDAR hardware tech doc |

## Requirements

- Claude Desktop (Windows) - the one-line installer adds `uv` automatically; no
  manual Python setup is needed. Other clients need `uvx` (from `uv`) for the
  config above; from-source installs need Python 3.12+ and `uv`.
- YDLIDAR X2, X4, G1, G4, T-mini Plus, S2, S4, S2B, or S4B LiDAR ($30-80 on AliExpress/Amazon)
- USB port (USB 2.0 minimum, USB 3.0 recommended for G4/S2 high-rate modes)

## License

MIT
