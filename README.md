# switcheon
Switcheon automation with FlightCircle schedule iCal

This repo is to develop Python code to poll QV FlightCircle schedule published to an iCAL calendar (so we don't need a FlightCircle API).
The code with then turn-on QV Switcheon CH1 (Tanis Heater for N486WC) 8 hours before each scheduled reservation.

Code will turn-off the heater 1 hour after start of reservation. (No longer needed when plan is unplugged. Also safeguard incase plane is not used as scheduled)
Other checks may be added, such as confirming the reservation still exists right before turn-on.

This code is planned to be run on GitHub Actions, every 15 minutes to look for reservations / changes

## GitHub Actions setup

The workflow in `.github/workflows/switcheon.yml` runs every 15 minutes (UTC)
and can also be started manually from the Actions tab. It switches the configured
channel on from 8 hours before a matching reservation until 1 hour after its
start, and switches it off outside that window.

In the repository, open **Settings → Secrets and variables → Actions** and add
these repository secrets:

| Secret | Value |
| --- | --- |
| `SWITCHEON_EMAIL` | Email address used to sign in to the SwitcheOn phone app |
| `SWITCHEON_PASSWORD` | Password used to sign in to the SwitcheOn phone app |
| `FLIGHT_CIRCLE_ICS_URL` | Full iCal feed URL (may contain a private access token) |

Add these repository variables in the same section:

| Variable | Value |
| --- | --- |
| `SWITCHEON_BOX_ID` | Box ID printed in the app or on the box's QR code |
| `SWITCHEON_CHANNEL` | Channel number to control; defaults to `1` |
| `AIRCRAFT_TAIL_FILTER` | Aircraft registration to match; defaults to `N486WC` |

The SwitcheOn client signs in with the app credentials and fetches its user ID
and short-lived API token itself; do not put those generated values in the source.
The workflow sends switch requests only when the channel is not already in the
requested state. The box applies a request on its next check-in.
