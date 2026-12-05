#!/usr/bin/env python3
"""sc_fake_game.py - a stand-in for Star Citizen's motion connector: connects to the capture
server the way the game does and sends telemetry, so the whole motion path (capture server ->
tee -> bridge -> SimHub, and the SC Haptics plugin copy) can be tested without the game.

  python3 tools/sc_fake_game.py                      connection test (safe, see below)
  python3 tools/sc_fake_game.py --seconds 30         ... keep sending for 30 s
  python3 tools/sc_fake_game.py --motion             known motion pattern (MOVES THE RIG)
  python3 tools/sc_fake_game.py --replay FILE.ndjson [--speed 2] --motion
                                                     replay an lmrec / Collect-logs capture
  python3 tools/sc_fake_game.py --unary              call like connector 1.0.0.20036 (safe)

What it checks, in the game's order (each stage PASS / FAIL with the likely cause):
  1 config     D-BOX's LiveMotionConnector.config (address, port, certificate name), read
               like the connector reads it. No D-BOX install: 127.0.0.1:61666, LiveMotionComm.
  2 cert       the livemotion.crt the connector trusts (LiveMotionConnector, else StarCitizen
               folder; newer HaptiSync installs have none -> ~/lm.crt, as the game then uses).
  3 connect    TCP to the address (refused = no capture server).
  4 tls        TLS handshake, the server certificate checked against that livemotion.crt and
               name (fails = the footprint and ~/lm.crt differ: T1 hypothesis B).
  5 ident      GetIdentification (the server answers like D-BOX's Motion Engine).
  6 stream     LiveMotionStream: initialize, open, register every event, start, then posts and
               heartbeats; every request must be answered.
     (--unary) unary: the same requests as one call each (Initialize, Open, RegisterEvent, Start,
               PostEvent, Stop), as D-BOX connector 1.0.0.20036 (Motion Core 11.6.0) calls.

RIG SAFETY. The default (no --motion) never reports a pilot seat: the bridge's seat gate keeps
every motion output at 0, so the platform does not move; shakers stay silent too. --motion and
--replay send a seated pilot with motion: motion cabinet OFF, SimHub motion OFF, nobody in the
rig, E-stop in reach - as for lm_replay2.py.

Where things are looked for: --drive-c (the C: root; Linux: the Star Citizen prefix's drive_c,
default from SC_GAME_PREFIX or the installer's saved choice), or give --addr / --ca / --name.
With SCM_EVENTS=1 every stage is also printed as an "@@SCM {json}" line (setup program).
Exit codes: 0 all stages passed, 1 a stage failed, 2 usage, 3 python-grpcio / protobuf missing.
"""
import argparse
import json
import math
import os
import re
import socket
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
for _d in (os.path.join(REPO, "setup", "common"), HERE):
    if os.path.isdir(_d) and _d not in sys.path:
        sys.path.insert(0, _d)
import scm_common as C  # noqa: E402

H = os.path.expanduser("~")
PORT = 61666
NAME = "LiveMotionComm"
# field type codes in register_event (the capture server only keeps them)
T_INT, T_FLOAT, T_STRING, T_XYZ, T_QUAD = 1, 3, 5, 7, 10
PILOT = 1
RESULTS = []


def stage(n, name, ok, detail, why=""):
    st = "PASS" if ok else "FAIL"
    RESULTS.append({"n": n, "stage": name, "status": st, "detail": detail, "why": why})
    print("  %s  %d %-8s %s%s" % (st, n, name, detail, ("\n            likely: " + why) if why and not ok else ""), flush=True)
    C.event("game_stage", n=n, stage=name, status=st, detail=str(detail), why=why)
    return ok


# ----------------------------------------------------------------------------- where
def saved_prefix():
    for p in (os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(H, ".config"), "sc-motion", "config.json"),):
        try:
            with open(p, encoding="utf-8") as f:
                v = json.load(f).get("game_prefix")
            if v:
                return v
        except (OSError, ValueError, AttributeError):
            pass
    return None


def default_drive_c():
    if os.environ.get("SC_CERT_DRIVE_C"):
        return os.environ["SC_CERT_DRIVE_C"]
    if os.name == "nt":
        return os.environ.get("SystemDrive", "C:") + "\\"
    prefix = os.environ.get("SC_GAME_PREFIX") or saved_prefix()
    return os.path.join(prefix, "drive_c") if prefix else None


def read_config(drive_c):
    """(host, port, name, source) from LiveMotionConnector.config, defaults where absent."""
    host, port, name, src = "127.0.0.1", PORT, NAME, "defaults (no LiveMotionConnector.config)"
    if not drive_c:
        return host, port, name, src
    p = os.path.join(C.connector_dir(drive_c), "LiveMotionConnector.config")
    if not os.path.isfile(p):
        return host, port, name, src
    t = C.read_text_any(p)

    def grab(key, pat):
        m = re.search(re.escape(key) + r"[^A-Za-z0-9.]{1,40}?(" + pat + ")", t)
        return m.group(1) if m else None
    host = grab("ReceiverIpAddress", r"\d+\.\d+\.\d+\.\d+") or host
    port = int(grab("ReceiverPort", r"\d{2,5}") or port)
    name = grab("CertificateCommonName", r"[A-Za-z0-9_.-]+") or name
    return host, port, name, p


def find_ca(drive_c):
    """The certificate the connector trusts: its LiveMotionConnector copy, else the StarCitizen
    copy, else ~/lm.crt (newer HaptiSync without a livemotion.crt)."""
    if drive_c:
        for d in (C.connector_dir(drive_c), C.game_dir(drive_c)):
            p = os.path.join(d, "livemotion.crt")
            if os.path.isfile(p):
                return p
    p = os.path.join(H, "lm.crt")
    return p if os.path.isfile(p) else None


# ----------------------------------------------------------------------------- schema
def load_schema():
    from google.protobuf import descriptor_pb2, descriptor_pool, message_factory
    cands = [os.environ.get("SC_MOTION_DESC"), os.path.join(REPO, "scripts", "motion_desc.bin"),
             os.path.join(H, "motion_desc.bin"), os.path.join(H, "sc-motion", "motion_desc.bin")]
    path = next((p for p in cands if p and os.path.isfile(p)), None)
    if not path:
        raise FileNotFoundError("motion_desc.bin not found (%s)" % ", ".join(p for p in cands if p))
    raw = open(path, "rb").read()
    fdp = descriptor_pb2.FileDescriptorProto.FromString(raw)
    pool = descriptor_pool.DescriptorPool()
    pool.AddSerializedFile(raw)

    def M(n):
        return message_factory.GetMessageClass(pool.FindMessageTypeByName(fdp.package + "." + n))
    return fdp.package, M


def kind_of(v):
    if isinstance(v, bool):
        return T_INT
    if isinstance(v, int):
        return T_INT
    if isinstance(v, float):
        return T_FLOAT
    if isinstance(v, str):
        return T_STRING
    if isinstance(v, list) and len(v) == 3:
        return T_XYZ
    if isinstance(v, list) and len(v) == 4:
        return T_QUAD
    return T_FLOAT


def set_field(ef, v):
    k = kind_of(v)
    if k == T_INT:
        if -2**31 <= int(v) < 2**31:
            ef.dataInt32 = int(v)
        else:
            ef.dataInt64 = int(v)
    elif k == T_FLOAT:
        ef.dataFloat64 = float(v)
    elif k == T_STRING:
        ef.dataString = v
    elif k == T_XYZ:
        ef.dataFloat64XYZ.x, ef.dataFloat64XYZ.y, ef.dataFloat64XYZ.z = (float(x) for x in v)
    else:
        q = ef.dataQuadFloat64
        q.frontLeft, q.frontRight, q.backLeft, q.backRight = (float(x) for x in v)


# ----------------------------------------------------------------------------- telemetry
def safe_frames(seconds, hz=100):
    """Not seated (role 0): idle global + vehicle frames. The seat gate keeps motion at 0."""
    yield 0.0, 1, [30], ["SC_FAKE_GAME"]
    n = int(seconds * hz)
    for i in range(n):
        t = i / hz
        yield t, 10, [38], [0]
        yield t, 0, [93], [0.01]
        yield t, 3, [40, 35, 9, 92, 4], [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0], 0.0, 1]


def motion_frames(seconds, hz=100):
    """A seated pilot: slow roll-rate sine (0.5 rad/s peak, 0.25 Hz), forward speed 50 m/s, a gun
    shot every second (ev5), then leaving the seat at the end."""
    yield 0.0, 1, [30], ["SC_FAKE_GAME"]
    n = int(seconds * hz)
    for i in range(n):
        t = i / hz
        roll = 0.5 * math.sin(2 * math.pi * 0.25 * t)
        yield t, 10, [38], [PILOT]
        yield t, 0, [93], [0.01]
        yield t, 3, [4, 9, 35, 40, 92], [1, [0.0, 50.0, 0.0], [0.0, roll, 0.0], [0.0, 1.0, 0.0], 0.0]
        if i % hz == hz // 2:
            yield t, 5, [104, 171], [0.0306, 1]
    yield seconds, 2, [], []


def replay_frames(path, speed):
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                p = json.loads(line)
            except ValueError:
                continue
            if not isinstance(p, dict) or not isinstance(p.get("ev"), int) or "m" not in p:
                continue
            yield float(p.get("t", 0)) / speed, p["ev"], list(p.get("m") or []), list(p.get("v") or [])


# ----------------------------------------------------------------------------- the client
def run(args):
    try:
        import grpc
        pkg, M = load_schema()
    except ImportError as e:
        print("python-grpcio / python-protobuf missing (%s)" % e)
        return 3
    except FileNotFoundError as e:
        print(e)
        return 2
    drive_c = args.drive_c or default_drive_c()
    host, port, name, src = read_config(drive_c)
    if args.addr:
        host, _, p = args.addr.rpartition(":")
        port = int(p)
    name = args.name or name
    print("Fake game: motion connector test (%s)" % ("MOTION PATTERN" if args.motion else "safe: not seated, no motion"))
    stage(1, "config", True, "%s:%d, certificate name %s (%s)" % (host, port, name, src))
    ca_path = args.ca or find_ca(drive_c)
    if not ca_path:
        stage(2, "cert", False, "no livemotion.crt and no ~/lm.crt",
              "the installer has not created the certificate pair (setup program: Install)")
        return 1
    ca = open(ca_path, "rb").read()
    stage(2, "cert", True, "trusts %s (sha256 %s…)" % (ca_path, C.sha256(ca_path)[:12]))
    try:
        socket.create_connection((host, port), timeout=3).close()
    except OSError as e:
        stage(3, "connect", False, "%s:%d: %s" % (host, port, e),
              "no capture server is listening: start the motion bridge first (control window / Start menu entry)")
        return 1
    stage(3, "connect", True, "%s:%d accepts connections" % (host, port))
    target = "%s:%d" % (host, port)
    opts = [("grpc.ssl_target_name_override", name), ("grpc.default_authority", name)]
    ch = grpc.secure_channel(target, grpc.ssl_channel_credentials(root_certificates=ca), opts)
    ser = lambda m: m.SerializeToString()   # noqa: E731
    ident_call = ch.unary_unary("/%s.LiveMotion/GetIdentification" % pkg, request_serializer=ser,
                                response_deserializer=M("IdentificationResponse").FromString)
    req = M("IdentificationRequest")()
    req.client_info.client_id = "sc-fake-game"
    req.client_info.client_type = 2
    req.client_version = "fake-1"
    try:
        r = ident_call(req, timeout=10)
    except grpc.RpcError as e:
        text = "%s %s" % (e.code(), e.details())
        tls = any(w in text.lower() for w in ("handshake", "certificate", "ssl", "tls", "verify"))
        stage(4, "tls", not tls, text if tls else "handshake ok",
              "the server's certificate is not the one the connector trusts: ~/lm.crt and the livemotion.crt "
              "copies differ (run the setup program's Install, or sc_lmcert.py repair), or another program "
              "holds the port with its own certificate (D-BOX Motion Engine)")
        if not tls:
            stage(5, "ident", False, text, "the program on the port is not our capture server")
        return 1
    stage(4, "tls", True, "server certificate accepted for %s" % name)
    stage(5, "ident", True, "%s %s (%s)" % (r.server_name, r.server_version, r.server_id))

    frames = (replay_frames(args.replay, args.speed) if args.replay else
              motion_frames(args.seconds) if args.motion else safe_frames(args.seconds))
    rid = [0]
    Req = M("LiveMotionRequest")

    def make(kind, fill=None):
        rid[0] += 1
        q = Req()
        q.request_id = rid[0]
        q.timestamp = int(time.time() * 1000)
        q.client_info.client_id = "sc-fake-game"
        q.client_info.client_type = 2
        getattr(q, kind).SetInParent()
        if fill:
            fill(getattr(q, kind))
        return q

    registered = {}
    sent = {"posts": 0, "requests": 0}

    def gen():
        for k in ("initialize", "open"):
            sent["requests"] += 1
            yield make(k)
        start = None
        for t, ev, ms, vs in frames:
            if ev not in registered:
                def reg(p, ev=ev, ms=ms, vs=vs):
                    d = p.eventDefinition
                    d.eventKey = ev
                    d.fieldCount = len(ms)
                    for i, (m, v) in enumerate(zip(ms, vs)):
                        fd = d.fieldDef.add()
                        fd.type, fd.meaning, fd.offset = kind_of(v), int(m), i * 8
                registered[ev] = ms
                sent["requests"] += 1
                yield make("register_event", reg)
                if start is None and len(registered) == 1:
                    sent["requests"] += 1
                    yield make("start")
            if start is None:
                start = time.time()
            delay = start + t - time.time()
            if delay > 0:
                time.sleep(delay)

            def post(p, ev=ev, vs=vs):
                p.eventInfo.eventKey = ev
                ed = p.eventInfo.eventData.add()
                for v in vs:
                    set_field(ed.eventField.add(), v)
                p.eventInfo.count = 1
            sent["requests"] += 1
            sent["posts"] += 1
            yield make("post_event", post)
            if sent["posts"] % 100 == 0 and not args.unary:     # connector 1.0.0.20036 sends no heartbeat
                sent["requests"] += 1
                yield make("heartbeat", lambda p: setattr(p, "client_timestamp", int(time.time() * 1000)))
        for k in (("stop",) if args.unary else ("stop", "close")):
            sent["requests"] += 1
            yield make(k)

    if args.unary:
        return run_unary(ch, pkg, gen, sent, registered, args)

    call = ch.stream_stream("/%s.LiveMotion/LiveMotionStream" % pkg, request_serializer=ser,
                            response_deserializer=M("LiveMotionResponse").FromString)
    answered, bad = 0, 0
    t0 = time.time()
    try:
        for resp in call(gen(), timeout=max(60.0, args.seconds * 3 + 60)):
            answered += 1
            if resp.result_code != 0:
                bad += 1
    except grpc.RpcError as e:
        stage(6, "stream", False, "%s %s after %d answers" % (e.code(), e.details(), answered),
              "the capture server stopped or was restarted while the stream was open")
        return 1
    finally:
        ch.close()
    ok = answered == sent["requests"] and bad == 0 and sent["posts"] > 0
    stage(6, "stream", ok, "%d posts of %d events in %.1f s; %d of %d requests answered%s" % (
        sent["posts"], len(registered), time.time() - t0, answered, sent["requests"],
        "" if not bad else ", %d with an error code" % bad),
        "the capture server did not answer every request")
    return 0 if ok else 1


# connector 1.0.0.20036 (D-BOX Motion Core 11.6.0): one unary call per request; the body is the request's
# *Param message (the LiveMotionRequest oneof field), the answer an empty message
UNARY_METHOD = {"initialize": "Initialize", "open": "Open", "register_event": "RegisterEvent", "start": "Start",
                "post_event": "PostEvent", "stop": "Stop"}


def run_unary(ch, pkg, gen, sent, registered, args):
    import grpc
    calls = {}
    answered = 0
    t0 = time.time()
    try:
        for q in gen():
            kind = q.WhichOneof(q.DESCRIPTOR.oneofs[0].name)      # the *Param field (oneof request_type)
            if kind not in calls:
                calls[kind] = ch.unary_unary("/%s.LiveMotion/%s" % (pkg, UNARY_METHOD[kind]),
                                             request_serializer=lambda m: m.SerializeToString(),
                                             response_deserializer=lambda b: b)
            calls[kind](getattr(q, kind), timeout=10)
            answered += 1
    except grpc.RpcError as e:
        stage(6, "unary", False, "%s %s after %d answers" % (e.code(), e.details(), answered),
              "the capture server does not serve connector 1.0.0.20036's unary calls (needs the capture server "
              "from 0.3.0 / 66fb2f6 or later), or it stopped")
        return 1
    finally:
        ch.close()
    ok = answered == sent["requests"] and sent["posts"] > 0
    stage(6, "unary", ok, "%d posts of %d events in %.1f s; %d of %d unary calls answered (connector 1.0.0.20036 "
          "style)" % (sent["posts"], len(registered), time.time() - t0, answered, sent["requests"]),
          "the capture server did not answer every call")
    return 0 if ok else 1


def main(argv):
    ap = argparse.ArgumentParser(prog="sc_fake_game.py", description="Stand-in for the game's motion connector.")
    ap.add_argument("--drive-c")
    ap.add_argument("--addr", help="HOST:PORT (default: from LiveMotionConnector.config)")
    ap.add_argument("--ca", help="certificate to trust (default: the connector's livemotion.crt)")
    ap.add_argument("--name", help="certificate name (default: from the config, LiveMotionComm)")
    ap.add_argument("--seconds", type=float, default=5.0)
    ap.add_argument("--motion", action="store_true", help="seated pilot with motion: MOVES THE RIG")
    ap.add_argument("--replay", help="an lmrec .ndjson capture (needs --motion)")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--json", action="store_true", help="print the stage results as JSON at the end")
    ap.add_argument("--unary", action="store_true",
                    help="call like connector 1.0.0.20036 (one unary call per request) instead of 2.0's stream")
    a = ap.parse_args(argv)
    if a.replay and not a.motion:
        print("--replay can move the rig: add --motion to confirm (motion cabinet OFF, nobody in the rig)")
        return 2
    if a.replay and not os.path.isfile(a.replay):
        print("no such file: %s" % a.replay)
        return 2
    if a.motion:
        print("RIG SAFETY: this sends a seated pilot with motion. Motion cabinet OFF, SimHub motion OFF, "
              "nobody in the rig.")
    code = run(a)
    print("RESULT: %s" % ("PASS" if code == 0 else "FAIL"), flush=True)
    C.event("game_result", code=code, stages=RESULTS)
    if a.json:
        print(json.dumps(RESULTS))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
