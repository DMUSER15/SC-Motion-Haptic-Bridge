#!/usr/bin/env python3
"""scm_yawvr_report.py - YawVR GameLink test report (testing branch, UNTESTED plugin): what did and did not work.

    python3 setup/common/scm_yawvr_report.py           asks every checklist item in the terminal, then writes the zip
    python3 setup/common/scm_yawvr_report.py --list    prints the checklist

Motion Bridge Control has the same as a window (Motion output card -> YawVR test report...), which also adds a
Collect-logs zip. The report zip holds:
  report.md       your answers (worked / did not work / not tried) with your notes, plus the setup facts
  answers.json    the same for us to read by program
  yawvr/          the profiles opt-in file, the plugin's install record, the YawVR tap file, the active motion
                  output and GameLink's own logs (crashlog.txt, *.log)
  collect/        the Collect-logs zip, when the control window made one
Nothing is sent anywhere: attach the zip to a GitHub issue yourself (the issue link opens with the title filled
in). Certificates and keys are never collected.
"""
import json
import os
import shutil
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
for _d in (HERE, os.path.join(REPO, "scripts")):
    if _d not in sys.path:
        sys.path.insert(0, _d)

import scm_yawvr as YV  # noqa: E402

VERSION = "1.0"
REPO_SLUG = os.environ.get("SC_UPDATE_REPO", "DMUSER15/SC-Motion-Haptic-Bridge")
ANSWERS = ("worked", "did not work", "not tried")
PREFIX = "yawvr-test-report_"

# (id, what to check, how). Order = the order to test in: emulator / empty seat first, single profile before
# the multiple-profiles opt-in, the rollback last.
CHECKLIST = [
    ("Y01", "GameLink lists \"Star Citizen (SC Motion Bridge)\" and starts without an error box",
     "Start GameLink after the update; Gameplugins holds ScMotionYawVR.dll"),
    ("Y02", "Input Monitor: Connected = 1 while the game sends, Active = 1 only in a pilot seat",
     "Motion output = YawVR, game running; sit down, stand up"),
    ("Y03", "Single profile (default): pitch and roll move the right way",
     "Default profile, Emulator or an empty seat first: nose down / up, roll left / right"),
    ("Y04", "Vibration (VibAmp) on guns, boost, hits",
     "Fire guns, boost; Input Monitor VibAmp > 0"),
    ("Y05", "Yaw (only if you switched the yaw row on): direction and scale",
     "Yaw row on (YawDelta, Incremental): turn left / right slowly"),
    ("Y06", "Input Monitor \"Class\" shows the right class (also in single-profile mode)",
     "1 Small, 2 Medium, 3 Large, 4 Gravlev (Dragonfly), 5 Ground, 6 On Foot / power suit, 7-9 own ships"),
    ("Y07", "Multiple profiles (opt-in): each class moves only with its own rows",
     "Motion output card -> Use multiple profiles..., import the per-class profile; Emulator / empty seat first"),
    ("Y08", "Class change and profiles switch fade in without a jump",
     "Change ship, or switch single <-> multiple while seated (Emulator first)"),
    ("Y09", "Own-ship slot: a ship put in Ship1 (Class overrides SHIP_ID=Ship1) uses the Ship1 rows",
     "Plugin settings -> Class overrides; Input Monitor Class = 7"),
    ("Y10", "Back to a single profile: the single profile moves again, the class rows stay still",
     "Motion output card -> Back to a single profile; import / select the single profile"),
    ("Y11", "GameLink ran the whole session without a crash or an error box",
     "Note any crashlog.txt or \"Main Dispatcher unhandled exception\""),
    ("Y12", "Motion output switch SimHub <-> YawVR while running (only with both installed)",
     "Motion output card: SimHub, then YawVR; the other platform goes to rest"),
]
FACTS = [("simulator", "Your simulator (model), or YawVR Emulator"),
         ("system", "Windows or Linux (and Proton version for GameLink on Linux)"),
         ("gamelink", "GameLink version (Help / About)"),
         ("intense", "Any motion that felt too strong or unexpected? Which ship / moment?")]


def default_dest():
    """Same place as Collect logs: Windows %LOCALAPPDATA%\\sc-motion\\collected-logs (survives an uninstall),
    Linux <bridge folder>/logs."""
    if os.environ.get("SC_MOTION_LOGS_FOLDER"):
        return os.environ["SC_MOTION_LOGS_FOLDER"]
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        return os.path.join(base, "sc-motion", "collected-logs")
    return os.path.join(REPO, "logs")


def yawvr_files():
    """[(name in the zip, path)] of the YawVR side: opt-in file, install record, tap file, active output, GameLink
    logs. Missing files are left out."""
    out = [("yawvr/" + YV.PROFILES_FILE, YV.profiles_file())]
    try:
        import scm_output as O
        out += [("yawvr/" + YV.RECORD, os.path.join(O.config_dir(), YV.RECORD)),
                ("yawvr/motion_output.json", O.active_file())]
        cfg = O._load_json(O.config_file()) or {}
        gl_dir, api_dir, _h, _c, _p = YV.find_gamelink(cfg.get("gamelink_dir"))
    except Exception:  # noqa: BLE001  a partial install still gets a report
        gl_dir = api_dir = None
    try:
        out.append(("yawvr/" + os.path.basename(YV._tap_path()), YV._tap_path()))
    except Exception:  # noqa: BLE001
        pass
    for d in [x for x in (gl_dir, api_dir) if x]:
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for n in names:
            low = n.lower()
            if low.startswith("crashlog") or low.endswith(".log"):
                out.append(("yawvr/gamelink/" + n, os.path.join(d, n)))
    seen, keep = set(), []
    for name, path in out:
        if name not in seen and os.path.isfile(path):
            seen.add(name)
            keep.append((name, path))
    return keep


def plugin_version():
    try:
        import re
        with open(os.path.join(YV.SRC, "StarCitizenPlugin.cs"), encoding="utf-8") as f:
            src = f.read()
        return re.search(r'public const string Version = "([^"]+)"', src).group(1)
    except (OSError, AttributeError):
        return "unknown"


def bridge_version():
    try:
        with open(os.path.join(REPO, "release.json"), encoding="utf-8") as f:
            return json.load(f).get("version") or "unknown"
    except (OSError, ValueError):
        return "git checkout (no release.json)"


def report_text(answers, facts, mode, stamp):
    lines = ["# YawVR GameLink test report", "",
             "- time: %s" % stamp, "- bridge: %s" % bridge_version(), "- GameLink plugin: %s" % plugin_version(),
             "- profiles mode: %s (%s)" % (mode["mode"], mode["how"]), ""]
    for k, title in FACTS:
        lines.append("- %s: %s" % (title, (facts.get(k) or "").strip() or "-"))
    lines += ["", "| # | Check | Result | Note |", "|---|---|---|---|"]
    counts = {a: 0 for a in ANSWERS}
    for cid, title, _how in CHECKLIST:
        a = answers.get(cid, {})
        res = a.get("result") if a.get("result") in ANSWERS else "not tried"
        counts[res] += 1
        note = (a.get("note") or "").replace("|", "/").replace("\n", " ").strip()
        lines.append("| %s | %s | %s | %s |" % (cid, title, res.upper() if res == "did not work" else res, note or ""))
    lines += ["", "Summary: %d worked, %d did not work, %d not tried." % (
        counts["worked"], counts["did not work"], counts["not tried"])]
    return "\n".join(lines) + "\n", counts


def write_report(answers, facts=None, dest=None, collect_zip=None):
    """-> {"zip", "folder", "counts", "files", "issue_url"}. answers: {id: {"result", "note"}}."""
    facts = facts or {}
    dest = dest or default_dest()
    stamp = time.strftime("%Y-%m-%d_%H%M%S")
    folder = os.path.join(dest, PREFIX + stamp)
    n = 1
    while os.path.exists(folder):
        n += 1
        folder = os.path.join(dest, "%s%s-%d" % (PREFIX, stamp, n))
    os.makedirs(folder)
    mode = YV.profiles_mode()
    text, counts = report_text(answers, facts, mode, stamp.replace("_", " "))
    with open(os.path.join(folder, "report.md"), "w", encoding="utf-8") as f:
        f.write(text)
    data = {"version": VERSION, "time": stamp, "bridge": bridge_version(), "plugin": plugin_version(),
            "profiles_mode": mode, "facts": facts,
            "answers": {cid: answers.get(cid, {"result": "not tried", "note": ""}) for cid, _t, _h in CHECKLIST}}
    with open(os.path.join(folder, "answers.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    files = []
    for name, path in yawvr_files():
        target = os.path.join(folder, *name.split("/"))
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(path, target)
            files.append(name)
        except OSError:
            pass
    if collect_zip and os.path.isfile(collect_zip):
        os.makedirs(os.path.join(folder, "collect"), exist_ok=True)
        shutil.copy2(collect_zip, os.path.join(folder, "collect", os.path.basename(collect_zip)))
        files.append("collect/" + os.path.basename(collect_zip))
    z = shutil.make_archive(folder, "zip", root_dir=dest, base_dir=os.path.basename(folder))
    return {"zip": z, "folder": folder, "counts": counts, "files": files, "issue_url": issue_url(counts)}


def issue_url(counts):
    title = "YawVR test report: %d worked, %d did not work" % (counts.get("worked", 0), counts.get("did not work", 0))
    body = ("Plugin %s, bridge %s.\n\nDrag the yawvr-test-report zip here (from the folder Motion Bridge Control "
            "opened). report.md in the zip lists what did and did not work." % (plugin_version(), bridge_version()))
    return "https://github.com/%s/issues/new?%s" % (REPO_SLUG, urllib.parse.urlencode({"title": title, "body": body}))


def interactive(inp=input, out=print):
    out("YawVR GameLink test report (nothing is sent anywhere). For each check: w = worked, n = did not work, "
        "Enter = not tried; then an optional note.\n")
    answers = {}
    for cid, title, how in CHECKLIST:
        out("%s  %s\n     (%s)" % (cid, title, how))
        a = inp("     w / n / Enter: ").strip().lower()
        res = {"w": "worked", "n": "did not work"}.get(a[:1], "not tried")
        note = inp("     note (Enter = none): ").strip() if res != "not tried" else ""
        answers[cid] = {"result": res, "note": note}
    facts = {k: inp("%s: " % title).strip() for k, title in FACTS}
    r = write_report(answers, facts)
    out("\nReport: %s\n%d worked, %d did not work, %d not tried.\nOpen an issue and drag the zip into it:\n%s" % (
        r["zip"], r["counts"]["worked"], r["counts"]["did not work"], r["counts"]["not tried"], r["issue_url"]))
    out("Also helpful: Motion Bridge Control -> Logs -> Collect logs (or the window's YawVR test report, which adds it).")
    return r


def main(argv):
    if "--list" in argv:
        for cid, title, how in CHECKLIST:
            print("%s  %s\n     %s" % (cid, title, how))
        return 0
    if argv[1:]:
        print(__doc__)
        return 1
    try:
        interactive()
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled; nothing written.")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
