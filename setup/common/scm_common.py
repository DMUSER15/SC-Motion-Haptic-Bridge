"""scm_common.py - shared helpers for the sc-motion-bridge installers and verifiers
(Linux and Windows). Functions are read-only unless their name or docstring says they write.

Facts used here come from the project notes (continuation v10, PART C2/D):
  - the game loads D-BOX's connector from ProgramData\\D-BOX\\Gaming\\LiveMotion\\StarCitizen\\
    (copied from the LiveMotionConnector folder the D-BOX installer creates);
  - the connector connects to 127.0.0.1:61666, expects the name LiveMotionComm and trusts one
    livemotion.crt: the StarCitizen folder copy until 2026-10-18, the LiveMotionConnector copy
    on 2026-10-21 (Observed), so the setup puts the custom certificate in every copy;
  - the D-BOX original certificate has sha256 6f5b4b7a...97ad (HaptiSync Center 1.4.0).
"""
import datetime, hashlib, json, os, re, shutil, socket, subprocess, sys, tempfile

DBOX_ORIG_SHA = os.environ.get(
    "SC_CERT_ORIG_SHA", "6f5b4b7ad89b482a298e5947bdf0cb87480930e8ecf3275aa9c27117178d97ad")
CERT_NAME = "LiveMotionComm"
CERT_DAYS = 3650
SIMDEF_UUID = "2f10c0be-479b-4b35-8671-a1b16ce4b874"
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import scm_ports as _P  # noqa: E402  the one port table

PORT_CAPTURE_TCP = _P.CAPTURE_TCP
PORT_TEE_UDP = _P.TEE_UDP
PORT_PLUGIN_UDP = _P.PLUGIN_UDP
PORT_BRIDGE_UDP = _P.BRIDGE_UDP
PORT_SIMHUB_UDP = _P.SIMHUB_UDP
LM_PARTS = ("ProgramData", "D-BOX", "Gaming", "LiveMotion")
DBOX_ROOTS = (("ProgramData", "D-BOX"), ("Program Files", "D-BOX"))
SERVER_SCRIPT = "SC_Motion_Server.py"     # the capture server (lm_server2.py before kit 1.4)
SERVER_NAMES = (SERVER_SCRIPT, "lm_server2.py")
DESC_FILE = "motion_desc.bin"             # its schema, written by hand (tools/motion_schema.py)
DESC_NEEDLES = (b"dbox.proto.v1", b"IdentificationRequest", b"IdentificationResponse",
                b"LiveMotionRequest", b"LiveMotionResponse")


# ---------------------------------------------------------------- setup-program events (0.3.0)
# The setup program (setup/wizard) runs the installers and verifiers with SCM_EVENTS=1 and reads
# one JSON object per "@@SCM " line, next to the normal text (which is unchanged). A check or
# action can attach what the setup program should offer to fix it (Hint) and output lines to
# show (a compiler's errors, for example).
EVENT_PREFIX = "@@SCM "


def events_on():
    return os.environ.get("SCM_EVENTS") == "1"


def event(_ev, **kw):
    """Print one machine-readable event line (only with SCM_EVENTS=1)."""
    if not events_on():
        return
    kw["ev"] = _ev
    try:
        line = json.dumps(kw, ensure_ascii=True, default=str)
    except (TypeError, ValueError):
        line = json.dumps({"ev": _ev, "error": "unserialisable event"})
    print(EVENT_PREFIX + line, flush=True)


class Hint(str):
    """A detail text that also says how the setup program can fix it (fixes: list of
    {"action": ..., ...}) and output lines to show. Behaves exactly like the plain text."""
    fixes = ()
    output = ()


def hint(text, *fixes, output=None):
    h = Hint(text)
    h.fixes = [f for f in fixes if f]
    h.output = list(output or [])
    return h


def fixes_of(detail):
    return list(getattr(detail, "fixes", ()) or ())


def output_of(detail):
    return list(getattr(detail, "output", ()) or ())


def emit_row(group, n, name, state, detail):
    """A dependency (group "dep") or install step (group "step") as the plan shows it."""
    event("row", group=group, id=str(n), name=name, state=state, detail=str(detail), fixes=fixes_of(detail))


def apply_steps(steps, state_of, act_of, needs, say=print):
    """Run every TODO step that has an action (installer apply). steps: [(n, name, chk, act)];
    state_of(chk) -> (state, detail); act_of(act) -> (ok, detail); needs: {n: (steps it needs)}.

    A failed step no longer stops the steps after it (IN-1 / YG-2, 2026-12-01: a failed plugin
    build hid that the later steps were never run). Only steps that need a failed (or skipped)
    step are SKIPPED, and say so; the others still run. -> [(n, name, result, detail)] with
    result done / failed / skipped; steps that were already DONE are not listed."""
    out, bad = [], set()
    for n, name, chk, act in steps:
        st, det = state_of(chk)
        if st != "TODO" or not act:
            continue
        blockers = [m for m in needs.get(n, ()) if m in bad]
        if blockers:
            det = "not run, because step %s %s" % (blockers[0], "failed" if any(
                r[0] == blockers[0] and r[2] == "failed" for r in out) else "was not run")
            say("  %-3s %-14s SKIPPED: %s" % (n, name, det))
            event("apply", id=str(n), name=name, result="skipped", detail=det, after=str(blockers[0]))
            out.append((n, name, "skipped", det))
            bad.add(n)
            continue
        say("  %-3s %-14s applying: %s" % (n, name, det))
        event("apply", id=str(n), name=name, result="running", detail=str(det))
        try:
            ok, res = act_of(act)
        except Exception as e:  # noqa: BLE001  one step's crash is that step's failure
            ok, res = False, "error: %s: %s" % (type(e).__name__, e)
        say("  %-3s %-14s %s %s" % (n, name, "done:" if ok else "FAILED:", res))
        event("apply", id=str(n), name=name, result="done" if ok else "failed", detail=str(res),
              fixes=fixes_of(res), output=output_of(res))
        out.append((n, name, "done" if ok else "failed", res))
        if not ok:
            bad.add(n)
            errlog_report("error", "installer step %s (%s) failed: %s" % (n, name, res))
    failed = [r for r in out if r[2] != "done"]
    if failed:
        say("")
        say("NOT DONE (%d): %s" % (len(failed), "; ".join("step %s %s %s" % (r[0], r[1], r[2].upper()) for r in failed)))
        say("The other steps ran. Fix the first one, then run apply again (DONE steps are not repeated).")
    return out


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def lm_root(drive_c):
    return os.path.join(drive_c, *LM_PARTS)


def connector_dir(drive_c):
    return os.path.join(lm_root(drive_c), "LiveMotionConnector")


def game_dir(drive_c):
    return os.path.join(lm_root(drive_c), "StarCitizen")


def connector_state(drive_c):
    """Is D-BOX's connector usable in this prefix? -> (ok, detail).
    The game loads dbxLive64.dll from LiveMotion\\StarCitizen; the connector reads its settings
    (LiveMotionConnector.config) and certificate from LiveMotion\\LiveMotionConnector. HaptiSync's
    installer puts the program in LiveMotionConnector and the installer copies it to StarCitizen;
    a working prefix may have it in StarCitizen only (the minimal set, 2026-10-21). So: the program
    (not 0 bytes) in either folder, and the settings file in LiveMotionConnector."""
    lmc, game = connector_dir(drive_c), game_dir(drive_c)
    have = [os.path.basename(d) for d in (game, lmc)
            if os.path.isfile(os.path.join(d, "dbxLive64.dll")) and os.path.getsize(os.path.join(d, "dbxLive64.dll")) > 0]
    cfg = os.path.isfile(os.path.join(lmc, "LiveMotionConnector.config"))
    if have and cfg:
        return True, "connector program in %s; settings in LiveMotionConnector" % " and ".join(have)
    miss = []
    if not have:
        miss.append("dbxLive64.dll (missing or 0 bytes in StarCitizen and LiveMotionConnector)")
    if not cfg:
        miss.append("LiveMotionConnector/LiveMotionConnector.config")
    return False, "missing: " + "; ".join(miss)


def connector_copy_states(drive_c, custom_crt):
    """The two livemotion.crt copies the connector may read (same rule as sc_lmcert.py check):
    [(folder name, path, state)], state = custom | D-BOX original | other | missing | folder missing."""
    csha = sha256(custom_crt) if custom_crt and os.path.isfile(custom_crt) else None
    out = []
    for d in (connector_dir(drive_c), game_dir(drive_c)):
        p = os.path.join(d, "livemotion.crt")
        if os.path.isfile(p):
            h = sha256(p)
            st = "custom" if csha and h == csha else ("D-BOX original" if h == DBOX_ORIG_SHA else "other")
        else:
            st = "missing" if os.path.isdir(d) else "folder missing"
        out.append((os.path.basename(d), p, st))
    return out


def footprint_todo(drive_c, custom_crt, tool_cmd):
    """Installer footprint step after a failed check: (state, detail) naming every copy by state,
    so a missing copy is never reported as "D-BOX's original"."""
    states = connector_copy_states(drive_c, custom_crt)
    csha = sha256(custom_crt) if custom_crt and os.path.isfile(custom_crt) else None
    read = {os.path.normcase(os.path.abspath(p)) for _n, p, _s in states}
    extra = [p for p in dbox_cert_copies(drive_c) if os.path.normcase(os.path.abspath(p)) not in read]
    unknown = [p for p in extra if sha256(p) not in (DBOX_ORIG_SHA, csha)]
    unknown += [p for _n, p, s in states if s == "other"]
    desc = ", ".join("%s %s" % (n, s) for n, _p, s in states)
    n_orig = sum(1 for p in extra if sha256(p) == DBOX_ORIG_SHA)
    if n_orig:
        desc += "; %d other cop%s D-BOX original" % (n_orig, "y" if n_orig == 1 else "ies")
    if unknown:
        return "BLOCKED", "copies with unknown content: %s" % ", ".join(unknown)
    missing = [p for _n, p, s in states if s in ("missing", "folder missing")]
    if missing:
        desc += "; missing: " + ", ".join(missing)
    return "TODO", "%s -> %s" % (desc, tool_cmd)


def dbox_cert_copies(drive_c):
    """Every livemotion.crt below ProgramData\\D-BOX and Program Files\\D-BOX (same rule as
    sc_certswap.py)."""
    out = []
    for parts in DBOX_ROOTS:
        base = os.path.join(drive_c, *parts)
        if not os.path.isdir(base):
            continue
        for d, _, files in os.walk(base):
            for n in files:
                if n.lower() == "livemotion.crt":
                    out.append(os.path.join(d, n))
    return sorted(out)


def read_text_any(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-16"):
        try:
            t = raw.decode(enc)
            if "\x00" not in t:
                return t
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def connector_config_check(folder):
    """(ok, detail) for LiveMotionConnector.config in folder: expects 127.0.0.1, 61666 and
    LiveMotionComm. The file format is not documented; the check only looks for the values
    next to their names."""
    p = os.path.join(folder, "LiveMotionConnector.config")
    if not os.path.isfile(p):
        return False, "LiveMotionConnector.config missing"
    t = read_text_any(p)
    want = {"ReceiverIpAddress": "127.0.0.1", "ReceiverPort": str(PORT_CAPTURE_TCP),
            "CertificateCommonName": CERT_NAME}
    bad = []
    for k, v in want.items():
        m = re.search(re.escape(k) + r"[^\n]{0,40}?" + re.escape(v), t)
        if not m:
            bad.append("%s=%s" % (k, v))
    if bad:
        return False, "not found in config: " + ", ".join(bad)
    return True, "ReceiverIpAddress 127.0.0.1, ReceiverPort 61666, CertificateCommonName LiveMotionComm"


def dotnet_sdks(dotnet_exe, timeout=30):
    """Installed .NET SDK versions (["8.0.416", ...]) of a dotnet executable, [] when it is only a
    runtime host. Found 2026-12-01 in a clean Windows VM: SimHub's .NET runtime brings dotnet.exe
    without any SDK -> "dotnet build" failed with "No .NET SDKs were found"."""
    if not dotnet_exe:
        return []
    try:
        r = subprocess.run([dotnet_exe, "--list-sdks"], capture_output=True, text=True, timeout=timeout,
                           env=dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1"))
    except (OSError, subprocess.SubprocessError):
        return []
    return [ln.split()[0] for ln in (r.stdout or "").splitlines() if ln.strip() and ln.strip()[0].isdigit()]


def find_openssl():
    p = shutil.which("openssl")
    if p:
        return p
    if os.name == "nt":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        for c in (os.path.join(pf, "OpenSSL-Win64", "bin", "openssl.exe"),
                  os.path.join(pf, "Git", "usr", "bin", "openssl.exe"),
                  os.path.join(pf, "Git", "mingw64", "bin", "openssl.exe")):
            if os.path.isfile(c):
                return c
    return None


def find_7z():
    """7-Zip's command-line program (needed by sc_lmcert connector fetch to take the D-BOX connector out of
    D-BOX's own Motion Core installer) -> path or None. Same search as sc_lmcert.find_7z."""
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


SEVENZIP_INSTALL = {"linux": "sudo pacman -S --needed 7zip (Debian/Ubuntu: sudo apt install 7zip)",
                    "windows": "winget install -e --id 7zip.7zip"}


def sevenzip_note():
    """'' when 7-Zip is there; else the install line. 7-Zip is needed ONLY to take the connector 1.0.0.20036
    out of D-BOX's Motion Core download (sc_lmcert connector fetch), so it is no installer dependency."""
    if find_7z():
        return ""
    return "7-Zip is needed for connector fetch, install it first: " + SEVENZIP_INSTALL[
        "windows" if os.name == "nt" else "linux"]


def ossl(openssl, *args, timeout=120):
    r = subprocess.run([openssl] + list(args), capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout, r.stderr


def pair_ok(openssl, crt, key):
    """(ok, detail): key matches certificate, certificate carries LiveMotionComm, CA:TRUE,
    verifies against itself, days left."""
    rc1, a, _ = ossl(openssl, "x509", "-in", crt, "-noout", "-pubkey")
    rc2, b, _ = ossl(openssl, "pkey", "-in", key, "-pubout")
    if rc1 or rc2 or not a.strip() or a.strip() != b.strip():
        return False, "key does not match certificate"
    _, ch, _ = ossl(openssl, "x509", "-in", crt, "-noout", "-checkhost", CERT_NAME)
    if "does match" not in ch or "NOT" in ch:
        return False, "certificate has no %s name" % CERT_NAME
    _, txt, _ = ossl(openssl, "x509", "-in", crt, "-noout", "-text")
    if "CA:TRUE" not in txt:
        return False, "certificate is not CA:TRUE"
    rc, out, _ = ossl(openssl, "verify", "-CAfile", crt, crt)
    if rc or not out.strip().endswith("OK"):
        return False, "certificate does not verify against itself"
    rc, out, _ = ossl(openssl, "x509", "-in", crt, "-noout", "-checkend", str(365 * 86400))
    return True, "pair OK" + ("" if rc == 0 else " (expires within a year)")


def bootstrap_pair(openssl, crt, key):
    """WRITES crt and key: a first capture-server pair with the same shape as the one in use
    (RSA 4096, CN and SAN LiveMotionComm, basicConstraints critical CA:TRUE, 10 years).
    Refuses if either file exists. Later renewals: sc_lmcert.py new + activate."""
    if os.path.exists(crt) or os.path.exists(key):
        return False, "refused: %s or %s already exists" % (crt, key)
    cnf = ("[req]\nprompt = no\ndistinguished_name = dn\nx509_extensions = v3\n"
           "[dn]\nCN = %s\n[v3]\nbasicConstraints = critical,CA:TRUE\n"
           "subjectAltName = DNS:%s\nsubjectKeyIdentifier = hash\n"
           "authorityKeyIdentifier = keyid:always\n" % (CERT_NAME, CERT_NAME))
    os.makedirs(os.path.dirname(os.path.abspath(crt)), exist_ok=True)
    fd, cpath = tempfile.mkstemp(suffix=".cnf")
    with os.fdopen(fd, "w") as f:
        f.write(cnf)
    old = os.umask(0o077) if hasattr(os, "umask") else None
    try:
        rc, out, err = ossl(openssl, "req", "-x509", "-newkey", "rsa:4096", "-nodes", "-sha256",
                            "-days", str(CERT_DAYS), "-config", cpath,
                            "-keyout", key, "-out", crt, timeout=300)
    finally:
        if old is not None:
            os.umask(old)
        os.remove(cpath)
    if rc:
        for p in (crt, key):
            if os.path.exists(p):
                os.remove(p)
        return False, "openssl req failed: " + err.strip()[-300:]
    try:
        os.chmod(key, 0o600)
        os.chmod(crt, 0o644)
    except OSError:
        pass
    ok, detail = pair_ok(openssl, crt, key)
    return ok, ("new pair written: %s, %s; %s" % (crt, key, detail))


def backup_dbox_original(drive_c, dest):
    """WRITES dest (if missing): a copy of D-BOX's original livemotion.crt, taken from any copy
    in the prefix whose sha256 is the known original. (ok, detail)."""
    if os.path.isfile(dest):
        if sha256(dest) == DBOX_ORIG_SHA:
            return True, "already present"
        return False, "%s exists but is not the known D-BOX original" % dest
    for p in dbox_cert_copies(drive_c):
        if sha256(p) == DBOX_ORIG_SHA:
            shutil.copyfile(p, dest)
            return sha256(dest) == DBOX_ORIG_SHA, "copied from %s" % os.path.relpath(p, drive_c)
    return False, "no copy in the prefix matches the known D-BOX original sha256"


NO_ORIGINAL = ("no D-BOX original on this PC (newer HaptiSync installs ship no livemotion.crt); motion uses your own "
               "certificate; going back to D-BOX's own Motion Engine means reinstalling HaptiSync")


def original_state(drive_c, dest):
    """Is D-BOX's original livemotion.crt saved at dest? -> (state, detail), state one of
    'ok' (saved, known sha), 'bad' (dest is something else), 'capturable' (not saved, but a copy in
    the prefix still is the original) or 'none' (no original anywhere: newer HaptiSync, C1)."""
    if os.path.isfile(dest):
        if sha256(dest) == DBOX_ORIG_SHA:
            return "ok", "%s is the known D-BOX original" % dest
        return "bad", "%s is not the known D-BOX original (another D-BOX version?)" % dest
    if drive_c and any(sha256(p) == DBOX_ORIG_SHA for p in dbox_cert_copies(drive_c)):
        return "capturable", "D-BOX's original livemotion.crt is in the prefix but not saved to %s yet" % dest
    return "none", NO_ORIGINAL


def original_step(drive_c, dest):
    """Installer step 'D-BOX original' (Linux and Windows). -> (DONE|TODO|BLOCKED, detail)."""
    st, det = original_state(drive_c, dest)
    if st == "ok":
        return "DONE", det
    if st == "bad":
        return "BLOCKED", det + ". Check it, then set SC_CERT_ORIG_SHA to its sha256"
    if st == "capturable":
        return "TODO", "copy D-BOX's original livemotion.crt to %s (needed only to go back to D-BOX's Motion Engine)" % dest
    return "DONE", "not needed: " + det


def original_verify(drive_c, dest):
    """Verifier line for the saved D-BOX original. -> (PASS|FAIL|INFO, detail)."""
    st, det = original_state(drive_c, dest)
    if st == "ok":
        return "PASS", "known D-BOX original"
    if st == "none":
        return "INFO", det
    if st == "capturable":
        return "FAIL", det + "; save it before a repair replaces it (installer apply, or sc_lmcert repair saves it first)"
    return "FAIL", det


def original_available(drive_c, dest):
    if os.path.isfile(dest) and sha256(dest) == DBOX_ORIG_SHA:
        return True
    return any(sha256(p) == DBOX_ORIG_SHA for p in dbox_cert_copies(drive_c))


def game_folder_missing(drive_c):
    """Files of the connector folder that are missing in the StarCitizen folder."""
    src, dst = connector_dir(drive_c), game_dir(drive_c)
    if not os.path.isdir(src):
        return None
    out = []
    for d, _, files in os.walk(src):
        for n in files:
            rel = os.path.relpath(os.path.join(d, n), src)
            if not os.path.exists(os.path.join(dst, rel)):
                out.append(rel)
    return sorted(out)


def ensure_game_folder(drive_c):
    """WRITES: copies files missing in ProgramData\\D-BOX\\Gaming\\LiveMotion\\StarCitizen from
    the LiveMotionConnector folder (the fix found 2026-10-15; the HaptiSync Center UI probably
    does this on Windows). Never overwrites an existing file."""
    missing = game_folder_missing(drive_c)
    if missing is None:
        return False, "LiveMotionConnector folder missing (D-BOX not installed?)"
    for rel in missing:
        s = os.path.join(connector_dir(drive_c), rel)
        d = os.path.join(game_dir(drive_c), rel)
        os.makedirs(os.path.dirname(d), exist_ok=True)
        shutil.copy2(s, d)
    return True, "copied %d files" % len(missing) if missing else "nothing missing"


def server_desc_path(server_script, home):
    """The motion_desc.bin the capture server at server_script would load (same order as
    SC_Motion_Server.py: env SC_MOTION_DESC, next to the real file, next to the link, home)."""
    cands = [os.environ.get("SC_MOTION_DESC"),
             os.path.join(os.path.dirname(os.path.realpath(server_script)), DESC_FILE),
             os.path.join(os.path.dirname(os.path.abspath(server_script)), DESC_FILE),
             os.path.join(home, DESC_FILE)]
    for p in cands:
        if p and os.path.isfile(p):
            return p
    return None


def desc_check(path):
    """(ok, detail) for the protobuf schema the capture server loads (motion_desc.bin)."""
    if not path:
        return False, "missing"
    if not os.path.isfile(path):
        return False, "missing"
    raw = open(path, "rb").read()
    miss = [n.decode() for n in DESC_NEEDLES if n not in raw]
    if miss:
        return False, "does not look like the LiveMotion descriptor (missing %s)" % ", ".join(miss)
    try:
        from google.protobuf import descriptor_pb2
        fdp = descriptor_pb2.FileDescriptorProto.FromString(raw)
        names = {m.name for m in fdp.message_type}
        need = {"IdentificationRequest", "IdentificationResponse", "LiveMotionRequest", "LiveMotionResponse"}
        if fdp.package != "dbox.proto.v1" or not need <= names:
            return False, "parsed, but package/messages differ (%s)" % fdp.package
        return True, "package %s, %d messages, sha256 %s..." % (fdp.package, len(names), sha256(path)[:12])
    except ImportError:
        return True, "names present (protobuf not installed, not parsed)"
    except Exception as e:  # noqa: BLE001
        return False, "protobuf could not parse it (%s)" % e


def python_modules():
    """{name: version or None}"""
    out = {}
    for mod, attr in (("grpc", "__version__"), ("google.protobuf", "__version__")):
        try:
            m = __import__(mod, fromlist=["x"])
            out[mod] = getattr(m, attr, "?")
        except Exception:  # noqa: BLE001
            out[mod] = None
    return out


def tcp_listening_local(port, timeout=0.5):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def udp_free(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def json_ok(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
        n = len(d.get("effects", [])) if isinstance(d, dict) else 0
        return True, "valid JSON, %d effects, master %s" % (n, d.get("master") if isinstance(d, dict) else "?")
    except Exception as e:  # noqa: BLE001
        return False, "invalid: %s" % e


def compile_ok(path):
    try:
        with open(path, "rb") as f:
            compile(f.read(), path, "exec")
        return True, ""
    except SyntaxError as e:
        return False, "line %s: %s" % (e.lineno, e.msg)


# ----------------------------------------------------------------------------- report
class Report:
    ORDER = {"FAIL": 0, "WARN": 1, "PASS": 2, "INFO": 3, "SKIP": 4}

    def __init__(self, title):
        self.title = title
        self.rows = []

    def add(self, status, area, check, detail="", fix=""):
        self.rows.append((status, area, check, detail, fix))
        event("check", status=status, area=area, check=check, detail=str(detail), fix=str(fix or ""))
        line = "  %-4s  %-10s %-34s %s" % (status, area, check, detail)
        print(line.rstrip(), flush=True)
        if fix and status in ("FAIL", "WARN"):
            print("        fix: %s" % fix, flush=True)

    def counts(self):
        c = {}
        for r in self.rows:
            c[r[0]] = c.get(r[0], 0) + 1
        return c

    def summary(self):
        c = self.counts()
        verdict = "FAIL" if c.get("FAIL") else ("WARN" if c.get("WARN") else "PASS")
        event("verdict", verdict=verdict, counts=c)
        print()
        print("RESULT: %s  (%d pass, %d warn, %d fail, %d info)" % (
            verdict, c.get("PASS", 0), c.get("WARN", 0), c.get("FAIL", 0), c.get("INFO", 0)))
        return verdict

    def save(self, folder, name="verify"):
        os.makedirs(folder, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        p = os.path.join(folder, "%s_%s.txt" % (name, stamp))
        with open(p, "w") as f:
            f.write("%s  %s  host %s\n\n" % (self.title, stamp, socket.gethostname()))
            for st, area, chk, det, fix in self.rows:
                f.write("%-4s  %-10s %-34s %s\n" % (st, area, chk, det))
                if fix and st in ("FAIL", "WARN"):
                    f.write("      fix: %s\n" % fix)
            c = self.counts()
            f.write("\n%s\n" % json.dumps(c))
        event("report", path=p)
        return p


# ---------------------------------------------------------------- error and crash logs
_ERRLOG = []


def errlog():
    """scripts/scm_errlog.py of this repository (or the copy next to an installed scm_common.py),
    or None when it is not there (an older install). Imported once."""
    if not _ERRLOG:
        mod = None
        here = os.path.dirname(os.path.abspath(__file__))
        for d in (here, os.path.join(os.path.dirname(os.path.dirname(here)), "scripts")):
            if os.path.isfile(os.path.join(d, "scm_errlog.py")):
                if d not in sys.path:
                    sys.path.append(d)
                try:
                    import scm_errlog as mod  # noqa: F811
                except Exception:  # noqa: BLE001
                    mod = None
                break
        _ERRLOG.append(mod)
    return _ERRLOG[0]


def errlog_run(program, fn, argv):
    """fn(argv) with an error log: an uncaught error is explained in plain English and kept as
    a log (at most 5). A normal non-zero result (TODO, FAIL) is not an error of the program."""
    el = errlog()
    if el is not None:
        el.start(program)
    code = None
    try:
        return fn(argv)
    except (SystemExit, KeyboardInterrupt):
        raise
    except BaseException as e:  # noqa: BLE001  recorded, then shown as usual
        code = 1
        if el is not None:
            el.report("crash", e)
        raise
    finally:
        if el is not None:
            el.finish(code)


def errlog_report(level, text):
    """Record a problem in the running error log (no-op without one)."""
    el = errlog()
    if el is not None and el.current() is not None:
        el.report(level, text=text)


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
