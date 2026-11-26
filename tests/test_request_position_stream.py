"""Error points for request_position_stream(gps, rate_hz)."""
import io
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from pymavlink import mavutil

from request_position_stream import request_position_stream

mavlink = mavutil.mavlink


def recording_gps():
    """A connection whose .mav is a real MAVLink encoder writing to a buffer,
    so the test can decode exactly what would go down the wire."""
    wire = io.BytesIO()
    gps = SimpleNamespace(
        target_system=1,
        target_component=1,
        mav=mavlink.MAVLink(wire, srcSystem=255, srcComponent=0),
    )
    return gps, wire


def decode(wire):
    parser = mavlink.MAVLink(None)
    return parser.parse_buffer(wire.getvalue()) or []


class RequestPositionStreamErrorPoints(unittest.TestCase):

    def test_sends_set_message_interval_for_global_position_int(self):
        gps, wire = recording_gps()

        self.assertTrue(request_position_stream(gps, rate_hz=5))

        messages = decode(wire)
        self.assertEqual(len(messages), 1)
        msg = messages[0]
        self.assertEqual(msg.get_type(), "COMMAND_LONG")
        self.assertEqual(msg.command, 511)          # MAV_CMD_SET_MESSAGE_INTERVAL
        self.assertEqual(msg.param1, 33)            # GLOBAL_POSITION_INT message id
        self.assertEqual(msg.param2, 200000)        # 5 Hz = every 200,000 microseconds
        self.assertEqual((msg.target_system, msg.target_component), (1, 1))

    def test_rate_converts_to_microseconds(self):
        gps, wire = recording_gps()

        request_position_stream(gps, rate_hz=10)

        self.assertEqual(decode(wire)[0].param2, 100000)

    def test_default_rate_is_5_hz(self):
        gps, wire = recording_gps()

        request_position_stream(gps)

        self.assertEqual(decode(wire)[0].param2, 200000)

    # ERROR POINT: bad rate (0 would divide by zero, negative makes no sense).
    # Nothing is sent and it reports failure instead of crashing.
    def test_zero_or_negative_rate_returns_false_and_sends_nothing(self):
        for rate in (0, -5):
            gps, wire = recording_gps()
            self.assertFalse(request_position_stream(gps, rate_hz=rate), rate)
            self.assertEqual(decode(wire), [], rate)

    # ERROR POINT: connect_gps() failed
    def test_none_connection(self):
        self.assertFalse(request_position_stream(None))

    # ERROR POINT: cable pulled right after connecting
    def test_send_error_returns_false(self):
        gps = Mock(target_system=1, target_component=1)
        gps.mav.command_long_send.side_effect = OSError("device disconnected")

        self.assertFalse(request_position_stream(gps))


if __name__ == "__main__":
    unittest.main()
