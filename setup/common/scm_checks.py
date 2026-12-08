"""scm_checks.py - the pipeline test and the last-session log check, shared by the Linux and
Windows verifiers. Both drive the user's own sc_start.py helpers (start_logged, selftest,
stop_proc, listening), passed in as module S, so the test runs exactly what a real start runs.
"""
import ast, os, socket, sys, time

import scm_common as C


def _last(out):
    lines = [x for x in (out or "").splitlines() if x.strip()]
    return lines[-1].strip() if lines else ""


def tap_copies(R):
    """Each add-on tap gets a byte-for-byte copy from the running tee (the add-on itself is not running)."""
    try:
        import scm_taps as T
    except Exception as e:  # noqa: BLE001
        R.add("INFO", "live", "add-on taps", "not checked (%s)" % e)
        return
    if os.environ.get("LM_TEE_TAPS") == "0":
        R.add("INFO", "live", "add-on taps", "off (LM_TEE_TAPS=0)")
        return
    taps, notes = T.load()
    for n in notes:
        R.add("WARN", "live", "add-on tap file", n, "fix or remove the file in %s" % T.taps_dir())
    if not taps:
        R.add("INFO", "live", "add-on taps", "none in %s" % T.taps_dir())
    for t in taps:
        rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            rx.bind(("127.0.0.1", t["port"]))
            rx.settimeout(0.3)
            tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            probe = b'{"t": 0, "ev": 14, "name": "verify_probe", "m": [], "v": []}'
            got = None
            end = time.monotonic() + 2
            while time.monotonic() < end and got != probe:
                tx.sendto(probe, ("127.0.0.1", C.PORT_TEE_UDP))
                try:
                    got, _ = rx.recvfrom(4096)
                except socket.timeout:
                    pass
            tx.close()
            R.add("PASS" if got == probe else "FAIL", "live", "tee -> add-on %s (UDP %d)" % (t["name"], t["port"]),
                  "byte-for-byte copy received" if got == probe else "no copy within 2 s",
                  "the tee reads taps.d at start; check the bridge log for 'add-on tap'")
        except OSError as e:
            R.add("WARN", "live", "tee -> add-on %s (UDP %d)" % (t["name"], t["port"]), "port busy (%s): is the add-on running?" % e)
        finally:
            rx.close()


def live_pipeline(R, S, capture_script, env, verify_dir, lmcert_selftest):
    """Start capture server + tee/bridge, check them, stop them. Caller has checked that the
    game, SimHub and the pipeline are not running. lmcert_selftest() -> (rc, output)."""
    S.LOG_DIR = verify_dir
    os.makedirs(verify_dir, exist_ok=True)
    srv = brg = None
    try:
        srv, slog = S.start_logged([sys.executable, "-u", capture_script], "capture server",
                                   "verify_capture.log", env=env)
        end = time.monotonic() + 15
        while time.monotonic() < end and not S.listening("tcp", C.PORT_CAPTURE_TCP) and srv.poll() is None:
            time.sleep(0.25)
        if not S.listening("tcp", C.PORT_CAPTURE_TCP):
            time.sleep(0.5)
            R.add("FAIL", "live", "capture server listening",
                  "not on 61666; log: " + S.tail(slog, 5).strip()[-240:],
                  "run the capture server by hand to see the error: python3 SC_Motion_Server.py")
            return
        R.add("PASS", "live", "capture server listening", "127.0.0.1:61666")
        rc, out = lmcert_selftest()
        R.add("PASS" if rc == 0 else "FAIL", "live", "TLS self-test (game's certificate)", _last(out),
              "sc_lmcert.py status (the game copy must equal lm.crt)")
        brg, blog = S.start_logged(S.BRIDGE_CMD, "bridge", "verify_bridge.log", env=env)
        end = time.monotonic() + 10
        while time.monotonic() < end and not S.listening("udp", C.PORT_TEE_UDP) and brg.poll() is None:
            time.sleep(0.25)
        if not S.listening("udp", C.PORT_TEE_UDP):
            time.sleep(0.5)
            R.add("FAIL", "live", "bridge listening", "not on UDP 61700; log: " + S.tail(blog, 5).strip()[-240:])
            return
        R.add("PASS", "live", "bridge listening", "UDP 61700 (%s)" % os.path.basename(S.BRIDGE_SCRIPT))
        ok, msg = S.selftest(expect_zero=True)
        R.add("PASS" if ok else "FAIL", "live", "bridge -> SimHub packet", msg)
        if os.path.basename(S.BRIDGE_SCRIPT).lower() in ("lm_simhub3t.py", "lm_simhub4t.py"):
            rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                rx.bind(("127.0.0.1", C.PORT_PLUGIN_UDP))
                rx.settimeout(0.3)
                tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                probe = b'{"t": 0, "ev": 14, "name": "verify_probe", "m": [], "v": []}'
                got = None
                end = time.monotonic() + 2
                while time.monotonic() < end and got != probe:
                    tx.sendto(probe, ("127.0.0.1", C.PORT_TEE_UDP))
                    try:
                        got, _ = rx.recvfrom(4096)
                    except socket.timeout:
                        pass
                tx.close()
                R.add("PASS" if got == probe else "FAIL", "live", "tee -> plugin copy (UDP 61701)",
                      "byte-for-byte copy received" if got == probe else "no copy within 2 s")
            except OSError as e:
                R.add("WARN", "live", "tee -> plugin copy (UDP 61701)", "port busy (%s)" % e)
            finally:
                rx.close()
            if os.path.basename(S.BRIDGE_SCRIPT).lower() == "lm_simhub4t.py":
                tap_copies(R)
    finally:
        for p, n in ((brg, "bridge"), (srv, "capture server")):
            if p is not None:
                S.stop_proc(p, n)
        R.add("INFO", "live", "logs", verify_dir)


def _read_logs(launch_dir, name):
    out = []
    for p in (os.path.join(launch_dir, name + ".1"), os.path.join(launch_dir, name)):
        if os.path.isfile(p):
            with open(p, errors="replace") as f:
                out += f.read().splitlines()
    return out


def last_game_contact(launch_dir):
    """Epoch seconds of the newest capture-server line showing the game connected (GetIdentification, stream
    opened or a 1.0.x unary call), or None. Lines start with "YYYY-MM-DD HH:MM:SS"."""
    newest = None
    for x in _read_logs(launch_dir, "capture_server.log"):
        if "GetIdentification" in x or "stream opened" in x or "unary call:" in x:
            try:
                newest = time.mktime(time.strptime(x[:19], "%Y-%m-%d %H:%M:%S"))
            except ValueError:
                pass
    return newest


def dbox_initialized(game_log):
    """SA-3 (2026-12-05): the game writes '<DBOX Initialized> DBOX successfully initialized' to Game.log when it
    starts its D-BOX (LiveMotion) side (Observed in LIVE and PTU logs). The 'D-BOX: running.' strings from the
    exe were never seen in Game.log. -> the line's time stamp, "" when the log has no such line, None without log."""
    try:
        with open(game_log, errors="replace") as f:
            for line in f:
                if "DBOX successfully initialized" in line:
                    return line[1:25] if line.startswith("<") else line[:24]
    except OSError:
        return None
    return ""


def last_session(R, launch_dir):
    """Read the capture-server and bridge logs of the last start (sc_start.py / sc_start_win.py)."""
    cap = _read_logs(launch_dir, "capture_server.log")
    if not cap:
        R.add("WARN", "session", "capture server log", "none in %s" % launch_dir,
              "start the game from the menu entry / shortcut, fly, then run --last-session")
        return
    starts = [i for i, x in enumerate(cap) if "listening on 127.0.0.1:61666" in x]
    cap = cap[starts[-1]:] if starts else cap
    R.add("INFO", "session", "last start", cap[0][:19] if cap else "?")
    ident = [x for x in cap if "GetIdentification" in x]
    # connector 1.0.0.20036 (D-BOX Motion Core 11.6.0) makes one unary call per request: no GetIdentification,
    # no "stream opened" (CN-6 2026-12-05: --last-session said FAIL although the tee had rx=14166)
    unary = [x for x in cap if "unary call:" in x]
    style = "connector 2.0 stream" if ident else "connector 1.0.x unary calls" if unary else ""
    R.add("PASS" if (ident or unary) else "FAIL", "session", "game connected",
          ("yes (%s)" % style) if style else "no: the game did not reach the capture server",
          "certificate (sc_lmcert.py status) and the D-BOX connector log")
    opened = any("stream opened" in x for x in cap) or any("unary call: post_event" in x for x in cap)
    R.add("PASS" if opened else "FAIL", "session", "telemetry arriving", "yes" if opened else "no")
    closed = [x for x in cap if "posts per event:" in x]
    if not closed and any("unary call: stop" in x for x in cap):
        R.add("INFO", "session", "stream end", "the connector sent Stop (1.0.x style: no per-event counts; see tee rx below)")
        closed = None
    if closed:
        try:
            d = ast.literal_eval(closed[-1].split("posts per event:", 1)[1].strip())
            frames = d.get(3, 0)
            R.add("PASS" if frames else "WARN", "session", "vehicle frames (ev3)", "%d frames; events %s" % (
                frames, ", ".join("%s:%s" % kv for kv in sorted(d.items()))),
                "sit in a ship's pilot seat with the engines on")
        except (ValueError, SyntaxError):
            R.add("INFO", "session", "posts per event", closed[-1][-120:])
    elif closed is not None:
        R.add("INFO", "session", "stream end", "not closed yet (session still running?)")
    brg = _read_logs(launch_dir, "bridge.log")
    marks = [i for i, x in enumerate(brg) if "tee: UDP" in x or "bridge v3: UDP" in x]
    if marks:
        brg = brg[marks[-1]:]
    act = [x for x in brg if "active=1 seat=1" in x]
    R.add("PASS" if act else "WARN", "session", "bridge saw you seated with motion",
          "%d status lines with active=1 seat=1" % len(act), "sit in the pilot seat (seat gate)")
    tee = [x for x in brg if " tee: rx=" in x]
    if tee:
        R.add("INFO", "session", "tee", tee[-1].split(" tee: ", 1)[1])


def yawvr_checks(R, fix):
    """Y6 (session 57): the YawVR GameLink output, checked only when it is an installed motion output
    (config.json motion_outputs). Uses only runtime files (scm_output, scm_taps) and the installer's
    plugin record, so it works from the Linux repository and the Windows install folder. fix = the
    installer command shown with a problem."""
    try:
        import scm_output as O
        import scm_taps as T
    except Exception as e:  # noqa: BLE001  older install without the YawVR output
        R.add("INFO", "yawvr", "YawVR output", "not part of this install (%s)" % e)
        return
    outs = O.installed()
    if "yawvr" not in outs:
        R.add("INFO", "yawvr", "YawVR output", "not installed (motion outputs: %s)" % ", ".join(O.NAMES.get(o, o) for o in outs))
        return
    R.add("INFO", "yawvr", "YawVR output", "installed, EARLY ALPHA (motion outputs: %s)" % ", ".join(O.NAMES.get(o, o) for o in outs))
    rec_path = os.path.join(O.config_dir(), "yawvr_plugin.json")
    try:
        import json
        with open(rec_path, encoding="utf-8") as f:
            rec = json.load(f)
        rec = rec if isinstance(rec, dict) else {}
    except (OSError, ValueError):
        rec = {}
    dest = rec.get("dest") or ""
    if not dest:
        R.add("FAIL", "yawvr", "GameLink plugin", "no install record (%s)" % rec_path, fix)
    elif not os.path.isfile(dest):
        R.add("FAIL", "yawvr", "GameLink plugin", "missing: %s (GameLink update or reinstall?)" % dest, fix)
    elif C.sha256(dest) != rec.get("sha256"):
        R.add("FAIL", "yawvr", "GameLink plugin", "changed since the install: %s" % dest, fix)
    else:
        R.add("PASS", "yawvr", "GameLink plugin", "%s (plugin %s)" % (dest, rec.get("version", "?")))
    taps, notes = T.load()
    t = next((x for x in taps if x["name"] == "yawvr" and x.get("motion")), None)
    motion_dir = getattr(T, "motion_taps_dir", None)
    if not t:
        why = [n for n in notes if "yawvr.json" in n]
        R.add("FAIL", "yawvr", "YawVR tap", (why[0] if why else "no motion tap named yawvr"), fix)
    elif motion_dir and os.path.dirname(os.path.abspath(t["file"])) != os.path.abspath(motion_dir()):
        R.add("WARN", "yawvr", "YawVR tap", "UDP %d, but still in %s: a version without the YawVR output would "
              "send it motion next to SimHub" % (t["port"], t["file"]), fix + " (moves it to taps.d/motion)")
    else:
        R.add("PASS", "yawvr", "YawVR tap", "UDP %d, motion tap (%s)" % (t["port"], t["file"]))
    act, why = O.read_active(default=outs[0])
    ok = act == "off" or act in outs
    R.add("PASS" if ok else "WARN", "yawvr", "active motion output", "%s (%s)" % (O.NAMES.get(act, act), why),
          "switch with sc_output.py %s" % " | ".join(list(outs) + ["off"]))
    if hasattr(O, "read_routes"):          # 0.3.1 routing matrix
        routes, rwhy = O.read_routes(default=outs[0])
        state, extra = "PASS", ""
        if routes.get("yawvr") == "haptics" and O.plugin_version() < O.ROUTE_MIN_PLUGIN:
            state, extra = "WARN", "; vibration only needs plugin 0.4+ (the bridge sends GameLink nothing meanwhile)"
        if "not allowed" in rwhy:          # a hand-edited file asked for motion on both
            state, extra = "WARN", extra + "; the file asked for motion on both programs: SimHub keeps it, GameLink vibration only"
        R.add(state, "yawvr", "motion routing", O.routes_text(routes, outs) + extra,
              "change with the Motion output card or sc_output.py set simhub=... yawvr=...")
