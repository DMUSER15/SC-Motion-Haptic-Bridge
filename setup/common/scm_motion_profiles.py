"""scm_motion_profiles.py - per-class motion profiles from YOUR base profile, for SimHub or YawVR GameLink.

One tool, two motion paths (the control window's "Motion profiles" card):
  SimHub         your exported .shmotionprofile -> one profile per class, each a COPY of yours (same
                 motion settings); only Name, ProfileId and the vehicle list (CarChoices) differ. Every
                 known vehicle id is in exactly ONE profile. You import them in SimHub and tune each class
                 by hand there.
  YawVR GameLink your exported .yawglprofile (rows on the plugin's plain inputs YawRate, PitchRate, ...)
                 -> ONE GameLink profile with a copy of every motion row per class, moved onto that class's
                 inputs (Small_PitchRate, Medium_PitchRate, ...; plugin 0.2.1). Only the class you sit in
                 carries values, so each class's rows act alone. You import it in GameLink and tune each
                 class's rows by hand there.
Nothing is written into SimHub's or GameLink's folders: files go to ~/sc-motion-profiles/<path>/ and you
import them yourself.

Classes (the same for both paths and for the YawVR plugin's VehicleClass.cs; user decision 2026-12-02):
  small (ship size 1-2), medium (3-4), large (5 and up), gravlev, ground, foot (SC_OnFoot = not seated,
  and power suits); a vehicle nothing can place (no size, SC_UnknownVehicle) = medium. Vehicle data:
  plugin/yawvr/src/vehicle_classes.json (the 332-id ship list) + the bridge's vehicles_seen.json; the
  optional motion_classes.json ("ships": {id: class}, "own_profile": [ids]) as written by tools/scm_profiles.py.

Two motion paths at once are what the checks look for:
  check_simhub(...)    an id listed in more than one SimHub profile (SimHub's choice between them is not
                       documented: Unknown which wins), ids in no profile (SimHub then keeps the LAST profile)
  check_gamelink(...)  a GameLink profile with enabled motion rows on the plain inputs AND on class inputs
                       (both would move the seat at once), and Ground rows switched on (ground data not
                       confirmed on a drive yet)
Only the Python standard library is used.
"""
import copy
import json
import os
import re
import uuid

VERSION = "1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SHIP_LIST = os.path.join(REPO, "plugin", "yawvr", "src", "vehicle_classes.json")
GAME_CODE = "External_2f10c0be-479b-4b35-8671-a1b16ce4b874"
GAME_NAME = "Star Citizen (SC Motion Bridge)"
NS = uuid.UUID("6b1d6f0e-5c4a-4e0b-9a51-3c2f8e5f0a11")   # = tools/scm_profiles.py: same ProfileIds
ON_FOOT_ID, UNKNOWN_ID = "SC_OnFoot", "SC_UnknownVehicle"
# where SimHub keeps EVERY motion profile (Observed on the user's SimHub 9.13.x, 2026-12-02): one settings file,
# plus numbered copies in PluginsData/Common/_Backups/ (MotionPlugin.GeneralSettingsV2_bN.json) that must NOT be
# counted (they would list every vehicle many times). Read-only here, never written.
SIMHUB_PROFILES_REL = os.path.join("PluginsData", "Common", "MotionPlugin.GeneralSettingsV2.json")
SKIP_DIRS = ("logs", "cache", "temp", "backups", "_backups", "motionrecords")

# key, SimHub profile name (as tools/scm_profiles.py, so a new set replaces the old one on import),
# GameLink class name (input prefix), uuid5 key (as tools/scm_profiles.py)
CLASSES = [
    ("small", "SC Ships - Small", "Small", "ship_small"),
    ("medium", "SC Ships - Medium", "Medium", "ship_medium"),
    ("large", "SC Ships - Large", "Large", "ship_large"),
    ("gravlev", "SC Gravlev", "Gravlev", "gravlev"),
    ("ground", "SC Ground Vehicles", "Ground", "ground"),
    ("foot", "SC On Foot", "OnFoot", "on_foot"),
]
KEYS = [c[0] for c in CLASSES]
UNKNOWN_CLASS = "medium"
OLD_KEYS = {"ship_small": "small", "ship_medium": "medium", "ship_large": "large", "gravlev": "gravlev",
            "ground": "ground", "on_foot": "foot"}

# YawVR plugin 0.2.1 inputs (StarCitizenPlugin.cs; tests/test_yawvr_classes.py keeps these equal)
PLAIN_MOTION = {0: "YawRate", 1: "PitchRate", 2: "RollRate", 3: "YawDelta", 5: "Surge", 6: "Sway", 7: "Heave"}
SLOTS = ["YawRate", "YawDelta", "PitchRate", "RollRate", "Surge", "Sway", "Heave"]
CLASS_BASE = 23
CLASS_ORDER = ["Small", "Medium", "Large", "Gravlev", "Ground", "OnFoot"]   # = VehicleClass 1..6
OWN_SLOTS = ["Ship1", "Ship2", "Ship3"]                                    # = VehicleClass 7..9 (plugin 0.2.2)
INPUT_ORDER = CLASS_ORDER + OWN_SLOTS
CLASS_LAST = CLASS_BASE + len(INPUT_ORDER) * len(SLOTS) - 1                # 85
PLAIN_LAST = 20                                                            # 0.1 inputs 0-20
MOTION_OUTPUTS = (0, 1, 2)                                                 # yaw, pitch, roll


class ProfileError(Exception):
    """A base profile that cannot be used (message for the user)."""


def class_input(cls_name, slot):
    return CLASS_BASE + len(SLOTS) * INPUT_ORDER.index(cls_name) + SLOTS.index(slot)


def input_name(i):
    if 0 <= i <= PLAIN_LAST:
        return ("YawRate PitchRate RollRate YawDelta Heading Surge Sway Heave VelForward VelLateral VelUp Speed Active "
                "Gain Landed Gear EnginesOn Vtol Connected VibAmp VibFreq").split()[i]
    if i in (21, 22):
        return ("Class", "ClassGain")[i - 21]
    if CLASS_BASE <= i <= CLASS_LAST:
        k = i - CLASS_BASE
        return "%s_%s" % (INPUT_ORDER[k // len(SLOTS)], SLOTS[k % len(SLOTS)])
    return "input %d" % i


# ------------------------------------------------------------------ classes
def class_of(kind, size):
    """kind + size -> class key; None when they cannot place it (the caller uses UNKNOWN_CLASS)."""
    kind = (kind or "").lower()
    if kind == "powersuit":
        return "foot"
    if kind in ("gravlev", "ground"):
        return kind
    if kind == "ship":
        try:
            size = int(size)
        except (TypeError, ValueError):
            return None
        if 1 <= size <= 2:
            return "small"
        if 3 <= size <= 4:
            return "medium"
        if size >= 5:
            return "large"
    return None


def model_of(vid):
    return (vid or "").replace("_", " ")


def config_dir():
    d = os.environ.get("SC_BRIDGE_CONFIG_DIR")
    if d:
        return d
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "sc-motion")


def _load(path, limit=32 << 20):
    if os.path.getsize(path) > limit:
        raise ValueError("file larger than %d MB" % (limit >> 20))
    with open(path, encoding="utf-8-sig") as fh:
        return json.load(fh)


def load_vehicles(ship_list=None, seen=None):
    """-> {id: (kind, size)} from the ship list and the bridge's vehicles_seen.json (list first)."""
    out = {}
    try:
        for vid, ks in (_load(ship_list or SHIP_LIST).get("vehicles") or {}).items():
            if isinstance(ks, list) and len(ks) >= 2:
                out[vid] = (ks[0], ks[1])
    except (OSError, ValueError, AttributeError):
        pass
    seen = seen or os.environ.get("LM_VEHICLES_FILE", "").strip() or os.path.join(config_dir(), "vehicles_seen.json")
    try:
        data = _load(seen)
    except (OSError, ValueError):
        data = {}
    if isinstance(data, dict):
        for vid, e in data.items():
            if vid in out or not isinstance(vid, str) or vid.startswith("DC_") or vid in (ON_FOOT_ID, UNKNOWN_ID):
                continue
            e = e if isinstance(e, dict) else {}
            out[vid] = (e.get("kind"), e.get("size"))
    return out


def load_overrides(path=None):
    """motion_classes.json (tools/scm_profiles.py format): ("ships" {id: class}, "own_profile" [ids]).
    Old class keys (ship_small, on_foot, ...) are accepted. Missing file = none."""
    path = path or os.environ.get("SC_MOTION_CLASSES", "").strip() or os.path.join(config_dir(), "motion_classes.json")
    try:
        cfg = _load(path)
    except (OSError, ValueError):
        return {}, [], None
    ships = {}
    for vid, k in (cfg.get("ships") or {}).items():
        k = OLD_KEYS.get(k, k)
        if k in KEYS:
            ships[vid] = k
    own = [v for v in (cfg.get("own_profile") or []) if isinstance(v, str) and v]
    return ships, own, path


def assign(vehicles, overrides=None, own=None):
    """-> {class key: [ids]} with every id in exactly one class (own-profile ids left out), plus the
    special ids (SC_OnFoot -> foot, SC_UnknownVehicle -> medium)."""
    overrides, own = overrides or {}, set(own or [])
    out = {k: [] for k in KEYS}
    ids = dict(vehicles)
    ids[ON_FOOT_ID] = ("special", None)
    ids[UNKNOWN_ID] = ("special", None)
    for vid in sorted(ids):
        if vid in own:
            continue
        if vid in overrides:
            k = overrides[vid]
        elif vid == ON_FOOT_ID:
            k = "foot"
        elif vid == UNKNOWN_ID:
            k = UNKNOWN_CLASS
        else:
            k = class_of(*ids[vid]) or UNKNOWN_CLASS
        out[k].append(vid)
    return out


# ------------------------------------------------------------------ SimHub
def load_simhub_base(path):
    try:
        t = _load(path)
    except (OSError, ValueError) as e:
        raise ProfileError("cannot read %s (%s)" % (path, e))
    if not isinstance(t, dict) or not isinstance(t.get("Effects"), list) or "ProfileSettings" not in t:
        raise ProfileError("%s is not a SimHub motion profile (no Effects / ProfileSettings). Export one from "
                           "SimHub: Motion -> Profiles -> Export." % os.path.basename(path))
    if t.get("GameCode") != GAME_CODE:
        raise ProfileError("%s is a profile for game %r, not Star Citizen (%s)." % (os.path.basename(path), t.get("GameCode"), GAME_CODE))
    return t


def simhub_file_name(name):
    return "Star Citizen - %s.shmotionprofile" % re.sub(r"[^A-Za-z0-9 ._()+-]+", "_", name).strip()


def build_simhub(base, vehicles=None, overrides=None, own=None):
    """-> list of (file name, profile dict): one per class + one per own-profile ship. Copies of the base."""
    vehicles = load_vehicles() if vehicles is None else vehicles
    groups = assign(vehicles, overrides, own)
    out = []

    def make(name, key, ids):
        p = copy.deepcopy(base)
        p["Name"] = name
        p["ProfileId"] = str(uuid.uuid5(NS, "sc-motion-profile/" + key))
        p["CarChoices"] = [{"CarId": i, "CarModel": model_of(i), "GameCode": GAME_CODE, "IsSet": True} for i in ids]
        p["CarChoice"] = None
        return simhub_file_name(name), p
    for key, sh_name, _gl, old in CLASSES:
        out.append(make(sh_name, old, groups[key]))
    for vid in sorted(set(own or [])):
        out.append(make("SC %s" % model_of(vid), "ship:" + vid, [vid]))
    return out


def check_simhub(profiles, vehicles=None):
    """profiles: list of (where, profile dict) - a generated set, or what scan_simhub found.
    -> dict(duplicates {id: [profile names]}, missing [ids], empty [names], count)."""
    vehicles = load_vehicles() if vehicles is None else vehicles
    where = {}
    empty = []
    for _src, p in profiles:
        name = str(p.get("Name", "?"))
        ids = [c.get("CarId") for c in (p.get("CarChoices") or []) if isinstance(c, dict) and c.get("CarId")]
        if not ids:
            empty.append(name)
        for vid in set(ids):
            where.setdefault(vid, []).append(name)
    dup = {vid: sorted(names) for vid, names in where.items() if len(names) > 1}
    want = set(vehicles) | {ON_FOOT_ID, UNKNOWN_ID}
    missing = sorted(want - set(where))
    return {"duplicates": dup, "missing": missing, "empty": sorted(empty), "count": len(profiles)}


def simhub_profiles_file(simhub_dir):
    """SimHub's own profile store in its folder, or None."""
    if not simhub_dir:
        return None
    f = os.path.join(simhub_dir, SIMHUB_PROFILES_REL)
    return f if os.path.isfile(f) else None


def scan_simhub(folder, max_files=4000):
    """Every Star Citizen motion profile (READ-ONLY): folder = SimHub's folder (then ONLY its profile store
    MotionPlugin.GeneralSettingsV2.json is read, never the _Backups copies), a single file, or a folder of exported
    profiles: any JSON object with CarChoices and a Star Citizen GameCode. -> [(file, profile)]."""
    found = []
    n = 0
    store = simhub_profiles_file(folder) if os.path.isdir(folder) else None
    if store or os.path.isfile(folder):
        walk_files = [(os.path.dirname(store or folder), [], [os.path.basename(store or folder)])]
    else:
        walk_files = os.walk(folder)
    for root, dirs, files in walk_files:
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS]
        for fn in files:
            if not fn.lower().endswith((".json", ".shmotionprofile")):
                continue
            n += 1
            if n > max_files:
                return found
            path = os.path.join(root, fn)
            try:
                if os.path.getsize(path) > (32 << 20):
                    continue
                with open(path, encoding="utf-8-sig", errors="replace") as fh:
                    text = fh.read()
                if "CarChoices" not in text:
                    continue
                data = json.loads(text)
            except (OSError, ValueError):
                continue

            def walk(x):
                if isinstance(x, dict):
                    if "CarChoices" in x and (x.get("GameCode") == GAME_CODE or any(
                            isinstance(c, dict) and c.get("GameCode") == GAME_CODE for c in (x.get("CarChoices") or []))):
                        found.append((path, x))
                        return
                    for v in x.values():
                        walk(v)
                elif isinstance(x, list):
                    for v in x:
                        walk(v)
            walk(data)
    return found


# ------------------------------------------------------------------ GameLink (YawVR plugin 0.2.1)
def load_gamelink_base(path):
    try:
        t = _load(path)
    except (OSError, ValueError) as e:
        raise ProfileError("cannot read %s (%s)" % (path, e))
    if not isinstance(t, dict) or not isinstance(t.get("Components"), list):
        raise ProfileError("%s is not a GameLink profile (no Components). Export one from GameLink: "
                           "Motion profiles -> export." % os.path.basename(path))
    if t.get("GameName") not in (None, GAME_NAME):
        raise ProfileError("%s is a profile for %r, not %s." % (os.path.basename(path), t.get("GameName"), GAME_NAME))
    return t


def _remap_refs(comp, cls_name):
    """Condition / Math rows that point at a plain motion input -> the same class's input."""
    for key, field in (("Condition", "OtherIndex"), ("Math", "OtherIndex")):
        for item in comp.get(key) or []:
            if not isinstance(item, dict):
                continue
            for f in (field, "otherIndex", "OtherInput", "otherInputIndex"):
                if isinstance(item.get(f), int) and item[f] in PLAIN_MOTION:
                    item[f] = class_input(cls_name, PLAIN_MOTION[item[f]])


def build_gamelink(base, ground_on=False, own=None):
    """-> (profile dict, notes [str]). Every row on a plain motion input (YawRate, PitchRate, RollRate,
    YawDelta, Surge, Sway, Heave) becomes one row per class on that class's input, with the same
    settings; the Ground copies are switched off unless ground_on (ground data not confirmed yet).
    The own-ship slots Ship1..Ship3 (plugin 0.2.2) always get copies of the base rows too (VM test 2026-12-02:
    a ship put in a slot by override had input but no output when the profile had no slot rows), so a slot
    works as soon as a ship is put in it. own: ship ids with their own SimHub profile (motion_classes.json
    "own_profile"): the notes give the plugin setting text (Class overrides) that puts the first three in
    Ship1..Ship3. Every other row (vibration, effects,
    state inputs) is kept once, unchanged."""
    comps = base.get("Components") or []
    if any(isinstance(c, dict) and CLASS_BASE <= c.get("Input_index", -1) <= CLASS_LAST for c in comps):
        raise ProfileError("This profile already has rows on class inputs (Small_..., Medium_...). Use a profile "
                           "with rows on the plain inputs (YawRate, PitchRate, ...) as the base, e.g. the one you "
                           "tuned before, or GameLink's reset-to-default of plugin 0.1.")
    out, notes = [], []
    own = [v for v in (own or []) if isinstance(v, str) and v]
    slots = list(OWN_SLOTS)
    template = [c for c in comps if isinstance(c, dict) and c.get("Input_index") in PLAIN_MOTION]
    if not template:
        raise ProfileError("No motion rows on the plain inputs (YawRate, PitchRate, RollRate, YawDelta, Surge, "
                           "Sway, Heave) in this profile: nothing to copy per class.")
    for cls_name in CLASS_ORDER + slots:
        for c in template:
            n = copy.deepcopy(c)
            n["Input_index"] = class_input(cls_name, PLAIN_MOTION[c["Input_index"]])
            _remap_refs(n, cls_name)
            if cls_name == "Ground" and not ground_on and n.get("Enabled", True):
                n["Enabled"] = False
            out.append(n)
    if not ground_on and any(c.get("Enabled", True) for c in template):
        notes.append("Ground rows switched OFF: ground-vehicle data is not confirmed on a drive yet.")
    if own:
        notes.append("Own-ship rows (as SimHub's per-ship profiles): put this into the plugin settings, Class overrides: "
                     + "; ".join("%s=%s" % (v, sl) for v, sl in zip(own, slots)))
        if len(own) > len(OWN_SLOTS):
            notes.append("Only %d own-ship slots: %s use their class rows." % (len(OWN_SLOTS), ", ".join(own[len(OWN_SLOTS):])))
    else:
        notes.append("Own-ship rows Ship1-Ship3 are copies of the base too; they move only for a ship you put in a slot "
                     "(plugin setting Class overrides, e.g. AEGS_Gladius=Ship1).")
    for c in comps:
        if not isinstance(c, dict) or c.get("Input_index") in PLAIN_MOTION:
            continue
        i = c.get("Input_index", -1)
        if c.get("Output_index") in MOTION_OUTPUTS and c.get("Enabled", True):
            notes.append("Kept as it is: %s -> %s is not per class (it moves the seat in every class)."
                         % (input_name(i), ("yaw", "pitch", "roll")[c["Output_index"]]))
        if PLAIN_LAST < i < CLASS_BASE or i > CLASS_LAST:
            notes.append("Row on input %d kept: in plugin 0.1 the fx_ effect inputs started at 21; since 0.2.1 they "
                         "start at %d. Check that row's input in GameLink." % (i, CLASS_LAST + 1))
        out.append(copy.deepcopy(c))
    prof = copy.deepcopy(base)
    prof["GameName"] = GAME_NAME
    prof["Name"] = "%s (per class)" % base.get("Name", "Profile")
    prof["Components"] = out
    return prof, notes


def check_gamelink(profile):
    """-> list of problems: two motion paths (plain + class rows both on), Ground rows on."""
    probs = []
    comps = [c for c in profile.get("Components") or [] if isinstance(c, dict) and c.get("Enabled", True)]
    motion = [c for c in comps if c.get("Output_index") in MOTION_OUTPUTS]
    plain = sorted({input_name(c["Input_index"]) for c in motion if 0 <= c.get("Input_index", -1) <= PLAIN_LAST})
    cls = [c for c in motion if CLASS_BASE <= c.get("Input_index", -1) <= CLASS_LAST]
    if plain and cls:
        probs.append("TWO MOTION PATHS: rows on the plain inputs (%s) AND on class inputs are switched on; both move "
                     "the seat at once. Switch off the plain-input rows (or the class rows)." % ", ".join(plain))
    ground = sorted({input_name(c["Input_index"]) for c in cls if input_name(c["Input_index"]).startswith("Ground_")})
    if ground:
        probs.append("Ground rows switched on (%s): ground-vehicle data is not confirmed on a drive yet." % ", ".join(ground))
    return probs


# ------------------------------------------------------------------ writing
def out_dir(path_name):
    return os.path.join(os.path.expanduser("~"), "sc-motion-profiles", path_name)


def write_json(folder, name, data):
    os.makedirs(folder, exist_ok=True)
    f = os.path.join(folder, name)
    tmp = f + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, f)
    return f


def create_simhub(base_path, folder=None, vehicles=None, overrides=None, own=None):
    """Base file -> written set. -> dict(files, groups {class: count}, check, folder)."""
    base = load_simhub_base(base_path)
    if overrides is None and own is None:
        overrides, own, _src = load_overrides()
    vehicles = load_vehicles() if vehicles is None else vehicles
    folder = folder or out_dir("simhub")
    made = build_simhub(base, vehicles, overrides, own)
    files = [write_json(folder, n, p) for n, p in made]
    groups = {p["Name"]: len(p["CarChoices"]) for _n, p in made}
    return {"files": files, "groups": groups, "check": check_simhub(made, vehicles), "folder": folder}


def create_gamelink(base_path, folder=None, ground_on=False, own=None):
    base = load_gamelink_base(base_path)
    if own is None:
        _ships, own, _src = load_overrides()
    prof, notes = build_gamelink(base, ground_on, own)
    folder = folder or out_dir("gamelink")
    name = "Star Citizen (SC Motion Bridge) - %s.yawglprofile" % re.sub(r"[^A-Za-z0-9 ._()+-]+", "_", prof["Name"]).strip()
    f = write_json(folder, name, prof)
    return {"files": [f], "notes": notes, "check": check_gamelink(prof), "folder": folder, "rows": len(prof["Components"])}
