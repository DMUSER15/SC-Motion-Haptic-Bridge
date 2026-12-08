#!/usr/bin/env python3
"""scm_taps.py - add-on taps (add-on contract v1, section 3): read and check the tap files.

An add-on asks for its own copy of the telemetry with one small file in the taps folder:
    ~/.config/sc-motion/taps.d/<name>.json      (Windows %APPDATA%\\sc-motion\\taps.d)
    {"name": "<name>", "port": 61704, "enabled": true, "run": ["{python}", "-u", "/abs/path/app.py", "run"]}

  - The tee (lm_simhub4t.py) reads the folder when it starts and sends every datagram, byte for
    byte, to 127.0.0.1:<port> of each usable tap, AFTER its bridge and plugin copies.
  - The launcher (sc_start.py) starts each usable tap's "run" command after its self-test and
    stops it (Ctrl-C first) when it stops the pipeline.
  - Removing the file removes the tap at the next start.
  - "motion": true (optional, UNTESTED testing branch) marks a tap that drives a motion platform
    (the YawVR GameLink plugin). The tee sends it posts only while it is the active motion output
    (scm_output.py: SimHub OR one motion tap, never both); its name is the output's name.
  - Motion taps live in the subfolder taps.d/motion/ (same file format; "motion" may be left out
    there). Versions before the YawVR output read only taps.d/*.json and know nothing about
    "motion", so they would send a motion tap in taps.d every post next to SimHub (two platforms
    moving). In the subfolder those versions never see it: going back to such a version drops the
    motion tap instead. A motion tap still in taps.d is used, with a note; the installer's apply
    moves it.

A tap is usable when: the file is a JSON object under 64 KB, "name" is 2-32 lower-case letters,
digits, - or _ and equals the file name, "port" is inside an add-on range and is not a bridge
port, no earlier file (name order) uses the same port, "enabled" is not false, and at most
MAX_TAPS are usable. Anything else is skipped with one line saying why; it never stops the tee.

"run" is optional. It is only started when it is a list whose first item is either
  - {python} (replaced by the launcher's own interpreter), followed by Python options (not -c or
    -m) and then the absolute path of an existing .py file, then its arguments; or
  - the absolute path of a native program (MFD2) that lies inside this add-on's own install folder
    (<add-ons folder>/<name>/..., the folder the bridge's add-on installer unpacks to), exists and
    is executable (Windows: an .exe), then its arguments.
No shell is involved.

Env: SC_BRIDGE_CONFIG_DIR (the sc-motion settings folder; the taps folder is taps.d inside it),
SC_ADDONS_DIR (the add-ons folder, as in setup/common/scm_addons.py),
LM_TEE_TAPS=0 (the tee sends no add-on copies), SC_START_NO_ADDONS=1 (the launcher starts none).

  python3 scm_taps.py        list the taps and why any are skipped
"""
import json
import os
import re
import sys

# Same numbers as setup/common/scm_ports.py (tests/test_proc_ports.py checks that they agree).
# Kept here so the tee does not depend on the setup code.
RANGES = ((61704, 61708), (61720, 61739))
BRIDGE_PORTS = frozenset((61666, 61700, 61701, 61702, 61703, 61709, 61710, 30777))
MAX_TAPS = 8
MAX_FILE = 64 * 1024
NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{1,31}$")
RESERVED_NAMES = frozenset(("simhub", "off"))   # motion output names that are not taps


def config_dir():
    env = os.environ.get("SC_BRIDGE_CONFIG_DIR")
    if env:
        return env
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sc-motion")


def taps_dir():
    return os.path.join(config_dir(), "taps.d")


MOTION_SUBDIR = "motion"


def motion_taps_dir(folder=None):
    return os.path.join(folder or taps_dir(), MOTION_SUBDIR)


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def port_ok(port):
    return _int(port) and port not in BRIDGE_PORTS and any(lo <= port <= hi for lo, hi in RANGES)


def load(folder=None):
    """-> (taps, notes). taps: [{"name", "port", "run" (list or None), "motion" (bool), "file"}]:
    taps.d/*.json in file-name order, then taps.d/motion/*.json (motion taps) in file-name order;
    notes: one text per file that was skipped or disabled, and per motion tap still in taps.d."""
    folder = folder or taps_dir()
    taps, notes, used, names = [], [], set(), set()
    for sub, motion_dir in ((folder, False), (motion_taps_dir(folder), True)):
        try:
            files = sorted(n for n in os.listdir(sub) if n.endswith(".json"))
        except OSError:
            continue
        for n in files:
            path = os.path.join(sub, n)
            label = (MOTION_SUBDIR + "/" + n) if motion_dir else n
            try:
                t = _read(path, n[:-5], motion_dir, used, names, len(taps))
                if t is None:
                    notes.append("%s: disabled (\"enabled\": false)" % label)
                    continue
                if t["motion"] and not motion_dir:
                    notes.append("%s: motion tap in taps.d: a version without the YawVR output would send it "
                                 "motion next to SimHub; the installer's apply moves it to taps.d/%s/"
                                 % (label, MOTION_SUBDIR))
                used.add(t["port"])
                names.add(t["name"])
                taps.append(t)
            except (OSError, ValueError) as e:
                notes.append("%s: skipped (%s)" % (label, e))
    return taps, notes


def _read(path, stem, motion_dir, used, names, count):
    """One tap file -> tap dict, None when disabled; ValueError says why it is not usable."""
    if os.path.islink(path) or not os.path.isfile(path):
        raise ValueError("not a plain file")
    if os.path.getsize(path) > MAX_FILE:
        raise ValueError("larger than %d bytes" % MAX_FILE)
    with open(path, encoding="utf-8-sig") as f:
        rec = json.load(f)
    if not isinstance(rec, dict):
        raise ValueError("not a JSON object")
    name = rec.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name) or name != stem:
        raise ValueError("'name' must equal the file name (2-32 of a-z 0-9 - _)")
    if rec.get("enabled", True) is False:
        return None
    port = rec.get("port")
    if not port_ok(port):
        raise ValueError("port %r is not an add-on port (%s)" % (port, ", ".join("%d-%d" % r for r in RANGES)))
    if port in used:
        raise ValueError("port %d is already used by another tap" % port)
    if name in names:
        raise ValueError("another tap is already named %r" % name)
    motion = rec.get("motion", motion_dir)
    if not isinstance(motion, bool):
        raise ValueError("'motion' must be true or false")
    if motion_dir and not motion:
        raise ValueError("a tap in taps.d/%s must be a motion tap" % MOTION_SUBDIR)
    if motion and name in RESERVED_NAMES:
        raise ValueError("a motion tap may not be named %r" % name)
    if count >= MAX_TAPS:
        raise ValueError("more than %d taps" % MAX_TAPS)
    run = rec.get("run")
    if run is not None and not isinstance(run, list):
        raise ValueError("'run' must be a list")
    return {"name": name, "port": port, "run": run, "motion": motion, "file": path}


def addons_dir():
    """The add-on installer's folder (same rule as setup/common/scm_addons.addons_dir)."""
    env = os.environ.get("SC_ADDONS_DIR")
    if env:
        return env
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "sc-motion", "addons")


def _native(tap, run):
    """-> (argv, "") when run[0] is a program inside this add-on's own install folder, else (None, why)."""
    prog = run[0]
    if not os.path.isabs(prog):
        return None, "'run' must start with {python} or the absolute path of the add-on's own program"
    name = tap.get("name")
    if not (isinstance(name, str) and NAME_RE.match(name)):
        return None, "'run' program must lie inside the add-on's own folder (the tap has no valid add-on name)"
    own = os.path.realpath(os.path.join(addons_dir(), name))
    real = os.path.realpath(prog)
    try:
        inside = os.path.commonpath([own, real]) == own and real != own
    except ValueError:      # Windows: different drives (or a mix of absolute / relative) -> not inside
        inside = False
    if not inside:
        return None, "'run' program must lie inside the add-on's own folder %s (%s)" % (own, prog)
    if not os.path.isfile(real):
        return None, "'run' program does not exist (%s)" % prog
    if os.name == "nt" and not real.lower().endswith(".exe"):
        return None, "'run' program must be an .exe (%s)" % prog
    if os.name != "nt" and not os.access(real, os.X_OK):
        return None, "'run' program is not executable (%s)" % prog
    return [real] + list(run[1:]), ""


def run_command(tap, python=None):
    """-> (argv, "") for a startable "run", (None, why) otherwise, (None, "") when there is none."""
    run = tap.get("run")
    if not run:
        return None, ""
    if not isinstance(run, list) or not all(isinstance(x, str) and x and "\x00" not in x and len(x) < 1000 for x in run) \
            or len(run) > 24:
        return None, "'run' must be a short list of texts"
    if run[0] != "{python}":
        return _native(tap, run)
    i = 1
    while i < len(run) and run[i].startswith("-"):
        if run[i] in ("-c", "-m") or run[i].startswith(("-c", "-m")):
            return None, "'run' may not use python -c or -m"
        i += 1
    if i >= len(run):
        return None, "'run' names no script"
    script = run[i]
    if not os.path.isabs(script) or not script.endswith(".py") or not os.path.isfile(script):
        return None, "'run' script must be the absolute path of an existing .py file (%s)" % script
    return [python or sys.executable] + run[1:], ""


def main():
    taps, notes = load()
    print("taps folder: %s" % taps_dir())
    for t in taps:
        argv, why = run_command(t)
        print("  %-10s UDP %d %s %s" % (t["name"], t["port"], "[motion]" if t["motion"] else "",
                                     ("starts: " + " ".join(argv[1:])) if argv else ("not started: " + why) if why else "no run command"))
    for n in notes:
        print("  " + n)
    if not taps and not notes:
        print("  none")
    if os.environ.get("LM_TEE_TAPS") == "0":
        print("  LM_TEE_TAPS=0 is set: the tee sends no add-on copies")
    return 0


if __name__ == "__main__":
    sys.exit(main())
