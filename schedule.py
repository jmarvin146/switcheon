import datetime
import os
import re
import sys

import icalendar
import recurring_ical_events
import requests

from switcheon import (
    DEFAULT_BASE_URL,
    SwitcheOnClient,
    box_id_bin_from_text,
    channel_is_on,
)

LEAD_TIME_HOURS = 8
OFF_AFTER_START_HOURS = 1


def require_env(name):
    value = os.environ.get(name)
    if not value:
        raise ValueError(f"{name} must be configured in the GitHub Actions environment")
    return value


def get_matching_reservations(ics_url, tail_filter, now):
    """Fetch matching events from one hour ago through the eight-hour lead window."""
    try:
        response = requests.get(ics_url, timeout=30)
        response.raise_for_status()
    except requests.RequestException as error:
        # The feed URL may contain a private token; do not include it in logs.
        raise RuntimeError(
            f"Could not fetch the FlightCircle calendar ({type(error).__name__})"
        ) from None

    unfolded_ics = re.sub(rb"\r?\n[ \t]", b"", response.content)
    duration_properties = set()
    for line in unfolded_ics.splitlines():
        if re.search(rb"(?i)P\d+M(?:$|[,;\s])", line):
            property_name = line.partition(b":")[0].split(b";", 1)[0]
            if re.fullmatch(rb"[A-Za-z0-9._-]+", property_name):
                duration_properties.add(property_name.decode("ascii"))
            else:
                duration_properties.add("<other>")
    if duration_properties:
        print(
            "iCalendar P<n>M value appears in property/properties: "
            + ", ".join(sorted(duration_properties))
        )

    # Alarm metadata is irrelevant to reservation start-time matching.
    ics_without_alarms = re.sub(
        rb"(?ims)^BEGIN:VALARM[ \t]*\r?\n.*?^END:VALARM[ \t]*\r?\n?",
        b"",
        unfolded_ics,
    )
    ics_content, normalized_durations = re.subn(
        rb"(?im)^(DURATION(?:;[^:\r\n]*)?\s*:\s*)P(\d+)M[ \t\r]*$",
        rb"\1PT\2M",
        ics_without_alarms,
    )
    if normalized_durations:
        print(
            f"Warning: normalized {normalized_durations} nonstandard iCalendar "
            "minute duration(s) from P<n>M to PT<n>M."
        )
    calendar = icalendar.Calendar.from_ical(ics_content)
    window_start = now - datetime.timedelta(hours=OFF_AFTER_START_HOURS)
    window_end = now + datetime.timedelta(hours=LEAD_TIME_HOURS)
    events = recurring_ical_events.of(calendar).between(window_start, window_end)

    matching_events = []
    for event in events:
        summary = str(event.get("SUMMARY", ""))
        description = str(event.get("DESCRIPTION", ""))
        start_value = event.get("DTSTART")
        if start_value is None:
            continue
        start_time = start_value.dt

        if isinstance(start_time, datetime.date) and not isinstance(
            start_time, datetime.datetime
        ):
            start_time = datetime.datetime.combine(
                start_time, datetime.time.min, tzinfo=datetime.timezone.utc
            )
        elif start_time.tzinfo is None:
            start_time = start_time.replace(tzinfo=datetime.timezone.utc)

        if window_start <= start_time <= window_end and (
            not tail_filter or tail_filter in summary or tail_filter in description
        ):
            matching_events.append((summary, start_time))

    return matching_events


def set_switcheon_state(turn_on, box_id, channel):
    client = SwitcheOnClient(os.environ.get("SWITCHEON_URL", DEFAULT_BASE_URL))
    client.login(require_env("SWITCHEON_EMAIL"), require_env("SWITCHEON_PASSWORD"))

    box_id_bin = box_id_bin_from_text(box_id)
    box = next(
        (box for box in client.get_user()["boxes"] if box["boxIdBin"] == box_id_bin),
        None,
    )
    if box is None:
        raise ValueError("Configured SwitcheOn box is not on the authenticated account")
    if not 1 <= channel <= box["channels"]:
        raise ValueError(
            f"Configured channel must be between 1 and {box['channels']}"
        )

    current_status = (
        box["pendingStatus"]
        if box["pendingStatus"] is not None
        else box["currentStatus"]
    )
    if channel_is_on(current_status, channel) == turn_on:
        print(f"Channel {channel} is already {'on' if turn_on else 'off'}.")
        return

    client.set_channel(box_id_bin, channel, turn_on)
    print(
        f"Requested channel {channel} {'on' if turn_on else 'off'}. "
        "The box applies it on its next check-in."
    )


def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    feed_url = require_env("FLIGHT_CIRCLE_ICS_URL")
    box_id = require_env("SWITCHEON_BOX_ID")
    channel = int(os.environ.get("SWITCHEON_CHANNEL", "1"))
    if channel < 1:
        raise ValueError("SWITCHEON_CHANNEL must be a positive channel number")
    tail_filter = os.environ.get("AIRCRAFT_TAIL_FILTER", "N486WC")

    reservations = get_matching_reservations(feed_url, tail_filter, now)
    for summary, start in reservations:
        print(f"Matching reservation: '{summary}' at {start.isoformat()}")

    should_be_on = any(
        start - datetime.timedelta(hours=LEAD_TIME_HOURS)
        <= now
        < start + datetime.timedelta(hours=OFF_AFTER_START_HOURS)
        for _, start in reservations
    )
    if should_be_on:
        set_switcheon_state(True, box_id, channel)
    else:
        print("No matching reservation is in its heater-on window.")
        set_switcheon_state(False, box_id, channel)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        raise SystemExit(1)
