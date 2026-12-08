#!/usr/bin/env python3
"""sc_motion_install.py - set up (or check) the Star Citizen -> SimHub motion pipeline on
Arch / CachyOS, from this repository.

  python3 setup/linux/sc_motion_install.py plan  [--game-prefix PATH] [--motion-hw HW] [--outputs OUT]   read-only
  python3 setup/linux/sc_motion_install.py apply [--game-prefix PATH] [--select] [--motion-hw HW] [--outputs OUT]
  python3 setup/linux/sc_motion_install.py motion-hw none|thanos|other   save that choice only
  python3 setup/linux/sc_motion_install.py outputs simhub|yawvr|both     save that choice only
  python3 setup/linux/sc_motion_install.py connector-fetch [--game-prefix PATH]
        sc_lmcert.py connector fetch for the chosen prefix (D-BOX's own Motion Core 11.6.0 -> connector
        1.0.0.20036; needs 7-Zip; game closed). The setup program's Verify page uses it

MOTION OUTPUTS (OUT; testing branch - YawVR is UNTESTED, docs/YAWVR.md):
  simhub  SimHub, any motion platform it supports (what every install did before; the default)
  yawvr   YawVR GameLink only (SimHub, its game definition and SC Haptics are not needed)
  both    both installed; ONE is active at a time: python3 ~/sc_output.py simhub|yawvr|off
apply asks once in a terminal (Enter = the saved choice, else simhub); --select asks again.

In a terminal, apply shows a numbered menu when several Star Citizen prefixes are found and none
is chosen yet; the likely one (named by LUG-Helper's config, with the D-BOX connector) is
pre-selected, Enter accepts it. --select shows the menu even when a prefix is already saved.

First the DEPENDENCIES are checked and the install locations assigned. apply changes nothing
at all until every dependency is DONE:
  D1 prereqs       python-grpcio, python-protobuf, openssl (prints the pacman line; installs nothing).
                    7-Zip is NOT needed here: only for sc_lmcert.py connector fetch (a PC without a working
                    connector; step 6 names it then)
  D2 star-citizen  the LUG-Helper prefix to use. All prefixes found are listed. An explicit choice
                   wins (--game-prefix, then env SC_GAME_PREFIX, then the one saved by an earlier
                   apply in ~/.config/sc-motion/config.json); without one, a single prefix found is
                   used, and with several apply asks you to pick one from a menu
  D3 dbox          D-BOX HaptiSync Center's connector in that prefix (setup/linux/sc_motion_guide.py dbox)
  D4 simhub        SimHub in ~/linux-simracing-utils/pfx (the one sc_start.py starts). Other SimHub
                   copies found elsewhere are listed but never used (sc_motion_guide.py simhub).
                   Not needed when the motion outputs are yawvr only
  D5 descriptor    scripts/motion_desc.bin in this repository (the capture server's message
                   schema, written by hand in tools/motion_schema.py; nothing to copy)
  D6 gamelink      only for yawvr / both: YawVR GameLink installed (Steam app 3376270, run with
                   Proton), its folder holding YawGLAPI.dll. env SC_GAMELINK_DIR overrides
  D7 dotnet-sdk    a .NET SDK (builds the SC Haptics plugin, step 8); DONE without one when the
                   plugin is already installed
apply saves the assigned locations in ~/.config/sc-motion/config.json, then runs the steps:
   1 dbox-folder    ProgramData\\D-BOX\\Gaming\\LiveMotion\\StarCitizen = copy of LiveMotionConnector
                    (copies only missing files, never overwrites)
   2 dbox-config    connector config points at 127.0.0.1:61666 / LiveMotionComm (check only)
   3 dbox-original  ~/livemotion.crt.orig = D-BOX's original certificate (copied from the prefix)
   4 cert-pair      ~/lm.crt + ~/lm.key for the capture server (created only if BOTH are absent)
   5 scripts        bridge, capture server, launcher, certificate tools, plugin source and
                    effects.json linked from this repository into your home folder (only these)
   6 footprint      every livemotion.crt copy in the prefix = ~/lm.crt (sc_lmcert.py repair = restore missing copies + footprint all;
                    the connector reads the LiveMotionConnector copy since 2026-10-21)
   7 simdef         SimHub's game definition "Star Citizen" (24 fields, data conversion revision 3):
                    config/simhub/Star Citizen.simdef copied to SimHub\\PluginsData\\Common\\
                    ExternalSims and registered in the prefix's AppData\\Local\\SimHub\\ExternalSims\\
                    Registrations. A registered definition the bridge can use is kept as it is;
                    an old file or registration is renamed to *.bak-<time> first. SimHub must be
                    closed. Afterwards select "Star Citizen" in SimHub's game list once.
   8 plugin         SC Haptics plugin built and installed (dotnet build + sc_haptics_install.py)
   9 menu           app-menu entries "Start StarCitizen - Motion Enabled" and
                    "Star Citizen - Remove Motion Setup" (sc_motion_clean.py)
  10 motion-hw      OPTIONAL motion hardware choice (never a dependency; any platform SimHub
                    supports works, set up in SimHub as usual):
                      none    no setup help (no rig, or you set it up yourself) - the default
                      thanos  example: checks the THANOS COM port with the separate tool
                              simhub-thanos-linux (its read-only `plan`); installing it and
                              changing the port are left to you (docs/THANOS-LINUX.md)
                      other   generic notes only (docs/INSTALL-LINUX.md 5)
                    apply asks once in a terminal (Enter = none) and saves the choice with the
                    locations; --motion-hw HW chooses directly; `motion-hw HW` changes only it.
  11 yawvr-plugin  yawvr / both: plugin/yawvr built with dotnet against GameLink's YawGLAPI.dll and
                    copied into GameLink's Gameplugins folder (GameLink closed)
  12 yawvr-tap     yawvr / both: ~/.config/sc-motion/taps.d/motion/yawvr.json (UDP 61705, motion tap);
                    without YawVR an old tap file is renamed aside
  13 motion-output the active motion output (motion_output.json) is an installed one
  Steps 7 and 8 are skipped (INFO) when SimHub is not chosen.
Then run: python3 setup/linux/sc_motion_verify.py
A failed step does not stop the others: only the steps that need it are SKIPPED (and say which
step they wait for); the end lists every step that is NOT DONE. With SCM_EVENTS=1 every row and
result is also printed as an "@@SCM {json}" line for the setup program (setup/wizard).

apply refuses while StarCitizen.exe runs. Steps that change the game prefix (1, 6) use the
same backups and safety rules as sc_lmcert.py / sc_certswap.py. Nothing runs as root.
Exit codes: 0 all DONE, 1 usage, 2 game or Motion Bridge Control running, 5 steps left (TODO/BLOCKED),
6 dependencies not met (apply changed nothing).
"""
import argparse, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, os.path.join(REPO, "setup", "common"), os.path.join(REPO, "tools")]
import scm_common as C  # noqa: E402
import scm_linux as L  # noqa: E402
import scm_motion_hw as MH  # noqa: E402
import scm_thanos_ext as TX  # noqa: E402
import scm_manifest as M  # noqa: E402
import scm_simdef as SD  # noqa: E402
import scm_yawvr as YV  # noqa: E402
import repo_link  # noqa: E402
O = YV.O  # scripts/scm_output.py

H = L.HOME
CRT, KEY = os.path.join(H, "lm.crt"), os.path.join(H, "lm.key")
ORIG = os.path.join(H, "livemotion.crt.orig")
DESC = os.path.join(REPO, "scripts", C.DESC_FILE)
PACMAN = "sudo pacman -S --needed python-grpcio python-protobuf openssl espeak-ng dotnet-sdk"
PKG = {"grpc": "python-grpcio", "google.protobuf": "python-protobuf", "openssl": "openssl"}
CLOSE_SIMHUB = {"action": "close", "program": "simhub", "label": "Close SimHub"}
# steps that need another step (apply: a failed step SKIPs only these; IN-1 / YG-2)
NEEDS = {2: (1,), 6: (3, 4, 5), 8: (5,), 9: (5,), 12: (11,), 13: (11, 12)}


class Ctx:
    def __init__(self, option=None, motion_hw=None, outputs=None):
        cfg = L.load_config()
        self.motion_hw = motion_hw or MH.saved(cfg)  # None = not chosen yet
        self.outputs = O.choice_outputs(outputs) if outputs else O.installed(cfg)
        self.gl = YV.find_gamelink(cfg.get("gamelink_dir")) if "yawvr" in self.outputs else (None,) * 4 + ("",)
        self.game, self.game_src, self.cands, self.problem = L.choose_game_prefix(option)
        self.dc = os.path.join(self.game, "drive_c") if self.game else None
        self.simhubs = L.find_simhub_copies()
        self.shdir = L.simhub_dir()
        self.openssl = C.find_openssl()
        self.env = L.full_env(self.game, self.shdir)


def run_tool(script, *args, env=None):
    p = os.path.join(H, script)
    if not os.path.exists(p):
        return None, "%s not found (step 5 links it)" % p
    r = subprocess.run([sys.executable, p] + list(args), capture_output=True, text=True, env=env, timeout=600)
    out = (r.stdout + r.stderr).strip()
    return r.returncode, out


def last(out):
    lines = [x for x in (out or "").splitlines() if x.strip()]
    return lines[-1].strip() if lines else ""


# ----------------------------------------------------------------------------- steps
# each check returns (state, detail); state in DONE, TODO, BLOCKED, INFO

def s_prereqs(c):
    mods = C.python_modules()
    miss = [m for m, v in mods.items() if v is None]
    if not c.openssl:
        miss.append("openssl")
    if miss:
        return "BLOCKED", C.hint("missing: %s. Run: %s" % (", ".join(miss), PACMAN),
                                 {"action": "pacman", "packages": [PKG[m] for m in miss], "label": "Install them (pacman)"})
    return "DONE", "grpc %s, protobuf %s, openssl" % (mods["grpc"], mods["google.protobuf"])


def s_game(c):
    if not c.game:
        return "BLOCKED", C.hint(c.problem + (". Install Star Citizen with LUG-Helper (docs/INSTALL-LINUX.md 2)"
                                              if not c.cands else ""),
                                 {"action": "pick", "kind": "game_prefix", "label": "Choose the Star Citizen prefix"},
                                 None if c.cands else {"action": "doc", "doc": "docs/INSTALL-LINUX.md", "section": "2",
                                                       "label": "How to install Star Citizen with LUG-Helper"})
    builds = [ch for ch, _ in L.game_builds(c.game)]
    return "DONE", "%s (%s)%s" % (c.game, c.game_src, ("; game build %s" % ", ".join(builds)) if builds else
                                  "; no game build installed in it yet (not needed for the setup)")


def s_dbox(c):
    if not c.dc:
        return "BLOCKED", "needs D2"
    ok, det = C.connector_state(c.dc)
    if ok:
        return "DONE", det
    rc, _out = run_tool("sc_lmcert.py", "vault", "status", env=c.env)
    if rc == 0:
        return "BLOCKED", C.hint(det + ". Your vault has a copy: game closed, run python3 ~/sc_lmcert.py repair, then plan again",
                                 {"action": "run", "argv": [sys.executable, os.path.join(H, "sc_lmcert.py"), "repair"],
                                  "label": "Restore it from your vault"})
    return "BLOCKED", C.hint(det + ". D-BOX HaptiSync Center is not installed in this prefix. Guided install: "
                             "python3 setup/linux/sc_motion_guide.py dbox",
                             {"action": "guide", "topic": "dbox", "label": "Start the guided D-BOX install"})


def s_folder(c):
    if not c.dc or C.game_folder_missing(c.dc) is None:
        return "BLOCKED", "needs D3"
    miss = C.game_folder_missing(c.dc)
    if not miss:
        return "DONE", "StarCitizen connector folder complete"
    return "TODO", "copy %d files LiveMotionConnector -> StarCitizen (%s)" % (len(miss), ", ".join(miss[:4]))


def a_folder(c):
    return C.ensure_game_folder(c.dc)


def s_config(c):
    if not c.dc or not os.path.isdir(C.game_dir(c.dc)):
        return "BLOCKED", "needs step 1"
    ok, det = C.connector_config_check(C.game_dir(c.dc))
    return ("DONE" if ok else "INFO"), det


def s_orig(c):
    # C1 (2026-11-30): no original anywhere is "not needed", not BLOCKED (it blocked the footprint step).
    if not os.path.isfile(ORIG) and not c.dc:
        return "BLOCKED", "needs D2"
    return C.original_step(c.dc, ORIG)


def a_orig(c):
    return C.backup_dbox_original(c.dc, ORIG)


def s_pair(c):
    have = [os.path.exists(CRT), os.path.exists(KEY)]
    if all(have):
        if not c.openssl:
            return "BLOCKED", "needs openssl (D1)"
        ok, det = C.pair_ok(c.openssl, CRT, KEY)
        return ("DONE" if ok else "BLOCKED"), det + ("" if ok else "; see sc_lmcert.py status")
    if any(have):
        return "BLOCKED", "only one of ~/lm.crt / ~/lm.key exists; never overwritten. Restore the pair (~/lm_certs)"
    if not c.openssl:
        return "BLOCKED", "needs openssl (D1)"
    return "TODO", "create a new pair (RSA 4096, CN/SAN LiveMotionComm, CA:TRUE, 10 years)"


def a_pair(c):
    return C.bootstrap_pair(c.openssl, CRT, KEY)


def s_desc(c):
    ok, det = C.desc_check(DESC)
    if ok:
        return "DONE", det
    return "BLOCKED", ("scripts/%s %s. Rebuild it: python3 tools/motion_schema.py build "
                       "(needs python-protobuf, D1)" % (C.DESC_FILE, det))


def s_scripts(c):
    st = repo_link.states(H, M.is_install_item)
    if not st:
        return "BLOCKED", "no tools/linkmap.json in the repository (run tools/repo_collect.py apply first)"
    bad = [x for x in st if x[3] in ("DRIFT", "ELSEWHERE")]
    if bad:
        return "BLOCKED", ("%d home files differ from the repo (%s): python3 tools/repo_link.py link "
                           "--adopt-home (keep yours) or --use-repo" % (len(bad), ", ".join(os.path.basename(x[1]) for x in bad)))
    miss = [x[0] for x in st if x[3] == "NO-REPO-FILE"]
    if miss:
        return "BLOCKED", "missing in the repository: " + ", ".join(miss)
    todo = [x for x in st if x[3] in ("SAME", "MISSING")]
    if todo:
        return "TODO", "link %d of %d bridge/plugin files into your home folder" % (len(todo), len(st))
    return "DONE", "%d bridge/plugin files linked to the repository" % len(st)


def a_scripts(c):
    rc = repo_link.cmd_link(H, None, M.is_install_item)
    return rc == 0, "repo_link link exit %d" % rc


def s_footprint(c):
    for need, fn in ((3, s_orig), (4, s_pair), (5, s_scripts)):
        if fn(c)[0] != "DONE":
            return "BLOCKED", "needs step %d" % need
    rc, out = run_tool("sc_lmcert.py", "check", env=c.env)
    if rc in (0, 9):
        crc, cout = run_tool("sc_lmcert.py", "connector", env=c.env)
        if crc == 10 and last(cout).endswith(" repair"):
            return "TODO", last(cout)          # repair puts the working copy saved on this PC back
        if crc in (9, 10):
            z = C.sevenzip_note() if crc == 10 else ""
            return "DONE", last(out) + "; " + last(cout) + ((" " + z) if z else "")
        return "DONE", last(out)
    state, det = C.footprint_todo(c.dc, CRT, "sc_lmcert.py repair")
    if state == "TODO":
        return state, det
    return "BLOCKED", det + "; " + last(out) + "; run: python3 ~/sc_lmcert.py status"


def a_footprint(c):
    rc, out = run_tool("sc_lmcert.py", "repair", env=c.env)
    print("\n".join("      " + x for x in out.splitlines()))
    return rc == 0, last(out)


def s_simhub(c):
    if "simhub" not in c.outputs:
        return "DONE", "not needed (motion outputs: YawVR only)"
    exe = os.path.join(c.shdir, "SimHubWPF.exe")
    miss = [p for p in (L.SIMHUB_PREFIX, L.SIMHUB_WINE, exe) if not os.path.exists(p)]
    others = [x["prefix"] for x in c.simhubs if not x["used"]]
    note = ("; %d other SimHub cop%s found, not used" % (len(others), "y" if len(others) == 1 else "ies")) if others else ""
    if miss:
        return "BLOCKED", C.hint("not found: %s%s. sc_start.py starts SimHub from ~/linux-simracing-utils only. "
                                 "Guided install: python3 setup/linux/sc_motion_guide.py simhub" % (", ".join(miss), note),
                                 {"action": "guide", "topic": "simhub", "label": "Start the guided SimHub install"})
    return "DONE", c.shdir + note


def s_simdef(c):
    if "simhub" not in c.outputs:
        return "INFO", "skipped: SimHub not chosen (the bridge uses the repository's copy)"
    if not os.path.isdir(c.shdir):
        return "BLOCKED", "needs D4"
    st, det = SD.state(L.simdef_place(REPO, c.shdir))
    if st == "TODO" and L.scan(L.SIMHUB_EXE):
        return "BLOCKED", C.hint("SimHub is running; close it, then apply again (%s)" % det, CLOSE_SIMHUB)
    return st, det


def a_simdef(c):
    return SD.apply(L.simdef_place(REPO, c.shdir))


def s_plugin(c):
    if "simhub" not in c.outputs:
        return "INFO", "skipped: SimHub not chosen (no shaker effects)"
    rc, out = run_tool("sc_haptics_install.py", "check", env=c.env)
    if rc == 0:
        return "DONE", last(out)
    src = os.path.join(H, "sc_haptics", "src", "SCHaptics.csproj")
    if not os.path.exists(src):
        return "BLOCKED", "plugin source not in ~/sc_haptics/src (step 5 links it)"
    if not C.dotnet_sdks(L.which("dotnet")):
        return "BLOCKED", C.hint("no .NET SDK: sudo pacman -S --needed dotnet-sdk", DOTNET_FIX)
    if L.scan(L.SIMHUB_EXE):
        return "BLOCKED", C.hint("SimHub is running; close it, then apply again", CLOSE_SIMHUB)
    return "TODO", "dotnet build + sc_haptics_install.py install"


def a_plugin(c):
    csproj = os.path.join(H, "sc_haptics", "src", "SCHaptics.csproj")
    env = dict(c.env, DOTNET_CLI_TELEMETRY_OPTOUT="1")
    r = subprocess.run(["dotnet", "build", csproj, "-c", "Release"], capture_output=True, text=True, env=env)
    if r.returncode:
        lines = (r.stdout + r.stderr).strip().splitlines()
        print("\n".join("      " + x for x in lines[-15:]))
        errs = [x.strip() for x in lines if ": error " in x]
        return False, C.hint("dotnet build failed" + (": " + errs[0][-200:] if errs else ""),
                             output=(errs[:10] or lines[-15:]))
    rc, out = run_tool("sc_haptics_install.py", "install", env=c.env)
    print("\n".join("      " + x for x in out.splitlines()))
    return rc == 0, last(out)


MENUS = ((L.DESKTOP, "sc_start.py", L.desktop_entry), (L.DESKTOP_CLEAN, "sc_motion_clean.py", L.clean_desktop_entry))


DOTNET_FIX = {"action": "pacman", "packages": ["dotnet-sdk"], "label": "Install the .NET SDK (pacman)"}


def s_dotnet(c):
    """D7: a .NET SDK builds the SC Haptics plugin (step 8); required (user decision 2026-12-01),
    DONE without one when the plugin is already installed."""
    sdks = C.dotnet_sdks(L.which("dotnet"))
    if sdks:
        return "DONE", ".NET SDK %s" % sdks[-1]
    rc, out = run_tool("sc_haptics_install.py", "check", env=c.env)
    if rc == 0:
        return "DONE", "not needed now: the SC Haptics plugin is already installed"
    why = "Only the .NET runtime is installed, not the SDK." if L.which("dotnet") else "Not installed."
    return "BLOCKED", C.hint("%s The SDK builds the SC Haptics plugin for SimHub. Run: "
                             "sudo pacman -S --needed dotnet-sdk" % why, DOTNET_FIX)


def s_menu(c):
    todo = []
    for path, script, _ in MENUS:
        if not os.path.isfile(path):
            todo.append("write " + path)
        elif script not in open(path).read():
            todo.append("%s does not start %s (backed up, then rewritten)" % (path, script))
    if todo:
        return "TODO", "; ".join(todo)
    return "DONE", "%s, %s" % (L.DESKTOP, os.path.basename(L.DESKTOP_CLEAN))


def a_menu(c):
    n = 0
    for path, script, text in MENUS:
        if os.path.isfile(path) and script in open(path).read():
            continue
        if os.path.isfile(path):
            os.replace(path, path + ".bak")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text(c.game, c.shdir))
        n += 1
    return True, "%d written" % n


def s_motion(c):
    if "simhub" not in c.outputs:
        return "INFO", "SimHub not chosen: the YawVR simulator is set up in GameLink"
    hw = c.motion_hw
    if hw is None:
        return "INFO", ("optional, not chosen: apply asks once; or: python3 %s motion-hw none|thanos|other"
                        % os.path.relpath(os.path.abspath(__file__), REPO))
    if hw == "none":
        return "DONE", "none: no setup help needed (set up any motion hardware in SimHub as usual)"
    if hw == "other":
        return "DONE", "other: set your motion hardware up in SimHub as usual (docs/INSTALL-LINUX.md 5)"
    return thanos_state(c)


def thanos_state(c):
    """Example option: read-only `simhub_thanos.py plan` of simhub-thanos-linux (scm_thanos_ext)."""
    r = TX.check(env=c.env)
    if r["state"] == "DONE":
        return "DONE", r["detail"]
    if r["state"] == "MISSING":
        return "TODO", "THANOS option: " + r["detail"]
    if r["state"] == "ERROR":
        return "BLOCKED", r["detail"]
    return "TODO", r["detail"]


def s_gamelink(c):
    if "yawvr" not in c.outputs:
        return "DONE", "not needed (YawVR not chosen)"
    gl, api, how, _cands, problem = c.gl
    if not gl:
        return "BLOCKED", problem
    return "DONE", "%s (%s; API in %s)" % (gl, how, os.path.relpath(api, gl) if api != gl else ".")


def s_yawplugin(c):
    if "yawvr" not in c.outputs:
        return "INFO", "not chosen"
    return YV.plugin_state(c.gl[0], c.gl[1], scan=L.scan)


def a_yawplugin(c):
    return YV.install_plugin(c.gl[0], c.gl[1])


def s_yawtap(c):
    return YV.tap_state("yawvr" in c.outputs)


def a_yawtap(c):
    return YV.write_tap() if "yawvr" in c.outputs else YV.remove_tap()


def s_output(c):
    return YV.output_state(c.outputs)


def a_output(c):
    return YV.fix_output(c.outputs)


DEPS = [
    ("D1", "prereqs", s_prereqs),
    ("D2", "star-citizen", s_game),
    ("D3", "dbox", s_dbox),
    ("D4", "simhub", s_simhub),
    ("D5", "descriptor", s_desc),
    ("D6", "gamelink", s_gamelink),
    ("D7", "dotnet-sdk", s_dotnet),
]
STEPS = [
    (1, "dbox-folder", s_folder, a_folder),
    (2, "dbox-config", s_config, None),
    (3, "dbox-original", s_orig, a_orig),
    (4, "cert-pair", s_pair, a_pair),
    (5, "scripts", s_scripts, a_scripts),
    (6, "footprint", s_footprint, a_footprint),
    (7, "simdef", s_simdef, a_simdef),
    (8, "plugin", s_plugin, a_plugin),
    (9, "menu", s_menu, a_menu),
    (10, "motion-hw", s_motion, None),
    (11, "yawvr-plugin", s_yawplugin, a_yawplugin),
    (12, "yawvr-tap", s_yawtap, a_yawtap),
    (13, "motion-output", s_output, a_output),
]


def check(fn, c):
    try:
        return fn(c)
    except Exception as e:  # noqa: BLE001
        return "BLOCKED", "check error: %s" % e


def show_locations(c):
    C.event("location", kind="game_prefix", title="Star Citizen (LUG-Helper) prefix", path=c.game, how=c.game_src,
            problem=c.problem, candidates=[{"path": x["path"], "sources": x["sources"], "live": x["live"], "builds": x.get("builds") or [], "dbox": x["dbox"]}
                                           for x in c.cands])
    C.event("location", kind="simhub_dir", title="SimHub", path=c.shdir, how="sc_start.py starts this one",
            problem=None, candidates=[{"path": x["prefix"], "sources": ["used" if x["used"] else "not used"]}
                                      for x in c.simhubs])
    print("Star Citizen (LUG-Helper) prefixes found:")
    if not c.cands:
        print("  none")
    for x in c.cands:
        mark = "->" if c.game and os.path.realpath(x["path"]) == os.path.realpath(c.game) else "  "
        print("  %s %s  [%s]  game build %s, D-BOX connector %s" % (mark, x["path"], ", ".join(x["sources"]),
              ", ".join(x.get("builds") or []) or "none", "yes" if x["dbox"] else "no"))
    if c.game and not any(os.path.realpath(x["path"]) == os.path.realpath(c.game) for x in c.cands):
        print("  -> %s  [%s]" % (c.game, c.game_src))
    print("SimHub copies found:")
    if not c.simhubs:
        print("  none")
    for x in c.simhubs:
        print("  %s %s  %s" % ("->" if x["used"] else "  ", x["prefix"],
                              "(used: sc_start.py starts this one)" if x["used"] else "(not used)"))
    print()


def show_plan(c):
    print("sc_motion_install plan (read-only)  repo %s" % REPO)
    print("Motion outputs: %s%s" % (", ".join(O.NAMES[o] for o in c.outputs),
                                   "  (YawVR: UNTESTED testing branch, docs/YAWVR.md)" if "yawvr" in c.outputs else ""))
    print()
    show_locations(c)
    print("Dependencies (must all be DONE before apply changes anything):")
    dstates = []
    for n, name, chk in DEPS:
        st, det = check(chk, c)
        dstates.append(st)
        C.emit_row("dep", n, name, st, det)
        print("  %-3s %-14s %-8s %s" % (n, name, st, det))
    print("Install steps:")
    states = []
    for n, name, chk, _ in STEPS:
        st, det = check(chk, c)
        states.append(st)
        C.emit_row("step", n, name, st, det)
        print("  %-3s %-14s %-8s %s" % (n, name, st, det))
    env = L.script_env(c.game, c.shdir)
    if env:
        print()
        print("Your paths differ from the scripts' defaults. The menu entry sets them; for manual")
        print("commands in fish, run once:")
        for k, v in sorted(env.items()):
            print("  set -Ux %s '%s'" % (k, v))
    print()
    if any(x != "DONE" for x in dstates):
        print("RESULT: dependencies not met (%d of %d DONE); apply will change nothing until they are"
              % (dstates.count("DONE"), len(dstates)))
        C.event("result", code=6)
        return 6
    left = [x for x in states if x in ("TODO", "BLOCKED")]
    C.event("result", code=0 if not left else 5)
    if not left:
        print("RESULT: all steps DONE; next: python3 %s" % os.path.join(REPO, "setup/linux/sc_motion_verify.py"))
        return 0
    print("RESULT: dependencies DONE; %d TODO, %d BLOCKED" % (states.count("TODO"), states.count("BLOCKED")))
    return 5


def do_apply(option, select, motion_hw=None, outputs=None):
    if L.scan(L.GAME_EXE):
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
    picked, how, _, problem = L.pick_game_prefix(option, force_menu=select)
    if picked and how == "chosen in the menu":
        option = picked
    out_choice, out_how = YV.choose_outputs(outputs, L.load_config(), menu=True, force_menu=select)
    c = Ctx(option, outputs=out_choice)
    if how == "chosen in the menu" and c.game:
        c.game_src = how
    bad = [(n, name, check(chk, c)) for n, name, chk in DEPS]
    bad = [x for x in bad if x[2][0] != "DONE"]
    if bad:
        show_locations(c)
        print("Dependencies not met, nothing was changed:")
        for n, name, (st, det) in bad:
            C.emit_row("dep", n, name, st, det)
            print("  %-3s %-14s %-8s %s" % (n, name, st, det))
        C.event("result", code=6)
        return 6
    cfg = L.load_config()
    hw, hw_how = MH.choose(motion_hw, cfg, menu=True)
    c.motion_hw = hw
    cfg.update({"game_prefix": c.game, "simhub_dir": c.shdir, "repo": REPO, MH.KEY: hw,
                O.INSTALLED_KEY: c.outputs})
    if c.gl[0]:
        cfg["gamelink_dir"] = c.gl[0]
    L.save_config(cfg)
    print("Locations assigned (saved in %s):" % L.CONFIG)
    print("  Star Citizen prefix: %s" % c.game)
    print("  SimHub:              %s" % (c.shdir if "simhub" in c.outputs else "not used (YawVR only)"))
    print("  Motion hardware:     %s (%s; optional)" % (MH.SHORT[hw], hw_how))
    print("  Motion outputs:      %s (%s)" % (", ".join(O.NAMES[o] for o in c.outputs), out_how))
    if c.gl[0]:
        print("  YawVR GameLink:      %s" % c.gl[0])
    C.apply_steps(STEPS, lambda chk: check(chk, c), lambda act: act(c), NEEDS)
    print()
    return show_plan(Ctx(option))


def save_outputs(choice):
    """`outputs OUT`: saves only the motion-output choice; apply then installs / removes the parts."""
    cfg = L.load_config()
    old = O.saved_choice(cfg)
    cfg[O.INSTALLED_KEY] = O.choice_outputs(choice)
    L.save_config(cfg)
    print("Motion outputs: %s (was %s), saved in %s" % (choice, old or "not chosen (simhub)", L.CONFIG))
    print("Next: python3 %s apply   (installs or puts aside the YawVR parts)" % os.path.relpath(os.path.abspath(__file__), REPO))
    return 0


def save_motion_hw(hw):
    """`motion-hw HW`: saves only the motion hardware choice; nothing else is changed."""
    cfg = L.load_config()
    old = MH.saved(cfg)
    cfg[MH.KEY] = hw
    L.save_config(cfg)
    print("Motion hardware: %s (was %s), saved in %s" % (MH.SHORT[hw], MH.SHORT[old] if old else "not chosen", L.CONFIG))
    st, det = check(s_motion, Ctx(motion_hw=hw))
    print("  10  motion-hw      %-8s %s" % (st, det))
    return 0


def connector_fetch(c):
    """sc_lmcert.py connector fetch with the prefix's environment; output streams through (long download)."""
    if not c.game:
        print("connector fetch: no Star Citizen prefix chosen (%s)" % (c.problem or "run plan first"))
        return 2
    p = os.path.join(H, "sc_lmcert.py")
    if not os.path.exists(p):
        p = os.path.join(REPO, "scripts", "sc_lmcert.py")
    sys.stdout.flush()
    return subprocess.call([sys.executable, p, "connector", "fetch"], env=c.env)


def main(argv):
    if len(argv) > 1 and argv[1] == "addon":      # optional add-ons (setup/common/scm_addons.py)
        import scm_addons
        return scm_addons.main(argv)
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("cmd", nargs="?")
    ap.add_argument("--game-prefix")
    ap.add_argument("--select", action="store_true")
    ap.add_argument("--motion-hw", dest="motion_hw")
    ap.add_argument("--outputs")
    ap.add_argument("value", nargs="?")
    a, extra = ap.parse_known_args(argv[1:])
    if a.cmd == "outputs":
        if a.value not in O.CHOICES or extra or a.select or a.motion_hw or a.game_prefix or a.outputs:
            print(__doc__)
            return 1
        return save_outputs(a.value)
    if a.outputs is not None and a.outputs not in O.CHOICES:
        print(__doc__)
        return 1
    if a.cmd == "connector-fetch":
        if extra or a.value or a.select or a.motion_hw:
            print(__doc__)
            return 1
        return connector_fetch(Ctx(a.game_prefix))
    if a.cmd == "motion-hw":
        if not MH.valid(a.value) or extra or a.select or a.motion_hw or a.game_prefix:
            print(__doc__)
            return 1
        return save_motion_hw(a.value)
    if a.cmd not in ("plan", "apply") or extra or a.value or (a.select and a.cmd != "apply") or \
            (a.motion_hw is not None and not MH.valid(a.motion_hw)):
        print(__doc__)
        return 1
    if a.cmd == "plan":
        return show_plan(Ctx(a.game_prefix, a.motion_hw, a.outputs))
    return do_apply(a.game_prefix, a.select, a.motion_hw, a.outputs)


if __name__ == "__main__":
    sys.exit(C.errlog_run("installer", main, sys.argv))
