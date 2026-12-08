#!/usr/bin/env python3
"""sc_install_win.py - set up (or check) the Star Citizen -> SimHub motion pipeline on Windows.
Normally started by Install-SCMotion.ps1, which checks Python first.

  py -3 setup\\windows\\sc_install_win.py plan  [--rsi-launcher EXE] [--live-dir DIR] [--simhub-dir DIR] [--motion-hw HW] [--outputs OUT]
  py -3 setup\\windows\\sc_install_win.py apply [same options] [--select]
  py -3 setup\\windows\\sc_install_win.py motion-hw none|thanos|other      save that choice only
  py -3 setup\\windows\\sc_install_win.py outputs simhub|yawvr|both        save that choice only

MOTION OUTPUTS (OUT; testing branch - YawVR is UNTESTED, docs/YAWVR.md):
  simhub  SimHub, any motion platform it supports (what every install did before; the default)
  yawvr   YawVR GameLink only (SimHub, its game definition and SC Haptics are not needed)
  both    both installed; ONE is active at a time: py -3 %USERPROFILE%\\sc-motion\\sc_output.py simhub|yawvr|off
apply asks once (Enter = the saved choice, else simhub); --select asks again.

First the install locations are found and assigned (winlocate.py looks at the environment
variables, the saved choice, Windows' installed-programs list and the usual folders on every
fixed drive). With several RSI Launchers or SimHubs, apply shows a numbered menu
(Enter = the pre-selected one); --select shows the menus again to change a saved choice.
apply changes nothing until every dependency is DONE:
  D1 prereqs       Python modules grpcio + protobuf, openssl.exe. 7-Zip is NOT needed here: only for
                    sc_cert_win.py lmcert connector fetch (a PC without a working connector; step 7 names it)
  D2 star-citizen  RSI Launcher (required); a Star Citizen game build, any channel (LIVE, PTU, EPTU,
                   TECH-PREVIEW, HOTFIX; shown, only used for checks, never required)
  D3 dbox          D-BOX HaptiSync Center installed (connector in C:\\ProgramData\\D-BOX\\...)
  D4 simhub        SimHub installed
  D5 descriptor    scripts\\motion_desc.bin in this repository (the capture server's schema,
                   written by hand in tools\\motion_schema.py; installed with the scripts)
  D6 gamelink      only for yawvr / both: YawVR GameLink installed (Steam app 3376270), its
                   folder holding YawGLAPI.dll. env SC_GAMELINK_DIR overrides
  D4 simhub is not needed (DONE) for yawvr only.
  D7 dotnet-sdk    a .NET SDK (builds the SC Haptics plugin, step 9); a dotnet.exe without an SDK
                   (e.g. from SimHub's .NET runtime) does not count. DONE without one when the
                   plugin is already installed
apply saves the locations in %APPDATA%\\sc-motion\\config.json (sc_start_win.py and
sc_verify_win.py use them), then runs the steps:
   1 dbox-folder    ...\\LiveMotion\\StarCitizen = copy of LiveMotionConnector (missing files only)
   2 dbox-config    connector config: 127.0.0.1:61666, LiveMotionComm (check only)
   3 port-61666     nothing else (e.g. D-BOX Motion Engine) listens on 127.0.0.1:61666
   4 dbox-original  %USERPROFILE%\\livemotion.crt.orig = D-BOX's original certificate
   5 cert-pair      %USERPROFILE%\\lm.crt + lm.key (created only if BOTH are absent)
   6 files          the runtime scripts (capture server, bridge lm_simhub4t.py + lm_simhub4.py,
                    lm_simhub3(t).py, sc_fx.py, certificate tools) + Windows helpers copied to
                    %USERPROFILE%\\sc-motion
   7 footprint      every copy of livemotion.crt under C:\\ProgramData\\D-BOX and C:\\Program Files\\D-BOX
                    = lm.crt (sc_cert_win.py lmcert repair: creates a missing copy, then footprint all; backups first). The connector
                    reads the LiveMotionConnector copy, so the StarCitizen copy alone is not enough
   8 simdef         SimHub's game definition "Star Citizen" (24 fields, data conversion revision 3):
                    config\\simhub\\Star Citizen.simdef copied to <SimHub>\\PluginsData\\Common\\
                    ExternalSims and registered in %LOCALAPPDATA%\\SimHub\\ExternalSims\\
                    Registrations. A registered definition the bridge can use is kept as it is;
                    an old file or registration is renamed to *.bak-<time> first. SimHub must be
                    closed. Afterwards select "Star Citizen" in SimHub's game list once.
   9 plugin         SCHaptics.dll in the SimHub folder (built with dotnet, or copied from Linux)
  10 effects        %USERPROFILE%\\sc_haptics\\effects.json (+ effects.default.json)
  11 shortcut       0.3.1: the terminal launcher %USERPROFILE%\\sc-motion\\Start-SCMotion.cmd; the old Start menu
                    entry "Start StarCitizen - Motion Enabled" is only made when this copy has no control
                    window (gui\\), and moved out of the Start menu once the control window entry (step 13)
                    exists: one entry, so two launchers never fight over the bridge (the launcher checks
                    for updates of this repository folder, saved with the locations)
  12 motion-hw      OPTIONAL motion hardware choice, never a dependency (any platform SimHub
                    supports works; connect it in SimHub as usual): none (default) / thanos
                    (example; on Windows its COM port is a normal Windows port, nothing to set up)
                    / other. apply asks once and saves it; --select asks again.
  13 control-window Start menu entry "Motion Bridge Control" (gui\\sc_control.py of
                    this repository folder, started with pythonw.exe), after installing PySide6
                    for your user with pip if it is missing (about 200 MB). The terminal launcher
                    (step 11) works without it.
  14 uninstall      Settings -> Apps entry "Motion Bridge Control" (with its version) and the Start menu
                    entry "Uninstall Motion Bridge Control": both run %USERPROFILE%\\sc-motion\\sc_uninstall_win.py
                    (asks first; puts D-BOX's certificate files back, removes the plugin, the game
                    definition, the Start menu entries and the program files)
  15 yawvr-plugin  yawvr / both: plugin\\yawvr built with dotnet against GameLink's YawGLAPI.dll,
                    copied into GameLink's Gameplugins folder (GameLink closed)
  16 yawvr-tap     yawvr / both: %APPDATA%\\sc-motion\\taps.d\\motion\\yawvr.json (UDP 61705, motion tap);
                    without YawVR an old tap file is renamed aside
  17 motion-output the active motion output (motion_output.json) is an installed one
  Steps 8, 9 and 10 are skipped (INFO) when SimHub is not chosen. 16 and 17 wait for a failed 15.
Then: py -3 %USERPROFILE%\\sc-motion\\sc_verify_win.py
A failed step does not stop the others: only the steps that need it are SKIPPED (and say which
step they wait for); the end lists every step that is NOT DONE. With SCM_EVENTS=1 every row and
result is also printed as an "@@SCM {json}" line for the setup program (setup/wizard).

Steps 1 and 7 write under C:\\ProgramData\\D-BOX and may need an elevated PowerShell.
apply refuses while StarCitizen.exe or Motion Bridge Control runs. Exit codes: 0 all DONE, 1 usage, 2 game or window running,
5 steps left, 6 dependencies not met (apply changed nothing). Test overrides: SC_CERT_DRIVE_C
(the C: root), SCM_EXTRA_DRIVES, SC_SCM_INSTALL_DIR, SC_SCM_CONFIG.
"""
import argparse, glob, hashlib, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(REPO, "setup", "common"), os.path.join(REPO, "tools"),
                os.path.join(REPO, "setup", "linux")]  # scm_ui (menus)
import scm_common as C  # noqa: E402
import scm_manifest as M  # noqa: E402
import winproc  # noqa: E402
import winlocate as WL  # noqa: E402
import scm_motion_hw as MH  # noqa: E402
import scm_simdef as SD  # noqa: E402
import scm_yawvr as YV  # noqa: E402
O = YV.O  # scripts/scm_output.py

IS_WIN = os.name == "nt"
H = os.path.expanduser("~")
DRIVE = os.environ.get("SC_CERT_DRIVE_C", os.environ.get("SystemDrive", "C:") + "\\")
PF = os.environ.get("ProgramFiles", os.path.join(DRIVE, "Program Files"))
PF86 = os.environ.get("ProgramFiles(x86)", os.path.join(DRIVE, "Program Files (x86)"))
# assigned by resolve() before any step runs
RSI = LIVE = SIMHUB_DIR = None
MOTION_HW = None  # None = not chosen yet
OUTPUTS = ["simhub"]  # installed motion outputs (scm_output.py)
GL = (None,) * 4 + ("",)  # scm_yawvr.find_gamelink() result
LOC = {}
INSTALL = os.environ.get("SC_SCM_INSTALL_DIR", os.path.join(H, "sc-motion"))
CRT, KEY = os.path.join(H, "lm.crt"), os.path.join(H, "lm.key")
ORIG = os.path.join(H, "livemotion.crt.orig")
DESC = os.path.join(REPO, "scripts", C.DESC_FILE)
HAPTICS = os.path.join(H, "sc_haptics")
START_MENU = os.path.join(os.environ.get("APPDATA", H), "Microsoft", "Windows", "Start Menu", "Programs")
LNK = os.path.join(START_MENU, "Start StarCitizen - Motion Enabled.lnk")
CMD = os.path.join(INSTALL, "Start-SCMotion.cmd")
PIP = "py -3 -m pip install --user grpcio protobuf"
OPENSSL = "winget install -e --id ShiningLight.OpenSSL.Light   (then open a new PowerShell)"
ADMIN = "run Install-SCMotion.ps1 -Apply from an elevated PowerShell (Run as administrator)"
RSI_URL = "https://robertsspaceindustries.com/download"
DBOX_URL = "https://www.d-box.com/en/software-downloads"
SIMHUB_URL = "https://www.simhubdash.com"
CLOSE_SIMHUB = {"action": "close", "program": "simhub", "label": "Close SimHub"}
# steps that need another step (apply: a failed step SKIPs only these; IN-1 / YG-2)
NEEDS = {2: (1,), 7: (4, 5, 6), 11: (6,), 13: (6,), 14: (6,), 16: (15,), 17: (15, 16)}


def dotnet():
    """dotnet.exe: on PATH, or where the .NET SDK installer puts it (a PATH change made by
    winget during this run is not visible to this process yet)."""
    p = shutil.which("dotnet")
    if p:
        return p
    for base in (PF, os.environ.get("ProgramW6432", PF)):
        c = os.path.join(base, "dotnet", "dotnet.exe")
        if os.path.isfile(c):
            return c
    return None


def dotnet_sdk():
    """dotnet.exe that has at least one SDK (a runtime-only dotnet.exe cannot build), or None."""
    p = dotnet()
    return p if C.dotnet_sdks(p) else None


DOTNET_FIX = {"action": "winget", "id": "Microsoft.DotNet.SDK.8", "label": "Install the .NET 8 SDK"}


def files_to_install():
    """{install-dir name: source path}"""
    out = {}
    for n in M.RUNTIME:
        if n in M.LINUX_ONLY:
            continue
        out[n] = os.path.join(REPO, "scripts", n)
    for p in ("winproc.py", "winlocate.py", "sc_cert_win.py", "sc_start_win.py", "sc_verify_win.py", "winshortcut.py",
              "sc_uninstall_win.py"):
        out[p] = os.path.join(HERE, p)
    for p in ("scm_common.py", "scm_checks.py", "scm_motion_hw.py", "scm_simdef.py", "scm_update.py",
              "scm_ports.py", "scm_proc.py"):
        out[p] = os.path.join(REPO, "setup", "common", p)
    out["scm_manifest.py"] = os.path.join(REPO, "tools", "scm_manifest.py")
    # the release record (version + file list) of a downloaded or cloned public release; the
    # launcher's update check reads it. A private working repository has none.
    if os.path.isfile(os.path.join(REPO, "release.json")):
        out["release.json"] = os.path.join(REPO, "release.json")
    return out


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def cert_tool(*args):
    p = os.path.join(INSTALL, "sc_cert_win.py")
    if not os.path.exists(p):
        return None, "sc_cert_win.py not installed yet (step 6)"
    r = subprocess.run([sys.executable, p] + list(args), capture_output=True, text=True, timeout=600)
    return r.returncode, (r.stdout + r.stderr).strip()


def last(out):
    lines = [x for x in (out or "").splitlines() if x.strip()]
    return lines[-1].strip() if lines else ""


def writable(fn):
    def wrap():
        try:
            return fn()
        except PermissionError as e:
            return False, C.hint("permission denied (%s): %s" % (e.filename, ADMIN),
                                 {"action": "elevate", "label": "Run the setup as administrator"})
    return wrap


# ----------------------------------------------------------------------------- steps
def s_prereqs():
    mods = C.python_modules()
    miss = [m for m, v in mods.items() if v is None]
    o = C.find_openssl()
    msg, fixes = [], []
    if miss:
        msg.append("Python modules missing (%s): %s" % (", ".join(miss), PIP))
        fixes.append({"action": "pip", "packages": ["grpcio", "protobuf"], "label": "Install the Python modules"})
    if not o:
        msg.append("openssl.exe missing: " + OPENSSL)
        fixes.append({"action": "winget", "id": "ShiningLight.OpenSSL.Light", "label": "Install OpenSSL"})
    return ("BLOCKED", C.hint("; ".join(msg), *fixes)) if msg else ("DONE", "grpc %s, protobuf %s, %s" % (
        mods["grpc"], mods["google.protobuf"], o))


def s_launcher():
    path, how, cands, problem = LOC["rsi_launcher"]
    if not path:
        return "BLOCKED", C.hint(problem + ("" if cands else " (install the RSI Launcher, or use --rsi-launcher)"),
                                 {"action": "pick", "kind": "rsi_launcher", "label": "Choose the RSI Launcher"},
                                 None if cands else {"action": "url", "url": RSI_URL, "label": "Download the RSI Launcher"})
    lpath, lhow, lcands, lproblem = LOC["live_dir"]
    live = ("; game %s %s (%s)" % (WL.channel_of(lpath), lpath, lhow)) if lpath else \
        "; no Star Citizen game build found yet (not needed for the setup)"
    return "DONE", "%s (%s)%s" % (path, how, live)


def s_dbox():
    ok, det = C.connector_state(DRIVE)
    if ok:
        return "DONE", det
    return "BLOCKED", C.hint(det + ". Install D-BOX HaptiSync Center (docs/INSTALL-WINDOWS.md), or if it was there before an update: lmcert repair",
                             {"action": "url", "url": DBOX_URL, "label": "Download D-BOX HaptiSync Center"})


def s_folder():
    miss = C.game_folder_missing(DRIVE)
    if miss is None:
        return "BLOCKED", "needs D3"
    if not miss:
        return "DONE", "StarCitizen connector folder complete"
    return "TODO", "copy %d files LiveMotionConnector -> StarCitizen" % len(miss)


def s_config():
    if not os.path.isdir(C.game_dir(DRIVE)):
        return "BLOCKED", "needs step 1"
    ok, det = C.connector_config_check(C.game_dir(DRIVE))
    return ("DONE" if ok else "INFO"), det


def s_port():
    if not winproc.listening("tcp", C.PORT_CAPTURE_TCP):
        return "DONE", "127.0.0.1:61666 is free"
    who = winproc.owner("tcp", C.PORT_CAPTURE_TCP)
    if who.lower().startswith(tuple(n.lower() for n in C.SERVER_NAMES)):
        return "DONE", "held by our capture server (%s)" % who
    return "BLOCKED", C.hint("port 61666 is held by %s. If it is D-BOX's Motion Engine, set its service "
                             "to Manual and stop it (docs/INSTALL-WINDOWS.md, 'Port 61666')" % (who or "another program"),
                             {"action": "doc", "doc": "docs/INSTALL-WINDOWS.md", "section": "Port 61666",
                              "label": "Show how to free the port"})


def s_orig():
    # C1 (2026-11-30): newer HaptiSync ships no livemotion.crt -> "not needed", not BLOCKED
    # (BLOCKED here also blocked step 7, so the copies were never created).
    return C.original_step(DRIVE, ORIG)


def s_pair():
    o = C.find_openssl()
    have = [os.path.exists(CRT), os.path.exists(KEY)]
    if all(have):
        if not o:
            return "BLOCKED", "needs openssl (D1)"
        ok, det = C.pair_ok(o, CRT, KEY)
        return ("DONE" if ok else "BLOCKED"), det
    if any(have):
        return "BLOCKED", "only one of lm.crt / lm.key exists; never overwritten"
    if not o:
        return "BLOCKED", "needs openssl (D1)"
    return "TODO", "create a new pair (RSA 4096, CN/SAN LiveMotionComm, CA:TRUE, 10 years)"


def s_desc():
    ok, det = C.desc_check(DESC)
    return ("DONE", det) if ok else ("BLOCKED", "%s %s: rebuild it with py -3 tools\\motion_schema.py build" % (DESC, det))


# Files that must NOT stay in the install folder: installer.10 copied scm_addons.py there, and because the
# control window puts the install folder first on its path, that copy (which finds no addons/catalog.json
# next to it) hid the MFD card (VM 2026-12-07). The uninstaller loads it from the program folder instead.
STALE = ("scm_addons.py",)


def s_files():
    stale = [n for n in STALE if os.path.isfile(os.path.join(INSTALL, n))]
    if stale:
        return "TODO", "remove %s from %s (left by an older version)" % (", ".join(stale), INSTALL)
    want = files_to_install()
    miss = [n for n, p in want.items() if not os.path.isfile(p)]
    if miss:
        return "BLOCKED", "missing in the repository: " + ", ".join(miss)
    todo = [n for n, p in want.items()
            if not os.path.isfile(os.path.join(INSTALL, n)) or sha(os.path.join(INSTALL, n)) != sha(p)]
    if todo:
        return "TODO", "copy %d of %d files to %s" % (len(todo), len(want), INSTALL)
    return "DONE", "%d files in %s match the repository" % (len(want), INSTALL)


def s_footprint():
    for n, fn in ((4, s_orig), (5, s_pair), (6, s_files)):
        if fn()[0] != "DONE":
            return "BLOCKED", "needs step %d" % n
    rc, out = cert_tool("lmcert", "check")
    if rc in (0, 9):
        crc, cout = cert_tool("lmcert", "connector")
        if crc == 10 and last(cout).endswith(" repair"):
            return "TODO", last(cout)          # repair puts the working copy saved on this PC back
        if crc in (9, 10):
            z = C.sevenzip_note() if crc == 10 else ""
            return "DONE", last(out) + "; " + last(cout) + ((" " + z) if z else "")
        return "DONE", last(out)
    state, det = C.footprint_todo(DRIVE, CRT, "lmcert repair")
    if state == "TODO":
        return state, det
    return "BLOCKED", det + "; " + last(out) + "; run: py -3 %s lmcert status" % os.path.join(INSTALL, "sc_cert_win.py")


def s_simhub():
    if "simhub" not in OUTPUTS:
        return "DONE", "not needed (motion outputs: YawVR only)"
    path, how, cands, problem = LOC["simhub_dir"]
    if not path:
        return "BLOCKED", C.hint(problem + ("" if cands else " (install SimHub, or use --simhub-dir)"),
                                 {"action": "pick", "kind": "simhub_dir", "label": "Choose the SimHub folder"},
                                 None if cands else {"action": "url", "url": SIMHUB_URL, "label": "Download SimHub"})
    others = [x["path"] for x in cands if os.path.normcase(x["path"]) != os.path.normcase(path)]
    return "DONE", "%s (%s)%s" % (path, how, ("; also found, not used: " + ", ".join(others)) if others else "")


def simdef_place():
    la = os.environ.get("LOCALAPPDATA") or os.path.join(H, "AppData", "Local")
    return SD.Place(REPO, SIMHUB_DIR, la)


def s_simdef():
    if "simhub" not in OUTPUTS:
        return "INFO", "skipped: SimHub not chosen (the bridge uses the repository's copy)"
    if not SIMHUB_DIR or not os.path.isdir(SIMHUB_DIR):
        return "BLOCKED", "needs D4"
    st, det = SD.state(simdef_place())
    if st == "TODO" and winproc.scan("simhubwpf.exe"):
        return "BLOCKED", C.hint("SimHub is running; close it, then apply again (%s)" % det, CLOSE_SIMHUB)
    return st, det


def s_plugin():
    if "simhub" not in OUTPUTS:
        return "INFO", "skipped: SimHub not chosen (no shaker effects)"
    dst = os.path.join(SIMHUB_DIR, "SCHaptics.dll")
    if os.path.isfile(dst):
        return "DONE", "SCHaptics.dll installed"
    src = os.path.join(REPO, "plugin", "src", "SCHaptics.csproj")
    if not os.path.isfile(src):
        return "BLOCKED", "plugin source not in the repository"
    if not dotnet_sdk():
        return "BLOCKED", C.hint("no .NET SDK (winget install Microsoft.DotNet.SDK.8), or copy the "
                                 "SCHaptics.dll built on Linux into %s with SimHub closed" % SIMHUB_DIR, DOTNET_FIX)
    if winproc.scan("simhubwpf.exe"):
        return "BLOCKED", C.hint("SimHub is running; close it", CLOSE_SIMHUB)
    return "TODO", "dotnet build + copy SCHaptics.dll into SimHub"


def a_plugin():
    proj = os.path.join(REPO, "plugin", "src", "SCHaptics.csproj")
    shd = SIMHUB_DIR.rstrip("\\/") + os.sep
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1")
    r = subprocess.run([dotnet_sdk() or dotnet(), "build", proj, "-c", "Release", "-p:SimHubDir=" + shd],
                       capture_output=True, text=True, env=env)
    if r.returncode:
        lines = (r.stdout + r.stderr).strip().splitlines()
        print("\n".join("      " + x for x in lines[-15:]))
        errs = [x.strip() for x in lines if ": error " in x]
        return False, C.hint("dotnet build failed" + (": " + errs[0][-200:] if errs else ""),
                             output=(errs[:10] or lines[-15:]))
    built = glob.glob(os.path.join(REPO, "plugin", "src", "bin", "Release", "*", "SCHaptics.dll"))
    if not built:
        return False, "build output SCHaptics.dll not found"
    shutil.copyfile(built[0], os.path.join(SIMHUB_DIR, "SCHaptics.dll"))
    return True, "installed %s" % built[0]


def s_dotnet():
    """D7: the SC Haptics plugin is built on this PC, so a .NET SDK is needed (user decision
    2026-12-01: required when SimHub is an output; the setup program installs it with one button)."""
    if os.path.isfile(os.path.join(SIMHUB_DIR or "", "SCHaptics.dll")):
        sdks = C.dotnet_sdks(dotnet())
        return "DONE", ".NET SDK %s" % sdks[-1] if sdks else "not needed now: SCHaptics.dll is already installed"
    sdks = C.dotnet_sdks(dotnet())
    if sdks:
        return "DONE", ".NET SDK %s" % sdks[-1]
    why = ("Only the .NET runtime is installed (%s), not the SDK." % dotnet()) if dotnet() else "Not installed."
    return "BLOCKED", C.hint("%s The SDK builds the SC Haptics plugin for SimHub." % why, DOTNET_FIX)


def s_effects():
    # also used by the YawVR plugin's vibration (it reads the same effects.json)
    cfg = os.path.join(HAPTICS, "effects.json")
    if os.path.isfile(cfg):
        ok, det = C.json_ok(cfg)
        return ("DONE" if ok else "BLOCKED"), det
    if not os.path.isfile(os.path.join(REPO, "plugin", "effects.default.json")):
        return "BLOCKED", "plugin/effects.default.json missing in the repository"
    return "TODO", "create %s from the repository" % cfg


def a_effects():
    os.makedirs(HAPTICS, exist_ok=True)
    src_default = os.path.join(REPO, "plugin", "effects.default.json")
    shutil.copyfile(src_default, os.path.join(HAPTICS, "effects.default.json"))
    tuned = os.path.join(REPO, "config", "effects.json")
    shutil.copyfile(tuned if os.path.isfile(tuned) else src_default, os.path.join(HAPTICS, "effects.json"))
    return True, "written (%s)" % ("your tuned config/effects.json" if os.path.isfile(tuned) else "defaults")


def has_control_window():
    return os.path.isfile(os.path.join(REPO, "gui", "sc_control.py"))


def s_shortcut():
    if not IS_WIN:
        return "INFO", "Windows only"
    if has_control_window():
        if not os.path.isfile(CMD):
            return "TODO", "write the terminal launcher %s" % CMD
        if os.path.isfile(LNK):
            return "TODO", ("move the old Start menu entry %s out (the control window, step 13, is the Start menu "
                            "entry; done once that entry exists)" % LNK)
        return "DONE", "terminal launcher %s (no Start menu entry: the control window is the one entry)" % CMD
    if os.path.isfile(LNK) and os.path.isfile(CMD):
        return "DONE", LNK
    return "TODO", "create %s" % LNK


def write_cmd():
    with open(CMD, "w") as f:
        f.write('@echo off\r\nset SC_START_HOLD=1\r\n"%s" "%%~dp0sc_start_win.py" %%*\r\n' % sys.executable)


def a_shortcut():
    write_cmd()
    if has_control_window():
        import winshortcut
        changed, text = winshortcut.remove_legacy_entry(INSTALL, REPO)
        # before step 13 has made the control window entry the old one stays; step 13 moves it then
        return True, text
    # the Start menu folder is missing on a fresh profile (found by the clean-PC CI run, 2026-12-01)
    os.makedirs(os.path.dirname(LNK), exist_ok=True)
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s'); $s.TargetPath='%s'; "
          "$s.WorkingDirectory='%s'; $s.Description='Star Citizen motion pipeline, SimHub, then the RSI Launcher'; "
          "$s.Save()" % (LNK.replace("'", "''"), CMD.replace("'", "''"), INSTALL.replace("'", "''")))
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                       capture_output=True, text=True, timeout=120)
    return os.path.isfile(LNK), " ".join((r.stdout + r.stderr).split()) or "created"


PYSIDE = "py -3 -m pip install --user PySide6"


def pyside_ok():
    r = subprocess.run([sys.executable, "-c", "import PySide6"], capture_output=True, text=True)
    return r.returncode == 0


def s_control():
    if not IS_WIN:
        return "INFO", "Windows only (Linux: python3 gui/sc_control.py)"
    import winshortcut
    if not os.path.isfile(os.path.join(REPO, "gui", "sc_control.py")):
        return "INFO", "no gui\\ in this repository folder (Motion Bridge Control not part of this copy)"
    if not pyside_ok():
        return "TODO", "install PySide6 (%s), then the Start menu entry" % PYSIDE
    st, det = winshortcut.state(INSTALL, REPO, sys.executable)
    return ("BLOCKED" if st == "BLOCKED" else st), det


def a_control():
    import winshortcut
    if not pyside_ok():
        print("      installing PySide6 for your user (pip; about 200 MB) ...")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--user", "PySide6"])
        if r.returncode or not pyside_ok():
            return False, "pip could not install PySide6 (see above); the terminal launcher still works. Later: " + PYSIDE
    changed, text = winshortcut.ensure_control_entry(INSTALL, REPO, sys.executable)
    st, det = winshortcut.state(INSTALL, REPO, sys.executable)
    if st == "DONE":
        moved, mtext = winshortcut.remove_legacy_entry(INSTALL, REPO)
        if moved:
            print("      " + mtext)
    return st == "DONE", text if changed else det


def s_uninstall():
    """Step 14: the entry in Settings -> Apps and the Start menu entry "Uninstall Motion Bridge Control"
    (both run %USERPROFILE%\\sc-motion\\sc_uninstall_win.py, copied by step 6)."""
    if not IS_WIN and not os.environ.get("SC_SCM_REG_STANDIN"):
        return "INFO", "Windows only (Linux: the menu entry \"Star Citizen - Remove Motion Setup\")"
    if not os.path.isfile(os.path.join(INSTALL, "sc_uninstall_win.py")):
        return "TODO", "after step 6: the Settings -> Apps entry and the Start menu entry \"Uninstall Motion Bridge Control\""
    import sc_uninstall_win as UN
    return UN.entry_state(REPO, sys.executable)


def a_uninstall():
    import sc_uninstall_win as UN
    return UN.register(REPO, sys.executable)


def s_motion():
    if "simhub" not in OUTPUTS:
        return "INFO", "SimHub not chosen: the YawVR simulator is set up in GameLink"
    if MOTION_HW is None:
        return "INFO", "optional, not chosen: apply asks once; or: py -3 setup\\windows\\sc_install_win.py motion-hw none|thanos|other"
    if MOTION_HW == "none":
        return "DONE", "none: no setup help needed (set up any motion hardware in SimHub as usual)"
    if MOTION_HW == "thanos":
        return "DONE", ("THANOS (example): pick its Windows COM port in SimHub's controller setup "
                        "(docs/INSTALL-WINDOWS.md 5)")
    return "DONE", "other: set your motion hardware up in SimHub as usual (docs/INSTALL-WINDOWS.md 5)"


def a_files():
    os.makedirs(INSTALL, exist_ok=True)
    for name in STALE:
        p = os.path.join(INSTALL, name)
        if os.path.isfile(p):
            os.remove(p)
    n = 0
    for name, src in files_to_install().items():
        dst = os.path.join(INSTALL, name)
        if not os.path.isfile(dst) or sha(dst) != sha(src):
            shutil.copyfile(src, dst)
            n += 1
    return True, "copied %d files" % n


def s_gamelink():
    if "yawvr" not in OUTPUTS:
        return "DONE", "not needed (YawVR not chosen)"
    gl, api, how, _cands, problem = GL
    if not gl:
        return "BLOCKED", problem
    return "DONE", "%s (%s; API in %s)" % (gl, how, os.path.relpath(api, gl) if api != gl else ".")


def s_yawplugin():
    if "yawvr" not in OUTPUTS:
        return "INFO", "not chosen"
    return YV.plugin_state(GL[0], GL[1], scan=winproc.scan)


DEPS = [
    ("D1", "prereqs", s_prereqs),
    ("D2", "star-citizen", s_launcher),
    ("D3", "dbox", s_dbox),
    ("D4", "simhub", s_simhub),
    ("D5", "descriptor", s_desc),
    ("D6", "gamelink", s_gamelink),
    ("D7", "dotnet-sdk", s_dotnet),
]
STEPS = [
    (1, "dbox-folder", s_folder, writable(lambda: C.ensure_game_folder(DRIVE))),
    (2, "dbox-config", s_config, None),
    (3, "port-61666", s_port, None),
    (4, "dbox-original", s_orig, lambda: C.backup_dbox_original(DRIVE, ORIG)),
    (5, "cert-pair", s_pair, lambda: C.bootstrap_pair(C.find_openssl(), CRT, KEY)),
    (6, "files", s_files, a_files),
    (7, "footprint", s_footprint, writable(lambda: (lambda r: (r[0] == 0, last(r[1])))(cert_tool("lmcert", "repair")))),
    (8, "simdef", s_simdef, writable(lambda: SD.apply(simdef_place()))),
    (9, "plugin", s_plugin, writable(a_plugin)),
    (10, "effects", s_effects, a_effects),
    (11, "shortcut", s_shortcut, a_shortcut),
    (12, "motion-hw", s_motion, None),
    (13, "control-window", s_control, a_control),
    (14, "uninstall", s_uninstall, a_uninstall),
    (15, "yawvr-plugin", s_yawplugin, lambda: YV.install_plugin(GL[0], GL[1])),
    (16, "yawvr-tap", lambda: YV.tap_state("yawvr" in OUTPUTS),
     lambda: YV.write_tap() if "yawvr" in OUTPUTS else YV.remove_tap()),
    (17, "motion-output", lambda: YV.output_state(OUTPUTS), lambda: YV.fix_output(OUTPUTS)),
]


def resolve(opts, menu=False, force=False, outputs=None):
    """Assign RSI / LIVE / SIMHUB_DIR / OUTPUTS / GL (module globals) for the steps."""
    global RSI, LIVE, SIMHUB_DIR, MOTION_HW, OUTPUTS, GL
    cfg = WL.load()
    MOTION_HW = getattr(opts, "motion_hw", None) or MH.saved(cfg)
    choice = outputs or getattr(opts, "outputs", None)
    OUTPUTS = O.choice_outputs(choice) if choice else O.installed(cfg)
    GL = YV.find_gamelink(cfg.get("gamelink_dir")) if "yawvr" in OUTPUTS else (None,) * 4 + ("",)
    for kind in ("rsi_launcher", "live_dir", "simhub_dir"):
        ask = menu and kind != "live_dir" and (kind != "simhub_dir" or "simhub" in OUTPUTS)  # no SimHub menu for YawVR only
        LOC[kind] = WL.choose(kind, getattr(opts, kind, None), menu=ask, force_menu=force and ask)
    RSI, LIVE, SIMHUB_DIR = LOC["rsi_launcher"][0], LOC["live_dir"][0], LOC["simhub_dir"][0]
    if SIMHUB_DIR is None:
        SIMHUB_DIR = os.path.join(PF86, "SimHub")  # only for messages; D4 is BLOCKED


def check(fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        return "BLOCKED", "check error: %s" % e


def show_locations():
    for kind in ("rsi_launcher", "live_dir", "simhub_dir"):
        path, how, cands, problem = LOC[kind]
        C.event("location", kind=kind, title=WL.KINDS[kind]["title"], path=path, how=how, problem=problem,
                candidates=[{"path": x["path"], "sources": x["sources"]} for x in cands])
        print("%s found:" % WL.KINDS[kind]["title"])
        if not cands:
            print("  none")
        for x in cands:
            mark = "->" if path and os.path.normcase(x["path"]) == os.path.normcase(path) else "  "
            print("  %s %s  [%s]" % (mark, x["path"], ", ".join(x["sources"])))
    print()


def show_plan():
    print("sc_install_win plan (read-only)  repo %s" % REPO)
    print("Motion outputs: %s%s" % (", ".join(O.NAMES[o] for o in OUTPUTS),
                                   "  (YawVR: UNTESTED testing branch, docs/YAWVR.md)" if "yawvr" in OUTPUTS else ""))
    print()
    show_locations()
    print("Dependencies (must all be DONE before apply changes anything):")
    dst = []
    for n, name, chk in DEPS:
        st, det = check(chk)
        dst.append(st)
        C.emit_row("dep", n, name, st, det)
        print("  %-3s %-14s %-8s %s" % (n, name, st, det))
    print("Install steps:")
    states = []
    for n, name, chk, _ in STEPS:
        st, det = check(chk)
        states.append(st)
        C.emit_row("step", n, name, st, det)
        print("  %-3s %-14s %-8s %s" % (n, name, st, det))
    print()
    if any(x != "DONE" for x in dst):
        print("RESULT: dependencies not met (%d of %d DONE); apply will change nothing until they are"
              % (dst.count("DONE"), len(dst)))
        C.event("result", code=6, install_dir=INSTALL)
        return 6
    left = [x for x in states if x in ("TODO", "BLOCKED")]
    C.event("result", code=0 if not left else 5, install_dir=INSTALL)
    print("RESULT: %s" % ("all steps DONE; next: py -3 \"%s\"" % os.path.join(INSTALL, "sc_verify_win.py")
                          if not left else "dependencies DONE; %d TODO, %d BLOCKED" % (states.count("TODO"), states.count("BLOCKED"))))
    return 0 if not left else 5


def do_apply(opts):
    if winproc.scan("starcitizen.exe"):
        print("REFUSED: StarCitizen.exe is running. Quit the game first.")
        C.event("refused", why="game", detail="Star Citizen is running")
        C.event("result", code=2)
        return 2
    holder = C.pipeline_holder()
    if holder:
        text = C.pipeline_holder_text(holder)
        print("REFUSED: " + text)
        C.event("refused", why="control", detail=text)
        C.event("result", code=2)
        return 2
    out_choice, out_how = YV.choose_outputs(opts.outputs, WL.load(), menu=True, force_menu=opts.select)
    resolve(opts, menu=True, force=opts.select, outputs=out_choice)
    bad = [(n, name, check(chk)) for n, name, chk in DEPS]
    bad = [x for x in bad if x[2][0] != "DONE"]
    if bad:
        show_locations()
        print("Dependencies not met, nothing was changed:")
        for n, name, (st, det) in bad:
            C.emit_row("dep", n, name, st, det)
            print("  %-3s %-14s %-8s %s" % (n, name, st, det))
        C.event("result", code=6)
        return 6
    global MOTION_HW
    MOTION_HW, hw_how = MH.choose(opts.motion_hw, WL.load(), menu=True, force_menu=opts.select)
    vals = {k: v for k, v in (("rsi_launcher", RSI), ("live_dir", LIVE), ("simhub_dir", SIMHUB_DIR)) if v}
    vals[MH.KEY] = MOTION_HW
    vals[O.INSTALLED_KEY] = OUTPUTS
    if GL[0]:
        vals["gamelink_dir"] = GL[0]
    vals["repo"] = REPO  # the launcher's update check updates this folder
    WL.save(vals)
    print("Locations assigned (saved in %s):" % WL.CONFIG)
    print("  RSI Launcher: %s\n  Game build:   %s\n  SimHub:       %s" % (
        RSI, ("%s %s" % (WL.channel_of(LIVE), LIVE)) if LIVE else "(none found yet; not needed for the setup)", SIMHUB_DIR))
    print("  Motion hardware: %s (%s; optional)" % (MH.SHORT[MOTION_HW], hw_how))
    print("  Motion outputs:  %s (%s)" % (", ".join(O.NAMES[o] for o in OUTPUTS), out_how))
    if GL[0]:
        print("  YawVR GameLink:  %s" % GL[0])
    C.apply_steps(STEPS, check, lambda act: act(), NEEDS)
    print()
    resolve(opts)
    return show_plan()


def main(argv):
    if len(argv) > 1 and argv[1] == "addon":      # optional add-ons (setup/common/scm_addons.py)
        import scm_addons
        return scm_addons.main(argv)
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("cmd", nargs="?")
    ap.add_argument("--rsi-launcher", dest="rsi_launcher")
    ap.add_argument("--live-dir", dest="live_dir")
    ap.add_argument("--simhub-dir", dest="simhub_dir")
    ap.add_argument("--select", action="store_true")
    ap.add_argument("--motion-hw", dest="motion_hw")
    ap.add_argument("--outputs")
    ap.add_argument("value", nargs="?")
    a, extra = ap.parse_known_args(argv[1:])
    if a.cmd == "outputs":
        if a.value not in O.CHOICES or extra or a.select or a.motion_hw or a.outputs:
            print(__doc__)
            return 1
        old = O.saved_choice(WL.load())
        WL.save({O.INSTALLED_KEY: O.choice_outputs(a.value)})
        print("Motion outputs: %s (was %s), saved in %s\nNext: py -3 setup\\windows\\sc_install_win.py apply"
              % (a.value, old or "not chosen (simhub)", WL.CONFIG))
        return 0
    if a.outputs is not None and a.outputs not in O.CHOICES:
        print(__doc__)
        return 1
    if a.cmd == "motion-hw":
        if not MH.valid(a.value) or extra or a.select or a.motion_hw:
            print(__doc__)
            return 1
        old = MH.saved(WL.load())
        WL.save({MH.KEY: a.value})
        print("Motion hardware: %s (was %s), saved in %s" % (MH.SHORT[a.value], MH.SHORT[old] if old else "not chosen", WL.CONFIG))
        return 0
    if a.cmd not in ("plan", "apply") or extra or a.value or (a.select and a.cmd != "apply") or \
            (a.motion_hw is not None and not MH.valid(a.motion_hw)):
        print(__doc__)
        return 1
    if a.cmd == "plan":
        resolve(a)
        return show_plan()
    return do_apply(a)


if __name__ == "__main__":
    sys.exit(C.errlog_run("installer_win", main, sys.argv))
