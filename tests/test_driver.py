"""Driver unit tests — pure protocol logic, hardware fully mocked."""

import struct

import pytest
import serial

from lidar_mcp import ydlidar_driver as drv


def test_crc16_modbus_check_value():
    # Standard Modbus check: CRC16 of b"123456789" is 0xBB3D.
    assert drv._crc16(b"123456789") == 0xBB3D
    assert drv._crc16(b"") == 0x0000


def test_model_names():
    assert drv.LidarDeviceInfo(model=2).model_name == "T1"
    assert drv.LidarDeviceInfo(model=6).model_name == "X4"
    assert drv.LidarDeviceInfo(model=5).model_name == "G4"
    assert drv.LidarDeviceInfo(model=151).model_name == "TminiPlus"
    assert drv.LidarDeviceInfo(model=99).model_name == "Unknown(99)"


def test_health_text():
    assert drv.LidarHealth(status=0).status_text == "good"
    assert drv.LidarHealth(status=1).status_text == "warning"
    assert drv.LidarHealth(status=2).status_text == "error"
    assert drv.LidarHealth(status=9).status_text == "unknown"


class _FakePort:
    def __init__(self, device, description, hwid=""):
        self.device = device
        self.description = description
        self.hwid = hwid


def test_list_ports_prefers_lidar_candidates(monkeypatch):
    ports = [
        _FakePort("COM1", "Communications Port"),
        _FakePort("COM3", "Silicon Labs CP210x USB to UART Bridge"),
    ]
    monkeypatch.setattr(drv.serial.tools.list_ports, "comports", lambda: ports)
    found = drv.list_ports()
    assert [p["port"] for p in found] == ["COM3"]


def test_list_ports_falls_back_to_all(monkeypatch):
    ports = [_FakePort("COM1", "Communications Port")]
    monkeypatch.setattr(drv.serial.tools.list_ports, "comports", lambda: ports)
    assert [p["port"] for p in drv.list_ports()] == ["COM1"]


def test_candidate_ports_prefers_adapter_and_skips_bluetooth(monkeypatch):
    ports = [
        _FakePort("COM3", "Standard Serial over Bluetooth link", "BTHENUM\\{00001101}"),
        _FakePort("COM1", "Communications Port"),
        _FakePort("COM9", "Silicon Labs CP210x USB to UART Bridge"),
    ]
    monkeypatch.setattr(drv.serial.tools.list_ports, "comports", lambda: ports)
    assert drv.candidate_ports() == ["COM9", "COM1"]
    assert drv.has_lidar_adapter() is True


def test_candidate_ports_empty_without_adapters(monkeypatch):
    ports = [_FakePort("COM3", "Standard Serial over Bluetooth link", "BTHENUM\\{00001101}")]
    monkeypatch.setattr(drv.serial.tools.list_ports, "comports", lambda: ports)
    assert drv.candidate_ports() == []
    assert drv.has_lidar_adapter() is False


def test_discover_port_probes_until_one_answers(monkeypatch):
    calls = []

    def _fake_probe(port, baud=drv.BAUD_X4, timeout=1.0):
        calls.append(port)
        return {"success": port == "COM12"}

    monkeypatch.setattr(drv, "candidate_ports", lambda: ["COM9", "COM12"])
    monkeypatch.setattr(drv, "probe_port", _fake_probe)
    assert drv.discover_port() == "COM12"
    assert calls == ["COM9", "COM12"]


def test_discover_port_returns_none_when_silent(monkeypatch):
    monkeypatch.setattr(drv, "candidate_ports", lambda: ["COM9"])
    monkeypatch.setattr(drv, "probe_port", lambda port, **k: {"success": False})
    assert drv.discover_port() is None


class _RaisingSerial:
    def __init__(self, *args, **kwargs):
        raise serial.SerialException("port busy")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_probe_port_reports_unopenable(monkeypatch):
    monkeypatch.setattr(drv.serial, "Serial", _RaisingSerial)
    result = drv.probe_port("COM9")
    assert result["success"] is False
    assert "Cannot open port" in result["error"]


def test_connect_raises_after_all_bauds_fail(monkeypatch):
    monkeypatch.setattr(drv.serial, "Serial", _RaisingSerial)
    with pytest.raises(ConnectionError, match="Could not connect"):
        drv.connect("COM9")


class _CannedSerial:
    """Feeds a canned byte stream; records writes."""

    def __init__(self, stream: bytes):
        self._stream = stream
        self.written = b""
        self.timeout = 1

    def write(self, data: bytes) -> int:
        self.written += data
        return len(data)

    def read(self, n: int) -> bytes:
        chunk, self._stream = self._stream[:n], self._stream[n:]
        return chunk

    def reset_input_buffer(self):
        pass

    def reset_output_buffer(self):
        pass

    def close(self):
        pass


def _descriptor(resp_type: int, size: int = 5, subtype: int = 1) -> bytes:
    """7-byte A5 5A answer header: size:30 + subtype:2 LE, then type."""
    word = (size & 0x3FFFFFFF) | ((subtype & 0x3) << 30)
    return b"\xa5\x5a" + struct.pack("<I", word) + bytes([resp_type])


def _scan_packet(
    ct: int, nodes: list[tuple[int, float]], sa: float = 0.0, ea: float = 10.0
) -> bytes:
    """Build one AA 55 scan packet (intensity nodes: qual + dist) with XOR checksum."""
    count = len(nodes)
    fsa = int(sa * 64) << 1
    lsa = int(ea * 64) << 1
    head8 = b"\xaa\x55" + bytes([ct, count]) + struct.pack("<HH", fsa, lsa)
    body = bytearray()
    ccs = 0
    for i in range(0, 8, 2):
        ccs ^= head8[i] | (head8[i + 1] << 8)
    for qual, dist_mm in nodes:
        d = int(dist_mm * 4) & 0xFFFC
        body.append(qual & 0xFF)
        body += struct.pack("<H", d)
        ccs ^= qual & 0xFF
        ccs ^= d
    return head8 + struct.pack("<H", ccs) + bytes(body)


def test_read_descriptor_matches_sdk_header_layout():
    raw = _descriptor(drv.RESP_TYPE_SCAN, size=5, subtype=1)
    length, resp_type, subtype = drv._read_descriptor(_CannedSerial(raw))
    assert (length, resp_type, subtype) == (5, drv.RESP_TYPE_SCAN, 1)


def test_scan_once_parses_rotation():
    stream = (
        _descriptor(drv.RESP_TYPE_SCAN)
        + _scan_packet(ct=1, nodes=[(90, 450.0)], sa=0.0, ea=0.0)  # lap start
        + _scan_packet(ct=0, nodes=[(85, 1230.0), (0, 0.0)], sa=1.0, ea=2.0)
        + _scan_packet(ct=1, nodes=[(88, 900.0)], sa=3.0, ea=3.0)  # next lap start
    )
    ser = _CannedSerial(stream)
    result = drv.scan_once(ser, timeout_s=2.0)
    assert result.point_count == 3
    assert ser.written.startswith(bytes([0xA5, drv.CMD_STOP]))
    first, second, third = result.points
    assert first.is_sync and first.is_valid
    assert first.angle_deg == pytest.approx(0.0)
    assert first.distance_mm == pytest.approx(450.0)
    assert second.angle_deg == pytest.approx(1.0)
    assert second.distance_mm == pytest.approx(1230.0)
    assert not third.is_valid  # quality 0 with zero distance
    assert result.duration_ms >= 0


def test_scan_packet_checksum_rejects_corruption():
    pkt = _scan_packet(ct=0, nodes=[(85, 1230.0)], sa=1.0, ea=1.0)
    corrupted = bytearray(pkt)
    corrupted[-1] ^= 0xFF
    assert drv._try_parse_scan_packet(bytes(corrupted)) is None


def test_scan_packet_plain_nodes_autodetect():
    count = 2
    head8 = b"\xaa\x55" + bytes([0, count]) + struct.pack("<HH", 0, 64)
    body = struct.pack("<H", 400) + struct.pack("<H", 800)
    ccs = 0
    for i in range(0, 8, 2):
        ccs ^= head8[i] | (head8[i + 1] << 8)
    ccs ^= 400 ^ 800
    pkt = head8 + struct.pack("<H", ccs) + body
    parsed = drv._try_parse_scan_packet(pkt)
    assert parsed is not None
    _, points, consumed = parsed
    assert consumed == 10 + count * 2
    assert points[0].distance_mm == pytest.approx(100.0)
    assert points[1].distance_mm == pytest.approx(200.0)


def test_scan_once_rejects_wrong_response():
    ser = _CannedSerial(_descriptor(drv.RESP_TYPE_HEALTH, size=3))
    with pytest.raises(ConnectionError, match="Expected scan response"):
        drv.scan_once(ser, timeout_s=1.0)


def test_stream_stop_sends_stop():
    ser = _CannedSerial(b"")
    drv.stream_stop(ser)
    assert ser.written == bytes([0xA5, drv.CMD_STOP])
