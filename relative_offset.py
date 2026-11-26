import math

from calculate_bearing import calculate_bearing
from haversine_distance import haversine_distance


def relative_offset(origin, current):
    """
    Breaks the position down into meters north and east of the origin.

    origin:  (latitude, longitude) of the starting point
    current: (latitude, longitude) of the current position

    Built from haversine_distance() and calculate_bearing(), so it always
    agrees with the logged distance and bearing (and works across the
    180 degree line).

    Returns:
        (north_m, east_m). South and west come out negative.
        (0.0, 0.0) if current is the origin.
    """
    distance = haversine_distance(origin, current)
    bearing = math.radians(calculate_bearing(origin, current))

    north = distance * math.cos(bearing)
    east = distance * math.sin(bearing)

    return north, east
