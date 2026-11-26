"""
Relative Location Logger.

Connects to the Cube Orange+, records where the drone launched from, then
saves an entry every 100 feet (by default) of travel.

    python main.py --port COM3

Press Ctrl+C to stop.
"""
import argparse
import sys
import time

from build_entry import build_entry
from calculate_bearing import calculate_bearing
from connect_gps import connect_gps
from get_current_location import get_current_location
from haversine_distance import haversine_distance
from location_logger import init_output_file, save_launch_position, save_location
from request_position_stream import request_position_stream
from set_origin import set_origin
from should_save import HUNDRED_FEET_METERS, should_save
from wait_for_fix import wait_for_fix

RECONNECT_PAUSE_S = 2
STATUS_EVERY_S = 1.0


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Log GPS position relative to the launch point.")
    parser.add_argument("--port", default="COM3",
                        help='serial port or connection string, e.g. COM3 or "udp:127.0.0.1:14550"')
    parser.add_argument("--baud", type=int, default=115200, help="serial speed")
    parser.add_argument("--out", default="locations.txt", help="file for saved entries")
    parser.add_argument("--launch-file", default="launch_position.txt",
                        help="file for the launch position")
    parser.add_argument("--threshold", type=float, default=HUNDRED_FEET_METERS,
                        help="meters between saved entries (default 30.48 = 100 ft)")
    return parser.parse_args(argv)


def start_flight(gps, launch_path, locations_path, fix_attempts=60):
    """
    Waits for a GPS fix, then records the launch position and sets up the
    entries file.

    Returns:
        (latitude, longitude) of the origin
        None if the GPS never got a fix (nothing is written)
    """
    fix = wait_for_fix(gps, max_attempts=fix_attempts)
    if fix is None:
        return None

    origin = set_origin(gps) or fix
    save_launch_position(origin, launch_path)
    init_output_file(locations_path)
    return origin


def log_step(gps, origin, last_saved, locations_path, threshold):
    """
    Takes one GPS reading and saves an entry if the drone has moved far
    enough since the last save.

    Returns:
        (current, last_saved, entry)
        current is None if there was no fix; entry is None if nothing was
        saved, and last_saved only changes when an entry is saved
    """
    current = get_current_location(gps)
    if not should_save(last_saved, current, threshold):
        return current, last_saved, None

    entry = build_entry(origin, current)
    try:
        save_location(entry, locations_path)
    except OSError as e:
        # Kept separate from GPS errors: a locked file is not a dropped link
        raise LogFileError(locations_path, e) from e
    return current, current, entry


class LogFileError(Exception):
    """The entries file couldn't be written (locked, read-only, disk full)."""

    def __init__(self, path, error):
        super().__init__(f"Could not write {path}: {error} (is it open in another program?)")


def format_status(current, origin, saves):
    """One status line showing the exact current coordinates."""
    if current is None:
        return f"GPS: no fix | {saves} saved"

    distance = haversine_distance(origin, current)
    bearing = calculate_bearing(origin, current)
    return (f"{current[0]:.6f}, {current[1]:.6f} | {distance:.1f} m from launch"
            f" @ {bearing:05.1f} deg | {saves} saved")


def run(gps, origin, args, max_readings=None):
    """
    The logging loop. Runs until Ctrl+C (or max_readings, used by tests).

    If the link drops (cable pulled), it reconnects and carries on with the
    same origin and files. Always closes the connection it is using when
    it stops.

    Returns 0.
    """
    last_saved = None
    current = None
    saves = 0
    readings = 0
    last_status = 0.0

    try:
        while max_readings is None or readings < max_readings:
            readings += 1
            try:
                current, last_saved, entry = log_step(
                    gps, origin, last_saved, args.out, args.threshold
                )
            except LogFileError as e:
                # last_saved is unchanged, so the next reading retries the save
                print(f"\n{e}")
                continue
            except OSError:
                print("\nGPS link lost, reconnecting...")
                gps = _reconnect(gps, args)
                continue

            if entry is not None:
                saves += 1
                line = (f"SAVED #{saves}: {entry['latitude']:.6f}, {entry['longitude']:.6f}"
                        f" | {entry['distance_m']:.1f} m @ {entry['bearing_deg']:05.1f} deg")
                print("\r" + line.ljust(79))

            now = time.monotonic()
            if now - last_status >= STATUS_EVERY_S:
                print("\r" + format_status(current, origin, saves).ljust(79), end="", flush=True)
                last_status = now
    except KeyboardInterrupt:
        print(f"\nStopped. {_entries(saves)} saved to {args.out}")
    finally:
        _close(gps)

    return 0


def main(argv=None):
    args = parse_args(argv)

    gps = None
    try:
        print(f"Connecting to GPS on {args.port}...")
        gps = connect_gps(args.port, args.baud)
        if gps is None:
            print(f"Could not connect to GPS on {args.port}")
            return 1

        request_position_stream(gps)

        origin = start_flight(gps, args.launch_file, args.out)
        if origin is None:
            print("No GPS fix, nothing logged")
            _close(gps)
            return 1

        print(f"Launch position {origin[0]:.6f}, {origin[1]:.6f} saved to {args.launch_file}")
        print(f"Saving an entry every {args.threshold:g} m to {args.out}. Press Ctrl+C to stop.")
        return run(gps, origin, args)
    except KeyboardInterrupt:
        _close(gps)
        print(f"\nStopped. {_entries(0)} saved to {args.out}")
        return 0


def _reconnect(old_gps, args):
    """Closes the dead link and keeps retrying until the GPS is back."""
    _close(old_gps)
    while True:
        gps = connect_gps(args.port, args.baud)
        if gps is not None:
            request_position_stream(gps)
            print("Reconnected.")
            return gps
        time.sleep(RECONNECT_PAUSE_S)


def _close(gps):
    if gps is None:
        return
    try:
        gps.close()
    except (OSError, ValueError):
        pass


def _entries(n):
    return f"{n} entry" if n == 1 else f"{n} entries"


if __name__ == "__main__":
    sys.exit(main())
