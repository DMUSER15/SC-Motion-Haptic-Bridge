"""wiz_core.py - the setup program's logic, without any window code (setup/wizard).

The setup program (SC-Motion-Setup.exe on Windows, SC-Motion-Setup on Linux) is built from
sc_motion_setup.py with PyInstaller, so it starts without Python. The motion bridge itself
still runs on Python, so this module finds (or offers to install) Python, gets the program
files (a fresh download, or an update of the folder you already have), and then runs the
repository's own installer, verifier and update code with that Python:

  setup/windows/sc_install_win.py  /  setup/linux/sc_motion_install.py   plan / apply
  sc_verify_win.py  /  setup/linux/sc_motion_verify.py                    verify
  setup/wizard/wiz_runner.py (shipped inside the setup program)          update, logs, live checks

Those programs print their normal text plus one "@@SCM {json}" line per check, step or result
when SCM_EVENTS=1 (setup/common/scm_common.py event()). parse_event() reads those lines.

Only the Python standard library is used here (urllib, zipfile, json), so the frozen program
stays small and this module can be unit-tested anywhere (tests/test_wizard.py).

Environment (tests and special cases)
  SC_SETUP_REPO        owner/name on GitHub (default DMUSER15/SC-Motion-Haptic-Bridge)
  SC_SETUP_CHANNEL     "release" (default) or "branch:<name>" (e.g. branch:yawvr-testing)
  SC_SETUP_FOLDER      the program folder to use (default: the saved one, else
                       %USERPROFILE%\\SC-Motion-Haptic-Bridge / ~/SC-Motion-Haptic-Bridge)
  SC_SETUP_API, SC_SETUP_WEB   other base URLs (tests)
  SC_SETUP_PYTHON      the Python to use (skips the search)
"""
import datetime
import glob
import hashlib
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile

SETUP_VERSION = "1.0"
IS_WIN = os.name == "nt"
PLATFORM = "windows" if IS_WIN else "linux"
HOME = os.path.expanduser("~")
REPO_SLUG = os.environ.get("SC_SETUP_REPO", "DMUSER15/SC-Motion-Haptic-Bridge")
API = os.environ.get("SC_SETUP_API", "https://api.github.com").rstrip("/")
WEB = os.environ.get("SC_SETUP_WEB", "https://github.com").rstrip("/")
FOLDER_NAME = "SC-Motion-Haptic-Bridge"
UA = "SC-Motion-Setup/" + SETUP_VERSION
EVENT_PREFIX = "@@SCM "
MAX_ZIP = 200 * 1024 * 1024
PROTECTED = ("config/effects.json",)        # never replaced by a fresh copy (same rule as scm_update)
KEEP_DIRS = ("logs",)                        # carried over into a fresh copy
MIN_PY = (3, 9)
CREATE_NO_WINDOW = 0x08000000
HERE = os.path.dirname(os.path.abspath(__file__))


# ----------------------------------------------------------------------------- places
def appdata():
    return os.environ.get("APPDATA") or os.path.join(HOME, "AppData", "Roaming")


def config_path():
    """The installers' saved choices (they save the program folder as "repo")."""
    if IS_WIN:
        return os.environ.get("SC_SCM_CONFIG") or os.path.join(appdata(), "sc-motion", "config.json")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(HOME, ".config")
    return os.path.join(base, "sc-motion", "config.json")


def state_dir():
    """Where the setup program keeps its own logs and report folders."""
    if IS_WIN:
        base = os.environ.get("LOCALAPPDATA") or os.path.join(HOME, "AppData", "Local")
        return os.path.join(base, "sc-motion", "setup")
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(HOME, ".local", "state")
    return os.path.join(base, "sc-motion", "setup")


def errlog_dir():
    """scm_errlog's folder (the installers' and launchers' error logs)."""
    if os.environ.get("SC_MOTION_ERRLOG_DIR"):
        return os.environ["SC_MOTION_ERRLOG_DIR"]
    if IS_WIN:
        base = os.environ.get("LOCALAPPDATA") or os.path.join(HOME, "AppData", "Local")
        return os.path.join(base, "sc-motion", "logs")
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(HOME, ".local", "state")
    return os.path.join(base, "sc-motion", "logs")


def load_config():
    try:
        with open(config_path(), encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(values):
    """Merge values into the saved choices (the installers read the same file)."""
    cfg = load_config()
    cfg.update(values)
    p = config_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1)
        f.write("\n")
    os.replace(tmp, p)


def default_folder():
    return os.environ.get("SC_SETUP_FOLDER") or os.path.join(HOME, FOLDER_NAME)


# ----------------------------------------------------------------------------- versions / channel
def parse_version(text):
    """Same order as setup/common/scm_update.py parse_version (semantic versioning)."""
    m = re.match(r"^v?(\d+)\.(\d+)(?:\.(\d+))?(?:-([0-9A-Za-z.-]+))?(?:\+.*)?$", (text or "").strip())
    if not m:
        return None
    core = (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))
    pre = m.group(4)
    if not pre:
        return core + ((1,),)
    ids = tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in pre.split("."))
    return core + ((0,) + ids,)


def _bundled():
    try:
        with open(os.path.join(HERE, "wiz_channel.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def bundled_channel():
    """The channel built into this setup program (wiz_channel.json next to this file), else release."""
    v = _bundled().get("channel")
    return v if isinstance(v, str) and v else "release"


TESTING_TAG = re.compile(r"-alpha\.[a-z][a-z0-9]*\.\d+$")


def is_testing(tag):
    """A testing build's version (0.3.0-alpha.installer.4): never installed from the releases."""
    return bool(TESTING_TAG.search((tag or "").strip()))


def line_of(version):
    """(major, minor): the release line. Only X.Y.0 releases come with a setup program."""
    v = parse_version(version)
    return v[:2] if v else None


# What the setup program of a release installs on a fresh PC (user decision 2026-12-01):
#   "exact"  its own release (0.3.0's setup program installs 0.3.0; Motion Bridge Control then offers 0.3.1)
#   "line"   the newest release of its own line (0.3.0's setup program installs 0.3.2 directly)
INSTALLS = "exact"


def setup_release():
    """The release this setup program was built for (tag, e.g. "v0.3.0"), or None: a build from a branch,
    a testing build, or a program run from a folder (tests): those install the newest release."""
    v = _bundled().get("version")
    if isinstance(v, str) and parse_version(v) is not None and not is_testing(v) and bundled_channel() == "release":
        return v if v.startswith("v") else "v" + v
    return None


def channel_for(version, saved=None):
    """Which line an install follows: an explicit environment choice wins, then the saved one,
    then the version name (a testing-line version such as 0.2.3-alpha.yawvr.2 follows its
    testing branch), then the channel built into this setup program."""
    env = os.environ.get("SC_SETUP_CHANNEL")
    if env:
        return env
    if saved:
        return saved
    m = re.search(r"-alpha\.([a-z][a-z0-9]*)\.\d+$", version or "")
    if m:
        return "branch:%s-testing" % m.group(1)
    return bundled_channel()


def channel_title(ch):
    return "releases" if ch == "release" else "testing line (%s)" % ch.split(":", 1)[1]


# ----------------------------------------------------------------------------- network
def ssl_context(kind="best"):
    """Windows, kind "best": truststore (bundled), which checks certificates through Windows
    itself. Needed on a fresh Windows: Python's own reading of the store sees only the few roots
    Windows ships with (21 in a clean Windows 11 VM) and misses the ones Windows fetched later on
    demand (GitHub's USERTrust / DigiCert G2 roots, even after a browser visit) ->
    CERTIFICATE_VERIFY_FAILED. kind "bundle": the certifi list bundled with the program.
    Linux: the distribution's CA bundle, because a frozen program's own OpenSSL may not know where
    it is; certifi when there is none."""
    if IS_WIN:
        if kind == "best":
            try:
                import truststore
                return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            except Exception:  # noqa: BLE001  not bundled / too old Windows: Python's way
                return ssl.create_default_context()
        try:
            import certifi
            return ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            return ssl.create_default_context()
    for f in ("/etc/ssl/certs/ca-certificates.crt", "/etc/ssl/cert.pem", "/etc/pki/tls/certs/ca-bundle.crt"):
        if os.path.isfile(f):
            return ssl.create_default_context(cafile=f)
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def is_cert_failure(exc):
    """True for a certificate check failure (directly or wrapped in URLError)."""
    e = getattr(exc, "reason", exc)
    return isinstance(e, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(e)


def urlopen_checked(req, timeout):
    """urlopen with the certificate fallback (Windows): truststore -> bundled certifi.
    A failure that is not a certificate problem is raised at once."""
    url = req.full_url
    if not url.startswith("https:"):
        return urllib.request.urlopen(req, timeout=timeout)
    last = None
    for kind in ["best"] + (["bundle"] if IS_WIN else []):
        try:
            return urllib.request.urlopen(req, timeout=timeout, context=ssl_context(kind))
        except Exception as e:  # noqa: BLE001
            if not is_cert_failure(e):
                raise
            last = e
    raise last


def http_get(url, limit=8 << 20, timeout=30, progress=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urlopen_checked(req, timeout) as r:
        total = int(r.headers.get("Content-Length") or 0)
        buf = io.BytesIO()
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            buf.write(chunk)
            if buf.tell() > limit:
                raise ValueError("download larger than %d MB: %s" % (limit >> 20, url))
            if progress:
                progress(buf.tell(), total)
    return buf.getvalue()


def latest_release(slug=None, line=None):
    """(tag, release dict) of the newest non-draft release (pre-releases included; testing builds never),
    or of one line (major, minor); (None, None) when there is none."""
    data = json.loads(http_get("%s/repos/%s/releases?per_page=30" % (API, slug or REPO_SLUG)))
    best = None
    for r in data if isinstance(data, list) else []:
        if not isinstance(r, dict) or r.get("draft") or is_testing(r.get("tag_name")):
            continue
        v = parse_version(r.get("tag_name"))
        if v is None or (line is not None and v[:2] != tuple(line)):
            continue
        if best is None or v > best[0]:
            best = (v, r)
    return (best[1]["tag_name"], best[1]) if best else (None, None)


def release_to_install():
    """-> the tag a fresh install downloads from the releases (INSTALLS above)."""
    own = setup_release()
    if own and INSTALLS == "exact":
        return own
    tag, _rel = latest_release(line=line_of(own) if own else None)
    return tag


def line_advice(installed_version):
    """Setup program over an existing install that follows the releases. -> (kind, text):
    same: same release line (or no own release: a test or branch build) -> its update check decides;
    upgrade: the install is an older line -> this setup program's release replaces it (fresh copy);
    older_setup: the install is a newer line than this setup program -> note only."""
    own = setup_release()
    mine, theirs = line_of(installed_version), line_of(own)
    if not own or mine is None or theirs is None or mine == theirs:
        return "same", ""
    if mine < theirs:
        return "upgrade", ("Version %s is installed; this setup program installs %s, a new release line. Upgrade: "
                           "downloads %s into the same folder, keeps your effects settings and logs (the old folder "
                           "is kept as a backup), then runs the new install steps." % (installed_version, own, own))
    return "older_setup", ("This setup program (%s) is older than your install (%s). It can still check and repair "
                           "the install; for the newest setup program see the release page of %d.%d.0." % (
                               own, installed_version, mine[0], mine[1]))


def source_zip_url(channel, tag=None, slug=None):
    slug = slug or REPO_SLUG
    if channel.startswith("branch:"):
        return "%s/%s/archive/refs/heads/%s.zip" % (WEB, slug, urllib.parse.quote(channel.split(":", 1)[1]))
    return "%s/%s/archive/refs/tags/%s.zip" % (WEB, slug, urllib.parse.quote(tag))


# ----------------------------------------------------------------------------- program files
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def read_release(root):
    try:
        with open(os.path.join(root, "release.json"), encoding="utf-8") as f:
            m = json.load(f)
        return m if isinstance(m, dict) and isinstance(m.get("files"), dict) else None
    except (OSError, ValueError):
        return None


def looks_like_program(root):
    return bool(root) and os.path.isdir(os.path.join(root, "setup", "common")) and \
        os.path.isfile(os.path.join(root, "setup", "common", "scm_common.py"))


def describe_folder(root):
    """-> {"root", "kind", "version"}: kind git (a git clone), release (a downloaded release or
    branch zip: release.json, no .git), folder (program files without release.json), none."""
    if not looks_like_program(root):
        return {"root": root, "kind": "none", "version": None}
    m = read_release(root)
    git = os.path.isdir(os.path.join(root, ".git"))
    return {"root": root, "kind": "git" if git else ("release" if m else "folder"),
            "version": (m or {}).get("version")}


def engine_problem(root):
    """None when the program folder's installers can talk to this setup program (they print @@SCM events with
    SCM_EVENTS=1, setup/common/scm_common.py event()); else a plain sentence why not.
    S3 2026-12-05: a developer checkout on the YawVR parity line (b3a63f0) had no events; the Checks page only
    said "The installer gave no answer (exit 5)"."""
    p = os.path.join(root or "", "setup", "common", "scm_common.py")
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return "%s has no setup/common/scm_common.py" % redact(root)
    if "SCM_EVENTS" in text and "def emit_row" in text:
        return None
    return ("the installer in %s is from an older version or another branch: it cannot report its checks to this "
            "setup program" % redact(root))


def find_existing():
    """The program folder already on this PC, or None: the one the installer saved, else the
    default folder (or SC_SETUP_FOLDER)."""
    seen = []
    for p in (os.environ.get("SC_SETUP_FOLDER"), load_config().get("repo"), os.path.join(HOME, FOLDER_NAME)):
        if p and p not in seen:
            seen.append(p)
            d = describe_folder(p)
            if d["kind"] != "none":
                return d
    return None


def free_folder(base):
    """base, or base-2, base-3 ... when base exists and is not empty."""
    p, n = base, 1
    while os.path.exists(p) and (not os.path.isdir(p) or os.listdir(p)):
        n += 1
        p = "%s-%d" % (base, n)
    return p


def _safe_member(name):
    parts = name.replace("\\", "/").split("/")
    return not (name.startswith(("/", "\\")) or ":" in parts[0] or ".." in parts)


def extract_source(data, target, say=print):
    """Unpack a GitHub source zip (one top folder) into target (must not exist or be empty).
    Every file listed in its release.json must be there with the listed sha256; otherwise
    nothing is left behind. -> release.json dict."""
    if os.path.exists(target) and os.listdir(target):
        raise ValueError("%s is not empty" % target)
    parent = os.path.dirname(os.path.abspath(target))
    os.makedirs(parent, exist_ok=True)
    stage = tempfile.mkdtemp(prefix=".sc-motion-setup-", dir=parent)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = z.namelist()
            bad = [n for n in names if not _safe_member(n)]
            if bad:
                raise ValueError("unsafe path in the download: %s" % bad[0])
            tops = {n.split("/", 1)[0] for n in names if n.strip("/")}
            if len(tops) != 1:
                raise ValueError("unexpected download layout (%d top folders)" % len(tops))
            z.extractall(stage)
        top = os.path.join(stage, tops.pop())
        m = read_release(top)
        if m is None:
            raise ValueError("the download has no usable release.json")
        missing, differ = [], []
        for rel, meta in m["files"].items():
            p = os.path.join(top, *rel.split("/"))
            if not os.path.isfile(p):
                missing.append(rel)
            elif sha256_file(p) != meta.get("sha256"):
                differ.append(rel)
        if missing or differ:
            raise ValueError("the download does not match its release.json (%d missing, %d different: %s)"
                             % (len(missing), len(differ), ", ".join((missing + differ)[:3])))
        if not looks_like_program(top):
            raise ValueError("the download is not the motion bridge")
        if os.path.isdir(target):
            os.rmdir(target)
        os.replace(top, target)
        say("unpacked %s %s into %s (%d files checked)" % (m.get("name", FOLDER_NAME), m.get("version"), target,
                                                          len(m["files"])))
        return m
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def download_program(channel, target, say=print, progress=None):
    """Fresh download of the program files into target. -> release.json dict."""
    tag = None
    if channel == "release":
        tag = release_to_install()
        if not tag:
            raise ValueError("no release of %s is published yet" % REPO_SLUG)
        say("release to install: %s" % tag)
    url = source_zip_url(channel, tag)
    say("downloading %s" % url)
    data = http_get(url, limit=MAX_ZIP, timeout=120, progress=progress)
    return extract_source(data, target, say)


def fresh_copy(old_root, channel, say=print, progress=None):
    """Replace a downloaded program folder with a fresh download (the fallback when the folder's
    own update code cannot run). The old folder is renamed to <folder>.old-<time> (kept as the
    backup); your config/effects.json and logs/ are carried over. -> (release dict, backup folder)."""
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = "%s.old-%s" % (old_root.rstrip("\\/"), stamp)
    new = old_root.rstrip("\\/") + ".new-" + stamp
    m = download_program(channel, new, say, progress)
    if not os.path.exists(old_root):
        # VM 2026-12-07: the folder was gone by the time the button was pressed (an uninstall had just
        # removed it): nothing to keep, the download simply becomes the program folder
        os.replace(new, old_root)
        say("the old folder was already gone; installed into %s" % old_root)
        return m, None
    os.replace(old_root, backup)
    try:
        os.replace(new, old_root)
    except OSError:
        os.replace(backup, old_root)      # put the old folder back; nothing changed
        raise
    for rel in PROTECTED:
        src = os.path.join(backup, *rel.split("/"))
        if os.path.isfile(src):
            dst = os.path.join(old_root, *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            say("kept your %s" % rel)
    for d in KEEP_DIRS:
        src = os.path.join(backup, d)
        if os.path.isdir(src) and not os.path.exists(os.path.join(old_root, d)):
            shutil.copytree(src, os.path.join(old_root, d))
    say("old folder kept as %s" % backup)
    return m, backup


def motion_files_differ(old_release, new_release):
    """Files with role motion / simdef whose content differs (the platform-movement warning)."""
    out = []
    old = (old_release or {}).get("files", {})
    for p, meta in (new_release or {}).get("files", {}).items():
        if meta.get("role") in ("motion", "simdef") and old.get(p, {}).get("sha256") != meta.get("sha256"):
            out.append(p)
    return sorted(out)


# ----------------------------------------------------------------------------- Python
def python_version(argv):
    """Version tuple of the Python started by argv (a list), or None."""
    try:
        r = subprocess.run(list(argv) + ["-c", "import sys; print('%d.%d.%d' % sys.version_info[:3])"],
                           capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL, **hidden())
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", r.stdout.strip()) if r.returncode == 0 else None
    return tuple(int(x) for x in m.groups()) if m else None


def python_candidates():
    """Command lines that may start Python 3, best first. Never the Microsoft Store stub."""
    out = []
    env = os.environ.get("SC_SETUP_PYTHON")
    if env:
        return [[env]]
    if IS_WIN:
        la = os.environ.get("LOCALAPPDATA") or os.path.join(HOME, "AppData", "Local")
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        found = sorted(glob.glob(os.path.join(la, "Programs", "Python", "Python3*", "python.exe")) +
                       glob.glob(os.path.join(pf, "Python3*", "python.exe")),
                       key=lambda p: [int(x) for x in re.findall(r"\d+", os.path.basename(os.path.dirname(p)))] or [0],
                       reverse=True)
        out += [[p] for p in found]
        win = os.environ.get("SystemRoot", r"C:\Windows")
        for py in (shutil.which("py"), os.path.join(win, "py.exe")):
            if py and os.path.isfile(py):
                out.append([py, "-3"])
        p = shutil.which("python")
        if p and "windowsapps" not in p.lower():
            out.append([p])
    else:
        for name in ("python3", "python"):
            p = shutil.which(name)
            if p:
                out.append([p])
        out.append(["/usr/bin/python3"])
    uniq = []
    for c in out:
        if c not in uniq:
            uniq.append(c)
    return uniq


def find_python():
    """-> ([python.exe path], version) of the first Python >= 3.9, or (None, None). "py -3" is
    resolved to the real python.exe, so the control window can use pythonw.exe next to it."""
    for argv in python_candidates():
        v = python_version(argv)
        if v and v >= MIN_PY:
            return [python_exe(argv)], v
    return None, None


def python_exe(argv):
    """The python.exe path behind argv (py -3 resolves to a real file), for saved shortcuts."""
    try:
        r = subprocess.run(list(argv) + ["-c", "import sys; print(sys.executable)"], capture_output=True,
                           text=True, timeout=20, stdin=subprocess.DEVNULL, **hidden())
        p = r.stdout.strip().splitlines()[-1] if r.returncode == 0 and r.stdout.strip() else ""
        return p if p and os.path.isfile(p) else argv[0]
    except (OSError, subprocess.TimeoutExpired, IndexError):
        return argv[0]


# ----------------------------------------------------------------------------- is the pipeline in use
# Motion Bridge Control (and the terminal launcher) hold an OS lock on ~/lm_capture/launch/pipeline.lock
# for as long as they run (scripts/sc_start.py claim_pipeline, CW-1). Installing, updating or replacing the
# program files under a running window swaps its code under it (VM 2026-12-07: the setup program updated
# while the window was open), so the installers and the setup program refuse while the lock is held.
PIPELINE_LOCK_DIR = os.path.join(os.path.expanduser("~"), "lm_capture", "launch")
PIPELINE_PROGRAMS = {"sc-control": "Motion Bridge Control", "sc-control-dev": "Motion Bridge Control (developer mode)",
                     "sc_start": "the terminal launcher (sc_start.py)", "sc_start_win": "the terminal launcher (sc_start_win.py)"}


def pipeline_holder(lock_dir=None):
    """-> {"pid", "program", "name"} of the program that holds the pipeline lock (Motion Bridge Control or the
    terminal launcher), or None. Read-only: takes the lock for a moment only when nobody holds it."""
    d = lock_dir or PIPELINE_LOCK_DIR
    path = os.path.join(d, "pipeline.lock")
    if not os.path.isfile(path):
        return None
    try:
        fh = open(path, "a+b")
    except OSError:
        return None
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                held = True
            else:
                held = False
                fh.seek(0)
                try:
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
        else:
            import fcntl
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                held = True
            else:
                held = False
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    finally:
        fh.close()
    if not held:
        return None
    info = {}
    try:
        with open(os.path.join(d, "pipeline.owner.json"), encoding="utf-8") as f:
            info = json.load(f)
    except (OSError, ValueError):
        pass
    info = info if isinstance(info, dict) else {}
    prog = str(info.get("program") or "")
    return {"pid": info.get("pid"), "program": prog,
            "name": PIPELINE_PROGRAMS.get(prog, "Motion Bridge Control or the terminal launcher")}


def pipeline_holder_text(h):
    """Plain text for a refusal: which program to close, and why."""
    who = h["name"] + (" (pid %s)" % h["pid"] if h.get("pid") else "")
    return ("%s is open. Close it first (it stops motion), then try again: the install replaces the files "
            "it runs from." % who)


# ----------------------------------------------------------------------------- running things
def hidden():
    """subprocess keywords: no console window of its own on Windows."""
    return {"creationflags": CREATE_NO_WINDOW} if IS_WIN else {}


def engine_env(extra=None):
    env = dict(os.environ)
    env.update({"SCM_EVENTS": "1", "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8",
                "SC_MOTION_NO_POPUPS": "1", "DOTNET_CLI_TELEMETRY_OPTOUT": "1"})
    # a frozen program sets these for itself; the system Python must not inherit them
    for k in list(env):
        if k in ("PYTHONHOME", "PYTHONPATH", "_MEIPASS2", "QT_PLUGIN_PATH", "QML2_IMPORT_PATH") or k.startswith("_PYI"):
            env.pop(k, None)
    if getattr(sys, "frozen", False) and not IS_WIN:
        lp = env.get("LD_LIBRARY_PATH_ORIG")
        if lp is not None:
            env["LD_LIBRARY_PATH"] = lp
        else:
            env.pop("LD_LIBRARY_PATH", None)
    env.update(extra or {})
    return env


def parse_event(line):
    """dict for an "@@SCM {json}" line, else None."""
    line = line.rstrip("\r\n")
    i = line.find(EVENT_PREFIX)
    if i < 0:
        return None
    try:
        d = json.loads(line[i + len(EVENT_PREFIX):])
    except ValueError:
        return None
    return d if isinstance(d, dict) and "ev" in d else None


class Run:
    """One child program: its text lines go to on_line(text), its events to on_event(dict).
    wait() -> exit code. stop() ends it."""

    def __init__(self, argv, cwd=None, env=None, on_line=None, on_event=None, log=None):
        self.argv = list(argv)
        self.lines, self.events = [], []
        self.on_line, self.on_event, self.log = on_line, on_event, log
        if log:
            log.write("$ %s" % " ".join(quote(a) for a in self.argv))
        self.proc = subprocess.Popen(self.argv, cwd=cwd, env=env or engine_env(), stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                                     encoding="utf-8", errors="replace", bufsize=1, **hidden())
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self):
        for line in self.proc.stdout:
            ev = parse_event(line)
            if ev is not None:
                self.events.append(ev)
                if self.log:
                    self.log.write("  @ " + json.dumps(ev)[:2000])
                if self.on_event:
                    self.on_event(ev)
                continue
            text = line.rstrip("\r\n")
            self.lines.append(text)
            if self.log:
                self.log.write("  | " + text)
            if self.on_line:
                self.on_line(text)

    def wait(self, timeout=None):
        code = self.proc.wait(timeout=timeout)
        self.thread.join(5)
        try:
            self.proc.stdout.close()
        except OSError:
            pass
        if self.log:
            self.log.write("  exit %s" % code)
        return code

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()


def quote(a):
    return '"%s"' % a if (" " in a or not a) else a


def run_capture(argv, cwd=None, env=None, timeout=1800, log=None):
    """-> (code, text lines, events). Blocking."""
    r = Run(argv, cwd=cwd, env=env, log=log)
    try:
        code = r.wait(timeout)
    except subprocess.TimeoutExpired:
        r.stop()
        code = -1
        r.lines.append("(stopped after %d s)" % timeout)
    return code, r.lines, r.events


def installer_argv(python, root, cmd, choices):
    """plan / apply of the platform's installer with the choices made in the window."""
    if IS_WIN:
        argv = list(python) + [os.path.join(root, "setup", "windows", "sc_install_win.py"), cmd]
        for k, opt in (("rsi_launcher", "--rsi-launcher"), ("live_dir", "--live-dir"), ("simhub_dir", "--simhub-dir")):
            if choices.get(k):
                argv += [opt, choices[k]]
    else:
        argv = list(python) + [os.path.join(root, "setup", "linux", "sc_motion_install.py"), cmd]
        if choices.get("game_prefix"):
            argv += ["--game-prefix", choices["game_prefix"]]
    argv += ["--motion-hw", choices.get("motion_hw") or "none"]
    return argv


def install_dir():
    """Windows: the installed runtime copies (installer step 6)."""
    return os.environ.get("SC_SCM_INSTALL_DIR") or os.path.join(HOME, "sc-motion")


def verifier_argv(python, root):
    if IS_WIN:
        p = os.path.join(install_dir(), "sc_verify_win.py")
        if not os.path.isfile(p):
            p = os.path.join(root, "setup", "windows", "sc_verify_win.py")
        return list(python) + [p]
    return list(python) + [os.path.join(root, "setup", "linux", "sc_motion_verify.py")]


def find_7z():
    """7-Zip's command-line program or None (same search as scm_common.find_7z / sc_lmcert.find_7z)."""
    for n in ("7z", "7zz", "7za"):
        p = shutil.which(n)
        if p:
            return p
    if IS_WIN:
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), r"C:\Program Files"):
            p = os.path.join(base or "", "7-Zip", "7z.exe")
            if base and os.path.isfile(p):
                return p
    return None


def connector_fetch_argv(python, root):
    """sc_lmcert connector fetch for this install: Windows through the installed sc_cert_win.py (it sits
    next to sc_lmcert.py, step 6), Linux through the installer (it knows the chosen prefix)."""
    if IS_WIN:
        return list(python) + [os.path.join(install_dir(), "sc_cert_win.py"), "lmcert", "connector", "fetch"]
    return list(python) + [os.path.join(root, "setup", "linux", "sc_motion_install.py"), "connector-fetch"]


def is_connector_fail(check):
    """The verifier's "connector version" row says the game's D-BOX connector does not work with the bridge."""
    return check.get("area") == "dbox" and check.get("check") == "connector version" and check.get("status") == "FAIL"


def connector_fixes(python, root, have_7z=None):
    """Buttons for a failing connector on the Verify page: install 7-Zip when missing, then get the
    connector from D-BOX's own download. Without them the page had no way forward (VM, installer.5)."""
    if not python:              # no Python found yet (never on the Verify page): nothing to run
        return []
    if have_7z is None:
        have_7z = bool(find_7z())
    out = []
    if not have_7z:
        out.append({"action": "winget", "id": "7zip.7zip", "label": "Install 7-Zip"} if IS_WIN else
                   {"action": "pacman", "packages": ["7zip"], "label": "Install 7-Zip"})
    out.append({"action": "run", "argv": connector_fetch_argv(python, root), "label": "Get connector from D-BOX…",
                "explain": "Downloads D-BOX's own Motion Core 11.6.0 (504 MB) from d-box.com, checks that it is "
                           "exactly the file the bridge was tested with, takes its connector (1.0.0.20036) out "
                           "with 7-Zip and puts it in place; the current one is backed up first. Nothing of "
                           "D-BOX's is installed. Close Star Citizen first. This can take several minutes."
                           + ("" if have_7z else " Install 7-Zip first (the other button).")})
    return out


def fake_game_argv(python, root, *args):
    """tools/sc_fake_game.py of the program folder (0.3.0+): the connection test without the game.
    Without --motion it never reports a pilot seat, so nothing moves."""
    p = os.path.join(root, "tools", "sc_fake_game.py")
    return (list(python) + [p] + list(args)) if os.path.isfile(p) else None


def runner_path():
    """wiz_runner.py: next to this file (also inside the frozen program)."""
    return os.path.join(HERE, "wiz_runner.py")


def runner_argv(python, root, *args):
    return list(python) + [runner_path(), "--repo", root] + list(args)


# ----------------------------------------------------------------------------- fixes
WINGET = ["winget", "install", "-e", "--silent", "--accept-package-agreements", "--accept-source-agreements", "--id"]


# where to download by hand when winget itself is missing (Windows 10 without "App Installer")
WINGET_URLS = {"Python.Python.3.13": "https://www.python.org/downloads/windows/",
               "ShiningLight.OpenSSL.Light": "https://slproweb.com/products/Win32OpenSSL.html",
               "Microsoft.DotNet.SDK.8": "https://dotnet.microsoft.com/download/dotnet/8.0",
               "7zip.7zip": "https://www.7-zip.org/download.html"}


def winget_missing():
    return IS_WIN and not shutil.which("winget")


def fix_command(fix, python):
    """The command line a fix runs, or None when the window handles it (pick, url, doc, elevate,
    guide, close). pip / winget / pacman / run only."""
    a = fix.get("action")
    if a == "pip" and fix.get("packages"):
        return list(python) + ["-m", "pip", "install", "--user", "--disable-pip-version-check"] + list(fix["packages"])
    if a == "winget" and fix.get("id"):
        return WINGET + [fix["id"]]
    if a == "pacman" and fix.get("packages"):
        return ["pkexec", "pacman", "-S", "--needed", "--noconfirm"] + list(fix["packages"])
    if a == "run" and fix.get("argv"):
        return list(fix["argv"])
    return None


def fix_explain(fix):
    """One plain sentence: what pressing the fix button does."""
    a = fix.get("action")
    if a == "pip":
        return "Installs the Python modules %s for your Windows/Linux user with pip." % ", ".join(fix.get("packages", []))
    if a == "winget":
        return "Installs %s with winget (Windows' package manager). Its licence is accepted for you." % fix.get("id")
    if a == "pacman":
        return "Installs %s with pacman; your system asks for your password." % ", ".join(fix.get("packages", []))
    if a == "pick":
        return "Lets you choose the folder or file yourself."
    if a == "url":
        return "Opens the download page in your web browser."
    if a == "doc":
        return "Opens the instructions for this."
    if a == "close":
        return "Closes %s (asks first)." % ("SimHub" if fix.get("program") == "simhub" else fix.get("program"))
    if a == "elevate":
        return "Starts the setup again with administrator rights."
    if a == "guide":
        return "Opens a terminal with the guided install."
    if a == "run":
        return fix.get("explain") or "Runs: %s" % " ".join(quote(x) for x in fix.get("argv", []))
    return ""


def close_command(program):
    if program == "simhub":
        return ["taskkill", "/IM", "SimHubWPF.exe", "/T", "/F"] if IS_WIN else ["pkill", "-f", "SimHubWPF.exe"]
    return None


def python_install_command():
    """Windows: winget installs Python 3.13 for this user. Linux: pacman (python)."""
    if IS_WIN:
        return WINGET + ["Python.Python.3.13", "--scope", "user"]
    return ["pkexec", "pacman", "-S", "--needed", "--noconfirm", "python"]


def terminal_command(argv):
    """Linux: a terminal window running argv (for the interactive guides), or None."""
    for term, pre in (("cosmic-term", ["-e"]), ("konsole", ["-e"]), ("gnome-terminal", ["--"]),
                      ("kitty", []), ("alacritty", ["-e"]), ("foot", []), ("xfce4-terminal", ["-x"]),
                      ("xterm", ["-e"])):
        p = shutil.which(term)
        if p:
            return [p] + pre + list(argv)
    return None


def guide_argv(python, root, topic):
    return list(python) + [os.path.join(root, "setup", "linux", "sc_motion_guide.py"), topic]


# ----------------------------------------------------------------------------- plain language
DEP_TITLES = {
    "prereqs": "Helper programs (Python modules, OpenSSL)",
    "star-citizen": "Star Citizen",
    "dbox": "D-BOX HaptiSync Center",
    "simhub": "SimHub",
    "descriptor": "Motion data description (part of this program)",
    "dotnet-sdk": ".NET SDK (builds the SC Haptics plugin for SimHub)",
}
STEP_TITLES = {
    "dbox-folder": "Game connector folder",
    "dbox-config": "Game connector settings",
    "port-61666": "Network port 61666 free",
    "dbox-original": "Back up D-BOX's original certificate",
    "cert-pair": "Create your certificate",
    "files": "Copy the motion programs",
    "scripts": "Link the motion programs",
    "footprint": "Put your certificate where the game looks",
    "simdef": "SimHub game definition \"Star Citizen\"",
    "plugin": "SC Haptics plugin for SimHub",
    "effects": "Haptic effects settings",
    "shortcut": "Start menu entry \"Start StarCitizen - Motion Enabled\"",
    "menu": "App menu entries",
    "motion-hw": "Motion hardware (optional)",
    "control-window": "Start menu entry \"Motion Bridge Control\"",
    "uninstall": "Uninstall entry (Settings → Apps, Start menu)",
}
# Colours (user decision 2026-12-01): green = done / ready; amber = needs you (a fix button;
# blocks Next); blue = working now, or queued on the Install page; grey = optional note, never
# blocks; red = something broke -> the row gets a "Report a problem" button. Nothing red for
# things the user can fix, and nothing listed on a page that a later page will do.
STATE_WORDS = {"DONE": "ready", "TODO": "will be set up", "BLOCKED": "needs you", "INFO": "note",
               "NOTE": "note", "PASS": "ok", "WARN": "check this", "FAIL": "problem", "SKIP": "not run",
               "done": "done", "failed": "failed", "skipped": "not run", "running": "working...",
               "RUNNING": "working...", "off": ""}


def title_for(row):
    name = row.get("name", "")
    return DEP_TITLES.get(name) or STEP_TITLES.get(name) or name


def color_for(state):
    s = (state or "").upper()
    if s in ("DONE", "PASS"):
        return "green"
    if s in ("TODO", "RUNNING"):
        return "blue"
    if s in ("BLOCKED", "WARN"):
        return "amber"
    if s in ("FAIL", "FAILED"):
        return "red"
    return "off"          # INFO, NOTE, SKIP, SKIPPED, off: grey


def dbox_row(live):
    """(state, text) of the Connection test's "D-BOX programs" row from a wiz_runner "live" event.
    D-BOX HaptiSync Center's own programs normally run (the connector comes with them): a grey note.
    Amber only when they may be in the way: the capture server runs but nothing listens on port
    61666 (D-BOX's Motion Engine can hold that port). VM run 2026-12-01: amber for every PC with
    HaptiSync installed was a false alarm."""
    dbox = live.get("dbox") or []
    if not dbox:
        return "DONE", "none running"
    names = ", ".join(sorted({d.get("name") or "?" for d in dbox}))
    if live.get("capture") and not live.get("listening"):
        return "WARN", ("running: %s. The capture server runs but cannot listen on port 61666: D-BOX's Motion "
                        "Engine may hold it. Set the D-BOX Motion Engine service to Manual and stop it "
                        "(docs/INSTALL-WINDOWS.md, 'Port 61666'), then start motion again." % names)
    return "NOTE", ("running: %s. Normal with D-BOX HaptiSync Center installed. If the game does not connect, "
                    "close D-BOX's programs and start the game again." % names)


GAME_CHANNELS = ("LIVE", "PTU", "EPTU", "TECH-PREVIEW", "HOTFIX")


def location_needs_you(loc):
    """A location row the user must settle before the install (amber). The game build never does:
    it is only used for checks."""
    return loc.get("kind") != "live_dir" and not loc.get("path")


def game_build_text(loc):
    """Plain text for the Star Citizen game build row (any channel; a note, never required)."""
    path = loc.get("path")
    if path:
        ch = os.path.basename(os.path.normpath(path)).upper()
        others = [os.path.basename(os.path.normpath(c["path"])).upper() for c in loc.get("candidates") or []
                  if os.path.normcase(c["path"]) != os.path.normcase(path)]
        return "%s: %s%s" % (ch, path, ("  (also %s)" % ", ".join(others)) if others else "")
    return ("No Star Citizen build found yet (%s). Not needed for the setup: install one in the RSI Launcher "
            "before you play." % ", ".join(GAME_CHANNELS))


def step_needs_you(row):
    """An install step the user must settle before the install (e.g. "SimHub is running": it has a
    fix button). A step that only waits for an earlier step of the install (no fix) is the Install
    page's business and is not listed on Checks."""
    return row.get("group") == "step" and row.get("state") == "BLOCKED" and bool(row.get("fixes"))


def checks_ready(events):
    """Checks page -> Install allowed: every dependency ready, no install step waiting for the user
    (e.g. SimHub open), every required location known."""
    rows = [e for e in events if e.get("ev") == "row"]
    deps = [e for e in rows if e.get("group") == "dep"]
    if not deps or any(e.get("state") != "DONE" for e in deps):
        return False
    if any(step_needs_you(e) for e in rows):
        return False
    return not any(location_needs_you(e) for e in events if e.get("ev") == "location")


def apply_state(result):
    """Installer apply result word -> row state."""
    return {"running": "RUNNING", "done": "DONE", "failed": "FAIL", "skipped": "SKIP"}.get(result, result)


def install_row_state(row, applied):
    """(state, detail, output, fixes) of one install step after apply: row = the plan's final row for
    the step, applied = its apply event (or None when it did not run now).
      failed while running   -> FAIL (red: something broke; Report a problem)
      not run (a step it needs failed) -> SKIP (grey; the failed step is the red one)
      waits for the user     -> BLOCKED (amber, with its fix buttons)
      left TODO after apply  -> FAIL (it should have run)
      done / not chosen      -> DONE / INFO"""
    if applied and applied.get("result") == "failed":
        return "FAIL", applied.get("detail", ""), applied.get("output"), applied.get("fixes") or []
    if applied and applied.get("result") == "skipped":
        return "SKIP", applied.get("detail", "") or "not run: a step it needs did not work", None, []
    st = row.get("state")
    if st == "BLOCKED":
        return "BLOCKED", row.get("detail", ""), None, row.get("fixes") or []
    if st == "TODO":
        return "FAIL", "still not done after the install: %s" % row.get("detail", ""), None, row.get("fixes") or []
    return st, row.get("detail", ""), None, []


# ----------------------------------------------------------------------------- log and report
class SessionLog:
    """The setup program's own log (one file per run, the newest 10 kept)."""

    def __init__(self, folder=None):
        self.folder = folder or state_dir()
        os.makedirs(self.folder, exist_ok=True)
        self.path = os.path.join(self.folder, "setup_%s.log" % datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S"))
        self._lock = threading.Lock()
        self.write("SC Motion setup %s on %s (%s), Python %s, frozen %s" % (
            SETUP_VERSION, PLATFORM, sys.platform, sys.version.split()[0], bool(getattr(sys, "frozen", False))))
        old = sorted(glob.glob(os.path.join(self.folder, "setup_*.log")))
        for p in old[:-10]:
            try:
                os.remove(p)
            except OSError:
                pass

    def write(self, text):
        line = "%s %s\n" % (time.strftime("%H:%M:%S"), redact(text))
        with self._lock:
            try:
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(line)
            except OSError:
                pass


def redact(text):
    """Your home folder is written as ~ (it contains your user name), like scm_errlog does."""
    text = str(text)
    if HOME and len(HOME) > 3:
        text = text.replace(HOME, "~")
        if IS_WIN:
            text = re.sub(re.escape(HOME), "~", text, flags=re.I)
    return text


NEVER_COLLECT = (".crt", ".key", ".pem", ".pfx", ".p12", ".orig")


def build_report(folder, items, summary_text, extra_zips=()):
    """A report folder + zip for a bug report. items: [(name in the zip, source path)];
    extra_zips: zips (e.g. the control window's Collect logs zip) added as they are.
    Certificates / keys are never added. -> (zip path, [names in it])."""
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    os.makedirs(folder, exist_ok=True)
    zpath = os.path.join(folder, "sc-motion-setup-report_%s.zip" % stamp)
    names = []
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("summary.txt", redact(summary_text))
        names.append("summary.txt")
        z.writestr("README.txt", REPORT_README)
        names.append("README.txt")
        for name, src in items:
            if not src or not os.path.isfile(src) or src.lower().endswith(NEVER_COLLECT):
                continue
            try:
                with open(src, "rb") as f:
                    data = f.read()[-10_000_000:]
            except OSError:
                continue
            try:
                data = redact(data.decode("utf-8")).encode("utf-8")
            except UnicodeDecodeError:
                pass
            z.writestr(name, data)
            names.append(name)
        for zp in extra_zips:
            if zp and os.path.isfile(zp):
                z.write(zp, "logs/" + os.path.basename(zp))
                names.append("logs/" + os.path.basename(zp))
    reports = sorted(glob.glob(os.path.join(folder, "sc-motion-setup-report_*.zip")))
    for p in reports[:-10]:
        try:
            os.remove(p)
        except OSError:
            pass
    return zpath, names


REPORT_README = (
    "SC Motion setup report\n\n"
    "summary.txt    what the setup program found and did (versions, choices, every failed step)\n"
    "setup/         the setup program's own log\n"
    "errors/        error logs of the installer, verifier and launchers\n"
    "verify/        the newest verifier report\n"
    "logs/          Motion Bridge Control's Collect logs zip (bridge, capture server, SimHub, game logs)\n\n"
    "Before you share: these files can contain your Star Citizen handle (Game.log) and your PC's name.\n"
    "Your home folder is written as ~. Certificates and keys are never collected.\n")


ISSUE_FORM = "bug.yml"


def issue_url(title, fields, slug=None):
    """A new GitHub issue with the bug form's fields filled in (.github/ISSUE_TEMPLATE/bug.yml;
    GitHub fills a form field from the query parameter of the same id). Kept under ~6000
    characters so every browser opens it."""
    q = {"template": ISSUE_FORM, "title": title[:120], "labels": "bug"}
    for k, v in fields.items():
        q[k] = str(v)
    url = "%s/%s/issues/new?%s" % (WEB, slug or REPO_SLUG, urllib.parse.urlencode(q))
    while len(url) > 6000 and "what_happened" in q:
        q["what_happened"] = q["what_happened"][: max(0, len(q["what_happened"]) - 500)] + "\n(shortened; see the zip)"
        url = "%s/%s/issues/new?%s" % (WEB, slug or REPO_SLUG, urllib.parse.urlencode(q))
    return url


def open_url(url):
    import webbrowser
    try:
        if not IS_WIN and shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, start_new_session=True, env=engine_env())
            return True
        return webbrowser.open(url)
    except Exception:  # noqa: BLE001
        return False


def reveal(path):
    """Show the file in Explorer / the file manager (selected on Windows), so it can be dragged
    onto the GitHub issue."""
    try:
        if IS_WIN:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            return True
        folder = path if os.path.isdir(path) else os.path.dirname(path)
        if shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", folder], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, start_new_session=True, env=engine_env())
            return True
    except OSError:
        pass
    return False


def open_path(path):
    try:
        if IS_WIN:
            os.startfile(path)  # noqa: S606
            return True
        if shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, start_new_session=True, env=engine_env())
            return True
    except OSError:
        pass
    return False


# ----------------------------------------------------------------------------- Windows rights
def is_admin():
    if not IS_WIN:
        return os.geteuid() == 0 if hasattr(os, "geteuid") else False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


def relaunch_as_admin():
    """Windows: start this program again elevated (UAC prompt). -> True if started."""
    if not IS_WIN:
        return False
    import ctypes
    exe = sys.executable
    params = " ".join(quote(a) for a in sys.argv[1:]) if getattr(sys, "frozen", False) else \
        " ".join(quote(a) for a in sys.argv)
    try:
        return int(ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)) > 32
    except Exception:  # noqa: BLE001
        return False


def start_detached(argv, cwd=None):
    try:
        if IS_WIN:
            subprocess.Popen(argv, cwd=cwd, creationflags=0x00000008 | 0x00000200, env=engine_env())  # DETACHED|NEW_GROUP
        else:
            subprocess.Popen(argv, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, start_new_session=True, env=engine_env())
        return True
    except OSError:
        return False


def uninstaller_argv(python):
    """Windows: the installed uninstaller (installer step 6 copies it; 0.3.0+), or None."""
    p = os.path.join(install_dir(), "sc_uninstall_win.py")
    if not (IS_WIN and python and os.path.isfile(p)):
        return None
    py = list(python)
    if py[0].lower().endswith("pythonw.exe"):
        py[0] = py[0][:-len("pythonw.exe")] + "python.exe"
    return py + [p]


def start_console(argv, cwd=None):
    """Windows: start argv in a console window of its own (the uninstaller asks its questions there)."""
    try:
        subprocess.Popen(argv, cwd=cwd or HOME, creationflags=0x00000010, env=engine_env())  # CREATE_NEW_CONSOLE
        return True
    except OSError:
        return False


def control_window_argv(python, root):
    """The control window (needs PySide6 in the system Python; the installer's last step adds it)."""
    py = list(python)
    if IS_WIN and py and py[0].lower().endswith("python.exe"):
        pw = py[0][:-len("python.exe")] + "pythonw.exe"
        if os.path.isfile(pw):
            py = [pw] + py[1:]
    return py + [os.path.join(root, "gui", "sc_control.py")]
