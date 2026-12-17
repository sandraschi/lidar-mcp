# Tool Reference

## lidar_scan — Portmanteau LiDAR Control

All LiDAR operations go through this single portmanteau tool.

### Operations

| operation | Parameters | Description |
|-----------|-----------|-------------|
| `ports` | - | List all serial ports, auto-detect LiDAR candidates |
| `status` | `port` | Device info, firmware version, health, error codes (port auto-discovered when omitted) |
| `scan` | `port`, `timeout_s` | Single 360-degree scan, returns full point cloud |
| `save` | `port`, `timeout_s`, `note` | Live scan persisted to data/scans/ (returns scan_id) |
| `scans` | - | List persisted scans |
| `map` | `source`, `format`, `grid_size`, `range_max_mm` | Polar SVG and/or occupancy grid (live or saved) |
| `diff` | `scan_a`, `scan_b`, `sector_deg`, `tolerance_mm` | Per-sector change between two saved scans |
| `record` | `port`, `timeout_s`, `note` | Record continuous rotations for `timeout_s` seconds into a session (data/sessions/) |
| `sessions` | - | List recorded sessions (id, saved_at, frames, points, valid_points, avg_rpm, note) |
| `session` | `session_id`, `frame` | Session metadata + frame summaries; `frame=N` returns that frame's points |
| `zone_set` | `zone`, `angle_min`, `angle_max`, `dist_min_mm`, `dist_max_mm` | Create/update an alert zone (angles wrap; 0..360 = full circle; dist_max 0 = unbounded) |
| `zones` | - | List alert zones |
| `zone_delete` | `zone` | Delete a zone by name |
| `zone_check` | `zone`, `timeout_s` | One scan; per-zone state (present/clear), nearest distance + angle |
| `watch` | `zone`, `timeout_s`, `tolerance_mm`, `note` | Scan continuously until a zone changes relative to the baseline; returns the event, saves before/after scans, POSTs to `LIDAR_WEBHOOK_URL` when set |
| `stream_start` | `port` | Refused over stdio with guidance to use `record` or web SSE `/api/stream` |
| `stream_stop` | `port` | Stop streaming |

Watch semantics: baseline is the first complete rotation; a change is a
clear/present flip or a nearest-distance shift larger than `tolerance_mm`,
confirmed on 2 consecutive rotations. `timeout_s` is clamped to 1-120 s. While
the web live stream holds the port, capture operations auto-pause it and SSE
clients reconnect after the capture.

Port resolution: explicit `port` argument, then `LIDAR_PORT` if that port
exists, else auto-discovery by probing CP210x/CH340 adapter ports (Bluetooth
ports excluded). A stale `LIDAR_PORT` falls back to discovery automatically.

### Return Format (scan)

```json
{
  "success": true,
  "message": "Scan complete: 812 points (723 valid) in 352 ms",
  "data": {
    "port": "COM9",
    "point_count": 812,
    "valid_count": 723,
    "duration_ms": 352.1,
    "points": [
      {"angle_deg": 0.0, "distance_mm": 450.2, "quality": 85, "is_valid": true, "is_sync": true},
      {"angle_deg": 0.5, "distance_mm": 1230.1, "quality": 92, "is_valid": true, "is_sync": false},
      ...
    ]
  }
}
```

`status` returns the resolved `port` plus `device` (model, model_name,
firmware, hardware, serial) and `health` (status, error_code). Model codes
follow the YDLIDAR SDK table (e.g. 6 = X4, 5 = G4, 151 = TminiPlus).

### Examples

```
lidar_scan(operation="ports")
lidar_scan(operation="status")
lidar_scan(operation="scan", timeout_s=4.0)
```

### Point Quality Reference

| Quality | Meaning |
|---------|---------|
| 0 | Invalid/noise — discard this point |
| 1–50 | Low — likely scatter or edge case |
| 51–100 | Normal — solid return |
| 101–127 | Strong — retroreflector or very close object |

is_sync=true marks the start of a new 360-degree rotation.

---

## show_lidar_health_card — Prefab Status Card

Renders a rich in-chat card with LiDAR status and last scan summary.

```
show_lidar_health_card()
```

Displays: total points, valid count, min/max distance, scan duration.

---

## lidar_shutdown — Self-Termination

Gracefully shuts down the server process (fleet self-termination contract).
Schedules `os._exit(0)` after 0.5 s so the in-flight response flushes.

```
lidar_shutdown()
lidar_shutdown(reason="robot packed up for the night")
```

Returns `{"success": true, "message": "Shutdown scheduled", "reason": ...}`.
Annotated DESTRUCTIVE (readOnlyHint false).

---

## lidar://status — Resource + room_scan_workflow — Prompt

- **Resource** `lidar://status`: live server status as JSON (`configured` flag,
  ports, version — no secrets, no raw env values). Read it before scanning to
  check `LIDAR_PORT` is set.
- **Prompt** `room_scan_workflow(scenario="single"|"compare"|"map")`: numbered
  tool plan for a room survey — ports → status → scan/save → map/diff narration.
- The `.opencode/skills` directory is served over MCP via SkillsDirectoryProvider
  (`skill://lidar-mcp/SKILL.md`) and over REST via `GET /api/skills` (Chat page
  loads it skill-first).

---

## Map experiments — save / scans / map / diff

Persisted scans live in `data/scans/scan-YYYYMMDD-HHMMSS.json`
(`LIDAR_DATA_DIR` overrides the location, e.g. in tests).

```
lidar_scan(operation="save", note="door open")   # live scan + persist, returns scan_id
lidar_scan(operation="scans")                    # list saved scans (id, time, counts, note)
lidar_scan(operation="map", source="live", format="svg")
lidar_scan(operation="map", source="scan-20260906-120000", format="both", grid_size=100)
lidar_scan(operation="diff", scan_a="...", scan_b="...", tolerance_mm=150)
```

- **map**: `source="live"` scans now, or pass a saved id. `format` is
  `svg` (polar plot, 0 deg up, closest return circled red), `grid`
  (top-down occupancy grid, `grid_size` 8–200, `range_max_mm=0` auto-scales),
  or `both`.
- **diff**: per-sector minimum-range comparison (`sector_deg` default 5,
  `tolerance_mm` default 150 guards noise). Reports changed/gained/lost
  sectors sorted by delta — door opened, furniture moved, person walked by.

---

## Web REST (FastAPI 11228, Swagger at /docs)

Same capabilities over HTTP for the SPA (and curl, and the Pi browser):

| Endpoint | Maps to |
|----------|---------|
| `GET /api/health`, `/api/status`, `/api/dashboard` | liveness + KPIs |
| `GET /api/ports`, `GET /api/tools`, `GET /api/skills`, `GET /api/logs` | introspection |
| `GET /api/capabilities` | standard capability shape (tools, prompts, resources, skills) |
| `POST /api/scan`, `/api/scans/save`, `GET /api/scans`, `GET /api/scans/{id}` | capture + persist |
| `POST /api/map`, `POST /api/diff` | SVG/grid rendering, sector diff |
| `GET /api/llm/*`, `POST /api/llm/chat(+/stream)`, `/api/settings/llm` | LLM proxy (keys stay server-side) |
| `GET /api/companions`, `GET /api/companions/{id}` | robot probes (fail-soft) |
| `POST /api/shutdown` | orderly exit (fleet launcher contract) |
