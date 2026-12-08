#!/usr/bin/env python3
"""sc_output.py - choose which motion output is active: SimHub or YawVR (one at a time).

UNTESTED ON A YAWVR RIG (testing branch). Read docs/YAWVR.md before anyone rides.

  python3 ~/sc_output.py                  show what is installed and what is active
  python3 ~/sc_output.py simhub           motion to SimHub only (YawVR gets nothing)
  python3 ~/sc_output.py yawvr            motion to the YawVR GameLink plugin only (SimHub ramps to 0)
  python3 ~/sc_output.py off              no motion output at all (both ramp to 0)
  python3 ~/sc_output.py toggle           simhub <-> yawvr (only when both are installed)
  (Windows: py -3 %USERPROFILE%\\sc-motion\\sc_output.py ...)

Works while everything runs: the tee checks the setting every 0.25 s and, after a change, sends
motion to neither output for 1.0 s, so the old platform is back at 0 before the new one starts.
The shakers (SC Haptics in SimHub) and the MFD keep getting telemetry in every mode.
Switching to an output that is not installed is refused (run the installer and choose it).

Before switching with someone in a seat: the platform you switch TO starts moving within about
1.5 s (hand-over, then its own fade-in). E-stop within reach of both.

0.3.1 routing (EARLY ALPHA): motion goes to ONE program at most; haptics can go to both.
  python3 ~/sc_output.py set simhub=motion yawvr=haptics   SimHub moves the rig, GameLink vibration only
  python3 ~/sc_output.py set yawvr=motion                  GameLink moves the seat; SimHub drops to shakers only
  python3 ~/sc_output.py set simhub=haptics yawvr=haptics  no motion; shakers and GameLink vibration
  choices: simhub=motion|haptics|off  yawvr=motion|haptics|off   (haptics = shakers / vibration only)
  Giving one program motion takes it from the other (that one keeps its haptics). Asking for motion on
  both in one command is refused. "yawvr" above = SimHub shakers + GameLink motion; "off" = shakers only.
Exit codes: 0 done / shown, 1 usage, 3 refused.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(os.path.abspath(__file__))))
import scm_output as O  # noqa: E402


def tee_running():
    """True / False when we can tell, None when we cannot."""
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind(("127.0.0.1", 61700))
        except OSError:
            return True
        finally:
            s.close()
        return False
    except Exception:  # noqa: BLE001
        return None


def parse_set(args):
    routes = {}
    for a in args:
        k, _sep, v = a.partition("=")
        if k not in O.OUTPUTS or v not in O.MODES or k in routes:
            return None
        routes[k] = v
    return routes or None


def main(argv):
    if len(argv) == 1:
        return O.main()
    names = O.ACTIVE_VALUES + ("toggle",)
    if argv[1] == "set":
        routes = parse_set(argv[2:])
        if routes is None:
            print(__doc__)
            return 1
    elif len(argv) == 2 and argv[1] in names:
        routes = None
    else:
        print(__doc__)
        return 1
    cur, _why = O.read_active()
    old_routes, _w = O.read_routes()
    if routes is None:
        want = argv[1]
        if want == "toggle":
            if O.installed() != list(O.OUTPUTS):
                print("REFUSED: toggle needs both SimHub and YawVR installed (installed: %s)"
                      % ", ".join(O.NAMES[o] for o in O.installed()))
                return 3
            want = "yawvr" if cur == "simhub" else "simhub"
        why = O.switch_problem(want)
        if why:
            print("REFUSED: " + why)
            return 3
        routes = dict(O.PRESETS[want])
    full = dict(old_routes)
    full.update(routes)
    for o in O.OUTPUTS:                      # motion to one program only: it moves from the other one
        if routes.get(o) == "motion":
            for other in O.OUTPUTS:
                if other != o and other not in routes and full.get(other) == "motion":
                    full[other] = O.fallback_mode(other)
    for o in O.OUTPUTS:                      # an output that is not installed is always off
        if o not in O.installed() and full.get(o) != "off" and o not in routes:
            full[o] = "off"
    why = O.routes_problem(full)
    if why:
        print("REFUSED: " + why)
        return 3
    if full == old_routes and os.path.exists(O.active_file()):
        print("routes are already: %s" % O.routes_text(full))
        return 0
    path = O.write_routes(full)
    print("routes: %s -> %s  (%s)" % (O.routes_text(old_routes), O.routes_text(full), path))
    run = tee_running()
    if run:
        print("the running bridge follows within 0.25 s; an output whose motion turns on waits %.1f s first "
              "(hand-over)" % O.HANDOVER)
    elif run is False:
        print("the bridge is not running; the setting is used at the next start")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
