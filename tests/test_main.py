"""Error points for main.py (the full logger program)."""
import csv
import io
import math
import os
import socket
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

import main
from connect_gps import connect_gps

EARTH_RADIUS_M = 6371000
O = (33.7861, -84.2695)


def north_of(point, meters):
    return (point[0] + math.degrees(meters / EARTH_RADIUS_M), point[1])


def msg_at(point):
    """A GLOBAL_POSITION_INT-like message for a (lat, lon) point."""
    return Mock(lat=int(round(point[0] * 1e7)), lon=int(round(point[1] * 1e7)))


def gps_reporting(*readings):
    """A connection whose recv_match returns these in order. Each item is a
    point, None (timeout) or an exception instance to raise."""
    gps = Mock()
    gps.recv_match.side_effect = [
        r if (r is None or isinstance(r, BaseException)) else msg_at(r) for r in readings
    ]
    return gps


def read_rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def quietly(func, *args, **kwargs):
    out = io.StringIO()
    with redirect_stdout(out):
        result = func(*args, **kwargs)
    return result, out.getvalue()


class MainTestCase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "locations.txt")
        self.launch = os.path.join(self.tmp.name, "launch_position.txt")
        self.args = main.parse_args(["--out", self.out, "--launch-file", self.launch])
        sleep_patch = patch("main.time.sleep")
        self.sleep = sleep_patch.start()
        self.addCleanup(sleep_patch.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def start_log(self):
        """locations.txt with just the header, like after start_flight."""
        main.init_output_file(self.out)


class ParseArgsTests(unittest.TestCase):

    def test_parse_args_defaults(self):
        args = main.parse_args([])
        self.assertEqual(args.port, "COM3")
        self.assertEqual(args.baud, 115200)
        self.assertEqual(args.out, "locations.txt")
        self.assertEqual(args.launch_file, "launch_position.txt")
        self.assertAlmostEqual(args.threshold, 30.48)

    def test_parse_args_overrides(self):
        args = main.parse_args(["--port", "COM7", "--baud", "57600", "--threshold", "10"])
        self.assertEqual((args.port, args.baud, args.threshold), ("COM7", 57600, 10.0))


class StartFlightTests(MainTestCase):

    def test_start_flight_logs_launch_and_header(self):
        gps = gps_reporting(O, O)

        origin, _ = quietly(main.start_flight, gps, self.launch, self.out)

        self.assertEqual(origin, O)
        rows = read_rows(self.launch)
        self.assertEqual(len(rows), 1)
        self.assertEqual((float(rows[0]["latitude"]), float(rows[0]["longitude"])), O)
        self.assertEqual(read_rows(self.out), [])  # header only
        with open(self.out) as f:
            self.assertTrue(f.readline().startswith("timestamp,latitude,longitude"))

    # ERROR POINT: fix found, then lost on the very next reading
    def test_start_flight_uses_fix_if_set_origin_misses(self):
        gps = gps_reporting(O, None)

        origin, _ = quietly(main.start_flight, gps, self.launch, self.out)

        self.assertEqual(origin, O)

    # ERROR POINT: GPS never locks
    def test_start_flight_no_fix_writes_nothing(self):
        gps = gps_reporting(None, None)

        origin, _ = quietly(main.start_flight, gps, self.launch, self.out, fix_attempts=2)

        self.assertIsNone(origin)
        self.assertFalse(os.path.exists(self.launch))
        self.assertFalse(os.path.exists(self.out))


class LogStepTests(MainTestCase):

    def test_log_step_first_reading_saves(self):
        self.start_log()
        gps = gps_reporting(O)

        current, last_saved, entry = main.log_step(gps, O, None, self.out, 30.48)

        self.assertEqual(current, O)
        self.assertEqual(last_saved, O)
        self.assertEqual(entry["distance_m"], 0.0)
        self.assertEqual(len(read_rows(self.out)), 1)

    def test_log_step_under_100ft_does_not_save(self):
        self.start_log()
        here = north_of(O, 30)
        gps = gps_reporting(here)

        current, last_saved, entry = main.log_step(gps, O, O, self.out, 30.48)

        self.assertAlmostEqual(current[0], here[0], places=6)
        self.assertEqual(last_saved, O)
        self.assertIsNone(entry)
        self.assertEqual(read_rows(self.out), [])

    def test_log_step_over_100ft_saves(self):
        self.start_log()
        last = north_of(O, 20)
        gps = gps_reporting(north_of(O, 51))  # 31 m past last save, 51 m from launch

        current, last_saved, entry = main.log_step(gps, O, last, self.out, 30.48)

        self.assertEqual(last_saved, current)
        self.assertAlmostEqual(entry["distance_m"], 51.0, delta=0.05)  # from LAUNCH
        self.assertAlmostEqual(entry["north_m"], 51.0, delta=0.05)
        self.assertEqual(len(read_rows(self.out)), 1)

    # ERROR POINT: GPS lost mid-flight (Review Focus 2)
    def test_log_step_no_fix_saves_nothing(self):
        self.start_log()
        last = north_of(O, 20)
        gps = gps_reporting(None)

        result = main.log_step(gps, O, last, self.out, 30.48)

        self.assertEqual(result, (None, last, None))
        self.assertEqual(read_rows(self.out), [])


class FormatStatusTests(unittest.TestCase):

    def test_format_status_shows_coordinates(self):
        s = main.format_status(O, O, 0)
        self.assertIn("33.786100, -84.269500", s)
        self.assertIn("0.0 m from launch", s)
        self.assertIn("0 saved", s)

    def test_format_status_distance_and_bearing(self):
        s = main.format_status(north_of(O, 100), O, 7)
        self.assertIn("100.0 m from launch", s)
        self.assertIn("@ 000.0 deg", s)
        self.assertIn("7 saved", s)

    def test_format_status_no_fix(self):
        s = main.format_status(None, O, 3)
        self.assertTrue(s.startswith("GPS: no fix"))
        self.assertIn("3 saved", s)


class RunTests(MainTestCase):

    def test_run_saves_every_100ft(self):
        self.start_log()
        gps = gps_reporting(O, north_of(O, 15), north_of(O, 31), north_of(O, 45), north_of(O, 62))

        code, _ = quietly(main.run, gps, O, self.args, max_readings=5)

        self.assertEqual(code, 0)
        distances = [float(r["distance_m"]) for r in read_rows(self.out)]
        self.assertEqual(len(distances), 3)
        self.assertAlmostEqual(distances[1], 31, delta=0.05)
        self.assertAlmostEqual(distances[2], 62, delta=0.05)

    def test_run_keeps_going_through_gps_loss(self):
        self.start_log()
        gps = gps_reporting(O, None, None, north_of(O, 40))

        quietly(main.run, gps, O, self.args, max_readings=4)

        self.assertEqual(len(read_rows(self.out)), 2)

    # ERROR POINT: USB cable pulled mid-flight (Review Focus 3)
    @patch("main.request_position_stream")
    @patch("main.connect_gps")
    def test_run_reconnects_after_cable_pull(self, connect, request_stream):
        main.save_launch_position(O, self.launch)
        self.start_log()
        gps1 = gps_reporting(O, OSError("device disconnected"))
        gps2 = gps_reporting(north_of(O, 40))
        connect.side_effect = [None, gps2]

        code, printed = quietly(main.run, gps1, O, self.args, max_readings=3)

        self.assertEqual(code, 0)
        gps1.close.assert_called_once()
        self.assertEqual(connect.call_count, 2)
        connect.assert_called_with(self.args.port, self.args.baud)
        request_stream.assert_called_once_with(gps2)
        self.assertIn("GPS link lost, reconnecting", printed)
        rows = read_rows(self.out)
        self.assertEqual(len(rows), 2)
        self.assertAlmostEqual(float(rows[1]["distance_m"]), 40, delta=0.05)  # same origin
        self.assertEqual(len(read_rows(self.launch)), 1)  # no second launch row

    # ERROR POINT: after reconnecting, the last saved point must be kept.
    # A point 10 m from it must NOT be saved (it would be if last_saved
    # were reset to None by the reconnect).
    @patch("main.request_position_stream")
    @patch("main.connect_gps")
    def test_reconnect_keeps_last_saved_point(self, connect, request_stream):
        self.start_log()
        gps1 = gps_reporting(O, OSError("device disconnected"))
        connect.return_value = gps_reporting(north_of(O, 10))

        quietly(main.run, gps1, O, self.args, max_readings=3)

        self.assertEqual(len(read_rows(self.out)), 1)

    # ERROR POINT: locations.txt is locked (open in Excel, OneDrive syncing,
    # disk full). That is NOT a GPS problem: the GPS link must be left
    # alone, the user told the real cause, and the save retried on the
    # next reading.
    @patch("main.connect_gps")
    def test_locked_log_file_does_not_reconnect_gps(self, connect):
        self.start_log()
        gps = gps_reporting(O, north_of(O, 5))
        real_save = main.save_location
        attempts = []

        def locked_once(entry, path):
            attempts.append(entry)
            if len(attempts) == 1:
                raise PermissionError(13, "Permission denied", path)
            real_save(entry, path)

        with patch("main.save_location", side_effect=locked_once):
            code, printed = quietly(main.run, gps, O, self.args, max_readings=2)

        self.assertEqual(code, 0)
        connect.assert_not_called()
        gps.close.assert_called_once()  # only the final close when run ends
        self.assertNotIn("GPS link lost", printed)
        self.assertIn("Could not write", printed)
        self.assertIn("open in another program", printed)
        self.assertEqual(len(attempts), 2)  # retried on the next reading
        self.assertEqual(len(read_rows(self.out)), 1)

    # ERROR POINT: Ctrl+C mid-flight closes the port it is currently using
    def test_run_ctrl_c_closes_port(self):
        self.start_log()
        gps = gps_reporting(O, KeyboardInterrupt())

        code, printed = quietly(main.run, gps, O, self.args)

        self.assertEqual(code, 0)
        gps.close.assert_called_once()
        self.assertIn("Stopped. 1 entry saved to", printed)
        self.assertEqual(len(read_rows(self.out)), 1)


class MainEntryTests(MainTestCase):

    @patch("main.connect_gps", return_value=None)
    def test_main_bad_port_exits_1(self, connect):
        code, printed = quietly(main.main, ["--port", "COM99", "--out", self.out])

        self.assertEqual(code, 1)
        self.assertIn("Could not connect to GPS on COM99", printed)

    # ERROR POINT: Ctrl+C while still connecting (wrong COM port, waiting
    # up to 10 s for a heartbeat). Should stop quietly, not show a traceback.
    @patch("main.connect_gps", side_effect=KeyboardInterrupt)
    def test_main_ctrl_c_while_connecting_exits_0(self, connect):
        code, printed = quietly(main.main, ["--out", self.out, "--launch-file", self.launch])

        self.assertEqual(code, 0)
        self.assertIn("Stopped.", printed)
        self.assertFalse(os.path.exists(self.launch))

    # ERROR POINT: GPS never locks (Review Focus 5)
    @patch("main.wait_for_fix", return_value=None)
    @patch("main.connect_gps")
    def test_main_no_fix_exits_1_without_launch_row(self, connect, wait):
        gps = Mock()
        connect.return_value = gps

        code, printed = quietly(main.main, ["--out", self.out, "--launch-file", self.launch])

        self.assertEqual(code, 1)
        self.assertIn("No GPS fix, nothing logged", printed)
        self.assertFalse(os.path.exists(self.launch))
        gps.close.assert_called_once()

    # ERROR POINT: Ctrl+C (Review Focus 4)
    @patch("main.run", side_effect=KeyboardInterrupt)
    @patch("main.connect_gps")
    def test_main_ctrl_c_closes_port_and_exits_0(self, connect, run):
        gps = gps_reporting(O, O)
        connect.return_value = gps

        code, printed = quietly(main.main, ["--out", self.out, "--launch-file", self.launch])

        self.assertEqual(code, 0)
        gps.close.assert_called_once()
        self.assertIn("Stopped.", printed)

    @patch("main.run", return_value=0)
    @patch("main.request_position_stream")
    @patch("main.connect_gps")
    def test_main_asks_for_position_stream_then_runs(self, connect, request_stream, run):
        gps = gps_reporting(O, O)
        connect.return_value = gps

        code, _ = quietly(main.main, ["--port", "COM5", "--baud", "57600",
                                      "--out", self.out, "--launch-file", self.launch])

        self.assertEqual(code, 0)
        connect.assert_called_once_with("COM5", 57600)
        request_stream.assert_called_once_with(gps)
        self.assertEqual(run.call_args.args[1], O)  # origin handed to the loop
        self.assertEqual(len(read_rows(self.launch)), 1)


def free_udp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class EndToEndTests(unittest.TestCase):
    """Real MAVLink over UDP from the simulated drone, no mocks."""

    def test_end_to_end_with_sim_drone(self):
        from tests.flight_game import SimDrone

        with tempfile.TemporaryDirectory() as folder:
            out = os.path.join(folder, "locations.txt")
            launch = os.path.join(folder, "launch_position.txt")
            args = main.parse_args(["--out", out, "--launch-file", launch])
            port = free_udp_port()

            drone = SimDrone(port, no_lock_reads=0)
            drone.power_on()
            gps = None
            try:
                with redirect_stdout(io.StringIO()):
                    gps = connect_gps(f"udpin:127.0.0.1:{port}")
                    self.assertIsNotNone(gps)
                    drone.transmit_position()  # read by wait_for_fix
                    drone.transmit_position()  # read by set_origin
                    origin = main.start_flight(gps, launch, out)
                    for _ in range(100):  # fly 100 m north, 1 m at a time
                        drone.move("w", 1)
                        drone.transmit_position()
                    main.run(gps, origin, args, max_readings=100)
            finally:
                if gps is not None:
                    gps.close()
                drone.power_off()

            rows = read_rows(out)
            self.assertEqual(len(rows), 4)
            points = [(float(r["latitude"]), float(r["longitude"])) for r in rows]
            for a, b in zip(points, points[1:]):
                self.assertGreaterEqual(main.haversine_distance(a, b), 30.48)
            self.assertTrue(90 <= float(rows[-1]["north_m"]) <= 100, rows[-1])
            self.assertEqual(len(read_rows(launch)), 1)


if __name__ == "__main__":
    unittest.main()
