"""Named alert zones (angle window + radial band) and change detection.

A zone is a wedge of the scan: angles from ``angle_min`` to ``angle_max``
(degrees, wraps across 0 when min > max) and distances inside
``[dist_min_mm, dist_max_mm]`` (0 / negative max = unbounded). The nearest
valid return inside the wedge is the zone's range; no return = "clear".
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from lidar_mcp.streaming import data_dir

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,39}$")


def zones_path() -> Path:
    return data_dir() / "zones.json"


def _norm_angle(value: float) -> float:
    value = float(value) % 360.0
    return round(value, 2)


def validate_zone(
    name: str,
    angle_min: float,
    angle_max: float,
    dist_min_mm: float = 0.0,
    dist_max_mm: float = 0.0,
) -> dict[str, Any]:
    """Normalize + validate a zone definition. Raises ValueError."""
    name = (name or "").strip()
    if not _NAME_RE.match(name):
        raise ValueError(
            "Zone name must be 1-40 chars: letters, digits, space, underscore, dot, hyphen"
        )
    try:
        lo = float(angle_min)
        hi = float(angle_max)
        dmin = float(dist_min_mm or 0.0)
        dmax = float(dist_max_mm or 0.0)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Zone values must be numbers: {exc}") from exc
    for v in (lo, hi, dmin, dmax):
        if math.isnan(v) or math.isinf(v):
            raise ValueError("Zone values must be finite numbers")
    if not -720.0 <= lo <= 720.0 or not -720.0 <= hi <= 720.0:
        raise ValueError("Angles must be between -360 and 720 degrees")
    if abs(lo - hi) < 1e-9:
        raise ValueError("angle_min and angle_max must differ (use 0 and 360 for the full circle)")
    if dmin < 0 or dmax < 0:
        raise ValueError("Distances must be >= 0 (0 max means unbounded)")
    if dmax and dmin >= dmax:
        raise ValueError("dist_min_mm must be smaller than dist_max_mm")
    span = (hi - lo) % 360.0
    if abs(hi - lo) >= 360.0 - 1e-9 and (span < 1e-9 or abs(hi - lo) > 360.0 - 1e-9):
        # full circle (0..360, 90..450, ...) - store the canonical 0..360 pair
        angle_min, angle_max = 0.0, 360.0
    else:
        angle_min, angle_max = _norm_angle(lo), _norm_angle(hi)
    return {
        "name": name,
        "angle_min": angle_min,
        "angle_max": angle_max,
        "dist_min_mm": round(dmin, 1),
        "dist_max_mm": round(dmax, 1),
    }


def load_zones() -> list[dict[str, Any]]:
    path = zones_path()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    zones = data.get("zones", []) if isinstance(data, dict) else []
    return [z for z in zones if isinstance(z, dict) and z.get("name")]


def save_zones(zones: list[dict[str, Any]]) -> None:
    path = zones_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"zones": zones}, indent=2), encoding="utf-8")


def upsert_zone(zone: dict[str, Any]) -> list[dict[str, Any]]:
    zones = load_zones()
    for i, existing in enumerate(zones):
        if existing["name"].lower() == zone["name"].lower():
            zones[i] = zone
            break
    else:
        zones.append(zone)
    save_zones(zones)
    return zones


def delete_zone(name: str) -> bool:
    zones = load_zones()
    kept = [z for z in zones if z["name"].lower() != (name or "").strip().lower()]
    if len(kept) == len(zones):
        return False
    save_zones(kept)
    return True


def angle_in_zone(angle: float, lo: float, hi: float) -> bool:
    """True when ``angle`` (degrees) falls in the zone wedge; wraps at 360."""
    if hi >= 360.0 and lo % 360.0 == 0.0:
        return True  # full circle (canonical 0..360)
    angle = angle % 360.0
    lo = lo % 360.0
    hi = hi % 360.0
    if lo <= hi:
        return lo <= angle <= hi
    return angle >= lo or angle <= hi


def evaluate_points(points: list[Any], zones: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Evaluate zones against a point list (dicts or ScanPoint objects)."""
    results = []
    for zone in zones:
        lo, hi = zone["angle_min"], zone["angle_max"]
        dmin = zone.get("dist_min_mm", 0.0)
        dmax = zone.get("dist_max_mm", 0.0)
        nearest = None
        nearest_angle = None
        count = 0
        for p in points:
            if isinstance(p, dict):
                valid = bool(p.get("is_valid"))
                dist = float(p.get("distance_mm", 0.0))
                angle = float(p.get("angle_deg", 0.0))
            else:
                valid = bool(p.is_valid)
                dist = float(p.distance_mm)
                angle = float(p.angle_deg)
            if not valid or dist <= 0:
                continue
            if not angle_in_zone(angle, lo, hi):
                continue
            if dist < dmin or (dmax and dist > dmax):
                continue
            count += 1
            if nearest is None or dist < nearest:
                nearest = dist
                nearest_angle = angle % 360.0
        results.append(
            {
                "name": zone["name"],
                "state": "present" if nearest is not None else "clear",
                "distance_mm": round(nearest, 1) if nearest is not None else None,
                "angle_deg": round(nearest_angle, 2) if nearest_angle is not None else None,
                "points": count,
            }
        )
    return results


def zones_changed(
    before: list[dict[str, Any]],
    after: list[dict[str, Any]],
    tolerance_mm: float = 150.0,
) -> list[dict[str, Any]]:
    """Compare two evaluations; return per-zone change records."""
    before_by = {z["name"]: z for z in before}
    changes = []
    for zone in after:
        prev = before_by.get(zone["name"])
        if prev is None:
            continue
        changed = False
        reason = ""
        if prev["state"] != zone["state"]:
            changed = True
            reason = f"{prev['state']} -> {zone['state']}"
        elif (
            zone["state"] == "present"
            and prev["distance_mm"] is not None
            and zone["distance_mm"] is not None
        ):
            delta = zone["distance_mm"] - prev["distance_mm"]
            if abs(delta) > tolerance_mm:
                changed = True
                reason = f"distance delta {delta:+.0f} mm"
        if changed:
            z_dist = zone.get("distance_mm")
            p_dist = prev.get("distance_mm")
            delta_mm: float | None = (
                round(float(z_dist) - float(p_dist), 1)
                if z_dist is not None and p_dist is not None
                else None
            )
            changes.append(
                {
                    "name": zone["name"],
                    "reason": reason,
                    "before": {k: prev.get(k) for k in ("state", "distance_mm", "angle_deg")},
                    "after": {k: zone.get(k) for k in ("state", "distance_mm", "angle_deg")},
                    "delta_mm": delta_mm,
                    "before_state": prev["state"],
                    "after_state": zone["state"],
                    "before_mm": p_dist,
                    "after_mm": z_dist,
                }
            )
    return changes
