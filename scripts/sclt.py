#!/usr/bin/env python3
"""sclt: Star Citizen local telemetry (LT) reader, shared by the MFD, the LT recorder and the bridge tee.

The game streams `TelemetryStreamResponse` frames over gRPC on 127.0.0.1:2942 (enable it with
GRPC_CLIENT_SERVER_ENABLED=true on 4.10.3, server.game.telemetry.enabled=1 in user.cfg on 5.0). The game
offers no reflection, so field names come from our own schema `sc_lt.proto`, compiled to `sc_lt.desc`
(a FileDescriptorSet) that ships next to this file. Read-only: this module never sends game actions.

What it gives:
  load()                 the schema (protobuf required; grpc is not)
  decode(raw)            bytes -> message (fixed32 fields are floats: no 2139095039 artefact)
  flatten(msg)           message -> {"vehicle.state.flight.instruments.speed": 12.3, ...}
  unknown(msg)           fields the schema does not know (empty list = schema complete for that build)
  fields()               one record per flat key (type, enum names, 5.0 flag) for catalogs and pickers
  Client(on_frame)       background stream with the stale / reopen / reconnect rules below
  Latest                 thread-safe latest frame, None when stale

Stream rules (MFD50-1): a frame older than STALE_S (3 s) is stale; a stream silent for SILENCE_S (10 s) is
reopened (the game only starts sending after the player spawns); connection errors retry after 1, 2, 4,
5, 5 ... s. The channel never uses an HTTP proxy.

Flat keys: the schema path with dots. Absent fields have no key ("no value", never 0), with proto3's
rule that a plain scalar inside a present message is its default (0 / false / ""). Fields marked
optional in the schema (gear, vtol, the 5.0 fields) have a key only when sent. Bools are 0 / 1, enums
their number. Floats are rounded to float32 precision (7 significant digits); FLT_MAX ("no value", e.g.
altitude in space) gives no key. Repeated fields add:
  <path>#count                      number of entries
  <path>.<i>.<field>                each entry (0-based)
  <path>#<bool field>               how many entries have that bool set (weapons#ready_to_fire)
  <path>.<type name>[.<field>]      entries keyed by their enum `type` (countermeasures.decoy.amount,
                                    events.events.enter_seat)

CLI: sclt.py probe | watch | decode FILE | fields | version     (python3 sclt.py -h)
"""
import argparse
import base64
import json
import math
import os
import sys
import threading
import time

VERSION = "1.0.0"
SCHEMA_VERSION = 1
PACKAGE = "sc.game.telemetry.v1"
RESPONSE = PACKAGE + ".TelemetryStreamResponse"
METHOD = "/" + PACKAGE + ".GameTelemetryService/TelemetryStream"
HOST, PORT = "127.0.0.1", 2942
LOOPBACK = ("127.0.0.1", "localhost", "::1")   # the only hosts the client connects to
STALE_S = 3.0
SILENCE_S = 10.0
BACKOFF_S = (1.0, 2.0, 4.0, 5.0)
NO_VALUE = 1e37            # |float| at or above this = FLT_MAX sentinel = no value
DESC_NAME = "sc_lt.desc.b64"     # base64 of the compiled FileDescriptorSet (text, so every packaging rule accepts it)

# Paths that only the 5.0 schema has (field table Table 2b). Shown with a "5.0" badge until seen.
FIVE_O = (
    "vehicle.state.manufacturer", "vehicle.state.doors", "vehicle.state.shields", "vehicle.state.health",
    "vehicle.state.master_mode", "vehicle.state.flight.state.transformation",
    "vehicle.state.flight.settings.flight_light_amplification", "vehicle.state.flight.instruments.quantum_fuel",
    "vehicle.state.flight.instruments.boost.critical", "weapons.settings.fallback_convergence_distance",
    "weapons.preset_name", "actor.vitals.intoxication_level", "actor.environment.ambient_radiation_rate",
    "force_feedback", "turret.light_amplification",
)

_schema = None
_schema_lock = threading.Lock()


class SchemaError(RuntimeError):
    pass


def desc_path():
    """The descriptor file: env SC_LT_DESC (a .desc or .desc.b64 file), else sc_lt.desc.b64 next to this module."""
    return os.environ.get("SC_LT_DESC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), DESC_NAME)


def read_desc(path):
    """Descriptor bytes from a binary .desc or a base64 .desc.b64 file."""
    with open(path, "rb") as fh:
        data = fh.read()
    if path.endswith(".b64"):
        data = base64.b64decode(b"".join(data.split()), validate=True)
    return data


def load(path=None):
    """-> (pool, response class). Cached. Raises SchemaError (protobuf missing, file missing or broken)."""
    global _schema
    with _schema_lock:
        if _schema is not None and path is None:
            return _schema
        try:
            from google.protobuf import descriptor_pb2, descriptor_pool
        except ImportError as exc:
            raise SchemaError("python protobuf is not installed (Arch: pacman -S python-protobuf; "
                              "Windows: pip install protobuf)") from exc
        path = path or desc_path()
        try:
            fds = descriptor_pb2.FileDescriptorSet.FromString(read_desc(path))
            pool = descriptor_pool.DescriptorPool()
            for f in fds.file:
                pool.Add(f)
            desc = pool.FindMessageTypeByName(RESPONSE)
        except (OSError, Exception) as exc:  # noqa: BLE001  any parse error = unusable file
            raise SchemaError("LT schema %s not usable: %s" % (path, exc)) from exc
        cls = _message_class(desc)
        result = (pool, cls)
        if path == desc_path():
            _schema = result
        return result


def _message_class(desc):
    from google.protobuf import message_factory
    if hasattr(message_factory, "GetMessageClass"):
        return message_factory.GetMessageClass(desc)
    return message_factory.MessageFactory(desc.file.pool).GetPrototype(desc)   # protobuf < 4.21


def decode(raw, cls=None):
    """bytes -> TelemetryStreamResponse. Raises ValueError for bytes that are not a frame."""
    cls = cls or load()[1]
    msg = cls()
    try:
        msg.ParseFromString(bytes(raw))
    except Exception as exc:  # noqa: BLE001  DecodeError and friends
        raise ValueError("not an LT frame: %s" % exc) from exc
    return msg


# ---- flattening -------------------------------------------------------------------------------------

def _repeated(f):
    if hasattr(f, "is_repeated"):
        return f.is_repeated
    return f.label == f.LABEL_REPEATED


def _has_presence(f):
    if hasattr(f, "has_presence"):
        return f.has_presence
    return f.type == f.TYPE_MESSAGE or f.containing_oneof is not None


def _enum_prefix(enum_desc):
    names = [v.name for v in enum_desc.values]
    pre = os.path.commonprefix(names)
    return pre[:pre.rfind("_") + 1] if "_" in pre else ""


def enum_name(enum_desc, number):
    """Display name of an enum value: DEPLOYMENT_STATE_DEPLOYED -> DEPLOYED. Unknown numbers -> str(number)."""
    val = enum_desc.values_by_number.get(int(number))
    if val is None:
        return str(number)
    return val.name[len(_enum_prefix(enum_desc)):]


def _f32(v):
    if not isinstance(v, float):
        return v
    if not math.isfinite(v) or abs(v) >= NO_VALUE:
        return None
    return float("%.7g" % v)


def _scalar(f, v):
    if f.type == f.TYPE_BOOL:
        return 1 if v else 0
    if f.type in (f.TYPE_FLOAT, f.TYPE_DOUBLE):
        return _f32(v)
    return v


def flatten(msg, prefix="", out=None):
    """Message -> flat dict (see module doc)."""
    out = {} if out is None else out
    for f in msg.DESCRIPTOR.fields:
        path = prefix + f.name
        if _repeated(f):
            vals = getattr(msg, f.name)
            out[path + "#count"] = len(vals)
            if f.type != f.TYPE_MESSAGE:
                for i, v in enumerate(vals):
                    v = _scalar(f, v)
                    if v is not None:
                        out["%s.%d" % (path, i)] = v
                continue
            sub = f.message_type
            bools = [g for g in sub.fields if g.type == g.TYPE_BOOL and not _repeated(g)]
            for g in bools:
                out[path + "#" + g.name] = sum(1 for e in vals if getattr(e, g.name))
            typed = sub.fields_by_name.get("type")
            typed = typed if typed is not None and typed.enum_type is not None and not _repeated(typed) else None
            for i, e in enumerate(vals):
                flatten(e, "%s.%d." % (path, i), out)
                if typed is not None:
                    tname = enum_name(typed.enum_type, getattr(e, "type")).lower()
                    out["%s.%s" % (path, tname)] = 1
                    keyed = {}
                    flatten(e, "", keyed)
                    for k2, v2 in keyed.items():
                        if k2 != "type":
                            out["%s.%s.%s" % (path, tname, k2)] = v2
            continue
        if f.type == f.TYPE_MESSAGE:
            if msg.HasField(f.name):
                flatten(getattr(msg, f.name), path + ".", out)
            continue
        if _has_presence(f) and not msg.HasField(f.name):
            continue
        v = _scalar(f, getattr(msg, f.name))
        if v is not None:
            out[path] = v
    return out


def unknown(msg, prefix=""):
    """-> list of (path, field number, wire type) the schema does not describe (also wrong wire types)."""
    found = []
    try:
        from google.protobuf import unknown_fields
        for uf in unknown_fields.UnknownFieldSet(msg):
            found.append((prefix.rstrip(".") or "(top)", uf.field_number, uf.wire_type))
    except ImportError:                       # protobuf < 4.24
        for num, wire, _data in getattr(msg, "UnknownFields", lambda: [])():
            found.append((prefix.rstrip(".") or "(top)", num, wire))
    for f in msg.DESCRIPTOR.fields:
        if f.type != f.TYPE_MESSAGE:
            continue
        if _repeated(f):
            for i, e in enumerate(getattr(msg, f.name)):
                found += unknown(e, "%s%s.%d." % (prefix, f.name, i))
        elif msg.HasField(f.name):
            found += unknown(getattr(msg, f.name), prefix + f.name + ".")
    return found


# ---- field records (catalogs, configurators) -----------------------------------------------------------

def _ftype(f):
    if f.type == f.TYPE_STRING:
        return "string"
    if f.type in (f.TYPE_FLOAT, f.TYPE_DOUBLE):
        return "float"
    return "int"


def _label(path):
    words = path.replace("#", " ").replace(".", " ").replace("_", " ").split()
    drop = {"vehicle", "state", "flight", "settings", "instruments", "actor", "vitals", "weapons", "events"}
    keep = [w for w in words if w not in drop] or words[-1:]
    return " ".join(keep).capitalize()


def _five_o(path):
    return any(path == p or path.startswith(p + ".") or path.startswith(p + "#") for p in FIVE_O)


def fields():
    """-> list of {key, label, type, enum?, optional, game_min, kind} for every flat key (index entries
    <path>.<i>.* are left out; keyed-by-type entries are listed)."""
    _pool, cls = load()
    out = []

    def rec(key, f, **extra):
        r = {"key": key, "label": _label(key), "type": _ftype(f) if f is not None else "int",
             "optional": bool(f is not None and _has_presence(f) and f.type != f.TYPE_MESSAGE),
             "game_min": "5.0" if _five_o(key) else "4.10", "source": "LT",
             "kind": "event" if key.startswith("events.") else "state"}
        if f is not None and f.type == f.TYPE_ENUM:
            r["enum"] = [{"value": v.number, "name": enum_name(f.enum_type, v.number)}
                         for v in f.enum_type.values if v.number != 0]
        if f is not None and f.type == f.TYPE_BOOL:
            r["enum"] = [{"value": 0, "name": "off"}, {"value": 1, "name": "on"}]
        r.update(extra)
        out.append(r)

    def walk(desc, prefix):
        for f in desc.fields:
            path = prefix + f.name
            if _repeated(f):
                rec(path + "#count", None, label=_label(path) + " count")
                if f.type != f.TYPE_MESSAGE:
                    continue
                sub = f.message_type
                for g in sub.fields:
                    if g.type == g.TYPE_BOOL and not _repeated(g):
                        rec(path + "#" + g.name, None, label=_label(path) + " " + g.name.replace("_", " ") + " count")
                typed = sub.fields_by_name.get("type")
                if typed is not None and typed.enum_type is not None:
                    for v in typed.enum_type.values:
                        if v.number == 0:
                            continue
                        tname = enum_name(typed.enum_type, v.number).lower()
                        rec("%s.%s" % (path, tname), None, label=_label(path) + " " + tname.replace("_", " "),
                            enum=[{"value": 1, "name": "present"}])
                        for g in sub.fields:
                            if g.name != "type" and g.type != g.TYPE_MESSAGE:
                                rec("%s.%s.%s" % (path, tname, g.name), g)
                continue
            if f.type == f.TYPE_MESSAGE:
                walk(f.message_type, path + ".")
                continue
            rec(path, f)

    walk(cls.DESCRIPTOR, "")
    return out


# ---- latest frame + client ------------------------------------------------------------------------------

class Latest:
    """Latest flat frame, thread-safe. get() -> None when there is no frame or it is older than STALE_S."""

    def __init__(self, stale_s=STALE_S, clock=time.monotonic):
        self.stale_s, self.clock = stale_s, clock
        self.lock = threading.Lock()
        self.flat, self.stamp, self.frames = {}, None, 0

    def update(self, flat):
        with self.lock:
            self.flat, self.stamp = flat, self.clock()
            self.frames += 1

    def age(self):
        with self.lock:
            return None if self.stamp is None else self.clock() - self.stamp

    def fresh(self):
        age = self.age()
        return age is not None and age <= self.stale_s

    def get(self, key, default=None):
        with self.lock:
            if self.stamp is None or self.clock() - self.stamp > self.stale_s:
                return default
            return self.flat.get(key, default)

    def snapshot(self):
        """-> dict (empty when stale)."""
        with self.lock:
            if self.stamp is None or self.clock() - self.stamp > self.stale_s:
                return {}
            return dict(self.flat)


class Client(threading.Thread):
    """Reads the stream in the background. on_frame(msg, raw_bytes, epoch_time) is called for every frame;
    on_status(text) when the link changes ('connecting', 'open', 'silent, reopening', 'error: ...').
    A callback that raises is counted and never stops the reader. stop() ends it within ~1 s."""

    def __init__(self, on_frame, on_status=None, host=HOST, port=PORT, silence_s=SILENCE_S, backoff=BACKOFF_S,
                 name="sc-lt"):
        super().__init__(daemon=True, name=name)
        if host not in LOOPBACK:
            raise ValueError("LT is local only: host must be one of %s, not %r" % (", ".join(LOOPBACK), host))
        self.on_frame, self.on_status = on_frame, on_status
        self.target = ("[%s]:%d" if ":" in host else "%s:%d") % (host, int(port))
        self.silence_s, self.backoff = float(silence_s), tuple(backoff)
        self.running = True
        self.frames = self.bad = self.callback_errors = self.opens = 0
        self.status = "idle"
        self.last_error = ""
        self._call = None
        self._last = None
        self._lock = threading.Lock()
        self._wake = threading.Event()

    def _say(self, text):
        if text == self.status:
            return
        self.status = text
        if self.on_status:
            try:
                self.on_status(text)
            except Exception:  # noqa: BLE001
                self.callback_errors += 1

    def run(self):
        try:
            import grpc
        except ImportError:
            self.last_error = "python grpcio is not installed (Arch: pacman -S python-grpcio; Windows: pip install grpcio)"
            self._say("error: " + self.last_error)
            return
        try:
            _pool, cls = load()
        except SchemaError as exc:
            self.last_error = str(exc)
            self._say("error: " + self.last_error)
            return
        watchdog = threading.Thread(target=self._watch, daemon=True, name=self.name + "-watch")
        watchdog.start()
        attempt = 0
        while self.running:
            channel = grpc.insecure_channel(self.target, options=[("grpc.enable_http_proxy", 0),
                                                                  ("grpc.max_receive_message_length", 4 << 20)])
            try:
                call = channel.unary_stream(METHOD, request_serializer=lambda _req: b"",
                                            response_deserializer=lambda b: b)(None)
                with self._lock:
                    self._call, self._last = call, time.monotonic()
                self.opens += 1
                self._say("connecting")
                for raw in call:
                    now = time.time()
                    with self._lock:
                        self._last = time.monotonic()
                    attempt = 0
                    self._say("open")
                    try:
                        msg = decode(raw, cls)
                    except ValueError:
                        self.bad += 1
                        continue
                    self.frames += 1
                    try:
                        self.on_frame(msg, raw, now)
                    except Exception:  # noqa: BLE001  a consumer error must not end the stream
                        self.callback_errors += 1
                    if not self.running:
                        break
                if self.running:
                    self._say("ended, reopening")
            except grpc.RpcError as exc:
                code = exc.code() if hasattr(exc, "code") else None
                if code == grpc.StatusCode.CANCELLED and self.running:
                    self._say("silent, reopening")
                elif self.running:
                    self.last_error = "%s %s" % (getattr(code, "name", code), (exc.details() or "")[:120]
                                                 if hasattr(exc, "details") else "")
                    self._say("error: " + self.last_error.strip())
            finally:
                with self._lock:
                    self._call = None
                channel.close()
            if not self.running:
                break
            delay = self.backoff[min(attempt, len(self.backoff) - 1)] if self.backoff else 1.0
            attempt += 1
            self._wake.wait(delay)
            self._wake.clear()
        self._say("stopped")

    def _watch(self):
        while self.running:
            time.sleep(0.5)
            with self._lock:
                call, last = self._call, self._last
            if call is not None and last is not None and time.monotonic() - last > self.silence_s:
                with self._lock:
                    self._last = time.monotonic()
                call.cancel()

    def stop(self, timeout=2.0):
        self.running = False
        self._wake.set()
        with self._lock:
            call = self._call
        if call is not None:
            call.cancel()
        if self.is_alive() and self is not threading.current_thread():
            self.join(timeout)


# ---- recordings ------------------------------------------------------------------------------------------

RAW_KEYS = ("raw_b64", "raw", "b64", "frame_b64", "bytes", "data")
TIME_KEYS = ("t", "time", "ts", "rx", "t_rx", "epoch")


def raw_of(rec, keys=RAW_KEYS):
    """Raw frame bytes from one recorder NDJSON record (any of keys, base64), else None."""
    if not isinstance(rec, dict):
        return None
    for k in keys:
        v = rec.get(k)
        if isinstance(v, str) and v:
            try:
                return base64.b64decode(v, validate=True)
            except ValueError:
                continue
    return None


def _find_raw_key(rec, cls, prefix=""):
    """The record key (dotted for nested objects) whose base64 string parses as an LT frame with a known
    top-level section, else None. Used when a recorder file names its raw field differently."""
    if not isinstance(rec, dict):
        return None
    for k, v in rec.items():
        if isinstance(v, dict):
            found = _find_raw_key(v, cls, prefix + k + ".")
            if found:
                return found
        if not isinstance(v, str) or len(v) < 8:
            continue
        try:
            msg = decode(base64.b64decode(v, validate=True), cls)
        except ValueError:
            continue
        if msg.ListFields():
            return prefix + k
    return None


def _get(rec, dotted):
    for part in dotted.split("."):
        if not isinstance(rec, dict):
            return None
        rec = rec.get(part)
    return rec


def time_of(rec):
    for k in TIME_KEYS:
        v = rec.get(k) if isinstance(rec, dict) else None
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return None


def read_recording(path):
    """Yields (time or None, raw bytes) for every frame line of a recorder file (.ndjson, .ndjson.xz/.gz)."""
    opener = open
    if path.endswith(".xz"):
        import lzma
        opener = lzma.open
    elif path.endswith(".gz"):
        import gzip
        opener = gzip.open
    cls = load()[1]
    key = None
    with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if key is None:
                key = next((k for k in RAW_KEYS if isinstance(rec.get(k), str)), None) or _find_raw_key(rec, cls)
                if key is None:
                    continue
            v = _get(rec, key)
            if not isinstance(v, str):
                continue
            try:
                raw = base64.b64decode(v, validate=True)
            except ValueError:
                continue
            yield time_of(rec), raw


def decode_report(path, out=None, changes=False, max_changes=0):
    """Named decode of a recording. -> dict summary: frames, bad, paths {key: {n, first, last, changes,
    values (up to 8 distinct)}}, unknown {(path, num, wire): count}. out: write {"t", "lt"} lines."""
    _pool, cls = load()
    summary = {"frames": 0, "bad": 0, "t0": None, "t1": None, "paths": {}, "unknown": {}, "change_log": []}
    prev = {}
    wr = open(out, "w", encoding="utf-8") if out else None
    try:
        for t, raw in read_recording(path):
            try:
                msg = decode(raw, cls)
            except ValueError:
                summary["bad"] += 1
                continue
            summary["frames"] += 1
            if t is not None:
                summary["t0"] = t if summary["t0"] is None else summary["t0"]
                summary["t1"] = t
            flat = flatten(msg)
            for u in unknown(msg):
                summary["unknown"][u] = summary["unknown"].get(u, 0) + 1
            keys = set(flat) | set(prev)
            for k in keys:
                v = flat.get(k)
                p = summary["paths"].setdefault(k, {"n": 0, "first": v, "last": None, "changes": 0, "values": []})
                if v is not None:
                    p["n"] += 1
                    p["last"] = v
                    if v not in p["values"] and len(p["values"]) < 8:
                        p["values"].append(v)
                if k in prev and prev.get(k) != v:
                    p["changes"] += 1
                    if changes and (not max_changes or len(summary["change_log"]) < max_changes):
                        rel = (t - summary["t0"]) if (t is not None and summary["t0"] is not None) else None
                        summary["change_log"].append((rel, k, prev.get(k), v))
            prev = flat
            if wr:
                wr.write(json.dumps({"t": t, "lt": flat}, separators=(",", ":")) + "\n")
    finally:
        if wr:
            wr.close()
    return summary


def build_desc():
    """Compile sc_lt.proto (next to this file) into sc_lt.desc.b64. Developers only (pip install grpcio-tools)."""
    import tempfile
    try:
        from grpc_tools import protoc
    except ImportError:
        print("needs grpcio-tools (pip install grpcio-tools)", file=sys.stderr)
        return 2
    here = os.path.dirname(os.path.abspath(__file__))
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "sc_lt.desc")
        rc = protoc.main(["protoc", "-I" + here, "--include_imports", "--descriptor_set_out=" + out,
                          os.path.join(here, "sc_lt.proto")])
        if rc:
            return rc
        with open(out, "rb") as fh:
            data = base64.b64encode(fh.read()).decode()
    text = "\n".join(data[i:i + 76] for i in range(0, len(data), 76)) + "\n"
    with open(os.path.join(here, DESC_NAME), "w", encoding="ascii", newline="\n") as fh:
        fh.write(text)
    print("wrote %s" % os.path.join(here, DESC_NAME))
    return 0


# ---- CLI ---------------------------------------------------------------------------------------------------

def _print_summary(s, show_static=True):
    span = (s["t1"] - s["t0"]) if s["t0"] is not None and s["t1"] is not None else None
    print("frames %d, undecodable %d%s" % (s["frames"], s["bad"],
                                          ", %.1f s, %.1f fps" % (span, s["frames"] / span) if span else ""))
    print("\n%-62s %7s %7s  values" % ("field", "frames", "changes"))
    for k in sorted(s["paths"]):
        p = s["paths"][k]
        if not show_static and not p["changes"]:
            continue
        vals = ", ".join(str(v) for v in p["values"])
        print("%-62s %7d %7d  %s" % (k, p["n"], p["changes"], vals[:60]))
    print("\nunknown fields (schema does not describe them):", "none" if not s["unknown"] else "")
    for (path, num, wire), n in sorted(s["unknown"].items()):
        print("  %s  field %d  wire type %d  in %d frames" % (path, num, wire, n))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sclt.py", description="Star Citizen local telemetry reader (read-only)")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("probe", help="is port 2942 open, does a frame arrive (10 s)")
    p.add_argument("--port", type=int, default=PORT)
    p.add_argument("--wait", type=float, default=10.0)
    p = sub.add_parser("watch", help="print changed fields live (Ctrl+C ends)")
    p.add_argument("--port", type=int, default=PORT)
    p.add_argument("--filter", default="", help="only keys containing this text")
    p = sub.add_parser("decode", help="named decode of a recorder file")
    p.add_argument("file")
    p.add_argument("--changed", action="store_true", help="list only fields that changed")
    p.add_argument("--changes", type=int, default=0, metavar="N", help="also print the first N changes with times")
    p.add_argument("--out", help="write one {t, lt} JSON line per frame")
    p.add_argument("--json", action="store_true", help="summary as JSON")
    sub.add_parser("fields", help="list every field the schema gives (key, type, 5.0 flag)")
    sub.add_parser("version")
    sub.add_parser("build-desc", help="developers: compile sc_lt.proto into sc_lt.desc.b64 (needs grpcio-tools)")
    a = ap.parse_args(argv)
    if a.cmd == "build-desc":
        return build_desc()
    if a.cmd == "version":
        print("sclt %s, schema %d, %s" % (VERSION, SCHEMA_VERSION, desc_path()))
        return 0
    if a.cmd == "fields":
        for r in fields():
            enum = (" [" + " ".join("%s=%s" % (e["value"], e["name"]) for e in r["enum"]) + "]") if r.get("enum") else ""
            print("%-66s %-6s %-4s%s" % (r["key"], r["type"], r["game_min"], enum))
        return 0
    if a.cmd == "decode":
        s = decode_report(a.file, out=a.out, changes=bool(a.changes), max_changes=a.changes)
        if a.json:
            s2 = dict(s, unknown=[{"path": k[0], "field": k[1], "wire": k[2], "frames": n} for k, n in s["unknown"].items()])
            print(json.dumps(s2, indent=1, default=str))
        else:
            _print_summary(s, show_static=not a.changed)
            for rel, k, old, new in s["change_log"]:
                print("%9s  %-60s %s -> %s" % ("%.1f" % rel if rel is not None else "?", k, old, new))
        return 0 if s["frames"] else 3
    if a.cmd in ("probe", "watch"):
        import socket
        sock = socket.socket()
        sock.settimeout(1.0)
        is_open = sock.connect_ex((HOST, a.port)) == 0
        sock.close()
        print("port %d: %s" % (a.port, "OPEN" if is_open else "closed"))
        if not is_open:
            print("  the game is not running, LT is not enabled, or you have not spawned yet")
            return 2
        got = threading.Event()
        prev = {}

        def on_frame(msg, raw, t):
            flat = flatten(msg)
            if a.cmd == "probe":
                if not got.is_set():
                    print("first frame: %d bytes, %d fields, sections %s" % (
                        len(raw), len(flat), ", ".join(sorted({k.split(".")[0].split("#")[0] for k in flat}))))
                    unk = unknown(msg)
                    print("unknown fields: %s" % ("none" if not unk else unk))
                got.set()
                return
            for k in sorted(set(flat) | set(prev)):
                if a.filter and a.filter not in k:
                    continue
                if flat.get(k) != prev.get(k):
                    print("%s  %-60s %s -> %s" % (time.strftime("%H:%M:%S"), k, prev.get(k), flat.get(k)))
            prev.clear()
            prev.update(flat)

        cl = Client(on_frame, on_status=lambda s: print("stream:", s), port=a.port)
        cl.start()
        try:
            if a.cmd == "probe":
                ok = got.wait(a.wait)
                if not ok:
                    print("no frame in %.0f s (spawn first; the stream starts after spawning)" % a.wait)
                return 0 if ok else 1
            while cl.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            cl.stop()
            print("frames %d, undecodable %d" % (cl.frames, cl.bad))
        return 0
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
