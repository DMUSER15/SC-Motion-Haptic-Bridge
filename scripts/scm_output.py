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

0.3.1 ROUTING MATRIX (early alpha). motion_output.json may also hold "routes", one choice per program:
  {"routes": {"simhub": "motion" | "haptics" | "off", "yawvr": "motion" | "haptics" | "off"},
   "active": <single value for older versions>}
  simhub motion   bridge copy (SimHub motion) + SC Haptics copy (shakers)
  simhub haptics  SC Haptics copy only (shakers); SimHub motion ramps to 0
  simhub off      neither (no shakers either)
  yawvr  motion   the GameLink plugin gets every post and moves the seat + vibration
  yawvr  haptics  the GameLink plugin gets every post but keeps its motion inputs at 0 (vibration only;
                  the tee tells it with a small {"name": "sc_route", ...} datagram; needs plugin >= 0.4)
  yawvr  off      the plugin gets nothing
MOTION GOES TO ONE PROGRAM AT MOST (user rule 2026-12-08); haptics (shakers / vibration) may go to both.
write_routes refuses motion on both; a file that says so anyway (hand-edited) is read as SimHub motion +
GameLink vibration only, the long-standing default for SimHub.
A file with only "active" (every earlier version) maps to routes: simhub -> SimHub motion; yawvr ->
GameLink motion + SimHub haptics; off -> SimHub haptics (the shakers always ran before 0.3.1).
An output whose motion turns ON waits HANDOVER seconds (vibration / shakers only meanwhile); an
output whose motion turns OFF stops at once; an output that does not change is never interrupted.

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
MODES = ("motion", "haptics", "off")   # 0.3.1 routing matrix: what each program gets
MODE_NAMES = {
    "simhub": {"motion": "Motion + shakers", "haptics": "Shakers only", "off": "Off"},
    "yawvr": {"motion": "Motion + vibration", "haptics": "Vibration only", "off": "Off"},
}
ROUTE_NAME = "sc_route"                # datagram the tee sends to a motion tap: {"name": "sc_route", "motion": 0|1}
ROUTE_MIN_PLUGIN = (0, 4)              # GameLink plugin version that understands it (vibration only)
PRESETS = {                             # the card's quick buttons and sc_output.py's names
    "simhub": {"simhub": "motion", "yawvr": "off"},
    "yawvr": {"simhub": "haptics", "yawvr": "motion"},
    "off": {"simhub": "haptics", "yawvr": "off"},
}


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
        json.dump({"active": value, "routes": routes_from_active(value),
                   "changed": time.strftime("%Y-%m-%d %H:%M:%S")}, f)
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



# ----------------------------------------------------------------------------- 0.3.1 routing matrix
def legacy_active(routes):
    """The single "active" value older versions read: the program with motion, else "off"."""
    m = [o for o in OUTPUTS if routes.get(o) == "motion"]
    return m[0] if m else "off"


def one_motion(routes):
    """Motion to one program at most: if both say motion, SimHub keeps it and GameLink gets vibration only."""
    r = dict(routes)
    if all(r.get(o) == "motion" for o in OUTPUTS):
        r["yawvr"] = "haptics"
    return r


def routes_from_active(value):
    """Routes for a file with only "active" (versions before 0.3.1)."""
    return dict(PRESETS.get(value, PRESETS["off"]))


def read_routes(default=None):
    """-> (routes, why). routes: {"simhub": mode, "yawvr": mode}, never motion on both. Never raises; an
    unreadable or unknown file gives every motion off (shakers kept on)."""
    p = active_file()
    if not os.path.exists(p):
        act, why = read_active(default)
        return routes_from_active(act), why
    rec = _load_json(p, MAX_FILE)
    if rec is None:
        return routes_from_active("off"), "%s unreadable" % p
    r = rec.get("routes")
    if r is None:
        act, why = read_active(default)
        return routes_from_active(act), why
    if not isinstance(r, dict):
        return routes_from_active("off"), "%s: routes is not an object" % p
    out = {}
    for o in OUTPUTS:
        m = r.get(o, "off")
        if m not in MODES:
            return routes_from_active("off"), "%s: unknown route %r for %s" % (p, m, o)
        out[o] = m
    fixed = one_motion(out)
    if fixed != out:
        return fixed, "%s: motion on both programs is not allowed; SimHub keeps motion, GameLink vibration only" % p
    return out, p


def routes_text(routes, outs=None):
    outs = outs or OUTPUTS
    return ", ".join("%s: %s" % (NAMES[o], MODE_NAMES[o][routes.get(o, "off")]) for o in outs)


def plugin_version(cfg_dir=None):
    """Version tuple of the installed GameLink plugin (from yawvr_plugin.json), () when unknown."""
    rec = _load_json(os.path.join(cfg_dir or config_dir(), "yawvr_plugin.json"), 1 << 16) or {}
    v = str(rec.get("version") or "")
    nums = []
    for part in v.split("-")[0].split("."):
        if not part.isdigit():
            break
        nums.append(int(part))
    return tuple(nums)


def fallback_mode(o):
    """What output o gets when motion moves to the other program: its haptics, or off for a GameLink plugin
    older than 0.4 (it would move the seat on vibration-only posts)."""
    return "haptics" if o == "simhub" or plugin_version() >= ROUTE_MIN_PLUGIN else "off"


def give_motion(routes, o):
    """routes with motion on o; the other program drops to its haptics (fallback_mode)."""
    r = dict(routes)
    r[o] = "motion"
    for other in OUTPUTS:
        if other != o and r.get(other) == "motion":
            r[other] = fallback_mode(other)
    return r


def routes_problem(routes, cfg=None):
    """Why these routes may not be written ("" = they may)."""
    if not isinstance(routes, dict) or set(routes) - set(OUTPUTS):
        return "routes must name only %s" % ", ".join(OUTPUTS)
    inst = installed(cfg)
    for o in OUTPUTS:
        m = routes.get(o, "off")
        if m not in MODES:
            return "unknown choice %r for %s (one of %s)" % (m, NAMES[o], ", ".join(MODES))
        if m != "off" and o not in inst:
            return ("%s is not installed (installed: %s). Install it first"
                    % (NAMES[o], ", ".join(NAMES[x] for x in inst)))
    if routes.get("yawvr", "off") != "off":
        why = switch_problem("yawvr", cfg)
        if why:
            return why
        if routes["yawvr"] == "haptics" and plugin_version() < ROUTE_MIN_PLUGIN:
            return ("vibration only needs GameLink plugin %s or newer (installed: %s); an older plugin would "
                    "move the seat. Update, or use Install YawVR GameLink again"
                    % (".".join(map(str, ROUTE_MIN_PLUGIN)), ".".join(map(str, plugin_version())) or "unknown"))
    if all(routes.get(o) == "motion" for o in OUTPUTS):
        return ("motion can go to one program only (SimHub or YawVR GameLink); the other can still get "
                "haptics (shakers / vibration only)")
    return ""


def write_routes(routes):
    """Write the routes (and "active" for older versions). Refuses what routes_problem refuses."""
    routes = {o: routes.get(o, "off") for o in OUTPUTS}
    why = routes_problem(routes)
    if why:
        raise ValueError(why)
    rec = {"routes": routes, "active": legacy_active(routes), "changed": time.strftime("%Y-%m-%d %H:%M:%S")}
    p = active_file()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rec, f)
        f.write("\n")
    os.replace(tmp, p)
    return p


def route_datagram(motion):
    return json.dumps({"name": ROUTE_NAME, "motion": 1 if motion else 0}, separators=(",", ":")).encode()


class Selector:
    """The tee's view of the routes, read by the tee loop for every post:
      bridge        send the bridge copy (SimHub motion)
      plugin        send the SC Haptics copy (shakers)
      tap_route(n)  None = send motion tap n nothing; True = posts + motion; False = posts, vibration only
      send_to       "simhub", a motion tap name or None: the program with motion (stats line; older callers)
    """

    def __init__(self, motion_taps, log=print, handover=None, poll=None, clock=time.monotonic):
        self.taps = set(motion_taps)
        self.log = log
        self.handover = HANDOVER if handover is None else handover
        self.poll = POLL if poll is None else poll
        self.clock = clock
        self.switches = 0
        self.wanted = {}
        self.eff = {}
        self._until = {}
        self._sig = self._stat()
        routes, why = read_routes()
        self._apply(self._usable(routes, why), why, self.clock(), first=True)

    def _usable(self, routes, why):
        r = dict(routes)
        for o in OUTPUTS:
            if o != "simhub" and r.get(o) != "off" and o not in self.taps:
                self.log("tee: %s is set to %s, but it is not available here (no motion tap %r loaded); it gets nothing"
                         % (NAMES[o], r[o], o))
                r[o] = "off"
        r = one_motion(r)                      # never motion to both (read_routes already does this)
        if r.get("yawvr") == "haptics" and not self._can_hold("yawvr"):
            self.log("tee: %s vibration only needs plugin %s+; this plugin would move the seat, so it gets nothing"
                     % (NAMES["yawvr"], ".".join(map(str, ROUTE_MIN_PLUGIN))))
            r["yawvr"] = "off"
        return r

    def _can_hold(self, o):
        """True when output o can get posts with motion held at 0 (SimHub: shakers only; GameLink: plugin 0.4+)."""
        return o == "simhub" or plugin_version() >= ROUTE_MIN_PLUGIN

    def _apply(self, wanted, why, now, first=False):
        held = []
        for o in OUTPUTS:
            w = wanted.get(o, "off")
            if w == "motion" and not first and self.eff.get(o) != "motion":
                self._until[o] = now + self.handover      # motion turns on: shakers / vibration only meanwhile
                self.eff[o] = "haptics" if self._can_hold(o) else "off"
                held.append(NAMES[o])
            else:
                self._until[o] = 0.0
                self.eff[o] = w
        self.wanted = wanted
        if first:
            self.log("tee: routes %s (%s)" % (routes_text(wanted), why))
        else:
            self.log("tee: routes change -> %s (%s)%s" % (routes_text(wanted), why,
                     "; motion to %s starts after %.1f s (hand-over)" % (" and ".join(held), self.handover)
                     if held else ""))

    @property
    def bridge(self):
        return self.eff.get("simhub") == "motion"

    @property
    def plugin(self):
        return self.eff.get("simhub") in ("motion", "haptics")

    def tap_route(self, name):
        m = self.eff.get(name)
        if name not in OUTPUTS or m in (None, "off"):
            return None
        return m == "motion"

    @property
    def send_to(self):
        for o in OUTPUTS:
            if self.eff.get(o) == "motion":
                return o
        return None

    def _stat(self):
        try:
            st = os.stat(active_file())
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def check(self):
        """Read the file again if it changed; run the hand-over timers. Call every `poll` s."""
        now = self.clock()
        sig = self._stat()
        if sig != self._sig:
            self._sig = sig
            routes, why = read_routes()
            wanted = self._usable(routes, why)
            if wanted != self.wanted:
                self.switches += 1
                self._apply(wanted, why, now)
        for o in OUTPUTS:
            if self._until.get(o) and now >= self._until[o]:
                self._until[o] = 0.0
                self.eff[o] = self.wanted.get(o, "off")
                self.log("tee: hand-over done: %s gets %s" % (NAMES[o], MODE_NAMES[o][self.eff[o]]))

    def watch(self, stop=None):
        while stop is None or not stop.is_set():
            try:
                self.check()
            except Exception as e:  # noqa: BLE001  keep the last state; never stop the tee
                self.log("tee: motion output check failed (%s: %s); keeping %s"
                         % (type(e).__name__, e, routes_text(self.eff)))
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
    routes, _w = read_routes()
    print("routes:                   %s" % routes_text(routes, inst))
    return 0


if __name__ == "__main__":
    sys.exit(main())
