#!/usr/bin/env python3
"""sc_control.py - the Star Citizen motion control window (replaces the terminal launcher's
prompts with buttons; the terminal launcher scripts/sc_start.py stays as it is).

  python3 ~/sc-motion-bridge/gui/sc_control.py            normal mode
  python3 ~/sc-motion-bridge/gui/sc_control.py --dev      developer mode (private: developer tee,
                                                          logging tools card), if tools/dev exists
  python3 ~/sc-motion-bridge/gui/sc_control.py --check    no window: print what the window would
                                                          show (status of every part) and exit

What it shows and does (cards, top to bottom; gui/panels.json):
  Updates        checks every installed app when the window opens (motion bridge, the THANOS
                 connection tool on Linux, the MFD add-on) and asks before updating, with a
                 summary of the changes; platform-movement changes need YES typed
  Motion bridge  heartbeat (the light flashes with every bridge status line), certificates
                 (installed correctly or not), the start-up steps; Start / Stop / Repair
  SimHub         running, or an orphan process (listed but its Wine server is gone): End orphan
                 and restart (after a rig check); started automatically after the bridge
                 self-test, like the terminal launcher
  RSI Launcher   running or not; Launch only after the rig check, when the bridge answers and
                 SimHub runs; closes the launcher 30 s after the game exits (cancellable)
  MFD add-on     (if installed) running or not; the MFD configurator
  Logs           open the newest log in your text editor; a log viewer
  Logging tools  (developer mode only) choose, start, watch and stop the logging tools
Closing the window stops the bridge, capture server and add-ons (SimHub stays, like the
terminal launcher). Problems go to the project error log (program sc-control / sc-control-dev).
Needs PySide6. Settings: ~/.config/sc-motion/control.json.

Windows: Start menu "Motion Bridge Control" (installer step 13), or
  py -3 <repository folder>\\gui\\sc_control.py
It drives the installed %USERPROFILE%\\sc-motion\\sc_start_win.py (same steps as the terminal
launcher), starts SimHub and the RSI Launcher directly, and has no Wine card. Without PySide6 it
offers to install it (pip, for your user). Settings: %APPDATA%\\sc-motion\\control.json.
"""
import argparse
import importlib.util
import os
import signal
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
DEV_PROFILE = os.path.join(REPO, "tools", "dev", "gui_profile.py")
TITLE = "Motion Bridge Control"
CREATE_NO_WINDOW = 0x08000000
PYSIDE_HINT = {"linux": "sudo pacman -S --needed pyside6",
               "windows": "py -3 -m pip install --user PySide6"}
TERMINAL_HINT = {"linux": "python3 ~/sc_start.py",
                 "windows": r"%USERPROFILE%\sc-motion\Start-SCMotion.cmd"}


def quiet_children():
    """Windows: programs this window starts without a creationflags of their own (git, pip,
    PowerShell, the bridge under python.exe) get no console window of their own. SimHub and the
    RSI Launcher are started with their own flags and are not affected."""
    import subprocess
    if os.name != "nt" or getattr(subprocess.Popen, "_sc_quiet", False):
        return
    orig = subprocess.Popen.__init__

    def init(self, *args, **kw):
        if not kw.get("creationflags"):
            kw["creationflags"] = CREATE_NO_WINDOW
        orig(self, *args, **kw)
    subprocess.Popen.__init__ = init
    subprocess.Popen._sc_quiet = True


def message_box(text, title=TITLE, yes_no=False):
    """A native Windows message box (no Qt needed). -> True for OK / Yes."""
    try:
        import ctypes
        flags = (0x04 | 0x20) if yes_no else 0x40            # MB_YESNO|MB_ICONQUESTION, MB_ICONINFORMATION
        return ctypes.windll.user32.MessageBoxW(None, text, title, flags) in (1, 6)   # IDOK, IDYES
    except Exception:  # noqa: BLE001  no Windows GUI: the console line below still says it
        print(text)
        return False


def offer_pyside_windows():
    """No PySide6 on Windows: offer to install it with pip for this user, in a console window
    that shows pip's progress. -> True when PySide6 can be imported afterwards."""
    import subprocess
    if not message_box("Motion Bridge Control needs PySide6 (the Qt library for Python, about 200 MB).\n\n"
                       "Install it now for your Windows user with pip?\n\n"
                       "Without it, the terminal launcher still works (%USERPROFILE%\\sc-motion\\"
                       "Start-SCMotion.cmd).", yes_no=True):
        return False
    py = os.path.join(os.path.dirname(sys.executable), "python.exe")
    py = py if os.path.isfile(py) else sys.executable
    cmd = ('"%s" -m pip install --user PySide6 && echo. && echo PySide6 installed; this window closes in 5 s. '
           '&& timeout /t 5 >nul || (echo. & echo pip failed, see above. & pause)' % py)
    try:
        subprocess.call(["cmd.exe", "/c", cmd], creationflags=0x00000010)   # CREATE_NEW_CONSOLE
    except OSError as e:
        message_box("Could not start pip (%s).\n\nInstall it from a terminal:\n%s" % (e, PYSIDE_HINT["windows"]))
        return False
    try:
        import importlib
        importlib.invalidate_caches()
        import site
        if site.ENABLE_USER_SITE and site.getusersitepackages() not in sys.path:
            sys.path.append(site.getusersitepackages())
        import PySide6  # noqa: F401
        return True
    except ImportError:
        message_box("PySide6 is still not available.\n\nInstall it from a terminal:\n" + PYSIDE_HINT["windows"])
        return False


ICON_FILES = ("config/icons/sc-motion.svg", "config/icons/sc-motion.png", "docs/logo.svg", "docs/logo.png")


def app_icon(repo=REPO):
    """The project's own logo for the window (never the game's RSI icon); None if no logo file."""
    for rel in ICON_FILES:
        path = os.path.join(repo, rel)
        if os.path.isfile(path):
            return path
    return None


DESKTOP_NAMES = {"sc-control": "Motion Bridge Control",
                 "sc-control-dev": "Motion Bridge Control (developer)"}
# names of earlier versions: an entry written by sc_control.py with one of these is renamed
OLD_DESKTOP_NAMES = ("Star Citizen Motion - Control window", "Star Citizen Motion - Control window (developer)")


def ensure_desktop_entry(desktop_id, dev=False, home=None, python=None, icon=None):
    """Linux: the taskbar / dock icon of a Wayland window comes from the menu entry named like the window's
    app id (sc-control.desktop), not from the window itself; without one the window has no logo. Writes
    ~/.local/share/applications/<id>.desktop when it is missing (never replaces one), with this copy's
    sc_control.py and logo. -> path written, or None."""
    if sys.platform.startswith("win") or sys.platform == "darwin":
        return None
    home = home or os.path.expanduser("~")
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    path = os.path.join(base, "applications", desktop_id + ".desktop")
    if os.path.exists(path):
        # never replaces an entry, except one this program wrote under an earlier name (0.3.0 rename)
        try:
            with open(path, encoding="utf-8") as f:
                old = f.read()
        except OSError:
            return None
        if "X-SC-Motion=written by sc_control.py" not in old or \
                not any("Name=%s\n" % n in old for n in OLD_DESKTOP_NAMES):
            return None
    icon = icon if icon is not None else app_icon()
    script = os.path.join(HERE, "sc_control.py")

    def q(s):
        return '"%s"' % s.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    lines = ["[Desktop Entry]", "Type=Application", "Name=%s" % DESKTOP_NAMES.get(desktop_id, desktop_id),
             "Comment=Start and watch the Star Citizen motion bridge, SimHub and the RSI Launcher",
             "Exec=%s %s%s" % (q(python or sys.executable), q(script), " --dev" if dev else ""),
             "Terminal=false", "Categories=Game;Utility;", "StartupWMClass=%s" % desktop_id,
             "X-SC-Motion=written by sc_control.py; delete it to have it written again"]
    if icon:
        lines.insert(4, "Icon=%s" % icon)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        os.replace(tmp, path)
    except OSError:
        return None
    return path


RESTART_ENV = "SC_CONTROL_RESTARTED"     # set by the window when it restarts itself (update): wait for the lock


def instance_name():
    """The local socket a running control window listens on (one per user)."""
    import getpass
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001
        user = "user"
    return "sc-motion-control-" + "".join(ch for ch in user if ch.isalnum() or ch in "-_")


def ask_running_window_to_show(QtNetwork, timeout_ms=800):
    """Second start: ask the open control window to come to the front. -> True when it answered."""
    sock = QtNetwork.QLocalSocket()
    sock.connectToServer(instance_name())
    if not sock.waitForConnected(timeout_ms):
        return False
    sock.write(b"show\n")
    sock.waitForBytesWritten(timeout_ms)
    ok = sock.waitForReadyRead(timeout_ms) and bytes(sock.readAll()).startswith(b"ok")
    sock.disconnectFromServer()
    return ok


def serve_show_requests(win, control, QtNetwork):
    """The open window answers a second start by coming to the front (Wayland may only flash it in the taskbar).
    -> the server (keep a reference), or None."""
    name = instance_name()
    QtNetwork.QLocalServer.removeServer(name)     # a stale socket of a crashed window (we hold the pipeline lock)
    server = QtNetwork.QLocalServer(win)
    if not server.listen(name):
        return None

    def on_conn():
        while server.hasPendingConnections():
            c = server.nextPendingConnection()
            c.waitForReadyRead(300)
            c.readAll()
            c.write(b"ok\n")
            c.flush()
            c.disconnectFromServer()
            control.say("Motion Bridge Control was opened a second time; this window is the one in use (brought to the front)")
            win.showNormal()
            win.raise_()
            win.activateWindow()
    server.newConnection.connect(on_conn)
    return server


def second_start_text(control, owner):
    """The message of a refused second start (CW-1)."""
    who = control.owner_text(owner)
    if owner and str(owner.get("program", "")).startswith("sc-control"):
        return ("Already open: %s.\n\nUse that window (check the taskbar). A second window "
                "would stop its bridge and capture server and cut the game's motion connection, so this one "
                "does not open." % who)
    return ("The motion pipeline is already running in %s.\n\nUse that one, or close it first (Ctrl-C in its "
            "terminal, or close its console window), then open Motion Bridge Control again. Nothing was stopped." % who)


def load_profile(dev):
    if not dev or not os.path.isfile(DEV_PROFILE):
        return None
    spec = importlib.util.spec_from_file_location("sc_gui_profile", DEV_PROFILE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def print_check(control, profile):
    import scm_control as C
    s = control.probe()
    print("bridge:   %s (%s)" % (s["bridge"]["light"], s["bridge"]["text"]))
    print("simhub:   %s (%s)" % (s["simhub"]["light"], s["simhub"]["text"]))
    print("game:     %s (%s)" % (s["game"]["light"], s["game"]["text"]))
    rc = control.cert_check()
    print("certs:    %s (%s)" % (control.st["cert"]["light"], control.st["cert"]["text"]))
    mfd = control.mfd_info()
    print("mfd:      %s" % ("installed %s" % mfd["version"] if mfd.get("installed") else "not installed"))
    print("latest log: %s" % control.latest_log())
    owner = getattr(control.sc, "pipeline_owner", lambda: None)()
    print("pipeline: %s" % (("run by " + control.owner_text(owner)) if owner else "no program holds it"))
    print("game gate: %s" % ("; ".join(control.game_gate()) or "open"))
    entries = C.load_registry(profile is not None, profile)
    print("cards:    %s" % ", ".join("%s(%s)" % (e["id"], e.get("tier", "public")) for e in entries))
    return 0 if rc in (0, 9, None) else 1


def remove_legacy_entry(C):
    """Windows, 0.3.1: this window is the one Start menu entry; the old terminal-launcher entry
    ("Start StarCitizen - Motion Enabled") is moved out of the Start menu (winshortcut.py). Here as
    well as in the installer and the updater, because an update is applied by the updater version
    that was running, which may not know this step yet. -> text when something was moved, else ''."""
    if C.PLATFORM != "windows":
        return ""
    try:
        d = os.path.join(REPO, "setup", "windows")
        if d not in sys.path:
            sys.path.insert(0, d)
        import winshortcut
        moved, text = winshortcut.remove_legacy_entry(C.INSTALL_DIR, REPO)
        return text if moved else ""
    except Exception as e:  # noqa: BLE001  never stops the window
        return "old Start menu entry not moved (%s)" % e


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sc_control.py", description=__doc__.split("\n")[0],
                                 epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dev", action="store_true", help="developer mode (private)")
    ap.add_argument("--check", action="store_true", help="print the status and exit (no window)")
    ap.add_argument("--no-autostart", action="store_true", help="do not start the bridge when the window opens")
    a = ap.parse_args(argv)
    profile = load_profile(a.dev)
    if a.dev and profile is None:
        print("developer mode is not available in this copy (no tools/dev); starting in normal mode")
    import scm_control as C
    win_gui = C.PLATFORM == "windows" and not a.check
    if win_gui:
        quiet_children()
    try:
        sc = C.load_launcher(profile)
    except C.LauncherMissing as e:
        if win_gui:
            message_box("Motion Bridge Control cannot start:\n\n%s" % e)
        print(e)
        return 3
    settings = C.load_settings()
    if a.no_autostart:
        settings["autostart"] = False
    control = C.Control(sc, platform=C.PLATFORM, settings=settings, profile=profile)
    if a.check:
        return print_check(control, profile)
    # CW-1: one pipeline at a time. Claimed before the update check and the start: a second window used to
    # stop the first one's bridge and capture server as "leftovers".
    ok, owner = control.claim("sc-control-dev" if profile else "sc-control",
                              wait=15.0 if os.environ.pop(RESTART_ENV, None) else 0.0)
    try:
        from PySide6 import QtCore, QtGui, QtWidgets
    except ImportError:
        if not ok:
            text = second_start_text(control, owner)
            message_box(text) if win_gui else print(text)
            return 4
        if not (win_gui and offer_pyside_windows()):
            print("Motion Bridge Control needs PySide6: %s\n(the terminal launcher works without it: %s)"
                  % (PYSIDE_HINT.get(C.PLATFORM, "pip install PySide6"), TERMINAL_HINT.get(C.PLATFORM, "")))
            return 2
        from PySide6 import QtCore, QtGui, QtWidgets
    try:
        from PySide6 import QtNetwork
    except ImportError:
        QtNetwork = None
    if not ok:
        text = second_start_text(control, owner)
        print(text)
        app = QtWidgets.QApplication(sys.argv[:1])
        shown = QtNetwork is not None and ask_running_window_to_show(QtNetwork)
        if os.environ.get("SC_MOTION_NO_POPUPS") != "1":
            QtWidgets.QMessageBox.information(None, TITLE, text + ("\n\n(It was asked to come to the front.)" if shown else ""))
        return 4
    EL = getattr(sc, "EL", None)
    if EL is not None:
        EL.start("sc-control-dev" if profile else "sc-control")
    code = 0
    try:
        import window
        app = QtWidgets.QApplication(sys.argv[:1])
        app.setApplicationName("sc-control")
        app.setDesktopFileName("sc-control-dev" if profile else "sc-control")
        made = ensure_desktop_entry("sc-control-dev" if profile else "sc-control", dev=profile is not None)
        if made:
            control.say("menu entry for the window's icon written: %s" % made)
        legacy = remove_legacy_entry(C)
        if legacy:
            control.say(legacy)
        icon = app_icon()
        if icon:
            app.setWindowIcon(QtGui.QIcon(icon))
        ctx = window.Ctx(control, profile, profile is not None)
        title = getattr(profile, "TITLE", None) or TITLE
        win = window.MainWindow(ctx, window.load_registry(profile is not None, profile), title)
        win.show()
        win.instance_server = serve_show_requests(win, control, QtNetwork) if QtNetwork is not None else None

        def _term(*_):
            win.force_close = True
            QtCore.QTimer.singleShot(0, win.close)
        # Windows has no SIGHUP (0.2.0 crashed here right after the window was shown)
        for name in ("SIGTERM", "SIGHUP", "SIGINT"):
            sg = getattr(signal, name, None)
            if sg is not None:
                signal.signal(sg, _term)        # handled at the window's next timer tick (every 0.5 s)
        control.start_monitor()
        QtCore.QTimer.singleShot(300, win.startup)
        code = app.exec()
    except BaseException as e:  # noqa: BLE001
        code = 1
        if EL is not None and EL.current() is not None and not isinstance(e, (KeyboardInterrupt, SystemExit)):
            EL.report("crash", e)
        raise
    finally:
        control.shutdown(stop_pipeline=True)
        control.release()
        if EL is not None and EL.current() is not None:
            EL.finish(code)
    return code


if __name__ == "__main__":
    sys.exit(main())
