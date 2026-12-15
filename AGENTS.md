# lidar-mcp — Agent Context

FastMCP 3.4+ server for YDLIDAR USB LiDAR sensors (X2/X4/G1/G4/S series).

## Quick Start
```powershell
uv run python -m lidar_mcp.main          # stdio mode (Claude Desktop)
uv run python -m lidar_mcp.main          # SSE mode (MCP_PORT=11075)
uv run ruff check src/                   # Lint
```

## Ports
- MCP SSE: 11075 (when MCP_PORT is set)
- Default: stdio

## Tools (3)
| Tool | Description |
|------|-------------|
| `lidar_scan` | Portmanteau: ports, status, scan, stream_start/stop/read |
| `show_lidar_health_card` | Prefab card with scan stats (point count, quality, distances) |
| `lidar_shutdown` | Graceful self-termination (DESTRUCTIVE) |

## Architecture
```
server.py → tools/lidar_tools.py → ydlidar_driver.py → USB Serial → YDLIDAR
```

## Code Rules
- Ruff linting (default selectors, line length 120)
- READ_ONLY annotation on all tools (LiDAR reads, no mutations)
- No bare `except: pass` in driver code


## Fleet rules: line endings and branches

- Line endings are LF only (UTF-8, no BOM); only `.bat` and `.cmd` keep CRLF. The repo's
  `.gitattributes` (`* text=auto eol=lf`) and `.editorconfig` enforce this; do not remove or
  loosen them. If a tool wrote CRLF, convert your own files back to LF before committing, and
  never commit a whole-file line-ending diff.
- One trunk: work on the default branch. Do not leave `agent/*`, feature or WIP branches behind.
  If a risky change needs isolation, use a short-lived branch or worktree, rebase it onto the
  trunk, merge it and delete it before you finish.
- Before pushing, `git fetch` and rebase onto the remote trunk. Never force-push the trunk.
- Full rules: `mcp-central-docs/templates/agent_kit/AGENTS.md` and
  `mcp-central-docs/standards/GIT_AND_GITHUB.md`.
