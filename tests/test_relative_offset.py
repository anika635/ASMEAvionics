"""Error points for relative_offset(origin, current)."""
import math
import unittest

from relative_offset import relative_offset

EARTH_RADIUS_M = 6371000
O = (33.7861, -84.2695)


def north_of(point, meters):
    return (point[0] + math.degrees(meters / EARTH_RADIUS_M), point[1])


def east_of(point, meters):
    lat = math.radians(point[0])
    return (point[0], point[1] + math.degrees(meters / (EARTH_RADIUS_M * math.cos(lat))))


class RelativeOffsetErrorPoints(unittest.TestCase):

    def assertOffset(self, actual, north, east, delta=0.01):
        self.assertAlmostEqual(actual[0], north, delta=delta)
        self.assertAlmostEqual(actual[1], east, delta=delta)

    def test_due_north(self):
        self.assertOffset(relative_offset(O, north_of(O, 100)), 100, 0)

    def test_due_east(self):
        self.assertOffset(relative_offset(O, east_of(O, 100)), 0, 100)

    # ERROR POINT: south and west must come out negative, not as positive
    # distances
    def test_due_south_is_negative(self):
        self.assertOffset(relative_offset(O, north_of(O, -100)), -100, 0)

    def test_due_west_is_negative(self):
        self.assertOffset(relative_offset(O, east_of(O, -100)), 0, -100)

    # ERROR POINT: haven't moved yet
    def test_same_point_is_zero(self):
        self.assertEqual(relative_offset(O, O), (0.0, 0.0))

    # 300 m north + 400 m east is 500 m away (3-4-5 triangle)
    def test_northeast_diagonal(self):
        n, e = relative_offset(O, east_of(north_of(O, 300), 400))
        self.assertOffset((n, e), 300, 400, delta=0.5)
        self.assertAlmostEqual(math.hypot(n, e), 500, delta=0.5)

    # ERROR POINT: crossing the 180 degree line is a short hop east,
    # not -40,000 km west
    def test_crossing_antimeridian(self):
        self.assertOffset(relative_offset((0, 179.9999), (0, -179.9999)), 0, 22.24, delta=0.01)

    def test_southern_hemisphere(self):
        sydney = (-33.8688, 151.2093)
        self.assertOffset(relative_offset(sydney, north_of(sydney, 100)), 100, 0)

    # ERROR POINT: no GPS fix passed in
    def test_none_raises(self):
        with self.assertRaises(TypeError):
            relative_offset(O, None)


if __name__ == "__main__":
    unittest.main()
