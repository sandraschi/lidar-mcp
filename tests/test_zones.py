"""Zone validation, evaluation, change detection and store tests (no hardware)."""

import pytest

from lidar_mcp import zones


@pytest.fixture(autouse=True)
def _data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("LIDAR_DATA_DIR", str(tmp_path))
    return tmp_path


def test_validate_zone_normalizes_and_wraps():
    z = zones.validate_zone("doorway", 350, 20, 100, 2500)
    assert z["angle_min"] == 350.0 and z["angle_max"] == 20.0
    assert z["dist_min_mm"] == 100.0 and z["dist_max_mm"] == 2500.0


@pytest.mark.parametrize(
    "kwargs",
    [
        {"name": "", "angle_min": 0, "angle_max": 90},
        {"name": "bad/name", "angle_min": 0, "angle_max": 90},
        {"name": "eq", "angle_min": 45, "angle_max": 45},
        {"name": "neg", "angle_min": 0, "angle_max": 90, "dist_min_mm": -1},
        {"name": "band", "angle_min": 0, "angle_max": 90, "dist_min_mm": 500, "dist_max_mm": 100},
        {"name": "huge", "angle_min": 0, "angle_max": 900},
    ],
)
def test_validate_zone_rejects_bad_input(kwargs):
    with pytest.raises(ValueError):
        zones.validate_zone(**kwargs)


def test_angle_in_zone_wraps_across_zero():
    assert zones.angle_in_zone(355, 350, 20)
    assert zones.angle_in_zone(10, 350, 20)
    assert zones.angle_in_zone(0, 350, 20)
    assert not zones.angle_in_zone(180, 350, 20)
    assert zones.angle_in_zone(90, 0, 180)
    assert not zones.angle_in_zone(270, 0, 180)


def test_full_circle_zone():
    z = zones.validate_zone("all", 0, 360)
    assert z["angle_min"] == 0.0 and z["angle_max"] == 360.0
    for angle in (0.0, 45.0, 180.0, 359.9):
        assert zones.angle_in_zone(angle, z["angle_min"], z["angle_max"])
    z2 = zones.validate_zone("all2", 90, 450)
    assert z2["angle_min"] == 0.0 and z2["angle_max"] == 360.0
    res = zones.evaluate_points([{"angle_deg": 123.0, "distance_mm": 800.0, "is_valid": True}], [z])
    assert res[0]["state"] == "present"


def test_evaluate_points_present_clear_and_radial_band():
    zone = zones.validate_zone("door", 150, 210, 200, 3000)
    points = [
        {"angle_deg": 180, "distance_mm": 1500, "is_valid": True},
        {"angle_deg": 190, "distance_mm": 900, "is_valid": True},
        {"angle_deg": 181, "distance_mm": 50, "is_valid": True},  # below dist_min
        {"angle_deg": 182, "distance_mm": 4000, "is_valid": True},  # beyond dist_max
        {"angle_deg": 200, "distance_mm": 500, "is_valid": False},  # invalid
        {"angle_deg": 30, "distance_mm": 700, "is_valid": True},  # outside wedge
    ]
    res = zones.evaluate_points(points, [zone])
    assert res[0]["state"] == "present"
    assert res[0]["distance_mm"] == 900.0
    assert res[0]["angle_deg"] == 190.0
    assert res[0]["points"] == 2

    clear = zones.evaluate_points([points[3], points[5]], [zone])
    assert clear[0]["state"] == "clear"
    assert clear[0]["distance_mm"] is None


def test_zones_changed_state_flip_and_delta():
    before = [{"name": "door", "state": "clear", "distance_mm": None, "angle_deg": None}]
    after = [{"name": "door", "state": "present", "distance_mm": 1200.0, "angle_deg": 180.0}]
    changes = zones.zones_changed(before, after, tolerance_mm=150)
    assert len(changes) == 1
    assert changes[0]["name"] == "door"
    assert changes[0]["reason"] == "clear -> present"
    assert changes[0]["delta_mm"] is None

    near = [{"name": "door", "state": "present", "distance_mm": 1100.0, "angle_deg": 180.0}]
    far = [{"name": "door", "state": "present", "distance_mm": 900.0, "angle_deg": 180.0}]
    assert zones.zones_changed(near, far, tolerance_mm=150)[0]["delta_mm"] == -200.0
    assert zones.zones_changed(near, far, tolerance_mm=300) == []


def test_zone_store_roundtrip_upsert_delete():
    assert zones.load_zones() == []
    z1 = zones.validate_zone("door", 150, 210)
    zones.upsert_zone(z1)
    z2 = zones.validate_zone("desk", 0, 90, 0, 600)
    zones.upsert_zone(z2)
    assert [z["name"] for z in zones.load_zones()] == ["door", "desk"]

    # upsert replaces case-insensitively
    z1b = zones.validate_zone("DOOR", 150, 220, 0, 2500)
    zones.upsert_zone(z1b)
    loaded = zones.load_zones()
    assert len(loaded) == 2
    assert next(z for z in loaded if z["name"].lower() == "door")["angle_max"] == 220.0

    assert zones.delete_zone("desk") is True
    assert zones.delete_zone("nope") is False
    assert [z["name"] for z in zones.load_zones()] == ["DOOR"]
