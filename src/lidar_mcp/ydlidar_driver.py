"""Raw serial protocol driver for YDLIDAR USB LiDAR sensors.

Communicates over USB CDC ACM (virtual serial port) using the YDLIDAR SDK
protocol (see YDLidar-SDK core/common/ydlidar_protocol.h):

- Commands are 2 bytes: 0xA5 + command code (0x60 scan, 0x65 stop,
  0x90 device info, 0x92 health).
- Answers start with a 7-byte header: A5 5A | size:30 + subtype:2 (uint32 LE)
  | type (0x04 device info, 0x06 health, 0x81 scan), followed by ``size`` bytes
  of payload.
- Scan data arrives as AA 55 packets: 10-byte header (head, ct, count, first
  angle, last angle, checksum) followed by ``count`` nodes of 2 bytes (distance)
  or 3 bytes (intensity + distance), detected via the XOR checksum.

Supported models: any YDLIDAR using the standard protocol (X2, X4, G1, G4,
T-mini Plus, S series, ...).
"""

from __future__ import annotations

import struct
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import serial
import serial.tools.list_ports

# -- Protocol constants --

CMD_STOP = 0x65
CMD_SCAN = 0x60
CMD_FORCE_SCAN = 0x61
CMD_RESET = 0x80
CMD_DEVICE_INFO = 0x90
CMD_HEALTH = 0x92

RESP_SYNC = b"\xa5\x5a"
RESP_HEADER_SIZE = 7
RESP_TYPE_DEVICE_INFO = 0x04
RESP_TYPE_HEALTH = 0x06
RESP_TYPE_SCAN = 0x81

SCAN_PACKET_HEAD = b"\xaa\x55"
SCAN_PACKET_HEADER_SIZE = 10
NODE_BYTES_PLAIN = 2  # distance (uint16)
NODE_BYTES_INTENSITY = 3  # quality (uint8) + distance (uint16)

# Default baud rates by model tier
BAUD_X2 = 115200
BAUD_X4 = 230400
BAUD_G4 = 500000
BAUD_SERIES = 230400

# YDLIDAR SDK model codes
_MODEL_NAMES = {
    0: "None",
    1: "F4",
    2: "T1",
    3: "F2",
    4: "S4",
    5: "G4",
    6: "X4",
    7: "G4PRO",
    8: "F4PRO",
    9: "R2",
    10: "G10",
    11: "S4B",
    12: "S2",
    13: "G6",
    14: "G2A",
    15: "G2B",
    16: "G2C",
    17: "G4B",
    18: "G4C",
    19: "G1",
    20: "G5",
    21: "G7",
    22: "SCL",
    23: "R3",
    51: "GS2",
    52: "GS1",
    53: "GS5",
    54: "GS6",
    100: "TG15",
    101: "TG30",
    102: "TG50",
    110: "TEA",
    130: "TSA",
    131: "TSAPro",
    140: "Tmini",
    150: "TminiPro",
    151: "TminiPlus",
    152: "TminiPlusSH",
    160: "SDM15",
    161: "SDM18",
    200: "T15",
    210: "TIA",
    211: "TIA-H",
    212: "TIA-X",
    255: "Tail",
}


# -- Data models --


@dataclass
class LidarDeviceInfo:
    model: int = 0
    firmware_minor: int = 0
    firmware_major: int = 0
    hardware: int = 0
    serial: str = ""

    @property
    def model_name(self) -> str:
        return _MODEL_NAMES.get(self.model, f"Unknown({self.model})")


@dataclass
class LidarHealth:
    status: int = 0
    error_code: int = 0

    @property
    def status_text(self) -> str:
        return {0: "good", 1: "warning", 2: "error"}.get(self.status, "unknown")


@dataclass
class ScanPoint:
    quality: int = 0
    angle_deg: float = 0.0
    distance_mm: float = 0.0
    is_sync: bool = False
    is_valid: bool = False


@dataclass
class ScanResult:
    points: list[ScanPoint] = field(default_factory=list)
    point_count: int = 0
    duration_ms: float = 0.0


# -- Legacy CRC16-Modbus helper (kept for compatibility) --

_CRC16_TABLE = [
    0x0000,
    0xCC01,
    0xD801,
    0x1400,
    0xF001,
    0x3C00,
    0x2800,
    0xE401,
    0xA001,
    0x6C00,
    0x7800,
    0xB401,
    0x5000,
    0x9C01,
    0x8801,
    0x4400,
]


def _crc16(data: bytes) -> int:
    crc = 0
    for b in data:
        crc = (crc >> 4) ^ _CRC16_TABLE[(crc ^ (b & 0xF)) & 0x0F]
        crc = (crc >> 4) ^ _CRC16_TABLE[(crc ^ ((b >> 4) & 0xF)) & 0x0F]
    return crc


# -- Serial I/O helpers --


def _read_strict(ser: serial.Serial, n: int) -> bytes:
    data = ser.read(n)
    if len(data) < n:
        raise ConnectionError(
            f"Short read: wanted {n} bytes, got {len(data)}. Check LiDAR connection and baud rate."
        )
    return data


def _send_cmd(ser: serial.Serial, cmd: int) -> None:
    ser.write(bytes([0xA5, cmd]))


def _read_descriptor(ser: serial.Serial) -> tuple[int, int, int]:
    """Read the 7-byte answer header.

    Returns (payload_size, resp_type, subtype). Layout: A5 5A | uint32 LE
    (bits 0-29 size, bits 30-31 subtype) | type.
    """
    raw = _read_strict(ser, RESP_HEADER_SIZE)
    if raw[:2] != RESP_SYNC:
        raise ConnectionError(
            f"Bad response header: {raw[:2].hex()} (expected a55a). "
            f"LiDAR may be in use or unresponsive."
        )
    word = struct.unpack("<I", raw[2:6])[0]
    length = word & 0x3FFFFFFF
    subtype = word >> 30
    return length, raw[6], subtype


def _read_response_data(ser: serial.Serial, length: int) -> bytes:
    return _read_strict(ser, length) if length else b""


# -- Scan packet parsing --

_SCAN_NODE_WIDTHS = (NODE_BYTES_PLAIN, NODE_BYTES_INTENSITY, 4)


def _packet_checksum_ok(packet: bytes, count: int, node_bytes: int) -> bool:
    """XOR checksum over header words and node data (YDLIDAR SDK calcCheckSum)."""
    ccs = 0
    for i in range(0, 8, 2):
        ccs ^= packet[i] | (packet[i + 1] << 8)
    stored = packet[8] | (packet[9] << 8)
    off = SCAN_PACKET_HEADER_SIZE
    for _ in range(count):
        if node_bytes == NODE_BYTES_INTENSITY:
            ccs ^= packet[off]
            off += 1
            ccs ^= packet[off] | (packet[off + 1] << 8)
            off += 2
        else:
            ccs ^= packet[off] | (packet[off + 1] << 8)
            off += 2
            if node_bytes == 4:
                ccs ^= packet[off] | (packet[off + 1] << 8)
                off += 2
    return ccs == stored


def _decode_scan_nodes(packet: bytes, count: int, node_bytes: int) -> list[ScanPoint]:
    ct = packet[2]
    fsa = struct.unpack("<H", packet[4:6])[0]
    lsa = struct.unpack("<H", packet[6:8])[0]
    start_angle = (fsa >> 1) / 64.0
    end_angle = (lsa >> 1) / 64.0
    if end_angle < start_angle:
        end_angle += 360.0
    step = (end_angle - start_angle) / (count - 1) if count > 1 else 0.0
    is_ring_start = bool(ct & 1)

    points: list[ScanPoint] = []
    for i in range(count):
        off = SCAN_PACKET_HEADER_SIZE + i * node_bytes
        if node_bytes == NODE_BYTES_INTENSITY:
            quality = packet[off]
            dist_raw = packet[off + 1] | (packet[off + 2] << 8)
        elif node_bytes == 4:  # NODE_QUAL16: uint16 intensity + uint16 distance
            quality = packet[off] | (packet[off + 1] << 8)
            dist_raw = packet[off + 2] | (packet[off + 3] << 8)
        else:  # NODE_QUAL0: distance only
            quality = 1
            dist_raw = packet[off] | (packet[off + 1] << 8)
        dist_raw &= 0xFFFC  # low 2 bits carry flags/intensity bits, not distance
        angle = start_angle + step * i
        if angle > 360.0:
            angle -= 360.0
        distance_mm = dist_raw / 4.0
        points.append(
            ScanPoint(
                quality=quality,
                angle_deg=angle,
                distance_mm=distance_mm,
                is_sync=is_ring_start,
                is_valid=distance_mm > 0 and (node_bytes == NODE_BYTES_PLAIN or quality > 0),
            )
        )
    return points


def _try_parse_scan_packet(buf: bytes) -> tuple[int, list[ScanPoint], int] | None:
    """Parse one scan packet from the front of ``buf``.

    Returns (ct, points, consumed) or None when the buffer does not yet hold a
    complete, checksum-valid packet.
    """
    if len(buf) < SCAN_PACKET_HEADER_SIZE or bytes(buf[:2]) != SCAN_PACKET_HEAD:
        return None
    count = buf[3]
    for width in _SCAN_NODE_WIDTHS:
        need = SCAN_PACKET_HEADER_SIZE + count * width
        if len(buf) < need:
            continue
        if _packet_checksum_ok(bytes(buf[:need]), count, width):
            return buf[2], _decode_scan_nodes(buf, count, width), need
    return None


class _ScanPacketReader:
    """Buffered reader for AA 55 scan packets over a ``serial.Serial``."""

    def __init__(self, ser: serial.Serial, deadline: float | None = None) -> None:
        self._ser = ser
        self._buf = bytearray()
        self._deadline = deadline

    def _ensure(self, n: int) -> None:
        while len(self._buf) < n:
            if self._deadline is not None and time.time() >= self._deadline:
                raise ConnectionError(
                    "Timed out waiting for LiDAR scan data. Check the LiDAR is powered and in scan mode."
                )
            chunk = self._ser.read(n - len(self._buf))
            if not chunk:
                if self._deadline is None:
                    raise ConnectionError(
                        "Timed out waiting for LiDAR scan data. "
                        "Check the LiDAR is powered and in scan mode."
                    )
                continue
            self._buf.extend(chunk)

    def read_packet(self) -> tuple[int, list[ScanPoint]]:
        while True:
            self._ensure(SCAN_PACKET_HEADER_SIZE)
            if bytes(self._buf[:2]) != SCAN_PACKET_HEAD:
                del self._buf[0]
                continue
            count = self._buf[3]
            parsed = None
            for width in _SCAN_NODE_WIDTHS:
                self._ensure(SCAN_PACKET_HEADER_SIZE + count * width)
                parsed = _try_parse_scan_packet(bytes(self._buf))
                if parsed is not None:
                    break
            if parsed is None:
                del self._buf[:2]  # bad checksum: resync on the next AA 55
                continue
            ct, points, consumed = parsed
            del self._buf[:consumed]
            return ct, points


# -- Port discovery --

# USB bridge chips YDLIDAR adapters ship with: Silicon Labs CP210x, WCH CH340/CH341.
_LIDAR_VIDS = {0x10C4, 0x1A86}
_LIDAR_DESC_HINTS = ("cp210", "ch340", "ch341", "silicon", "usb serial", "usb-serial", "uart")
_BLUETOOTH_HINTS = ("bthenum", "bluetooth")


def _is_bluetooth_port(p: Any) -> bool:
    blob = f"{getattr(p, 'hwid', '') or ''} {getattr(p, 'description', '') or ''}".lower()
    return any(h in blob for h in _BLUETOOTH_HINTS)


def _is_lidar_adapter(p: Any) -> bool:
    if _is_bluetooth_port(p):
        return False
    if getattr(p, "vid", None) in _LIDAR_VIDS:
        return True
    desc = (getattr(p, "description", "") or "").lower()
    return any(h in desc for h in _LIDAR_DESC_HINTS)


def list_ports() -> list[dict[str, str]]:
    """List serial ports that look like YDLIDAR devices."""
    candidates = []
    for p in serial.tools.list_ports.comports():
        if _is_lidar_adapter(p):
            candidates.append({"port": p.device, "description": p.description, "vid_pid": p.hwid})
    return candidates or [
        {"port": p.device, "description": p.description, "vid_pid": p.hwid}
        for p in serial.tools.list_ports.comports()
    ]


def candidate_ports() -> list[str]:
    """Serial ports ordered most-likely-LiDAR first; Bluetooth ports excluded.

    Used by :func:`discover_port` to survive a COM port change after the
    adapter is replugged into another USB socket.
    """
    ports = list(serial.tools.list_ports.comports())
    preferred = [p.device for p in ports if _is_lidar_adapter(p)]
    others = [p.device for p in ports if not _is_lidar_adapter(p) and not _is_bluetooth_port(p)]
    return preferred + others


def has_lidar_adapter() -> bool:
    """True when a CP210x/CH340-style USB-serial adapter is present."""
    return any(_is_lidar_adapter(p) for p in serial.tools.list_ports.comports())


def probe_port(port: str, baud: int = BAUD_X4, timeout: float = 1.0) -> dict[str, Any]:
    """Probe a serial port to see if a YDLIDAR is connected.

    Tries to get device info and health across common baud rates. Returns
    success/failure with meaningful error messages.
    """
    for test_baud in [BAUD_X4, BAUD_X2, BAUD_G4, BAUD_SERIES]:
        try:
            with serial.Serial(port, test_baud, timeout=timeout) as ser:
                ser.reset_input_buffer()
                ser.reset_output_buffer()
                try:
                    _send_cmd(ser, CMD_STOP)
                    time.sleep(0.05)
                    ser.reset_input_buffer()
                    info = _get_device_info(ser)
                    health = _get_health(ser)
                    ser.reset_input_buffer()
                    _send_cmd(ser, CMD_STOP)
                    return {
                        "success": True,
                        "port": port,
                        "baud": test_baud,
                        "device": {
                            "model": info.model,
                            "model_name": info.model_name,
                            "firmware": f"v{info.firmware_major}.{info.firmware_minor}",
                            "hardware": info.hardware,
                            "serial": info.serial,
                        },
                        "health": {
                            "status": health.status_text,
                            "error_code": health.error_code,
                        },
                    }
                except ConnectionError:
                    continue
        except serial.SerialException as e:
            return {
                "success": False,
                "port": port,
                "error": f"Cannot open port: {e}",
            }

    return {
        "success": False,
        "port": port,
        "error": "No YDLIDAR detected on this port",
        "hint": "Verify: (1) LiDAR is plugged in, (2) correct port, "
        "(3) no other process claims the serial device",
    }


def discover_port(timeout: float = 0.3) -> str | None:
    """Probe candidate serial ports for a responding YDLIDAR; return the first match.

    Auto-discovery for when ``LIDAR_PORT`` is unset or stale: a replugged USB
    adapter can come back as a different COM number. CP210x/CH340 adapter
    ports are probed first, then any other non-Bluetooth port. Returns
    ``None`` when no port answers as a YDLIDAR.
    """
    for port in candidate_ports():
        if probe_port(port, timeout=timeout).get("success"):
            return port
    return None


def connect(port: str, baud: int | None = None) -> serial.Serial:
    """Open serial connection to the LiDAR.

    If baud is None, auto-detects by trying common rates.
    """
    if baud is not None:
        ser = serial.Serial(port, baud, timeout=1)
        ser.reset_input_buffer()
        ser.reset_output_buffer()
        return ser

    for test_baud in [BAUD_X4, BAUD_X2, BAUD_G4, BAUD_SERIES]:
        try:
            ser = serial.Serial(port, test_baud, timeout=1)
        except serial.SerialException:
            continue
        try:
            ser.reset_input_buffer()
            ser.reset_output_buffer()
            _send_cmd(ser, CMD_STOP)
            time.sleep(0.1)
            ser.reset_input_buffer()
            _get_device_info(ser)
            return ser
        except (ConnectionError, serial.SerialException):
            try:
                ser.close()
            except serial.SerialException:
                pass
            continue

    raise ConnectionError(
        f"Could not connect to YDLIDAR on {port} at any baud rate "
        f"(tried {BAUD_X2}, {BAUD_X4}, {BAUD_G4}, {BAUD_SERIES})"
    )


def _get_device_info(ser: serial.Serial) -> LidarDeviceInfo:
    _send_cmd(ser, CMD_DEVICE_INFO)
    length, resp_type, _ = _read_descriptor(ser)
    if resp_type != RESP_TYPE_DEVICE_INFO:
        raise ConnectionError(f"Expected device info response (0x04), got 0x{resp_type:02x}")
    if length < 5:
        raise ConnectionError(f"Device info too short: {length} bytes")
    data = _read_response_data(ser, length)

    model = data[0]
    firmware_raw = struct.unpack("<H", data[1:3])[0]
    hardware = data[3]
    serial_bytes = data[4:20].split(b"\x00", 1)[0]
    if serial_bytes and all(32 <= b < 127 for b in serial_bytes):
        serial_str = serial_bytes.decode("ascii")
    else:
        serial_str = data[4:20].rstrip(b"\x00").hex()

    return LidarDeviceInfo(
        model=model,
        firmware_minor=firmware_raw & 0xFF,
        firmware_major=(firmware_raw >> 8) & 0xFF,
        hardware=hardware,
        serial=serial_str,
    )


def _get_health(ser: serial.Serial) -> LidarHealth:
    _send_cmd(ser, CMD_HEALTH)
    length, resp_type, _ = _read_descriptor(ser)
    if resp_type != RESP_TYPE_HEALTH:
        raise ConnectionError(f"Expected health response (0x06), got 0x{resp_type:02x}")
    data = _read_response_data(ser, length)
    status = data[0] if len(data) > 0 else 2
    error_code = struct.unpack("<H", data[1:3])[0] if len(data) >= 3 else 0
    return LidarHealth(status, error_code)


def scan_once(ser: serial.Serial, timeout_s: float = 2.0) -> ScanResult:
    """Perform a single 360-degree scan and return all points.

    Sends a scan command and reads AA 55 packets until a full rotation is
    captured (next ring-start packet), bounded by ``timeout_s``.
    """
    ser.timeout = max(0.1, timeout_s / 10)

    _send_cmd(ser, CMD_STOP)
    time.sleep(0.05)
    ser.reset_input_buffer()

    _send_cmd(ser, CMD_SCAN)
    length, resp_type, _ = _read_descriptor(ser)
    if resp_type != RESP_TYPE_SCAN:
        raise ConnectionError(f"Expected scan response (0x81), got 0x{resp_type:02x}")

    start_time = time.time()
    deadline = start_time + timeout_s
    reader = _ScanPacketReader(ser, deadline=deadline)
    points: list[ScanPoint] = []
    lap_started = False

    try:
        while time.time() < deadline:
            ct, packet_points = reader.read_packet()
            if ct & 1:  # ring-start packet: first packet of a lap
                if lap_started:
                    break

                lap_started = True
            points.extend(packet_points)
    except ConnectionError:
        if not points:
            raise

    duration = (time.time() - start_time) * 1000
    return ScanResult(points=points, point_count=len(points), duration_ms=duration)


# Per-stream packet readers and buffered points (keyed by id(serial)).
_stream_readers: dict[int, _ScanPacketReader] = {}
_stream_pending: dict[int, deque[ScanPoint]] = {}


def stream_start(ser: serial.Serial) -> None:
    """Start continuous scan streaming."""
    _send_cmd(ser, CMD_STOP)
    time.sleep(0.05)
    ser.reset_input_buffer()
    _send_cmd(ser, CMD_SCAN)
    length, resp_type, _ = _read_descriptor(ser)
    if resp_type != RESP_TYPE_SCAN:
        raise ConnectionError(f"Expected scan response (0x81), got 0x{resp_type:02x}")
    _stream_readers[id(ser)] = _ScanPacketReader(ser)
    _stream_pending[id(ser)] = deque()


def stream_read_point(ser: serial.Serial) -> ScanPoint | None:
    """Read a single scan point from an active stream."""
    pending = _stream_pending.get(id(ser))
    if pending is None:
        raise ConnectionError("Stream not started: call stream_start() first")
    while not pending:
        _, points = _stream_readers[id(ser)].read_packet()
        pending.extend(points)
    return pending.popleft()


def stream_stop(ser: serial.Serial) -> None:
    """Stop scan streaming."""
    _stream_readers.pop(id(ser), None)
    _stream_pending.pop(id(ser), None)
    _send_cmd(ser, CMD_STOP)
