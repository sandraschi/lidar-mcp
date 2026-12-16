# lidar-mcp bundle

Claude Desktop bundle for lidar-mcp (YDLIDAR USB LiDAR sensors).

- Entry point: `src/lidar_mcp/__main__.py` (`python -m lidar_mcp`, stdio by default)
- Runtime deps fetched by `uv run --with`: fastmcp, pyserial, prefab-ui
- Hardware: YDLIDAR on a USB serial adapter (CP210x/CH340). On Windows install the
  Silicon Labs CP210x driver first if Device Manager shows a warning icon and no COM port.

`LIDAR_PORT` is optional: the server auto-discovers the adapter when it is unset or stale.
Set it in the Claude Desktop extension settings (or env) only to pin a specific port.

See the repository README and docs/TOOLS.md for the tool reference.
