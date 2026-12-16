# Troubleshooting

## "No LiDAR port" error
**Cause**: No YDLIDAR responded on any candidate serial port
**Fix**: Run `lidar_scan(operation="ports")` to list available ports. `LIDAR_PORT` is
optional - if it is unset or stale the server probes CP210x/CH340 adapter ports
automatically. If nothing is found, check the USB device is present (see below).

## Device Manager shows "CP2102 USB to UART Bridge Controller" with a warning icon, no COM port
**Cause**: The Silicon Labs CP210x USB-to-UART driver is not installed. The module
powers up (LED on) and enumerates on USB, but Windows has nothing bound to it
(Device Manager problem code 28, `CM_PROB_FAILED_INSTALL`), so no COM port is created.
**Fix**: Install the official Silicon Labs CP210x driver (v11.5.0.417 or newer):
- Windows Update should offer it under Optional Updates, or
- download it from the Microsoft Update Catalog (search "Silicon Labs CP210x"),
  extract the CAB and run `pnputil /add-driver silabser.inf /install` elevated.
Verify in PowerShell: `Get-PnpDevice -InstanceId 'USB\VID_10C4&PID_EA60\0001'`
should show `Status OK`, class `Ports`, friendly name
`Silicon Labs CP210x USB to UART Bridge (COMx)`.

## "Bad response header"
**Cause**: Wrong port, wrong baud, or device not a YDLIDAR
**Fix**: Verify the LiDAR is plugged in (LED should be spinning). Check port name. Try different USB cable — some cables are power-only.

## "Short read" / timeout when scanning
**Cause**: USB buffer overrun, or LiDAR motor stalled
**Fix**: Use a USB 3.0 port or a powered USB hub. On Windows, check USB selective suspend is disabled for the LiDAR.

## Scan returns all zero distances
**Cause**: LiDAR motor not spinning, or object too close (< detection range)
**Fix**: Check the motor is spinning (you should hear/feel it). Minimum range is ~12–20 cm depending on model.

## "Port in use" / permission denied
**Cause**: Another process claims the serial port
**Fix**: Close serial monitors, Arduino IDE, ROS serial nodes, or previous MCP sessions.

## Port shows in list but scan fails
**Cause**: Wrong baud rate, motor not started, or a different YDLIDAR protocol/firmware
**Fix**: Try common baud rates via `LIDAR_BAUD` (X2 115200, X4/Tmini Plus 230400,
G4 500000). After the scan command the sensor takes ~0.6 s to spin up before the
first packet - the driver waits up to `timeout_s`. A model that answers `status`
with an unknown model code may need a driver update (open an issue with the
`model` number and a hex capture).

## Server doesn't appear in Claude Desktop
**Cause**: Config JSON malformed, or uv not in PATH
**Fix**: Validate JSON. Run `uv --version` from terminal.

## Web UI shows "Backend unreachable"
**Cause**: API not running, or browser on another host without LAN route
**Fix**: Run `start.ps1` (or `just serve-web`) and wait for the readiness poll.
From another machine use the Pi's Tailscale/LAN IP — CORS allows LAN + 100.x.

## Chat says "No local LLM detected"
**Cause**: No Ollama/LM Studio/vLLM running
**Fix**: Install Ollama (Settings page one-click, or winget), pull a model,
or paste a cloud key in Settings. Keys live server-side only.

## Companion "unreachable" on Raspbot Link
**Cause**: yahboom-mcp backend (10892) not running
**Fix**: Start yahboom-mcp. The page degrades — LiDAR pages keep working.
