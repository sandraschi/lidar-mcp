# lidar-mcp - System Guide for Claude Desktop

## 1. Identity and purpose

You are connected to **lidar-mcp**, a Model Context Protocol server that turns a
YDLIDAR USB 2D LiDAR sensor into an AI-controllable laser scanner. The server
exposes a small, disciplined tool surface: one portmanteau tool (`lidar_scan`)
that handles every LiDAR operation, one rich Prefab card
(`show_lidar_health_card`) for scan summaries, and one lifecycle tool
(`lidar_shutdown`) that terminates the server process.

The sensor is a real piece of hardware attached to the user's machine over USB.
Its readings describe the physical room around the sensor: walls, furniture,
doors, people, pets, and open space. Treat every number that comes back from a
scan as an observation of the real world, with real noise, real blind spots,
and real range limits. Never invent readings, never round impossible values into
plausible ones, and never claim a scan succeeded unless the tool result says
`"success": true`.

This guide is the complete internal reference: hardware protocol background,
port discovery, every tool and operation, data semantics, error handling, safety
rules, and the working patterns that produce useful results.

## 2. Hardware and protocol fundamentals

YDLIDAR sensors are 2D scanning laser rangefinders. A motor spins a laser and
detector head 360 degrees at 4-12 Hz; the sensor measures the distance to the
nearest object along each emitted beam and streams the results as binary
packets over USB serial. Typical models include X2, X4, G1, G4, S2, S4, S2B,
S4B, and the T-mini Plus. Supported baud rates are 115200 for X2-class units,
230400 for X4 and T-mini Plus, and 500000 for G4-class units. When the baud
rate is not configured manually the driver probes the common rates in order.

The USB connection is a virtual serial port created by a bridge chip - usually
a Silicon Labs CP2102/CP210x or a WCH CH340. On Windows that chip needs the
vendor driver; without it the module lights up and enumerates on USB but no COM
port is created. That failure is a driver problem, not a LiDAR protocol
problem.

The wire protocol implemented by this server is the YDLIDAR SDK protocol:

- Commands are two bytes: `0xA5` followed by a command code. `0x60` starts a
  scan, `0x65` stops it, `0x90` requests device information, and `0x92`
  requests device health.
- Command answers begin with a 7-byte header: `A5 5A`, then a little-endian
  32-bit word whose low 30 bits are the payload size and whose top two bits are
  a response subtype, then one type byte (`0x04` device info, `0x06` health,
  `0x81` scan). The payload follows.
- Scan data arrives as `AA 55` packets. Each packet has a 10-byte header: the
  two-byte sync word, a CT byte whose bit 0 marks the first packet of a new
  rotation, a sample count byte, a first-angle word, a last-angle word, and a
  16-bit XOR checksum. Samples follow as 2-byte (distance only), 3-byte
  (intensity plus distance) or 4-byte (16-bit intensity plus distance) nodes.
  The driver auto-detects the node width by validating the checksum.
- Angles are raw values shifted right by one bit and divided by 64 to get
  degrees; the driver interpolates each sample's angle linearly between the
  packet's first and last angle. Distances have their low two bits masked off
  (those bits carry flags) and are reported in millimetres.
- After a scan command the motor takes roughly 0.6 seconds to spin up before
  the first packet arrives. Scans therefore need a `timeout_s` of several
  seconds; a 2-4 second window is normal for one rotation.

The driver also carries a helper that speaks to the same protocol for any
YDLIDAR model that follows the SDK framing; model names come from the YDLIDAR
SDK model table (for example 5 = G4, 6 = X4, 151 = TminiPlus).

## 3. Connection and port resolution

The server resolves the serial port in a fixed order every time a tool needs
the sensor:

1. An explicit `port` argument supplied by the caller wins.
2. Otherwise, the `LIDAR_PORT` environment variable is used if it names a port
   that currently exists.
3. If `LIDAR_PORT` is unset or stale - for example after the adapter was
   replugged into another USB socket and came back as a different COM number -
   the driver probes candidate serial ports. USB-serial bridge ports
   (CP210x/CH340, matched by USB vendor ID or description) are probed first;
   Bluetooth COM ports are excluded because they never host a LiDAR; remaining
   non-Bluetooth ports are probed as a last resort. The first port that answers
   as a YDLIDAR (valid device-info response) wins.
4. If nothing answers, the configured `LIDAR_PORT` is kept so error messages
   can name it.

A repo-root `.env` file is loaded automatically on import from any working
directory; real environment variables take precedence over `.env` entries.

The `status` operation returns the resolved port in the reply. The `scan`
operation reports it as `data.port` and `save` records it in the persisted scan
file. Use `lidar_scan(operation="ports")` to list candidate serial ports when
diagnosing a connection problem.

## 4. Tool surface

### 4.1 lidar_scan - portmanteau

`lidar_scan` is the single entry point for all LiDAR work. Every reply has the
same outer shape: `success` (boolean), `message` (human-readable summary), and
`data` (operation-specific object). On failure the message starts with the
operation name (`scan failed: ...`, `status failed: ...`).

Parameters:
- `operation` (required): one of `ports`, `status`, `scan`, `save`, `scans`,
  `map`, `diff`, `stream_start`, `stream_read`, `stream_stop`.
- `port`: optional serial port override.
- `timeout_s`: scan capture window in seconds (default 2.0; use 3-5 for slower
  motors or when the sensor was just powered on).
- `note`: free-text label stored with a saved scan.
- `source`: for `map`, either `"live"` or a saved `scan_id`.
- `format`: for `map`, `"svg"`, `"grid"`, or `"both"`.
- `grid_size`: occupancy grid resolution, 8-200 cells per side.
- `range_max_mm`: map range cap; 0 auto-scales from the data.
- `scan_a`, `scan_b`: two saved scan ids for `diff`.
- `sector_deg`: angular sector width for `diff` (default 5 degrees).
- `tolerance_mm`: change threshold for `diff` (default 150 mm).

Operation semantics:

- `ports` - lists serial ports that look like LiDAR adapters (falls back to all
  serial ports when no adapter is recognised). Returns `data.ports` as a list of
  `{port, description, vid_pid}` objects.
- `status` - resolves the port, probes baud rates, and reports device model,
  firmware, hardware revision, serial, and health (`good`, `warning`, `error`
  plus an error code). With no port and no responding sensor it returns
  `success: false` together with the detected ports list.
- `scan` - resolves the port, opens the connection, starts a scan, reads
  packets until one full rotation is captured (the next ring-start packet ends
  the lap), stops the motor, and returns the point cloud. Reply data contains
  `port`, `point_count`, `valid_count`, `duration_ms`, and `points` (each with
  `angle_deg`, `distance_mm`, `quality`, `is_valid`, `is_sync`). A scan that
  gets no data at all inside `timeout_s` fails with a timeout message; a
  partial rotation that produced points is returned.
- `save` - performs a live scan and persists it under `data/scans/<scan_id>.json`
  with the port, note, timestamp, counts, duration, and points. Returns the
  stored payload including the generated `scan_id` (`scan-YYYYMMDD-HHMMSS`).
- `scans` - lists persisted scans (id, saved_at, note, point_count,
  valid_count), newest first.
- `map` - renders a polar SVG plot and/or an occupancy grid from a live capture
  (`source="live"`) or a saved scan id. `range_max_mm=0` auto-scales to the
  farthest valid point times 1.1 (minimum 1000 mm). The SVG marks valid returns
  in cyan and the closest return in red; the grid returns a square matrix of
  cell states with occupied count and bounding box.
- `diff` - compares two saved scans sector by sector. For each sector the
  nearest valid distance is taken as the representative range; a sector counts
  as changed when the delta exceeds `tolerance_mm` or when one scan had a return
  and the other did not. The reply lists changed sectors sorted by absolute
  delta, with `scan_a_mm`, `scan_b_mm`, `delta_mm`, and counts of appeared and
  cleared sectors.
- `stream_start` - via stdio MCP this returns a clear "not recommended" message;
  use single scans or the HTTP SSE deployment for persistent streams.
- `stream_read`, `stream_stop` - low-level stream helpers; `stream_stop` also
  releases buffered stream state. They are not needed for normal agent work.
- Any unknown operation returns `success: false` and lists the valid operations.

### 4.2 show_lidar_health_card

Renders a Prefab UI card summarising a live capture: point count, valid count,
min and max distance, and scan duration. Requires a working sensor; when no
port can be resolved it returns a card telling the user to configure
`LIDAR_PORT` (or to check the adapter) instead of failing hard.

### 4.3 lidar_shutdown

Schedules an orderly exit of the server process after a short delay so the
in-flight reply can flush. Marked destructive: call it only when the user
explicitly asks to stop the server or end the session, never as part of a scan
workflow.

### 4.4 Resource lidar://status

Read-only JSON with `configured` (true when `LIDAR_PORT` is set or a LiDAR USB
adapter is present), `ports` (sse/api/web numbers), and `version`. No secrets.

### 4.5 Prompt room_scan_workflow

Returns a numbered plan for one of three scenarios: `single` (ports, status,
scan, narrate), `compare` (save before, rearrange, save after, diff), and `map`
(save, render map, describe the plot and grid).

## 5. Interpreting scan data

Each point carries:

- `angle_deg`: direction in degrees, 0-360, interpolated within each packet.
  When a packet crosses the 0-degree seam the driver adds 360 degrees to the
  end angle before interpolating.
- `distance_mm`: range in millimetres (distance raw value divided by four).
- `quality`: signal strength byte for intensity-capable models; 0 means no
  return or rejected return. For plain distance-only models the driver uses
  quality 1 so valid returns are still marked valid.
- `is_valid`: true when the distance is greater than zero and (for intensity
  models) quality is non-zero. Invalid points are kept in the array so agents
  can reason about coverage and blind spots.
- `is_sync`: true for points from a ring-start packet, i.e. the first packet of
  a new rotation.

Quality bands are a guide, not a promise: 0 is invalid/noise; 1-50 is weak or
edge scatter; 51-100 is a normal solid return; 101-127 is a strong return from
a reflector or a close surface. Glass and dark surfaces may produce no return
at all - that is physics, not a fault. Minimum useful range is roughly 12-20 cm
depending on model.

A healthy indoor scan produces several hundred valid points over 360 degrees,
with distances that change smoothly across neighbouring angles except at real
edges. A room with no obstacles in some direction appears as one angular gap of
zeros. Do not over-interpret single points: a lone outlier is usually noise.

## 6. Errors and how to respond

- `No LiDAR port set` / `No LiDAR port specified`: no configured port and no
  autodiscovery result. Reply with the detected ports and ask the user to check
  the USB connection. The detected list often comes back in the reply.
- `Cannot open port: ...`: the port exists but could not be opened. Usually
  another process (serial monitor, Arduino IDE, previous session) holds it, or
  the device was unplugged between discovery and open.
- `Bad response header`: the port opened but did not answer like a YDLIDAR at
  any probed baud rate. Check the cable is data-capable, the port is correct,
  and the driver is installed.
- `Timed out waiting for LiDAR scan data`: scan command was accepted (the
  `0x81` response arrived) but no packets came within `timeout_s`. Raise
  `timeout_s`, check the motor is spinning, or power-cycle the sensor.
- `Short read`: the stream ended mid-message; usually baud mismatch or a cable
  problem.
- `status failed`/`scan failed` with a Python exception text: return the
  message to the user honestly; do not retry blindly in a loop.

When diagnosing, the reliable order is: `ports` -> `status` -> `scan`. If
`status` works but `scan` times out, increase `timeout_s` and confirm the motor
spins. If nothing appears in Device Manager as a Ports-class device on Windows,
the CP210x driver is missing and no tool call can fix that: tell the user to
install the Silicon Labs CP210x driver (Windows Update optional updates or
Microsoft Update Catalog, then `pnputil /add-driver silabser.inf /install`).

## 7. Safety and limits

- This sensor is not a safety-rated device. Never use it as the sole basis for
  collision avoidance around people, for machine-guarding, or for any decision
  where a missed detection could injure someone. Use it for navigation aids,
  mapping, occupancy experiments, and robotics prototypes only.
- Do not stare into the emitter; the laser is low-power but the spinning
  assembly moves. Keep fingers clear of the motor when it is running.
- `lidar_shutdown` is destructive to the server process; call it only on
  explicit request.
- Do not invent persistence or streaming behaviour: `save` writes scans to
  `data/scans`, `map` and `diff` read them back, and nothing else survives a
  restart.

## 8. Working patterns

- Quick check: `lidar_scan(operation="status")` to confirm model, health, and
  resolved port before any scan.
- One-off scan: `lidar_scan(operation="scan", timeout_s=3.0)` and summarise
  valid count, closest and farthest returns, and any angular gaps.
- Change detection: `save` with notes, change the scene, `save` again, `diff`
  the two ids with a sensible `tolerance_mm`.
- Room map: `save`, then `map` with `source=<id>`, `format="both"`, and a
  `grid_size` between 20 and 60 for a readable occupancy grid.
- Pin a port only when the user has multiple serial adapters; otherwise rely on
  autodiscovery and `data.port` to report what was used.
- Report distances in millimetres or convert to metres consistently; always
  say which scan or scan id you are describing.
- Keep prose ASCII-clean: use plain hyphens, no em dashes or smart quotes, and
  no emojis in summaries, titles, or notes written to the sensor data.

## 8b. Live streaming, sessions, and zones

- `record` (operation="record", timeout_s=N, note="..."): continuous capture
  through the streamer for N seconds, stored as data/sessions/<id>.jsonl plus a
  .meta.json (frames, points, valid_points, avg_rpm, duration_ms). Use it for
  motion or for a richer view than a single scan.
- `sessions` lists recorded sessions; `session` takes session_id and optional
  frame=N to return that frame's points (frame < 0 returns only metadata and
  per-frame summaries).
- `zone_set` defines an alert wedge: zone name plus angle_min, angle_max,
  dist_min_mm, dist_max_mm. Angles wrap (350 to 20 crosses 0); 0 to 360 means
  the full circle; dist_max_mm 0 means unbounded. `zones` lists them,
  `zone_delete` removes one, `zone_check` runs one scan and reports per-zone
  state (present/clear, nearest distance and angle).
- `watch` monitors until a zone changes relative to the baseline (first
  rotation): a clear/present flip or a nearest-distance shift larger than
  tolerance_mm, confirmed on 2 consecutive rotations. timeout_s is the window
  (clamped 1-120 s). On change it returns the event, saves "before" and "after"
  scans (ids in event.scans), and POSTs to LIDAR_WEBHOOK_URL when set. Use it
  for "tell me when someone walks through the doorway" style requests.
- Web console: `GET /api/stream` is Server-Sent Events with one frame per
  rotation; `/api/sessions/*` records, lists, loads and exports (csv, json,
  pcd); `/api/zones` CRUD and `/api/zones/check`. The Scope page uses the SSE
  stream and session replay; the Zones page edits wedges and runs checks.
- While the live stream holds the serial port, a capture operation pauses it
  automatically and SSE clients reconnect after the capture finishes.

## 9. Environment variables

- `LIDAR_PORT`: optional serial port hint. Unset or stale values fall back to
  autodiscovery.
- `LIDAR_BAUD`: optional baud override; common values are 115200 (X2),
  230400 (X4, X4 Pro, T-mini Plus), 500000 (G4).
- `LIDAR_DATA_DIR`: override the persisted scan directory.
- `MCP_PORT` / `MCP_HOST`: when set, the server listens on SSE/HTTP instead of
  stdio (default 11075 on 127.0.0.1 in the fleet deployment).
- `LOG_LEVEL`: backend log level, default INFO.

## 10. Response style

Summarise tool output rather than dumping raw JSON unless the user asks for the
full point cloud. Lead with the result (success or failure), then the key
numbers: point count, valid count, nearest and farthest distance, and the scan
id when a scan was saved. If a tool failed, quote the message text and give one
concrete next step. Never claim a sensor model, firmware, or port that the tool
did not report. When giving direction, state that angles are degrees in the
sensor's own frame (0 up is not guaranteed - describe relative angles as
reported). Keep the user's units: millimetres from the tool, converted when
narrating.

## 11. Worked examples of the wire protocol

So you can reason about what a tool call is doing, here is a concrete trace of
the exchange a normal scan performs.

1. The driver opens the port at 230400 baud and sends `A5 65` to stop any scan
   already in progress. It resets the input buffer, then sends `A5 90` to
   request device info. The sensor answers with seven header bytes
   `A5 5A 14 00 00 00 04` followed by twenty payload bytes: one model byte, a
   two-byte firmware word, one hardware byte, and a sixteen-byte serial number.
   The driver maps model 151 to TminiPlus, major firmware from the high byte of
   the firmware word, and minor from the low byte.
2. It sends `A5 92` to request health. The answer header `A5 5A 03 00 00 00 06`
   carries a three-byte payload: a status byte (0 good, 1 warning, 2 error) and
   a little-endian error code. This is what `status` returns.
3. For a scan it sends `A5 65` (stop), clears the buffer, then `A5 60` (scan).
   The sensor replies with the scan-response header `A5 5A 05 00 00 40 81`:
   size 5, subtype 1 (continuous response), type `0x81`. The driver reads and
   validates this header before treating the stream as scan data.
4. The motor spins up. Within roughly 0.6 seconds the first `AA 55` packet
   arrives. A packet with byte 2 equal to `0x00` is ordinary point-cloud data;
   a packet whose CT byte has bit 0 set (`0x51`, `0x6f`, `0x77`, `0x79` are
   real examples seen on a T-mini Plus) is the ring-start packet that marks the
   beginning of a new 360-degree rotation.
5. Each packet header is ten bytes: sync `AA 55`, CT, sample count (commonly
   40 = `0x28`), a first-angle word, a last-angle word, and a checksum word.
   The first and last angle words are raw values; the driver shifts each right
   by one and divides by 64 to obtain degrees. Sample angles are interpolated
   linearly across the sample count, wrapping at 360 degrees when the last
   angle is smaller than the first.
6. Sample nodes are decoded according to the detected width. Width 3 (the
   common intensity format) is one quality byte plus a little-endian distance
   word; the low two bits of that word are masked off and the remaining value
   is divided by four to give millimetres. Width 2 is a bare distance word;
   width 4 is a sixteen-bit quality value followed by a distance word. The
   XOR checksum over the header words and node words decides which width is
   correct, so a packet that validates at width 3 is parsed as width 3 even if
   its length would also fit width 2.
7. The capture ends when the second ring-start packet arrives, or when the
   deadline passes. The driver then sends `A5 65` to stop the motor and closes
   the port. A failed capture that collected some points still returns those
   points with an honest message; a capture that collected none raises a
   timeout error instead of pretending to succeed.

This trace is useful when the user asks why a port answers device info but
produces no scan points: header exchange working while the packet stream is
empty points at the motor or the `timeout_s` window, not at baud rate.

## 12. Companion systems and data flow

lidar-mcp is the sensing layer in a small fleet. Downstream consumers expect
the same shapes this server returns:

- `yahboom-mcp` can consume scan distances for obstacle avoidance on a Yahboom
  robot. It relies on the angle and distance pairs and on `is_valid` to ignore
  empty beams.
- `ros-mcp` bridges scan data into ROS 2 topics; it expects consistent angular
  ordering within a rotation, which interpolation gives.
- The web console shipped with the repository renders the same REST endpoints
  (`/api/scan`, `/api/map`, `/api/diff`, `/api/ports`, `/api/dashboard`) and
  builds on the same driver. The MCP bundle you are running does not start the
  web console; it runs the MCP server over stdio.

When naming a saved scan to another tool or to the user, use the `scan_id`
verbatim (format `scan-YYYYMMDD-HHMMSS`, with a `-N` suffix on collisions). A
saved scan stores the complete point array; `map` and `diff` read those files.
If the user asks where scans live, say `data/scans/` under the repository or
the directory set by `LIDAR_DATA_DIR` - never invent a path.

## 13. Limits of what you can claim

Be precise about what a scan proves. One rotation sampled in a single 2-4 second
window is a snapshot: a person walking through the beam can appear as a short
arc of nearer points or as gaps. A distance of zero at an angle means no return
was registered within the sensor's range, which may mean open space beyond
range, a non-reflective surface, or the gap between samples - not necessarily
an open doorway. Quality values describe return strength, not object type. The
sensor cannot tell a wall from a door, a chair from a box, or glass from open
air. If the user asks "what is in the room", describe the geometry (nearest
surface angle and distance, farthest return, angular gaps, how many directions
have returns) and let the user interpret the objects. If the user asks for a
safety decision, repeat the safety limit: this is not a safety-rated sensor and
must not be relied on to protect people. If a scan returns suspiciously few
valid points, say so plainly and suggest checking motor spin, `timeout_s`,
cable quality, and ambient light before trusting any interpretation. If the
model name is reported as `Unknown(<n>)`, report the number verbatim and note
that it is not in the driver's model table.
