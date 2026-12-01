#!/usr/bin/env python3
"""scm_output.py - which motion output gets the telemetry: SimHub or YawVR GameLink (one at a time).

UNTESTED ON A YAWVR RIG (testing branch). Read docs/YAWVR.md before anyone rides.

Two settings, both in the sc-motion settings folder (Linux ~/.config/sc-motion, Windows
%APPDATA%\\sc-motion; env SC_BRIDGE_CONFIG_DIR overrides it, same as scm_taps.py):

  1. What is INSTALLED (chosen in the installer): "motion_outputs" in config.json,
     a list of "simhub" and/or "yawvr". Missing = ["simhub"] (every install before this one).
  2. Which one is ACTIVE now: motion_output.json  {"active": "simhub" | "yawvr" | "off"}.
     Written by sc_output.py, the control window's "Motion output" card and the installer.
     Missing = the first installed output (so an install without YawVR behaves exactly as before).

The tee (lm_simhub4t.py) reads the active output when it starts and then every POLL seconds:
  simhub  every post goes to the bridge (-> SimHub motion), none to motion taps
  yawvr   every post goes to the motion tap "yawvr" (-> GameLink plugin), none to the bridge;
          the bridge then sees no telemetry and ramps SimHub's motion to 0 (its own stale ramp)
  off     no motion output at all (both ramp to 0)
The SC Haptics plugin (shakers, UDP 61701) and ordinary add-on taps (MFD) always get every post.
When the active output changes, the tee sends motion to NEITHER for HANDOVER seconds, so the old
platform has ramped to 0 before the new one starts (which then fades in by itself).
An unreadable or unknown file, or an active output whose tap is not loaded, means "off": the tee
never guesses which platform to move.

  python3 scm_output.py        show both settings
"""
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(os.path.abspath(__file__))))
import scm_taps  # noqa: E402  (config_dir: the same folder the taps use)

OUTPUTS = ("simhub", "yawvr")          # installable motion outputs
ACTIVE_VALUES = OUTPUTS + ("off",)     # values of motion_output.json "active"
CHOICES = ("simhub", "yawvr", "both")  # installer choice
INSTALLED_KEY = "motion_outputs"
FILE_NAME = "motion_output.json"
YAWVR_TAP = "yawvr"                    # the tap file name / tap name of the GameLink plugin
YAWVR_PORT = 61705                     # its default port (61704 = MFD)
HANDOVER = 1.0                         # s with no motion output after a switch (bridge: 0.3 s stale + 0.5 s ramp)
POLL = 0.25                            # s between checks of motion_output.json
MAX_FILE = 4096
TITLES = {
    "simhub": "SimHub only - any motion platform SimHub supports (as before)",
    "yawvr": "YawVR only - YawVR GameLink plugin (UNTESTED testing branch)",
    "both": "both - SimHub and YawVR installed; ONE of them is active at a time",
}
NAMES = {"simhub": "SimHub", "yawvr": "YawVR GameLink", "off": "off (no motion output)"}


def config_dir():
    return scm_taps.config_dir()


def active_file():
    return os.path.join(config_dir(), FILE_NAME)


def config_file():
    """The installers' config.json: in the settings folder; on Linux also ~/.config/sc-motion
    (the Linux installer always writes there, even with XDG_CONFIG_HOME set)."""
    p = os.path.join(config_dir(), "config.json")
    if os.path.isfile(p) or os.name == "nt" or os.environ.get("SC_BRIDGE_CONFIG_DIR"):
        return p
    alt = os.path.join(os.path.expanduser("~"), ".config", "sc-motion", "config.json")
    return alt if os.path.isfile(alt) else p


def _load_json(path, limit=1 << 20):
    try:
        if os.path.getsize(path) > limit:
            return None
        with open(path, encoding="utf-8-sig") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def choice_outputs(choice):
    """Installer choice -> list of outputs."""
    return list(OUTPUTS) if choice == "both" else [choice]


def outputs_choice(outs):
    """List of outputs -> installer choice (None if empty / unknown)."""
    s = [o for o in OUTPUTS if o in (outs or [])]
    if len(s) == 2:
        return "both"
    return s[0] if s else None


def installed(cfg=None):
    """Installed outputs, in OUTPUTS order. cfg = a loaded config.json (None = read it)."""
    if cfg is None:
        cfg = _load_json(config_file()) or {}
    v = cfg.get(INSTALLED_KEY)
    if not isinstance(v, list):
        return ["simhub"]
    s = [o for o in OUTPUTS if o in v]
    return s or ["simhub"]


def saved_choice(cfg):
    """The installer choice saved in cfg, or None when there is none."""
    v = (cfg or {}).get(INSTALLED_KEY)
    return outputs_choice(v) if isinstance(v, list) else None


def read_active(default=None):
    """-> (value, why). value in ACTIVE_VALUES. A missing file gives `default` (None = the first
    installed output); an unreadable or unknown one gives "off"."""
    p = active_file()
    if not os.path.exists(p):
        if default is None:
            default = installed()[0]
        return default, "no %s (default)" % FILE_NAME
    rec = _load_json(p, MAX_FILE)
    if rec is None:
        return "off", "%s unreadable" % p
    v = rec.get("active")
    if v not in ACTIVE_VALUES:
        return "off", "%s: unknown output %r" % (p, v)
    return v, p


def write_active(value):
    if value not in ACTIVE_VALUES:
        raise ValueError("unknown output %r (one of %s)" % (value, ", ".join(ACTIVE_VALUES)))
    p = active_file()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"active": value, "changed": time.strftime("%Y-%m-%d %H:%M:%S")}, f)
        f.write("\n")
    os.replace(tmp, p)
    return p


def switch_problem(value, cfg=None):
    """Why the active output may not be set to value ("" = it may)."""
    if value not in ACTIVE_VALUES:
        return "unknown output %r (one of %s)" % (value, ", ".join(ACTIVE_VALUES))
    if value == "off":
        return ""
    if value not in installed(cfg):
        return ("%s is not installed (installed: %s). Run the installer and choose it"
                % (NAMES[value], ", ".join(NAMES[o] for o in installed(cfg))))
    if value == YAWVR_TAP:
        taps, _notes = scm_taps.load()
        if not any(t["name"] == YAWVR_TAP and t.get("motion") for t in taps):
            return ("the tap file %s is missing or not a motion tap; run the installer's apply again"
                    % os.path.join(scm_taps.motion_taps_dir(), YAWVR_TAP + ".json"))
    return ""


class Selector:
    """The tee's view of the active output. `send_to` is read by the tee loop for every post:
    "simhub", a motion tap name, or None (off, unknown, or during a hand-over)."""

    def __init__(self, motion_taps, log=print, handover=None, poll=None, clock=time.monotonic):
        self.names = {"simhub"} | set(motion_taps)
        self.log = log
        self.handover = HANDOVER if handover is None else handover
        self.poll = POLL if poll is None else poll
        self.clock = clock
        self.wanted, why = read_active()
        self.send_to = self._usable(self.wanted, why)
        self._sig = self._stat()
        self._until = 0.0
        self.switches = 0

    def _usable(self, value, why):
        if value == "off":
            self.log("tee: motion output off (%s)" % why)
            return None
        if value not in self.names:
            self.log("tee: motion output %s is not available here (no motion tap %r loaded); "
                     "sending motion to neither output" % (value, value))
            return None
        self.log("tee: motion output %s (%s)" % (value, why))
        return value

    def _stat(self):
        try:
            st = os.stat(active_file())
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def check(self):
        """Read the file again if it changed; run the hand-over timer. Call every `poll` s."""
        now = self.clock()
        sig = self._stat()
        if sig != self._sig:
            self._sig = sig
            value, why = read_active()
            if value != self.wanted:
                old = self.wanted
                self.wanted = value
                self.switches += 1
                self.send_to = None
                self._until = now + self.handover
                self.log("tee: motion output change %s -> %s: no motion output for %.1f s (hand-over)"
                         % (old, value, self.handover))
                self._why = why
        if self._until and now >= self._until:
            self._until = 0.0
            self.send_to = self._usable(self.wanted, getattr(self, "_why", ""))

    def watch(self, stop=None):
        while stop is None or not stop.is_set():
            try:
                self.check()
            except Exception as e:  # noqa: BLE001  keep the last state; never stop the tee
                self.log("tee: motion output check failed (%s: %s); keeping %s"
                         % (type(e).__name__, e, self.send_to))
            time.sleep(self.poll)

    def start(self):
        t = threading.Thread(target=self.watch, daemon=True, name="motion-output")
        t.start()
        return t


def main():
    cfg = _load_json(config_file()) or {}
    inst = installed(cfg)
    act, why = read_active()
    print("installed motion outputs: %s%s" % (", ".join(NAMES[o] for o in inst),
                                              "" if INSTALLED_KEY in cfg else " (default)"))
    print("active motion output:     %s  (%s)" % (NAMES[act], why))
    return 0


if __name__ == "__main__":
    sys.exit(main())
