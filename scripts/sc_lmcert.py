#!/usr/bin/env python3
"""sc_lmcert.py - long-lived certificate for SC_Motion_Server.py and the minimal
footprint in the Star Citizen prefix. Companion of sc_certswap.py (imported
unchanged; must sit next to this file in ~).

  python3 ~/sc_lmcert.py status             read-only report
  python3 ~/sc_lmcert.py check              read-only pre-flight (exit 0 PASS, 9 WARN, 10 FAIL)
  python3 ~/sc_lmcert.py new [copy-subject] stage a new key + cert in ~/lm_certs/new_<time>/
  python3 ~/sc_lmcert.py activate           use the newest staged pair (backs up the current one)
  python3 ~/sc_lmcert.py rollback           undo the last activate
  python3 ~/sc_lmcert.py selftest           TLS check of the running SC_Motion_Server.py against
                                            the certificate the game trusts
  python3 ~/sc_lmcert.py footprint minimal  custom cert only in the StarCitizen folder copy,
                                            D-BOX original in every other copy (no longer
                                            enough since 2026-10-21, see below)
  python3 ~/sc_lmcert.py footprint all      custom cert in every copy (the working layout)
  python3 ~/sc_lmcert.py repair             after a game or D-BOX update: restores missing
                                            connector files from the vault, creates a missing
                                            livemotion.crt copy (its folder exists), then
                                            footprint all; saves the vault if there is none
  python3 ~/sc_lmcert.py connector            read-only: version of the connector program the game
                                            loads (LiveMotion/StarCitizen/dbxLive64.dll); exit 0
                                            PASS, 9 WARN, 10 FAIL
  python3 ~/sc_lmcert.py connector install [FILE]
                                            put a working connector (2.0.0.20040 or 1.0.0.20036) in
                                            place: FILE, or the working copy saved on this PC; backup first
  python3 ~/sc_lmcert.py connector fetch [ZIP]
                                            for a PC without a working connector (1.7): download D-BOX's
                                            own Motion Core 11.6.0 (504 MB, d-box.com), check its SHA-256,
                                            take its connector 1.0.0.20036 out with 7-Zip (needed), then
                                            connector install. ZIP = that file if you downloaded it already
  python3 ~/sc_lmcert.py vault status|save|restore
                                            the vault: a copy of D-BOX's two connector folders
                                            (LiveMotionConnector, StarCitizen) kept outside the
                                            prefix, so a reinstall or update that removed them
                                            can be repaired (restore only creates missing files)

new: 3650 days, same key type/size as the current ~/lm.crt, subject CN=LiveMotionComm,
     SAN DNS:LiveMotionComm, basicConstraints critical CA:TRUE (same extension shape as
     the working certificate). "copy-subject" keeps the current certificate's subject.
activate: refuses while StarCitizen.exe or SC_Motion_Server.py runs; checks the staged pair
     (key matches cert, name, self-signature, >= 365 days); copies the current pair to
     ~/lm_certs/prev_<time>/ (key mode 600) with a manifest of the prefix copies; puts the
     new cert into every prefix copy that holds the current custom cert; then replaces
     ~/lm.crt and ~/lm.key. D-BOX original copies stay as they are.
rollback: newest ~/lm_certs/prev_*: reverses the above; that folder is renamed done_*.
selftest: needs SC_Motion_Server.py listening on 127.0.0.1:61666. Read-only, no game needed.
check: ~/lm.crt valid >= 30 days (else WARN), key matches, and every copy the connector may
     read == ~/lm.crt: LiveMotion/StarCitizen and LiveMotion/LiveMotionConnector. Until
     2026-10-18 the connector read the StarCitizen copy; on 2026-10-21 it read the
     LiveMotionConnector copy (Observed, probably after a game patch), so both are checked.
Private keys: generated and compared on this machine only; never printed or copied
anywhere except ~/lm.key and ~/lm_certs/*/lm.key (mode 600).
repair (1.3): never overwrites a D-BOX file other than livemotion.crt; refuses while
     StarCitizen.exe runs; prints one line per copy the connector may read (custom /
     D-BOX original / missing / folder missing) and a record of created files in
     ~/sc_certswap_backup/<time>_repair_restore/manifest.json.
D-BOX original (1.4): repair, footprint all and vault save no longer need ~/livemotion.crt.orig.
     Newer HaptiSync installs ship no livemotion.crt at all (Windows tester, 2026-11-30), so
     there is no original to keep; repair then creates every copy from ~/lm.crt. When a copy in
     the prefix still is D-BOX's original and ~/livemotion.crt.orig is missing, repair /
     footprint / vault save first save it there (only then can you go back to D-BOX's Motion
     Engine). footprint minimal and sc_certswap.py original still need it.
vault: ~/.local/share/sc-motion/connector (Windows %LOCALAPPDATA%\\sc-motion\\connector;
     env SC_LMCERT_VAULT). save is read-only in the prefix and needs the connector DLL (not
     0 bytes) and LiveMotionConnector.config; every livemotion.crt is stored as D-BOX's
     original, or left out when no original is saved (repair rebuilds those copies from
     ~/lm.crt). An older vault is kept as connector.prev_<time>. Never in git.
connector (1.5): the game loads LiveMotion/StarCitizen/dbxLive64.dll. Version 2.0.0.20040 works with
     the bridge (Linux prefix, Windows tester 2026-12-02). 1.1.11420 (left by an old D-BOX game pack)
     never connected on a Windows PC: FAIL. 3.0.0.20045 (HaptiSync's LiveMotionConnector copy,
     2026-10): the game never connected with it on a Windows PC nor on the Linux rig where 2.0.0.20040
     works (same prefix, only the DLL swapped, 2026-12-02; no TCP connection, no connector log): FAIL
     (1.6). A version that cannot be read: WARN. repair replaces a
     FAIL version with the working copy saved on this PC (vault folder connector-good, saved by
     repair / vault save / connector install whenever the game's copy is 2.x), backup first; it also
     creates missing connector log settings (dbxLive64.dll.log.config, LiveMotionConnector.log.config)
     so the connector writes LiveMotionConnector.log next to the game. Never overwrites them.
connector 1.0.0.20036 (1.7): the connector inside D-BOX's still-public Motion Core 11.6.0 makes one gRPC
     call per request instead of 2.0's stream; SC_Motion_Server.py serves both since 2026-12-03 and the
     Linux rig had full telemetry with it (2026-12-02). PASS by its build number; every other 1.x and
     every 3.x stay FAIL. The bridge never ships D-BOX's files: connector fetch downloads D-BOX's own
     installer on your PC and checks the zip (sha256 007d66e9...) and the DLL (d47ca101...).
Exit codes: 0 ok, 1 usage, 2 game running, 3 bad/missing input, 4 no copies,
5 unknown copy content, 6 verify failed, 7 capture server running, 8 selftest FAIL,
9 check WARN, 10 check FAIL, 11 no permission to write (Windows: needs an administrator
PowerShell).
Test overrides: SC_LMCERT_HOME (folder holding lm.crt/lm.key/lm_certs), SC_LMCERT_PORT,
SC_LMCERT_VAULT, SC_LMCERT_MC_URL / SC_LMCERT_MC_SHA / SC_LMCERT_MC_DLL_SHA (connector fetch), plus the
SC_CERT_* overrides of sc_certswap.py.
"""
import json, os, re, shutil, socket, ssl, struct, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sc_certswap as cs  # noqa: E402  (unchanged companion)

VERSION = "1.8"
HOME = os.environ.get("SC_LMCERT_HOME", os.path.expanduser("~"))
CRT = os.path.join(HOME, "lm.crt")
KEY = os.path.join(HOME, "lm.key")
CERTS = os.path.join(HOME, "lm_certs")
NAME = "LiveMotionComm"
PORT = int(os.environ.get("SC_LMCERT_PORT", "61666"))
READ_REL = "ProgramData/D-BOX/Gaming/LiveMotion/StarCitizen/livemotion.crt"
CONNECTOR_REL = "ProgramData/D-BOX/Gaming/LiveMotion/LiveMotionConnector/livemotion.crt"
READ_RELS = (READ_REL, CONNECTOR_REL)  # copies the connector may read (see check above)
CONNECTOR_DIRS = ("ProgramData/D-BOX/Gaming/LiveMotion/LiveMotionConnector",
                  "ProgramData/D-BOX/Gaming/LiveMotion/StarCitizen")
DAYS = 3650
TOOL_CMD = os.environ.get("SC_LMCERT_CMD") or (
    "py -3 sc_cert_win.py lmcert" if os.name == "nt" else "python3 ~/sc_lmcert.py")
cs.CUSTOM = CRT  # keep both scripts on the same custom certificate


def _vault_default():
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "sc-motion", "connector")


VAULT = os.environ.get("SC_LMCERT_VAULT") or _vault_default()
VAULT_MANIFEST = "manifest.json"


def ossl(*args, inp=None):
    r = subprocess.run(["openssl"] + list(args), capture_output=True, text=True,
                       input=inp, timeout=60)
    return r.returncode, r.stdout, r.stderr


def read_path():
    return os.path.join(cs.DRIVE_C, READ_REL)


def read_paths():
    return [os.path.join(cs.DRIVE_C, r) for r in READ_RELS]


def cert_info(path):
    """subject, enddate, days left, key spec, has SAN name, is CA."""
    info = {"path": path}
    rc, out, err = ossl("x509", "-in", path, "-noout", "-subject", "-enddate",
                        "-nameopt", "RFC2253")
    if rc:
        info["error"] = err.strip()
        return info
    for line in out.splitlines():
        if line.startswith("subject="):
            info["subject"] = line[8:].strip()
        if line.startswith("notAfter="):
            info["notAfter"] = line[9:].strip()
    t = ssl.cert_time_to_seconds(info["notAfter"])
    info["days"] = int((t - time.time()) // 86400)
    rc, txt, _ = ossl("x509", "-in", path, "-noout", "-text")
    if "rsaEncryption" in txt:
        bits = ""
        for line in txt.splitlines():
            if "Public-Key: (" in line:
                bits = line.split("(")[1].split()[0]
        info["keyspec"] = ("rsa", bits or "2048")
    elif "id-ecPublicKey" in txt:
        curve = "prime256v1"
        for line in txt.splitlines():
            if "ASN1 OID:" in line:
                curve = line.split(":", 1)[1].strip()
        info["keyspec"] = ("ec", curve)
    else:
        info["keyspec"] = None
    _, ch, _ = ossl("x509", "-in", path, "-noout", "-checkhost", NAME)
    info["name_ok"] = "does match" in ch and "NOT" not in ch
    info["ca"] = "CA:TRUE" in txt
    return info


def key_matches(crt, key):
    rc1, a, _ = ossl("x509", "-in", crt, "-noout", "-pubkey")
    rc2, b, _ = ossl("pkey", "-in", key, "-pubout")
    return rc1 == 0 and rc2 == 0 and a.strip() == b.strip() and a.strip() != ""


def self_verify(crt):
    rc, out, _ = ossl("verify", "-CAfile", crt, crt)
    return rc == 0 and out.strip().endswith("OK")


def newest(prefix):
    if not os.path.isdir(CERTS):
        return None
    ds = sorted(d for d in os.listdir(CERTS) if d.startswith(prefix)
                and os.path.isdir(os.path.join(CERTS, d)))
    return os.path.join(CERTS, ds[-1]) if ds else None


def unique_dir(base):
    d, n = base, 1
    while os.path.exists(d):
        n += 1
        d = "%s_%d" % (base, n)
    os.makedirs(d)
    return d


def put(src, dst, mode=None):
    """atomic copy src -> dst in dst's folder; returns True if sha matches after."""
    tmp = os.path.join(os.path.dirname(dst), "." + os.path.basename(dst) + ".sc_tmp")
    shutil.copyfile(src, tmp)
    if mode is not None:
        os.chmod(tmp, mode)
    else:
        try:
            shutil.copymode(dst, tmp)
        except OSError:
            pass
    os.replace(tmp, dst)
    return cs.sha(dst) == cs.sha(src)


def busy():
    g = cs.game_pids()
    if g:
        print("REFUSED: StarCitizen.exe is running (pids %s). Quit the game first." % ",".join(g))
        return 2
    if cs.server_running():
        print("REFUSED: the capture server (SC_Motion_Server.py) is running. Stop it first (python3 ~/sc_start.py stop, or Ctrl+C).")
        return 7
    return 0


def prefix_states(custom_sha):
    copies = cs.find_copies()
    return [(p, cs.classify(cs.sha(p), custom_sha)) for p in copies]


def backup_prefix(tag):
    copies = cs.find_copies()
    bdir = unique_dir(os.path.join(cs.BACKUP, time.strftime("%Y%m%d_%H%M%S") + "_" + tag))
    man = []
    for i, p in enumerate(copies):
        shutil.copy2(p, os.path.join(bdir, "%d_livemotion.crt" % i))
        man.append({"index": i, "path": p, "sha256": cs.sha(p)})
    with open(os.path.join(bdir, "manifest.json"), "w") as f:
        json.dump({"tool": "sc_lmcert", "version": VERSION, "action": tag, "copies": man}, f, indent=1)
    return bdir


def read_states(custom_sha):
    """One entry per copy the connector may read: (path, state). state: 'custom', 'D-BOX original',
    'OTHER', 'missing' (its folder exists) or 'folder missing'."""
    out = []
    for p in read_paths():
        if os.path.isfile(p):
            out.append((p, cs.classify(cs.sha(p), custom_sha)))
        elif os.path.isdir(os.path.dirname(p)):
            out.append((p, "missing"))
        else:
            out.append((p, "folder missing"))
    return out


def short_state(s):
    return {"custom (~/lm.crt)": "custom"}.get(s, s)


NO_ORIGINAL = ("newer HaptiSync installs ship no livemotion.crt; not needed: motion uses ~/lm.crt; "
               "going back to D-BOX's own Motion Engine means reinstalling HaptiSync")


def original_ok():
    return os.path.isfile(cs.ORIG) and cs.sha(cs.ORIG) == cs.ORIG_SHA


def original_line():
    """One line for status: is D-BOX's original saved, still in the prefix, or nowhere."""
    if os.path.isfile(cs.ORIG):
        return ("saved (%s)" % cs.ORIG) if original_ok() else ("%s is NOT the known D-BOX original" % cs.ORIG)
    if any(cs.sha(p) == cs.ORIG_SHA for p in cs.find_copies()):
        return "in the prefix, not saved yet (repair saves it to %s)" % cs.ORIG
    return "none on this PC - " + NO_ORIGINAL


def capture_original():
    """Save D-BOX's original as ~/livemotion.crt.orig when it is missing there but a copy in the prefix
    still is the original (read-only in the prefix). -> message, or '' when nothing was saved."""
    if os.path.isfile(cs.ORIG):
        return ""
    for p in cs.find_copies():
        if cs.sha(p) != cs.ORIG_SHA:
            continue
        tmp = cs.ORIG + ".sc_tmp"
        shutil.copyfile(p, tmp)
        if cs.sha(tmp) == cs.ORIG_SHA:
            os.replace(tmp, cs.ORIG)
            return "D-BOX original saved: %s (from %s)" % (cs.ORIG, cs.rel(p))
        os.remove(tmp)
    return ""


# ---------------------------------------------------------------- connector version (1.5)
GAME_DLL_REL = CONNECTOR_DIRS[1] + "/dbxLive64.dll"
LMC_DLL_REL = CONNECTOR_DIRS[0] + "/dbxLive64.dll"
PROVEN_BUILD = 20040                 # 2.0.0.20040: works with the bridge
UNARY_BUILD = 20036                  # 1.0.0.20036 (Motion Core 11.6.0): works with SC_Motion_Server.py >= 2026-12-03
MOTIONCORE_URL = os.environ.get("SC_LMCERT_MC_URL") or "https://www.d-box.com/hubfs/motioncore_11_6_0_2145.zip"
MOTIONCORE_SHA256 = os.environ.get("SC_LMCERT_MC_SHA") or "007d66e9c184fc9f41378d475c147240b2bc1d88f0a76abd4492b5036d417510"
MOTIONCORE_DLL_SHA256 = (os.environ.get("SC_LMCERT_MC_DLL_SHA")
                         or "d47ca101269a77c47c3d5aeeb04bf6c34b82f4847da8192955f192678dd56957")
SEVENZIP_HINT = ("Linux: sudo pacman -S --needed 7zip (Debian/Ubuntu: sudo apt install 7zip); "
                 "Windows: winget install -e --id 7zip.7zip")
LOG_CONFIGS = ((CONNECTOR_DIRS[1], "dbxLive64.dll.log.config", "debug"),
               (CONNECTOR_DIRS[1], "LiveMotionConnector.log.config", "info"),
               (CONNECTOR_DIRS[0], "LiveMotionConnector.log.config", "info"))
LOG_CONFIG_XML = """<?xml version="1.0" encoding="UTF-8"?>
<settings>
    <thread_pool_size>16384</thread_pool_size>
    <thread_num>1</thread_num>
    <flush_interval_s>5</flush_interval_s>
    <log_level>%s</log_level>
    <format>[%%H:%%M:%%S %%z] %%v</format>
    <sinks>
        <sink>
            <id>1</id>
            <type>rotating_file</type>
            <multi_thread>yes</multi_thread>
            <file_name>LiveMotionConnector.log</file_name>
            <file_size_mb>5</file_size_mb>
            <file_num>3</file_num>
        </sink>
    </sinks>
    <loggers>
        <logger>
            <name>dbox</name>
            <type>async_logger</type>
            <sinks>
                <id>1</id>
            </sinks>
            <overflow_policy>block</overflow_policy>
        </logger>
    </loggers>
</settings>
"""
_FIXED_SIG = b"\xbd\x04\xef\xfe"           # VS_FIXEDFILEINFO.dwSignature (little endian)
_FILEVERSION_KEY = "FileVersion\0".encode("utf-16-le")


def good_store():
    """Folder with the working connector saved on this PC (next to the vault)."""
    return os.path.join(os.path.dirname(VAULT.rstrip("/\\")), "connector-good")


def dll_version(path):
    """Version of a Windows DLL from its version resource -> (text, (a, b, c, d) or None).
    text is the FileVersion string as Windows shows it (e.g. "2, 0, 0 20040, 0"), else the
    fixed version; (None, None) when the file is missing or has no version resource."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None, None
    fixed = None
    i = data.find(_FIXED_SIG)
    while i >= 0 and fixed is None:
        if i + 16 <= len(data):
            _sig, struc, ms, ls = struct.unpack_from("<IIII", data, i)
            if struc == 0x00010000:
                fixed = (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
        i = data.find(_FIXED_SIG, i + 4)
    text = None
    j = data.find(_FILEVERSION_KEY)
    if j >= 0:
        k = j + len(_FILEVERSION_KEY)
        while k < len(data) and data[k] == 0:          # padding to the value
            k += 1
        if (k - j) % 2:
            k -= 1
        end = k
        while end + 1 < len(data) and (data[end] or data[end + 1]) and end - k < 128:
            end += 2
        try:
            text = data[k:end].decode("utf-16-le").strip() or None
        except UnicodeDecodeError:
            text = None
    if text is None and fixed:
        text = "%d.%d.%d.%d" % fixed
    return text, fixed


def _version_numbers(text, fixed):
    if fixed:
        return list(fixed)
    return [int(x) for x in re.findall(r"\d+", text or "")]


def connector_verdict(path):
    """-> (level, version text, reason); level PASS | WARN | FAIL."""
    if not os.path.isfile(path):
        return "FAIL", None, "missing"
    if os.path.getsize(path) == 0:
        return "FAIL", None, "0 bytes (a link or placeholder, not the program)"
    text, fixed = dll_version(path)
    nums = _version_numbers(text, fixed)
    if not nums:
        return "WARN", text, "version not readable; 2.0.0.20040 is the version that works with the bridge"
    shown = text or ".".join(map(str, nums))
    major = nums[0]
    if major == 2:
        return "PASS", shown, ("works with the bridge" if PROVEN_BUILD in nums
                               else "2.x; 2.0.0.20040 is the tested version")
    if major == 1 and UNARY_BUILD in nums[1:]:
        return "PASS", shown, "D-BOX Motion Core 11.6.0's connector: works with the bridge (capture server 2026-12-03 or newer)"
    if major <= 1:
        return "FAIL", shown, ("an old D-BOX connector (left by an old D-BOX game pack): the game never connects "
                               "to the bridge with it; it needs 2.0.0.20040")
    return "FAIL", shown, ("HaptiSync's %d.x connector: the game never connects to the bridge with it (tested on "
                           "Windows and on Linux, also as HaptiSync's full set, 2026-12-02; it appears to accept only "
                           "D-BOX's own signed software as the receiver); it needs 2.0.0.20040" % major)


def game_dll():
    return os.path.join(cs.DRIVE_C, GAME_DLL_REL)


def good_copy():
    """A working connector on this PC -> path, or None: the saved copy, else HaptiSync's copy in
    LiveMotionConnector when that one is 2.x."""
    for p in (os.path.join(good_store(), "dbxLive64.dll"), os.path.join(cs.DRIVE_C, LMC_DLL_REL)):
        if connector_verdict(p)[0] == "PASS":
            return p
    return None


def save_good(src):
    """Keep a working connector (2.0.0.20040 / 1.0.0.20036) next to the vault (outside the game folders). -> message or ''."""
    if connector_verdict(src)[0] != "PASS":
        return ""
    d = good_store()
    dst = os.path.join(d, "dbxLive64.dll")
    if os.path.isfile(dst) and cs.sha(dst) == cs.sha(src):
        return ""
    os.makedirs(d, exist_ok=True)
    tmp = dst + ".sc_tmp"
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)
    text, _f = dll_version(dst)
    with open(os.path.join(d, "info.json"), "w") as f:
        json.dump({"tool": "sc_lmcert", "version": VERSION, "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
                   "dll_version": text, "sha256": cs.sha(dst), "from": src}, f, indent=1)
    return "working connector saved: %s (%s)" % (dst, text)


def log_config_states():
    """[(path, state)] for the connector's log settings; state: present | missing | folder missing."""
    out = []
    for d, name, _lvl in LOG_CONFIGS:
        folder = os.path.join(cs.DRIVE_C, d)
        p = os.path.join(folder, name)
        out.append((p, "present" if os.path.isfile(p) else ("missing" if os.path.isdir(folder) else "folder missing")))
    return out


def ensure_log_configs(record):
    """Create missing connector log settings (never overwrites). -> number created."""
    made = 0
    for d, name, lvl in LOG_CONFIGS:
        folder = os.path.join(cs.DRIVE_C, d)
        p = os.path.join(folder, name)
        if not os.path.isdir(folder) or os.path.lexists(p):
            continue
        tmp = os.path.join(folder, "." + name + ".sc_tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(LOG_CONFIG_XML % lvl)
        if os.path.lexists(p):
            os.remove(tmp)
            continue
        os.replace(tmp, p)
        record.append({"path": p, "from": "sc_lmcert log settings", "sha256": cs.sha(p)})
        made += 1
    return made


def replace_game_dll(src, tag):
    """Back up the game's dbxLive64.dll (if any), put src there. -> (ok, backup folder)."""
    dst = game_dll()
    bdir = unique_dir(os.path.join(cs.BACKUP, time.strftime("%Y%m%d_%H%M%S") + "_" + tag))
    old = None
    if os.path.isfile(dst):
        shutil.copy2(dst, os.path.join(bdir, "dbxLive64.dll"))
        old = {"path": dst, "sha256": cs.sha(dst), "version": dll_version(dst)[0]}
    with open(os.path.join(bdir, "manifest.json"), "w") as f:
        json.dump({"tool": "sc_lmcert", "version": VERSION, "action": tag, "replaced": old,
                   "new": {"from": src, "sha256": cs.sha(src), "version": dll_version(src)[0]}}, f, indent=1)
    ok = put(src, dst)
    return ok, bdir


def connector_lines():
    """Report lines for both connector copies + the saved working copy + log settings."""
    out = []
    for rel, role in ((GAME_DLL_REL, "the game loads this one"), (LMC_DLL_REL, "HaptiSync's copy")):
        p = os.path.join(cs.DRIVE_C, rel)
        if not os.path.exists(p):
            out.append("  %-40s missing (%s)" % (rel, role))
            continue
        lvl, ver, why = connector_verdict(p)
        out.append("  %-40s %s %s - %s (%s)" % (rel, lvl, ver or "?", why, role))
    g = good_copy()
    out.append("  working copy on this PC: %s" % (("%s (%s)" % (g, dll_version(g)[0])) if g else "none"))
    for p, st in log_config_states():
        out.append("  log settings %s: %s" % (cs.rel(p), st))
    return out


def connector_result():
    """-> (exit code, RESULT line) for the copy the game loads."""
    lvl, ver, why = connector_verdict(game_dll())
    if lvl == "PASS":
        return 0, "CONNECTOR PASS: StarCitizen dbxLive64.dll %s (%s)" % (ver, why)
    fix = (" Fix (game closed): %s repair" % TOOL_CMD) if (lvl == "FAIL" and good_copy()) else (
        " Fix (game closed): %s connector fetch (downloads D-BOX's Motion Core 11.6.0 and takes its "
        "connector; needs 7-Zip), or %s connector install FILE (a dbxLive64.dll 2.0.0.20040)" % (TOOL_CMD, TOOL_CMD))
    return (9 if lvl == "WARN" else 10), "CONNECTOR %s: StarCitizen dbxLive64.dll %s: %s.%s" % (
        lvl, ver or "", why, fix if lvl == "FAIL" or why.startswith("not tested") else "")


def cmd_connector():
    print("sc_lmcert %s connector (read-only)" % VERSION)
    for line in connector_lines():
        print(line)
    rc, line = connector_result()
    print(line)
    return rc


def cmd_connector_install(src):
    g = cs.game_pids()
    if g:
        print("REFUSED: StarCitizen.exe is running (pids %s). Quit the game first." % ",".join(g))
        return 2
    if src is None:
        src = good_copy()
        if not src:
            print("REFUSED: no working connector saved on this PC; give the file: connector install FILE")
            return 3
    src = os.path.abspath(os.path.expanduser(src))
    lvl, ver, why = connector_verdict(src)
    if lvl != "PASS":
        print("REFUSED: %s is %s (%s): %s. Only a working connector (2.0.0.20040 or 1.0.0.20036) is put in place."
              % (src, ver or "?", lvl, why))
        return 3
    if not os.path.isdir(os.path.dirname(game_dll())):
        print("REFUSED: %s does not exist (install D-BOX HaptiSync, or run repair first)." % os.path.dirname(game_dll()))
        return 4
    dst = game_dll()
    if os.path.isfile(dst) and cs.sha(dst) == cs.sha(src):
        print("  unchanged   %s is already %s" % (cs.rel(dst), ver))
    else:
        ok, bdir = replace_game_dll(src, "connector_install")
        print("  %s %s -> %s (backup %s)" % ("written    " if ok else "VERIFY FAIL", cs.rel(dst), ver, bdir))
        if not ok:
            return 6
    msg = save_good(dst)
    if msg:
        print("  " + msg)
    record = []
    n = ensure_log_configs(record)
    if n:
        print("  connector log settings created: %d" % n)
    print("RESULT: connector install - StarCitizen dbxLive64.dll %s" % ver)
    return 0


def connector_repair(record):
    """repair's connector part: replace a FAIL version with the saved working copy; create missing
    log settings. -> short text for the RESULT line ('' when nothing to say)."""
    p = game_dll()
    note = ""
    if os.path.isdir(os.path.dirname(p)):
        lvl, ver, why = connector_verdict(p)
        g = good_copy()
        if lvl == "FAIL" and g:
            ok, bdir = replace_game_dll(g, "repair_connector")
            nv = dll_version(p)[0]
            print("  connector: %s %s -> %s from %s (old one, if any, in %s)" % (
                "replaced" if ok else "VERIFY FAIL", ver or why, nv,
                "the saved working copy" if os.path.dirname(g) == good_store() else cs.rel(g), bdir))
            note = "connector %s" % nv if ok else "connector replace FAILED"
        elif lvl == "FAIL":
            print("  connector: StarCitizen dbxLive64.dll %s - %s; no working copy saved on this PC: "
                  "%s connector fetch (D-BOX's Motion Core 11.6.0 download, needs 7-Zip) or "
                  "%s connector install FILE (a dbxLive64.dll 2.0.0.20040)" % (ver or "", why, TOOL_CMD, TOOL_CMD))
            note = "connector %s (not working, see above)" % (ver or "missing")
        elif lvl == "WARN":
            print("  connector: StarCitizen dbxLive64.dll %s - %s" % (ver or "?", why))
            # VM test 2026-12-02: say plainly that repair left it (the user expected it to be replaced)
            print("  connector: KEPT as it is - repair replaces only a copy known not to work. %s" % (
                ("A working copy is saved on this PC: %s connector install \"%s\"" % (TOOL_CMD, g)) if g else
                ("No working copy is saved on this PC (the bridge never ships D-BOX's DLL). To use 2.0.0.20040: %s "
                 "connector install FILE, FILE = a dbxLive64.dll 2.0.0.20040 (e.g. from your Linux game prefix)"
                 % TOOL_CMD)))
            note = "connector %s kept" % (ver or "?")
        if connector_verdict(p)[0] == "PASS":
            msg = save_good(p)
            if msg:
                print("  " + msg)
        n = ensure_log_configs(record)
        if n:
            print("  connector log settings created: %d (the connector now writes LiveMotionConnector.log)" % n)
    return note


# ---------------------------------------------------------------- connector fetch (1.7)
def find_7z():
    """7-Zip's command-line program -> path or None (7z, 7zz, 7za; Windows: Program Files too)."""
    for n in ("7z", "7zz", "7za"):
        p = shutil.which(n)
        if p:
            return p
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), r"C:\Program Files"):
            p = os.path.join(base or "", "7-Zip", "7z.exe")
            if base and os.path.isfile(p):
                return p
    return None


def cache_dir():
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(HOME, "AppData", "Local")
        return os.path.join(base, "sc-motion", "cache")
    return os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(HOME, ".cache"), "sc-motion")


def download(url, dst, say=print):
    """url -> dst (via dst.part). Python first (with a User-Agent naming this tool); when Python cannot check
    the certificate (fresh Windows) or the server refuses it (HTTP 403, seen from d-box.com's file host in the
    VM 2026-12-03), the system's own downloader: PowerShell on Windows, curl elsewhere."""
    import urllib.error
    import urllib.request
    part = dst + ".part"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "sc_lmcert/%s (SC Motion Bridge connector fetch)" % VERSION})
        with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            got, step = 0, 0
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
                got += len(b)
                if total and got * 10 // total > step:
                    step = got * 10 // total
                    say("  download %d %% (%d of %d MB)" % (step * 10, got >> 20, total >> 20))
    except (ssl.SSLError, OSError) as e:
        refused = isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 429)
        cert = "CERTIFICATE" in str(e).upper() or isinstance(e, ssl.SSLError)
        if not (refused or cert):
            raise
        why = "the server refused Python's download (%s)" % e if refused else \
            "Python could not check the certificate (%s)" % e
        if os.name == "nt":
            say("  %s; downloading with PowerShell (takes a few minutes, no progress shown)" % why)
            r = subprocess.run(["powershell", "-NoProfile", "-Command",
                                "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -UseBasicParsing -Uri '%s' "
                                "-OutFile '%s'" % (url, part)], capture_output=True, text=True)
            if r.returncode:
                raise OSError("PowerShell download failed too: %s" % (r.stderr or r.stdout).strip()[-300:])
        else:
            curl = shutil.which("curl")
            if not curl:
                raise
            say("  %s; downloading with curl" % why)
            r = subprocess.run([curl, "-fL", "--retry", "2", "-o", part, url])
            if r.returncode:
                raise OSError("curl download failed too (exit %d)" % r.returncode)
    os.replace(part, dst)


def extract_connector(zip_path, seven, work):
    """Motion Core zip -> path of its dbxLive64.dll 1.0.0.20036 inside work, or (None, reason)."""
    def x(archive, out):
        r = subprocess.run([seven, "x", "-y", "-o" + out, archive], capture_output=True, text=True)
        return r.returncode == 0, (r.stderr or r.stdout).strip()[-300:]
    ok, err = x(zip_path, os.path.join(work, "zip"))
    if not ok:
        return None, "7-Zip could not open the zip: %s" % err
    setups = [os.path.join(d, f) for d, _s, fs in os.walk(os.path.join(work, "zip"))
              for f in fs if f.lower() == "setup.exe"]
    for i, se in enumerate(setups):
        ok, err = x(se, os.path.join(work, "setup%d" % i))
        if not ok:
            continue
        for d, _s, fs in os.walk(os.path.join(work, "setup%d" % i)):
            for f in fs:
                if f.lower() == "dbxlive64.dll":
                    p = os.path.join(d, f)
                    if cs.sha(p) == MOTIONCORE_DLL_SHA256:
                        return p, ""
    return None, "no dbxLive64.dll with the expected checksum inside (%d Setup.exe found)" % len(setups)


def cmd_connector_fetch(zip_path=None, keep=False):
    print("sc_lmcert %s connector fetch: D-BOX Motion Core 11.6.0 -> connector 1.0.0.20036" % VERSION)
    g = cs.game_pids()
    if g:
        print("REFUSED: StarCitizen.exe is running (pids %s). Quit the game first." % ",".join(g))
        return 2
    seven = find_7z()
    if not seven:
        print("REFUSED: 7-Zip is needed to take the connector out of D-BOX's installer. Install it: %s" % SEVENZIP_HINT)
        return 3
    downloaded = False
    if zip_path:
        zip_path = os.path.abspath(os.path.expanduser(zip_path))
        if not os.path.isfile(zip_path):
            print("REFUSED: %s not found" % zip_path)
            return 3
    else:
        os.makedirs(cache_dir(), exist_ok=True)
        zip_path = os.path.join(cache_dir(), os.path.basename(MOTIONCORE_URL))
        if not (os.path.isfile(zip_path) and cs.sha(zip_path) == MOTIONCORE_SHA256):
            print("  downloading %s (504 MB, from D-BOX) to %s" % (MOTIONCORE_URL, zip_path))
            try:
                download(MOTIONCORE_URL, zip_path)
            except Exception as e:  # noqa: BLE001
                print("FAILED: download did not work: %s. Download it in a browser from %s and run: %s connector "
                      "fetch FILE" % (e, MOTIONCORE_URL, TOOL_CMD))
                return 3
            downloaded = True
    sha = cs.sha(zip_path)
    if sha != MOTIONCORE_SHA256:
        print("REFUSED: %s has sha256 %s, expected %s: not the Motion Core 11.6.0 the bridge was tested with "
              "(D-BOX may have changed or removed it). Nothing installed." % (zip_path, sha, MOTIONCORE_SHA256))
        return 3
    print("  zip checksum OK (%s)" % sha[:16])
    import tempfile
    work = tempfile.mkdtemp(prefix="sc_motioncore_")
    try:
        dll, why = extract_connector(zip_path, seven, work)
        if not dll:
            print("FAILED: %s. Nothing installed." % why)
            return 3
        print("  connector found and checked: %s" % dll_version(dll)[0])
        rc = cmd_connector_install(dll)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if downloaded and not keep and rc == 0:
        try:
            os.remove(zip_path)
            print("  removed the downloaded zip (the connector is saved in %s)" % good_store())
        except OSError:
            pass
    return rc


# ---------------------------------------------------------------- vault
def _vault_skip(name):
    return name.startswith(".") or name.lower().endswith(".log")


def vault_manifest():
    try:
        with open(os.path.join(VAULT, VAULT_MANIFEST)) as f:
            m = json.load(f)
        return m if isinstance(m, dict) and isinstance(m.get("files"), list) else None
    except (OSError, ValueError):
        return None


def vault_problems():
    """-> list of problems; empty = the vault is complete and unchanged since it was saved."""
    m = vault_manifest()
    if m is None:
        return ["no vault at %s" % VAULT]
    probs = []
    for e in m["files"]:
        rel = e.get("rel", "") if isinstance(e, dict) else ""
        if not rel or rel.startswith(("/", "\\")) or ".." in rel.replace("\\", "/").split("/"):
            probs.append("bad entry %r" % (rel,))
            continue
        p = os.path.join(VAULT, rel)
        if not os.path.isfile(p):
            probs.append("missing in the vault: " + rel)
        elif cs.sha(p) != e.get("sha256"):
            probs.append("changed in the vault: " + rel)
    return probs


def connector_source_problems(drive_c):
    """Why the connector folders under drive_c cannot be saved (empty list = they can)."""
    lmc = os.path.join(drive_c, CONNECTOR_DIRS[0])
    probs = []
    if not os.path.isfile(os.path.join(lmc, "LiveMotionConnector.config")):
        probs.append("LiveMotionConnector/LiveMotionConnector.config missing")
    dlls = [os.path.join(drive_c, d, "dbxLive64.dll") for d in CONNECTOR_DIRS]
    good = [p for p in dlls if os.path.isfile(p) and os.path.getsize(p) > 0]
    if not good:
        probs.append("no usable dbxLive64.dll (missing or 0 bytes) in LiveMotionConnector or StarCitizen")
    return probs


def cmd_vault_status():
    print("sc_lmcert %s vault status (read-only)" % VERSION)
    print("  vault: %s" % VAULT)
    m = vault_manifest()
    if m is None:
        print("  no vault saved yet. Save one from a working prefix: python3 ~/sc_lmcert.py vault save")
        return 3
    print("  saved %s from %s, %d files" % (m.get("saved", "?"), m.get("source", "?"), len(m["files"])))
    probs = vault_problems()
    for p in probs:
        print("  PROBLEM: " + p)
    missing = [e["rel"] for e in m["files"] if not os.path.exists(os.path.join(cs.DRIVE_C, e["rel"]))]
    print("  files missing in the prefix now: %d%s" % (len(missing), (" (" + ", ".join(missing[:6]) + (", ..." if len(missing) > 6 else "") + ")") if missing else ""))
    print("RESULT: vault %s" % ("OK" if not probs else "DAMAGED (save it again from a working prefix)"))
    return 0 if not probs else 3


def cmd_vault_save(quiet=False):
    """Read-only in the prefix. -> exit code."""
    say = (lambda *_a: None) if quiet else print
    probs = connector_source_problems(cs.DRIVE_C)
    if probs:
        say("REFUSED: the connector in %s cannot be saved: %s" % (cs.DRIVE_C, "; ".join(probs)))
        return 3
    got = capture_original()
    if got:
        say(got)
    good = save_good(game_dll())
    if good:
        say(good)
    keep_crt = original_ok()      # 1.4: without a saved original the certificates are left out
    skipped = 0
    parent = os.path.dirname(VAULT.rstrip("/\\"))
    os.makedirs(parent, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    tmp = unique_dir(os.path.join(parent, ".connector.new_" + stamp))
    files = []
    try:
        for d in CONNECTOR_DIRS:
            src = os.path.join(cs.DRIVE_C, d)
            if not os.path.isdir(src):
                continue
            for root, dirs, names in os.walk(src):
                dirs[:] = [x for x in dirs if not x.startswith(".")]
                for n in sorted(names):
                    if _vault_skip(n):
                        continue
                    sp = os.path.join(root, n)
                    if os.path.islink(sp) or not os.path.isfile(sp):
                        continue
                    if n.lower() == "livemotion.crt" and not keep_crt:
                        skipped += 1
                        continue
                    rel = os.path.relpath(sp, cs.DRIVE_C).replace("\\", "/")
                    dp = os.path.join(tmp, rel)
                    os.makedirs(os.path.dirname(dp), exist_ok=True)
                    shutil.copyfile(cs.ORIG if n.lower() == "livemotion.crt" else sp, dp)
                    files.append({"rel": rel, "sha256": cs.sha(dp), "size": os.path.getsize(dp)})
        with open(os.path.join(tmp, VAULT_MANIFEST), "w") as f:
            json.dump({"tool": "sc_lmcert", "version": VERSION, "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
                       "source": "prefix" if os.name != "nt" else "Windows", "files": files}, f, indent=1)
        old = None
        if os.path.exists(VAULT):
            old = os.path.join(parent, "connector.prev_" + stamp)
            n = 1
            while os.path.exists(old):
                n += 1
                old = os.path.join(parent, "connector.prev_%s_%d" % (stamp, n))
            os.rename(VAULT, old)
        os.rename(tmp, VAULT)
    except OSError as e:
        shutil.rmtree(tmp, ignore_errors=True)
        say("FAILED: vault save: %s" % e)
        return 6
    say("vault saved: %s (%d files)%s" % (VAULT, len(files), ("; previous vault kept as " + old) if old else ""))
    if skipped:
        say("  livemotion.crt not stored (%d): no D-BOX original saved; repair rebuilds those copies from ~/lm.crt" % skipped)
    say("RESULT: vault saved")
    return 0


def vault_restore_missing(record):
    """Create the vault's files that are missing in the prefix (never overwrites). -> number created,
    or None when the vault is unusable. Appends created paths to record."""
    if vault_problems():
        return None
    made = 0
    for e in vault_manifest()["files"]:
        dst = os.path.join(cs.DRIVE_C, e["rel"])
        if os.path.lexists(dst):
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = os.path.join(os.path.dirname(dst), "." + os.path.basename(dst) + ".sc_tmp")
        shutil.copyfile(os.path.join(VAULT, e["rel"]), tmp)
        if os.path.lexists(dst):          # appeared meanwhile: never overwrite
            os.remove(tmp)
            continue
        os.replace(tmp, dst)
        record.append({"path": dst, "from": "vault", "sha256": cs.sha(dst)})
        made += 1
    return made


def write_record(tag, record):
    if not record:
        return None
    bdir = unique_dir(os.path.join(cs.BACKUP, time.strftime("%Y%m%d_%H%M%S") + "_" + tag))
    with open(os.path.join(bdir, "manifest.json"), "w") as f:
        json.dump({"tool": "sc_lmcert", "version": VERSION, "action": tag, "created": record}, f, indent=1)
    return bdir


def cmd_vault_restore():
    g = cs.game_pids()
    if g:
        print("REFUSED: StarCitizen.exe is running (pids %s). Quit the game first." % ",".join(g))
        return 2
    probs = vault_problems()
    if probs:
        print("REFUSED: vault not usable: %s" % "; ".join(probs))
        return 3
    record = []
    n = vault_restore_missing(record)
    rec = write_record("vault_restore", record)
    for r in record:
        print("  created     %s" % cs.rel(r["path"]))
    print("RESULT: vault restore - %d missing files created%s" % (n, ("; record in " + rec) if rec else " (nothing was missing)"))
    return 0


# ---------------------------------------------------------------- commands
def cmd_status():
    print("sc_lmcert %s status (read-only)" % VERSION)
    if not os.path.isfile(CRT):
        print("  %s: MISSING" % CRT)
    else:
        i = cert_info(CRT)
        if "error" in i:
            print("  %s: unreadable (%s)" % (CRT, i["error"]))
        else:
            print("  ~/lm.crt  subject: %s" % i["subject"])
            print("            notAfter: %s (%d days left)" % (i["notAfter"], i["days"]))
            print("            key: %s, name %s: %s, CA: %s" % (
                "/".join(i["keyspec"]) if i["keyspec"] else "unknown", NAME,
                "yes" if i["name_ok"] else "NO", "yes" if i["ca"] else "no"))
            print("            ~/lm.key matches: %s" % ("yes" if os.path.isfile(KEY) and key_matches(CRT, KEY) else "NO"))
    custom_sha = cs.sha(CRT) if os.path.isfile(CRT) else None
    for p, s in prefix_states(custom_sha):
        mark = "  <- may be read by the connector" if os.path.abspath(p) in [os.path.abspath(x) for x in read_paths()] else ""
        print("    [%s] %s%s" % (s, cs.rel(p), mark))
    for p, s in read_states(custom_sha):
        if s in ("missing", "folder missing"):
            print("    [%s] %s  <- may be read by the connector; repair restores it" % (s.upper(), cs.rel(p)))
    print("  D-BOX original: %s" % original_line())
    print("  vault: %s" % ("OK (%s)" % VAULT if not vault_problems() else "; ".join(vault_problems())))
    print("  connector:")
    for line in connector_lines():
        print("  " + line)
    print("    " + connector_result()[1])
    st = newest("new_")
    pv = newest("prev_")
    print("  staged (newest): %s" % (st or "none"))
    print("  rollback point (newest): %s" % (pv or "none"))
    print("  SC_Motion_Server.py running: %s; StarCitizen.exe running: %s" % (
        "yes" if cs.server_running() else "no", "yes" if cs.game_pids() else "no"))
    return 0


def cmd_check():
    problems, warns = [], []
    if not os.path.isfile(CRT) or not os.path.isfile(KEY):
        problems.append("~/lm.crt or ~/lm.key missing")
    else:
        i = cert_info(CRT)
        if "error" in i:
            problems.append("~/lm.crt unreadable")
        else:
            if i["days"] < 0:
                problems.append("~/lm.crt EXPIRED (%s)" % i["notAfter"])
            elif i["days"] < 30:
                warns.append("~/lm.crt expires in %d days (%s)" % (i["days"], i["notAfter"]))
            if not i["name_ok"]:
                problems.append("~/lm.crt has no %s name" % NAME)
        if not key_matches(CRT, KEY):
            problems.append("~/lm.key does not match ~/lm.crt")
    for rp in read_paths():
        if not os.path.isfile(rp):
            problems.append("copy missing: " + cs.rel(rp))
        elif os.path.isfile(CRT) and cs.sha(rp) != cs.sha(CRT):
            what = "D-BOX original" if cs.sha(rp) == cs.ORIG_SHA else "unknown content"
            problems.append("copy is %s, not ~/lm.crt (game/D-BOX update?): %s" % (what, cs.rel(rp)))
    if problems:
        hint = ("repair restores missing copies; vault available" if not vault_problems()
                else "repair restores a missing copy whose folder exists; no usable vault")
        print("LMCERT FAIL: " + "; ".join(problems + warns) + " (" + hint + ")")
        return 10
    if warns:
        print("LMCERT WARN: " + "; ".join(warns))
        return 9
    i = cert_info(CRT)
    print("LMCERT PASS: connector copies = ~/lm.crt, key matches, %d days left" % i["days"])
    return 0


def cmd_new(copy_subject):
    if not os.path.isfile(CRT):
        print("REFUSED: %s missing (needed to match key type%s)." % (
            CRT, " and subject" if copy_subject else ""))
        return 3
    i = cert_info(CRT)
    if "error" in i or not i.get("keyspec"):
        print("REFUSED: cannot read key type of %s" % CRT)
        return 3
    kind, val = i["keyspec"]
    newkey = ["-newkey", "rsa:" + val] if kind == "rsa" else \
             ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:" + val]
    if copy_subject:
        parts, cur, esc = [], "", False
        for ch in i["subject"]:  # RFC2253, most specific first
            if esc:
                cur += ch
                esc = False
            elif ch == "\\":
                cur += ch
                esc = True
            elif ch == ",":
                parts.append(cur)
                cur = ""
            else:
                cur += ch
        parts.append(cur)
        subj = "/" + "/".join(reversed([p.strip() for p in parts if p.strip()]))
    else:
        subj = "/CN=" + NAME
    os.makedirs(CERTS, exist_ok=True)
    d = unique_dir(os.path.join(CERTS, "new_" + time.strftime("%Y%m%d_%H%M%S")))
    os.chmod(d, 0o700)
    k, c = os.path.join(d, "lm.key"), os.path.join(d, "lm.crt")
    old = os.umask(0o077)
    try:
        rc, out, err = ossl("req", "-x509", *newkey, "-nodes", "-sha256",
                            "-days", str(DAYS), "-subj", subj,
                            "-addext", "basicConstraints=critical,CA:TRUE",
                            "-addext", "subjectAltName=DNS:" + NAME,
                            "-keyout", k, "-out", c)
    finally:
        os.umask(old)
    if rc:
        print("FAILED: openssl req: %s" % err.strip()[-300:])
        return 6
    os.chmod(k, 0o600)
    j = cert_info(c)
    ok = key_matches(c, k) and self_verify(c) and j.get("name_ok") and j.get("ca") and j.get("days", 0) >= 365
    print("staged: %s" % d)
    print("  subject: %s" % j.get("subject"))
    print("  notAfter: %s (%s days)" % (j.get("notAfter"), j.get("days")))
    print("  key %s, name %s: %s, CA: %s, self-verify: %s" % (
        "/".join(j["keyspec"]) if j.get("keyspec") else "?", NAME,
        "yes" if j.get("name_ok") else "NO", "yes" if j.get("ca") else "NO",
        "OK" if self_verify(c) else "FAIL"))
    print("RESULT: %s" % ("staged pair OK; next: activate" if ok else "staged pair FAILED checks; do not activate"))
    return 0 if ok else 6


def cmd_activate():
    b = busy()
    if b:
        return b
    d = newest("new_")
    if not d:
        print("REFUSED: nothing staged; run: python3 ~/sc_lmcert.py new")
        return 3
    nk, nc = os.path.join(d, "lm.key"), os.path.join(d, "lm.crt")
    j = cert_info(nc) if os.path.isfile(nc) else {}
    if not (os.path.isfile(nk) and key_matches(nc, nk) and self_verify(nc)
            and j.get("name_ok") and j.get("days", 0) >= 365):
        print("REFUSED: staged pair %s fails checks." % d)
        return 3
    if not (os.path.isfile(CRT) and os.path.isfile(KEY)):
        print("REFUSED: current ~/lm.crt / ~/lm.key missing (nothing to roll back to).")
        return 3
    if cs.sha(nc) == cs.sha(CRT):
        print("REFUSED: staged pair is already active.")
        return 3
    old_sha = cs.sha(CRT)
    states = prefix_states(old_sha)
    if not states:
        print("REFUSED: no livemotion.crt copies found.")
        return 4
    bad = [p for p, s in states if s == "OTHER"]
    if bad:
        print("REFUSED: copies neither D-BOX original nor ~/lm.crt:")
        for p in bad:
            print("    " + cs.rel(p))
        return 5
    targets = [p for p, s in states if s.startswith("custom")]
    pdir = unique_dir(os.path.join(CERTS, "prev_" + time.strftime("%Y%m%d_%H%M%S")))
    os.chmod(pdir, 0o700)
    shutil.copy2(CRT, os.path.join(pdir, "lm.crt"))
    shutil.copy2(KEY, os.path.join(pdir, "lm.key"))
    os.chmod(os.path.join(pdir, "lm.key"), 0o600)
    with open(os.path.join(pdir, "manifest.json"), "w") as f:
        json.dump({"tool": "sc_lmcert", "version": VERSION, "staged": d,
                   "prev_crt_sha256": old_sha, "new_crt_sha256": cs.sha(nc),
                   "prefix_copies_switched": targets}, f, indent=1)
    bdir = backup_prefix("activate")
    print("rollback point: %s" % pdir)
    print("prefix backup: %s" % bdir)
    fails = 0
    for p in targets:
        ok = put(nc, p)
        fails += 0 if ok else 1
        print("  %s %s" % ("written    " if ok else "VERIFY FAIL", cs.rel(p)))
    for p, s in states:
        if p not in targets:
            print("  unchanged   %s [%s]" % (cs.rel(p), s))
    okc = put(nc, CRT, 0o644)
    okk = put(nk, KEY, 0o600)
    if fails or not (okc and okk and key_matches(CRT, KEY)):
        print("RESULT: verification FAILED; run: python3 ~/sc_lmcert.py rollback")
        return 6
    print("RESULT: new pair active (%d prefix copies switched); notAfter %s" % (len(targets), j["notAfter"]))
    if not targets:
        print("NOTE: no prefix copy held the custom cert; run: python3 ~/sc_lmcert.py footprint all")
    return 0


def cmd_rollback():
    b = busy()
    if b:
        return b
    pdir = newest("prev_")
    if not pdir:
        print("REFUSED: no rollback point in %s" % CERTS)
        return 3
    pk, pc = os.path.join(pdir, "lm.key"), os.path.join(pdir, "lm.crt")
    if not (os.path.isfile(pc) and os.path.isfile(pk) and key_matches(pc, pk)):
        print("REFUSED: rollback point %s incomplete." % pdir)
        return 3
    cur_sha = cs.sha(CRT) if os.path.isfile(CRT) else None
    states = prefix_states(cur_sha)
    prev_sha = cs.sha(pc)
    bad = [p for p, s in states if s == "OTHER" and cs.sha(p) != prev_sha]
    if bad:
        print("REFUSED: copies with unknown content:")
        for p in bad:
            print("    " + cs.rel(p))
        return 5
    bdir = backup_prefix("rollback")
    print("prefix backup: %s" % bdir)
    fails = 0
    for p, s in states:
        if s.startswith("custom"):
            ok = put(pc, p)
            fails += 0 if ok else 1
            print("  %s %s" % ("restored   " if ok else "VERIFY FAIL", cs.rel(p)))
        else:
            print("  unchanged   %s" % cs.rel(p))
    okc = put(pc, CRT, 0o644)
    okk = put(pk, KEY, 0o600)
    if fails or not (okc and okk and key_matches(CRT, KEY)):
        print("RESULT: rollback verification FAILED; backups in %s and %s" % (pdir, bdir))
        return 6
    done = os.path.join(CERTS, "done_" + os.path.basename(pdir)[5:])
    os.rename(pdir, done)
    print("RESULT: previous pair restored (from %s)" % done)
    return 0


def cmd_selftest():
    rp = read_path()
    if not os.path.isfile(rp):
        print("SELFTEST FAIL: game copy missing: %s" % cs.rel(rp))
        return 8
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.check_hostname = True
    # gRPC/OpenSSL in the connector does not use X509_STRICT; Python 3.13 sets it by default.
    ctx.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0)
    ctx.load_verify_locations(cafile=rp)
    ctx.set_alpn_protocols(["h2"])
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=5) as s:
            with ctx.wrap_socket(s, server_hostname=NAME) as t:
                peer = t.getpeercert()
                alpn = t.selected_alpn_protocol()
    except ssl.SSLCertVerificationError as e:
        print("SELFTEST FAIL: certificate verify failed (%s) - the game would reject this server" % e.verify_message)
        return 8
    except ConnectionRefusedError:
        print("SELFTEST FAIL: nothing listens on 127.0.0.1:%d - start python3 ~/SC_Motion_Server.py first" % PORT)
        return 8
    except (OSError, ssl.SSLError) as e:
        print("SELFTEST FAIL: %s" % e)
        return 8
    print("SELFTEST PASS: server on 127.0.0.1:%d validates against %s as %s (notAfter %s, ALPN %s)" % (
        PORT, cs.rel(rp), NAME, peer.get("notAfter"), alpn))
    return 0


def cmd_footprint(mode, result="RESULT"):
    g = cs.game_pids()
    if g:
        print("REFUSED: StarCitizen.exe is running (pids %s)." % ",".join(g))
        return 2
    if not os.path.isfile(CRT):
        print("REFUSED: %s missing." % CRT)
        return 3
    got = capture_original()          # before any copy is replaced
    if got:
        print("  " + got)
    if mode == "minimal" and not original_ok():
        if os.path.isfile(cs.ORIG):
            print("REFUSED: %s is not the known D-BOX original." % cs.ORIG)
        else:
            print("REFUSED: no D-BOX original saved on this PC (%s); footprint minimal puts it into every copy "
                  "but the game's, so it needs it. footprint all does not." % cs.ORIG)
        return 3
    csha = cs.sha(CRT)
    states = prefix_states(csha)
    if not states:
        print("REFUSED: no livemotion.crt copies found.")
        return 4
    rp = os.path.abspath(read_path())
    if rp not in [os.path.abspath(p) for p, _ in states]:
        print("REFUSED: the game copy %s does not exist." % READ_REL)
        return 4
    bad = [p for p, s in states if s == "OTHER"]
    if bad:
        print("REFUSED: copies neither D-BOX original nor ~/lm.crt:")
        for p in bad:
            print("    " + cs.rel(p))
        return 5
    bdir = backup_prefix("footprint_" + mode)
    print("prefix backup: %s" % bdir)
    fails, n_custom = 0, 0
    for p, s in states:
        want_custom = (mode == "all") or os.path.abspath(p) == rp
        src, want = (CRT, csha) if want_custom else (cs.ORIG, cs.ORIG_SHA)
        n_custom += 1 if want_custom else 0
        label = "custom" if want_custom else "D-BOX original"
        if cs.sha(p) == want:
            print("  unchanged   %-15s %s" % (label, cs.rel(p)))
            continue
        ok = put(src, p)
        fails += 0 if ok else 1
        print("  %s %-15s %s" % ("written    " if ok else "VERIFY FAIL", label, cs.rel(p)))
    if fails:
        print("%s: %d copies failed verification; backup in %s" % (result, fails, bdir))
        return 6
    print("%s: footprint %s - custom in %d of %d copies" % (result, mode, n_custom, len(states)))
    return 0


def cmd_repair():
    """Restore what an update removed, then footprint all. One line per connector copy."""
    g = cs.game_pids()
    if g:
        print("REFUSED: StarCitizen.exe is running (pids %s). Quit the game first." % ",".join(g))
        return 2
    if not os.path.isfile(CRT):
        print("REFUSED: %s missing." % CRT)
        return 3
    if os.path.isfile(cs.ORIG) and not original_ok():
        print("REFUSED: %s is not the known D-BOX original (another D-BOX version?). Check it; "
              "move it away to repair without it." % cs.ORIG)
        return 3
    got = capture_original()          # 1.4: no saved original is fine (newer HaptiSync ships none)
    if got:
        print("  " + got)
    csha = cs.sha(CRT)
    before = dict(read_states(csha))
    record = []
    vault_ok = not vault_problems()
    if vault_ok:
        n = vault_restore_missing(record)
        if n:
            print("  vault: %d missing connector files created" % n)
    conn_note = connector_repair(record)
    for p, s in read_states(csha):
        if s == "missing":
            ok = put(CRT, p, 0o644)
            record.append({"path": p, "from": "~/lm.crt", "sha256": cs.sha(p)})
            print("  %s custom          %s (was missing)" % ("created    " if ok else "VERIFY FAIL", cs.rel(p)))
            if not ok:
                write_record("repair_restore", record)
                return 6
    gone = [p for p, s in read_states(csha) if s == "folder missing"]
    if gone:
        rec = write_record("repair_restore", record)
        print("REFUSED: connector folder missing (game or D-BOX reinstall?): %s" % ", ".join(cs.rel(os.path.dirname(p)) for p in gone))
        if os.name == "nt":
            print("  Reinstall or start D-BOX HaptiSync once so it recreates LiveMotion, then run repair again.")
        else:
            print("  No usable vault to rebuild it from. From a prefix where it still works: "
                  "env SC_CERT_DRIVE_C=/path/to/that/prefix/drive_c python3 ~/sc_lmcert.py vault save; "
                  "then python3 ~/sc_lmcert.py repair. Or run the installer's apply (it copies "
                  "LiveMotionConnector to StarCitizen when only that folder is missing).")
        if rec:
            print("  record of the files created so far: %s" % rec)
        return 4
    rc = cmd_footprint("all", result="  footprint")
    rec = write_record("repair_restore", record)
    after = read_states(csha)
    print("copies the connector may read:")
    for p, s in after:
        was = before.get(p)
        note = "" if was == s else " (was %s)" % short_state(was)
        print("  %-15s %s%s" % (short_state(s), cs.rel(p), note))
    if rec:
        print("record of created files: %s" % rec)
    if rc != 0:
        return rc
    saved = ""
    if vault_problems() and not connector_source_problems(cs.DRIVE_C):
        saved = "; vault saved" if cmd_vault_save(quiet=True) == 0 else "; vault NOT saved (run: vault save)"
    names = ", ".join("%s %s" % (os.path.basename(os.path.dirname(p)), short_state(s)) for p, s in after)
    print("RESULT: repair - %s%s%s" % (names, saved, ("; " + conn_note) if conn_note else ""))
    return 0 if all(short_state(s) == "custom" for _p, s in after) else 6


def _writing(fn):
    """Run a command that writes into the prefix; a permission error becomes a plain message."""
    try:
        return fn()
    except PermissionError as e:
        where = getattr(e, "filename", None) or str(e)
        print("REFUSED: no permission to write %s" % where)
        if os.name == "nt":
            print("  Writing under C:\\ProgramData\\D-BOX needs an administrator PowerShell. Close the game, "
                  "open PowerShell with 'Run as administrator' and run: py -3 \"%s\" lmcert %s" % (
                      os.path.join(os.path.dirname(os.path.abspath(__file__)), "sc_cert_win.py"),
                      " ".join(sys.argv[1:]) or "repair"))
        else:
            print("  Check who owns the prefix folder (it must be you, not root); never run this with sudo.")
        return 11


def main(a):
    if len(a) >= 2 and a[1] == "status" and len(a) == 2:
        return cmd_status()
    if len(a) == 2 and a[1] == "check":
        return cmd_check()
    if a[1:2] == ["new"] and (len(a) == 2 or (len(a) == 3 and a[2] == "copy-subject")):
        return cmd_new(len(a) == 3)
    if len(a) == 2 and a[1] == "activate":
        return cmd_activate()
    if len(a) == 2 and a[1] == "rollback":
        return cmd_rollback()
    if len(a) == 2 and a[1] == "selftest":
        return cmd_selftest()
    if len(a) == 2 and a[1] == "repair":
        return _writing(cmd_repair)
    if len(a) == 2 and a[1] == "connector":
        return cmd_connector()
    if a[1:3] == ["connector", "fetch"] and len(a) in (3, 4):
        return _writing(lambda: cmd_connector_fetch(a[3] if len(a) == 4 else None))
    if a[1:3] == ["connector", "install"] and len(a) in (3, 4):
        return _writing(lambda: cmd_connector_install(a[3] if len(a) == 4 else None))
    if len(a) == 3 and a[1] == "vault" and a[2] in ("status", "save", "restore"):
        return _writing({"status": cmd_vault_status, "save": cmd_vault_save, "restore": cmd_vault_restore}[a[2]])
    if len(a) == 3 and a[1] == "footprint" and a[2] in ("minimal", "all"):
        return _writing(lambda: cmd_footprint(a[2]))
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
