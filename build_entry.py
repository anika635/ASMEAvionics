from datetime import datetime

from calculate_bearing import calculate_bearing
from haversine_distance import haversine_distance
from relative_offset import relative_offset


def build_entry(origin, current, timestamp=None):
    """
    Packages everything for one save, ready to pass to save_location().

    origin:    (latitude, longitude) of the launch point
    current:   (latitude, longitude) right now, or None if there's no fix
    timestamp: optional time string; defaults to now

    Returns:
        dict with timestamp, latitude, longitude, distance_m, bearing_deg,
        north_m, east_m (same order as the locations.txt columns).
        Coordinates are rounded to 7 decimals (~1 cm), everything else
        to 2 decimals.
        None if current is None.
    """
    if current is None:
        return None

    if timestamp is None:
        timestamp = datetime.now().isoformat(timespec="seconds")

    north, east = relative_offset(origin, current)

    return {
        "timestamp": timestamp,
        "latitude": round(current[0], 7),
        "longitude": round(current[1], 7),
        "distance_m": _round2(haversine_distance(origin, current)),
        # % 360: a bearing of 359.995+ rounds to 360.0, which means 0.0
        "bearing_deg": _round2(calculate_bearing(origin, current)) % 360,
        "north_m": _round2(north),
        "east_m": _round2(east),
    }


def _round2(value):
    # Adding 0.0 turns -0.0 into 0.0, so the file never shows "-0.0"
    return round(value, 2) + 0.0
