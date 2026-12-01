#!/usr/bin/env python3
"""sc_lt_setup.py - Star Citizen local telemetry (LT, gRPC 127.0.0.1:2942): status, on, off, live check.

  python3 sc_lt_setup.py status        what is set (sc-launch.sh line, user.cfg lines) - read-only
  python3 sc_lt_setup.py on            add both switches (dated backups first; bash -n check)
  python3 sc_lt_setup.py on --no-user-cfg     only the 4.10.3 switch in sc-launch.sh
  python3 sc_lt_setup.py off           remove our lines (backups first)
  python3 sc_lt_setup.py check         status + while the game runs: port 2942, the game's own log lines

The game prefix is found like sc_start.py does: env SC_GAME_PREFIX, else the installer's saved choice,
else ~/Games/star-citizen. --prefix overrides it. Changes apply at the next game start. Exit codes:
0 fine, 1 something is off / not set, 2 an edit failed.
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "setup", "common"))
import scm_lt  # noqa: E402

MARK = {"ok": "OK  ", "warn": "WARN", "off": "off ", "info": "info", "fail": "FAIL"}


def game_prefix(arg=None):
    if arg:
        return os.path.abspath(os.path.expanduser(arg))
    if os.environ.get("SC_GAME_PREFIX"):
        return os.environ["SC_GAME_PREFIX"]
    try:
        sys.path.insert(0, HERE)
        import sc_start  # the launcher's own setting (installer choice); import has no side effects
        return sc_start.GAME_PREFIX
    except Exception:  # noqa: BLE001  a launcher that cannot be imported: the default
        return os.path.join(os.path.expanduser("~"), "Games", "star-citizen")


def game_running():
    import glob
    for status in glob.glob("/proc/[0-9]*/cmdline"):
        try:
            with open(status, "rb") as fh:
                if b"starcitizen.exe" in fh.read().lower():
                    return True
        except OSError:
            continue
    return False


def show(checks):
    worst = 0
    for c in checks:
        print("%s  %-18s %s" % (MARK.get(c["light"], c["light"]), c["name"], c["text"]))
        if c["light"] in ("warn", "fail", "off"):
            worst = 1
    return worst


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sc_lt_setup.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=("status", "on", "off", "check"))
    ap.add_argument("--prefix", help="LUG-Helper game prefix (folder with sc-launch.sh)")
    ap.add_argument("--no-user-cfg", action="store_true", help="on: leave user.cfg alone (4.10.3 switch only)")
    a = ap.parse_args(argv)
    prefix = game_prefix(a.prefix)
    script = os.path.join(prefix, "sc-launch.sh")
    print("game prefix: %s" % prefix)
    if a.cmd in ("on", "off"):
        done = scm_lt.keep_enabled(script, prefix, user_cfg=not a.no_user_cfg, say=lambda t: None) if a.cmd == "on" \
            else scm_lt.turn_off(script, prefix, say=lambda t: None)
        bad = 0
        for what, changed, msg in done:
            print("%s  %-18s %s" % ("FAIL" if msg.startswith("NOT") else ("done" if changed else "    "), what, msg))
            bad |= msg.startswith("NOT")
        print("changes apply at the next game start (start the RSI Launcher from the control window or sc_start.py)")
        return 2 if bad else 0
    running = game_running() if a.cmd == "check" else False
    if a.cmd == "check" and not running:
        print("Star Citizen is not running: port and game-log checks are skipped")
    return show(scm_lt.preflight(script, prefix, game_running=running, want=None))


if __name__ == "__main__":
    sys.exit(main())
