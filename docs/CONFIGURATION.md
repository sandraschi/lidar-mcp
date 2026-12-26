# Configuration

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `LIDAR_PORT` | auto-discover | Serial port hint (e.g. COM3, /dev/ttyUSB0). Optional: when unset or the port no longer exists (adapter replugged, COM number changed), lidar-mcp probes CP210x/CH340 adapter ports and uses the first one that answers as a YDLIDAR. |
| `LIDAR_BAUD` | auto | Override baud rate. Auto-detected if omitted. Common values: 115200 (X2), 230400 (X4), 500000 (G4). |
| `MCP_PORT` | — | Set to `11075` for SSE/HTTP mode (omit for stdio) |
| `LIDAR_API_PORT` | 11228 | Web backend (FastAPI REST + serves the SPA). The desktop app always uses 11346. |
| `LIDAR_WEB_PORT` | 11227 | Frontend dev server (informational; the API reads it for CORS origins) |
| `LIDAR_DATA_DIR` | data/scans | Persisted-scan location (tests override with tmp dirs); zones.json and sessions/ live in this data dir |
| `LIDAR_WEBHOOK_URL` | - | Optional URL; `watch` POSTs zone-change events here (`{"source":"lidar-mcp","type":"zone_change",...}`, 3 s timeout, failure is non-fatal) |
| `LOG_LEVEL` | INFO | Backend log level |

## Setting Variables

In `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "lidar": {
      "command": "uv",
      "args": ["--directory", "C:\\path\\to\\lidar-mcp",
               "run", "python", "-m", "lidar_mcp.main"],
      "env": {
        "LIDAR_PORT": "COM3",
        "LIDAR_BAUD": "230400"
      }
    }
  }
}
```

A repo-root `.env` (gitignored; see `.env.example`) is loaded automatically on
import, from any working directory. Real environment variables take precedence.

## Finding the Port

Run `lidar_scan(operation="ports")` to list all serial ports. YDLIDAR
sensors typically show as CP210x, CH340, or Silicon Labs USB UART.

Auto-discovery: if `LIDAR_PORT` is unset, or the named port is gone, the server
probes candidate USB-serial adapters (CP210x/CH340 first, Bluetooth ports
excluded) for a YDLIDAR device-info reply and uses the first responder.
`lidar_scan(operation="status")` returns the resolved `port`; `scan` reports it
as `data.port`. On Windows the CP210x driver comes from Windows Update /
Microsoft Update Catalog ("Silicon Labs CP210x USB to UART Bridge").
