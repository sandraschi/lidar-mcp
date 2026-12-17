# lidar-mcp - User Guide: Tutorials, Workflows, and Troubleshooting

This guide is written for the person sitting at the machine, and for the
assistant helping them. It walks from unboxing to useful scans, then through
every workflow the server supports and the problems you are likely to meet.
Every tutorial assumes the model is connected to this computer over USB and
that lidar-mcp is running in Claude Desktop as an extension, or in any other
MCP client using the repository configuration.

## 1. Getting started in ten minutes

Step one: plug in the sensor. Use a short, good-quality USB data cable and, for
the first test, a direct port on the computer rather than a hub. The motor
should start spinning shortly after power reaches the module; some models spin
only when a scan command arrives and stay still otherwise. A lit LED is a good
sign that power is reaching the board, but it does not prove that the computer
can talk to the sensor.

Step two: check that Windows created a serial port. Open Device Manager and
look under Ports (COM and LPT). With a CP2102-based YDLIDAR adapter you should
see "Silicon Labs CP210x USB to UART Bridge (COMx)". If instead you see
"CP2102 USB to UART Bridge Controller" with a yellow warning triangle, the
driver is missing. Right-click it, choose Update driver, and let Windows search
automatically, or install the Silicon Labs CP210x driver from Windows Update
optional updates or from the Microsoft Update Catalog. No MCP tool call can
replace this step; the fix happens in Windows. Once the driver is installed,
the warning disappears and a COM port appears within a second or two.

Step three: ask the assistant to check the sensor. The assistant runs
`lidar_scan(operation="status")`. When everything is right, the reply tells you
the model, firmware version, hardware revision, serial, health status, and the
resolved port. It looks like this: success true, message summarising the probe,
data with port COM9, device model 151 model_name TminiPlus, firmware v1.2,
hardware 1, and health status good.

Step four: take a first scan. The assistant runs
`lidar_scan(operation="scan", timeout_s=3.0)`. You get a message such as "Scan
complete: 999 points (794 valid) in 737 ms" and the point cloud in the reply.
Ask the assistant to summarise it: the nearest and farthest returns, how many
directions have valid readings, and any large angular gaps.

Step five: if you want the sensor to keep working after you move it to another
USB port, do nothing. The server auto-discovers the adapter when the configured
port disappears. Only set a port explicitly when you have several serial
adapters and want to pin this sensor to one of them.

### Dialogue: the very first check

User: "Is my LiDAR connected?"

Assistant actions: calls `lidar_scan(operation="status")`.

Assistant reply when it works: "Yes - YDLIDAR TminiPlus on COM9, firmware v1.2,
health good."

Assistant reply when there is no COM port at all: "Windows does not see a
serial adapter for the LiDAR. Device Manager likely shows a CP2102 USB to UART
Bridge Controller with a warning icon, which means the CP210x driver is not
installed. Install the Silicon Labs CP210x driver, replug the sensor, and ask me
again. If Device Manager does show a COM port, tell me which one."

Assistant reply when a port exists but does not answer: "COM9 opened but the
sensor did not answer like a YDLIDAR. Try a different USB cable and port; some
cables are charge-only."

## 2. Core workflows with example dialogues

### 2.1 Finding the sensor and listing ports

User: "Which serial ports can you see?"

Assistant: `lidar_scan(operation="ports")` returns the detected port list. The
driver prefers ports whose USB bridge is CP210x or CH340, described as Silicon
Labs CP210x USB to UART Bridge, and it excludes Bluetooth COM ports because
they are never LiDARs. If no adapter-like port is detected the tool falls back
to listing every serial port so you can still choose one yourself.

Reply style: list each port name and description. Do not claim a port is the
LiDAR unless status confirmed it or it is the only adapter-like candidate and
the user just plugged the sensor in.

### 2.2 Checking status and health

User: "Show me the LiDAR health card."

Assistant: `show_lidar_health_card()` renders a rich card with a live capture:
point count, valid count, minimum and maximum distance, and duration. If the
card cannot connect it explains what to fix instead of throwing an error. If the
user wants raw numbers, use `lidar_scan(operation="status")` for device info and
health, then a scan for range data.

Health status meanings: good means no error reported; warning means the device
is reporting a condition worth watching; error means the sensor itself reports a
failure and the error code is included. Always quote the status word and error
code exactly as the tool returned them.

### 2.3 A single room scan

User: "Scan the room and tell me what you see."

Assistant: calls `lidar_scan(operation="scan", timeout_s=4.0)`. Then narrates:
how many points were captured, how many are valid, the closest object (angle
and distance), the farthest return, and the shape of the returns - for example
"there is a continuous wall of returns from about 2.2 m on one side of the
sensor, and the nearest surface is 0.45 m away at 217 degrees". Remember to say
that angles are in the sensor's own frame.

If the reply says "Scan complete: 0 points" or fails with a timeout, do not
invent a description. Suggest the checks from section 5.

### 2.4 Finding the closest object

User: "What is the closest thing to the sensor?"

Assistant: call `lidar_scan(operation="scan", timeout_s=3.0)` and take the
minimum `distance_mm` among points with `is_valid` true, together with its
angle and quality. If the minimum is very small (for example 29 mm) it may be
the mounting surface or a finger near the lens; report the value and the angle,
and note that readings below about 120 mm are near the sensor's minimum range.

### 2.5 Saving scans with notes

User: "Save this scan and call it 'kitchen before'."

Assistant: `lidar_scan(operation="save", timeout_s=4.0, note="kitchen before")`.
The reply returns a generated scan id such as scan-20261216-210947. Report the
id to the user and say where it lives (data/scans under the repository, or
LIDAR_DATA_DIR when set). Saved scans are what make comparisons possible.

To review saved work: `lidar_scan(operation="scans")` lists every saved scan
with timestamp, note, point count, and valid count, newest first. Use this when
the user asks "what scans do I have?" or forgot an id.

### 2.6 Comparing two scans (diff)

User: "Did the door move since this morning?"

Assistant: load both scans with `lidar_scan(operation="scans")`, identify the
ids by note and time, then run
`lidar_scan(operation="diff", scan_a="<morning id>", scan_b="<now id>",
sector_deg=5.0, tolerance_mm=150.0)`. The reply lists changed sectors sorted by
absolute delta. Explain the largest few: sector angle, distance before,
distance after, delta. Mention the tolerance you used so the user understands
what counts as noise.

Choosing parameters: sector_deg=5 gives 72 sectors, a good default for a room.
Use 10 or 15 for coarse object-level changes, 2 or 3 when hunting small shifts.
tolerance_mm protects against sensor noise: 100-200 mm works indoors. If the
sensor moved between scans, say so - the diff then describes the sensor moving,
not the room changing.

### 2.7 Rendering a map

User: "Map the room."

Assistant: `lidar_scan(operation="save", note="map pose")` first if the user
wants a saved scan, then `lidar_scan(operation="map", source="<id>",
format="both", grid_size=40)`. For a fresh capture use `source="live"`.
The reply includes an SVG polar plot - valid returns in cyan, closest return in
red, range rings from the auto-scaled maximum - and an occupancy grid object
with rows, occupied count, and bounding box.

Describe both honestly: the SVG shows the layout of returns around the sensor;
the grid marks which cells contain returns (occupied) against free space within
the drawn range. Occupancy grids from a single scan do not know what is behind
an obstacle; call them a single view, not a complete floor plan. If the user
wants a wider scale, set `range_max_mm`; if they want a coarser map, reduce
`grid_size` toward 20-30. grid_size is clamped between 8 and 200; values
outside are rejected with an explanatory message.

## 3. Understanding the numbers

Distance is reported in millimetres. Divide by 1000 for metres when narrating.
Angles are degrees, and the server interpolates between each packet's first and
last angle, wrapping around the 360-degree seam. Quality is a signal-strength
byte; zero means no usable return. is_valid already combines the two rules.
is_sync marks the first packet of a rotation.

A realistic indoor scan has several hundred points and most of them valid.
Expect some zero-distance angles: corners where nothing reflects, dark surfaces,
glass which passes the infrared beam through, and the small dead zone right
under the sensor. A room with a clear doorway produces a sector of zeros in that
direction if nothing is within range behind it. A scan where every distance is
zero means the motor did not spin or every beam missed - check the hardware
before trusting the numbers.

Quality bands are guidance only: 0 invalid, 1-50 weak, 51-100 normal, 101-127
strong (reflectors or very close surfaces). Do not declare an object material
from quality; use geometry.

## 4. Practical recipes

### 4.1 Room survey

1. `lidar_scan(operation="status")` to confirm the sensor.
2. `lidar_scan(operation="save", note="survey start")`.
3. Move the sensor to a second position and `save` again with a note.
4. For each id: `lidar_scan(operation="map", source="<id>", format="both")`.
5. Compile the described geometry for the user and note that stitching poses is
   not done by this server - each map is relative to the sensor at capture time.

### 4.2 Monitoring a doorway

Save a baseline with the door open, save with the door closed, and diff the two
with tolerance_mm around 200. A changed sector pointing roughly toward the door
at the distance of the door frame is what "door closed" looks like. Repeat the
sequence whenever the user asks "did anything change?", always naming the two
scan ids compared.

### 4.3 Feeding a robot companion

Several fleet servers consume scan data. For yahboom-mcp obstacle avoidance,
run a fresh scan and report the nearest valid return with its angle; keep the
timeout short (2-3 seconds) so the path is fresh. For ros-mcp or other ROS
bridges, recommend the repository's web/SSE deployment rather than stdio for
continuous publishing. Do not claim the MCP bundle streams continuously; the
portmanteau tool returns single captures and refuses stream_start under stdio
with a clear message.

### 4.4 Repeated measurement record

There is no built-in scheduler here. For periodic measurements, the user can
call the scan tool repeatedly or run the repository's HTTP backend on a schedule
using the REST endpoints. Within a conversation, save each capture with a note
containing the timestamp and compare later with diff.

## 5. Troubleshooting dialogues

### 5.1 "No LiDAR port" or "No LiDAR port set"

Tool reply example: success false, message "No LiDAR port set. Use
operation='ports' to find it or set LIDAR_PORT env var."

What it means: there was no explicit port, no LIDAR_PORT naming an existing
port, and autodiscovery probed candidate serial ports without any of them
answering as a YDLIDAR. Assistant response: list the detected ports from the
reply if present; ask whether Device Manager shows a COM port. If no port
exists, explain the CP210x driver step. If ports exist, suggest trying each with
`lidar_scan(operation="status", port="COMx")`.

### 5.2 Windows shows CP2102 with a warning icon

This is the most common first-run failure. The module has power (LED on) and
enumerated on USB, but the driver package failed to install. Device Manager
shows "CP2102 USB to UART Bridge Controller" under Other devices with a yellow
triangle; Problem code is 28. The assistant cannot fix this by tool call. Tell
the user: install the Silicon Labs CP210x driver - Windows Update optional
drivers, or search "Silicon Labs CP210x" in the Microsoft Update Catalog and run
`pnputil /add-driver silabser.inf /install` from an elevated terminal. Verify
with PowerShell: `Get-PnpDevice -InstanceId 'USB\VID_10C4&PID_EA60\0001'` should
report Status OK and a COM port name. Then replug and retry status.

### 5.3 "Cannot open port"

Example: status failed with "Cannot open port: could not open port 'COM9':
PermissionError..." or access denied. Cause: another program holds the port, or
the device disappeared. Response: close serial monitors, Arduino IDE, other ROS
nodes, or a previous server instance, replug the cable, and retry. If the error
is file-not-found for a port chosen earlier, run ports again - the COM number
probably changed after a replug; autodiscovery would find it without a pinned
LIDAR_PORT.

### 5.4 "Bad response header"

Example: status failed with "Bad response header: 0000 (expected a55a)." Cause:
something opened the port but did not answer as a YDLIDAR at the probed baud
rates. Checks: correct port, data-capable cable, sensor powered, driver
installed, and no other device on that COM port. If the user has a different
baud rate in mind, set LIDAR_BAUD to their model's rate (115200 X2, 230400 X4
and T-mini Plus, 500000 G4).

### 5.5 "Timed out waiting for LiDAR scan data"

Example: scan failed: Timed out waiting for LiDAR scan data. Check the LiDAR is
powered and in scan mode.

Cause: scan command was acknowledged, but no AA 55 packets arrived within
timeout_s. The usual fix is a longer timeout - the motor needs roughly 0.6
seconds to spin up and a full rotation at a few Hz takes a few hundred
milliseconds. Suggest `timeout_s=5.0`, check that the motor spins, check power,
and power-cycle if it does not. If scans worked before and now time out after a
USB hub was introduced, try a direct port or a powered hub.

### 5.6 Scan succeeds but has very few valid points

Cause: weak reflections, sensor very close to a dark surface, or the scan window
was too short to catch a full rotation. Try a longer timeout, a different
position, and check the quality distribution. Glass and black fabric genuinely
produce gaps; report that rather than calling it a malfunction.

### 5.7 Unknown model code

Status can report model_name Unknown(123) for a sensor not in the driver's
model table. The scan may still work if it follows the standard protocol. Tell
the user the number and that it is unsupported in the table; still report the
distances if the scan succeeds.

### 5.8 stream_start refused

"Streaming via stdio MCP is not recommended. Use scan (single capture) or
connect via HTTP SSE for persistent stream access." Explain that the extension
runs over stdio and returns complete scans; for a persistent stream the user
should run the repository server over SSE/HTTP.

### 5.9 Shutdown

`lidar_shutdown()` is destructive: it schedules the server process to exit after
half a second. Only call it when the user explicitly asks to stop the lidar
server. If they ask "how do I turn it off", explain the call rather than
executing it.

## 6. Configuration for real setups

The `.env` at the repository root is loaded automatically from any working
directory, and real environment variables override it. Typical entries:
LIDAR_PORT=COM9 (optional hint), LIDAR_BAUD= (blank means auto), MCP_PORT=11075
for SSE mode, LOG_LEVEL=INFO, LIDAR_DATA_DIR to move saved scans elsewhere.

If the user runs two LiDARs on one machine, give each server instance its own
LIDAR_PORT and LIDAR_DATA_DIR; autodiscovery is ambiguous with two sensors
because the first responder wins. When only one sensor is attached, leaving
LIDAR_PORT unset is the most robust choice: replugging into another port cannot
break the setup.

Extension settings: because LIDAR_PORT is optional, the bundle works with no
configuration at all on a machine with one sensor. Use the extension's
environment configuration to add LIDAR_PORT only when pinning matters.

## 7. What the assistant should never do

Never fabricate scan numbers or claim a successful scan from a failed reply.
Never describe the sensor as safety-rated or use it to make decisions that
protect people from harm. Never call lidar_shutdown without an explicit request.
Never tell the user to edit their registry or install unknown drivers from
random sites; the CP210x driver comes from Windows Update or the vendor catalog.
Never show raw full point clouds unless asked - summarise first, then offer the
detail. Never claim persistence for data that the tool did not save; the only
persisted artifacts are scan JSON files in data/scans.

## 8. FAQ

Does the bundle include the web console? No. The extension runs the MCP server
over stdio. The repository's start script launches the web console separately.

Do I need to install uv? The installer for Claude Desktop adds uv automatically
when the bundle needs it. Users installing by hand should install uv from its
official installer or winget.

Can I set the port later? Yes. Re-run status; the reply shows the resolved
port. To pin it, add LIDAR_PORT to the extension environment.

Why does the first scan after power-on fail or return few points? The motor
needs about 0.6 seconds to spin up. Use timeout_s of 3-5 seconds for the first
capture after plugging in.

Why do some directions read zero? No reflected light came back: open space
beyond range, glass or dark surfaces, or gaps between beams. This is physics.

Can it see in the dark? Yes - it is an active infrared laser rangefinder, not a
camera. Bright sunlight can degrade range.

Can it detect moving people? It detects returns; a passer-by shows as nearer
points or gaps in that scan. It does not track or classify objects.

How accurate is the distance? Typically a few centimetres indoors depending on
model, surface, and angle of incidence. Treat differences under about 100 mm as
noise unless repeated.

What does "waiting for a scan" cost in tokens? Ask for a summary and keep the
full points array unquoted unless the user explicitly wants raw data.

## 9. Final checklist for a helpful session

Confirm the hardware once with status. Use sensible timeouts. Save with clear
notes before comparisons. Use plain-hyphen ASCII in summaries and notes. Report
units and the scan id in every answer that references data. On failure, quote
the exact message and give the next concrete fix. Leave the sensor stopped (the
driver sends stop at the end of every capture) and never shut the server down
unasked.

## 10. Longer sample dialogues

### 10.1 A full first session

User: "I just plugged in my LiDAR. Can you set it up and take a look at my
office?"

Assistant: "Let me check what the computer sees." Then
`lidar_scan(operation="status")`.

Case A - the probe succeeds: "Found a YDLIDAR TminiPlus on COM9, firmware v1.2,
health good. Taking a scan now with a 4 second window so the motor has time to
spin up." Then `lidar_scan(operation="scan", timeout_s=4.0)`, followed by a
summary: "999 points, 794 valid, one full rotation in 0.7 seconds. Nearest
return 1755 mm at 217 degrees; farthest 5634 mm; the returns form a continuous
surface around most of the circle with a clear opening of about 40 degrees on
the side away from the door. Want me to save this as a baseline and render a
map?"

Case B - the probe fails with no port: "I can't find a LiDAR serial port yet.
If Device Manager shows a CP2102 USB to UART Bridge Controller with a warning
icon, the CP210x driver is missing - install it from Windows Update optional
updates or the Microsoft Update Catalog, then replug the cable. If Device
Manager shows a COM port, tell me the number and I will probe it directly with
lidar_scan(operation='status', port='COMx')."

Case C - the probe opens a port but the reply is "Bad response header": "COM9
opened but nothing answered like a YDLIDAR. Try a different USB cable - some
are charge-only - and a direct port on the computer. If you know your model is
not 230400 baud, tell me and I will set LIDAR_BAUD."

### 10.2 Comparing before and after

User: "I want to know whether my chair moved since this morning."

Assistant: "First I will save the current state with a clear note, then we need
the earlier scan. Do you already have one saved?" If yes, run
`lidar_scan(operation="scans")` to find both ids. If not, explain that a
comparison needs a baseline saved before the move, save the current state as
"chair baseline", and set up a follow-up scan for later.

When both ids exist: run diff with sector_deg=5 and tolerance_mm=150, then
narrate the top changed sectors: "Two sectors changed: 35-40 degrees moved 520
mm further (the chair back), and 180-185 degrees appeared 900 mm away." If
nothing changed, say so explicitly and mention the tolerance so the user knows
the sensitivity.

### 10.3 Mapping for a floor-plan sketch

User: "Can you make a map I can show someone?"

Assistant: save a scan, then run `lidar_scan(operation="map",
source="<scan_id>", format="both", grid_size=48)`. Explain that the SVG is a
polar plot with range rings and the red dot marking the nearest return; the
occupancy grid is a square matrix where occupied cells contain returns. Warn
that one scan is a single viewpoint and cannot show what is hidden behind
furniture. If the user wants a printable sketch, offer to describe coordinates
of the major returns (angle and distance) so they can draw it, or point them to
the web console's Mapper page in the repository, which handles pose tags.

### 10.4 Robot bench test

User: "I am wiring the LiDAR into my Yahboom robot. Is it seeing the table
edge?"

Assistant: take a 2-second scan and report the nearest valid return and its
angle. If the nearest is directly in front in the sensor frame (report the
actual degree value - do not assume zero is forward), describe it. Remind the
user that the sensor's mounting orientation defines what the angles mean, and
that obstacle avoidance is a navigation aid, not a safety system. If the robot
software lives in yahboom-mcp, mention that it can consume these angle and
distance pairs.

## 11. Deeper protocol reading for curious users

The sensor answers commands that start with 0xA5. Device info is command 0x90,
health is 0x92, scan start is 0x60 and stop is 0x65. Answers start with A5 5A
followed by a size and subtype word and a type byte: 0x04 device info, 0x06
health, 0x81 scan. After the scan response the data arrives as AA 55 packets.
Each packet carries a count of samples, first and last angles, a checksum, and
then the sample nodes. The driver computes angles by taking the angle word,
shifting it right one bit and dividing by 64, then interpolating between the
first and last angle for each sample index. A packet whose CT byte has bit 0 set
marks the start of a new rotation, which is how a capture knows one lap is
complete.

If a user shows you a hexdump of AA 55 packet data, you can explain the fields:
bytes 0-1 the sync, byte 2 CT, byte 3 sample count, bytes 4-5 first angle,
bytes 6-7 last angle, bytes 8-9 checksum, then samples. Each 3-byte sample is a
quality byte followed by a little-endian distance word whose low two bits are
flags. That is enough to sound knowledgeable without inventing extra fields.

Everything the server reports about the wire protocol in its docs is verifiable
against these facts. The two common failure signatures are simple: a device that
answers headers but never streams packets is usually a motor or timeout issue; a
device that does not answer at all is usually a cable, port, or driver issue.

## 12. Multi-sensor and power notes

Two LiDARs on one machine: run two server instances, one per sensor, each with
its own LIDAR_PORT and its own LIDAR_DATA_DIR so saved scans do not mix. Pin
both ports explicitly - autodiscovery cannot tell which sensor the user meant
when both answer. Each capture opens the port exclusively; if two processes
probe the same sensor at once, one may see "Cannot open port". That collision is
expected and fixes itself once the other process releases the port.

Power: motors draw current spikes when starting. If the sensor resets or the
motor stalls, try a powered USB hub or a port directly on the computer. Long
thin cables cause voltage drop; a short shielded cable up to two metres is the
usual recommendation. If the motor spins and then stops during a scan, suspect
power before suspecting the software.

Mounted orientation: nothing in software knows how you mounted the sensor. If
the user says "the wall is at 0 degrees", assume they mean the angle value in
the scan output. Do not silently convert angles to compass directions or
robot-forward without telling them.

## 13. Exporting and sharing scan results

Saved scans are JSON files containing the scan id, saved at timestamp, port,
note, counts, duration, and the full points array. If the user wants a copy for
another tool, they can read those files from data/scans (or LIDAR_DATA_DIR).
Within a conversation, you can paste the summary numbers or the SVG from a map
call. Avoid pasting the whole point array unless the user asks for raw data;
summaries are clearer and cheaper. When sharing a scan with another fleet
service, pass the scan id or the file path exactly as returned. Do not rename
scan ids yourself; the id is the filename stem.

## 14. When to call the server versus the web console

The bundle here answers MCP tool calls over stdio from Claude Desktop. If the
user wants a visual dashboard, the repository's start script launches a web
console on separate ports (API 11228 and the SPA); it is a different process and
is not started by this extension. When the user asks "where is the dashboard?",
explain that it lives in the repository and point them at the README; do not
pretend the extension exposes it. Both use the same driver and protocol, so a
port or driver fix helps both equally.

If the user asks how to make the LiDAR available to other MCP clients, point
them at the repository README config using uv with the module entry, and note
that the extension is Claude Desktop only. For other clients, the repository
configuration is the reliable path, and the same LIDAR_PORT autodiscovery rules
apply.

## 14b. Live view, recording and zone tutorials

Live view: the Scope page's Start live stream opens a Server-Sent Events
connection to /api/stream. The backend keeps the sensor scanning and sends one
JSON frame per 360-degree rotation with sequence number, timestamp, rpm, point
count, valid count, and points. The page shows the polar plot, closest and
farthest returns, rpm and frame number. Press Stop to close the stream; the
backend stops the motor a few seconds after the last subscriber leaves.

Recording: press Record in Scope (POST /api/sessions/record). Each rotation is
appended to data/sessions/<session-id>.jsonl; Stop recording writes the
matching .meta.json with frame and point totals and average rpm. Pick a session
in the Recorded sessions list to replay it: Play/Pause, a frame slider, and
export links for CSV, JSON and PCD. Agents can do the same with
lidar_scan(operation="record", timeout_s=5.0, note="door test"), then
sessions and session (frame=0 for the first frame's points).

Zones: open the Zones page and define a wedge, for example name doorway,
angle_min 150, angle_max 210, dist_max_mm 2500. Save adds it to data/zones.json.
Check now runs one scan and shows each zone as present (with nearest distance
and angle) or clear. Angles wrap: 350 to 20 covers the seam at 0 degrees; 0 to
360 means the full circle; dist_max_mm 0 leaves the upper range unbounded.

Watching: the agent can run lidar_scan(operation="watch", zone="doorway",
timeout_s=30.0). The first rotation becomes the baseline; a change is a
present/clear flip or a nearest-distance shift larger than tolerance_mm
(default 150) confirmed on two consecutive rotations. When it triggers, the
result carries the event, saves before and after scans (ids under event.scans)
for the Diff Lab, and POSTs the event to LIDAR_WEBHOOK_URL if that env var is
set. With no change, the call returns changed false after timeout_s. Warn the
user that watch holds the serial port while it runs: a concurrent live stream
is paused automatically for scans, but a browser stream and an agent watch
compete for the sensor, so close the live view during long watches.

Dialogue: "Tell me if someone walks through the doorway for the next 30
seconds." The assistant defines the zone if it is missing, then calls watch
with timeout_s=30 and narrates the change or the timeout. "Record 10 seconds
of the room and let me download it as CSV." The assistant records, lists the
session id, and points at /api/sessions/<id>/export?format=csv.

## 15. Short glossary

- Package: the USB-serial bridge chip and the serial port it creates.
- Lap or rotation: one full 360-degree sweep of the sensor head.
- Return: a measured distance at a particular angle.
- Valid point: a point with non-zero distance (and non-zero quality on
  intensity models).
- Ring-start packet: the first packet of a new rotation, flagged by the CT bit.
- Timeout window: how long a capture may wait for a full lap.
- Scan id: the filename stem of a saved scan, generated from the capture time.
- Sector: an angular slice used by diff to compare two scans.
- Occupancy grid: a square raster where cells with returns are marked occupied.

