"""scm_yawvr.py - the installers' YawVR GameLink part (Linux and Windows). UNTESTED testing branch.

Used by setup/linux/sc_motion_install.py and setup/windows/sc_install_win.py when the motion
outputs chosen in the installer include YawVR ("yawvr" or "both"):

  find_gamelink()   GameLink's folder: env SC_GAMELINK_DIR, then the installer's saved
                    "gamelink_dir", then Steam (app 3376270, every Steam library). It must hold
                    YawGLAPI.dll (GameLink's plugin API) somewhere in its top 3 levels.
  plugin_state() / install_plugin()
                    plugin/yawvr/src built with dotnet against GameLink's own YawGLAPI.dll and
                    copied into GameLink's Gameplugins folder (GameLink closed). A record in the
                    settings folder (yawvr_plugin.json) remembers which source was installed, so
                    an update of the plugin source shows TODO again. Older copies are moved to
                    <home>/sc_yawvr/backup (outside GameLink, so it never loads two).
  tap_state() / write_tap() / remove_tap()
                    taps.d/motion/yawvr.json: {"name": "yawvr", "port": 61705, "motion": true}. The
                    tee then sends telemetry to the plugin while YawVR is the active output.
  output_state() / fix_output()
                    motion_output.json names an installed output (or "off").
  add_output()      control window "Install YawVR GameLink" (0.3.1): the steps above for an
                    install that has only SimHub; the active output is not changed.
  start_gamelink()  control window: start GameLink with the bridge (setting "start_gamelink").
  profiles_mode() / set_profiles_mode() / back_to_single() / export_profile()
                    0.3.0 (yawvr.4): MULTIPLE PROFILES ARE OPT-IN. The plugin reads yawvr_profiles.json in the
                    sc_haptics folder (next to effects.json): multiple profiles only with "multiple_profiles": true
                    and "accepted": "YES" (written after a typed YES); anything else = single profile (plugin 0.1's
                    behaviour). Command line:
                        python3 setup/common/scm_yawvr.py profiles status|single|multiple
Nothing here runs as root; nothing touches the game, SimHub or the bridge's own files.
"""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(REPO, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import scm_taps  # noqa: E402
import scm_output as O  # noqa: E402

STEAM_APP = "3376270"                 # YawVR GameLink on Steam
API_DLL = "YawGLAPI.dll"
PLUGIN_NAME = "ScMotionYawVR.dll"
PLUGINS_FOLDER = "Gameplugins"
SRC = os.path.join(REPO, "plugin", "yawvr", "src")
CSPROJ = os.path.join(SRC, "ScMotionYawVR.csproj")
SOURCE_FILES = (os.path.join(SRC, "ScMotionYawVR.csproj"), os.path.join(SRC, "StarCitizenPlugin.cs"),
                os.path.join(SRC, "MotionPath.cs"), os.path.join(SRC, "LogoPng.cs"),
                os.path.join(SRC, "VehicleClass.cs"), os.path.join(SRC, "vehicle_classes.json"),   # 0.2.0
                os.path.join(SRC, "default.yawglprofile"), os.path.join(SRC, "multi.yawglprofile"),   # 0.3.0
                os.path.join(REPO, "plugin", "src", "Effects.cs"), os.path.join(REPO, "plugin", "src", "MiniJson.cs"),
                os.path.join(REPO, "plugin", "effects.default.json"))
RECORD = "yawvr_plugin.json"
IS_WIN = os.name == "nt"
HOME = os.path.expanduser("~")
BACKUP = os.path.join(HOME, "sc_yawvr", "backup")
SDK_HINT = ("winget install Microsoft.DotNet.SDK.8" if IS_WIN else "sudo pacman -S --needed dotnet-sdk")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def source_sha():
    h = hashlib.sha256()
    for p in SOURCE_FILES:
        h.update(os.path.basename(p).encode() + b"\0")
        with open(p, "rb") as f:
            h.update(f.read().replace(b"\r\n", b"\n"))
    return h.hexdigest()


# ----------------------------------------------------------------------------- GameLink folder
def steam_roots():
    roots = []
    if IS_WIN:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                roots.append(winreg.QueryValueEx(k, "SteamPath")[0].replace("/", "\\"))
        except Exception:  # noqa: BLE001
            pass
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        roots.append(os.path.join(pf86, "Steam"))
    else:
        for p in ("~/.steam/steam", "~/.steam/root", "~/.local/share/Steam",
                  "~/.var/app/com.valvesoftware.Steam/.local/share/Steam"):
            roots.append(os.path.expanduser(p))
    out, seen = [], set()
    for r in roots:
        if r and os.path.isdir(r):
            k = os.path.normcase(os.path.realpath(r))
            if k not in seen:
                seen.add(k)
                out.append(r)
    return out


def steam_libraries():
    libs, seen = [], set()
    for root in steam_roots():
        cands = [root]
        vdf = os.path.join(root, "steamapps", "libraryfolders.vdf")
        try:
            with open(vdf, encoding="utf-8", errors="replace") as f:
                cands += [m.replace("\\\\", "\\") for m in re.findall(r'"path"\s+"([^"]+)"', f.read())]
        except OSError:
            pass
        for c in cands:
            k = os.path.normcase(os.path.realpath(c))
            if k not in seen and os.path.isdir(os.path.join(c, "steamapps")):
                seen.add(k)
                libs.append(c)
    return libs


def steam_gamelink_dirs():
    out = []
    for lib in steam_libraries():
        acf = os.path.join(lib, "steamapps", "appmanifest_%s.acf" % STEAM_APP)
        try:
            with open(acf, encoding="utf-8", errors="replace") as f:
                m = re.search(r'"installdir"\s+"([^"]+)"', f.read())
        except OSError:
            continue
        if m:
            d = os.path.join(lib, "steamapps", "common", m.group(1))
            if os.path.isdir(d):
                out.append(d)
    return out


def _walk(top, depth=3):
    """(dirpath, filenames) of top and up to `depth` levels below (Gameplugins not entered)."""
    base = top.rstrip("\\/").count(os.sep)
    for dp, dns, fns in os.walk(top):
        if dp.count(os.sep) - base >= depth:
            dns[:] = []
        dns[:] = [d for d in dns if d.lower() != PLUGINS_FOLDER.lower()]
        yield dp, dns, fns


def find_api(folder):
    """Folder (inside the GameLink folder) that holds YawGLAPI.dll, or None."""
    if not folder or not os.path.isdir(folder):
        return None
    for dp, _dns, fns in _walk(folder):
        if any(f.lower() == API_DLL.lower() for f in fns):
            return dp
    return None


def plugins_dir(lib):
    """GameLink's plugin folder: an existing Gameplugins folder next to YawGLAPI.dll, else one level
    up, else (created at install) next to YawGLAPI.dll."""
    for d in (lib, os.path.dirname(lib)):
        try:
            for n in os.listdir(d):
                if n.lower() == PLUGINS_FOLDER.lower() and os.path.isdir(os.path.join(d, n)):
                    return os.path.join(d, n)
        except OSError:
            pass
    return os.path.join(lib, PLUGINS_FOLDER)


def find_gamelink(saved=None):
    """-> (folder, api_folder, how, candidates, problem)."""
    cands = []
    env = os.environ.get("SC_GAMELINK_DIR", "").strip()
    if env:
        cands.append((env, "SC_GAMELINK_DIR"))
    if saved:
        cands.append((saved, "saved"))
    for d in steam_gamelink_dirs():
        cands.append((d, "Steam app %s" % STEAM_APP))
    for d, how in cands:
        api = find_api(d)
        if api:
            return d, api, how, cands, ""
    if not cands:
        return None, None, "", cands, ("YawVR GameLink not found: install it from Steam (app %s), or set "
                                       "SC_GAMELINK_DIR to its folder" % STEAM_APP)
    return None, None, "", cands, ("no %s in %s (GameLink not fully installed, or its plugin API has "
                                   "another name: tell the bridge maintainers)" % (API_DLL, ", ".join(d for d, _h in cands)))


def exe_names(folder):
    try:
        return sorted(n.lower() for n in os.listdir(folder) if n.lower().endswith(".exe"))
    except OSError:
        return []


# ----------------------------------------------------------------------------- plugin
def _record_path():
    return os.path.join(O.config_dir(), RECORD)


def _record():
    try:
        with open(_record_path(), encoding="utf-8") as f:
            r = json.load(f)
        return r if isinstance(r, dict) else {}
    except (OSError, ValueError):
        return {}


def plugin_state(gl_dir, api_dir, scan=None):
    """(state, detail) of the installed plugin. scan(*needles) -> running processes (optional)."""
    if not gl_dir:
        return "BLOCKED", "needs GameLink (D6)"
    dest = os.path.join(plugins_dir(api_dir), PLUGIN_NAME)
    if not os.path.isfile(CSPROJ):
        return "BLOCKED", "plugin source missing: %s" % CSPROJ
    rec = _record()
    if os.path.isfile(dest) and rec.get("dest") == dest and rec.get("sha256") == sha(dest) \
            and rec.get("source_sha256") == source_sha():
        return "DONE", "%s (plugin %s)" % (dest, rec.get("version", "?"))
    why = ("not installed" if not os.path.isfile(dest) else
           "installed copy is from another source version" if rec.get("dest") == dest else "installed copy not made by this installer")
    if not shutil.which("dotnet"):
        return "BLOCKED", "%s; dotnet SDK 8 missing: %s" % (why, SDK_HINT)
    if scan is not None:
        names = exe_names(gl_dir) + exe_names(api_dir)
        if names and scan(*names):
            return "BLOCKED", "%s; GameLink is running: close it, then apply again" % why
    return "TODO", "%s: dotnet build + copy %s into %s" % (why, PLUGIN_NAME, os.path.dirname(dest))


def install_plugin(gl_dir, api_dir):
    """-> (ok, text). Build, then copy (old copy to the backup folder)."""
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    lib = api_dir.rstrip("\\/")
    r = subprocess.run(["dotnet", "build", CSPROJ, "-c", "Release", "-p:GameLinkLib=" + lib],
                       capture_output=True, text=True, env=env)
    if r.returncode:
        print("\n".join("      " + x for x in (r.stdout + r.stderr).strip().splitlines()[-15:]))
        return False, "dotnet build failed"
    built = glob.glob(os.path.join(SRC, "bin", "Release", "*", PLUGIN_NAME))
    if not built:
        return False, "build output %s not found" % PLUGIN_NAME
    built = max(built, key=os.path.getmtime)
    pdir = plugins_dir(api_dir)
    os.makedirs(pdir, exist_ok=True)
    dest = os.path.join(pdir, PLUGIN_NAME)
    if os.path.isfile(dest):
        if sha(dest) != sha(built):
            os.makedirs(BACKUP, exist_ok=True)
            shutil.move(dest, os.path.join(BACKUP, "%s.%s" % (PLUGIN_NAME, time.strftime("%Y%m%d_%H%M%S"))))
    tmp = dest + ".tmp"
    shutil.copyfile(built, tmp)
    os.replace(tmp, dest)
    if sha(dest) != sha(built):
        return False, "copy check failed: %s" % dest
    rec = {"dest": dest, "sha256": sha(dest), "source_sha256": source_sha(), "version": "0.4.0-alpha",
           "installed": time.strftime("%Y-%m-%d %H:%M:%S")}
    os.makedirs(O.config_dir(), exist_ok=True)
    with open(_record_path(), "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=1)
        f.write("\n")
    return True, "installed %s" % dest


# ----------------------------------------------------------------------------- tap + active output
def _tap_path():
    """Motion taps live in taps.d/motion/: versions without the YawVR output never read it."""
    return os.path.join(scm_taps.motion_taps_dir(), O.YAWVR_TAP + ".json")


def _old_tap_path():
    """Where 0.2.2-alpha.yawvr.1 / .2 wrote it; older versions would send it motion next to SimHub."""
    return os.path.join(scm_taps.taps_dir(), O.YAWVR_TAP + ".json")


def tap_state(chosen):
    p, old = _tap_path(), _old_tap_path()
    if not chosen:
        here = [x for x in (p, old) if os.path.isfile(x)]
        if here:
            return "TODO", "YawVR not chosen: put the tap file %s aside (renamed, not deleted)" % here[0]
        return "INFO", "not chosen"
    if os.path.isfile(old):
        return "TODO", ("move %s to %s (a version without the YawVR output would send it motion next "
                        "to SimHub)" % (old, p))
    taps, notes = scm_taps.load()
    t = next((t for t in taps if t["name"] == O.YAWVR_TAP), None)
    if t and t.get("motion"):
        return "DONE", "%s: UDP %d, motion tap" % (p, t["port"])
    bad = [n for n in notes if n.startswith((O.YAWVR_TAP + ".json",
                                              scm_taps.MOTION_SUBDIR + "/" + O.YAWVR_TAP + ".json"))]
    if bad:
        return "TODO", "rewrite %s (%s)" % (p, bad[0])
    return "TODO", "write %s (UDP %d, motion tap)" % (p, O.YAWVR_PORT)


def write_tap():
    taps, _notes = scm_taps.load()
    used = {t["port"] for t in taps if t["name"] != O.YAWVR_TAP}
    port = O.YAWVR_PORT
    if port in used:
        # M1: fall back into the upper range (61720+) first. 61704-61708 belong to the add-ons
        # (MFD 0.4 61704, MFD2 61706): taking one of those would make a later add-on install
        # collide, and the add-on taps load first, so the motion tap would be the one dropped.
        ranges = sorted(scm_taps.RANGES, key=lambda r: -r[0])
        free = [p for lo, hi in ranges for p in range(lo, hi + 1)
                if p not in used and scm_taps.port_ok(p)]
        if not free:
            return False, "no free add-on port for the YawVR tap"
        port = free[0]
    p, old = _tap_path(), _old_tap_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"name": O.YAWVR_TAP, "port": port, "enabled": True, "motion": True}, f, indent=1)
        f.write("\n")
    os.replace(p + ".tmp", p)
    moved = ""
    if os.path.isfile(old):          # yawvr.1 / .2 location: renamed so no version reads it (not deleted)
        aside = "%s.moved-%s" % (old, time.strftime("%Y%m%d_%H%M%S"))
        os.replace(old, aside)
        moved = "; the old file in taps.d was renamed to %s" % os.path.basename(aside)
    note = "" if port == O.YAWVR_PORT else " (61705 is taken: set the same port in GameLink's plugin settings)"
    return True, "written %s, UDP %d%s%s" % (p, port, note, moved)


def remove_tap():
    done = []
    for p in (_tap_path(), _old_tap_path()):
        if os.path.isfile(p):
            dst = "%s.removed-%s" % (p, time.strftime("%Y%m%d_%H%M%S"))
            os.replace(p, dst)
            done.append(dst)
    return True, ("renamed to %s" % ", ".join(done)) if done else "no tap file"


def output_state(outputs):
    """outputs = the installed outputs (list)."""
    act, why = O.read_active(default=outputs[0])
    if not os.path.exists(O.active_file()):
        return "TODO", "write %s: active output %s" % (O.active_file(), O.NAMES[outputs[0]])
    if act != "off" and act not in outputs:
        return "TODO", "active output is %s, which is not installed now: set it to %s" % (O.NAMES[act], O.NAMES[outputs[0]])
    if why.endswith("unreadable") or "unknown" in why:
        return "TODO", "%s: set it to %s" % (why, O.NAMES[outputs[0]])
    return "DONE", "active: %s (switch: sc_output.py %s)" % (
        O.NAMES[act], " | ".join(list(outputs) + ["off"]))


def fix_output(outputs):
    act, why = O.read_active(default=outputs[0])
    keep = os.path.exists(O.active_file()) and why == O.active_file() and (act == "off" or act in outputs)
    new = act if keep else outputs[0]
    return True, "active output %s (%s)" % (O.NAMES[new], O.write_active(new))


# ----------------------------------------------------------------------------- control window (0.3.1)
def save_config(cfg):
    """Write the installers' config.json (O.config_file()), keeping every other key."""
    p = O.config_file()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1)
        f.write("\n")
    os.replace(p + ".tmp", p)
    return p


def add_output(scan=None, say=print):
    """Control window "Install YawVR GameLink" (0.3.1: YawVR opt-in after an update, no setup
    program). The installer's YawVR steps for an install that has only SimHub:
      1. find GameLink (D6), 2. build + copy the plugin (step 11), 3. the YawVR tap file (step 12),
      4. "yawvr" added to the installed motion outputs (config.json) next to SimHub.
    The ACTIVE output is not changed (written as it is first, so it cannot follow the new list):
    nothing moves until you switch in the Motion output card. Stops at the first problem; a step
    already done is skipped. -> (ok, text)."""
    cfg = O._load_json(O.config_file()) or {}
    gl_dir, api_dir, how, _cands, problem = find_gamelink(cfg.get("gamelink_dir"))
    if not gl_dir:
        return False, problem
    say("YawVR: GameLink found: %s (%s)" % (gl_dir, how))
    st, det = plugin_state(gl_dir, api_dir, scan=scan)
    if st == "BLOCKED":
        return False, det
    if st == "TODO":
        say("YawVR: building the plugin (dotnet, about a minute): " + det)
        ok, res = install_plugin(gl_dir, api_dir)
        if not ok:
            return False, "plugin: " + res
        say("YawVR: plugin " + res)
    else:
        say("YawVR: plugin already installed: " + det)
    st, det = tap_state(True)
    if st == "TODO":
        ok, res = write_tap()
        if not ok:
            return False, "tap: " + res
        say("YawVR: tap " + res)
    before = O.installed(cfg)
    act, _why = O.read_active(default=before[0])
    if not os.path.exists(O.active_file()):
        O.write_active(act)                 # keep today's output active (SimHub)
    cfg[O.INSTALLED_KEY] = [o for o in O.OUTPUTS if o in before or o == "yawvr"]
    cfg["gamelink_dir"] = gl_dir
    path = save_config(cfg)
    return True, ("motion outputs now %s (saved in %s); active output still %s. Restart motion to load the "
                  "YawVR tap, then switch in the Motion output card." % (
                      " + ".join(O.NAMES[o] for o in cfg[O.INSTALLED_KEY]), path, O.NAMES[act]))


def gamelink_running(gl_dir, api_dir, scan):
    names = exe_names(gl_dir or "") + (exe_names(api_dir) if api_dir else [])
    return bool(names and scan(*names))


def start_gamelink(gl_dir, api_dir=None, scan=None, popen=subprocess.Popen, startfile=None):
    """Start YawVR GameLink (control window, setting "start_gamelink"). Steam install: through Steam
    (steam://rungameid/3376270, Steam picks Proton on Linux); another folder (SC_GAMELINK_DIR):
    its .exe on Windows only. -> (ok, text)."""
    if not gl_dir:
        return False, "GameLink not found"
    if scan is not None and gamelink_running(gl_dir, api_dir, scan):
        return True, "already running"
    url = "steam://rungameid/%s" % STEAM_APP
    steam = any(os.path.normcase(os.path.realpath(d)) == os.path.normcase(os.path.realpath(gl_dir))
                for d in steam_gamelink_dirs())
    kw = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
    try:
        if steam:
            if IS_WIN:
                (startfile or os.startfile)(url)
            else:
                cmd = [shutil.which("steam"), url] if shutil.which("steam") else ["xdg-open", url]
                popen(cmd, start_new_session=True, **kw)
            return True, "started through Steam (%s)" % url
        if IS_WIN:
            exes = [n for n in exe_names(gl_dir) if "yaw" in n or "gamelink" in n] or exe_names(gl_dir)
            if not exes:
                return False, "no .exe in %s" % gl_dir
            popen([os.path.join(gl_dir, exes[0])], cwd=gl_dir, **kw)
            return True, "started %s" % exes[0]
    except OSError as e:
        return False, "could not start GameLink (%s)" % e
    return False, "GameLink in %s is not a Steam install: start it yourself" % gl_dir


# ----------------------------------------------------------------------------- installer choice
def choose_outputs(option, cfg, menu=False, force_menu=False):
    """(choice, how): simhub | yawvr | both. An explicit option wins, then the saved choice; without
    either, a menu in a terminal (menu=True), else "simhub" (what every install did before)."""
    if option:
        return option, "--outputs"
    s = O.saved_choice(cfg)
    if s and not force_menu:
        return s, "saved"
    if menu:
        import scm_ui  # setup/linux (also on the Windows path list)
        if scm_ui.interactive():
            cur = O.CHOICES.index(s or "simhub")
            i = scm_ui.choose_one("Motion outputs (YawVR is an UNTESTED testing option):",
                                  [O.TITLES[c] for c in O.CHOICES], cur)
            if i is not None:
                return O.CHOICES[i], "chosen in the menu"
    return (s, "saved") if s else ("simhub", "default")


# ----------------------------------------------------------------------------- 0.3.0: profiles mode (opt-in)
PROFILES_FILE = "yawvr_profiles.json"
SINGLE_PROFILE = os.path.join(SRC, "default.yawglprofile")
MULTI_PROFILE = os.path.join(SRC, "multi.yawglprofile")
PROFILE_NAMES = {"single": "Star Citizen (SC Motion Bridge) - Single profile (untested).yawglprofile",
                 "multiple": "Star Citizen (SC Motion Bridge) - Multiple profiles per class (untested).yawglprofile"}
# 0.3.1: "Install YawVR GameLink" (Motion output card). The early-alpha warning and the outstanding issues are
# built into the release (updated with every patch) and mirrored in docs/YAWVR.md#known-issues.
ALPHA_TITLE = "Install YawVR GameLink - EARLY ALPHA"
ALPHA_WARNING = (
    "YawVR GameLink support is an EARLY ALPHA. Nobody has ridden it on a YawVR seat yet. A YawVR seat rotates a "
    "person: treat every first run as a test, start with the YawVR Emulator or an empty seat, keep the E-stop within "
    "reach, and keep gains low.\n\n"
    "Installing adds a second motion output next to SimHub. Nothing moves on the YawVR side until you choose it "
    "in the routing switch on this card.")
ALPHA_ISSUES = (
    ("Untested on hardware", "No tester has reported a ride on a YawVR seat or the Emulator yet; directions and "
     "scaling on a seat are unknown."),
    ("Linux", "Whether YawVR GameLink runs under Wine / Proton is unknown (one Wine user could not start it)."),
    ("GameLink start-up crash", "GameLink sometimes shows \"Main Dispatcher unhandled exception\" while it opens "
     "(about 1 in 33 starts with this plugin). Close it and start GameLink again."),
    ("Frozen profile copies", "GameLink freezes a duplicated profile: plugin updates that add inputs do not reach it. "
     "Re-import or rebuild your profile after a plugin update."),
    ("Profile storage unknown", "Where GameLink keeps duplicated profiles is unknown, so profiles made by Motion "
     "profiles are imported by hand."),
    ("Ground vehicles", "Ground rows are off: the ground-vehicle field mapping is only inferred (drive recording "
     "pending)."),
    ("Multiple profiles", "One profile per vehicle class is an untested opt-in and can give unexpected, possibly "
     "intense motion."),
    ("Vibration outputs", "GameLink outputs 3 / 4 = vibration amplitude / frequency is probable, not confirmed."),
    ("Routing (new)", "Motion goes to one program at a time (SimHub or GameLink). Shakers and GameLink vibration "
     "together is untested; a switch of motion between the programs is untested on a seat."),
    ("Vibration only", "Needs GameLink plugin 0.4 (installed by this button). With an older plugin that mode sends "
     "it nothing."),
    ("Restart motion", "Needed once after installing (the bridge reads the YawVR tap at start). It can show a false "
     "\"The bridge stopped during play\" message (B-1); motion comes back normally."),
)
ALPHA_DOC = "docs/YAWVR.md#known-issues"


def alpha_issues_text():
    return "\n".join("- %s: %s" % (t, d) for t, d in ALPHA_ISSUES)


MULTI_WARNING = (
    "MULTIPLE PROFILES (per vehicle class) are an UNTESTED opt-in.\n\n"
    "- Each class (Small, Medium, Large ships, Gravlev, Ground, On Foot, your own ships Ship1-3) moves the seat with "
    "its OWN rows in your GameLink profile. Settings copied or tuned for one class may not suit another: a class "
    "can give unexpected motion that may be QUITE INTENSE (a large ship's rows on a small, agile ship, a crash, "
    "a gravlev vehicle).\n"
    "- The plain inputs (YawRate, PitchRate, RollRate, ...) are then 0: a single-profile GameLink profile keeps "
    "the seat still, and you need a per-class profile (Motion profiles -> Create GameLink profile).\n"
    "- Test every class first with nobody in the seat or with the YawVR Emulator, gains low, E-stop within reach.\n"
    "- Back to one profile at any time: Back to a single profile (the plugin follows within about a second, "
    "with a 0.5 s fade).")


def profiles_file():
    """The opt-in file the plugin reads: SC_YAWVR_PROFILES, else <home>/sc_haptics/yawvr_profiles.json (the folder
    of the SC Haptics effects.json; under Wine the plugin finds the same file through WINEHOMEDIR / HOME)."""
    return os.environ.get("SC_YAWVR_PROFILES") or os.path.join(HOME, "sc_haptics", PROFILES_FILE)


def profiles_mode():
    """-> {"mode": "single"|"multiple", "how", "path", "set"}: the same rules as the plugin (LoadProfilesMode)."""
    p = profiles_file()
    out = {"mode": "single", "path": p, "set": ""}
    if not os.path.isfile(p):
        out["how"] = "default (no opt-in file)"
        return out
    try:
        with open(p, encoding="utf-8-sig") as f:
            d = json.load(f)
    except (OSError, ValueError):
        out["how"] = "opt-in file unreadable (counts as single)"
        return out
    if not isinstance(d, dict):
        out["how"] = "opt-in file unreadable (counts as single)"
        return out
    out["set"] = str(d.get("set") or "")
    if d.get("multiple_profiles") is True:
        if d.get("accepted") == "YES":
            out.update(mode="multiple", how="opted in %s" % out["set"])
        else:
            out["how"] = "opt-in file without the typed YES (counts as single)"
    else:
        out["how"] = "single profile chosen %s" % out["set"]
    return out


def set_profiles_mode(multiple, typed=None, by="control window"):
    """Write the opt-in file. multiple=True needs typed == "YES" (the warning was shown and accepted).
    -> (ok, text)."""
    if multiple and typed != "YES":
        return False, "not changed: multiple profiles need the typed YES after the warning"
    p = profiles_file()
    data = {"multiple_profiles": bool(multiple), "accepted": "YES" if multiple else "",
            "set": time.strftime("%Y-%m-%d %H:%M:%S"), "by": by,
            "note": ("Opt-in to one GameLink profile row set per vehicle class (UNTESTED; possibly intense motion). "
                     "Back to a single profile: set multiple_profiles to false or delete this file.") if multiple else
                    "Single profile (plugin 0.1 behaviour): only the plain inputs carry motion."}
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, p)
    except OSError as e:
        return False, "could not write %s (%s)" % (p, e)
    return True, ("MULTIPLE PROFILES on (opt-in) in %s: the class inputs carry motion, the plain inputs are 0. Use a "
                  "per-class GameLink profile." if multiple else
                  "SINGLE PROFILE in %s: the plain inputs carry motion, every class input is 0. Use a single-profile "
                  "GameLink profile.") % p


def export_profile(which, folder=None):
    """Copy the plugin's single (= GameLink's default) or per-class starting profile to
    ~/sc-motion-profiles/gamelink/ for GameLink's import. -> path."""
    src = SINGLE_PROFILE if which == "single" else MULTI_PROFILE
    folder = folder or os.path.join(HOME, "sc-motion-profiles", "gamelink")
    os.makedirs(folder, exist_ok=True)
    dst = os.path.join(folder, PROFILE_NAMES["single" if which == "single" else "multiple"])
    shutil.copyfile(src, dst)
    return dst


def back_to_single(by="control window", folder=None):
    """Roll back to one profile: the opt-in file says single, and the single starting profile is written for
    GameLink's import (your own profiles in GameLink are not touched). -> (ok, text, profile path or None)."""
    ok, text = set_profiles_mode(False, by=by)
    if not ok:
        return False, text, None
    try:
        path = export_profile("single", folder)
    except OSError as e:
        return True, text + " The single profile could not be written (%s): GameLink's own reset-to-default gives the " \
                            "same rows." % e, None
    return True, text + " Import %s in GameLink (or use its reset-to-default) and select it." % path, path


def _profiles_cli(args):
    cmd = args[0] if args else "status"
    if cmd == "status":
        m = profiles_mode()
        print("YawVR GameLink profiles: %s (%s)\nfile: %s" % (m["mode"].upper(), m["how"], m["path"]))
        return 0
    if cmd == "single":
        ok, text, _p = back_to_single(by="command line")
        print(text)
        return 0 if ok else 1
    if cmd == "multiple":
        print(MULTI_WARNING)
        try:
            typed = input("\nType YES to switch multiple profiles on: ").strip()
        except EOFError:
            typed = ""
        ok, text = set_profiles_mode(True, typed, by="command line")
        print(text)
        if ok:
            print("Starting per-class profile (0.1 values copied per class): %s" % export_profile("multiple"))
        return 0 if ok else 1
    print("usage: python3 setup/common/scm_yawvr.py profiles status|single|multiple")
    return 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["profiles"]:
        sys.exit(_profiles_cli(sys.argv[2:]))
    print("usage: python3 setup/common/scm_yawvr.py profiles status|single|multiple")
    sys.exit(1)
