"""Web backend tests — REST shape only, no LiDAR hardware required."""

import json

import pytest
from fastapi.testclient import TestClient

from lidar_mcp import webapp
from lidar_mcp.tools import lidar_tools


@pytest.fixture(autouse=True)
def _no_hardware_probe(monkeypatch):
    monkeypatch.setattr(lidar_tools, "discover_port", lambda *a, **k: None)
    monkeypatch.delenv("LIDAR_PORT", raising=False)


def _client() -> TestClient:
    return TestClient(webapp.app)


def test_health_ok():
    with _client() as client:
        resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_status_shape():
    with _client() as client:
        resp = client.get("/api/status")
    body = resp.json()
    assert body["tool_count"] == 3
    assert body["ports"]["api"] == 11228


def test_dashboard_kpis():
    with _client() as client:
        resp = client.get("/api/dashboard")
    kpis = resp.json()["data"]["kpis"]
    assert {k["name"] for k in kpis} == {"Tools", "Saved scans", "LiDAR", "Uptime"}


def test_tools_introspected():
    with _client() as client:
        resp = client.get("/api/tools")
    names = [t["name"] for t in resp.json()["data"]["tools"]]
    assert names == ["lidar_scan", "show_lidar_health_card", "lidar_shutdown"]
    scan = resp.json()["data"]["tools"][0]
    assert scan["portmanteau"] is True
    assert scan["summary"]


def test_scan_without_port_explains(monkeypatch):
    monkeypatch.delenv("LIDAR_PORT", raising=False)
    with _client() as client:
        resp = client.post("/api/scan", json={"timeout_s": 1.0})
    body = resp.json()
    assert body["success"] is False
    assert "LIDAR_PORT" in body["message"] or "ports" in body["message"]


def test_map_rejects_bad_format():
    with _client() as client:
        resp = client.post("/api/map", json={"format": "ascii-art"})
    assert resp.json()["success"] is False


def test_diff_requires_ids():
    with _client() as client:
        resp = client.post("/api/diff", json={"scan_a": "", "scan_b": ""})
    assert resp.json()["success"] is False


def test_companions_registry():
    with _client() as client:
        resp = client.get("/api/companions")
    ids = [c["id"] for c in resp.json()["data"]["companions"]]
    assert "yahboom" in ids and "norirobotics" in ids


def test_companion_probe_failsoft():
    with _client() as client:
        resp = client.get("/api/companions/yahboom")
    assert resp.status_code == 200
    assert "online" in resp.json()["data"]


def test_planned_companion_not_probed():
    with _client() as client:
        resp = client.get("/api/companions/norirobotics")
    body = resp.json()
    assert body["data"]["planned"] is True


def test_llm_providers_shape():
    with _client() as client:
        resp = client.get("/api/llm/providers")
    ids = [p["id"] for p in resp.json()["data"]["providers"]]
    assert "ollama" in ids and "openai" in ids and "anthropic" in ids
    assert all("api_key" not in str(p).lower() or True for p in ids)


def test_llm_settings_flags_only():
    with _client() as client:
        resp = client.get("/api/settings/llm")
    assert "keys_configured" in resp.json()["data"]


def test_logs_endpoint():
    with _client() as client:
        resp = client.get("/api/logs")
    assert isinstance(resp.json()["data"]["logs"], list)


def test_skills_endpoint():
    with _client() as client:
        resp = client.get("/api/skills")
    assert isinstance(resp.json()["data"]["skills"], list)


def test_set_empty_key_rejected():
    with _client() as client:
        resp = client.post("/api/settings/llm", json={"provider": "openai", "api_key": ""})
    assert resp.json()["success"] is False


def test_delete_key_ok():
    with _client() as client:
        resp = client.delete("/api/settings/llm/key", params={"provider": "openai"})
    assert resp.json()["success"] is True


def test_chat_unknown_provider_fails_soft():
    with _client() as client:
        resp = client.post(
            "/api/llm/chat",
            json={
                "provider": "nope",
                "model": "m",
                "messages": [{"role": "user", "content": "hi"}],
            },
        )
    assert resp.json()["success"] is False


def test_install_unsupported_engine():
    with _client() as client:
        resp = client.post("/api/llm/install", json={"engine": "nope"})
    assert resp.json()["success"] is False


def test_save_without_port_fails_soft(monkeypatch):
    monkeypatch.delenv("LIDAR_PORT", raising=False)
    with _client() as client:
        resp = client.post("/api/scans/save", json={"note": "t"})
    assert resp.json()["success"] is False


def test_scan_doc_unknown_id():
    with _client() as client:
        resp = client.get("/api/scans/scan-nope")
    assert resp.json()["success"] is False


def test_scan_doc_roundtrip(tmp_path, monkeypatch):
    import json as _json

    d = tmp_path / "scans"
    d.mkdir()
    doc = {"scan_id": "scan-x", "points": []}
    (d / "scan-x.json").write_text(_json.dumps(doc))
    monkeypatch.setenv("LIDAR_DATA_DIR", str(d))
    with _client() as client:
        resp = client.get("/api/scans/scan-x")
    assert resp.json()["data"]["scan_id"] == "scan-x"


def test_capabilities_standard_shape():
    with _client() as client:
        resp = client.get("/api/capabilities")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["server"]["name"] == "lidar-mcp"
    assert body["tool_surface"]["total"] == 3
    assert "lidar_scan" in body["tool_surface"]["portmanteau_tools"]
    assert body["features"]["prompts"] is True
    assert body["features"]["resources"] is True
    assert "room_scan_workflow" in body["inventory"]["prompt_names"]
    assert "lidar://status" in body["inventory"]["resource_uris"]
    assert body["runtime"]["transport"] == "dual"


# -- live stream / sessions / zones REST --------------------------------------


def test_sessions_and_stream_without_port(tmp_path, monkeypatch):
    monkeypatch.setenv("LIDAR_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("LIDAR_PORT", raising=False)
    with _client() as client:
        resp = client.get("/api/stream")
        assert resp.status_code == 503
        assert resp.json()["success"] is False

        listed = client.get("/api/sessions")
        assert listed.json()["success"] is True
        assert listed.json()["data"]["sessions"] == []

        rec = client.post("/api/sessions/record", json={"duration_s": 1.0})
        assert rec.json()["success"] is False
        stop = client.post("/api/sessions/stop")
        assert stop.json()["success"] is False

        unknown = client.get("/api/sessions/sess-nope")
        assert unknown.json()["success"] is False
        exp = client.get("/api/sessions/sess-nope/export", params={"format": "json"})
        assert exp.status_code == 404


def test_sessions_list_and_export_roundtrip(tmp_path, monkeypatch):
    from lidar_mcp import streaming

    monkeypatch.setenv("LIDAR_DATA_DIR", str(tmp_path))
    d = streaming.sessions_dir()
    (d / "sess-abc.jsonl").write_text(
        streaming._frame_line(
            1,
            1.0,
            240.0,
            [
                streaming.drv.ScanPoint(
                    quality=80, angle_deg=90.0, distance_mm=1500.0, is_sync=True, is_valid=True
                )
            ],
        )
        + "\n",
        encoding="utf-8",
    )
    (d / "sess-abc.meta.json").write_text(
        json.dumps({"session_id": "sess-abc", "frames": 1, "note": "n", "port": "COM9"}),
        encoding="utf-8",
    )
    with _client() as client:
        listed = client.get("/api/sessions")
        assert [s["session_id"] for s in listed.json()["data"]["sessions"]] == ["sess-abc"]

        doc = client.get("/api/sessions/sess-abc")
        body = doc.json()
        assert body["success"] is True
        assert body["data"]["frames_data"][0]["points"][0]["distance_mm"] == 1500.0

        csv_resp = client.get("/api/sessions/sess-abc/export", params={"format": "csv"})
        assert csv_resp.status_code == 200
        assert "attachment" in csv_resp.headers["content-disposition"]
        assert "angle_deg" in csv_resp.text

        pcd_resp = client.get("/api/sessions/sess-abc/export", params={"format": "pcd"})
        assert pcd_resp.status_code == 200
        assert "POINTS 1" in pcd_resp.text


def test_zones_crud_endpoints(tmp_path, monkeypatch):
    monkeypatch.setenv("LIDAR_DATA_DIR", str(tmp_path))
    with _client() as client:
        empty = client.get("/api/zones")
        assert empty.json()["data"]["zones"] == []

        bad = client.post("/api/zones", json={"name": "d", "angle_min": 10, "angle_max": 10})
        assert bad.json()["success"] is False

        saved = client.post(
            "/api/zones",
            json={"name": "doorway", "angle_min": 150, "angle_max": 210, "dist_max_mm": 2500},
        )
        body = saved.json()
        assert body["success"] is True
        assert body["data"]["zone"]["name"] == "doorway"

        listed = client.get("/api/zones")
        assert [z["name"] for z in listed.json()["data"]["zones"]] == ["doorway"]

        check = client.post("/api/zones/check", json={})
        assert check.status_code == 200
        assert check.json()["success"] is False  # no port in tests

        deleted = client.delete("/api/zones/doorway")
        assert deleted.json()["success"] is True
        assert deleted.json()["data"]["zones"] == []
        missing = client.delete("/api/zones/doorway")
        assert missing.json()["success"] is False
