"""Streaming/session helpers tests: frame encoding, session store, export."""

import json
import threading
import time

import pytest

from lidar_mcp import streaming
from lidar_mcp.ydlidar_driver import ScanPoint


@pytest.fixture(autouse=True)
def _data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("LIDAR_DATA_DIR", str(tmp_path))
    return tmp_path


def _pts():
    return [
        ScanPoint(quality=80, angle_deg=0.0, distance_mm=1000.0, is_sync=True, is_valid=True),
        ScanPoint(quality=0, angle_deg=1.0, distance_mm=0.0, is_sync=False, is_valid=False),
        ScanPoint(quality=70, angle_deg=90.0, distance_mm=2000.0, is_sync=False, is_valid=True),
    ]


def test_encode_frame_shape_and_counts():
    frame = streaming.encode_frame(3, 1234.5, 240.0, _pts())
    assert frame["seq"] == 3
    assert frame["rpm"] == 240.0
    assert frame["point_count"] == 3
    assert frame["valid_count"] == 2
    assert frame["points"][0] == {
        "angle_deg": 0.0,
        "distance_mm": 1000.0,
        "quality": 80,
        "is_valid": True,
        "is_sync": True,
    }


def test_compact_line_roundtrip():
    line = streaming._frame_line(7, 99.0, 300.0, _pts())
    raw = json.loads(line)
    assert raw["points"][0] == [0.0, 1000.0, 80, 1, 1]
    frame = streaming._expand_line(raw)
    assert frame["point_count"] == 3
    assert frame["valid_count"] == 2
    assert frame["points"][1]["is_valid"] is False


def test_session_id_validation():
    assert streaming._valid_session_id("sess-20261216-120000")
    assert not streaming._valid_session_id("../evil")
    assert not streaming._valid_session_id("a/b")
    assert not streaming._valid_session_id("")


def _write_session(session_id: str = "sess-20261216-120000"):
    d = streaming.sessions_dir()
    lines = [
        streaming._frame_line(1, 1000.0, 240.0, _pts()),
        streaming._frame_line(2, 1250.0, 240.0, _pts()),
    ]
    (d / f"{session_id}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    meta = {
        "session_id": session_id,
        "saved_at": "2026-12-16T12:00:00+00:00",
        "note": "demo",
        "port": "COM9",
        "duration_ms": 250.0,
        "frames": 2,
        "points": 6,
        "valid_points": 4,
        "avg_rpm": 240.0,
        "file": f"{session_id}.jsonl",
    }
    (d / f"{session_id}.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return session_id


def test_list_and_load_session():
    sid = _write_session()
    listed = streaming.list_sessions()
    assert [s["session_id"] for s in listed] == [sid]
    assert listed[0]["note"] == "demo"

    doc = streaming.load_session(sid)
    assert doc["frames"] == 2
    assert len(doc["frames_data"]) == 2
    assert doc["frames_data"][1]["seq"] == 2
    assert doc["frames_data"][0]["valid_count"] == 2


def test_export_session_formats():
    sid = _write_session()

    text, mime = streaming.export_session(sid, "json")
    assert mime == "application/json"
    payload = json.loads(text)
    assert payload["meta"]["session_id"] == sid
    assert len(payload["frames"]) == 2

    csv_text, mime = streaming.export_session(sid, "csv")
    assert mime == "text/csv"
    lines = csv_text.strip().splitlines()
    assert lines[0] == "frame,ts,rpm,angle_deg,distance_mm,quality,is_valid"
    assert len(lines) == 1 + 6

    pcd_text, mime = streaming.export_session(sid, "pcd")
    assert mime == "text/plain"
    assert "POINTS 4" in pcd_text
    assert "DATA ascii" in pcd_text

    with pytest.raises(ValueError):
        streaming.export_session(sid, "xml")


def test_unknown_session_errors():
    with pytest.raises(ValueError):
        streaming.load_session("sess-nope")
    with pytest.raises(ValueError):
        streaming.load_session("../escape")


def test_streamer_rejects_empty_port_and_noop_stop():
    assert streaming.STREAMER.start_recording("", 1.0, "t")["success"] is False
    assert streaming.STREAMER.stop_recording()["success"] is False


def test_live_streamer_emit_fanout_and_recording():
    d = streaming.sessions_dir()
    path = d / "sess-r.jsonl"
    handle = path.open("w", encoding="utf-8")
    s = streaming.LiveStreamer()
    s.subscribe()
    assert s.latest_frame_after(-1) is None
    s._emit(_pts(), ct=0x51)
    frame = s.latest_frame_after(-1)
    assert frame is not None
    assert frame["seq"] == 1
    assert frame["rpm"] == 240.0
    assert frame["valid_count"] == 2
    assert s.latest_frame_after(1) is None
    s.unsubscribe()
    assert s.subscribers == 0

    s._rec = {
        "id": "sess-r",
        "note": "n",
        "port": "COM9",
        "path": path,
        "handle": handle,
        "started": time.time(),
        "duration_s": 0.0,
        "frames": 0,
        "points": 0,
        "valid_points": 0,
        "rpm_sum": 0.0,
        "done": threading.Event(),
    }
    s._emit(_pts(), 0x51)
    s._emit(_pts(), 0x51)
    rec = s._rec
    assert rec["frames"] == 2
    assert rec["points"] == 6
    assert rec["valid_points"] == 4
    handle.close()
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["rpm"] == 240.0


def test_finalize_recording_writes_meta():
    d = streaming.sessions_dir()
    path = d / "sess-x.jsonl"
    handle = path.open("w", encoding="utf-8")
    rec = {
        "id": "sess-x",
        "note": "n",
        "port": "COM9",
        "path": path,
        "handle": handle,
        "started": time.time() - 1.0,
        "duration_s": 0.0,
        "frames": 2,
        "points": 6,
        "valid_points": 4,
        "rpm_sum": 480.0,
        "done": threading.Event(),
    }
    out = streaming._finalize_recording(rec)
    assert out["success"] is True
    assert out["data"]["frames"] == 2
    assert out["data"]["avg_rpm"] == 240.0
    assert rec["done"].is_set()
    assert streaming._read_meta("sess-x")["note"] == "n"
