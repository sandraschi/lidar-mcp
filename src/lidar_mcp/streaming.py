"""Live LiDAR streaming, session recording, and session export.

The Tmini Plus (and any YDLIDAR following the SDK protocol) streams ANSI
``AA 55`` packets continuously once scanning starts. This module assembles
those packets into one frame per 360-degree rotation and fans the frames out
to SSE subscribers (web console Scope page) and, optionally, to a session
recorder writing ``data/sessions/<id>.jsonl`` plus a ``.meta.json``.
"""

from __future__ import annotations

import csv
import datetime
import io
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

from lidar_mcp import ydlidar_driver as drv

logger = logging.getLogger(__name__)

# Frame delivery stops after this many seconds with no SSE subscriber and no
# active recording, so the motor is not left spinning forever.
IDLE_STOP_SECONDS = 5.0
SESSION_ID_RE = None  # compiled lazily in _valid_session_id


def data_dir() -> Path:
    """Base data directory (LIDAR_DATA_DIR override, frozen LOCALAPPDATA, or repo data/)."""
    override = os.environ.get("LIDAR_DATA_DIR", "")
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        return Path(base) / "lidar-mcp" / "data"
    return Path(__file__).resolve().parents[2] / "data"


def sessions_dir() -> Path:
    path = data_dir() / "sessions"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _valid_session_id(session_id: str) -> bool:
    import re

    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", session_id or ""))


# -- frame encoding ---------------------------------------------------------


def point_to_dict(p: drv.ScanPoint) -> dict[str, Any]:
    return {
        "angle_deg": round(p.angle_deg, 2),
        "distance_mm": round(p.distance_mm, 1),
        "quality": p.quality,
        "is_valid": p.is_valid,
        "is_sync": p.is_sync,
    }


def _compact_point(p: drv.ScanPoint) -> list[Any]:
    return [
        round(p.angle_deg, 2),
        round(p.distance_mm, 1),
        p.quality,
        1 if p.is_valid else 0,
        1 if p.is_sync else 0,
    ]


def encode_frame(seq: int, ts: float, rpm: float, points: list[drv.ScanPoint]) -> dict[str, Any]:
    """SSE / API frame shape: named point dicts for the web console."""
    valid = [p for p in points if p.is_valid]
    return {
        "seq": seq,
        "ts": ts,
        "rpm": round(rpm, 1),
        "point_count": len(points),
        "valid_count": len(valid),
        "points": [point_to_dict(p) for p in points],
    }


def _frame_line(seq: int, ts: float, rpm: float, points: list[drv.ScanPoint]) -> str:
    return json.dumps(
        {
            "seq": seq,
            "ts": ts,
            "rpm": round(rpm, 1),
            "points": [_compact_point(p) for p in points],
        },
        separators=(",", ":"),
    )


def _expand_line(raw: dict[str, Any]) -> dict[str, Any]:
    pts = []
    for row in raw.get("points", []):
        if isinstance(row, dict):
            pts.append(row)
            continue
        angle, dist, qual, valid, sync = (row + [0, 0, 0, 0, 0])[:5]
        pts.append(
            {
                "angle_deg": angle,
                "distance_mm": dist,
                "quality": qual,
                "is_valid": bool(valid),
                "is_sync": bool(sync),
            }
        )
    return {
        "seq": raw.get("seq", 0),
        "ts": raw.get("ts", 0.0),
        "rpm": raw.get("rpm", 0.0),
        "point_count": len(pts),
        "valid_count": sum(1 for p in pts if p["is_valid"]),
        "points": pts,
    }


# -- live streamer ----------------------------------------------------------


class LiveStreamer:
    """Owns one continuous scan connection and fans rotation frames out."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._port = ""
        self.subscribers = 0
        self.error = ""
        self._seq = 0
        self._latest: dict[str, Any] | None = None
        self._last_sub_t = time.time()
        self._rec: dict[str, Any] | None = None
        self._last_activity = time.time()

    # -- subscribers --
    def subscribe(self) -> None:
        with self._lock:
            self.subscribers += 1
            self._last_sub_t = time.time()

    def unsubscribe(self) -> None:
        with self._lock:
            self.subscribers = max(0, self.subscribers - 1)
            self._last_sub_t = time.time()

    def latest_frame_after(self, seq: int) -> dict[str, Any] | None:
        with self._lock:
            if self._latest is not None and self._latest["seq"] > seq:
                return self._latest
            return None

    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def ensure_started(self, port: str) -> str | None:
        """Start the streamer thread if needed. Returns an error string or None."""
        with self._lock:
            if self.is_running():
                if self._port != port:
                    return f"stream already running on {self._port}"
                return None
            self._port = port
            self.error = ""
            self._stop.clear()
            self._latest = None
            self._seq = 0
            self._last_activity = time.time()
            self._thread = threading.Thread(
                target=self._run, args=(port,), name="lidar-live-stream", daemon=True
            )
            self._thread.start()
            return None

    def stop(self) -> None:
        with self._lock:
            self._stop.set()
            self._rec = None
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3)

    def pause_for_capture(self) -> None:
        """Release the serial port so a one-shot capture can open it.

        SSE subscribers receive an error event and their EventSource reconnects,
        which restarts the stream after the capture finishes.
        """
        with self._lock:
            if not self.is_running():
                return
            self.error = "live stream paused for a capture"
            self._stop.set()
            self._rec = None
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3)

    # -- recording --
    def recording_active(self) -> bool:
        with self._lock:
            return self._rec is not None

    def start_recording(self, port: str, duration_s: float = 0.0, note: str = "") -> dict[str, Any]:
        with self._lock:
            if self._rec is not None:
                return {"success": False, "message": "recording already in progress", "data": {}}
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            session_id = f"sess-{stamp}"
            suffix = 1
            while (sessions_dir() / f"{session_id}.jsonl").exists():
                suffix += 1
                session_id = f"sess-{stamp}-{suffix}"
            if not port:
                return {"success": False, "message": "no LiDAR port resolved", "data": {}}
            err = self.ensure_started(port)
            if err:
                return {"success": False, "message": err, "data": {}}
            path = sessions_dir() / f"{session_id}.jsonl"
            handle = path.open("w", encoding="utf-8", newline="\n")
            self._rec = {
                "id": session_id,
                "note": note,
                "port": port,
                "path": path,
                "handle": handle,
                "started": time.time(),
                "duration_s": max(0.0, float(duration_s or 0.0)),
                "frames": 0,
                "points": 0,
                "valid_points": 0,
                "rpm_sum": 0.0,
                "done": threading.Event(),
            }
            return {
                "success": True,
                "message": f"Recording {session_id}",
                "data": {"session_id": session_id, "duration_s": duration_s, "note": note},
            }

    def stop_recording(self) -> dict[str, Any]:
        with self._lock:
            rec = self._rec
            if rec is None:
                return {"success": False, "message": "no recording in progress", "data": {}}
            self._rec = None
        return _finalize_recording(rec)

    def record_blocking(self, port: str, duration_s: float, note: str = "") -> dict[str, Any]:
        """Record for ``duration_s`` seconds and return the finished session meta."""
        started = self.start_recording(port, duration_s=duration_s, note=note)
        if not started["success"]:
            return started
        with self._lock:
            rec = self._rec
        if rec is None:
            return {"success": False, "message": "recording ended before it started", "data": {}}
        rec["done"].wait(timeout=max(1.0, float(duration_s)) + 10.0)
        if self.recording_active():
            return self.stop_recording()
        meta = _read_meta(rec["id"])
        return {
            "success": True,
            "message": f"Recorded {meta.get('frames', 0)} frames over {meta.get('duration_ms', 0):.0f} ms",
            "data": meta,
        }

    # -- thread --
    def _emit(self, points: list[drv.ScanPoint], ct: int) -> None:
        freq_hz = (ct >> 1) / 10.0
        rpm = freq_hz * 60.0
        now = time.time()
        valid = sum(1 for p in points if p.is_valid)
        with self._lock:
            self._seq += 1
            seq = self._seq
            self._latest = encode_frame(seq, now, rpm, points)
            self._last_activity = now
            rec = self._rec
            if rec is not None:
                try:
                    rec["handle"].write(_frame_line(seq, now, rpm, points) + "\n")
                    rec["handle"].flush()
                except OSError as exc:  # disk full / handle closed
                    logger.warning("session write failed: %s", exc)
                    rec["error"] = str(exc)
                rec["frames"] += 1
                rec["points"] += len(points)
                rec["valid_points"] += valid
                rec["rpm_sum"] += rpm
                if rec["duration_s"] and now - rec["started"] >= rec["duration_s"]:
                    self._rec = None
                    threading.Thread(target=_finalize_recording, args=(rec,), daemon=True).start()

    def _run(self, port: str) -> None:
        ser = None
        try:
            ser = drv.connect(port)
            ser.timeout = 0.5
            drv.stream_start(ser)
            reader = drv._ScanPacketReader(ser)
            lap: list[drv.ScanPoint] = []
            lap_ct = 0
            lap_open = False
            while not self._stop.is_set():
                try:
                    ct, pts = reader.read_packet()
                except ConnectionError:
                    if self._stop.is_set():
                        break
                    with self._lock:
                        idle = (
                            self.subscribers == 0
                            and self._rec is None
                            and time.time() - self._last_activity > IDLE_STOP_SECONDS
                        )
                    if idle:
                        break
                    # short gap (motor settling) - keep waiting until stop/idle
                    with self._lock:
                        no_consumer = self.subscribers == 0 and self._rec is None
                    if no_consumer and time.time() - self._last_sub_t > IDLE_STOP_SECONDS:
                        break
                    continue
                if ct & 1:
                    if lap_open and lap:
                        self._emit(lap, lap_ct)
                        lap = []
                    lap_open = True
                    lap_ct = ct  # scan frequency lives in the ring-start packet's CT
                lap.extend(pts)
                with self._lock:
                    if (
                        self.subscribers == 0
                        and self._rec is None
                        and time.time() - self._last_sub_t > IDLE_STOP_SECONDS
                    ):
                        break
        except Exception as exc:  # serial open failure, protocol error
            self.error = str(exc)
            logger.warning("live stream stopped: %s", exc)
        finally:
            try:
                if ser is not None:
                    drv.stream_stop(ser)
                    ser.close()
            except Exception:
                pass
            with self._lock:
                rec = self._rec
                self._rec = None
                self._thread = None
            if rec is not None:
                _finalize_recording(rec)


def _finalize_recording(rec: dict[str, Any]) -> dict[str, Any]:
    try:
        rec["handle"].close()
    except Exception:
        pass
    elapsed_ms = (time.time() - rec["started"]) * 1000.0
    frames = rec.get("frames", 0)
    meta = {
        "session_id": rec["id"],
        "saved_at": datetime.datetime.now(datetime.UTC).isoformat(),
        "note": rec.get("note", ""),
        "port": rec.get("port", ""),
        "duration_ms": round(elapsed_ms, 1),
        "frames": frames,
        "points": rec.get("points", 0),
        "valid_points": rec.get("valid_points", 0),
        "avg_rpm": round(rec["rpm_sum"] / frames, 1) if frames else 0.0,
        "file": rec["path"].name,
    }
    if rec.get("error"):
        meta["error"] = rec["error"]
    try:
        (sessions_dir() / f"{rec['id']}.meta.json").write_text(
            json.dumps(meta, indent=2), encoding="utf-8"
        )
    except OSError as exc:
        logger.warning("could not write session meta: %s", exc)
    rec["done"].set()
    return {"success": True, "message": f"Saved {rec['id']}", "data": meta}


STREAMER = LiveStreamer()


# -- session store ----------------------------------------------------------


def _read_meta(session_id: str) -> dict[str, Any]:
    if not _valid_session_id(session_id):
        raise ValueError(f"Invalid session id: {session_id!r}")
    path = sessions_dir() / f"{session_id}.meta.json"
    if not path.exists():
        raise ValueError(f"Unknown session id: {session_id!r}")
    return json.loads(path.read_text(encoding="utf-8"))


def list_sessions() -> list[dict[str, Any]]:
    out = []
    for path in sorted(sessions_dir().glob("*.meta.json"), reverse=True):
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
            out.append(meta)
        except (OSError, ValueError):
            continue
    return out


def load_session(session_id: str) -> dict[str, Any]:
    meta = _read_meta(session_id)
    frames: list[dict[str, Any]] = []
    data_path = sessions_dir() / f"{session_id}.jsonl"
    if data_path.exists():
        for line in data_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                frames.append(_expand_line(json.loads(line)))
            except ValueError:
                continue
    meta["frames_data"] = frames
    return meta


def export_session(session_id: str, fmt: str) -> tuple[str, str]:
    """Return (text_body, mime_type) for csv / json / pcd export."""
    meta = _read_meta(session_id)
    frames = load_session(session_id)["frames_data"]
    fmt = (fmt or "json").lower()
    if fmt == "json":
        return json.dumps(
            {"meta": {k: v for k, v in meta.items() if k != "frames_data"}, "frames": frames}
        ), "application/json"
    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["frame", "ts", "rpm", "angle_deg", "distance_mm", "quality", "is_valid"])
        for frame in frames:
            for p in frame["points"]:
                writer.writerow(
                    [
                        frame["seq"],
                        frame["ts"],
                        frame["rpm"],
                        p["angle_deg"],
                        p["distance_mm"],
                        p["quality"],
                        int(bool(p["is_valid"])),
                    ]
                )
        return buf.getvalue(), "text/csv"
    if fmt == "pcd":
        buf = io.StringIO()
        rows = [p for frame in frames for p in frame["points"] if p["is_valid"]]
        buf.write("VERSION .7\nFIELDS x y z\nSIZE 4 4 4\nTYPE F F F\nCOUNT 1 1 1\n")
        buf.write(
            f"WIDTH {len(rows)}\nHEIGHT 1\nVIEWPOINT 0 0 0 1 0 0 0\nPOINTS {len(rows)}\nDATA ascii\n"
        )
        import math

        for p in rows:
            rad = math.radians(p["angle_deg"])
            d = p["distance_mm"] / 1000.0
            buf.write(f"{d * math.sin(rad):.4f} {d * math.cos(rad):.4f} 0.0000\n")
        return buf.getvalue(), "text/plain"
    raise ValueError(f"Unknown export format: {fmt!r}. Use csv, json or pcd.")
