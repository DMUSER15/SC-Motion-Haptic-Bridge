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


def main(argv):
    if len(argv) == 1:
        return O.main()
    if len(argv) != 2 or argv[1] not in O.ACTIVE_VALUES + ("toggle",):
        print(__doc__)
        return 1
    want = argv[1]
    cur, _why = O.read_active()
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
    if want == cur and os.path.exists(O.active_file()):
        print("motion output is already %s" % O.NAMES[want])
        return 0
    path = O.write_active(want)
    print("motion output: %s -> %s  (%s)" % (O.NAMES[cur], O.NAMES[want], path))
    run = tee_running()
    if run:
        print("the running bridge switches within 0.25 s, after a %.1f s hand-over with no motion output"
              % O.HANDOVER)
    elif run is False:
        print("the bridge is not running; the setting is used at the next start")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
