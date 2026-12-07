#!/usr/bin/env python3
"""sc_uninstall_win.py - uninstall Motion Bridge Control (the Star Citizen motion bridge) on Windows.

  py -3 %USERPROFILE%\\sc-motion\\sc_uninstall_win.py            asks, then uninstalls (what Settings ->
                                                               Apps -> Motion Bridge Control -> Uninstall and
                                                               the Start menu entry run)
  py -3 sc_uninstall_win.py plan [--remove-settings] [--remove-logs]          read-only: what it would do
  py -3 sc_uninstall_win.py apply --yes [--remove-settings] [--remove-logs]   no questions (scripts, tests)
  py -3 sc_uninstall_win.py register                          (re)write the Apps entry + Start menu entry
                                                               (the installer's step 14 and the updater)

What it does, in this order. Parts 1-3 clean up other programs' folders: when one of them fails, the
program files, the Start menu entries and the Apps entry are kept, so you can run it again.
  1 certificate  every livemotion.crt copy under C:\\ProgramData\\D-BOX and C:\\Program Files\\D-BOX that
                 holds your certificate (lm.crt): D-BOX's original back (%USERPROFILE%\\livemotion.crt.orig);
                 without a saved original (newer HaptiSync ships none, so D-BOX never had that copy) the
                 copy is moved to the backup folder. D-BOX's connector folders stay.
  2 simdef       SimHub's "Star Citizen" game definition: the registration (.simlink) and, when it points at
                 the copy the installer put into SimHub's ExternalSims folder, that file -> backup folder
  3 plugin       <SimHub>\\SCHaptics.dll -> backup folder
  4 shortcuts    Start menu: "Motion Bridge Control", "Start StarCitizen - Motion Enabled",
                 "Uninstall Motion Bridge Control" (and the pre-0.3.0 "Star Citizen Motion - Control window")
  5 apps-entry   the entry in Settings -> Apps (HKCU ... \\Uninstall\\SC-Motion-Bridge)
  6 addons       each installed add-on's own remove step (its Start menu entries, launchers), then
                 %LOCALAPPDATA%\\sc-motion\\addons
  7 settings     ONLY with --remove-settings (or when you choose it): %USERPROFILE%\\sc_haptics (effects),
                 %APPDATA%\\sc-motion (saved choices, taps, window settings), %LOCALAPPDATA%\\sc-motion except its
                 log folders (connector vault, download cache), lm.crt, lm.key, lm_certs, livemotion.crt.orig,
                 sc_motion_update_backup, sc_certswap_backup
  7b logs        KEPT unless --remove-logs (or "y" to the question): %LOCALAPPDATA%\\sc-motion\\logs (error logs),
                 \\collected-logs (Collect logs zips), \\setup (setup logs and reports), lm_capture (run logs,
                 recordings). Collect-logs zips that older versions kept in <program folder>\\logs are moved to
                 %LOCALAPPDATA%\\sc-motion\\collected-logs first
  8 runtime      %USERPROFILE%\\sc-motion (the installed runtime copies, this program among them)
  9 program      the program folder the installer saved (%USERPROFILE%\\SC-Motion-Haptic-Bridge) and its
                 older copies (<folder>.old-<time>, kept by the setup program). A git clone is never
                 deleted (it may hold your own work): delete it yourself.
Never: Python and its modules, the .NET SDK, OpenSSL, SimHub (its settings, profiles, ShakeIt effects),
D-BOX HaptiSync Center, Star Citizen.
Backup folder: %USERPROFILE%\\sc_motion_uninstall_backup\\<time>\\ with manifest.json (only what was moved out of
D-BOX's and SimHub's folders). Refuses while Star Citizen, SimHub, Motion Bridge Control or the motion bridge
runs. Writing under C:\\ProgramData\\D-BOX needs administrator rights: it asks Windows for them (UAC).
Exit codes: 0 done (or plan shown), 1 usage, 2 something is running, 3 not confirmed, 6 a part failed.
Test overrides: SC_CERT_DRIVE_C, SC_SCM_INSTALL_DIR, SC_SCM_CONFIG, SC_SCM_REG_STANDIN (a JSON file in place of
the registry key), SC_SCM_LNK_STANDIN, SC_UNINSTALL_BACKUP, SC_UNINSTALL_NO_ELEVATE=1.
"""
import datetime
import json
import os
import shutil
import stat
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (HERE, os.path.join(os.path.dirname(os.path.dirname(HERE)), "setup", "common"),
           os.path.join(os.path.dirname(HERE), "common")):
    if os.path.isdir(_d) and _d not in sys.path:
        sys.path.append(_d)
import scm_common as C  # noqa: E402
import winproc  # noqa: E402

IS_WIN = os.name == "nt"
NAME = "Motion Bridge Control"
REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\SC-Motion-Bridge"
H = os.path.expanduser("~")
DRIVE = os.environ.get("SC_CERT_DRIVE_C", os.environ.get("SystemDrive", "C:") + "\\")
INSTALL = os.environ.get("SC_SCM_INSTALL_DIR", os.path.join(H, "sc-motion"))
APPDATA = os.environ.get("APPDATA") or os.path.join(H, "AppData", "Roaming")
LOCALAPPDATA = os.environ.get("LOCALAPPDATA") or os.path.join(H, "AppData", "Local")
CONFIG = os.environ.get("SC_SCM_CONFIG", os.path.join(APPDATA, "sc-motion", "config.json"))
START_MENU = os.path.join(APPDATA, "Microsoft", "Windows", "Start Menu", "Programs")
LAUNCHER_LNK = os.path.join(START_MENU, "Start StarCitizen - Motion Enabled.lnk")
UNINSTALL_LNK = os.path.join(START_MENU, "Uninstall %s.lnk" % NAME)
# Start menu entries that add-ons make (MFD 0.4's sc_mfd_install.py WIN_TITLES). Normally their own remove step
# deletes them (run below); this list only catches what a failed or missing remove step left behind.
ADDON_TITLES = ("Start StarCitizen - Motion + MFD", "Star Citizen - MFD", "Star Citizen - MFD Configurator",
                "Star Citizen - MFD Error Logs")
CRT = os.path.join(H, "lm.crt")
ORIG = os.path.join(H, "livemotion.crt.orig")
FOLDER_NAME = "SC-Motion-Haptic-Bridge"
RUNNING = ("sc_motion_server.py", "lm_simhub4t.py", "lm_simhub4.py", "lm_simhub3t.py", "sc_control.py")
# MFD2's programs (native) and MFD 0.4's script: a running copy keeps its files open (Windows cannot delete them)
MFD_PROGRAMS = ("sc-mfd2.exe", "sc-mfd2-config.exe", "sc-mfd2", "sc-mfd2-config", "sc_mfd.py")


# ----------------------------------------------------------------------------- the Apps entry
def _standin():
    return os.environ.get("SC_SCM_REG_STANDIN")


def reg_read():
    """-> dict of the Apps entry's values, or None."""
    if _standin():
        try:
            with open(_standin(), encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else None
        except (OSError, ValueError):
            return None
    if not IS_WIN:
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY) as k:
            out, i = {}, 0
            while True:
                try:
                    n, v, _t = winreg.EnumValue(k, i)
                except OSError:
                    break
                out[n] = v
                i += 1
            return out
    except OSError:
        return None


def reg_write(values):
    if _standin():
        os.makedirs(os.path.dirname(os.path.abspath(_standin())), exist_ok=True)
        with open(_standin(), "w", encoding="utf-8") as f:
            json.dump(values, f, indent=1, sort_keys=True)
        return True
    if not IS_WIN:
        return False
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, REG_KEY, 0, winreg.KEY_WRITE) as k:
        for n, v in values.items():
            winreg.SetValueEx(k, n, 0, winreg.REG_DWORD if isinstance(v, int) else winreg.REG_SZ, v)
    return True


def reg_delete():
    if _standin():
        if os.path.isfile(_standin()):
            os.remove(_standin())
        return True
    if not IS_WIN:
        return False
    import winreg
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG_KEY)
    except FileNotFoundError:
        pass
    return True


def load_config():
    try:
        with open(CONFIG, encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def version_of(root):
    for d in (root, INSTALL):
        try:
            with open(os.path.join(d or "", "release.json"), encoding="utf-8") as f:
                v = json.load(f).get("version")
            if v:
                return str(v)
        except (OSError, ValueError, AttributeError):
            continue
    return "development copy"


def uninstall_command(python_exe=None):
    """The command Settings -> Apps runs: python.exe (a console: the uninstaller asks in it)."""
    py = python_exe or sys.executable
    if py.lower().endswith("pythonw.exe"):
        cand = py[:-len("pythonw.exe")] + "python.exe"
        py = cand if os.path.isfile(cand) else py
    return '"%s" "%s"' % (py, os.path.join(INSTALL, "sc_uninstall_win.py"))


def wanted_entry(repo, python_exe=None):
    icon = None
    for rel in ("config/icons/sc-motion.ico",):
        p = os.path.join(repo or "", *rel.split("/"))
        if repo and os.path.isfile(p):
            icon = p
    v = {"DisplayName": NAME, "DisplayVersion": version_of(repo), "UninstallString": uninstall_command(python_exe),
         "InstallLocation": repo or INSTALL, "URLInfoAbout": "https://github.com/DMUSER15/SC-Motion-Haptic-Bridge",
         "Comments": "Star Citizen motion telemetry to SimHub (unofficial)", "NoModify": 1, "NoRepair": 1}
    if icon:
        v["DisplayIcon"] = icon
    return v


def entry_state(repo, python_exe=None):
    """-> (DONE|TODO, detail): the Apps entry and the Start menu's uninstall entry."""
    have = reg_read() or {}
    want = wanted_entry(repo, python_exe)
    same = all(have.get(k) == v for k, v in want.items())
    lnk = os.path.isfile(UNINSTALL_LNK)
    if same and lnk:
        return "DONE", "Settings -> Apps: %s %s; Start menu: Uninstall %s" % (NAME, want["DisplayVersion"], NAME)
    what = [] if same else ["the Settings -> Apps entry (%s %s)" % (NAME, want["DisplayVersion"])]
    if not lnk:
        what.append("the Start menu entry \"Uninstall %s\"" % NAME)
    return "TODO", "write " + " and ".join(what)


def make_uninstall_lnk(python_exe=None):
    if os.environ.get("SC_SCM_LNK_STANDIN") == "1" or not IS_WIN:
        if os.environ.get("SC_SCM_LNK_STANDIN") != "1":
            return False, "Windows only"
        os.makedirs(os.path.dirname(UNINSTALL_LNK), exist_ok=True)
        with open(UNINSTALL_LNK, "w", encoding="utf-8") as f:
            json.dump({"cmd": uninstall_command(python_exe)}, f)
        return True, "stand-in written"
    py = uninstall_command(python_exe).split('" "')[0].strip('"')
    q = lambda s: "'" + s.replace("'", "''") + "'"  # noqa: E731
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut(%s); $s.TargetPath=%s; $s.Arguments=%s; "
          "$s.WorkingDirectory=%s; $s.Description=%s; $s.Save()" % (
              q(UNINSTALL_LNK), q(py), q('"%s"' % os.path.join(INSTALL, "sc_uninstall_win.py")), q(H),
              q("Uninstall %s (asks first)" % NAME)))
    os.makedirs(os.path.dirname(UNINSTALL_LNK), exist_ok=True)
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           text=True, timeout=60, creationflags=0x08000000)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    return os.path.isfile(UNINSTALL_LNK), (r.stdout + r.stderr).strip() or "created"


def register(repo, python_exe=None):
    """Write the Apps entry and the Start menu's uninstall entry. -> (ok, text)."""
    if not (IS_WIN or _standin()):
        return False, "Windows only"
    try:
        reg_write(wanted_entry(repo, python_exe))
    except OSError as e:
        return False, "could not write the Settings -> Apps entry (%s)" % e
    ok, txt = (True, "") if os.path.isfile(UNINSTALL_LNK) else make_uninstall_lnk(python_exe)
    if not ok:
        return False, "Start menu entry \"Uninstall %s\" not created: %s" % (NAME, txt)
    return True, "Settings -> Apps: %s %s, and the Start menu entry \"Uninstall %s\"" % (NAME, version_of(repo), NAME)


# ----------------------------------------------------------------------------- what is there
def shortcut_paths():
    out = [LAUNCHER_LNK, UNINSTALL_LNK] + [os.path.join(START_MENU, t + ".lnk") for t in ADDON_TITLES]
    try:
        import winshortcut as WS
        out += [WS.lnk_path()] + [os.path.join(WS.start_menu(), t + ".lnk") for t in WS.OLD_TITLES]
    except Exception:  # noqa: BLE001  an older runtime copy: the names of 0.2.x / 0.3.0
        out += [os.path.join(START_MENU, NAME + ".lnk"), os.path.join(START_MENU, "Star Citizen Motion - Control window.lnk")]
    # the same entries in the all-users Start menu (an elevated or older install may have put one there;
    # VM 2026-12-03: "Start StarCitizen - Motion Enabled" was still listed after Uninstall)
    common = os.path.join(os.environ.get("ProgramData") or r"C:\ProgramData", "Microsoft", "Windows", "Start Menu",
                          "Programs")
    out += [os.path.join(common, os.path.basename(p)) for p in list(out)]
    seen = []
    for p in out:
        if p not in seen:
            seen.append(p)
    return seen


def sha(p):
    try:
        return C.sha256(p)
    except OSError:
        return None


def cert_plan():
    """-> [(path, action)]: action restore (D-BOX's original back) or move (D-BOX never had it)."""
    if not os.path.isfile(CRT):
        return []
    mine = sha(CRT)
    orig_ok = os.path.isfile(ORIG) and sha(ORIG) == C.DBOX_ORIG_SHA
    return [(p, "restore" if orig_ok else "move") for p in C.dbox_cert_copies(DRIVE) if sha(p) == mine]


def simdef_plan(cfg):
    """-> [(path, why)] files of SimHub's Star Citizen definition to move to the backup."""
    try:
        import scm_simdef as SD
    except ImportError:
        return []
    simhub = cfg.get("simhub_dir")
    out = []
    link = os.path.join(LOCALAPPDATA, SD.REG_REL)
    if os.path.isfile(link):
        out.append((link, "registration"))
    if simhub:
        target = os.path.join(simhub, SD.EXTERNAL_REL, SD.SIMDEF_NAME)
        try:
            with open(link, encoding="utf-8-sig") as f:
                reg = f.read().strip()
        except OSError:
            reg = ""
        if os.path.isfile(target) and (not reg or os.path.normcase(os.path.normpath(reg)) ==
                                       os.path.normcase(os.path.normpath(target))):
            out.append((target, "game definition"))
    return out


def program_folders(cfg):
    """-> ([(folder, delete?, why)]): the saved program folder and its .old-<time> copies."""
    out = []
    repo = cfg.get("repo")
    cands = []
    if repo:
        cands.append(repo)
        parent, base = os.path.split(os.path.normpath(repo))
        try:
            cands += sorted(os.path.join(parent, n) for n in os.listdir(parent)
                            if n.startswith(base + ".old-") or n.startswith(base + ".new-"))
        except OSError:
            pass
    for d in cands:
        if not os.path.isfile(os.path.join(d, "setup", "common", "scm_common.py")):
            continue
        if os.path.isdir(os.path.join(d, ".git")):
            out.append((d, False, "a git clone (may hold your own work): delete it yourself"))
        else:
            out.append((d, True, "program folder"))
    return out


LOCAL_SCM = os.path.join(LOCALAPPDATA, "sc-motion")
COLLECTED = os.path.join(LOCAL_SCM, "collected-logs")
LOG_NAMES = ("logs", "collected-logs", "setup")     # log folders inside %LOCALAPPDATA%\sc-motion (setup = reports)


def settings_paths():
    """Settings (removed only with --remove-settings). Logs are not settings: see log_paths()."""
    local = []
    try:
        local = [os.path.join(LOCAL_SCM, n) for n in sorted(os.listdir(LOCAL_SCM))
                 if n not in LOG_NAMES and n != "addons"]
    except OSError:
        pass
    return [p for p in [os.path.join(H, "sc_haptics"), os.path.join(APPDATA, "sc-motion")] + local
            + [CRT, os.path.join(H, "lm.key"), os.path.join(H, "lm_certs"), ORIG,
               os.path.join(H, "sc_motion_update_backup"), os.path.join(H, "sc_certswap_backup")]
            if os.path.lexists(p)]


def log_paths():
    """Logs: run logs, error logs, Collect-logs zips, setup reports. KEPT unless --remove-logs (user rule
    2026-12-05: logs survive an uninstall by default)."""
    return [p for p in [os.path.join(LOCAL_SCM, n) for n in LOG_NAMES] + [os.path.join(H, "lm_capture")]
            if os.path.lexists(p)]


def running_now():
    """-> [what runs that must not]."""
    out = []
    if winproc.scan("starcitizen.exe"):
        out.append("Star Citizen (quit the game)")
    if winproc.scan("simhubwpf.exe"):
        out.append("SimHub (close it: its plugin and game definition are removed)")
    hits = winproc.scan(*RUNNING)
    if any("sc_control.py" in h[1].lower() for h in hits):
        out.append("%s (close it)" % NAME)
    if any("sc_control.py" not in h[1].lower() for h in hits):
        out.append("the motion bridge (stop motion in %s, or: py -3 %s stop)" % (NAME, os.path.join(INSTALL, "sc_start_win.py")))
    holder = getattr(C, "pipeline_holder", lambda: None)()
    if holder and not any("sc_control.py" in h[1].lower() for h in hits):
        out.append("%s (close it)" % holder["name"])         # e.g. the terminal launcher, or a renamed window
    if winproc.scan(*MFD_PROGRAMS):
        out.append("the MFD add-on (close the MFD window and its configurator: its files are removed)")
    return out


def plan(remove_settings, remove_logs=False):
    """-> list of (part, title, [(path, action, note)])."""
    cfg = load_config()
    parts = []
    parts.append(("certificate", "D-BOX's certificate files",
                  [(p, a, "D-BOX's original back" if a == "restore" else "D-BOX never had this copy: moved to the backup")
                   for p, a in cert_plan()]))
    parts.append(("simdef", "SimHub's \"Star Citizen\" game definition", [(p, "move", w) for p, w in simdef_plan(cfg)]))
    plug = os.path.join(cfg.get("simhub_dir") or "", "SCHaptics.dll")
    parts.append(("plugin", "SC Haptics plugin in SimHub",
                  [(plug, "move", "")] if cfg.get("simhub_dir") and os.path.isfile(plug) else []))
    parts.append(("shortcuts", "Start menu entries", [(p, "delete", "") for p in shortcut_paths() if os.path.lexists(p)]))
    parts.append(("apps-entry", "Settings -> Apps entry", [(REG_KEY, "delete", "")] if reg_read() is not None else []))
    addons = os.path.join(LOCALAPPDATA, "sc-motion", "addons")
    parts.append(("addons", "Installed add-ons", [(addons, "delete", "")] if os.path.isdir(addons) else []))
    sett = settings_paths()
    parts.append(("settings", "Your settings and certificate",
                  [(p, "delete" if remove_settings else "keep", "") for p in sett]))
    # Collect-logs zips of versions before 0.3.0-alpha.installer.7 sit in the program folder's logs\: move them
    # out first so deleting the program folder does not take them (or delete them with --remove-logs)
    old_logs = [os.path.join(d, "logs") for d, ok, _w in program_folders(load_config()) if ok
                and os.path.isdir(os.path.join(d, "logs"))]
    parts.append(("logs", "Your logs (run logs, error logs, Collect-logs zips, setup reports)",
                  [(p, "delete" if remove_logs else "keep", "") for p in log_paths()]
                  + [(p, "delete" if remove_logs else "save-logs", "" if remove_logs else "to " + COLLECTED)
                     for p in old_logs]))
    parts.append(("runtime", "Installed runtime files", [(INSTALL, "delete", "")] if os.path.isdir(INSTALL) else []))
    parts.append(("program", "Program folder", [(d, "delete" if ok else "keep", why) for d, ok, why in program_folders(cfg)]))
    return parts


ACTION_WORDS = {"restore": "put back D-BOX's original", "move": "move to the backup", "delete": "delete",
                "keep": "keep", "save-logs": "move your logs out"}


def show(parts, say=print):
    for part, title, items in parts:
        say("  %s:" % title)
        if not items:
            say("      nothing to do")
        for p, a, note in items:
            say("      %-26s %s%s" % (ACTION_WORDS[a], p, ("   (%s)" % note) if note else ""))
    say("  Never touched: Python and its modules, the .NET SDK, OpenSSL, SimHub's settings and profiles, D-BOX "
        "HaptiSync Center, Star Citizen.")


# ----------------------------------------------------------------------------- doing it
def _rm(path):
    def onerr(func, p, _exc):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            raise
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path, onerror=onerr)
    elif os.path.lexists(path):
        os.remove(path)


def backup_root():
    base = os.environ.get("SC_UNINSTALL_BACKUP") or os.path.join(H, "sc_motion_uninstall_backup")
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    d, n = os.path.join(base, stamp), 1
    while os.path.exists(d):
        n += 1
        d = os.path.join(base, "%s-%d" % (stamp, n))
    return d


def _backup_name(bdir, path):
    """Keep the folder layout in the backup: C:\\ProgramData\\D-BOX\\x -> <bdir>\\C\\ProgramData\\D-BOX\\x."""
    drive, rest = os.path.splitdrive(os.path.abspath(path))
    return os.path.join(bdir, (drive.rstrip(":\\/") or "root"), rest.lstrip("\\/"))


def remove_addons(say=print):
    """Run every installed add-on's own remove step (Start menu entries, tap files, launchers) before the add-on
    folder is deleted. VM 2026-12-05: the MFD's "Start StarCitizen - Motion + MFD" entry stayed after Uninstall
    because the folder was deleted without it. -> [problem text]."""
    # The installed uninstaller (%USERPROFILE%\sc-motion) has no scm_addons.py next to it (on purpose: a copy
    # there hid the control window's MFD card): load it from the program folder, which is still there
    # because the add-ons part runs before the program folder part (VM 2026-12-07: add-ons stayed).
    try:
        import scm_addons as A
    except ImportError:
        for d, _ok, _why in program_folders(load_config()):
            common = os.path.join(d, "setup", "common")
            if os.path.isfile(os.path.join(common, "scm_addons.py")) and common not in sys.path:
                sys.path.append(common)
                break
        try:
            import scm_addons as A
        except ImportError as e:
            return ["add-on remove steps not run (%s)" % e]
    probs = []
    for name in sorted(A.installed()):
        lines = []
        try:
            A.cmd_remove(name, ["--yes"], say=lines.append)
        except Exception as e:  # noqa: BLE001  one add-on must not stop the uninstall
            probs.append("%s: %s" % (name, e))
        for ln in lines:
            say("      " + ln)
    return probs


def apply(remove_settings, say=print, remove_logs=False):
    """-> (exit code, [(part, ok, text)])."""
    busy = running_now()
    if busy:
        for x in busy:
            say("REFUSED: running: %s" % x)
        return 2, []
    parts = plan(remove_settings, remove_logs)
    bdir = backup_root()
    record = {"time": os.path.basename(bdir), "version": version_of(load_config().get("repo")), "moved": [],
              "restored": [], "deleted": []}
    results = []
    failed_cleanup = False
    os.chdir(H)      # never stand in a folder that is about to be deleted
    for part, title, items in parts:
        if part in ("shortcuts", "apps-entry", "runtime", "program") and failed_cleanup:
            results.append((part, False, "kept, so you can run the uninstaller again after fixing the part that failed"))
            continue
        errs, done = [], 0
        for path, action, _note in items:
            try:
                if action == "keep":
                    continue
                if action == "restore":
                    dst = _backup_name(bdir, path)
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copy2(path, dst)
                    shutil.copyfile(ORIG, path)
                    if sha(path) != C.DBOX_ORIG_SHA:
                        raise OSError("the copy does not match D-BOX's original after writing it")
                    record["restored"].append(path)
                elif action == "move":
                    dst = _backup_name(bdir, path)
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.move(path, dst)
                    record["moved"].append({"from": path, "to": dst})
                elif part == "apps-entry":
                    reg_delete()
                    record["deleted"].append(path)
                elif action == "save-logs":
                    dst = os.path.join(COLLECTED, "from-%s-%s" % (os.path.basename(os.path.dirname(path)),
                                                                  os.path.basename(bdir)))
                    os.makedirs(COLLECTED, exist_ok=True)
                    shutil.move(path, dst)
                    record["moved"].append({"from": path, "to": dst})
                elif part == "addons":
                    errs.extend(remove_addons(say))
                    _rm(path)
                    record["deleted"].append(path)
                else:
                    _rm(path)
                    record["deleted"].append(path)
                done += 1
            except PermissionError as e:
                errs.append("%s: no permission (%s); run the uninstaller as administrator" % (path, e.strerror or e))
            except OSError as e:
                errs.append("%s: %s" % (path, e))
        if errs:
            results.append((part, False, "; ".join(errs)))
            if part in ("certificate", "simdef", "plugin"):
                failed_cleanup = True
        else:
            results.append((part, True, "%d done" % done if done else "nothing to do"))
    if record["moved"] or record["restored"]:
        os.makedirs(bdir, exist_ok=True)
        with open(os.path.join(bdir, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(record, f, indent=1)
            f.write("\n")
        results.append(("backup", True, bdir))
    code = 6 if any(not ok for p, ok, _t in results if p != "backup") else 0
    return code, results


# ----------------------------------------------------------------------------- rights
def is_admin():
    if not IS_WIN:
        return True
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


def relaunch_elevated(args):
    """Windows: start this program again with administrator rights (UAC). -> True when started."""
    if not IS_WIN or os.environ.get("SC_UNINSTALL_NO_ELEVATE") == "1":
        return False
    import ctypes
    params = " ".join('"%s"' % a for a in [os.path.abspath(__file__)] + list(args))
    try:
        return int(ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)) > 32
    except Exception:  # noqa: BLE001
        return False


def needs_admin():
    """Writing D-BOX's certificate copies under C:\\ProgramData / C:\\Program Files."""
    return bool(cert_plan()) and not is_admin()


# ----------------------------------------------------------------------------- main
def ask(prompt, default=""):
    try:
        return input(prompt).strip()
    except (EOFError, OSError, RuntimeError):
        return default


def pause():
    if sys.stdin and sys.stdin.isatty():
        ask("\nPress Enter to close this window.")


def interactive():
    print("%s %s - uninstall\n" % (NAME, version_of(load_config().get("repo"))))
    busy = running_now()
    if busy:
        print("Close these first, then start the uninstaller again:")
        for x in busy:
            print("  - " + x)
        pause()
        return 2
    if needs_admin():
        print("Putting D-BOX's certificate files back needs administrator rights; Windows asks for them now.")
        if relaunch_elevated(["--elevated"]):
            return 0
        print("Not started as administrator: the certificate part will probably fail (nothing else is removed then).\n")
    print("This is what will happen:")
    show(plan(False))
    print("\nYour settings (effects, saved choices, your certificate) are KEPT unless you choose 2.")
    print("Your logs (run logs, error logs, Collect-logs zips in %s) are KEPT unless you say so below." % COLLECTED)
    a = ask("\n  1 = uninstall, keep my settings\n  2 = uninstall and remove my settings too\n  q = cancel\n"
            "Your choice (1/2/q, Enter = cancel): ").lower()
    if a not in ("1", "2"):
        print("Cancelled; nothing was changed.")
        pause()
        return 3
    rl = ask("\n  [ ] Also delete your logs? (y = delete them, Enter = keep them): ").lower() in ("y", "yes")
    code, results = apply(a == "2", remove_logs=rl)
    print()
    for part, ok, text in results:
        print("  %-12s %s  %s" % (part, "done" if ok else "NOT DONE", text))
    if code == 0:
        print("\n%s is uninstalled." % NAME)
        print("If you set D-BOX's Motion Engine service to Manual for the bridge, set it back to Automatic to use "
              "D-BOX's own motion again.")
    elif code == 6:
        print("\nSome parts were not done (see above). Fix the cause and start the uninstaller again.")
    pause()
    return code


def main(argv):
    args = [a for a in argv[1:] if a != "--elevated"]
    cmd = args[0] if args and not args[0].startswith("-") else None
    opts = args[1:] if cmd else args
    remove = "--remove-settings" in opts
    remove_logs = "--remove-logs" in opts
    unknown = [o for o in opts if o not in ("--remove-settings", "--remove-logs", "--yes")]
    if unknown or cmd not in (None, "plan", "apply", "register"):
        print(__doc__)
        return 1
    if cmd is None:
        return interactive()
    if cmd == "register":
        cfg = load_config()
        ok, text = register(cfg.get("repo"))
        print(("OK: " if ok else "NOT DONE: ") + text)
        return 0 if ok else 6
    if cmd == "plan":
        print("%s uninstall plan (read-only)" % NAME)
        show(plan(remove, remove_logs))
        busy = running_now()
        if busy:
            print("Running now (apply refuses until closed): " + "; ".join(busy))
        return 0
    if "--yes" not in opts:
        print("apply needs --yes (or start without arguments: it asks)")
        return 3
    code, results = apply(remove, remove_logs=remove_logs)
    for part, ok, text in results:
        print("%-12s %s  %s" % (part, "done" if ok else "NOT DONE", text))
        C.event("uninstall", part=part, ok=ok, detail=text)
    print("RESULT: %s" % {0: "uninstalled", 2: "refused (something is running)", 6: "a part failed"}.get(code, code))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
