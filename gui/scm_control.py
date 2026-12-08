"""scm_control.py - the engine behind the control window (gui/sc_control.py). No GUI code here,
so all of it can be tested without a display.

It drives the same launcher (scripts/sc_start.py, imported unchanged) step by step instead of
from a terminal, in the same order and with the same checks:
  pipeline   update check (the window asks first) -> blockers -> scripts -> SimHub's game
             definition -> certificate check -> leftovers stopped -> capture server -> TLS
             self-test -> bridge -> bridge self-test (only while SimHub is NOT running, so
             nothing reaches the rig) -> add-ons -> SimHub (never a second one)
  game       the RSI Launcher starts only when the bridge runs and answers, SimHub runs (not
             stuck), the game is not already running, and you confirmed the rig check
             (E-stop, your hardware's start order, SimHub connected). This replaces the
             terminal's "press Enter".
  after      when StarCitizen.exe closes, the launcher and Wine in the game prefix are closed
             after 30 s (cancellable), like the terminal launcher.
Platforms
  linux      the launcher is scripts/sc_start.py of this repository; SimHub runs under Wine and
             the game through LUG-Helper's sc-launch.sh.
  windows    the launcher is the installed %USERPROFILE%\\sc-motion\\sc_start_win.py (installer
             step 6), whose patch() points sc_start's helpers at Windows (processes, ports,
             certificate tool, SimHub detection; no Wine). SimHub and the RSI Launcher are
             started directly. The window itself runs from the repository folder, the one the
             updates keep current.
Problems are written to the project error log (scm_errlog) by the launcher's own functions:
children's tracebacks, a child that stops, a failed step.

State is read with snapshot() (a copy, thread-safe). Actions run one at a time in a worker
thread (run_task); a second action while one runs is refused with a message.
"""
import collections
import copy
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.dirname(HERE)
SCRIPTS = os.path.join(REPO, "scripts")
COMMON = os.path.join(REPO, "setup", "common")
HOME = os.path.expanduser("~")
# SC_CONTROL_PLATFORM: tests only (exercise the Windows path on Linux with stand-ins)
PLATFORM = os.environ.get("SC_CONTROL_PLATFORM") or ("windows" if os.name == "nt" else "linux")
if PLATFORM == "windows":
    SETTINGS_PATH = os.path.join(os.environ.get("APPDATA") or os.path.join(HOME, "AppData", "Roaming"),
                                 "sc-motion", "control.json")
else:
    SETTINGS_PATH = os.path.join(HOME, ".config", "sc-motion", "control.json")
# Windows: where the installer copied the runtime files (installer step 6)
INSTALL_DIR = os.environ.get("SC_SCM_INSTALL_DIR", os.path.join(HOME, "sc-motion"))
SETTINGS = {"autostart": True, "start_simhub": True, "check_updates": True, "mfd_source": "~/SC-Motion-MFD",
            "start_launcher": True, "wine_cleanup_on_close": False, "simhub_rig_check": True,
            "start_gamelink": False,    # YawVR GameLink with the bridge (only when YawVR is installed)
            "local_telemetry": "ask"}   # ask | on | off: the game's local telemetry switches (scm_ltcheck)
CAPTURE_RESTART_TEXT = (
    "Star Citizen is running and the capture server is up (pid %s). Restarting the capture server cuts the "
    "game's motion connection, and the game does not reconnect: no motion and no shaker effects for the rest "
    "of this game session (seen on 21 Nov).\n\nKeep capture server: only the bridge and the add-ons start "
    "again; the game stays connected (recommended).\nRestart everything: only if motion is already lost; "
    "then restart the game too.")
def _collect_folder():
    """Collect logs output. Windows: %LOCALAPPDATA%\\sc-motion\\collected-logs, outside the program folder, so the
    zips survive an uninstall (the uninstaller keeps logs unless asked). Linux: <bridge folder>/logs (git-ignored)."""
    if os.environ.get("SC_MOTION_LOGS_FOLDER"):
        return os.environ["SC_MOTION_LOGS_FOLDER"]
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        return os.path.join(base, "sc-motion", "collected-logs")
    return os.path.join(REPO, "logs")


LOGS_FOLDER = _collect_folder()   # Collect logs (Logs card)
LOGS_PREFIX = "sc-motion-logs_"
LOGS_KEEP = 10              # collections kept in LOGS_FOLDER (older ones are removed)
LOG_COPY_MAX = 10_000_000   # bytes per file; a bigger log is copied from its end
SECRET_EXT = (".crt", ".key", ".pem", ".pfx", ".p12", ".orig")   # never collected, wherever they are
GAME_CHANNELS = ("LIVE", "PTU", "EPTU", "TECH-PREVIEW", "HOTFIX")
HB_STALL = 5.0          # seconds without a bridge status line while the bridge runs = not responding
ANSWER_WAIT = 6.0       # before the launch notes: how long a just-started bridge may take to answer (CW-2)
TASK_NAMES = {"start": "starting the motion pipeline", "stop": "stopping the motion pipeline",
              "simhub": "starting SimHub", "simhub-restart": "ending the stuck SimHub and starting it again",
              "game": "starting the RSI Launcher", "repair": "repairing", "wine": "cleaning up Wine",
              "update-check": "checking for updates", "update": "updating", "mfd-install": "installing the MFD add-on", "mfd-remove": "removing the MFD add-on",
              "mfd-connect": "restarting the bridge for the MFD", "lt": "setting the local telemetry switches",
              "yawvr-add": "installing YawVR GameLink (early alpha)", "gamelink": "starting YawVR GameLink",
              "connector-fetch": "getting the D-BOX connector from D-BOX's Motion Core download",
              "7zip": "installing 7-Zip"}


def load_settings(path=SETTINGS_PATH):
    s = dict(SETTINGS)
    try:
        with open(path, encoding="utf-8") as f:
            saved = json.load(f)
        for k, v in saved.items():
            if k in SETTINGS and isinstance(v, type(SETTINGS[k])):
                s[k] = v
    except (OSError, ValueError, AttributeError):
        pass
    return s


def save_settings(s, path=SETTINGS_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({k: s[k] for k in SETTINGS if k in s}, f, indent=1)
    os.replace(tmp, path)


def load_registry(dev, profile, path=None, platform=None):
    """The window's cards (gui/panels.json) -> [entry] in order: the public cards, then (developer
    mode) the profile's cards, each placed after the card its "after" names. Entries whose module
    file is missing, or whose "platforms" list does not name this platform, are dropped. No Qt
    here, so sc_control.py --check works without PySide6."""
    platform = platform or PLATFORM
    with open(path or os.path.join(HERE, "panels.json"), encoding="utf-8") as f:
        entries = [dict(e) for e in json.load(f)["panels"] if e.get("tier", "public") == "public"
                   and platform in e.get("platforms", (platform,))]
    if dev and profile is not None:
        for e in getattr(profile, "PANELS", []):
            e = dict(e, tier="dev")
            ids = [x["id"] for x in entries]
            pos = ids.index(e["after"]) + 1 if e.get("after") in ids else len(entries)
            entries.insert(pos, e)
    out = []
    for e in entries:
        p = e["module"] if os.path.isabs(e["module"]) else os.path.join(REPO, e["module"])
        if os.path.isfile(p):
            out.append(dict(e, path=p))
    return out


class LauncherMissing(Exception):
    """The Windows launcher is not installed (no %USERPROFILE%\\sc-motion\\sc_start_win.py)."""


def load_launcher(profile=None, platform=None):
    """Linux: import scripts/sc_start.py (unchanged). Windows: import the installed
    sc_start_win.py and let it patch sc_start for Windows. A profile may adjust it (developer tee)."""
    platform = platform or PLATFORM
    if platform == "windows":
        if not os.path.isfile(os.path.join(INSTALL_DIR, "sc_start_win.py")):
            raise LauncherMissing("the motion pipeline is not installed in %s: run setup\\windows\\Install-SCMotion.ps1 "
                                  "-Apply from this repository folder first" % INSTALL_DIR)
        if INSTALL_DIR in sys.path:
            sys.path.remove(INSTALL_DIR)
        sys.path.insert(0, INSTALL_DIR)    # the installed copies first (sc_start, winproc, scm_*)
        import sc_start_win
        sc_start = sc_start_win.for_control_window()
        if profile is not None and hasattr(profile, "configure_launcher"):
            sc_start = profile.configure_launcher(sc_start) or sc_start
        return sc_start
    if SCRIPTS not in sys.path:
        sys.path.insert(0, SCRIPTS)
    import sc_start
    if profile is not None and hasattr(profile, "configure_launcher"):
        sc_start = profile.configure_launcher(sc_start) or sc_start
    return sc_start


# ------------------------------------------------------------------ bridge heartbeat
LOG_TIME = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),(\d{3}) (.*)$")
STATUS_RE = re.compile(r"^active=(\d) seat=(\d) g=([-\d.]+)")
TEE_RE = re.compile(r"^tee: rx=(\d+)")


def _line_time(line):
    m = LOG_TIME.match(line)
    if not m:
        return None, line
    try:
        t = time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")) + int(m.group(2)) / 1000.0
    except ValueError:
        return None, m.group(3)
    return t, m.group(3)


def heartbeat(path, now=None, tail_bytes=24000):
    """Read the end of the bridge log. -> {"seen": bool, "age", "active", "seated", "rx", "rx_rate",
    "seq": time of the last status line}. The bridge prints a status line every second ("print"
    mode) and the tee a packet count every 10 s."""
    now = time.time() if now is None else now
    hb = {"seen": False, "age": None, "active": False, "seated": False, "rx": None, "rx_rate": None, "seq": None}
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - tail_bytes))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return hb
    tees = []
    for line in reversed(lines):
        lm = LOG_TIME.match(line)
        if not lm:
            continue
        text = lm.group(3)
        ms = STATUS_RE.match(text) if hb["seq"] is None else None
        mt = TEE_RE.match(text) if len(tees) < 2 else None
        if not ms and not mt:
            continue                      # the time is parsed only for the lines that are used
        t, _ = _line_time(line)
        if t is None:
            continue
        if ms:
            hb.update(seen=True, seq=t, age=max(0.0, now - t), active=ms.group(1) == "1", seated=ms.group(2) == "1")
        if mt:
            tees.append((t, int(mt.group(1))))
        if hb["seq"] is not None and len(tees) >= 2:
            break
    if tees:
        hb["rx"] = tees[0][1]
        if len(tees) == 2 and tees[0][0] > tees[1][0] and tees[0][1] >= tees[1][1]:
            hb["rx_rate"] = round((tees[0][1] - tees[1][1]) / (tees[0][0] - tees[1][0]), 1)
    return hb


def bridge_light(alive, hb, now_ok=True):
    """-> (light, text) for the heartbeat indicator."""
    if not alive:
        return "off", "not running"
    if not hb["seen"] or hb["age"] is None:
        return "amber", "running; waiting for its first status line"
    if hb["age"] > HB_STALL:
        return "red", "NOT RESPONDING: no status line for %.0f s" % hb["age"]
    rate = " (%s packets/s from the game)" % hb["rx_rate"] if hb.get("rx_rate") else ""
    if hb["active"]:
        return "green", "telemetry flowing%s; %s" % (rate, "seated" if hb["seated"] else "not seated (motion gated)")
    return "blue", "running and answering; no game telemetry yet" + rate


def mtime(path):
    """Modification time, or 0 for a file that was removed meanwhile (logs come and go)."""
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _gone(pid):
    """The process has exited (a zombie counts as gone)."""
    if not os.path.isdir("/proc"):
        return True                        # only used for Wine orphans, which Windows never has
    try:
        with open("/proc/%d/stat" % pid) as f:
            return f.read().rsplit(")", 1)[1].split()[0] == "Z"
    except (OSError, IndexError):
        return True


# ------------------------------------------------------------------ the engine
class Control:
    def __init__(self, sc, platform="linux", settings=None, profile=None, clock=time.time):
        self.sc = sc
        self.platform = platform
        self.settings = settings if settings is not None else load_settings()
        self.profile = profile
        self.clock = clock
        self.lock = threading.RLock()
        self.lines = collections.deque(maxlen=2000)
        self.nline = 0
        self.task = None
        self.stop_event = threading.Event()
        self.monitor_thread = None
        self.child_warned = set()
        self.addons_warned = set()
        self.game_seen = False
        self.started_at = None            # when this window last started the bridge (stop notes are newer)
        self.answer_wait = ANSWER_WAIT
        self.settings_path = SETTINGS_PATH
        self.st = {
            "pipeline": "idle",          # idle | starting | running | needs_decision | failed | stopped
            "pipeline_detail": "",
            "steps": [],                 # [(name, "ok"|"warn"|"fail"|"run"|"decide", text)]
            "decision": None,            # {"kind": "cert", "text": ...}
            "cert": {"check": None, "selftest": None, "text": "not checked yet", "light": "off", "override": False},
            "bridge": {"light": "off", "text": "not running", "alive": False, "external": [], "hb": {}},
            "server": {"alive": False},
            "selftest": None,
            "simhub": {"state": "none", "pids": [], "text": "not running", "light": "off"},
            "game": {"game": False, "launcher": False, "text": "not running", "light": "off"},
            "addons": [],
            "rig_confirmed": False,
            "wine": None,                 # last Wine clean-up: {"ok", "text", "time"}
            "motion_changed": False,
            "repair": None,
            "updates": None,              # list of app records (public view) after a check
            "task": None,
        }
        self._updates = []
        self._problems_logged = set()
        sc.say = self.say
        sc.ESPEAK = None              # no spoken messages: everything is shown in the window

    # ---- output
    def say(self, text, speak=False):  # noqa: ARG002  speak: accepted from sc_start's calls, never spoken
        line = "%s %s" % (time.strftime("%H:%M:%S"), text)
        with self.lock:
            self.lines.append(line)
            self.nline += 1
        try:
            print(line, flush=True)
        except (OSError, ValueError):
            pass

    def lines_since(self, n):
        """-> (new count, [lines after n])."""
        with self.lock:
            total = self.nline
            k = min(total - n, len(self.lines))
            return total, list(self.lines)[-k:] if k > 0 else []

    def snapshot(self):
        with self.lock:
            return copy.deepcopy(self.st)

    def _set(self, **kw):
        with self.lock:
            self.st.update(kw)

    def _step(self, name, status, text):
        with self.lock:
            steps = [s for s in self.st["steps"] if s[0] != name]
            steps.append((name, status, text))
            self.st["steps"] = steps
        self.say("%s: %s" % (name, text))

    # ---- one pipeline at a time (CW-1): sc_start.py PIPELINE OWNER
    def claim(self, program="sc-control", wait=0.0):
        """Become the program that runs the motion pipeline. -> (True, None) or (False, owner info). A launcher
        without the lock (an older install) -> (True, None): nothing is detected, as before."""
        fn = getattr(self.sc, "claim_pipeline", None)
        if not callable(fn):
            return True, None
        return fn(program, wait)

    def release(self):
        fn = getattr(self.sc, "release_pipeline", None)
        if callable(fn):
            fn()

    def owner_text(self, info):
        fn = getattr(self.sc, "owner_text", None)
        return fn(info) if callable(fn) else "another program"

    # ---- tasks
    def busy(self):
        return self.task is not None

    def run_task(self, name, fn, *args, **kw):
        """Run fn in a worker thread. -> False (with a message) if another task runs."""
        with self.lock:
            if self.stop_event.is_set():
                self.say("not started (%s): the window is closing" % TASK_NAMES.get(name, name))
                return False
            if self.task is not None:
                self.say("busy (%s); try again when it has finished" % TASK_NAMES.get(self.task, self.task))
                return False
            self.task = name
            self.st["task"] = TASK_NAMES.get(name, name)

        def body():
            try:
                fn(*args, **kw)
            except Exception as e:  # noqa: BLE001  recorded, the window keeps running
                self.say("ERROR while %s: %s: %s" % (TASK_NAMES.get(name, name), type(e).__name__, e))
                EL = getattr(self.sc, "EL", None)
                if EL is not None and EL.current() is not None:
                    EL.report("crash", e)
            finally:
                with self.lock:
                    self.task = None
                    self.st["task"] = None
        threading.Thread(target=body, daemon=True, name="sc-control-" + name).start()
        return True

    def wait_idle(self, timeout=None):
        end = None if timeout is None else time.time() + timeout
        while self.task is not None and (end is None or time.time() < end):
            time.sleep(0.05)
        return self.task is None

    # ---- probing (cheap, the monitor calls it every 2 s)
    def probe(self):
        sc = self.sc
        now = self.clock()
        game = bool(sc.scan(sc.GAME_EXE))
        # Each scan walks every process. While the game runs nothing uses the launcher state (the
        # card and the close-after-game read it only once the game is gone), so those walks are
        # skipped for the whole flight.
        lpids = [] if game else sorted({p for p, _ in sc.scan(sc.LAUNCHER_EXE)} | set(sc.gamescope_for_launcher()))
        launcher = True if game else bool(lpids)
        if game:
            g = ("green", "Star Citizen is running")
        elif launcher and self.platform == "windows":
            g = ("blue", "RSI Launcher is open, the game is not running (pid %s)" % ", ".join(map(str, lpids[:4])))
        elif launcher:
            g = ("blue", "RSI Launcher is open, the game is not running (pid %s). No launcher window? "
                         "Restart it, or end it with Wine clean-up." % ", ".join(map(str, lpids[:4])))
        else:
            g = ("off", "not running")
        sh_state, pids = sc.simhub_state()
        if sh_state == "running" and len(pids) > 1:
            s = ("amber", "%d SimHub processes are running (pids %s); one can hold the plugin's port" % (len(pids), ", ".join(map(str, pids))))
        elif sh_state == "running":
            s = ("green", "running (pid %s)" % pids[0])
        elif sh_state == "stuck":
            s = ("red", "ORPHAN: SimHubWPF.exe (pid %s) is listed but its Wine server is gone; it has no window "
                        "and does nothing" % ", ".join(map(str, pids)))
        else:
            s = ("off", "not running")
        brg = sc.STATE.get("bridge")
        srv = sc.STATE.get("server")
        ours = brg is not None and brg.poll() is None
        external = [] if ours else [pid for pid, _ in sc.scan(*sc.BRIDGE_NEEDLES)]
        alive = ours or bool(external)
        hb = heartbeat(os.path.join(sc.LOG_DIR, "bridge.log"), now)
        light, text = bridge_light(alive, hb)
        if external:
            text += " (started outside this window, pid %s)" % ", ".join(map(str, external))
        addons = [(name, proc.poll() is None) for proc, name, _log in sc.STATE.get("addons", [])]
        with self.lock:
            self.st["game"] = {"game": game, "launcher": launcher, "light": g[0], "text": g[1]}
            self.st["simhub"] = {"state": sh_state, "pids": pids, "light": s[0], "text": s[1]}
            self.st["bridge"] = {"light": light, "text": text, "alive": alive, "ours": ours, "external": external, "hb": hb}
            self.st["server"] = {"alive": srv is not None and srv.poll() is None}
            self.st["addons"] = addons
        return self.snapshot()

    def watch_children(self):
        """Children that stopped by themselves are recorded once (error log)."""
        sc = self.sc
        if self.st["pipeline"] != "running" or getattr(self, "_restarting", False) or getattr(self, "_stopping", False):
            return      # a bridge / MFD restart or a stop of our own is not a child that stopped by itself
        for key, name, log in (("bridge", "bridge", "bridge.log"), ("server", "capture server", "capture_server.log")):
            p = sc.STATE.get(key)
            if p is not None and p.poll() is not None and key not in self.child_warned:
                self.child_warned.add(key)
                note = self._stop_note(p)
                if note:
                    self._stopped_by_other(name, p, note)
                    continue
                self.say("WARNING: the %s has stopped (exit code %s); motion output has stopped. Use Restart "
                         "motion in this window (the game can keep running)." % (name, p.returncode))
                sc.child_stopped(p, name, os.path.join(sc.LOG_DIR, log))
                self._set(pipeline="failed", pipeline_detail="the %s stopped" % name)
        self.addons_warned = sc.check_addons(self.addons_warned)

    def _stop_note(self, proc):
        fn = getattr(self.sc, "stop_note_for", None)
        if not callable(fn):
            return None
        try:
            return fn(proc.pid, since=self.started_at)
        except Exception:  # noqa: BLE001  a note that cannot be read = no note
            return None

    def _stopped_by_other(self, name, proc, note):
        """CW-1: another program stopped our bridge / capture server on purpose (its stop note names the pid).
        Not a crash: said plainly, recorded as a warning, and the pipeline shows "stopped"."""
        when = time.strftime("%H:%M:%S", time.localtime(note.get("time") or time.time()))
        text = ("the %s (pid %d) was stopped by another program at %s: %s (pid %s; %s). Motion output has stopped; "
                "use Start motion here when you want it back." % (name, proc.pid, when, note.get("by") or "unknown",
                                                                  note.get("by_pid"), note.get("why") or "no reason given"))
        self.say("NOTE: " + text)
        EL = getattr(self.sc, "EL", None)
        if EL is not None and EL.current() is not None:
            try:
                EL.report("warning", text="control window: " + text)
            except Exception:  # noqa: BLE001
                pass
        self._stop_rest_after_external_stop()
        self._set(pipeline="stopped", pipeline_detail="stopped by another program (%s)" % (note.get("by") or "unknown"))

    def _stop_rest_after_external_stop(self):
        """After another program stopped part of this window's pipeline: stop this window's bridge and add-ons too
        (a bridge without its capture server gets nothing, and its heartbeat would say "running" under a stopped
        pipeline: user, 1 Dec, developer mode, where `stop` does not know the dev bridge). A capture server of
        this window that still runs is kept: the game may be connected to it (Start motion -> Keep)."""
        sc = self.sc
        for proc, name, _log in list(sc.STATE.get("addons", [])):
            if proc.poll() is None:
                self.say("stopping add-on %s (pid %d) too: the pipeline is no longer complete" % (name, proc.pid))
                sc.stop_pid(proc.pid, "add-on %s" % name)
        sc.STATE["addons"] = []
        brg = sc.STATE.get("bridge")
        if brg is not None and brg.poll() is None:
            self.say("stopping this window's bridge (pid %d) too: without its capture server it gets no telemetry" % brg.pid)
            sc.stop_pid(brg.pid, "bridge")
            self.child_warned.add("bridge")
        srv = sc.STATE.get("server")
        if srv is not None and srv.poll() is None:
            self.child_warned.add("server")
            self.say("the capture server (pid %d) keeps running: the game may be connected to it. Start motion -> "
                     "Keep capture server brings motion back" % srv.pid)

    def game_watch(self):
        """Follows the game for the rig check: once the game has run and the launcher is closed,
        the next launch asks for the rig check again. The window never closes the launcher or Wine."""
        g = self.st["game"]
        if g["game"]:
            self.game_seen = True
        elif self.game_seen and not g["launcher"]:
            self.game_seen = False
            self._set(rig_confirmed=False)

    # ---- Wine clean-up (sc_start.py WINE CLEAN-UP): on request only, never by itself
    def wine_supported(self):
        return callable(getattr(self.sc, "wine_leftovers", None)) and callable(getattr(self.sc, "wine_cleanup", None))

    def wine_scan(self):
        """-> {"game": info, "simhub": info} (see sc_start.wine_leftovers), or {} with an older launcher."""
        if not self.wine_supported():
            return {}
        out = {}
        for part in ("game", "simhub"):
            try:
                out[part] = self.sc.wine_leftovers(part)
            except Exception as e:  # noqa: BLE001  one unreadable part must not hide the other
                out[part] = {"end": [], "keep": [], "blocked": "could not be checked (%s)" % e}
        return out

    def wine_cleanup(self, parts):
        """End leftover Wine of parts ("game", "simhub"). The caller has asked first (and, for
        SimHub, had the motion power switched off). -> True when nothing is left."""
        if not self.wine_supported():
            self.say("Wine clean-up needs the updated sc_start.py")
            return False
        ok, lines = True, []
        for part in parts:
            label = "game prefix" if part == "game" else "SimHub's prefix"
            try:
                done = bool(self.sc.wine_cleanup(part))
            except Exception as e:  # noqa: BLE001
                self.say("Wine clean-up of the %s failed: %s" % (label, e))
                done = False
            ok = ok and done
            lines.append("%s: %s" % (label, "clean" if done else "NOT clean (see the messages)"))
        self._set(wine={"ok": ok, "text": "; ".join(lines), "time": time.time()})
        self.probe()
        return ok

    def start_monitor(self, every=2.0):
        def loop():
            while not self.stop_event.is_set():
                try:
                    self.probe()
                    self.watch_children()
                    self.game_watch()
                except Exception as e:  # noqa: BLE001
                    self.say("status check failed (%s: %s)" % (type(e).__name__, e))
                self.stop_event.wait(every)
        self.monitor_thread = threading.Thread(target=loop, daemon=True, name="sc-control-monitor")
        self.monitor_thread.start()

    # ---- the pipeline
    def _capture_serves_game(self):
        """-> True while Star Citizen runs and a capture server is up (ours or kept): stopping it now would cut
        the game's motion connection for the rest of the game session."""
        sc = self.sc
        if not sc.scan(sc.GAME_EXE):
            return False
        srv = sc.STATE.get("server")
        return (srv is not None and srv.poll() is None) or bool(sc.scan(*sc.CAPTURE_NEEDLES))

    def _fail(self, msg, trace=""):
        self._step("stopped", "fail", msg)
        EL = getattr(self.sc, "EL", None)
        if EL is not None and EL.current() is not None:
            EL.report("error", text=msg, trace=trace)
        try:
            if self._capture_serves_game():
                # CW-3: a failed bridge (re)start must not take the game's capture server with it
                self._stop_bridge_and_addons()
                self._step("capture server", "warn", "kept running: Star Citizen is connected to it. Fix the problem, "
                                                     "then Restart motion -> Keep capture server")
            else:
                self.sc.cleanup()
        except Exception as e:  # noqa: BLE001  the state below must still be set
            self.say("cleanup after the failure did not finish (%s: %s)" % (type(e).__name__, e))
        self._set(pipeline="failed", pipeline_detail=msg)
        return False

    def _wait(self, check, proc, name, logname, timeout):
        end = time.monotonic() + timeout
        log = os.path.join(self.sc.LOG_DIR, logname)
        while time.monotonic() < end:
            if proc.poll() is not None:
                t = self.sc.tail(log)
                return self._fail("%s exited during start-up (code %s); log %s" % (name, proc.returncode, log),
                                  "last lines of %s:\n%s" % (log, t))
            if check():
                return True
            time.sleep(0.25)
        t = self.sc.tail(log)
        return self._fail("%s did not become ready within %d s; log %s" % (name, timeout, log),
                          "last lines of %s:\n%s" % (log, t))

    def cert_check(self):
        rc, out = self.sc.run_lmcert("check")
        last = out.splitlines()[-1] if out else ""
        if rc is None:
            light, text = "amber", "not checked (%s)" % out
        elif rc == 0:
            light, text = "green", "installed correctly: " + last
        elif rc == 9:
            light, text = "amber", "WARN: " + last
        else:
            light, text = "red", "FAIL (sc_lmcert exit %s): %s" % (rc, last)
        with self.lock:
            self.st["cert"].update(check=rc, text=text, light=light, out=out)
        return rc

    def connector_check(self):
        """D-BOX connector version (sc_lmcert.py connector, read-only). -> (rc, text); rc None = not
        checked (older certificate tool). Never blocks the start: a FAIL is shown as a warning."""
        try:
            rc, out = self.sc.run_lmcert("connector")
        except Exception as e:  # noqa: BLE001
            return None, "not checked (%s)" % e
        if rc not in (0, 9, 10):
            return None, "not checked"
        last = out.splitlines()[-1] if out else ""
        text = last.split(": ", 1)[1] if last.startswith("CONNECTOR ") and ": " in last else last
        if rc == 10:
            text = "NOT WORKING: " + text
        with self.lock:
            self.st["connector"] = {"check": rc, "text": text}
        return rc, text

    def start_pipeline(self, override_cert=False, capture=None):
        """The start-up steps. An unexpected error in any step stops what was started (bridge,
        capture server, add-ons) and leaves the pipeline "failed", never "starting".
        capture: None = ask when Star Citizen runs and a capture server is already up (decision
        "capture_restart"); "keep" = use that capture server, start only the bridge and the add-ons;
        "restart" = stop and start it (you chose to, knowing the game will not reconnect)."""
        try:
            return self._start_pipeline(override_cert, capture)
        except Exception as e:  # noqa: BLE001
            import traceback
            trace = traceback.format_exc()
            if self.st["pipeline"] == "running":
                # The bridge is up and answering; only a later step (SimHub) failed. Motion keeps
                # running: stopping it here would be worse than the failed step.
                self._step("after start", "warn", "%s: %s (motion keeps running)" % (type(e).__name__, e))
                EL = getattr(self.sc, "EL", None)
                if EL is not None and EL.current() is not None:
                    EL.report("error", text="control window: a step after the bridge start failed: %s" % e, trace=trace)
                return True
            return self._fail("start-up stopped by an error: %s: %s" % (type(e).__name__, e), trace)

    def capture_running_with_game(self):
        """-> pids of capture servers while StarCitizen.exe runs ([] when either is not running)."""
        sc = self.sc
        if not sc.scan(sc.GAME_EXE):
            return []
        return [pid for pid, _cmd in sc.scan(*sc.CAPTURE_NEEDLES)]

    def _ask_capture(self, pids, override_cert):
        self._step("capture server", "decide", "Star Citizen is running and the capture server is up: keep it or restart it?")
        self._set(pipeline="needs_decision", decision={
            "kind": "capture_restart", "override_cert": bool(override_cert),
            "text": CAPTURE_RESTART_TEXT % ", ".join(map(str, pids))})
        self.say("CAPTURE SERVER RUNNING WITH THE GAME: choose Keep capture server or Restart everything in the window")
        return False

    def _start_pipeline(self, override_cert=False, capture=None):
        sc = self.sc
        self.child_warned = set()
        self._set(pipeline="starting", pipeline_detail="", steps=[], decision=None, selftest=None, mfd_needs_bridge=False)
        os.makedirs(sc.LOG_DIR, exist_ok=True)
        blockers = sc.scan(*sc.BLOCKER_NEEDLES)
        if blockers:
            return self._fail("a recorder, replay tool or old bridge is running: %s. Stop it first." %
                              "; ".join("pid %d %s" % b for b in blockers))
        for p in (sc.CAPTURE_SCRIPT, sc.BRIDGE_SCRIPT, sc.BRIDGE_CMD[2]):
            if not os.path.exists(p):
                return self._fail("missing %s" % p)
        cap_pids = self.capture_running_with_game()
        if cap_pids and capture is None:
            return self._ask_capture(cap_pids, override_cert)
        keep = capture == "keep" and bool(sc.scan(*sc.CAPTURE_NEEDLES))
        if hasattr(sc, "motion_outputs"):      # SimHub / YawVR (testing branch); sets LM_SIMDEF without SimHub
            try:
                self._step("outputs", "ok", sc.motion_outputs()[2])
            except Exception as e:  # noqa: BLE001
                self._step("outputs", "warn", "motion outputs not read (%s)" % e)
        pkt, _, layout = sc.bridge_layout()
        if pkt is None:
            return self._fail("SimHub game definition: " + layout)
        self._step("layout", "ok", layout)
        rc = self.cert_check()
        cert_ok = rc in (0, 9, None)
        if not cert_ok and not override_cert:
            self._step("certificate", "decide", self.st["cert"]["text"])
            self._set(pipeline="needs_decision", decision={
                "kind": "cert", "text": "The certificate check failed: the game will probably reject the capture "
                                        "server, so motion telemetry and shaker effects may be disabled.\n\n%s\n\n"
                                        "Repair puts your working certificate back (backups first; game closed). "
                                        "Continue starts with motion possibly disabled." % self.st["cert"]["text"]})
            self.say("CERTIFICATE CHECK FAILED: choose Repair or Continue in the window")
            return False
        with self.lock:
            self.st["cert"]["override"] = not cert_ok
        self._step("certificate", "ok" if rc == 0 else "warn", self.st["cert"]["text"])
        crc, ctext = self.connector_check()
        if crc is not None:
            self._step("connector", "ok" if crc == 0 else "warn", ctext)
        addons = sc.addon_commands()
        if callable(getattr(sc, "stop_leftovers", None)):
            # this window holds the pipeline lock, so these really are leftovers (their owner has exited)
            sc.stop_leftovers(keep, addons, "left over from an earlier run (control window start)")
        else:
            for needles, name in ((sc.BRIDGE_NEEDLES, "bridge"), (sc.CAPTURE_NEEDLES, "capture server")):
                if keep and name == "capture server":
                    continue
                for pid, _cmd in sc.scan(*needles):
                    self.say("stopping leftover %s (pid %d)" % (name, pid))
                    sc.stop_pid(pid, name)
            for pid, name in sc.addon_leftovers(addons):
                self.say("stopping leftover add-on %s (pid %d)" % (name, pid))
                sc.stop_pid(pid, "add-on %s" % name)
        busy = [x for x in ((None if keep else sc.listening("tcp", sc.CAPTURE_PORT_TCP)),
                            sc.listening("udp", sc.BRIDGE_PORT_UDP)) if x]
        if busy:
            return self._fail("port %d/tcp or %d/udp is still in use by something else: %s" % (
                sc.CAPTURE_PORT_TCP, sc.BRIDGE_PORT_UDP, "; ".join(busy)))
        if keep:
            kept = [pid for pid, _cmd in sc.scan(*sc.CAPTURE_NEEDLES)]
            self._step("capture server", "ok", "kept running (pid %s): the game stays connected" % ", ".join(map(str, kept)))
            self._step("TLS self-test", "ok", "skipped: the capture server was kept (it already served the game)")
            return self._start_bridge_part(override_cert)
        srv, _ = sc.start_logged(sc.CAPTURE_CMD, "capture server", "capture_server.log")
        sc.STATE["server"] = srv
        if not self._wait(lambda: sc.listening("tcp", sc.CAPTURE_PORT_TCP), srv, "capture server", "capture_server.log", 15):
            return False
        self._step("capture server", "ok", "listening on 127.0.0.1:%d" % sc.CAPTURE_PORT_TCP)
        rc, out = sc.run_lmcert("selftest")
        last = out.splitlines()[-1] if out else ""
        with self.lock:
            self.st["cert"]["selftest"] = rc
        if rc not in (0, None):
            if not override_cert:
                self.sc.cleanup()
                self._step("TLS self-test", "decide", "FAIL: %s" % last)
                self._set(pipeline="needs_decision", decision={
                    "kind": "cert", "text": "The TLS self-test failed: the capture server does not validate against "
                                            "the certificate the game trusts.\n\n%s" % last})
                return False
            self._step("TLS self-test", "warn", "FAIL (continuing as you chose): %s" % last)
        else:
            self._step("TLS self-test", "ok" if rc == 0 else "warn", last or "skipped")
        return self._start_bridge_part(override_cert, addons)

    def _start_bridge_part(self, override_cert=False, addons=None):  # noqa: ARG002
        """Bridge, its self-test, add-ons, SimHub: the part of the start that never touches the capture server."""
        sc = self.sc
        if addons is None:
            addons = sc.addon_commands()
        self.started_at = time.time()
        brg, _ = sc.start_logged(sc.BRIDGE_CMD, "bridge", "bridge.log")
        sc.STATE["bridge"] = brg
        if not self._wait(lambda: sc.listening("udp", sc.BRIDGE_PORT_UDP), brg, "bridge", "bridge.log", 10):
            return False
        self._step("bridge", "ok", "listening on UDP %d (%s)" % (sc.BRIDGE_PORT_UDP, os.path.basename(sc.BRIDGE_CMD[2])))
        sh_state, _ = sc.simhub_state()
        game = bool(sc.scan(sc.GAME_EXE))
        active_out = None
        if hasattr(sc, "output_selftest"):     # testing branch: test the ACTIVE motion output's path
            try:
                active_out = sc.motion_outputs()[1]
            except Exception:  # noqa: BLE001
                active_out = None
        if active_out not in (None, "simhub"):
            ok, msg = sc.output_selftest(active_out, sh_state == "running", game)
            if ok is False:
                return self._fail("bridge self-test failed: " + msg)
            self._step("bridge self-test", "ok" if ok else "warn", msg)
            self._set(selftest="passed" if ok else "skipped")
        elif sh_state == "running":
            self._step("bridge self-test", "warn", "skipped: SimHub already owns UDP %d" % sc.SIMHUB_PORT_UDP)
            self._set(selftest="skipped")
        else:
            ok, msg = sc.selftest(expect_zero=not game)
            if ok is False:
                return self._fail("bridge self-test failed: " + msg)
            self._step("bridge self-test", "ok" if ok else "warn", msg)
            self._set(selftest="passed" if ok else "skipped")
        sc.start_addons(addons)
        self._bridge_taps = self._tap_ports()
        if addons:
            self._step("add-ons", "ok", "started: %s" % ", ".join(n for n, _ in addons))
        self._set(pipeline="running", pipeline_detail="")
        simhub_out = True
        if hasattr(sc, "motion_outputs"):
            try:
                simhub_out = "simhub" in sc.motion_outputs()[0]
            except Exception:  # noqa: BLE001
                simhub_out = True
        if simhub_out and not os.path.exists(sc.HAPTICS_DLL):     # YawVR only: SimHub's plugin is not used
            self._step("SC Haptics plugin", "warn", "not installed in SimHub; motion works, shaker effects will not")
        if not simhub_out:
            self._step("SimHub", "ok", "not one of your motion outputs (YawVR only); not started")
        elif self.settings.get("start_simhub", True):
            if sh_state == "none":
                self.start_simhub()
            elif sh_state == "stuck":
                self._step("SimHub", "decide", "an orphan SimHub process is in the way: use End orphan and restart")
            else:
                self._step("SimHub", "ok", "already running; not starting another one")
                self.active_game_check()
        if self.settings.get("start_gamelink", False) and "yawvr" in self.installed_outputs():
            self.start_gamelink()       # after the self-test: it listens on the YawVR tap port itself
        return True

    def _cleanup_quietly(self, why):
        """Stop the pipeline on purpose: the child watcher must not report the stopped bridge as a crash (VM test
        2026-12-02: Repair showed "WARNING: the bridge has stopped (exit code 1)")."""
        self._stopping = True
        try:
            self.sc.cleanup()
            self._set(pipeline="stopped", pipeline_detail=why)
        finally:
            self._stopping = False

    def stop_pipeline(self, why="stopped from the window"):
        self._cleanup_quietly(why)
        self._set(pipeline="stopped", pipeline_detail=why, steps=[], selftest=None)
        self.say("bridge and capture server stopped (%s); SimHub left running" % why)

    def restart_pipeline(self, override_cert=False, capture=None):
        """Restart motion. With Star Citizen running and a capture server up, nothing is stopped until you
        chose (decision "capture_restart"): "keep" restarts only the bridge and the add-ons."""
        cap_pids = self.capture_running_with_game()
        if cap_pids and capture is None:
            return self._ask_capture(cap_pids, override_cert)
        if cap_pids and capture == "keep":
            if self.st.get("pipeline") == "running":
                return self.restart_bridge_for_addons("Restart motion (capture server kept)")
            self._stop_bridge_and_addons()
            return self.start_pipeline(override_cert, capture="keep")
        self.sc.cleanup()
        return self.start_pipeline(override_cert, capture="restart")

    def _stop_bridge_and_addons(self):
        sc = self.sc
        for proc, name, _log in list(sc.STATE.get("addons", [])):
            if proc.poll() is None:
                self.say("stopping add-on %s (pid %d); the capture server keeps running" % (name, proc.pid))
                sc.stop_pid(proc.pid, "add-on %s" % name)
        sc.STATE["addons"] = []
        brg, sc.STATE["bridge"] = sc.STATE.get("bridge"), None
        if brg is not None and brg.poll() is None:
            self.say("stopping the bridge (pid %d); the capture server keeps running" % brg.pid)
            sc.stop_pid(brg.pid, "bridge")

    # ---- SimHub
    def _active_game_result(self):
        """-> (status, text) of SimHub's active game (reads SimHub's log; quick)."""
        active = self.sc.simhub_active_game()
        if active is None:
            return "warn", "could not read SimHub's active game; make sure Star Citizen is selected in SimHub"
        if self.sc.SIMDEF_UUID not in active:
            return "warn", ("SimHub's active game is %s, not Star Citizen: select Star Citizen in SimHub's game "
                            "list, or the rig gets nothing" % active)
        return "ok", "Star Citizen"

    def active_game_check(self):
        status, text = self._active_game_result()
        self._step("SimHub game", status, text)
        if status == "warn" and "not Star Citizen" in text:
            self.say("SimHub's active game is not Star Citizen")

    def simhub_game_needs_recheck(self, snap=None):
        """The SimHub card re-checks the active game while this is True: the check ran, it was not
        Star Citizen, and SimHub runs (VM run 2026-12-01: a fresh SimHub starts with its last game and the
        warning never went away after Star Citizen was selected)."""
        snap = snap or self.snapshot()
        step = [st for n, st, _t in snap.get("steps", []) if n == "SimHub game"]
        return bool(step) and step[-1] != "ok" and (snap.get("simhub") or {}).get("state") == "running"

    def recheck_simhub_game(self):
        """Read SimHub's active game again. Writes to the activity log only when the answer changed.
        -> the new status."""
        status, text = self._active_game_result()
        with self.lock:
            old = [s for s in self.st["steps"] if s[0] == "SimHub game"]
        if not old or old[-1][1:] != (status, text):
            self._step("SimHub game", status, text)
        return status

    def start_simhub(self, settle=5.0):
        sc = self.sc
        state, _ = sc.simhub_state()
        if state == "running":
            self._step("SimHub", "ok", "already running; not starting another one")
            return True
        if state == "stuck":
            self._step("SimHub", "decide", "an orphan SimHub process is in the way: use End orphan and restart")
            return False
        try:
            if self.platform == "windows":
                if not os.path.isfile(sc.SIMHUB_EXE):
                    self._step("SimHub", "fail", "SimHub not found: %s (run Install-SCMotion.ps1 -Apply -Select, "
                                                 "or set SC_SIMHUB_DIR)" % sc.SIMHUB_EXE)
                    return False
                subprocess.Popen([sc.SIMHUB_EXE], cwd=os.path.dirname(sc.SIMHUB_EXE), creationflags=sc.DETACHED,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            else:
                env = dict(os.environ, WINEPREFIX=sc.SIMHUB_PREFIX)
                with open(os.path.join(sc.LOG_DIR, "simhub.log"), "ab") as lf:
                    subprocess.Popen([sc.SIMHUB_WINE, sc.SIMHUB_EXE], env=env, stdout=lf, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            self._step("SimHub", "fail", "could not start SimHub (%s)" % e)
            return False
        end = time.monotonic() + 60
        while time.monotonic() < end and sc.simhub_state()[0] != "running":
            time.sleep(1)
        if sc.simhub_state()[0] != "running":
            self._step("SimHub", "fail", "SimHub did not appear within 60 s" + (
                "" if self.platform == "windows" else " (log %s)" % os.path.join(sc.LOG_DIR, "simhub.log")))
            return False
        self._step("SimHub", "ok", "started (it keeps running when this window closes)")
        time.sleep(settle)
        self.active_game_check()
        return True

    def end_orphan_simhub(self, confirmed):
        """End stuck SimHub processes (you confirmed: cabinet OFF, nobody in the rig), then start SimHub."""
        if not confirmed:
            self.say("not confirmed; the orphan SimHub process was left as it is")
            return False
        state, pids = self.sc.simhub_state()
        if state != "stuck":
            self.say("SimHub is not stuck (%s); nothing ended" % state)
            return False
        for pid in pids:
            for sig, wait in ((signal.SIGTERM, 5.0), (signal.SIGKILL, 2.0)):
                try:
                    os.kill(pid, sig)
                except ProcessLookupError:
                    break
                except PermissionError:
                    self._step("SimHub", "fail", "no permission to end pid %d" % pid)
                    return False
                end = time.monotonic() + wait
                while time.monotonic() < end and not _gone(pid):
                    time.sleep(0.2)
                if _gone(pid):
                    break
        state, left = self.sc.simhub_state()
        if state != "none":
            self._step("SimHub", "fail", "could not end the orphan SimHub process (pid %s)" % ", ".join(map(str, left)))
            return False
        self.say("orphan SimHub process ended")
        return self.start_simhub()

    # ---- the game
    def game_gate(self, rig_confirmed=None, snap=None):  # noqa: ARG002  rig_confirmed: old callers
        """-> [reasons the RSI Launcher cannot start now]; empty = may start. Opening the launcher
        is always safe for the rig (no motion before you are spawned in the game, session 32), so
        only a running game or a missing sc-launch.sh stop it. snap: a snapshot the caller has."""
        s = snap if snap is not None else self.snapshot()
        why = []
        if s["game"]["game"]:
            why.append("Star Citizen is already running")
        if not os.path.exists(self.sc.SC_LAUNCH):
            why.append("missing %s" % self.sc.SC_LAUNCH)
        return why

    def await_bridge_answer(self, timeout=None):
        """CW-2: the launcher is started right after the bridge; the monitor (every 2 s) may not have seen the new
        bridge yet, and its first status line takes about a second. Probe now and give a bridge that runs up to
        `timeout` s to answer, so the launch note only reports a real problem. -> the bridge light."""
        timeout = self.answer_wait if timeout is None else timeout
        end = time.monotonic() + timeout
        while True:
            s = self.probe()
            light = s["bridge"]["light"]
            if s["pipeline"] != "running" or light in ("green", "blue") or time.monotonic() >= end:
                return light
            time.sleep(0.25)

    def launch_notes(self, snap=None):
        """Things worth knowing before a launch that do not stop it."""
        s = snap if snap is not None else self.snapshot()
        notes = []
        if s["pipeline"] != "running":
            notes.append("the motion bridge is not running: start it before the game for motion and shaker effects")
        elif s["bridge"]["light"] in ("off", "red", "amber"):
            notes.append("the bridge is not answering (%s)" % s["bridge"]["text"])
        if s["simhub"]["state"] != "running":
            notes.append("SimHub is not running" + (" (orphan process)" if s["simhub"]["state"] == "stuck" else ""))
        return notes

    def launch_game(self, rig_confirmed=None):  # noqa: ARG002
        why = self.game_gate(rig_confirmed)
        if why:
            self.say("RSI Launcher not started: " + "; ".join(why))
            return False
        self._set(rig_confirmed=True)
        if self.platform == "windows":
            try:
                p = subprocess.Popen([self.sc.SC_LAUNCH], cwd=os.path.dirname(self.sc.SC_LAUNCH),
                                     creationflags=self.sc.DETACHED, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            except OSError as e:
                self.say("could not start the RSI Launcher (%s)" % e)
                return False
            self.say("started the RSI Launcher (pid %d); launch Star Citizen from it" % p.pid)
        else:
            for n in self.lt_before_launch():
                self.say("note: " + n)
            try:
                p = subprocess.Popen([self.sc.SC_LAUNCH], cwd=self.sc.GAME_PREFIX, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True)
            except OSError as e:
                self.say("could not start sc-launch.sh (%s)" % e)
                return False
            self.say("started sc-launch.sh (pid %d); its own log is sc-launch.log in the game prefix" % p.pid)
        self.await_bridge_answer()
        for n in self.launch_notes():
            self.say("note: " + n)
        if not self.st["cert"].get("check") in (0, 9, None):
            self.say("REMINDER: the certificate check failed; motion telemetry may be disabled")
        return True

    # ---- the game's local telemetry (LT, gRPC 127.0.0.1:2942): Linux only (LUG-Helper sc-launch.sh)
    def _lt(self):
        if self.platform == "windows":
            return None
        lt = getattr(self, "_lt_state", None)
        if lt is None:
            try:
                import scm_ltcheck
                lt = self._lt_state = scm_ltcheck.LtState(self.sc)
            except Exception as e:  # noqa: BLE001  an optional check must never stop the window
                self.say("local telemetry check not available (%s)" % e)
                self._lt_state = False
                return None
        return lt or None

    def lt_want(self):
        return {"on": True, "off": False}.get(self.settings.get("local_telemetry", "ask"))

    def lt_summary(self, snap=None):
        """-> (light, text) for the game card; ("off", "") on Windows or without the check."""
        lt = self._lt()
        if lt is None:
            return "off", ""
        s = snap if snap is not None else self.snapshot()
        lt.refresh(bool(s["game"]["game"]), self.lt_want())
        return lt.summary(self.lt_want())

    def lt_before_launch(self):
        lt = self._lt()
        if lt is None:
            return []
        try:
            return lt.before_launch(self.lt_want(), self.say)
        except Exception as e:  # noqa: BLE001
            return ["local telemetry check failed (%s)" % e]

    def set_local_telemetry(self, on):
        """The game card's Local telemetry setting: on = put both switches in place now and before every
        launcher start; off = remove our lines (dated backups first). Saved in control.json."""
        lt = self._lt()
        if lt is None:
            self.say("local telemetry: not available on this system")
            return False
        self.settings["local_telemetry"] = "on" if on else "off"
        try:
            save_settings(self.settings)
        except OSError as e:
            self.say("settings not saved (%s)" % e)
        done = lt.set(bool(on), self.say)
        bad = [m for _w, _c, m in done if m.startswith("NOT")]
        self.say("local telemetry %s%s; it applies at the next game start" % (
            "on" if on else "off", (" with problems: " + "; ".join(bad)) if bad else ""))
        return not bad

    # ---- repair
    def repair(self):
        """sc_lmcert.py repair (vault copies back, backups first), then check; starts the pipeline
        again if it was running (or waiting for the certificate decision). The game must be closed
        (sc_lmcert refuses otherwise)."""
        if self.sc.scan(self.sc.GAME_EXE):
            self._set(repair={"rc": 2, "text": "Star Citizen is running: close the game, then repair."})
            self.say("repair refused: the game is running")
            return False
        was = self.st["pipeline"] in ("running", "needs_decision", "failed")
        if was:
            self._cleanup_quietly("stopped for the repair")
        rc, out = self.sc.run_lmcert("repair")
        self.say("repair (sc_lmcert exit %s):" % rc)
        for line in (out or "").splitlines()[-25:]:
            self.say("  " + line)
        rc2 = self.cert_check()
        ok = rc == 0 and rc2 in (0, 9)
        self._set(repair={"rc": rc, "check": rc2, "ok": ok, "text": out or ""})
        self.say("repair %s; certificate check: %s" % ("done" if ok else "DID NOT FIX IT", self.st["cert"]["text"]))
        if was:
            self.start_pipeline()
        return ok

    # ---- D-BOX connector for a PC without a working one (0.3.1)
    SEVENZIP_LINUX = "sudo pacman -S --needed 7zip   (Debian/Ubuntu: sudo apt install 7zip)"
    SEVENZIP_WINGET = ["winget", "install", "-e", "--id", "7zip.7zip", "--accept-source-agreements",
                       "--accept-package-agreements"]

    def find_7z(self):
        try:
            import scm_common
            return scm_common.find_7z()
        except Exception:  # noqa: BLE001
            import shutil as _sh
            return _sh.which("7z") or _sh.which("7zz") or _sh.which("7za")

    def install_7zip(self):
        """Windows: winget install 7-Zip (the window asked first). Linux: never sudo, the window shows the command."""
        if PLATFORM != "windows":
            self.say("7-Zip: install it with: " + self.SEVENZIP_LINUX)
            return False
        try:
            r = subprocess.run(self.SEVENZIP_WINGET, capture_output=True, text=True, timeout=900)
        except (OSError, subprocess.TimeoutExpired) as e:
            self.say("7-Zip not installed (%s): run %s yourself" % (e, " ".join(self.SEVENZIP_WINGET[:5])))
            return False
        ok = bool(self.find_7z())
        self.say("7-Zip %s (winget exit %s)" % ("installed" if ok else "NOT found after winget", r.returncode))
        return ok

    def fetch_connector(self):
        """sc_lmcert connector fetch: D-BOX's own Motion Core 11.6.0 (504 MB) -> connector 1.0.0.20036 (checked),
        backup first. Game closed; motion is stopped for it and started again afterwards."""
        if self.sc.scan(self.sc.GAME_EXE):
            self.say("connector download refused: close Star Citizen first")
            return False
        if not self.find_7z():
            self.say("connector download needs 7-Zip: " + (self.SEVENZIP_LINUX if PLATFORM != "windows"
                                                         else " ".join(self.SEVENZIP_WINGET[:5])))
            return False
        was = self.st["pipeline"] in ("running", "needs_decision", "failed")
        if was:
            self._cleanup_quietly("stopped for the connector download")
        try:
            rc, out = self.sc.run_lmcert("connector", "fetch", timeout=3600)
        except TypeError:          # an older start module without extra arguments
            rc, out = None, "this version of the start module cannot run connector fetch"
        for line in (out or "").splitlines()[-15:]:
            self.say("  " + line)
        self.connector_check()
        ok = rc == 0
        self.say("connector from D-BOX's Motion Core: %s" % ("installed" if ok else "NOT installed (exit %s)" % rc))
        if was:
            self.start_pipeline()
        return ok

    # ---- logs and helpers
    def log_sources(self):
        """[(label, path)] of the logs worth opening; a profile can add its own."""
        out = []
        EL = getattr(self.sc, "EL", None)
        if EL is not None:
            for path, _m in EL.list_logs()[:5]:
                out.append(("error log", path))
        for p in glob.glob(os.path.join(self.sc.LOG_DIR, "*.log")):
            out.append(("launch log", p))
        if self.profile is not None and hasattr(self.profile, "log_sources"):
            try:
                out += list(self.profile.log_sources())
            except Exception:  # noqa: BLE001
                pass
        return [(lab, p) for lab, p in out if os.path.isfile(p)]

    # ---- Collect logs (Logs card): everything a bug report needs, in one folder and one zip
    def _game_folders(self):
        """The game's channel folders (LIVE, PTU, ...) that exist: Game.log and LiveMotionConnector.log live there."""
        if self.platform == "windows":
            bases = [os.path.join(os.environ.get("ProgramFiles") or r"C:\Program Files", "Roberts Space Industries", "StarCitizen")]
            lp = getattr(self.sc, "RSI_LAUNCHER", "") or ""
            if lp:     # ...\Roberts Space Industries\RSI Launcher\RSI Launcher.exe -> ...\StarCitizen
                bases.append(os.path.join(os.path.dirname(os.path.dirname(lp)), "StarCitizen"))
        else:
            bases = [os.path.join(getattr(self.sc, "GAME_PREFIX", "") or "", "drive_c", "Program Files",
                                  "Roberts Space Industries", "StarCitizen")]
        out = []
        for b in bases:
            for ch in GAME_CHANNELS:
                f = os.path.join(b, ch)
                if os.path.isdir(f) and f not in out:
                    out.append(f)
        return out

    DBOX_SERVICES = ("DboxHaptiSyncApi", "DboxMotionEngine", "DboxMotionPlayerMonitor")
    DBOX_PMG_KEY = r"SOFTWARE\D-BOX\PMG\StarCitizen"

    def _dbox_dirs(self):
        """D-BOX's LiveMotion folders the game uses: [(label, folder)] that exist."""
        if self.platform == "windows":
            pd = os.environ.get("ProgramData") or os.environ.get("PROGRAMDATA") or r"C:\ProgramData"
        else:
            pd = os.path.join(getattr(self.sc, "GAME_PREFIX", "") or "", "drive_c", "ProgramData")
        lm = os.path.join(pd, "D-BOX", "Gaming", "LiveMotion")
        return [(n, os.path.join(lm, n)) for n in ("LiveMotionConnector", "StarCitizen")
                if os.path.isdir(os.path.join(lm, n))]

    def _dbox_text(self):
        """CN-12: what the connector side looks like, for dbox.txt in Collect logs: every file in D-BOX's
        LiveMotion folders (size, time, short sha256; never a certificate's content), the connector verdict,
        and on Windows the PMG registry key and the D-BOX services' states."""
        import hashlib
        lines = ["D-BOX side, %s" % time.strftime("%Y-%m-%d %H:%M:%S"), "", "connector: %s" % self._connector_summary()]
        dirs = self._dbox_dirs()
        if not dirs:
            lines.append("no D-BOX LiveMotion folder found")
        for lab, d in dirs:
            lines += ["", "%s  (%s)" % (lab, d)]
            try:
                names = sorted(os.listdir(d))
            except OSError as e:
                lines.append("  cannot list: %s" % e)
                continue
            for n in names:
                p = os.path.join(d, n)
                if not os.path.isfile(p):
                    lines.append("  %-40s <folder>" % n)
                    continue
                try:
                    h = hashlib.sha256()
                    with open(p, "rb") as f:
                        for chunk in iter(lambda: f.read(1 << 20), b""):
                            h.update(chunk)
                    lines.append("  %-40s %10d  %s  sha256 %s" % (n, os.path.getsize(p), time.strftime(
                        "%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(p))), h.hexdigest()[:16]))
                except OSError as e:
                    lines.append("  %-40s unreadable (%s)" % (n, e))
        if self.platform == "windows":
            lines += ["", "registry HKLM\\%s:" % self.DBOX_PMG_KEY]
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, self.DBOX_PMG_KEY) as k:
                    i = 0
                    while True:
                        try:
                            name, val, _t = winreg.EnumValue(k, i)
                        except OSError:
                            break
                        lines.append("  %s = %r" % (name or "(default)", val))
                        i += 1
                    j = 0
                    while True:
                        try:
                            lines.append("  [subkey] %s" % winreg.EnumKey(k, j))
                        except OSError:
                            break
                        j += 1
            except (ImportError, OSError) as e:
                lines.append("  not present (%s)" % e)
            lines += ["", "D-BOX services (sc.exe):"]
            for svc in self.DBOX_SERVICES:
                state = start = "?"
                try:
                    q = subprocess.run(["sc.exe", "query", svc], capture_output=True, text=True, timeout=10,
                                       stdin=subprocess.DEVNULL)
                    c = subprocess.run(["sc.exe", "qc", svc], capture_output=True, text=True, timeout=10,
                                       stdin=subprocess.DEVNULL)
                    m = re.search(r"STATE\s*:\s*\d+\s+(\w+)", q.stdout)
                    state = m.group(1) if m else ("not installed" if q.returncode == 1060 else "unknown (rc %d)" % q.returncode)
                    m = re.search(r"START_TYPE\s*:\s*\d+\s+(\w+)", c.stdout)
                    start = m.group(1) if m else "?"
                except (OSError, subprocess.TimeoutExpired) as e:
                    state = "not checked (%s)" % e
                lines.append("  %-26s %-14s start %s" % (svc, state, start))
        return "\n".join(lines) + "\n"

    def log_files_to_collect(self):
        """-> [(subfolder, path)] of every log worth sending with a bug report (existing files only)."""
        sc = self.sc
        found = []

        def add(sub, path):
            if path and os.path.isfile(path) and not path.lower().endswith(SECRET_EXT):
                found.append((sub, path))
        try:
            for n in sorted(os.listdir(sc.LOG_DIR)):
                if n != "pipeline.lock":          # the lock is empty; owner / stop notes are kept
                    add("launch", os.path.join(sc.LOG_DIR, n))
        except OSError:
            pass
        EL = getattr(sc, "EL", None)
        if EL is not None:
            try:
                for path, _m in EL.list_logs()[:20]:
                    add("errors", path)
            except Exception:  # noqa: BLE001
                pass
        verify = os.path.join(os.path.dirname(sc.LOG_DIR), "verify")
        try:
            for n in sorted(os.listdir(verify), key=lambda n: -mtime(os.path.join(verify, n)))[:5]:
                add("verify", os.path.join(verify, n))
        except OSError:
            pass
        add("simhub", getattr(sc, "SIMHUB_LOG", None))
        if self.platform != "windows":
            add("game", os.path.join(getattr(sc, "GAME_PREFIX", "") or "", "sc-launch.log"))
        for folder in self._game_folders():
            ch = os.path.basename(folder)
            for n in ("LiveMotionConnector.log", "Game.log"):
                add("game/" + ch, os.path.join(folder, n))
        for sub, path in self._yawvr_log_files():
            add(sub, path)
        for lab, d in self._dbox_dirs():           # CN-12: the connector's own logs in D-BOX's folders
            try:
                for n in sorted(os.listdir(d)):
                    if n.lower().endswith(".log"):
                        add("dbox/" + lab, os.path.join(d, n))
            except OSError:
                pass
        if self.profile is not None and hasattr(self.profile, "log_sources"):
            try:
                for _lab, path in self.profile.log_sources():
                    add("other", path)
            except Exception:  # noqa: BLE001
                pass
        seen, out = set(), []
        for sub, path in found:
            key = os.path.normcase(os.path.realpath(path))
            if key not in seen:
                seen.add(key)
                out.append((sub, path))
        return out

    def set_setting(self, key, value):
        """Change one setting and save control.json (Settings menu and the start-up check boxes)."""
        self.settings[key] = value
        try:
            save_settings(self.settings, self.settings_path)
        except OSError as e:
            self.say("settings not saved (%s)" % e)

    def installed_outputs(self):
        """Installed motion outputs (["simhub"], ["yawvr"] or both); ["simhub"] when unknown."""
        try:
            if SCRIPTS not in sys.path:
                sys.path.insert(0, SCRIPTS)
            import scm_output as O
            return O.installed()
        except Exception:  # noqa: BLE001
            return ["simhub"]

    def _yawvr_module(self):
        for d in (SCRIPTS, COMMON):
            if d not in sys.path:
                sys.path.insert(0, d)
        import scm_yawvr as YV
        return YV

    def add_yawvr(self):
        """Motion output card "Install YawVR GameLink" (0.3.1, after the early-alpha dialog): YawVR next to SimHub
        without the setup program (scm_yawvr.add_output). The routing stays as it is (SimHub keeps motion). Also
        "Update YawVR GameLink plugin" when the installed plugin is older than 0.4 (rebuild only)."""
        start = self.nline
        try:
            YV = self._yawvr_module()
        except Exception as e:  # noqa: BLE001
            self.say("GameLink plugin for YawVR not added: %s" % e)
            return False
        ok, text = YV.add_output(scan=self.sc.scan, say=self.say)
        self.say(("YawVR GameLink installed (early alpha): " if ok else "YawVR GameLink NOT installed: ") + text)
        if not ok:
            self.report_problem("YawVR GameLink not installed: " + text, start)
        return ok

    def start_gamelink(self):
        try:
            YV = self._yawvr_module()
            cfg = YV.O._load_json(YV.O.config_file()) or {}
            gl_dir, api_dir, _h, _c, problem = YV.find_gamelink(cfg.get("gamelink_dir"))
        except Exception as e:  # noqa: BLE001
            self._step("GameLink", "warn", "not started (%s)" % e)
            return False
        if not gl_dir:
            self._step("GameLink", "warn", "not started: " + problem)
            return False
        for attempt in (1, 2):
            t0 = time.time()
            ok, text = YV.start_gamelink(gl_dir, api_dir, scan=self.sc.scan)
            if not ok or text == "already running":
                self._step("GameLink", "ok" if ok else "warn", text)
                return ok
            up, why = self._gamelink_stays_up(YV, gl_dir, api_dir, t0)
            if up:
                self._step("GameLink", "ok", text + ("" if attempt == 1 else " (second try)"))
                return True
            if YV.gamelink_running(gl_dir, api_dir, self.sc.scan):     # error box open: a second start does nothing
                self._step("GameLink", "warn", "%s: close GameLink's error box and start GameLink again (known GameLink "
                                               "start-up hiccup)" % why)
                return False
            self.say("GameLink: %s%s" % (why, "; starting it once more" if attempt == 1 else ""))
        self._step("GameLink", "warn", "%s twice: start it yourself (Steam), restart it if the \"Main Dispatcher\" box "
                                       "shows; crashlog.txt is in GameLink's folder" % why)
        return False

    GAMELINK_APPEAR = 45.0      # s for Steam to start GameLink
    GAMELINK_SETTLE = 12.0      # s it must keep running (GL-1: GameLink's own start-up crash came 5 s after start)

    def _gamelink_stays_up(self, YV, gl_dir, api_dir, t0, sleep=time.sleep):
        """After a start: did GameLink appear, and is it still running GAMELINK_SETTLE s later? A crashlog.txt written
        since t0 is GameLink's own start-up exception (VM test 2026-12-02, 14:53:23). -> (ok, why)."""
        scan = self.sc.scan
        end = t0 + self.GAMELINK_APPEAR
        while time.time() < end and not YV.gamelink_running(gl_dir, api_dir, scan):
            sleep(1.0)
        if not YV.gamelink_running(gl_dir, api_dir, scan):
            return False, "did not appear within %d s" % self.GAMELINK_APPEAR
        end = time.time() + self.GAMELINK_SETTLE
        while time.time() < end:
            sleep(1.0)
            if not YV.gamelink_running(gl_dir, api_dir, scan):
                break
        crash = [p for p in (os.path.join(gl_dir, "crashlog.txt"), os.path.join(api_dir or gl_dir, "crashlog.txt"))
                 if os.path.isfile(p) and os.path.getmtime(p) >= t0 - 1]
        if not YV.gamelink_running(gl_dir, api_dir, scan):
            return False, "closed right after it started" + (" (it wrote %s)" % crash[0] if crash else "")
        if crash:
            return False, "wrote %s while starting (GameLink's start-up error box may be open)" % crash[0]
        return True, ""

    def _yawvr(self):
        """-> (O, YV, installed outputs) or None when YawVR is not installed / the modules are missing."""
        try:
            for d in (os.path.join(REPO, "scripts"), os.path.join(REPO, "setup", "common")):
                if d not in sys.path:
                    sys.path.insert(0, d)
            import scm_output as O
            inst = O.installed()
            if "yawvr" not in inst:
                return None
            import scm_yawvr as YV
            return O, YV, inst
        except Exception:  # noqa: BLE001  an older or partial install: no YawVR part
            return None

    def _yawvr_log_files(self):
        """YawVR GameLink (only when installed; SimHub / YawVR parity, session 67): GameLink's own logs
        (crashlog.txt, *.log at the top of its folders), the plugin's install record, the active output and the
        YawVR tap file. -> [(subfolder, path)]."""
        y = self._yawvr()
        if y is None:
            return []
        O, YV, _inst = y
        out = [("yawvr", os.path.join(O.config_dir(), YV.RECORD)), ("yawvr", O.active_file())]
        try:
            out.append(("yawvr", YV._tap_path()))
        except Exception:  # noqa: BLE001
            pass
        try:
            cfg = O._load_json(O.config_file()) or {}
            gl_dir, api_dir, _h, _c, _p = YV.find_gamelink(cfg.get("gamelink_dir"))
        except Exception:  # noqa: BLE001
            gl_dir = api_dir = None
        for d in [x for x in (gl_dir, api_dir) if x]:
            try:
                names = sorted(os.listdir(d))
            except OSError:
                continue
            for n in names:
                low = n.lower()
                if low.startswith("crashlog") or low.endswith(".log"):
                    out.append(("yawvr/gamelink", os.path.join(d, n)))
        return out

    def _yawvr_summary(self):
        y = self._yawvr()
        if y is None:
            return "not installed"
        O, YV, inst = y
        try:
            act, _why = O.read_active(default=inst[0])
        except Exception:  # noqa: BLE001
            act = "?"
        try:
            rec = YV._record()
        except Exception:  # noqa: BLE001
            rec = {}
        try:
            cfg = O._load_json(O.config_file()) or {}
            gl = YV.find_gamelink(cfg.get("gamelink_dir"))[0]
        except Exception:  # noqa: BLE001
            gl = None
        try:
            routing = O.routes_text(O.read_routes(default=inst[0])[0], inst) if hasattr(O, "read_routes") else "-"
        except Exception:  # noqa: BLE001
            routing = "?"
        return "installed; active output %s; routing %s; plugin %s (%s); GameLink %s" % (
            act, routing, rec.get("version", "not installed"), rec.get("installed", "-"), gl or "not found")

    def _version_text(self):
        try:
            with open(os.path.join(REPO, "release.json"), encoding="utf-8") as f:
                v = json.load(f).get("version")
            if v:
                return str(v)
        except (OSError, ValueError, AttributeError):
            pass
        if os.path.isdir(os.path.join(REPO, ".git")):
            try:
                r = subprocess.run(["git", "-C", REPO, "describe", "--tags", "--always", "--dirty"], capture_output=True,
                                   text=True, timeout=10, stdin=subprocess.DEVNULL)
                if r.returncode == 0 and r.stdout.strip():
                    return "git " + r.stdout.strip()
            except (OSError, subprocess.TimeoutExpired):
                pass
        return "unknown"

    def _connector_summary(self):
        c = self.st.get("connector") if isinstance(self.st, dict) else None
        if not c:
            rc, text = self.connector_check()
            return text if rc is not None else "not checked"
        return c.get("text", "not checked")

    def _summary_text(self, copied, skipped):
        s = self.snapshot()
        owner = None
        fn = getattr(self.sc, "pipeline_owner", None)
        if callable(fn):
            try:
                owner = fn()
            except Exception:  # noqa: BLE001
                owner = None
        lines = ["Star Citizen motion - logs collected %s" % time.strftime("%Y-%m-%d %H:%M:%S"),
                 "version:   %s" % self._version_text(),
                 "platform:  %s (%s), Python %s" % (self.platform, sys.platform, sys.version.split()[0]),
                 "folder:    %s" % REPO,
                 "pipeline:  %s %s" % (s["pipeline"], s.get("pipeline_detail") or ""),
                 "held by:   %s" % (self.owner_text(owner) if owner else "nobody"),
                 "bridge:    %s (%s)" % (s["bridge"]["light"], s["bridge"]["text"]),
                 "certs:     %s; TLS self-test %s" % (s["cert"]["text"], s["cert"].get("selftest")),
                 "connector: %s" % self._connector_summary(),
                 "simhub:    %s (%s)" % (s["simhub"]["light"], s["simhub"]["text"]),
                 "game:      %s (%s)" % (s["game"]["light"], s["game"]["text"]),
                 "add-ons:   %s" % (", ".join("%s %s" % (n, "running" if a else "stopped") for n, a in s["addons"]) or "none"),
                 "yawvr:     %s" % self._yawvr_summary(),
                 "", "start-up steps:"]
        lines += ["  %-6s %s: %s" % (st, n, t) for n, st, t in s["steps"]] or ["  (none)"]
        lines += ["", "files (%d):" % len(copied)] + ["  %s  <- %s%s" % (rel, src, note) for rel, src, note in copied]
        if skipped:
            lines += ["", "not copied:"] + ["  %s (%s)" % (p, why) for p, why in skipped]
        return "\n".join(lines) + "\n"

    README_TEXT = (
        "Logs of the Star Citizen motion bridge, for a bug report.\n\n"
        "summary.txt   what the control window showed when these were collected, and where each file came from\n"
        "window.txt    the control window's messages of this session\n"
        "launch/       bridge, capture server, SimHub (Linux) and add-on logs of the last starts\n"
        "errors/       the project's error and crash logs (newest 20)\n"
        "verify/       the newest verifier reports\n"
        "simhub/       SimHub's own log (SimHub.txt)\n"
        "game/         the game's LiveMotionConnector.log and Game.log (per game channel), sc-launch.log (Linux)\n"
        "yawvr/        only with YawVR installed: the plugin's install record, the active motion output, the YawVR tap file;\n"
        "              yawvr/gamelink/ GameLink's own crashlog.txt and *.log\n"
        "dbox/         the D-BOX connector's own logs (LiveMotion folders)\n"
        "dbox.txt      D-BOX's LiveMotion files (size, date, short sha256), the connector version, and on Windows\n"
        "              the D-BOX registry key and service states\n\n"
        "Before you share: these files can contain your user name (in folder paths), your Star Citizen handle\n"
        "(Game.log) and your PC's name. Certificates and keys are never collected. Logs bigger than 10 MB are\n"
        "copied from their end.\n")

    def collect_logs(self, dest=None):
        """Copy every log (log_files_to_collect) into LOGS_FOLDER/sc-motion-logs_<time>/ and zip it next to it.
        -> {"folder", "zip" (or None), "files": n, "skipped": [(path, why)]}. Keeps the newest LOGS_KEEP collections."""
        dest = dest or LOGS_FOLDER
        stamp = time.strftime("%Y-%m-%d_%H%M%S")
        folder = os.path.join(dest, LOGS_PREFIX + stamp)
        n = 1
        while os.path.exists(folder):
            n += 1
            folder = os.path.join(dest, "%s%s-%d" % (LOGS_PREFIX, stamp, n))
        os.makedirs(folder)
        copied, skipped, names = [], [], set()
        for sub, src in self.log_files_to_collect():
            rel = os.path.join(sub, os.path.basename(src))
            base, ext = os.path.splitext(rel)
            k = 1
            while rel.lower() in names:
                k += 1
                rel = "%s_%d%s" % (base, k, ext)
            names.add(rel.lower())
            target = os.path.join(folder, rel)
            try:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                size = os.path.getsize(src)
                note = ""
                if size > LOG_COPY_MAX:
                    with open(src, "rb") as fi, open(target, "wb") as fo:
                        fi.seek(size - LOG_COPY_MAX)
                        fo.write(fi.read())
                    note = " (last %d MB of %.0f MB)" % (LOG_COPY_MAX // 1_000_000, size / 1e6)
                else:
                    shutil.copy2(src, target)
                copied.append((rel.replace(os.sep, "/"), src, note))
            except OSError as e:
                skipped.append((src, str(e)))
        _n, lines = self.lines_since(0)
        with open(os.path.join(folder, "window.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        with open(os.path.join(folder, "README.txt"), "w", encoding="utf-8") as f:
            f.write(self.README_TEXT)
        with open(os.path.join(folder, "summary.txt"), "w", encoding="utf-8") as f:
            f.write(self._summary_text(copied, skipped))
        try:
            with open(os.path.join(folder, "dbox.txt"), "w", encoding="utf-8") as f:
                f.write(self._dbox_text())
        except Exception as e:  # noqa: BLE001  never costs the rest of the collection
            skipped.append(("dbox.txt", str(e)))
        try:
            zpath = shutil.make_archive(folder, "zip", root_dir=dest, base_dir=os.path.basename(folder))
        except (OSError, ValueError) as e:
            zpath = None
            skipped.append(("(zip)", str(e)))
        self._prune_collections(dest)
        self._set(logs_collected={"folder": folder, "zip": zpath, "files": len(copied), "time": time.time()})
        self.say("logs collected: %d files in %s%s%s" % (len(copied), folder, (" and %s" % zpath) if zpath else "",
                                                         ("; not copied: %d (see summary.txt)" % len(skipped)) if skipped else ""))
        return {"folder": folder, "zip": zpath, "files": len(copied), "skipped": skipped}

    def _prune_collections(self, dest):
        try:
            names = sorted(n for n in os.listdir(dest) if n.startswith(LOGS_PREFIX))
        except OSError:
            return
        stamps = sorted({n[:-4] if n.endswith(".zip") else n for n in names})
        for old in stamps[:-LOGS_KEEP]:
            p = os.path.join(dest, old)
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p, ignore_errors=True)
            try:
                os.remove(p + ".zip")
            except OSError:
                pass

    def latest_log(self):
        logs = self.log_sources()
        return max(logs, key=lambda lp: mtime(lp[1]))[1] if logs else None

    def open_path(self, path):
        opener = "xdg-open" if sys.platform.startswith("linux") else None
        if not path or not os.path.exists(path):
            self.say("nothing to open (%s)" % path)
            return False
        try:
            if opener:
                subprocess.Popen([opener, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 stdin=subprocess.DEVNULL, start_new_session=True)
            else:
                os.startfile(path)  # noqa: S606  Windows
        except (OSError, AttributeError) as e:
            self.say("could not open %s (%s)" % (path, e))
            return False
        return True

    def mfd_info(self):
        """-> {"installed": bool, "version", "dir", "configurator": [argv] or None}."""
        if COMMON not in sys.path:
            sys.path.append(COMMON)
        try:
            import scm_addons
            st = scm_addons.installed().get("mfd")
        except Exception:  # noqa: BLE001
            st = None
        if not st:
            return {"installed": False}
        d = scm_addons.version_dir("mfd", st["current"])
        main = os.path.join(d, "sc_mfd.py")
        return {"installed": True, "version": st["current"], "dir": d,
                "configurator": [sys.executable, main, "edit"] if os.path.isfile(main) else None}

    def open_mfd_configurator(self):
        info = self.mfd_info()
        if not info.get("configurator"):
            self.say("the MFD add-on is not installed (or its sc_mfd.py is missing)")
            return False
        try:
            subprocess.Popen(info["configurator"], cwd=info["dir"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            self.say("could not start the MFD configurator (%s)" % e)
            return False
        self.say("MFD configurator started (MFD %s)" % info["version"])
        return True

    def _mfd_cli(self, *args, timeout=10):
        """Run the installed MFD's sc_mfd.py with args. -> (code, stdout, stderr) or (None, "", why)."""
        info = self.mfd_info()
        main = os.path.join(info.get("dir", ""), "sc_mfd.py")
        if not info.get("installed") or not os.path.isfile(main):
            return None, "", "the MFD add-on is not installed"
        try:
            r = subprocess.run([sys.executable, main] + list(args), cwd=info["dir"], capture_output=True, text=True,
                               timeout=timeout, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, "", str(e)
        return r.returncode, r.stdout, r.stderr

    def mfd_surfaces(self):
        """-> [{"name", "type", "enabled", ...}] from the MFD's own settings, or None."""
        code, out, _err = self._mfd_cli("surfaces", "--json")
        if code != 0:
            return None
        try:
            rows = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return None
        return rows if isinstance(rows, list) else None

    def mfd_set_surface(self, name, on):
        """Switch one MFD surface on/off in the MFD's settings; a running MFD follows by itself."""
        code, out, err = self._mfd_cli("surfaces", "--set", "%s=%s" % (name, "on" if on else "off"))
        self.say((out or err).strip().splitlines()[-1] if (out or err).strip() else "MFD surfaces: no answer")
        return code == 0

    def mfd_process(self):
        """The MFD add-on process this window started -> (proc or None, running)."""
        for proc, name, _log in self.sc.STATE.get("addons", []):
            if name == "mfd":
                return proc, proc.poll() is None
        return None, False

    def mfd_restart(self):
        """Restart the MFD without touching motion. Running: it restarts its surfaces in place (SIGHUP:
        same process, same telemetry port and virtual keyboard). Stopped while motion runs: started
        again the way the launcher starts it. -> True when something was done."""
        sc = self.sc
        proc, running = self.mfd_process()
        if running:
            if not hasattr(signal, "SIGHUP"):
                self.say("Restart MFD: not available on this system; stop and start motion instead")
                return False
            try:
                os.kill(proc.pid, signal.SIGHUP)
            except OSError as e:
                self.say("Restart MFD: could not signal the MFD (%s)" % e)
                return False
            self.say("MFD: restarting its surfaces (motion, SimHub and the bridge are not touched)")
            return True
        if self.st["pipeline"] != "running":
            self.say("Restart MFD: motion is not running; the MFD starts with it (it gets its game data from the bridge)")
            return False
        cmds = [c for c in sc.addon_commands() if c[0] == "mfd"]
        if not cmds:
            self.say("Restart MFD: the MFD add-on is not set up to start with the bridge (its tap file is missing)")
            return False
        left = sc.addon_leftovers(cmds)
        if left:
            self.say("Restart MFD: an MFD is already running outside this window (pid %s); asking it to restart"
                     % ", ".join(str(pid) for pid, _n in left))
            code, _out, _err = self._mfd_cli("restart")
            return code == 0
        sc.STATE["addons"] = [a for a in sc.STATE.get("addons", []) if a[1] != "mfd"]
        sc.start_addons(cmds)
        self.addons_warned.discard("mfd")
        self.say("MFD started again (motion, SimHub and the bridge are not touched)")
        return True

    # ---- MFD2 (the Rust MFD, add-on "mfd2"): its own card next to the MFD 0.4 card
    MFD2 = "mfd2"

    def mfd2_info(self):
        """-> {"installed": bool, "version", "dir", "configurator": [argv] or None, "binary": path or None}.
        MFD2 ships native programs per platform under bin/<platform>/."""
        if COMMON not in sys.path:
            sys.path.append(COMMON)
        try:
            import scm_addons
            st = scm_addons.installed().get(self.MFD2)
        except Exception:  # noqa: BLE001
            st = None
        if not st:
            return {"installed": False}
        d = scm_addons.version_dir(self.MFD2, st["current"])
        plat, ext = ("windows-x86_64", ".exe") if os.name == "nt" else ("linux-x86_64", "")
        conf = os.path.join(d, "bin", plat, "sc-mfd2-config" + ext)
        run = os.path.join(d, "bin", plat, "sc-mfd2" + ext)
        return {"installed": True, "version": st["current"], "dir": d,
                "configurator": [conf] if os.path.isfile(conf) else None,
                "binary": run if os.path.isfile(run) else None}

    def open_mfd2_configurator(self):
        """Start MFD2's configurator (a normal window). Saving in it applies to a running MFD2 within a
        second: layouts, keys, looks, functions, profiles. Screens, decks, ports and key output need
        Restart MFD2."""
        info = self.mfd2_info()
        if not info.get("configurator"):
            self.say("MFD2 is not installed (or its sc-mfd2-config is missing)")
            return False
        kw = {"creationflags": 0x00000008 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
        try:
            subprocess.Popen(info["configurator"], cwd=info["dir"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, **kw)
        except OSError as e:
            self.say("could not start the MFD2 configurator (%s)" % e)
            return False
        self.say("MFD2 configurator started (MFD2 %s); saved changes show on the running MFD2 within a second"
                 % info["version"])
        return True

    def remove_old_mfd(self):
        """MFD2 replaces MFD 0.4: stop the old MFD if this window started it and remove the add-on
        (its own remove step runs; its settings are kept). Only while MFD2 is installed."""
        if not self.mfd2_info().get("installed"):
            self.say("Remove old MFD: MFD2 is not installed; the old MFD stays")
            return False
        return self._remove_addon("mfd", "the old MFD 0.4")

    def remove_mfd(self, name):
        """The MFD card's Remove button: remove MFD2 ("mfd2") or MFD 0.4 ("mfd"). The add-on's own remove step
        runs (it takes away its menu entries), then its program files are deleted; its settings are kept.
        Motion, SimHub and the bridge are not touched (the bridge drops the MFD's copy at its next start).
        -> True when removed. The window asks first."""
        if name not in (self.MFD2, "mfd"):
            self.say("Remove MFD: unknown add-on %r" % name)
            return False
        ok = self._remove_addon(name, "MFD2" if name == self.MFD2 else "the MFD add-on")
        if ok:
            self._set(mfd_removed={"name": "MFD2" if name == self.MFD2 else "MFD"})
            if name == "mfd":
                self._updates = [r for r in getattr(self, "_updates", []) if r.get("id") != "mfd"]
                if self.st.get("updates") is not None:
                    import scm_appupdate as AU
                    self._set(updates=[AU.public(r) for r in self._updates])
        return ok

    def _remove_addon(self, name, title):
        """Stop the add-on (if this window started it), then scm_addons remove. Refused while a copy runs that
        this window did not start (its files could not be deleted on Windows). -> True when removed."""
        start = self.nline
        if COMMON not in sys.path:
            sys.path.append(COMMON)
        import scm_addons
        if name not in scm_addons.installed():
            self.say("%s is not installed" % title)
            return False
        proc, running = self.addon_process(name)
        if not running:
            try:
                left = [pid for pid, n in self.sc.addon_leftovers() if n == name]
            except Exception:  # noqa: BLE001
                left = []
            if left:
                self.report_problem("%s not removed: it is running outside this window (pid %s). Close it (or restart "
                                    "the PC), then press Remove again." % (title, ", ".join(map(str, left))), start)
                return False
        if running:
            self.sc.stop_pid(proc.pid, "add-on %s" % name)
            try:
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass
        self.sc.STATE["addons"] = [a for a in self.sc.STATE.get("addons", []) if a[1] != name]
        lines = []
        rc = scm_addons.cmd_remove(name, ["--yes"], say=lines.append)
        for ln in lines:
            self.say(ln.strip())
        if rc != 0:
            self.report_problem("%s not removed (add-on remover exit %d)" % (title, rc), start)
            return False
        if name in scm_addons.installed() or os.path.isdir(os.path.join(scm_addons.addons_dir(), name)):
            self.report_problem("%s: some files could not be deleted (still in use?). Close every MFD window, then "
                                "press Remove again." % title, start)
            return False
        self.say("%s removed (its settings are kept). Motion, SimHub and the bridge were not touched." % title)
        return True

    def addon_process(self, name):
        """The add-on process this window started -> (proc or None, running)."""
        for proc, n, _log in self.sc.STATE.get("addons", []):
            if n == name:
                return proc, proc.poll() is None
        return None, False

    def mfd2_restart(self):
        """Restart MFD2 without touching motion, SimHub or the bridge: a running MFD2 is stopped and
        started again (MFD2 has no restart-in-place signal; its virtual keyboard is made again);
        a stopped one is started again while motion runs. -> True when something was done."""
        _proc, running = self.addon_process(self.MFD2)
        if not running and self.st["pipeline"] != "running":
            self.say("Restart MFD2: motion is not running; MFD2 starts with it (it gets its game data from the bridge)")
            return False
        if not running:
            cmds = [c for c in self.sc.addon_commands() if c[0] == self.MFD2]
            left = self.sc.addon_leftovers(cmds) if cmds else []
            if left:
                self.say("Restart MFD2: an MFD2 is already running outside this window (pid %s); stop it first"
                         % ", ".join(str(pid) for pid, _n in left))
                return False
        if not self._addon_restart_process(self.MFD2):
            self.say("Restart MFD2: MFD2 is not set up to start with the bridge (its tap file is missing)")
            return False
        self.say("MFD2 started again (motion, SimHub and the bridge are not touched)")
        return True

    # ---- after an MFD install / update: bring it up without a manual Stop / Start
    def _tap_ports(self):
        """{add-on name: tuple of tap ports} of the installed add-ons (what a bridge started now would send to)."""
        try:
            import scm_appupdate as AU
            A = AU.addon_module()
            return {n: tuple(s.get("taps") or ()) for n, s in (A.installed() if A else {}).items()}
        except Exception:  # noqa: BLE001
            return {}

    def mfd_after_change(self, what):
        """After the MFD was installed or updated while motion runs. The bridge reads the tap files only when it
        starts, so a new MFD (or a changed port) needs a bridge restart; an update on the same port only
        needs the MFD itself restarted (new program files). The capture server is never restarted (the game
        does not reconnect to it). With Star Citizen running the bridge restart pauses motion for about two
        seconds, so it waits for the MFD card's Connect MFD button. -> "restarted", "mfd", "pending" or "none"."""
        if self.st.get("pipeline") != "running":
            self.say("the MFD %s starts with motion (Start in the window)" % what)
            return "none"
        now = self._tap_ports().get("mfd")
        had = (getattr(self, "_bridge_taps", None) or {}).get("mfd")
        if now and now == had:
            self._mfd_restart_process()
            return "mfd"
        if self.sc.scan(self.sc.GAME_EXE):
            self._set(mfd_needs_bridge=True)
            self.say("MFD %s: press Connect MFD on the MFD card when it suits you. It restarts the bridge (not the "
                     "capture server: the game stays connected); motion pauses for about two seconds." % what)
            return "pending"
        return "restarted" if self.restart_bridge_for_addons("MFD %s" % what) else "none"

    def _mfd_restart_process(self):
        """Stop the running MFD process and start it again (new program files; same tap, motion untouched)."""
        ok = self._addon_restart_process("mfd")
        if ok:
            self.say("MFD started with its new version (motion, SimHub and the bridge are not touched)")
        return ok

    def _addon_restart_process(self, name):
        """Stop the add-on's process (if running) and start it again from its tap file; motion untouched."""
        sc = self.sc
        self._restarting = True
        try:
            old = [a for a in sc.STATE.get("addons", []) if a[1] == name]
            sc.STATE["addons"] = [a for a in sc.STATE.get("addons", []) if a[1] != name]
            for proc, _name, _log in old:
                if proc.poll() is None:
                    sc.stop_pid(proc.pid, "add-on %s" % name)
                    try:
                        proc.wait(timeout=5)
                    except Exception:  # noqa: BLE001
                        pass
            cmds = [c for c in sc.addon_commands() if c[0] == name]
            if cmds:
                sc.start_addons(cmds)
                self.addons_warned.discard(name)
            return bool(cmds)
        finally:
            self._restarting = False

    def restart_bridge_for_addons(self, why="add-ons changed"):
        """Restart only the bridge and the add-ons, so the bridge reads the tap files again. The capture server
        keeps running (the game stays connected); motion pauses while the bridge restarts. -> True when done."""
        if self.st.get("pipeline") != "running":
            self.say("bridge not restarted: motion is not running")
            return False
        self.say("restarting the bridge for: %s (the capture server keeps running)" % why)
        self._restarting = True
        try:
            return self._restart_bridge(why)
        finally:
            self._restarting = False

    def _restart_bridge(self, why):
        sc = self.sc
        old, sc.STATE["addons"] = list(sc.STATE.get("addons", [])), []
        for proc, name, _log in old:
            if proc.poll() is None:
                sc.stop_pid(proc.pid, "add-on %s" % name)
        brg, sc.STATE["bridge"] = sc.STATE.get("bridge"), None
        if brg is not None and brg.poll() is None:
            sc.stop_pid(brg.pid, "bridge")
            try:
                brg.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass
        end = time.monotonic() + 5
        while sc.listening("udp", sc.BRIDGE_PORT_UDP) and time.monotonic() < end:
            time.sleep(0.2)
        self.started_at = time.time()
        brg, _ = sc.start_logged(sc.BRIDGE_CMD, "bridge", "bridge.log")
        sc.STATE["bridge"] = brg
        end = time.monotonic() + 10
        while time.monotonic() < end and brg.poll() is None and not sc.listening("udp", sc.BRIDGE_PORT_UDP):
            time.sleep(0.25)
        if brg.poll() is not None or not sc.listening("udp", sc.BRIDGE_PORT_UDP):
            return self._fail("bridge restart failed (log %s)" % os.path.join(sc.LOG_DIR, "bridge.log"),
                              sc.tail(os.path.join(sc.LOG_DIR, "bridge.log")))
        addons = sc.addon_commands()
        sc.start_addons(addons)
        self._bridge_taps = self._tap_ports()
        self.addons_warned = set()
        self._set(mfd_needs_bridge=False)
        self.say("bridge restarted; add-ons started: %s" % (", ".join(n for n, _ in addons) or "none"))
        return True

    # ---- MFD install: the Install / Update button of the MFD card
    def mfd_offer(self):
        """Where the MFD card's Install button would install from. -> {"source": "clone" | "release" | None,
        "where": clone folder or owner/repo, "problem": text or None}. A git clone at the mfd_source
        setting (holding addon.json) wins, the same rule as the update check; else the newest GitHub
        release of the catalog's repository (addons/catalog.json). Reads files only."""
        import scm_appupdate as AU
        src = AU.mfd_source(self.settings)
        if src and os.path.isdir(os.path.join(src, ".git")) and os.path.isfile(os.path.join(src, "addon.json")):
            return {"source": "clone", "where": src, "problem": None}
        A = AU.addon_module()
        cat = A.catalog() if A else []
        # MFD2 is the MFD now (user, 2026-12-06); the old MFD stays installable by name for a rollback
        entry = next((c for c in cat if c.get("name") == "mfd2"), None) or next((c for c in cat if c.get("name") == "mfd"), None)
        if entry:
            return {"source": "release", "where": entry["repo"], "problem": None, "name": entry["name"],
                    "prefix": entry.get("tag_prefix")}
        return {"source": None, "where": "", "problem": "no MFD source: no clone at %s and no catalog entry "
                "(addons/catalog.json)" % (src or "(mfd_source = release)")}

    def report_problem(self, text, since=None, kind="error"):
        """Say text and add it to the error log of this run (the Logs card lists those logs), with the window's
        lines since line number `since` as the details: the add-on installer's and hooks' output."""
        self.say(text)
        EL = getattr(self.sc, "EL", None)
        if EL is None or EL.current() is None:
            return
        trace = ""
        if since is not None:
            _n, lines = self.lines_since(since)
            trace = "\n".join(lines[-120:])
        try:
            EL.report(kind, text=text, trace=trace)
        except Exception:  # noqa: BLE001  logging must never stop the window
            pass

    def mfd_install_info(self):
        """For the install dialog: {"url", "release_url", "version", "changes"} of what Install MFD would install
        (network for a release; the clone's CHANGELOG for a clone). Problems -> "problem"."""
        import scm_appupdate as AU
        offer = self.mfd_offer()
        if offer["source"] == "clone":
            cl = AU.file_at(offer["where"], "HEAD", "CHANGELOG.md") or ""
            try:
                with open(os.path.join(offer["where"], "addon.json"), encoding="utf-8") as f:
                    ver = json.load(f).get("version")
            except (OSError, ValueError):
                ver = None
            return {"url": AU.web_url(offer["where"]), "release_url": "", "version": ver,
                    "changes": AU.newest_sections_text(cl) or "(no CHANGELOG.md in the clone)"}
        if offer["source"] == "release":
            url = "https://github.com/%s" % offer["where"]
            try:
                info = AU.release_info(offer["where"], offer.get("prefix"))
            except Exception as e:  # noqa: BLE001
                return {"url": url, "release_url": "", "version": None, "changes": "",
                        "problem": "GitHub not reachable (%s)" % getattr(e, "reason", e)}
            if not info:
                return {"url": url, "release_url": "", "version": None, "changes": "", "problem": "no release yet"}
            return {"url": url, "release_url": info["release_url"], "version": info["version"],
                    "changes": AU.newest_sections_text(info["changelog"]) or info["notes"] or "(no change notes)"}
        return {"url": "", "release_url": "", "version": None, "changes": "", "problem": offer["problem"]}

    def mfd_install(self):
        """Install the MFD add-on (not installed yet) through the bridge's add-on installer: every file is
        checked against the release's release.json, then the MFD's own installer runs. -> True when done.
        The window asks before calling this (the add-on's installer is a program that runs as you)."""
        import scm_appupdate as AU
        start = self.nline
        self._set(mfd_installed=None)
        if self.mfd_info().get("installed"):
            self.say("the MFD add-on is already installed; use Update MFD when a newer release is out")
            return False
        offer = self.mfd_offer()
        if not offer["source"]:
            self.report_problem("MFD not installed: " + offer["problem"], start)
            return False
        A = AU.addon_module()
        if A is None:
            self.report_problem("MFD not installed: the add-on installer (setup/common/scm_addons.py) cannot be loaded", start)
            return False
        if offer["source"] == "clone":
            rc, st = AU.git(offer["where"], "status", "--porcelain", "--untracked-files=no")
            if rc or st.strip():
                self.report_problem("MFD not installed: the clone %s has local changes that are not committed (its "
                                    "version number would not describe them); commit or stash them first" % offer["where"], start)
                return False
            source = None
        else:
            source = offer.get("name") or "mfd"
        self.say("installing the %s add-on from %s ..." % ("MFD2" if source == "mfd2" else "MFD",
                                                          offer["where"] if offer["source"] == "clone"
                                                          else "github.com/%s (newest release)" % offer["where"]))
        try:
            rc = (AU.install_from_clone(A, offer["where"], self.say) if source is None
                  else A.cmd_install(source, ["--yes"], say=self.say, want_name=source))
        except Exception as e:  # noqa: BLE001  a refused or broken package must not stop the window
            self.report_problem("MFD not installed: %s: %s" % (type(e).__name__, e), start)
            return False
        if rc != 0:
            self.report_problem("MFD not installed (add-on installer exit %d; nothing was kept)" % rc, start)
            return False
        if source == "mfd2":
            # MFD2: one native program, no Python modules; its card replaces this one (p_mfd2.py)
            info2 = self.mfd2_info()
            self.say("MFD2 add-on %s installed. It starts with motion; its card has the configurator."
                     % (info2.get("version") or "?"))
            if self.st.get("pipeline") == "running":
                self.say("motion is running: restart motion (Stop, Start) so the bridge sends MFD2 its copy")
            self._set(mfd_installed=self._installed_note("MFD2", info2.get("version"), info2.get("dir"),
                                                         offer.get("where") if offer["source"] == "release" else None))
            return True
        info = self.mfd_info()
        self.say("MFD add-on %s installed. Install the Python modules its plan listed (Pillow is required)."
                 % info.get("version", "?"))
        self.mfd_after_change("installed")
        self._set(mfd_installed=self._installed_note("MFD", info.get("version"), None, None))
        try:
            rec = AU.check_mfd(self.settings)
        except Exception as e:  # noqa: BLE001
            rec = None
            self.report_problem("MFD update check after the install failed (%s)" % e, start)
        if rec is not None and self.st.get("updates") is not None:
            self._updates = [r for r in self._updates if r.get("id") != "mfd"] + [rec]
            self._set(updates=[AU.public(r) for r in self._updates])
        return True

    MFD2_TUTORIAL = "docs/CONFIGURATOR_TUTORIAL.md"

    def _installed_note(self, name, version, folder, repo):
        """What the window's "Installed" message shows after Install MFD (snapshot key mfd_installed):
        {"name", "version", "motion_running", "tutorial_file": path or None, "tutorial_url": url or None}.
        The tutorial is MFD2's configurator tutorial: the copy in the installed release (works offline)
        and its page on GitHub (only for a catalog repo owner/name, never a clone path)."""
        tfile = os.path.join(folder, *self.MFD2_TUTORIAL.split("/")) if folder else None
        url = None
        if repo and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
            url = "https://github.com/%s/blob/main/%s" % (repo, self.MFD2_TUTORIAL)
        return {"name": name, "version": version or "?",
                "motion_running": self.st.get("pipeline") == "running",
                "tutorial_file": tfile if tfile and os.path.isfile(tfile) else None,
                "tutorial_url": url}

    # ---- updates
    def check_updates(self):
        import scm_appupdate as AU
        recs = AU.check_all(self.platform, self.settings)
        self._updates = recs
        self._set(updates=[AU.public(r) for r in recs])
        for r in recs:
            if r.get("update"):
                self.say("update available: %s %s -> %s%s" % (r["title"], r["current"], r["available"],
                                                              " (CHANGES PLATFORM MOVEMENT VALUES)" if r["motion"] else ""))
            elif r.get("problem") and "not reachable" in r["problem"]:
                self.say("update check %s: %s; nothing changed (no internet or GitHub slow; checked again at the next "
                         "start or with Check for updates)" % (r["title"], r["problem"]))
            elif r.get("problem"):
                text = "update check %s: %s" % (r["title"], r["problem"])
                if text in self._problems_logged:
                    self.say(text)
                else:
                    self._problems_logged.add(text)
                    self.report_problem(text)
            else:
                self.say("update check %s: up to date (%s)" % (r["title"], r["current"]))
            if r.get("setup_needed"):
                self.say("%s %s is out: it comes with a new setup program (Updates card: Get the new setup program)"
                         % (r["title"], r["setup_needed"].get("version")))
        return recs

    def apply_updates(self, ids, motion_confirmed=False):
        """-> restart_needed. Apps with motion changes need motion_confirmed (typed YES)."""
        import scm_appupdate as AU
        restart = False
        for r in self._updates:
            if r["id"] not in ids or not r.get("update"):
                continue
            if r.get("motion") and not motion_confirmed:
                self.say("%s: not updated (platform movement values change; YES was not typed)" % r["title"])
                continue
            start = self.nline
            ok, text, rs = AU.apply(r, self.say, lambda: bool(self.sc.scan(self.sc.GAME_EXE)),
                                    lambda: self.sc.simhub_state()[0] == "running", platform=self.platform,
                                    install_dir=getattr(self.sc, "INSTALL_DIR", None),
                                    simhub_dir=getattr(self.sc, "SIMHUB_DIR", None))
            if ok:
                self.say("updated: " + text)
                if r["id"] == "mfd":
                    self.mfd_after_change("updated")
            else:
                self.report_problem("NOT updated: " + text, start)
            if ok and r.get("motion"):
                self._set(motion_changed=True)
            restart = restart or (ok and rs)
        return restart

    # ---- end
    def shutdown(self, stop_pipeline=True):
        self.stop_event.set()
        if stop_pipeline:
            self.sc.cleanup()
