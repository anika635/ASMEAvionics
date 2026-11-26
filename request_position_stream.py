from pymavlink import mavutil


def request_position_stream(gps, rate_hz=5):
    """
    Asks the Cube Orange+ to send its position (GLOBAL_POSITION_INT) at a
    steady rate.

    The Cube only streams position on a port if that port's stream-rate
    parameters say so or a ground station asks for it. Without this,
    get_current_location() may never receive anything.

    gps:     the connection from connect_gps()
    rate_hz: how many position messages per second to ask for

    Returns:
        True if the request was handed to the link (pymavlink doesn't
        report most send failures, so this isn't proof the Cube got it)
        False if gps is None, rate_hz isn't positive, or sending raised
    """
    if gps is None or rate_hz <= 0:
        return False

    interval_us = int(1_000_000 / rate_hz)

    try:
        gps.mav.command_long_send(
            gps.target_system,
            gps.target_component,
            mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL,
            0,  # confirmation
            mavutil.mavlink.MAVLINK_MSG_ID_GLOBAL_POSITION_INT,
            interval_us,
            0, 0, 0, 0, 0,
        )
    except OSError:
        return False

    return True
