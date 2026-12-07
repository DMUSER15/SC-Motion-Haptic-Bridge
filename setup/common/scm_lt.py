"""scm_lt.py - turn the game's local telemetry (LT) on or off and check it, for the launchers.

LT = Star Citizen's own gRPC stream on 127.0.0.1:2942 (read by the MFD, the LT recorder and, later, the
bridge tee). The game only opens the port when told to:
  4.10.3 LIVE   environment variable GRPC_CLIENT_SERVER_ENABLED=true, set by an
                `export GRPC_CLIENT_SERVER_ENABLED=true` line in LUG-Helper's sc-launch.sh (line 2). The
                control window and sc_start.py start the RSI Launcher through sc-launch.sh, which runs
                `wineserver -k` first, so a launcher started any other way does not have it.
  5.0           `server.game.telemetry.enabled=1` in user.cfg of the game channel folder
                (drive_c/Program Files/Roberts Space Industries/StarCitizen/LIVE/user.cfg; also PTU ...).
A LUG-Helper update rewrites sc-launch.sh and drops the line; keep_enabled() puts it back.

Every edit makes a dated backup first (sc-launch.sh.bak.YYYYmmdd-HHMM, user.cfg.bak.YYYYmmdd-HHMM), writes
a temporary file and renames it over the original (mode kept), and for sc-launch.sh checks the result
with `bash -n`; a failed check puts the original back. Only our own lines are ever removed.

Pre-flight (preflight()) gives a list of checks for the control window and the terminal launcher:
  LT launch script   export line present (4.10.3)
  LT user.cfg        line present in each channel folder (5.0)
  LT port            127.0.0.1:2942 open (only meaningful while the game runs and you have spawned)
  LT game log        the game's own lines: variable seen, service registered, server running
No function here starts or stops a program; none needs the game closed (changes apply at the next start).
"""
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time

VAR = "GRPC_CLIENT_SERVER_ENABLED"
EXPORT_LINE = "export %s=true" % VAR
CFG_KEY = "server.game.telemetry.enabled"
CFG_LINE = CFG_KEY + "=1"
PORT = 2942
CHANNELS = ("LIVE", "PTU", "EPTU", "TECH-PREVIEW", "HOTFIX")
SC_DIR = ("drive_c", "Program Files", "Roberts Space Industries", "StarCitizen")

_EXPORT_RE = re.compile(r"^\s*export\s+%s=(\S+)\s*$" % VAR)
_INLINE_RE = re.compile(r"(^|\s)%s=(true|1)(\s|$)" % VAR)
_CFG_RE = re.compile(r"^\s*%s\s*=\s*(\S+)\s*$" % re.escape(CFG_KEY), re.IGNORECASE)


class LtError(RuntimeError):
    pass


def _stamp():
    return time.strftime("%Y%m%d-%H%M")


def backup(path):
    """Copy path to path.bak.YYYYmmdd-HHMM (a second backup in the same minute gets -2, -3 ...). -> backup path."""
    base = "%s.bak.%s" % (path, _stamp())
    dest, n = base, 1
    while os.path.exists(dest):
        n += 1
        dest = "%s-%d" % (base, n)
    shutil.copy2(path, dest)
    return dest


def _write_replace(path, text, newline="\n"):
    """Write text next to path and rename it over path; keeps the file mode."""
    mode = os.stat(path).st_mode & 0o7777 if os.path.exists(path) else 0o644
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".sc-lt-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline=newline) as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read(path):
    with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as fh:
        return fh.read()


def _newline_of(text):
    return "\r\n" if "\r\n" in text else "\n"


# ---- 4.10.3: sc-launch.sh --------------------------------------------------------------------------------

def launch_script_state(script):
    """-> dict: exists, shebang (first line #!), enabled (export line or inline VAR=true), line (1-based of our
    export line or None), value (what the export sets), note."""
    st = {"path": script, "exists": os.path.isfile(script), "shebang": False, "enabled": False, "line": None,
          "value": None, "note": ""}
    if not st["exists"]:
        st["note"] = "not found"
        return st
    try:
        text = _read(script)
    except OSError as exc:
        st["note"] = "cannot read: %s" % exc
        return st
    lines = text.splitlines()
    st["shebang"] = bool(lines) and lines[0].startswith("#!")
    for i, line in enumerate(lines, 1):
        if line.lstrip().startswith("#"):
            continue
        m = _EXPORT_RE.match(line)
        if m:
            st["line"], st["value"] = i, m.group(1).strip("'\"")
            st["enabled"] = st["value"].lower() in ("true", "1")
            break
        if _INLINE_RE.search(line):
            st["enabled"], st["value"] = True, "true (inline)"
    if not st["enabled"]:
        st["note"] = "no export line (a LUG-Helper update rewrites the script)" if st["line"] is None else \
            "export line sets %s" % st["value"]
    return st


def _bash_ok(path):
    try:
        r = subprocess.run(["bash", "-n", path], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    return r.returncode == 0, r.stdout.decode("utf-8", "replace").strip()


def enable_launch_script(script):
    """Add the export as line 2 (after #!). -> (changed, backup path or None, message). Raises LtError."""
    st = launch_script_state(script)
    if not st["exists"]:
        raise LtError("%s not found (is the LUG-Helper prefix right?)" % script)
    if st["enabled"]:
        return False, None, "already on (line %s)" % (st["line"] or "inline")
    if not st["shebang"]:
        raise LtError("%s does not start with a #! line; not changed (add `%s` as line 2 by hand)" % (script, EXPORT_LINE))
    text = _read(script)
    nl = _newline_of(text)
    lines = text.split(nl)
    if st["line"] is not None:                 # an export with another value: replace that line
        lines[st["line"] - 1] = EXPORT_LINE
    else:
        lines.insert(1, EXPORT_LINE)
    bak = backup(script)
    _write_replace(script, nl.join(lines), newline="")
    ok, out = _bash_ok(script)
    if not ok:
        shutil.copy2(bak, script)
        raise LtError("bash -n failed after the edit (%s); the original is back (backup %s)" % (out[:200], bak))
    return True, bak, "export line added as line %d" % (st["line"] or 2)


def disable_launch_script(script):
    """Remove our export line(s). -> (changed, backup, message)."""
    st = launch_script_state(script)
    if not st["exists"]:
        raise LtError("%s not found" % script)
    text = _read(script)
    nl = _newline_of(text)
    lines = text.split(nl)
    keep = [ln for ln in lines if not _EXPORT_RE.match(ln)]
    if len(keep) == len(lines):
        return False, None, "no export line" + (" (an inline %s=true stays: it is not ours)" % VAR if st["enabled"] else "")
    bak = backup(script)
    _write_replace(script, nl.join(keep), newline="")
    ok, out = _bash_ok(script)
    if not ok:
        shutil.copy2(bak, script)
        raise LtError("bash -n failed after the edit (%s); the original is back (backup %s)" % (out[:200], bak))
    return True, bak, "export line removed"


# ---- 5.0: user.cfg ---------------------------------------------------------------------------------------

def sc_folder(prefix):
    return os.path.join(prefix, *SC_DIR)


def channels(prefix):
    """-> [(name, folder)] of game channel folders that hold a game (Bin64 or Data.p4k or Game.log)."""
    base = sc_folder(prefix)
    out = []
    for name in CHANNELS:
        folder = os.path.join(base, name)
        if any(os.path.exists(os.path.join(folder, x)) for x in ("Bin64", "Data.p4k", "Game.log")):
            out.append((name, folder))
    return out


def _user_cfg_path(folder):
    """The channel's user.cfg in any letter case (USER.cfg and user.cfg are two files on Linux and
    Wine may load either). An existing file wins, USER.cfg first; "user.cfg" when there is none."""
    try:
        names = [n for n in os.listdir(folder)
                 if n.lower() == "user.cfg" and os.path.isfile(os.path.join(folder, n))]
    except OSError:
        names = []
    for pref in ("USER.cfg", "user.cfg"):
        if pref in names:
            return os.path.join(folder, pref)
    return os.path.join(folder, sorted(names)[0] if names else "user.cfg")


def user_cfg_state(folder):
    path = _user_cfg_path(folder)
    st = {"path": path, "exists": os.path.isfile(path), "enabled": False, "line": None, "value": None}
    if not st["exists"]:
        return st
    try:
        text = _read(path)
    except OSError:
        return st
    for i, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(("--", ";", "#")):
            continue
        m = _CFG_RE.match(line)
        if m:
            st["line"], st["value"] = i, m.group(1)
            st["enabled"] = m.group(1).lower() in ("1", "true")
    return st


def enable_user_cfg(folder):
    """Add (or correct) the line. Creates user.cfg when missing. -> (changed, backup or None, message)."""
    st = user_cfg_state(folder)
    if st["enabled"]:
        return False, None, "already on (line %d)" % st["line"]
    path = st["path"]
    if not st["exists"]:
        _write_replace(path, CFG_LINE + "\r\n", newline="")
        return True, None, "user.cfg created with %s" % CFG_LINE
    text = _read(path)
    nl = _newline_of(text)
    bak = backup(path)
    if st["line"] is not None:
        lines = text.split(nl)
        lines[st["line"] - 1] = CFG_LINE
        new = nl.join(lines)
    else:
        new = text + ("" if (not text or text.endswith(("\n", "\r"))) else nl) + CFG_LINE + nl
    _write_replace(path, new, newline="")
    return True, bak, "%s added" % CFG_LINE


def disable_user_cfg(folder):
    st = user_cfg_state(folder)
    if st["line"] is None:
        return False, None, "no line"
    path = st["path"]
    text = _read(path)
    nl = _newline_of(text)
    keep = [ln for ln in text.split(nl) if not _CFG_RE.match(ln)]
    bak = backup(path)
    _write_replace(path, nl.join(keep), newline="")
    return True, bak, "line removed"


# ---- live checks ------------------------------------------------------------------------------------------

def port_open(port=PORT, host="127.0.0.1", timeout=0.5):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        return s.connect_ex((host, port)) == 0
    finally:
        s.close()


GAMELOG_MARKS = (
    ("variable", re.compile(r"Env Var.*%s\s*=\s*true" % VAR, re.IGNORECASE)),
    ("user_cfg", re.compile(r"User CFG.*%s\s*=\s*(true|1)" % re.escape(CFG_KEY), re.IGNORECASE)),
    ("service", re.compile(r"GameTelemetryService'? registered")),
    ("server", re.compile(r"Local services server is running|GRPC Server|127\.0\.0\.1:%d" % PORT)),
)


def gamelog_state(folder, tail_bytes=4 << 20):
    """-> {path, exists, variable, user_cfg, service, server: bool}. Reads the last 4 MB of Game.log."""
    path = os.path.join(folder, "Game.log")
    st = {"path": path, "exists": os.path.isfile(path)}
    for name, _rx in GAMELOG_MARKS:
        st[name] = False
    if not st["exists"]:
        return st
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - tail_bytes))
            text = fh.read().decode("utf-8", "replace")
    except OSError:
        return st
    for name, rx in GAMELOG_MARKS:
        st[name] = bool(rx.search(text))
    return st


# ---- what the launchers call --------------------------------------------------------------------------------

def keep_enabled(script, prefix, user_cfg=True, say=print):
    """The control window's 'Local telemetry' setting is on: make sure both switches are set (put back after a
    LUG-Helper update). Never raises; problems are said. -> list of (what, changed, message)."""
    done = []
    try:
        changed, bak, msg = enable_launch_script(script)
        done.append(("sc-launch.sh", changed, msg + (" (backup %s)" % os.path.basename(bak) if bak else "")))
    except (LtError, OSError) as exc:
        done.append(("sc-launch.sh", False, "NOT changed: %s" % exc))
    if user_cfg:
        for name, folder in channels(prefix):
            try:
                changed, bak, msg = enable_user_cfg(folder)
                done.append(("%s/user.cfg" % name, changed, msg + (" (backup %s)" % os.path.basename(bak) if bak else "")))
            except OSError as exc:
                done.append(("%s/user.cfg" % name, False, "NOT changed: %s" % exc))
    for what, changed, msg in done:
        if changed or msg.startswith("NOT"):
            say("local telemetry: %s: %s" % (what, msg))
    return done


def turn_off(script, prefix, say=print):
    done = []
    for what, fn, arg in [("sc-launch.sh", disable_launch_script, script)] + \
            [("%s/user.cfg" % n, disable_user_cfg, f) for n, f in channels(prefix)]:
        try:
            changed, bak, msg = fn(arg)
            done.append((what, changed, msg + (" (backup %s)" % os.path.basename(bak) if bak else "")))
        except (LtError, OSError) as exc:
            done.append((what, False, "NOT changed: %s" % exc))
    for what, changed, msg in done:
        if changed or msg.startswith("NOT"):
            say("local telemetry: %s: %s" % (what, msg))
    return done


def preflight(script, prefix, game_running=False, want=None):
    """-> list of {name, light (ok | warn | off | info | fail), text}. want: the setting (True on, False off,
    None not chosen). Read-only."""
    checks = []
    ls = launch_script_state(script)
    chans = channels(prefix)
    cfgs = [(n, user_cfg_state(f)) for n, f in chans]
    on_cfg = [n for n, s in cfgs if s["enabled"]]
    if not ls["exists"]:
        checks.append({"name": "LT launch script", "light": "fail", "text": "%s not found" % script})
    elif ls["enabled"]:
        checks.append({"name": "LT launch script", "light": "ok",
                       "text": "4.10.3 switch on (%s line %s)" % (os.path.basename(script), ls["line"] or "inline")})
    else:
        checks.append({"name": "LT launch script", "light": "warn" if want else "off",
                       "text": "4.10.3 switch off: " + ls["note"] + ("" if want is False else
                               "; turn on Local telemetry to add it (backup first)")})
    if chans:
        if len(on_cfg) == len(chans):
            checks.append({"name": "LT user.cfg", "light": "ok", "text": "5.0 switch on in %s" % ", ".join(on_cfg)})
        else:
            off = [n for n, s in cfgs if not s["enabled"]]
            checks.append({"name": "LT user.cfg", "light": "warn" if want else "off",
                           "text": "5.0 switch off in %s%s" % (", ".join(off), (" (on in %s)" % ", ".join(on_cfg)) if on_cfg else "")})
    else:
        checks.append({"name": "LT user.cfg", "light": "info", "text": "no game channel folder found under %s" % sc_folder(prefix)})
    if game_running:
        up = port_open()
        logs = [(n, gamelog_state(f)) for n, f in chans]
        seen = [(n, g) for n, g in logs if g["exists"]]
        if up:
            checks.append({"name": "LT port", "light": "ok", "text": "127.0.0.1:%d open: the MFD and the LT recorder can read" % PORT})
        else:
            served = any(g["service"] for _n, g in seen)
            checks.append({"name": "LT port", "light": "warn" if (ls["enabled"] or on_cfg) else "off",
                           "text": "127.0.0.1:%d closed: %s" % (PORT, "spawn first (the stream starts after spawning)" if served
                                                               else "the game did not open it (started without the switch?)")})
        for n, g in seen:
            got = [k for k in ("variable", "user_cfg", "service", "server") if g[k]]
            checks.append({"name": "LT game log %s" % n, "light": "ok" if g["service"] else "info",
                           "text": ("seen: " + ", ".join(got)) if got else "no telemetry lines yet"})
    return checks
