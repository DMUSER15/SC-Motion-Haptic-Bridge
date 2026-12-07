#!/usr/bin/env python3
"""wiz_runner.py - the setup program's helper that runs with YOUR Python inside a program folder.

The setup program is frozen (it carries its own Python), but updates, log collection and the
connection checks must use the program folder's own code (gui/scm_appupdate.py,
setup/common/scm_update.py, gui/scm_control.py ...) and the Python the bridge runs on. The
setup program ships this file and starts it as

  python wiz_runner.py --repo FOLDER info
  python wiz_runner.py --repo FOLDER update-check [--channel CH]
  python wiz_runner.py --repo FOLDER update-apply [--channel CH] [--yes-motion]
  python wiz_runner.py --repo FOLDER collect --out DIR
  python wiz_runner.py --repo FOLDER live
  python wiz_runner.py --repo FOLDER running

Every answer is one "@@SCM {json}" line (plus readable text). It works with older program
folders too (0.2.x): what an old folder cannot do is answered with {"ok": false, "error": ...,
"fallback": true}, and the setup program then offers a fresh copy instead.
CH: "release" (newest GitHub release) or "branch:<name>" (a testing branch).
"""
import argparse
import json
import os
import re
import sys
import time

PREFIX = "@@SCM "
IS_WIN = os.name == "nt"
HOME = os.path.expanduser("~")


def emit(_ev, **kw):
    kw["ev"] = _ev
    print(PREFIX + json.dumps(kw, default=str), flush=True)


def setup_paths(repo):
    for d in (os.path.join(repo, "setup", "common"), os.path.join(repo, "tools"), os.path.join(repo, "gui"),
              os.path.join(repo, "setup", "windows" if IS_WIN else "linux"), os.path.join(repo, "scripts")):
        if os.path.isdir(d) and d not in sys.path:
            sys.path.insert(0, d)


def saved_config():
    try:
        if IS_WIN:
            p = os.environ.get("SC_SCM_CONFIG") or os.path.join(
                os.environ.get("APPDATA") or os.path.join(HOME, "AppData", "Roaming"), "sc-motion", "config.json")
        else:
            p = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config"), "sc-motion", "config.json")
        with open(p, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def install_dir():
    return os.environ.get("SC_SCM_INSTALL_DIR") or os.path.join(HOME, "sc-motion")


# ----------------------------------------------------------------------------- processes / ports
def processes():
    """[(pid, name, argv)]: the program folder's winproc on Windows, /proc on Linux."""
    if IS_WIN:
        try:
            import winproc
            return winproc.processes()
        except Exception:  # noqa: BLE001
            return []
    out = []
    for d in os.listdir("/proc"):
        if not d.isdigit() or int(d) == os.getpid():
            continue
        try:
            with open("/proc/%s/cmdline" % d, "rb") as f:
                argv = [x.decode("utf-8", "replace") for x in f.read().split(b"\0") if x]
        except OSError:
            continue
        if argv:
            out.append((int(d), os.path.basename(argv[0].replace("\\", "/")).lower(), argv))
    return out


def running(*needles, program_only=False):
    """Processes whose name or command line contains one of needles (lower case). program_only: only
    the process name and its own program path count, not its arguments (VM run 2026-12-01: msedge,
    msedgewebview2 and the RSI Launcher were listed as D-BOX programs because an argument named a
    D-BOX folder)."""
    needles = [n.lower() for n in needles]
    hits = []
    for pid, name, argv in processes():
        if pid == os.getpid():
            continue
        parts = [name or ""] + (list(argv or [])[:1] if program_only else list(argv or []))
        text = " ".join(parts).lower()
        if any(n in text for n in needles):
            hits.append({"pid": pid, "name": name or (argv[0] if argv else "")})
    return hits


DBOX_NEEDLES = ("haptisync", "d-box", "dbox", "motionengine", "motion engine", "livemotion")


def tcp_states(port):
    """(listening, established count) for TCP port on either end. Windows asks PowerShell
    (Get-NetTCPConnection: no translated state words), Linux reads /proc/net/tcp*."""
    if IS_WIN:
        import subprocess
        ps = ("$c = Get-NetTCPConnection -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -eq %d "
              "-or $_.RemotePort -eq %d }; @{listen=@($c | ? State -eq 'Listen').Count; "
              "est=@($c | ? State -eq 'Established').Count} | ConvertTo-Json -Compress" % (port, port))
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                                 text=True, timeout=30, creationflags=0x08000000).stdout
            d = json.loads(out.strip() or "{}")
            return bool(d.get("listen")), int(d.get("est") or 0)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return False, 0
    listen, est = False, 0
    for fam in ("tcp", "tcp6"):
        try:
            with open("/proc/net/%s" % fam) as f:
                lines = f.readlines()[1:]
        except OSError:
            continue
        for line in lines:
            parts = line.split()
            if len(parts) < 4:
                continue
            lp = int(parts[1].rsplit(":", 1)[1], 16)
            rp = int(parts[2].rsplit(":", 1)[1], 16)
            if port not in (lp, rp):
                continue
            if parts[3] == "0A" and lp == port:
                listen = True
            elif parts[3] == "01" and rp == port:   # count each connection once: the game's side
                est += 1
    return listen, est


def newest_rx(log_dir):
    """The newest 'tee: rx=N' value in the launch logs (frames the tee received), or None."""
    best = None
    try:
        files = sorted((os.path.join(log_dir, n) for n in os.listdir(log_dir) if n.endswith(".log")),
                       key=os.path.getmtime, reverse=True)
    except OSError:
        return None
    for p in files[:6]:
        try:
            with open(p, "rb") as f:
                f.seek(max(0, os.path.getsize(p) - 200_000))
                tail = f.read().decode("utf-8", "replace")
        except OSError:
            continue
        found = re.findall(r"tee: rx=(\d+)", tail)
        if found:
            v = int(found[-1])
            age = time.time() - os.path.getmtime(p)
            if best is None or age < best["age"]:
                best = {"rx": v, "file": os.path.basename(p), "age": round(age)}
    return best


def cmd_live(repo):
    """The connection test's checklist (T1 discriminator, v44): what is running, who holds port
    61666, did the game connect, are frames arriving, is D-BOX software running."""
    try:
        import scm_ports
        port = scm_ports.CAPTURE_TCP
    except Exception:  # noqa: BLE001
        port = 61666
    listen, est = tcp_states(port)
    capture = running("sc_motion_server.py", "lm_server2.py")
    bridge = running("lm_simhub4t.py", "lm_simhub4.py", "lm_simhub3t.py")
    game = running("starcitizen.exe")
    simhub = running("simhubwpf.exe")
    dbox = [p for p in running(*DBOX_NEEDLES, program_only=True) if "lm_" not in p["name"].lower()]
    rx = newest_rx(os.path.join(HOME, "lm_capture", "launch"))
    emit("live", port=port, listening=listen, connected=est > 0, connections=est,
         capture=capture, bridge=bridge, game=game, simhub=simhub, dbox=dbox, rx=rx)
    return 0


def cmd_running(repo):
    emit("running", game=bool(running("starcitizen.exe")), simhub=bool(running("simhubwpf.exe")))
    return 0


# ----------------------------------------------------------------------------- info / update
def cmd_info(repo):
    out = {"repo": repo, "platform": "windows" if IS_WIN else "linux", "python": sys.executable,
           "python_version": "%d.%d.%d" % sys.version_info[:3]}
    try:
        import scm_update as U
        loc = U.find_local(repo)
        out.update(kind=loc["kind"], version=loc["version"], detail=loc["detail"])
    except Exception as e:  # noqa: BLE001
        out.update(kind="unknown", version=None, detail="scm_update not usable: %s" % e)
    for mod in ("grpc", "google.protobuf", "PySide6"):
        try:
            __import__(mod)
            out[mod] = True
        except Exception:  # noqa: BLE001
            out[mod] = False
    emit("info", **out)
    return 0


def tracking_record(A, U, root):
    """A git clone: its branch against the remote branch it follows (like the control window
    does for a developer checkout). Works for main and for testing branches."""
    r = A.git_check(root, A.describe)
    rec = A.app_record("bridge", "Motion bridge (SC Motion Haptic Bridge)", kind="git", where=root,
                       current=r["current"], available=r["available"], problem=r["problem"])
    if r["behind"]:
        keep = tuple(getattr(U, "PROTECTED", ("config/effects.json",)))
        mfiles = [p for p in r["files"] if A.role_of(p) in U.MOTION_ROLES]
        rec.update(update=True, summary=r["summary"], changes=r.get("changes", ""), motion=bool(mfiles),
                   motion_files=mfiles,
                   needs_simhub_closed=any(A.role_of(p) == "simdef" or p.startswith("plugin/src/") for p in r["files"]),
                   blocked=A.blocked_git(r, keep), notes=["%d commit(s) on %s" % (r["behind"], r["upstream"])],
                   _files=r["files"])
    return rec


def branch_record(A, U, loc, branch):
    """A downloaded branch zip (a testing line): its release.json against the branch's."""
    rec = A.app_record("bridge", "Motion bridge (SC Motion Haptic Bridge)", kind=loc["kind"], where=loc["root"],
                       current=loc["version"])
    try:
        remote = json.loads(U._get(U.raw_url(branch, U.MANIFEST), limit=4 << 20))
    except Exception as e:  # noqa: BLE001
        rec["problem"] = "GitHub not reachable (%s)" % getattr(e, "reason", e)
        return rec
    problem = U.check_manifest(remote)
    if problem:
        rec["blocked"] = "the branch's %s is not usable (%s)" % (U.MANIFEST, problem)
        return rec
    changes = U.plan_changes(loc["root"], remote)
    rec["available"] = remote.get("version")
    if not changes and remote.get("version") == loc["version"]:
        return rec
    mfiles = [p for p, r, _ in changes if r in U.MOTION_ROLES]
    rec.update(update=bool(changes) or remote.get("version") != loc["version"], motion=bool(mfiles),
               motion_files=mfiles,
               needs_simhub_closed=any(r == "simdef" or p.startswith("plugin/src/") for p, r, _ in changes),
               notes=["%d file(s) change" % len(changes)], _loc=loc, _tag=branch, _remote=remote, _changes=changes)
    return rec


def check(repo, channel):
    setup_paths(repo)
    import scm_update as U
    import scm_appupdate as A
    loc = U.find_local(repo)
    if loc["kind"] in ("developer", "git-public") and (channel != "release" or loc["kind"] == "developer"):
        return tracking_record(A, U, loc["root"]), A, U
    if loc["kind"] == "release" and channel.startswith("branch:"):
        return branch_record(A, U, loc, channel.split(":", 1)[1]), A, U
    return A.check_bridge(repo), A, U


def public(rec):
    return {k: v for k, v in rec.items() if not k.startswith("_")}


def cmd_update_check(repo, channel):
    try:
        rec, _A, _U = check(repo, channel)
    except Exception as e:  # noqa: BLE001
        emit("update", ok=False, error="%s: %s" % (type(e).__name__, e), fallback=True)
        return 3
    emit("update", ok=True, **public(rec))
    return 0


def control_holder():
    """Motion Bridge Control / the terminal launcher holding the pipeline lock (wiz_core.pipeline_holder) -> dict or None."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import wiz_core
        return wiz_core.pipeline_holder()
    except Exception:  # noqa: BLE001  an older setup program: no check, as before
        return None


def cmd_update_apply(repo, channel, yes_motion):
    holder = control_holder()
    if holder:
        import wiz_core
        emit("applied", ok=False, text=wiz_core.pipeline_holder_text(holder), control_open=True)
        return 2
    try:
        rec, A, U = check(repo, channel)
    except Exception as e:  # noqa: BLE001
        emit("applied", ok=False, text="%s: %s" % (type(e).__name__, e), fallback=True)
        return 3
    if rec.get("motion") and not yes_motion:
        emit("applied", ok=False, text="this update changes platform movement values; confirm it first", needs_yes=True)
        return 4

    def say(text, **_kw):
        print(text, flush=True)
        emit("say", text=str(text))

    game = lambda: bool(running("starcitizen.exe"))      # noqa: E731
    simhub = lambda: bool(running("simhubwpf.exe"))      # noqa: E731
    platform = "windows" if IS_WIN else "linux"
    kw = {}
    if IS_WIN:
        kw = {"install_dir": install_dir(), "simhub_dir": saved_config().get("simhub_dir")}
    try:
        if rec.get("kind") == "release" and rec.get("_tag") and channel.startswith("branch:"):
            if game():
                emit("applied", ok=False, text="Star Citizen is running: update after the game")
                return 2
            if rec.get("needs_simhub_closed") and simhub():
                emit("applied", ok=False, text="close SimHub first (the game definition or the plugin changes)")
                return 2
            ok = U._apply(rec["_loc"], rec["_loc"]["root"], HOME, rec["_tag"], rec["_remote"], rec["_changes"],
                          platform, kw.get("install_dir"), kw.get("simhub_dir"), say)
            text = ("updated to %s" % rec["available"]) if ok else "update NOT applied"
        else:
            ok, text, _restart = A.apply(rec, say, game, simhub, home=HOME, platform=platform, **kw)
    except Exception as e:  # noqa: BLE001
        emit("applied", ok=False, text="%s: %s" % (type(e).__name__, e), fallback=rec.get("kind") == "release")
        return 3
    emit("applied", ok=bool(ok), text=text, version=rec.get("available"))
    return 0 if ok else 5


# ----------------------------------------------------------------------------- logs
def cmd_collect(repo, out):
    """The control window's Collect logs, without a window."""
    setup_paths(repo)
    try:
        os.environ.setdefault("SC_MOTION_NO_POPUPS", "1")
        import scm_control as C
        sc = C.load_launcher()
        ctl = C.Control(sc, platform=C.PLATFORM, settings=C.load_settings())
        res = ctl.collect_logs(out)
        emit("collected", ok=True, zip=res.get("zip"), folder=res.get("folder"), files=res.get("files"))
        return 0
    except Exception as e:  # noqa: BLE001  not installed yet, or an older folder
        emit("collected", ok=False, error="%s: %s" % (type(e).__name__, e))
        return 3


def main(argv):
    ap = argparse.ArgumentParser(prog="wiz_runner.py")
    ap.add_argument("--repo", required=True)
    ap.add_argument("cmd", choices=["info", "update-check", "update-apply", "collect", "live", "running"])
    ap.add_argument("--channel", default="release")
    ap.add_argument("--yes-motion", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    repo = os.path.abspath(a.repo)
    setup_paths(repo)
    if a.cmd == "info":
        return cmd_info(repo)
    if a.cmd == "update-check":
        return cmd_update_check(repo, a.channel)
    if a.cmd == "update-apply":
        return cmd_update_apply(repo, a.channel, a.yes_motion)
    if a.cmd == "collect":
        if a.out:
            out = a.out
        elif os.name == "nt":       # outside the program folder: survives an uninstall (same as the control window)
            out = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local"),
                               "sc-motion", "collected-logs")
        else:
            out = os.path.join(repo, "logs")
        return cmd_collect(repo, out)
    if a.cmd == "live":
        return cmd_live(repo)
    return cmd_running(repo)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
