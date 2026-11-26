"""Error points for build_entry(origin, current, timestamp)."""
import csv
import math
import os
import tempfile
import unittest

from build_entry import build_entry
from location_logger import init_output_file, save_location

EARTH_RADIUS_M = 6371000
O = (33.7861, -84.2695)


def north_of(point, meters):
    return (point[0] + math.degrees(meters / EARTH_RADIUS_M), point[1])


def east_of(point, meters):
    lat = math.radians(point[0])
    return (point[0], point[1] + math.degrees(meters / (EARTH_RADIUS_M * math.cos(lat))))


P = east_of(north_of(O, 300), 400)  # 300 m N, 400 m E: 500 m away at 53.13 deg


class BuildEntryErrorPoints(unittest.TestCase):

    # ERROR POINT: keys must match the log header exactly, or save_location
    # raises KeyError mid-flight
    def test_keys_match_log_header(self):
        self.assertEqual(
            list(build_entry(O, P, "t").keys()),
            ["timestamp", "latitude", "longitude", "distance_m", "bearing_deg", "north_m", "east_m"],
        )

    def test_values(self):
        e = build_entry(O, P, "t")
        self.assertAlmostEqual(e["distance_m"], 500.0, delta=0.5)
        self.assertAlmostEqual(e["bearing_deg"], 53.13, delta=0.1)
        self.assertAlmostEqual(e["north_m"], 300.0, delta=0.5)
        self.assertAlmostEqual(e["east_m"], 400.0, delta=0.5)

    def test_coordinates_are_the_current_point_not_the_origin(self):
        e = build_entry(O, (33.79, -84.26), "t")
        self.assertEqual((e["latitude"], e["longitude"]), (33.79, -84.26))

    def test_rounding(self):
        e = build_entry(O, (33.123456789, -84.987654321), "t")
        self.assertEqual(e["latitude"], 33.1234568)
        self.assertEqual(e["longitude"], -84.9876543)
        for key in ("distance_m", "bearing_deg", "north_m", "east_m"):
            self.assertEqual(e[key], round(e[key], 2), key)

    def test_uses_given_timestamp(self):
        self.assertEqual(build_entry(O, P, "2026-11-25T10:00:00")["timestamp"], "2026-11-25T10:00:00")

    def test_default_timestamp_format(self):
        self.assertRegex(build_entry(O, P)["timestamp"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")

    # ERROR POINT: first reading is the origin itself (Review Focus 1)
    def test_entry_at_origin_is_all_zero(self):
        e = build_entry(O, O, "t")
        self.assertEqual(
            (e["distance_m"], e["bearing_deg"], e["north_m"], e["east_m"]), (0.0, 0.0, 0.0, 0.0)
        )

    # ERROR POINT: due west along the equator the bearing is exactly 270,
    # so north_m is a tiny negative number that rounds to -0.0 and would
    # be written to the file as "-0.0"
    def test_due_west_has_no_negative_zero(self):
        e = build_entry((0.0, 0.0), (0.0, -0.001), "t")
        self.assertEqual(str(e["north_m"]), "0.0")
        self.assertAlmostEqual(e["east_m"], -111.19, delta=0.01)

    # ERROR POINT: a point a hair west of due north has a bearing like
    # 359.997, which rounds to 360.0. Bearings must stay in 0-359.99.
    def test_bearing_just_west_of_north_is_not_360(self):
        e = build_entry(O, (33.7871, -84.26950005), "t")
        self.assertEqual(e["bearing_deg"], 0.0)

    # ERROR POINT: no GPS fix
    def test_no_fix_returns_none(self):
        self.assertIsNone(build_entry(O, None))

    def test_saves_cleanly(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "locations.txt")
            init_output_file(path)
            save_location(build_entry(O, (33.79, -84.26), "t"), path)
            with open(path, newline="") as f:
                row = list(csv.DictReader(f))[0]
        self.assertEqual(row["timestamp"], "t")
        self.assertEqual((row["latitude"], row["longitude"]), ("33.79", "-84.26"))
        self.assertGreater(float(row["distance_m"]), 0)


if __name__ == "__main__":
    unittest.main()
